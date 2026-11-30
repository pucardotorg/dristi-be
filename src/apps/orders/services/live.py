"""The live view of a draft: a change feed everyone with the order open polls (#5.4, ``DFT-02``).

``GET /orders/{id}/changes/?since=<text_version>.<data_version>`` returns ``304`` when
nothing changed; so does an ``If-None-Match`` carrying the last ``ETag``. Push is out
of scope in this version (design decision 21).
"""


def etag(order):
    """The ETag of the order's two versions."""
    return f'"{order.text_version}.{order.data_version}"'


def parse_since(value):
    """Return ``(text_version, data_version)`` from ``"14.6"``, or ``None`` when malformed."""
    try:
        text, data = str(value).strip().removeprefix("W/").strip('"').split(".")
        return int(text), int(data)
    except (ValueError, AttributeError):
        return None


def known_versions(since=None, if_none_match=None):
    """The versions the client may already have: ``since``, else each ETag of ``If-None-Match``.

    Returns a set of ``(text_version, data_version)``; malformed values are left out.
    """
    values = [since] if since else (if_none_match or "").split(",")
    return {versions for value in values if (versions := parse_since(value)) is not None}


def unchanged(order, known):
    """Whether the client already has this order's current versions."""
    return (order.text_version, order.data_version) in known


def matches_anything(since=None, if_none_match=None):
    """Whether, with no ``since``, ``If-None-Match`` is ``*``: any current version (RFC 9110)."""
    return not since and (if_none_match or "").strip() == "*"


def data_known(order, known):
    """Whether the client already has this order's current order data (its ``data_version``)."""
    return any(data == order.data_version for _, data in known)
