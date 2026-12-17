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
| Party visibility to cases | `cases.selectors.case_ids_visible_to`, `involved_case_ids` |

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
  view with queue position (`hearing_view` → `_case_view`). The FE can bucket by
  day; optionally add a lightweight `GET /hearings/mine/counts/?date_from=&date_to=`
  returning `{date: {hearings, tasks_due}}` (tasks part depends on API 5).

### Serializer
Reuse `HearingSerializer` (it is already the party-safe shape used by
`CaseHearingsViewSet`). Confirm it exposes status, cause-list serial number,
court, and queue position; it does — no staff-only fields leak because
`allowed_actions` is omitted when `access` is falsy.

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

### Permissions
Authenticated users. This is the *published* board (`CLS-*`), so no per-case
visibility filter — but strictly the public column set.

### Open question
Is the advocate cause list identical to the public board, or filtered to the
advocate's own matters when opened from "my" context? The issue says
"read-only cause list … public board without staff-only fields" → treat as the
**full public board**. Confirm with owner before building a "mine-only" filter.

### Tests
Non-staff can read; payload has no staff-only keys; ordering matches the staff
board; `?format=pdf` returns a PDF; unknown court → 404.

### Effort
**Medium** (PDF rendering is the bulk).

---

## API 3 — Court calendar read access for advocates

**Powers:** court sittings/slots and replacing the hardcoded clock.

### Current state
`CourtHearingsViewSet` (`views.py:488`): `calendar` and `entries` are in
`employee_actions`; **`business_date` is already open to parties**
(`views.py:576`, docstring: "parties read when to report"). So the "current
date" half already works for advocates today.

### Design
Open **read-only** sittings/slots to advocates. Two options from the issue:

1. **Open the existing `GET /courts/{id}/calendar/` to advocates** by removing
   `"calendar"` from `employee_actions` and returning a trimmed serializer for
   non-staff. Risk: `CalendarDaySerializer` carries capacity/load/per-purpose
   splits that may be staff-only.
2. **Add a public variant** `GET /courts/{id}/calendar/public/` that returns only
   sitting-day + slot/time info (no capacity/load internals).

**Recommendation:** option 2 — a dedicated `PublicCalendarDaySerializer`
(date, is_sitting, slots/time windows) keeps the staff calendar's internals from
leaking and avoids conditional-field logic in one serializer.

### Permissions
Authenticated users; court must exist. `business_date` needs no change.

### Tests
Advocate reads sitting days + slots; capacity/load fields absent; `business_date`
unchanged for parties.

### Dependencies / effort
Independent. **Small.**

---

## API 4 — Virtual hearing link (`GET /hearings/{id}/join-link/`)

**Powers:** "Join a hearing".

### Current state
**No video/join-link field exists** on `Hearing` (`hearings/models.py:215`) or
anywhere in the codebase. This needs a data source, not just an endpoint.

### Design (needs an owner decision on the link source)
1. **Model/source:** where does the VC link come from? Options:
   - a `video_link`/`vc_url` field on `Hearing` (or on the court for a
     per-court standing room), set when the hearing is listed/started; or
   - generated on demand from an external VC integration.
   This is the **key open question** — do not assume. Likely MVP: a nullable
   `video_link` on `Hearing`, populated by court staff at listing/start.
2. **Endpoint:** `@action(detail=True, url_path="join-link")` on
   `HearingViewSet` (the single-hearing routes are already **not** gated —
   `retrieve` uses `permissions.visible_hearing`). Reuse
   `permissions.visible_hearing(user, pk)`: a party/advocate on the case, or
   court staff, gets the link; anyone else → `404` (existing idiom).
3. Optionally restrict to hearings that are **live now** (status `IN_PROGRESS`)
   per the "live now" UI; otherwise return the link with the hearing's status so
   the FE decides.

### Errors
New code in domain `10` if a hearing has no link yet (e.g. `E10xxx` "no video
link for this hearing").

### Tests
Party on case gets link; non-party → 404; hearing without link → defined error;
(if gated) non-live hearing behaviour.

### Dependencies / effort
Blocked on the link-source decision. **Small** once decided (field + one action).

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
- **5.1 — `office` filter on `GET /tasks/`.** Add `office=<bool/advocate>` so an
  advocate sees tasks on their office members' cases. **Depends on API 6**
  (real office grants feeding `case_ids_visible_to`). *Small.*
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
All-cases vs Specific-cases choice — the placeholder cannot express this. Its
only reader is `applications/ports.py` (`office_advocate_user_ids`,
`case_access`).

### Design (per `office-management-handover.md`, requirement ids `OFC-*`)
1. **Real model(s)** replacing the placeholder:
   - office membership: advocate ↔ member (role from the member's account:
     advocate/clerk, `OFC-02`/`OFC-12`);
   - access grant: `All cases` (every current + future case, `OFC-24`) or
     `Specific cases` (a fixed set, `OFC-25`); drafts included (`OFC-25a`).
   - Access is **immediate** (`OFC-07`) — no acceptance step in this version.
2. **Migrate** the placeholder → real model, and **update
   `ports.case_access`/`office_advocate_user_ids`** (its only readers) so the
   wider system keeps working. This is the risk area: the placeholder's
   "all the advocate's cases" semantics change to per-grant.
3. **`GET /offices/me/members/`**: for the calling advocate, list members with
   role and the count/set of cases each can see (`OFC-12`). Likely an
   `OfficeViewSet` in `apps.applications` (or a new `offices` module).
4. (Out of this ticket's read scope but part of the feature: add/remove members,
   `OFC-01`.) Issue #438 names the read; add/remove is its own task.
5. Feeds API 1 and API 5: once grants are real, `case_ids_visible_to` /
   `involved_case_ids` must include office-granted cases so "my hearings" and
   `tasks?office=` include them.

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
- **6.2 — Rewrite the readers.** Update `applications/ports.py`
  (`office_advocate_user_ids`, `case_access`) and `cases.selectors`
  (`case_ids_visible_to` / `involved_case_ids`) to the per-grant semantics, so
  existing access-control tests stay green and office cases flow into API 1 and
  task 5.1. *Medium–Large; must ship with or right after 6.1.*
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
3. **API 4** (join link) — small, but **start with the owner decision** on the
   link source.
4. **API 6** (office management) — large; unblocks office scoping.
5. **API 5** (pending tasks, spec 0041) — large epic; phase 5a then 5b.

## Open questions for the owner (do not assume)

- **API 2:** full public board, or filtered to the advocate's own matters?
- **API 4:** where does the virtual-hearing link come from (field on hearing vs
  external VC integration)? Is "join" limited to live hearings?
- **API 3:** open the existing calendar endpoint vs add a public variant
  (plan recommends the public variant).
- **API 6:** confirm the model shape against the latest `OFC-*` version before
  migrating off the placeholder; sequence the ports rewrite to avoid breaking
  current access control.
