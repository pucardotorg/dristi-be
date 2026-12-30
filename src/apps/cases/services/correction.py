"""Writes to a case sent back for correction (spec 0024 #5).

The court stores what the filer may change as the case's correction scope:
``mode = ALL`` opens everything; ``MARKED`` opens only the flagged values
(``fields``, plus the ``required`` ones), whole sections (``sections``), single
parties (``records``) and flagged documents (``documents``), named by the
court's refs (``CHQ-3[0]``, ``LDN``, ``ACC[1]``). The case type's ``correction_sections`` and ``correction_fields``
translate a write into those refs.

Every write path calls ``check_write`` (or ``check_replacement``) on the locked
case before it saves. Outside correction that does nothing. In correction it
refuses a write outside the scope with ``FIELD_NOT_OPEN_FOR_CORRECTION``,
records that the filer changed something, and sends ``case_field_changed``
(or ``case_document_replaced``) in the write's transaction.

One write is taken whatever the scope: replacing a complainant's advocate who
can no longer sign (``may_add_advocate``, ``may_end_representation``,
``may_file_vakalatnama``). Otherwise a case whose only
advocate was rejected or deactivated after filing could never be signed again
when the court left the advocates section closed (spec 0044 #5.1).
"""

from dataclasses import dataclass

from apps.api.errors import BusinessError

from .. import errors, signals
from ..models import (
    Case,
    CaseDocument,
    CaseEvidence,
    CaseParticipant,
    CaseStatus,
    ParticipantRole,
    PoaMandate,
    Representation,
)
from .case_types import AFFIDAVIT_PART, DOCUMENTS_PART, DocumentType, get_config

SCOPE_KEY = "correction"
ALL = "ALL"
# In the scope: the complainants whose advocate who can no longer sign is
# being replaced (``may_add_advocate``), each with the representations they
# had when it began.
REPLACEMENTS_KEY = "advocate_replacements"
# In the scope: the ids of the complainants who stopped appearing in person in
# this correction, and so may be given advocates and their vakalatnama.
ADVOCATES_FOR = "advocates_for"
# Likewise the complainants who gave a power of attorney in this correction, and
# so may be given a holder, with the holder's ID card and the POA document.
POA_FOR = "poa_for"


# The scope, kept on the detail row until the case model has a place for it


def open_for_correction(case, scope, round_id):
    """Store what the filer may change while the case is in correction."""
    row = _detail_row(case)
    row.additional_details[SCOPE_KEY] = {**scope, "round_id": str(round_id)}
    row.save(update_fields=["additional_details", "updated_at"])


def close_correction(case):
    """Clear the correction scope."""
    row = _detail_row(case)
    if row.additional_details.pop(SCOPE_KEY, None) is not None:
        row.save(update_fields=["additional_details", "updated_at"])


def get_scope(case):
    """Return the stored correction scope, or None."""
    return _detail_row(case).additional_details.get(SCOPE_KEY)


def mark_changed(case):
    """Record that the filer changed something during correction."""
    row = _detail_row(case)
    scope = row.additional_details.get(SCOPE_KEY)
    if scope is not None and not scope.get("changed"):
        scope["changed"] = True
        row.save(update_fields=["additional_details", "updated_at"])


def require(case, refs):
    """Add ``refs`` to the fields the filer must answer, and so may write, in this correction."""
    if case.status != CaseStatus.PENDING_CORRECTION or not refs:
        return
    row = _detail_row(case)
    scope = row.additional_details.get(SCOPE_KEY)
    if scope is None:
        return
    required = scope.setdefault("required", [])
    missing = [ref for ref in refs if ref not in required]
    if missing:
        required.extend(missing)
        row.save(update_fields=["additional_details", "updated_at"])


def set_open_for(case, key, participant_id, is_open):
    """Open, or close, what ``key`` (``ADVOCATES_FOR``, ``POA_FOR``) lets ``participant_id`` be given."""
    row = _detail_row(case)
    scope = row.additional_details.get(SCOPE_KEY)
    if scope is None:
        return
    others = [pk for pk in scope.get(key, []) if pk != str(participant_id)]
    scope[key] = [*others, str(participant_id)] if is_open else others
    row.save(update_fields=["additional_details", "updated_at"])


def _open_for(scope, key, participant_ids):
    """Return whether ``scope`` opens ``key`` for every one of ``participant_ids``."""
    wanted = {str(pk) for pk in participant_ids if pk}
    return bool(wanted) and wanted <= set(scope.get(key, ()))


def _document_open(scope, document_type, participant_id):
    """Return whether ``scope`` opens the ``document_type`` of ``participant_id`` for their new answer.

    A vakalatnama and a POA document are the represented party's; an ID card
    counts only as a POA holder's, for those they act for.
    """
    if document_type == DocumentType.VAKALATNAMA:
        return _open_for(scope, ADVOCATES_FOR, [participant_id])
    if document_type == DocumentType.POA_DOCUMENT:
        return _open_for(scope, POA_FOR, [participant_id])
    if document_type == DocumentType.IDENTITY_PROOF and participant_id:
        represented = PoaMandate.objects.active().filter(poa_participant=participant_id)
        return _open_for(
            scope, POA_FOR, represented.values_list("represented_participant", flat=True)
        )
    return False


def _open_document(case, document_id):
    """Add ``document_id`` to the documents the scope opens."""
    row = _detail_row(case)
    scope = row.additional_details.get(SCOPE_KEY)
    if scope is not None and document_id not in scope.setdefault("documents", []):
        scope["documents"].append(document_id)
        row.save(update_fields=["additional_details", "updated_at"])


def _detail_row(case):
    model = get_config(case.case_type).get_detail_model()
    return model.objects.get_or_create(case=case)[0]


# Replacing an advocate who can no longer sign


def _replacements(case):
    """Return ``(detail row, scope, recorded replacements)``, or ``None`` outside correction."""
    if case.status != CaseStatus.PENDING_CORRECTION:
        return None
    row = _detail_row(case)
    scope = row.additional_details.get(SCOPE_KEY)
    if scope is None:
        return None
    return row, scope, scope.get(REPLACEMENTS_KEY) or {}


def _record(case, found, client_ids):
    """Record each of ``client_ids`` not yet recorded, with the representations they have now."""
    row, scope, recorded = found
    started = {str(pk) for pk in client_ids} - set(recorded)
    if not started:
        return
    current = {}
    for client_id, pk in (
        Representation.objects.active()
        .filter(case=case, case_participant_id__in=started)
        .values_list("case_participant_id", "pk")
    ):
        current.setdefault(str(client_id), []).append(str(pk))
    scope[REPLACEMENTS_KEY] = {
        **recorded,
        **{pk: {"representations": sorted(current.get(pk, []))} for pk in sorted(started)},
    }
    row.save(update_fields=["additional_details", "updated_at"])


def _signing_clients(case):
    """The active complainants of ``case`` with an advocate who can sign."""
    from .signing import signing_representations

    return {str(rep.case_participant_id) for rep in signing_representations(case)}


def _stranded(case):
    from .signing import clients_without_signing_advocate

    return {str(pk) for pk in clients_without_signing_advocate(case)}


def _new_representations(case, recorded, client_id):
    """The active representations of ``client_id`` added since their replacement began."""
    start = set(recorded[str(client_id)]["representations"])
    return [
        rep
        for rep in Representation.objects.active().filter(case=case, case_participant_id=client_id)
        if str(rep.pk) not in start
    ]


def may_add_advocate(case, client_ids):
    """Whether an advocate for ``client_ids`` replaces one who can no longer sign.

    In correction, an advocate may be added whatever the scope for complainants
    with no advocate who can sign: their advocates were all rejected,
    deactivated or made clerks (``signing.clients_without_signing_advocate``),
    or the filer has ended them in this replacement. Checked at the write, not
    opened at send back, so an advocate deactivated during the correction is
    covered too. Only those complainants, and only until one of their advocates
    can sign: a write naming anyone else follows the scope. Whether the state's
    rule has advocates sign is not asked: an advocate who cannot act is replaced
    either way. Records each complainant (``replacement_problems``). Call with
    the locked case, in the write's transaction, before the write.
    """
    found = _replacements(case)
    if found is None or not client_ids:
        return False
    client_ids = {str(pk) for pk in client_ids}
    affected = (_stranded(case) | set(found[2])) - _signing_clients(case)
    if not client_ids <= affected:
        return False
    _record(case, found, client_ids)
    return True


def may_end_representation(case, representation):
    """Whether ending ``representation`` is part of replacing an advocate who can no longer sign.

    In correction, whatever the scope: a complainant's representation whose
    advocate can no longer sign, or one added in this replacement (so a wrong
    choice can be undone). Records the complainant, so their new advocate can
    then be added (``may_add_advocate``). As ``may_add_advocate``, call before
    the write.
    """
    from .signing import signing_representations

    found = _replacements(case)
    if found is None:
        return False
    client_id = str(representation.case_participant_id)
    recorded = found[2]
    if client_id in recorded:
        if str(representation.pk) not in recorded[client_id]["representations"]:
            return True
    if representation.case_participant.role != ParticipantRole.COMPLAINANT:
        return False
    if representation.pk in {rep.pk for rep in signing_representations(case)}:
        return False
    _record(case, found, [client_id])
    return True


def may_file_vakalatnama(case, client_id):
    """Whether ``client_id``'s vakalatnama may be added, replaced or removed whatever the scope.

    While their advocate who can no longer sign is being replaced: they have no
    advocate who can sign, or one was added in this replacement and needs its
    vakalatnama. As ``may_add_advocate``, call before the write.
    """
    found = _replacements(case)
    if found is None or client_id is None:
        return False
    client_id = str(client_id)
    recorded = found[2]
    if client_id in recorded and _new_representations(case, recorded, client_id):
        return True
    if client_id not in (_stranded(case) | set(recorded)) - _signing_clients(case):
        return False
    _record(case, found, [client_id])
    return True


def replacement_problems(case):
    """Return ``(field, message)`` for each replacement advocate whose vakalatnama is not filed.

    A complainant given a new advocate in a replacement needs a vakalatnama
    uploaded after their newest advocate was added. An earlier one -- the old
    advocate's, or an earlier replacement's -- still passes the completeness
    check, and must not be signed again as the new advocate's. Nothing
    outside correction.
    """
    found = _replacements(case)
    if found is None or not found[2]:
        return []
    recorded = found[2]
    problems = []
    for client in (
        CaseParticipant.objects.active()
        .filter(case=case, pk__in=recorded, role=ParticipantRole.COMPLAINANT)
        .order_by("ordinal")
    ):
        new = _new_representations(case, recorded, client.pk)
        if not new:
            continue
        newest = max(rep.created_at for rep in new)
        filed = (
            CaseDocument.objects.active()
            .filter(
                case=case,
                case_participant=client,
                document_type=DocumentType.VAKALATNAMA,
                created_at__gt=newest,
            )
            .exists()
        )
        if not filed:
            problems.append(
                (
                    f"documents.{DocumentType.VAKALATNAMA}",
                    f"Complainant #{client.ordinal}'s new advocate has no vakalatnama "
                    "uploaded since they were added.",
                )
            )
    return problems


# Checking writes


@dataclass(frozen=True)
class Change:
    """One changed value: its court ref (None if it has none), its request field and values."""

    ref: str | None
    field: str
    old: object
    new: object


def changes(case, part, old, new, *, index=None, field=""):
    """Return a ``Change`` for each key whose value differs between the dicts ``old`` and ``new``.

    ``index`` is the record index of an evidence item, carried in its refs;
    ``field`` the request field the dicts were sent as.
    """
    field_ids = get_config(case.case_type).correction_fields
    old, new = old or {}, new or {}
    found = []
    for key in sorted(old.keys() | new.keys()):
        if old.get(key) == new.get(key):
            continue
        name = f"{field}.{key}" if field else key
        # A list of records whose values are fields of their own
        # (``other_complaints.court``): each changes as the list of its values.
        columns = {
            mapped[len(key) + 1 :]: field_id
            for (mapped_part, mapped), field_id in field_ids.items()
            if mapped_part == part and mapped.startswith(f"{key}.")
        }
        if columns:
            was, now = old.get(key) or [], new.get(key) or []
            split = [
                Change(field_id, name, column_was, column_now)
                for column, field_id in sorted(columns.items())
                if (column_was := [item.get(column) for item in was])
                != (column_now := [item.get(column) for item in now])
            ]
            found.extend(split or [Change(None, name, old.get(key), new.get(key))])
            continue
        field_id = field_ids.get((part, key))
        ref = field_id if field_id is None or index is None else f"{field_id}[{index}]"
        found.append(Change(ref, name, old.get(key), new.get(key)))
    return found


def changes_since(case, moment):
    """Return a ``Change`` for each value of the filing that differs from what it was at ``moment``.

    Read from the history tables, which keep every saved version. It covers
    the values with a field of their own: evidence, details sections and the
    affidavit, not the parties. A value put back is not a change, nor is one
    that never applied (``CaseTypeConfig.applicable``). Evidence is matched by
    its type and number, as its refs are, so an item added or removed changes
    each of its values.
    """
    config = get_config(case.case_type)

    def before(model, **lookup):
        """Return each row's version at ``moment``, the latest saved by then."""
        found = {}
        versions = model.history.filter(history_date__lte=moment, **lookup)
        for version in versions.order_by("history_date", "history_id"):
            found[getattr(version, model._meta.pk.attname)] = version
        # A deleted row's last version is its deletion.
        return [version for version in found.values() if version.history_type != "-"]

    def items(rows):
        return {
            (row.evidence_type, row.ordinal): config.applicable(
                row.evidence_type, row.evidence_info
            )
            for row in rows
            if row.is_active
        }

    found = []
    old = items(before(CaseEvidence, case_id=case.pk))
    new = items(CaseEvidence.objects.active().filter(case=case))
    for part, ordinal in sorted(old.keys() | new.keys()):
        key = (part, ordinal)
        found += changes(case, part, old.get(key), new.get(key), index=ordinal - 1)
    model = config.get_detail_model()
    was = next(iter(before(model, case_id=case.pk)), None)
    now = model.objects.filter(case=case).first()
    for section in config.sections:
        found += changes(
            case,
            section,
            config.applicable(section, getattr(was, section, None) or {}),
            config.applicable(section, getattr(now, section, None) or {}),
        )
    for version in before(Case, id=case.pk):
        found += changes(
            case, AFFIDAVIT_PART, {"affidavit": version.affidavit}, {"affidavit": case.affidavit}
        )
    return [change for change in found if change.ref is not None]


def check_write(
    case, actor, part, changed=(), *, whole=False, field=None, records=(), permitted=False
):
    """Refuse a write to ``part`` of a case in correction that is outside its scope.

    ``changed`` are the values the write changes. ``whole`` is a write that
    adds or removes an item, or changes one with no fields of its own (a
    party), so needs its whole section open; ``field`` is the request field it
    is refused on. An item may also be added when the court flagged one of the
    values it fills (a missing return memo's dates): ``changed`` then holds
    the new item's values. ``records`` are the court's record indexes of the
    party an edit changes: a flag on one of that party's values opens it
    (``records`` in the scope). Without ``whole`` they are the parties the
    values belong to (an accused's process choices): one of them being open is
    enough, but the write answers none of its flags. ``permitted`` takes the
    write whatever the scope (``may_add_advocate`` and the like); it is still
    recorded and announced. A write that changes nothing passes, and so does
    anything outside correction.
    """
    if case.status != CaseStatus.PENDING_CORRECTION or not (whole or changed):
        return
    scope = get_scope(case) or {}
    config = get_config(case.case_type)
    section = config.correction_sections.get(part)
    if not permitted and scope.get("mode") != ALL and section not in scope.get("sections", ()):
        opened = open_refs(case, scope)
        open_records = set(scope.get("records", ()))
        record_open = any(f"{section}[{index}]" in open_records for index in records)
        if whole:
            if not (record_open or any(change.ref in opened for change in changed)):
                raise BusinessError(errors.FIELD_NOT_OPEN_FOR_CORRECTION, field=field)
        elif not record_open:
            for change in changed:
                if change.ref is None or change.ref not in opened:
                    raise BusinessError(errors.FIELD_NOT_OPEN_FOR_CORRECTION, field=change.field)
    mark_changed(case)
    if whole:
        # The item's own values answer their field flags; the item answers its section.
        changed = [change for change in changed if change.ref is not None]
        changed.append(Change(None, field, None, None))
    for change in changed:
        signals.case_field_changed.send(
            sender=Case,
            case_id=case.pk,
            field_ref=change.ref,
            section=section,
            old=change.old,
            new=change.new,
            actor=actor,
            records=tuple(records) if whole else (),
        )


def section_open(case, part):
    """Return whether the correction opens the whole section of ``part``, or everything."""
    scope = get_scope(case) or {}
    section = get_config(case.case_type).correction_sections.get(part)
    return scope.get("mode") == ALL or section in scope.get("sections", ())


def check_client_write(case, actor, part, key, participant_ids, *, permitted=False):
    """Refuse adding or removing whoever acts for ``participant_ids`` outside the scope.

    ``part`` is the advocates or the POA holders. Its section being open is
    enough, as for any item (``check_write``). So is ``key`` being open for
    every one of ``participant_ids`` (``set_open_for``): the change of answer
    that opened it already answered its flag, so this answers none.
    ``permitted`` is as in ``check_write``.
    """
    if (
        case.status == CaseStatus.PENDING_CORRECTION
        and not section_open(case, part)
        and _open_for(get_scope(case) or {}, key, participant_ids)
    ):
        mark_changed(case)
        return
    check_write(case, actor, part, whole=True, permitted=permitted)


def check_document_write(
    case, actor, document_type, participant_id, *, field=None, permitted=False
):
    """Refuse adding or removing a document outside the scope.

    The documents section being open is enough, or a new answer of the party
    needing the document (``_document_open``), as in ``check_client_write``.
    ``permitted`` is as in ``check_write``.
    """
    if (
        case.status == CaseStatus.PENDING_CORRECTION
        and not section_open(case, DOCUMENTS_PART)
        and _document_open(get_scope(case) or {}, document_type, participant_id)
    ):
        mark_changed(case)
        return
    check_write(case, actor, DOCUMENTS_PART, whole=True, field=field, permitted=permitted)


def check_field_open(case, part, key, index):
    """Refuse changing ``key`` of record ``index`` unless the court flagged that very field.

    For a value of a party that a flag on another of its values does not open
    (its type, whether it appears in person, or whether it gave a power of
    attorney). The field being one the filer must now answer (``require_field``),
    or its section, or everything, being open is enough too. It only checks:
    the write itself still goes through ``check_write``.
    """
    if case.status == CaseStatus.PENDING_CORRECTION and not field_open(case, part, key, index):
        raise BusinessError(errors.FIELD_NOT_OPEN_FOR_CORRECTION, field=key)


def field_open(case, part, key, index):
    """Return whether the correction opens ``key`` of record ``index``; see ``check_field_open``."""
    if section_open(case, part):
        return True
    scope = get_scope(case) or {}
    opened = {*scope.get("fields", ()), *scope.get("required", ())}
    return _field_ref(case, part, key, index) in opened


def require_field(case, part, key, index):
    """Let the filer answer ``key`` of record ``index``, which their new answer made apply."""
    require(case, [_field_ref(case, part, key, index)])


def _field_ref(case, part, key, index):
    return f"{get_config(case.case_type).correction_fields[(part, key)]}[{index}]"


def open_refs(case, scope):
    """Return the field refs ``scope`` opens, with the rest of each one's group.

    The groups are the schemas' conditions (``condition_groups``) and any
    others the case type lists (``correction_groups``).
    """
    config = get_config(case.case_type)
    refs = {*scope.get("fields", ()), *scope.get("required", ())}
    for group in (*config.condition_groups(), *config.correction_groups):
        for ref in list(refs):
            field_id, bracket, index = ref.partition("[")
            if field_id in group:
                refs.update(f"{member}{bracket}{index}" for member in group)
    return refs


def record_derived(case, actor, changed):
    """Announce values the case derived from the filer's write, such as the cause of action.

    The filer did not write them, so the scope does not limit them; each is
    announced on its own field only, never answering a section flag.
    """
    if case.status != CaseStatus.PENDING_CORRECTION:
        return
    for change in changed:
        signals.case_field_changed.send(
            sender=Case,
            case_id=case.pk,
            field_ref=change.ref,
            section=None,
            old=change.old,
            new=change.new,
            actor=actor,
            records=(),
        )


def check_replacement(case, actor, old_document, new_document, *, permitted=False):
    """Refuse replacing a document the scope does not open; otherwise announce the replacement.

    A flagged document may be replaced; an unflagged one only when the
    documents section is open (spec 0024 #5.1), a new answer of the party it
    is for opened it (``_document_open``), or when ``permitted``
    (``may_file_vakalatnama``). The new upload takes the flagged one's place
    in the scope, so it may be replaced again.
    """
    if case.status != CaseStatus.PENDING_CORRECTION:
        return
    scope = get_scope(case) or {}
    if (
        not permitted
        and not section_open(case, DOCUMENTS_PART)
        and str(old_document.pk) not in scope.get("documents", ())
        and not _document_open(scope, old_document.document_type, old_document.case_participant_id)
    ):
        raise BusinessError(
            errors.FIELD_NOT_OPEN_FOR_CORRECTION, "Only a flagged document may be replaced."
        )
    documents = scope.get("documents") or []
    if str(old_document.pk) in documents:
        _open_document(case, str(new_document.pk))
    mark_changed(case)
    signals.case_document_replaced.send(
        sender=Case,
        case_id=case.pk,
        old_document_id=old_document.pk,
        new_document_id=new_document.pk,
        actor=actor,
    )
