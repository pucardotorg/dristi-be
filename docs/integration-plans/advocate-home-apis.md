# Implementation Plan — Advocate home: APIs for each section

**Issue:** [#438 — Advocate home: APIs needed for each section](https://github.com/pucardotorg/dristi-be/issues/438)
**Area:** `apps.hearings`, `apps.cases`, `apps.workflows` (spec 0041), `apps.applications` (office management)
**Status:** Draft plan (no code changed yet)

## Problem

The advocate home screen is a demo shell: it reads from a browser-side tasks
store (`listPeople`, `listCases`, `listTasks`, …) with no backend behind it, and
computes hearing status, cause list, sittings and the clock in JavaScript. We
need real, advocate-scoped APIs for each section so the dashboard shows the
advocate's genuine data.

This ticket is a container for **6 API deliverables**. Each is scoped as its own
sub-plan below. They are independent and can be shipped in parallel, except
where a dependency is noted.

## Reuse map (what already exists — do not rebuild)

| Need | Existing code |
|---|---|
| Current user | `GET /users/me/` (`apps.users`) |
| Notifications bell | `apps.notifications` (`/notifications/*`) |
| Case detail + its hearings/orders | `apps.cases` `CaseHearingsViewSet`, `apps.orders` |
| Payment demands | `apps.payments` (`/payments/demands/*`) |
| Advocate search | `GET /advocates/?search=` (`apps.users`) |
| Find case to join | `CaseByNumberView` (`apps.cases`) |
| Board / queue computation | `apps.hearings` `queries.board()`, `hearing_views()` |
| Party visibility to cases | `cases.access.case_ids_visible_to` (re-exported by `cases.selectors`), `visible_case_ids` |

## Shared conventions (all endpoints)

- Thin views → `services` (writes) / `queries`/`selectors` (reads); serializers
  for IO. Follow `apps.hearings` as the reference module.
- Document the spec/requirement id in every view and service docstring.
- Errors use the `E<domain:2><seq:3>` scheme (`apps/api/errors.py`). Domains:
  hearings `10`, workflows `08`, cases `07`, applications `13`.
- Access control per spec 0040. Advocate-facing reads must **strip staff-only
  fields** — do not simply open an employee endpoint.
- `drf-spectacular` `@extend_schema` + `error_responses(...)` on every action.

---

## API 1 — My hearings (`GET /api/v1/hearings/mine/`)

**Powers:** the day board and the week strip. Replaces browser-side
`statusOf`/`queueOf`.

### Current state
`HearingViewSet` (`hearings/views.py:145`) is `EmployeeOnlyMixin` and its board
is scoped to **one court** via `permissions.require_staff`. Parties read hearings
only per case (`CaseHearingsViewSet`) or one hearing (`visible_hearing`). There
is no "all my hearings across all my cases" read.

### Design
Add a **detail-less collection action** scoped to the caller, not a court.

- Route: register `hearings/mine` **before** `hearings` in `hearings/urls.py`
  (same ordering guard already used for `hearings/bulk-reschedule`).
- `queries.mine(user, date_from, date_to)`:
  - case set = `cases.selectors.case_ids_visible_to(user)` (reuse — this is the
    party-visibility source; for an advocate it includes vakalatnama + office
    cases once API 6 lands).
  - filter `Hearing.objects.filter(case_id__in=…, hearing_date range)`,
    **exclude** `PROVISIONAL`/`RELEASED` (the `UNANNOUNCED` tuple in
    `permissions.py` — parties never see unannounced dates, `PUB-07`).
  - render through existing `queries.hearing_views(page, access=None)` so a
    party gets **no `allowed_actions`** (already handled: `access=None`).
- Week strip: the response already carries `hearing_date` + status + the case
  view. The FE can bucket by day; optionally add a lightweight
  `GET /hearings/mine/counts/?date_from=&date_to=` returning
  `{date: {hearings, tasks_due}}` (tasks part depends on API 5).
- **Queue position / "N before you" is not in the current representation**
  (`_case_view` carries no such field) — it is a computed add-on scoped to
  **API 1b**, not part of this endpoint. Shipped in PR #529.

### Serializer
Reuse `HearingSerializer` (it is already the party-safe shape used by
`CaseHearingsViewSet`). It exposes status, cause-list serial number (`sequence`)
and court — no staff-only fields leak because `allowed_actions` is omitted when
`access` is falsy.

### Permissions
No court-staff check. Any authenticated user; results are naturally limited to
their visible cases. New view is **not** `EmployeeOnlyMixin`.

### Tests
`hearings/tests/` — advocate sees hearings only for their cases; provisional/
released excluded; date range honoured; no `allowed_actions` in payload; empty
for a user with no cases.

### Dependencies / effort
Independent (works today for vakalatnama cases). Office cases flow in free once
API 6 updates `case_ids_visible_to`. **Small.**

---

## API 2 — Read-only cause list for advocates (`GET /courts/{id}/cause-list/`)

**Powers:** "View cause list" and "Download cause list" (`?format=pdf`).

### Current state
`HearingViewSet.list` (`views.py:178`) is the cause list but `require_staff`
gates it and `HearingSerializer`/`allowed_actions` can expose staff context. No
PDF variant for this board.

### Design
New public-board action, separate from the staff board so the two cannot drift
on access rules.

- Route on `CourtHearingsViewSet` (already `/courts/{id}/…`): add
  `@action(detail=True, url_path="cause-list")`. Add `"cause_list"` to its
  `employee_actions`? **No** — leave it open; instead require only that the court
  exists + caller is authenticated.
- Reuse `queries.board(court_id, {date})` for the row set and ordering (status
  then serial number) — the ordering logic is already correct.
- New `CauseListRowSerializer` (public shape): item no., parties, court,
  advocates, case number, hearing type, status. **Omit** anything staff-only
  (no `allowed_actions`, no internal reason codes/attendance).
- PDF: `?format=pdf` → render via `apps.pdf` (spec 0016) the same rows. Follow an
  existing PDF-generating endpoint for the service pattern.

### Permissions / audience (resolved)
**Any registered user** (litigants included). A cause list is a published court
document, so there is no per-case visibility filter — but strictly the public
column set. Because this opens what spec 0023 currently lists as **out of
scope** (§105, §1416: public cause-list publishing + the PDF), the cause-list
PR (#543) also **amends spec 0023** (cause-list JSON is now in scope; PDF stays
future) and **adds a row to the spec 0040 access table** so the access decision
lives in the specs, not only here.

### Dates (resolved)
**Any date** the court has hearings for is readable (past included); `date`
defaults to the business date. It is treated as a full historical/forward
board, not limited to today.

### Decision — full public board (resolved, JSON shipped in PR #543)
The cause list is the **full public board** for the date/court, not filtered to
the advocate's own matters (those are served by API 1, so a "mine-only" list
would duplicate it). No per-advocate filter is built. PDF (`?format=pdf`) is the
separate follow-up API 2b (needs a `apps.pdf` template; spec 0023 keeps the PDF
as future scope).

### Tests
Any registered user can read; payload has no staff-only keys; ordering matches
the staff board; `date` filter; unknown court → 404.

### Effort
JSON **small** and shipped (#543). PDF **medium** (API 2b — template authoring).

---

## API 3 — Court calendar read access for advocates

**Powers:** court sittings/slots and replacing the hardcoded clock.

### Current state
`CourtHearingsViewSet` (`views.py:488`): `calendar` and `entries` are in
`employee_actions`; **`business_date` is already open to parties**
(`views.py:576`, docstring: "parties read when to report"). So the "current
date" half already works for advocates today.

### Design — public variant (resolved, shipped in PR #530)
Add a **public variant** `GET /courts/{id}/calendar/public/` with a dedicated
`PublicCalendarDaySerializer` exposing only `date` and `sitting`. This is
chosen over un-gating the staff `GET /courts/{id}/calendar/`: the staff
`CalendarDaySerializer` exposes `capacity`/`listed`/`provisional`/`by_purpose`
— operational internals. A separate endpoint keeps those from leaking and
avoids conditional-field logic in one serializer. `business_date` needs no
change (already open to parties).

> **Correction:** there is **no per-day time-slot model** — a day is only
> sitting / not sitting. The court's single sitting time is already on the
> party-open `business-date` endpoint (`sitting_time`), so "slots/time" is met
> there, not on the calendar.

### Permissions
Authenticated users; court must exist. `business_date` needs no change.

### Tests
Advocate reads which days sit; capacity/load fields absent; `business_date`
unchanged for parties.

### Dependencies / effort
Independent. **Small.**

---

## API 4 — Virtual hearing link (`GET /hearings/{id}/join-link/`)

**Powers:** "Join a hearing".

### Current state (shipped read side in PR #548)
PR #548 adds the nullable `Hearing.video_link` (migration 0003) and the
read endpoint. **No code sets the field yet** — only tests do — so against real
data `join-link` returns `409 E10026` for every hearing until a **staff write
path** exists. That write path is tracked as a **separate follow-up**
([#555](https://github.com/pucardotorg/dristi-be/issues/555)); until it lands,
API 4 is effectively **blocked** in production even though the read side is
merged.

### Design — stored link on the hearing (resolved)
1. **Model/source:** a nullable `video_link` on `Hearing`, to be populated by
   court staff when a video hearing is listed/confirmed or started (the **write
   path**, #555 — not in #548). The endpoint serves *whatever link was stored*,
   so it works for both a per-hearing link and a per-court standing room, and
   **does not depend on the VC-provider choice**. The provider integration
   (who issues links, per hearing vs per court) stays a spec-0023 open question
   (§1401) and out of 0023's scope (§105, §1417); this endpoint only reads.
   - **`IN_PERSON` hearings** have no `video_link`, so they return the same
     `409 E10026` as a video hearing with no link set — there is nothing to
     join. (The FE keys "Join a hearing" off `mode`/`live`, not this endpoint.)
2. **Endpoint:** `@action(detail=True, url_path="join-link")` on
   `HearingViewSet` (single-hearing routes are already **not** gated —
   `retrieve` uses `permissions.visible_hearing`). Reuse
   `permissions.visible_hearing(user, pk)`: a party/advocate on the case, or
   court staff, gets the link; anyone else → `404` (existing idiom).
3. **Join semantics (resolved):** return the link for a hearing on the court's
   business date in status `SCHEDULED` or `IN_PROGRESS`, with `live: true` only
   when `IN_PROGRESS`. The FE's "Join a hearing" shows live ones; returning
   scheduled-today as well lets the UI offer "starts soon" without a second
   call. Past/future-dated or concluded hearings return `404` for the link.

### Errors
`E10026` "This hearing has no video link" (409) when an on-date hearing has no
`video_link` stored (shipped in #548). An `IN_PERSON` hearing hits the same
code.

### Tests
Party on case gets link; non-party → 404; video hearing without a stored link →
defined error; `live` true only for `IN_PROGRESS`; off-date hearing → 404.

### Dependencies / effort
Read side **small** and merged (#548). The **staff write path** that populates
`video_link` (#555) is required before API 4 returns a link for any real
hearing — treat API 4 as blocked on #555 in production. The VC-provider
integration that *issues* links is a further spec-0023 track.

---

## API 5 — Pending tasks (spec 0041)

**Powers:** the "Take action" panel, the task count badge, and the
Sign/Pay/File/Re-file/Respond/Mark-done/Archive buttons.

### Current state — the store is largely built in PR #468 (open/draft, not merged)
[PR #468](https://github.com/pucardotorg/dristi-be/pull/468) ("Pending tasks
for signing and payment", part of #449) implements spec 0041 rollout steps
0–3, 5, 6. It ships:

- `apps.workflows` store: `TaskDefinition`, `CaseTask`, `CaseTaskUser`,
  `TaskService` (open/complete/expire/archive/restore, all in the caller's
  transaction; signals on commit); errors `E08010`/`E08011`.
- `GET /tasks/` with filters `category`, `mine`, `task`, `status`, `case`,
  `overdue`, `ordering`; visibility `USERS_ONLY`/`SAME_SIDE` + `can_act`.
- `GET /tasks/counts/` (per `task_key` and per category).
- `POST /tasks/{id}/archive/` and `/restore/`.
- Wired to **two task types only**: the e-filing **Sign** task and the
  **Complete-payment** task, plus the signing SMS and account-linking so a
  signatory sees their task on sign-up.

So the **core store and the read/counts/archive surfaces of API 5 are done**
(pending merge). What remains is the delta below, tracked as sub-tickets 5.x.

### Gaps vs. issue #438's API 5 list

| Issue 438 asks | Status in #468 | Follow-up |
|---|---|---|
| `GET /tasks/` filters `category`, `mine` | ✅ done | — |
| `GET /tasks/` filter `office` | ❌ not built | **5.1** (needs API 6) |
| `GET /tasks/counts/` | ✅ done | — |
| `POST /tasks/{id}/archive/`, `/restore/` | ✅ done | — |
| `POST /tasks/{id}/complete/` | ⚠️ intentionally **not** a generic endpoint — the owning module completes the task (§20.1) | **5.2** (confirm design) |
| `POST /tasks/{id}/respond/` | ❌ not built | **5.3** |
| Task file uploads | ❌ not built | **5.4** |
| Task categories beyond Sign/Pay (File, Re-file, Respond, Others) | ❌ only Sign + Complete-payment produced | **5.5** (per owning module) |
| Advocate signing (slot) tasks | ❌ out of scope (step 4, blocked on 0021 §8) | **5.6** |

### Sub-tickets

- **5.0 — Merge the store (PR #468).** Land spec 0041 steps 0–3,5,6. Blocked on
  spec PR #427 and the D9/D11 spec edit (per the PR description). *Prereq for
  all of 5.x.*
- **5.1 — `office` filter on `GET /tasks/`.** The rule must respect `OFC-03`
  and `OFC-09` — it is **not** "the members' cases":
  - **for the advocate (senior):** tasks on the **advocate's own cases**
    (their vakalatnama cases plus the drafts they are on) whose task `users`
    include an office member. It never shows tasks on a member's own case that
    the advocate has no access to.
  - **for a member:** tasks on the cases shared **with them**.
  Add a test: *a member's own case does not appear in the senior's office
  view*. **Depends on API 6** (real office grants + the "own cases" set, 6.2).
  *Small.*
- **5.2 — Confirm the completion model.** #468 completes tasks inside the owning
  module, not via `/tasks/{id}/complete/`. Decide with the owner whether the
  advocate-home buttons (Sign/Pay/File/Respond/Mark done) are satisfied by
  routing to the module action (the FE's `link_to_workflow`) — likely **yes, no
  generic endpoint needed**. Output: a decision note, not necessarily code. *Small.*
- **5.3 — `POST /tasks/{id}/respond/`** (if 5.2 finds a generic respond is
  needed, e.g. for "Respond" tasks with no natural module page). Delegates to
  `TaskService`. *Small–Medium.*
- **5.4 — Task file uploads.** Attach a document (via `apps.files`, spec 0014)
  to a task's workflow step; serve it back on the task. *Medium.*
- **5.5 — Adopt the store in other modules.** Each produces its own task
  category on the shared store: scrutiny return → correct-defects (spec 0024),
  applications draft/sign/pay (spec 0033 #16.1), re-file, etc. One sub-ticket
  per module. *Medium each; several tickets.*
- **5.6 — Advocate signing (slot) tasks.** Step 4 of 0041 — one Sign task per
  advocate slot. **Blocked on 0021 §8 advocate signing**; the store already
  accommodates it (`ADVOCATE` slot kind), so no store change. *Medium.*

### Permissions
Caller sees tasks whose `users` include them or (same-side visibility) are on
their side of a visible case — already enforced in #468 via `visible_tasks`.
The `office=` filter (5.1) widens the visible-case set and depends on API 6.

### Dependencies / effort
Store is effectively done in #468. Remaining advocate-home work is the 5.x
deltas; **5.1 is the one that actually blocks the advocate "Take action"
office view** and it waits on API 6.

---

## API 6 — Office management (`GET /offices/me/members/`)

**Powers:** the People tab (members with role + the cases each can see), and the
`office=` filters on cases/tasks.

### Current state
`OfficeMembership` in `apps/applications/models.py:359` is an explicit
**PLACEHOLDER** (just `member` + `advocate` FKs, `is_active`): "The member works
for the advocate on every case the advocate holds". The real model from
`office-management-handover.md` (`OFC-*`) is **per-case** access with an
All-cases vs Specific-cases choice — the placeholder cannot express this. It
has **several readers** (not just one), each of which must be rewritten in 6.2:

| Reader | Surface it drives |
|---|---|
| `applications/ports.py` (`office_advocate_user_ids`, `case_access`) | application access |
| `applications/access.py` `circle_q` (line ~112) | application drafting circles |
| `cases/access.py` `case_ids_visible_to` (re-exported by `cases/selectors.py`) | hearings, orders (and `GET /hearings/mine/`) |
| `cases/access.py` `visible_case_ids(user, courts=False)` | **"Your cases"** (`GET /cases/`) — `OFC-07` needs office cases here |
| `payments/access.py` `involved_case_ids` | payments |

Since spec 0021 §13.4 (CS-5, CS-10), every cases rule lives in
`cases/access.py`: `filing_side`, `case_ids_visible_to` and
`visible_case_ids` (which `GET /cases/` uses, built on the other two).
`payments/access.py` `involved_case_ids` is still payments' own copy (PY-5).
Updating `filing_side` and `case_ids_visible_to` carries office cases into
"Your cases"; payments still needs its own change.

### Design (per `office-management-handover.md`, requirement ids `OFC-*`)
1. **Real model(s)** replacing the placeholder:
   - office membership: advocate ↔ member (role from the member's account:
     advocate/clerk, `OFC-02`/`OFC-12`);
   - access grant: `All cases` (every current + future case, `OFC-24`) or
     `Specific cases` (a fixed set, `OFC-25`); drafts included (`OFC-25a`).
   - Access is **immediate** (`OFC-07`) — no acceptance step in this version.
2. **Migrate** the placeholder → real model, and **rewrite every reader in the
   table above** so the wider system keeps working. The placeholder means "every
   case the advocate holds", so its existing rows map to an **`ALL`** grant in
   the migration. This is the risk area: the semantics change to per-grant.
3. **Keep a separate "own cases" set.** Once office grants are folded into
   `case_ids_visible_to`, that set includes cases the advocate holds **through
   someone else's office**. Two things must **not** read the visible set but a
   narrower *own cases* set (the advocate's active representations plus the
   drafts they are on):
   - the **`ALL` grant's `case_count`** (specs §API 6 — the advocate's own
     total, not everything they can see);
   - the **`OFC-04` share check** in 6.4 (`E13xxx`): an advocate may share only
     their own cases, never one they hold via another office. State this
     explicitly in 6.2 (provide the "own cases" selector) and 6.4 (use it).
4. **`GET /offices/me/members/`**: for the calling advocate, list members with
   role and the count/set of cases each can see (`OFC-12`). Likely an
   `OfficeViewSet` in `apps.applications` (or a new `offices` module).
5. (Out of this ticket's read scope but part of the feature: add/remove members,
   `OFC-01`.) Issue #438 names the read; add/remove is its own task.
6. Feeds API 1 and API 5: once grants are real, the readers above must include
   office-granted cases so "my hearings", "Your cases", payments and
   `tasks?office=` all include them.

### Permissions
Only an advocate reads their own office (`OFC-01`). A member sees only the cases
shared with them (`OFC-03`) — enforced wherever `case_ids_visible_to` is read.

### Tests
Members listed with correct role + case counts; All-cases vs Specific-cases
behaviour; drafts included; member's case visibility; ports migration keeps
existing access-control tests green.

### Sub-tickets

- **6.1 — Real office-access model + migration.** Replace the placeholder
  `OfficeMembership` with the `OFC-*` model: office membership (advocate ↔
  member, role from the member's account) + access grant (`All cases` `OFC-24`
  vs `Specific cases` `OFC-25`, drafts included `OFC-25a`, immediate `OFC-07`).
  Data migration from the placeholder. *Large.*
- **6.2 — Rewrite every reader + add an "own cases" selector.** Update all five
  readers (`applications/ports.py`, `applications/access.py` `circle_q`,
  `cases/access.py` `case_ids_visible_to` and `filing_side` (behind
  `visible_case_ids`), `payments/access.py` `involved_case_ids`) to the
  per-grant semantics, so existing access-control tests stay green and office
  cases flow into "my hearings", "Your cases", payments and task 5.1. Also add a
  distinct **own-cases** selector (active representations + own drafts) for the
  `ALL` `case_count` and the `OFC-04` share check, so a case held only via
  another office is never counted or re-shared. *Medium–Large; must ship with or
  right after 6.1.*
- **6.3 — `GET /offices/me/members/`.** For the calling advocate, list members
  with role and the cases each can see (`OFC-12`). New `OfficeViewSet`. *Small
  once 6.1/6.2 land.*
- **6.4 — Add/remove office members** (`OFC-01`, add flow §3, remove). Not
  strictly named by #438 (which asks for the read), but the People tab needs it.
  *Medium.*
- **6.5 — Member notifications** (`OFC-08`: SMS + in-app when added / given more
  cases) via `apps.notifications` + `apps.messaging`. *Small.*

### Dependencies / effort
Independent to build, but it **unblocks** the `office` scope in API 1 and task
5.1. Sequence: 6.1 → 6.2 (together) → 6.3 → 6.4/6.5. Track against
`office-management-handover.md` (`OFC-*`).

---

## Suggested sequencing

1. **API 3** (calendar read) and **API 1** (my hearings) — small, immediate value,
   reuse existing hearings code.
2. **API 2** (cause list + PDF) — medium.
3. **API 4** (join link) — small.
4. **API 6** (office management) — large; unblocks office scoping.
5. **API 5** (pending tasks, spec 0041) — large epic; phase 5a then 5b.

## Resolved decisions

- **API 2 — full public board.** The cause list is the court's published board
  for the date/court, not a per-advocate filter; the advocate's own matters are
  served by API 1. (See API 2.)
- **API 3 — public calendar variant.** Add `GET /courts/{id}/calendar/public/`
  with a trimmed serializer rather than un-gating the staff calendar, so
  capacity/load internals cannot leak. (See API 3.)
- **API 4 — stored `video_link` on the hearing; "join" for today's
  scheduled/in-progress hearings.** The endpoint serves whatever link staff
  stored, so it is independent of the VC-provider choice. The provider
  integration that *populates* the link stays a spec-0023 open question (§1401,
  §1417) and is a separate track, not a blocker for this read. (See API 4.)
- **API 5.2 — no generic `/complete/`.** Completion stays module-driven (spec
  0041 §20.1, PR #468); the FE uses the task `link` + `action_label`. `/respond/`
  (5.3) is deferred until a task type has no natural module page. (See API 5.)
- **API 6 — adopt `office-management-handover.md` v5 (2026-10-21), the latest.**
  Per-person membership (advocate ↔ member, role from the account) + one access
  grant per person: `ALL` (every current + future case incl. drafts,
  `OFC-24`/`OFC-25a`) or `SPECIFIC` (a fixed picked set, `OFC-25`); access
  immediate, no acceptance step (`OFC-07`); members see only shared cases
  (`OFC-03`). The ports rewrite (6.2) ships with the model (6.1) so current
  access-control tests stay green. (See API 6.)
