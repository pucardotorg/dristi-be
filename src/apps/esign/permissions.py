"""Who may sign what (spec 0015 Access, spec 0040 #6.4).

Whether a user may sign an order, an application or a filing is knowledge of
the module that owns that entity, so this module does not hardcode it. Each
signable ``EntityType`` has one owning module, which registers an authorizer
here in code at app-ready time, and this module asks it before the file is
looked up, the document is prepared or anything is stored.

The authorizer contract (ES-3): it is called with ``user``, ``entity_type``,
``entity_id``, ``organization_id`` and ``file_id``. It returns ``True`` to
allow and ``False`` for ``403 E03005``, or raises
``rest_framework.exceptions.NotFound`` (``404 E00105``) when the caller cannot
see the entity (0040 A-1). It compares ``file_id`` with the file the entity is
waiting to have signed and never reads storage, so its answer does not depend
on whether the file exists (ES-11).

Signing fails closed (0040 A-9, ES-2): an entity type with no authorizer cannot
be signed by anyone. There is no settings override (ES-4): who signs is the
owning module's rule, never a deployment setting.
"""

import inspect

from rest_framework.exceptions import NotFound

from .exceptions import ESignNotPermitted

_registry: dict[str, object] = {}

# Keyword arguments every authorizer is called with (ES-3).
AUTHORIZER_ARGUMENTS = ("user", "entity_type", "entity_id", "organization_id", "file_id")


def register_entity_authorizer(entity_type: str, authorizer) -> None:
    """Register ``authorizer`` as the gate for ``entity_type``.

    Raises ``TypeError`` for a callable that cannot be given ``file_id``: an
    authorizer that does not check the exact document would let a signer have
    any PDF signed under an entity they may sign.
    """

    if not callable(authorizer):
        raise TypeError("An entity authorizer must be callable.")
    if not _takes_file_id(authorizer):
        raise TypeError("An entity authorizer must accept a file_id keyword argument.")
    _registry[str(entity_type)] = authorizer


def unregister_entity_authorizer(entity_type: str) -> None:
    """Remove the authorizer registered for ``entity_type``, if any."""

    _registry.pop(str(entity_type), None)


def resolve_authorizer(entity_type: str):
    """Return the authorizer the owning module registered for ``entity_type``, or ``None``."""

    return _registry.get(str(entity_type))


def registered_entity_types() -> frozenset[str]:
    """The entity types that have an authorizer (``esign.E009``)."""

    return frozenset(_registry)


def check_can_sign(*, user, entity_type: str, entity_id: str, organization_id=None, file_id=None):
    """Raise unless ``user`` may sign ``file_id`` for the entity.

    ``ESignNotPermitted`` (``403 E03005``) when there is no authorizer or it
    refuses; a ``NotFound`` the authorizer raises (``404 E00105``) passes
    through unchanged.
    """

    authorizer = resolve_authorizer(entity_type) if entity_type else None
    if authorizer is None:
        raise ESignNotPermitted()

    allowed = authorizer(
        user=user,
        entity_type=entity_type,
        entity_id=entity_id,
        organization_id=organization_id,
        file_id=file_id,
    )
    if not allowed:
        raise ESignNotPermitted()


def can_sign(*, user, entity_type: str, entity_id: str, organization_id=None, file_id=None):
    """Whether ``check_can_sign`` would let ``user`` through, refusals of either kind as ``False``.

    For ``allowed_actions`` (ES-7), which offers only what the endpoint would allow.
    """

    try:
        check_can_sign(
            user=user,
            entity_type=entity_type,
            entity_id=entity_id,
            organization_id=organization_id,
            file_id=file_id,
        )
    except (ESignNotPermitted, NotFound):
        return False
    return True


def _takes_file_id(func) -> bool:
    """Whether ``func`` can be called with ``file_id`` as a keyword argument."""

    try:
        parameters = inspect.signature(func).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(
        (p.name == "file_id" and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY))
        or p.kind == p.VAR_KEYWORD
        for p in parameters
    )
