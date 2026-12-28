# Order item catalogue

**Status:** 2026-12-28 (48) — Terminology defines order data; the test for order items starts from why the order text alone is not enough. What changed in each version is in the [change log](#change-log) at the end.

Source: `Untitled spreadsheet.xlsx` (Sheet2) · 2026-09-07. Combination restrictions and
workflow order: `Composite Order.pdf` (old system PRD).

How an order is drafted from this configuration is owned by
[`order-generation.md`](order-generation.md).

---

## Terminology

- **Order** — the document the judge signs.
- **Order data** — the order's metadata: what the order text says, recorded in a
  structured form for the system and for other purposes.
- **Order item** — one piece of order data. Each order item in this catalogue has its own
  variables (`ORD-01`–`ORD-03` of [`order-generation.md`](order-generation.md)).

**Which things are order items.** A guideline for deciding whether a new order item is
needed, not a requirement. The order already exists, and its text already says what the
judge directs. Something is order data only when it is not enough for that information to
be in the order text, and it has to be entered as structured input. The
purposes it is needed for are the test of whether it should be an order item.

The three rules of thumb below cover what is known today to be order items. They are not a
complete list of reasons and will be refined. Something in an order is an order item if
any of these holds:

1. **It triggers a workflow.** Once the order is signed, the system does something because
   the order item is in it: it creates a task for a party or the court, issues a process,
   schedules or reschedules a hearing, or allots or changes an exhibit or witness number.
   Its variables are what the workflow needs.
2. **It marks an event the system has to know about.** The system cannot read
   the order text, so an event that something else depends on needs an order item. What
   depends on it may be the case stage (moving a case to or out of the long pending
   register, consigning it to or restoring it from the record room), or, for cognizance,
   much more: when cognizance is taken, the case type can change, the case gets a new case
   number ([`case-numbers.md`](case-numbers.md) `CNO-04`, `CNO-10`), and the case moves
   out of Pending Cognizance. Its variables are the facts that whatever depends on it
   needs.
3. **It is needed for record-keeping, accountability or data.** The court needs a structured
   record of it, for example whether business was conducted in the hearing, or the case's
   outcome (the judgement's result, the disposal type).

   Being an order item does not mean someone always has to fill it in by hand. Where its
   value can be filled in another way, it should be; filling it in by hand is the fallback
   when nothing else works. That an order item would be extra work to fill in is no reason
   not to make it one.

Anything the judge directs that meets none of these rules of thumb stays in the order text.

**Exception: attendance and the next hearing.** These are order data and, in effect, order
items, but they are recorded differently: as their own parts of the order, not chosen from
this catalogue ([`order-generation.md`](order-generation.md) §9).

---

## Order items

| # | Order item | Category | Workflow | Logic | States |
|---|---|---|---|---|---|
| 1 | Mandatory submissions and responses | Filings | Creates submission task | | Kerala, Gujarat, Punjab & Haryana |
| 2 | Referral of case to ADR | Disposal | | | Kerala, Gujarat, Punjab & Haryana |
| 3 | Scheduling of hearing date | Case management | Schedules next hearing | Offered only when the case has no hearing scheduled, and not in a hearing's own order, where the next date is set under Next hearing. | Kerala, Gujarat, Punjab & Haryana |
| 4 | Rescheduling of hearing date | Case management | Reschedules hearing | Offered only when the case has a hearing scheduled, and not in a hearing's own order. | Kerala, Gujarat, Punjab & Haryana |
| 9 | Issue of summons | Process | Triggers the summons workflow | | Kerala, Gujarat, Punjab & Haryana |
| 10 | Issue of warrants | Process | Triggers the warrant workflow | | Kerala, Gujarat, Punjab & Haryana |
| 12 | Issue of notice | Process | Triggers the notice workflow | | Kerala, Gujarat, Punjab & Haryana |
| 14 | Cognizance | Case management | | Offered only until cognizance is taken or the case is dismissed. Once either is ordered, Cognizance cannot be ordered again. | Kerala, Gujarat, Punjab & Haryana |
| 15 | Judgement | Disposal | | | Kerala, Gujarat, Punjab & Haryana |
| 17 | Bail | Filings | Triggers the bail workflow | | Kerala, Gujarat, Punjab & Haryana |
| 18 | Cost | Miscellaneous | Creates payment task | | Kerala, Gujarat, Punjab & Haryana |
| 19 | Witness batta | Miscellaneous | Creates a task for the paying party, closed by confirming they have paid — the payment is not made through the system | | Kerala, Gujarat, Punjab & Haryana |
| 20 | Issue of proclamation | Process | Triggers the proclamation workflow | | Kerala, Gujarat, Punjab & Haryana |
| 21 | Issue of attachment | Process | Triggers the attachment workflow | | Kerala, Gujarat, Punjab & Haryana |
| 22 | Moving case to long pending register | Case management | | Offered only when the case is not in the long pending register. | Kerala |
| 23 | Moving case out of long pending register | Case management | | Offered only when the case is in the long pending register. | Kerala |
| 25 | Issue of miscellaneous process | Process | Triggers the miscellaneous process workflow | | Kerala, Gujarat, Punjab & Haryana |
| 27 | Application action | Filings | *(see note below)* | Offered only when the case has an application still pending ([`order-generation.md`](order-generation.md) `APL-01`). | Kerala, Gujarat, Punjab & Haryana |
| 28 | Mark as evidence | Case management | Marks the documents as evidence and allots their exhibit numbers ([`evidence-marking.md`](evidence-marking.md) `EVM-03`) | | Kerala, Gujarat, Punjab & Haryana |
| 29 | Unmark/renumber exhibit | Case management | Unmarks the document, or gives it the next number in a new sequence ([`evidence-marking.md`](evidence-marking.md) `EVM-13`) | Offered only when the case has a document marked as evidence. | Kerala, Gujarat, Punjab & Haryana |
| 30 | Mark witness | Case management | Allots the party their witness number ([`evidence-marking.md`](evidence-marking.md) `EVM-21`) | | Kerala, Gujarat, Punjab & Haryana |
| 31 | Unmark/renumber witness | Case management | Removes the party's witness number, or gives them the next number in a new sequence ([`evidence-marking.md`](evidence-marking.md) `EVM-24`) | Offered only when a party on the case has a witness number. | Kerala, Gujarat, Punjab & Haryana |
| 32 | Dispose case | Disposal | | | Kerala, Gujarat, Punjab & Haryana |
| 33 | Consign case to record room | Case management | | Offered only when the case is not consigned to the record room. | Punjab & Haryana |
| 34 | Restore case from record room | Case management | | Offered only when the case is consigned to the record room. | Punjab & Haryana |

**Application action (#27).** The order item through which an order acts on an application ([`application-lifecycle.md`](application-lifecycle.md) `ALC-32`), at most one per application in an order. When chosen, it asks which application it applies to. It is also added in advance when the order is opened from the application's task, and can be removed (`ALC-32`; [`order-generation.md`](order-generation.md) `ITM-04`). Its questions — whether to onboard the application, whether the order decides it, the outcome (Accepted or Rejected once onboarded; Dismissed before), the CIS outcome, a date, and whether the other party must respond — are owned by `ALC-38`. It covers every application type; the types, and the workflow each triggers on acceptance, are in "Application types" of [`application-lifecycle.md`](application-lifecycle.md). Numbers 5, 6, 13 and 26 are withdrawn and not reused.

**Dispose case (#32).** The order item for every way a case is disposed of other than by a judgement; its disposal type says which. Numbers 7, 8, 11, 16 and 24 are withdrawn and not reused.

**States.** The states whose deployment offers the order item.

**Logic.** When the order item is offered. A blank cell has no condition recorded.

**Category.** Groups order items on the order-issuance screen.

**Application workflows belong to the application, not the order item.** When an
application is accepted, any workflow associated with that application type is triggered.
It is not listed in the Workflow column because it is a property of the application type,
not of the Application action (#27).

**Case stage changes are not workflows.** A listener watches order events and updates the
case stage ([`case-lifecycle.md`](case-lifecycle.md) §3) when it sees specific order items (Judgement, Dispose case, moving to/from
LP register, consigning to or restoring from the record room, etc.). The Workflow column lists only workflows the
order item itself triggers.

---

## Variables by order item

A blank cell is not yet specified.

**Logic** says when a variable is shown, whether it is mandatory, and its default. A
default is what is preselected for the drafter to keep or change — not a value filled in
silently. A system-filled variable is taken from the record and cannot be edited.

Where one table covers several order items, they are still separate order items; they
share a table only because their variables are the same.

Input types marked *(proposed)* are a first guess, not yet confirmed.

How variables are resolved on the screen is owned by `VAR-01`–`VAR-11` of
[`order-generation.md`](order-generation.md); the defaults below are what those rules
give for each variable.

### 1. Mandatory submissions and responses

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Party Type]` | Party directed to file | Dropdown — Complainant, Accused | Mandatory. |
| `[Document Type]` | Type of document to be filed | Dropdown — master data | Mandatory. |
| `[Document Details]` | Details of the document to be filed | Text | Mandatory. |
| `[Deadline for Submission]` | Date by which it must be filed | Date picker *(proposed)* | Mandatory. |

### 2. Referral of case to ADR

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Mode of ADR]` | Mediation, arbitration, etc. | Dropdown — master data *(proposed)* | Mandatory. |
| `[Date of End of ADR]` | Deadline for the ADR to conclude | Date picker *(proposed)* | Mandatory. |

### 3. Scheduling of hearing date

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Hearing Date]` | Date of the next hearing | Date picker *(proposed)* | Mandatory. |
| `[Hearing Purpose]` | Purpose of the next hearing | Dropdown — MDMS hearing purposes | Mandatory. |

### 4. Rescheduling of hearing date

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[New Hearing Date]` | Date it moves to | Date picker *(proposed)* | Mandatory. |
| `[Hearing Purpose]` | Purpose of the rescheduled hearing | Dropdown — MDMS hearing purposes | Mandatory. Defaults to the purpose the hearing already has. |
| `[Original Hearing Date]` | Date of the hearing being moved | None — from the hearing being moved | System-filled with the date the case's hearing is currently scheduled for; not editable. |

Only the new hearing date and the purpose are asked.

### 14. Cognizance · 22–23. Moving case to / out of long pending register · 33–34. Consign case to / restore case from record room

No variables.

### 15. Judgement

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Result]` | Whether the accused is convicted or acquitted | Dropdown — Convicted, Acquitted | Mandatory. |
| `[Contested]` | Whether the case was contested or uncontested | Dropdown — Contested, Uncontested | Mandatory. |

### 32. Dispose case

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Disposal Type]` | How the case is disposed of | Dropdown — Dismissed, Withdrawn, Settled, Transferred, Abated | Mandatory. Dismissed is offered only until cognizance is taken. |
| `[Contested]` | Whether the case was contested or uncontested | Dropdown — Contested, Uncontested | Mandatory. |

### 9. Issue of summons · 20. Issue of proclamation

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Party Name]` | Person the process is addressed to | Dropdown — people in the case the process type may be addressed to; several may be chosen (`AUT-09`) | Mandatory. Defaults to every accused until the accused has joined the case; after that, to the one witness not yet examined if there is exactly one, otherwise empty (`AUT-05`, `AUT-06`). |
| `[Party Type]` | That person's party type | None — from the person chosen | System-filled from the person chosen; not editable. |
| `[Party Type]` | Party directed to take steps | Dropdown — Complainant, Accused *(proposed)* | Mandatory. Defaults to a party worked out from the person chosen: for the accused, the complainant; for the complainant, the accused; for a witness tagged to one side, that side; otherwise empty (`AUT-02`, `AUT-03`). |
| Channels | Delivery channels, per person | Multi-select — the channels available in the deployment for this process type (`PRC-03`, `PRC-04`) | Mandatory — at least one. Pre-selected by process type (`AUT-08`). |
| Addresses | Destination for each channel, per person | Multi-select — from the person's own record (`PRC-05`) | Mandatory. Every address on the person's record is pre-selected (`AUT-07`). |
| Police station | For a police channel only | Dropdown — police-station master (`PRC-08`) | Shown only on a police channel, and then mandatory. Pre-filled from the person's address (`AUT-04`). |
| `[Service Deadline]` | Date by which the proclamation must be served | Date picker *(proposed)* | Shown only for Issue of proclamation. |

The rules for channels, addresses and police station are owned by
[`process.md`](process.md).

### 21. Issue of attachment

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Party Name]` | Accused whose land is attached | Dropdown — the accused in the case | Mandatory. |
| Accused's address | The accused's address printed on the attachment order | Dropdown — from the accused's own record | Mandatory. Defaults to the first address on the record. |
| `[Party Type]` | Party directed to take steps | Dropdown — Complainant, Accused *(proposed)* | Mandatory. Defaults to the complainant. |
| `[Property Details]` | The land to be attached, with where it lies | Text | Mandatory. Printed on the attachment order. |
| `[Collector's Office]` | District Magistrate or Collector the order is sent to | State and District (dropdowns), then the address composite ([`efiling.md`](efiling.md) §8) | Mandatory. State and District are chosen first; if an address for that district's office has been saved before, it is filled in and can be changed. The address entered is saved for that district for next time. The district is printed on the order, and the order is posted to this address (`PRC-05`). |
| Channels | Delivery channels | Multi-select — RPAD, e-Post ([`process.md`](process.md) §6.3) | Mandatory — at least one. RPAD pre-selected. |

### 10. Issue of warrants

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Warrant Type]` | Whether the warrant is bailable | Dropdown — Bailable, Non-bailable | Mandatory. |
| `[Bond Amount]` | Amount of the bond, in ₹ | Number, ₹ | Shown only when the warrant type is Bailable, and then mandatory. |
| `[Number of Sureties]` | How many sureties the bond needs | Number | Shown only when the warrant type is Bailable, and then mandatory. |
| `[Party Name]` | Person the process is addressed to | Dropdown — people in the case the process type may be addressed to; several may be chosen (`AUT-09`) | Mandatory. Defaults to every accused until the accused has joined the case; after that, to the one witness not yet examined if there is exactly one, otherwise empty (`AUT-05`, `AUT-06`). |
| `[Party Type]` | That person's party type | None — from the person chosen | System-filled from the person chosen; not editable. |
| `[Party Type]` | Party directed to take steps | Dropdown — Complainant, Accused *(proposed)* | Mandatory. Defaults to a party worked out from the person chosen: for the accused, the complainant; for the complainant, the accused; for a witness tagged to one side, that side; otherwise empty (`AUT-02`, `AUT-03`). |
| Channels | Delivery channels, per person | Multi-select — the channels available in the deployment for this process type (`PRC-03`, `PRC-04`) | Mandatory — at least one. Pre-selected by process type (`AUT-08`). |
| Addresses | Destination for each channel, per person | Multi-select — from the person's own record (`PRC-05`) | Mandatory. Every address on the person's record is pre-selected (`AUT-07`). |
| Police station | For a police channel only | Dropdown — police-station master (`PRC-08`) | Shown only on a police channel, and then mandatory. Pre-filled from the person's address (`AUT-04`). |

The rules for channels, addresses and police station are owned by
[`process.md`](process.md).

### 12. Issue of notice

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Notice Type]` | Type of notice | Dropdown — Kerala: Delay condonation notice, Section 223 notice. Gujarat: Delay condonation notice. Punjab & Haryana: Form 54 (Notice to Respondent) | Mandatory. Defaults to Delay condonation notice in Kerala and Gujarat, and to Form 54 (Notice to Respondent) in Punjab & Haryana. |
| `[Party Name]` | Person the process is addressed to | Dropdown — people in the case the process type may be addressed to; several may be chosen (`AUT-09`) | Mandatory. Defaults to every accused until the accused has joined the case; after that, to the one witness not yet examined if there is exactly one, otherwise empty (`AUT-05`, `AUT-06`). |
| `[Party Type]` | That person's party type | None — from the person chosen | System-filled from the person chosen; not editable. |
| `[Party Type]` | Party directed to take steps | Dropdown — Complainant, Accused *(proposed)* | Mandatory. Defaults to a party worked out from the person chosen: for the accused, the complainant; for the complainant, the accused; for a witness tagged to one side, that side; otherwise empty (`AUT-02`, `AUT-03`). |
| Channels | Delivery channels, per person | Multi-select — the channels available in the deployment for this process type (`PRC-03`, `PRC-04`) | Mandatory — at least one. Pre-selected by process type (`AUT-08`). |
| Addresses | Destination for each channel, per person | Multi-select — from the person's own record (`PRC-05`) | Mandatory. Every address on the person's record is pre-selected (`AUT-07`). |

More notice types may be added later, each with its own template where
needed ([`process.md`](process.md) `TPL-01`).

### 17. Bail

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Party Name]` | The party the bail is for | Dropdown — parties in the case | Mandatory. Defaults to the accused, where the case has exactly one. |
| `[Plea]` | Guilty / not guilty | Dropdown — Guilty, Not guilty *(proposed)* | |

### 18. Cost

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Party Type]` | Paying party | Dropdown — Complainant, Accused *(proposed)* | Mandatory. |
| `[Amount]` | Amount, in ₹ | Number, ₹ *(proposed)* | Mandatory. |
| `[Party Type]` | Receiving party | Dropdown — Complainant, Accused, Court | Mandatory. |
| `[Date]` | Date by which it must be paid | Date picker *(proposed)* | Mandatory. |

### 19. Witness batta

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Party Type]` | Paying party | Dropdown — Complainant, Accused *(proposed)* | Mandatory. Defaults to the side of the witness chosen, where the witness has one ([`view-case.md`](view-case.md) `PTY-40`); otherwise empty. |
| `[Amount]` | Amount, in ₹ | Number, ₹ *(proposed)* | Mandatory. |
| `[Party Type]` | Receiving party — always a witness | None — always Witness | System-filled as Witness; not editable. |
| `[Party Name]` | The witness receiving it | Dropdown — witnesses in the case | Mandatory. Defaults to the witness, where the case has exactly one. |
| `[Date]` | Date by which it must be paid | Date picker *(proposed)* | Mandatory. |

### 25. Issue of miscellaneous process

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Process Type]` | Type of process | Dropdown — master data *(proposed)* | Mandatory. |
| `[Party Name]` | Person the process is addressed to | Dropdown — people in the case the process type may be addressed to; several may be chosen (`AUT-09`) | Mandatory. Defaults to every accused until the accused has joined the case; after that, to the one witness not yet examined if there is exactly one, otherwise empty (`AUT-05`, `AUT-06`). |
| `[Party Type]` | That person's party type | None — from the person chosen | System-filled from the person chosen; not editable. |
| `[Party Type]` | Party directed to take steps | Dropdown — Complainant, Accused *(proposed)* | Mandatory. Defaults to a party worked out from the person chosen: for the accused, the complainant; for the complainant, the accused; for a witness tagged to one side, that side; otherwise empty (`AUT-02`, `AUT-03`). |
| Channels | Delivery channels, per person | Multi-select — the channels available in the deployment for this process type (`PRC-03`, `PRC-04`) | Mandatory — at least one. Pre-selected by process type (`AUT-08`). |
| Addresses | Destination for each channel, per person | Multi-select — from the person's own record (`PRC-05`) | Mandatory. Every address on the person's record is pre-selected (`AUT-07`). |
| Police station | For a police channel only | Dropdown — police-station master (`PRC-08`) | Shown only on a police channel, and then mandatory. Pre-filled from the person's address (`AUT-04`). |

As for the four above, with the type of process added.

### 27. Application action

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Application Number]` | The application acted on | Read-only — from the application | System-filled from the application the order item was reached from; not editable. |
| `[Application Type]` | Its type | Read-only — from the application | System-filled from the application the order item was reached from; not editable. |

Its questions are not variables: they are listed in [`application-lifecycle.md`](application-lifecycle.md) `ALC-38`.

### 28. Mark as evidence

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Documents]` | The documents marked, in the order they are to be numbered | Multi-select — documents on the case that can be marked ([`case-file.md`](case-file.md) §1.2), arranged in order *(proposed)* | Mandatory. Pre-filled with the documents selected when marking is started from the case file ([`evidence-marking.md`](evidence-marking.md) `EVM-05`, `EVM-14`). |
| `[Sequence]` | The numbering sequence | Dropdown — the state's exhibit sequences and each numbered witness's sequence ([`evidence-marking.md`](evidence-marking.md) `EVM-09`, `EVM-10`) | Mandatory. Pre-filled with the sequence chosen when marking is started from the case file. |

### 29. Unmark/renumber exhibit

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Document]` | The marked document changed | Dropdown — documents on the case with an exhibit number | Mandatory. |
| `[Change]` | What is done to it | Dropdown — Unmark, Renumber | Mandatory. |
| `[Sequence]` | The new sequence | Dropdown — the same sequences as in #28 | Shown only for Renumber, and then mandatory. |

### 30. Mark witness

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Party Name]` | The party given a witness number | Dropdown — parties on the case without a witness number | Mandatory. Pre-filled when started from the Parties tab ([`evidence-marking.md`](evidence-marking.md) `EVM-19`). |
| `[Sequence]` | The witness-number sequence | Dropdown — the state's witness-number sequences ([`evidence-marking.md`](evidence-marking.md) `EVM-20`) | Mandatory. |

### 31. Unmark/renumber witness

| Variable | Meaning | Input type | Logic |
|---|---|---|---|
| `[Party Name]` | The party whose witness number is changed | Dropdown — parties on the case with a witness number on which no document's exhibit number is built ([`evidence-marking.md`](evidence-marking.md) `EVM-24`) | Mandatory. |
| `[Change]` | What is done to it | Dropdown — Unmark, Renumber | Mandatory. |
| `[Sequence]` | The new sequence | Dropdown — the same sequences as in #30 | Shown only for Renumber, and then mandatory. |

---

## Combination restrictions

**Draft.** Carried over from the old system's Composite Order PRD and mapped onto the order
types above. To be finalised.

One order may carry several order items. These are the combinations that cannot stand in
the same order. The screen enforces them when an order item is added and shows the message
([`order-generation.md`](order-generation.md), §5).

| # | Rule | Order types it applies to | Message |
|---|---|---|---|
| 1 | **Judgement, Dispose case and Referral of case to ADR** cannot stand in the same order | Judgement · Dispose case · Referral of case to ADR | You cannot add both *[order being added]* and *[order it clashes with]* |
| 2 | **Cognizance** cannot stand in the same order as **Dispose case** with the disposal type Dismissed, and Cognizance may not be repeated | Cognizance · Dispose case (Dismissed) | You cannot add both *[order being added]* and *[order it clashes with]*; You cannot add two Cognizance items |
| 3 | Only **one hearing-date order item** per order | Scheduling of hearing date · Rescheduling of hearing date | You cannot add two *[order type]* items |
| 4 | Only **one Application action per application** | Application action | You cannot add two responses to the same application |
| 5 | **No restriction** — may be repeated and combined freely | Issue of summons · warrants · notice · proclamation · attachment · miscellaneous process · Mandatory submissions and responses · Cost · Witness batta · Bail · Moving case to / out of long pending register · Consign case to / restore case from record room | |

---

## Workflow trigger order

**Draft**, same source. Workflows are triggered when the order is signed
([`order-generation.md`](order-generation.md), `PUB-03`). Where one order item's workflow
affects another's, the sequence matters:

| # | Triggered | Which order items |
|---|---|---|
| 1 | First | Scheduling of hearing date · Rescheduling of hearing date — so every other workflow in the same order acts on the new hearing date |
| 2 | Then | Every other order item, in the sequence the order lists them |
| 3 | Last | Judgement · Dispose case |

An order item's workflow is the same whether it stands alone in an order or alongside
others.

---

## Master data

Master data the order items use, held here until it has a document of its own.

### Hearing purposes

The master list of hearing purposes, with the people required at each and the order items
likely at each.

*People required* is kept here for review and is not built in V1
([`order-generation.md`](order-generation.md) `ATT-02a`). *Likely order items* is built in
V1; the order screen may use it to suggest order items for the hearing (`ITM-01`).
*States* is not yet filled: which hearing purposes each state uses is open
([`cause-list-generation.md`](cause-list-generation.md) `Q-1`).

| # | Hearing purpose | People required | Likely order items | States |
|---|---|---|---|---|
| 1 | Condonation of delay | Complainant Advocate, Accused Advocate | Application action, Dispose case, Cognizance, Issue of summons | |
| 2 | Admission | Complainant Advocate, Accused Advocate | Cognizance, Dispose case, Issue of summons | |
| 3 | Delay condonation and admission | Complainant Advocate, Accused Advocate | Application action, Dispose case, Cognizance, Issue of summons | |
| 4 | Cognizance | Complainant Advocate, Accused Advocate | Cognizance, Dispose case, Issue of summons | |
| 5 | Appearance | Accused, Accused Advocate | Issue of summons, Issue of warrants, Bail, Issue of notice | |
| 6 | Bail | Accused, Accused Advocate | Bail, Application action, Issue of warrants | |
| 7 | Plea | Accused, Accused Advocate | Bail, Referral of case to ADR, Issue of notice | |
| 8 | Evidence of the complainant | Complainant, Complainant Advocate, Accused Advocate | Witness batta, Issue of summons | |
| 9 | Examination of the accused under S. 351 BNSS | Accused, Accused Advocate | Issue of warrants | |
| 10 | Evidence of the accused | Complainant Advocate, Accused, Accused Advocate | Witness batta, Issue of summons | |
| 11 | Arguments | Complainant Advocate, Accused Advocate | Referral of case to ADR, Dispose case | |
| 12 | Judgement | Accused Advocate | Judgement | |
| 13 | For reports (forensics, ADR, etc.) | | Referral of case to ADR | |
| 14 | ADR | | Referral of case to ADR, Dispose case | |
| 15 | Mediation | | Referral of case to ADR, Dispose case | |
| 16 | Warrant | | Issue of warrants, Issue of proclamation, Issue of attachment, Bail | |
| 17 | Execution | | Issue of attachment, Issue of warrants | |
| 18 | Review application | | | |
| 19 | To issue order | | | |

---

## Future enhancements

In a later version, these order items can be brought in if the need for them arises: Order
under section 202 CrPC, Accept extension for submission deadline, and Reject extension for
submission deadline.

---

## Possible order items not added

Order items that have been suggested but are not in the catalogue, either because they were
rejected or because they need further evaluation against *Which things are order items*.

| Order item | What it does | Status | Reason |
|---|---|---|---|
| Close evidence | Records in the order that one side's evidence, the complainant's or the defence's, is over, closed either by the party's own statement or by court order. | Needs further evaluation | It does not trigger a workflow. It is an order item only if the system has to know that the evidence was closed, for example to end the Complainant Evidence or Defence Evidence stage ([`case-lifecycle.md`](case-lifecycle.md) §3). |
| Direction to bank for KYC details | Directs the bank holding the account the cheque was drawn on to report the accused's latest KYC details, when process to the accused keeps coming back unserved. The address the bank gives is used for the next process. | Needs further evaluation | It does not trigger a workflow, and nothing in the system needs to know about it. It becomes an order item if a workflow is attached to it, such as sending the court's letter to the bank and recording its reply. It may also be added if the system comes to record what happened at each hearing, to show whether a hearing was substantive, and this direction is one of the things recorded; how that is recorded is not yet decided. |

---

## Open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-1` | The list of order items and their variables (*Order items* and *Variables by order item*) is still to be reviewed and confirmed. | Yes |
| `Q-2` | The hearing purposes (*Master data*) are still to be reviewed and confirmed. | Yes |
| `Q-3` | The likely order items for each hearing purpose (*Master data*) are still to be reviewed and confirmed. | Yes |

## Change log

- 2026-12-28 (48) — **[OWNER]** *Terminology*: **Order** is the document the judge signs (numbering, signing and publishing are no longer part of the definition); new term **Order data**, the order's metadata recorded in a structured form for the system and other purposes; **Order item** is one piece of order data; **Workflow** is no longer defined here. *Which things are order items* opens with why something becomes order data: the order text already exists, and order data is what must also be entered as structured input. The two criteria are called rules of thumb, covering what is known today and to be refined, not a complete list. A third rule of thumb: it is needed for record-keeping, accountability or data (for example, whether business was conducted in the hearing). Attendance and the next hearing are named as an exception: order data and in effect order items, recorded as their own parts of the order (order-generation §9). Rule of thumb 2: the long pending register and the record room are given as case stages, not registers; cognizance is an event where the case type can change, a new case number is given (case-numbers `CNO-04`, `CNO-10`) and the case moves out of Pending Cognizance. The case's outcome moves from rule 2 to rule 3 as an example of record-keeping. The note that filling in by hand is the fallback is part of rule 3. Rule 2 is reworded: it marks an event the system has to know about; which order items are offered later is no longer an example, and cognizance is given inline. The closing line now says anything that meets none of the rules of thumb stays in the order text. No requirement changed.
- 2026-12-24 (47) — **[OWNER]** **#19 Witness batta**: the paying party defaults to the side of the witness chosen, where the witness has one ([`view-case.md`](view-case.md) `PTY-40`); otherwise it is left empty.
- 2026-12-23 (46) — **[OWNER]** **#15 Judgement** and **#32 Dispose case** gain **Contested**: whether the case was contested or uncontested, mandatory. CIS requires it when a case is disposed of ([`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md) `CIF-87`).
- 2026-12-23 (45) — **[OWNER]** **#21 Issue of attachment** gains **Accused's address**: one address from the accused's own record, defaulting to the first, printed on the attachment order.
- 2026-12-23 (44) — **[OWNER]** **#21 Issue of attachment has its own variables table**, no longer shared with #9 and #20. It is addressed to the accused, keeps Party Type (defaulting to the complainant), and takes RPAD or e-Post. It gains **Property Details**, the land to be attached with where it lies, entered as text and printed on the attachment order, and **Collector's Office**: State and District chosen first, then the office's address in the address composite; an address entered is saved for that district and filled in next time, and the order is posted there. It has no Addresses, Police station or Service Deadline.
- 2026-12-22 (43) — **[OWNER]** **#12 Issue of notice**: Kerala gains a second notice type, *Section 223 notice* (notice to the accused before cognizance under Section 223 BNSS), next to *Delay condonation notice*. Gujarat and Punjab & Haryana are unchanged. Kerala's default stays Delay condonation notice. The note that each state has one notice type is removed.
- 2026-12-18 (42) — **[OWNER]** **#20 Issue of proclamation** gains **Service Deadline**, the date by which the proclamation must be served; it is printed on the proclamation. The row sits in the table shared with #9 and #21 and is shown only for a proclamation.
- 2026-12-18 (41) — **[OWNER]** **#12 Issue of notice**: the notice types are set per state. Punjab & Haryana gets a new notice type, *Form 54 (Notice to Respondent)*, as its only one, and no longer has *Delay condonation notice*. Kerala and Gujarat keep *Delay condonation notice*.
- 2026-12-18 (40) — *Possible order items not added* gains **Direction to bank for KYC details**, needing further evaluation: it becomes an order item if a workflow is attached to it, or if the system comes to record what happened at each hearing and this direction is one of the things recorded. No requirement changed.
- 2026-12-18 (39) — new section **Possible order items not added**, for suggested order items that were rejected or need further evaluation. Close evidence is listed there, needing further evaluation. No requirement changed.
- 2026-12-18 (38) — *Terminology* gains a guideline, not a requirement, for deciding whether something is an order item: it triggers a workflow, or it marks the order as an event the system has to know about; anything else is order text. No requirement changed.
- 2026-12-12 (37) — version history moved from the Status line to this change log, word for word. No requirement changed.
- 2026-12-09 (36) — Cognizance (#14) cannot be ordered again once cognizance is taken or the case is dismissed, and cannot be repeated in one order (combination rule 2).
- 2026-12-09 (35) — the note that case stage changes are not workflows links to case-lifecycle.md §3, which sets the order items that change the stage.
- 2026-12-04 (34) — two order items for Punjab & Haryana, with no variables: **#33 Consign case to record room**, offered only when the case is not consigned to the record room, and **#34 Restore case from record room**, offered only when it is. Both may be repeated and combined freely (combination rule 5).
- 2026-12-04 (33) — **one order item for disposal**: Case transfer (#7), Case settlement (#8), Withdrawal of case (#11), Dismiss case (#16) and Abate case (#24) are withdrawn and replaced by **#32 Dispose case**, whose **Disposal type** is Dismissed, Withdrawn, Settled, Transferred or Abated. Dismissed is offered only until cognizance is taken, and Cognizance (#14) only until cognizance is taken or the case is dismissed. **#15 Judgement** gains **Result**: Convicted or Acquitted. Combination rule 1 is now that Judgement, Dispose case and Referral of case to ADR cannot stand in the same order, and the workflow trigger order runs Judgement and Dispose case last; rule 2 now bars Cognizance and Dispose case with Dismissed in one order. Hearing purposes list Dispose case in place of Dismiss case and Case settlement.
- 2026-11-27 (32) — #28 is started only from the case file.
- 2026-11-27 (31) — #29 renamed **Unmark/renumber exhibit** and #31 **Unmark/renumber witness**; the choices in both are now Unmark and Renumber, and their new sequence offers the same sequences as in #28 and #30.
- 2026-11-27 (30) — #29 renamed **Unmark or renumber exhibit**.
- 2026-11-27 (29) — #29 renamed **Change exhibit number** and #31 **Change witness number**; #28 no longer repeats that it is offered only after registration, which holds for every order; the exhibit numbers and the witness number are no longer variables on #28 and #30, since the system allots them once the order is triggered.
- 2026-11-27 (28) — four new order items for evidence marking and witness numbers, with their variables: **28. Mark as evidence**, **29. Change to exhibit** (unmark, or change sequence), **30. Mark witness** and **31. Change to witness number** (remove, or change sequence); rules in [`evidence-marking.md`](evidence-marking.md).
- 2026-11-27 (27) — new **Open questions** section: the list of order items and their variables (`Q-1`), the hearing purposes (`Q-2`) and the likely order items for each hearing purpose (`Q-3`) are still to be reviewed and confirmed.
- 2026-11-27 (26) — the order items table gains a **Logic** column, saying when each order item is offered: Scheduling (#3) only when no hearing is scheduled and Rescheduling (#4) only when one is, neither in a hearing's own order; Cognizance (#14) and Dismiss case (#16) only until one of them is ordered; Moving case to the long pending register (#22) only when the case is not in it, and out of it (#23) only when it is; Application action (#27) only when the case has an application still pending. The conditions under #3 and #4 in *Variables by order item* move into the column. Application action (#27) is in the **Filings** category. **States** filled for every order item: Kerala, Gujarat and Punjab & Haryana, except #22 and #23, Kerala only. *Not in V1* is replaced by **Future enhancements**, which names its three order items as ones that can be brought in if the need arises. **Section workflows** (the ⚙ entries under Hearing purposes) are removed, to [`dropped-ideas.md`](dropped-ideas.md). *Hearing purposes* becomes the first table of a new **Master data** section, held here until it has a document of its own, and moves above the V1 stop-reading marker, which is then removed. In *Hearing purposes*: the line on where the list came from, the line on order types available at any hearing, and the notes on blank people and generic order types are removed; *People required* is kept for review and not built in V1; *Likely order items* (was *Likely order types*) is built in V1 and may be used to suggest order items. The two *Review application* rows (#18, #20) are merged into #18, and the notes under the table are removed. A **States** column is added, not yet filled. The *Application types* section is folded into the Application action (#27) note. *Condonation of delay* (#1) lists Application action, Dismiss case, Cognizance and Issue of summons as likely order items, and *Delay condonation and admission* (#3) lists the same, covering both #1 and #2. **#17 Bail** gains `[Party Name]`, the party the bail is for, chosen from any party in the case, defaulting to the accused where the case has exactly one. In *Hearing purposes*, *Referral to ADR* is corrected to the order item's name, *Referral of case to ADR*. *Issue of summons* no longer carries "(for witnesses)", and *To issue order* (#19) has no likely order items.
- 2026-11-27 (25) — **no more Dropdown and Contextual**: the Availability column and its note are removed; every order item is chosen the same way, and Application action (#27) asks which application it applies to when chosen, and is added in advance when the order is opened from the application's task. Rescheduling's condition is in its own note, as before. **#3 Scheduling of hearing date** is offered only when the case has no hearing scheduled, and not in a hearing's own order. The order items table gains a **States** column: Moving case to and out of the long pending register (#22, #23) are offered in Kerala only; the rest are not yet decided. The mapping notes under the combination restrictions are removed.
- 2026-11-26 (24) — **#12 Issue of notice**: the notice type is chosen from one value, *Delay condonation notice*, which is also the default; more notice types may be added later. The note on the missing police station is removed. **#11 Withdrawal of case** is not linked to an application: it is chosen from the dropdown only, and has no variables. **Every variables table has a new shape**: *Mandatory to enter*, *Default value* and *Validation* (empty in every row) are merged into one **Logic** column, which says when a variable is shown, whether it is mandatory and its default; variables the system fills in say where from and that they cannot be edited. The note that bond amount and number of sureties are asked only for a bailable warrant is now in their rows. The explanation above the tables is aligned.
- 2026-11-25 (23) — **#10 Issue of warrants has its own variables table**, no longer shared with summons, proclamation and attachment. It gains **Warrant type** (Bailable or Non-bailable, mandatory) and, for a bailable warrant only, **Bond amount** and **Number of sureties**, both mandatory.
- 2026-11-10 (22) — **one order item per application**: Accept application (#5), Reject application (#6), Acceptance of bail (#13) and Dismiss application (#26) are withdrawn and replaced by **#27 Application action**, the order item through which an order acts on an application, whose questions are owned by [`application-lifecycle.md`](application-lifecycle.md) `ALC-38`. Accepting a Bail application triggers the Bail type's workflow (`ALC-16`); there is no separate bail acceptance item. Combination rule 4 is now one Application action per application per order. "Application types covered by generic accept/reject" is replaced by a pointer to application-lifecycle.md. The withdrawn items are in [`dropped-ideas.md`](dropped-ideas.md).
- 2026-10-22 (21) — rescheduling of hearing date (#4) is now a dropdown order item under Case management, offered only when the case already has a hearing scheduled and the order is not a hearing's own; it asks only the new hearing date and the purpose, the purpose defaulting to the one the hearing already has.
- 2026-10-20 (20) — dismissal no longer points at `APL-04`–`APL-06` of order-generation.md.
- 2026-10-19 (19) — templates dropped: retitled *Order item catalogue*; the Template column, the template notes and *How the template system works* moved to [`dropped-ideas.md`](dropped-ideas.md). The catalogue now holds the order items, their variables, workflows, availability, combination restrictions and hearing purposes.
- 2026-10-19 (18) — contextual order items can now be chosen on the order screen, and ask what they apply to (`ITM-04`). Channels, addresses and police station are fields of the order item like any other (`ITM-11` of order-generation.md removed). Locked / Optional column and the *Locked vs optional variables* section removed: a variable is mandatory to enter or not; the old text is in [`dropped-ideas.md`](dropped-ideas.md).
- 2026-10-06 (17) — accept, reject and acceptance of bail apply only once the application is onboarded; before that it can only be dismissed. New contextual order item **26. Dismiss application**, which cites no application number and names the application by its type, the party that filed it and its filing date.
- 2026-10-06 (16) — added a stop-reading marker before "Not in V1": everything after it is not required for V1.
- 2026-10-06 (15) — combination restrictions: removed the extension accept/reject and Order under section 202 CrPC (not in V1) and the redundant mention of generic accept/reject.
- 2026-10-06 (14) — general variables moved out of the variable lists into "How the template system works", where they belong.
- 2026-10-06 (13) — availability is now only Dropdown or Contextual (stage and ST/LP conditions removed), noted as reflecting the current order screen; witness batta task is closed by confirming payment, not paid in the system.
- 2026-10-06 (12) — cost can also be received by the court; witness batta names the witness (chosen from the case's witnesses, preselected when there is one) and its template now says who.
- 2026-10-06 (11) — cost and witness batta split: cost is received by the complainant or the accused, witness batta always by a witness.
- 2026-10-06 (10) — summons, warrants, proclamation and attachment share one variable table, for convenience only; notice and miscellaneous process keep their own, each with its extra variable. Proclamation and attachment templates name the party taking steps as a variable instead of "Complainant".
- 2026-10-06 (8) — withdrawal can be ordered directly or on an application; application number optional, its clause left out when there is none.
- 2026-10-06 (7) — withdrawal application number read-only from the application, worded as accept/reject; those input types confirmed.
- 2026-10-06 (6) — summons/warrants person default follows `AUT-05`/`AUT-06` of the process handover.
- 2026-10-06 (5) — summons and warrants: party type of the person is no longer an input (taken from the person chosen); defaults set for the person and the party taking steps; channels, addresses and police station added.
- 2026-10-06 (4) — rescheduling: original hearing date listed again as a variable (the template needs it) with input type None.
- 2026-10-06 (3) — rescheduling: original hearing date is no longer an input; hearing purpose editable, defaulting to the purpose the hearing already has; nothing defaults from the rescheduling request.
- 2026-10-06 (2) — scheduling of hearing date: no default for the date or the purpose.
- 2026-10-06 — proposed input types for every remaining variable, marked *(proposed)* until confirmed.
- 2026-10-05 (2) — variable tables gain an **Input type** column; **Autofill** renamed **Default value** (preselected, not filled silently). Mandatory submissions: response deadline and response task dropped, `[Document Name]` replaced by a `[Document Details]` text field, input types set. ADR variables mandatory to enter. Scheduling hearing purpose from MDMS hearing purposes.
- 2026-10-05 — restructured around **order items**. The main table now carries only availability, category, template and workflow; variables moved to a per-order-item list below it, with columns for meaning, locked/optional, mandatory to enter, autofill and validation. Everything else moved underneath, unchanged. Under review item by item.
- 2026-09-25 — regrouped the order-issuance-screen categories: **Resolution** renamed to **Disposal**, **Costs** renamed to **Miscellaneous**, **Bail** folded into a new **Filings** category. Also flagged that the Dristi app was missing "Issue of miscellaneous process" and carrying three out-of-scope order types (§ Not in V1) — both fixed in the app the same day.
- 2026-09-17 — added the combination restrictions and the workflow trigger order, carried over from the old system's Composite Order PRD; added the note that a conditional variable has to record what it governs. All three are draft.
- 2026-09-07 — first version.
