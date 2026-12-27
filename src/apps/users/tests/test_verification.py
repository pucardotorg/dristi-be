"""Registration verification: queued after registration, raised in the background."""

import dramatiq
from django.test import override_settings
from django.urls import reverse
from rest_framework import status

from apps.core.models import Configuration
from apps.dristi_requests.models import Request, RequestApproval
from apps.dristi_requests.services import decide, route_unrouted_requests
from apps.dristi_requests.tests.court import (
    make_registration_approver,
    registration_establishment,
)
from apps.files.models import File
from apps.organizations.models import RoleAssignment
from apps.users.models import (
    AdvocateProfile,
    ApprovalStatus,
    User,
)
from apps.users.tasks import request_registration_verification
from apps.users.verification import (
    ADVOCATE_REGISTRATION,
    CLERK_REGISTRATION,
    verification_request_of,
)

from .base import MOBILE, OTPTestCase
from .test_api import IN_MEMORY_FILES, PASSWORD, pdf_upload

APPROVER_MOBILE = "+919800000001"


@override_settings(STORAGES=IN_MEMORY_FILES)
class RegistrationVerificationTests(OTPTestCase):
    """POST /advocates and /clerks raise a verification request asynchronously."""

    def setUp(self):
        """Log in an account at PENDING_PROFILE, and give the court an Account approver."""
        super().setUp()
        # Registrations are decided by court staff allowed the Account approver
        # actions at the establishment (spec 0029 #10.2).
        self.approver = make_registration_approver(APPROVER_MOBILE)
        Configuration.objects.create(
            config_set="tenant", config_key="state_code", config_value="KL"
        )

        self.create_account()
        self.user = User.objects.get(mobile_number=MOBILE)

        self.broker = dramatiq.get_broker()
        self.broker.flush_all()

    def body(self, **extra):
        """Return the common part of a registration body."""
        return {"name": "Asha Menon", "password": PASSWORD, "terms_accepted": True, **extra}

    def register_advocate(self):
        """Register as an advocate with a bar ID, running on-commit callbacks."""
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("advocate-create"),
                self.body(
                    **{"profile.bar_registration_id": "KER/1234/2019"},
                    bar_id_document=pdf_upload(),
                ),
                format="multipart",
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response

    def queued(self):
        """Return the messages waiting on the actor's queue in the stub broker."""
        queue = self.broker.queues[request_registration_verification.queue_name]
        return [dramatiq.Message.decode(data) for data in list(queue.queue)]

    def test_advocate_registration_queues_verification(self):
        """The message carries the user and the bar ID already stored."""
        self.register_advocate()

        (message,) = self.queued()
        self.assertEqual(message.actor_name, request_registration_verification.actor_name)
        self.assertEqual(message.args, (str(self.user.pk), str(File.objects.get().pk)))
        # Queued, not run: nothing is raised during the request itself.
        self.assertFalse(Request.objects.exists())

    def run_queued_verification(self):
        """Run the queued message's actor in-process."""
        (message,) = self.queued()
        request_registration_verification(*message.args)

    def test_actor_raises_the_request_with_the_stored_bar_id(self):
        """The request links the registration's file rather than uploading again."""
        self.register_advocate()
        self.run_queued_verification()

        request = Request.objects.get()
        self.assertEqual(request.request_type.code, ADVOCATE_REGISTRATION)
        self.assertEqual(request.requester, self.user)
        self.assertEqual(request.status, Request.Status.PENDING)
        self.assertEqual(
            request.data, {"name": "Asha Menon", "bar_registration_id": "KER/1234/2019"}
        )
        self.assertEqual(
            list(request.documents.values_list("file_id", flat=True)),
            [File.objects.get().pk],
        )
        self.assertEqual(File.objects.count(), 1)
        # It waits at the establishment for any Account approver (REG-23a).
        approval = request.current_approval
        self.assertIsNone(approval.approver)
        self.assertEqual(approval.court_action, "requests.approve_registration")
        self.assertEqual(approval.establishment_id, registration_establishment().pk)

    def test_actor_is_idempotent(self):
        """A redelivered message does not raise a second request."""
        self.register_advocate()
        self.run_queued_verification()
        self.run_queued_verification()
        self.assertEqual(Request.objects.count(), 1)

    def test_clerk_request_carries_the_bar_id(self):
        """A clerk's request links the bar ID stored at registration."""
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                reverse("clerk-create"),
                self.body(
                    **{"profile.clerk_registration_number": "CLK/99/2020"},
                    bar_id_document=pdf_upload(),
                ),
                format="multipart",
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.run_queued_verification()

        request = Request.objects.get()
        self.assertEqual(request.request_type.code, CLERK_REGISTRATION)
        self.assertEqual(
            list(request.documents.values_list("file_id", flat=True)),
            [File.objects.get().pk],
        )

    def test_no_approver_leaves_the_request_unrouted_not_dropped(self):
        """With no approver to route to, the request is still raised (spec 0010 RQ-7).

        It waits pending with no approval, so the registration is never lost
        to retries running out; ``route_unrouted_requests`` opens the step
        once an approver exists, and never approves it on its own.
        """
        self.register_advocate()
        RoleAssignment.objects.filter(user=self.approver).update(is_active=False)

        self.run_queued_verification()

        request = Request.objects.get()
        self.assertEqual(request.status, Request.Status.PENDING)
        self.assertIsNone(request.current_approval)
        self.assertEqual(verification_request_of(User.objects.get(pk=self.user.pk)), request)
        self.assertEqual(File.objects.count(), 1)
        self.assertEqual(
            AdvocateProfile.objects.get(user=self.user).approval_status, ApprovalStatus.PENDING
        )

        RoleAssignment.objects.filter(user=self.approver).update(is_active=True)
        self.assertEqual(route_unrouted_requests(), 1)
        approval = Request.objects.get().current_approval
        self.assertIsNone(approval.approver)
        self.assertEqual(approval.establishment_id, registration_establishment().pk)

    def test_approval_accepts_the_advocate(self):
        """Approving the request is what moves the profile to ACCEPTED."""
        self.register_advocate()
        self.run_queued_verification()

        approval = Request.objects.get().current_approval
        decide(approval, RequestApproval.Status.APPROVED, self.approver)

        profile = AdvocateProfile.objects.get(user=self.user)
        self.assertEqual(profile.approval_status, ApprovalStatus.ACCEPTED)
        # Attributed to the approver, not left on the registrant.
        self.assertEqual(profile.updated_by, self.approver)
