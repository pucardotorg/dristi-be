"""Approval steps decided by a court action (spec 0029 #10.2; account creation PRD REG-23a).

A step naming ``court_action`` waits, with no approver, at the court
establishment the scrutiny ROUTING rule names (where cases go). Everyone allowed either decision there sees it, any of
them may decide, and approving and rejecting are checked separately. Each
actor drives their own client (spec 0037 §4.1).
"""

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse

from apps.api.errors import BusinessError
from apps.dristi_requests import court_actions, services
from apps.dristi_requests.exceptions import ApprovalRoutingError
from apps.dristi_requests.models import ApprovalStep, Request, RequestApproval, RequestType
from apps.dristi_requests.tests.court import (
    make_registration_approver,
    next_mobile,
    registration_establishment,
)
from apps.organizations.models import RoleAssignment
from apps.organizations.tests.court_factories import (
    assign,
    make_courtroom,
    make_establishment,
    make_role,
)
from apps.organizations.tests.court_factories import make_user as make_employee
from apps.scrutiny import court_actions as scrutiny_actions
from apps.scrutiny.tests.factories import route_to

from .conftest import error_codes, submit

pytestmark = pytest.mark.django_db

APPROVE = court_actions.APPROVE_REGISTRATION
REJECT = court_actions.REJECT_REGISTRATION


@pytest.fixture
def court_type(db):
    """An open request type whose only step is decided by the registration actions."""
    request_type = RequestType.objects.create(
        code="COURT_DECIDED",
        name="Court decided request",
        schema={"type": "object", "properties": {"reason": {"type": "string"}}},
        min_documents=0,
        api_submittable=True,
    )
    ApprovalStep.objects.create(request_type=request_type, order=0, court_action=APPROVE.code)
    return request_type


@pytest.fixture
def establishment(db):
    """The deployment's one court establishment."""
    return registration_establishment()


@pytest.fixture
def approver(establishment):
    """An employee allowed both decisions at the establishment."""
    return make_registration_approver(establishment=establishment)


def queue(client, **params):
    """Return the caller's approvals list (pending by default)."""
    response = client.get(reverse("request-approval-list"), params)
    assert response.status_code == 200
    return response.json()["results"]


def decide(client, approval_id, decision, comments="Checked."):
    """POST a decision on an approval."""
    return client.post(
        reverse("request-approval-decide", args=[approval_id]),
        {"decision": decision, "comments": comments},
        format="json",
    )


def submitted(auth_client, requester, court_type):
    """Submit a request of ``court_type`` and return it with its pending approval."""
    response = submit(auth_client(requester), court_type, {"reason": "Please"})
    assert response.status_code == 201, response.content
    request = Request.objects.get(pk=response.json()["id"])
    return request, request.current_approval


@pytest.mark.scenario("REQ-COURT-1")
def test_the_approval_waits_at_the_establishment_for_every_holder(
    auth_client, requester, establishment, approver, court_type
):
    """No approver is named; every holder, at the establishment or a courtroom, sees it."""
    room = make_courtroom("REG_EST_CR1", establishment)
    at_room = make_employee(name="Courtroom approver", mobile_number=next_mobile())
    assign(at_room, room, make_role("ROOM_APPROVER", [APPROVE, REJECT]))

    request, approval = submitted(auth_client, requester, court_type)

    assert request.status == Request.Status.PENDING
    assert approval.approver is None
    assert approval.court_action == APPROVE.code
    assert approval.establishment_id == establishment.pk
    for user in (approver, at_room):
        rows = queue(auth_client(user))
        assert [row["id"] for row in rows] == [str(approval.pk)]
        assert rows[0]["approver"] is None
        assert rows[0]["court_action"] == APPROVE.code
        assert rows[0]["establishment_id"] == str(establishment.pk)


@pytest.mark.scenario("REQ-COURT-2")
def test_others_do_not_see_it(auth_client, requester, approver, court_type, make_user):
    """Not the requester, an employee without the actions, or a holder at another establishment."""
    _, approval = submitted(auth_client, requester, court_type)
    # Placed already: a second establishment now changes nothing for this approval.
    elsewhere = make_registration_approver(establishment=make_establishment("OTHER_EST"))
    citizen = make_user("citizen@example.com")
    no_action = make_employee(name="Scrutiny officer", mobile_number=next_mobile())
    assign(no_action, registration_establishment(), make_role("FLAG_ONLY", [scrutiny_actions.FLAG]))

    for user in (requester, citizen, elsewhere, no_action):
        client = auth_client(user)
        assert queue(client) == []
        assert decide(client, approval.pk, "approved").status_code == 404
        detail = client.get(reverse("request-approval-detail", args=[approval.pk]))
        assert detail.status_code == 404


@pytest.mark.scenario("REQ-COURT-3")
def test_any_holder_approves_and_becomes_the_approver(
    auth_client, requester, approver, establishment, court_type
):
    """The first holder decides; the approval leaves everyone's pending queue and names them."""
    second = make_registration_approver(establishment=establishment)
    request, approval = submitted(auth_client, requester, court_type)

    response = decide(auth_client(second), approval.pk, "approved")

    assert response.status_code == 200, response.content
    assert response.json()["approver"]["id"] == str(second.pk)
    request.refresh_from_db()
    assert request.status == Request.Status.APPROVED
    approval.refresh_from_db()
    assert approval.approver == second
    assert queue(auth_client(approver)) == []
    history = queue(auth_client(second), status="approved")
    assert [row["id"] for row in history] == [str(approval.pk)]
    # The other holder cannot decide it again.
    again = decide(auth_client(approver), approval.pk, "rejected", "Too late.")
    assert again.status_code == 404


@pytest.mark.scenario("REQ-COURT-4")
def test_approving_and_rejecting_are_separate_actions(
    auth_client, requester, establishment, court_type
):
    """Holding only approve cannot reject, and holding only reject cannot approve."""
    approve_only = make_registration_approver(establishment=establishment, actions=[APPROVE])
    reject_only = make_registration_approver(establishment=establishment, actions=[REJECT])
    request, approval = submitted(auth_client, requester, court_type)

    refused = decide(auth_client(approve_only), approval.pk, "rejected", "No.")
    assert refused.status_code == 403
    assert error_codes(refused) == {None: ["E02009"]}
    refused = decide(auth_client(reject_only), approval.pk, "approved")
    assert refused.status_code == 403
    assert error_codes(refused) == {None: ["E02009"]}

    approval.refresh_from_db()
    assert approval.status == RequestApproval.Status.PENDING
    assert approval.approver is None

    rejected = decide(auth_client(reject_only), approval.pk, "rejected", "Name mismatch.")
    assert rejected.status_code == 200, rejected.content
    request.refresh_from_db()
    assert request.status == Request.Status.REJECTED


@pytest.mark.scenario("REQ-COURT-5")
def test_a_resubmission_waits_at_the_establishment_again(
    auth_client, requester, approver, establishment, court_type
):
    """The new round is routed the same way, and any holder may decide it."""
    request, approval = submitted(auth_client, requester, court_type)
    decide(auth_client(approver), approval.pk, "rejected", "Unreadable scan.")
    second = make_registration_approver(establishment=establishment)

    services.resubmit(Request.objects.get(pk=request.pk), actor=requester)

    request.refresh_from_db()
    fresh = request.current_approval
    assert fresh.version == 2
    assert fresh.approver is None
    assert fresh.establishment_id == establishment.pk
    assert decide(auth_client(second), fresh.pk, "approved").status_code == 200


@pytest.mark.scenario("REQ-COURT-6")
def test_losing_the_role_takes_the_approval_away(auth_client, requester, approver, court_type):
    """An ended assignment leaves the queue empty and the approval undecidable."""
    _, approval = submitted(auth_client, requester, court_type)
    RoleAssignment.objects.filter(user=approver).update(is_active=False)

    client = auth_client(approver)
    assert queue(client) == []
    assert decide(client, approval.pk, "approved").status_code == 404
    approval.refresh_from_db()
    assert approval.status == RequestApproval.Status.PENDING


@pytest.mark.scenario("REQ-COURT-7")
def test_holders_download_the_documents(
    auth_client, requester, approver, court_type, pdf_file, make_user
):
    """A holder reads the attached documents before deciding; an outsider is told nothing."""
    response = submit(
        auth_client(requester), court_type, {"reason": "Please"}, documents=[pdf_file()]
    )
    request = Request.objects.get(pk=response.json()["id"])
    document = request.documents.get()
    url = reverse("request-document-download", args=[request.pk, document.pk])

    assert auth_client(approver).get(url).status_code == 200
    assert auth_client(make_user("outsider@example.com")).get(url).status_code == 404


@pytest.mark.scenario("REQ-COURT-8")
def test_submission_is_refused_when_no_one_can_decide(
    auth_client, requester, establishment, court_type
):
    """With no holder at the establishment, routing fails and nothing is created."""
    response = submit(auth_client(requester), court_type, {"reason": "Please"})

    assert response.status_code == 409
    assert error_codes(response) == {None: ["E02003"]}
    assert not Request.objects.exists()


@pytest.mark.scenario("REQ-COURT-9")
@pytest.mark.parametrize("routing", ["unbound", "inactive", "unknown_code"])
def test_submission_is_refused_when_the_rule_names_no_active_court(
    auth_client, requester, court_type, routing
):
    """No ROUTING rule bound, or one naming an inactive or unknown court: nothing is placed."""
    if routing == "inactive":
        establishment = registration_establishment()
        make_registration_approver(establishment=establishment)
        establishment.is_active = False
        establishment.save(update_fields=["is_active"])
    elif routing == "unknown_code":
        make_registration_approver(establishment=make_establishment("UNROUTED_EST"))
        route_to(output={"establishment": "NO_SUCH_COURT"})

    with pytest.raises(ApprovalRoutingError, match="names no active court establishment"):
        services.create_request(
            request_type=court_type, requester=requester, data={"reason": "Please"}
        )
    assert not Request.objects.exists()


def test_a_step_names_a_decision_action_and_no_group(court_type, approver):
    """``ApprovalStep.clean`` refuses an unknown action, and clears a group beside an action."""
    step = court_type.approval_steps.get()
    step.full_clean()

    step.court_action = "scrutiny.flag"
    with pytest.raises(ValidationError, match="not an action that decides requests"):
        step.full_clean()

    step.court_action = APPROVE.code
    step.approver_role = "BAR_ID_APPROVER"
    step.full_clean()
    assert step.approver_role == ""
    assert step.approver_group is None


def test_a_step_switches_to_a_court_action_only_once_someone_holds_it(establishment):
    """RQ-3: the admin cannot move a group step to an action no employee holds."""
    from django.contrib.auth.models import Group

    from apps.dristi_requests.admin import ApprovalStepForm

    group = Group.objects.create(name="SWITCH_APPROVERS")
    request_type = RequestType.objects.create(code="SWITCHED", name="Switched")
    step = ApprovalStep.objects.create(
        request_type=request_type, order=0, approver_role=group.name, approver_group=group
    )

    def switch(**changes):
        data = {
            "request_type": request_type.pk,
            "order": step.order,
            "approver_role": step.approver_role,
            "approver_group": step.approver_group_id or "",
            "court_action": step.court_action,
            "condition": "{}",
            **changes,
        }
        return ApprovalStepForm(data=data, instance=step)

    refused = switch(court_action=APPROVE.code)
    assert not refused.is_valid()
    assert "No active employee holds" in str(refused.errors["court_action"])

    make_registration_approver(establishment=establishment)
    form = switch(court_action=APPROVE.code)
    assert form.is_valid(), form.errors
    form.save()
    step.refresh_from_db()
    assert step.court_action == APPROVE.code
    assert step.approver_group is None
    assert step.approver_role == ""

    # Editing a step already on the action is not blocked when its holders leave.
    RoleAssignment.objects.update(is_active=False)
    assert switch(condition='{"field": "data.reason", "op": "exists"}').is_valid()


def test_seeded_registrations_are_decided_by_the_court_action():
    """Advocate and clerk registrations route by the action; bar-ID updates keep the group."""
    steps = {
        step.request_type.code: step
        for step in ApprovalStep.objects.select_related("request_type", "approver_group")
    }
    for step in steps.values():
        # Seeding skips ``clean()``, so a seeded code must decide something.
        assert not step.court_action or step.court_action in court_actions.DECISION_ACTIONS
    for code in ("ADVOCATE_REGISTRATION", "CLERK_REGISTRATION"):
        assert steps[code].court_action == APPROVE.code
        assert steps[code].approver_group is None
        assert steps[code].approver_role == ""
    assert steps["LAWYER_BAR_UPDATE"].approver_group.name == "BAR_ID_APPROVER"
    assert steps["LAWYER_BAR_UPDATE"].court_action == ""


# -- courtrooms (spec 0029 #5.4: an establishment action held through a courtroom) ------


@pytest.fixture
def room(establishment):
    """A courtroom of the establishment."""
    return make_courtroom("REG_EST_CR1", establishment)


def room_holder(room, actions=(APPROVE, REJECT)):
    """An employee given the actions by a role assigned at ``room``."""
    user = make_employee(name="Courtroom approver", mobile_number=next_mobile())
    assign(user, room, make_role(f"ROOM_ROLE_{next_mobile()[-4:]}", list(actions)))
    return user


@pytest.mark.scenario("REQ-COURT-10")
def test_a_courtroom_holder_decides_and_is_recorded(
    auth_client, requester, approver, room, court_type
):
    """A role held at a courtroom gives the establishment actions at its establishment."""
    holder = room_holder(room)
    request, approval = submitted(auth_client, requester, court_type)

    response = decide(auth_client(holder), approval.pk, "approved")

    assert response.status_code == 200, response.content
    approval.refresh_from_db()
    assert approval.approver == holder
    request.refresh_from_db()
    assert request.status == Request.Status.APPROVED


@pytest.mark.scenario("REQ-COURT-11")
def test_taking_the_courtroom_off_the_list_takes_the_approval_away(
    auth_client, requester, approver, room, court_type
):
    """Removing the courtroom revokes the roles there, so the holder loses the approval."""
    from apps.organizations import services as court_services

    holder = room_holder(room)
    _, approval = submitted(auth_client, requester, court_type)
    assert [row["id"] for row in queue(auth_client(holder))] == [str(approval.pk)]

    court_services.remove_courtroom(holder, room, actor=None)

    client = auth_client(holder)
    assert queue(client) == []
    assert decide(client, approval.pk, "approved").status_code == 404


@pytest.mark.scenario("REQ-COURT-12")
def test_an_inactive_courtroom_grants_nothing(auth_client, requester, approver, room, court_type):
    """A deactivated courtroom's staff lose it; establishment holders still decide."""
    holder = room_holder(room)
    _, approval = submitted(auth_client, requester, court_type)

    room.is_active = False
    room.save(update_fields=["is_active"])

    assert queue(auth_client(holder)) == []
    assert decide(auth_client(holder), approval.pk, "approved").status_code == 404
    assert decide(auth_client(approver), approval.pk, "approved").status_code == 200


@pytest.mark.scenario("REQ-COURT-13")
def test_a_courtroom_of_another_establishment_grants_nothing_here(
    auth_client, requester, approver, court_type
):
    """A holder at a courtroom elsewhere neither sees nor decides this establishment's approval."""
    _, approval = submitted(auth_client, requester, court_type)
    other_room = make_courtroom("OTHER_EST_CR1", make_establishment("OTHER_EST"))
    holder = room_holder(other_room)

    assert queue(auth_client(holder)) == []
    assert decide(auth_client(holder), approval.pk, "approved").status_code == 404


@pytest.mark.scenario("REQ-COURT-14")
def test_a_courtroom_holder_of_one_decision_is_refused_the_other(
    auth_client, requester, approver, room, court_type
):
    """Holding approve through a courtroom still does not allow rejecting."""
    holder = room_holder(room, actions=[APPROVE])
    _, approval = submitted(auth_client, requester, court_type)

    refused = decide(auth_client(holder), approval.pk, "rejected", "No.")

    assert refused.status_code == 403
    assert error_codes(refused) == {None: ["E02009"]}


@pytest.mark.scenario("REQ-COURT-15")
def test_an_account_that_stops_being_an_employees_loses_it(
    auth_client, requester, approver, court_type
):
    """Court access needs an employee's account (spec 0042 #6)."""
    from django.conf import settings

    from apps.users.models import User

    _, approval = submitted(auth_client, requester, court_type)
    # On the current terms, so the default gates let the citizen account through.
    User.objects.filter(pk=approver.pk).update(
        is_employee=False, terms_version_accepted=settings.CURRENT_TERMS_VERSION
    )
    approver.refresh_from_db()

    assert queue(auth_client(approver)) == []
    assert decide(auth_client(approver), approval.pk, "approved").status_code == 404


@pytest.mark.scenario("REQ-COURT-16")
def test_requests_go_to_the_court_the_routing_rule_names(
    auth_client, requester, approver, establishment, court_type, make_user
):
    """Of several establishments, the routed one decides; re-routing moves new requests only."""
    second = make_establishment("SECOND_EST")
    second_holder = make_registration_approver(establishment=second)

    _, first_approval = submitted(auth_client, requester, court_type)
    assert first_approval.establishment_id == establishment.pk
    assert queue(auth_client(second_holder)) == []

    route_to(second)
    late = make_user("late@example.com")
    _, second_approval = submitted(auth_client, late, court_type)

    assert second_approval.establishment_id == second.pk
    assert [row["id"] for row in queue(auth_client(second_holder))] == [str(second_approval.pk)]
    assert [row["id"] for row in queue(auth_client(approver))] == [str(first_approval.pk)]
    # The waiting approval stays with the court it was placed at.
    assert decide(auth_client(second_holder), first_approval.pk, "approved").status_code == 404
    assert decide(auth_client(approver), first_approval.pk, "approved").status_code == 200
    assert decide(auth_client(second_holder), second_approval.pk, "approved").status_code == 200


@pytest.mark.scenario("REQ-COURT-17")
def test_a_holder_never_sees_their_own_request(auth_client, approver, establishment, court_type):
    """A holder whose request is raised in-process is left out of its pool; another decides it.

    Court accounts raise nothing through the API (``E02010``); a module may
    still raise one for them in-process, as ``apps.users`` does registrations.
    """
    other = make_registration_approver(establishment=establishment)
    request = services.create_request(
        request_type=court_type, requester=approver, data={"reason": "Please"}
    )
    approval = request.current_approval

    assert queue(auth_client(approver)) == []
    assert decide(auth_client(approver), approval.pk, "approved").status_code == 404
    assert [row["id"] for row in queue(auth_client(other))] == [str(approval.pk)]
    assert decide(auth_client(other), approval.pk, "approved").status_code == 200


@pytest.mark.scenario("REQ-COURT-18")
def test_an_unknown_court_action_fails_cleanly(
    auth_client, requester, approver, court_type, make_user
):
    """A code that decides nothing (a seed typo, a removed action) refuses, never a 500."""
    _, approval = submitted(auth_client, requester, court_type)
    RequestApproval.objects.filter(pk=approval.pk).update(court_action="requests.typo")
    court_type.approval_steps.update(court_action="requests.typo")

    assert queue(auth_client(approver)) == []
    refused = submit(auth_client(make_user("late@example.com")), court_type, {"reason": "x"})
    assert refused.status_code == 409
    assert error_codes(refused) == {None: ["E02003"]}
    with pytest.raises(BusinessError) as refused_decision:
        services.decide(RequestApproval.objects.get(pk=approval.pk), "approved", approver)
    assert refused_decision.value.error.code == "E02009"
