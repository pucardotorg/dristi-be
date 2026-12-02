# 0040 — Access Control: Profiles, Court Roles and Per-API Access

## Status

Proposed

Builds on `main` (`53e7231`). The case access helpers in #4 land with the
filing PR on `enhancement/filings_roles` (`apps/cases/access.py`); this spec
takes them as the starting point and extends the same rules to every module.

## References

- PRDs:
  - `court-roles.md`: `RLE-00`–`RLE-09`, §2, §3.
  - `efiling-handover.md`: §3 `ROLE-01`–`ROLE-08`, §4 `LIFE-13`, `LIFE-14`, `FIL-06`, `SIG-03`, `SIG-07`, `OTH-3`, §14, §16.3 `DCM-9`/`DCM-10`, §21.
  - `join-a-case-handover.md`: `JOIN-01`, `JOIN-07`–`JOIN-64`.
  - `view-case-handover.md`: `ASM-02`, `ACT-01`, `ACT-02`, `DET-12`, `ORD-04`–`ORD-06`.
  - `scrutiny-registration-handover.md`: §2, §4, §8, `SCR-01`–`SCR-16`.
  - `account-creation-handover.md`: §2, `REG-08`, `REG-21`–`REG-38`, `REG-62`.
  - `order-generation.md`: `ROL-01`–`ROL-06`, `SGN-01`–`SGN-06`, `PUB-02`, §11.
  - `process-handover.md`: `PRC-03`, `PRC-06`, `STP-01`, `STP-02`, `DSP-02`–`DSP-11`, `FEE-06`, `SVC-*`.
  - `application-lifecycle.md`: `ALC-04`–`ALC-29`.
  - `document-submission.md`: `DSB-04`–`DSB-18`.
  - `a-diary.md`: `ADY-07`, `ADY-09`, `ADY-12`.
  - `office-management-handover.md`: `OFC-01`–`OFC-54`.
  - `pending-tasks-handover.md`: attribute 10.
  - `signing-methods.md`: `SGM-05`.
  - `bulk-filing.md`: `BLK-01`, `BLK-02`.
- Specs:
  - [`0000`](0000-api-coding-spec.md) §9 (errors);
  - [`0005`](0005-registration-and-login.md);
  - [`0010`](0010-simple-requests-flow.md);
  - [`0011`](0011-case-workflows.md) #7.5;
  - [`0015`](0015-cdac-esign.md);
  - [`0017`](0017-orders-management.md);
  - [`0021`](0021-case-filing-api.md) §7, §9.6;
  - [`0023`](0023-hearings.md);
  - [`0024`](0024-scrutiny.md);
  - [`0025`](0025-data-seeding-command.md);
  - [`0028`](0028-warrant-and-summons.md) §2, §11;
  - [`0029`](0029-court-roles.md);
  - [`0033`](0033-applications.md) §2;
  - [`0039`](0039-court-order.md).

> **Scope note.** This spec decides **who may call which API, in every
> module**: the caller's profile, how they relate to the entity, and, for
> court staff, the actions their role grants. It does not add a permission
> engine. The court side keeps spec 0029 (actions, roles, assignments,
> `organizations.access`). The litigant side gets one module per owning app,
> starting with `apps.cases.access`. What follows is the rule set every module
> applies, the per-module API matrix, and the changes needed to make the code
> match.

## Terminology

| Term | Meaning |
| --- | --- |
| **Profile** | The front-end account type: Litigant, PoA holder, Advocate, Clerk (`users.Role`), plus the party-in-person (PiP) case a litigant plays. One user may act through several profiles (`ASM-02` profile switcher). |
| **Relationship** | How a user reaches a case: filer (`Case.created_by`), active `CaseParticipant` linked to their `Person`, active `Representation` as advocate, or (later) office access granted by an advocate (`OFC-03`). |
| **Side** | Complainant side (complainants, their PoA holders, their advocates) or accused side (accused, their PoA holders, their advocates). Witnesses belong to no side for access. |
| **Filing side** | The complainant side plus the filer: who may change a filing (spec 0021 §9.6, `ROLE-06`). |
| **Action** | A fine-grained court act declared in code by its owning module (`scrutiny.forward`, `orders.sign`). Spec 0029 #3. |
| **PRD role** | A named bundle of actions in `court-roles.md` §2 (Order drafter, Process signer…). In code, a display group on actions. |
| **Staff title / `CourtRole`** | Magistrate, Bench clerk, Typist…: a data row bundling actions, seeded per state (`court-roles.md` §3, spec 0029 #4). |
| **Court reader** | Court staff who may read a case (`RLE-06`): before a courtroom applies, anyone holding an establishment action there. After, the courtroom's staff list. |
| **System admin** | A person who operates the deployment (accounts, roles, master data) through Django admin and management commands. Not a court role. |

## Context

Each module checks access its own way today, and the checks do not agree.
The full inventory is in Appendix A.

- **Cases** (on `main`) has three rules in one app:
  - owner-only (`created_by`) for lists and writes;
  - "filing side" for signing and return to draft;
  - filing side **or** the global Django permission `cases.view_case` for the preview.

  A co-complainant can preview but not edit. An accused, a judge or a registrar gets 404 on the case's own details and documents. The filing PR replaces this with `require_case_viewer` / `require_case_editor`.
- **Who counts as "on the case" differs.**
  - Payments: any party plus advocates of any party, with `end_date` / `to_date` checks.
  - `cases.selectors.case_ids_visible_to`: the same set, but `is_active` only.
  - Case filing: complainant side only.
- **The court side has three generations of checks.**
  - Scrutiny and orders use spec 0029 actions.
  - Hearings still reads **Django groups** (`HEARING_CONTROLLER`, `NEXT_HEARING_SETTER`, `ORDER_DATA_FILLER`), pinned to `SCRUTINY_ESTABLISHMENT_ID`.
  - Registration approval routes by the `BAR_ID_APPROVER` group.
  - Spec 0028 (processes) names its own roles and helpers that do not exist.

  So a judge can see a case's hearings and orders but not, on `main`, the case itself.
- **Reading is decided three ways.**
  - Scrutiny: any stage action at the round's establishment.
  - Orders: on the courtroom list.
  - Hearings: any of the groups.

  `RLE-06` defines one rule (spec 0029 `is_court_reader`).
- **Superusers and staff have ad-hoc bypasses.**
  - `dristi_requests` lets `is_staff` / `is_superuser` see every request.
  - The case preview lets any `cases.view_case` holder in.
  - Payments' collection desk uses model permissions.

  Nothing says what a system admin may do, and no PRD defines one.
- **Default gates differ.**
  - esign drops the approval and terms gates.
  - `dristi_requests` and the API changelog are signed-in only.
  - Locations and organizations allow anonymous reads.
  - Esign entity types with no registered authorizer (summons, warrant, notice, judgement, vakalatnama, application, other) let **any registered user** sign any file.
- **State differences are not modelled.**
  - No `Organization` carries a state.
  - The deployment's state is one configuration value (`tenant.state_code`).
  - Court roles are seeded only in `data/seed/example/`.

  `court-roles.md` §3 gives different title→role tables for Kerala, Gujarat and Punjab & Haryana.

## Goals

- One rule set for every module: profile + relationship for parties, actions for court staff, a defined and audited scope for system admins.
- A per-module matrix of who may call each API, grounded in the PRDs, that new endpoints extend.
- Court-side differences between states expressed **only as data** (seeded `CourtRole` rows), never in code.
- Every check is server-side and in one place per module. Responses that offer actions return `allowed_actions` computed by the same checks.
- Consistent refusals: not visible is `404`, visible but not allowed is `403` with the module's code.

## Non-goals

- A generic policy engine or ABAC library. Spec 0029 rejected `django-rules` and `drf-access-policy`; that holds.
- Office management (advocate ↔ clerk/junior sharing, `OFC-*`). This spec reserves its place in the rules (#5.4) and leaves the model to its own spec.
- Several states in one deployment (spec 0029 P-1). #6.1 says what changes if that is ever needed.
- HRMS employee provisioning (`REG-30`–`REG-34`).
- Field-level redaction beyond the identity-proof rule (C-4).

---

## Proposed changes

### 1. Rules every module follows

| # | Rule |
| --- | --- |
| **A-1** | **Not visible → `404` `E00105`.** A caller who cannot see an entity is told it does not exist: outsiders, staff of another court, the accused before a case is filed. |
| **A-2** | **Visible but not allowed → `403`** with the module's own code (`E09008` scrutiny, `E10025` hearings, `E12015` processes, `E14019` orders). Never `403` for something the caller cannot see. |
| **A-3** | **View and act are separate checks.** Reading never implies writing. Every write checks its own rule even when the caller could read. |
| **A-4** | **Relationships must be live.** A participant is counted while `is_active` and `end_date` is empty or in the future. A representation counts while `is_active` and `to_date` is empty or in the future. Removal takes effect at once (efiling §3 [OWNER]). |
| **A-5** | **Court access is per court.** A role assignment is at an establishment or courtroom (`RLE-02b`). A judge of courtroom A has nothing in courtroom B, and nothing in another establishment. |
| **A-6** | **Code checks actions, never titles.** No `if role == JUDGE`, no group names, no `is_staff` for court work (`RLE-08`, spec 0029 #7). |
| **A-7** | **Reading is not a role** (`RLE-06`). Court staff read through `organizations.selectors.is_court_reader` only. |
| **A-8** | **One place per module.** Each app has an `access` module, or `permissions` for apps that already have one. Views and services call it, and `allowed_actions` is built from it. Front ends never hard-code who may act. |
| **A-9** | **Fail closed.** A missing grant means nobody may act (`403`). An entity type with no authorizer cannot be signed. A new endpoint inherits the default gates until it says otherwise. |
| **A-10** | **System admins have no API bypass** (#9). Admin work goes through Django admin and management commands, each change audited. |

### 2. The default gates

Every endpoint runs `REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]` in this order:
1. signed in (`E00102`);
2. registration finished (`E01006`);
3. not awaiting approval (advocate or clerk PENDING/REJECTED, `REG-24`);
4. current terms accepted (`E01007`).

An endpoint opts out only for a reason written next to the opt-out:

| Opt-out | Endpoints | Why |
| --- | --- | --- |
| `AllowAny` | OTP request, sign-up, sessions, password reset; CMS pages; public configuration; languages; health; payment and e-sign provider callbacks (signature-verified) | Reached before sign-in, or by a provider |
| Signed-in only | `users/me/`, terms acceptance, profile creation, resubmission; `dristi-requests/` (a registration's own request must work while it is pending); API changelog | Part of finishing or fixing a registration |
| `IsAuthenticatedOrReadOnly` | `locations/`, `organizations/` reads | Pincode prefill and court pickers before sign-up |

Changes:
- **G-1:** the esign endpoints (`initiate`, methods, transactions, retry, complete) use the full default gates. They currently skip the approval and terms gates.
- **G-2:** `/api/schema/` and `/api/docs/` require sign-in in production (`SERVE_PERMISSIONS`). They stay open locally.

### 3. Profiles and how they reach a case

| Caller | Reaches a case through | Defined in |
| --- | --- | --- |
| Anonymous | nothing | — |
| Registered user with no relationship | `GET /cases/by-number/{n}` (metadata of a REGISTERED case, to join; `JOIN-10`, `JOIN-11`) | 0021 |
| **Filer** | `Case.created_by` | 0021 §9.6 |
| **Complainant / PiP** | active `CaseParticipant(COMPLAINANT)` whose `Person.user` is them | `ROLE-03/05` |
| **PoA holder** | active `CaseParticipant(POA_HOLDER)` with an active `PoaMandate` | `ROLE-04`, `JOIN-31` |
| **Accused / PiP** | active `CaseParticipant(ACCUSED)` linked by claiming or joining | `JOIN-28` |
| **Advocate** | active `Representation` of a party (`ROLE-01`); a joining advocate only once the vakalatnama is paid (`JOIN-54`, `JOIN-55`) | 0020 §6 |
| **Clerk / junior** | office access from an advocate (`ROLE-02`, `OFC-03`). **Not modelled**: no case access until it is (#5.4) | — |
| **Witness** | none. A witness is data, not a user of the case | — |
| **Institution representative** | as the complainant participant who acts for the institution (`OTH-3`). No separate profile | — |

The front-end rules are the same in every state: they follow the
relationship, not the deployment.

### 4. Case access (`apps.cases.access`)

These are the shared case checks other apps call. The filing PR adds the first two.

| Function | Rule | Refusal |
| --- | --- | --- |
| `require_case_viewer(case_id, user)` | The filing side from the first draft. Every party on either side and any party's advocate **once filed** (`filed_at` set; `case_ids_visible_to`). Court readers (#6.3). | 404 `E00105` |
| `require_case_editor(case_id, user, *, editable=True)` | The filing side, whoever created the case (`ROLE-06`, `ROLE-07`). With `editable`, also `ensure_editable` (0021 §7). Transitions, signing and return-to-draft pass `editable=False`. | 404, then 409 `E07001` |
| **New** `visible_case_ids(user)` | Lazy queryset: the user's own cases (`case_ids_visible_to`, including drafts where they are on the filing side), the cases of every court where they are a court reader, nothing more. Every list endpoint filters by it. | — |

Changes:
- **C-1:** `case_ids_visible_to` applies A-4 (end and to dates), and payments' `access.py` reuses it instead of its own copy.
- **C-2:** `GET /cases/` lists `visible_case_ids(user)` (filter `?created_by=me` kept for "My drafts"). It currently lists owned cases only.
- **C-3:** delete-draft, when built, is creator-only while `DRAFT_IN_PROGRESS`, `PENDING_SIGN` or `PENDING_PAYMENT` (`LIFE-14`).
- **C-4:** an identity-proof document (`IDENTITY_PROOF`) is visible to the filing side and court readers only, never to the accused side (`DCM-9`, `DCM-10`). The same holds in the complaint PDF bundle served to the accused side, and in `JOIN-16`'s pre-join download.

### 5. Litigant-side matrix per module

✓ = allowed, ✗ = refused (404 if they cannot see the entity, else 403), — = not applicable.

#### 5.1 Case filing (`apps.cases`, spec 0021)

| API | Filer / complainant / PoA | Complainant's advocate | Accused / PoA / advocate | Witness | Court reader |
| --- | :-: | :-: | :-: | :-: | :-: |
| `POST /cases/` (start a draft session) | any registered user | ✓ | ✓ | ✓ | ✓ |
| `GET /cases/{id}/`, details, documents, evidence, affidavit, participants, representations, PoA mandates, complaint PDF | ✓ | ✓ | ✓ **once filed** | ✗ | ✓ (#6.3) |
| Writes: details, affidavit, parties, contacts, documents, evidence, advocates, PoA | ✓ while editable | ✓ | ✗ | ✗ | ✗ |
| `validate`, `submit-for-signing`, `submit-for-payment`, `submit-for-scrutiny`, `return-to-draft` | ✓ | ✓ | ✗ | ✗ | ✗ |
| `complaint-pdf/signing`, `participants/{id}/sign` | ✓ the signatory only (`SIG-03`; a clerk never, `ROLE-08`) | ✓ (own signature) | ✗ | ✗ | ✗ |
| Corrections (`cases/{id}/corrections/…`) | ✓ | ✓ | ✗ | ✗ | ✗ |

#### 5.2 Join a case

| API | Who |
| --- | --- |
| `GET /cases/by-number/{n}` | any registered user; metadata only (`JOIN-10`, `JOIN-11`) |
| Access-code check and pre-join view or download (`JOIN-15`, `JOIN-16`) | a registered user holding the 6-digit code; identity proofs excluded (C-4) |
| Join as accused / PoA / advocate | per `JOIN-18`–`JOIN-61`: an advocate account sees Advocate, Litigant and PoA; a litigant account sees Litigant and PoA. One PoA per party; an accused PiP only with no advocate on record. The advocate's access starts at vakalatnama payment. |

#### 5.3 Documents, applications, payments, processes, orders, hearings: party side

| Module | View | Act |
| --- | --- | --- |
| **Documents** (`DSB-*`) | all parties once Submitted (`DSB-06`); drafts by their author's side only | submit: anyone with case access (`DSB-04`); sign: advocate or PiP, never a clerk (`DSB-18`) |
| **Applications** (0033 §2.1) | the filer side from submission; the other side after onboarding (`ALC-17`) | draft: advocate, PiP or their clerk (`ALC-27`); sign: only the "Raised by" person (`ALC-28`); pay: anyone on the same side (`ALC-29`); objection: the other side only (`ALC-12`, `ALC-24`). Bail is accused-only; Delay condonation is complainant-only. |
| **Payments** (0017) | demands of cases the user can view as a party | pay: any party of the case, or their advocate; cancel a demand or payment: its creator (`E06022`, `E06017`). The collection desk is a court action (#6.2, P-6). |
| **Processes** (0028) | the case's process register, as a party once filed; recipients' contact details only to the court and to the side that gave them (Q-7) | pay court-fee balance and hand in the envelope: the party directed to take steps (`FEE-06`, `STP-01`); cannot close the envelope task (`STP-02`) |
| **Orders** (0039) | parties: signed / published orders (`PUB-02`, `ORD-04`) | `confirm-paid` on an item: the paying side |
| **Hearings** (0023) | parties: announced hearings of their cases | none |
| **E-sign** (0015) | own transactions | sign only what the entity's authorizer allows; **no authorizer → refuse** (A-9). Authorizers are required for CASE_FILING, ORDER, APPLICATION, VAKALATNAMA, SUMMONS, WARRANT, NOTICE, JUDGEMENT. |
| **Notifications** | own only | own only |
| **PDF jobs** | own only | `pdf/render/`: templates marked public in the PDF registry only (Q-5) |

#### 5.4 Clerks and juniors

Until office access is modelled, a clerk has **no case access** and nothing
here grants it. When it is modelled (`OFC-03`: per case, "all cases" or
"specific cases"), an office member gets their advocate's rights on the shared
cases **except signing** (`ROLE-08`, `OFC-06`). They cannot share onward
(`OFC-53`). `require_case_viewer` and `require_case_editor` take the shared
cases into account with no change to callers.

`ROLE-02` (every case of the advocate) and `OFC-03` (per case) disagree.
This spec follows `OFC-03`, which is the later document (Q-1).

### 6. Court side

#### 6.1 State: one deployment per state

Each state runs its own deployment with one establishment (`RLE-00`). The
deployment's state is `tenant.state_code` (core configuration). Therefore:

- **Per-state grants are the deployment's seeded `CourtRole` rows.** A state's titles and the actions each holds are seeded from `data/seed/<state>/court_roles.toml` and `court_role_actions.toml` (spec 0025), then edited in admin without a release (`RLE-03`).
- **No `state_code` lookup happens at request time,** and no state column is added to `Organization`. The caller never supplies a state.
- **If P-1 ever puts several states in one deployment,** the change is local to spec 0029:
  - add `CourtRole.state` (or seed roles per establishment, which 0029 already supports through `CourtRole.establishment`);
  - resolve an assignment's role set by the court's state.

  No module's checks change, because they already ask `can(user, action, court_id)`.

#### 6.2 Actions by module

Every action is declared by its owning module (spec 0029 #3) and checked
through `organizations.access.require` / `selectors.can`. The table maps each
PRD role (`court-roles.md` §2) to the actions that implement it.

| PRD role | Level | Actions | Declared |
| --- | --- | --- | --- |
| Account approver | E | `requests.approve_registration`, `requests.reject_registration` | **to declare** (`dristi_requests`); waits on 0029 P-3 |
| Scrutiny officer | E | `scrutiny.flag`, `scrutiny.send_back`, `scrutiny.forward` | ✓ |
| Case registerer | E | `registration.register`, `registration.send_back` | ✓ |
| Order drafter | C | `orders.edit_text`, `orders.send_for_signing`, `orders.move_to_draft`, `orders.discard_draft` | ✓ |
| Order data filler | C | `orders.fill_data`, `orders.mark_data_complete`, `orders.reopen_data`; also hearing attendance (`ROL-02`) and process recipients (`PRC-03`) | ✓ (attendance moves to `orders.fill_data`, #8) |
| Next hearing setter | C | `hearings.set_next` | ✓ (hearings' own reschedule/cancel move to it, #8) |
| Order signer | C | `orders.sign` | ✓ |
| Hearing controller | C | `hearings.start`, `hearings.end`, `hearings.pass_over` | **to declare** (`hearings`) |
| Application onboarder | C | none of its own: onboarding and decision dates are order acts (0033 §2.2) | — (Q-4) |
| Envelope receiver | C, scoped | `process.receive_envelope` | **to declare** (`processes`) |
| Process signer | C, scoped | `process.sign` | **to declare** |
| Process dispatcher | C, scoped | `process.send`, `process.recall`, `process.resend` | **to declare** |
| Process reporter | C, scoped | `process.record_outcome` | **to declare** |
| Evidence marker | C | `documents.mark_evidence` | **to declare** (with document submission) |
| A-Diary editor | C | `a_diary.edit_entry` | **to declare** (`orders` owns diary entries today: `orders.fill_data`) |
| A-Diary signer | C | `a_diary.sign` | **to declare** (orders' `roznama/sign` checks `orders.sign` today) |

Scoped actions (`RLE-09`) carry a scope of process types × channels,
stored on the role-action row (spec 0029 #5.5). An unscoped grant covers
everything.

#### 6.3 Reading on the court side (`RLE-06`)

There is one rule: `organizations.selectors.is_court_reader(user, establishment_id, courtroom_id)`.

| Entity | `establishment_id` | `courtroom_id` |
| --- | --- | --- |
| Case in scrutiny or registration | `Case.establishment_id` | none (registration happens at the establishment, `SCR-07`) |
| Registered case and everything under it (hearings, orders, processes, applications, documents) | its establishment | `Case.court_id` (the courtroom chosen at Forward, `SCR-16`) |
| Pending lists (orders, processes, hearings board, A-Diary) | — | the courtroom being listed; the caller must be on its list |

Changes:
- **R-1:** scrutiny's `court_case` and hearings' `require_staff` call `is_court_reader` instead of their own rules. Orders already does.
- **R-2:** court lists filtered to "my courtrooms" use `courtrooms_of(user)` (spec 0029 #6) instead of `SCRUTINY_ESTABLISHMENT_ID`.
- **R-3:** P-5 (do establishment holders keep reading after registration) stays open. The cases API follows the selector literally.

#### 6.4 Court-side API matrix

R = court reader (#6.3); action names per #6.2. Refusals: 404 when not a reader, 403 with the module's code when a reader lacks the action.

| Module | API | Needs |
| --- | --- | --- |
| **Registration approval** (`dristi_requests`) | list and decide pending advocate/clerk registrations | `requests.approve_registration` / `reject_registration` at the establishment (`REG-21`–`REG-23b`). Until declared: the `BAR_ID_APPROVER` group (stop-gap, 0029 #10.2) |
| **Scrutiny** (0024) | `GET scrutiny/`, `scrutiny/{id}/`, history | R + any scrutiny-stage action (list: `403 E09008` → make it an empty list for readers without one, Q-8) |
| | start, flags, send-back, forward, register-at-scrutiny | the matching action; register-at-scrutiny needs `scrutiny.forward` + `registration.register` (`SCR-11`) |
| **Registration** (0024) | `GET registration/`, `registration/{id}/`, start, register, send-back | R + `registration.*` |
| **Hearings** (0023) | lists, board, calendar, counts, scheduling queue, `GET hearings/{id}` | R on the courtroom |
| | start, pass over, end, bulk action, board reorder | `hearings.start` / `pass_over` / `end` |
| | reschedule, cancel, bulk reschedule, calendar entries, next hearing | `hearings.set_next` |
| | attendance | `orders.fill_data` |
| **Orders** (0039) | `GET orders/{id}`, changes, pending, diary entries, items | R on the courtroom (drafts and pending-signature orders are court-only, `ORD-05`, `ORD-06`) |
| | create, text, title, type, documents, discard, send for signing, move to draft | `orders.edit_text` / `send_for_signing` / `move_to_draft` / `discard_draft` |
| | items, next-hearing, diary entry, data complete / reopen | `orders.fill_data` / `mark_data_complete` / `reopen_data`; next hearing `hearings.set_next` |
| | sign, sign/confirm | `orders.sign` |
| | roznama sign | `a_diary.sign` once declared (`orders.sign` until then) |
| | templates CRUD | `orders.edit_text` anywhere (`SHC-07`) |
| **Processes** (0028) | `GET /processes/`, counts, `{id}` | R on the courtroom |
| | envelope, sign (+confirm), send, recall, resend, outcome | `process.receive_envelope` / `sign` / `send` / `recall` / `resend` / `record_outcome`, within scope; sign-and-send needs both `process.sign` and `process.send` (`DSP-02`, `E12012`) |
| **Applications** (0033) | read submitted applications | R |
| | onboard, decide, set decision date | via orders' actions (0033 §2.2) |
| **Documents** | mark as evidence | `documents.mark_evidence` (`DSB-12`–`DSB-14`, `DET-12`) |
| | court submits a document | R on the courtroom (`DSB-04`; Q-6) |
| **Payments** collection desk (0017) | list / confirm / cancel collections | today: model permissions `payments.*_payment_collection`. Target: a declared action (Q-9) |
| **Cases** (0021) | every filing read | R (#4); never a write |

#### 6.4.1 Signing as a court act

Court e-sign authorizers check the same action as the endpoint:
- orders: `orders.sign`;
- processes: `process.sign`;
- A-Diary: `a_diary.sign`.

Signing methods per state (`SGM-05`) narrow *how* to sign, never *who*.

#### 6.5 Per-state seeds

The deployment seeds its titles from `court-roles.md` §3. Each row below is a
`CourtRole` holding the actions of the listed PRD roles (#6.2), with the
stated scopes:

| Title | Kerala | Gujarat | Punjab & Haryana |
| --- | --- | --- | --- |
| Magistrate | Case registerer, Order drafter, Next hearing setter, Order signer, Hearing controller, Application onboarder, Process signer *(warrants)*, Evidence marker, A-Diary editor, A-Diary signer | same as Kerala | same as Kerala |
| Scrutiny officer | Scrutiny officer, Evidence marker | Scrutiny officer, **Account approver**, Evidence marker | Scrutiny officer, Evidence marker |
| Bench clerk / Reader | Order drafter, Order data filler, Next hearing setter, Hearing controller, Application onboarder, Envelope receiver, Process signer *(all but warrants)*, Process dispatcher and Process reporter *(all but e-Post)*, Evidence marker | same as Kerala | same as Kerala |
| Typist | Order drafter, Order data filler, Next hearing setter, Evidence marker | Order drafter, Order data filler, Evidence marker | Order drafter, Next hearing setter, Evidence marker |
| Steno | — | — | Order drafter, Evidence marker |
| Ahlmad | — | — | Order data filler, **Account approver**, Evidence marker |
| Post officer | Process dispatcher and Process reporter *(e-Post)*, Evidence marker | same as Kerala | same as Kerala |

Files:
- `data/seed/kerala/court_roles.toml` and `court_role_actions.toml`
- `data/seed/gujarat/` (same two files)
- `data/seed/punjab_haryana/` (same two files)

`data/seed/example/` stays as sample data.

**Kerala has no Account approver holder** in the PRD (`court-roles.md`
v9.3). As seeded, nobody in Kerala can approve advocates (Q-2). The system
check in #7 reports it.

### 7. System checks

| Check | Fires when |
| --- | --- |
| `organizations.W005` | A declared action is held by **no assignment** in the deployment. Each module's actions are listed, for example "nobody can `orders.sign`". |
| `organizations.W006` | A courtroom has staff but nobody holding the courtroom-level actions that its open work needs (orders, processes, hearings) |
| `esign.E002` | An esign entity type in use has no registered authorizer (A-9) |
| existing | `hearings.W001`, `scrutiny.W001`/`E002`, `organizations.W001`–`W004`, `E001`, `E003` |

### 8. Changes per module

| Module | Change |
| --- | --- |
| `cases` | The filing PR (`require_case_viewer` / `require_case_editor`). Then `visible_case_ids` and `GET /cases/` (C-2), C-1, C-4. Drop the `cases.view_case` read. |
| `payments` | `access.involved_cases` calls `cases.access` (C-1). Collection desk to an action (Q-9). |
| `hearings` | Replace `ports.court_roles` (Django groups) with 0029 actions: declare `hearings.start` / `end` / `pass_over`, use `hearings.set_next` for reschedule, cancel and calendar, and `orders.fill_data` for attendance. Reading via `is_court_reader` (R-1). Drop the `HEARING_CONTROLLER`, `NEXT_HEARING_SETTER` and `ORDER_DATA_FILLER` groups from `data/seed/core/auth/groups.toml`. |
| `scrutiny` | `court_case` reads via `is_court_reader` (R-1). List refusal per Q-8. |
| `orders` | Checks move from views into services, as 0029 #7 asks. `roznama/sign` to `a_diary.sign` when declared. Rename `permissions.is_staff` to `is_courtroom_reader`. |
| `dristi_requests` | Declare `requests.approve_registration` / `reject_registration` and route approvers by `action_holders` (0029 #10.2, after P-3). Replace the `is_staff or is_superuser` list bypass with the model permission `dristi_requests.view_all_requests`, for Django admin only. Let an approver read the request they decide (currently 404 on `GET dristi-requests/{id}/` while they may download its documents). |
| `processes` (0028) | Declare the five scoped actions. Replace `holds_process_role` / `process_role_holders` with `selectors.can` / `action_holders`. 0028 §2 is updated to match. |
| `applications` (0033) | §1.2's "Django groups named after the PRD role" is updated to 0029 actions. |
| `esign` | Full default gates (G-1). Authorizers for every entity type in use; refuse otherwise (A-9, `esign.E002`). |
| `pdf` | `pdf/render/` limited to templates marked public (Q-5). |
| `users` | System admin scope (#9). |
| `data/seed` | Per-state court role seeds (#6.5). |

### 9. System admin

No PRD defines a system admin. Employees, courtroom lists and roles are
created "by admin, backend only" (`REG-30`, `REG-38`, `RLE-03`). This spec
defines the scope:

- **Who:** a Django user with `is_staff` and the admin model permissions for what they operate. A superuser is reserved for the deployment's operators.
- **May:**
  - create and deactivate employee accounts;
  - assign courtroom lists and court roles (spec 0029 admin);
  - seed and edit master data (court roles, configuration, CMS, templates);
  - view any record **in Django admin**;
  - run management commands (seed, payment reconciliation).
- **May not:**
  - act as a court: `is_staff` and `is_superuser` grant no action (spec 0029 #6; `organizations/selectors.py`);
  - sign, decide or file on anyone's behalf;
  - use the API with elevated reads. A-10: no `is_staff` or `is_superuser` branch in any API view or service.
- **Audit:** every admin change is in the model's history (spec 0004) and the Django admin log. Admin views of case records are logged as structured events (`event=ADMIN_VIEW`, spec 0027). A state needing read-only oversight gets a court role, not admin rights.
- **World-wide:** a deployment serves one state, so "world-wide" means every establishment of the deployment. Cross-deployment administration is outside the application.

### 10. Testing

- **Rule tests** per module, in each app's tests:
  - not visible → 404;
  - visible without action → 403 with the module code;
  - action held at another court → 404;
  - ended relationship → 404 (A-4).
- **One matrix test per module**, parametrised over the profiles in #3 and the APIs in #5 / #6.4. It uses the scrutiny test factories' `make_user(*duties, at=…)`.
- **Seed tests:**
  - each state's seed loads with `--strict`;
  - every action it names is declared;
  - Kerala's seed reproduces today's `example` behaviour;
  - `organizations.W005` lists Kerala's missing Account approver.
- **Isolation test:** no module outside `organizations` reads `user.groups`, `is_staff` or `is_superuser` for authorization (the `dristi_requests` admin permission excepted). Modelled on `test_no_role_checks.py`.

## Design decisions

| Decision | Instead of | Why |
| --- | --- | --- |
| Per-state grants are each deployment's seeded `CourtRole` rows | A role→action table keyed by state, resolved case → court → state at request time | One state per deployment (`RLE-00`). State is already deployment configuration, and 0029 roles are already data. A state column would be a second source of truth. |
| `404` for not visible, `403` for visible but not allowed | `403` everywhere | Does not disclose that a case exists. Matches cases, orders and hearings today. |
| The filing side edits, whoever created the case | Creator-only edits | `ROLE-06`, `ROLE-07` |
| The accused side reads only once filed | Reads from the draft | A claimed accused would see an unfiled draft (0021 §9.6). `JOIN-28` access is to a filed case. |
| Clerks get nothing until office access exists | `ROLE-02`'s "all cases of my advocate" through a guessed mapping | No clerk↔advocate link exists. `OFC-03` (per case) is the newer rule. |
| System admin has no API bypass | Superuser reads everywhere | No PRD asks for it. Bypasses are where today's rules diverge, and admin reads are auditable in one place. |
| Hearings moves off Django groups | Keeping groups for hearings | Groups are deployment-wide, cannot say which court, and break `RLE-08`. |

## Open questions

| # | Question | Blocks |
| --- | --- | --- |
| **Q-1** | Clerk scope: `ROLE-02` (every case of an advocate they work for) or `OFC-03` (shared per case)? This spec assumes `OFC-03`. | #5.4 |
| **Q-2** | Kerala names no Account approver holder. Who approves advocates in Kerala? Also: Scrutiny officer or Account approver for Bar-ID checks (account-creation decisions log vs `REG-13`, `REG-22`)? | Kerala seed |
| **Q-3** | Does `court-roles.md` §3 list Account approver at establishment level (`RLE-02c`, `REG-23b` say yes; §3's preamble omits it)? | #6.2 level |
| **Q-4** | Application onboarder: 0033 makes onboarding an order act; the PRD (`ALC-04`, `ALC-09`, `ALC-15`) names a role. Is a separate action needed? | #6.2 |
| **Q-5** | Which PDF templates may a party render through `pdf/render/`? | #5.3 |
| **Q-6** | Court document submission (`DSB-04`, "any member of the court") has no role, against `RLE-01`. Is it a court reader right or an action? | #6.4 |
| **Q-7** | Who sees process recipients' addresses and phone numbers (`SVC-*`): court only, or the side that supplied them too? | #5.3 |
| **Q-8** | Scrutiny's list returns `403` to a reader with no stage action. Should it be an empty list? | #6.4 |
| **Q-9** | The payments collection desk (offline payments at the counter): a court action (`payments.collect`) or an admin permission? | #6.4 |
| **Q-10** | Accused-side experience after registration (efiling §21), beyond reading. Can the accused side file applications and documents from day one? | #5.3 |
| **Q-11** | 0029 P-5: after registration, do establishment action holders keep reading the case? | #6.3 |
| **Q-12** | Witness access (none in any PRD). Confirm witnesses never get a view. | #3 |
| **Q-13** | The audit level for admin reads (structured event only, or a stored access log)? | #9 |

## Out of scope

- Office management (`OFC-*`): model, API, sharing.
- Multi-state deployments (0029 P-1).
- HRMS provisioning and account deactivation (`REG-30`–`REG-34`, account-creation §12).
- Public dashboards (dashboards-proposal, proposal only).
- Share access (view-case §3.2: not in v1).

## Affected files

- `spec/0021-case-filing-api.md` §9.6, `spec/0023-hearings.md`, `spec/0028-warrant-and-summons.md` §2, `spec/0029-court-roles.md` #10, `spec/0033-applications.md` §1.2
- `src/apps/cases/access.py`, `selectors.py`, `views.py`
- `src/apps/payments/access.py`
- `src/apps/hearings/ports.py`, `permissions.py`, `court_actions.py`, `views.py`
- `src/apps/scrutiny/permissions.py`
- `src/apps/orders/permissions.py`, `services/*`
- `src/apps/dristi_requests/court_actions.py` (new), `services.py`, `views.py`
- `src/apps/esign/views.py`, `checks.py`
- `src/apps/organizations/checks.py` (W005, W006)
- `src/config/settings/base.py` (`SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"]`)
- `data/seed/{kerala,gujarat,punjab_haryana}/court_roles.toml`, `court_role_actions.toml`; `data/seed/core/auth/groups.toml`

## Related specs

0005, 0010, 0011, 0015, 0017, 0021, 0023, 0024, 0028, 0029, 0033, 0039.

---

## Appendix A — Access today (`main`, `53e7231`)

The gaps that #8 closes, by module:

| Module | Today | Gap |
| --- | --- | --- |
| cases | owner for lists and writes; filing side for signing and return-to-draft; filing side or `cases.view_case` for preview (`filing.py:109-117`) | three rules; court staff and the accused cannot read (fixed by the filing PR) |
| payments | own `access.py`: any party, any party's advocate, with dates (`access.py:37-75`) | duplicates and differs from `case_ids_visible_to` |
| hearings | Django groups at `SCRUTINY_ESTABLISHMENT_ID` (`ports.py:41-50`); `E10018` / `E10025` | not 0029; not per courtroom |
| scrutiny | 0029 actions; read = any stage action (`permissions.py:47-63`); list refusal is `403` | own read rule |
| orders | 0029 actions in views (`permissions.py`); read = on the courtroom list | checks in views, not services |
| dristi_requests | approver by `BAR_ID_APPROVER` group; `is_staff` / `is_superuser` see all (`views.py:138`, `:192`, `services.py:339`) | groups; staff bypass; approver can't read the request |
| esign | `IsAuthenticated` + registered only; authorizers for CASE_FILING and ORDER only | other entity types unguarded |
| pdf | any registered user renders any template (`views.py:243-280`) | no template ACL |
| locations, organizations | anonymous reads | intended (#2) |
| notifications, pdf jobs, esign transactions | own rows only | consistent |
