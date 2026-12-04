# 0041 — Pending Tasks (task slice of 0011) and Signing Tasks

## Status

Proposed

Builds on `main` (`53e7231`). Ships the task part of
[`0011`](0011-case-workflows.md) ahead of its workflow engine, and uses it
first for the e-filing **Sign** tasks. Scrutiny ([`0024`](0024-scrutiny.md))
and applications ([`0033`](0033-applications.md) #16.1) adopt the same store
next.

## References

- PRDs:
  - `pending-tasks-handover.md` v1 (2026-09-14): §1, §2 (attributes 1–12), §3 (statuses), §4 (batch note).
  - `efiling-handover.md` v49 (2026-10-24):
    - `SIG-03`, `SIG-05`, `SIG-06`, `SIG-07`, `SIG-11`;
    - `LIFE-13`, `LIFE-14`;
    - `ROLE-08`;
    - `DOC-02`;
    - §18 (accounts created at signing);
    - §20.1 ("the action that changes a case also creates and closes these tasks, in the same transaction; tasks never move the case. A sign task can close without the case changing stage, when that person's signature is no longer needed").
  - `signing-methods.md` v2: methods, `SGM-04` (batch).
  - `account-creation-handover.md` v19.2: `REG-62`, `REG-63`.
- Master tables (Coda, not mirrored in the repo): *Pending tasks (Citizen-Side) — E-Filing* for task names and labels; *Notifications* for SMS wording. Names marked *(proposed)* below are checked against them before seeding.
- Specs:
  - [`0000`](0000-api-coding-spec.md) §9.2;
  - [`0011`](0011-case-workflows.md) #2.5, #2.10, #7, #9.3, #9.5, #10.1;
  - [`0020`](0020-person-case-filing-schema.md);
  - [`0021`](0021-case-filing-api.md) §8;
  - [`0025`](0025-data-seeding-command.md);
  - [`0033`](0033-applications.md) #16.1 (precedent: one *Sign application* task per signer);
  - [`0040`](0040-access-control.md) (who may see a case).
- Issue: #404 (adding a participant later, advocate signing). Its `GET /users/me/signature-requests` proposal is replaced by `GET /tasks/?category=SIGN` (#6).

> **Scope note.** This spec owns **the pending-task store and the e-filing
> Sign task**:
> - the task models, `TaskService`, the task APIs and their errors;
> - when Sign tasks open, complete and expire;
> - who their users are and how that follows account linking;
> - the signing SMS.
>
> It does **not** specify who must sign or how an advocate signs. That is the
> signing work in 0021 §8 (advocate slots, `AdvocateSignature`, the advocate
> sign endpoint), which this spec consumes through one function,
> `required_signatories(case)` (#3). It does not build 0011's engine (states,
> transitions, `Case.status` projection).

## Context

- **Nobody but the filer can find a case that needs their signature.**
  - `GET /cases/` lists only `created_by = me`.
  - A co-complainant, a PoA holder or an advocate learns about a filing waiting for their signature only if the filer tells them.
  - The PRD gives every signatory a *Sign* pending task (`pending-tasks-handover.md`; efiling §20.1).
- **No task store exists.** There is no `apps.workflows` and no `CaseTask`. Scrutiny's ports and spec 0033 both wait on `TaskService`. Error domain `08` is reserved for `workflows` (`apps/api/errors.py`).
- **0011 §10.1 plans one shared task.** It is a single `sign_case` task whose `users` shrink as people sign. The PRD instead closes a sign task "when that person's signature is no longer needed" (§20.1), keeps each task its own record in a batch (handover §4), and 0033 already opens one task per signer.
- **Signer matching exists.**
  - `signing.signer_q(user)` matches a participant by `person.user`, else by the account whose mobile equals the participant's primary mobile on the case.
  - `Person.user` is set only for the filer's own person. OTP sign-up and sign-in never link.
- **The signing SMS is seeded but never sent.** `CASE_FILING_SIGNATURE_PENDING_SMS` is in `data/seed/core/messaging/case_filing_templates.toml`.

## Goals

- A minimal, reusable task store: 0011's `TaskDefinition` and `CaseTask`, `TaskService`, `GET /tasks/`, counts, archive and restore.
- One **Sign** task per required signatory slot. It opens when the case enters `PENDING_SIGN`, completes when that slot is signed, and expires when the round is voided. All of this happens in the transaction of the action that caused it.
- The task reaches its signatory even if they had no account when the case was submitted, and shows the moment they sign up or sign in.
- No task ever moves a case (§20.1). Modules complete their own tasks.

## Non-goals

- The 0011 engine: workflow definitions, states, visits, templates, transitions, automatic tasks, claiming.
- Who must sign, advocate signing, `AdvocateSignature` (0021 §8, signing work).
- Upload of a physically signed copy (`SIG-01`/`02`, `SIG-05`, `SIG-10`), oath recording (`OTH-*`), batch signing (`SGM-04`), multi-document placement (`SIG-09`).
- `SAME_SIDE` and `COURTROOM` visibility (stored, not served yet).
- Merging two `Person` rows of one user.

---

## Proposed changes

### 1. App layout

```text
src/apps/workflows/
  apps.py             name = "apps.workflows"
  models.py           TaskDefinition, CaseTask, CaseTaskUser
  enums.py            TaskStatus, TaskSide, TaskCategory, TaskVisibility, ClosedReason, ReferenceType
  services/tasks.py   TaskService
  selectors.py        tasks_for(user, filters), open_counts(user, filters)
  serializers.py      views.py      urls.py
  errors.py           E08010, E08011
  signals.py          task_opened, task_closed
  admin.py            read-only CaseTask; TaskDefinition editable
  tests/
data/seed/core/workflows/task_definitions.toml
```

Dependency direction:
- `apps.cases` imports `apps.workflows.services` to open, complete and expire tasks.
- `apps.workflows` reads cases only through `apps.cases.selectors`, for the summary on a list row.
- `apps.users` imports neither (#7).

### 2. Data model

#### 2.1 `TaskDefinition`

As 0011 #2.5, without `handler_path` and `task_type`. Every task here is
`HUMAN`; both fields are added when automatic tasks land.

| Field | Type | Notes |
| --- | --- | --- |
| `task_key` | `CharField(64, unique=True)` | lowercase snake_case, e.g. `sign_complaint` |
| `name` | `CharField(255)` | template with `{variables}` (attribute 1) |
| `description` | `TextField(blank=True)` | |
| `action_label` | `CharField(64)` | button text (attribute 12) |
| `side` | `CharField(16, choices=TaskSide)` | `COURT`, `CITIZEN`, `SYSTEM` |
| `category` | `CharField(16, choices=TaskCategory, blank=True)` | citizen side only: `PAY`, `SIGN`, `FILE_SUBMIT`, `OTHERS` (attribute 6) |
| `visibility` | `CharField(16, choices=TaskVisibility)` | `USERS_ONLY`, `SAME_SIDE`, `COURTROOM` (attribute 10) |
| `link` | `CharField(255)` | client route template (attribute 7) |
| `config_schema` | `JSONField(default=dict, blank=True)` | JSON Schema of `context` |

Validation (as 0011):
- `category` is required when `side = CITIZEN` and must be empty otherwise.
- Every `{variable}` in `name` and `link` is declared in `config_schema`.

Definitions are seeded from `data/seed/core/workflows/task_definitions.toml`
(spec 0025). There is no data migration (AGENTS.md).

#### 2.2 `CaseTask`

As 0011 #2.10, without the engine and court fields: `visit`, `template`,
`claimed_by`, `claimed_at`, `attempt_count`, `error_message`. They are added
by the engine's migration. Inherits `BaseModel` and `BaseAuditableModel`, so
every status change is in history.

| Field | Type | Notes |
| --- | --- | --- |
| `case` | `FK("cases.Case", CASCADE, related_name="tasks")` | every task belongs to one case (handover §1) |
| `task` | `FK(TaskDefinition, PROTECT)` | |
| `reference_type` | `CharField(32, choices=ReferenceType, blank=True)` | 0011's values, plus `CASE_PARTICIPANT` and `ADVOCATE` |
| `reference_id` | `UUIDField(null=True, blank=True)` | the participant or `AdvocateProfile` id for a Sign task |
| `name` | `CharField(255)` | rendered at open |
| `link` | `CharField(255)` | rendered at open |
| `status` | `CharField(16, choices=TaskStatus)` | `OPEN`, `COMPLETED`, `EXPIRED`, `ARCHIVED` |
| `court_id` | `UUIDField(null=True, db_index=True)` | court-side tasks; empty here |
| `side` | `CharField(16, blank=True)` | `COMPLAINANT` / `ACCUSED`; kept for `SAME_SIDE` |
| `due_date` | `DateField(null=True, blank=True)` | attribute 2 |
| `completed_by` | `FK(User, null=True, SET_NULL)` | |
| `completed_at` | `DateTimeField(null=True)` | |
| `closed_reason` | `CharField(32, blank=True)` | for `EXPIRED`: `SUPERSEDED`, `NO_LONGER_RELEVANT` (0011's `STATE_EXITED` and `WINDOW_CLOSED` stay for the engine) |
| `archived_by` | `FK(User, null=True, SET_NULL)` | |
| `archived_at` | `DateTimeField(null=True)` | |
| `context` | `JSONField(default=dict)` | values for `name` and `link`; validated against `task.config_schema` |
| `result_payload` | `JSONField(default=dict, blank=True)` | what the module recorded on completion |

Constraints:
- `UniqueConstraint(case, task, reference_type, reference_id, condition=Q(status="OPEN") & Q(reference_id__isnull=False))`: one open task of a kind per referenced thing **in a case**. `case` is added to 0011's constraint because an advocate slot is referenced by `advocate_id`, which repeats across cases (D6).
- `reference_type` and `reference_id` are set together or not at all.

Indexes: `(case, status)`, `(task, status)`.

**Overdue is not a status.** It is `status = OPEN and due_date < today`,
computed at read (handover §3).

#### 2.3 `CaseTaskUser`

The users who may act on a task (attribute 5). This replaces 0011's
`ArrayField` (D5).

| Field | Type | Notes |
| --- | --- | --- |
| `task` | `FK(CaseTask, CASCADE, related_name="task_users")` | |
| `user` | `FK(User, CASCADE, related_name="case_tasks")` | |

Constraints: `UniqueConstraint(task, user)`.

Index: `(user, task)`, which serves "my tasks".

#### 2.4 Statuses

```text
OPEN ──complete──▶ COMPLETED
OPEN ──expire────▶ EXPIRED      (closed_reason)
OPEN ◀─restore─── ARCHIVED ──complete/expire──▶ COMPLETED / EXPIRED
```

- A closed task (`COMPLETED`, `EXPIRED`) never reopens (handover §3). New work is a new task.
- Archive is the user putting a task away; it does not do the work (0011 #7.6).

### 3. Input contract: who must sign

The Sign task needs one function from the signing work (0021 §8):

```python
# apps/cases/services/signing.py
@dataclass(frozen=True)
class Slot:
    kind: Literal["PARTICIPANT", "ADVOCATE"]
    key: UUID          # case_participant_id, or AdvocateProfile.pk
    name: str
    label: str         # "Complainant 2", "PoA holder for Complainant 1", "Advocate for Complainant 1, 2"

def required_signatories(case) -> list[Slot]: ...
def slots_of(package) -> list[Slot]: ...   # the slots stored on a ComplaintSigningPackage
```

**The open package's stored slots decide the round.** The complaint PDF, the
e-sign authorizer, the fully-signed check and the Sign tasks all read
`slots_of(package)`, so they cannot disagree.

Until advocate signing ships, `required_signatories` returns participant
slots only (`SIGNING_ROLES`, as today), and the Sign task works unchanged for
them. Advocate slots then appear with no change here.

### 4. `TaskService` (`apps.workflows.services.tasks`)

0011 #7.2's interface, narrowed to what this slice needs:

```text
TaskService.open(*, case, task_key, users, reference=None, due_date=None,
                 context=None, side=None) -> CaseTask
TaskService.complete_for(*, case, task_key, reference, actor=None, payload=None) -> CaseTask | None
TaskService.expire_for(*, case, task_key=None, reference=None, reason) -> list[CaseTask]
TaskService.set_users(task, users) -> CaseTask
TaskService.archive(task, *, actor) -> CaseTask
TaskService.restore(task, *, actor) -> CaseTask
```

Rules:

- **Same transaction.** Every call runs inside the caller's transaction. A rolled-back action leaves its tasks as they were. `task_opened` / `task_closed` are sent with `transaction.on_commit`.
- **`open` is idempotent** per `(case, task_key, reference)` while one is open. It returns the open task, with its users refreshed.
- **`users`** is a list of `User`. An empty list is allowed: the task exists and shows when someone is set (#7). `open` renders `name` and `link` from `context`, which is validated against the definition's `config_schema`.
- **`complete_for` / `expire_for`** act on open **or archived** tasks and return `None` / `[]` when there is none. A module never fails because a task is missing.
- **Only modules complete tasks.** There is no endpoint that completes a task. A user acts in the module, and the module completes the task in the same transaction (0011 #7.2, `STP-02`).

### 5. The Sign task

#### 5.1 Definition

| # | Attribute (handover §2) | Value |
| --- | --- | --- |
| 1 | Task name | `Sign complaint — {case_title}` *(proposed)* |
| 2 | Due date | none (no PRD sets one) |
| 3 | Creation trigger | the case enters `PENDING_SIGN` (#5.2) |
| 4 | Closure trigger | completed when that slot's signature is recorded; expired when the round is voided or the slot disappears (#5.2) |
| 5 | Users | #5.3 |
| 6 | Category | `SIGN` |
| 7 | Link | `/cases/{case_id}/sign` *(to confirm with the frontend)* |
| 8 | Status | Open · Completed · Expired · Archived |
| 9 | Case | the case |
| 10 | Visibility | `USERS_ONLY` |
| 11 | Creation date | when it opened |
| 12 | Action label | `Sign document` *(proposed; handover §2 example)* |

```toml
[seed]
model = "workflows.TaskDefinition"

[[rows]]
task_key = "sign_complaint"
name = "Sign complaint — {case_title}"
action_label = "Sign document"
side = "CITIZEN"
category = "SIGN"
visibility = "USERS_ONLY"
link = "/cases/{case_id}/sign"
config_schema = { type = "object", required = ["case_id", "case_title", "slot_label"], properties = { case_id = { type = "string" }, case_title = { type = "string" }, slot_label = { type = "string" } } }
```

Each task has:
- `reference = ("CASE_PARTICIPANT", case_participant_id)` or `("ADVOCATE", advocate_id)`;
- `side = "COMPLAINANT"`;
- `context = {case_id, case_title, slot_label}`.

The list shows "Complainant 2" or "PoA holder for Complainant 1", as #404 asks.

#### 5.2 Lifecycle

Every row runs in the transaction of the action named.

| Action (`apps.cases`) | Task effect |
| --- | --- |
| `filing.submit_for_signing` (DRAFT → PENDING_SIGN) | open one `sign_complaint` per slot of the new package |
| `filing.return_to_signing` (correction → PENDING_SIGN) | same: a new round, new tasks |
| `filing.record_signature` (participant slot) | `complete_for(reference=("CASE_PARTICIPANT", pid), actor=caller)` |
| `filing.record_advocate_signature` (advocate slot, 0021 §8) | `complete_for(reference=("ADVOCATE", advocate_id), actor=caller)` |
| `filing.return_to_draft`, and an edit that reopens the draft (`_clear_signatures`, `LIFE-13`) | `expire_for(case, task_key="sign_complaint", reason=SUPERSEDED)` |
| Draft deleted (`LIFE-14`, when built) | `expire_for(case, reason=NO_LONGER_RELEVANT)` |
| Upload of a signed copy (when built) | completes every open `sign_complaint` of the round |

Notes:
- **A slot can't disappear mid-round.** Parties and advocates can't change while `PENDING_SIGN` without first sending the case back to draft, which supersedes the package and expires every Sign task. So no per-slot expiry is needed in this round of work.
- **Every new round opens new tasks.** A closed task never reopens (#2.4).
- **Old packages keep their old slots.** A package opened before advocate slots existed has none, so no advocate task opens for that round (#3).
- **The filer sees everyone's progress** through `signatories[].has_signed` on `GET /cases/{id}/complaint-pdf/signing`. Their own task list holds only their own slot's task.

#### 5.3 Users

Resolved by `signing.slot_users(case, slot)` at open, and again whenever an
account is linked (#7):

| Slot | Users |
| --- | --- |
| Participant (complainant, PoA holder, institution representative) | `person.user` if linked; else every **active** account whose mobile equals the participant's primary mobile on this case (`signer_q`'s rule); else none yet |
| Advocate | `advocate.user` |

- **No clerk is ever a user** (`ROLE-08`).
- **Accused and witnesses never get a Sign task.**
- **A task may open with no users.** For example, complainant 2 may have no account yet (efiling §18). It becomes visible when #7 sets them.

### 6. API

All under `/api/v1/`, default permission gates (spec 0040 #2), domain `08`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/tasks/` | tasks the caller is a user of |
| GET | `/tasks/counts/` | open counts per `task_key` and per `category` |
| POST | `/tasks/{id}/archive/` | `OPEN → ARCHIVED` |
| POST | `/tasks/{id}/restore/` | `ARCHIVED → OPEN` |

**`GET /tasks/`**
- **Rows:** `CaseTaskUser.user = caller`. Only `USERS_ONLY` is served in this slice.
- **Filters:** `category`, `task` (repeatable `task_key`), `status` (default `OPEN`), `case`, `overdue` (`true`/`false`).
- **Ordering:** `created_at` (default, newest first), `due_date`. Paginated (spec 0000).
- **Item:**

  ```json
  {
    "task_id": "…", "task_key": "sign_complaint", "name": "Sign complaint — Ramesh Kumar v/s Suresh Patel",
    "action_label": "Sign document", "link": "/cases/…/sign", "category": "SIGN",
    "status": "OPEN", "due_date": null, "overdue": false, "created_at": "…",
    "reference": {"type": "CASE_PARTICIPANT", "id": "…"}, "slot_label": "Complainant 2",
    "case": {"case_id": "…", "case_type": "CHEQUE_BOUNCE", "filing_number": null,
             "case_number": null, "status": "PENDING_SIGN", "title": "Ramesh Kumar v/s Suresh Patel"}
  }
  ```

  The case summary comes from `apps.cases.selectors`, batched: the query count is fixed whatever the page size.

**`GET /tasks/counts/`** returns `{"by_task": {"sign_complaint": 2}, "by_category": {"SIGN": 2}}` for the caller's open tasks. It takes the same filters except `status`.

**Archive / restore**
- Only a user of the task may archive or restore it. Anyone else gets `404 E00105`: they can't see it.
- Archiving a task that is not `OPEN`, or restoring one that is not `ARCHIVED`, is `409 E08011 TASK_NOT_OPEN`.
- A task archived and then completed by its module becomes `COMPLETED` as usual.

**Errors** (in `apps/workflows/errors.py`, numbers from 0011 #9.5):

| Code | Name | Status | When |
| --- | --- | --- | --- |
| `E08010` | `NOT_TASK_USER` | 403 | reserved for claiming (engine); not raised in this slice |
| `E08011` | `TASK_NOT_OPEN` | 409 | archive of a task not `OPEN`; restore of one not `ARCHIVED` |

Swagger: the views declare `error_responses(errors.TASK_NOT_OPEN)`. The
list is a paginated `list_action`.

### 7. Linking accounts to Sign tasks

The task must reach a signatory who registers or signs in after the case was
submitted.

- **Signal, not import.** `apps.users.signals.mobile_verified(user, mobile_number)` is sent with `on_commit` from:
  - OTP sign-up (`UserCreateView.post`);
  - OTP sign-in (`SessionView.post`, OTP credential only).

  `apps.users` never imports `apps.cases`. A test checks this, like the addon isolation test.
- **Receiver `apps.cases.receivers.link_signatory`:**
  1. Find active `COMPLAINANT` / `POA_HOLDER` participants, including an institution's representative, whose person has **no** account and whose primary mobile on that case equals the number. The accused and witnesses are never matched.
  2. Set `person.user = user` and `verification_level = VERIFIED`. **Skip and log** when the user already owns a person (`Person.user` is one-to-one). Merging persons is out of scope (D8). Mobile matching (#5.3) still finds the task for them.
  3. Call `TaskService.set_users` on every open `sign_complaint` of those participants, with users re-resolved by #5.3.
- **No silent binding at open.** When a party is added and an account with that number already exists, the task lists that account as a user (#5.3) but `Person.user` is **not** set (D7). Linking needs the person to verify the number.

Access is not part of this spec. The co-signer must be able to open the
complaint PDF and record their signature: `GET /complaint-pdf` and
`POST …/participants/{id}/sign` accept a `signer_q` match through
`signing.get_signer_case(case_id, user)`. That is specified with the signing
work (0021 §8) and in 0021's access table (spec 0040 #5). The task's `link` only needs those to
succeed.

### 8. Signing SMS

On `task_opened` for `sign_complaint`:
- if the slot has a mobile number, send `CASE_FILING_SIGNATURE_PENDING_SMS` through `apps.messaging`, on commit, with the link to the login/sign route;
- a messaging failure is logged and never fails the transition (spec 0009);
- one SMS per opened task, so a new round sends again;
- the oath variants (`SIG-11`) wait for `oathRequired`.

The template wording is checked against the master *Notifications* table
before the seed changes. If the link base URL needs a setting, follow
AGENTS.md's environment-variable steps (`.env.example`, README).

### 9. Admin

- `TaskDefinition`: editable, with model permissions.
- `CaseTask`: read-only list and detail, filterable by case, task, status and reference, with users inline. Nobody completes or expires a task from the admin; a stuck task is fixed in its module.

### 10. Rollout

Each step is its own PR, green on its own.

| Step | Content | Needs |
| --- | --- | --- |
| 1 | `apps.workflows` slice: models, `TaskService`, selectors, API, errors, admin, seed; `0000` §9.2 marks `08` used | D4–D6 |
| 2 | Sign tasks from `submit_for_signing`, `return_to_signing`, `record_signature`, `return_to_draft` and the reopening edit (participant slots) | 1; `required_signatories` / `slots_of` (participant-only) |
| 3 | `mobile_verified`, `link_signatory`, `set_users` | 2 |
| 4 | Advocate slot tasks: `record_advocate_signature` completes them | 2; advocate signing (0021 §8) |
| 5 | Signing SMS | 2 |

Steps 2 and 3 already give co-complainants and PoA holders their tasks.
Step 4 extends the same task to advocates as soon as their slots exist.

### 11. Testing

Assert codes and fields, not messages (AGENTS.md). Run once against PostgreSQL (`DATABASE_URL`), as CI does.

- **Store:**
  - `open` is idempotent per `(case, task_key, reference)`;
  - a second case can hold an open task with the same `reference_id` (D6);
  - `context` that fails the schema is refused;
  - a closed task never reopens;
  - signals are sent only on commit.
- **Same transaction:** roll back `record_signature` and the task stays `OPEN`; roll back `submit_for_signing` and no task exists.
- **Sign lifecycle:**
  - one task per slot on `submit_for_signing`, and on `return_to_signing`;
  - completed by the slot's signature, with `completed_by` set;
  - all expire with `SUPERSEDED` on return to draft and on a reopening edit;
  - a new round opens new tasks;
  - a no-op edit (0021 §7) leaves them open;
  - a package without advocate slots opens no advocate task.
- **Users:**
  - a linked person's user;
  - mobile match without a link;
  - no users when nobody matches;
  - never a clerk, the accused or a witness.
- **Linking:**
  - OTP sign-up and sign-in link a complainant, a PoA holder and an institution representative, and fill the task's users;
  - a user who already owns a person is skipped and logged, but still sees the task;
  - the accused is not linked;
  - nothing happens before commit.
- **API:**
  - `GET /tasks/` returns only the caller's tasks, filtered by `category=SIGN`, with the case summary in a fixed number of queries;
  - counts;
  - archive and restore, plus `E08011`;
  - another user's task is 404.
- **Isolation:** `apps.users` does not import `apps.cases`; `apps.workflows` reads cases only through `apps.cases.selectors`.
- **SMS:** the stub broker receives one message per opened task that has a mobile, and none for a task with none.

## Design decisions

| # | Decision | Instead of | Why |
| --- | --- | --- | --- |
| D1 | One task per signatory slot | 0011 #10.1: one `sign_case` whose users shrink | PRD §20.1 closes a sign task "when that person's signature is no longer needed". Handover §4 keeps each task its own record in a batch. 0033 #16.1 already opens one per signer. |
| D4 | Build 0011's task models now, in `apps.workflows` | A stand-in table in `apps.cases` | Scrutiny and applications adopt the same store next. The engine adds its fields by migration. |
| D5 | Through table `CaseTaskUser` | `ArrayField(UUIDField)` + GIN (0011 #2.10) | Local tests run on SQLite, which has no `ArrayField`. An index on `(user, task)` serves "my tasks". |
| D6 | `case` in the open-task uniqueness | 0011's `(task, reference_type, reference_id)` | An advocate slot is referenced by `advocate_id`, which repeats across cases. |
| D7 | Link `Person.user` only on OTP sign-up / sign-in; resolve task users by mobile at open | Also bind when a party is added and the number has an account | No silent binding of an account to a person nobody verified. The mobile match already shows the task. |
| D8 | Skip linking when the user already owns a person | Merge persons | `Person.user` is one-to-one. Merging is its own work; the mobile match covers the gap. |
| — | No endpoint completes a task | `POST /tasks/{id}/complete/` | Tasks follow actions and never move a case (§20.1). The module that does the work completes the task. |
| — | `GET /tasks/?category=SIGN` | `GET /users/me/signature-requests` (#404) | One list for every kind of task. |

## Open questions

| # | Question | Blocks |
| --- | --- | --- |
| Q-1 | Task name, action label and link route against the Coda master table and the frontend | seed (#5.1) |
| Q-2 | Which advocates sign (0021 §8 D2): every active advocate of a complainant, or one per complainant (`SIG-03`, `DOC-02`)? Must every auto-added junior (`FIL-05`) sign? Changes only `required_signatories`. | step 4 |
| Q-3 | A complainant who gave a PoA (D9): does only the PoA holder sign (`SIG-03` "or their PoA-holder", `OTH-3`)? Changes which slots exist. | slots |
| Q-4 | Packages open at deploy time: finish without advocate slots (this spec), or supersede them all (voids signatures already made)? | step 4 rollout |
| Q-5 | Should an archived Sign task still send the SMS reminder if reminders are added later? | later |

## Out of scope

- The workflow engine and the rest of 0011 (states, visits, templates, transitions, claiming, automatic tasks, `SAME_SIDE` / `COURTROOM` lists).
- Advocate signing itself, `AdvocateSignature`, signer access to the complaint PDF (0021 §8).
- Upload of a signed copy, oath recording, batch signing.
- Person merge; widening `GET /cases/` beyond the filer (0021's access table, spec 0040 #4 `visible_case_ids`).

## Affected files

- New: `src/apps/workflows/` (#1); `data/seed/core/workflows/task_definitions.toml`
- `src/config/settings/base.py` (`INSTALLED_APPS`), `src/config/urls.py`
- `src/apps/cases/services/filing.py`, `services/signing.py`, `receivers.py`, `apps.py`
- `src/apps/users/signals.py` (new), `views.py`
- `src/apps/messaging/` (SMS on `task_opened`)
- Specs:
  - `0011-case-workflows.md` #2.10 (`CaseTaskUser`, `case` in the constraint, new `reference_type`s), #10.1 (per-signatory `sign_complaint`), plus a note that the task slice ships first;
  - `0021-case-filing-api.md` §8;
  - `0000-api-coding-spec.md` §9.2 (`08` in use).

## Related specs

0009, 0011, 0020, 0021, 0024, 0025, 0033, 0040.
