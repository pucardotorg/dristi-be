"""Signing a filing on paper: upload the signed copy, each signer confirms (efiling §18).

The filer chooses ``SigningOption.PHYSICAL`` at submit-for-signing; every
party then signs the same way (``SIG-04``). The flow:

1. The complaint PDF to sign is prepared as for digital signing
   (``complaint_pdf.get_or_create_signing_package``) and downloaded.
2. Every signatory signs the printed copy; the filer uploads the scan with the
   reason digital signing was not used (``upload_signed_copy``, ``SIG-10``).
   The scan becomes the signing package's current file, and every signatory is
   sent a one-time code by SMS, to the mobile number entered for them on the
   case, with a link to confirm on their own device (``SIG-05``, §18.3).
3. Each signatory confirms with their code (``confirm``). The code proves the
   number, so no login is needed: a complainant without an account confirms
   from the link (§18). When the last one confirms, every signatory counts as
   signed and the case moves on to payment in the same transaction.

Uploading again replaces the copy and resets every confirmation, so each
signatory confirms the copy they actually signed.
"""

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.api.errors import BusinessError
from apps.pdf.services.documents import delete_documents, store_document, tags_for
from apps.users.services.otp import Purpose, ResendTooSoonError, issue_otp, verify_and_consume_otp

from .. import errors
from ..models import (
    CaseContact,
    CaseParticipant,
    CaseStatus,
    ContactType,
    SigningOption,
    SigningPackageStatus,
)
from .complaint_pdf import TEMPLATE_KEY, open_package
from .filing import get_filing_side_case
from .services import clear_preview_cache, lock_case, touch

CONFIRM_PATH = "/cases/{case_id}/physical-sign"


def _physical_case(case):
    """Refuse unless ``case`` is pending signature and being signed on paper."""
    if case.status != CaseStatus.PENDING_SIGN:
        raise BusinessError(
            errors.INVALID_STATUS_TRANSITION,
            f"A signed copy is taken only while the case is {CaseStatus.PENDING_SIGN}; "
            f"this one is {case.status}.",
        )
    if case.signing_option != SigningOption.PHYSICAL:
        raise BusinessError(errors.WRONG_SIGNING_OPTION)


def _open_package(case):
    package = open_package(case)
    if package is None:
        raise BusinessError(
            errors.INVALID_STATUS_TRANSITION, "Prepare the complaint PDF to sign first."
        )
    return package


def switch_to_physical(case_id, user):
    """Change a case pending signature from digital to physical signing.

    Upload is the fallback when digital signing has not worked (``SIG-01/02``),
    so it is allowed only while nobody has signed digitally: every party signs
    the same way (``SIG-04``). Once someone has, the case returns to draft and
    is submitted again.
    """
    with transaction.atomic():
        case = lock_case(get_filing_side_case(case_id, user))
        if case.status != CaseStatus.PENDING_SIGN:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"The signing option is changed only while the case is "
                f"{CaseStatus.PENDING_SIGN}; this one is {case.status}.",
            )
        if case.signing_option == SigningOption.PHYSICAL:
            return case
        if CaseParticipant.objects.filter(case=case, has_signed=True).exists():
            raise BusinessError(
                errors.WRONG_SIGNING_OPTION,
                "Someone has already signed digitally; return the case to draft to switch.",
            )
        case.signing_option = SigningOption.PHYSICAL
        case.updated_by = user
        case.save(update_fields=["signing_option", "updated_by", "updated_at"])
        clear_preview_cache(case.pk)
    return case


def upload_signed_copy(case_id, user, upload, reason, reason_note=""):
    """Store the physically signed copy and send every signatory a confirmation code.

    ``upload`` has passed the PDF upload check. Replaces an earlier upload and
    resets every confirmation. Codes are sent once the upload commits.
    """
    case = get_filing_side_case(case_id, user)
    stored = store_document(
        upload.read(),
        filename=f"complaint-{case.pk}-signed.pdf",
        user_id=user.pk,
        tags=[*tags_for(TEMPLATE_KEY, str(case.pk)), "physically-signed"],
    )
    try:
        with transaction.atomic():
            case = lock_case(case)
            _physical_case(case)
            package = _open_package(case)
            previous = (
                str(package.current_file_id)
                if package.physical_uploaded_at and package.current_file_id
                else None
            )
            package.current_file_id = stored
            package.physical_reason = reason
            package.physical_reason_note = reason_note or ""
            package.physical_uploaded_by = user
            package.physical_uploaded_at = timezone.now()
            package.physical_confirmed = []
            package.updated_by = user
            package.save()
            CaseParticipant.objects.filter(case=case, has_signed=True).update(
                has_signed=False, updated_at=timezone.now()
            )
            touch(case, user)
            signers = list(package.signatories)
            if previous:
                transaction.on_commit(lambda: delete_documents([previous]))
            transaction.on_commit(lambda: _send_codes(case, signers))
    except Exception:
        delete_documents([stored])
        raise
    return package


def send_code(case_id, case_participant_id):
    """Send one signatory a new confirmation code (the resend from the link).

    Open without login, like ``confirm``. Says nothing about whether the
    participant exists beyond what the link already holds.
    """
    case, package, row = _signatory(case_id, case_participant_id)
    if case_participant_id in package.physical_confirmed:
        raise BusinessError(errors.ALREADY_CONFIRMED)
    try:
        _send_code(case, row)
    except ResendTooSoonError:
        raise
    return package


def confirm(case_id, case_participant_id, otp):
    """Confirm a signatory's signature on the uploaded copy with their code.

    The last confirmation marks every signatory signed, completes the signing
    package and moves the case to ``PENDING_PAYMENT``, in one transaction.
    Returns ``(case, package)``.
    """
    case, package, _ = _signatory(case_id, case_participant_id)
    if case_participant_id in package.physical_confirmed:
        raise BusinessError(errors.ALREADY_CONFIRMED)
    mobile = _mobile_of(case_participant_id)
    if not mobile or not verify_and_consume_otp(mobile, otp, Purpose.CASE_SIGN_CONFIRM):
        raise errors.SIGN_CONFIRMATION_INVALID.validation_error(
            {"otp": [errors.SIGN_CONFIRMATION_INVALID.message]}
        )

    with transaction.atomic():
        case = lock_case(case)
        _physical_case(case)
        package = _open_package(case)
        if not package.physical_uploaded_at:
            raise BusinessError(errors.SIGNED_COPY_NOT_UPLOADED)
        if case_participant_id not in package.physical_confirmed:
            package.physical_confirmed = [*package.physical_confirmed, case_participant_id]
        required = {row["key"] for row in package.signatories}
        if required <= set(package.physical_confirmed):
            CaseParticipant.objects.filter(pk__in=required).update(
                has_signed=True,
                signature_document_id=package.current_file_id,
                updated_at=timezone.now(),
            )
            package.status = SigningPackageStatus.COMPLETE
            case.status = CaseStatus.PENDING_PAYMENT
            case.save(update_fields=["status", "updated_at"])
        package.save(update_fields=["physical_confirmed", "status", "updated_at"])
        clear_preview_cache(case.pk)
    return case, package


def _signatory(case_id, case_participant_id):
    """Return ``(case, package, signatory row)`` for a signatory of a physical case."""
    from ..models import Case

    case = Case.objects.filter(pk=case_id).first()
    if case is None:
        raise errors.SIGN_CONFIRMATION_INVALID.validation_error(
            {"case_participant_id": [errors.SIGN_CONFIRMATION_INVALID.message]}
        )
    _physical_case(case)
    package = _open_package(case)
    if not package.physical_uploaded_at:
        raise BusinessError(errors.SIGNED_COPY_NOT_UPLOADED)
    row = next((r for r in package.signatories if r["key"] == case_participant_id), None)
    if row is None:
        raise errors.SIGN_CONFIRMATION_INVALID.validation_error(
            {"case_participant_id": [errors.SIGN_CONFIRMATION_INVALID.message]}
        )
    return case, package, row


def _mobile_of(case_participant_id):
    """The signatory's primary mobile number on the case: where codes go (SIG-05)."""
    return (
        CaseContact.objects.active()
        .filter(case_participant_id=case_participant_id, contact_type=ContactType.MOBILE_NUMBER)
        .order_by("ordinal")
        .values_list("value", flat=True)
        .first()
    )


def _send_codes(case, signers):
    """Send each signatory their code; one number in its resend window does not stop the rest."""
    for row in signers:
        try:
            _send_code(case, row)
        except ResendTooSoonError:
            continue


def _send_code(case, row):
    mobile = _mobile_of(row["key"])
    if not mobile:
        return
    link = settings.FRONTEND_URL.rstrip("/") + CONFIRM_PATH.format(case_id=case.pk)
    issue_otp(
        mobile,
        Purpose.CASE_SIGN_CONFIRM,
        context={
            "case_number": case.case_number or case.filing_number or str(case.pk)[:8],
            "link": link,
        },
    )
