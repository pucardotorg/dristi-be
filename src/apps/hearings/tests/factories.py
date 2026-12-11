"""Builders shared by the hearings tests.

Hearings get their dates the way the product gives them: through the orders
contract (``listing.hold`` then ``listing.confirm``), never by writing rows.
"""

import datetime
import itertools
import uuid

from django.conf import settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.cases.models import (
    Case,
    CaseContact,
    CaseParticipant,
    CaseStatus,
    ContactType,
    ParticipantRole,
    Representation,
)
from apps.cases.services.case_types import CaseType
from apps.core.models import Configuration
from apps.hearings import court_actions as hearing_actions
from apps.hearings.services import calendar, listing
from apps.organizations import services as court_services
from apps.organizations.enums import CourtLevel
from apps.organizations.models import Organization, OrganizationType
from apps.organizations.tests.court_factories import assign, make_employee, make_role
from apps.parties.models import Person
from apps.parties.tests.factories import make_address
from apps.users.models import AdvocateProfile, ApprovalStatus, RegistrationStatus

User = get_user_model()
_numbers = itertools.count(1)

# The business date every test runs on: a Thursday (``business_date`` fixture).
TODAY = datetime.date(2026, 11, 12)
# Filing ages count back from the pinned business date, not the wall clock:
# ``days_since_filing`` is measured against TODAY, so a wall-clock ``filed_at``
# drifts by a day for every real day after TODAY.
TODAY_NOON = datetime.datetime.combine(TODAY, datetime.time(12), tzinfo=calendar.IST)
MON, TUE, WED, THU, FRI, SAT, SUN = (datetime.date(2026, 11, day) for day in range(16, 23))


# The PRD roles hearings tests give people, each as the court actions it bundles (spec 0029 #4).
CONTROLLER = "HEARING_CONTROLLER"
SETTER = "NEXT_HEARING_SETTER"
FILLER = "ORDER_DATA_FILLER"
HEARING_ROLE_ACTIONS = {
    CONTROLLER: hearing_actions.CONTROLLER,
    SETTER: (hearing_actions.SET_NEXT,),
    FILLER: (hearing_actions.MARK_ATTENDANCE,),
}
_roles = itertools.count(1)


def make_user(name="User"):
    """Return a registered citizen account, holding nothing at any court."""
    return User.objects.create_user(
        mobile_number=f"+91920000{next(_numbers):04d}",
        name=name,
        registration_status=RegistrationStatus.COMPLETE,
        terms_version_accepted=settings.CURRENT_TERMS_VERSION,
    )


def make_staff(*roles, court, name="User", role_actions=HEARING_ROLE_ACTIONS):
    """Return an employee on ``court``'s list holding ``roles`` there and nowhere else.

    ``court`` may be a tuple of courtrooms, for someone on several lists. Each
    role is the court actions ``role_actions`` gives it, held through one court
    role assigned at each courtroom (spec 0029). With no roles, the employee is
    only on the list: staff who read everything and may do nothing.
    """
    user = make_employee(make_user(name=name))
    actions = list(dict.fromkeys(action for role in roles for action in role_actions[role]))
    role = make_role(f"HEARINGS_TEST_{next(_roles)}", actions) if actions else None
    for courtroom in court if isinstance(court, tuple) else (court,):
        if role is None:
            court_services.assign_courtroom(user, courtroom, actor=None)
        else:
            assign(user, courtroom, role)
    return user


def make_court(name, parent=None):
    """Return a court establishment, or a courtroom of ``parent`` (spec 0029 #2)."""
    return Organization.objects.create(
        code=f"{name.upper().replace(' ', '_')}_{next(_numbers)}",
        name=name,
        organization_type=OrganizationType.MAGISTRATE_COURT,
        parent=parent,
        court_level=CourtLevel.COURTROOM if parent else CourtLevel.ESTABLISHMENT,
    )


def _party(case, role, name, user=None, in_person=True):
    party = CaseParticipant.objects.create(
        case=case,
        person=Person.objects.create(
            name=name, user=user, phone_number=f"+9198{next(_numbers):08d}"
        ),
        role=role,
        ordinal=1,
        name_at_filing=name,
        is_party_in_person=in_person,
        # Recorded for an accused, and only for one (a database rule).
        resides_within_jurisdiction=True if role == ParticipantRole.ACCUSED else None,
    )
    add_address(party)
    return party


def add_address(party):
    """Give ``party`` an address on its case, as a party write would (spec 0020 §4.6)."""
    CaseContact.objects.create(
        case=party.case,
        case_participant=party,
        contact_type=ContactType.ADDRESS,
        address=make_address(),
        ordinal=1,
    )


def make_case(
    court,
    *,
    complainant_user=None,
    accused_user=None,
    advocate_user=None,
    filed_days_ago=10,
    status=CaseStatus.REGISTERED,
):
    """Return a registered case in ``court`` with a complainant and an accused.

    With ``advocate_user``, an approved advocate represents the complainant.
    """
    number = next(_numbers)
    case = Case.objects.create(
        case_type=CaseType.CHEQUE_BOUNCE,
        created_by=make_user(name="Filer"),
        court=court,
        status=status,
        case_number=f"CC/{number}/2026" if status == CaseStatus.REGISTERED else None,
        filing_number=f"F/{number}/2026",
        filed_at=TODAY_NOON - datetime.timedelta(days=filed_days_ago),
        registered_at=timezone.now() if status == CaseStatus.REGISTERED else None,
    )
    complainant = _party(
        case,
        ParticipantRole.COMPLAINANT,
        f"Complainant {number}",
        complainant_user,
        in_person=advocate_user is None,
    )
    _party(case, ParticipantRole.ACCUSED, f"Accused {number}", accused_user)
    if advocate_user is not None:
        advocate = AdvocateProfile.objects.create(
            user=advocate_user,
            name=advocate_user.name,
            bar_registration_id=f"KA/{number}/2020",
            approval_status=ApprovalStatus.ACCEPTED,
        )
        Representation.objects.create(case=case, advocate=advocate, case_participant=complainant)
    return case


def set_config(key, value):
    Configuration.objects.update_or_create(
        config_set="hearings", config_key=key, defaults={"config_value": value, "is_active": True}
    )


def hold(case, date, purpose="APPEARANCE", order_id=None, **kwargs):
    """Hold a date for ``case`` in a draft order; return the ``HoldResult``."""
    return listing.hold(
        case_id=case.pk,
        hearing_date=date,
        purpose_code=purpose,
        order_id=order_id or uuid.uuid4(),
        **kwargs,
    )


def schedule(case, date, purpose="APPEARANCE", **kwargs):
    """Hold and confirm a date for ``case``, as a triggered order does; return the hearing."""
    held = hold(case, date, purpose, **kwargs)
    return listing.confirm(order_id=held.hearing.source_order_id)


def code(excinfo):
    """The registered code of a raised ``BusinessError`` or ``HearingError``."""
    error = excinfo.value
    return error.error.code


def field(excinfo):
    detail = getattr(excinfo.value, "detail", None)
    return next(iter(detail)) if isinstance(detail, dict) else None
