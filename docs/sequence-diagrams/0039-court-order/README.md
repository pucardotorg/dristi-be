# 0039 Court orders: sequence diagrams

Sources: `spec/0039-court-order.md` and `src/apps/orders/` on `feat/court-order` at `0fac27e` (dristi-be), and the
court order screens in `dristi-fe-develop/apps/dristi-app/src` (order editor, Pending orders, cause list).

Every path is under `/api/v1/`. Errors use the standard shape. An order the caller may not see is
`404 E00105`, and a missing court action in the order's courtroom is `403 E14019`. These two are left off
the diagrams unless they matter to the step. `GET /orders/{id}/changes/` and `PATCH /orders/{id}/text/`
are also throttled per user (`ORDERS_CHANGES_THROTTLE_RATE`, `ORDERS_TEXT_THROTTLE_RATE`, `120/min` by
default), answering `429 E00110`.

## Files

| File | What it covers |
| --- | --- |
| `order-drafter/draft-in-a-hearing.md` | Open the hearing's order from the cause list, live view, type text, templates (formerly shortcuts), link documents, change type, title, send for signing, move back, discard, Next case |
| `order-drafter/draft-outside-a-hearing.md` | Cognizance orders (take cognizance, issue notice, dismiss case) and application orders, with presets |
| `order-drafter/bulk-text.md` | Cause list: *Add text to N orders* |
| `order-data-filler/fill-order-data.md` | Catalogue, add / edit / remove items (process items with per-recipient values, warrants), attendance, pending applications, diary entry, title, mark complete, reopen |
| `order-data-filler/bulk-order-items.md` | Pending orders: *Add order items* to several hearing orders |
| `next-hearing-setter/next-hearing.md` | Next hearing in the order, on the cause list's column, and in bulk from the cause list |
| `order-signer/sign-order.md` | Pending orders, open an order, Aadhaar e-sign, confirm, trigger on signature |
| `order-signer/sign-roznama-gujarat.md` | Gujarat: edit and sign the Roznama of a triggered normal order |
| `all-court-staff/pending-orders-and-case-orders.md` | Pending orders list, counts and badge, the case's orders, diary entries, party view |
| `system/trigger-and-workflows.md` | Trigger transaction, `run_order_workflows`, the hearing a process item is linked to, retries, sweep, admin retry, witness batta confirm-paid |

## Conventions

These follow the content conventions of the 0023 hearings and 0024 scrutiny diagrams. Unlike those (SVGs in folders named by staff title), these are Mermaid in Markdown, in folders named by court role:

- Folders are named by court role. The roles are held per courtroom, and which staff hold them depends on the state:

  | Role | Kerala | Gujarat | Punjab & Haryana |
  | --- | --- | --- | --- |
  | Order drafter | Magistrate, Bench clerk, Typist | Magistrate, Bench clerk, Typist | Magistrate, Reader, Steno |
  | Order data filler | Bench clerk, Typist | Bench clerk, Typist | Ahlmad |
  | Next hearing setter | Magistrate, Bench clerk, Typist | Magistrate, Bench clerk | Magistrate, Reader |
  | Order signer | Magistrate | Magistrate | Magistrate |

  This table is the product mapping from `court-roles.md` v10.16 (2026-11-27, on the `prds` branch). The copy in this repo's `PRDs/` is v10.3 and differs for Punjab & Haryana (there the Reader and Ahlmad both fill order data and the Typist sets the next hearing), so read the `prds` branch. The backend checks court actions, never roles (spec 0029): a court role is a bundle of actions assigned at a courtroom, and it applies in that courtroom only (`RLE-02b`).

  | Role | Court actions (`apps/orders/court_actions.py`, `apps/hearings/court_actions.py`) |
  | --- | --- |
  | Order drafter | `orders.edit_text`, `orders.send_for_signing`, `orders.move_to_draft`, `orders.discard_draft` |
  | Order data filler | `orders.fill_data`, `orders.mark_data_complete`, `orders.reopen_data` |
  | Next hearing setter | `hearings.set_next` |
  | Order signer | `orders.sign` |

  Reading a courtroom's orders needs no action: the courtroom must be on the person's staff list (`REG-35`). Hearings' own endpoints (attendance, start, end, pass over) still read the Django groups of `hearings/ports.py`, so an order data filler who marks attendance also needs the `ORDER_DATA_FILLER` group.

- `Frontend` and `Backend (orders)` are the main participants. `Backend (hearings)` is the 0023 module, called in-process by orders or over HTTP by the screen. Other modules (`E-sign module`, `Files`, `Worker`) appear only where they matter.
- A `FRONTEND:` note marks a place where the prototype screen differs from the API. The prototype calls no API today: every action writes browser storage.
- Versions travel as `If-Match: "t-<text_version>"` for text and `"d-<data_version>"` for order data. A mismatch is `412 E14002`.
  - `If-Match` is **optional**: with no header, no version check runs. It is read only by `PATCH text` (`t-`) and by the item POST / PATCH / DELETE, both next hearing PUTs and `PUT diary-entry` (`d-`). Every other endpoint ignores it.
  - A malformed value, or the wrong kind (`d-` on text), is `400 E00001` on field `If-Match`.
- *Open / complete / expire task* steps go through `orders/ports.py`, which only writes a log line today: no pending task is stored until the tasks module exists. The same goes for the case stage event and `record_outcome`.

## Frontend gaps to resolve, across all diagrams

1. No e-sign step on Pending orders: *Sign order* and the bulk *Sign {n} orders* are bare confirms, and *Sign Roznama* is a bare click. The API offers Aadhaar e-sign only, one order at a time, and no bulk or DSC endpoint yet.
2. `/employee/sign-orders` is a separate demo with a hard-coded signing queue and its own OTP, DSC and paper flows. Only its *Drafts* tab reads the live order stores; signing there is not connected to Pending orders. *Signed on paper and uploaded* is in no PRD and has no API. Its rail row is already hidden for the Magistrate, Typist and Ahlmad seats.
3. The editor enforces no roles. The API gates every action by role (`allowed_actions` in the detail response).
4. No live view and no read-only lock while someone types. The API offers `GET /orders/{id}/changes/` and `editing`.
5. Changing the type gives no warning about linked documents (`409 E14025`).
6. *Use the items' title* brings back the automatic title from the items. The API has no such reset: it refuses a blank title and never returns to the automatic one once it is overridden.
7. Send for signing checks no attendance on the screen. The API refuses with `409 E14007`.
8. The cognizance preset's *Scheduling of hearing* moves into the next hearing, but orders outside a hearing have no next hearing field on the screen. The API needs a settled next hearing to send (`E14006`).
9. Pending orders has no search or paging. The API has `search` and `page`.
10. The case's Orders tab shows published orders only, to staff and parties alike. The API gives staff every order except discarded ones.
11. Shortcuts live in the browser (`localStorage`), with samples. The API keeps them as **templates** on the server (`/templates/`): per person, for one case type or every case type, with a lower-case slug name. A new user starts with none.
12. A process item on the screen names one `person`, keeps a separate *Party directed to take steps* field, mixes addresses, mobiles and emails in `destinations`, and keys police stations by address. The API takes a `recipients` list (one entry per person, with its own `party_taking_steps`, channel codes such as `SMS`, postal `addresses`, `new_destinations` and one `police_station`), and refuses the old flat `party_names` / `party_taking_steps`.
13. *Issue of warrants* has no warrant type, bond amount or sureties on the screen. The API requires `warrant_type`, and for a bailable warrant `bond_amount` and `sureties` (an `INTEGER`), at Mark complete. *Issue of notice* offers three dummy notice types; the API accepts only `DELAY_CONDONATION`.
14. The screen has four application items (*Accept application*, *Reject application*, *Acceptance of bail*, *Dismiss application*), a pinned *Application* item whose outcome dialog holds the decision, and pending-application *Accept* / *Reject* on a hearing order kept outside the items. The API has one contextual *Application action* item (catalogue #27), at most one per application. Its outcome questions belong to the applications module (spec 0033 #8.2), and the `APPLICATION` preset takes no `action`.
15. The screen offers *Moving case to / out of long pending register* in every state. The API offers them in Kerala only (the catalogue's *States*): elsewhere they are left out of the catalogue and refused (`409 E14008`).
16. Application orders open as the state's alternative type on the screen (Gujarat Roznama, Punjab & Haryana Zimni). Outside a hearing the API preselects Normal unless `onboarding` is true, which is what order-generation `OTY-03` asks for: the screen should change.
17. The editor's `execCommand` writes `b`, `i` and `div`. The API rewrites them to `strong`, `em` and `p` before sanitising, so that formatting survives. Alignment and `span` are still dropped.
