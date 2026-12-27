"""Models for the generic request and approval workflow.

This module is deliberately domain-agnostic: it knows about request types,
requests, their documents and their approval trail, and nothing about what
any particular request *means*. Consuming apps own their own models and
apply their side effects from a registered post-approval hook (see
``apps.dristi_requests.hooks``).
"""

from django.conf import settings
from django.db import models

from apps.core.models import BaseActivatableModel, BaseModel


def request_document_upload_to(instance, filename):
    """Return the storage path for an uploaded request document.

    No longer used by any model: document content is owned by ``apps.files``.
    Kept only because migration ``0001_initial`` references it, and a
    migration must stay importable for the history to load.
    """
    return f"request-documents/{instance.request_id}/{filename}"


class RequestType(BaseModel, BaseActivatableModel):
    """Configuration for a kind of request (schema, documents, approval steps)."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    schema = models.JSONField(default=dict, blank=True)
    min_documents = models.PositiveIntegerField(default=0)
    # Open types only (spec 0010 Access, RQ-4): a type another module raises
    # in-process, such as a registration, leaves it off.
    api_submittable = models.BooleanField(
        default=False,
        help_text="Whether users may raise, cancel and resubmit this type through the "
        "dristi-requests API. Leave off for types another module raises, such as registrations.",
    )

    class Meta:
        """Meta options."""

        ordering = ("code",)
        verbose_name = "Request Type"
        verbose_name_plural = "Request Types"

    def __str__(self):
        """Return the human-readable type code."""
        return self.code


class ApprovalStep(BaseModel):
    """Template rule describing who approves a given step of a request type."""

    request_type = models.ForeignKey(
        RequestType,
        on_delete=models.CASCADE,
        related_name="approval_steps",
    )
    order = models.PositiveIntegerField(default=0)
    approver_role = models.CharField(
        max_length=150,
        blank=True,
        help_text="Name of the auth group whose members can approve this step.",
    )
    approver_group = models.ForeignKey(
        "auth.Group",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="approval_steps",
    )
    court_action = models.CharField(
        max_length=100,
        blank=True,
        help_text="A court action that decides this step, e.g. requests.approve_registration "
        "(spec 0029 #10.2). Set it instead of a group: everyone allowed the action at the "
        "request's court establishment may decide.",
    )
    condition = models.JSONField(
        default=dict,
        blank=True,
        help_text="Declarative rule evaluated lazily against the request; empty means always.",
    )

    class Meta:
        """Meta options."""

        ordering = ("request_type", "order")
        unique_together = ("request_type", "order")
        verbose_name = "Approval Step"
        verbose_name_plural = "Approval Steps"

    def __str__(self):
        """Return a readable identifier for the step."""
        return f"{self.request_type.code} step {self.order}"

    def clean(self):
        """Route the step one way: by a court action, or by a group (spec 0010 Access, RQ-3).

        A court action replaces the group, which is cleared. The admin also
        refuses to switch a step to an action no employee holds yet
        (``admin.ApprovalStepForm``); seeding does not, so a deployment's seed
        loads before its court roles are assigned.
        """
        from django.core.exceptions import ValidationError

        from .court_actions import DECISION_ACTIONS

        super().clean()
        if not self.court_action:
            return
        if self.court_action not in DECISION_ACTIONS:
            raise ValidationError(
                {
                    "court_action": f"{self.court_action!r} is not an action that decides "
                    f"requests. Use one of: {', '.join(sorted(DECISION_ACTIONS))}."
                }
            )
        self.approver_role = ""
        self.approver_group = None


class Request(BaseModel):
    """A request raised by a user, routed through approval steps."""

    class Status(models.TextChoices):
        """Lifecycle states of a request."""

        DRAFT = "draft", "Draft"
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    OPEN_STATUSES = (Status.DRAFT, Status.PENDING)

    # Human-readable, e.g. KL-REQ-00001 (spec 0010 section 1.1).
    request_number = models.CharField(max_length=32, unique=True, editable=False)
    request_type = models.ForeignKey(
        RequestType,
        on_delete=models.PROTECT,
        related_name="requests",
    )
    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="requests",
    )
    data = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    version = models.PositiveIntegerField(default=1)
    current_step = models.PositiveIntegerField(default=0)

    class Meta:
        """Meta options."""

        ordering = ("-created_at",)
        verbose_name = "Request"
        verbose_name_plural = "Requests"

    def __str__(self):
        """Return a readable identifier for the request."""
        return self.request_number or str(self.pk)

    @property
    def current_approval(self):
        """Return the pending approval for the current round, if any."""
        return self.approvals.filter(
            version=self.version,
            status=RequestApproval.Status.PENDING,
        ).first()

    def is_open(self):
        """Return ``True`` when the request can still move through approval."""
        return self.status in self.OPEN_STATUSES


class RequestNumberSequence(BaseModel):
    """The last request number handed out for one prefix, e.g. ``KL-REQ``.

    Bumped with an atomic ``UPDATE`` inside the creating transaction
    (``apps.dristi_requests.numbering``), so concurrent creations never draw
    the same number; ``Request.request_number`` being unique is the backstop.
    """

    prefix = models.CharField(max_length=16, unique=True)
    value = models.PositiveIntegerField(default=0)

    def __str__(self):
        """Return the prefix and the last number handed out."""
        return f"{self.prefix}: {self.value}"


class RequestDocument(BaseModel):
    """Attaches a stored file to a request.

    The content and its metadata (name, type, size, uploader, upload time)
    are owned by ``apps.files`` and referenced by ``file_id`` (spec 0014);
    this row only records which request a file supports. ``PROTECT`` keeps
    ``files.services.delete_file`` from removing a document a request still
    relies on.
    """

    request = models.ForeignKey(
        Request,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    file = models.ForeignKey(
        "files.File",
        on_delete=models.PROTECT,
        related_name="request_documents",
    )

    class Meta:
        """Meta options."""

        # Upload order: the first document is the primary one hooks read.
        ordering = ("created_at",)
        verbose_name = "Request Document"
        verbose_name_plural = "Request Documents"

    def __str__(self):
        """Return the stored file name."""
        return self.filename or str(self.pk)

    @property
    def filename(self):
        """Return the original file name recorded by ``apps.files``."""
        return self.file.file_name if self.file_id else ""


class RequestApproval(BaseModel):
    """Per-request instance of an approval step: who was asked, what they decided."""

    class Status(models.TextChoices):
        """Decision states of an approval."""

        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        SKIPPED = "skipped", "Skipped"

    DECISIONS = (Status.APPROVED, Status.REJECTED)

    request = models.ForeignKey(
        Request,
        on_delete=models.CASCADE,
        related_name="approvals",
    )
    step = models.ForeignKey(
        ApprovalStep,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approvals",
    )
    step_order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    approver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="request_approvals",
    )
    # Set on a step routed by a court action (spec 0010 Access): the approval
    # waits, with no approver, for anyone allowed the action at this
    # establishment, and ``approver`` records who decided. Both are copied
    # from the step and the request when the approval opens, so editing the
    # step later does not change who may decide an approval already waiting.
    # With ``establishment_id`` set it is a court-action approval; without, a
    # group approval, decided by its assigned ``approver`` only.
    court_action = models.CharField(
        max_length=100,
        blank=True,
        help_text="The step's court action when this approval opened; empty for a named approver.",
    )
    establishment_id = models.UUIDField(
        null=True,
        blank=True,
        db_index=True,
        help_text="The court establishment whose staff decide this approval; "
        "empty when a named approver does.",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    comments = models.TextField(blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        """Meta options."""

        ordering = ("request", "version", "step_order")
        unique_together = ("request", "version", "step_order")
        verbose_name = "Request Approval"
        verbose_name_plural = "Request Approvals"

    def __str__(self):
        """Return a readable identifier for the approval."""
        return f"{self.request_id} v{self.version} step {self.step_order} ({self.status})"
