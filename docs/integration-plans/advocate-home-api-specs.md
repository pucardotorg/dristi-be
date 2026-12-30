# API Specs — Advocate home (issue #438)

**Issue:** [#438](https://github.com/pucardotorg/dristi-be/issues/438) ·
**Plan:** [`advocate-home-apis.md`](advocate-home-apis.md) ·
**Status:** Draft for review

Concrete request/response contracts for the new and changed endpoints. Field
names follow existing serializers (`apps.hearings.serializers`,
`apps.workflows.serializers`). Conventions:

- All success bodies are wrapped `{ "data": …, "meta": {…} }` by
  `api.renderers.MetaJSONRenderer`; lists are `{ "data": [...], "meta": {...} }`
  with pagination in `meta`. Examples below show the **inner** payload only.
- Errors use `E<domain:2><seq:3>` (`apps/api/errors.py`): hearings `10`,
  workflows `08`, cases `07`, applications `13`.
- Auth: a valid session for every endpoint. "Advocate-facing" reads strip
  staff-only fields (spec 0040).
- Dates `YYYY-MM-DD`; timestamps ISO-8601; ids are UUIDs.

---

## API 1 — My hearings

### `GET /api/v1/hearings/mine/`
All hearings across the caller's visible cases (vakalatnama + office). Drives the
day board and week strip.

**Query params**

| param | type | default | notes |
|---|---|---|---|
| `date_from` | date | today | inclusive |
| `date_to` | date | `date_from` | inclusive |
| `status` | csv | announced set | subset of `SCHEDULED,IN_PROGRESS,PASSED_OVER,COMPLETED` (uppercase `HearingStatus` values; there is no `concluded`) |
| `page`, `page_size` | int | — | `page_size` ≤ 100 |

Provisional/released hearings are never returned (`PUB-07`).

**200** — paginated (`{count, next, previous, results, meta}`) list of the
party-safe `HearingSerializer` shape (as `GET /cases/{id}/hearings/` already
returns it):

```json
{
  "id": "uuid",
  "court": "uuid",
  "hearing_date": "2026-12-18",
  "sequence": 7,
  "status": "SCHEDULED",
  "mode": "IN_PERSON",
  "purpose": { "code": "EVIDENCE", "label": "Evidence" },
  "case": {
    "id": "uuid", "display_number": "…", "title": "…",
    "stage": { "key": "…", "label": "…" },
    "days_since_filing": 42, "beyond_trial_target": false
  },
  "advocates": [ { "id": "uuid", "name": "…", "side": "COMPLAINANT" } ],
  "original_date": "2026-12-10"
}
```

`allowed_actions` is **omitted** (party context). `sequence` is the cause-list
serial number. No new error codes.

> **Correction:** the current hearing representation has **no** queue-position /
> "N ahead" field (`_case_view` / `CaseRefSerializer` do not carry one). "N
> before you" is scoped to **API 1b** (a computed field), not shipped with this
> endpoint. Implemented in PR #529.

### `GET /api/v1/hearings/mine/counts/` *(optional, for the week strip)*
Same query params. **200**:

```json
{ "2026-12-18": { "hearings": 2, "tasks_due": 1 }, "2026-12-19": { "hearings": 0, "tasks_due": 0 } }
```

`tasks_due` depends on item 5 (#517); ship hearings-only first, add the task
count once `/tasks/` counts-by-date exists.

---

## API 2 — Read-only cause list for advocates

### `GET /api/v1/courts/{court_id}/cause-list/`
The published board for a date, public column set only.

**Path:** `court_id` (UUID) · **Query:** `date` (date, default court business date),
`format=pdf` (optional).

**200 (JSON)** — wrapped `{data, meta}`, ordered by status then serial number
(as `CauseListRowSerializer` returns it):

```json
[
  {
    "item_no": 1,
    "case_number": "…",
    "parties": "A vs B",
    "court": "uuid",
    "advocates": [ { "id": "uuid", "name": "…", "side": "COMPLAINANT" } ],
    "hearing_type": { "code": "EVIDENCE", "label": "Evidence" },
    "status": "SCHEDULED"
  }
]
```

Audience: **any registered user** (published court board). `date` defaults to
the business date; any date is readable. No `allowed_actions`, attendance,
reason codes or other staff-only fields.

**200 (`?format=pdf`)** — `application/pdf` (rendered via `apps.pdf`, spec 0016).

**Errors:** `404 E00105` unknown/inactive court.

---

## API 3 — Court calendar read access for advocates

### `GET /api/v1/courts/{court_id}/calendar/public/`
Which days the court sits, for the date picker — **no capacity/load internals**
(those stay on the staff `GET /courts/{id}/calendar/`).

**Query:** `from` (date, default today), `to` (date, default +30d, max 92 days).

**200** (wrapped `{data, meta}`):

```json
[ { "date": "2026-12-18", "sitting": true } ]
```

> **Correction:** the calendar has **no per-day time-slot model** — a day is
> only sitting / not sitting. The court's single sitting time is already on the
> party-open `GET /courts/{id}/business-date/` (`sitting_time`), so "slots/time"
> is met there, not here. Implemented in PR #530.

### `GET /api/v1/courts/{court_id}/business-date/` *(already exists, already open to parties)*
No change. **200** (`BusinessDateSerializer`):
`{ "business_date": "2026-12-18", "timezone": "Asia/Kolkata", "sitting": true, "sitting_time": "10:30" }`.

**Errors:** `404 E00105` unknown court.

---

## API 4 — Virtual hearing link

> **Resolved:** the endpoint (read side, PR #548) serves a nullable
> `Hearing.video_link`. The **staff write path** that sets it is a separate
> follow-up ([#555](https://github.com/pucardotorg/dristi-be/issues/555)); until
> it lands, join-link returns `409 E10026` for every real hearing. The endpoint
> reads whatever link was stored, so it is independent of the VC-provider choice
> (that integration stays a spec-0023 open item, §1401/§1417).

### `GET /api/v1/hearings/{hearing_id}/join-link/`
The video link for a party/advocate on the case, or court staff. Returned only
for a hearing on the court's business date in status `SCHEDULED` or
`IN_PROGRESS`; `live` is true only when `IN_PROGRESS`. Off-date or ended → 404.
An `IN_PERSON` hearing has no link, so it returns `409 E10026` like any hearing
without one.

**200:**

```json
{ "hearing_id": "uuid", "status": "IN_PROGRESS", "video_link": "https://…", "live": true }
```

**Errors:**

| status | code | when |
|---|---|---|
| 404 | `E00105` | caller cannot see the hearing, or it is off-date / ended |
| 409 | `E10026` | hearing has no video link (not set yet, or `IN_PERSON`) |

---

## API 5 — Pending tasks (delta over PR #468 → tracked in #517)

The store, `GET /tasks/`, `GET /tasks/counts/`, `POST /tasks/{id}/archive/` and
`/restore/` are **built in PR #468**. Shapes below are the ones that endpoint
already returns, plus the remaining additions.

### `GET /api/v1/tasks/` *(built)*
**Query:** `category`, `task` (repeatable), `status` (default `OPEN`), `case`,
`overdue`, `mine`, `ordering` (`created_at|due_date`), **+ `office` (new, 5.1 —
needs #518)**.

**200** — paginated `TaskSerializer`:

```json
{
  "task_id": "uuid",
  "task_key": "sign_case",
  "name": "Sign case file for A vs B",
  "action_label": "Sign Document",
  "link": "…",
  "category": "SIGN",
  "status": "OPEN",
  "due_date": "2026-12-20",
  "overdue": false,
  "created_at": "2026-12-15T04:53:14Z",
  "reference": { "type": "signing_slot", "id": "uuid" },
  "slot_label": "Complainant 1",
  "can_act": true,
  "case": { "case_id": "uuid", "case_type": "…", "filing_number": "…", "case_number": null, "status": "…", "title": "…" }
}
```

### `GET /api/v1/tasks/counts/` *(built)*
**200:** `{ "by_task": { "sign_case": 2 }, "by_category": { "SIGN": 2, "PAY": 1 } }`

### `POST /api/v1/tasks/{id}/archive/` · `POST /api/v1/tasks/{id}/restore/` *(built)*
Request body: none. **200:** the `TaskSerializer` above.
**Errors:** `403 E08010` not a task user · `409 E08011` task not open/archived.

### New in #517

- **5.1 `office` filter** — as above; widens the visible-case set to office
  members' cases once #518 lands.
- **5.2** — no generic `POST /tasks/{id}/complete/`: completion stays
  module-driven (§20.1). The FE uses `link` to reach the module action.
- **5.3 `POST /api/v1/tasks/{id}/respond/`** *(only if 5.2 needs it)* — body is
  the task-type's response payload; **200** returns the task. Delegates to
  `TaskService`.
- **5.4 Task file upload**
  - `POST /api/v1/tasks/{id}/documents/` — `multipart/form-data`, field `file`
    (+ optional `document_type`). **201:** `{ "document_id": "uuid", "file_name": "…", "uploaded_at": "…" }`. Via `apps.files` (spec 0014).
  - `GET /api/v1/tasks/{id}/documents/` — list; `GET …/documents/{document_id}/` — download.

---

## API 6 — Office management (tracked in #518)

### `GET /api/v1/offices/me/members/`
The calling advocate's office: members with role and the cases each can see
(`OFC-12`). Only an advocate may call it (`OFC-01`).

**Query:** `search` (name/mobile), `ordering` (`name|cases`), `page`, `page_size`.

**200** — paginated:

```json
{
  "member_id": "uuid",
  "name": "…",
  "mobile": "9…",
  "designation": "CLERK",
  "access": "SPECIFIC",
  "case_count": 4,
  "all_cases": false
}
```

`access` is `ALL` (`OFC-24`, every current + future case incl. drafts) or
`SPECIFIC` (`OFC-25`). For `ALL`, `all_cases: true` and `case_count` is the
advocate's current total.

**Errors:** `403 E13xxx` *(new)* caller is not an advocate.

### Supporting endpoints (6.4) — needed by the People tab, add/remove members

- `POST /api/v1/offices/me/members/` — add people (`OFC-01`, `OFC-23` multiple
  at once). Body:

  ```json
  { "member_ids": ["uuid"], "access": "SPECIFIC", "case_ids": ["uuid"] }
  ```

  `access=ALL` ignores `case_ids`. Access is **immediate** (`OFC-07`). **201:** the member rows.
  Errors: `400 E13xxx` member not a registered advocate/clerk (`OFC-02`);
  `400 E13xxx` a case not shareable by this advocate (`OFC-04`).
- `PATCH /api/v1/offices/me/members/{member_id}/` — change a `SPECIFIC`
  member's case set.
- `DELETE /api/v1/offices/me/members/{member_id}/` — remove office access
  (`OFC`), no case-record change.

### Notifications (6.5)
On add / more-cases: SMS + in-app (`OFC-08`) via `apps.notifications` +
`apps.messaging`. No new endpoint.

### Data-model note (6.1 / 6.2)
These replace the placeholder `OfficeMembership`
(`src/apps/applications/models.py`). The per-grant model and the rewrite of
`applications/ports.py` + `cases.selectors.case_ids_visible_to` are prerequisites
and must keep the existing access-control tests green.

---

## Resolved decisions (carried from the plan)

1. **API 2 — full public board** for the date/court; no per-advocate filter
   (the advocate's own matters are served by API 1).
2. **API 4 — stored `video_link` on the hearing**, served for today's
   `SCHEDULED`/`IN_PROGRESS` hearings (`live` true only for `IN_PROGRESS`); the
   endpoint is independent of the VC-provider integration (spec-0023 track).
3. **API 3 — public variant** `GET /courts/{id}/calendar/public/` with a
   trimmed serializer; the staff calendar stays gated.
4. **API 5.2 — no generic `/complete/`**; completion is module-driven (0041
   §20.1). `/respond/` deferred until a task type needs it.
5. **API 6 — adopt `office-management-handover.md` v5 (2026-10-21):** one access
   grant per person, `ALL` (incl. future + drafts) or `SPECIFIC`; access
   immediate (`OFC-07`); members see only shared cases (`OFC-03`). The ports
   rewrite ships with the model so access-control tests stay green.
