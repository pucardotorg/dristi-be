# 0041 — Pending Tasks (task slice of 0011) and Signing Tasks

## Status

Implemented (#468), except rollout step 4 (advocate Sign tasks, D11), which is #471.

Builds on `main` (`53e7231`). Ships the task part of
[`0011`](0011-case-workflows.md) ahead of its workflow engine, and uses it
first for the e-filing **Sign** tasks. Scrutiny ([`0024`](0024-scrutiny.md))
and applications ([`0033`](0033-applications.md) #16.1) adopt the same store
next.

## References

- PRDs:
  - `pending-tasks-handover.md` v1 (2026-09-14): §1, §2 (attributes 1–12), §3 (statuses), §4 (batch note).
  - `efiling-handover.md` v49 (2026-10-24):
    - `SIG-03`, `SIG-05`, `SIG-06`, `SIG-07`, `SIG-08`, `SIG-11`;
    - `OTH-3` (the PoA holder acts for the complainant at signing);
    - `LIFE-13`, `LIFE-14`;
    - `ROLE-08`;
    - `DOC-02`;
    - §18 (accounts created at signing);
    - §20.1 ("the action that changes a case also creates and closes these tasks, in the same transaction; tasks never move the case. A sign task can close without the case changing stage, when that person's signature is no longer needed").
  - `signing-methods.md` v2: methods, `SGM-04` (batch).
  - `account-creation-handover.md` v19.2: `REG-62`, `REG-63`.
- Master tables (Coda): *Pending tasks (Citizen-Side)* and *Pending tasks (Court Side)*, copied into #12; *Notifications* for SMS wording (not mirrored). The Coda tables stay the source of truth; the Sign task's name, label and visibility below are taken from them.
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
> Sign and Complete payment tasks**:
> - the task models, `TaskService`, the task APIs and their errors;
> - when Sign and payment tasks open, complete and expire;
> - who their users are and how that follows account linking;
> - the signing SMS.
>
> Who must sign and how an advocate signs belong to the signing work in 0021 §8
> (advocate slots, `AdvocateSignature`, the advocate sign endpoint). This spec
> consumes them through one function, `required_signatories(case)` (#3). Two
> new owner rules, D9 (PoA holder signs instead of the complainant) and D11
> (one advocate signature per litigant), are written in #3 **until they are
> built**. 0021 §8 describes what is implemented, so the PR that implements
> them (rollout step 0) moves them into 0021 §8 and this spec then links there.
> It does not build 0011's engine (states, transitions, `Case.status`
> projection).

## Context

- **Nobody but the filer can find a case that needs their signature.**
  - `GET /cases/` lists only `created_by = me`.
  - A co-complainant, a PoA holder or an advocate learns about a filing waiting for their signature only if the filer tells them.
  - The PRD gives every signatory a *Sign* pending task (`pending-tasks-handover.md`; efiling §20.1).
- **No task store exists.** There is no `apps.workflows` and no `CaseTask`. Scrutiny's ports and spec 0033 both wait on `TaskService`. Error domain `08` is reserved for `workflows` (`apps/api/errors.py`).
- **0011 §10.1 plans one shared task.** It is a single `sign_case` task whose `users` shrink as people sign. The PRD instead closes a sign task "when that person's signature is no longer needed" (§20.1), keeps each task its own record in a batch (handover §4), and 0033 already opens one task per signer.
- **Signer matching exists.**
  - `signing.signer_q(user)` (now `access.signer_q`, 0021 §13.4 CS-10) matches a participant by `person.user`, else by the account whose mobile equals the participant's primary mobile on the case.
  - `Person.user` is set only for the filer's own person. OTP sign-up and sign-in never link.
- **The signing SMS is seeded but never sent.** `CASE_FILING_SIGNATURE_PENDING_SMS` is in `data/seed/core/messaging/case_filing_templates.toml`.

## Goals

- A minimal, reusable task store: 0011's `TaskDefinition` and `CaseTask`, `TaskService`, `GET /tasks/`, counts, archive and restore.
- One **Sign** task per required signatory slot. It opens when the case enters `PENDING_SIGN`, completes when that slot is signed, and expires when the round is voided. All of this happens in the transaction of the action that caused it.
- One **Complete payment** task per filing bill raised. It opens with the bill, completes when the bill is paid, and expires when the bill is cancelled (#5.4).
- The task reaches its signatory even if they had no account when the case was submitted, and shows the moment they sign up or sign in.
- No task ever moves a case (§20.1). Modules complete their own tasks.

## Non-goals

- The 0011 engine: workflow definitions, states, visits, templates, transitions, automatic tasks, claiming.
- Who must sign, advocate signing, `AdvocateSignature` (0021 §8, signing work).
- Upload of a physically signed copy (`SIG-01`/`02`, `SIG-05`, `SIG-10`), oath recording (`OTH-*`), batch signing (`SGM-04`), multi-document placement (`SIG-09`).
- `COURTROOM` visibility (stored, not served yet). `SAME_SIDE` is served, because the Sign task uses it (#6).
- The other tasks in #12 (everything but *Sign case file* and *Complete payment for {case name}*). Each is built by its own module on this store.
- The payment-pending SMS (efiling v47). The master *Notifications* table holds it; it is sent when the filer leaves before paying, not when the task opens.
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
| `reference_type` | `CharField(32, choices=ReferenceType, blank=True)` | 0011's values, plus `CASE_PARTICIPANT`, `ADVOCATE` and `FILING_DEMAND` |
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
- `UniqueConstraint(case, task, reference_type, reference_id, condition=Q(status__in=("OPEN", "ARCHIVED")) & Q(reference_id__isnull=False))`: one **actionable** task of a kind per referenced thing **in a case**. Archived counts, because an archived task is still live (#2.4): a second open alongside it would leave one of the two never closing. `case` is added to 0011's constraint because an advocate slot is referenced by `advocate_id`, which repeats across cases (D6).
- `reference_type` and `reference_id` are set together or not at all.

Indexes: `(case, status)`, `(task, status)`.

**Overdue is not a status.** It is `status = OPEN and due_date < today`,
computed at read (handover §3). "Today" and "+0 days" are the court's date in
IST (`TaskService.court_today`), not the server's UTC date: a task opened just
after midnight IST is due that day.

**`name` fits its column.** The rendered name embeds party names of up to 256
characters each, so it is cut to `max_length` with an ellipsis rather than
failing the action that opens it; `context` keeps the full values.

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
    covers: tuple[UUID, ...] = ()   # advocate slots: the litigants (participant ids) the advocate represents

def required_signatories(case) -> list[Slot]: ...
def slots_of(package) -> list[Slot]: ...   # the slots stored on a ComplaintSigningPackage
```

**The open package's stored slots decide the round.** The complaint PDF, the
e-sign authorizer, the fully-signed check and the Sign tasks all read
`slots_of(package)`, so they cannot disagree.

Until advocate signing ships, `required_signatories` returns participant
slots only (`SIGNING_ROLES`), and the Sign task works unchanged for
them. Advocate slots then appear with no change here.

**A complainant who gave a PoA does not sign; their PoA holder does (D9).**
- A complainant who is the `represented_participant` of an active `PoaMandate` on the case has no slot.
- The PoA holder signs in their place (`SIG-03` "or their PoA-holder", `OTH-3`).
- **The PoA changes only who signs.** The complainant keeps everything else on the filing side: they see the case and its tasks, edit the filing, and pay (the *Complete payment* task's users are the whole complainant side, #12.1).
- A PoA holder is one participant, so they have one slot even when they act for two complainants. Its label names everyone they sign for: "PoA holder for Complainant 1, 2".
- Mandates are read when the package is built and stored with its slots. Parties can't change during `PENDING_SIGN` (#5.2), so the slots hold for the whole round.
- This changes today's code, which asks every `SIGNING_ROLES` participant to sign: the complainant *and* their PoA holder. The fully-signed check, the e-sign authorizer and the complaint PDF's signature blocks all follow, because they read `slots_of(package)`.

**One advocate signature per litigant (D11).**
- Every active advocate of a complainant-side litigant gets an advocate slot, and so a Sign task. That includes juniors auto-added with the filing advocate (`FIL-05`). `covers` lists the litigants the slot's advocate represents on the case.
- A litigant is covered once **any one** of their advocates has signed. One advocate's signature covers every litigant they represent.
- After each advocate signature, every other advocate slot whose `covers` are now all covered is **no longer needed**. Its task expires (#5.2), and the e-sign authorizer refuses that advocate for the rest of the round.
- An advocate who also represents a litigant nobody has covered yet stays needed. For example, A represents complainants 1 and 2 and B represents only complainant 1. If B signs, A is still needed for complainant 2. If A signs, B's task expires.
- **A party in person has no advocate, so D11 does not apply to them.** They sign only their own participant slot (or their PoA holder signs it, D9), and fully signed never waits on an advocate for them.
- **Fully signed** means every participant slot is signed and every litigant with an advocate is covered.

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
- **`open` is idempotent** per `(case, task_key, reference)` while one is open or archived. It returns that task with its users, `context`, `name` and `link` refreshed (a slot's label can change between submit and the package build); the due date stays the one it opened with.
- **An unseeded definition never fails the module.** When `task_key` has no `TaskDefinition`, `open` logs `TASK_DEFINITION_MISSING` and returns `None`; the filing action or payment that opened it succeeds. The `workflows.W001` system check (`check --database`) warns at startup that the definitions are not seeded.
- **Status changes lock the row.** `archive` and `restore` re-read the task under `select_for_update`, and `complete_for` / `expire_for` lock what they close, so a task a module closes at the same moment is never put back to `ARCHIVED` or `OPEN`.
- **`users`** is a list of `User`. An empty list is allowed: the task exists and shows when someone is set (#7). `open` renders `name` and `link` from `context`, which is validated against the definition's `config_schema`.
- **`complete_for` / `expire_for`** act on open **or archived** tasks and return `None` / `[]` when there is none. A module never fails because a task is missing. With no actor (a payment notice), `updated_by` keeps its last value; `expire_for` takes an optional `actor`.
- **Only modules complete tasks.** There is no endpoint that completes a task. A user acts in the module, and the module completes the task in the same transaction (0011 #7.2, `STP-02`).

### 5. The Sign and payment tasks

#5.1–#5.3 are the Sign task; #5.4 is the payment task.

#### 5.1 Definition

From the master table's *Sign case file* row (#12.1):

| # | Attribute (handover §2) | Value |
| --- | --- | --- |
| 1 | Task name | `Sign case file for {case_name}` |
| 2 | Due date | +0 days: today, when it opens |
| 3 | Creation trigger | the filer chooses e-sign: `submit_for_signing`, and `return_to_signing` after a correction (#5.2). E-sign is the only mode built, so every round opens the tasks. When upload of a signed copy lands, that mode opens *Record oath* tasks instead (#12.1), not Sign tasks. |
| 4 | Closure trigger | completed when that slot's signature is recorded. Expired when the case goes back to draft, or when the signature is no longer needed because another advocate signed for the same litigants (D11, #5.2). |
| 5 | Users | the specific user whose signature is needed (#5.3) |
| 6 | Category | `SIGN` |
| 7 | Link | the case file signing page. For a complainant or PoA holder in a state that requires the oath, the same page asks for it (`OTH-3`). Route `/cases/{case_id}/sign` *(to confirm with the frontend)* |
| 8 | Status | Open · Completed · Expired · Archived |
| 9 | Case | the case |
| 10 | Visibility | `SAME_SIDE`: everyone on the complainant side sees it; only its users act (#6) |
| 11 | Creation date | when it opened |
| 12 | Action label | `Sign` |

```toml
[seed]
model = "workflows.TaskDefinition"

[[rows]]
task_key = "sign_complaint"
name = "Sign case file for {case_name}"
action_label = "Sign"
side = "CITIZEN"
category = "SIGN"
visibility = "SAME_SIDE"
link = "/cases/{case_id}/sign"
config_schema = { type = "object", required = ["case_id", "case_name", "slot_label"], properties = { case_id = { type = "string" }, case_name = { type = "string" }, slot_label = { type = "string" } } }
```

Each task has:
- `reference = ("CASE_PARTICIPANT", case_participant_id)` or `("ADVOCATE", advocate_id)`;
- `side = "COMPLAINANT"`;
- `due_date` = the day it opens;
- `context = {case_id, case_name, slot_label}`.

The list shows "Complainant 2" or "PoA holder for Complainant 1", as #404 asks.

#### 5.2 Lifecycle

Every row runs in the transaction of the action named.

| Action (`apps.cases`) | Task effect |
| --- | --- |
| `filing.submit_for_signing` (DRAFT → PENDING_SIGN) | open one `sign_complaint` per slot of the new package |
| `filing.return_to_signing` (correction → PENDING_SIGN) | same: a new round, new tasks |
| `filing.record_signature` (participant slot) | `complete_for(reference=("CASE_PARTICIPANT", pid), actor=caller)` |
| `filing.record_advocate_signature` (advocate slot, 0021 §8) | `complete_for(reference=("ADVOCATE", advocate_id), actor=caller)`, then `expire_for(reference=("ADVOCATE", other_id), reason=NO_LONGER_RELEVANT)` for every advocate slot no longer needed (D11) |
| `filing.return_to_draft`, and an edit that reopens the draft (`_clear_signatures`, `LIFE-13`) | `expire_for(case, task_key="sign_complaint", reason=SUPERSEDED)` |
| Draft deleted (`LIFE-14`, when built) | `expire_for(case, reason=NO_LONGER_RELEVANT)` |
| `physical_sign.switch_to_physical` (digital → upload) | `expire_for(case, task_key="sign_complaint", reason=NO_LONGER_RELEVANT)`: upload mode opens no Sign tasks (#5.1 attribute 3) and sends no e-sign SMS (`SIG-11`). *Record oath* tasks for upload mode in oath states are not built yet (#12.1) |
| Package built (`complaint_pdf._build_package`) | `reconcile_sign_tasks`: expire a task for any slot the package does not have, open one for any slot it gained, so tasks always follow `slots_of(package)` (#3) |

Notes:
- **A slot can't disappear mid-round.** Parties and advocates can't change while `PENDING_SIGN` without first sending the case back to draft, which supersedes the package and expires every Sign task. The only per-slot expiry is an advocate slot that is no longer needed (D11).
- **Every new round opens new tasks.** A closed task never reopens (#2.4).
- **Old packages keep their old slots.** A package opened before advocate slots existed has none, so no advocate task opens for that round (#3).
- **The filer sees everyone's progress.** Every Sign task is `SAME_SIDE`, so the filer and the complainant side's advocates see who still has to sign in their list (`can_act: false`), as well as through `signatories[].has_signed` on `GET /cases/{id}/complaint-pdf/signing`.

#### 5.3 Users

Resolved by `signing.slot_users(case, slot)` at open, and again whenever an
account is linked (#7):

| Slot | Users |
| --- | --- |
| Participant (complainant without a PoA, PoA holder, institution representative) | `person.user` if linked; else every **active** account whose mobile equals the participant's primary mobile on this case (`signer_q`'s rule, which matches neither a clerk nor, by number, the case's filer; [0015](0015-cdac-esign.md) ES-12); else none yet |
| Advocate (one per active advocate of a complainant-side litigant, D11) | `advocate.user` |

- **No clerk is ever a user** (`ROLE-08`), not even one whose account has the slot's number; nor a deactivated account. The same rule applies to the payment task's users (#5.4), including a clerk who created the draft.
- **A complainant who gave a PoA gets no Sign task.** Their PoA holder's task is the one to act on (#3, D9). The complainant still sees it, as part of the complainant side.
- **Accused and witnesses never get a Sign task.**
- **A task may open with no users.** For example, complainant 2 may have no account yet (efiling §18). It becomes visible when #7 sets them.

#### 5.4 The payment task

From the master table's *Complete payment* row (#12.1). It follows the filing
bill in `apps.cases.services.fees` (efiling §19): one task per bill raised, so
the task and the bill can never disagree.

| # | Attribute (handover §2) | Value |
| --- | --- | --- |
| 1 | Task name | `Complete payment for {case_name}` |
| 2 | Due date | +0 days: today, when it opens |
| 3 | Creation trigger | a filing bill is raised with an amount due (`fees.raise_filing_demand` creates a `FilingDemand`), after the last signature or on `submit-for-payment`. No task when nothing is due: the case goes straight to scrutiny. |
| 4 | Closure trigger | completed when the bill is fully paid. Expired when the bill is cancelled, or the draft is deleted (`LIFE-14`). |
| 5 | Users | every user on the complainant side (#5.4 users) |
| 6 | Category | `PAY` |
| 7 | Link | opens the payment modal for the bill. Route `/cases/{case_id}/payment` *(to confirm with the frontend)* |
| 8 | Status | Open · Completed · Expired · Archived |
| 9 | Case | the case |
| 10 | Visibility | `SAME_SIDE` |
| 11 | Creation date | when it opened |
| 12 | Action label | `Pay` |

```toml
[[rows]]
task_key = "pay_case_filing"
name = "Complete payment for {case_name}"
action_label = "Pay"
side = "CITIZEN"
category = "PAY"
visibility = "SAME_SIDE"
link = "/cases/{case_id}/payment"
config_schema = { type = "object", required = ["case_id", "case_name", "demand_id"], properties = { case_id = { type = "string" }, case_name = { type = "string" }, demand_id = { type = "string" } } }
```

Each task has:
- `reference = ("FILING_DEMAND", filing_demand_id)`, a new `reference_type`;
- `side = "COMPLAINANT"`;
- `due_date` = the day it opens;
- `context = {case_id, case_name, demand_id}`. The frontend pays `demand_id` through `/payments/demands/{id}/payments/`.

**Lifecycle.** Every row runs in the transaction of the action named.

| Action (`apps.cases.services.fees`) | Task effect |
| --- | --- |
| `raise_filing_demand` creates a `FilingDemand` | `open(reference=("FILING_DEMAND", id))` |
| `raise_filing_demand` with nothing due, or a bill already paid this round | none: the case is filed |
| `on_payment_completed`: the bill is fully paid | `complete_for(reference=…)`; the case goes to scrutiny |
| `_settle` finds the demand paid (a lost payment notice) | `complete_for(reference=…)` |
| `_settle` finds the demand cancelled | `expire_for(reference=…, reason=NO_LONGER_RELEVANT)`; the next `raise_filing_demand` opens a new task for the new bill |
| `cancel_open_bill` (draft deleted, `LIFE-14`) | `expire_for(reference=…, reason=NO_LONGER_RELEVANT)` |
| A part payment | none: the task stays open until the bill is paid in full |

- After a correction, only the increase is billed (efiling §19). A new bill opens a new task; no increase means no bill and no task.
- **Completing it needs no actor.** The payment notice arrives without a user, so `completed_by` is empty. Who paid is on the payment.

**Users.** Everyone on the complainant side can pay (spec 0017 #13): the users of the filing side at open, and again whenever an account is linked (#7):
- the filer;
- each active complainant and PoA holder, resolved as in #5.3. A complainant who gave a PoA is included (D9 changes only who signs);
- each active advocate of them.

No clerk (not linked to a case yet). Never the accused side or a witness.
Every user can act, so `can_act` is true for all of them.

### 6. API

All under `/api/v1/`, default permission gates (spec 0040 #2), domain `08`.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/tasks/` | tasks the caller can see |
| GET | `/tasks/counts/` | open counts per `task_key` and per `category` |
| POST | `/tasks/{id}/archive/` | `OPEN → ARCHIVED` |
| POST | `/tasks/{id}/restore/` | `ARCHIVED → OPEN` |

**Who sees a task** (handover §2, attribute 10) is decided by one selector, `tasks_for(user)`:

| Visibility | Rows |
| --- | --- |
| `USERS_ONLY` | `CaseTaskUser.user = caller` |
| `SAME_SIDE` | the caller is a user of the task, **or** is on the task's `side` of its case. For `COMPLAINANT` that is the filing side, the same rule as changing the filing (`access.filing_side`): the case's filer, an active complainant or PoA holder whose person is the caller or whose primary mobile is the caller's (`signer_q`), or an active advocate of either (spec 0040 #4). A deleted case is no one's. `ACCUSED` is the same rule for the accused side, used by later tasks. |
| `COURTROOM` | not served in this slice |

Seeing a task never lets the caller act on it. The module still checks the action: a Sign task seen by the filer doesn't let them sign for complainant 2.

**`GET /tasks/`**
- **Rows:** `tasks_for(caller)`.
- **Filters:** `category`, `task` (repeatable `task_key`), `status` (default `OPEN`), `case`, `overdue` (`true`/`false`), `mine` (`true`: only tasks the caller can act on).
- **Ordering:** `created_at` (default, newest first), `due_date`. Paginated (spec 0000).
- **Item:**

  ```json
  {
    "task_id": "…", "task_key": "sign_complaint", "name": "Sign case file for Ramesh Kumar v. Suresh Patel",
    "action_label": "Sign", "link": "/cases/…/sign", "category": "SIGN",
    "status": "OPEN", "due_date": "2026-12-07", "overdue": false, "created_at": "…",
    "reference": {"type": "CASE_PARTICIPANT", "id": "…"}, "slot_label": "Complainant 2",
    "can_act": false,
    "case": {"case_id": "…", "case_type": "CHEQUE_BOUNCE", "filing_number": null,
             "case_number": null, "status": "PENDING_SIGN", "title": "Ramesh Kumar v. Suresh Patel"}
  }
  ```

  The case summary comes from `apps.cases.selectors`, batched: the query count is fixed whatever the page size. `title` is "first complainant v. first accused", as every case summary in the API (`get_case_summaries`); an institution is named as itself. The complaint PDF prints the title its own way (`v/s`, "+N others", `DOC-03`).

  `can_act` is true when the caller is one of the task's users. The frontend shows the action button only then, and otherwise shows the task as waiting on `slot_label`.

A task id that is not a UUID is `404 E00105`, like a task the caller cannot see.

**`GET /tasks/counts/`** returns `{"by_task": {"sign_complaint": 2}, "by_category": {"SIGN": 2}}` for the caller's open tasks. It takes the same filters except `status`, including `mine`.

**Archive / restore**
- Only a user of the task may archive or restore it. Archiving hides the task for everyone who sees it, so someone who only sees it can't put it away for the signatory.
- A caller who sees the task but isn't its user gets `403 E08010 NOT_TASK_USER`. A caller who can't see it gets `404 E00105`.
- Archiving a task that is not `OPEN`, or restoring one that is not `ARCHIVED`, is `409 E08011 TASK_NOT_OPEN`.
- A task archived and then completed by its module becomes `COMPLETED` as usual.

**Errors** (in `apps/workflows/errors.py`, numbers from 0011 #9.5):

| Code | Name | Status | When |
| --- | --- | --- | --- |
| `E08010` | `NOT_TASK_USER` | 403 | archive or restore by someone who sees the task but isn't its user; later also claiming (engine) |
| `E08011` | `TASK_NOT_OPEN` | 409 | archive of a task not `OPEN`; restore of one not `ARCHIVED` |

Swagger: archive and restore declare `error_responses(errors.NOT_TASK_USER, errors.TASK_NOT_OPEN)`. The
list is a paginated `list_action`.

### 7. Showing tasks to accounts that verify later

The task must reach a signatory, or a payer, who registers or signs in after
the task opened.

- **Signal, not import.** `apps.users.signals.mobile_verified(user, mobile_number)` is sent with `on_commit` from:
  - OTP sign-up (`UserCreateView.post`);
  - OTP sign-in (`SessionView.post`, OTP credential only).

  `apps.users` never imports `apps.cases`. A test checks this, like the addon isolation test. The signal is sent with `send_robust` (`users.signals.announce_mobile_verified`): the user has already signed in, so a listener that fails is logged, never turned into an error response.
- **Receiver `apps.cases.receivers.refresh_task_users`:**
  1. Find active `COMPLAINANT` / `POA_HOLDER` participants, including an institution's representative, whose person has **no** account and whose primary mobile on that case equals the number, on any case that is not deleted. The accused and witnesses are never matched.
  2. Call `TaskService.set_users` on the live (open or archived) `sign_complaint` of each, with users re-resolved by #5.3, and on the live `pay_case_filing` of their cases, re-resolved by #5.4 — **whatever the case's state**. A Sign task lives in `PENDING_SIGN`, a Pay task in `PENDING_PAYMENT`, so limiting the refresh to signing would leave anyone who signs up while the bill is open (a complainant who gave a PoA, for one) seeing the Pay task with `can_act: false`.
- **Nothing is bound (D7).** The receiver never sets `Person.user` or `verification_level`. An OTP proves control of the phone, not who the person is, and the number the filer typed may be an advocate's or a clerk's, entered for a client without a phone: binding would make that account the litigant for good, and the client could never claim their own record. The mobile match (#5.3, `access.signer_q`) already lets the holder of the number see, sign and pay, and filing-side access follows the same match (`access.filing_side`). Claiming the person record is a separate, explicit step, outside this spec. Clerks are never task users (#5.3), so a clerk's number lists nobody.

Access is not part of this spec. The co-signer must be able to open the
complaint PDF and record their signature: `GET /complaint-pdf`,
`GET /complaint-pdf/signing` and `POST …/participants/{id}/sign` go through
the filing side's checks (`require_case_viewer`, `require_case_editor`), which
count every signer: a slot's participant is a complainant or a PoA holder
acting for one, matched by `access.signer_q`. (`signing.get_signer_case`,
which also admitted the signer of a slot while `PENDING_SIGN`, admitted no one
else and was removed, 0021 §13.4 CS-10.) An accused or witness matched by
their own number is no signer and gets `404`. That is specified in 0021 §8 and 0021's access table (spec 0040
#5). The task's `link` only needs those to succeed.

### 8. Signing SMS

On `task_opened` for `sign_complaint`:
- if the slot has a mobile number, send `CASE_FILING_SIGNATURE_PENDING_SMS` through `apps.messaging`, on commit, with the link to the login/sign route;
- a messaging failure is logged and never fails the transition (spec 0009);
- one SMS per opened task, so a new round sends again;
- not to the filer for their own slot: they have just sent the case for signing;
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
| 0 | **Prerequisite, 0021 §8 work: who signs comes from the package's slots.** `required_signatories(case)` applies D9 (no slot for a complainant with an active PoA) and, once advocates sign, D11; the package stores the slots. The three places that read `SIGNING_ROLES` today switch to `slots_of(package)`: the fully-signed check in `record_signature`, the e-sign authorizer `can_sign_case_filing`, and the complaint PDF's signature blocks. Physical signing already reads `package.signatories`. Spec 0021 §8 is updated with D9 and D11 in the same PR. | — |
| 1 | `apps.workflows` slice: models, `TaskService`, selectors, API, errors, admin, seed; `0000` §9.2 marks `08` used | D4–D6 |
| 2 | Sign tasks from `submit_for_signing`, `return_to_signing`, `record_signature`, `return_to_draft` and the reopening edit (participant slots) | 0, 1 |
| 3 | `mobile_verified`, `refresh_task_users`, `set_users` | 2 |
| 4 | Advocate slot tasks: `record_advocate_signature` completes them. **D11 is completed by #471 (spec 0044, advocate signing)**, not here: until it lands, `required_signatories` returns participant slots only and `slot_users` returns `[]` for an advocate slot, so no advocate Sign task is ever opened | 2; advocate signing (#471, spec 0044) |
| 5 | Signing SMS | 2 |
| 6 | Payment tasks from `fees.raise_filing_demand`, `on_payment_completed`, `_settle` and `cancel_open_bill` (#5.4) | 1; the filing bill (`apps.cases.services.fees`, on `main`) |

Until step 0 lands, the code still asks both a complainant and their PoA
holder to sign, so step 2 would open a task for a signature D9 says is not
needed. Step 0 goes first.

Steps 2 and 3 already give co-complainants and PoA holders their tasks.
Step 4 extends the same task to advocates as soon as their slots exist.

**As shipped.** Steps 0–3, 5 and 6 landed in one PR (#468), at the reviewers'
request, since each depends on the slot rules of step 0. Step 4 (advocate
slots and their Sign tasks, D11) is #471. Rebased on #487, which added the
case list's signature counts (`signing.signature_progress`,
`listing.my_signature_owed`): those now read the round's slots too, so a
complainant who gave a PoA is neither counted nor shown a signature owed.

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
- **PoA (D9):**
  - a complainant with an active PoA mandate has no slot and no task; their PoA holder has both;
  - a revoked mandate puts the complainant's slot back in the next round;
  - a PoA holder acting for two complainants has one slot, labelled with both;
  - the case is fully signed without the represented complainant's signature, and the e-sign authorizer refuses that complainant.
- **One advocate per litigant (D11):**
  - two advocates of complainant 1 each get a task; when one signs, the other's task expires `NO_LONGER_RELEVANT` and that advocate's e-sign is refused;
  - A (complainants 1, 2) and B (complainant 1): B signing leaves A's task open; A signing expires B's;
  - the case is fully signed once every litigant with an advocate is covered, without every advocate signing;
  - an auto-added junior gets a task, closed when any advocate of the same litigants signs.
- **Verifying later:**
  - OTP sign-up and sign-in fill the users of a complainant's, a PoA holder's and an institution representative's live Sign task, and of the case's live Pay task;
  - no person is ever bound, nor marked `VERIFIED`, including when the number entered for the complainant is an advocate's;
  - a clerk's number lists nobody; the accused is never matched;
  - signing up while `PENDING_PAYMENT` makes the account a payer (`can_act: true`);
  - nothing happens before commit, and a failing receiver never fails the sign-in.
- **API:**
  - `GET /tasks/` returns the caller's own tasks, filtered by `category=SIGN`, with the case summary in a fixed number of queries;
  - `SAME_SIDE`: the filer, another complainant and the complainant's advocate see complainant 2's Sign task with `can_act: false`; `mine=true` hides it;
  - the accused, the accused's advocate and a witness don't see it;
  - counts, with and without `mine`;
  - archive and restore, plus `E08011`;
  - archive by someone who only sees the task is `403 E08010`; by someone who can't see it, `404`.
- **Isolation:** `apps.users` does not import `apps.cases`; `apps.workflows` reads cases only through `apps.cases.selectors`.
- **SMS:** the stub broker receives one message per opened task that has a mobile, and none for a task with none.
- **Payment task:**
  - the last signature with an amount due opens one `pay_case_filing`; with nothing due, none opens and the case is filed;
  - a full payment completes it and files the case; a part payment leaves it open;
  - a demand found paid by `_settle` completes it; one found cancelled expires it, and the next bill opens a new task;
  - deleting the draft expires it;
  - a correction that raises an increase opens a new task; one that raises nothing opens none;
  - its users are the filer, every complainant and PoA holder (a complainant who gave a PoA included) and their advocates, all with `can_act: true`; never the accused side or a witness;
  - rolling back `raise_filing_demand` leaves no task.

### 12. Master pending-task tables

A snapshot of the Coda master tables, taken 2026-12-07. Coda stays the source
of truth: if the two differ, Coda wins and this section is updated. Only
*Sign case file* is built by this spec (#5). Every other row is built by its
own module, on this store.

#### 12.1 Citizen side

| Task name | Due date | Created when | Closed when | Users | Category | Link to workflow | Visibility | Action label | PRD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sign case file for {case name} | +0 days | The user filing the case selects the e-sign mode of signing. | The user completes the signature. The signature is no longer needed (another advocate signed for the litigant they represent). The case file is moved back to draft. | Specific user whose signature is needed | Sign | Opens the case file signing page. For a complainant in a state that requires the oath, the same page asks them to record it (OTH-3). | Same side of case | Sign | efiling, payment-settlement-systems-act |
| Complete payment for {case name} | +0 days | All signatures for the case file are completed. | The payment is completed. | All users on the complainant side | Pay | Opens the payment modal | Same side of case | Pay | efiling, payment-settlement-systems-act |
| Correct defects in {case name} | +X days, X = days until delay applies, or 0 if it already applies | The scrutiny officer sends the case back for corrections. | The case moves to pending signature. | All users with advocate rights on the complainant side | File/Submit | Opens the defect correction screen | Same side of case | Correct | scrutiny-registration |
| File objection to {application type} — {case name} | The respond-by date the order sets; by default the day before the decision date (ALC-13). Re-dated when the decision date moves, including to before the respond-by date (ALC-15). | An order that sets a decision date after today and asks the other party to respond takes effect (ALC-11, ALC-12). | Completed: the objection is submitted (ALC-12, ALC-37). Expired: the application is decided or dismissed before an objection comes in (ALC-12), or expires (ALC-30). | All users on the side opposite the one that raised the application (ALC-24) | File/Submit | Opens the application | Same side of case | File Objection | application-lifecycle |
| Pay ₹{amount} process fee for {process type} — {case name} | The expiry date of the round's processes (EXP-01); what sets it is open (Q-6) | An order of a Process-category type is issued, and the round's court fee, net of the case's pool, plus any e-Post channel fee, leaves a balance (FEE-05, FEE-06). Nothing is created where nothing is due. | The payment is completed (FEE-08). The expiry date (hearing date − 1 day) passes; the task closes with the processes (EXP-02). | All users on the side of the party directed to take steps (PRC-07, AUT-02) | Pay | Opens the payment modal, with the amount per process and what the pool already covers (FEE-04, FEE-05) | Same side of case | Pay | process |
| Submit envelope for {process type} - {case name} | The process's expiry date (EXP-01); what sets it is open (Q-6) | An RPAD or Police (RPAD) process is created; one task per process, so two addresses mean two tasks (STP-01, STP-03). | Court staff record receipt of the envelope (STP-02); the party cannot close it. The expiry date passes (EXP-02). | All users on the side of the party directed to take steps (PRC-07, AUT-02) | File/Submit | Opens the process details: the address the envelope must carry (the recipient's for RPAD, the police station's for Police (RPAD)) and where to hand it in | Same side of case | View details | process |
| Pay ₹{amount} vakalatnama fee for {case name} | +0 days | An advocate uploads a vakalatnama in Join a Case and leaves before paying (JOIN-54). | The payment is completed. The advocate gets access to the case another way (for example by going through the flow again). | All users on the same side | Pay | Opens the payment modal for the vakalatnama fee | Same side of case | Pay | join-a-case |
| Sign application for {application type} — {case name} | +0 days | The application is sent for signature (Proceed to sign) and moves to Pending Signature (ALC-28). | Completed: the signer signs (ALC-28). Expired: the application is moved back to Draft (ALC-31) or deleted (ALC-39). | The person in Raised by; for PoA Change, the incoming PoA holder (ALC-28) | Sign | Opens the application signing page | Only Users | Sign | application-lifecycle |
| Complete payment for {application type} — {case name} | +0 days | The signer signs and the application moves to Pending Payment (ALC-28, ALC-29). Not raised for a type with no fee: signing submits it (ALC-01). | Completed: the payment is completed (ALC-29). Expired: the application is deleted (ALC-39). | All users on the same side of the case as the application (ALC-29) | Pay | Opens the payment modal for the application fee | Same side of case | Pay | application-lifecycle |
| Sign documents — {case name} | +0 days | A clerk sends a document submission for signing (DSB-18). | Completed when the advocate in Raised by signs it. Closes when the submission is deleted (DSB-28). | The advocate in Raised by (DSB-25) | Sign | Opens the submission for signing | Only Users | Sign | document-submission |
| Record oath for {case name} | +0 days | The filer uploads a physically signed copy of the case file, in a state that requires the oath (OTH-2). One task per complainant, PoA holder or institution's authorised representative whose oath is due (OTH-3). | The person records their oath. The case file is moved back to draft. | Specific user whose oath is due | Sign | Opens the case file signing page at the oath step (OTH-3) | Same side of case | Record oath | efiling, payment-settlement-systems-act |

#### 12.2 Court side

Only the two Sign tasks have a category. "All courtroom employees" is
`COURTROOM` visibility, which this spec stores but does not serve yet.

| Task name | Due date | Created when | Closed when | Users | Category | Link to workflow | Visibility | Action label | PRD |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Scrutinise case | +0 days | The case is submitted, or resubmitted after correction. | The case is sent back for corrections, forwarded for registration, or registered at Scrutiny (by someone who also holds the Case registerer role). | Scrutiny officer | — | Open the case in the scrutiny view | Only Users | — | scrutiny-registration |
| Register case | +0 days | The case is forwarded for registration from Scrutiny. | The case is registered, or sent back for corrections. | Case registerer | — | Open the case in the registration view | Only Users | — | scrutiny-registration |
| Take Cognizance | +0 days | The case is registered. | Cognizance is taken, or the case is dismissed. | Magistrate | — | Opens the case in the cognizance view | Only Users | — | cognizance-cheat-sheet |
| Review application — {applicationType} in {caseName} | The next working day after submission (ALC-03); re-dated to the date a deferral order names (ALC-34) | The application is submitted (ALC-01, ALC-03). | Completed: an order onboarding (ALC-04) or dismissing (ALC-19) the application takes effect; deferring review re-dates the task, it does not close it (ALC-34). Expired: the application expires (ALC-30). | Order drafter and Order signer (ALC-03) | — | Opens the application to onboard it, defer its review or dismiss it, each by order (ALC-04, ALC-34, ALC-19) | Only Users | Review | application-lifecycle |
| Decide application — {applicationType} in {caseName} | +0 days when the decision is set for today; otherwise the decision date (ALC-21). Re-dated when the decision date moves (ALC-15). | An order onboarding the application takes effect (ALC-21). | Completed: an order accepting or rejecting the application takes effect (ALC-21, ALC-36). Expired: the application expires (ALC-30). | Order drafter and Order signer (ALC-21) | — | Opens the order screen with the order item for the application already added, and the application, its documents and any objection alongside (ALC-14, ALC-32) | All courtroom employees | Decide | application-lifecycle |
| Approve registration | +0 days | An advocate submits a registration, a clerk submits one under `clerkApproval: required`, or either resubmits after a rejection. | The registration is approved, or rejected with a reason (REG-22). | Account approver; which approvers receive it is open (account creation handover Q-3) | — | Open the registration with its Bar ID or clerk ID card photo | Only Users | — | account-creation |
| Draft order — {orderTitle} | None | A draft order is created, from a hearing or the case (DFT-05). An order sent for signing is moved back to draft (SND-05); a new task opens, since a closed task never reopens. | Completed: the order is sent for signing (SND-01). Expired: the draft is discarded (DFT-06). | Order drafter | — | Opens the draft on the order screen | All courtroom employees | Continue drafting | order-generation |
| Sign order — {orderTitle} | None | The order is sent for signing (SND-01, SND-07), including each time again after being moved back to draft. | Completed: the order is signed (SGN-02). Expired: the order is moved back to draft (SND-05). | Order signer. Several are signed in one action only with a DSC; with Aadhaar e-sign, one at a time (SGN-03, SGN-06). | Sign | Opens the order in Pending orders to sign it | All courtroom employees | Sign | order-generation |
| Fill order data — {orderTitle} | None | The order is sent for signing (SND-07), alongside Sign order; the two run in parallel. Each time it is sent again after going back to draft, order data marked complete goes back to not complete, keeping its values (SND-08). | Completed: the order data is marked complete (CMP-01). Expired: the order is moved back to draft (SND-05). | Order data filler | — | Opens the order in Pending orders to fill its order data | All courtroom employees | Fill order data | order-generation |
| Receive envelope — {processType} to {recipientName} | None | An RPAD or Police (RPAD) process is created (STP-01), alongside the citizen-side task to hand in the envelope. | Completed: receipt of the envelope is recorded (STP-02). Expired: the process expires (EXP-02) or is recalled (PIA-01). | Envelope receiver, for the process's type and channel (court-roles RLE-09) | — | Opens the process to record receipt of its envelope | All courtroom employees | Record receipt | process |
| Sign {processType} — {recipientName} | None | The process's fee (§7) and, for RPAD and Police (RPAD), envelope (§8) prerequisites are met (SGN-02). | Completed: the process is signed (SGN-04). Expired: the process expires (EXP-02) or is recalled (PIA-01). | Process signer, for the process's type and channel (court-roles RLE-09). Several can be selected and signed in one action, each still signed separately (SGN-03). | Sign | Opens the process to sign it | All courtroom employees | Sign | process |
| Send {processType} — {recipientName} by {channel} | None | The process is signed (SGN-04), on every channel: on a manual channel the dispatcher marks it sent, on a system channel they click Send. Not created where it is signed and sent in one click (DSP-02). | Completed: the process is sent, or marked sent (DSP-03). Expired: the process expires (EXP-02) or is recalled (PIA-01). | Process dispatcher, for the process's type and channel (court-roles RLE-09) | — | Opens the process to send it, or to mark it sent | All courtroom employees | Send (system channel) / Mark as sent (manual) | process |
| Record outcome — {processType} to {recipientName} by {channel} | None | The process is sent, on a channel whose status update is Manual (§6.2). Not created where the status update is by the system. | Completed: a terminal outcome is recorded (DSP-08). Expired: the process expires (EXP-02) or is recalled (PIA-01). | Process reporter, for the process's type and channel (court-roles RLE-09) | — | Opens the process to record its outcome | All courtroom employees | Record outcome | process |

## Design decisions

| # | Decision | Instead of | Why |
| --- | --- | --- | --- |
| D1 | One task per signatory slot | 0011 #10.1: one `sign_case` whose users shrink | PRD §20.1 closes a sign task "when that person's signature is no longer needed". Handover §4 keeps each task its own record in a batch. 0033 #16.1 already opens one per signer. |
| D4 | Build 0011's task models now, in `apps.workflows` | A stand-in table in `apps.cases` | Scrutiny and applications adopt the same store next. The engine adds its fields by migration. |
| D5 | Through table `CaseTaskUser` | `ArrayField(UUIDField)` + GIN (0011 #2.10) | Local tests run on SQLite, which has no `ArrayField`. An index on `(user, task)` serves "my tasks". |
| D6 | `case` in the open-task uniqueness | 0011's `(task, reference_type, reference_id)` | An advocate slot is referenced by `advocate_id`, which repeats across cases. |
| D7 | Never bind `Person.user` from these tasks; resolve task users by mobile, at open and again on each OTP verification | Bind when a party is added and the number has an account; or bind on OTP sign-up / sign-in | An OTP proves the phone, not the identity. A number typed by the filer can be an advocate's or a clerk's; binding it would make that account the litigant permanently and lock the client out of their own record. The mobile match already shows, signs and pays. (An earlier draft bound on OTP sign-in; review of #468 removed it.) |
| D8 | No person merge | Merge persons | `Person.user` is one-to-one and nothing here binds it, so no merge is needed; claiming a record is its own work. |
| D9 | A complainant who gave a PoA has no slot; only their PoA holder signs. The complainant still views, files and pays. | Both sign (today's `SIGNING_ROLES`) | Owner decision. `SIG-03` asks for the complainant "or their PoA-holder"; `OTH-3` / `SIG-08` already have the PoA holder act for the complainant at signing. The PoA changes only signing, so the complainant stays on the filing side for everything else. |
| D10 | Sign tasks are `SAME_SIDE`, with `can_act` per row | `USERS_ONLY` | The master table (#12.1) sets "Same side of case": the filer and advocates follow who still has to sign. `can_act` keeps the button for the signatory alone. |
| D11 | One advocate signature per litigant: every advocate gets a task, the rest expire once their litigants are covered | Every advocate signs; or one shared task per litigant | Owner decision for now. The master table (#12.1) gives the task to the "specific user" and closes it when "another advocate signed for the litigant they represent". A task per advocate keeps that, and keeps one task per slot (D1). |
| — | No endpoint completes a task | `POST /tasks/{id}/complete/` | Tasks follow actions and never move a case (§20.1). The module that does the work completes the task. |
| — | `GET /tasks/?category=SIGN` | `GET /users/me/signature-requests` (#404) | One list for every kind of task. |

## Open questions

| # | Question | Blocks |
| --- | --- | --- |
| Q-5 | Should an archived Sign task still send the SMS reminder if reminders are added later? | later |

## Out of scope

- The workflow engine and the rest of 0011 (states, visits, templates, transitions, claiming, automatic tasks, `COURTROOM` lists).
- Advocate signing itself, `AdvocateSignature`, signer access to the complaint PDF (0021 §8).
- Upload of a signed copy, oath recording, batch signing.
- Person merge; widening `GET /cases/` beyond the filer (0021's access table, spec 0040 #4 `visible_case_ids`).

## Affected files

- New: `src/apps/workflows/` (#1); `data/seed/core/workflows/task_definitions.toml`
- `src/config/settings/base.py` (`INSTALLED_APPS`), `src/config/urls.py`
- `src/apps/cases/services/filing.py`, `services/signing.py`, `services/fees.py`, `receivers.py`, `apps.py`
- `src/apps/users/signals.py` (new), `views.py`
- `src/apps/messaging/` (SMS on `task_opened`)
- Specs:
  - `0011-case-workflows.md` #2.10 (`CaseTaskUser`, `case` in the constraint, new `reference_type`s), #10.1 (per-signatory `sign_complaint`), plus a note that the task slice ships first;
  - `0021-case-filing-api.md` §8;
  - `0000-api-coding-spec.md` §9.2 (`08` in use).

## Related specs

0009, 0011, 0020, 0021, 0024, 0025, 0033, 0040.
