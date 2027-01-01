# Pending Tasks

**Status:** v2 — 2026-12-24; rewritten in the current PRD format, with a new section on the pending tasks page. What changed in each version is in the [change log](#change-log) at the end.
Audience: developers building the pending tasks module

---

## 1. Context

A pending task is a time-bound action a person must take on a case. The system creates
it when something happens that calls for the action (an order, a scrutiny return, a
payment becoming due) and closes it when the person acts or the task is no longer needed.
Every task belongs to one case and leads to one workflow.

A task can be shown in more than one place: for example, on the pending tasks page (§4)
and in the overview of its case ([`view-case.md`](view-case.md) §5.3).

The tasks themselves (their names, what creates and closes them, who acts on them) are
not written here. They are rows in the pending task master tables, shown in each PRD's
Linked records.

---

## 2. Attributes of a pending task

| ID | Attribute | Detail |
|---|---|---|
| `PTK-01` | Task name | The name shown for the task wherever it appears, including in notifications. It can include values from the case or the task, for example `Pay ₹{amount} — {feeHead}`, `Correct {defectCount} defects in {caseName}` or `Sign {documentName}`. |
| `PTK-02` | Due date | The date by which the person must act. |
| `PTK-03` | Creation trigger | What creates the task. It is written for the developers who build the task; it is not shown to anyone. |
| `PTK-04` | Closure trigger | Everything that closes the task, and for each whether it leaves the task Completed or Expired. It is written for the developers who build the task; it is not shown to anyone. |
| `PTK-05` | Users | The people who can act on the task. |
| `PTK-06` | Category | The kind of action the task asks for. Citizen-side values: Pay, Sign, File/Submit, Others. |
| `PTK-07` | Link to workflow | **[OWNER]** A link to the screen, or the dialog on a screen, where the person acts on the task. Every screen or dialog a task can lead to has its own unique URL, so the link is always a plain link to it. |
| `PTK-08` | Status | Open, Completed, Expired or Archived (§3). |
| `PTK-09` | Case | The case the task belongs to. |
| `PTK-10` | Visibility | Who can see the task: only its users; everyone on the same side of the case (citizen side); or everyone in the courtroom (court side). |
| `PTK-11` | Creation date | When the task was created. |
| `PTK-12` | Action label | The words that tell the person what acting on the task means, for example "Make Payment", "Sign Document" or "File Response". |

---

## 3. Status lifecycle

| ID | Requirement |
|---|---|
| `PTK-20` | A task is created Open. |
| `PTK-21` | **[OWNER]** An Open task becomes Completed only when its closure trigger for completion is met (`PTK-04`). |
| `PTK-23` | An Open task becomes Expired when its closure trigger for expiry is met (`PTK-04`). |
| `PTK-24` | A person can archive an Open task, which makes it Archived, and restore an Archived task, which makes it Open again. |
| `PTK-25` | Completed and Expired are final: a task in either status does not change again. |
| `PTK-26` | An Open task whose due date has passed is shown as overdue. Its status stays Open. The developers decide whether to save overdue as a value on the task, or to work it out from the due date each time the task is shown. |

---

## 4. The pending tasks page

The page a citizen-side person reaches from Take action ([`navigation.md`](navigation.md)
`NAV-22`).

| ID | Requirement |
|---|---|
| `PTK-30` | The page lists every task the person can see under its visibility (`PTK-10`), in the profile they are using ([`navigation.md`](navigation.md) `NAV-42`). A clerk sees the tasks of all their advocates' offices together ([`navigation.md`](navigation.md) `NAV-14`). |
| `PTK-31` | **[OWNER]** The person can also see their completed, expired and archived tasks. Completed tasks keep growing in number, so the developers decide how many to show, for example only the most recent. |
| `PTK-32` | The list can be searched and filtered by the tasks' attributes and by their case's details. |

**What each task shows**

| ID | Field | Detail |
|---|---|---|
| `PTK-40` | Task name | `PTK-01`. |
| `PTK-41` | Case | The case the task belongs to. |
| `PTK-42` | Due date | `PTK-02`, shown as overdue where it has passed (`PTK-26`). |
| `PTK-43` | Who can act | For a task the person can see but not act on, the people who can act on it. |
| `PTK-44` | Action label | `PTK-12`, for a task the person can act on. |

**What the person can do**

| ID | Action | Detail |
|---|---|---|
| `PTK-50` | Act on a task | Opens the task's link (`PTK-07`). Only the task's users can do this. |
| `PTK-51` | Archive and restore | As in `PTK-24`. |
| `PTK-52` | Complete several tasks together | The person can pick several signing tasks and sign them in one go, or several payment tasks and pay them in one payment. Each task stays its own record and is completed when the signing or payment succeeds. |

---

## 5. Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged `pending-tasks`
there appears here automatically. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Pending Tasks
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("pending-tasks")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=pending-tasks -->

*No rows tagged `pending-tasks` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Pending Tasks
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("pending-tasks")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=pending-tasks -->

*No rows tagged `pending-tasks` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Pending Tasks
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("pending-tasks")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=pending-tasks -->

*No rows tagged `pending-tasks` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — Pending Tasks
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("pending-tasks")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=pending-tasks -->

*No rows tagged `pending-tasks` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

---

## 6. Open questions

None currently.

## Change log

- v2 — 2026-12-24; rewritten in the current PRD format. §1 Context says a task can be shown in more than one place. Attributes are `PTK-01` to `PTK-12`, without the type column; `PTK-07`: a task's link is a plain link to a screen or dialog, each with its own unique URL. §3 Status lifecycle written as requirements `PTK-20` to `PTK-26`; `PTK-21` and `PTK-23`: a task is completed or expires only when its closure trigger is met, so a person cannot mark a task completed themselves; `PTK-04` says each closure trigger leaves the task Completed or Expired. `PTK-26`: whether overdue is kept with the task is for the developers. New §4 The pending tasks page (`PTK-30` to `PTK-52`); `PTK-31`: the developers decide how many completed tasks to show; the note on batch signing and payment is now `PTK-52`. New §5 Linked records.
- v1.2 — 2026-12-12; version history moved from the Status line to this change log, word for word. No requirement changed.
- v1.1 — 2026-11-03; title no longer ends in "Developer Handover"; file renamed to `pending-tasks.md`.
- v1 — 2026-09-14
