"""The access table of spec 0010 (Access), row by row (spec 0040 #10).

A request belongs to its requester, so the four party columns and the Clerk
column state one rule and are exercised as citizen roles. The Court column is
an employee holding the Account approver actions at the establishment, or the
assigned approver of a group approval.
"""

import ast
import json
import logging
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.models import Group
from django.urls import reverse

import apps.dristi_requests
from apps.dristi_requests import court_actions, services
from apps.dristi_requests.checks import check_court_action_holders
from apps.dristi_requests.models import ApprovalStep, Request, RequestApproval, RequestType
from apps.dristi_requests.tests.court import make_registration_approver, registration_establishment
from apps.organizations.models import RoleAssignment
from apps.organizations.tests.court_factories import make_establishment
from apps.users.models import AdvocateProfile, ApprovalStatus, RegistrationStatus, Role

from .integration.conftest import error_codes, submit

pytestmark = pytest.mark.django_db

APPROVE = court_actions.APPROVE_REGISTRATION
REJECT = court_actions.REJECT_REGISTRATION
CITIZEN_ROLES = [Role.LITIGANT, Role.POWER_OF_ATTORNEY, Role.ADVOCATE, Role.CLERK]


# -- fixtures --------------------------------------------------------------------------------


@pytest.fixture
def establishment():
    """The court establishment the ROUTING rule names."""
    return registration_establishment()


@pytest.fixture
def holder(establishment):
    """An Account approver: an employee holding both decisions at the establishment."""
    return make_registration_approver(establishment=establishment)


@pytest.fixture
def registration_type():
    """The seeded advocate registration: a closed type routed by the court action."""
    return RequestType.objects.get(code="ADVOCATE_REGISTRATION")


@pytest.fixture
def court_closed_type(db):
    """A closed type routed by the court action, like a registration but with no users hooks."""
    request_type = RequestType.objects.create(
        code="COURT_CLOSED",
        name="Court-decided closed request",
        schema={"type": "object", "properties": {"reason": {"type": "string"}}},
    )
    ApprovalStep.objects.create(request_type=request_type, order=0, court_action=APPROVE.code)
    return request_type


@pytest.fixture
def registration(holder, court_closed_type, make_user):
    """A closed request raised in-process, as ``apps.users`` raises one, waiting at the court."""
    return services.create_request(
        request_type=court_closed_type,
        requester=make_user("advocate@example.com", role=Role.ADVOCATE),
        data={"reason": "Register me"},
    )


@pytest.fixture
def group_type():
    """A closed type routed by a group, as a deployment that has not switched has (RQ-3)."""
    request_type = RequestType.objects.create(
        code="GROUP_REGISTRATION",
        name="Group-routed registration",
        schema={"type": "object", "properties": {"reason": {"type": "string"}}},
    )
    group, _ = Group.objects.get_or_create(name="GROUP_APPROVERS")
    ApprovalStep.objects.create(
        request_type=request_type, order=0, approver_role=group.name, approver_group=group
    )
    return request_type


@pytest.fixture
def group_approver(make_user):
    """The one member of the group step's group."""
    return make_user("group-approver@example.com", groups=["GROUP_APPROVERS"])


def detail(client, request_id):
    return client.get(reverse("request-detail", args=[request_id]))


def queue(client, **params):
    response = client.get(reverse("request-approval-list"), params)
    assert response.status_code == 200, response.content
    return [row["id"] for row in response.json()["results"]]


def decide(client, approval_id, decision, comments="Checked."):
    return client.post(
        reverse("request-approval-decide", args=[approval_id]),
        {"decision": decision, "comments": comments},
        format="json",
    )


def download(client, document):
    return client.get(reverse("request-document-download", args=[document.request_id, document.pk]))


# -- default gates (RQ-1) --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"registration_status": RegistrationStatus.PENDING_PROFILE}, "E01006"),
        ({"terms_version_accepted": settings.CURRENT_TERMS_VERSION - 1}, "E01007"),
    ],
)
def test_every_endpoint_runs_the_default_gates(auth_client, make_user, overrides, code):
    """No ``IsAuthenticated`` override: an unfinished or out-of-date account is refused."""
    client = auth_client(make_user("gated@example.com", **overrides))

    for url in (
        reverse("request-list"),
        reverse("request-type-list"),
        reverse("request-approval-list"),
    ):
        response = client.get(url)
        assert response.status_code == 403, url
        assert error_codes(response) == {None: [code]}, url


def test_an_approver_owing_the_terms_is_refused_their_queue(auth_client, make_user):
    """A group approver who never accepted the current terms is locked out until they do."""
    approver = make_user("old-terms@example.com", terms_version_accepted=None)
    assert auth_client(approver).get(reverse("request-approval-list")).status_code == 403


def test_a_registrant_awaiting_approval_never_reaches_the_module(auth_client, make_user):
    """Default gate 3 (``REG-24``): they see their registration through 0005 instead."""
    advocate = make_user("pending@example.com", role=Role.ADVOCATE)
    AdvocateProfile.objects.create(
        user=advocate, bar_registration_id="KER/9/2020", approval_status=ApprovalStatus.PENDING
    )
    assert auth_client(advocate).get(reverse("request-list")).status_code == 403


# -- read request types ----------------------------------------------------------------------


@pytest.mark.parametrize("role", [*CITIZEN_ROLES, None])
def test_any_user_reads_the_request_types(auth_client, make_user, holder, role):
    user = holder if role is None else make_user(f"{role}@example.com", role=role)
    client = auth_client(user)

    listed = client.get(reverse("request-type-list"))
    assert listed.status_code == 200
    rows = {row["code"]: row for row in listed.json()["results"]}
    assert rows["ADVOCATE_REGISTRATION"]["api_submittable"] is False
    assert rows["CLERK_REGISTRATION"]["api_submittable"] is False

    inactive = RequestType.objects.create(code="RETIRED", name="Retired", is_active=False)
    response = client.get(reverse("request-type-detail", args=[inactive.pk]))
    assert response.status_code == 404
    assert error_codes(response) == {None: ["E00105"]}


# -- submit a request (RQ-4) -----------------------------------------------------------------


@pytest.mark.parametrize("role", CITIZEN_ROLES)
def test_a_citizen_submits_an_open_type(auth_client, make_user, approver_one, simple_type, role):
    response = submit(
        auth_client(make_user("citizen@example.com", role=role)), simple_type, {"reason": "x"}
    )

    assert response.status_code == 201, response.content
    assert response.json()["allowed_actions"] == ["cancel"]


@pytest.mark.parametrize("code", ["ADVOCATE_REGISTRATION", "CLERK_REGISTRATION"])
def test_a_citizen_cannot_raise_a_registration_here(auth_client, make_user, holder, code):
    """A registration raised here would skip ``apps.users`` and accept the caller's profile."""
    request_type = RequestType.objects.get(code=code)
    data = (
        {"name": "Asha", "bar_registration_id": "KER/2/2020"}
        if code == "ADVOCATE_REGISTRATION"
        else {"name": "Ravi", "clerk_registration_number": "CLK/2/2020"}
    )
    client = auth_client(make_user("raiser@example.com", role=Role.ADVOCATE))

    response = client.post(
        reverse("request-list"),
        {"request_type": code, "attributes": json.dumps(data)},
        format="multipart",
    )

    assert response.status_code == 403
    assert error_codes(response) == {None: ["E02010"]}
    assert not Request.objects.filter(request_type=request_type).exists()


def test_a_court_account_raises_no_request(auth_client, holder, approver_one, simple_type):
    """Court staff have no citizen role: even an open type is refused (A-9)."""
    response = submit(auth_client(holder), simple_type, {"reason": "x"})

    assert response.status_code == 403
    assert error_codes(response) == {None: ["E02010"]}
    assert not Request.objects.exists()


def test_a_newly_migrated_type_is_closed_until_ticked(
    auth_client, requester, approver_one, simple_type
):
    """A type left ``api_submittable = false`` fails closed (RQ-4 rollout)."""
    RequestType.objects.filter(pk=simple_type.pk).update(api_submittable=False)

    response = submit(auth_client(requester), simple_type, {"reason": "x"})

    assert response.status_code == 403
    assert error_codes(response) == {None: ["E02010"]}


# -- read own requests -----------------------------------------------------------------------


def test_only_the_requester_reads_a_request(
    auth_client, requester, approver_one, outsider, holder, simple_type, make_user
):
    request = services.create_request(
        request_type=simple_type, requester=requester, data={"reason": "x"}
    )
    staff = make_user("staff@example.com", is_staff=True, is_superuser=True)

    assert detail(auth_client(requester), request.pk).status_code == 200
    assert (
        auth_client(requester).get(reverse("request-approvals", args=[request.pk])).status_code
        == 200
    )
    for user in (approver_one, outsider, holder, staff):
        client = auth_client(user)
        response = detail(client, request.pk)
        assert response.status_code == 404
        assert error_codes(response) == {None: ["E00105"]}
        assert client.get(reverse("request-approvals", args=[request.pk])).status_code == 404
        listed = client.get(reverse("request-list"), {"request_number": request.request_number})
        assert listed.json()["results"] == []


# -- cancel or resubmit ----------------------------------------------------------------------


def test_the_requester_cancels_and_resubmits_an_open_type(
    auth_client, requester, approver_one, simple_type
):
    request = services.create_request(
        request_type=simple_type, requester=requester, data={"reason": "x"}
    )
    services.decide(request.current_approval, "rejected", approver_one, "No.")
    client = auth_client(requester)

    assert detail(client, request.pk).json()["allowed_actions"] == ["cancel", "resubmit"]
    resubmitted = client.post(reverse("request-resubmit", args=[request.pk]))
    assert resubmitted.status_code == 200
    assert resubmitted.json()["allowed_actions"] == ["cancel"]
    cancelled = client.post(reverse("request-cancel", args=[request.pk]))
    assert cancelled.status_code == 200
    assert cancelled.json()["allowed_actions"] == []


def test_a_registration_is_cancelled_and_resubmitted_through_0005_only(
    auth_client, registration, holder
):
    """Closed type: ``403 E02010`` here; ``apps.users`` resubmits it in-process.

    (A real rejected registrant is stopped earlier by default gate 3.)
    """
    approval = registration.current_approval
    services.decide(approval, "rejected", holder, "Unreadable ID card.")
    client = auth_client(registration.requester)

    assert detail(client, registration.pk).json()["allowed_actions"] == []
    for name in ("request-resubmit", "request-cancel"):
        response = client.post(reverse(name, args=[registration.pk]))
        assert response.status_code == 403, name
        assert error_codes(response) == {None: ["E02010"]}
    registration.refresh_from_db()
    assert registration.status == Request.Status.REJECTED

    services.resubmit(registration, actor=registration.requester)
    registration.refresh_from_db()
    assert registration.status == Request.Status.PENDING


def test_nobody_else_cancels_or_resubmits(
    auth_client, requester, outsider, approver_one, simple_type
):
    request = services.create_request(
        request_type=simple_type, requester=requester, data={"reason": "x"}
    )
    for name in ("request-resubmit", "request-cancel"):
        for user in (outsider, approver_one):
            response = auth_client(user).post(reverse(name, args=[request.pk]))
            assert response.status_code == 404
            assert error_codes(response) == {None: ["E00105"]}


# -- approval queue and history --------------------------------------------------------------


@pytest.mark.parametrize("role", CITIZEN_ROLES)
def test_a_citizen_has_an_empty_queue(auth_client, make_user, registration, role):
    client = auth_client(make_user("citizen@example.com", role=role))
    approval = registration.current_approval

    assert queue(client) == []
    response = client.get(reverse("request-approval-detail", args=[approval.pk]))
    assert response.status_code == 404
    assert error_codes(response) == {None: ["E00105"]}


def test_every_holder_sees_a_court_approval_and_one_action_is_enough(
    auth_client, establishment, registration
):
    approval = registration.current_approval
    approve_only = make_registration_approver(establishment=establishment, actions=[APPROVE])
    reject_only = make_registration_approver(establishment=establishment, actions=[REJECT])

    for user, allowed in ((approve_only, ["approve"]), (reject_only, ["reject"])):
        client = auth_client(user)
        assert queue(client) == [str(approval.pk)]
        body = client.get(reverse("request-approval-detail", args=[approval.pk])).json()
        assert body["allowed_actions"] == allowed


def test_court_staff_without_the_actions_see_no_registration(
    auth_client, establishment, registration
):
    """Court cell, not ``R``: other establishment actions show no registration (``RLE-06``)."""
    from apps.scrutiny import court_actions as scrutiny_actions

    officer = make_registration_approver(
        establishment=establishment, actions=[scrutiny_actions.FLAG]
    )
    elsewhere = make_registration_approver(establishment=make_establishment("ELSEWHERE"))
    document_less = registration.current_approval

    for user in (officer, elsewhere):
        client = auth_client(user)
        assert queue(client) == []
        assert (
            client.get(reverse("request-approval-detail", args=[document_less.pk])).status_code
            == 404
        )


def test_history_is_own_decisions_only(auth_client, establishment, registration, holder):
    other = make_registration_approver(establishment=establishment)
    approval = registration.current_approval

    assert decide(auth_client(holder), approval.pk, "approved").status_code == 200

    assert queue(auth_client(holder), status="approved") == [str(approval.pk)]
    assert queue(auth_client(other), status="approved") == []
    assert queue(auth_client(other)) == []


# -- approve and reject ----------------------------------------------------------------------


def test_holding_one_action_allows_only_that_decision(auth_client, establishment, registration):
    approval = registration.current_approval
    approve_only = make_registration_approver(establishment=establishment, actions=[APPROVE])

    response = decide(auth_client(approve_only), approval.pk, "rejected", "No.")

    assert response.status_code == 403
    assert error_codes(response) == {None: ["E02009"]}


def test_a_rejection_needs_a_reason(auth_client, registration, holder):
    response = decide(auth_client(holder), registration.current_approval.pk, "rejected", "  ")

    assert response.status_code == 400
    assert error_codes(response) == {"comments": ["E00002"]}


def test_only_the_assigned_approver_sees_and_decides_a_group_approval(
    auth_client, group_type, group_approver, make_user, holder
):
    request = services.create_request(
        request_type=group_type, requester=make_user("r@example.com"), data={"reason": "x"}
    )
    approval = request.current_approval
    assert approval.approver == group_approver
    assert approval.establishment_id is None
    other_member = make_user("member2@example.com", groups=["GROUP_APPROVERS"])

    for user in (other_member, holder):
        client = auth_client(user)
        assert queue(client) == []
        response = decide(client, approval.pk, "approved")
        assert response.status_code == 404
        assert error_codes(response) == {None: ["E00105"]}

    client = auth_client(group_approver)
    assert queue(client) == [str(approval.pk)]
    body = client.get(reverse("request-approval-detail", args=[approval.pk])).json()
    assert body["allowed_actions"] == ["approve", "reject"]
    assert decide(client, approval.pk, "approved").status_code == 200


def test_a_group_approval_survives_its_step_switching_to_a_court_action(
    auth_client, group_type, group_approver, make_user, holder, establishment
):
    """RQ-3: the pending approval stays a group approval; the next round uses the action."""
    request = services.create_request(
        request_type=group_type, requester=make_user("r@example.com"), data={"reason": "x"}
    )
    approval = request.current_approval
    group_type.approval_steps.update(
        court_action=APPROVE.code, approver_role="", approver_group=None
    )

    assert queue(auth_client(holder)) == []
    assert decide(auth_client(holder), approval.pk, "approved").status_code == 404
    rejected = decide(auth_client(group_approver), approval.pk, "rejected", "Blurred.")
    assert rejected.status_code == 200

    services.resubmit(request, actor=request.requester)
    reopened = Request.objects.get(pk=request.pk).current_approval
    assert reopened.approver is None
    assert reopened.establishment_id == establishment.pk
    assert queue(auth_client(holder)) == [str(reopened.pk)]
    assert queue(auth_client(group_approver)) == []


# -- download a document ---------------------------------------------------------------------


def test_documents_reach_only_the_requester_and_who_sees_an_approval(
    auth_client, holder, registration_type, make_user, stored_file, establishment
):
    advocate = make_user("advocate@example.com", role=Role.ADVOCATE)
    request = services.create_request(
        request_type=registration_type,
        requester=advocate,
        data={"name": "Asha", "bar_registration_id": "KER/3/2020"},
        file_ids=[stored_file(advocate).pk],
    )
    document = request.documents.get()
    staff = make_user("staff@example.com", is_staff=True, is_superuser=True)
    elsewhere = make_registration_approver(establishment=make_establishment("ELSEWHERE"))

    assert download(auth_client(advocate), document).status_code == 200
    assert download(auth_client(holder), document).status_code == 200
    for user in (staff, elsewhere, make_user("outsider@example.com")):
        response = download(auth_client(user), document)
        assert response.status_code == 404
        assert error_codes(response) == {None: ["E00105"]}


def test_a_group_approvals_assigned_approver_downloads_its_documents(
    auth_client, group_type, group_approver, make_user, stored_file
):
    requester = make_user("r@example.com")
    request = services.create_request(
        request_type=group_type,
        requester=requester,
        data={"reason": "x"},
        file_ids=[stored_file(requester).pk],
    )
    document = request.documents.get()
    other_member = make_user("member2@example.com", groups=["GROUP_APPROVERS"])

    assert download(auth_client(group_approver), document).status_code == 200
    assert download(auth_client(other_member), document).status_code == 404


# -- a registration is never lost to routing (RQ-7) ------------------------------------------


@pytest.fixture
def closed_two_step(db):
    """A closed type whose second step names an empty group."""
    request_type = RequestType.objects.create(code="CLOSED_TWO", name="Closed two step")
    ApprovalStep.objects.create(request_type=request_type, order=0, approver_role="LEVEL_ONE")
    ApprovalStep.objects.create(request_type=request_type, order=1, approver_role="EMPTY_GROUP")
    return request_type


def assert_unrouted(request):
    request.refresh_from_db()
    assert request.status == Request.Status.PENDING
    assert request.current_approval is None
    assert list(services.unrouted_requests()) == [request]


def test_a_closed_type_is_created_unrouted_when_nobody_can_decide(
    registration_type, make_user, establishment, caplog
):
    """``submit_request``: no holder, yet the registration is saved, not refused or approved."""
    with caplog.at_level(logging.WARNING):
        request = services.create_request(
            request_type=registration_type,
            requester=make_user("advocate@example.com", role=Role.ADVOCATE),
            data={"name": "Asha", "bar_registration_id": "KER/4/2020"},
        )

    assert_unrouted(request)
    assert "event=REQUEST_UNROUTED" in caplog.text


def test_a_closed_resubmission_waits_unrouted(group_type, group_approver, make_user):
    """``resubmit``: the group emptied after the rejection."""
    request = services.create_request(
        request_type=group_type, requester=make_user("r@example.com"), data={"reason": "x"}
    )
    services.decide(request.current_approval, "rejected", group_approver, "No.")
    group_approver.groups.clear()

    services.resubmit(request, actor=request.requester)

    assert_unrouted(request)


def test_a_closed_types_next_step_waits_unrouted(closed_two_step, approver_one, make_user):
    """``decide``: approving step 0 does not approve the request when step 1 has nobody."""
    request = services.create_request(
        request_type=closed_two_step, requester=make_user("r@example.com"), data={}
    )

    services.decide(request.current_approval, "approved", approver_one)

    assert_unrouted(request)
    assert request.approvals.get(step_order=0).status == RequestApproval.Status.APPROVED


def test_an_open_types_unroutable_next_step_is_still_a_409(
    auth_client, two_step_type, approver_one, make_user
):
    request = services.create_request(
        request_type=two_step_type, requester=make_user("r@example.com"), data={}
    )
    approval = request.current_approval

    response = decide(auth_client(approver_one), approval.pk, "approved")

    assert response.status_code == 409
    assert error_codes(response) == {None: ["E02003"]}
    approval.refresh_from_db()
    assert approval.status == RequestApproval.Status.PENDING


def test_the_cron_routes_the_backlog_once_an_approver_exists(
    closed_two_step, approver_one, make_user, caplog
):
    request = services.create_request(
        request_type=closed_two_step, requester=make_user("r@example.com"), data={}
    )
    services.decide(request.current_approval, "approved", approver_one)

    with caplog.at_level(logging.ERROR):
        assert services.route_unrouted_requests() == 0
    assert "event=REQUESTS_UNROUTED count=1" in caplog.text

    second = make_user("second@example.com", groups=["EMPTY_GROUP"])
    assert services.route_unrouted_requests() == 1
    request.refresh_from_db()
    assert request.current_approval.approver == second
    assert request.current_step == 1
    assert services.route_unrouted_requests() == 0


def test_the_cron_never_approves_a_request_with_no_step_left(
    closed_two_step, approver_one, make_user, caplog
):
    request = services.create_request(
        request_type=closed_two_step, requester=make_user("r@example.com"), data={}
    )
    services.decide(request.current_approval, "approved", approver_one)
    closed_two_step.approval_steps.filter(order=1).delete()

    with caplog.at_level(logging.ERROR):
        assert services.route_unrouted_requests() == 0

    assert "event=REQUEST_UNROUTED_NO_STEP" in caplog.text
    assert_unrouted(request)


def test_the_cron_actor_is_scheduled(make_user):
    from apps.dristi_requests.tasks import route_unrouted_requests

    assert route_unrouted_requests.options.get("max_retries") == 0
    assert route_unrouted_requests() == 0


# -- system check W001 -----------------------------------------------------------------------


def test_w001_warns_while_no_one_holds_a_routed_action(establishment):
    warnings = check_court_action_holders(None, databases=["default"])

    flagged = {warning.obj.request_type.code for warning in warnings}
    assert {"ADVOCATE_REGISTRATION", "CLERK_REGISTRATION"} <= flagged
    assert {warning.id for warning in warnings} == {"dristi_requests.W001"}

    holder = make_registration_approver(establishment=establishment)
    assert check_court_action_holders(None, databases=["default"]) == []

    RoleAssignment.objects.filter(user=holder).update(is_active=False)
    assert check_court_action_holders(None, databases=["default"])


def test_w001_runs_only_with_the_database():
    assert check_court_action_holders(None) == []


# -- no admin flags or groups for access (spec 0040 #10 isolation) ---------------------------

PACKAGE_ROOT = Path(apps.dristi_requests.__file__).parent
FORBIDDEN = {"is_staff", "is_superuser", "groups"}
# Routing a group step (spec 0010 Group steps), until Q-8 and Q-10 are answered.
TEMPORARY_EXCEPTIONS = {("services.py", "candidate_approvers")}


def _offenders(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []

    def visit(node, function):
        for child in ast.iter_child_nodes(node):
            name = (
                child.name
                if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef)
                else function
            )
            names = []
            if isinstance(child, ast.Attribute):
                names.append(child.attr)
            elif isinstance(child, ast.keyword) and child.arg:
                names.append(child.arg.split("__")[0])
            if any(n in FORBIDDEN for n in names) and (path.name, name) not in TEMPORARY_EXCEPTIONS:
                found.append(f"{path.name}:{child.lineno if hasattr(child, 'lineno') else '?'}")
            visit(child, name)

    visit(tree, None)
    return found


def test_no_access_rule_reads_admin_flags_or_groups():
    modules = [
        path
        for path in PACKAGE_ROOT.rglob("*.py")
        if not {"tests", "migrations"} & set(path.relative_to(PACKAGE_ROOT).parts)
    ]
    assert PACKAGE_ROOT / "access.py" in modules
    offenders = [offender for path in modules for offender in _offenders(path)]
    assert offenders == []


def test_the_isolation_detector_catches_each_spelling(tmp_path):
    path = tmp_path / "views.py"
    path.write_text(
        "def f(user, qs):\n"
        "    a = user.is_staff\n"
        "    b = user.is_superuser\n"
        "    c = user.groups.all()\n"
        "    return qs.filter(groups__name='X')\n",
        encoding="utf-8",
    )
    assert len(_offenders(path)) == 4
