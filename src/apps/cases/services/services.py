"""Case filing: draft sessions, lazy case creation, documents, evidence, details.

``POST /cases`` creates only a draft session in the ``state`` cache (spec 0021 §2.2).
The case row and its type-specific detail row are created by the first save
that carries data, in the same transaction as that data (spec 0021 §9.1).

Every write is refused once the case has left ``DRAFT_IN_PROGRESS``: what the
court reviews must not change underneath it. The one exception is a case sent
back for correction, which takes writes inside the scope the court opened
(``correction.check_write``). Every write also touches the case's
``updated_at``, which listings show and concurrent-edit checks use.
"""

import logging
import uuid
from contextlib import contextmanager

from django.core.cache import cache, caches
from django.core.exceptions import NON_FIELD_ERRORS
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import CharField, Max, OuterRef, Subquery, Value
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail, NotFound
from rest_framework.fields import get_error_detail
from rest_framework.settings import api_settings

from apps.api import errors as api_errors
from apps.api.errors import BusinessError
from apps.files import documents

from .. import errors
from ..access import get_viewable_case
from ..models import (
    Case,
    CaseDocument,
    CaseEvidence,
    CaseParticipant,
    CaseStatus,
    ParticipantRole,
    link_type_errors,
)
from . import correction
from .case_types import (
    CASE_TYPES,
    DOCUMENTS_PART,
    evidence_errors,
    get_config,
    section_errors,
    without_blanks,
)

logger = logging.getLogger(__name__)

DRAFT_SESSION_TTL_SECONDS = 60 * 60 * 24
# Until its first save a draft exists only here, so it is kept out of the
# "default" cache, which can be disabled or cleared (see settings CACHES).
DRAFT_CACHE_ALIAS = "state"
DRAFT_CACHE_KEY = "cases:draft:{draft_session_id}"

PREVIEW_TTL_SECONDS = 60 * 60
PREVIEW_CACHE_KEY = "case:{case_id}:preview"

# Tag on every stored case document, so they can be found in apps.files.
DOCUMENT_TAG = "cases"

# Distinguishes "not sent" from an explicit ``None`` in partial updates.
_UNSET = object()

# The common code each JSON Schema keyword's failure is reported with; any
# other keyword (pattern, format, minimum …) is a plain invalid value.
SCHEMA_KEYWORD_ERRORS = {
    "required": api_errors.REQUIRED,
    # Text with no visible character (``case_types._text``).
    "blank": api_errors.BLANK,
    "type": api_errors.INCORRECT_TYPE,
    "enum": api_errors.INVALID_CHOICE,
    "const": api_errors.INVALID_CHOICE,
    # Only used for code lists with labels (``case_types._choice``).
    "oneOf": api_errors.INVALID_CHOICE,
    # A value another answer rules out (``case_types._demand_notice_errors``).
    "not_applicable": errors.FIELD_NOT_APPLICABLE,
}


# Model rules as API errors


@contextmanager
def errors_under(field=None, *, renamed=None):
    """Turn a model ``ValidationError`` into a 400, nested under ``field`` when given.

    Every message keeps the code the model gave it: a case rule's API code, or
    Django's own. ``renamed`` maps model field names to the request's.
    """
    renamed = {NON_FIELD_ERRORS: api_settings.NON_FIELD_ERRORS_KEY, **(renamed or {})}
    try:
        yield
    except DjangoValidationError as exc:
        detail = get_error_detail(exc)
        if isinstance(detail, dict):
            detail = {renamed.get(key, key): messages for key, messages in detail.items()}
        else:
            detail = {api_settings.NON_FIELD_ERRORS_KEY: detail}
        raise serializers.ValidationError({field: detail} if field else detail) from exc


def validated_save(row, update_fields=None, **errors_under_kwargs):
    """Save ``row`` once ``full_clean`` passes; its errors become a 400 as in ``errors_under``.

    ``update_fields`` limits the write to the fields a change touched, so a
    concurrent change to the others is not overwritten.
    """
    with errors_under(**errors_under_kwargs):
        row.full_clean()
    row.save(update_fields=update_fields)


def unlink(rows, field, user):
    """Clear ``field`` on each of ``rows``, as ``user``.

    For links to a row that has just been removed. One save per row, not
    ``update()``, so each unlink is kept in history.
    """
    for row in rows:
        setattr(row, field, None)
        row.updated_by = user
        row.save(update_fields=[field, "updated_by", "updated_at"])


# Draft sessions and case resolution


def start_draft(user, case_type, court_id=None):
    """Cache a new draft session for ``user`` and return it. Nothing is written to the DB.

    ``court_id``, when given, is applied to the case when the first save creates it.
    """
    draft = {
        "draft_session_id": str(uuid.uuid4()),
        "case_type": case_type,
        "court_id": str(court_id) if court_id else None,
        "created_by": str(user.pk),
        "created_at": timezone.now().isoformat(),
    }
    _draft_cache().set(_get_draft_key(draft["draft_session_id"]), draft, DRAFT_SESSION_TTL_SECONDS)
    return draft


def with_list_fields(cases):
    """Annotate ``cases`` with what the cases list shows beyond the case row.

    ``first_complainant_name`` and ``first_accused_name`` are the party names on
    the case of the active complainant and accused numbered 1: the
    institution's when there is one, else the person's;
    ``cause_of_action_date`` comes from the case type's details. Each is a
    subquery or join, so a page of cases costs no extra query per row.
    """
    dates = [
        KeyTextTransform(key, field)
        for field, key in (
            config.cause_of_action_date_key
            for config in CASE_TYPES.values()
            if config.cause_of_action_date_key
        )
    ]
    if not dates:
        cause_of_action_date = Value(None, output_field=CharField())
    elif len(dates) == 1:
        cause_of_action_date = dates[0]
    else:
        cause_of_action_date = Coalesce(*dates)
    return cases.annotate(
        first_complainant_name=_first_participant_name(ParticipantRole.COMPLAINANT),
        first_accused_name=_first_participant_name(ParticipantRole.ACCUSED),
        cause_of_action_date=cause_of_action_date,
    )


def _first_participant_name(role):
    """Return a subquery for the party name of the first active participant in ``role``.

    A person acting for an institution is not the party, so the institution's
    name is used when there is one.
    """
    first = (
        CaseParticipant.objects.active()
        .filter(case=OuterRef("pk"), role=role)
        .order_by("ordinal")
        .annotate(party_name=Coalesce("entity_name_at_filing", "name_at_filing"))
        .values("party_name")[:1]
    )
    return Subquery(first)


def get_case(case_id, user):
    """Return the case ``user`` filed, or raise ``NotFound``. Other users' cases are not found.

    For changing the filing: only the filer may (spec 0021). To read a case,
    use ``access.get_viewable_case``, which also lets in its filing side and
    its court staff.
    """
    case = _get_owned_case(case_id, user)
    if case is None:
        raise NotFound("Case not found.")
    return case


def get_active_case_item(model, object_id, user):
    """Return an active row of ``model`` (a document, evidence, participant …) on ``user``'s case.

    Ownership is checked through the item's case, so other users' items are
    not found.
    """
    found = model.objects.active().select_related("case")
    instance = found.filter(pk=object_id, case__created_by=user).first()
    if instance is None:
        raise NotFound(f"{model._meta.verbose_name.capitalize()} not found.")
    return instance


def get_case_type(case_or_draft_id, user):
    """Return the case type of ``user``'s editable case or live draft session.

    For writes: raises ``NotFound`` for anything else, and ``CASE_NOT_EDITABLE``
    for a submitted case. Lets a write be validated against its case type
    before a case is created or a file is stored.
    """
    case = _get_owned_case(case_or_draft_id, user)
    if case is not None:
        ensure_editable(case)
        return case.case_type
    draft = _get_owned_draft(case_or_draft_id, user)
    if draft is not None:
        return draft["case_type"]
    raise NotFound("Case or draft session not found.")


def get_or_create_case(case_or_draft_id, user):
    """Return ``user``'s editable case, creating it from their draft session on first save.

    Must run inside ``transaction.atomic()`` so the case and the data saved
    with it commit or roll back together.

    The case takes the draft session id as its primary key, so concurrent
    first saves on one draft all insert the same row: the database lets one
    through and ``get_or_create`` hands the others that row. Exactly one case
    is created per draft.
    """
    case = _get_owned_case(case_or_draft_id, user)
    if case is not None:
        ensure_editable(case)
        return case

    draft = _get_owned_draft(case_or_draft_id, user)
    if draft is None:
        # A concurrent first save may have created the case, and dropped the
        # draft, since the lookup above.
        case = get_case(case_or_draft_id, user)
        ensure_editable(case)
        return case

    case, created = Case.objects.get_or_create(
        pk=uuid.UUID(str(case_or_draft_id)),
        defaults={
            "case_type": draft["case_type"],
            "court_id": draft.get("court_id"),
            "created_by": user,
            "updated_by": user,
        },
    )
    if created:
        detail_model = get_config(case.case_type).get_detail_model()
        detail_model.objects.create(case=case, created_by=user, updated_by=user)
        key = _get_draft_key(case_or_draft_id)
        transaction.on_commit(lambda: _draft_cache().delete(key))
    return case


# Editable: a draft, and a case sent back for correction (writes in scope only).
EDITABLE_STATUSES = (CaseStatus.DRAFT_IN_PROGRESS, CaseStatus.PENDING_CORRECTION)
# Also editable until the case is first paid for and filed: an edit sends it
# back to draft first (``reopen_for_editing``). A corrected case waiting to be
# signed or paid again is not: its changes were limited to the correction scope.
REOPENED_BY_EDIT = (CaseStatus.PENDING_SIGN, CaseStatus.PENDING_PAYMENT)


def _reopens_on_edit(case):
    return case.status in REOPENED_BY_EDIT and case.filed_at is None


def ensure_editable(case):
    """Raise ``CASE_NOT_EDITABLE`` unless the filer may still change the case.

    That is a draft; a case waiting for signatures or payment that has never
    been filed, which an edit sends back to draft (``reopen_for_editing``); and
    a case sent back for correction, which takes only writes inside its scope
    (each write checks that with ``correction.check_write`` once locked).
    """
    if case.status not in EDITABLE_STATUSES and not _reopens_on_edit(case):
        raise BusinessError(errors.CASE_NOT_EDITABLE)


def reopen_for_editing(case, user):
    """Send the locked ``case`` back to draft if it is waiting for signatures or payment.

    Only before the case is first filed. Any edit invalidates every signature
    (efiling ``LIFE-13``), so they are cleared and the signing package
    superseded, as ``filing.return_to_draft`` does; the filing is then checked
    and signed again from ``submit-for-signing``. Refused while a signature is
    being made, so none completes against a changed filing. A no-op otherwise.
    """
    if not _reopens_on_edit(case):
        return
    from .filing import reopen_as_draft

    reopen_as_draft(case, user, "Edited after submitting for signing")


def lock_case(case):
    """Return ``case`` re-read with its row locked until the transaction ends.

    Serialises the writes on one case, so ordinals are assigned and statuses
    changed one write at a time.
    """
    return Case.objects.select_for_update().get(pk=case.pk)


@contextmanager
def editing(case, user):
    """Run a write on ``case`` in one transaction, then touch the case.

    The case row is locked and its status checked after the lock, so a
    concurrent submission cannot slip in between the check and the write.
    Yields the locked case.
    """
    with transaction.atomic():
        case = lock_case(case)
        ensure_editable(case)
        reopen_for_editing(case, user)
        yield case
        touch(case, user)


@contextmanager
def editing_or_creating(case_or_draft_id, user):
    """Like ``editing``, creating the case from ``user``'s draft session on first save."""
    with transaction.atomic():
        case = lock_case(get_or_create_case(case_or_draft_id, user))
        ensure_editable(case)
        reopen_for_editing(case, user)
        yield case
        touch(case, user)


def next_ordinal(queryset):
    """Return one past the highest ``ordinal`` in ``queryset``, or 1 when it is empty."""
    last = queryset.aggregate(last=Max("ordinal"))["last"]
    return (last or 0) + 1


def touch(case, user):
    """Record that ``user`` just changed something on ``case``.

    A plain ``update()``: only the timestamps move, so it is not a version
    worth keeping in the case's history. Every write passes through here, so
    this is also where the cached preview is dropped.
    """
    Case.objects.filter(pk=case.pk).update(updated_at=timezone.now(), updated_by=user)
    clear_preview_cache(case.pk)


def get_preview_cache_key(case_id):
    """Return the cache key of the case's assembled filing (spec 0021 §6.2)."""
    return PREVIEW_CACHE_KEY.format(case_id=case_id)


def clear_preview_cache(case_id):
    """Drop the cached preview now, and again once the current transaction commits.

    The second delete is the one that matters: a preview read before the
    commit sees the old rows and would cache them again.
    """
    key = get_preview_cache_key(case_id)
    cache.delete(key)
    transaction.on_commit(lambda: cache.delete(key))


def deactivate(row, user, **ended):
    """Soft-delete ``row`` as ``user``, also setting ``ended`` (e.g. ``revoked_at=now``).

    One save per row, not ``update()``, so each removal is kept in history.
    """
    row.is_active = False
    row.updated_by = user
    for field, value in ended.items():
        setattr(row, field, value)
    row.save(update_fields=["is_active", *ended, "updated_by", "updated_at"])


def _get_owned_case(case_id, user):
    return Case.objects.filter(pk=case_id, created_by=user).first()


def _get_owned_draft(draft_session_id, user):
    draft = _draft_cache().get(_get_draft_key(draft_session_id))
    if draft is None or draft["created_by"] != str(user.pk):
        return None
    return draft


def _draft_cache():
    return caches[DRAFT_CACHE_ALIAS]


def _get_draft_key(draft_session_id):
    return DRAFT_CACHE_KEY.format(draft_session_id=draft_session_id)


def _require_allowed(value, allowed, field, case_type):
    """Raise ``NOT_ACCEPTED_FOR_CASE_TYPE`` on ``field`` unless ``value`` is in ``allowed``."""
    if value not in allowed:
        raise BusinessError(
            errors.NOT_ACCEPTED_FOR_CASE_TYPE,
            f"'{value}' is not accepted for {case_type} cases. Must be one of: {', '.join(allowed)}.",
            field=field,
        )


# Documents (spec 0021 §3)


# A case document's model fields, by the names the API gives them.
DOCUMENT_FIELD_NAMES = {
    "case_participant": "case_participant_id",
    "case_evidence": "case_evidence_id",
}


def add_document(
    case_or_draft_id,
    user,
    upload,
    document_type,
    *,
    case_participant_id=None,
    case_evidence_id=None,
    is_digital=None,
    display_name=None,
):
    """Store ``upload`` and file it under the case, creating the case on first save.

    The upload has already passed ``apps.files.documents.document_error``
    (content, extension and size), in the serializer. The file is written to
    storage before the database transaction, as ``apps.files`` requires; if the
    transaction fails the file is deleted again.

    ``case_participant_id`` and ``case_evidence_id`` link the document to the
    party it belongs to or the evidence item it supports; ``CaseDocument.clean``
    checks they fit its type. A link the type can never have is refused before
    the file is stored. ``is_digital`` and ``display_name`` are kept in
    ``additional_details``.
    """
    case_type = get_case_type(case_or_draft_id, user)
    allowed = get_config(case_type).document_types
    _require_allowed(document_type, allowed, "document_type", case_type)
    links = [
        field
        for field, value in (
            ("case_participant", case_participant_id),
            ("case_evidence", case_evidence_id),
        )
        if value
    ]
    if problems := link_type_errors(document_type, links):
        with errors_under(renamed=DOCUMENT_FIELD_NAMES):
            raise DjangoValidationError(problems)
    details = _with_details({}, is_digital=is_digital, display_name=display_name)
    file_id = _store_file(upload, user, case_type)
    try:
        with editing_or_creating(case_or_draft_id, user) as case:
            correction.check_write(case, user, DOCUMENTS_PART, whole=True, field="document_type")
            document = CaseDocument(
                case=case,
                document_id=file_id,
                document_type=document_type,
                case_participant_id=case_participant_id,
                case_evidence_id=case_evidence_id,
                additional_details=details,
                created_by=user,
                updated_by=user,
            )
            validated_save(document, renamed=DOCUMENT_FIELD_NAMES)
        return document
    except Exception:
        documents.discard_documents([file_id])
        raise


def update_document(case_document_id, user, changes):
    """Change a case document's links and details; its file and type cannot change.

    ``changes`` is a validated ``CaseDocumentUpdateSerializer`` body: a field
    left out is kept, ``None`` removes a link or a detail. ``CaseDocument.clean``
    checks the links fit the type, as on upload. This is how a document
    uploaded before its party or evidence was saved is linked to it, without
    uploading the file again.

    The row is read again under the case lock, and only the changed fields are
    written, so a concurrent removal or change is not undone.
    """
    case = get_active_case_item(CaseDocument, case_document_id, user).case
    with editing(case, user):
        document = get_active_case_item(CaseDocument, case_document_id, user)
        fields = ["updated_by", "updated_at"]
        for field in DOCUMENT_FIELD_NAMES.values():
            if field in changes:
                setattr(document, field, changes[field])
                fields.append(field.removesuffix("_id"))
        details = {key: changes[key] for key in ("is_digital", "display_name") if key in changes}
        if details:
            document.additional_details = _with_details(document.additional_details, **details)
            fields.append("additional_details")
        document.updated_by = user
        validated_save(document, update_fields=fields, renamed=DOCUMENT_FIELD_NAMES)
    return document


def _with_details(details, **values):
    """Return ``details`` with ``is_digital`` / ``display_name`` set to ``values``.

    A display name is trimmed; ``None`` or a blank name removes the key.
    """
    details = dict(details)
    for key, value in values.items():
        if isinstance(value, str):
            value = value.strip()
        if value is None or value == "":
            details.pop(key, None)
        else:
            details[key] = value
    return details


def remove_document(case_document_id, user):
    """Soft-delete a case document. The stored file is kept.

    Evidence that pointed at it is unlinked, so no evidence keeps showing a
    document that is no longer part of the case. The case is locked first, as
    every other write does, so this cannot interleave with a change to the
    same document.
    """
    case = get_active_case_item(CaseDocument, case_document_id, user).case
    with editing(case, user) as case:
        correction.check_write(case, user, DOCUMENTS_PART, whole=True)
        # Re-read under the lock: a concurrent write may have removed it.
        document = get_active_case_item(CaseDocument, case_document_id, user)
        deactivate(document, user)
        _relink_evidence(document, None, user)


def replace_document(case_document_id, user, upload):
    """File ``upload`` in place of a case document, of the same type; return the new document.

    The old document is soft-deleted, its file kept, and the evidence linked
    to it is linked to the new one. In correction this is how a flagged
    document is re-uploaded (spec 0024 #5.2); an unflagged one may be replaced
    only when the documents section is open.
    """
    old = get_active_case_item(CaseDocument, case_document_id, user)
    ensure_editable(old.case)
    file_id = _store_file(upload, user, old.case.case_type)
    try:
        with editing(old.case, user) as case:
            # Re-read under the lock: a concurrent write may have removed it.
            old = get_active_case_item(CaseDocument, case_document_id, user)
            # The new file takes the old one's place, links and details included.
            document = CaseDocument(
                case=case,
                document_id=file_id,
                document_type=old.document_type,
                case_participant_id=old.case_participant_id,
                case_evidence_id=old.case_evidence_id,
                additional_details=old.additional_details,
                created_by=user,
                updated_by=user,
            )
            validated_save(document, renamed=DOCUMENT_FIELD_NAMES)
            correction.check_replacement(case, user, old, document)
            deactivate(old, user)
            _relink_evidence(old, document, user)
        return document
    except Exception:
        documents.discard_documents([file_id])
        raise


def _relink_evidence(old, new, user):
    """Point the active evidence linked to document ``old`` at ``new`` (None unlinks it).

    One save per row, not ``update()``, so each change is kept in history.
    """
    for evidence in old.evidence.active():
        evidence.case_document = new
        evidence.updated_by = user
        evidence.save(update_fields=["case_document", "updated_by", "updated_at"])


def _store_file(upload, user, case_type):
    try:
        (file_id,) = documents.store_documents(
            [upload], user_id=user.pk, tags=[DOCUMENT_TAG, case_type]
        )
    except DjangoValidationError as exc:
        raise serializers.ValidationError({"file": exc.messages}) from exc
    return file_id


# Evidence (spec 0021 §5.1)


def validate_evidence(case_type, evidence_type, evidence_info):
    """Raise a 400 unless ``case_type`` accepts ``evidence_type`` and the info is well-formed.

    Missing values are allowed: the completeness check reports them. Return
    the info to store: a ``""`` value is not given (``without_blanks``).
    """
    config = get_config(case_type)
    _require_allowed(evidence_type, tuple(config.evidence_schemas), "evidence_type", case_type)
    evidence_info = without_blanks(evidence_info, config.evidence_schemas[evidence_type])
    _raise_schema_errors(
        evidence_errors(config, evidence_type, evidence_info, complete=False), "evidence_info"
    )
    return evidence_info


def _raise_schema_errors(problems, field):
    """Raise a 400 listing ``problems``, the ways the data sent as ``field`` breaks its schema.

    Each error is reported on the path to the offending value, such as
    ``evidence_info.cheque_number``; one about the object as a whole (a
    missing or unknown key) on ``field`` itself.
    """
    detail = {}
    for problem in problems:
        code = SCHEMA_KEYWORD_ERRORS.get(problem.keyword, api_errors.INVALID).code
        path = f"{field}.{problem.path}" if problem.path else field
        detail.setdefault(path, []).append(ErrorDetail(problem.message, code=code))
    if detail:
        raise serializers.ValidationError(detail)


# Evidence's model fields, by the names the API gives them.
EVIDENCE_FIELD_NAMES = {"case_document": "case_document_id"}


def add_evidence(case_or_draft_id, user, *, evidence_type, evidence_info, case_document_id=None):
    """Add evidence with the next ordinal for its type, creating the case on first save.

    ``CaseEvidence.clean`` checks a linked document is an active document of
    the case, of this evidence's scan type: a cheque's must be a bounced cheque.
    A ``""`` value in ``evidence_info`` is not given (``validate_evidence``).
    """
    evidence_info = validate_evidence(
        get_case_type(case_or_draft_id, user), evidence_type, evidence_info
    )
    # The case lock serialises ordinal assignment.
    with editing_or_creating(case_or_draft_id, user) as case:
        ordinal = next_ordinal(
            CaseEvidence.objects.active().filter(case=case, evidence_type=evidence_type)
        )
        added = correction.changes(
            case, evidence_type, {}, evidence_info, index=ordinal - 1, field="evidence_info"
        )
        correction.check_write(case, user, evidence_type, added, whole=True, field="evidence_type")
        evidence = CaseEvidence(
            case=case,
            case_document_id=case_document_id,
            evidence_type=evidence_type,
            ordinal=ordinal,
            evidence_info=evidence_info,
            created_by=user,
            updated_by=user,
        )
        validated_save(evidence, renamed=EVIDENCE_FIELD_NAMES)
    return evidence


def get_evidence(case_evidence_id, user):
    """Return active evidence on one of ``user``'s cases, or raise ``NotFound``."""
    return get_active_case_item(CaseEvidence, case_evidence_id, user)


def update_evidence(evidence, user, *, evidence_info=_UNSET, case_document_id=_UNSET):
    """Replace ``evidence_info`` and/or (re)link a document; the type cannot change.

    ``case_document_id=None`` unlinks the document; leaving it out keeps the
    current link. This is how a scan uploaded after the evidence was entered is
    linked to it (spec 0020 §11.4). A ``""`` value in ``evidence_info`` is
    not given (``validate_evidence``).
    """
    ensure_editable(evidence.case)
    if evidence_info is not _UNSET:
        evidence_info = validate_evidence(
            evidence.case.case_type, evidence.evidence_type, evidence_info
        )
    with editing(evidence.case, user) as case:
        # Re-read under the lock: a concurrent removal is not undone, and the
        # change is measured against what is stored.
        evidence = get_active_case_item(CaseEvidence, evidence.pk, user)
        fields, changed = ["updated_by", "updated_at"], []
        if evidence_info is not _UNSET:
            changed += correction.changes(
                case,
                evidence.evidence_type,
                evidence.evidence_info,
                evidence_info,
                index=evidence.ordinal - 1,
                field="evidence_info",
            )
            evidence.evidence_info = evidence_info
            fields.append("evidence_info")
        if case_document_id is not _UNSET:
            if case_document_id != evidence.case_document_id:
                changed.append(
                    correction.Change(
                        None,
                        "case_document_id",
                        _str_or_none(evidence.case_document_id),
                        _str_or_none(case_document_id),
                    )
                )
            evidence.case_document_id = case_document_id
            fields.append("case_document")
        correction.check_write(case, user, evidence.evidence_type, changed)
        evidence.updated_by = user
        validated_save(evidence, update_fields=fields, renamed=EVIDENCE_FIELD_NAMES)
    return evidence


def _str_or_none(value):
    return None if value is None else str(value)


def remove_evidence(evidence, user):
    """Soft-delete evidence; documents that supported it are unlinked, as on removing a document."""
    ensure_editable(evidence.case)
    with editing(evidence.case, user) as case:
        correction.check_write(case, user, evidence.evidence_type, whole=True)
        evidence = get_active_case_item(CaseEvidence, evidence.pk, user)
        deactivate(evidence, user)
        unlink(evidence.documents.active(), "case_evidence", user)


# Affidavit


def save_affidavit(case_or_draft_id, user, affidavit):
    """Replace the case's affidavit, creating the case on first save."""
    # Raises 404 before anything is written.
    get_case_type(case_or_draft_id, user)
    with editing_or_creating(case_or_draft_id, user) as case:
        case.affidavit = affidavit
        case.updated_by = user
        case.save(update_fields=["affidavit", "updated_by", "updated_at"])
    return case


# Case details (spec 0021 §5.3)


def get_details(case_id, user):
    """Return every details section of a case ``user`` may read."""
    return get_detail_sections(get_viewable_case(case_id, user))


def get_details_section(case_id, user, section):
    """Return one details section of a case ``user`` may read; ``{}`` before it is first saved."""
    case = get_viewable_case(case_id, user)
    _require_allowed(section, get_config(case.case_type).sections, "section", case.case_type)
    return get_detail_sections(case)[section]


def get_detail_sections(case):
    """Return every details section of ``case``, one key per section."""
    config = get_config(case.case_type)
    detail = config.get_detail_model().objects.filter(case=case).first()
    # A missing row reads as one not yet filled in, rather than a 500.
    return {section: getattr(detail, section) if detail else {} for section in config.sections}


def save_details_section(case_or_draft_id, user, section, data):
    """Replace one details section, creating the case on first save.

    A ``""`` value in ``data`` is not given (``without_blanks``).
    """
    case_type = get_case_type(case_or_draft_id, user)
    config = get_config(case_type)
    _require_allowed(section, config.sections, "section", case_type)
    data = without_blanks(data, config.section_schemas[section])
    _raise_schema_errors(section_errors(config, section, data, complete=False), "data")
    with editing_or_creating(case_or_draft_id, user) as case:
        detail = _get_or_create_detail_row(case, user)
        changed = correction.changes(case, section, getattr(detail, section), data, field="data")
        correction.check_write(case, user, section, changed)
        setattr(detail, section, data)
        detail.updated_by = user
        detail.save(update_fields=[section, "updated_by", "updated_at"])
    return case


def _get_or_create_detail_row(case, user):
    """Return the case's detail row, creating it if missing.

    It is normally created with the case, but a case made another way (the
    admin, a shell) may have none; saving a section then creates it instead
    of failing with a 500.
    """
    detail, _ = (
        get_config(case.case_type)
        .get_detail_model()
        .objects.get_or_create(case=case, defaults={"created_by": user, "updated_by": user})
    )
    return detail
