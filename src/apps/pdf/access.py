"""Who may reach a PDF job or template through the API (spec 0016 "Access").

The one place the PDF module decides access (spec 0040 A-8). Views and
services call it, and ``PDFJobSerializer.allowed_actions`` is built from the
same checks, so the front end never works out on its own who may act.

* A job belongs to the user who requested it (``PDFJob.requested_by``), not to
  a case: ``entity_id`` is a free label and grants nothing. Every job endpoint
  reaches only the caller's own jobs, with no staff override (A-10).
* ``POST pdf/render/`` and ``POST pdf/jobs/`` accept only templates opened to
  the API (``PDFTemplate.api_enabled``, PD-3). In-process callers
  (``render_sync``, ``create_job``) are not limited: they render from their own
  data after their own checks.
"""

from __future__ import annotations

from django.db.models import Exists, OuterRef

from .exceptions import PDFError, PDFTemplateNotFound
from .models import CANCELLABLE_JOB_STATUSES, PDFJob, PDFJobRecord, PDFTemplate

DOWNLOAD = "download"
CANCEL = "cancel"
DELETE = "delete"


class PDFTemplateNotOnAPI(PDFError):  # noqa: N818
    """The template exists but is not opened to the API (PD-3)."""

    code = "PDF_TEMPLATE_NOT_ON_API"
    default_message = "This template cannot be generated through the API."


def visible_jobs(user):
    """Return the jobs ``user`` may see and act on: their own.

    Anonymous users see nothing, and a job created in-process with no user is
    reachable by nobody through the API.
    """
    if user is None or not getattr(user, "is_authenticated", False):
        return PDFJob.objects.none()
    return PDFJob.objects.filter(requested_by=user)


def with_document_flag(queryset):
    """Annotate whether any bulk chunk holds a document, for ``allowed_actions``."""
    chunk_documents = PDFJobRecord.objects.filter(job=OuterRef("pk")).exclude(file_id="")
    return queryset.annotate(has_chunk_document=Exists(chunk_documents))


def require_api_template(key: str) -> PDFTemplate:
    """Return the active template for ``key`` if the API may generate it.

    Raises ``PDFTemplateNotFound`` (``404 E04001``) when no active template with
    an active version has that key, the answer the service itself gives, and
    ``PDFTemplateNotOnAPI`` (``403 E04012``) when it exists but is not
    ``api_enabled``. A template's key is configuration, not a secret (A-2).
    """
    template = (
        PDFTemplate.objects.filter(key=key, is_active=True, versions__is_active=True)
        .only("id", "key", "api_enabled")
        .first()
    )
    if template is None:
        raise PDFTemplateNotFound(f"No active PDF template for key {key!r}.")
    if not template.api_enabled:
        raise PDFTemplateNotOnAPI()
    return template


def has_document(job: PDFJob) -> bool:
    """Whether the job holds a document to download (whole or a bulk chunk)."""
    if job.file_ids:
        return True
    if not job.is_bulk:
        return False
    flag = getattr(job, "has_chunk_document", None)
    if flag is None:
        flag = job.records.exclude(file_id="").exists()
    return flag


def allowed_actions(job: PDFJob) -> list[str]:
    """Actions the job's owner may take on it now (``RLE-07``).

    Only the owner ever sees a job, so this depends on the job alone.
    ``DELETE`` still accepts a terminal job with no documents and answers
    ``200``; ``delete`` is left out here only to hide that no-op.
    """
    document = has_document(job)
    actions = []
    if document:
        actions.append(DOWNLOAD)
    if job.status in CANCELLABLE_JOB_STATUSES:
        actions.append(CANCEL)
    if job.is_terminal and document:
        actions.append(DELETE)
    return actions
