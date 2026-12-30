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

Steps 2 and 3 apply only while ``conf.paper_signing_confirmation_on()``. With
the switch off (the default), the upload itself signs the complaint: every
party, and the advocates the filer says signed the copy, count as confirmed,
no code is sent, and the case moves to payment in the upload's transaction
(``_complete``, as the last confirmation does). Those advocates must meet the
state's rule (``round_state``); one who did not sign is never recorded as
signed (spec 0044 #9).

An advocate signs on paper only while they could sign digitally: approved,
their account active and not a clerk's (``signing.advocate_user_ids``). One who
can no longer sign is refused a code and a confirmation (``E07055``), and at
upload only advocates who can sign are asked; the upload is refused when they
cannot cover the complainants, as the round could never complete.
"""

import logging

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from apps.api.errors import BusinessError
from apps.esign.constants import EntityType
from apps.esign.services.initiation import abandon_pending
from apps.pdf.services.documents import delete_documents, store_document, tags_for
from apps.users.models import AdvocateProfile
from apps.users.services.otp import (
    Purpose,
    ResendTooSoonError,
    issue_otp,
    revoke_otp,
    verify_and_consume_otp,
)
from apps.workflows.enums import ClosedReason

from .. import conf, errors
from ..access import require_case_editor
from ..models import (
    CaseContact,
    CaseParticipant,
    CaseStatus,
    ContactType,
    Representation,
    SignConfirmSms,
    SigningOption,
    SigningPackageStatus,
)
from . import sign_tasks
from .complaint_pdf import TEMPLATE_KEY, open_package
from .filing import clear_signed, enter_payment
from .services import clear_preview_cache, lock_case, touch
from .signing import (
    ADVOCATE,
    PARTICIPANT,
    advocate_user_ids,
    fewest_advocate_slots,
    policy_of,
    round_state,
    signed_keys,
    slots_of,
)

logger = logging.getLogger(__name__)

# Each signatory's own link carries a token naming them (spec 0021 §8.1).
CONFIRM_PATH = "/cases/{case_id}/physical-sign?token={token}"

# The template of a ``SignConfirmSms.CODE_ONLY`` code: no link (issue #511).
CODE_ONLY_SMS = "CASE_FILING_SIGN_CONFIRM_CODE_SMS"


def _signer(case_id):
    """Signs a signatory's link token; the salt binds it to the case."""
    return signing.Signer(salt=f"cases.physical-sign:{case_id}")


def signatory_token(case_id, case_participant_id):
    """The token in a signatory's link: their participant id, signed for this case."""
    return _signer(case_id).sign(str(case_participant_id))


def participant_from_token(case_id, token):
    """Return the participant id a link token names, or raise ``E07046`` on ``token``."""
    try:
        return _signer(case_id).unsign(token)
    except signing.BadSignature:
        raise errors.SIGN_CONFIRMATION_INVALID.validation_error(
            {"token": [errors.SIGN_CONFIRMATION_INVALID.message]}
        ) from None


def _code_scope(case, file_id):
    """What a confirmation code is for: this case's uploaded copy ``file_id``.

    Codes are keyed by number, and one number can sign on several cases, so the
    code is bound to the case and the exact copy: a code sent for one case, or
    for a copy since replaced, verifies nowhere else.
    """
    return f"{case.pk}:{file_id}"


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

    As ``return_to_draft``: an e-sign still ``PENDING`` (the OTP never came and
    the signer closed the ESP window) is abandoned, so its late callback is
    refused and no e-signature lands on a case signed on paper. Refused only
    while a signature is being written (``SIGNING``: the ESP has answered).
    """
    with transaction.atomic():
        case = lock_case(require_case_editor(case_id, user, editable=False))
        if case.status != CaseStatus.PENDING_SIGN:
            raise BusinessError(
                errors.INVALID_STATUS_TRANSITION,
                f"The signing option is changed only while the case is "
                f"{CaseStatus.PENDING_SIGN}; this one is {case.status}.",
            )
        if case.signing_option == SigningOption.PHYSICAL:
            return case
        if (
            CaseParticipant.objects.filter(case=case, has_signed=True).exists()
            or Representation.objects.filter(case=case, has_signed=True).exists()
        ):
            raise BusinessError(
                errors.WRONG_SIGNING_OPTION,
                "Someone has already signed digitally; return the case to draft to switch.",
            )
        if abandon_pending(entity_type=EntityType.CASE_FILING.value, entity_id=case.pk):
            # A signature is being written right now: let it finish first. The
            # whole step rolls back, so no attempt is abandoned either.
            raise BusinessError(errors.SIGNING_IN_PROGRESS)
        case.signing_option = SigningOption.PHYSICAL
        case.updated_by = user
        case.save(update_fields=["signing_option", "updated_by", "updated_at"])
        # Paper signing records oaths, not e-signatures: the digital Sign tasks
        # are no longer needed (spec 0041 #5.1, SIG-11).
        sign_tasks.expire_sign_tasks(case, ClosedReason.NO_LONGER_RELEVANT)
        clear_preview_cache(case.pk)
    return case


def upload_signed_copy(
    case_id,
    user,
    upload,
    reason,
    reason_note="",
    send_codes=True,
    advocate_signatory_ids=(),
):
    """Store the physically signed copy and, with ``send_codes``, send the signatories a code.

    Every party gets one; of the advocates who can still sign, only the fewest
    that cover every complainant (``_first_asked``, #471). Without
    ``send_codes`` nobody is texted: the filer sends each code when that signer
    is ready (``resend_code``, issue #511). Refused (``E07055``) when the
    advocates who can still sign cannot cover the complainants.

    ``upload`` has passed the PDF upload check. Replaces an earlier upload and
    resets every confirmation. Once the upload commits, the previous scan is
    deleted and every code sent for it is revoked, whatever ``send_codes``
    says; a failure there is logged and never undoes the committed upload.

    With paper-signing confirmation off, no code is sent: every party and the
    advocates the filer names in ``advocate_signatory_ids`` (the
    ``signatory_id`` of each advocate row who signed the copy) are confirmed,
    and the case moves to payment in the same transaction. Those advocates
    must be able to sign and meet the state's rule (``_named_advocates``);
    only they are recorded as signed. ``advocate_signatory_ids`` is not read
    while confirmation is on: each advocate then confirms with their own code.
    """
    case = require_case_editor(case_id, user, editable=False)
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
            # Read under the case lock, so the whole upload acts on one value.
            confirmation_on = conf.paper_signing_confirmation_on()
            _refuse_unsignable(package)
            confirmed = [] if confirmation_on else _named_advocates(package, advocate_signatory_ids)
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
            signers = list(package.signatories)
            package.physical_confirmed = confirmed
            package.updated_by = user
            package.save()
            clear_signed(case, keep_documents=True)
            touch(case, user)
            # Of the advocates who can sign, only the fewest that cover every
            # complainant are asked (#471); every party always is.
            asked = {row["key"] for row in _first_asked(package)}
            # Robust: a failure after the commit is logged, never raised into
            # the ``except`` below, which would delete the committed scan.
            if previous:
                transaction.on_commit(lambda: delete_documents([previous]), robust=True)
            if confirmation_on:
                # Without ``send_codes`` nobody is asked, but the earlier
                # copy's codes are still revoked (issue #511).
                if not send_codes:
                    asked = set()
                transaction.on_commit(
                    lambda: _send_codes(case, signers, str(stored), previous, asked=asked),
                    robust=True,
                )
            else:
                # Codes sent for an earlier copy, while confirmation was on,
                # must not confirm anything now.
                if previous:
                    transaction.on_commit(
                        lambda: _revoke_codes(case, signers, previous), robust=True
                    )
                _complete(case, package, user)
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
    _refuse_not_needed(package, case_participant_id)
    _refuse_cannot_sign(package, row)
    _send_code(case, row, scope=_code_scope(case, package.current_file_id))
    return package


def resend_code(
    case_id, user, case_participant_id, field="case_participant_id", sms=SignConfirmSms.LINK
):
    """Send one signatory a fresh code at the filing side's request; return when it expires.

    ``sms=CODE_ONLY`` is the filer's "Send OTP" (issue #511): the code alone,
    which the signatory reads out for the filer to enter (``filer_confirm``).
    ``LINK`` (default) is the SMS sent at upload, their own link and a code, for
    a signatory whose first SMS never arrived, so they confirm on their own
    device. Either way the code is for the current copy and goes to the number
    entered for them; nothing else changes, not the copy nor anyone's
    confirmation. ``ResendTooSoonError`` inside the
    number's cooldown, as ``send_code``. A signatory with no mobile number on
    the case is refused (``SIGNATORY_HAS_NO_MOBILE``): nothing could be sent,
    and the filer is told so rather than that it was. So is an advocate who can
    no longer sign (``ADVOCATE_CANNOT_SIGN``).
    """
    require_case_editor(case_id, user, editable=False)
    case, package, row = _signatory(case_id, case_participant_id, field=field)
    if case_participant_id in package.physical_confirmed:
        raise BusinessError(errors.ALREADY_CONFIRMED)
    _refuse_not_needed(package, case_participant_id)
    _refuse_cannot_sign(package, row)
    mobile = _mobile_of(row)
    if not mobile:
        raise BusinessError(errors.SIGNATORY_HAS_NO_MOBILE)
    expires_at = _send_code(
        case, row, mobile, scope=_code_scope(case, package.current_file_id), sms=sms
    )
    # Never the code, nor the link: they are the signatory's alone.
    logger.info(
        "event=PHYSICAL_SIGN_CODE_RESENT case=%s participant=%s by=%s sms=%s",
        case.pk,
        case_participant_id,
        user.pk,
        sms,
    )
    return expires_at


def confirm(case_id, case_participant_id, otp):
    """Confirm a signatory's signature from their own link (``token``); see ``_confirm``."""
    return _confirm(case_id, case_participant_id, otp, field="token")


def filer_confirm(case_id, user, case_participant_id, otp, field="case_participant_id"):
    """The filing side enters the code a signatory read out to them (issue #511, SIG-05).

    Only the filing side (``404`` otherwise); then exactly as ``confirm``.
    """
    require_case_editor(case_id, user, editable=False)
    return _confirm(case_id, case_participant_id, otp, field=field)


def _confirm(case_id, case_participant_id, otp, *, field):
    """Confirm a signatory's signature on the uploaded copy with their code.

    The last confirmation marks every signatory signed, completes the signing
    package and moves the case to ``PENDING_PAYMENT``, in one transaction.
    Returns ``(case, package)``. ``field`` names where the request said who the
    signatory is, for the error on an unknown one.

    A code goes to a number, so it confirms every signatory with that number:
    the same person signing in two roles, or a PoA holder sharing a
    co-complainant's number (LIT-3), holds one code for all of them.

    An advocate who can no longer sign is refused (``ADVOCATE_CANNOT_SIGN``),
    checked again here since they may have lost it after their code was sent.
    """
    case, package, row = _signatory(case_id, case_participant_id, field=field)
    if case_participant_id in package.physical_confirmed:
        raise BusinessError(errors.ALREADY_CONFIRMED)
    _refuse_not_needed(package, case_participant_id)
    _refuse_cannot_sign(package, row)
    uploaded_at = package.physical_uploaded_at
    scope = _code_scope(case, package.current_file_id)
    mobile = _mobile_of(row)
    if not mobile or not verify_and_consume_otp(
        mobile, otp, Purpose.CASE_SIGN_CONFIRM, scope=scope
    ):
        raise errors.SIGN_CONFIRMATION_INVALID.validation_error(
            {"otp": [errors.SIGN_CONFIRMATION_INVALID.message]}
        )

    with transaction.atomic():
        case = lock_case(case)
        _physical_case(case)
        package = _open_package(case)
        if not package.physical_uploaded_at:
            raise BusinessError(errors.SIGNED_COPY_NOT_UPLOADED)
        # A copy uploaded since the code was checked: it was sent for the old one.
        if package.physical_uploaded_at != uploaded_at:
            raise errors.SIGN_CONFIRMATION_INVALID.validation_error(
                {"otp": [errors.SIGN_CONFIRMATION_INVALID.message]}
            )
        _refuse_cannot_sign(package, row)
        # Of the rows sharing the number, never an advocate who cannot sign.
        slots = slots_of(package)
        unsignable = _unsignable_keys(slots)
        mobiles = {row["key"]: _mobile_of(row) for row in package.signatories}
        confirmed = [
            row["key"]
            for row in package.signatories
            if (row["key"] == case_participant_id or mobiles[row["key"]] == mobile)
            and row["key"] not in unsignable
        ]
        package.physical_confirmed = [
            *package.physical_confirmed,
            *(key for key in confirmed if key not in package.physical_confirmed),
        ]
        state = round_state(slots, policy_of(package), signed_keys(package, slots))
        if state.complete:
            _complete(case, package)
        else:
            package.save(update_fields=["physical_confirmed", "updated_at"])
            clear_preview_cache(case.pk)
    return case, package


def _complete(case, package, user=None):
    """The round is complete: mark the signatories signed and move the case to payment.

    The locked ``case`` and its ``package``, inside the caller's transaction:
    the last ``confirm`` (no signed-in user), or the upload itself with
    confirmation off (``user`` is the uploader, recorded on the status change).
    Every slot that confirmed counts as signed on the uploaded copy, the
    advocates' on their representations; an advocate slot made redundant by
    another's confirmation signed nothing (spec 0044 #9).
    """
    slots = slots_of(package)
    state = round_state(slots, policy_of(package), signed_keys(package, slots))
    signed = [slot for slot in slots if slot.key in state.signed]
    now = timezone.now()
    CaseParticipant.objects.filter(
        pk__in=[slot.key for slot in signed if slot.kind == PARTICIPANT]
    ).update(has_signed=True, signature_document_id=package.current_file_id, updated_at=now)
    Representation.objects.filter(
        pk__in=[rep for slot in signed for rep in slot.representation_ids]
    ).update(has_signed=True, signature_document_id=package.current_file_id, updated_at=now)
    package.status = SigningPackageStatus.COMPLETE
    package.save(update_fields=["physical_confirmed", "status", "updated_at"])
    enter_payment(case, user)
    clear_preview_cache(case.pk)


def _signatory(case_id, case_participant_id, field="token"):
    """Return ``(case, package, signatory row)`` for a signatory of a physical case.

    ``field`` names where the request said who the signatory is: the link's
    ``token``, or the filing side's ``case_participant_id``.
    """
    from ..models import Case

    case = Case.objects.filter(pk=case_id).first()
    if case is None:
        raise errors.SIGN_CONFIRMATION_INVALID.validation_error(
            {field: [errors.SIGN_CONFIRMATION_INVALID.message]}
        )
    _physical_case(case)
    package = _open_package(case)
    if not package.physical_uploaded_at:
        raise BusinessError(errors.SIGNED_COPY_NOT_UPLOADED)
    row = next((r for r in package.signatories if r["key"] == case_participant_id), None)
    if row is None:
        raise errors.SIGN_CONFIRMATION_INVALID.validation_error(
            {field: [errors.SIGN_CONFIRMATION_INVALID.message]}
        )
    return case, package, row


def _mobile_of(row):
    """Where a signatory's codes go (SIG-05): a signatory row of the package.

    A participant's primary mobile number on the case; an advocate's, their own
    account's number (spec 0044 #9): an advocate is matched by account, never
    by a number entered on the case.
    """
    if row.get("kind", PARTICIPANT) == ADVOCATE:
        return (
            AdvocateProfile.objects.filter(pk=row.get("advocate_id"))
            .values_list("user__mobile_number", flat=True)
            .first()
        )
    return (
        CaseContact.objects.active()
        .filter(case_participant_id=row["key"], contact_type=ContactType.MOBILE_NUMBER)
        .order_by("ordinal")
        .values_list("value", flat=True)
        .first()
    )


def _first_asked(package):
    """The signatory rows sent a code at upload (#471).

    Every party, and only the fewest advocates that cover every complainant
    (``signing.fewest_advocate_slots``), chosen among those who can still
    sign, so a co-advocate who can is asked in place of one who cannot.
    Another advocate still needed can be sent one by the filing side
    (``resend_code``) if a chosen one does not confirm; once the complainants
    are covered the rest are refused (``E07054``).
    """
    slots = slots_of(package)
    unsignable = _unsignable_keys(slots)
    signable = [slot for slot in slots if str(slot.key) not in unsignable]
    asked = {slot.key for slot in fewest_advocate_slots(signable, policy_of(package))}
    return [
        row
        for row, slot in zip(package.signatories, slots, strict=True)
        if slot.kind != ADVOCATE or slot.key in asked
    ]


def _unsignable_keys(slots):
    """The keys, as strings, of the advocate slots whose advocate can no longer sign.

    The rule digital signing applies (``signing.advocate_user_ids``): approved,
    an active account, not a clerk's.
    """
    signable = advocate_user_ids(slots)
    return {str(slot.key) for slot in slots if slot.kind == ADVOCATE and slot.key not in signable}


def _refuse_cannot_sign(package, row):
    """Refuse a code or confirmation for an advocate who can no longer sign (E07055)."""
    if row.get("kind", PARTICIPANT) == ADVOCATE and row["key"] in _unsignable_keys(
        slots_of(package)
    ):
        raise BusinessError(errors.ADVOCATE_CANNOT_SIGN)


def _refuse_unsignable(package):
    """Refuse an upload whose round the advocates who can still sign could never complete.

    Every party may yet confirm; an advocate who can no longer sign never
    will (E07055). The filer returns the case to draft and replaces them.
    """
    slots = slots_of(package)
    unsignable = _unsignable_keys(slots)
    if not unsignable:
        return
    possible = {slot.key for slot in slots if str(slot.key) not in unsignable}
    state = round_state(slots, policy_of(package), possible)
    if not state.complete:
        names = ", ".join(
            f"{slot.name} ({slot.label})" for slot in slots if slot.key in state.needed
        )
        raise BusinessError(
            errors.ADVOCATE_CANNOT_SIGN,
            f"{names} can no longer sign, and no advocate who can covers their complainants. "
            "Return the case to draft and replace them.",
        )


def _named_advocates(package, advocate_signatory_ids, field="advocate_signatory_ids"):
    """The keys confirmed by an upload with confirmation off: every party and the advocates named.

    ``advocate_signatory_ids`` are the advocate rows the filer says signed the
    copy. Each must be an advocate row of the round (``E07053``) whose advocate
    can still sign (``409 E07055`` on the field), and together they must meet the state's rule
    (``round_state``, ``E07056``): a signature nobody vouched for is never
    recorded (spec 0044 #9). Returns the keys in signature-block order.
    """
    slots = slots_of(package)
    named = {str(key) for key in advocate_signatory_ids}
    advocates = {str(slot.key) for slot in slots if slot.kind == ADVOCATE}
    if named - advocates:
        raise errors.NOT_A_SIGNING_ADVOCATE.validation_error(
            {field: [errors.NOT_A_SIGNING_ADVOCATE.message]}
        )
    if named & _unsignable_keys(slots):
        raise BusinessError(errors.ADVOCATE_CANNOT_SIGN, field=field)
    signed = {slot.key for slot in slots if slot.kind == PARTICIPANT or str(slot.key) in named}
    if not round_state(slots, policy_of(package), signed).complete:
        raise errors.ADVOCATES_DO_NOT_COVER.validation_error(
            {field: [errors.ADVOCATES_DO_NOT_COVER.message]}
        )
    return [str(slot.key) for slot in slots if slot.key in signed]


def _refuse_not_needed(package, key):
    """Refuse a code or confirmation for an advocate slot another advocate covered (E07054)."""
    slots = slots_of(package)
    state = round_state(slots, policy_of(package), signed_keys(package, slots))
    if any(str(k) == key for k in state.not_needed):
        raise BusinessError(errors.ADVOCATE_SIGNATURE_NOT_NEEDED)


def _send_codes(case, signers, file_id, previous_file_id=None, asked=None):
    """Revoke the codes sent for the earlier copy and send each number one for ``file_id``.

    Runs after the upload commits, so a failure here is logged per number and
    never stops the rest or undoes the upload; the signatory can ask again
    with ``send-otp``. Signatories sharing a number get one code (``confirm``).
    Every signatory's earlier code is revoked; only the keys in ``asked`` (all
    when ``None``) are sent a new one.
    """
    if previous_file_id:
        _revoke_codes(case, signers, previous_file_id)
    by_number = {}
    for row in signers:
        if asked is not None and row["key"] not in asked:
            continue
        mobile = _mobile_of(row)
        if not mobile:
            logger.warning(
                "event=PHYSICAL_SIGN_CODE_NOT_SENT case=%s participant=%s reason=no_mobile",
                case.pk,
                row["key"],
            )
            continue
        by_number.setdefault(mobile, []).append(row)
    for mobile, rows in by_number.items():
        try:
            _send_code(case, rows[0], mobile, scope=_code_scope(case, file_id))
        except ResendTooSoonError:
            logger.warning(
                "event=PHYSICAL_SIGN_CODE_NOT_SENT case=%s participants=%s reason=resend_cooldown",
                case.pk,
                ",".join(row["key"] for row in rows),
            )
        except Exception:
            logger.exception(
                "event=PHYSICAL_SIGN_CODE_NOT_SENT case=%s participants=%s",
                case.pk,
                ",".join(row["key"] for row in rows),
            )


def _revoke_codes(case, signers, file_id):
    """Revoke every code sent for the copy ``file_id``."""
    for mobile in {_mobile_of(row) for row in signers} - {None, ""}:
        revoke_otp(mobile, Purpose.CASE_SIGN_CONFIRM, scope=_code_scope(case, file_id))


def _send_code(case, row, mobile=None, *, scope, sms=SignConfirmSms.LINK):
    """Send ``row``'s signatory a code; return when it expires, or ``None`` with no number."""
    mobile = mobile or _mobile_of(row)
    if not mobile:
        return None
    context = {"case_number": case.case_number or case.filing_number or str(case.pk)[:8]}
    if sms == SignConfirmSms.CODE_ONLY:
        return issue_otp(
            mobile,
            Purpose.CASE_SIGN_CONFIRM,
            scope=scope,
            context=context,
            message_key=CODE_ONLY_SMS,
        )
    context["link"] = settings.FRONTEND_URL.rstrip("/") + CONFIRM_PATH.format(
        case_id=case.pk, token=signatory_token(case.pk, row["key"])
    )
    return issue_otp(mobile, Purpose.CASE_SIGN_CONFIRM, scope=scope, context=context)
