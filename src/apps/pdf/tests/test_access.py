"""Access matrix for the PDF API (spec 0016 "Access", spec 0040 #10).

A job belongs to the user who requested it, not to a case, so every column
states the same rule: render and create are open to any caller past the
default gates, for templates opened to the API only, and every job row reaches
the caller's own jobs only. No case relationship, court action, ``is_staff`` or
``is_superuser`` widens it.
"""

import itertools
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.conf import settings
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from apps.api import errors as api_errors
from apps.organizations.tests import court_actions as actions
from apps.organizations.tests.court_factories import assign, make_establishment, make_role
from apps.organizations.tests.court_factories import make_user as make_employee_user
from apps.pdf import access, errors
from apps.pdf.models import PDFJob, PDFJobStatus
from apps.pdf.tests.conftest import drain
from apps.pdf.tests.factories import REQUEST_DATA, make_template
from apps.users import errors as user_errors
from apps.users.models import (
    AdvocateProfile,
    ApprovalStatus,
    ClerkProfile,
    RegistrationStatus,
    Role,
    User,
)

pytestmark = pytest.mark.django_db

BASE = "/api/v1/pdf"
JOBS = f"{BASE}/jobs/"
RENDER = f"{BASE}/render/"
BODY = {"key": "case-summons", "tenant_id": "kl", "entity_id": "case-1", "data": REQUEST_DATA}

_numbers = itertools.count(1)


@pytest.fixture(autouse=True)
def run_on_commit():
    with patch("django.db.transaction.on_commit", side_effect=lambda fn: fn()):
        yield


@pytest.fixture(autouse=True)
def api_template():
    """The template every row generates, opened to the API (PD-3)."""
    return make_template(api_enabled=True)


def make_citizen(role=Role.LITIGANT, **fields):
    """A self-registered account, past every default gate unless told otherwise."""
    fields.setdefault("registration_status", RegistrationStatus.COMPLETE)
    fields.setdefault("terms_version_accepted", settings.CURRENT_TERMS_VERSION)
    return User.objects.create_user(
        mobile_number=f"+91930000{next(_numbers):04d}",
        name=fields.pop("name", "Citizen"),
        role=role,
        **fields,
    )


def make_advocate(status=ApprovalStatus.ACCEPTED):
    user = make_citizen(Role.ADVOCATE, name="Advocate")
    AdvocateProfile.objects.create(
        user=user,
        name="Advocate",
        bar_registration_id=f"KL/{next(_numbers)}/2020",
        approval_status=status,
    )
    return user


def make_clerk(status=ApprovalStatus.ACCEPTED):
    user = make_citizen(Role.CLERK, name="Clerk")
    ClerkProfile.objects.create(
        user=user,
        name="Clerk",
        clerk_registration_number=f"CLK/{next(_numbers)}",
        approval_status=status,
    )
    return user


def make_court_user():
    """A court employee allowed an action at an establishment."""
    user = make_employee_user()
    establishment = make_establishment(f"EST_{next(_numbers)}")
    assign(user, establishment, make_role(f"ROLE_{next(_numbers)}", [actions.FLAG]))
    return user


# The access table's columns. A job is not a case's, so each party column is a
# registered account of that kind; the Court column runs with and without an
# action, which adds nothing.
COLUMNS = {
    "filing_side": make_citizen,
    "complainants_advocate": make_advocate,
    "accused_side": make_citizen,
    "accused_advocate": make_advocate,
    "clerk": make_clerk,
    "court_with_actions": make_court_user,
    "court_without_actions": make_employee_user,
}

# Callers the default gates refuse, with the code each gets (0040 #2).
GATED = {
    "registration_unfinished": (
        lambda: make_citizen(registration_status=RegistrationStatus.PENDING_PROFILE),
        user_errors.REGISTRATION_INCOMPLETE.code,
    ),
    "advocate_pending": (
        lambda: make_advocate(ApprovalStatus.PENDING),
        api_errors.PERMISSION_DENIED.code,
    ),
    "advocate_rejected": (
        lambda: make_advocate(ApprovalStatus.REJECTED),
        api_errors.PERMISSION_DENIED.code,
    ),
    "clerk_pending": (
        lambda: make_clerk(ApprovalStatus.PENDING),
        api_errors.PERMISSION_DENIED.code,
    ),
    "terms_not_accepted": (
        lambda: make_citizen(terms_version_accepted=None),
        user_errors.TERMS_NOT_CURRENT.code,
    ),
}

# Callers who pass the gates but do not own the job.
INTRUDERS = {
    "another_litigant": make_citizen,
    "another_advocate": make_advocate,
    "court_with_actions": make_court_user,
    "is_staff": lambda: make_citizen(is_staff=True),
    "is_superuser": lambda: make_citizen(is_staff=True, is_superuser=True),
}


def client_for(user):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def error_code(response):
    return response.json()["errors"][0]["code"]


def job_routes(job_id):
    """Every route of a job row, as ``(method, path)``."""
    return [
        ("get", f"{JOBS}{job_id}/"),
        ("get", f"{JOBS}{job_id}/download/"),
        ("post", f"{JOBS}{job_id}/cancel/"),
        ("delete", f"{JOBS}{job_id}/"),
    ]


def every_route(job_id):
    return [("post", RENDER), ("post", JOBS), ("get", JOBS), *job_routes(job_id)]


def passes_default_gates(user):
    request = SimpleNamespace(user=user)
    return all(
        cls().has_permission(request, None) for cls in api_settings.DEFAULT_PERMISSION_CLASSES
    )


def completed_job(client, broker, **overrides):
    response = client.post(JOBS, {**BODY, **overrides}, format="json")
    assert response.status_code == 202, response.content
    drain(broker)
    job = PDFJob.objects.get(pk=response.json()["id"])
    assert job.status == PDFJobStatus.COMPLETED
    return job


@pytest.fixture
def owned_job(broker):
    """A completed job of another user, for the gate and intruder rows."""
    return completed_job(client_for(make_citizen()), broker)


@pytest.mark.parametrize("make", COLUMNS.values(), ids=COLUMNS.keys())
def test_columns_pass_the_default_gates(make):
    assert passes_default_gates(make())


# --- default gates ------------------------------------------------------------


def test_anonymous_callers_are_not_authenticated(owned_job):
    """Session authentication sends no ``WWW-Authenticate`` header, so 403, not 401."""
    client = client_for(None)
    for method, path in every_route(owned_job.id):
        response = getattr(client, method)(path, BODY, format="json")
        assert response.status_code == 403, (method, path)
        assert error_code(response) == api_errors.NOT_AUTHENTICATED.code, (method, path)


def test_a_token_header_without_a_session_is_not_authenticated(owned_job):
    """PD-1: Token is not wired, so the header is ignored, not a ``500``."""
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Token 0123456789abcdef")
    for method, path in every_route(owned_job.id):
        response = getattr(client, method)(path, BODY, format="json")
        assert response.status_code == 403, (method, path)
        assert error_code(response) == api_errors.NOT_AUTHENTICATED.code, (method, path)


@pytest.mark.parametrize(("make", "code"), GATED.values(), ids=GATED.keys())
def test_gated_callers_are_refused_everywhere(make, code, owned_job):
    client = client_for(make())
    for method, path in every_route(owned_job.id):
        response = getattr(client, method)(path, BODY, format="json")
        assert response.status_code == 403, (method, path)
        assert error_code(response) == code, (method, path)
    assert PDFJob.objects.count() == 1


# --- own rows -----------------------------------------------------------------


@pytest.mark.parametrize("make", COLUMNS.values(), ids=COLUMNS.keys())
def test_every_column_renders_and_creates(make):
    client = client_for(make())
    render = client.post(RENDER, BODY, format="json")
    assert render.status_code == 200
    assert render["Content-Type"] == "application/pdf"
    assert client.post(JOBS, BODY, format="json").status_code == 202


@pytest.mark.parametrize("make", COLUMNS.values(), ids=COLUMNS.keys())
def test_every_column_reaches_its_own_jobs(make, broker):
    user = make()
    client = client_for(user)
    done = completed_job(client, broker)
    running = PDFJob.objects.get(
        pk=client.post(JOBS, {**BODY, "force_regenerate": True}, format="json").json()["id"]
    )

    listed = client.get(JOBS, {"entity_id": "case-1"}).json()
    assert {row["id"] for row in listed["results"]} == {str(done.id), str(running.id)}
    assert client.get(f"{JOBS}{done.id}/").status_code == 200
    assert client.get(f"{JOBS}{done.id}/download/").status_code == 200

    # Cancel needs a job that has not finished; delete needs one that has.
    refused = client.post(f"{JOBS}{done.id}/cancel/")
    assert (refused.status_code, error_code(refused)) == (409, errors.INVALID_TRANSITION.code)
    refused = client.delete(f"{JOBS}{running.id}/")
    assert (refused.status_code, error_code(refused)) == (409, errors.JOB_ACTIVE.code)
    assert client.post(f"{JOBS}{running.id}/cancel/").status_code == 200
    assert client.delete(f"{JOBS}{done.id}/").status_code == 200


@pytest.mark.parametrize("method", ["put", "patch"])
def test_jobs_are_never_edited(method, owned_job):
    client = client_for(owned_job.requested_by)
    response = getattr(client, method)(f"{JOBS}{owned_job.id}/", BODY, format="json")
    assert response.status_code == 405
    assert error_code(response) == api_errors.METHOD_NOT_ALLOWED.code


# --- another user's job -------------------------------------------------------


@pytest.mark.parametrize("make", INTRUDERS.values(), ids=INTRUDERS.keys())
def test_another_users_job_is_not_found(make, owned_job):
    client = client_for(make())
    for method, path in job_routes(owned_job.id):
        response = getattr(client, method)(path)
        assert response.status_code == 404, (method, path)
        assert error_code(response) == api_errors.NOT_FOUND.code, (method, path)
    # No filter widens the list, not even the owner's entity id.
    assert client.get(JOBS, {"entity_id": owned_job.entity_id}).json()["count"] == 0
    owned_job.refresh_from_db()
    assert owned_job.status == PDFJobStatus.COMPLETED
    assert owned_job.file_ids


def test_an_unknown_job_answers_like_another_users(owned_job):
    client = client_for(make_citizen())
    for (method, foreign), (_, unknown) in zip(
        job_routes(owned_job.id), job_routes("00000000-0000-0000-0000-000000000000"), strict=True
    ):
        assert (
            getattr(client, method)(foreign).json()["errors"]
            == (getattr(client, method)(unknown).json()["errors"])
        )


# --- templates on the API (PD-3) ----------------------------------------------


@pytest.mark.parametrize("path", [RENDER, JOBS], ids=["render", "create"])
def test_templates_off_the_api_are_refused(path):
    make_template("case-complaint")
    response = client_for(make_citizen()).post(
        path, {**BODY, "key": "case-complaint"}, format="json"
    )
    assert response.status_code == 403
    assert error_code(response) == errors.TEMPLATE_NOT_ON_API.code
    assert PDFJob.objects.count() == 0


@pytest.mark.parametrize("path", [RENDER, JOBS], ids=["render", "create"])
def test_unknown_templates_are_still_not_found(path):
    response = client_for(make_citizen()).post(path, {**BODY, "key": "missing"}, format="json")
    assert response.status_code == 404
    assert error_code(response) == errors.TEMPLATE_NOT_FOUND.code


def test_in_process_callers_are_not_limited_to_api_templates(broker):
    """The check is in the views: cases and applications render their own templates."""
    from apps.pdf.services import jobs

    make_template("case-complaint")
    assert jobs.render_sync("case-complaint", "kl", REQUEST_DATA).startswith(b"%PDF-")


# --- routes (PD-6) ------------------------------------------------------------


def test_no_format_suffix_routes(owned_job):
    client = client_for(owned_job.requested_by)
    assert client.get(f"{JOBS}{owned_job.id}/").status_code == 200
    for path in (f"{BASE}/jobs.json", f"{BASE}/jobs/{owned_job.id}.json"):
        assert client.get(path).status_code == 404, path


def test_visible_jobs_is_the_owners_only(owned_job):
    assert list(access.visible_jobs(owned_job.requested_by)) == [owned_job]
    assert not access.visible_jobs(make_citizen(is_superuser=True)).exists()
    assert not access.visible_jobs(None).exists()
