# 0023 — Hearings (`apps.hearings`)

## Status

Proposed

> **Scope note.** A hearing is always a hearing **of one case**. This module
> sits on top of `apps.cases`: it never exists without a case, it reads the
> case through a published contract, and it never writes case tables. The
> order that a hearing produces, and the applications that ask for a hearing
> to move, are owned by their own modules and call into this one.

## References

- [0000 — API Coding Spec](0000-api-coding-spec.md) #6, #7, #9, #10: gates,
  routing, error codes and Swagger.
- [0003 — Case Relationships](0003-case-relationships.md): who has a
  relationship with a case.
- [0029 — Court Actions, Roles and Assignments](0029-court-roles.md) #3, #5, #6: court actions,
  courtroom lists and role assignments, and the selectors that read them.
- [0039 — Court Orders](0039-court-order.md) #6.4, #10.5: setting the next
  hearing from an order and from the cause list, which checks
  `hearings.set_next`.
- [0040 — Access Control](0040-access-control.md): the rules (A-1 to A-11),
  the default gates (#2), case access (#4), court reading (#6.3), system
  admins (#9) and the format of the Access section (#5).
- [0042 — Employee Login](0042-employee-login.md): `User.is_employee` and the
  court-collection gate.

## Context

Once the case is registered, every step
the court takes is taken at a listing: cognizance, appearance of the accused,
bail and plea, the complainant's evidence, the examination of the accused,
defence evidence, arguments, judgement. Between two hearings the case waits for
a date, and nearly every date is fixed by an order.

| Hearing purpose | What happens at it | Case stage it starts |
| --- | --- | --- |
| Cognizance / Admission | Magistrate takes cognizance, or dismisses; summons issued | Cognizance → Appearance |
| Appearance | Service of summons checked; accused appears or warrant follows | Appearance |
| Bail | Accused released on bail | Bail & Recording of Plea |
| Plea | Substance of accusation stated, plea recorded (§274 BNSS) | Bail & Recording of Plea |
| Evidence of the complainant | Affidavit evidence (§145 NI Act), cross-examination | Complainant Evidence |
| Examination of the accused | Statement under §351 BNSS | Examination of Accused |
| Evidence of the accused | Defence witnesses | Defence Evidence |
| Arguments | Both sides heard | Arguments |
| Judgement | Judgement pronounced | Judgement |

The law shapes what a hearing record must hold:

| Rule | Consequence for this module |
| --- | --- |
| §143 NI Act — §138 cases are tried summarily, as expeditiously as possible, with an endeavour to conclude within six months of filing | Every listing shows the case's age against a configurable target (#11.2) |
| §346 BNSS — once trial begins it runs day to day; any adjournment needs recorded reasons; a party gets no more than two adjournments for circumstances beyond its control | Every date change carries a reason and who sought it (#2.4); adjournments are counted per side (#11.3) |
| §279 BNSS — the complainant's absence at a hearing can end the case | Attendance is recorded as data, not only as words in the order (#2.3) |
| §355 BNSS, §530 BNSS — personal attendance may be dispensed with; proceedings may be held in electronic mode | A hearing has a mode, and each appearance records whether it was in person or by video (#2.1, #2.3) |
| §147 NI Act — the offence is compoundable at any stage | Any hearing may end the case; open hearings are cancelled when it does (#7.6) |

The PRDs fix how hearings and orders meet:

* The order screen is opened **on a hearing** the court has called. That
  order belongs to the hearing (`ORD-05`), and the hearing's summary is that
  order's text (`HRG-11`).
* The next date is part of the **order data**: one value per order, entered by
  a next hearing setter on the order or on the cause list, where it can be
  entered only once the hearing has started, except in a bulk action (`PLC-04`,
  `PLC-05`). It is held provisionally from the
  moment it is set, counted in every day's load, and becomes a scheduled
  hearing only when the order is **triggered** — signed and its order data
  complete (`NXT-10`–`NXT-15`, `CMP-04`, `PUB-07`).
* Hearings are started, ended and passed over from the cause list, by a
  hearing controller, one at a time or in bulk. A listing not finished on its
  day is abandoned at midnight (`HRG-00`–`HRG-08`).
* A party asks for a hearing to move by filing an **Advance / Prepone** or
  **Postpone** application. Accepting it is an order whose workflow
  reschedules the hearing; the application expires if its hearing passes
  first (`ALC-30`).
* A hearing's case stage effect is the case lifecycle's rule: "a hearing is
  scheduled with purpose = Complainant Evidence" moves the case to
  Complainant Evidence.

Today Dristi has none of this. This spec introduces `apps.hearings`, which owns
hearings, hearing purposes, the court calendar and bulk rescheduling.

### What the module does and does not decide

`apps.hearings` knows **when** a case is listed, **for what**, **in which
court**, **in which position on the day's board**, **what happened to the
listing** (heard, passed over, moved, cancelled) and **who was present**. It
does not know what the court decided: that is the order. It does not decide
whether a date is judicially appropriate: the magistrate does, in the order.
It does not move a case's stage: it tells the case module that a hearing was
scheduled, and the case module decides.

## Goals

* Tie every hearing to exactly one case, through one foreign key, and never write case tables.
* Hold a date provisionally from the moment it is set in a draft order, count it in the day's load, and make it a scheduled hearing when the order is triggered.
* Serve the day's board (cause list) for a court, grouped by status and in serial order, with live status.
* Run the courtroom: start a hearing, pass it over, end it, singly or in bulk, with every change timed; abandon what is left at midnight.
* Record the attendance the hearing's order carries as structured marks.
* Move a hearing to another date for court-side reasons (presiding officer on leave, holiday, not reached), singly or in bulk, without an order.
* Move a hearing to another date for party or judicial reasons only through a signed order.
* Keep the hearing's id stable when its date moves, so processes and applications that point at it stay valid.
* Record every date change with its reason, its source and who sought it.
* Maintain a court calendar of non-sitting days and daily capacity.
* Give cases, applications and processes the hearing facts they need through selectors and signals, without importing them.
* Notify parties when a hearing is scheduled, moved or cancelled, and never before the order is triggered.
* Expose REST APIs following [`0000`](0000-api-coding-spec.md), including the standard error shape and registered error codes.

## Non-goals

* Drafting, signing or publishing orders. Owned by the orders module (`order-generation.md`).
* Applications, including Advance / Prepone and Postpone, their expiry and their objections. Owned by the applications module.
* Case stages and case outcomes. Owned by `apps.cases` (`case-lifecycle.md`).
* Evidence recording, plea recording, depositions, witness examination screens (the ⚙ section workflows).
* The A-Diary register.
* Processes (summons, warrant, notice) and their delivery.
* Time slots within a day; a hearing is listed on a date (#12, question 1).
* Hearing more than one case in one listing (#12, question 3).
* A cause-list PDF, public cause-list publishing and VC provider integration.
* Real-time push to browsers.

---

## Proposed changes

### 1. App layout and boundaries

Location: `apps.hearings` (registered as `"apps.hearings"` in `INSTALLED_APPS`).

```text
apps/hearings/
├── __init__.py
├── apps.py                 # name = "apps.hearings"
├── models.py               # Hearing, HearingPurpose, HearingAttendance, HearingDateChange,
│                           # CourtCalendarEntry, BulkRescheduleJob, BulkRescheduleItem
├── enums.py                # TextChoices: statuses, reasons, modes, attendee roles
├── errors.py               # registered API error codes (#10.6)
├── exceptions.py           # in-process exceptions for calling modules (#7.7)
├── signals.py              # hearing_scheduled, hearing_rescheduled, hearing_ended, hearing_cancelled
├── services/
│   ├── __init__.py
│   ├── listing.py          # hold / change / release / confirm, cancel_open_hearings (#7)
│   ├── courtroom.py        # start, pass_over, end, bulk actions, attendance (#6)
│   ├── reschedule.py       # single and bulk reschedule (#8)
│   └── calendar.py         # sitting days, capacity, business date (#9)
├── selectors.py            # read-only queries; the contract other modules use
├── court_actions.py        # the court actions hearings declares (#1.2, spec 0029 #3)
├── permissions.py          # court staff and case visibility (#10.5)
├── serializers.py
├── views.py
├── urls.py
├── tasks.py                # Dramatiq actors (#11.4)
├── admin.py
├── migrations/             # includes HearingPurpose seed rows
└── tests/
```

Dependency rules:

```text
apps.orders, apps.applications ── import ──> apps.hearings.services / selectors
apps.hearings                  ── import ──> apps.cases.selectors / apps.cases.services
apps.cases                     ── never imports ──> apps.hearings
apps.hearings                  ── never imports ──> apps.orders, apps.applications
```

Rules:

* `Hearing.case → cases.Case` with `on_delete=PROTECT` is the **only** foreign key into `apps.cases`. Hearings never query `Case`, participants, representations or evidence tables directly; they call `apps.cases.selectors` (#1.1).
* A hearing never changes case state itself. When a hearing is scheduled it calls `apps.cases.services.record_hearing_scheduled()`, and the case module applies its own stage rules (#7.5).
* Orders and applications are referenced by plain `UUIDField` ids (`order_id`, `source_order_id`), never by foreign key, so hearings depend on neither.
* Modules that must react to a hearing — application expiry, process QR codes — subscribe to `apps.hearings.signals`. `apps.cases` never subscribes; hearings calls it directly.
* An isolation test asserts that nothing under `apps.cases` imports `apps.hearings`, and that nothing under `apps.hearings` imports `apps.orders` or `apps.applications`.
* Views validate input, call a service, and serialize the result. Status, sequence, dates and counts are written only by `services/`.

#### 1.1 Contract `apps.cases` must expose

Hearings depend on these functions and nothing else in `apps.cases`. Return
values are frozen dataclasses, so no hearing serializer touches a case model
instance.

| Function | Returns | Used by |
| --- | --- | --- |
| `get_case_summaries(case_ids) -> dict[UUID, CaseSummary]` | `id`, `display_number` (case number, else filing number), `title` ("A v. B"), `case_type`, `court_id`, `stage` (key, label), `filed_at`, `registered_at` | every hearing list and detail |
| `get_case_advocates(case_ids) -> dict[UUID, list[AdvocateRef]]` | active advocates with `name` and `side` (`COMPLAINANT`/`ACCUSED`) | Advocates column |
| `get_attendance_roll(case_id) -> list[RollEntry]` | every complainant, accused and PoA holder (`participant_id`, `name`, `type`), and one advocate line per complainant and per accused that has an advocate | attendance (#6.5, `ATT-01`) |
| `get_case_contacts(case_id) -> list[Contact]` | parties and advocates with phone and email, and their side | notifications (#11.1) |
| `get_listability(case_id) -> Listability` | `listable: bool`, `reason` (`NOT_REGISTERED`, `DISPOSED`, `LONG_PENDING_REGISTER`, `TRANSFERRED`), `court_id` | every date-fixing service (#7) |
| `cases_awaiting_hearing(court_id) -> QuerySet[UUID]` | registered, live cases of that court | scheduling queue (#10.4.8) |
| `case_ids_visible_to(user) -> QuerySet[UUID]` | cases where the user is the filer, an `is_active` complainant, accused or PoA holder whose person is theirs, or an advocate with an `is_active` representation ([`0003`](0003-case-relationships.md)); end dates are not applied yet (0040 C-1) | party-side visibility (#10.5); replaced by `apps.cases.access` for access (Access, HR-1) |
| `search_case_ids(text, court_id) -> QuerySet[UUID]` | ids matching case number, title, party or advocate name | `search` filter |
| `services.record_hearing_scheduled(case_id, purpose_code, hearing_date)` | — | case stage trigger (#7.5) |

None of these exist yet on `feat/cases_api`. They are the first piece of work
this spec needs from the cases module.

#### 1.2 Court staff and roles

A hearing is acted on by the courtroom that lists it. Court-side permissions are
**court actions**, never staff titles (`court-roles.md` `RLE-01`, `RLE-08`;
spec [0029](0029-court-roles.md) #3). A court employee is put on a
courtroom's list and assigned court roles there (`RLE-02a`, 0029 #5); each
role bundles actions, and each court decides which of its staff hold which.
Being on a courtroom's list makes the user **court staff** of it, with or
without actions. Hearings declares its actions in `court_actions.py` and reads
them through `apps.organizations.selectors` (`is_court_reader`, `actions_of`)
at the hearing's courtroom only. The actions this module checks:

| PRD role | Actions | Hearing actions |
| --- | --- | --- |
| **Hearing controller** | `hearings.start`, `hearings.pass_over`, `hearings.end`, `hearings.reorder` *(reorder proposed, question 11)* | start, end and pass over hearings, singly or in bulk (`HRG-00`, `HRG-07`); reorder the board |
| **Next hearing setter** | `hearings.set_next` | court-side moves, single and bulk (#8); cancel `LISTED_IN_ERROR`; calendar entries (#9.2). Proposed: court-roles.md names no role for these yet (question 11). Orders checks the same action when the next date is set (0039 #6.4, #10.5) |
| **Order data filler** | `hearings.mark_attendance` | mark attendance (#6.5): attendance is order data (`ROL-02`, `court-roles.md` §2) |

Reading is not a role: any court staff of the courtroom sees its hearings
(`RLE-06`). The Access section states who may call each endpoint.

### 2. Data model

```mermaid
classDiagram
    class Hearing {
        +id
        +case FK cases.Case
        +court FK organizations.Organization
        +purpose FK HearingPurpose
        +hearing_date
        +sequence
        +status
        +status_order
        +mode
        +original_date
        +reschedule_count
        +previous_hearing FK Hearing
        +source_order_id
        +moves_hearing FK Hearing
        +order_id
        +started_at
        +ended_at
        +last_started_at
        +heard_duration
        +abandoned_at
        +adjournment_sought_by
        +attendance_locked_at
        +confirmed_at
        +cancelled_at
        +cancellation_reason
        +release_reason
    }
    class HearingPurpose {
        +code
        +label
        +description
        +sequence
        +is_active
    }
    class HearingAttendance {
        +hearing FK
        +attendee_type
        +participant_id
        +mark
        +appearance_mode
    }
    class HearingDateChange {
        +hearing FK
        +from_date
        +to_date
        +from_purpose
        +to_purpose
        +reason_code
        +reason_text
        +sought_by
        +source
        +source_ref
    }
    class CourtCalendarEntry {
        +court FK
        +date
        +entry_type
        +reason
        +capacity_override
    }
    class BulkRescheduleJob {
        +court FK
        +mode
        +target_date
        +schedule_after
        +block_source_dates
        +reason_code
        +status
        +preview_expires_at
    }
    class BulkRescheduleItem {
        +job FK
        +hearing FK
        +from_date
        +to_date
        +result
    }
    Hearing --> HearingPurpose
    Hearing "1" --> "*" HearingAttendance
    Hearing "1" --> "*" HearingDateChange
    Hearing --> Hearing : previous_hearing
    BulkRescheduleJob "1" --> "*" BulkRescheduleItem
    BulkRescheduleItem --> Hearing
```

All models inherit `apps.core.models.BaseModel` (UUID pk, `created_at`,
`updated_at`, `created_by`, `updated_by`) with explicit `Meta.ordering`. Every
bounded enum is a `TextChoices` in `apps/hearings/enums.py`.

#### 2.1 `Hearing` — `BaseModel`, `BaseAuditableModel`

| Field | Type | Notes |
| --- | --- | --- |
| `case` | `FK("cases.Case", on_delete=PROTECT, related_name="hearings")` | the only cross-module FK (#1) |
| `court` | `FK("organizations.Organization", on_delete=PROTECT, related_name="hearings")` | the case's court when the date was fixed; kept on the row so board queries never join cases |
| `purpose` | `FK(HearingPurpose, on_delete=PROTECT)` | what the matter is listed for |
| `hearing_date` | `DateField` | the court date, in IST |
| `sequence` | `PositiveIntegerField(null=True)` | serial number on that day's board; `NULL` while `PROVISIONAL` or `RELEASED` (#5) |
| `status` | `CharField(16, choices=HearingStatus)` | #3 |
| `status_order` | `PositiveSmallIntegerField` | derived from `status` so the board sorts by `status_order, sequence` (#3) |
| `mode` | `CharField(16, choices=HearingMode, default=IN_PERSON)` | `IN_PERSON`, `VIDEO`, `HYBRID` |
| `original_date` | `DateField` | the date first fixed; never changed by a reschedule |
| `reschedule_count` | `PositiveSmallIntegerField(default=0)` | incremented by every move (#8) |
| `previous_hearing` | `FK("self", on_delete=PROTECT, null=True, related_name="next_hearings")` | the hearing whose order fixed this date; the chain gives "next hearing" on a hearing's detail (`HRG-09`, `HRG-10`) |
| `source_order_id` | `UUIDField(null=True, db_index=True)` | the order that fixed or holds this date |
| `moves_hearing` | `FK("self", on_delete=PROTECT, null=True, related_name="held_moves")` | set only on a `PROVISIONAL` row held by a *Rescheduling of hearing date* order item (#7.3) |
| `order_id` | `UUIDField(null=True, unique=True)` | the order passed **in** this hearing (`ORD-05`, `HRG-12`); set by the orders module |
| `started_at` / `ended_at` | `DateTimeField(null=True)` | first start and the end (`HRG-08`); start and end time on view case |
| `last_started_at` | `DateTimeField(null=True)` | start of the current `IN_PROGRESS` period |
| `heard_duration` | `DurationField(default=0)` | sum of the periods the hearing was `IN_PROGRESS` (`HRG-08`); added to each time it leaves `IN_PROGRESS` |
| `abandoned_at` | `DateTimeField(null=True)` | set by the midnight sweep (#11.4, `HRG-05`) |
| `adjournment_sought_by` | `CharField(16, choices=Side, blank=True)` | on end: `COMPLAINANT`, `ACCUSED`, `COURT`, or empty when business was done (#11.3) |
| `attendance_locked_at` | `DateTimeField(null=True)` | set when the hearing's order is triggered; attendance is read-only after (#6.5) |
| `confirmed_at` | `DateTimeField(null=True)` | when it became `SCHEDULED` |
| `cancelled_at` / `cancellation_reason` | `DateTimeField(null=True)` / `CharField(32, choices=CancellationReason, blank=True)` | #7.6 |
| `release_reason` | `CharField(32, choices=ReleaseReason, blank=True)` | #7.4 |

Constraints:

| Name | Constraint | Why |
| --- | --- | --- |
| `hearings_one_scheduled_per_case` | `UniqueConstraint(case, condition=Q(status=SCHEDULED))` | a case has at most one upcoming date |
| `hearings_one_in_progress_per_case` | `UniqueConstraint(case, condition=Q(status=IN_PROGRESS))` | |
| `hearings_board_sequence` | `UniqueConstraint(court, hearing_date, sequence, condition=Q(status__in=BOARD_STATUSES))` | serial numbers are unique on a day's board |
| `hearings_one_hold_per_order` | `UniqueConstraint(source_order_id, condition=Q(status=PROVISIONAL))` | one draft order holds one date (`order-template-catalogue.md`, combination rule 3) |
| `hearings_sequence_iff_on_board` | `CheckConstraint`: `sequence IS NULL` exactly when `status IN (PROVISIONAL, RELEASED)` | |
| `hearings_hold_has_order` | `CheckConstraint`: `status != PROVISIONAL OR source_order_id IS NOT NULL` | a hold always belongs to a draft |
| `hearings_started_before_ended` | `CheckConstraint`: `ended_at IS NULL OR started_at <= ended_at` | |

`BOARD_STATUSES = (SCHEDULED, IN_PROGRESS, PASSED_OVER, COMPLETED, ABANDONED)`.

Several hearings of one court may be `IN_PROGRESS` at once (`HRG-06`), so
there is no per-court constraint on it.

Indexes: `(court, hearing_date, status_order, sequence)` for the board;
`(case, hearing_date)` for case history; `(court, hearing_date, status)` for
load counts; `(status, hearing_date)` for the sweeps.

`Meta.ordering = ("hearing_date", "status_order", "sequence")`.

Rows are never deleted. Every terminal state (`COMPLETED`, `CANCELLED`,
`RELEASED`) and `ABANDONED` is a status, and `HistoricalHearing` keeps every
prior version with the responsible user and its time, so each start, pass
over, end and abandonment is timed (`HRG-08`).

#### 2.2 `HearingPurpose` — `BaseModel`, `BaseActivatableModel`, `BaseAuditableModel`

Reference table, edited in admin.

| Field | Type | Notes |
| --- | --- | --- |
| `code` | `CharField(50, unique=True)` | upper snake case, `^[A-Z0-9_]+$`, validated in `clean()` like `Location.code` |
| `label` | `CharField(128)` | shown on the board and in the order |
| `description` | `TextField(blank=True)` | |
| `sequence` | `PositiveSmallIntegerField` | display order in dropdowns |

Seeded from the hearing purposes in `order-template-catalogue.md`:

| `code` | `label` |
| --- | --- |
| `CONDONATION_OF_DELAY` | Condonation of delay |
| `ADMISSION` | Admission |
| `DELAY_CONDONATION_AND_ADMISSION` | Delay condonation and admission |
| `COGNIZANCE` | Cognizance |
| `APPEARANCE` | Appearance |
| `BAIL` | Bail |
| `PLEA` | Plea |
| `EVIDENCE_OF_COMPLAINANT` | Evidence of the complainant |
| `EXAMINATION_OF_ACCUSED` | Examination of the accused under S. 351 BNSS |
| `EVIDENCE_OF_ACCUSED` | Evidence of the accused |
| `ARGUMENTS` | Arguments |
| `JUDGEMENT` | Judgement |
| `FOR_REPORTS` | For reports |
| `ADR` | ADR |
| `MEDIATION` | Mediation |
| `WARRANT` | Warrant |
| `EXECUTION` | Execution |
| `REVIEW_APPLICATION` | Review application |
| `TO_ISSUE_ORDER` | To issue order |

Rules:

* `REVIEW_APPLICATION` appears twice in the catalogue; it is seeded once.
* A purpose is retired with `is_active = False`, never deleted. A retired purpose stays on existing hearings and cannot be chosen for a new date (`E10014`).
* `code` is the identifier other modules pass and store. It SHOULD NOT be renamed; the case lifecycle keys its stage rules on it (#7.5).
* This is a model, not configuration-store rows: [`0018`](0018-configuration-store.md) stores opaque strings, and purposes are referenced by foreign key.
* Which order items are likely at a purpose, and who is required to attend it, are order configuration and stay in the orders module.

#### 2.3 `HearingAttendance` — `BaseModel`

One row per marked person on the roll. The roll is **every complainant, every
accused and every PoA holder** on the case, with **one advocate line** under
each complainant and each accused that has an advocate; a party in person has
no advocate line (`ATT-01`). It is read from `get_attendance_roll` (#1.1).

| Field | Type | Notes |
| --- | --- | --- |
| `hearing` | `FK(Hearing, on_delete=CASCADE, related_name="attendance")` | |
| `attendee_type` | `CharField(32, choices=AttendeeType)` | `COMPLAINANT`, `ACCUSED`, `POA_HOLDER`, `COMPLAINANT_ADVOCATE`, `ACCUSED_ADVOCATE` |
| `participant_id` | `UUIDField` | the party on the roll; for an advocate line, the party it sits under |
| `mark` | `CharField(16, choices=AttendanceMark)` | `PRESENT`, `ABSENT`, `NOT_REQUIRED` (`ATT-02`) |
| `appearance_mode` | `CharField(16, choices=AppearanceMode, blank=True)` | `IN_PERSON`, `VIDEO`; only with `PRESENT` |

`UniqueConstraint(hearing, attendee_type, participant_id)`. An unmarked person
has **no row**. The roll is **complete** when every person on it has a row
(`ATT-04`).

Attendance is order data, entered on the hearing's order and printed on it
(`PLC-02`, `ATT-03`). It is kept here as data, rather than only as the
Present/Absent lines on the order, because other rules read it: a complainant absent at
an appearance date (§279 BNSS), an accused absent after service (warrant), and
the view-case attendance line (`HRG-08`), which is rendered from these rows.

#### 2.4 `HearingDateChange` — `BaseModel`

Append-only log of every move of a hearing that has not been heard. Written in
the same transaction as the move; never updated or deleted.

| Field | Type | Notes |
| --- | --- | --- |
| `hearing` | `FK(Hearing, on_delete=PROTECT, related_name="date_changes")` | |
| `from_date` / `to_date` | `DateField` | |
| `from_purpose` / `to_purpose` | `FK(HearingPurpose, on_delete=PROTECT)` | equal when only the date moves |
| `reason_code` | `CharField(32, choices=RescheduleReason)` | #8.1 |
| `reason_text` | `TextField(blank=True)` | |
| `sought_by` | `CharField(16, choices=Side)` | `COMPLAINANT`, `ACCUSED`, `COURT` |
| `source` | `CharField(16, choices=ChangeSource)` | `ORDER`, `COURT_ADMIN`, `BULK` |
| `source_ref` | `UUIDField(null=True)` | the order id or bulk job id |

History in `HistoricalHearing` already records every change; this table exists
because "how many times, why, and at whose request was this case adjourned" is
a query the court runs, and the history table is not built to be queried
(#11.3).

#### 2.5 `CourtCalendarEntry` — `BaseModel`, `BaseAuditableModel`

A day the court does not sit, or sits with a different capacity.

| Field | Type | Notes |
| --- | --- | --- |
| `court` | `FK("organizations.Organization", on_delete=PROTECT)` | |
| `date` | `DateField` | |
| `entry_type` | `CharField(32, choices=CalendarEntryType)` | `HOLIDAY`, `PRESIDING_OFFICER_LEAVE`, `NON_SITTING`, `REDUCED_SITTING` |
| `reason` | `CharField(255)` | shown in the date picker, e.g. "Onam" |
| `capacity_override` | `PositiveSmallIntegerField(null=True)` | only for `REDUCED_SITTING`; `CheckConstraint` ties the two |

`UniqueConstraint(court, date)`. `REDUCED_SITTING` is a sitting day; every
other type is not.

#### 2.6 `BulkRescheduleJob` and `BulkRescheduleItem` — `BaseModel`

Job: `court`, `mode` (`TO_DATE`, `NEXT_AVAILABLE`), `target_date` (null),
`schedule_after` (null), `block_source_dates` (bool), `reason_code`,
`reason_text`, `status` (`PREVIEWED`, `QUEUED`, `RUNNING`, `COMPLETED`,
`PARTIALLY_FAILED`, `EXPIRED`), `preview_expires_at`, `confirmed_at`,
`confirmed_by`.

Item: `job`, `hearing`, `hearing_updated_at` (snapshot at preview), `from_date`,
`to_date`, `result` (`PENDING`, `MOVED`, `SKIPPED_STARTED`, `SKIPPED_CHANGED`,
`FAILED`), `error_code`. `UniqueConstraint(job, hearing)`.

### 3. Hearing lifecycle

```mermaid
stateDiagram-v2
    [*] --> PROVISIONAL: hold (date set in a draft order)
    PROVISIONAL --> PROVISIONAL: change (date or purpose edited in the draft)
    PROVISIONAL --> SCHEDULED: confirm (order triggered)
    PROVISIONAL --> RELEASED: release (draft discarded, date removed, case closed, consumed)
    SCHEDULED --> SCHEDULED: reschedule / bulk reschedule
    SCHEDULED --> IN_PROGRESS: start
    SCHEDULED --> PASSED_OVER: pass over
    PASSED_OVER --> IN_PROGRESS: start
    IN_PROGRESS --> PASSED_OVER: pass over
    IN_PROGRESS --> COMPLETED: end
    SCHEDULED --> ABANDONED: midnight sweep
    IN_PROGRESS --> ABANDONED: midnight sweep
    PASSED_OVER --> ABANDONED: midnight sweep
    PASSED_OVER --> SCHEDULED: reschedule
    ABANDONED --> SCHEDULED: reschedule (not reached)
    SCHEDULED --> CANCELLED: cancel
    PASSED_OVER --> CANCELLED: cancel
    ABANDONED --> CANCELLED: cancel
    COMPLETED --> [*]
    CANCELLED --> [*]
    RELEASED --> [*]
```

| Status | Meaning | On the board | Seen by parties | `status_order` |
| --- | --- | --- | --- | --- |
| `PROVISIONAL` | A date set in a draft order; nothing is final (`NXT-10`) | no | **no** | — |
| `SCHEDULED` | Listed; waiting to be called (*Scheduled*) | yes | yes | 20 |
| `IN_PROGRESS` | Called and being heard (*Ongoing*) | yes | yes | 10 |
| `PASSED_OVER` | Set aside unheard, to be returned to the same day (*Passed over*) | yes | yes | 30 |
| `COMPLETED` | Heard (*Heard*). The order passed in it is the record | yes | yes | 40 |
| `ABANDONED` | Not finished on its day; set by the midnight sweep (*Abandoned*, `HRG-05`) | yes | yes | 50 |
| `CANCELLED` | Will not be heard (case closed, transferred, listed in error) | no | yes | — |
| `RELEASED` | A provisional date that never became a hearing | no | **no** | — |

| Action | From → To | Who | Where |
| --- | --- | --- | --- |
| hold | — → `PROVISIONAL` | orders module, in-process | #7.1 |
| change | `PROVISIONAL` → `PROVISIONAL` | orders module, in-process | #7.2 |
| confirm | `PROVISIONAL` → `SCHEDULED` | orders module, when the order is triggered | #7.3 |
| release | `PROVISIONAL` → `RELEASED` | orders module; case closure | #7.4 |
| start | `SCHEDULED`, `PASSED_OVER` → `IN_PROGRESS` | hearing controller | #6.1 |
| pass over | `SCHEDULED`, `IN_PROGRESS` → `PASSED_OVER` | hearing controller | #6.2 |
| end | `IN_PROGRESS` → `COMPLETED` | hearing controller | #6.3 |
| abandon | `SCHEDULED`, `IN_PROGRESS`, `PASSED_OVER` → `ABANDONED` | system, at midnight | #11.4 |
| reschedule | `SCHEDULED`, `PASSED_OVER`, `ABANDONED` → `SCHEDULED` | court staff (court-side reasons) or a triggered order | #8 |
| cancel | `SCHEDULED`, `PASSED_OVER`, `ABANDONED` → `CANCELLED` | a triggered case-closing order; court staff for `LISTED_IN_ERROR` only | #7.6 |

Rules:

* Every transition is a row in a transition table in `services/`, checked under `select_for_update()` on the hearing. Anything else is `409 E10001` with `allowed_actions` in the error.
* `COMPLETED`, `CANCELLED` and `RELEASED` are terminal. A heard hearing is never moved or started again (`HRG-03`): the next date is a new row.
* A hearing is always started before it is ended (`HRG-02`); ending a `SCHEDULED` hearing in bulk records both, at the same time (#6.6).
* Every transition is timed: the history row records when, and leaving `IN_PROGRESS` adds the period to `heard_duration` (`HRG-08`).
* A hearing that has been heard is never "adjourned" by editing it. Adjournment is how a hearing *ends*: it is `COMPLETED`, its order fixes the next date, and `adjournment_sought_by` records at whose request (#11.3).
* This lifecycle is not a [`0011`](0011-case-workflows.md) workflow. 0011 models one workflow per case; a case has many hearings, and this state machine is small and fixed.

### 4. Business date and sitting days

The court's "today" is the **business date**: the current date in
`Asia/Kolkata`. Every rule that says "today", "past" or "future" uses it,
never the server's UTC date.

A date is a **sitting day** for a court when:

1. its weekday is not in config `hearings.non_sitting_weekdays` (default `SUN`), and
2. it has no `CourtCalendarEntry`, or its entry is `REDUCED_SITTING`.

The **capacity** of a sitting day is the entry's `capacity_override`, else
config `hearings.max_hearings_per_day`.

The **load** of a day is two numbers, always kept separate in the API so a
screen can tell them apart (`NXT-12`); whether it shows them apart or as one
total is the screen's choice:

```text
listed      = count(status IN (SCHEDULED, IN_PROGRESS, PASSED_OVER, COMPLETED, ABANDONED))
provisional = count(status = PROVISIONAL)
```

A date is **valid for a new or moved hearing** when it is a sitting day, is
not before the business date, and is not more than config
`hearings.max_days_ahead` days after it. When `previous_hearing` is given, it
must also be after that hearing's date.

Capacity never silently refuses a date. With config `hearings.capacity_mode =
warn` (default), a full day is returned as a warning in the response
(`warnings: [{ "code": "COURT_DAY_FULL", ... }]`) and the date is accepted;
with `block`, it is `409 E10009`. Whether a date is judicially right is the
magistrate's call (`NXT-04`).

Non-production environments MAY pin the business date with config
`hearings.business_date_override` (`YYYY-MM-DD`). A system check refuses it in
production, as for other test-only settings.

### 5. The day's board

The board (cause list) for a court and date is every hearing on it with a
`BOARD_STATUS`, grouped by status and ordered by `status_order, sequence`:
those being heard first, then those waiting, then those passed over, then
those heard, then those abandoned (`CLS-02`). Generating the cause list is
not specified by the PRDs; here it is the confirmed hearings of the day in
`sequence`.

Rules:

* `sequence` is assigned when a hearing **joins** a board — on confirm (#7.3) or on being moved to that date (#8) — as `max(sequence) + 1` for that court and date, under the court lock (#11.5). It is the serial number shown to the court ("S. no.") and printed on the board.
* A hearing that leaves the board (moved away or cancelled) leaves a gap. Gaps are never closed automatically; serial numbers announced to the bar do not change under them.
* A hearing controller may **reorder** the waiting part of a board (`SCHEDULED` hearings) for a date, with `POST /api/v1/hearings/board/reorder/`. The request lists every `SCHEDULED` hearing of that court and date exactly once in the new order; anything else is `400 E10019`. Sequences are rewritten in one transaction; rows in every other status keep theirs.
* A hearing still `SCHEDULED`, `IN_PROGRESS` or `PASSED_OVER` at midnight becomes `ABANDONED` (#11.4): it was **not reached**. No date is ever invented for it. It is listed by `?not_reached=true` (#10.4.1) until court staff move it (#8) or an order gives the case a new date.

### 6. Running the courtroom

Start, pass over and end are taken by a **hearing controller** of the
hearing's court, from the cause list (`HRG-00`, #10.5), and accept
`If-Unmodified-Since` against `Hearing.updated_at`; a stale write is
`412 E10002`. Each sets `last_started_at` or adds to `heard_duration` as it
enters or leaves `IN_PROGRESS` (`HRG-08`).

#### 6.1 Start

`SCHEDULED` or `PASSED_OVER` → `IN_PROGRESS`. Sets `started_at = now()` on
the first start, and `last_started_at = now()`.

* The hearing's date must be the business date (`409 E10010`).
* Several hearings of the same court may be `IN_PROGRESS` at once (`HRG-06`).

#### 6.2 Pass over

`SCHEDULED` or `IN_PROGRESS` → `PASSED_OVER`. The matter is set aside unheard
and returned to later the same day with Start (`HRG-04`). `started_at` is kept
if set; a passed-over hearing that is started again keeps its first
`started_at`.

#### 6.3 End

`IN_PROGRESS` → `COMPLETED`. Sets `ended_at = now()`.

```json
POST /api/v1/hearings/{id}/end/
{ "adjournment_sought_by": "ACCUSED" }
```

* Ending does **not** require the hearing's order to exist, be complete, be sent for signing or be signed (`HRG-09`). The draft stays on the hearing.
* `adjournment_sought_by` is optional; empty means business was done.
* Ending starts nothing else. Each hearing is started on its own (`HRG-02`).

#### 6.4 Ongoing hearings

`GET /api/v1/hearings/current/?court=` returns the court's `IN_PROGRESS`
hearings for the business date, in `sequence` order, or an empty list. The
order screen's **Next case** button opens the next one on the board, is
disabled while there is none, and names it by its `sequence` (`HRG-10`).

The response carries an `ETag` derived from the court's board state for the
business date. Clients poll with `If-None-Match`; an unchanged board returns
`304` with no body. Push is out of scope; polling every few seconds on one
indexed query is cheap at one court's scale.

#### 6.5 Attendance

```json
PUT /api/v1/hearings/{id}/attendance/
{
  "marks": [
    { "attendee_type": "COMPLAINANT", "participant_id": "3b10…", "mark": "PRESENT", "appearance_mode": "IN_PERSON" },
    { "attendee_type": "COMPLAINANT_ADVOCATE", "participant_id": "3b10…", "mark": "PRESENT", "appearance_mode": "VIDEO" },
    { "attendee_type": "ACCUSED", "participant_id": "9c42…", "mark": "ABSENT" },
    { "attendee_type": "POA_HOLDER", "participant_id": "d7e5…", "mark": "NOT_REQUIRED" }
  ]
}
```

* Taken by an **order data filler** of the hearing's court: attendance is order data (`ROL-02`, `PLC-02`).
* Replaces the whole roll. A person absent from `marks` is unmarked; its row is deleted. Every entry must be on the case's roll (`get_attendance_roll`); anything else is `400 E10011`.
* Allowed while the hearing has been started (`IN_PROGRESS`, `PASSED_OVER`, `COMPLETED`, or `ABANDONED` with `started_at` set) and `attendance_locked_at` is empty. Otherwise `409 E10022`.
* `appearance_mode` is only accepted with `PRESENT`.
* `services.courtroom.attendance_complete(hearing_id) -> bool` tells the orders module whether every person on the roll is marked, so it can refuse *Send for signing* until it is (`ATT-04`, `SND-03`). Marking everyone not yet marked as present, or defaulting them to not required, is done by the screen (`ATT-02`).
* The orders module calls `services.courtroom.lock_attendance(hearing_id)` when the hearing's order is triggered, so the roll and the order cannot disagree afterwards.
* The order prints the Present / Absent lines from the same marks, leaving out people not required (`ATT-03`); this module does not render order text.

#### 6.6 Bulk end and pass over

Several listings can be ended or passed over in one action from the cause list
(`HRG-07`, `CLS-10`), by a hearing controller:

```json
POST /api/v1/hearings/bulk-action/
{ "court": "c0f2…", "hearing_ids": ["6f1c…", "7a22…"], "action": "END" }
```

* `action` is `END` or `PASS_OVER`.
* **Ending a `SCHEDULED` hearing starts and ends it with the same press**: both are recorded at the same time, and `heard_duration` stays zero (`HRG-02`, `CLS-10`). The business-date rule of #6.1 applies.
* A hearing that cannot take the action — End needs `SCHEDULED` or `IN_PROGRESS`, Pass over needs `SCHEDULED` or `IN_PROGRESS` — is left as it is and returned under `skipped` with its `allowed_actions`.
* Applied in one transaction under the court lock (#11.5); the response reports `done` and `skipped`, one entry per hearing.
* The next hearing set in the same dialog is order data and goes through the orders module (#7.1), not this endpoint. It is the one way a next hearing is set on a listing that has not been started (`PLC-05`). Such a listing has no order yet, so the orders module first creates its draft order and calls `attach_order`, then `hold` against that order.

### 7. Fixing a date: the orders contract

Every hearing date is fixed by an order, except court-side moves (#8). There
is **no REST endpoint that schedules a hearing directly.** The orders module
calls these services in-process. They raise the exceptions of #7.7, which the
orders module maps to its own API errors.

```text
listing.hold(*, case_id, hearing_date, purpose_code, order_id,
             previous_hearing_id=None, moves_hearing_id=None, actor) -> HoldResult
listing.change(*, order_id, hearing_date=None, purpose_code=None, actor) -> HoldResult
listing.release(*, order_id, reason, actor) -> None
listing.validate(*, order_id) -> list[Problem]
listing.confirm(*, order_id, actor) -> Hearing
listing.attach_order(*, hearing_id, order_id, actor) -> None
listing.cancel_open_hearings(*, case_id, reason, order_id=None, actor) -> list[Hearing]
```

`HoldResult` is `(hearing, warnings)`, where `warnings` lists soft problems such
as a full day or a case that already has a scheduled hearing.

#### 7.1 Hold — a date typed into a draft

Called when a draft order's next hearing gets both a date and a purpose
(`NXT-02`) — whether it is entered on the order or on the cause list
(`PLC-04`), by a next hearing setter (`ROL-03`) — or when a *Scheduling of
hearing date* order item is answered outside a hearing. Outside a hearing the
next hearing starts at the hearing the case is already listed for; changing it
adds a *Rescheduling of hearing date* order item, and the hold is made with
`moves_hearing` set to that hearing (`ORD-08`, `NXT-03`). *Not listed again*
holds nothing (`NXT-01`).

1. `get_listability(case_id)`; not listable → `CaseNotListable(reason)`.
2. Validate the date (#4) and the purpose (active).
3. Lock the court (#11.5).
4. Create a `PROVISIONAL` hearing: `court` from the case, `sequence = NULL`, `source_order_id = order_id`, `original_date = hearing_date`, and `previous_hearing` or `moves_hearing` when given.
5. Return the load of the date, including this hold, so the picker shows it at once (`NXT-11`).

Nothing is announced: no notification, no signal, no case stage call, and the
row is invisible to parties.

`hold` for an `order_id` that already holds a date behaves as `change`.

#### 7.2 Change — the date or purpose edited in the draft

Moves the `PROVISIONAL` row in place (`NXT-13`) after re-running #7.1 steps
2–3. No `HearingDateChange` row: nothing that was ever announced has moved.

#### 7.3 Confirm — the order is triggered

Called when the order is **triggered** — signed and its order data complete,
in either order (`CMP-04`, `PUB-07`) — **first** among the order's workflows
(`order-template-catalogue.md`, workflow trigger order rule 1), so every other
workflow in the same order sees the new date.

Inside one `transaction.atomic()`, under the court lock:

1. Load the `PROVISIONAL` row for `order_id`. Already confirmed by this order → return it unchanged (a retried trigger is idempotent). Released → `HoldReleased`.
2. Re-check listability, sitting day and business date. The order may be triggered days after the date was set; the date may have passed or become a holiday. Any failure → `HoldInvalid(problems)`. Capacity is **not** re-checked: the hold was counted in the load all along.
3. **A new date** (`moves_hearing` empty): the case must have no `SCHEDULED` hearing (`CaseAlreadyScheduled`). Set `status = SCHEDULED`, assign `sequence` (#5), `confirmed_at = now()`.
4. **A moved date** (`moves_hearing` set): move the original hearing in place exactly as #8.2 does, with `source = ORDER`, `source_ref = order_id`, and the `reason_code` and `sought_by` the order item carries. Mark the provisional row `RELEASED` with `release_reason = CONSUMED`. The original hearing keeps its id, so processes and applications pointing at it stay valid (`PIA-02`).
5. `transaction.on_commit`: call `apps.cases.services.record_hearing_scheduled` (#7.5), send `hearing_scheduled` or `hearing_rescheduled` (#11.6), and enqueue notifications (#11.1).

`validate(order_id)` runs steps 1–3 without writing, so the orders module can
refuse *Send for signing* (`SND-03`) for an order whose date can no longer be
confirmed.

#### 7.4 Release

`PROVISIONAL` → `RELEASED`, with `release_reason`:

| Reason | When |
| --- | --- |
| `DRAFT_DISCARDED` | the draft order is discarded (`DFT-06`) |
| `DATE_REMOVED` | the next date is removed from the draft, or *Not listed again* is chosen (`NXT-01`, `NXT-13`) |
| `CONSUMED` | a held move was applied to the original hearing (#7.3) |
| `CASE_CLOSED` | the case was closed while the draft was open (#7.6) |

A hold never expires on its own; it lives and dies with the order that holds
it, and a draft does not expire (`NXT-15`). The stale-holds report (#11.4) shows holds older than config
`hearings.stale_hold_days`.

#### 7.5 Case stage

On confirm, and on any move that changes the purpose, hearings call:

```python
apps.cases.services.record_hearing_scheduled(
    case_id=hearing.case_id,
    purpose_code=hearing.purpose.code,
    hearing_date=hearing.hearing_date,
)
```

The case module decides whether the purpose starts a stage, and ignores it when
the case is in Post-Judgement, Post-Disposal or the Long Pending Register
(`case-lifecycle.md` §3). Hearings carry no stage mapping: the purpose
code is the only thing passed.

The call is made after commit. A failure in the case module is logged at
error and does not undo the scheduled hearing; the case module's own
reconciliation re-reads hearings through the selectors.

#### 7.6 Cancel — the case leaves the court's list

When a triggered order closes the case or takes it off this court's list —
judgement, dismissal, withdrawal, settlement or compounding, abatement,
transfer, referral that ends the case, moving to the Long Pending Register —
its workflow calls `cancel_open_hearings(case_id, reason, order_id)`, **last**
among the order's workflows (workflow trigger order rule 3):

* every `SCHEDULED`, `PASSED_OVER` or `ABANDONED` hearing of the case → `CANCELLED`, with `cancellation_reason` and `cancelled_at`;
* every `PROVISIONAL` hearing of the case → `RELEASED` with `CASE_CLOSED`, except one held by the very order being triggered;
* the case's `IN_PROGRESS` hearing, if any, is left alone: the order was passed in it, and court staff end it normally.

`CancellationReason`: `CASE_DISPOSED`, `CASE_TRANSFERRED`,
`LONG_PENDING_REGISTER`, `LISTED_IN_ERROR`.

Court staff may cancel a single hearing directly only with `LISTED_IN_ERROR`
(`POST /api/v1/hearings/{id}/cancel/`). Every other cancellation comes from an
order.

Parties are notified of each cancelled hearing (#11.1).

#### 7.7 In-process exceptions

Raised to calling modules, never to a view. All derive from `HearingError` and
carry a `code` matching the registered API code of the same meaning, so a
caller can surface it unchanged.

```text
HearingError(code, message)
├── CaseNotListable(reason)            E10003
├── CaseAlreadyScheduled(hearing_id)   E10004
├── InvalidHearingDate(problem)        E10005–E10008
├── CourtDayFull                       E10009   (block mode only)
├── HoldNotFound                       E10020
├── HoldReleased(release_reason)       E10021
└── HoldInvalid(problems)              E10023
```

#### 7.8 Sequence: in a hearing, through triggering

```mermaid
sequenceDiagram
    actor HC as Hearing controller
    actor Staff as Order drafter / filler / next hearing setter
    actor Mag as Order signer
    participant O as apps.orders
    participant H as apps.hearings
    participant C as apps.cases
    participant M as apps.messaging

    HC->>H: POST /hearings/{h1}/start/
    H-->>HC: h1 IN_PROGRESS
    Staff->>O: draft order for h1
    O->>H: attach_order(h1, order)
    Staff->>O: next hearing 29 Oct, Evidence of the complainant
    O->>H: hold(case, 29 Oct, EVIDENCE_OF_COMPLAINANT, order, previous=h1)
    H-->>O: h2 PROVISIONAL, load 31 listed + 6 provisional
    Staff->>H: PUT /hearings/{h1}/attendance/
    HC->>H: POST /hearings/{h1}/end/
    H-->>HC: h1 COMPLETED
    Staff->>O: send for signing (attendance complete, next hearing settled)
    Note over O,H: later the same day
    Mag->>O: sign order
    Staff->>O: mark order data complete
    O->>H: confirm(order)
    H->>H: h2 SCHEDULED, sequence 32
    H->>C: record_hearing_scheduled(case, EVIDENCE_OF_COMPLAINANT)
    H->>M: enqueue_sms HEARING_SCHEDULED
    O->>H: lock_attendance(h1)
```

### 8. Moving a hearing that has not been heard

#### 8.1 Who may move a hearing, and why

A move is a change of `hearing_date` (and optionally `purpose`) on a
`SCHEDULED`, `PASSED_OVER` or `ABANDONED` hearing. The reason decides the
path. Court-side moves are taken by a next hearing setter (#1.2).

| `RescheduleReason` | Path | Typical case |
| --- | --- | --- |
| `PRESIDING_OFFICER_ON_LEAVE` | court staff, no order | magistrate on leave |
| `COURT_HOLIDAY` | court staff, no order | holiday declared after listing |
| `COURT_NOT_SITTING` | court staff, no order | court did not sit |
| `NOT_REACHED` | court staff, no order | the board was not finished |
| `LISTED_IN_ERROR` | court staff, no order | wrong date entered |
| `PARTY_APPLICATION` | **order only** | Advance / Prepone or Postpone application accepted |
| `JUDICIAL_DIRECTION` | **order only** | the court moves it on its own motion |

Court-side reasons are administrative: the bench did not sit or did not reach
the matter, and nothing was decided. Party and judicial reasons are decisions,
and decisions are orders. `POST /reschedule/` with an order-only reason is
`400 E10013`.

For court-side reasons, `sought_by = COURT`. An order-driven move carries
`sought_by` from the order item (the side whose application was accepted, or
`COURT`). On accepting an Advance / Prepone or Postpone application, a next
hearing setter sets the new date on the order (`application-lifecycle.md`).

#### 8.2 Single move

```json
POST /api/v1/hearings/{id}/reschedule/
If-Unmodified-Since: Thu, 08 Oct 2026 05:40:00 GMT
{
  "hearing_date": "2026-11-03",
  "purpose": "APPEARANCE",
  "reason_code": "PRESIDING_OFFICER_ON_LEAVE",
  "reason_text": "PO on leave 3 Nov"
}
```

In one transaction, under the court lock of **both** dates' court (the same
court; one lock):

1. Validate the transition (#3) and the new date (#4). Same date and same purpose → `400 E10012`.
2. Write a `HearingDateChange` row.
3. Set `hearing_date`, `purpose`, `status = SCHEDULED`, `reschedule_count += 1`, a new `sequence` on the new date (#5), and the change reason on the history row (`update_change_reason`).
4. `on_commit`: `record_hearing_scheduled` if the purpose changed, signal `hearing_rescheduled`, notify parties.

`original_date` and `id` never change.

#### 8.3 Bulk move

Used when a magistrate goes on leave or a holiday is declared after dates were
given, and for the not-reached matters at the end of a day.

A bulk move is issued to parties as a **notification**, not an order: it is a
court communication about listings across several cases (`view-case.md` #8.2).
Its own requirements are still to be written up in a separate PRD; this
section may change to follow them.

**Preview** — `POST /api/v1/hearings/bulk-reschedule/preview/`

```json
{
  "court": "c0f2…",
  "hearing_ids": ["6f1c…", "7a22…"],
  "mode": "NEXT_AVAILABLE",
  "schedule_after": "2026-10-26",
  "block_source_dates": true,
  "reason_code": "PRESIDING_OFFICER_ON_LEAVE",
  "reason_text": "PO on leave 20–24 Oct"
}
```

* `mode = TO_DATE` takes `target_date` and moves every hearing to it.
* `mode = NEXT_AVAILABLE` takes `schedule_after` and fills sitting days after it in order, up to each day's free capacity (capacity minus listed minus provisional), keeping the hearings' relative order.
* Only court-side reasons are accepted (`E10013`).
* Every hearing must be on the given court and `SCHEDULED`, `PASSED_OVER` or `ABANDONED`. At most config `hearings.bulk_max_hearings` per job (`E10024`).

The response is `200` with `job_id`, `preview_expires_at` (config
`hearings.bulk_preview_minutes`, default 10), one line per hearing `{hearing_id,
from_date, to_date}`, and each target day's load before and after. A
`BulkRescheduleJob` is stored as `PREVIEWED` with its items. Nothing else
changes.

**Confirm** — `POST /api/v1/hearings/bulk-reschedule/{job_id}/confirm/` →
`202 Accepted` with `{ "job_id": "…", "status": "QUEUED" }`. An expired preview
is `409 E10015`; a job already confirmed is `409 E10016`.

`tasks.run_bulk_reschedule(job_id)`:

* moves each item in its own transaction through the #8.2 service, with `source = BULK`, `source_ref = job_id`;
* skips a hearing that started (`SKIPPED_STARTED`) or whose `updated_at` differs from the preview snapshot (`SKIPPED_CHANGED`), so a preview never overwrites a change made after it;
* records `FAILED` with `error_code` for anything else, without stopping the job;
* with `block_source_dates`, creates `PRESIDING_OFFICER_LEAVE` (or `NON_SITTING`) calendar entries on the source dates after the moves, so no new date can be given there;
* ends `COMPLETED` or `PARTIALLY_FAILED`;
* notifies once per affected case, after each item commits.

It is idempotent: it processes only items still `PENDING`, so a redelivered
message finishes the job instead of repeating it.

**Status** — `GET /api/v1/hearings/bulk-reschedule/{job_id}/` returns the job and
its items. The client polls it.

### 9. Court calendar

#### 9.1 Calendar

```json
GET /api/v1/courts/{court_id}/calendar/?from=2026-10-12&to=2026-11-30
{
  "data": [
    { "date": "2026-10-12", "sitting": true, "capacity": 40, "listed": 31, "provisional": 6,
      "by_purpose": [
        { "purpose": { "code": "APPEARANCE", "label": "Appearance" }, "listed": 12, "provisional": 2 },
        { "purpose": { "code": "EVIDENCE_OF_COMPLAINANT", "label": "Evidence of the complainant" }, "listed": 9, "provisional": 1 }
      ],
      "entry": null },
    { "date": "2026-10-20", "sitting": false, "capacity": 0, "listed": 0, "provisional": 0,
      "by_purpose": [],
      "entry": { "id": "…", "entry_type": "HOLIDAY", "reason": "Ayudha Puja" } }
  ],
  "meta": { "...": "standard envelope" }
}
```

The range is capped at 92 days. This is the date picker's source for the order
screen and the reschedule screens (`NXT-11`, `NXT-12`).

* `by_purpose` splits the day's `listed` and `provisional` counts by hearing purpose, one entry per purpose with any hearing that day, ordered by the purpose's `sequence`. Its counts add up to the day's `listed` and `provisional`.
* It is computed in the same grouped query as the day's totals, so it adds no query per day. Screens that do not show it ignore it.

#### 9.2 Entries

`POST /api/v1/courts/{court_id}/calendar/entries/` and
`DELETE /api/v1/courts/{court_id}/calendar/entries/{entry_id}/`.

* Creating a non-sitting entry on a date that has `SCHEDULED`, `PASSED_OVER` or `PROVISIONAL` hearings is `409 E10017`, with the counts. The client moves them with a bulk move that has `block_source_dates = true` (#8.3). A holiday never strands a listed hearing silently.
* Entries in the past cannot be created or deleted (`E10005`).
* Deleting an entry makes the day a sitting day again; nothing moves back.

#### 9.3 Business date

`GET /api/v1/courts/{court_id}/business-date/` →
`{ "business_date": "2026-10-08", "timezone": "Asia/Kolkata", "sitting": true, "sitting_time": "11:00" }`.

`sitting_time` comes from config `hearings.sitting_time.<COURT_CODE>`, else
`hearings.default_sitting_time`. It is what parties are told to report at:
a summons and the case page show a date and a time (join-a-case "Next hearing
date — date, day, time"), while the board stays date-only.

### 10. APIs

Mounted under `/api/v1/` per [`0000`](0000-api-coding-spec.md) #7, owned by
`apps/hearings/urls.py` — including `/cases/{case_id}/hearings/`, so `apps.cases`
stays unaware of hearings — with `drf-spectacular` annotations, the `hearings`
tag, the `meta` envelope and the standard error shape. Enum overrides are added
to `SPECTACULAR_SETTINGS["ENUM_NAME_OVERRIDES"]` (`HearingStatusEnum`,
`RescheduleReasonEnum`, `BulkRescheduleStatusEnum`).

#### 10.1 Summary

| Method | Path | Purpose | Who |
| --- | --- | --- | --- |
| GET | `/api/v1/hearings/` | Board and search | court staff |
| GET | `/api/v1/hearings/{id}/` | Hearing detail | court staff; parties of the case |
| POST | `/api/v1/hearings/{id}/start/` | #6.1 | hearing controller |
| POST | `/api/v1/hearings/{id}/pass-over/` | #6.2 | hearing controller |
| POST | `/api/v1/hearings/{id}/end/` | #6.3 | hearing controller |
| POST | `/api/v1/hearings/bulk-action/` | #6.6, end or pass over several | hearing controller |
| POST | `/api/v1/hearings/{id}/reschedule/` | #8.2, court-side reasons | next hearing setter |
| POST | `/api/v1/hearings/{id}/cancel/` | `LISTED_IN_ERROR` only (#7.6) | next hearing setter |
| PUT | `/api/v1/hearings/{id}/attendance/` | #6.5 | order data filler |
| GET | `/api/v1/hearings/current/?court=` | #6.4 | court staff |
| POST | `/api/v1/hearings/board/reorder/` | #5 | hearing controller |
| GET | `/api/v1/hearings/scheduling-queue/?court=` | Cases waiting for a date | court staff |
| GET | `/api/v1/hearings/counts/?court=` | Badge counts | court staff |
| POST | `/api/v1/hearings/bulk-reschedule/preview/` | #8.3 | next hearing setter |
| POST | `/api/v1/hearings/bulk-reschedule/{job_id}/confirm/` | #8.3, `202` | next hearing setter |
| GET | `/api/v1/hearings/bulk-reschedule/{job_id}/` | Job status | court staff |
| GET | `/api/v1/hearing-purposes/` | Active purposes | any registered user |
| GET | `/api/v1/courts/{court_id}/calendar/` | #9.1 | court staff |
| POST / DELETE | `/api/v1/courts/{court_id}/calendar/entries/` · `…/{entry_id}/` | #9.2 | next hearing setter |
| GET | `/api/v1/courts/{court_id}/business-date/` | #9.3 | any registered user |
| GET | `/api/v1/cases/{case_id}/hearings/` | Hearings of one case, newest first (`HRG-01`, `HRG-02`) | court staff; parties of the case |
| GET | `/api/v1/cases/{case_id}/hearings/next/` | The next hearing tile (`OVW-01`–`OVW-04`) | court staff; parties of the case |

There is no create, update or delete endpoint on `Hearing`. Dates come from
orders (#7) and court-side moves (#8); nothing else writes a hearing.

#### 10.2 Hearing representation

```json
{
  "id": "6f1c…",
  "hearing_date": "2026-10-08",
  "sequence": 4,
  "status": "SCHEDULED",
  "mode": "IN_PERSON",
  "purpose": { "code": "EVIDENCE_OF_COMPLAINANT", "label": "Evidence of the complainant" },
  "case": {
    "id": "a91e…",
    "display_number": "ST/241/2026",
    "title": "Sunil Varghese v. Anand Traders",
    "stage": { "key": "COMPLAINANT_EVIDENCE", "label": "Complainant Evidence" },
    "days_since_filing": 212,
    "beyond_trial_target": true
  },
  "advocates": [
    { "name": "Adv. Suresh Menon", "side": "COMPLAINANT" },
    { "name": "Adv. Rekha Pillai", "side": "ACCUSED" }
  ],
  "original_date": "2026-09-24",
  "reschedule_count": 1,
  "adjournments": { "COMPLAINANT": 0, "ACCUSED": 3, "COURT": 1 },
  "started_at": null,
  "ended_at": null,
  "heard_duration": "PT0S",
  "order_id": null,
  "allowed_actions": ["start", "pass_over", "reschedule"],
  "updated_at": "2026-10-07T18:02:11+05:30"
}
```

* `case` and `advocates` are built from **one** batched call each to `get_case_summaries` and `get_case_advocates` for the page's case ids. No per-row call crosses the module boundary.
* `allowed_actions` is computed from status, date and the caller's court actions in the hearing's court, so clients never duplicate the transition table and the cause list offers only what the caller may do (`CLS-06`, `CLS-08`).
* `adjournments` counts the case's adjournments by side (#11.3); `beyond_trial_target` compares `days_since_filing` with config `hearings.trial_target_days` (§143(3) NI Act; default 180).
* The detail endpoint adds `attendance` (the marks, and the rendered line for `HRG-08`), `date_changes`, `previous_hearing` and `next_hearing` (`{id, hearing_date, purpose, status}` of the confirmed hearing whose `previous_hearing` is this one, for `HRG-09`, `HRG-10`). The hearing summary is the text of `order_id`, read from the orders module by the client (`HRG-11`).
* Party-side callers never receive `PROVISIONAL` or `RELEASED` rows or `allowed_actions`.

#### 10.3 `GET /api/v1/hearings/`

| Query param | Notes |
| --- | --- |
| `court` | UUID; required for court staff lists |
| `date` | repeatable; defaults to the business date when `court` is given |
| `date_from`, `date_to` | range, capped at 92 days |
| `status` | repeatable `HearingStatus`; default `BOARD_STATUSES` |
| `purpose` | repeatable purpose code |
| `stage` | repeatable stage key, resolved through the cases selector |
| `advocate` | repeatable advocate id, from the advocates on the day's list (`CLS-07`) |
| `has_order` | repeatable: `NONE`, or the order's status — `DRAFTING`, `AWAITING_SIGNATURE`, `ORDER_DATA_TO_FILL`, `TRIGGERED` — from `order_id` and the orders module's status; an order sent for signing matches both of its statuses (`CLS-07`, `CLS-08`) |
| `case` | UUID |
| `search` | case number, title, party or advocate name (`search_case_ids`) |
| `not_reached` | `true`: `ABANDONED` hearings not yet moved or cancelled (#5) |
| `changed_since` | timestamp; hearings moved or confirmed since, for the "Recently scheduled" tab |
| `ordering` | default `status_order,sequence`; also `sequence`, `hearing_date`, `case_number`, `purpose` |
| `page`, `page_size` | `HearingPagination(PageNumberPagination)`, `page_size_query_param`, max 100; for one court's board on one `date`, max config `hearings.board_max_hearings` (`CLS-13`) |

The cause list fetches a whole day in one request: one `court`, one `date`,
`page_size = board_max_hearings` (`CLS-13`). When `count` is within the limit,
search, filters, grouping and paging run in the browser on the list already
loaded. A day over the limit is loaded in pages, and search and filters are
sent to the server with the parameters above.

#### 10.4 Other read endpoints

1. **Board and search** — above.
2. **`/cases/{case_id}/hearings/`** — same representation, newest first, all statuses visible to the caller.
3. **`/cases/{case_id}/hearings/next/`** — the case's `IN_PROGRESS` hearing, else its `SCHEDULED` one, else `{"hearing": null}` ("No hearing scheduled", `OVW-04`). The client shows "Today" when `hearing_date` is the business date.
4. **`/hearings/counts/?court=`** — `{ "today": 23, "by_status": { "IN_PROGRESS": 1, "SCHEDULED": 18, "PASSED_OVER": 2, "COMPLETED": 2, "ABANDONED": 0 }, "not_reached": 4, "scheduling_queue": 17, "stale_holds": 3 }`. `by_status` feeds the status quick filters (`CLS-07`). Only hearing-owned counts.
5. **`/hearing-purposes/`** — active purposes ordered by `sequence`; cacheable.
6. **`/hearings/current/`** — #6.4.
7. **`/courts/{court_id}/calendar/`** and **`/business-date/`** — #9.
8. **`/hearings/scheduling-queue/?court=`** — cases of the court that are listable and have **no** `SCHEDULED`, `IN_PROGRESS`, `PASSED_OVER` or `PROVISIONAL` hearing. Computed by query (`cases_awaiting_hearing` minus case ids with a live hearing), never stored, so it cannot drift. Each item has the case summary, advocates, `waiting_since` (the last hearing's `ended_at` or `cancelled_at`, else the registration date) and `reason` (`NEWLY_REGISTERED`, `NO_NEXT_DATE`, `HEARING_CANCELLED`). The court acts on it by drafting an order with a *Scheduling of hearing date* item.

#### 10.5 Permissions

Baseline: the default gates of [0040](0040-access-control.md) #2 (signed in,
registration finished, not awaiting approval, current terms accepted). On top
of that, in `permissions.py` (the Access section is the per-endpoint statement):

* **Court staff** — a user on the hearing's courtroom list (`organizations.selectors.is_court_reader`, spec 0029 #5.3). They see every hearing of their court in every status (`RLE-06`). Each action needs the court action in #1.2 at that court, enforced server-side (`ROL-06`, `RLE-04`); without it the action is `403 E10025`.
* **Parties** — a user whose `case_ids_visible_to(user)` includes the hearing's case (today; the Access section's HR-1 moves this to `apps.cases.access`). Read-only. They never see `PROVISIONAL` or `RELEASED` rows: a date is not announced before the order is triggered (`PUB-07`).
* **Everyone else** — a hearing on a case or court they are not involved in is `404 E00105`, never `403`, so the API does not reveal that it exists.
* Court staff acting on another court's hearing get `404 E00105` for the same reason; a party acting on a hearing it can see, or an employee not on the list calling a court collection, gets `403 E10018`.
* **Employees only on court collections.** The board, counts, current hearing, scheduling queue, bulk action, reorder, bulk reschedule preview and a court's calendar and calendar entries refuse an account that is not an employee's (`User.is_employee`, spec 0042) with `403 E01016` before any court lookup (spec 0040 #2). One hearing's routes, a bulk move's confirm and status routes, the hearing purposes, the business date and a case's hearings are not gated that way, so a hearing still answers `404 E00105` to an outsider, citizen or employee.
* Actions are read for the hearing's court only (`RLE-02b`); an action held in another courtroom grants nothing here.

Signing is not a hearing action and is not granted here.

#### 10.6 Error codes

Codes are defined in `apps/hearings/errors.py` with `apps.api.errors.define()`
under domain prefix `10`, reserved for `apps.hearings` in
[`0000`](0000-api-coding-spec.md) #9.2 and added to `apps.api.errors.DOMAINS`
before the first code is defined.

| Code | Name | Status | Raised when |
| --- | --- | --- | --- |
| `E10001` | `INVALID_TRANSITION` | 409 | action not allowed from the current status; error carries `allowed_actions` |
| `E10002` | `HEARING_STALE` | 412 | `If-Unmodified-Since` older than `updated_at` |
| `E10003` | `CASE_NOT_LISTABLE` | 409 | case not registered, disposed, in LPR or transferred |
| `E10004` | `CASE_ALREADY_SCHEDULED` | 409 | the case already has a `SCHEDULED` hearing |
| `E10005` | `DATE_IN_PAST` | 400 | date before the business date; `field = hearing_date` |
| `E10006` | `DATE_NOT_SITTING` | 400 | not a sitting day; `field = hearing_date` |
| `E10007` | `DATE_BEYOND_HORIZON` | 400 | more than `max_days_ahead` ahead |
| `E10008` | `DATE_NOT_AFTER_PREVIOUS` | 400 | not after the previous hearing's date |
| `E10009` | `COURT_DAY_FULL` | 409 | capacity reached, `capacity_mode = block` |
| `E10010` | `HEARING_NOT_TODAY` | 409 | starting a hearing not dated on the business date |
| `E10011` | `NOT_ON_ROLL` | 400 | attendance mark for a person not on the case's roll; `field = marks[i]` |
| `E10012` | `NOTHING_TO_CHANGE` | 400 | reschedule to the same date and purpose |
| `E10013` | `REASON_NEEDS_ORDER` | 400 | party or judicial reason on a court-side move; `field = reason_code` |
| `E10014` | `PURPOSE_INACTIVE` | 400 | retired or unknown purpose; `field = purpose` |
| `E10015` | `PREVIEW_EXPIRED` | 409 | bulk preview past `preview_expires_at` |
| `E10016` | `PREVIEW_ALREADY_CONFIRMED` | 409 | bulk job confirmed twice |
| `E10017` | `DATE_HAS_HEARINGS` | 409 | non-sitting entry on a date with live or held hearings |
| `E10018` | `NOT_COURT_STAFF` | 403 | court-staff endpoint called by anyone else |
| `E10019` | `BOARD_MISMATCH` | 400 | reorder list is not exactly the day's `SCHEDULED` hearings |
| `E10020` | `HOLD_NOT_FOUND` | 404 | in-process: no hold for the order |
| `E10021` | `HOLD_RELEASED` | 409 | in-process: confirming a released hold |
| `E10022` | `ATTENDANCE_LOCKED` | 409 | attendance on a hearing not yet started, or after its order was triggered |
| `E10023` | `HOLD_INVALID` | 409 | in-process: held date no longer valid when the order is triggered |
| `E10024` | `BULK_TOO_LARGE` | 400 | more hearings than `bulk_max_hearings` |
| `E10025` | `ROLE_REQUIRED` | 403 | court staff without the court action the action needs in this court (#1.2) |

Rules:

* Released codes never change meaning and are never reused.
* Every endpoint declares its codes with `error_responses(...)` ([`0000`](0000-api-coding-spec.md) #10.1).
* Codes `E10020`, `E10021`, `E10023` are raised in-process (#7.7); the orders module surfaces them on its own endpoints.
* A hearing the caller may not see is `404 E00105`, never a hearings code.
* Soft problems (a full day in `warn` mode, a case with a hold on another draft) are returned in a `warnings` array with the same code names, never as errors.

#### 10.7 Serializer responsibilities

Serializers check shape only: UUIDs, dates, enum values, `marks` with no
duplicate `(attendee_type, participant_id)` and `appearance_mode` only with
`PRESENT`, a non-empty
duplicate-free `hearing_ids` list, a reorder list without duplicates.
Transitions, dates, capacity and permissions are checked in the services under
a lock, because a serializer cannot hold one. `status`, `sequence`,
`status_order`, `original_date`, `reschedule_count`, `order_id`,
`heard_duration`, every timestamp and every `*_reason` are `read_only_fields`.

### 11. Cross-cutting

#### 11.1 Notifications

Sent through `apps.messaging` (`enqueue_sms`, `enqueue_email`) inside
`transaction.on_commit`, so a rolled-back change notifies no one. Recipients
are every party and advocate from `get_case_contacts`.

| Message key | Trigger | Context |
| --- | --- | --- |
| `HEARING_SCHEDULED` | confirm (#7.3) | case number, title, date, sitting time, purpose, court, mode |
| `HEARING_RESCHEDULED` | any move (#7.3, #8) | old date, new date, purpose, reason |
| `HEARING_CANCELLED` | cancel (#7.6) | date, case number |

Rules:

* Nothing is sent for `PROVISIONAL`, `change` or `release`: the date was never announced (`NXT-10`).
* A bulk move sends one message per case, not per hearing.
* Templates are `MessageTemplate` rows seeded by migration, with uppercase keys ([`0009`](0009-messaging.md)); SMS templates need DLT template ids for the SMS gateway addon.
* A messaging failure never fails the hearing change.

#### 11.2 Trial target

§143(3) NI Act asks that a summary trial be concluded within six months of the
complaint. The module does not block anything on it; it makes it visible:
`days_since_filing` and `beyond_trial_target` on every hearing, and the
`beyond_trial_target` flag usable as a board filter. The target is config
`hearings.trial_target_days`, because case types other than §138 will need
their own.

#### 11.3 Adjournments

An adjournment is counted when:

* a hearing is **ended** with `adjournment_sought_by` set; or
* a hearing is **moved** with `sought_by` = `COMPLAINANT` or `ACCUSED` (a party application).

Court-side moves count against `COURT`. `selectors.adjournment_counts(case_id)`
returns `{COMPLAINANT, ACCUSED, COURT}`. When a side's count reaches config
`hearings.adjournment_warning_threshold` (default 2, §346 BNSS), the hold and
the move return a `warnings` entry `ADJOURNMENT_LIMIT_REACHED` naming the side.
It never blocks: granting a further adjournment for recorded reasons is the
court's power, exercised in the order.

These counts and `HearingDateChange` are the data a pendency dashboard needs —
adjournments per case, time between hearings, stage-wise ageing — without
re-reading history tables.

#### 11.4 Background processing

Dramatiq actors in `apps/hearings/tasks.py`, enqueued with
`transaction.on_commit`, taking identifiers only, idempotent:

```text
run_bulk_reschedule(job_id)          # #8.3
expire_bulk_previews()               # periodic; PREVIEWED past expiry -> EXPIRED
end_day(court_id, business_date)     # periodic, at midnight IST
```

`end_day`, run at midnight IST for every court, for the day just ended:

* every hearing of that day still `SCHEDULED`, `IN_PROGRESS` or `PASSED_OVER` becomes `ABANDONED`, with `abandoned_at = now()`; an `IN_PROGRESS` one adds its open period to `heard_duration` (`HRG-05`, `HRG-08`). Abandoned hearings are not reached (#5) and wait for court staff or an order; no date is invented;
* reports holds older than `hearings.stale_hold_days` in `counts.stale_holds`.

Dramatiq has no scheduler of its own; periodic actors are triggered by a
management command run from cron, or a scheduler such as `periodiq` (#12,
question 6).

#### 11.5 Concurrency

Two clerks giving the last free slot on a day, or acting on the same hearing
at once, must not both succeed.

* Every service that assigns a `sequence`, counts capacity or starts a hearing first takes `select_for_update()` on the court's `Organization` row. All board writes for a court are serialised; at one court's volume this costs nothing measurable.
* The hearing row is then locked and its status re-read before the transition is checked.
* Locks are always taken in the order court → hearing(s) by id, so concurrent bulk items and single moves cannot deadlock.
* The partial unique constraints of #2.1 are the backstop when application logic is wrong.
* SQLite (`config.settings.test`) ignores `select_for_update()`; concurrency tests assert the constraints and the re-read checks, which hold on both backends.

#### 11.6 Signals

`apps.hearings.signals`, each sent on commit with `hearing_id` and `case_id`:

| Signal | When | Typical subscriber |
| --- | --- | --- |
| `hearing_scheduled` | confirm of a new date | — |
| `hearing_rescheduled` | any move; carries `from_date`, `to_date` | applications: an Advance / Prepone or Postpone application on the hearing may need to expire (`ALC-30`, `Q-8`) |
| `hearing_ended` | end, and abandonment by the midnight sweep | applications: expiry when the hearing passes (`ALC-30`) |
| `hearing_cancelled` | cancel | applications, processes |

A subscriber reads hearing facts back through `apps.hearings.selectors`, never
from the signal's payload alone. Processes keep the `hearing_id` and read the
current date live, which is why a moved warrant needs no replacement
(`PRC-06`, `PIA-02`).

#### 11.7 Selectors for other modules

```text
selectors.get_hearing(hearing_id) -> HearingRef
selectors.next_hearing(case_id) -> HearingRef | None          # IN_PROGRESS, else SCHEDULED
selectors.has_scheduled_hearing(case_id) -> bool              # Advance / Postpone "Available when"
selectors.hearings_of_case(case_id) -> list[HearingRef]
selectors.adjournment_counts(case_id) -> dict[str, int]
selectors.day_load(court_id, date) -> DayLoad
```

`HearingRef` is a frozen dataclass: `id`, `case_id`, `court_id`,
`hearing_date`, `purpose_code`, `purpose_label`, `status`, `sequence`, `mode`.
`next_hearing` is also what the application module pre-fills as the suggested
decision date (`ALC-10`).

#### 11.8 Caching

* `hearings_hearingpurpose` is added to `CACHALOT_ONLY_CACHABLE_TABLES` ([`0012`](0012-redis-caching.md)).
* `hearings_hearing`, `hearings_hearingattendance` and `hearings_courtcalendarentry` are **not** cached by cachalot. The board changes every few minutes during court hours; invalidation churn would cost more than the queries. The `ETag` on `/current/` (#6.4) does the work instead.
* Target p95: board of 200 hearings under 300 ms with selector batching; `/current/` and `/counts/` under 100 ms.

#### 11.9 Configuration

Read from the configuration store, `config_set = "hearings"`, coerced at the
read boundary ([`0018`](0018-configuration-store.md)):

| `config_key` | Default | Notes |
| --- | --- | --- |
| `max_hearings_per_day` | `40` | default daily capacity (#4) |
| `capacity_mode` | `warn` | `warn` or `block` |
| `non_sitting_weekdays` | `SUN` | comma-separated weekday codes |
| `max_days_ahead` | `365` | date horizon |
| `default_sitting_time` | `11:00` | #9.3 |
| `sitting_time.<COURT_CODE>` | — | per-court override |
| `trial_target_days` | `180` | §143(3) NI Act (#11.2) |
| `adjournment_warning_threshold` | `2` | §346 BNSS (#11.3) |
| `stale_hold_days` | `7` | #7.4 |
| `bulk_max_hearings` | `500` | #8.3 |
| `board_max_hearings` | `500` | #10.3; a whole day's board in one request, set above a normal day (`CLS-13`) |
| `bulk_preview_minutes` | `10` | #8.3 |
| `business_date_override` | — | non-production only; system check (#4) |

No new environment variables. Nothing here is a secret.

#### 11.10 Admin

* `HearingPurpose`, `CourtCalendarEntry`: editable, `AuditUserAdminMixin`, `SimpleHistoryAdmin`.
* `Hearing`, `HearingDateChange`, `BulkRescheduleJob`: **read-only**. Admin never moves, starts or cancels a hearing; every change goes through the services so locks, logs, signals and notifications cannot be skipped.

### 12. Testing

* **Lifecycle:** every allowed transition; every disallowed one returns `409 E10001` with `allowed_actions`; terminal states accept nothing.
* **Hold → confirm:** hold creates an invisible `PROVISIONAL` row with no notification; it is counted as `provisional` in the day's load; change moves it with no `HearingDateChange`; release by each reason; confirm assigns the next `sequence`, notifies and calls `record_hearing_scheduled` once; a second confirm by the same order returns the same hearing.
* **Confirm failures:** date passed between hold and triggering; date became a holiday; case disposed; case already has a `SCHEDULED` hearing; hold released. `validate()` reports each without writing.
* **Held move:** a *Rescheduling* hold leaves the original on its old date until the order is triggered; confirm moves the original in place, keeps its id, writes `HearingDateChange` with `source = ORDER`, and releases the hold as `CONSUMED`.
* **Courtroom:** start only on the business date; several `IN_PROGRESS` in one court allowed; pass over and restart keeps the first `started_at` and sums `heard_duration` over both periods; end without an order; end starts nothing else; a heard hearing cannot be started again.
* **Bulk end and pass over:** a `SCHEDULED` hearing ended in bulk is started and ended at the same time; ineligible hearings are skipped and reported; the rest are applied.
* **Attendance:** roll of every complainant, accused and PoA holder with one advocate line per party that has one; full replace; unmarked people have no row; `NOT_REQUIRED` accepted; a person not on the roll rejected with `E10011`; `attendance_complete` false until all are marked; `appearance_mode` only with `PRESENT`; locked after `lock_attendance`.
* **Board:** grouped and ordered by `status_order, sequence`; gaps kept after a move; reorder rewrites only `SCHEDULED` sequences and rejects a partial or foreign list; not-reached filter.
* **Moves:** court-side reasons accepted, party and judicial reasons rejected with `E10013`; same date and purpose rejected; `reschedule_count`, `original_date`, `HearingDateChange` and history reason written.
* **Bulk:** preview changes nothing; `NEXT_AVAILABLE` respects free capacity including holds and keeps relative order; expired and double confirm rejected; started and changed hearings skipped; source dates blocked; redelivery finishes rather than repeats; one notification per case.
* **Calendar:** sitting-day rule with weekday config and each entry type; `by_purpose` counts per purpose add up to the day's `listed` and `provisional`; a non-sitting entry on a date with hearings or holds rejected with counts; past entries rejected.
* **Cancel:** case closure cancels `SCHEDULED`/`PASSED_OVER`/`ABANDONED`, releases other drafts' holds, leaves the `IN_PROGRESS` hearing and the triggering order's own hold; `LISTED_IN_ERROR` is the only direct cancel.
* **Business date:** IST boundary around midnight UTC; override honoured outside production and refused by the system check in production.
* **Adjournments and trial target:** counts by side from ends and moves; warning at the threshold, never a block; `beyond_trial_target` flips at `trial_target_days`.
* **Visibility:** court staff see their court only; parties see their cases only and never `PROVISIONAL`/`RELEASED`; others get `404 E00105`; one hearing's action routes return `403 E10018` to its parties, and court collections `403 E01016` to any citizen.
* **Court actions:** each action allowed with its court action (#1.2) in the hearing's court and refused with `403 E10025` without it; an action held only in another courtroom is `404 E00105` on one hearing's routes and `403 E10018` on a court collection; `allowed_actions` follows the caller's actions. The matrix test of the Access section (HR-4) covers every row.
* **Concurrency:** two holds racing for a day's last place in `block` mode leave one; two starts of one hearing leave one; constraints asserted directly.
* **Midnight sweep:** `SCHEDULED`, `IN_PROGRESS` and `PASSED_OVER` hearings of the day become `ABANDONED` with `abandoned_at`; an open `IN_PROGRESS` period is added to `heard_duration`; heard hearings untouched.
* **Selectors and signals:** batched case calls (assert query and call counts for a page of 50); every signal sent once, on commit, never on rollback.
* **Isolation:** `apps.cases` does not import `apps.hearings`; `apps.hearings` does not import `apps.orders` or `apps.applications`.
* **API:** success paths, permissions, `meta` envelope, pagination, filters (including `advocate`, and `has_order` by order status with an order sent for signing matching both of its statuses), a whole day's board in one page up to `board_max_hearings`, read-only fields, `ETag`/`304` on `/current/`. Error tests assert `code` and `field`, never the message ([`0000`](0000-api-coding-spec.md) #13); every code in #10.6 is covered and declared in the schema.

Quality checks before committing:

```bash
cd src && DJANGO_SETTINGS_MODULE=config.settings.test pytest
cd src && ruff check . && ruff format .
cd src && python manage.py check
```

---

## Access

In the format of [0040](0040-access-control.md) #5. The rules there (A-1 to
A-11) apply; this section says only what is particular to hearings. It covers
every endpoint `apps/hearings/urls.py` serves, under `hearings/`,
`hearing-purposes/`, `courts/{court_id}/` and `cases/{case_id}/hearings/`.

`PUT hearings/{hearing_id}/next-hearing/` sits under the same path but is
served by `apps.orders` (`apps/orders/urls.py`) and specified in
[0039](0039-court-order.md) #10.5; its row belongs to 0039, not to this
section. 0039 has no Access section yet. It checks `hearings.set_next` (this
module's action) at the hearing's courtroom, but answers a caller who cannot
see the hearing, a citizen or staff of another courtroom, with
`403 E14019` rather than `404 E00105` (A-1). That is recorded as a follow-up
for 0039's own section (Follow-ups).

A hearing is always a hearing of a **registered** case: a date can be held only
for a listable case (#7.1, `get_listability`). So the party columns need no
"once filed" condition: by the time a hearing exists, every party on either
side reads the case (0040 #4, `cases.access.PARTY_READABLE_STATUSES`).

### Court actions

Declared in `apps/hearings/court_actions.py` (spec 0029 #3.3). All are held at
a courtroom, never at the establishment (`RLE-02b`).

| Action | Level | Scope | PRD role(s) | Allows |
| --- | :-: | --- | --- | --- |
| `hearings.start` | C | — | Hearing controller | Start a scheduled or passed-over hearing on its day (#6.1). |
| `hearings.pass_over` | C | — | Hearing controller | Pass over a hearing, singly or in bulk (#6.2, #6.6). |
| `hearings.end` | C | — | Hearing controller | End a hearing, singly or in bulk; a bulk end of a scheduled hearing starts it too (#6.3, #6.6). |
| `hearings.reorder` | C | — | Hearing controller *(proposed, question 11)* | Put the day's waiting hearings in a new order (#5). |
| `hearings.set_next` | C | — | Next hearing setter | Move a hearing for a court-side reason, singly or in bulk; cancel one listed in error; add or remove calendar entries (#7.6, #8, #9.2). Orders checks it to set the next date (0039 #6.4, #10.5). The moves and the calendar are proposed for this role (question 11). |
| `hearings.mark_attendance` | C | — | Order data filler | Replace a hearing's attendance roll (#6.5, `ROL-02`). |

- `court-roles.md` §2 names Hearing controller with start, end and pass over
  only, and names no role for reorder, court-side moves or the calendar
  (question 11). The code groups them as above; 0040 #6.2 lists the same
  grouping, `hearings.reorder` and `hearings.mark_attendance` included.
- Which staff title holds each PRD role is per-state seed data (0040 #6.5).

### Access table

No endpoint opts out of the default gates (0040 #2). The court collections add
`IsCourtEmployee` through `EmployeeOnlyMixin`: the board, current, counts,
scheduling queue, bulk action, reorder and bulk-move preview (the viewsets'
`detail=False` routes), and a court's calendar and calendar entries
(`CourtHearingsViewSet.employee_actions`). A citizen, a system admin's account
included, gets `403 E01016` there before any court lookup. One hearing's
routes, a bulk move's confirm and status routes, the business date, the
hearing purposes and a case's hearings do not add it, so an outsider is told a hearing does not exist
(A-1), citizen or employee alike.

In the Court column, `R` is a court reader of the courtroom concerned (0040
#6.3): on its list, `is_court_reader(user, None, courtroom)`. The courtroom is
the hearing's (`Hearing.court_id`) on one hearing's routes, the `court` in the
query or body on a collection, the job's on a bulk move, the path's on a
court's routes, and the case's (`Case.court_id`) on a case's hearings.

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Read the board and court lists | `GET hearings/?court=`, `hearings/current/?court=`, `hearings/counts/?court=`, `hearings/scheduling-queue/?court=` | ✗ | ✗ | ✗ | ✗ | ✗ | R | `403 E01016` (not an employee); `400 E00002` (no `court`); `403 E10018` (not on the courtroom's list, or an unknown `court`) | `CLS-06`, `CLS-07`, `CLS-13`, `HRG-10`, `RLE-06` |
| Read a court's calendar | `GET courts/{court_id}/calendar/` | ✗ | ✗ | ✗ | ✗ | ✗ | R | `403 E01016`; `404 E00105` (unknown organization); `403 E10018` | `NXT-11`, `NXT-12` |
| Read one hearing | `GET hearings/{id}/` | ✓ announced only | ✓ announced only | ✓ announced only | ✓ announced only | ✗ (as advocate) | R | `404 E00105` | `HRG-09`, `HRG-10`, `HRG-11`, `PUB-07` |
| Read a case's hearings | `GET cases/{case_id}/hearings/`, `cases/{case_id}/hearings/next/` | ✓ announced only | ✓ announced only | ✓ announced only | ✓ announced only | ✗ (as advocate) | R | `404 E00105` | `HRG-01`, `HRG-02`, `OVW-01`–`OVW-04`, `PUB-07` |
| Run the courtroom | `POST hearings/{id}/start/`, `pass-over/`, `end/` | ✗ | ✗ | ✗ | ✗ | ✗ | R + `hearings.start`, `hearings.pass_over`, `hearings.end` respectively | `404 E00105`; `403 E10018` (a party); `403 E10025`; `412 E10002`; `409 E10001`, `E10010` | `HRG-00`, `HRG-02`–`HRG-08`, `RLE-04` |
| End or pass over in bulk | `POST hearings/bulk-action/` | ✗ | ✗ | ✗ | ✗ | ✗ | R + `hearings.end` (`END`) or `hearings.pass_over` (`PASS_OVER`) | `403 E01016`; `403 E10018`; `403 E10025`; a hearing of another court, or one that cannot take the action, is returned under `skipped` (`E00105`, `E10001`, `E10010`) | `HRG-07` |
| Reorder the board | `POST hearings/board/reorder/` | ✗ | ✗ | ✗ | ✗ | ✗ | R + `hearings.reorder` | `403 E01016`; `403 E10018`; `403 E10025`; `400 E10019` | — (question 11) |
| Mark attendance | `PUT hearings/{id}/attendance/` | ✗ | ✗ | ✗ | ✗ | ✗ | R + `hearings.mark_attendance` | `404 E00105`; `403 E10018` (a party); `403 E10025`; `409 E10022`; `400 E10011` | `ATT-01`–`ATT-04`, `ROL-02` |
| Move or cancel one hearing | `POST hearings/{id}/reschedule/`, `hearings/{id}/cancel/` | ✗ | ✗ | ✗ | ✗ | ✗ | R + `hearings.set_next` | `404 E00105`; `403 E10018` (a party); `403 E10025`; `400 E10013` (reschedule); `412 E10002`; `409 E10001`, `E10004`, `E10009`; `400 E10005`, `E10006`, `E10007`, `E10012`, `E10014` | `PUB-07`; — (court-side moves: question 11) |
| Preview a bulk move | `POST hearings/bulk-reschedule/preview/` | ✗ | ✗ | ✗ | ✗ | ✗ | R + `hearings.set_next` | `403 E01016`; `403 E10018`; `403 E10025`; `404 E00105` (field `hearing_ids`: a hearing of another court); `400 E10013`, `E10024`, `E10005`, `E10006`, `E10007`, `E10012`; `409 E10001`, `E10009` | — (#8.3; PRD to be written) |
| Confirm a bulk move | `POST hearings/bulk-reschedule/{job_id}/confirm/` | ✗ | ✗ | ✗ | ✗ | ✗ | R + `hearings.set_next` | `404 E00105`; `403 E10025`; `409 E10015`, `E10016` | — (#8.3) |
| Follow a bulk move | `GET hearings/bulk-reschedule/{job_id}/` | ✗ | ✗ | ✗ | ✗ | ✗ | R | `404 E00105` | — (#8.3) |
| Change the court calendar | `POST courts/{court_id}/calendar/entries/`, `DELETE courts/{court_id}/calendar/entries/{entry_id}/` | ✗ | ✗ | ✗ | ✗ | ✗ | R + `hearings.set_next` | `403 E01016`; `404 E00105` (unknown organization or entry); `403 E10018`; `403 E10025`; `400 E10005`; `409 E10017` | — (question 11) |
| Read hearing purposes | `GET hearing-purposes/` | any user | any user | any user | any user | any user | any user | — | — |
| Read a court's business date | `GET courts/{court_id}/business-date/` | any user | any user | any user | any user | any user | any user | `404 E00105` (unknown organization) | — (join-a-case "Next hearing date — date, day, time") |

- **Announced only:** a party never sees a `PROVISIONAL` or `RELEASED` hearing
  (`PUB-07`): its detail is `404 E00105`, the case's list leaves it out, and
  neither `next/` nor the detail's `next_hearing` returns it.
- **Party columns today** are `permissions.is_party`, which is
  `cases.selectors.case_ids_visible_to`: the filer, an `is_active` complainant,
  accused or PoA holder whose person is the user, and an `is_active` advocate
  of any party. The table is the target; HR-1 and HR-2 below bring the code to
  it.
- **Parties who can see the hearing** get `403 E10018` on every act on it (A-2);
  anyone who cannot gets `404 E00105` (A-1). On a court collection, which
  hides no entity, an employee not on the courtroom's list gets `403 E10018`,
  and a citizen `403 E01016` before that.
- **Order of refusals on court routes:** not visible (`404 E00105`), then a
  party (`403 E10018`), then court staff without the action (`403 E10025`),
  then a stale write (`412 E10002`), then state and date (`409`, `400`);
  reschedule refuses an order-only reason (`400 E10013`) first. The query or
  body is validated before the access check on the board, current, counts,
  scheduling queue, end, the bulk action, reorder and the bulk preview, and
  after it on reschedule, attendance, the calendar and the calendar entries.
  So a caller who cannot see a hearing and sends `end/` an invalid
  `adjournment_sought_by` gets `400 E00005` before `404 E00105`, and an
  employee not on the list who sends a malformed request to one of the first
  group gets `400` before `403 E10018`. Neither discloses a hearing.
- **Clerks:** no case access until office access exists (0040 #3.1). Nothing a
  clerk would do here is signing (`ROLE-08`), so an office member will read as
  their advocate does.
- **Court column on the party rows:** being on the case's courtroom list is
  enough to read; no action is needed (`RLE-06`). Establishment action holders
  (Scrutiny officer, Case registerer) read no hearing: a hearing's case is
  registered, so only its courtroom's staff read it (0040 R-3). Staff of
  another courtroom, holding every hearing action there, get `404 E00105` on
  one hearing's routes and a case's hearings, and `403 E10018` on this
  courtroom's collections (A-5).

### Visibility notes

- **Lists:** the board, current, counts, scheduling queue and calendar list
  one courtroom, the `court` asked for or in the path, and only for its staff.
  No hearings list spans courtrooms, so none filters by `courtrooms_of` or
  `visible_case_ids`. A case's hearings list one case, for its parties and its
  courtroom's staff. The bulk action and the bulk preview act only on hearings
  of the `court` given (others are skipped or refused, as in the table).
- **Hidden rows:** `PROVISIONAL` and `RELEASED` hearings, from parties
  (Announced only, above). Court staff see every status, except through
  `next/` and the detail's `next_hearing`, which never return an unannounced
  hearing to anyone.
- **Hidden fields:** a party's response has no `allowed_actions` key; court
  staff get it filtered by the actions they hold at the hearing's courtroom
  (an empty list for staff holding none). Every other field, attendance and
  date changes with their reasons included, is the same for parties and court
  staff.
- **The hearing's court and the case's court** are both read: one hearing's
  routes check `Hearing.court_id`, a case's hearings check `Case.court_id`
  (`get_listability`). They are the same while a case stays in its courtroom.
  Transfer between courts is out of scope.
- **Business date for any organization:** `GET courts/{court_id}/business-date/`
  accepts any organization id, not only a courtroom, and returns the
  deployment's default sitting time for one with no override (#9.3). It
  reveals nothing about any case.
- **Gate refusals:** an anonymous caller gets `403 E00102`, not `401`: the
  API uses session authentication only, which sends no
  `WWW-Authenticate` header. An unfinished registration gets `403 E01006`, an
  advocate or clerk awaiting approval `403 E00104` (gate 3 has no code of its
  own, 0040 #2), and a citizen who owes the current terms `403 E01007`.
- **States:** start needs the hearing's day (`409 E10010`); every transition
  is checked against the status (`409 E10001`); attendance needs a started
  hearing whose order is not triggered (`409 E10022`); a bulk preview can be
  confirmed once and before it expires (`409 E10015`, `E10016`); a
  non-sitting entry needs a date with no live or held hearings
  (`409 E10017`).
- **System admins** (0040 #9): no API view or service in `apps.hearings`
  branches on `is_staff`, `is_superuser` or groups (A-10). A superuser or
  `is_staff` account that is not an employee's is a citizen here: `403 E01016`
  on the collections, `404 E00105` on one hearing's, a bulk move's and a
  case's routes, and what any user gets on the hearing purposes and the
  business date. The admin is read-only for `Hearing`, `HearingDateChange`
  and `BulkRescheduleJob` (#11.10). `CourtAccess.is_staff` in `permissions.py` means "on the
  courtroom's list", not Django's flag (HR-5).
- **Open questions:** 11.

### Changes to the code

The table above is the target. Today's code differs as follows. 0040 #8 has a
module fix its code with its access section; here the section lands first, so
the target is agreed before the code, and the changes below follow in later
code changes. Each was observed by calling the endpoints with `APIClient`
against the test database, unless it says it was read from the code.

- **HR-1, one rule for "on the case"** (0040 #4, A-8). `permissions.is_party`
  and `case_access` keep their own copy of who is on a case: they call
  `cases.selectors.case_ids_visible_to` directly, with no case status and no
  filing-side rule. `apps.cases.access` is the one place for it. The change:
  - `visible_hearing` and `case_access` decide a party through
    `apps.cases.access` (`require_case_viewer`, or a non-raising
    `is_case_viewer` added beside it for the hearing check). On one hearing's
    routes and the court collections, court access stays
    `court_access(user, court_id)`, as now; on a case's hearings it follows the
    case module (below).
  - A party of a case that is **not registered** is told it does not exist.
    Today an accused, or an accused's advocate, linked to a draft or a case
    awaiting registration gets `200` with an empty list from
    `GET cases/{case_id}/hearings/`, and `{"hearing": null}` from `next/`,
    where the case module answers `404 E00105` (A-1;
    `cases.access.PARTY_READABLE_STATUSES`: the accused side reads from
    registration). The filing side keeps reading its own draft's (empty)
    list, as it reads the draft.
  - Establishment action holders read a case not yet registered through
    `cases.access` (0040 #6.3), so after HR-1 they get `200` with an empty
    list on its hearings, as the courtroom's staff do today. They still read
    no hearing.
  - On a case's hearings, court reading follows the case module's
    courtroom rule (`cases.access.is_court_reader`): the courtroom's staff once
    the case is `REGISTERED`. Today `case_access` uses `Case.court_id` whatever
    the status, so a courtroom's staff read the (empty) hearings list of a case
    forwarded to them but not yet registered, which the case module hides from
    them.
  - A complainant or PoA holder matched by mobile number before their account
    is linked (`signing.signer_q`, `cases.access.filing_side`) reads hearings
    as they read the case. Today they get `404 E00105` (read from the code:
    `case_ids_visible_to` matches only `person.user`).
- **HR-2, live relationships** (A-4). A participant whose `end_date` is past,
  and an advocate whose representation's `to_date` is past, still read every
  hearing of the case today (`200` on `GET hearings/{id}/`,
  `cases/{case_id}/hearings/` and `next/`), because `case_ids_visible_to` and
  `filing_side` check only `is_active`. The fix is 0040 C-1 in `apps.cases`;
  HR-1 picks it up with no change here beyond the tests.
- **HR-3, the catalogue** (0040 #6.2, #5.1): `hearings.reorder` and
  `hearings.mark_attendance` are declared in code but were missing from 0040
  #6.2. Added there in this change; no code change. 0040 #7 also listed
  `hearings.W001` as an existing check; `checks.py` retired it (never reused)
  and the check today is `hearings.E001` (#4). Corrected there too. 0029
  #3.3's catalogue does not list the two actions either; it is not updated
  here (Follow-ups).
- **HR-4, tests** (0040 #10). `apps/hearings/tests/test_access.py`, the matrix
  test generated from the table: one case per row × column, with the scrutiny
  test factories' `make_user(*duties, at=…)` (or `make_staff`) for the Court
  column. Each `✓` passes; each `✗` gets its row's status and code. It adds
  the rule tests `test_api.py` does not have today:
  - an ended participant and an ended representation are `404 E00105` (HR-2);
  - an accused linked to an unregistered case is `404 E00105` on both case
    routes (HR-1);
  - an establishment action holder (for example `scrutiny.forward`) reads no
    hearing of a registered case (`404 E00105`; `403 E10018` on the
    collections);
  - a superuser and an `is_staff` account get `403 E01016` on the collections
    and `404 E00105` on one hearing's, a bulk move's and a case's routes
    (A-10);
  - a witness linked to the case, and a clerk, get `404 E00105`;
  - the gates `E00104` and `E01007`, and `E01016` on every court collection.
  `test_api.py` already covers staff of another courtroom (`404 E00105`), a
  party acting (`403 E10018`), each action without its grant (`403 E10025`)
  and the gates `E00102` and `E01006` (on `hearing-purposes/`).
  `users/tests/test_employees.py` covers the employee gate on the board and
  the calendar only.
- **HR-5, naming:** rename `CourtAccess.is_staff` to `on_list` (and the
  `require_staff` family to match, for example `require_on_list`). It is not
  Django's `is_staff`, but 0040 #10's isolation test (no module outside
  `organizations` reads `is_staff` for authorization) would otherwise need an
  exception for it.

Files:
- `src/apps/hearings/permissions.py`, `views.py` (HR-1, HR-5)
- `src/apps/cases/access.py` (`is_case_viewer`, HR-1; `filing_side`, C-1), `selectors.py` (`case_ids_visible_to`, C-1, HR-2)
- `src/apps/hearings/tests/test_access.py` (HR-4)
- `src/apps/hearings/tests/factories.py` (`make_case` sets `Case.establishment_id`, which `cases.access.is_court_reader` needs; HR-1)
- `spec/0040-access-control.md` #6.2, #7 (HR-3, in this change)

### Follow-ups

- **0039:** its Access section gives `PUT hearings/{hearing_id}/next-hearing/`
  and `PUT orders/{id}/next-hearing/` their rows. Today the first answers a
  caller who cannot see the hearing with `403 E14019`, not `404 E00105` (A-1).
- **0029 #3.3:** its catalogue gains `hearings.reorder` and
  `hearings.mark_attendance`.
- **0040 #4:** it words the party rule as "once filed", while
  `cases.access.PARTY_READABLE_STATUSES` reads from registration (0017 Access
  notes the same). One of them should change.
- **court-roles.md:** question 11 (which PRD role holds reorder, court-side
  moves, `LISTED_IN_ERROR` cancellation and calendar entries).

---

## Design decisions

| # | Decision | Options | Direction |
| --- | --- | --- | --- |
| 1 | Coupling to cases | Copy case fields / FK + selectors | One `PROTECT` FK; everything else through `apps.cases.selectors` |
| 2 | Who fixes a date | Direct scheduling endpoint / orders only | Orders only (`ORD-`, `NXT-`, `PUB-07`); court-side moves are the one exception |
| 3 | Dates before the order is triggered | Not stored / stored on the order / `PROVISIONAL` hearing | `PROVISIONAL` hearing — the load counts it and confirm is a status change (`NXT-10`–`NXT-14`) |
| 4 | Rescheduling | New row / edit in place | In place, with `HearingDateChange` — the id stays stable for processes and applications |
| 5 | A held move | Edit the original at once / separate provisional row | Separate row; the original stays on its date until the order is triggered, then moves in place |
| 6 | Adjournment at a hearing | A status / how a hearing ends | `COMPLETED` + next date + `adjournment_sought_by` |
| 7 | Reschedule requests from parties | Request engine / applications | Applications (Advance / Prepone, Postpone), accepted by an order |
| 8 | Court-side moves | Need an order / staff action with a reason | Staff action, limited to administrative reasons |
| 9 | Hearing summary | Text on the hearing / the order's text | The order's text (`HRG-11`); the hearing stores `order_id` |
| 10 | Attendance | Only in the order text / structured marks | Structured marks per person on the case's roll; the order prints the lines (`ATT-01`–`ATT-04`) |
| 11 | Ending a hearing and calling the next | One combined control / separate controls | Separate start, end and pass over on the cause list (`HRG-02`); ending starts nothing |
| 12 | Not-reached matters | Auto-adjourn / leave for staff | `ABANDONED` at midnight (`HRG-05`), then left for staff; the system never invents a date |
| 13 | Hearing terminal for a closed case | `ABATED` / `CANCELLED` with a reason | `CANCELLED` — abatement is a case outcome, not a hearing status |
| 14 | Case stage | Hearings move the stage / tell cases | Tell cases; the case lifecycle owns its rules |
| 15 | Capacity | Always block / configurable | `warn` by default; `block` per deployment |
| 16 | Board ordering | Recompute serials / stable with gaps | Stable with gaps, explicit reorder |
| 17 | Locking | Row locks on hearings / court row lock | Court row lock — serialises sequence and capacity per court |
| 18 | Hearing state machine | 0011 workflow engine / service transition table | Service transition table — one workflow per case in 0011, many hearings per case here |
| 19 | Live *Next case* button | WebSocket / polling with `ETag` | Polling with `ETag`; push later (`HRG-10`) |
| 21 | Permissions | Staff titles / roles per courtroom | Court actions per courtroom, granted through roles (0029); titles are never checked |
| 22 | Hearings in progress per court | One / several | Several (`HRG-06`); no per-court constraint |
| 20 | Time of hearing | Slot per hearing / court sitting time | Court sitting time for parties; date-only board |

---

## Open questions

1. Is a session (forenoon / afternoon) or a time slot needed on a hearing, or is the court's sitting time enough?
2. Must a confirm fail when the case already has a scheduled hearing (current behaviour), or should a second scheduling order replace it as a move?
3. Can one hearing cover several connected cases of the same accused (the §138 practice of trying cheques of one transaction together)? This spec assumes one case per hearing.
4. ~~Where does court membership and its roles live — `apps.organizations` (proposed) or `apps.users`?~~ **Answered** by spec 0029: courtroom lists and court roles live in `apps.organizations`, and hearings checks court actions (#1.2).
5. Should a court-side bulk move above some size need the magistrate's confirmation, or is a next hearing setter's action with audit enough?
6. Which scheduler triggers periodic actors in production: cron calling a management command, or `periodiq`?
7. What does a warrant's QR code open, and can it show the hearing's current date without a login (`process.md` `Q-14`)? If so, this module needs a public, signed read of one hearing's date.
8. When a hearing is held by video (§530 BNSS), which VC provider issues links, and per hearing or per court?
9. Should the midnight sweep's abandoned hearings be reported to the court the next morning?
10. Do other case types need a different trial target, adjournment threshold or set of purposes, and should those then be keyed by case type?
11. `court-roles.md` names no role for court-side moves, bulk reschedule, `LISTED_IN_ERROR` cancellation, board reorder or calendar entries. This spec uses next hearing setter (and hearing controller for reorder); which roles should hold them?

---

## Out of scope

* Orders: drafting, signing, numbering, publishing, and the order text that is a hearing's summary.
* Applications, including Advance / Prepone and Postpone, their objections and expiry rules.
* Case stages, case outcomes and the Long Pending Register workflow.
* Evidence, plea and examination recording screens, depositions and witness numbering.
* Processes and their delivery, beyond pointing at a hearing id.
* The A-Diary.
* Cause-list PDF generation and public cause-list publishing.
* VC session links and provider integration.
* Time slots within a day.
* Multi-case hearings.
* Real-time push to clients.
* Judge allocation, roster and transfer between courts.
