"""A person's own templates (#3.6, ``templates.md``): per person, case-insensitively unique by name.

A template is a name and formatted text (``TMP-01``, ``TMP-02``) that only its
owner sees and maintains (``TMP-13``). Its scope is also its case type — one, or
every case type when empty (``TMP-09``, ``TMP-12``) — and the screens it is
offered on, which are the screen it was created on and never chosen
(``TMP-14``). On the order text it has no variables and is inserted with a
typing shortcut (``TMP-15``, ``TMP-17``): which key calls it up is the editor's.
"""

from django.db import IntegrityError, transaction
from rest_framework.exceptions import NotFound

from apps.api.errors import BusinessError

from .. import errors
from ..enums import TEMPLATE_SCREEN_ORDER_TEXT
from ..models import TextTemplate
from . import common


def list_for(owner, *, screen="", case_type=None, search=""):
    """The caller's own templates, by name (``TMP-13``).

    ``screen`` keeps those offered on that screen. ``case_type`` keeps those for
    that case type or for every case type (``TMP-12``); ``None`` keeps all.
    """
    rows = TextTemplate.objects.filter(owner=owner)
    if search:
        rows = rows.filter(name__icontains=search)
    if case_type is not None:
        rows = rows.filter(case_type__in=["", case_type])
    # ``screens`` is a JSON list, filtered here: it holds a handful of values per person.
    return [row for row in rows.order_by("name") if not screen or screen in row.screens]


def create(owner, *, name, body, case_type="", screen=TEMPLATE_SCREEN_ORDER_TEXT):
    """Add a template, offered on the screen it was created on (``TMP-14``)."""
    try:
        with transaction.atomic():
            return TextTemplate.objects.create(
                owner=owner,
                name=name,
                body=common.clean_text(body, field="body"),
                case_type=case_type or "",
                screens=[screen],
                created_by=owner,
                updated_by=owner,
            )
    except IntegrityError as exc:
        raise BusinessError(errors.TEMPLATE_NAME_TAKEN, field="name") from exc


def _own(owner, template_id, *, lock=False):
    rows = TextTemplate.objects.select_for_update() if lock else TextTemplate.objects
    row = rows.filter(pk=template_id, owner=owner).first()
    if row is None:
        raise NotFound("Template not found.")
    return row


def update(owner, template_id, **changes):
    """Change a template's name, text or case type; only its owner may (``TMP-13``).

    Its screens are not the user's to change (``TMP-14``).
    """
    # The row is read under its lock and only the fields this call changes are written,
    # so an overlapping edit of another field of the same template is never overwritten.
    fields = ["updated_by", "updated_at"]
    try:
        with transaction.atomic():
            row = _own(owner, template_id, lock=True)
            if "name" in changes:
                row.name = changes["name"]
                fields.append("name")
            if "body" in changes:
                row.body = common.clean_text(changes["body"], field="body")
                fields.append("body")
            if "case_type" in changes:
                row.case_type = changes["case_type"] or ""
                fields.append("case_type")
            row.updated_by = owner
            row.save(update_fields=fields)
    except IntegrityError as exc:
        raise BusinessError(errors.TEMPLATE_NAME_TAKEN, field="name") from exc
    return row


def delete(owner, template_id):
    """Remove a template; only its owner may."""
    _own(owner, template_id).delete()
