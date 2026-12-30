# 0046 — Take Cognizance (`apps.cognizance`)

## Status

Proposed

Builds on `main` (`84b2e129`). Covers #333: the *Take Cognizance* pending task,
the court list and the case screen. It reuses the order APIs of
[`0039`](0039-court-order.md) for the decision itself and changes none of them.

## References

- PRDs (on the `prds` branch at `05ad5df6`; the copies in `PRDs/` on `main` are older):
  - `cognizance-cheat-sheet.md` v12 (2026-12-24): §2–§6;
  - `navigation.md`: `NAV-04`, `NAV-58`;
  - `court-roles.md` v10.21: `RLE-02a`, `RLE-02b`, `RLE-05`, `RLE-06`, `RLE-08`;
  - `case-lifecycle.md` §3 (stage 5, *Pending Cognizance*);
  - `efiling.md`: `CHQ-`, `LDN-`, `JUR-1`, `JUR-4`, `JUR-9`–`JUR-12`;
  - `scrutiny-registration.md`: `SCR-08`, `SCR-11`, `SCR-13`;
  - `case-numbers.md`: `CNO-04`, `CNO-10`.
- Specs:
  - [`0000`](0000-api-coding-spec.md) §9 (errors), §10.2 (Swagger);
  - [`0011`](0011-case-workflows.md) #7, #10.1, #10.3;
  - [`0021`](0021-case-filing-api.md) (the case endpoints this screen reuses);
  - [`0024`](0024-scrutiny.md) #4.4, #6.1 (registration);
  - [`0025`](0025-data-seeding-command.md) (seeding);
  - [`0029`](0029-court-roles.md) (court actions and selectors);
  - [`0033`](0033-applications.md) #12.3 (delay condonation application);
  - [`0039`](0039-court-order.md) #5.2, #9.2, #9.4, #11.3;
  - [`0040`](0040-access-control.md) (access rules and the Access section);
  - [`0041`](0041-pending-tasks-and-signing-tasks.md) (the task store).
- Frontend: `docs/integration-plans/0039-court-order-integration.md` §6.3.

> **Scope note.** This module owns **when a case is waiting for cognizance and
> what the court sees of it**: opening the task, the list, and the case facts
> with their warnings. It takes no decision. Taking cognizance, issuing notice
> and dismissing are orders, owned by `apps.orders`. The filed values stay in
> `apps.cases`, and tasks are written only through `TaskService`.

## Context

Once a case is registered, the court decides whether there is ground to proceed:

```text
registered ─> Take Cognizance task OPEN ─> case on the list
                     │
                     ├─ Take cognizance ─ order takes effect ─> task COMPLETED
                     ├─ Dismiss case ──── order takes effect ─> task COMPLETED
                     └─ Issue notice ──── order takes effect ─> task stays OPEN
```

An order **takes effect** when it is signed **and** its order data is complete
(status `TRIGGERED`, `CMP-04`). Creating a draft or sending it for signing
changes nothing on the list.

**What exists on `main`:**

| Piece | Today |
| --- | --- |
| Registration | `scrutiny.ports.register_case` is the one place both register paths end (at Scrutiny and at Registration). It opens no task. |
| Order for each action | `POST /orders/` with a `COGNIZANCE` preset adds the items. Built. |
| Cognizance taken twice | Refused by `CognizanceHandler` (`409 E14008`). Built. |
| Closing the task | The order's `STAGE` step calls `orders.ports.complete_case_task(case_id, "take_cognizance")` for *Cognizance* and *Dismiss case*, not for *Issue of notice*. The port only writes a log line. |
| Task store | `apps.workflows`: citizen Sign and Pay tasks only. No court-side task. |
| Filed values | Stored: cheque, return memo, notice, jurisdiction and delay reason. |
| List and case screen | No API. The frontend screen runs on sample data. |

## Goals

- Open one *Take Cognizance* task when a case is registered, in the registration transaction.
- Close it when an order taking cognizance or dismissing the case takes effect.
- Serve the list for a courtroom, split by delay, with counts, search, filter and sorting.
- Serve one case's facts, warnings, documents and available actions.
- Reuse existing endpoints for everything else, and change no existing request or response.

## Non-goals

- The orders themselves: drafting, signing, items, next hearing ([`0039`](0039-court-order.md)).
- Order text templates (proposed separately in #531).
- The case stage after cognizance, the number given at cognizance (`CNO-04`, `CNO-10`), issuing the summons, and creating the delay condonation application. See [Dependencies](#8-dependencies-on-other-modules).
- The PSS Act fields (`P1`–`P11`): that case type is not in `CaseType` yet (#467).
- A separate Delay Condonation tab: the PRD says it repeats *With Delay* and may be removed (§3 note).

---

## Proposed changes

### 1. App layout

```text
src/apps/cognizance/
  apps.py             name = "apps.cognizance"; ready() loads receivers
  enums.py            Tab, Action, WarningCode
  errors.py           E16001
  permissions.py      who lists, reads and is offered actions (A-8)
  selectors.py        cognizance_list, cognizance_rows, cognizance_detail
  facts.py            the case facts and warnings (#5); pure functions
  serializers.py      views.py      urls.py
  receivers.py        case_registered -> open_task
  services/tasks.py   open_task(case, registration_type)
  tests/
```

No `models.py` and no migrations.

Dependency direction:

- `apps.cognizance` imports `cases`, `workflows`, `organizations`, `orders` (selectors and court-action constants) and `scrutiny` (its signal).
- `apps.scrutiny` sends `case_registered` and does not know who listens (#3.1).
- `apps.orders.ports` completes the task through `TaskService`. `orders` never imports `cognizance` or `scrutiny`.
- `cases`, `workflows`, `orders` and `scrutiny` never import `cognizance`. An isolation test checks it, as for scrutiny and orders.

`apps.cognizance.urls` is included in the `FF_ALPHA_RELEASE` block of
`config/urls.py`, next to `apps.orders.urls`: the screen is of no use without
the order APIs. The app is always installed, so tasks open whatever the flag
says and the list is complete when it is turned on.

### 2. Data model

**No new table, column or migration.** The list is the open `CaseTask` rows of
one kind. Everything shown is already stored on the case.

#### 2.1 `TaskDefinition` row (seed)

Added to `data/seed/core/workflows/task_definitions.toml`:

```toml
[[rows]]
task_key = "take_cognizance"
name = "Take Cognizance"
action_label = "Open"
side = "COURT"
category = ""
visibility = "USERS_ONLY"
link = "/employee/cognizance/{case_id}"
config_schema = { type = "object", required = ["case_id", "delay_days"], properties = { case_id = { type = "string" }, delay_days = { type = "integer", minimum = 0 }, registration_type = { type = "string" } } }
```

- `name`, `side` and `visibility` follow the master table (0041 #12.2). That table gives no action label, and the column is required, so it is `Open`.
- `category` is empty because only citizen tasks have one (0041 #2.1).

#### 2.2 How `CaseTask` is filled

| Field | Value |
| --- | --- |
| `case` | the registered case |
| `reference_type`, `reference_id` | empty: the task is about the case itself (0011 #2.10) |
| `due_date` | the day it opens, IST (+0 days, 0041 #12.2) |
| `status` | `OPEN`, then `COMPLETED` |
| `side`, `court_id` | empty. The list reads the courtroom from `case.court`, so there is one source for it |
| `context` | `case_id`; `delay_days` (0 when in time, #5.2); `registration_type`, the code it was registered as (`SCR-13`) |
| task users | none (#3.3) |
| `completed_by`, `completed_at` | the order's signer, and when the order's `STAGE` step ran |
| `result_payload` | `{"order_id": "…", "items": ["COGNIZANCE"]}` |

**Why `delay_days` is on the task.** The tabs, their counts and the delay sort
have to run in the database, and the one-calendar-month rule is Python
(`case_types.limitation_deadline`). A filing cannot be edited once registered
(`cases.access.ensure_editable`), so the value cannot go stale through the API.
The case screen always computes it afresh.

**One live task per case.** The store's unique constraint covers only tasks
with a reference. Here `TaskService.open` is idempotent and its one caller,
registration, holds the case's row lock, so two cannot open.

### 3. Task lifecycle

#### 3.1 Open

`scrutiny.ports.register_case` sends a new signal after saving the case, and
`apps.cognizance` opens the task on it:

```python
# scrutiny/signals.py
case_registered = Signal()  # case, registration_type, actor

# scrutiny/ports.py, at the end of register_case
case_registered.send(
    sender=None, case=case, registration_type=registration_type, actor=actor
)

# cognizance/receivers.py
@receiver(case_registered, dispatch_uid="cognizance_open_task")
def open_cognizance_task(sender, case, registration_type, **kwargs):
    open_task(case, registration_type)
```

- **One hook covers both paths:** Register at Scrutiny and Register at Registration.
- **Same transaction** (0041 #4). The signal is sent with `send`, not `send_robust` or `on_commit`: if registration rolls back there is no task, and an unexpected error in the receiver rolls registration back.
- **Missing setup or dates do not block registration.** With the definition not seeded, `TaskService.open` logs `TASK_DEFINITION_MISSING` and returns `None`. A case with missing or malformed dates gets `delay_days = 0`.

Today's responses, statuses and errors of the register endpoints do not change.

#### 3.2 Complete

`orders.ports.complete_case_task` stops being a stand-in:

```python
def complete_case_task(case_id, task_key, *, actor=None, payload=None) -> None
```

It finds the case, calls
`TaskService.complete_for(case=case, task_key=task_key, reference=None, actor=actor, payload=payload)`
and keeps its `CASE_TASK_COMPLETED` log line. An unknown case or no live task
is a no-op. `_stage_step` passes `order.signed_by` and the payload of #2.2.

- **When it runs is unchanged:** the `STAGE` step, after the order takes effect. The step is already idempotent (`_once`) and retried on failure.
- **A failed summons does not hold the task.** `Issue of summons` fails with `HANDLER_MODULE_NOT_AVAILABLE` until `apps.processes` exists, and an item failure does not block later steps (0039 #9.2).
- **A failed hearing step does.** The case stays on the list until the step is retried.
- **Any order counts**, not only one opened from this screen. *Cognizance* added to an order in a hearing completes the task too. This is how a late case gets cognizance after a notice.

#### 3.3 Users and archiving

**The task has no stored users.** Who acts is decided when the list is read,
from the court actions the caller holds in the case's courtroom.

- Role changes apply at once. Nothing has to be refreshed when staff change (`RLE-05`).
- Only a task's user may archive it (0041 #6), so nobody can put a case away and lose it from the list.
- `GET /tasks/` and `GET /tasks/counts/` do not return it. The sidebar count comes from this module (#4.1).

### 4. APIs

Two new endpoints, both `GET`, under `/api/v1/`, tag `cognizance`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/cognizance/cases/` | the list of one courtroom, with counts |
| GET | `/cognizance/cases/{case_id}/` | one case: facts, warnings, documents, actions |

#### 4.1 List

`GET /api/v1/cognizance/cases/?court=…&tab=WITHOUT_DELAY&search=&notice=&ordering=&page=`

| Parameter | Values | Notes |
| --- | --- | --- |
| `court` | courtroom id, **required** | the courtroom the person is working in (`RLE-02b`), as in `GET /orders/pending/` |
| `tab` | `WITHOUT_DELAY` (default), `WITH_DELAY` | #4.3 |
| `search` | text | case number, filing number, party or advocate name: `cases.selectors.search_case_ids` |
| `notice` | `DELIVERED`, `UNDELIVERED` | the screen's *Demand notice* filter (not in the PRD). With several notices, a case matches when any of them does |
| `ordering` | `registered_at` (default, longest waiting first), `-registered_at`, `-delay_days` | ties broken by case number |

Rows: live (`OPEN`) `take_cognizance` tasks whose case is in `court`.

```json
{
  "count": 8,
  "counts": { "WITHOUT_DELAY": 16, "WITH_DELAY": 8 },
  "due_count": 24,
  "results": [
    {
      "case_id": "a91e…",
      "title": "Anilkumar v. Kundara Clay Works",
      "case_number": "CC/18/2026",
      "case_type": { "code": "CHEQUE_BOUNCE", "label": "Cheque bounce" },
      "advocates": [ { "id": "…", "name": "Adv. Anitha George", "side": "COMPLAINANT" } ],
      "delay_days": 5,
      "registered_at": "2026-12-24T11:02:00+05:30",
      "due_date": "2026-12-24"
    }
  ],
  "meta": { "...": "standard envelope" }
}
```

- `counts` cover the whole courtroom. They ignore `search` and `notice`, so a tab's number does not move while someone types.
- `due_count` is the sidebar number: tasks due today or overdue, across tabs (`NAV-58`). It comes with every page, so the sidebar reads it from the first one.
- `delay_days` is `null` on a case filed in time.
- **Fixed query count**, whatever the page size. Titles come from `task_case_summaries` and advocates from `get_case_advocates`, both batched.
- Pagination follows `scrutiny.views.TabCountPagination`.

#### 4.2 Case

`GET /api/v1/cognizance/cases/{case_id}/`

```json
{
  "case": { "case_id": "…", "title": "Anilkumar v. Kundara Clay Works", "case_number": "CC/18/2026",
            "filing_number": null, "cnr_number": null, "court_id": "…",
            "case_type": { "code": "CHEQUE_BOUNCE", "label": "Cheque bounce" },
            "registered_at": "2026-12-24T11:02:00+05:30" },
  "task": { "task_id": "…", "status": "OPEN", "due_date": "2026-12-24" },
  "tab": "WITH_DELAY",
  "complaint": { "filed_on": "2026-12-24", "delay_days": 5,
                 "condonation_reason": "The complainant was in judicial custody …" },
  "cheques": [
    { "ordinal": 1, "cheque_date": "2026-09-27", "presentation_date": "2026-10-21",
      "return_date": "2026-10-23",
      "return_reason": { "code": "FUNDS_INSUFFICIENT", "label": "Funds insufficient" } }
  ],
  "notices": [
    { "ordinal": 1, "dispatch_date": "2026-11-01", "is_delivered": true,
      "delivery_date": "2026-11-04", "return_date": null, "non_delivery_reason": null }
  ],
  "bank_branch": { "of": "COMPLAINANT", "bank": "Federal Bank", "branch": "Kadappakada" },
  "documents": [
    { "case_document_id": "…", "kind": "CHEQUE", "ordinal": 1 },
    { "case_document_id": "…", "kind": "RETURN_MEMO", "ordinal": 1 },
    { "case_document_id": "…", "kind": "LEGAL_DEMAND_NOTICE", "ordinal": 1 }
  ],
  "warnings": [
    { "code": "OUTSIDE_LIMITATION", "field": "complaint.filed_on",
      "message": "The complaint is outside the limitation period" }
  ],
  "allowed_actions": ["ISSUE_NOTICE", "DISMISS_CASE"],
  "meta": { "...": "standard envelope" }
}
```

- `404 E00105` when the caller is not a court reader of the case, or the case never had this task.
- Once the task is completed the case still opens, with `task.status = COMPLETED` and `allowed_actions = []`, so an old link explains itself.
- A value the filing does not have is `null`. `filing_number` and `cnr_number` are `null` until something assigns them; nothing in cases or scrutiny does today.

#### 4.3 Tabs and actions

| Tab | Rows | `allowed_actions`, positive action first |
| --- | --- | --- |
| `WITHOUT_DELAY` | `delay_days = 0` | `TAKE_COGNIZANCE`, `DISMISS_CASE` |
| `WITH_DELAY` | `delay_days > 0` | `ISSUE_NOTICE`, `DISMISS_CASE` |

- The values are exactly the `preset.action` values of `POST /orders/`.
- They are offered only while the task is open and to a caller holding `orders.edit_text` in the courtroom, which is what creating an order needs. An order signer who does not draft sees the case with no actions.
- **The positive action is configurable per tab** (PRD §6): core configuration set `cognizance`, keys `positive_action.without_delay` and `positive_action.with_delay`. With no row the defaults above apply. A value other than `TAKE_COGNIZANCE` or `ISSUE_NOTICE` is logged and the default used.
- **Offered, not enforced.** `POST /orders/` accepts any of the three on any case, as today: the court may always pass a different order.

**States with several registration types (Gujarat).** The PRD gives one tab per
type and all three actions on each. `scrutiny.ports.registration_types` returns
a single type until per-state configuration exists, so only the delay tabs are
built now. `registration_type` is already kept on the task, so type tabs later
need no data change: new `tab` values and `counts` keys, same shape.

#### 4.4 Existing APIs the screen uses

| Need | Endpoint | Changed? |
| --- | --- | :-: |
| Show a document | `GET /cases/{case_id}/case-documents/{case_document_id}/stream/` | No |
| *View case* | `GET /cases/{case_id}/` and its sub-resources | No |
| Find an order already started | `GET /cases/{case_id}/orders/` | No |
| Take cognizance, issue notice, dismiss | `POST /orders/` | No |
| Write, send, sign, complete | `/orders/{id}/…` (0039) | No |
| Personal order templates | `GET /templates/?screen=ORDER_TEXT` | No |

```json
POST /api/v1/orders/
{ "case_id": "a91e…", "preset": { "kind": "COGNIZANCE", "action": "ISSUE_NOTICE" } }
```

**Every such call creates a new draft** (`DFT-03`). The client calls it on the
button click, never on page load, and first checks `GET /cases/{case_id}/orders/`
to offer *Continue* on a live draft.

#### 4.5 Errors

Domain `16` is allocated to `cognizance` in `apps.api.errors.DOMAINS` and in
0000 §9.2. (`12` is claimed by spec 0028 and `15` by #531.)

| Code | Name | Status | When |
| --- | --- | :-: | --- |
| `E16001` | `ROLE_REQUIRED` | 403 | the list of a courtroom where the caller holds neither `orders.edit_text` nor `orders.sign` |

Existing codes: `E01016` (not a court employee, list), `E00105` (not found),
and field validation (`E00001`, `E00002`) for a bad or missing parameter.

### 5. Facts and warnings

#### 5.1 Fields

| PRD field | Read from |
| --- | --- |
| 1 Date of complaint filing | `jurisdiction_limitation.complaint_filing_date` (`JUR-10`) |
| 2 Date on cheque | `CHEQUE.cheque_date` |
| 3, 4, 5 Presentation, return memo date, reason | `RETURN_MEMO.presentation_date`, `return_date`, `return_reason`; matched to its cheque by `ordinal` |
| 6 Dispatch of demand notice | `LEGAL_DEMAND_NOTICE.dispatch_date` |
| 7 Delivery | `delivery_date`, when `is_delivered` |
| 8, 9 Return and reason | `return_date`, `non_delivery_reason`, when not `is_delivered` |
| 10 Bank branch | `payee_bank_name`, `payee_bank_branch` when `cheque_deposited_by_payee` (`JUR-1`); otherwise `bank_name`, `bank_branch` of cheque 1 |
| 11 Duration of delay | computed (#5.2) |
| 12 Reason for condonation | `jurisdiction_limitation.condonation_reason`, only when late |

Only active evidence counts. `documents` are the scans linked to those items
(`CaseEvidence.case_document`), and no others.

#### 5.2 Delay

New `cases.selectors.filing_delay_days(case_id) -> int`: the days from the last
day to file (`limitation_deadline`, one **calendar month** after
`cause_of_action_date`) to `complaint_filing_date`, or `0`.

- It is the one source for the task's `delay_days`, the tab and the case screen.
- It reads the same two stored dates as `delay_applicable`, which the order preset uses, so they agree on which day is late. `delay_applicable` also requires a condonation reason and stays as it is.
- What the number counts from is Q-2.

#### 5.3 Warnings

Shown to the court; they block nothing. Wording is the PRD's.

| Code | When | Message |
| --- | --- | --- |
| `OUTSIDE_LIMITATION` | `delay_days > 0` | The complaint is outside the limitation period |
| `RETURN_REASON_OTHER` (per cheque) | reason is neither `FUNDS_INSUFFICIENT` nor `EXCEEDS_ARRANGEMENT` | The cheque was returned for a reason other than insufficient funds or exceeding the arrangement. |
| `NOTICE_LATE` (per notice) | at least one cheque was returned on or before the dispatch date, and the dispatch is more than 30 days after the return of **every** such cheque | Demand notice not issued within 30 days of the return of the cheque as unpaid. |

`field` names the value it belongs to, for example `cheques[0].return_reason`
or `notices[0].dispatch_date`.

### 6. Tracking

- **Audit:** `CaseTask` keeps history (`BaseAuditableModel`): opened by registration, completed by whom, when, and through which order. Who decided what is the order's own record.
- **Logs** ([`0027`](0027-structured-logging.md)): `COGNIZANCE_TASK_OPENED` (case, delay days); `CASE_TASK_COMPLETED` (existing). Ids only, no names.
- **Notifications:** none. The PRD's list is a live master table with no text in the document (Q-6).

### 7. Deployment

Run `manage.py seed` with the release, before anyone registers a case. A case
registered while the `take_cognizance` definition is missing gets no task.

Cases registered before this ships get no task and do not appear on the list.
There is no backfill: the PRD assumes a fresh deployment (cheat sheet v2).

### 8. Dependencies on other modules

Not built here. The list and the task work without them.

| Gap | Effect today | Owner |
| --- | --- | --- |
| Case stage | After cognizance the case leaves the list, but its stage does not change: `COGNIZANCE_TAKEN` is sent and nothing listens | [`0011`](0011-case-workflows.md) |
| Number at cognizance (`CNO-10`: ST number; `CNO-04`) | The case keeps its registration number | `apps.cases`, `case-numbers.md` |
| Issue of summons and notice | The item step fails and stays retryable; nothing is sent | [`0028`](0028-warrant-and-summons.md), #371 |
| Delay condonation application | Taking cognizance adds *Application action* only when the client sends `delay_application_id`; nothing creates that application | [`0033`](0033-applications.md) #12.3, question 2 |

### 9. Rollout

| Step | Content |
| --- | --- |
| 1 | Seed row, `filing_delay_days`, `open_task`, the `case_registered` signal and its receiver, `complete_case_task` |
| 2 | List, case screen, permissions, errors, access tests |
| 3 | Frontend: connect the screens; count from `due_count` |

Steps 1 and 2 may be one PR. Step 1 alone changes no API.

### 10. Testing

Assert codes and fields, not messages.

- **Open:** each register path opens one task; a rolled-back registration leaves none; an unseeded definition does not fail registration; `delay_days` for in time, on the last day, one day late, and 31 January.
- **Complete:** *Cognizance* and *Dismiss case* complete it with signer and payload; *Issue of notice* leaves it open; a draft, a sent order, and a signed order with incomplete data leave it open; an order passed in a hearing completes it; a failed summons item does not stop it; a retried `STAGE` step is a no-op.
- **List:** tabs, counts unaffected by search, `due_count`, each filter and ordering, another courtroom's cases absent, fixed query count.
- **Case:** one and several cheques and notices; delivered and undelivered; both bank branches; each warning on and off, with the 30th and 31st day; a completed task gives no actions; positive action from configuration, and an invalid value.
- **Access:** the matrix test of the table below (0040 #10).
- **Isolation:** the directions of #1.
- **Dates** come from one pinned anchor, never the wall clock.

**Existing tests affected:** `orders/tests/test_foundation.py::test_the_task_and_outcome_stand_ins_only_log`
calls `complete_case_task` as a stand-in without a database, so that call moves
to a test of its own. The other orders tests replace the port and keep passing.

---

## Access

In the format of [`0040`](0040-access-control.md) #5.

### Court actions

**None.** The module checks two actions of `apps.orders`: `orders.edit_text`
(Order drafter) and `orders.sign` (Order signer), both held at a courtroom.

### Access table

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Cognizance list | `GET cognizance/cases/` | ✗ | ✗ | ✗ | ✗ | ✗ | `orders.edit_text` or `orders.sign` (orders) at `court` | `403 E01016` (not an employee); `403 E16001` | `NAV-58`, `RLE-02b` |
| Read a case waiting for cognizance | `GET cognizance/cases/{case_id}/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R` | `404 E00105` | `RLE-06` |

### Visibility notes

- **Lists:** open tasks of the courtroom in `court`, and no other. An unknown courtroom is refused like one the caller has no action in.
- **`R`** is `cases.access.is_court_reader`: the staff on the case's courtroom list. An establishment officer who registered the case is not one unless they are on that list (0040 Q-5).
- **Opening is wider than listing.** A data filler has no list but may open the case, as `RLE-06` allows.
- **Parties** see their case and its signed orders through the existing endpoints, never this view.
- **Hidden:** identity proofs are never in `documents`.

---

## Design decisions

| # | Decision | Instead of | Why |
| --- | --- | --- | --- |
| D1 | The list is the open task | Filter by case status or stage | PRD §3: a case can move on before cognizance is taken |
| D2 | A small app with no models | Inside `cases`, `scrutiny` or `orders` | `cases` and `workflows` must not import `orders`; scrutiny ends at registration. The direction stays one-way |
| D3 | No stored task users; roles read live | Users resolved at open, refreshed on each role change | Staff changes apply at once, and no one can archive a case off the list |
| D4 | `delay_days` in the task's `context` | A new column; computing in Python per request | Tabs and counts run in the database, with no migration |
| D5 | One composed case endpoint | The client joining `details/`, `evidence/` and `case-documents/` | The PRD's checks and the delay belong on the server; clients would each repeat them |
| D6 | No endpoint for the decisions | `POST /cognizance/cases/{id}/take/` | Every court act is an order; the order API already has the preset |
| D7 | Drafter or signer sees the list | The master table's *Magistrate* | `NAV-58` is the owner's rule, and `RLE-08` bars titles as permissions |
| D8 | Opened by a receiver of `case_registered` | A direct call from `scrutiny.ports` | Scrutiny ends at registration and need not know what follows; same transaction either way; the pattern of `payment_completed` and `mobile_verified` |

## Open questions

| # | Question | Proposed until answered |
| --- | --- | --- |
| Q-1 | A case withdrawn, settled, transferred or abated by order before cognizance: does it leave the list? The PRD closes the task only on cognizance or dismissal, so it would stay for ever. | It stays, as the PRD says. Recommended answer: expire the task with `NO_LONGER_RELEVANT` for any case-closing item |
| Q-2 | *Duration of delay*: days after the last day to file, or days since the cause of action? `JUR-11` says "counted from the date of cause of action"; the frontend shows days beyond the limit. | Days after the last day to file |
| Q-3 | The master table names *Magistrate* as the task's user, `NAV-58` names Order drafter and Order signer. Should the table be corrected? | `NAV-58` |
| Q-4 | The frontend warns when the bank branch is outside the court's district. The PRD has no such check. Keep it? | Not returned by the API |
| Q-5 | Is #545 the same work as #333, or the gaps in #8? | #333 only |
| Q-6 | Does the master Notifications table have a row for cognizance? | No notification |

## Out of scope

- Everything in [#8](#8-dependencies-on-other-modules), and registration-type tabs.
- *Review applications*, *Schedule hearing* and the other sidebar queues.
- Moving a registered case to another courtroom.
- Blocking two people from drafting two cognizance orders at once (0039, known limit).

## Affected files

- New: `src/apps/cognizance/`
- `data/seed/core/workflows/task_definitions.toml`
- `src/config/settings/base.py` (`INSTALLED_APPS`), `src/config/urls.py`
- `src/apps/api/errors.py` (`DOMAINS`), `spec/0000-api-coding-spec.md` §9.2
- `src/apps/scrutiny/signals.py` (new, `case_registered`), `src/apps/scrutiny/ports.py` (`register_case`)
- `src/apps/orders/ports.py` (`complete_case_task`), `services/triggering.py` (`_stage_step`), `tests/test_foundation.py`
- `src/apps/cases/selectors.py` (`filing_delay_days`)
- `src/apps/workflows/selectors.py` (`live_court_tasks(task_key, court_id)`)

## Related specs

0000, 0011, 0021, 0024, 0025, 0027, 0028, 0029, 0033, 0039, 0040, 0041.
