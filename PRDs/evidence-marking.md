# Evidence Marking

**Status:** v2.23 — 2026-12-31; exhibit sequence names are used only where Exhibits has sub-sections. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building evidence marking and witness numbers

Requirement IDs: `DSB-*` (carried over from document submission) and `EVM-*` — use in
tickets, commits, test names. Roles are owned by [`court-roles.md`](court-roles.md); the
case file by [`case-file.md`](case-file.md); the Documents tab by [`view-case.md`](view-case.md) §10;
orders and order items by [`order-generation.md`](order-generation.md).

---

# 1. The flow

1. Select one or more documents and choose **Mark as evidence** (`DSB-20`, `EVM-04`).
2. Choose a numbering sequence (`EVM-09`, `EVM-10`).
3. Arrange the documents in the order they are to be numbered (`EVM-14`).
4. Draft and sign the order (`EVM-05`).
5. The documents get their exhibit numbers (`EVM-03`).

# 2. Marking a document

| ID | Requirement |
| --- | --- |
| `DSB-12` | A document can be **marked as evidence** if it is in one of the categories listed in [`case-file.md`](case-file.md) §1.2. |
| `EVM-26` | Mark as evidence and Mark witness (§5) are offered to holders of the **Order drafter** and **Order signer** roles ([`court-roles.md`](court-roles.md)). In the order, their order items are filled by an **Order data filler**, like any other order item ([`order-generation.md`](order-generation.md) `ROL-02`). |
| `DSB-20` | Marking is started from the **case file** ([`case-file.md`](case-file.md) `CFL-22`). |
| `EVM-04` | One or more documents can be marked at once. All the documents marked together take their numbers from one sequence. |
| `EVM-14` | When more than one document is selected, the user arranges them in the order they are to be numbered. |
| `EVM-05` | Marking is done by the **Mark as evidence** order item on an order (#28 of [`order-template-catalogue.md`](order-template-catalogue.md)). The order item lists the documents, in the order arranged, and the sequence chosen. When marking is started from the case file, the order opens with this order item already added. The documents are marked only when the order is **triggered**: signed, with its order data complete ([`order-generation.md`](order-generation.md) `CMP-04`). |
| `EVM-15` | Marking leaves each document exactly as it was filed. Nothing is signed, stamped or written on it; the exhibit number is recorded in the order and on the case record, not on the document. |
| `EVM-16` | An order that marks a document as evidence, unmarks it or changes its sequence (§4) is linked to that document automatically. |
| `EVM-06` | Documents can be marked at any stage of the case after registration. |
| `EVM-02` | Marking, unmarking and changing a sequence create no A-Diary entry of their own. The order that does it makes an entry like any other order ([`a-diary.md`](a-diary.md) `ADY-06`). |

*The document is left unaltered so that any signatures already on it remain valid (`EVM-15`).*

# 3. Numbers

| ID | Requirement |
| --- | --- |
| `EVM-03` | The **exhibit number** comes from the numbering sequence chosen at marking. It is given when the order is triggered: each document gets the next number in that sequence within the case, in the order the documents were arranged (`EVM-14`). Until then the order shows no exhibit numbers. |
| `EVM-08` | A **numbering sequence** is a running number in a set format. For example, one sequence runs A1, A2, A3 …; another runs from the case number, as [case number]-E1, [case number]-E2 …. |
| `EVM-09` | Each state configures one or more sequences (§6). Every sequence configured for the state is offered when marking. |
| `EVM-10` | A sequence's format can include the **witness number**. Such a sequence runs separately for each witness on the case who has a number, and each witness's sequence is offered when marking. For example, CW1/1, CW1/2 … and CW2/1, CW2/2 …; or CW1/A, CW1/B …, where CW1 and CW2 are the witness numbers. |
| `EVM-07` | Every exhibit number is allotted by the system from the chosen sequence. Nobody gives an exhibit number manually, the Magistrate included. |
| `EVM-11` | A number once given in a sequence is never given again in that case, even after the document is unmarked or moved to another sequence (§4). |
| `EVM-11a` | Exhibit and witness numbers already on a case migrated from another system are kept as they are; they are the one exception to `EVM-07`. When the system allots a number on such a case and that exact number is already on the case, it skips it and allots the next number in the sequence. |
| `EVM-01` | A marked document has its exhibit number as well as its document number ([`view-case.md`](view-case.md) `DOC-15`), which does not change. Each screen that lists documents sets whether it shows the exhibit number, for example the Documents tab ([`view-case.md`](view-case.md) `DOC-18`) and the case file ([`case-file.md`](case-file.md) `CFL-31`). |

*The system allots every number because there is no reason to bypass a common, rule-based sequence (`EVM-07`).*

*A number is never reused because reuse leaves too much room for confusion and conflict. For example, an order lists an exhibit number, and after the order is published that number is given to a different document; read together, the two are confusing. Unmarking is allowed so that mistakes can be corrected, but the platform keeps this one boundary to keep the record clean, even where practice in the physical court differs (`EVM-11`).*

# 4. After marking

| ID | Requirement |
| --- | --- |
| `EVM-12` | Once a document is marked, two changes can be made to it, each by order through the *Unmark/renumber exhibit* order item (#29 of [`order-template-catalogue.md`](order-template-catalogue.md)): **unmark** it, or **change its sequence**. These are the only ways its exhibit number changes. |
| `EVM-13` | A document that is **unmarked** loses its exhibit number and is no longer evidence. A document whose **sequence is changed** gets the next number in the new sequence. |
| `EVM-27` | A state can choose not to offer unmarking, renumbering, or both, for exhibits and for witness numbers (`EVM-24`). Where it does, that option is not offered. Both are offered unless a state asks otherwise. |

*Marking is not made final because courts would push back: they make mistakes and need a way to correct them (`EVM-12`).*

# 5. Witness numbers

1. Select a party and choose **Mark witness** (`EVM-17`, `EVM-19`).
2. Choose a witness-number sequence (`EVM-20`).
3. Draft and sign the order (`EVM-19`).
4. The party gets their witness number (`EVM-21`).

| ID | Requirement |
| --- | --- |
| `EVM-17` | Any party on the case can be given a **witness number**. A witness who is not yet on the case is added to it first ([`view-case.md`](view-case.md) §11). |
| `EVM-18` | One party is given a witness number at a time. |
| `EVM-19` | A witness number is given by the **Mark witness** order item on an order (#30 of [`order-template-catalogue.md`](order-template-catalogue.md)). The order item names the party and the sequence chosen. It can be started from the Parties tab, which opens an order with this order item already added, or added to an order from the order items. The party gets the number only when the order is triggered. |
| `EVM-20` | A witness number comes from a **witness-number sequence**: a running number in a set format, for example CW1, CW2 …. Each state configures one or more (§6). Witness-number sequences are offered when giving a witness number. |
| `EVM-21` | When the order is triggered, the system allots the party the next number in the chosen sequence within the case. Witness numbers follow the same rules as exhibit numbers: nobody gives one manually (`EVM-07`), and a number once given is never given again in that case (`EVM-11`). |
| `EVM-22` | A party has no witness number until an order gives them one. |
| `EVM-23` | A witness's exhibit sequence (`EVM-10`) is offered only after the order giving the witness their number is triggered. Numbering a witness and marking documents under their number therefore take two orders. |
| `EVM-24` | Once a party has a witness number, two changes can be made, each by order through the *Unmark/renumber witness* order item (#31 of [`order-template-catalogue.md`](order-template-catalogue.md)): **remove** the witness number, or **change its sequence**, which gives the next number in the new sequence. Neither is allowed while a document holds an exhibit number built on that witness number. Once every such document is unmarked or moved to another sequence, both are allowed again. |

*Two orders are acceptable for now. In court the witness is examined first and the order recording it is passed; the witness's documents, such as their deposition, can be on the case file in the meantime and are marked once that order is triggered (`EVM-23`).*

# 6. Sequences by state

Each exhibit sequence has a name. Where Exhibits has sub-sections, the case file names each sequence's sub-section with it ([`case-file.md`](case-file.md) `CFL-07`).

| State | Exhibit sequence | Name |
| --- | --- | --- |
| Kerala | Ext.P1, Ext.P2 … | Exhibits of the complainant |
| Kerala | Ext.D1, Ext.D2 … | Exhibits of the accused |
| Kerala | Ext.C1, Ext.C2 … | Court exhibits |
| Kerala | M.O.1, M.O.2 … | Material objects |
| Gujarat | E1, E2 … | Exhibits |
| Punjab & Haryana | E1, E2 … | Other exhibits |
| Punjab & Haryana | [witness number]/1, [witness number]/2 …, for example CW1/1, DW1/1 | Exhibits through [witness number], for example *Exhibits through CW1* |

Each witness-number sequence has a name too.

| State | Witness-number sequence | Name |
| --- | --- | --- |
| Kerala | PW1, PW2 … | Witness of the complainant |
| Kerala | DW1, DW2 … | Witness of the accused |
| Kerala | CW1, CW2 … | Court witness |
| Gujarat | W1, W2 … | Witness |
| Punjab & Haryana | CW1, CW2 … | Witness of the complainant |
| Punjab & Haryana | DW1, DW2 … | Witness of the accused |

# 7. Enhancements

- In a later version, the recorded-statements flow becomes the main way to give a witness number. While recording a statement, the court gives the witness their number from a sequence, and the recorded statement is marked as an exhibit under that witness number automatically. The Parties tab (`EVM-19`) stays as a second way.
- In a later version, an order item can add a *Mark as evidence* order item to its order automatically, for several documents in a set sequence. For example, a *Cognizance* order item could add one that marks all the original filing documents. This is still marking by order.

# 8. Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`evidence-marking` there appears here automatically. A downloaded copy of this
document is a snapshot.

## Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Evidence Marking
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("evidence-marking")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=evidence-marking -->

*No rows tagged `evidence-marking` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Evidence Marking
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("evidence-marking")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=evidence-marking -->

*No rows tagged `evidence-marking` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Notifications

```superhuman-view
name: Notifications — Evidence Marking
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("evidence-marking")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=evidence-marking -->

*No rows tagged `evidence-marking` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Events

```superhuman-view
name: Events — Evidence Marking
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("evidence-marking")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=evidence-marking -->

*Copy of the rows tagged `evidence-marking` in the master Events/Case Updates table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Category | Event | Link to | Associated entity | Details |
| --- | --- | --- | --- | --- |
| Applications and documents | Evidence marked: {exhibit numbers} | The Exhibits section of the case file | Document | A Mark as evidence order item is triggered: its order is signed and its order data is complete (`EVM-03`). One event per order item, however many documents it marks. |
| Applications and documents | Exhibit {old number} {unmarked / renumbered to new number} | The Exhibits section of the case file | Document | An Unmark/renumber exhibit order item is triggered (`EVM-12`). One event per order item. |
| Parties | {Name} given witness number {number} | The Parties section of the case | User | A Mark witness order item is triggered (`EVM-19`). |
| Parties | Witness number {number} {removed / changed to new number} | The Parties section of the case | User | An Unmark/renumber witness order item is triggered (`EVM-24`). |

<!-- master-table-copy:end -->

# 9. Open questions

None.

## Change log

- v2.23 — 2026-12-31; §6: the case file names an exhibit sequence's sub-section only where Exhibits has sub-sections; a state with only one sequence, such as Gujarat, has none (case-file `CFL-07`).
- v2.22 — 2026-12-24; §6: each witness-number sequence has a name, one row per sequence: in Kerala, Witness of the complainant (PW), Witness of the accused (DW) and Court witness (CW); in Gujarat, Witness (W); in Punjab & Haryana, Witness of the complainant (CW) and Witness of the accused (DW).
- v2.21 — 2026-12-12; version history moved from the Status line to this change log, word for word. No requirement changed.
- v2.20 — 2026-12-04; new `EVM-11a`: exhibit and witness numbers on a migrated case are kept as they are, and the system skips any number already on the case when allotting.
- v2.19 — 2026-11-30; §6: each exhibit sequence has a name, which the case file uses for its sub-section under Exhibits (case-file `CFL-07`): in Kerala, Exhibits of the complainant (Ext.P), Exhibits of the accused (Ext.D), Court exhibits (Ext.C) and Material objects (M.O.); in Gujarat, Exhibits (E); in Punjab & Haryana, Other exhibits (E) and Exhibits through [witness number]. Exhibit sequences and witness-number sequences are now two tables.
- v2.18 — 2026-11-27; §6: Kerala's P, D and C exhibit sequences carry the prefix Ext. (Ext.P1, Ext.D1, Ext.C1).
- v2.17 — 2026-11-27; §6: Kerala gains an M.O.1, M.O.2 … exhibit sequence.
- v2.16 — 2026-11-27; new `EVM-27`: a state can choose not to offer unmarking, renumbering, or both, for exhibits and for witness numbers; both are offered unless a state asks otherwise.
- v2.15 — 2026-11-27; `EVM-26` confirmed: Order drafters and Order signers start both Mark as evidence and Mark witness.
- v2.14 — 2026-11-27; marking is started only from the case file, not the Documents tab (`DSB-20`, `EVM-05`). §7: new enhancement, an order item adding a Mark as evidence order item to its order automatically, for example with Cognizance.
- v2.13 — 2026-11-27; order items renamed *Unmark/renumber exhibit* (#29) and *Unmark/renumber witness* (#31) in `EVM-12` and `EVM-24`.
- v2.12 — 2026-11-27; order items renamed in `EVM-12` and `EVM-24`: *Unmark or renumber exhibit* (#29) and *Change witness number* (#31).
- v2.11 — 2026-11-27; the **Evidence marker** role is no longer used: new `EVM-26` offers Mark as evidence and Mark witness to Order drafters and Order signers, with the order items filled by an Order data filler; `DSB-12` no longer names a role. The order items are now in the catalogue: Mark as evidence (#28), Change to exhibit (#29), Mark witness (#30), Change to witness number (#31), linked from `EVM-05`, `EVM-12`, `EVM-19` and `EVM-24`. `Q-2` answered (marked through is not recorded) and `Q-6` answered (a sequence is whatever §6 sets); `Q-8` and `Q-9` done; all removed.
- v2.10 — 2026-11-27; §6 filled: Kerala P, D and C exhibit sequences and PW, DW and CW witness-number sequences; Gujarat E1 … and W1 …; Punjab & Haryana E1 … and a witness-based exhibit sequence (CW1/1), with CW and DW witness-number sequences. `Q-7` answered and removed.
- v2.9 — 2026-11-27; `EVM-25` (the order linked to the party) withdrawn: a party is not a document, so nothing can be linked to it.
- v2.8 — 2026-11-27; `EVM-20`: witness-number sequences are offered when giving a witness number (negative wording removed). Numbers are given when the order is **triggered** (signed, with its order data complete), not merely signed (`EVM-03`, `EVM-05`, `EVM-19`, `EVM-21`, `EVM-23`).
- v2.7 — 2026-11-27; Sequences by state moved from §3.1 to its own §6, after both kinds of number are described; Enhancements, Linked records and Open questions are now §7–§9.
- v2.6 — 2026-11-27; new §5 **Witness numbers**: any party on the case can be given a witness number, one at a time, by the **Mark witness** order item, from a state-configured witness-number sequence, started from the Parties tab or added from the order items (`EVM-17`–`EVM-22`); a witness's exhibit sequence is offered only after the order numbering them is signed, so this takes two orders (`EVM-23`); a witness number can be removed or its sequence changed by order, except while a document holds an exhibit number built on it (`EVM-24`); the order is linked to the party (`EVM-25`). New §6 Enhancements: the recorded-statements flow as the main way to number a witness. §3.1 now lists witness-number sequences per state. `Q-5` answered and removed; `Q-9` covers the witness order items.
- v2.5 — 2026-11-27; `EVM-08` says only what a sequence is: a running number in a set format, with examples. `EVM-10`: the witness number is a part a sequence's format can include, like any other; the running part can be numbers or letters. `EVM-07`: every exhibit number is allotted by the system from the chosen sequence; nobody gives one manually. `EVM-01`: a marked document has both numbers; each screen sets whether it shows the exhibit number. The reason for `EVM-11` (no reuse of numbers) now says what it guards against. `EVM-13` confirmed: a document whose sequence is changed gets the next number in the new sequence. `EVM-02` confirmed: the order that marks, unmarks or changes a sequence makes the A-Diary entry. `EVM-02` moved to §2; §5 Linked records now holds the live views of the four master tables. `EVM-12`: unmarking and changing the sequence are the only ways an exhibit number changes.
- v2.4 — 2026-11-27; `DSB-15` (provisional ID, DOC-1, DOC-2 …) withdrawn: every document already has a document number, defined in view-case `DOC-15`; `EVM-01` now says the exhibit number is shown beside it.
- v2.3 — 2026-11-27; new `EVM-15`: marking leaves the document exactly as filed, so signatures on it remain valid (moved out of `EVM-05`). New `EVM-16`: an order that marks, unmarks or changes the sequence of a document is linked to that document. `EVM-06`: marking is offered only after registration.
- v2.2 — 2026-11-27; §1 shortened to the steps, each linking to the requirement that holds its rule.
- v2.1 — 2026-11-27; the exhibit number is given when the order is signed, not when the order is drafted; the order item, named **Mark as evidence**, lists the documents and the sequence (§1, `EVM-03`, `EVM-05`). New `EVM-14`: when several documents are selected, the user arranges the order they are numbered in.
- v2 — 2026-11-27; marking is done by **order**, with numbers from a **numbering sequence**. New flow (§1). A sequence is a running number with no meaning of its own; each state configures its sequences, and each numbered witness on the case also gives a sequence (`EVM-03`, `EVM-08`–`EVM-10`). One or more documents are marked at once, into one sequence (`EVM-04`). Marking is an order item; the documents are marked when the order is signed, and nothing is signed on the documents themselves (`EVM-05`). Marking can be done at any stage of the case (`EVM-06`). Nobody can edit an exhibit number (`EVM-07`). A marked document can be unmarked, or moved to another sequence, by order (`EVM-12`, `EVM-13`). A number once given is never given again (`EVM-11`). `DSB-13` (P or D) and `DSB-14` (P1, D1 numbering) withdrawn. `EVM-02` now says the marking order makes the A-Diary entry. `Q-1` and `Q-3` answered and removed; `Q-2` narrowed; `Q-5`–`Q-8` added.
- v1.4 — 2026-11-25; the number allotted at marking is called the **exhibit number** throughout, as in the case file and view case (`DSB-14`, `DSB-15`, `EVM-01`).
- v1.3 — 2026-11-25; the provisional ID stays, with the evidence number shown beside it (`DSB-15`); the Documents tab shows the evidence number in view-case `DOC-18` (`EVM-01`); marking from the case file links to case-file `CFL-22` (`DSB-20`); the header names case-file.md and view-case.md §10 as owners. `Q-4` answered by case-file: a marked document appears in Exhibits and in its own category (`CFL-09`, §1); removed.
- v1.2 — 2026-11-25; `DSB-12`: the documents that can be marked as evidence are those in the categories listed in [`case-file.md`](case-file.md) §1.2, in place of any document in the case file.
- v1.1 — 2026-11-11; `Q-4` now links to [`case-file.md`](case-file.md), which owns the case file's contents and order.
- v1 — 2026-10-30; first version, moved out of [`document-submission.md`](document-submission.md) §4. Requirement IDs `DSB-12`–`DSB-15` and `DSB-20` keep their numbers. New: what a marked document shows (`EVM-01`) and that the A-Diary takes no entry for marking in this version (`EVM-02`). Open questions `Q-1`–`Q-4`.
