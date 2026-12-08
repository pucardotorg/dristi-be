"""Fixtures for the pending-task store tests (spec 0041 #11)."""

import itertools

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.cases.models import Case, CaseStatus, CaseType
from apps.users.models import RegistrationStatus, Role, User
from apps.workflows.enums import TaskCategory, TaskSide, TaskVisibility
from apps.workflows.models import TaskDefinition

_numbers = itertools.count(1)


@pytest.fixture
def make_user(db):
    """Return a factory creating registered litigants."""

    def factory(name="User"):
        return User.objects.create_user(
            mobile_number=f"+91900001{next(_numbers):04d}",
            name=name,
            role=Role.LITIGANT,
            registration_status=RegistrationStatus.COMPLETE,
            terms_version_accepted=settings.CURRENT_TERMS_VERSION,
        )

    return factory


@pytest.fixture
def user(make_user):
    """The filer."""
    return make_user("Filer")


@pytest.fixture
def other_user(make_user):
    """A user with no relation to the case."""
    return make_user("Stranger")


@pytest.fixture
def case(db, user):
    """A cheque-bounce case pending signature, filed by ``user``."""
    return Case.objects.create(
        case_type=CaseType.CHEQUE_BOUNCE, status=CaseStatus.PENDING_SIGN, created_by=user
    )


@pytest.fixture
def other_case(db, user):
    """A second case of the same filer, for the cross-case uniqueness test (D6)."""
    return Case.objects.create(
        case_type=CaseType.CHEQUE_BOUNCE, status=CaseStatus.PENDING_SIGN, created_by=user
    )


@pytest.fixture
def sign_def(db):
    """The ``sign_complaint`` definition (#5.1)."""
    return TaskDefinition.objects.create(
        task_key="sign_complaint",
        name="Sign case file for {case_name}",
        action_label="Sign",
        side=TaskSide.CITIZEN,
        category=TaskCategory.SIGN,
        visibility=TaskVisibility.SAME_SIDE,
        link="/cases/{case_id}/sign",
        config_schema={
            "type": "object",
            "required": ["case_id", "case_name", "slot_label"],
            "properties": {
                "case_id": {"type": "string"},
                "case_name": {"type": "string"},
                "slot_label": {"type": "string"},
            },
        },
    )


@pytest.fixture
def client_for():
    """Return a factory building API clients signed in as a given user."""

    def factory(as_user):
        client = APIClient()
        client.force_authenticate(as_user)
        return client

    return factory


def ctx(case, slot_label="Complainant 1"):
    """A valid ``sign_complaint`` context for ``case``."""
    return {"case_id": str(case.pk), "case_name": "Ramesh v. Suresh", "slot_label": slot_label}
