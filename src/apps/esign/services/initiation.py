"""Initiation: prepare the PDF, store it, create the transaction, build the request.

Order matters (spec 0015 #2, #9). Everything that can fail without leaving a
trace happens before the row is created, so a failed initiation stores nothing;
once the row exists, a failure is recorded on it as ``FAILURE`` and the prepared
document is kept for a retry.
"""

import logging
import math
import re
from dataclasses import dataclass
from functools import partial

from django.db import IntegrityError
from django.db import transaction as db_transaction
from django.utils import timezone

from .. import conf, permissions
from ..clients import get_file_client, get_pdf_client
from ..clients.pdf import PreparedDocument
from ..constants import (
    ACTIVE_STATUSES,
    EVENT_ESIGN_FAILED,
    EVENT_ESIGN_INITIATED,
    EVENT_PDF_PREPARED,
    EVENT_PLACEHOLDER_STORED,
    EVENT_PROVIDER_REQUEST_BUILT,
    FILE_TAG_ESIGN,
    FILE_TYPE_PDF,
    PDF_CONTENT_TYPE,
    PLACEHOLDER_FILENAME_SUFFIX,
    ESignStatus,
)
from ..exceptions import (
    ESignAbandoned,
    ESignAlreadyInProgress,
    ESignDisabled,
    ESignError,
    ESignMethodNotEnabled,
    ESignNotAPDF,
    ESignRequestBuildFailed,
    ESignSuperseded,
)
from ..log import log_event
from ..models import ESignTransaction
from ..providers import ESignInitiation, registry

# Audit keys that must never be persisted even if a provider offers them. The
# anchored group keeps descriptive metadata (``signature_count``,
# ``certificate_subject``) while dropping the blobs themselves.
SENSITIVE_AUDIT_KEY = re.compile(
    r"secret|password|passphrase|private|pkcs7|aadhaar|otp|keystore"
    r"|(^|_)(key|cert|certificate|signature)$",
    re.IGNORECASE,
)

# Longest audit string persisted; anything longer is a blob, not metadata.
MAX_AUDIT_VALUE_LENGTH = 256


@dataclass(frozen=True)
class InitiationResult:
    """A created transaction together with the form the browser must post."""

    transaction: ESignTransaction
    initiation: ESignInitiation


def resolve_initiation_provider(signing_method: str = ""):
    """Return the provider for a new signing transaction (spec 0038 #4.4).

    Initiation is the only place that chooses a provider. A caller may name a
    ``signing_method``; it must be both registered and enabled (per-state
    ``signingMethods``, or ``ESIGN_ENABLED_METHODS``). With no method named, the
    configured default provider is used.
    """

    if signing_method:
        enabled = conf.enabled_methods()
        if signing_method not in set(registry.names()):
            raise ESignMethodNotEnabled()
        if enabled is not None and signing_method not in set(enabled):
            raise ESignMethodNotEnabled()
        return registry.get(signing_method)
    return registry.get_default()


def initiate_esign(
    *,
    user,
    module: str,
    file_id: str,
    entity_type: str = "",
    entity_id: str = "",
    organization_id=None,
    sign_placeholder: dict | None = None,
    signing_method: str = "",
) -> InitiationResult:
    """Start a signing transaction for ``file_id`` and return the ESP form.

    The entity's authorizer is asked first (spec 0015 Access): the file is
    looked up, the document prepared and anything stored only for a caller it
    allows, so file errors never reach anyone else (ES-11). It is asked again
    in the transaction that creates the attempt, with the entity locked
    (``permissions.lock_entity``): the entity may have left signing while the
    document was prepared (a case returned to draft), and no attempt is then
    created for a superseded file. A refusal there deletes the stored copy.

    A signer who abandoned their own ``PENDING`` attempt (closed the ESP window)
    may start again once it is ``ESIGN_RESTART_COOLDOWN_SECONDS`` old: that
    attempt is failed as ``ESIGN_SUPERSEDED`` when the new one is created, so a
    late callback for it is refused. Anyone else's live attempt, and any
    ``SIGNING`` one, still blocks (``reject_if_in_progress``).
    """

    if not conf.is_enabled():
        raise ESignDisabled()

    if not entity_type or not entity_id:
        # Who may sign is decided per entity, so there is no signing without
        # one (Access, ES-2); the endpoint's serializer refuses it as a 400 too.
        raise ESignError("An entity type and an entity id are required to sign.")

    provider = resolve_initiation_provider(signing_method)
    placeholder = dict(sign_placeholder or {})

    permissions.check_can_sign(
        user=user,
        entity_type=entity_type,
        entity_id=entity_id,
        organization_id=organization_id,
        file_id=file_id,
    )

    # Before any PDF work, so a duplicate call stores nothing; asked again below.
    reject_if_in_progress(file_id=file_id, entity_type=entity_type, entity_id=entity_id, user=user)

    prepared = prepare_document(file_id=file_id, sign_placeholder=placeholder)
    placeholder_file_id = store_placeholder(
        prepared.prepared_document,
        file_id=file_id,
        user=user,
        module=module,
        entity_id=entity_id,
        organization_id=organization_id,
    )

    # The abandoned attempt is replaced only now, once the new document is
    # ready: a preparation or storage failure above leaves it untouched, and
    # failing it and creating its successor commit together.
    try:
        with db_transaction.atomic():
            permissions.lock_entity(entity_type=entity_type, entity_id=entity_id)
            permissions.check_can_sign(
                user=user,
                entity_type=entity_type,
                entity_id=entity_id,
                organization_id=organization_id,
                file_id=file_id,
            )
            abandoned = reject_if_in_progress(
                file_id=file_id, entity_type=entity_type, entity_id=entity_id, user=user
            )
            superseded = _supersede(abandoned, user)
            transaction = ESignTransaction.objects.create(
                organization_id=organization_id,
                module=module,
                entity_type=entity_type,
                entity_id=entity_id,
                signer=user if _is_persisted_user(user) else None,
                provider=provider.name,
                source_file_id=str(file_id),
                placeholder_file_id=placeholder_file_id,
                sign_placeholder=placeholder,
                document_hash=prepared.document_hash,
                signature_field_name=prepared.field_name,
                status=ESignStatus.PENDING.value,
                expires_at=timezone.now() + conf.transaction_ttl(),
                created_by=user if _is_persisted_user(user) else None,
                updated_by=user if _is_persisted_user(user) else None,
            )
    except Exception:
        # Nothing refers to the stored copy once the attempt is not created.
        _discard_placeholder(placeholder_file_id)
        raise
    for old in superseded:
        log_event(
            EVENT_ESIGN_FAILED,
            old,
            failure_code=old.failure_code,
            superseded_by=str(transaction.pk),
        )

    initiation = build_provider_request(transaction, provider=provider)

    log_event(
        EVENT_ESIGN_INITIATED,
        transaction,
        entity_type=transaction.entity_type,
        entity_id=transaction.entity_id,
        attempt_count=transaction.attempt_count,
    )
    return InitiationResult(transaction=transaction, initiation=initiation)


def own_signer_name(sign_placeholder: dict, user) -> dict:
    """Return the placement with the signer's own name as the visible signer (ES-10).

    "Digitally signed by …" identifies the signer, so wherever the placement
    comes from the client it is taken from the account, never the request: a
    signer allowed to sign an entity cannot make the signed PDF show someone
    else's name. Without a name on the account the line is left out.
    """

    placeholder = {key: value for key, value in sign_placeholder.items() if key != "signer_name"}
    name = (getattr(user, "name", "") or "").strip()
    if name:
        placeholder["signer_name"] = name
    return placeholder


def reject_if_in_progress(
    *, file_id: str, entity_type: str, entity_id: str, user=None
) -> list[str]:
    """Refuse a fresh initiation while the document is already being signed.

    Checked before any PDF work so a duplicate call stores nothing. A retry of
    a failed/expired attempt goes through ``_retry`` instead, which reuses the
    prepared document; this guard only blocks a *new* attempt stacking on top of
    a live one. It is an application-level check: initiation asks again with
    the entity locked (``permissions.lock_entity``), which closes the window
    between two simultaneous initiations only for an entity type that
    registered a lock — the common case it targets is a client calling
    ``_esign`` repeatedly.

    With ``user`` (initiation only), live attempts that are all ``PENDING`` and
    all that user's own do not block once the newest is older than
    ``ESIGN_RESTART_COOLDOWN_SECONDS``: their ids are returned, for initiation
    to supersede once the new attempt is ready. Inside the cooldown the restart
    is refused, saying how long is left. A ``SIGNING`` attempt (the ESP has
    answered), or anyone else's, still raises. Without ``user`` (``_retry``),
    every live attempt blocks and the list is always empty.
    """

    live = list(
        ESignTransaction.objects.filter(
            source_file_id=str(file_id),
            entity_type=entity_type,
            entity_id=entity_id,
            status__in=ACTIVE_STATUSES,
        ).values_list("pk", "status", "signer_id", "created_at")
    )
    if not live:
        return []
    own = _is_persisted_user(user) and all(
        status == ESignStatus.PENDING.value and signer_id == user.pk
        for _, status, signer_id, _ in live
    )
    if not own:
        raise ESignAlreadyInProgress()
    wait = restart_wait(max(created_at for *_, created_at in live))
    if wait:
        raise ESignAlreadyInProgress(
            f"A signing request for this document is already in progress. "
            f"You can start again in {wait} seconds."
        )
    return [pk for pk, *_ in live]


def _discard_placeholder(placeholder_file_id: str) -> None:
    """Delete a stored copy no attempt refers to; a storage failure is only logged."""

    try:
        get_file_client().delete(placeholder_file_id)
    except Exception as exc:
        # Never hides the refusal being raised; the sweep cannot find it, so say so.
        log_event(
            EVENT_ESIGN_FAILED,
            None,
            level=logging.WARNING,
            failure_code=getattr(exc, "code", type(exc).__name__),
            detail="initiation refused; the stored placeholder could not be deleted",
            orphaned_placeholder_file_id=placeholder_file_id,
        )


def restart_wait(started_at, now=None) -> int:
    """Whole seconds left before a signer may restart an attempt started at ``started_at``.

    0 once ``ESIGN_RESTART_COOLDOWN_SECONDS`` has passed (or is 0).
    """

    now = now or timezone.now()
    remaining = (started_at + conf.restart_cooldown() - now).total_seconds()
    return max(0, math.ceil(remaining))


def _supersede(pks: list[str], user) -> list[ESignTransaction]:
    """Fail ``user``'s own abandoned ``PENDING`` attempts, under row locks.

    Each row is checked again once locked: if its callback has meanwhile moved
    it to ``SIGNING``, or it is no longer this user's, the restart is refused
    rather than throwing away a signature in flight. A row that has meanwhile
    become terminal needs nothing. Must run inside a transaction.
    """

    superseded = []
    if not pks:
        return superseded
    for row in ESignTransaction.objects.select_for_update().filter(pk__in=pks).order_by("pk"):
        if row.status != ESignStatus.PENDING.value:
            if row.status == ESignStatus.SIGNING.value:
                raise ESignAlreadyInProgress()
            continue
        if row.signer_id != user.pk:
            raise ESignAlreadyInProgress()
        error = ESignSuperseded()
        row.mark_failed(error.code, error.message)
        superseded.append(row)
    return superseded


def abandon_pending(*, entity_type: str, entity_id: str) -> list[ESignTransaction]:
    """Abandon every ``PENDING`` attempt of an entity that is leaving signing.

    For the owning module, when the document will not be signed any more (a
    case returned to draft, switched to paper or deleted): each attempt is
    failed as ``ESIGN_ABANDONED``, so a late callback for it is refused and can
    never produce a signature. An attempt already ``SIGNING`` (the ESP has
    answered and the signature is being embedded) is not touched: it is
    returned for the caller to refuse, rather than throwing away a signature in
    flight. Runs inside the caller's transaction, under row locks; each
    abandonment is logged once that transaction commits, so a step the caller
    then rolls back logs none.
    """

    in_flight = []
    for row in (
        ESignTransaction.objects.select_for_update()
        .filter(entity_type=entity_type, entity_id=str(entity_id), status__in=ACTIVE_STATUSES)
        .order_by("pk")
    ):
        if row.status == ESignStatus.SIGNING.value:
            in_flight.append(row)
            continue
        error = ESignAbandoned()
        row.mark_failed(error.code, error.message)
        db_transaction.on_commit(
            partial(log_event, EVENT_ESIGN_FAILED, row, failure_code=error.code)
        )
    return in_flight


def prepare_document(*, file_id: str, sign_placeholder: dict) -> PreparedDocument:
    """Fetch the source PDF and have the PDF Service reserve a container."""

    files = get_file_client()
    metadata = files.get_metadata(file_id)
    content_type = (metadata.get("content_type") or "").split(";")[0].strip().lower()
    if content_type != PDF_CONTENT_TYPE:
        raise ESignNotAPDF()

    content = files.get_content(file_id)
    prepared = get_pdf_client().prepare_for_signing(content, sign_placeholder)
    log_event(
        EVENT_PDF_PREPARED,
        None,
        source_file_id=str(file_id),
        field_name=prepared.field_name,
    )
    return prepared


def store_placeholder(
    document: bytes,
    *,
    file_id: str,
    user,
    module: str,
    entity_id: str = "",
    organization_id=None,
) -> str:
    """Store the prepared PDF as a new file and return its id."""

    placeholder_file_id = get_file_client().upload(
        document,
        filename=f"{file_id}{PLACEHOLDER_FILENAME_SUFFIX}",
        file_type=FILE_TYPE_PDF,
        user_id=actor_id(user),
        organization_id=organization_id,
        tags=artefact_tags(module=module, entity_id=entity_id),
    )
    log_event(
        EVENT_PLACEHOLDER_STORED,
        None,
        module=module,
        placeholder_file_id=placeholder_file_id,
    )
    return placeholder_file_id


def build_provider_request(transaction: ESignTransaction, *, provider=None) -> ESignInitiation:
    """Ask the provider for the ESP form and persist its correlation id."""

    provider = provider or registry.get(transaction.provider)
    try:
        initiation = provider.build_initiation(transaction, transaction.document_hash)
    except ESignError as exc:
        _fail(transaction, exc)
        raise
    except Exception as exc:
        error = ESignRequestBuildFailed()
        _fail(transaction, error)
        raise error from exc

    transaction.provider_transaction_id = initiation.provider_transaction_id
    transaction.request_audit = safe_audit(initiation.request_audit)
    try:
        # Its own transaction, so a duplicate id does not leave an outer
        # atomic block unusable for the failure we are about to record.
        with db_transaction.atomic():
            transaction.save(
                update_fields=["provider_transaction_id", "request_audit", "updated_at"]
            )
    except IntegrityError as exc:
        transaction.refresh_from_db(fields=["provider_transaction_id"])
        error = ESignRequestBuildFailed(
            "A signing request with this transaction id already exists."
        )
        _fail(transaction, error)
        raise error from exc

    log_event(
        EVENT_PROVIDER_REQUEST_BUILT,
        transaction,
        esign_url=initiation.esign_url,
        form_field_names=sorted(initiation.form_fields),
    )
    return initiation


def artefact_tags(*, module: str, entity_id: str = "") -> list[str]:
    """Return the discovery tags for an eSign artefact (spec 0015 #4.2).

    ``esign``, the module and the entity id — the three values a support query
    through ``search_file()`` starts from.
    """

    tags = [FILE_TAG_ESIGN]
    for value in (module, entity_id):
        if value:
            tags.append(str(value))
    return tags


def actor_id(user) -> str:
    """Return the user id to record against an upload, or the system actor."""

    if _is_persisted_user(user):
        return str(user.pk)
    return conf.system_actor_id()


def safe_audit(audit) -> dict:
    """Return a JSON-safe audit dict with sensitive keys removed."""

    if not isinstance(audit, dict):
        return {}
    cleaned = {}
    for key, value in audit.items():
        name = str(key)
        if SENSITIVE_AUDIT_KEY.search(name):
            continue
        if isinstance(value, dict):
            cleaned[name] = safe_audit(value)
        elif isinstance(value, list | tuple):
            cleaned[name] = [
                _safe_audit_value(item)
                for item in value
                if isinstance(item, str | int | float | bool)
            ]
        elif value is None or isinstance(value, str | int | float | bool):
            cleaned[name] = _safe_audit_value(value)
        else:
            cleaned[name] = _safe_audit_value(str(value))
    return cleaned


def _safe_audit_value(value):
    """Truncate audit strings so a blob can never be persisted as metadata."""

    if isinstance(value, str) and len(value) > MAX_AUDIT_VALUE_LENGTH:
        return value[:MAX_AUDIT_VALUE_LENGTH]
    return value


def _fail(transaction: ESignTransaction, error: ESignError) -> None:
    """Record ``error`` on ``transaction`` and log the failure."""

    transaction.mark_failed(error.code, error.message, response_audit=transaction.response_audit)
    log_event(EVENT_ESIGN_FAILED, transaction, failure_code=error.code)


def _is_persisted_user(user) -> bool:
    """Whether ``user`` is a saved account that can be referenced by a row."""

    return bool(user is not None and getattr(user, "pk", None) and user.is_authenticated)
