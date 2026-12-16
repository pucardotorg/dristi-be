"""What the signer may do next with a transaction (spec 0015 Access, ES-7).

``allowed_actions`` is built from the same checks the endpoints make, so the
UI never offers an action that the endpoint would refuse (spec 0040 A-8).
Initiation needs none: its ``completion`` field already tells the browser the
next step (spec 0038 #6.1).
"""

from .. import conf, permissions
from ..constants import ESignStatus
from ..exceptions import ESignAlreadyInProgress, ESignError
from ..models import ESignTransaction
from ..providers import Completion, registry
from .initiation import reject_if_in_progress

RETRY = "retry"
COMPLETE = "complete"


def allowed_actions(transaction: ESignTransaction) -> list[str]:
    """Return the actions the transaction's signer may take on it now."""

    actions = []
    if can_retry(transaction):
        actions.append(RETRY)
    if can_complete(transaction):
        actions.append(COMPLETE)
    return actions


def can_retry(transaction: ESignTransaction) -> bool:
    """Whether ``POST _retry/`` would start a new attempt (``recovery.retry_transaction``).

    E-sign is enabled, the row's own provider is still registered (retry never
    falls back to the default), the row is ``FAILURE``/``EXPIRED``, not yet
    retried, has attempts left, no other attempt on the same document is live
    (the ``409 E03011`` check retry makes), and the entity's authorizer still
    allows the signer.
    """

    if transaction.signer is None:
        # Retry is asked again for the signer; with none, the endpoint has no one to ask for.
        return False
    if not conf.is_enabled():
        # Retry is refused with ``503 E03026``; ``complete`` still finishes in-flight signatures.
        return False
    try:
        registry.get(transaction.provider)
    except ESignError:
        return False
    if not transaction.is_retryable or transaction.retries.exists():
        return False
    if transaction.attempt_count + 1 > conf.max_attempts():
        return False
    try:
        reject_if_in_progress(
            file_id=transaction.source_file_id,
            entity_type=transaction.entity_type,
            entity_id=transaction.entity_id,
        )
    except ESignAlreadyInProgress:
        return False
    return permissions.can_sign(
        user=transaction.signer,
        entity_type=transaction.entity_type,
        entity_id=transaction.entity_id,
        organization_id=transaction.organization_id,
        file_id=transaction.source_file_id,
    )


def can_complete(transaction: ESignTransaction) -> bool:
    """Whether ``POST _complete/`` would accept a client signature (spec 0038 #6.3).

    Its provider completes with a client signature and the row is ``PENDING``
    within its window.
    """

    if transaction.status != ESignStatus.PENDING.value:
        return False
    try:
        provider = registry.get(transaction.provider)
    except ESignError:
        return False
    return (
        Completion.CLIENT_SIGNATURE in provider.completion and transaction.is_callback_window_open()
    )
