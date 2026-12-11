# Court orders: frontend integration plan

**Status:** draft for review · **Date:** 2026-12-01

**Backend:** `dristi-be` `feat/court-order` at `0fac27e` (`src/apps/orders`, spec `0039-court-order.md`).
Sequence diagrams are in `docs/sequence-diagrams/0039-court-order/`.

**Changed since `1d3e1dd` (backend `0fac27e`, 2026-12-01):**

- **Order roles are court actions per courtroom (spec 0029).** Orders declares `orders.edit_text`,
  `orders.send_for_signing`, `orders.move_to_draft`, `orders.discard_draft`, `orders.fill_data`,
  `orders.mark_data_complete`, `orders.reopen_data` and `orders.sign`. Hearings declares
  `hearings.set_next`. `GET court-roles/me/` now lists them per courtroom, so B1 is solved for orders
  (§3.1). Reading orders means having the courtroom on one's staff list. Hearings' own endpoints still
  read Django groups.
- **Live view:** O3 accepts `If-None-Match`, sends `items` and `next_hearing` only when `data_version`
  moved, and O3 and O4 are each throttled per user (`429 E00110`) (§5.4).
- **Application action:** one `APPLICATION_ACTION` item replaces *Accept application*, *Reject
  application*, *Acceptance of bail* and *Dismiss application*. The `APPLICATION` preset takes no
  `action` (§6.2.3, §6.3, §6.4).
- **Catalogue *States*:** the Long pending register items are Kerala only. Elsewhere O29 leaves them
  out and O10 refuses them (`E14008`) (§6.2.3).
- **Editor markup:** the backend rewrites `b`, `i` and `div` to `strong`, `em` and `p`, so the frontend
  no longer has to (§5.5).
- **New blocker B15:** the order heading does not yet follow order-generation v8.17 `ORD-13` (the
  state's court heading, state-configuration §2) (§5.6).
- `orders/migrations/0001_initial.py` was rewritten in place again (B11).
- Frontend re-check against `dristi-fe-develop` `main` (`13dffefa`): corrected citations in S4, S10,
  S11 and §6.7, today's default tab and order type, and added what was missed (Long pending register,
  the decision panel's own sign and discard, the sample-template files).

**Changed after review (2026-11-30, backend `1d3e1dd`):**

- **E-sign return uses the existing `/esign/return` screen** (filing already uses it), branching on
  `entityType`. No new route, and `ESIGN_UI_REDIRECT_URL` stays as it is (§6.7, B7).
- **The return decides O20 vs O22 by comparing signed file ids**, so a reload or *Back* is safe (§6.7).
- **Live view:** O3 does not see status changes; `useOrder` also re-reads O2 (§5.4, new blocker B12).
- **New blockers:** B12 (O3 has no status), B13 (cause list rows carry no next hearing), B14 (no
  staff-readable case participants).
- **O35** `items/{item_id}/confirm/` added. O14 takes a `d-` version. `If-Match` is optional
  everywhere. O33 is paginated. PartyOrder and the bulk result shapes are defined.
- **Scope:** the case's other order views (S10) and the order entry points missed before. P1's
  lint-exception scope corrected.
- Error table: `E14028`, `E14029` added; hearing date errors are not all `409`.

**Changed since the 2026-11-26 draft (`1d3e1dd`):**

- **Shortcuts are now templates.** `/shortcuts/` is gone and `/templates/` replaces it. A template
  has a `case_type` (one case type, or `""` for every type) and read-only `screens`, which the
  server sets. `scope` is gone. The list filters by `screen` and `case_type` (§2.1 O30/O31, §6.2.2).
- **The order detail's `case` carries `case_type`**, which the screen passes when it lists templates.
- **Process items take the shape from spec 0028 #5.1.** Each process item has one `recipients`
  list with an entry per person. The flat `party_names` / `party_taking_steps` fields are removed
  and now refused. *Issue of warrants* gains `warrant_type`, `bond_amount` and `sureties`.
  *Issue of notice*'s `notice_type` is an `ENUM` whose only option is `DELAY_CONDONATION`.
  *Issue of miscellaneous process*'s `process_type` is now `process_type_detail` (§6.2.3.1).
- **A new field input, `INTEGER`**, takes a whole number from 1 to 9999.
- **Item errors can carry another module's code.** An entry in a `400 E14011` or `409 E14012`
  response, or in an item's `problems`, may now carry the processes module's code
  (`E12002`–`E12006`, `E12017`, `E12020`) instead of the orders code (§5.7).
- **`409 E14012` field paths** are `items[<position>].values.<key>`, or
  `items[<position>].values.recipients[<i>].<key>` (§5.7).

**Frontend:** `dristi-fe-develop` `apps/dristi-app`. Today the order screens run entirely on
browser storage: `lib/employee/pending-orders.ts`, `order-drafts.ts`, `order-signing.ts` and
`order-shortcuts.ts`. The last of these holds what the backend now calls *templates*.

This plan lists:

- every backend call the court order screens need;
- the screen, component and action that makes each call;
- how each response and error is handled;
- what must exist first, and the order of the PRs.

It follows the repo's data seam (`AGENTS.md`, `.agents/policies/data-seam.md`): screens never call
`api`, and everything goes through a repository in `lib/orders/data/`.

---

## 1. Scope

**In scope (screens):**

| # | Screen | Route | Main files |
| --- | --- | --- | --- |
| S1 | Today's hearings: Orders column, Next hearing column, bulk dialog, *Add text to N orders* | `/employee/hearings` | `hearings-screen.tsx`, `hearings-table.tsx`, `cause-list-bulk.tsx` |
| S2 | Order editor, hearing order | `/employee/hearings/[hearingId]/order` | `order-screen.tsx`, `order-door-screen.tsx`, `order-editor.tsx`, `order-items.tsx`, `order-item-fields.tsx`, `order-sections.tsx`, `order-case-panel.tsx`, `order-shortcuts-dialog.tsx` and `shortcuts-panel.tsx` (become the *Templates* dialog) |
| S3 | Order editor, cognizance order | `/employee/cognizance/[caseId]/order?act=` | `cognizance-order-screen.tsx`, `lib/employee/cognizance-order.ts` |
| S4 | Order editor, application order, and the quick order | `/employee/applications/[applicationId]/order`, decision panel | `application-order-screen.tsx`, `application-decision-panel.tsx`, `application-quick-order.tsx`, `application-outcome-dialog.tsx`, `lib/applications/lifecycle.ts` |
| S5 | Pending orders list, with bulk *Sign selected*, *Add order items* and the Roznama dialog | `/employee/pending-orders` | `pending-orders-screen.tsx`, `pending-orders-bulk.tsx`, `use-pending-orders.ts` |
| S6 | Opened pending order | `/employee/pending-orders/[orderKey]` | `pending-order-screen.tsx` |
| S7 | E-sign return (**exists**, filing only today): add the order branch | `/esign/return` | `app/esign/return/page.tsx`, `components/esign/esign-complete-screen.tsx`, `components/esign/post-provider-form.ts`, `lib/esign` (`getTransaction`) |
| S8 | Rail badge *Pending orders* | every employee screen | `employee-nav.tsx` |
| S9 | Case *Orders & Notifications* tab, and *View order* | `/employee/cases/[caseId]`, `/cases/[caseId]` | `case-orders.tsx`, `order-record-dialog.tsx`, `lib/cases/orders.ts` |
| S10 | The case's other order views, most reading `ordersFile()` today | `/employee/cases/[caseId]`, `/cases/[caseId]` | overview updates (`lib/cases/overview.ts`), timeline and BoTD (`case-timeline.tsx`), hearings register and dialog (`lib/cases/hearing-record.ts`, `hearings-register.tsx`, `case-hearings-dialog.tsx`), process status *View order* (`lib/cases/process-status.ts`, `case-process-status.tsx`), case file Orders (`lib/cases/case-file-digital.ts`), case peek *Order of the day* (`lib/cases/peek.ts`, a hard-coded fixture today), application record's linked order (`application-record-dialog.tsx`) |
| S11 | Other entry points into the editor | as listed | case header *Generate order* (`case-header-actions.tsx`; its `orderHref` comes from `app/employee/(court)/cases/[caseId]/page.tsx`: a hard-coded `/employee/hearings/h-241/order` today, or `/employee/cognizance/{id}/order` for a case not yet registered), `decide-applications/[id]/order` and `onboard-applications/[id]/order` (redirect to `applicationOrderHref`), `application-dialog.tsx`, `hearing-overview-dialog.tsx` (`NextDateField`), `hearing-overview-screen.tsx` (*View all orders*, hard-coded to `c-1001`), the case overview's demo task *Sign the order of the last hearing* (`case-overview.tsx`, hard-coded, links to Pending orders) |

**Out of scope:**

- **A-Diary (Kerala) screens:** O33 can list a day's entries, but editing the A-Diary text, the day lock and signing the day have no endpoint (`diary.set_entry_text` exists but nothing exposes it).
- **DSC and bulk signing:** not built on the backend.
- **The *Data flags* tab:** not built.
- **Hearing actions themselves** (start, end, pass over, the board): these belong to the 0023 hearings integration, which this plan depends on (§3).
- **`/employee/sign-orders`:** a demo with a hard-coded queue. Hide it in API mode (§6.10).
- **The editor's *Record statements* tab** (`order-editor.tsx`, `hearing-evidence.ts`): hearing evidence, not order data. It belongs to the evidence integration.
- **`/employee/configurations`** (creating, copying and deleting catalogue items): O29 is read only and the catalogue is seeded. Sandbox only.
- **Witness batta *Confirm paid*** (O34): no screen exists yet, on either side.

---

## 2. API reference used by this plan

All paths are under `/api/v1/` and go through `@/lib/api`. The proxy adds the trailing slash.

**Response shape.** Responses carry the `meta` envelope. Lists use DRF page-number pagination:
20 per page by default, with `page_size` up to 100.

**Errors** arrive as `{errors: [{code, message, field?, data?}]}`, and `ApiError` exposes `code`,
`codes`, `fieldErrors` and `fieldCodes`.

**Versions** are sent as `If-Match: "t-<text_version>"` or `"d-<data_version>"`. A wrong format, or
the wrong kind, is `400 E00001` on `If-Match`, and a stale version is `412 E14002`. The header is
**optional** everywhere: with none, no check runs. Only O4 (`t-`), O10 to O14 and O28 (`d-`) read it;
every other endpoint ignores it. Always send it where it is read.

**Throttling.** O3 and O4 are limited per user, by default to 120 requests a minute each
(`ORDERS_CHANGES_THROTTLE_RATE`, `ORDERS_TEXT_THROTTLE_RATE`), and answer `429 E00110` beyond that
(§5.3, §5.4).

### 2.1 Orders (`apps.orders`)

| # | Method | Path | Request | Success | Role needed in the order's courtroom (court actions: §3.1) |
| --- | --- | --- | --- | --- | --- |
| O1 | POST | `orders/` | `{hearing_id, order_type?}` **or** `{case_id, preset?, order_type?}` | `201` new / `200` the hearing's live order: **OrderDetail** | Order drafter |
| O2 | GET | `orders/{id}/` | – | `200` **OrderDetail** (staff) or **PartyOrder** (a party, signed orders only) | on the courtroom's staff list / party |
| O3 | GET | `orders/{id}/changes/?since={t}.{d}` | `If-None-Match` with the last `ETag` works instead of `since` | `304` (no change) or `200` **OrderChanges**, `ETag`. Throttled (`429 E00110`) | on the courtroom's staff list |
| O4 | PATCH | `orders/{id}/text/` | `If-Match: t-n`, `{text}` | `200` OrderDetail. Throttled (`429 E00110`) | Order drafter |
| O5 | PATCH | `orders/{id}/title/` | `{title}` (1 to 255 chars) | `200` OrderDetail | Order drafter or order data filler |
| O6 | PATCH | `orders/{id}/type/` | `{order_type, remove_linked_documents}` | `200` OrderDetail | Order drafter |
| O7 | POST | `orders/{id}/documents/` | `{document_id}` | `200` OrderDetail | Order drafter |
| O8 | DELETE | `orders/{id}/documents/{document_id}/` | – | `200` OrderDetail | Order drafter |
| O9 | POST | `orders/{id}/discard/` | – | `200` OrderDetail | Order drafter |
| O10 | POST | `orders/{id}/items/` | `If-Match: d-n`, `{item_type, target_id?, values}` | `201` **OrderItem** (not the whole order) | Order data filler |
| O11 | PATCH | `orders/{id}/items/{item_id}/` | `If-Match: d-n`, `{values}` | `200` OrderDetail | Order data filler |
| O12 | DELETE | `orders/{id}/items/{item_id}/` | `If-Match: d-n` | `200` OrderDetail | Order data filler |
| O13 | PUT | `orders/{id}/next-hearing/` | `If-Match: d-n`, `{state: LISTED, date, purpose}` or `{state: NOT_LISTED_AGAIN}` | `200` OrderDetail + `warnings[]` | Next hearing setter |
| O14 | PUT | `orders/{id}/diary-entry/` | `If-Match: d-n`, `{same_as_text, text}` | `200` OrderDetail (bumps `data_version`) | Order data filler (plus the order signer for a Gujarat Roznama after triggering) |
| O15 | POST | `orders/{id}/data/complete/` | – | `200` OrderDetail, `TRIGGERED` if already signed | Order data filler |
| O16 | POST | `orders/{id}/data/reopen/` | – | `200` OrderDetail | Order data filler |
| O17 | POST | `orders/{id}/send-for-signing/` | – | `200` OrderDetail | Order drafter |
| O18 | POST | `orders/{id}/move-to-draft/` | – | `200` OrderDetail | Order drafter |
| O19 | POST | `orders/{id}/sign/` | `{method: "AADHAAR_ESIGN"}` | `200` **EsignForm** | Order signer |
| O20 | POST | `orders/{id}/sign/confirm/` | `{transaction_id}` | `200` OrderDetail (`SIGNED` or `TRIGGERED`) | Order signer |
| O21 | POST | `orders/{id}/roznama/sign/` | `{method}` | `200` EsignForm | Order signer (Gujarat) |
| O22 | POST | `orders/{id}/roznama/sign/confirm/` | `{transaction_id}` | `200` OrderDetail | Order signer (Gujarat) |
| O23 | GET | `orders/pending/?court=&tab=&search=&page=&page_size=` | `tab`: `drafting`, `awaiting_signature`, `order_data` or `triggered`. Omit it for the viewer's default tab | `200` `{count, next, previous, results: [PendingRow], counts, tab}` | on the courtroom's staff list |
| O24 | GET | `orders/pending/counts/?court=` | – | `200` `{counts, badge}`; `badge` is `null` for someone with no move | on the courtroom's staff list |
| O25 | POST | `orders/bulk/items/` | `{order_ids, items: [{item_type, target_id?, values?}]}` | `200` `{done, skipped}` | Order data filler |
| O26 | POST | `orders/bulk/text/` | `{court, hearing_ids, text}` | `200` `{done, skipped}` | Order drafter |
| O27 | POST | `orders/bulk/next-hearing/` | `{court, hearing_ids, state, date?, purpose?}` | `200` `{done, skipped, warnings}` | Next hearing setter |
| O28 | PUT | `hearings/{hearing_id}/next-hearing/` | `If-Match: d-n` (optional), `{state, date?, purpose?}` | `200` OrderDetail + `warnings` (draft created if none) | Next hearing setter |
| O29 | GET | `order-items/?order=&search=&category=` | – | `200` `[CatalogueItem]` (no pagination) | on the order's courtroom's staff list; with no `order`, on any courtroom's staff list |
| O30 | GET / POST | `templates/?screen=ORDER_TEXT&case_type=&search=` | POST `{name, body, case_type?}` | `200` `[Template]` (the caller's own, by name, no pagination) / `201` **Template** | Order drafter (in any courtroom) |
| O31 | PATCH / DELETE | `templates/{id}/` | `{name?, body?, case_type?}` | `200` Template / `204` | Order drafter, and the template's owner only (anyone else gets `404 E00105`) |
| O32 | GET | `cases/{case_id}/orders/` | – | `200` `[CaseOrder]`, newest first | court staff: every order except discarded ones. Parties: signed orders only |
| O33 | GET | `diary-entries/?court=&date=&state_type=&page=` | – | `200` paginated `{count, next, previous, results: [DiaryEntryRow]}` | on the courtroom's staff list. Could feed the A-Diary screen's list; editing and signing the day have no API |
| O34 | POST | `orders/{id}/items/{item_id}/confirm-paid/` | – | `200` OrderDetail (staff) or PartyOrder | paying party (citizen side, later) |
| O35 | POST | `orders/{id}/items/{item_id}/confirm/` | – | `200` OrderDetail | Order data filler (`confirm_item`). Confirms an item a reading layer added. No such items exist yet, but an unconfirmed item blocks *Mark complete* (`confirmed`, `UNCONFIRMED`) |

**Response shapes** (map them to app types in `http.ts`, never pass them to screens):

**`OrderDetail`:**

- Identity and state: `id`, `status` (`DRAFT`, `SENT_FOR_SIGNING`, `SIGNED`, `TRIGGERED`, `DISCARDED`), `stages[]`, `whose_move`.
- `type{code, label, allows_linked_documents}`, `title`.
- `case{id, display_number, title, case_type, stage}`, and `hearing{id, date, sequence, purpose{code, label}}` or null. `case_type` (e.g. `CHEQUE_BOUNCE`) is what the screen sends as `case_type` to O30.
- `text` (sanitised HTML) and `rendered_html` (the page exactly as it will be signed).
- `items[{id, position, item_type{code, label}, target_id, values, source, confirmed, unconfirmed_fields, problems[{field, code, message}]}]`.
  - `problems[].field` is `values.<key>`, `values.recipients[<i>].<key>` (process items) or `confirmed`. Target checks are not in `problems`: they come only from O15 (`items[<position>].target_id`). `problems` is always `[]` once `data_complete`.
  - `source` is `PERSON`, `PRESET`, `BULK`, `READER` or `SYSTEM`. A `SYSTEM` item (*Scheduling* / *Rescheduling of hearing date*) cannot be edited or removed (`409 E14001`): hide its pencil and trash. `allowed_actions` is order-level and does not say so.
  - `problems[].code` is either an orders short code (`REQUIRED`, `INVALID`, `NOT_AN_OPTION`, `NOT_IN_CASE`, `NOT_ALLOWED`, `UNCONFIRMED`, and others) or the owning module's registered code (`E12002`–`E12006`, `E12017`, `E12020`, once `apps.processes` registers). Count them all for the *{n} mandatory to fill* badge, and show `message`.
- `next_hearing{state: UNSET | LISTED | NOT_LISTED_AGAIN, date, purpose{code, label}, entered_from: ORDER | CAUSE_LIST | ""}`.
- `attendance_complete` (null outside a hearing).
- `diary_entry{label, same_as_text, separate_allowed, text}`, and `roznama{status, number, signed_file_id}` or null.
- `linked_documents[{document_id, name}]`.
- `data_complete`, `number`, `order_date`, `signed_file_id`.
- `text_version`, `data_version`, `editing{user, at}` or null.
- `allowed_actions[]`, already filtered by the caller's court actions in the order's courtroom.

**`OrderChanges`:** always `text`, `rendered_html`, `text_version`, `data_version` and `editing`. `items` and
`next_hearing` come only when the order data changed since the client's `data_version`, or when the
client sent no versions. Keep the items you hold when they are absent.

**`PendingRow`:** `id` (always the order id), `kind` (`ORDER` or `ROZNAMA`), `type` (the order's own type, `null` when the state has one type; a Roznama row's `type` is `NORMAL`, so branch on `kind`), `title`, `case{id, display_number, title}`, `hearing{id, date, sequence}` (no purpose), `signature` (`NOT_SENT`, `AWAITING`, `SIGNED`), `order_data` (`NOT_COMPLETE`, `COMPLETE`), `stages[]`, `my_action` (`continue_drafting`, `sign`, `sign_roznama`, `fill_order_data` or null), `updated_at`.

**`CatalogueItem`:** `code`, `label`, `category` (may be `null`), `availability`, `target_type`, `field_schema{fields[{key, label, input, options?, master?, party_types?, mandatory}]}`, `suggested`, `available`, `unavailable_reason{code, message}` or null.

- `input` is one of `TEXT`, `DATE`, `AMOUNT`, `INTEGER` (new), `ENUM`, `MASTER`, `PARTY`, `PARTIES`, `HEARING_PURPOSE`, `RECORD` and `PROCESS_RECIPIENTS`.
- Items the case's state does not offer (`OrderItemType.states`; the Long pending register items are Kerala only) are not listed at all.
- `mandatory` is always true or false. A field that is mandatory only under a condition, such as a bailable warrant's `bond_amount`, is `mandatory: false`. The handler checks the condition at *Mark complete* (§6.2.3.1).

**`Template`:** `id`, `name`, `body` (sanitised HTML), `case_type` (`""` = every case type), `screens` (read only, always `["ORDER_TEXT"]` here).

**`EsignForm`:** `transaction_id`, `provider_transaction_id`, `expires_at`, `esign_url`, `form_method`, `form_fields{}`.

**`CaseOrder`:** `id`, `type`, `title`, `number`, `order_date`, `status` (staff: *Draft in progress*, *Pending signature* or *Published*), `business_of_the_day`, `signed_file_id`, `roznama_file_id`.

**`PartyOrder`** (O2 for a party, signed orders only): `id`, `type{code, label}`, `title`, `number`, `order_date`, `status` (a label), `signed_file_id`, `text`. It has **no `rendered_html`**, and O3 is `404` to a party.

**Bulk results differ by endpoint:**

- O25: `done` is a list of **order** ids; `skipped[]` is `{order_id, code, message}`.
- O26 / O27: `done` is a list of **hearing** ids; `skipped[]` is `{hearing_id, order_id: null, code, message}`. O27 also returns `warnings[{hearing_id, code, message}]`.

So `BulkResult` keeps the key it was given (`orderId` or `hearingId`); one mapper for all three is wrong.

**`allowed_actions` values:**

- Drafting: `edit_text`, `edit_title`, `change_type`, `link_document`, `set_next_hearing`, `send_for_signing`, `discard`, `move_to_draft`.
- Signing: `sign`, `sign_roznama`.
- Order data: `add_item`, `edit_item`, `remove_item`, `confirm_item`, `mark_complete`, `reopen`, `edit_diary_entry`.

### 2.2 Other modules the order screens call

| # | Method | Path | Used for |
| --- | --- | --- | --- |
| H1 | GET | `hearings/?court=&date=` | Today's board. Each row has `order_id`, `started_at` and `allowed_actions` (0023 integration) |
| H2 | GET | `hearings/current/?court=` | *Next case* on S2 |
| H3 | PUT | `hearings/{id}/attendance/` | Attendance on S2 (the `ORDER_DATA_FILLER` group, not a court action: B1) |
| H4 | GET | `courts/{court_id}/calendar/?from=&to=` | Next hearing date picker |
| H5 | GET | `hearing-purposes/` | Purpose dropdown |
| H6 | POST | `hearings/bulk-action/` | *End hearing* / *Pass over* in the S1 bulk dialog |
| E1 | GET | `esign/transactions/{transaction_id}/` | S7: outcome after the provider redirect: `status`, `entity_type`, `entity_id`, `source_file_id`, `signed_file_id`, `failure_code`, `failure_message`. Already called by `lib/esign` (`getTransaction`) |
| C1 | GET | `cases/{case_id}/documents/` | S2 side panel *Case file* and *Link*. **Owner only today** (§3, B3). O7's `document_id` is C1's `case_document_id` |
| U1 | GET | `users/me/` | The signed-in user's `id`, to tell "someone else is typing" from your own save |

---

## 3. Prerequisites and blockers

None of the order screens can work in API mode until these are settled. Each one names the PR
that is blocked.

| ID | What | Why | Owner | Blocks |
| --- | --- | --- | --- | --- |
| B1 | **Order roles per courtroom. Solved for orders** (§3.1). `GET court-roles/me/` (spec 0029 #9.2) returns the caller's establishments and courtrooms, and each courtroom's `actions` now carry the order actions the caller holds there (`orders.*`, `hearings.set_next`). Courtroom `id` is the `court` the order endpoints take, and orders checks the same actions at the order's courtroom (`apps/orders/court_actions.py`, `permissions.py`). Hearings' own endpoints (attendance, start, end, pass over, reorder) check court actions at the hearing's courtroom too (`hearings.*`, `apps/hearings/court_actions.py`) | Every list takes `court`, and choices made before an order exists need the actions (§3.1) | Done | Nothing. Give staff the `HEARING_CONTROLLER` role (or a state's equivalent) at their courtroom for the board |
| B2 | **0023 hearings integration on the frontend.** The hearings backend is done. The frontend integration starts shortly, and until it lands the board, `started_at`, `order_id`, attendance, calendar, purposes and Next case stay on sandbox data (`hearing-session.ts`) | Hearing orders are keyed by real hearing UUIDs, so S1, S2 and the hearing parts of P4 and P6 must run on the real board | Frontend (in progress) | P4, P6 (hearing parts). Plan those PRs after, or alongside, the hearings integration |
| B3 | **Case file for court staff.** `GET cases/{id}/documents/` serves the case's filer only (`services.get_case`) | S2 *Case file* tab and *Link* need the document ids that O7 accepts | Backend | linking documents (P4). Until then the side panel shows "not connected yet" |
| B4 | **Downloading a signed order PDF.** No endpoint serves `signed_file_id` or `roznama_file_id` (`apps.files` has no URLs). Proposed: `GET orders/{id}/pdf/` (signed order) and `GET orders/{id}/roznama/pdf/`, with the same visibility as O2 | S9 *View order* / *Download*, and the S6 signed view | Backend | P8 |
| B5 | **Order types the case's state offers.** O2 gives the current `type` but not the choices. Proposed: add `offered_types[{code, label, allows_linked_documents}]` to OrderDetail | The *Type* control (Gujarat: Order/Roznama, Punjab & Haryana: Order/Zimni) | Backend (small) | type change (P4). Interim: map from `lib/court/profiles.ts`, marked temporary |
| B6 | **`editing.user` is a bare user id.** Proposed: `{id, name}` | "Being typed by {name}" on the live view | Backend (small) | P5 copy only |
| B7 | **`ESIGN_UI_REDIRECT_URL`** (default `""`) must point at the frontend's existing `/esign/return`, e.g. `https://<host>/esign/return`. It is one URL for every module, so it must **not** move to an order-only route: filing e-sign uses the same screen | Without it the provider callback renders a bare page | DevOps / backend config | P7 |
| B8 | **Cause list order stage.** H1 rows carry `order_id` but not the order's stage. `selectors.order_status_for_hearings` exists but no endpoint exposes it, and 0023's `has_order` filter takes only `NONE` | Orders column glyph (Draft / Recorded) and its filter | Backend | P6 glyph accuracy. Interim: `order_id` null = none, non-null = draft |
| B9 | **Modules that are not built:** applications (pending applications on a hearing order, the *Application action* item's outcome questions, onboarding, `delay_application_id`), A-Diary, DSC, pending tasks (logged only) | Application decisions and the cognizance delay item have no backend source | Backend roadmap | parts of P4 and P9, which stay on sandbox data and show "not connected yet" |
| B10 | **Process masters and recipient destinations (`apps.processes`, spec 0028, not merged).** These have no endpoint yet: the channel list per process type (`GET process-types/`), the police-station master (`GET police-stations/?state=&search=`), the `process_types` master behind *Issue of miscellaneous process*, and a court-staff source for each case participant's address ids. Until the module registers its handler, a placeholder in `apps.orders` checks only the shape, that each recipient is in the case, and that each has a channel at completion. It gives no channel, address or police-station defaults | The recipients editor (§6.2.3.1) needs the real codes and ids. The backend accepts any channel or station string today, so wrong codes are found only when the processes module lands | Backend | Process items in P5. Interim: the frontend's channel list, mapped to the 0028 codes (§6.2.3.1), and its dummy masters, marked temporary |
| B11 | **Staging data for orders.** `1d3e1dd` rewrote `orders/migrations/0001_initial.py` in place (`OrderShortcut` became `TextTemplate`; there is no rename operation), so a database already at `0001` never gets the new table. Re-seeding never overwrites an existing item's `field_schema` (spec #3.11). `0fac27e` rewrote it in place again (`OrderItemType.states`, and a dependency on `organizations` `0003_court_roles`) and changed the seed: the four application items are withdrawn, `APPLICATION_ACTION` is added, and the Long pending register items carry `states = ["KL"]`. Seeding is insert-only, so it neither removes the withdrawn rows nor sets `states` on existing ones. A database migrated or seeded before `0fac27e` needs its orders tables rebuilt, then a fresh seed | Otherwise the catalogue still serves `party_names` / `party_taking_steps`, which the API now refuses, offers the four withdrawn application items, and offers the Long pending register items outside Kerala | DevOps / backend | P5 testing on staging |
| B12 | **O3 does not report status changes.** The ETag and `since` cover only `text_version.data_version` (`services/live.py`), and `OrderChanges` has no `status`, `allowed_actions`, `data_complete`, `title`, `type` or `diary_entry`. Send, move back, sign, trigger, discard, title, links and attendance bump neither version, so other viewers get `304`, keep stale controls and learn of it only through `E14001`. Proposed: put `status` (or an action version) in the ETag and add `status` and `allowed_actions` to `OrderChanges` | Live view (§5.4) | Backend (small) | P4 accuracy. Interim: §5.4 re-reads O2 |
| B13 | **Cause list rows carry no next hearing.** H1 rows have `order_id` but not the order's `next_hearing`; only the hearing detail has a `next_hearing`, and that is the case's listing, not the draft's value | S1's Next hearing column shows the current value, and its *set / not set* filter needs it | Backend (small) | P6. Interim: one O2 per row with an `order_id` (at most a day's board) |
| B14 | **No staff-readable case participants.** `cases/{id}/participants/` and `cases/{id}/` serve the filer only (`cases/views.py`). Default recipients come back as bare `recipient_id`s with no names, and the attendance roll covers hearing orders only and leaves out witnesses | `PARTY` / `PARTIES` fields and the recipients editor (§6.2.3.1) need each participant's id, name and role, witnesses included | Backend | Process and party fields in P5. Interim: names from the hearing roll where there is one; otherwise "not connected yet" |
| B15 | **The order heading does not follow `ORD-13` yet** (order-generation v8.17, 2026-11-30). The PRD wants the state's court heading from state-configuration §2, which each state can change without a system change: Kerala *Before the [court name]*, Gujarat *Before the [courtroom], [court establishment]*, Punjab & Haryana *In the court of [magistrate name], [designation], [place]*. The backend prints the courtroom's stored name above the type's heading (*Order*, or *Roznama* for a Gujarat Roznama-type order) (`rendering.py` `page_facts`), with no state wording and no setting. The spec (synced to v8.16) does not list it | The heading is part of the page the frontend shows (§5.6) and of the PDF that is signed, which can never change afterwards. Every order signed before this lands carries the courtroom name only, in all three states | Backend: a configurable heading per state, filled from the courtroom, establishment, signer and place | Production signing (P7). Nothing in the frontend: keep showing the backend's page and never compose the heading locally, so the fix appears without a frontend change |

### 3.1 B1 in detail: what `GET court-roles/me/` gives

Response (`200`, any signed-in account; `{"establishments": []}` for someone with no court access):

```json
{
  "establishments": [
    {
      "id": "…", "name": "Ernakulam NI Court",
      "actions": ["scrutiny.forward", "registration.register"],
      "courtrooms": [
        { "id": "…", "name": "Court 1",
          "roles": [{ "code": "ORDER_DRAFTER", "name": "Order drafter" }],
          "actions": ["orders.discard_draft", "orders.edit_text", "orders.move_to_draft", "orders.send_for_signing"] }
      ]
    }
  ]
}
```

- `actions` entries are action codes, or `{action, scopes}` for a scoped action. Branch on actions only. `roles` are display labels that each court names (`RLE-08`), so never branch on them.
- A courtroom is listed when the user is on its staff list (*Organizations › Courtroom staff*, `REG-35`), with or without a role there. A role can be assigned at a courtroom only when that courtroom is on the list, and it applies in no other courtroom (`RLE-02b`).
- There is no state code in the response. The deployment's state stays where the frontend reads it today (`lib/court/profiles.ts`).

**The actions each endpoint checks** at the order's courtroom (`apps/orders/court_actions.py`;
`hearings.set_next` is declared in `apps/hearings/court_actions.py`):

| PRD role | Court action | Endpoints |
| --- | --- | --- |
| Order drafter | `orders.edit_text` | O1, O4, O6, O7, O8, O26. O30 and O31 need it in any courtroom |
| Order drafter | `orders.send_for_signing` | O17 |
| Order drafter | `orders.move_to_draft` | O18 |
| Order drafter | `orders.discard_draft` | O9 |
| Order data filler | `orders.fill_data` | O10, O11, O12, O14, O25, O35 |
| Order data filler | `orders.mark_data_complete` | O15 |
| Order data filler | `orders.reopen_data` | O16 |
| Drafter or data filler | `orders.edit_text` or `orders.fill_data` | O5 |
| Next hearing setter | `hearings.set_next` | O13, O27, O28 |
| Order signer | `orders.sign` | O19 to O22, and O14 on a triggered Gujarat order (its Roznama) |
| Reading | none: the courtroom on the staff list | O2, O3, O23, O24, O32, O33. O29 with `order`: as O2; without: any courtroom on the list. Not on the list: `404 E00105` for an order, `403 E14019` for a list (§5.7) |

`403 E14019` names the PRD role (*"You need the order drafter role in this courtroom to do this."*).

**What it solves for orders:**

| Need | Solved? | How |
| --- | --- | --- |
| The `court` id for O23, O24, O26, O27, O33 and the board | Yes | `establishments[].courtrooms[].id` |
| A courtroom picker when someone works in several | Yes | The same list |
| *Is this person an order drafter / data filler / next hearing setter / signer here?* | Yes | The courtroom's `actions`, by the table above |
| Hearing roles (start, end, pass over, attendance) | Yes | Court actions `hearings.start`, `.pass_over`, `.end`, `.reorder`, `.set_next` and `.mark_attendance`, held per courtroom (spec 0029) |

**Staging test users** need, per courtroom: the courtroom on their staff list and a court role there
holding the order and hearing actions (the state's titles, seeded from `data/seed/<state>/court_roles.toml`,
for example Kerala's Bench clerk / Reader). An order data filler without `hearings.mark_attendance`
cannot mark the attendance an order needs before it is sent (`E14007`).

**What the frontend does:**

- Take the courtroom from `court-roles/me/`. With one courtroom, use it. With several, offer a choice and remember it per user (a convenience, in `localStorage`).
- Gate choices made before an order exists on the courtroom's `actions`:
  - *Order* on the board: open an existing order for anyone on the list; create one (O1) only with `orders.edit_text`.
  - *Add text to N orders* and the Templates dialog: `orders.edit_text` (templates: in any courtroom).
  - The Next hearing column and the bulk next hearing: `hearings.set_next`.
  - *Add order items*: `orders.fill_data`.
- Gate controls on an open order from `allowed_actions` (§5.2).
- Pending orders: let the backend pick the default tab (omit `tab`) and show the badge from O24.
- Hearing rows (H1) carry `allowed_actions` from the hearing groups and the hearing's status (`start`, `pass_over`, `end`, `reschedule`, `cancel`, `mark_attendance`). Use them for the hearing controls only.
- Still handle `403 E14019` everywhere: an assignment can change while a page is open. Refetch `court-roles/me/` after one, and on focus.

---

## 4. Data layer

### 4.1 Where it goes

1. **P1, data move (its own PR, merged first).** The order records live in old browser-storage
   stores under `lib/employee/`. The repo's rules require moving them behind a contract before any
   integration work, in a PR of its own that uses the data-move template.
   - Create a new feature, `lib/orders/`, with `npm run new:data -- orders`.
   - Move these records behind `OrdersRepository`:
     - the pending order list (`pending-orders.ts`)
     - drafts (`order-drafts.ts`)
     - signing marks (`order-signing.ts`)
     - shortcuts (`order-shortcuts.ts`), which become **templates** with an optional case type
   - Keep the stores' public API so screens don't change, but read and write through
     `getRepository()`. This adds loading, load-failed and save-failed states.
   - Take `order-shortcuts.ts` off the ESLint exception list. It is the only one of the four on it:
     `pending-orders.ts`, `order-drafts.ts` and `order-signing.ts` write through
     `lib/employee/browser-record.ts`, which is on the list and is shared with `hearing-session.ts`
     and `hearing-evidence.ts`. Stop the three order stores importing it; `browser-record.ts`
     stays on the list until the hearings integration moves its other users.
   - Two more order stores belong here: `next-hearing-entry.ts` (on the list; retired in API mode,
     §6.10) and `lib/applications/store.ts` (written by `application-order-triggers.tsx`, sandbox only).
   - Tooling: `npm run new:data -- --move` refuses a folder that is not on the base branch, so
     create `lib/orders/` with `npm run new:data -- orders` and fill in the data-move PR template
     (`.github/PULL_REQUEST_TEMPLATE/data-move.md`) by hand. `check:data-moves` groups old stores
     by `lib/<feature>`, so `lib/employee` keeps its "no new fields" freeze after P1.
   - The sandbox (`data/indexeddb.ts`) keeps today's behaviour.
2. **P2 onward, engineering adds `http.ts` methods**, one PR per screen group (§8). Screens don't
   change in those PRs except to handle new states and errors.

`lib/orders/README.md` must list the features it reads from: `employee` (hearings board, seats),
`cases` (case header, documents) and `court` (state profile).

### 4.2 App types (`lib/orders/types.ts`)

The app's own shapes come first. `http.ts` maps backend fields to them.

**Ids:**

```ts
type OrderId = string; // backend UUID; replaces today's composite keys
```

**Lifecycle and stages:**

```ts
type OrderStatus = "draft" | "sent-for-signing" | "signed" | "triggered" | "discarded";
type OrderStage = "drafting" | "awaiting-signature" | "workflow-to-fill" | "triggered"; // existing ids
type OrderAction =
  | "edit-text" | "edit-title" | "change-type" | "link-document" | "set-next-hearing"
  | "send-for-signing" | "discard" | "move-to-draft" | "sign" | "sign-roznama"
  | "add-item" | "edit-item" | "remove-item" | "confirm-item" | "mark-complete" | "reopen" | "edit-diary-entry";
```

**The order:**

```ts
type Order = {
  id: OrderId; status: OrderStatus; stages: OrderStage[]; whoseMove: string;
  type: { code: string; label: string; allowsLinks: boolean };
  offeredTypes?: { code: string; label: string; allowsLinks: boolean }[]; // B5
  title: string;
  caseRef: { id: string; number: string; title: string; caseType: string; stage?: { key: string; label: string } };
  hearing: { id: string; date: string; item: number; purpose: { code: string; label: string } } | null;
  textHtml: string; pageHtml: string; textVersion: number; dataVersion: number;
  items: OrderItem[]; nextHearing: NextHearing; attendanceComplete: boolean | null;
  diaryEntry: { label: string; sameAsText: boolean; separateAllowed: boolean; text: string };
  roznama: { status: "awaiting-signature" | "signed"; number: string; signedFileId: string } | null;
  links: { documentId: string; name: string }[];
  dataComplete: boolean; number: string; orderDate: string | null; signedFileId: string;
  editing: { userId: string; name?: string; at: string } | null;
  actions: OrderAction[];
};
```

**Templates** (they replace `OrderShortcut`):

```ts
type Template = {
  id: string;
  name: string;      // ^[a-z0-9][a-z0-9-]*$, unique per owner ignoring case
  html: string;      // body
  caseType: string;  // "" = every case type
};
```

The backend has no plain-text field. Derive today's `text` (list and search) from `html`
in the mapper. `screens` stays in `http.ts`: it is always `["ORDER_TEXT"]` and nobody can
change it.

**Process recipients** (one entry per person; see §6.2.3.1):

```ts
type ProcessRecipient = {
  recipientId: string;               // case participant id
  recipientType: "ACCUSED" | "ACCUSED_PERSON_IN_CHARGE" | "WITNESS" | "COMPLAINANT" | null;
  partyTakingSteps: "COMPLAINANT" | "ACCUSED" | null;
  channels: string[];                // 0028 channel codes: SMS, EMAIL, RPAD, EPOST, POLICE_RPAD, POLICE_NSTEP, POLICE_ICOPS, BY_HAND
  addresses: string[];               // address ids from the person's record
  newDestinations: { kind: string; value: string }[];
  policeStation: string | null;      // one per recipient
};
```

**The rest:** `OrderItem`, `CatalogueItem`, `NextHearing`, `PendingOrderRow`, `PendingCounts`,
`CaseOrderRow`, `EsignForm` and `BulkResult` follow §2's shapes. `OrderItem.problems` keeps
`code` as a string, because it can be an orders short code or another module's `E12xxx`.

Stage ids map one to one:

| Backend stage | Frontend stage id |
| --- | --- |
| `DRAFTING` | `drafting` |
| `AWAITING_SIGNATURE` | `awaiting-signature` |
| `ORDER_DATA_TO_FILL` | `workflow-to-fill` |
| `TRIGGERED` | `triggered` |

Tab ids map one to one too:

| Backend tab | Frontend tab id |
| --- | --- |
| `drafting` | `drafting` |
| `awaiting_signature` | `awaiting-signature` |
| `order_data` | `workflow-to-fill` |
| `triggered` | `triggered` |

The frontend's *All* tab has no backend equivalent. Drop it in API mode, or hide it when the
contract says unsupported.

### 4.3 Contract (`lib/orders/data/repository.ts`)

| Method | Returns | Endpoint |
| --- | --- | --- |
| `openHearingOrder(hearingId, orderType?)` | `{order, created}` | O1 (hearing) |
| `createCaseOrder({caseId, preset?, orderType?})` | `Order` | O1 (case) |
| `getOrder(id)` | `Order` | O2 |
| `pollOrder(id, since: {text, data})` | `OrderChanges \| null` (`null` = 304) | O3 |
| `saveText(id, html, textVersion)` | `Order` | O4 |
| `setTitle(id, title)` | `Order` | O5 |
| `changeType(id, code, removeLinks)` | `Order` | O6 |
| `linkDocument(id, documentId)` / `unlinkDocument(id, documentId)` | `Order` | O7 / O8 |
| `discard(id)` | `Order` | O9 |
| `addItem(id, input, dataVersion)` | `OrderItem` | O10 |
| `updateItem(id, itemId, values, dataVersion)` / `removeItem(id, itemId, dataVersion)` | `Order` | O11 / O12 |
| `confirmItem(id, itemId)` | `Order` | O35 |
| `setNextHearing(id, value, dataVersion)` | `{order, warnings}` | O13 |
| `setNextHearingFromCauseList(hearingId, value, dataVersion?)` | `{order, warnings}` | O28 |
| `setDiaryEntry(id, {sameAsText, text}, dataVersion)` | `Order` | O14 |
| `markDataComplete(id)` / `reopenData(id)` | `Order` | O15 / O16 |
| `sendForSigning(id)` / `moveToDraft(id)` | `Order` | O17 / O18 |
| `startSigning(id)` / `confirmSigning(id, transactionId)` | `EsignForm` / `Order` | O19 / O20 |
| `startRoznamaSigning(id)` / `confirmRoznamaSigning(id, transactionId)` | `EsignForm` / `Order` | O21 / O22 |
| `listPending({court, tab?, search?, page?})` | `{rows, total, counts, tab}` | O23 |
| `pendingCounts(court)` | `{counts, badge}` | O24 |
| `bulkAddItems(orderIds, items)` / `bulkAppendText(court, hearingIds, html)` / `bulkSetNextHearing(court, hearingIds, value)` | `BulkResult` | O25 / O26 / O27 |
| `catalogue({orderId?, search?, category?})` | `CatalogueItem[]` | O29 |
| `listTemplates({caseType?, search?})` / `createTemplate({name, html, caseType})` / `updateTemplate(id, {name?, html?, caseType?})` / `deleteTemplate(id)` | `Template[]` / `Template` / `Template` / `void` | O30 / O31. `http.ts` always sends `screen=ORDER_TEXT` |
| `listCaseOrders(caseId)` | `CaseOrderRow[]` | O32 |
| `orderPdf(id, which: "order" \| "roznama")` | `Blob` | B4 (not connected until built) |

Three methods are not orders data: `courtrooms()` (B1, `GET court-roles/me/`, with each courtroom's `actions`) belongs to `employee` or `auth`,
`caseDocuments(caseId)` (C1, B3) and `caseParticipants(caseId)` (B14) belong to `cases`. Each lives in its own
feature's contract. The signing outcome (E1) is **not** an orders method: reuse `lib/esign`'s
`getTransaction`, which already returns `status`, `entityType`, `entityId`, `sourceFileId` and
`signedFileId`.

### 4.4 Hooks and store

- **`useOrder(orderId)`** (new, `lib/orders/use-order.ts`) owns one open order:
  - Loads with `getOrder`, then polls with `pollOrder` every **2 s** while the tab is visible. The backend default is `orders.live_poll_seconds = 2`; pause it on `document.hidden`.
  - Applies `OrderChanges` only when the versions advance. It keeps the items and next hearing it holds
    when the response leaves them out (they come only when `data_version` moved).
  - Backs off on `429 E00110` (§5.4).
  - Also re-reads the whole order with `getOrder` every ~10 s while visible, and on focus, because O3
    misses status, title, link and attendance changes (B12). Drop this once B12 lands.
  - Keeps `textVersion` and `dataVersion` for `If-Match`.
  - Exposes the mutations below, each replacing the order with the response.
- **`usePendingOrders(court, tab, search, page)`** replaces the current store-backed hook for the list.
- **`usePendingCounts(court)`** serves the rail badge. Refetch it on focus and after any lifecycle mutation.
- **Templates** keep the shortcuts' small store, which becomes a client of the repository. It is keyed by the open order's `caseRef.caseType`.

Other tabs see changes through polling, not storage events.

---

## 5. Cross-cutting rules

### 5.1 Orders are identified by backend id

Today's composite keys (`hearingId`, `cognizance:<case>:<act>`, `application:<id>#n`) go away in
API mode.

- `PendingRow.id` is the order id, including Roznama rows.
- `/employee/pending-orders/[orderKey]` takes the order id.
- An outside-hearing order needs a stable URL: **O1 with `case_id` creates a new draft every time**, so it must never run on page load. See §6.3.

### 5.2 Gating comes from `allowed_actions`

Show, enable or hide each control from `order.actions`, not from `seat-roles.ts`. The backend has
already intersected status and roles.

| Control | Shown when `actions` has |
| --- | --- |
| Editor text editable | `edit-text` |
| *Send for signing* | `send-for-signing` |
| *Discard draft* | `discard` |
| *Move back to draft* | `move-to-draft` |
| Title input | `edit-title` |
| *Type* control | `change-type` |
| Case file *Link* / *Unlink* | `link-document` (and `type.allowsLinks`) |
| Next hearing fields editable | `set-next-hearing` |
| Add item, pencil, trash | `add-item` / `edit-item` / `remove-item`. Never pencil or trash on a `source: SYSTEM` item |
| *Confirm* on an item with `confirmed: false` | `confirm-item` (O35) |
| Diary entry checkbox and textarea | `edit-diary-entry` |
| *Mark order data complete* | `mark-complete` |
| *Reopen order data* | `reopen` |
| *Sign order* | `sign` |
| *Sign Roznama* | `sign-roznama` |

`seat-roles.ts` stays for sandbox mode only. In API mode, list-level choices that run before an order
exists, such as whether to show *Order* on the board, follow the courtroom's `actions` (§3.1).

### 5.3 Versions and autosave

- **Text** (O4):
  - Debounce 2 to 3 s after the last keystroke, plus a flush on blur and before navigation.
  - Allow one request in flight; queue the latest text behind it.
  - Send `If-Match: "t-{textVersion}"` from the last response.
  - The same text is a no-op on the server.
  - The *Saved* indicator becomes real: *Saving…*, *Saved*, or *Not saved: {message}* with *Retry*.
  - On `429 E00110`, keep the text and retry after a few seconds. A 2 to 3 s debounce stays well under
    the limit, but several open orders share it.
- **Order data** (O10 to O14, O28): send `If-Match: "d-{dataVersion}"`.
  - **O10 returns only the item**, so after a `201` call `getOrder` (or wait for the next poll) before the next data write. Otherwise the next write is `412`.
- **On `412 E14002`:**
  - Refetch with `getOrder`.
  - Text: if the server text differs from the local unsaved text, keep the local text in the editor, show *"This order changed while you were typing. Your text is kept; saving again replaces theirs."* and resave with the new version only after the user confirms. The spec says "the client reloads"; this keeps the user's words.
  - Order data: just reload and toast *"This order changed. It has been reloaded."*
- **O6 (type change) bumps `text_version`.** Take the new version from its response before the next text save.
- **A text save can change the order data.** O4 on an order whose data was complete un-completes it
  and bumps `data_version`. Take both versions from every O4 response, and let the poll carry it to
  other viewers, so the filler's next write is not refused with `412`.

### 5.4 Live view (O3)

- `since` is `"{textVersion}.{dataVersion}"`. Sending `If-None-Match` with the last `ETag` instead works too.
- `items` and `nextHearing` arrive only when `dataVersion` moved: merge the response, don't replace the order.
- **Throttled** per user (`429 E00110`, 120 a minute by default). A 2 s poll is 30 a minute per open
  order, so poll only visible orders (§4.4). On a `429`, poll every 10 s until a call succeeds.
- `ApiClient` throws on any non-2xx response, including **304**. `http.ts` must catch `ApiError` with `status === 304` and return `null`.
- When `editing.userId` is not the current user (U1) and `editing.at` is under about 10 s old:
  - show *"Being typed by {name}"* and make the text read only for this viewer;
  - leave order data editable, because it has its own version.

  This closes the prototype's last-write-wins gap.
- **O3 is not enough on its own (B12).** It answers `304` after a send, move back, sign, trigger,
  discard, title, link or attendance change, because none of them bumps a version. `useOrder`
  re-reads O2 as well (§4.4), and every `E14001` refetches.

### 5.5 Rich text must match the backend allow-list

- **The allow-list.** The backend keeps `p, br, strong, em, u, ol (type="a"), ul, li, table, thead, tbody, tr, th, td (colspan, rowspan)` and strips everything else.
- **What the backend rewrites.** The editor (`components/cases/rich-text-field.tsx`, which uses `execCommand`) emits `b`, `i`, `div` and `span` in some browsers. The backend rewrites `b→strong`, `i→em` and `div→p` before sanitising (a `div` holding a list or table is unwrapped), so that formatting survives with no frontend work. `span` is still stripped (its text is kept), and with it any style it carried.
- **No nesting.** A list inside a list item, or a list or table inside a cell, is refused with `400 E14027`. Prevent it in the editor (no nested list command, and no list inside a table cell: the editor inserts tables through `lib/rich-text/table.ts`) and show the backend's message under the editor.
- **Size.** The maximum is 262,144 bytes (`E14020`).
- **Other structure rules** (all `E14027`):
  - Lists and tables sit at the top level only: inside `p`, `strong` and the like is refused too.
  - Stray text directly inside `ol`, `ul`, `table` or `tr`, and an `li` outside a list, are refused.
  - `ol type` is `"1"` or `"a"`; `colspan` / `rowspan` are 1 to 99.
  - At most 20 columns, 10,000 table cells, about 500 lines per block, nesting depth 20.
- **Stripped silently:** the editor's left / centre / right alignment (`rich-text-field.tsx`), and the
  quick order's `data-order-item` attributes (`lib/employee/order-text.ts`). Remove alignment from
  the toolbar in API mode, and don't rely on `data-order-item` after a save.
- **Printing.** Text can save and still fail to print at signing (`E14028`, §5.7).
- **Template bodies** follow the same rules (`E14027` / `E14020` with `field = body`). The backend rewrites them the same way.
- **After a save**, re-seed the editor from the response `text` only when it differs from what was sent, so the caret is not disturbed on every save.

### 5.6 Show the backend's page

Wherever the order is shown read only, render `pageHtml` (`rendered_html`) inside the existing
paper frame:

- the S6 detail;
- S2 after sending;
- the S5 Roznama dialog (the diary entry);
- the order shown beside the *Order data* view.

That page is exactly what gets signed. The frontend paper (`OrderPaperEditor`) stays only for
the editable text. Its court heading, attendance and next hearing lines should come from the
backend page too, rather than being composed locally. Until B15 lands that heading is the courtroom's
name only, not the state's court heading `ORD-13` requires: test on staging, but don't sign real orders
with it.

### 5.7 Error codes and their copy

The default is to show `error.message` and put field errors under the field.

**Item errors: branch on the status and on each entry, not on `errors[0].code`.** A
`400 E14011` (O10, O11, O25, O1 preset) or `409 E14012` (O15) response lists several entries,
each with its own `code` and `field`. Within one response:

- An entry from the orders module's own checks carries `E14011` / `E14012`.
- An entry from the item's owning module carries that module's registered code, for example
  `E12003` (*channel not allowed*) or `E12020` (*warrant details*). The HTTP status stays the
  orders error's.

So `ApiError.code` may be `E12003` on a `409` from O15. Detect the case by endpoint and status:
for O15 that is `409` with any entry whose `field` starts with `items[`. Then map **every**
entry by its `field`.

Field paths:

| Response | `field` |
| --- | --- |
| `400 E14011` (and an `E12xxx` in it) on O10, O11 | `values.<key>`, or `values.recipients[<i>].<key>` for a process recipient |
| `409 E14012` (and an `E12xxx` in it) on O15 | `items[<position>].values.<key>`, `items[<position>].values.recipients[<i>].<key>`, `items[<position>].target_id` or `items[<position>].confirmed`. `<position>` is the item's `position`, not its index |

Codes needing specific handling:

| Code | HTTP | Where | Frontend handling |
| --- | --- | --- | --- |
| `E00105` | 404 | any | *"This order is not available to you."* Back to Pending orders |
| `E14001` | 409 | any action | Refetch the order (the action is no longer allowed). `errors[0].data.allowed_actions` is the status's list, **not** filtered by roles: use the refetched order's. Toast the message |
| `E14002` | 412 | O4, O10 to O14, O28 | §5.3 |
| `E14003` | 409 | O1 case | *"This case is not registered in a courtroom yet."* |
| `E14004` | 409 | O1 hearing, O28 | *"The order can be opened once the hearing starts."* Disable the Orders link |
| `E14005` | 400 | O17 | Same as today's *"Type the order before sending it for signing."* Focus the editor |
| `E14006` | 409 | O17, O19 | Today's next hearing copy. Focus Next hearing. On O19 it means the case's listed hearing has gone: move back to draft and set it. Outside a hearing, see §6.3 |
| `E14007` | 409 | O17 | **New:** *"Mark attendance for everyone on the roll before sending."* Scroll to Attendance |
| `E14008` | 409 | O1 preset, O10, O25 | Show `message` (the reason) on the item. It carries no reason code (`field: item_type`); the code is only in O29's `unavailable_reason`. An item the state does not offer is refused this way too (`NOT_IN_STATE`), though O29 never lists it |
| `E14009` | 409 | O1 preset, O10, O25 | Show the configured message |
| `E14010` / `E14011` | 400 | O10, O11, O13, O1 preset | Put field errors under `values.<key>` (a recipient's under that recipient's row: `values.recipients[<i>].<key>`), `target_id`, `date`, `purpose`, `title`, `preset.action` (an `APPLICATION` preset sent with an action, or an unknown cognizance action) or `preset.application_id`. A preset sent with `hearing_id` is `400 E00001` on `preset`, and an unknown `preset.kind` is `400 E00005`. A key the item does not have, such as the old `party_names`, is refused on `values.<key>` |
| `E14012` | 409 | O15 | Each `errors[]` has `field` = `items[<position>].…` (table above). Find the item by `position` and put the message under the field, or the recipient row. Map them onto the items' *{n} mandatory to fill* badges, replacing today's client-side check |
| `E12002`–`E12006`, `E12017`, `E12020` | inside a 400 / 409 | O10, O11, O15 | Processes module codes (spec 0028 #11.7). Show `message` under the field; only the processes handler raises them, so they appear once `apps.processes` registers (B10). `E12002` recipient not allowed for the process type, `E12003` channel missing or not allowed, `E12004` no destination of the channel's kind, `E12005` police station needed, `E12006` party taking steps needed, `E12017` an added destination is invalid, `E12020` warrant details (type, or bond and sureties for a bailable warrant) |
| `E14013` | 409 | O10 to O12 | *"Order data is marked complete. Reopen it to change it."* |
| `E14014` | 409 | O14, O21 | *"This entry can no longer be changed."* |
| `E14015` | 409 | O20, O22 | Show the message. When it says *"Sign the order again."* (new business date, attendance changed, or moved back), offer *Sign again*, which calls O19 again |
| `E14016` | 409 | O16, O18, O20, O22 | Refetch: already signed. On the e-sign return see §6.7 |
| `E14017` | 400 | O19, O21 | Should not happen: only Aadhaar e-sign is offered |
| `E14018` | 409 | O30, O31 | `TEMPLATE_NAME_TAKEN` (formerly `SHORTCUT_NAME_TAKEN`, same number). Replaces *"Another shortcut has this name."* (`shortcuts-panel.tsx`) on `name`, reworded to *template* |
| `E00001` / `E00005` / `E00006` | 400 | O30, O31 | `E00001` on `name`: it does not match `^[a-z0-9][a-z0-9-]*$` (validate this in the dialog too). `E00006` on `name`: longer than 64 characters. `E00005` on `case_type`: an unknown case type, on POST, PATCH or the O30 list query |
| `E14019` | 403 | any | *"You need the {role} role in this courtroom to do this."* (message from the backend, naming the PRD role). Refetch `court-roles/me/`. On O23, O24, O29 (no `order`) and O33 it means the caller is not on the courtroom's staff list, and on O30 / O31 that they hold `orders.edit_text` in no courtroom, yet the message still names the order drafter. For the list endpoints show *"You are not on this courtroom's staff."* instead of the message |
| `E14020` / `E14027` | 400 | O4, O14, O26, O30, O31 | Under the editor. On O26, `E14027` is the whole request; `E14020` comes per hearing inside `skipped` |
| `E14021` | 400 | O7 | *"That document is not in this case file."* |
| `E14022` | 400 | O25 to O27 | *"Select at most 200 at a time."* Also cap the selection in the UI |
| `E14023` / `E14025` | 409 | O7, O6 | §6.2.4 |
| `E14024` | 400 | O1 (`order_type`), O6 | Should not happen once B5 lands |
| `E14026` | 409 | O14 | Hide the checkbox when `diaryEntry.separateAllowed` is false |
| `E14028` | 400 | O19, O21 | *"This order can't be printed as it stands. Move it back to draft and shorten or simplify the text."* (`field: text`) |
| `E14029` | 400 | O25 | *"Choose orders from one courtroom."* (`field: order_ids`) |
| `E00110` | 429 | O3, O4 | Throttled. O3: back off (§5.4). O4: keep the text, show *Not saved: retrying*, retry after a few seconds (§5.3) |
| `E10003` to `E10009`, `E10014` | 409 (`E10003`, `E10004`, `E10009`) or 400 (`E10005` to `E10008`, `E10014`) | O13, O15, O17, O19, O27, O28 | Hearing date errors, passed through: show the message under Next hearing. Branch on the code, not the status |
| `warnings[]` | 200 | O13, O27, O28 | Show as non-blocking notes under the date (full day, adjournment limit) |

### 5.8 States every screen must show

- **Loading:** skeleton.
- **Empty:** existing copy.
- **Error:** the message, with *Try again*.
- **Not connected yet:** use `isNotIntegratedError`, with no retry. B3 (case file), B4 (PDF), B9 (applications, A-Diary) and the sandbox-only parts land here.

---

## 6. Screen by screen

### 6.1 S1 Today's hearings (`/employee/hearings`)

This screen depends on B1 and B2.

| UI element | Call | Behaviour |
| --- | --- | --- |
| Orders column link (`HearingOrdersButton`) | none on render | `href` stays `/employee/hearings/{hearingId}/order`. The glyph comes from H1 `order_id` (null = none, else draft) until B8 adds the stage |
| Enabled state | from H1 `started_at` | Enabled for everyone once the hearing has started. Before that it is disabled with *"available once the hearing starts"* for **every** seat, since the backend refuses to create the order before the start (`E14004`). This replaces the separate typist rule (`canTypeOrder`) |
| Next hearing column (`NextDateField`, `NextPurposeField`; also in `hearing-overview-dialog.tsx`) | Read: B13 (interim, O2 per row with an `order_id`). Write: H4, H5, then **O28** `setNextHearingFromCauseList(hearingId, {state, date, purpose})`. **A `LISTED` value needs date and purpose together** (`400 E14011` otherwise, and O28 does not default the purpose). Today the two fields save separately: in API mode hold the date until a purpose is chosen (prefill the hearing's purpose), then send one O28 | Editable with `hearings.set_next` in the courtroom's `actions` (§3.1), read only otherwise. Still handle `403 E14019`. Show `warnings`. `E14004` before the start. **Drop the court setting `next-hearing-entry.ts`** in API mode: the next hearing is one value per order (PLC-04), editable from the order or the cause list |
| Bulk: Next hearing date and purpose | **O27** `bulkSetNextHearing(court, ids, {state, date, purpose \| null})` | Offered with `hearings.set_next` (§3.1). *Leave each purpose as it is* sends `purpose: null`. The dialog lets someone set a purpose while leaving the date as it is; O27 has no purpose-only change, so disable that combination in API mode (or ask the backend for one). A listing not started gets a draft created. Show `done` / `skipped` (`E14001` sent for signing, `E100xx`) and `warnings` |
| Bulk: End hearing / Pass over | H6 (0023) | A separate call in the same *Apply* |
| *Add text to N orders* | **O26** `bulkAppendText(court, ids, html)` | Offered with `orders.edit_text` (§3.1). The HTML follows §5.5. The left-out list comes from `skipped`: `E14004` not started, `E14001` sent or signed, `E00105`. Keep the result copy *"Text added to N orders. Nothing was sent for signing."* |

### 6.2 S2 Order editor: hearing order (`/employee/hearings/[hearingId]/order`)

This screen depends on B1 and B2. B3 and B5 cover parts of it.

#### 6.2.1 Open

1. Read the hearing (H1 row or the hearing detail): `order_id`, `started_at`.
2. Then:
   - If `order_id` is set, call `getOrder(order_id)`.
   - Else, with `orders.edit_text` in the courtroom's `actions` (§3.1), call **O1** `openHearingOrder(hearingId)`, which returns `200` or `201`.
   - Without it, or on `403 E14019`, show *"No order yet. An order drafter starts it."* This matters for the Punjab & Haryana Ahlmad, who fills data but cannot create the order.
3. In parallel, once the order is loaded, load `catalogue({orderId})` (O29),
   `listTemplates({caseType: order.caseRef.caseType})` (O30, drafters only) and
   `caseDocuments(caseId)` (C1, not connected until B3). The template list needs the order's
   case type, so it waits for step 2.
4. Start `useOrder` polling (§5.4).

**Header** comes from `order.caseRef`, `order.hearing`, `order.type` and `order.title`.

**Next case:** call H2. The next ongoing listing is the first by item number after this one,
wrapping round. Navigate to its route; step 2 then opens or creates its order.

#### 6.2.2 Order view

| Element | Call | Notes |
| --- | --- | --- |
| Rich text editor | **O4** autosave (§5.3) | Editable only with `edit-text` |
| *Type / for a template* (typing shortcut), *Templates* dialog (rename the *Shortcuts* dialog) | O30 list `?screen=ORDER_TEXT&case_type={caseRef.caseType}`, O30 POST, O31 PATCH / DELETE | See §6.2.2.1 |
| Attendance (Present / Absent / Skip, Mark all present) | **H3** `PUT hearings/{id}/attendance/` | Hearings checks the `ORDER_DATA_FILLER` group here, not a court action (B1): `403 E10025` without it, `409 E10022` once locked. After the call, refetch the order: `attendance_complete` and the page lines change |
| Next hearing (`Not listed again`, `Date`, `Purpose`) | H4 calendar, H5 purposes, then **O13** | Editable with `set-next-hearing` (DRAFT only). Show `warnings`. Show `entered_from` as *"Set on the cause list"* / *"Set in the order"*. Remove the *reader enters* read-only mode |

#### 6.2.2.1 Templates (formerly shortcuts)

The backend follows `templates.md` and order-generation v8.16 §5.1. A *shortcut* is now a
**template**, and *shortcut* means only the typing shortcut that inserts one (`/name`).

| Behaviour | Backend | Frontend change |
| --- | --- | --- |
| Whose | The caller's own, on any device. Nobody else sees or changes them (`404` to others) | Same as today, but stored on the server instead of in `localStorage` |
| Which are offered | `GET templates/?screen=ORDER_TEXT&case_type={order.caseRef.caseType}` returns the caller's templates for that case type **and** those for every case type (`case_type: ""`), by name | Send the open order's case type. Without `case_type` you get every template, which suits a management view |
| Search | `search` matches the **name** (case-insensitive, contains). It does not search the body | Today's search over the text must either stay client-side over the loaded list (it is small and unpaginated) or move to names only |
| Name | `^[a-z0-9][a-z0-9-]*$`, at most 64 characters, unique per owner ignoring case (`409 E14018` on `name`) | Validate the pattern in the dialog. Today's sample names are free text and do not match: slugify them (*Cognizance taken* → `cognizance-taken`) |
| Body | Sanitised HTML with the order-text allow-list and size limit (`E14027`, `E14020` on `body`) | Follows §5.5. Send `html` as `body`. There is no plain `text` field |
| Case type | `case_type` is optional on POST; omitted or `""` means every case type. An unknown value is `400 E00005` on `case_type`. PATCH without `case_type` keeps it. Today the only case type is `CHEQUE_BOUNCE` | **New control in the dialog:** *For: this case type ({label}) / every case type*. Default to every case type |
| Screens | `screens` is read only and always `["ORDER_TEXT"]`. Anything sent is ignored | Don't show it. Don't send `scope` (removed) |
| Blanks (`[…]`) | The backend no longer has a notion of blanks (`SHC-03` dropped). Templates on the order text have no variables (`TMP-17`) | The editor may still select a `[…]` on insert, but it is plain text to the backend. Product to confirm (Q9) |
| Role | `orders.edit_text` in any courtroom (`403 E14019` otherwise). Someone with only the order data filler's actions gets `403` | Load O30 only with `orders.edit_text` in some courtroom (§3.1), as today for shortcuts |
| Starting set | A new user has **no** templates. The backend seeds none | Today's `SAMPLE_SHORTCUTS` (catalogue one-liners from `order-shortcuts.ts` and the §138 samples in `order-shortcut-samples.ts`) exist only in the sandbox. Decide whether to offer *Add the sample templates* in API mode (Q10) |

#### 6.2.3 Order data view

| Element | Call | Notes |
| --- | --- | --- |
| *Likely at this hearing* | O29 rows with `suggested` | Replaces `order-templates.ts` suggestions |
| *Add an item* search and categories | O29 `search`, `category` | Debounce 300 ms. Unavailable items show `unavailable_reason.message` (from the backend, not `order-templates.ts`). Items the state does not offer are not in O29 at all: today the screen offers *Moving case to / out of long pending register* in every state (`order-templates.ts`), and the backend in Kerala only |
| Item dialog fields | `field_schema.fields` | Map `input` to the existing field components: `TEXT`, `DATE`, `AMOUNT` (decimal string, above zero, at most two decimals), **`INTEGER` (new: a JSON whole number from 1 to 9999; send a number, never `"2"`, `2.0` or `true`)**, **`BOOLEAN` (new: JSON `true` / `false`; a field with `asked_when: {field, equals}` is shown only when that earlier field has that value)**, `ENUM` (use `options` from the schema, not `order-templates.ts`), `MASTER` (dummy lists stay until master data exists), `PARTY`/`PARTIES` (the case's people), `HEARING_PURPOSE` (H5), `RECORD` (read only), `PROCESS_RECIPIENTS` (§6.2.3.1). Prefill from the item's `values` (defaults are returned with the item). Send only keys the item's schema has: any other key is `E14011` on `values.<key>` |
| *Add to order* | **O10**, then `getOrder` | Errors as in §5.7. Show `problems` as *{n} mandatory to fill*, including those under a recipient (`values.recipients[<i>].<key>`) |
| Pencil *Save* / trash | **O11** / **O12** (not on `SYSTEM` items, §5.2) | O11 **replaces** the item's values: send the whole set, including every recipient. Defaults are not merged again; read-only `RECORD` values are kept. Removal still has no confirm (current behaviour) |
| Pending applications Accept / Reject | O10 with `APPLICATION_ACTION` and `target_id` (the application); *Undo* = O12 | One *Application action* per application (`409 E14009` on a second). The item's fields are the `ALC-38` questions (`onboard`, `decides`, `outcome`, `cis_outcome`, `bring_back_on`, `respond`, `respond_by`), with defaults returned on the item (spec 0033 #8.2); show a field per its `asked_when` hint. Today Accept / Reject writes a separate `draft.applications` map (`order-editor.tsx`, `ApplicationsSection` in `order-sections.tsx`), not an item. The list of pending applications has no source (B9) and shows "not connected yet". On trigger, the applications module applies the answers |
| Title | **O5** | **Change:** *Use the items' title* brings back the automatic title on the screen, but the backend has no reset: it refuses a blank title and never clears the override. Hide it in API mode, or ask the backend to accept `title: null` as a reset (open question Q3) |
| Diary entry (*The {label} and order text are the same*) | **O14** `{sameAsText, text}` with `If-Match: d-n` | Label from `diaryEntry.label`. Hide when `!separateAllowed` (Roznama-type orders). Debounce text saves. It is order data: it bumps `data_version`, so take the new version from the response. A blank separate entry is `400 E14011` on `text`. It stays editable while the data is marked complete |

#### 6.2.3.1 Process items (summons, warrants, notice, proclamation, attachment, miscellaneous process)

Process items follow spec 0028 #5.1, so their values are no longer flat. Each process item has
**one `PROCESS_RECIPIENTS` field keyed `recipients`**, a list with one entry per person, plus
the item's own fields.

**Fields per item (seeded catalogue):**

| Item | Fields, in schema order | Notes |
| --- | --- | --- |
| *Issue of summons*, *proclamation*, *attachment* | `recipients` (`PROCESS_RECIPIENTS`, mandatory) | |
| *Issue of warrants* (#10) | `warrant_type` (`ENUM` `BAILABLE` / `NON_BAILABLE`, mandatory), `bond_amount` (`AMOUNT`, not mandatory), `sureties` (`INTEGER`, not mandatory), `recipients` | Bond amount and sureties are required for a bailable warrant and refused for a non-bailable one, both **at Mark complete** (see below) |
| *Issue of notice* (#12) | `notice_type` (`ENUM`, only option `DELAY_CONDONATION`, mandatory, defaulted), `recipients` | The frontend's dummy notice types (*show cause*, *bail cancellation*) are refused: take the options from the schema |
| *Issue of miscellaneous process* (#25) | `process_type_detail` (`MASTER` `process_types`, mandatory), `recipients` | Renamed from `process_type`. The master has no endpoint (B10); the dummy list stays |

The flat `party_names` and `party_taking_steps` fields are gone. Sending them is `400 E14011` on
`values.party_names` / `values.party_taking_steps`.

**One `recipients` entry:**

```json
{
  "recipient_id": "9c42…",
  "recipient_type": "ACCUSED",
  "party_taking_steps": "COMPLAINANT",
  "channels": ["SMS", "RPAD"],
  "addresses": ["a1…"],
  "new_destinations": [{ "kind": "MOBILE", "value": "9876543210" }],
  "police_station": null
}
```

| Key | Rule (checked on save unless noted) |
| --- | --- |
| `recipient_id` | Required. A UUID string of a party (accused or complainant) or witness of the case. Each person may appear only once in the list, compared as UUIDs |
| `recipient_type` | `ACCUSED`, `ACCUSED_PERSON_IN_CHARGE`, `WITNESS`, `COMPLAINANT` or `null` |
| `party_taking_steps` | `COMPLAINANT`, `ACCUSED` or `null` (the system works it out). It is set **per recipient** now, not once per item |
| `channels` | A list of channel code strings, which may be empty on save. At **Mark complete**, each recipient needs at least one (`items[n].values.recipients[i].channels`, `REQUIRED`) |
| `addresses` | A list of address ids (UUID strings) from the person's record. Optional |
| `new_destinations` | A list of `{kind, value}` objects (a mobile number, email or postal address added on this screen). Optional |
| `police_station` | A string code or `null`. **One per recipient** |

A recipient whose shape is wrong is refused with **`400 E14011` on `values.recipients`** (the
whole list). A recipient who is not in the case is refused on
`values.recipients[<i>].recipient_id`.

**Defaults** (returned in the `201` item, prefilled in the dialog):

- `recipients`: one entry per accused, `{recipient_id, recipient_type: "ACCUSED", party_taking_steps: "COMPLAINANT"}`.
- Channels, addresses and police station are **not** defaulted until `apps.processes` registers (B10).
- *Issue of notice* also defaults `notice_type: "DELAY_CONDONATION"`.
- A case with no accused gets no default recipients.

**Mapping from today's `ProcessRecipients`** (`lib/employee/process-variables.ts`):

| Today (frontend) | Backend |
| --- | --- |
| One `person` per item; several accused means several items | A **list**: several people in one item. The UI may keep one person per item (send a one-entry list), or offer adding several. Product decides (Q11). Default values may already hold several accused |
| `recipientType` derived and not sent | Send `recipient_type` (keep the default's value, or derive it from the person's role) |
| A separate `steps` field (`SIDES`) on the item | `party_taking_steps` inside each recipient. Lower-case `complainant` / `accused` (the `SIDES` options) become `COMPLAINANT` / `ACCUSED` |
| `channels` ids `sms`, `email`, `rpad`, `epost`, `police-rpad`, `police-nstep`, `police-icops`, `by-hand` | 0028 codes `SMS`, `EMAIL`, `RPAD`, `EPOST`, `POLICE_RPAD`, `POLICE_NSTEP`, `POLICE_ICOPS`, `BY_HAND`. Today only the shape is checked (B10), so map them exactly |
| `destinations`: addresses, mobiles and emails mixed | `addresses`: postal address ids only. Mobiles and emails on record are used per channel by the processes module. A destination added on screen goes in `new_destinations` with `kind` `MOBILE`, `EMAIL` or `POSTAL` (0028's destination kinds). The orders module checks only that `kind` is a string and `value` is present. How a postal `value` is structured is the processes module's to define (B10) |
| `policeStations` keyed by address id | A single `police_station` per recipient. With several addresses on a police channel, the UI keeps one station |
| Client-side channel defaults (`defaultChannelsFor`, `AUT-08`) | The backend gives none yet. Interim: prefill them in the dialog and send them as the user's values, marked temporary until B10 |

**Warrant rules** (*Issue of warrants*, at Mark complete, `409 E14012`):

- `BAILABLE` with no `bond_amount` or `sureties`: `items[n].values.bond_amount` / `…sureties`, `REQUIRED`.
- `NON_BAILABLE` with either one: `NOT_ALLOWED` on that field. **Clear `bond_amount` and `sureties` when the user switches to non-bailable**, and show them only for bailable.
- No `warrant_type`: reported once, today as `REQUIRED` under `E14012`. Once `apps.processes` registers, it comes as `E12020`, still once (the orders `REQUIRED` is then dropped). Keep the field marked mandatory in either case.
- `sureties` must be an `INTEGER` 1–9999 even on save (`0`, `"2"` or `2.5` are `400 E14011`).

After triggering, the item step for a process runs the placeholder and fails with
`HANDLER_MODULE_NOT_AVAILABLE` until `apps.processes` exists. That is visible only in admin.

#### 6.2.4 Side panel and type

| Element | Call | Notes |
| --- | --- | --- |
| *Case file* list | C1 (B3) | Not connected until B3 |
| *Link* / *Unlink* | **O7** / **O8** | Hidden when `!type.allowsLinks`. `E14021`, `E14023` |
| *Case history* | O32 `listCaseOrders(caseId)` for orders and their *Business of the Day*. Hearings history comes from 0023 | |
| *Type* (Gujarat, Punjab & Haryana) | **O6** with `removeLinks: false`. Allowed in DRAFT and SENT_FOR_SIGNING, gated by `change-type` | On **`409 E14025`**, open a confirm dialog: *"{Type} orders cannot have linked documents. These will be removed: {names}."* The `errors[].message` values are document ids, so map them to names from `order.links`. Confirm resends with `removeLinks: true`. **New dialog.** Options come from `offeredTypes` (B5) |

#### 6.2.5 Footer and lifecycle

| Element | Call | Notes |
| --- | --- | --- |
| *Saved* | – | Real state (§5.3) |
| *Send for signing* | Flush the pending text save, then **O17** | Keep the confirm. On success show the *Sent for signing* dialog. *Next draft* comes from `listPending({tab: drafting})`, the first row that is not this order. Errors `E14005`, `E14006`, **`E14007` (new)**, `E100xx` |
| *Move back to draft* | **O18** | Shown with `move-to-draft` |
| *Discard draft* | **O9** | Shown with `discard`. After success navigate to `/employee/hearings`. The hearing may get a new order |
| After sending | – | Text read only. Render `pageHtml`. `OrderProgress` from `stages` and `dataComplete`. Data stays editable per `actions` |

### 6.3 S3 Cognizance order (`/employee/cognizance/[caseId]/order?act=`)

This screen depends on B1. B9 covers the delay item.

- **Problem.** O1 with `case_id` creates a **new draft on every call**, so calling it on page load would leave a draft per visit or reload.
- **Plan:**
  1. Add a generic editor route, **`/employee/orders/[orderId]`**, that renders the same composer for any order (`getOrder`) with no door-specific creation.
  2. The complaint file's act buttons (*Take cognizance*, *Issue notice*, *Dismiss case*) call **O1** `createCaseOrder({caseId, preset: {kind: "COGNIZANCE", action: TAKE_COGNIZANCE | ISSUE_NOTICE | DISMISS_CASE, delay_application_id?}})`, then `router.push('/employee/orders/{id}')`.
  3. `/employee/cognizance/[caseId]/order` then only finds an existing draft or offers the act buttons. It must never create on load.
  4. The case header's *Generate order* (`case-header-actions.tsx`, S11) follows the same rule: in a started hearing, open that hearing's order; otherwise offer the act buttons or a plain O1 `{case_id}` (no preset), then push `/employee/orders/{id}`. Drop the hard-coded `h-241` link (set in `app/employee/(court)/cases/[caseId]/page.tsx`).
  5. To resume a draft, use Pending orders (*Continue typing* → `/employee/orders/{id}`).
- **`delay_application_id`.** Applications are not modelled (B9), so the backend adds the *Application action* item on the delay application only when this id is given and delay applies. Today the frontend's cognizance preset adds `accept-application` (`lib/employee/cognizance-order.ts`). Leave it out until applications exist. Note this on the screen as a known gap.
- **Next hearing outside a hearing.** The backend defaults it to the case's listed hearing, read only. The editor must **show the Next hearing section on non-hearing orders too**. Today it is hidden, so `E14006` would be unfixable.
  - When the case has a listed hearing, show it with *"The case's listed hearing"*. Changing it calls O13, which adds a *Rescheduling of hearing date* item (`source: SYSTEM`).
  - With no listed hearing, choosing a date adds *Scheduling of hearing date*.
  - The client must **not** add a scheduling item itself. Delete the `order-door.ts` scheduling-to-next-hearing conversion in API mode.
- **Unavailable items.** Rescheduling or Scheduling chosen by a person is `E14008 FOLLOWS_NEXT_HEARING`. Rely on the catalogue's `available` flag.
- **Preset items.** *Take cognizance* adds *Cognizance* and *Issue of summons*; *Issue notice* adds *Issue of notice*; *Dismiss case* adds *Dismiss case*. If cognizance is already taken, the *Take cognizance* preset fails with `409 E14008`, and no draft is created.
- **Preset process items.** *Take cognizance*'s *Issue of summons* and *Issue notice*'s *Issue of notice* Both arrive with the new process values (§6.2.3.1): one recipient per accused, with `party_taking_steps: COMPLAINANT`, and for the notice `notice_type: DELAY_CONDONATION`. No channels are set, so the filler must choose them before *Mark complete*. Render them with the recipients editor, not today's `person` / `steps` fields.
- **Type.** The backend preselects Normal outside a hearing, which matches today's cognizance orders (`defaultOrderType` in `lib/employee/order-type.ts`).

### 6.4 S4 Application order and quick order

This screen depends on B1 and B9.

- **Order screen.** Create through **O1** with `preset: {kind: "APPLICATION", application_id, onboarding?}` on the decision panel's button. The backend adds one *Application action* item (catalogue #27) on the application. The preset takes **no `action`** (`400 E14011` on `preset.action`): accept, reject, dismiss and bail are the item's outcome, not presets or separate items. Then push `/employee/orders/{id}` (as §6.3), never create on load. `onboarding: true` preselects the state's onboarding type.
- **Type.** Without `onboarding`, the backend preselects Normal. Today application orders open as the state's alternative type (Roznama in Gujarat, Zimni in Punjab & Haryana: `defaultOrderType` in `lib/employee/order-type.ts`). The backend is right: order-generation `OTY-03` preselects *Roznama* / *Zimni* only when an order is started from a hearing or while taking an application on file (onboarding), and *Normal* otherwise. So don't send `order_type` to override it; change the screen's default to match. The person can still change the type (O6).
- ***Pass a different order instead*** (`application-decision-panel.tsx`) opens the order screen with no answers: use O1 `{case_id}` with no preset, then the editor. The panel's other answers (*List for a date*, *Onboard and list*, defer, move or relist) set answers on the pinned *Application* item through the quick order (B9).
- **The pinned *Application* item and its outcome dialog** (`application-outcome-dialog.tsx`: onboard, decided, decision, workflow triggered, response needed and respond by, bring forward) correspond to the *Application action* item's questions. The orders API stores the item and its target only; the questions and answers belong to the applications module's handler (spec 0033 #8.2, B9). Keep them on the sandbox and show "not connected yet" in API mode until that module lands. The four separate application items in `order-templates.ts` (`accept-application`, `reject-application`, `acceptance-of-bail`, `dismiss-application`) become sandbox only.
- **The decision panel's own pending order** (`app.pendingOrder`, `lib/applications/lifecycle.ts`) has its own *Sign order* (a bare click) and *Discard draft*, outside Pending orders. In API mode *Discard draft* is O9 on that order, and signing goes through Pending orders (Q4).
- **The quick order's *Sign order*** (Magistrate) does draft, send, complete and sign in one click. Against the API this becomes a sequence that needs every role and an e-sign redirect:
  1. O1
  2. O4
  3. O17
  4. O15 (needs `orders.mark_data_complete`, which the Magistrate does not hold in any state's mapping)
  5. O19 and the redirect (§6.7)

  Plan: in API mode the quick order offers only *Send for signing* (O1 + O4 + O17) and *Open in order screen*. Signing happens on Pending orders. Record this as a product decision (Q4).

### 6.5 S5 Pending orders (`/employee/pending-orders?tab=`)

This screen depends on B1.

| Element | Call | Notes |
| --- | --- | --- |
| Load | **O23** `listPending({court, tab, search, page})` | No `tab` means the backend picks the viewer's default: signer → awaiting signature, filler → order data, else drafting. Today a seat that neither signs nor fills opens on *All*. Use the returned `tab` to select the tab |
| Tab counts | `counts` in the O23 response | Includes Gujarat Roznama rows under *Awaiting signature* |
| Headline | from `counts` and the returned default `tab` (roles, once §3.1 is resolved) | Gujarat: count `kind === "ROZNAMA"` rows for *"X orders and Y Roznamas…"*. That needs the tab's rows, or ask the backend for a Roznama count (Q5) |
| **New:** search and paging | O23 `search`, `page` | Search by case or title. 20 per page |
| Columns | `PendingRow` | Case name and number from `case`. Title, and Type when the state has more than one type. Status pills from `signature` and `order_data` (*Data triggered* when `stages` includes triggered). The *Order* excerpt (Order data to fill tab) needs the text, which the row does not carry: drop it or fetch lazily (Q6) |
| Row action | from `my_action` | `continue_drafting` → *Continue typing* → editor (`/employee/hearings/{hearing.id}/order` when `hearing`, else `/employee/orders/{id}`). `sign` → *Read and sign* → `/employee/pending-orders/{id}`. `fill_order_data` → *Fill order data* → same. `sign_roznama` → Roznama dialog. `null` → *View* |
| Roznama dialog | open with `getOrder(id)` | Show `diaryEntry.text` / `pageHtml`. Edit (filler or signer, `edit-diary-entry`) → **O14** `{sameAsText: false, text}`. *Sign Roznama* → **O21** + redirect (§6.7). `E14014` |
| Bulk *Sign {n} orders* (*Sign selected*) | – | **Hide in API mode.** Aadhaar e-sign signs one at a time, and DSC and bulk endpoints don't exist. Keep it in the sandbox |
| Bulk *Add order items* | O29 (no `order`), then **O25** `bulkAddItems(orderIds, items)` | Only hearing orders. The backend also skips non-hearing ones (`E14001`). Result copy from `done` / `skipped`. Map `skipped[].order_id` to the row heading. Cap at 200 (`E14022`). Remove the client-side *"Already in this order"* skip: the backend decides repeats through combination rules. **Send process items without `values`**: each order then gets its own case's default recipients (one per accused). Shared `recipients` would name people of one case, and every other order would refuse them (`E14011`, skipped). The channels still have to be filled per order before *Mark complete* |

After any mutation from this screen or the detail, refetch O23 and O24.

### 6.6 S6 Opened pending order (`/employee/pending-orders/[orderId]`)

| Element | Call | Notes |
| --- | --- | --- |
| Load | **O2** + `useOrder` polling | `[orderKey]` becomes the order id |
| Paper | `pageHtml` | Read only. Signatory from the backend page |
| Stage line | `whoseMove` | Replaces the local `stageLine` |
| `OrderProgress` | `stages`, `dataComplete`, `status` | |
| Order data card | as §6.2.3 | Editable per `actions` |
| *Move back to draft* | **O18** | Then navigate to the editor |
| *Reopen order data* | **O16** | `E14016` once signed |
| *Mark order data complete* | **O15** | **Drop the client-side mandatory check.** Call O15 and map `E14012` onto the items. Keep the confirm dialog and its trigger summary, built from `order.items`, `order.nextHearing` and attendance. The response `status: TRIGGERED` picks the toast (*"…and triggered."* vs *"…when the order is signed."*) |
| *Sign order* | **O19** → redirect (§6.7) | Replace the bare confirm with *"You'll be taken to Aadhaar e-sign. The order is signed when you return."* |

### 6.7 S7 E-sign: start, redirect and return

The frontend already has this flow for filing: `post-provider-form.ts` posts the provider form, and
`/esign/return` (`esign-complete-screen.tsx`) calls `finishCaseEsign` (`lib/filing/case-esign.ts`), which
polls `lib/esign` `getTransaction` (E1). Orders reuse the form and the route. `/esign/return` stays the single `ESIGN_UI_REDIRECT_URL`
(B7).

**Start** (*Sign order* in S6, *Sign Roznama* in S5):

1. Call O19 or O21. The response is an `EsignForm`.
2. Hand it to `post-provider-form.ts` (a hidden `<form method={form_method} action={esign_url}>` with
   each `form_fields` entry). The browser leaves the app.
3. Disable the button while this runs. Nothing else needs saving.

**Return** at `/esign/return?transaction_id=&status=`:

1. Call `getTransaction(transaction_id)`, then branch on `entityType` **before** `finishCaseEsign`:
   - not `ORDER`: today's filing handling (`finishCaseEsign`), unchanged;
   - `ORDER`: the order branch below, with `entityId` as the order id.
2. If `status` is `FAILURE` or `EXPIRED`, show `failureMessage` and *Try again*, which takes the user
   back to the order to call O19 or O21 again (the number is kept).
3. If `SUCCESS`, call `getOrder(entityId)` and decide by **signed file**, not by status alone, so a
   reload or *Back* after a confirm is safe. In this order:
   1. `signedFileId === order.signedFileId` → the order's signature is already recorded. Send nothing.
   2. `signedFileId === order.roznama?.signedFileId` → the Roznama's signature is already recorded. Send nothing.
   3. The order is not signed yet (`SENT_FOR_SIGNING`) → **O20**.
   4. The order is signed and `roznama.status` is awaiting signature → this transaction is the
      Roznama's → **O22**.
   5. Anything else → the order was signed with another transaction: show it, as for `E14016`.

   Neither the order's nor the Roznama's *signing* file id is in OrderDetail, which is why the rule
   goes by what is already recorded. Sending the order's transaction to O22, or the Roznama's to O20,
   gives `E14015` / `E14016` for a signature that is in fact recorded.
4. Then navigate:
   - order signature recorded (now or before) → `/employee/pending-orders/{id}` with the existing
     toasts (*"Signed and issued. Its order data has been triggered."* / *"…still to be completed."*),
     chosen from `status`.
   - Roznama signature recorded → `/employee/pending-orders?tab=awaiting-signature` with *"Roznama signed."*
   - `E14015` → show the message. When it says *"Sign the order again."*, offer *Sign again* (back to
     the order).
   - `E14016` → refetch and show the order: it was signed with another transaction.
5. Pending (`status` not final): poll E1 every 2 s for up to about 30 s (reuse `finishCaseEsign`'s polling), then show *"Still waiting for
   the signature. Check Pending orders shortly."*

This route needs no stored state (it reads everything from the transaction and the order), so it
follows the "no browser storage for data" rule.

### 6.8 S8 Rail badge

`employee-nav.tsx` gets the badge from **O24** `pendingCounts(court)`: `badge`, hidden when `null`
or `0`. Refetch it on focus, every 60 s, and after any lifecycle mutation. The backend counts
Gujarat Roznamas in *Awaiting signature*, which resolves today's badge and tab mismatch.

### 6.9 S9 Case *Orders & Notifications* tab and *View order*

| Element | Call | Notes |
| --- | --- | --- |
| Orders list | **O32** `listCaseOrders(caseId)` | Same call for staff and parties; the backend filters. Staff now see drafts and pending orders with `status`, so show it as a pill. Parties see published orders only. *BoTD* column = `business_of_the_day` (empty → *"Not recorded"*). Date = `order_date` (null for unsigned) |
| Notifications segment | – | Not orders. Stays on its current source |
| *View order* (`?order=<id>`) | **O2** for the title and date. PDF from B4 `orderPdf(id)` | Not connected until B4. Fallback for staff: `pageHtml`. Parties get `PartyOrder`, which has no `rendered_html`: show its `text` in the paper frame, or "not connected yet", until B4 |
| Download | B4 | Gujarat: a second *Roznama* download when `roznama_file_id` is set |

`lib/cases/orders.ts` (dummy JSON) stays the sandbox answer for this method.

**S10, the case's other order views.** Most read `ordersFile()` (`lib/cases/orders.ts`), so in API mode
they would keep showing invented orders; the case peek's *Order of the day* is a hard-coded fixture. Move them onto `listCaseOrders(caseId)` (O32)
through the `cases` contract: the overview's updates, the timeline's order events and BoTD
(`business_of_the_day`), the hearings register's *order passed* links, the case file's Orders section
and the case peek's *Order of the day*. Process status *View order* and the application record's
linked order need the process and application modules (B9, B10): show "not connected yet" there.

### 6.10 Retire in API mode

| Item | Action |
| --- | --- |
| `/employee/sign-orders` and its rail row | Hide when not `IS_SANDBOX`. Its OTP, DSC and paper flows have no backend. The rail row is already hidden for the Magistrate, Typist and Ahlmad seats (`navigation.ts`) |
| Bulk *Sign {n} orders* (S5) | Hide when not `IS_SANDBOX` |
| `next-hearing-entry.ts` court setting | Ignore in API mode (§6.1) |
| `application-order-triggers.tsx` (Web Lock applying outcomes on trigger) | Sandbox only. The backend runs workflows |
| Client-side combination and availability rules (`order-templates.ts`) | Sandbox only. API mode uses O29 `available` / `unavailable_reason` |
| Item field definitions in `order-templates.ts` (`PROCESS_FIELDS`, `steps`, `noticeType`, `DUMMY_MASTERS.noticeTypes`) | Sandbox only. API mode builds the dialog from O29 `field_schema` (§6.2.3.1) |
| `order-shortcuts.ts` and `order-shortcut-samples.ts` samples, and the `localStorage` keys `dristi.order-shortcuts` and `dristi.order-shortcuts.samples-seen` | Sandbox only. API mode uses O30 / O31 templates |
| The four application items in `order-templates.ts` and the decision panel's outcome writes | Sandbox only. API mode uses `APPLICATION_ACTION` (§6.2.3, §6.4) |

---

## 7. Per-role summary

The same component serves different roles. This is what each role calls (the court actions behind each role are in §3.1):

| Role | Calls |
| --- | --- |
| Order drafter | O1, O2, O3, O4, O5, O6, O7, O8, O9, O17, O18, O26, O30, O31 |
| Order data filler | O2, O3, O5, O10, O11, O12, O14, O15, O16, O25, O29, O35, H3 (H3 through the `ORDER_DATA_FILLER` group, B1) |
| Next hearing setter | O13, O27, O28, H4, H5 |
| Order signer | O19, O20, O21, O22, E1 (through `lib/esign`). Gujarat: O14 on a triggered order |
| Everyone in the courtroom | O2, O3, O23, O24, O29, O32, O33 |
| Parties | O2 (signed orders), O32, B4 |

---

## 8. Delivery plan (PRs, in order)

| PR | Content | Depends on | Done when |
| --- | --- | --- | --- |
| **P1** | Data move: `lib/orders/` data layer (`npm run new:data -- orders`, data-move PR template by hand, §4.1). Order records from the four `lib/employee` stores go behind `OrdersRepository`, the stores read and write through it, `order-shortcuts.ts` comes off the lint exception list, and the other three stop importing `browser-record.ts`. Data-move PR template. No `http.ts` methods | – | Sandbox works as today, with loading and error states. `npm run check:data-moves`, lint, typecheck and tests pass |
| **P2** | Courtrooms and order actions: `courtrooms()` in the employee or auth contract, backed by `GET court-roles/me/` (B1), returning each courtroom's `actions`. API mode takes `court` from it, with a courtroom picker when there are several, and gates the controls that run before an order exists on those actions (§3.1). Sandbox keeps the seat personas | `court-roles/me/` (merged) | Every later call has a `court`. Board, cause list, Pending orders and Templates controls follow the courtroom's actions |
| **P3** | `http.ts`: O2, O3, O23, O24. S5 list (tabs, search, paging, row actions, `my_action`), S6 read, S8 badge, Roznama dialog read, §5.6 page rendering. Retire *Sign selected* and `/sign-orders` in API mode | P1, P2 | Pending orders lists real orders. The badge matches. 304 is handled |
| **P4** | `http.ts`: O1, O4 to O9, O17, O18, O30, O31. Editor drafting: autosave with versions, live view lock, templates (renamed from shortcuts, filtered by the order's `case.case_type`, with the case-type choice and name pattern of §6.2.2.1), links (not connected until B3), type with the `E14025` dialog, title, send, move back, discard. New route `/employee/orders/[orderId]`. Rich-text normalisation | P3, B2 for hearing orders, B5 | A drafter can type and send. 412 recovery works. Text survives a round trip with formatting. A template for one case type appears only on orders of that type |
| **P5** | `http.ts`: O10 to O12, O14 to O16, O25, O29, O35. Order data: catalogue, item fields from `field_schema` (including `INTEGER`), the process recipients editor and warrant rules (§6.2.3.1), add, edit and remove, diary entry, mark complete with `E14012` mapping by `items[<position>]…` and per-entry codes (`E12xxx`), reopen, bulk items. H3 attendance through the hearings feature | P4, B11 on staging. B10 for real channel and police-station codes | A filler completes data, including a bailable warrant. Errors land on the right items and recipient rows |
| **P6** | `http.ts`: O13, O26, O27, O28. Next hearing in the order (all orders, §6.3) and on the cause list, bulk next hearing, bulk text. Remove the `next-hearing-entry` setting in API mode | P4, B2 | One value shows in both places. `warnings` shown |
| **P7** | `http.ts`: O19 to O22. E-sign start through `post-provider-form.ts`, and the `ORDER` branch of the existing `/esign/return` (E1 through `lib/esign`). Roznama edit and sign | P3, B7 | An order signed on staging returns `SIGNED` / `TRIGGERED`. `E14015` sign-again path works |
| **P8** | `http.ts`: O32 (+ B4 PDF). Case Orders tab for staff and parties, *View order*, download, and the S10 views moved onto O32 | P3, B4 | Staff see drafts and pending. Parties see signed only. PDF opens |
| **P9** | Outside-hearing creation: cognizance act buttons, the case header's *Generate order* and the application decision panel (including *Pass a different order instead*) through O1, with the `APPLICATION` preset and no `action` (§6.4), quick order reduced to send (§6.4) | P4, P6, B9 for application specifics | No draft is created on page load. Presets appear as removable items |

Each PR also answers its new contract methods in the sandbox (the data-seam rule) and adds unit
tests for the mapping (`lib/orders/data/*.test.ts`) and the domain helpers.

---

## 9. Testing

- **Unit (`node:test`):**
  - backend→app mappers: stages, tabs, statuses and actions;
  - `If-Match` header building, and 304 → `null`;
  - error-code to copy mapping;
  - rich-text checks before saving (no nested lists, no list in a table cell; `b`, `i` and `div` are left to the backend);
  - merging `OrderChanges` without `items` / `next_hearing` into the held order, and the `429` back-off;
  - the E1→O20/O22 decision in S7, including reloads after either confirm (signed file id already recorded);
  - mapping `E14012` field paths (`items[<position>].values.recipients[<i>].<key>`) onto items and recipient rows, with mixed `E14012` and `E12xxx` entries in one response;
  - `ProcessRecipients` ↔ `recipients[]` mapping: channel codes, `party_taking_steps` per recipient, a single police station, `new_destinations`;
  - `INTEGER` values sent as numbers;
  - template mapping (`html` ↔ `body`, `caseType` ↔ `case_type`) and the name pattern.
- **Against the backend (staging), per state profile (Kerala, Gujarat, Punjab & Haryana), with test users holding each order role at the courtroom (§3.1: staff list, court role, and the hearing groups):**
  1. Hearing order: start the hearing (0023), open the order, type in two browsers and see the lock, mark attendance, set the next hearing on the cause list and see it in the order, send.
  2. Fill data with a mandatory field missing and see `E14012` on the item. Fill it and mark complete.
  3. Sign with Aadhaar e-sign: the return route confirms the signature and the order is triggered, because the data was complete. Repeat with the data incomplete: the order is signed, then mark complete triggers it.
  4. Move back after a signing attempt, then confirm the old transaction: `E14015`. Reload `/esign/return` after a successful confirm: no error, the order shows signed.
  4a. Gujarat: sign a normal order with its data complete (it triggers), reload the return page: no `O22` is sent with the order's transaction. Then sign the Roznama and reload: no `O20` is sent.
  5. Gujarat: a triggered normal order produces a Roznama row. Edit the text, sign, and the row moves to triggered.
  6. Type change with links: the `E14025` dialog appears and the links are removed.
  7. Cognizance preset: one draft per click and none on reload. The next hearing defaults to the listed hearing. Changing it adds the Rescheduling item.
  8. Bulk text, bulk items and bulk next hearing: the skipped reasons shown are correct.
  9. Party account: the case Orders tab shows signed orders only, and O2 of a draft is 404.
  10. Templates: create one for *every case type* and one for `CHEQUE_BOUNCE`; both are offered on a cheque-bounce order. A second drafter sees neither. Renaming onto an existing name, ignoring letter case, gives `E14018`.
  11. Process items: add *Issue of summons* and see one default recipient per accused. Mark complete without channels gives `E14012` on `items[n].values.recipients[0].channels`. Add *Issue of warrants* as bailable without bond or sureties, then switch it to non-bailable with them filled, and see the `REQUIRED` and `NOT_ALLOWED` problems. A recipient from another case gives `E14011` on `values.recipients[0].recipient_id`.
  12. Roles per courtroom: a drafter assigned at Court 1 gets `403 E14019` from O1 in Court 2, and `404` on Court 2's orders unless Court 2 is on their staff list. The controls offered match `court-roles/me/`.
  13. Gujarat and Punjab & Haryana: O29 has no Long pending register items. Kerala: both are offered.
  14. Application preset: one *Application action* item on the application; the same preset with an `action` gives `400 E14011` on `preset.action`.
- **Regression:** `npm run dev:sandbox` still runs every flow on sandbox data.

---

## 10. Open questions

| # | Question | Proposed answer |
| --- | --- | --- |
| Q1 | Where should courtrooms and roles come from? (B1) | Courtrooms and order roles: `GET court-roles/me/` (§3.1). Still open: when hearings moves from Django groups to `hearings.*` court actions |
| Q2 | Can the live-view lock be backed by the backend instead of only advised by the frontend? | Keep it advisory (spec Q-12). `412` is the hard backstop |
| Q3 | *Use the items' title*: should `PATCH title {title: null}` reset `title_overridden`? | Yes, a small backend change. Until then, hide the button in API mode |
| Q4 | Should the quick order's one-click *Sign order* exist in API mode? | No: send only, then sign on Pending orders (roles and e-sign make one click impossible) |
| Q5 | Gujarat headline needs a Roznama count. Add `counts.roznamas` to O23 and O24? | Yes, small backend addition |
| Q6 | The *Order* excerpt column on *Order data to fill* needs text in `PendingRow`. Add `excerpt` (first ~120 chars)? | Yes, or drop the column |
| Q7 | When is bulk sign coming back (DSC)? | Hidden until a DSC module provides `record_signed_file` and a bulk endpoint |
| Q8 | `orders.live_poll_seconds` is configuration the frontend can't read | Hard-code 2 s. Expose it in O2 `meta` later if it ever changes |
| Q9 | Templates have no blanks any more (`SHC-03` dropped, `TMP-17`: no variables in the order text's templates). Should the editor still select a `[…]` on insert? | Keep it as an editor nicety. It is plain text to the backend |
| Q10 | A new user has no templates in API mode. Should the sandbox samples (catalogue one-liners, §138 orders) be offered? | Offer a one-time *Add sample templates* that POSTs them under slugified names, or have the backend seed a starter set. Product to choose |
| Q11 | A process item now takes several recipients. Should the dialog allow several people in one item, or keep one item per person? | Support a list (the default already names every accused in one item). One-person-per-item would need the frontend to split the default |
| Q12 | Where does court staff get each participant's address ids and the channel and police-station masters? (B10) | From `apps.processes` (spec 0028 #11.4) and a staff-visible case parties endpoint. Until then, the frontend's lists, marked temporary |
