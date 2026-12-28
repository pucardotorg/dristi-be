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
  - `signing-methods.md`: `SGM-05`.
- Specs:
  - [`0000`](0000-api-coding-spec.md) §9 (errors);
  - [`0005`](0005-registration-and-login.md);
  - [`0021`](0021-case-filing-api.md) §7, §9.6;
  - [`0025`](0025-data-seeding-command.md);
  - [`0029`](0029-court-roles.md).

> **Scope note.** This spec decides **how** access is decided and **how it is
> written down**, for every module. It sets the rules every module follows, the
> profiles and court roles that exist, and the one table format each module's
> own spec uses to say who may call its APIs (#5). It does not list any
> module's APIs: that is the module spec's job, in that format. It adds no
> permission engine. The court side keeps spec 0029 (actions, roles,
> assignments, `organizations.access`).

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
| **Court reader** | Court staff who may read a case (`RLE-06`): before a courtroom applies, anyone holding an establishment action there. After, the courtroom's staff list only (Q-5). |
| **Part (of a module)** | A group of a module's endpoints that share one access rule: reading a case's orders, drafting an order, signing it. The unit of the access table (#5.2). |
| **System admin** | A person who operates the deployment (accounts, roles, master data) through Django admin and management commands. Not a court role. |

## Context

Each module checks access its own way today, and the checks do not agree:

- **Who counts as "on the case" differs** between modules: some count any party and any party's advocate with end dates, some only `is_active`, some only the complainant side.
- **The court side has three generations of checks:** spec 0029 actions, Django groups pinned to `SCRUTINY_ESTABLISHMENT_ID`, and role names a spec declares but the code does not have.
- **Reading is decided several ways** (any stage action, on the courtroom list, any of a set of groups), while `RLE-06` defines one rule.
- **Superusers and staff have ad-hoc bypasses** in some API views, and nothing says what a system admin may do.
- **Default gates differ** between modules with no written reason.
- **State differences are not modelled:** `court-roles.md` §3 gives different title→role tables for Kerala, Gujarat and Punjab & Haryana, and court roles are seeded only in `data/seed/example/`.
- **No spec says who may call its APIs in a form that can be compared.** Each spec words it differently (prose, a role list, a permissions paragraph), so the gaps above are found only by reading code.

## Goals

- One rule set for every module: profile + relationship for parties, actions for court staff, a defined and audited scope for system admins.
- **One table format** every module spec uses to state which profiles and court roles reach which parts of the module (#5), so modules can be read side by side and the module's tests come from its table.
- Court-side differences between states expressed **only as data** (seeded `CourtRole` rows), never in code.
- Every check is server-side and in one place per module. Responses that offer actions return `allowed_actions` computed by the same checks.
- Consistent refusals: not visible is `404`, visible but not allowed is `403` with the module's code.

## Non-goals

- A generic policy engine or ABAC library. Spec 0029 rejected `django-rules` and `drf-access-policy`; that holds.
- Any module's own access table. Each module spec writes its own (#8).
- Office management (advocate ↔ clerk/junior sharing, `OFC-*`). This spec reserves its place in the rules (#3.1) and leaves the model to its own spec.
- Several states in one deployment (spec 0029 P-1). #6.1 says what changes if that is ever needed.
- HRMS employee provisioning (`REG-30`–`REG-34`).

---

## Proposed changes

### 1. Rules every module follows

| # | Rule |
| --- | --- |
| **A-1** | **Not visible → `404` `E00105`.** A caller who cannot see an entity is told it does not exist: outsiders, staff of another court, the accused before a case is filed. |
| **A-2** | **Visible but not allowed → `403`** with the module's own code. Never `403` for something the caller cannot see. |
| **A-3** | **View and act are separate checks.** Reading never implies writing. Every write checks its own rule even when the caller could read. |
| **A-4** | **Relationships must be live.** A participant is counted while `is_active` and `end_date` is empty or in the future. A representation counts while `is_active` and `to_date` is empty or in the future. Removal takes effect at once (efiling §3 [OWNER]). |
| **A-5** | **Court access is per court.** A role assignment is at an establishment or courtroom (`RLE-02b`). A judge of courtroom A has nothing in courtroom B, and nothing in another establishment. |
| **A-6** | **Code checks actions, never titles.** No `if role == JUDGE`, no group names, no `is_staff` for court work (`RLE-08`, spec 0029 #7). |
| **A-7** | **Reading is not a role** (`RLE-06`). Court staff read through `organizations.selectors.is_court_reader` only. |
| **A-8** | **One place per module.** Each app has an `access` module, or `permissions` for apps that already have one. Views and services call it, and `allowed_actions` is built from it. Front ends never hard-code who may act. |
| **A-9** | **Fail closed.** A missing grant means nobody may act (`403`). An entity type with no authorizer cannot be signed. A new endpoint inherits the default gates until it says otherwise. |
| **A-10** | **System admins have no API bypass** (#9). Admin work goes through Django admin and management commands, each change audited. |
| **A-11** | **Written down before built.** Every endpoint appears in its module spec's access table (#5). The table, the `access` module and the module's matrix test (#10) say the same thing. |

### 2. The default gates

Every endpoint runs `REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"]` in this order:
1. signed in (`E00102`);
2. registration finished (`E01006`);
3. not awaiting approval (advocate or clerk PENDING/REJECTED, `REG-24`);
4. current terms accepted (`E01007`).

**Court collections add one gate.** Lists and other collection routes only
court staff use (scrutiny and registration lists, the hearings board, a court's
calendar) add `IsCourtEmployee` (`User.is_employee`, spec 0042) after these
through `EmployeeOnlyMixin`: a citizen gets `403 E01016` before any court
lookup. One entity's routes do not add it, so an outsider is still told the
entity does not exist (A-1), citizen or employee alike.

An endpoint opts out only for a reason written next to the opt-out, in its
module's access table (#5.2). The allowed kinds of opt-out are:

| Opt-out | Typical endpoints | Why |
| --- | --- | --- |
| `AllowAny` | OTP request, sign-up, sessions, password reset; CMS pages; public configuration; languages; health; payment and e-sign provider callbacks (signature-verified) | Reached before sign-in, or by a provider |
| Signed-in only | `users/me/`, terms acceptance, profile creation, resubmission; a registration's own request; API changelog | Part of finishing or fixing a registration |
| `IsAuthenticatedOrReadOnly` | location and court-picker reads | Prefill and pickers before sign-up |

Change:
- **G-1:** `/api/schema/` and `/api/docs/` require sign-in in production (`SERVE_PERMISSIONS`). They stay open locally.
- **G-2:** the published **cause list** (`GET /courts/{id}/cause-list/`, issue #438) is a court-board read open to **any registered user** — it opts out of `IsCourtEmployee`, returning only the public columns (item no., parties, court, advocates, hearing type, status). The staff board (`/hearings/?court=`) stays employee-only. Any date is readable; no per-case filter.

### 3. Profiles and how they reach a case

These are the columns of every access table (#5.2).

| Caller | Reaches a case through | Defined in |
| --- | --- | --- |
| Anonymous | nothing | — |
| Registered user with no relationship | only what a module marks "any user" (for example finding a registered case to join, `JOIN-10`, `JOIN-11`) | module spec |
| **Filer** | `Case.created_by` | 0021 §9.6 |
| **Complainant / PiP** | active `CaseParticipant(COMPLAINANT)` whose `Person.user` is them | `ROLE-03/05` |
| **PoA holder** | active `CaseParticipant(POA_HOLDER)` with an active `PoaMandate` | `ROLE-04`, `JOIN-31` |
| **Accused / PiP** | active `CaseParticipant(ACCUSED)` linked by claiming or joining | `JOIN-28` |
| **Advocate** | active `Representation` of a party (`ROLE-01`); a joining advocate only once the vakalatnama is paid (`JOIN-54`, `JOIN-55`) | 0020 §6 |
| **Clerk / junior** | office access from an advocate (`ROLE-02`, `OFC-03`). **Not modelled**: no case access until it is (#3.1) | — |
| **Witness** | none. A witness is data, not a user of the case | — |
| **Institution representative** | as the complainant participant who acts for the institution (`OTH-3`). No separate profile | — |

The front-end rules are the same in every state: they follow the
relationship, not the deployment.

#### 3.1 Clerks and juniors

Until office access is modelled, a clerk has **no case access** and nothing
grants it. When it is modelled (`OFC-03`: per case, "all cases" or
"specific cases"), an office member gets their advocate's rights on the shared
cases **except signing** (`ROLE-08`, `OFC-06`). They cannot share onward
(`OFC-53`). `require_case_viewer` and `require_case_editor` take the shared
cases into account with no change to callers.

`ROLE-02` (every case of the advocate) and `OFC-03` (per case) disagree.
This spec follows `OFC-03`, which is the later document (Q-1).

### 4. Case access (`apps.cases.access`)

These are the shared case checks every module calls. No module keeps its own
copy of "who is on the case". The filing PR adds the first two.

| Function | Rule | Refusal |
| --- | --- | --- |
| `require_case_viewer(case_id, user)` | The filing side from the first draft. Every party on either side and any party's advocate **once filed** (`filed_at` set; `case_ids_visible_to`). Court readers (#6.3). | 404 `E00105` |
| `require_case_editor(case_id, user, *, editable=True)` | The filing side, whoever created the case (`ROLE-06`, `ROLE-07`). With `editable`, also `ensure_editable` (0021 §7). Transitions, signing and return-to-draft pass `editable=False`. | 404, then 409 `E07001` |
| **New** `visible_case_ids(user)` | Lazy queryset: the user's own cases (`case_ids_visible_to`, including drafts where they are on the filing side), the cases of every court where they are a court reader, nothing more. Every list endpoint that lists case-owned rows filters by it. | — |

Changes:
- **C-1:** `case_ids_visible_to` applies A-4 (end and to dates), and so does `filing_side` (and through it `require_case_editor`): today neither does. Any module that needs "the user is on this case" calls them instead of its own query (payments: 0017 Access PY-5).
- **C-2:** an identity-proof document (`IDENTITY_PROOF`) is visible to the filing side and court readers only, never to the accused side (`DCM-9`, `DCM-10`). Every module that serves case documents, bundles or pre-join downloads applies it.

### 5. The access section every module spec has

Every spec that adds or changes endpoints has a section **`## Access`**, with
the three parts below in this order. A spec without it is not ready for
review. A spec that only changes some endpoints repeats only the rows it
changes and says so.

#### 5.1 Court actions the module declares

| Action | Level | Scope | PRD role(s) | Allows |
| --- | :-: | --- | --- | --- |
| `<app>.<verb>` | E / C | — , or the scope dimensions (`RLE-09`) | from #6.2 | one line: what the holder may do |

- **Level:** `E` = held at the establishment, `C` = held at a courtroom (spec 0029 #3).
- **Scope:** only for scoped actions (process type × channel). `—` means the grant covers everything.
- **PRD role(s):** the `court-roles.md` §2 role(s) the action implements, as in #6.2. Never a staff title (Magistrate, Typist): titles are per-state data (#6.5).
- List only actions this module declares. An action owned by another module and checked here appears in #5.2's Court column with its owner's name.
- A module with no court acts writes **"None."**

#### 5.2 Access table

One row per **part** of the module: a group of endpoints sharing one rule.
The columns are fixed, so tables from different modules line up.

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |

| Column | Holds |
| --- | --- |
| **Part** | What the user does, in a few words: *Read the order*, *Draft*, *Sign*, *Pay*. A gate opt-out (#2) is noted here with its reason. |
| **Endpoints** | Method and path under `/api/v1/`; group paths that share the rule. |
| **Filing side** | Filer, complainants (and PiP), their PoA holders (#3). |
| **Complainant's advocate** | An advocate with an active representation of a complainant. |
| **Accused side** | Accused (and PiP), their PoA holders. |
| **Accused's advocate** | An advocate with an active representation of an accused. |
| **Clerk** | `✗` until office access exists (#3.1). The target rule after it ("as advocate", "as advocate, no signing") goes in brackets. |
| **Court** | `R` = court reader (#6.3); `R + <action>` = reader holding that action; `✗` = no court access. Name the owning module for another module's action. |
| **Refused with** | The status and code for each refusal: `404 E00105`, `403 <module code>`, `409 <code>` for a state that forbids it. |
| **PRD** | The requirement ids the row comes from. |

Cell marks:

| Mark | Meaning |
| --- | --- |
| `✓` | Allowed. |
| `✓ <condition>` | Allowed only when the condition holds: `✓ once filed`, `✓ while editable`, `✓ signatory only`, `✓ own rows`, `✓ the paying side`. |
| `✗` | Refused: `404` if they cannot see the entity, else `403` (A-1, A-2). |
| `—` | Not applicable (the part has no case, or the profile cannot exist there). |
| `any user` | Any caller past the default gates, with no relationship. |

No column is needed for witnesses (always `✗`, #3) or anonymous callers (only
through a gate opt-out written in the Part cell).

#### 5.3 Visibility notes

Short bullets, only those that apply:

- **Lists:** what each list endpoint filters by (`visible_case_ids`, `courtrooms_of`, "own rows").
- **Hidden fields or documents:** what one profile sees that another does not (for example C-2).
- **States:** which statuses refuse a part, with the `409` code.
- **Open questions:** access questions for the module's own open-questions table.

#### 5.4 Example

From spec 0021 (case filing), to show the format. 0021's own section is the
source of truth.

**Court actions:** None. Court staff only read the filing.

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Read the filing | `GET cases/{id}/`, `details/`, `case-documents/`, `evidence/`, `participants/`, `complaint-pdf/` | ✓ | ✓ | ✓ once filed | ✓ once filed | ✗ (as advocate) | R | `404 E00105` | `JOIN-28`, `DET-12` |
| Edit the filing | writes to details, affidavit, parties, contacts, documents, evidence, advocates, PoA | ✓ while editable | ✓ while editable | ✗ | ✗ | ✗ (as advocate) | ✗ | `404 E00105`; `409 E07001`, `E07039`, `E07040` | `ROLE-06`, `ROLE-07` |
| Sign the complaint | `POST cases/{id}/complaint-pdf/signing/`, `participants/{id}/sign/` | ✓ signatory only | ✓ own signature | ✗ | ✗ | ✗ (never, `ROLE-08`) | ✗ | `404 E00105`; `403` | `SIG-03` |

- **Lists:** `GET cases/` filters by `visible_case_ids`.
- **Hidden:** identity proofs never reach the accused side (C-2).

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

#### 6.2 PRD roles and their actions

Every action is declared by its owning module (spec 0029 #3) and checked
through `organizations.access.require` / `selectors.can`. This is the
catalogue a module spec's #5.1 table draws its PRD role column from.

| PRD role | Level | Actions | Owning module |
| --- | :-: | --- | --- |
| Account approver | E | `requests.approve_registration`, `requests.reject_registration` | `dristi_requests` |
| Scrutiny officer | E | `scrutiny.flag`, `scrutiny.send_back`, `scrutiny.forward` | `scrutiny` |
| Case registerer | E | `registration.register`, `registration.send_back` | `scrutiny` |
| Order drafter | C | `orders.edit_text`, `orders.send_for_signing`, `orders.move_to_draft`, `orders.discard_draft` | `orders` |
| Order data filler | C | `orders.fill_data`, `orders.mark_data_complete`, `orders.reopen_data` | `orders` |
| Next hearing setter | C | `hearings.set_next` | `hearings` |
| Order signer | C | `orders.sign` | `orders` |
| Hearing controller | C | `hearings.start`, `hearings.end`, `hearings.pass_over` | `hearings` |
| Application onboarder | C | none of its own: onboarding and decision dates are order acts | `applications` (Q-4) |
| Envelope receiver | C, scoped | `process.receive_envelope` | `processes` |
| Process signer | C, scoped | `process.sign` | `processes` |
| Process dispatcher | C, scoped | `process.send`, `process.recall`, `process.resend` | `processes` |
| Process reporter | C, scoped | `process.record_outcome` | `processes` |
| Evidence marker | C | `documents.mark_evidence` | document submission |
| A-Diary editor | C | `a_diary.edit_entry` | A-Diary |
| A-Diary signer | C | `a_diary.sign` | A-Diary |
| Fee collector *(proposed, not in `court-roles.md`; 0032 Q-2)* | E | `payments.view_collections`, `payments.record_collection`, `payments.record_late_collection`, `payments.cancel_collection` | `payments` (0017 Access) |

Scoped actions (`RLE-09`) carry a scope of process types × channels,
stored on the role-action row (spec 0029 #5.5). An unscoped grant covers
everything. A new PRD role, or a new action for an existing one, is added
here and in the owning module's #5.1 table.

#### 6.3 Reading on the court side (`RLE-06`)

There is one rule: `organizations.selectors.is_court_reader(user, establishment_id, courtroom_id)`.
It is what `R` means in every access table.

| Entity | `establishment_id` | `courtroom_id` |
| --- | --- | --- |
| Case in scrutiny or registration | `Case.establishment_id` | none (registration happens at the establishment, `SCR-07`) |
| Registered case and everything under it | its establishment | `Case.court_id` (the courtroom chosen at Forward, `SCR-16`) |
| Pending lists and boards of a courtroom | — | the courtroom being listed; the caller must be on its list |

- **R-1:** no module keeps its own court read rule; it calls `is_court_reader`.
- **R-2:** court lists filtered to "my courtrooms" use `courtrooms_of(user)` (spec 0029 #6), never `SCRUTINY_ESTABLISHMENT_ID`.
- **R-3:** establishment holders do not keep reading a case once it is registered: only the courtroom's staff do (Q-5, 0029 P-5). Modules follow the selector literally. A module may still list its own records of registered cases by its own rule, without opening them (scrutiny's Closed tab, 0024 "Access").

#### 6.4 Signing as a court act

A court e-sign authorizer checks the same action as the endpoint that starts
the signing (for example `orders.sign`, `process.sign`, `a_diary.sign`).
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

To answer "what can a Typist do in orders", read the module's #5.1 PRD role
column against this table. Module specs never repeat it.

**No state's title holds Fee collector** yet: the PRD has no such role
(0032 Q-2). A deployment that offers offline payment grants its actions to a
title in admin (0017 Access, PY-8).

**Kerala has no Account approver holder** in the PRD (`court-roles.md`
v9.3). As seeded, nobody in Kerala can approve advocates (Q-2). The system
check in #7 reports it.

### 7. System checks

| Check | Fires when |
| --- | --- |
| `organizations.W005` | A declared action is held by **no assignment** in the deployment. Each module's actions are listed, for example "nobody can `orders.sign`". |
| `organizations.W006` | A courtroom has staff but nobody holding the courtroom-level actions that its open work needs |
| `esign.E002` | An esign entity type in use has no registered authorizer (A-9) |
| existing | `hearings.W001`, `scrutiny.W001`/`E002`, `organizations.W001`–`W004`, `E001`, `E003` |

### 8. Adopting the format

- **New specs** include the `## Access` section (#5) from the start.
- **Existing specs** that define endpoints add it, each in its own change, and fix the code where the table and the code disagree. In rough order of how far today's code is from these rules:
  `0023` hearings, `0010` requests, `0028` processes, `0033` applications, `0015` e-sign, `0016` PDF, `0017` payments, `0024` scrutiny, `0039` orders, `0021` case filing.
- Until a module's spec has the section, its current checks stand; this spec does not change them.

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

- **One matrix test per module**, generated from its access table (#5.2): one case per row × column, using the scrutiny test factories' `make_user(*duties, at=…)` for the Court column. Each `✓` passes; each `✗` gets the row's "Refused with" status and code.
- **Rule tests** per module, in each app's tests:
  - not visible → 404;
  - visible without action → 403 with the module code;
  - action held at another court → 404;
  - ended relationship → 404 (A-4).
- **Seed tests:**
  - each state's seed loads with `--strict`;
  - every action it names is declared;
  - Kerala's seed reproduces today's `example` behaviour;
  - `organizations.W005` lists Kerala's missing Account approver.
- **Isolation test:** no module outside `organizations` reads `user.groups`, `is_staff` or `is_superuser` for authorization (Django admin permissions excepted). Modelled on `test_no_role_checks.py`.

## Design decisions

| Decision | Instead of | Why |
| --- | --- | --- |
| Each module spec states its own access, in one fixed table format | One central matrix of every module's APIs in this spec | The module spec changes with the module; a central matrix goes stale. A fixed format still lets tables be compared and turned into tests. |
| Court column names actions, not staff titles | A column per title (Magistrate, Typist…) | Titles differ by state and are data (#6.5). Actions are what code checks (A-6). |
| Per-state grants are each deployment's seeded `CourtRole` rows | A role→action table keyed by state, resolved case → court → state at request time | One state per deployment (`RLE-00`). State is already deployment configuration, and 0029 roles are already data. A state column would be a second source of truth. |
| `404` for not visible, `403` for visible but not allowed | `403` everywhere | Does not disclose that a case exists. |
| The filing side edits, whoever created the case | Creator-only edits | `ROLE-06`, `ROLE-07` |
| The accused side reads only once filed | Reads from the draft | A claimed accused would see an unfiled draft (0021 §9.6). `JOIN-28` access is to a filed case. |
| Clerks get nothing until office access exists | `ROLE-02`'s "all cases of my advocate" through a guessed mapping | No clerk↔advocate link exists. `OFC-03` (per case) is the newer rule. |
| System admin has no API bypass | Superuser reads everywhere | No PRD asks for it. Bypasses are where today's rules diverge, and admin reads are auditable in one place. |
| Court checks use 0029 actions, never Django groups | Keeping groups where they exist | Groups are deployment-wide, cannot say which court, and break `RLE-08`. |

## Open questions

| # | Question | Blocks |
| --- | --- | --- |
| **Q-1** | Clerk scope: `ROLE-02` (every case of an advocate they work for) or `OFC-03` (shared per case)? This spec assumes `OFC-03`. | #3.1 |
| **Q-2** | Kerala names no Account approver holder. Who approves advocates in Kerala? Also: Scrutiny officer or Account approver for Bar-ID checks (account-creation decisions log vs `REG-13`, `REG-22`)? | Kerala seed |
| **Q-3** | Does `court-roles.md` §3 list Account approver at establishment level (`RLE-02c`, `REG-23b` say yes; §3's preamble omits it)? | #6.2 level |
| **Q-4** | Application onboarder: onboarding is an order act, but the PRD (`ALC-04`, `ALC-09`, `ALC-15`) names a role. Is a separate action needed? | #6.2 |
| ~~**Q-5**~~ | ~~0029 P-5: after registration, do establishment action holders keep reading the case?~~ **Answered** (product, 2026-12): no, only the courtroom's staff read it. Officers may keep a list of the cases they registered for their records: scrutiny's Closed tab keeps them (0024 SC-1). | #6.3 |
| **Q-6** | Witness access (none in any PRD). Confirm witnesses never get a view. | #3, #5.2 |
| **Q-7** | The audit level for admin reads (structured event only, or a stored access log)? | #9 |

## Out of scope

- Each module's access table (#8).
- Office management (`OFC-*`): model, API, sharing.
- Multi-state deployments (0029 P-1).
- HRMS provisioning and account deactivation (`REG-30`–`REG-34`, account-creation §12).
- Public dashboards (dashboards-proposal, proposal only).
- Share access (view-case §3.2: not in v1).

## Affected files

- `spec/0029-court-roles.md` #10 (link to #6.2 as the PRD-role catalogue)
- Module specs, as they adopt the format (#8)
- `src/apps/cases/access.py`, `selectors.py` (`visible_case_ids`, C-1, C-2)
- `src/apps/organizations/checks.py` (W005, W006)
- `src/apps/esign/checks.py` (`esign.E002`)
- `src/config/settings/base.py` (`SPECTACULAR_SETTINGS["SERVE_PERMISSIONS"]`)
- `data/seed/{kerala,gujarat,punjab_haryana}/court_roles.toml`, `court_role_actions.toml`

## Related specs

0000, 0005, 0021, 0025, 0029, and every spec that defines endpoints (#8).
