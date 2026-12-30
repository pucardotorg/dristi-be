# 0024 — Scrutiny and Registration (`apps.scrutiny`)

## Status

Proposed

The [Access](#access) section states who may call each endpoint today,
checked against the code. SC-1 (both steps, 0040 Q-5 answered), SC-4 and
SC-5 are built. SC-2 comes with spec 0040 C-1 in `apps.cases`: its two tests
are in `test_access.py` as strict expected failures until then. SC-3 needs no
code.

## References

- Specs:
  - [0011 — Case Workflows](0011-case-workflows.md): the state the case moves through;
  - [0019 — Business Rules](0019-business-rules.md): the `CHECKS` and `ROUTING` rules;
  - [0021 — Case Filing API](0021-case-filing-api.md) §7, §9.6, §13: correction writes, the filing side, and the endpoints this module points to;
  - [0029 — Court Roles](0029-court-roles.md) #3, #6, #10.1: the court actions declared here and the selectors that read grants;
  - [0040 — Access Control](0040-access-control.md): the rules (A-1 to A-11, C-1, C-2), the default gates (#2) and the format of the Access section (#5);
  - [0042 — Employee Login](0042-employee-login.md): `User.is_employee`, the gate on the court lists.
- PRDs: `scrutiny-registration.md` v3.13 (2026-12-04, on the `prds` branch at `47bd086`; the copy in `PRDs/` on `main` is still v3.5, named `scrutiny-registration-handover.md`) (`SCR-`, `REF-`, `LIFE-11`): the courtroom rule `SCR-16` (v3.8) answers `Q-1` and `Q-2` (questions 9 and 10); re-scrutiny `SCR-17` (#4.5), the filer answering every flag `SCR-18` (#5.2, #5.3) and no Forward or Register while a flag is marked `SCR-19` (#4.4) come from v3.12; a flagged oath kept as filed is not recorded again (`SCR-14`, `SCR-18`) from v3.13. `court-roles.md` (`RLE-`), `efiling.md` v50.59 (same commit; on `main` still v49, named `efiling-handover.md`) (§3 `ROLE-`, §4 `LIFE-`, §9 `CHQ-11`, §10 `LDN-2`, §11 `JUR-`, §14 `DCM-`, §15 `SYN-`, §16 `DOC-`, §18 `SIG-06`, `SIG-07`, `SIG-10`, §18.2 `OTH-`, §18.3 signing SMS, §19.4, `VAL-01/02`), `account-creation-handover.md` (`REG-31`, `REG-35`–`REG-37`), `case-numbers.md`, `cognizance-cheat-sheet.md`, `pending-tasks-handover.md`, `case-lifecycle-handover.md`

> **Scope note.** This module owns the court's review of a filed complaint:
> rounds, flags, the filer's responses, and the three decisions — send back,
> forward, register — at the scrutiny and registration stages. It moves the
> case only through [`0011`](0011-case-workflows.md) and opens tasks only
> through its `TaskService`. Field values, documents, correction scope,
> signatures and case numbers stay in `apps.cases`.

## Context

A §138 complaint reaches the court when the filer has signed and paid. From
then it is checked for defects before it is registered and goes to the
court for cognizance:

```text
paid ─> Scrutiny ──send back (flags)──> Pending Correction ─correct, re-sign, pay balance─┐
          │  ▲                                                                            │
          │  └────────────────────────── next round ─────────────────────────────────────┘
          │
          ├─ Scrutiny officer only ─ forward ─> Registration ─ register ─> Cognizance
          │                                        └─ send back (one comment)
          └─ Scrutiny officer + Case registerer ─ register ──────────> Cognizance
```

The court screens make the work concrete.

**Scrutinise submitted cases** — the scrutiny officer's list.

| Element | What it shows |
| --- | --- |
| Tabs | **With registry** (waiting on the court), **With advocate** (sent back), **Closed** (forwarded, registered, withdrawn), each with a count |
| Columns | Parties · Filing no. · Stage (*Awaiting scrutiny*, *Under scrutiny*, *Awaiting re-scrutiny*, *Sent back*, *Registered*) · Case type · Advocate · With (the officer working it) · Waiting (days) |
| Filters | search; *me / unassigned / anyone* |
| Reason line | why it is here: *Filer skipped a warning*, *Low read confidence*, *Random check*, *All items answered*, *1 item contested* |

**Scrutiny detail** — one filing.

| Element | What it shows |
| --- | --- |
| Header | filing number, submitted date, parties (the screens' *Edit case title* is not built, #4.6) |
| Fields tabs | the filed values in four tabs — **Parties** (complainants with their POA holders, advocates, accused, witnesses: `LIT`, `ADV`, `ACC`, `WIT`), **Case details** (`JUR`, `PRY`), **Evidence** (`CHQ`, `LDN`), **Affidavit** (`AFF`) — each value with the document it was read from ("Read from Doc 4, Cheque (front) — MICR band") and, where available, a reading note ("Document shows a different value", "Couldn't read this in the document", "Not in any document", "No postal receipt uploaded") |
| Bundle tab | the numbered case bundle: generated synopsis, generated complaint, affidavit, cheque, return memo, demand notice, ID card, with a *Poor scan* badge where the upload was flagged. The complaint and affidavit are pages of the signed complaint; no synopsis is generated yet |
| Documents tab | the document index |
| *What to check* | names match across cheque, ID and notice · cheque details match the instrument · notice within 30 days of return memo · filing within limitation or condonation prayed · jurisdiction consistent with addresses · signatures on complaint and affidavit · all documents legible and the right ones |
| Flag composer | a field or section flag with a *Note for the advocate*; a *Document issue* with *What's wrong* (*Blurry / unreadable*, *Page missing*, *Wrong document*) and a note; *Save both* links a field flag to its document's issue; *Flag the entire document instead* |
| Raised with | the flags in this round, split into *Flags — advocate fixes* and *Document issues — advocate re-uploads* |
| Case history · round N | *Filed → Routed to scrutiny → Scrutiny started · Biju B → Sent back with 3 items → Resubmitted · 3 items answered → Returned to scrutiny · 1 item contested → Scrutiny started …*, each send back listing its items with what was wrong and how the advocate answered ("corrected 13 Jul", "re-uploaded 30 Jul"); no separate trail for a flag across rounds |
| Actions | **Send back** — *Goes to the advocate as recorded. Each item unlocks what you marked.* **Register case** / forward — not available while any flag is marked: send it back or remove it |

**Register cases** — the Case registerer's list and detail.

| Element | What it shows |
| --- | --- |
| List | Case name · Filing number · Advocates · Days since submitted; sorted by waiting |
| Detail summary | parties (every complainant and accused; an institution by its own name, an accused one with its persons responsible); cheque (amount, number, drawn on: bank, branch, account number); dishonour (presented at, return reason); demand notice (mode, tracking number, delivered, and for an undelivered notice its return date and reason, reply); cause of action (jurisdiction under S.142(2) and whose branch it is, other complaints between the parties with each one's court and case number); prayer (compensation, interim compensation under S.143A) |
| Scrutiny block | cleared by · rounds · took N days · *Show rounds* |
| Timeline | cheque dated → presented (*within 3 months of the cheque date*, or *beyond 3 months of the cheque date* in warning ink, `SCR-08a`) → returned unpaid → notice sent (*within 30 days of the return*) → notice served → cause of action → complaint filed (*beyond 1 month of the cause of action*) → scrutiny → *waiting to be registered · N days since scrutiny cleared it* |
| Actions | **Register**, **Send back to scrutiny** |

The PRD fixes the rules:

* A case is on a list exactly while its pending task is open; tasks open and close only as side effects of lifecycle transitions (`SCR-09`, `SCR-10`).
* The officer may mark any field or section with a comment, and flag any document for re-upload (`SCR-02`, `SCR-03`).
* Marking a date in the chain marks every date downstream of it (`SCR-04`, `REF-03`). Delay that has arisen since filing is flagged to the officer (`SCR-05`, `REF-04`).
* Send back opens only what was marked (`REF-01`); a send back at Registration is one overall comment and opens everything except the oath (`REF-02`, `OTH-5`). Send-backs repeat without limit (`LIFE-11`).
* Any edit invalidates all signatures; the corrected case is signed again as at filing (`LIFE-13`, `SIG-07`). The bill is recalculated: higher collects the balance, otherwise payment is skipped (`LIFE-12`).
* Every court action needs a role: Scrutiny officer for scrutiny, Case registerer for registration, both held per court establishment (`court-roles.md` `RLE-02c`).
* Whether a case is registered at Scrutiny follows from roles, not a setting: a person holding both roles registers at Scrutiny and is not offered Forward; anyone else forwards (`SCR-06`, `SCR-11`, `SCR-12`). There is no outright rejection before registration.
* A paid case goes to the court establishment with no courtroom. The courtroom is chosen at Register, at Scrutiny or at Registration, and also at Forward; an earlier choice on the case is pre-filled and can be changed, and the one set at registration is final (`SCR-16`). There is no automatic allocation in this version.
* A state may register a case as one of several types, each with its own number series: chosen at Forward, editable and final at Register (`SCR-13`).
* Where the state requires an oath, each oath video is reviewed and flagged on its own (`SCR-14`); a paper upload shows its reason (`SCR-15`).
* A cheque presented after its validity is a warning under the presentation date, never a flag by itself (`SCR-05a`, `SCR-08a`).
* Registration assigns the case number and moves the case to Cognizance (`SCR-08`).

### What this module does and does not decide

`apps.scrutiny` knows **who looked at a filing, what they raised, what the filer
answered, and what was decided**. It does not hold field values or files —
those are the case's. It does not decide what is editable during correction —
it hands the scope to `apps.cases`. It does not number cases — `apps.cases`
does, in the registration transaction.

## Goals

* Send every paid filing to its court establishment and open the *Scrutinise case* task for the establishment's Scrutiny officers.
* Gate every action on the court role it needs (`court-roles.md`), held at the establishment, enforced server-side; derive Register at Scrutiny from the roles a person holds.
* Let the courtroom be chosen at Forward and at Register, and, where the state has several, the registration type.
* Carry the advisory checks as a business rule bound to a jurisdiction, evaluated by [`0019`](0019-business-rules.md), with a hard line between what rules decide and what code does.
* Hold scrutiny as numbered rounds, one per entry into the scrutiny or registration state.
* Let the officer draft flags on fields, sections, documents and oath videos, compose them across a session, and raise them all at once on send back.
* Auto-mark the dependent dates of the date chain, and alert the officer to newly applicable delay.
* Hand the exact correction scope to `apps.cases`, record the filer's answer to every flag, and require an answer to each before resubmission.
* Resolve every answered flag at the officer's next decision unless the officer raises it again, and refuse Forward and Register while any flag is marked.
* Assign the case number and move the case to cognizance in one transaction.
* Serve the scrutiny list, scrutiny detail, registration list, registration detail, round history and the filer's correction view.
* Expose REST APIs following [`0000`](0000-api-coding-spec.md), with registered error codes.

## Non-goals

* Machine reading of uploads, read-confidence scores and AI consistency checks. Readings are shown when another module supplies them (#7.2) and are never required.
* Field editing during correction, signing and payment — `apps.cases`, `apps.esign`, `apps.payments`.
* Case number formats (`case-numbers.md`) — this module only asks for one.
* Automatic courtroom allocation or suggestion (a later version, `SCR-16`); moving a registered case to another courtroom.
* Cognizance and the order screen.
* Notification copy (the PRD's master table).

---

## Proposed changes

### 1. App layout and boundaries

```text
apps/scrutiny/
├── apps.py                 # name = "apps.scrutiny"
├── models.py               # ScrutinyRound, ScrutinyFlag, ScrutinyFlagResponse
├── enums.py
├── errors.py               # E09xxx (#8.5)
├── receivers.py            # 0011 state_entered -> open round; cases field/document changed -> response
├── services/
│   ├── rounds.py           # open_round, start, decide (send back, forward, register)
│   ├── flags.py            # draft, edit, withdraw, raise again, auto-mark
│   └── responses.py        # record from case changes, explain
├── checks/
│   ├── models.py           # ScrutinyRuleBinding (imported into apps.scrutiny.models)
│   ├── contracts.py        # CHECKS input/output JSON Schemas (#2.4)
│   ├── resolver.py         # binding resolution along the court hierarchy (#2.4)
│   ├── service.py          # evaluate, dry-run (#2.4)
│   └── routing.py          # ROUTING contract, establishment for a case, dry-run (#2.5)
├── management/commands/scrutiny_check_policies.py
├── selectors.py            # list rows, detail assembly, history
├── permissions.py          # who reads a case, the action checks services call, and allowed_actions (#2.2, SC-4)
├── serializers.py · views.py · urls.py · admin.py
└── tests/
```

Dependency rules:

```text
apps.scrutiny ── imports ──> apps.workflows.services / selectors / signals
apps.scrutiny ── imports ──> apps.cases.selectors / services
apps.scrutiny ── imports ──> apps.core.rules.services (BusinessRuleService only)
apps.scrutiny ── imports ──> apps.organizations.selectors (court hierarchy, court actions)
apps.cases    ── never imports ──> apps.scrutiny
apps.workflows ── never imports ──> apps.scrutiny
```

Rules:

* Scrutiny learns that a case entered `scrutiny` or `registration` from [`0011`](0011-case-workflows.md) `state_entered`. It never polls.
* Scrutiny learns that the filer changed a field or replaced a document from the `case_field_changed` and `case_document_replaced` signals that `apps.cases` sends. Cases never calls scrutiny.
* Correction scope is stored on the case by `apps.cases.services.correction.open_for_correction()`; the filing endpoints of [`0021`](0021-case-filing-api.md) check it there (0021 §7).
* The case number is assigned by `apps.cases.services.register_case()`; scrutiny calls it.
* An isolation test asserts the import rules.

#### 1.1 Contract `apps.cases` must expose

| Function | Used for |
| --- | --- |
| `selectors.get_case_summaries(case_ids)` | list rows: parties, filing number, case type, advocates, submitted date |
| `selectors.get_filing_view(case_id)` | the detail's sections, fields, values and source documents (#7.2) |
| `selectors.get_bundle(case_id)` | numbered bundle: generated synopsis, complaint and affidavit, active documents, poor-scan marks. Until the synopsis is generated, the complaint and its affidavit are the latest non-superseded signing package's current file (spec 0021 §8) |
| `selectors.get_registration_summary(case_id)` | the registration detail summary and timeline (#7.4) |
| `plugin.field_ids()`, `plugin.section_ids()` | validating flag targets (#3.2) |
| `CaseTypeConfig.applies(part, data, key)` | which of the values that depend on another answer the detail shows (#7.2); built: the case type's schema conditions (spec 0021 §5.2) |
| `plugin.date_chain()` | the dependency graph for auto-marking (#3.3) |
| `plugin.case_context(case)["delay_applicable"]` | delay alert (#3.4) |
| `plugin.checklist()` | *What to check* items |
| `plugin.check_facts(case)` | the `CHECKS` rule input (#2.4): dates, amounts, proof flags, complainant type — computed in code |
| `case_types.service_date(notice)`, `case_types.notice_late(dispatched, returns)` | when a demand notice was served (`JUR-9`), and whether it was dispatched more than 30 days after the return of every cheque returned on or before it (`LDN-2`), for the `CHECKS` input (#2.4) and the timeline's qualifier (#7.4); built |
| `selectors.establishment(case_id)` | the court establishment the case was filed in |
| `selectors.registration_types(establishment_id)` | the state's registration types (`SCR-13`) |
| `selectors.oath_required(case_id)`, `selectors.oaths(case_id)` | whether the state requires an oath; each oath with complainant, recorded by, recorded at, and the round it was recorded in (`SCR-14`, `OTH-2`) |
| `selectors.paper_upload_reason(case_id)` | the reason given for not signing digitally and when (`SCR-15`, `SIG-10`) |
| `correction.open_for_correction(case, scope, round_id)` / `close_correction(case)` / `get_scope(case)` | correction scope (#5) |
| `filing.return_to_signing(case, oaths_to_record)` | *Submit correction* (#5.3): moves the corrected case from `PENDING_CORRECTION` to `PENDING_SIGN` and clears every signature in one step (`LIFE-13`, `SIG-07`); asks again at signing for the oaths in `oaths_to_record` only, sends the *with oath* signing SMS only to those complainants (efiling §18.3), and does not let the case leave `PENDING_SIGN` until they are recorded (`OTH-5`, `SIG-06`); every other oath carries over. Scrutiny decides when and which oaths; cases owns how |
| `services.register_case(case_id, registration_type, actor)` | records the final registration type, assigns the case number from that type's series and `registered_at`; dispatches `CASE_REGISTERED` |
| `services.set_court(case_id, courtroom_id, actor)` | the courtroom the Scrutiny officer chose (`SCR-16`); cases stores, scrutiny decides |
| signals `case_field_changed`, `case_document_replaced` | filer responses (#5.2) |
| signal `case_oath_recorded` | an oath recorded again at re-signing (#5.2) |

### 2. Court roles and jurisdiction differences

Scrutiny differs by state. The PRDs settle most of the difference as **who holds
which role** at the court establishment, a little of it as per-state
configuration, and the advisory checks as rules:

| Step | Kerala | Gujarat | Punjab & Haryana | Decided by | Source |
| --- | --- | --- | --- | --- | --- |
| Who scrutinises | holders of the Scrutiny officer role (staff title Scrutiny officer) | same; one person across five courtrooms today | same | role assignment | `court-roles.md` §3, `RLE-02c` |
| Who registers | holders of the Case registerer role (Magistrate) | holders of the Case registerer role (Magistrate in `court-roles.md` §3.2; the scrutiny PRD says the scrutiny officer and registrar are the same person — question 8) | holders of the Case registerer role (Magistrate) | role assignment | `SCR-08`, `SCR-11`, `SCR-13` |
| Register at Scrutiny | when one person holds both roles | same | same | roles held | `SCR-11`, `SCR-12` |
| Courtroom | chosen at Forward and at Register (at Scrutiny or Registration), an earlier choice pre-filled; none shown when the establishment has one courtroom | same | same | whoever forwards or registers | `SCR-16` |
| Registration types | one: criminal complaint | three: eCC Criminal Case · eCR EN Criminal Inquiry Case · eCR MA Criminal Miscellaneous Application | one: NACT | per-state configuration | `SCR-13`, `case-numbers.md` |
| Oath review | when the state requires an oath | same | same | per-state configuration (`oathRequired`) | `SCR-14`, e-filing `OTH-2` |
| Advisory checks | common set | common set | common set | business rule `CHECKS` | `SCR-05`, `SCR-05a`, e-filing `LDN-2` |

There is no setting for where a case is registered (scrutiny PRD batch 10) and
no automatic courtroom allocation in this version (batch 14).

#### 2.1 Boundary: what decides, what enforces

| Concern | Decided by | Enforced by | Never |
| --- | --- | --- | --- |
| Which actions a person gets at Scrutiny and Registration | the roles they hold at the court establishment (`SCR-06`, `SCR-08`, `SCR-11`) | `permissions.py`, server-side (`RLE-04`) | a rule, a configuration value, or a staff title (`RLE-08`) |
| Whether the case passes through Registration | follows from those roles: a person holding both registers at Scrutiny (`SCR-11`, `SCR-12`) | `services.rounds` choosing the workflow transition | a setting |
| Which courtroom gets the case | whoever forwards or registers; the one set at Register is final (`SCR-16`) | `apps.cases.services.set_court()` | automatic allocation in this version; the filer |
| Registration type | the Scrutiny officer at Forward; the Case registerer at Register, final there (`SCR-13`) | `apps.cases.services.register_case()` | a pre-selected type at Forward |
| Which registration types exist; whether the oath is required | per-state configuration owned by `apps.cases` (#2.3) | read through selectors | scrutiny |
| Which advisory checks the officer sees | business rule `CHECKS`, bound to a jurisdiction (#2.4) | `selectors` attaching warnings to fields | a check blocking an action (`SCR-05a`: information, not a flag) |
| What is opened for correction | code, from the flags (`REF-01`–`REF-06`) | `apps.cases.services.open_for_correction()` | a rule widening or narrowing the scope |
| Legal facts (dates, delay, validity) | code — the case-type plugin (`date_chain`, `delay_applicable`) | passed to the `CHECKS` rule as input | a rule recomputing the law |
| Case number | `apps.cases` (`case-numbers.md`), from the registration type's series | `register_case()` | scrutiny |

Some things nothing can change:

* Only holders of the establishment's Scrutiny officer role act at Scrutiny; only holders of its Case registerer role register or send back at Registration.
* Forward for registration is never offered to someone who also holds Case registerer: they would only forward the case to themselves (`SCR-11`).
* A send back at Scrutiny opens only what was flagged; a send back at Registration opens everything except the oath (`REF-01`, `REF-02`, `OTH-5`).
* There is no rejection before registration (scrutiny PRD §6).
* An answered flag the officer does not raise again is resolved at the officer's decision; a case with any flag marked cannot be forwarded or registered, so no open flag goes past Scrutiny.

#### 2.2 Roles

The PRD roles of `court-roles.md` used here are Scrutiny officer and Case
registerer. Code never checks a role: each is a bundle of the court actions
this module declares (`court_actions.py`, spec 0029 #3, the
[Access](#access) section). All five are held **per court establishment**, not
per courtroom (`RLE-02c`); one account may hold both roles (`RLE-02`); any
holder can act (`RLE-05`). Who holds them is assigned with the account
(`REG-31`, `REG-35`) and read through `apps.organizations.selectors`
(`can`, `actions_of`, `establishments_of`; checked with `organizations.access.require` / `require_any`).

| Step | Needs, at the case's establishment |
| --- | --- |
| Start at Scrutiny | any of `scrutiny.flag`, `scrutiny.send_back`, `scrutiny.forward` |
| Draft, edit and withdraw flags, raise a flag again | `scrutiny.flag` |
| Send back at Scrutiny | `scrutiny.send_back` |
| Forward for registration | `scrutiny.forward` and **not** `registration.register` |
| Register at Scrutiny | `scrutiny.forward` **and** `registration.register` |
| Start at Registration | any of `registration.register`, `registration.send_back` |
| Register at Registration | `registration.register` |
| Send back at Registration | `registration.send_back` |

Roles are checked when the action is taken. A role change is a backend
operation that applies at once (`RLE-03`), so nothing is snapshotted. Reading
is not a role (`RLE-06`): who reads a case in scrutiny is in the
[Access](#access) section. What differs between two people on the same
screen is their first action, not what they may reach (`RLE-07`).

#### 2.3 Per-state configuration

Owned by `apps.cases`, read here; nothing in it is a decision:

| Item | Read through | Used for |
| --- | --- | --- |
| Registration types of the establishment, each with its own number series | `apps.cases.selectors.registration_types(establishment_id)` | the type choice at Forward and Register (#4.4, #6.1) |
| `oathRequired` | `apps.cases.selectors.oath_required(case_id)` | the oath list and oath flags (#3.2) |

#### 2.4 Advisory checks as a business rule

The warnings the officer sees beside the case fields are evaluated by the
business rules module of [`0019`](0019-business-rules.md), so a state can add,
remove or re-grade a check without a release.

**Binding.** [`0019`](0019-business-rules.md) stores one rule per `code` and
deliberately has no per-organization variants, so this module owns the binding.

`ScrutinyRuleBinding` — `BaseModel`, `BaseActivatableModel`, `BaseAuditableModel`

| Field | Type | Notes |
| --- | --- | --- |
| `decision` | `CharField(16, choices=Decision)` | `CHECKS` (advisory checks, below) or `ROUTING` (the establishment a case goes to, #2.5) |
| `organization` | `FK("organizations.Organization", null=True, on_delete=PROTECT)` | the establishment or High Court the binding applies to; `NULL` is the national default, the only scope `ROUTING` allows (#2.5) |
| `rule_code` | `CharField(50)` | a `BusinessRule.code`, e.g. `SCRUTINY_CHECKS_DEFAULT` |
| `note` | `CharField(255, blank=True)` | why this jurisdiction differs |

`UniqueConstraint(decision, organization, condition=Q(is_active=True))`;
`UniqueConstraint(decision, condition=Q(organization__isnull=True, is_active=True))`.

For a case at establishment *E*, the binding is the first active one on *E*,
then on each ancestor of *E* (`Organization.get_ancestors()`), then the
national default. A state's checks are bound once, on its High Court. Every
deployment ships a national default for `CHECKS` in `data/seed/core`.

`ROUTING` is resolved only from the national default (#2.5), so `clean()`
refuses a `ROUTING` binding on an organization: it would never be read. The
national default is seeded per state, not in `data/seed/core`, because no
establishment is right for every deployment.

**Contract.** The input is facts computed by the case-type plugin, never by
the rule; the output is a list of warnings. Both are validated against the
rule's schemas by 0019 and again by this module.

```json
// input
{
  "case_type": "CHEQUE_BOUNCE",
  "today": "2026-08-03",
  "cheques": [
    { "index": 0, "cheque_date": "2019-04-05", "presented_on": "2016-04-04", "valid_until": "2019-07-04",
      "returned_on": "2016-04-04", "amount": 5205000, "return_reason": "FUNDS_INSUFFICIENT" }
  ],
  "notices": [
    { "index": 0, "dispatched_on": "2016-04-12", "served_on": "2016-04-14", "delivered": true,
      "late": false, "postal_receipt_uploaded": false, "delivery_proof_uploaded": false }
  ],
  "cause_of_action_on": "2016-04-28",
  "filed_on": "2026-07-04",
  "delay_applicable": true,
  "delay_prayer_present": true,
  "complainant_is_institution": true,
  "complainant_cin_or_pan_present": false
}
// output
{
  "alerts": [
    { "code": "PRESENTED_BEFORE_CHEQUE_DATE", "severity": "WARNING", "field_refs": ["CHQ-1[0]", "CHQ-8[0]"],
      "message": "Presented before the date on the cheque." },
    { "code": "NO_POSTAL_RECEIPT", "severity": "INFO", "field_refs": ["LDN-3[0]"],
      "message": "No postal receipt uploaded." }
  ]
}
```

`index` is a cheque's or a notice's number less one, as its field refs count
it (`CHQ-9[0]`, `LDN-2[0]`), so the refs still match when a removed item left a
gap in the numbers. The demand notices are listed on their own, not under the
cheques: a notice is tied to no cheque, one notice may cover several cheques,
and the counts may differ. `served_on` is when a notice was served: its delivery
date, or its return date when it was not delivered (efiling `JUR-9`), the date
the cause of action counts from. `late` is whether it was dispatched more than
30 days after the return of every cheque returned on or before it
(`case_types.notice_late`, efiling `LDN-2`), `null` when that cannot be told;
the rule reads it and never counts the days itself. Its proofs are the
documents linked to it (efiling `DCM-4`, `DCM-5`). `delay_prayer_present` is
true when the filing gives a reason for condonation of delay (`JUR-12`).

`severity` ∈ `INFO`, `WARNING`. An alert is shown as a warning line under its
field and in the *What to check* panel; the officer decides whether to mark the
field (`SCR-02`, `SCR-05a`). No alert blocks an action.

A cheque filed without its dishonour details (no return memo, or a memo
missing its presentation date, return date or reason) cannot be checked, so it
is left out of the input rather than breaking the contract for the whole case.
Code adds a `DISHONOUR_DETAILS_MISSING` warning for it under `CHQ-8[i]`,
`CHQ-9[i]` and `CHQ-10[i]`; those fields are shown empty, and each can be
flagged as missing.

The checks the national default ships with:

| Code | Rule | Source |
| --- | --- | --- |
| `PRESENTED_AFTER_VALIDITY` | presented after the cheque's validity; message *"Presented after validity — valid until [last valid day]"* under `CHQ-8[i]` | `SCR-05a`, e-filing `CHQ-11` |
| `PRESENTED_BEFORE_CHEQUE_DATE` | presented before the date on the cheque | e-filing `VAL-01/02` |
| `NOTICE_AFTER_30_DAYS` | a notice that is `late`: dispatched more than 30 days after the return of every cheque returned on or before it; under its `LDN-2[i]` | e-filing `LDN-2` |
| `DELAY_WITHOUT_PRAYER` | `delay_applicable` and no condonation prayer | `SCR-05` |
| `NON_FUNDS_RETURN_REASON` | return reason other than insufficiency of funds — check S.138 applies | e-filing §22 |
| `NO_POSTAL_RECEIPT`, `NO_DELIVERY_PROOF` | a notice without its own proof of dispatch, under its `LDN-3[i]`; a notice without its own proof of delivery, under its `LDN-6[i]`, delivered or not (spec 0021: the proof is optional either way) | screens, e-filing `DCM-4`, `DCM-5` |
| `INSTITUTION_WITHOUT_CIN_OR_PAN` | institutional complainant filed without CIN or PAN | e-filing `LIT-18a` |

**Engine.** `SCRUTINY_CHECKS_DEFAULT` is a `gorules` decision table with a
collect hit policy: one row per check, so adding a check is adding a row.

**Failures.** The checks are evaluated on every detail read, because they
depend on today's date. A missing binding, a missing or inactive rule, or an
output that breaks the contract never blocks the screen: the detail returns the
fields without alerts and one alert `CHECKS_UNAVAILABLE`, and the failure is
logged at error (`E09014`, `E09015` in the log line).

**Validation.** Saving a binding in admin dry-runs the rule through
`BusinessRuleService.dry_run()` with its decision's sample input and checks the
output against that decision's contract; a `ROUTING` rule must also name an
active court establishment. `manage.py scrutiny_check_policies` reports
establishments with no `CHECKS` binding, a deployment with no `ROUTING`
binding, bindings to inactive rules and dry-run failures; its tests run it
against test fixtures, and the seed tests check that the example seed routes.
CI does not run it as a separate step. Rules and bindings are seeded from
`data/seed/`.

A later version will **suggest** a courtroom that the Scrutiny officer can
change — for example from Gujarat's mapping of financial institutions to
courtrooms (`SCR-16`). That suggestion would be a second decision under the
same binding; it is not part of this version.

#### 2.5 Establishment and courtroom

Each state deployment has one court establishment in this version
(`RLE-00`). When a filed, signed and paid case first enters `scrutiny`, it
belongs to that establishment and has **no courtroom**. Its *Scrutinise case*
task goes to the holders of the Scrutiny officer actions there (#2.2), due `+0`,
visible to Only Users (`SCR-09`).

The establishment is named by a **business rule**, the `ROUTING` decision
bound like the checks (#2.4). The filer picks no court, and the case's
`court_id` is the courtroom chosen at Forward or Register (`SCR-16`), empty
when the case is routed, so the rule is not given it. A state changes where
cases go in admin, without a release.

* **Contract.** Input `{"case_type", "filed_on"}`; output `{"establishment": "<code>"}`. A **code**, not an id:
  codes are the same in every environment. In this version each state's rule
  returns its one establishment (`RLE-00`); the inputs are for spec 0029 P-2.
  The national-default binding is seeded per state, not in `data/seed/core`,
  and is the only `ROUTING` binding (#2.4).
* **Guarded edits.** Saving the binding dry-runs its rule (#2.4); the active
  binding cannot be deactivated, given another decision or deleted in admin
  (another rule is bound by changing its `rule_code`). The bound rule is
  re-checked when it is edited in the business-rule admin (0019 #9.1 step 5):
  renaming or deactivating it, or an edit after which the sample no longer names
  an active court establishment, is refused, and it cannot be deleted. Changing
  the establishment itself (its code, or deactivating it in organizations) is
  caught only by the startup checks below.
* **Once.** Evaluated when a case's first round opens; a case returning to a
  stage keeps its round's establishment, so a changed rule affects new cases only.
* **Fails closed.** No binding, a missing rule, an evaluation or contract
  failure, or a code that is not an active court establishment refuses the
  submission (`503 E09019`), rolled back, the case left in `PENDING_PAYMENT`.
* **Startup checks** (`check --database`): `scrutiny.W002` no binding;
  `E003` the rule names no active establishment. `W003` (hearings'
  `SCRUTINY_ESTABLISHMENT_ID` naming another establishment) is retired: hearings
  reads court roles per courtroom (#345).

Who may act at the establishment is decided by court roles (spec 0029 #10.1).

The courtroom is chosen from the establishment's active courtrooms at
**Register**, at Scrutiny (#4.4) or at Registration (#6.1), and also at
**Forward for registration** (`SCR-16`). If a courtroom was chosen at an
earlier action on the case, it is **pre-filled** and can be changed; otherwise
nothing is pre-filled. Send back does not ask for a courtroom and does not clear
one already chosen, so a case sent back from Registration and resubmitted comes
to Scrutiny with Forward's choice pre-filled. Where the establishment has one
courtroom no choice is shown and the case goes to it. The courtroom set at
registration is final. From Cognizance onward the case's work goes to the role
holders of that courtroom. Moving a registered case to another courtroom is
outside this module.

The pre-filled courtroom is the latest one recorded on the case's rounds: the
open round's own `courtroom_id` (a registration round copies Forward's, #4.1),
else that of the latest earlier round that has one. It is read from the rounds,
never from `case.court_id`, which may still hold the filer's draft court. It is
used only while it is still an active courtroom of the establishment: court
access counts only active organizations (spec 0029 #6), so a case sent to a
deactivated courtroom would reach nobody. A deactivated one is not pre-filled,
and the action needs a courtroom again (`E09017`).


### 3. Data model

```mermaid
classDiagram
    class ScrutinyRound {
        +case FK cases.Case
        +stage
        +number
        +visit_id
        +establishment_id
        +routing_reason
        +courtroom_id
        +registration_type
        +started_by
        +started_at
        +decision
        +decided_by
        +decided_at
        +comment
    }
    class ScrutinyFlag {
        +round FK
        +target_type
        +target_ref
        +target_label
        +section_id
        +reason_code
        +note
        +value_at_flag
        +auto_marked_by FK self
        +linked_flag FK self
        +carried_from FK self
        +status
        +resolved_by
        +resolved_at
    }
    class ScrutinyFlagResponse {
        +flag FK
        +kind
        +note
        +value_after
        +document_id
        +responded_by
        +responded_at
    }
    ScrutinyRound "1" --> "*" ScrutinyFlag
    ScrutinyFlag "1" --> "*" ScrutinyFlagResponse
    ScrutinyFlag --> ScrutinyFlag : carried_from
```

All models inherit `apps.core.models.BaseModel` and `BaseAuditableModel`.
Every bounded enum is a `TextChoices` in `apps/scrutiny/enums.py`.

#### 3.1 `ScrutinyRound`

One per entry of the case into `scrutiny` or `registration`.

| Field | Type | Notes |
| --- | --- | --- |
| `case` | `FK("cases.Case", on_delete=PROTECT, related_name="scrutiny_rounds")` | |
| `stage` | `CharField(16, choices=RoundStage)` | `SCRUTINY`, `REGISTRATION` |
| `number` | `PositiveSmallIntegerField` | the [`0011`](0011-case-workflows.md) visit number of that state — round 1, 2, 3 |
| `visit_id` | `UUIDField(unique=True)` | the workflow visit |
| `establishment_id` | `UUIDField(db_index=True)` | the court establishment the round is at; scrutiny and registration happen here (`RLE-02c`) |
| `routing_reason` | `CharField(32, choices=RoutingReason, blank=True)` | `FILER_SKIPPED_WARNING`, `LOW_READ_CONFIDENCE`, `NOT_MACHINE_READ`, `RANDOM_CHECK`, `RESUBMITTED`; display only (question 1) |
| `courtroom_id` | `UUIDField(null=True)` | the courtroom chosen at Forward or Register (`SCR-16`); on a registration round, Forward's choice until Register sets the final one; empty on a scrutiny round until then |
| `registration_type` | `CharField(32, blank=True)` | the type chosen at Forward (shown pre-selected at Registration) or at Register, where it is final (`SCR-13`); empty when the state has one type |
| `started_by` / `started_at` | `FK(User, null=True)` / `DateTimeField(null=True)` | first *start* |
| `decision` | `CharField(16, choices=RoundDecision, blank=True)` | `SENT_BACK`, `FORWARDED`, `REGISTERED`; empty while open |
| `decided_by` / `decided_at` | | |
| `comment` | `TextField(blank=True)` | the Case registerer's overall comment on a registration send back (`REF-02`) |

Constraints: `UniqueConstraint(case, stage, number)`;
`UniqueConstraint(case, condition=Q(decision=""))` — one open round per case.

#### 3.2 `ScrutinyFlag`

| Field | Type | Notes |
| --- | --- | --- |
| `round` | `FK(ScrutinyRound, on_delete=CASCADE, related_name="flags")` | |
| `target_type` | `CharField(16, choices=FlagTarget)` | `FIELD`, `SECTION`, `DOCUMENT`, `OATH` |
| `target_ref` | `CharField(128)` | `FIELD`: PRD field id with record index, e.g. `CHQ-9[0]` (cheque 1's return date), `ACC-2[1]` (accused 2's name), `LIT-18a[0]` (complainant 1's CIN or PAN); `SECTION`: section code, e.g. `LDN`, `JUR`; `DOCUMENT`: `case_document_id`; `OATH`: the oath id, one per complainant (`SCR-14`) |
| `target_label` | `CharField(255)` | snapshot of the target's label, e.g. "Cheque amount" |
| `section_id` | `CharField(16, blank=True)` | the section the target sits in, for grouping; empty for `OATH` |
| `reason_code` | `CharField(32, choices=DocumentIssue, blank=True)` | documents only: `BLURRY_UNREADABLE`, `PAGE_MISSING`, `WRONG_DOCUMENT`, `OTHER` |
| `note` | `TextField(blank=True)` | the note for the advocate |
| `value_at_flag` | `JSONField(null=True)` | the field's value when flagged, so re-scrutiny shows it before and after: "₹52,05,000 → ₹50,25,000" (#4.5) |
| `auto_marked_by` | `FK("self", null=True, on_delete=CASCADE)` | dates marked by the chain (#3.3) |
| `linked_flag` | `FK("self", null=True, on_delete=SET_NULL)` | a field flag and its document issue saved together |
| `carried_from` | `FK("self", null=True, on_delete=PROTECT)` | the earlier flag this one raises again (#4.5) |
| `status` | `CharField(16, choices=FlagStatus)` | #3.5 |
| `resolved_by` / `resolved_at` | | |

`UniqueConstraint(round, target_type, target_ref, condition=~Q(status=WITHDRAWN))`
— one live flag per target per round.

Target validation, at draft time:

* `FIELD` — the id is one the case type defines (`plugin.field_ids()`) and the record index exists on the case (there is a cheque 2, an accused 3). Section ids follow the filing form: `LIT`, `ADV`, `ACC`, `CHQ`, `LDN`, `JUR`, `PRY`, `WIT`, `AFF`, `DCM`. `AFF` is the complaint's affidavit, which the form shows on a screen of its own; its one field keeps its PRD id, `PRY-4`.
* A party's record index is its place among the active parties of its role (complainant 2 is `[1]`); parties are renumbered when one is removed. A POA holder's fields (`LIT-11`–`LIT-16`) sit on the record of the complainant they act for; an advocate's (`ADV-2`–`ADV-4`) are numbered in the order of the parties they act for, and `ADV-2` names each of those parties once, an institution by its own name. A party-in-person complainant's affidavit is `LIT-27` on their record. Addresses follow the PRD's order (efiling #5): the permanent address `LIT-7`, always present; `LIT-8`, whether the current address is the same; then the current address `LIT-9`, present only when it is not. The case stores a permanent address only when it differs from the first address entered, so without one `LIT-7` shows that first address. A POA holder's are `LIT-14`, `LIT-15` and `LIT-16`, in the same order.
* `SECTION` — the id is one of those sections.
* `DOCUMENT` — an active `CaseDocument` of the case. Generated documents (synopsis, complaint) cannot be flagged; the fields that render into them are flagged instead (`DOC-01`).
* `OATH` — an oath of the case, only where the state requires one (`oathRequired`, `OTH-2`); each oath is flagged on its own (`SCR-14`). The oath is not a section of the form, so `OTH` is not a section id.
* `FIELD`, `SECTION` and `OATH` need a `note`; `DOCUMENT` needs a `reason_code` or a `note`. The screen's warning — *No note — the advocate won't know what to fix* — is a rule here (`E09004`).

#### 3.3 Date chain

The plugin publishes the chain as a dependency graph (`VAL-01/02`):

```text
CHQ-1 date on cheque
 └─ CHQ-8 presentation
     └─ CHQ-9 return
         └─ LDN-2 dispatch of demand notice (warn > 30 days after return)
             ├─ LDN-6 delivery        (delivered = Yes)
             └─ LDN-7 return          (delivered = No)
                 └─ JUR-9 cause of action (service + 16 days)
                     └─ JUR-10 filing date
                         └─ JUR-11 delay
```

Drafting a `FIELD` flag on a node drafts flags on every transitive downstream
node that applies to the case (`LDN-6` or `LDN-7`, not both), with
`auto_marked_by` set and the note "Marked because {source label} was flagged".
Cheque dates follow their own cheque and notice dates their own notice: flagging
`CHQ-8[1]` marks `CHQ-9[1]`, and flagging `LDN-2[1]` marks only that notice's
dates. From a cheque's return the chain goes to **every** demand notice: a
notice is tied to no cheque, and its 30 days are measured from all the cheques'
returns (`LDN-2`), so any of them may move it. The notices are not narrowed by
comparing dates, since the flagged date is the one in doubt.

`JUR-9`, `JUR-10` and `JUR-11` are worked out from other dates and the filer
cannot edit them (PRD: auto, uneditable). They are marked only through the
chain: flagging one directly is refused (`400 E09024`), and so is raising one
again. The officer flags the date it comes from instead. Withdrawing the last
source that leads to them withdraws them even when the officer edited their note. The detail sends
`flaggable: false` on them so the workbench offers no flag action.

Withdrawing the source withdraws its auto-marked children, except any the
officer edited (gave its own note) and any that another drafted flag also leads
to: those stay, now marked by that flag (two cheques' returns lead to the same
notice). A mark the officer removed is not brought back. Auto-marked flags exist so that the filer
can edit the dependent dates without failing the ordering validations
(`REF-03`); they count as one item in the send-back message. The filer need
not answer them one by one: answering the source answers its children, and the
ordering validations make the filer fix any dependent date that no longer
fits (#5.3).

#### 3.4 Delay alert

On every detail read, `delay_applicable` is computed by the case-type plugin
against **today**, never cached (`REF-04`), and passed to the `CHECKS` rule.
When it is true and the filing carries no delay condonation prayer (`JUR-12`
empty), the default checks rule returns `DELAY_WITHOUT_PRAYER` (#2.4). The rule only
reports the fact; whether delay applies is the law, and stays in code.

The delay (`JUR-11`) and the condonation prayer (`JUR-12`) are listed only while
delay applies (efiling `JUR-12`: visible if delay exists). A reason stored while
no delay applies is not shown, so it cannot be flagged.

On send back the `JUR` delay fields are added to the scope as required
(`REF-05`, `REF-06`), whether or not the officer flagged them. The added DCA fee
is collected on resubmission through `case.balance_due` (`LIFE-12`).

#### 3.5 Flag lifecycle

```mermaid
stateDiagram-v2
    [*] --> DRAFT: officer drafts
    DRAFT --> WITHDRAWN: officer removes
    DRAFT --> RAISED: send back
    RAISED --> RESPONDED: filer corrects, re-uploads, chooses to re-record or explains
    RESPONDED --> RAISED: filer undoes the answer
    RESPONDED --> RESOLVED: decision, not raised again
    RESPONDED --> CARRIED: decision, raised again
    RAISED --> RESOLVED: decision, auto-marked date answered with its source
    RAISED --> CARRIED: decision, auto-marked date raised again
    CARRIED --> [*]
    RESOLVED --> [*]
    WITHDRAWN --> [*]
```

* `DRAFT` — visible to court staff only; freely edited or withdrawn. Nothing reaches the filer piecemeal.
* `RAISED` — sent to the filer. Never edited or deleted after.
* `RESPONDED` — the filer's latest answer stands (#5.2).
* `RESOLVED` — the officer decided without raising it again (#4.5).
* `CARRIED` — raised again: its copy (`carried_from`) is a `DRAFT` in the current round. The chain links the copies across rounds.
* `WITHDRAWN` — a draft removed.

Removing a field flag never removes its linked document issue (*"Flag removed.
The document issue … stays."*), and vice versa.

#### 3.6 `ScrutinyFlagResponse`

| Field | Type | Notes |
| --- | --- | --- |
| `flag` | `FK(ScrutinyFlag, on_delete=CASCADE, related_name="responses")` | |
| `kind` | `CharField(16, choices=ResponseKind)` | `CORRECTED` (value changed), `REUPLOADED` (document replaced), `WILL_RERECORD` (oath to be recorded again at signing), `EXPLAINED` (no change, with a note), `RERECORDED` (oath recorded again at signing; a record, not an answer) |
| `note` | `TextField(blank=True)` | required for `EXPLAINED` |
| `value_after` | `JSONField(null=True)` | `CORRECTED` |
| `document_id` | `UUIDField(null=True)` | `REUPLOADED`: the new `CaseDocument` |
| `responded_by` / `responded_at` | | |

A flag may get several responses within one correction (edited twice); the
latest decides whether it is answered (#5.2), and re-scrutiny shows it. An
`EXPLAINED` flag is shown to the court as **contested**. `RERECORDED` is added
after the correction, at re-signing, and does not change the flag's status
(#5.2).

### 4. Rounds and decisions

All decisions go through `apps.scrutiny.services.rounds`. Each takes
`select_for_update()` on the open round, checks the actor (#8.4), completes the
stage's task through `TaskService`, and calls `CaseWorkflowService.move_case`
with the round in `context`, in one transaction. Endpoints accept
`If-Match: <workflow version>`; a stale version is `412 E08005`.

#### 4.1 Opening a round

On `state_entered` for `scrutiny` or `registration`:

1. Create the round with `stage`, `number = visit_number`, `visit_id`, `establishment_id`, and `routing_reason` — the filing's own reason on round 1, `RESUBMITTED` when the case came back from correction. A registration round copies `courtroom_id` and `registration_type` from the round that forwarded it.
2. Close correction scope on the case (`close_correction`).

No flag is copied into the new round: the previous round's flags stay as they
are until the officer decides (#4.5), and a forwarded case has none open (#4.4).

The receiver is idempotent on `visit_id`.

#### 4.2 Start

`POST /scrutiny/cases/{case_id}/start/` — sets `started_by`, `started_at` on the first
call and claims the stage's task ([`0011`](0011-case-workflows.md) #7.4). The
list then shows *Under scrutiny · with {name}*. Repeat calls by the same user do
nothing; another user may start too, which claims with `take_over`.

#### 4.3 Send back (scrutiny stage)

```json
POST /api/v1/scrutiny/cases/{case_id}/send-back/
If-Match: 9
{}
```

1. At least one live `DRAFT` flag (`400 E09005`).
2. Settle the previous round (#4.5).
3. Every `DRAFT` flag becomes `RAISED`.
4. **Scope** = the targets of the raised flags (fields, sections, documents), their auto-marked dates, and the delay section when the alert is on (#3.4) (`REF-01`, `REF-03`–`REF-06`).
5. `apps.cases.services.open_for_correction(case_id, scope, round_id)`.
6. Complete *Scrutinise case*; `move_case(case, "send_back", context={"round_id", "item_count"})` → `pending_correction`; `decision = SENT_BACK`.
7. The engine opens *Correct defects* for the filer's side; on commit the filer side is notified with the item count.

#### 4.4 Forward and register (scrutiny stage)

```json
POST /api/v1/scrutiny/cases/{case_id}/forward/      (Scrutiny officer, not Case registerer)
POST /api/v1/scrutiny/cases/{case_id}/register/     (Scrutiny officer and Case registerer)
{ "courtroom_id": "…", "registration_type": "ECC" }
```

1. The action must match the actions the actor holds at the establishment (#2.2): Forward needs `scrutiny.forward` without `registration.register`; Register needs both (`SCR-11`). Without `scrutiny.forward`, either is `403 E09008`; with it, the one that does not match is `409 E09007`. The service passes `context={"registers_at_scrutiny": true|false}` to `move_case`, and the workflow's transition conditions check it ([`0011`](0011-case-workflows.md) #10.2): roles decide, the workflow enforces.
2. **Courtroom** (`SCR-16`, #2.5): `courtroom_id`, when sent, must be one of the establishment's active courtrooms (`E09017`). Omitted, the pre-filled courtroom is used — an earlier choice on the case, still active — else the establishment's only courtroom; with neither, `E09017`. At a case's first scrutiny nothing is pre-filled. `apps.cases.services.set_court()` stores it.
3. **Registration type** (`SCR-13`): where the state has more than one type, `registration_type` is required and must be one of them; nothing is pre-selected (`E09018`). At Register it is final. Where the state has one type it is omitted and that type is used.
4. No live `DRAFT` flag — new or raised again (`409 E09006` with the count). The officer sends it back or withdraws it (`SCR-19`).
5. Settle the previous round (#4.5).
6. Forward: complete the task; `move_case(case, "forward")` → `registration`; `decision = FORWARDED`. The engine opens *Register case* for the holders of the Case registerer actions there (#2.2), and a registration-stage round opens (`SCR-07`).
7. Register: complete the task; `apps.cases.services.register_case(case_id, registration_type, actor)` assigns the case number from that type's series (`case-numbers.md`) and `registered_at`; `move_case(case, "register_at_scrutiny")` → `cognizance`; `decision = REGISTERED` (`SCR-12`). The case never reaches Registration, so it has no registration send back. From Cognizance its work goes to the chosen courtroom's staff and action holders.

There is no reject action (scrutiny PRD §6). A complaint that should not proceed
is registered and dismissed by order at cognizance.

#### 4.5 Re-scrutiny

> **Rule change, 2026-12-04 (product decision, confirmed by the scrutiny PRD
> owner; applies to a send back at Scrutiny only — a send back at Registration
> carries no flags, #6.2).** Before: every raised flag was copied into the next round
> as a draft and stayed unresolved until the officer resolved it one by one
> (`POST /scrutiny/{case_id}/flags/{flag_id}/resolve/`); an unresolved copy was
> raised again on the next send back or needed acknowledgement to forward or
> register, travelling with the case; and the filer could resubmit with a
> single flag answered. Now the filer answers every flag (#5.3), the officer
> raises again only what they are not satisfied with, the decision resolves the
> rest, and a case with a flag marked cannot be forwarded or registered (#4.4).

When the corrected case returns, round *N+1* opens (#4.1). The detail lists the
flags sent back in the previous round, each with the filer's answer; a
corrected field shows its value before and after, and `field_changes` lists every
field the correction changed, flagged or not (#7.2). The officer may also flag
anything not flagged before, as in round 1, and the next send back raises the
raised-again flags and the new ones (`SCR-17`). An oath
that was not recorded again, including one the filer kept as filed, says so, with the date it was recorded, so the
officer can tell it carried over (`SCR-14`).

**Raise again.** For a flag they are not satisfied with, the officer raises it
again:

```json
POST /api/v1/scrutiny/cases/{case_id}/flags/{flag_id}/raise-again/
{ "note": "The amount still differs from the cheque." }
```

`flag_id` is a `RAISED` or `RESPONDED` flag of the previous round, sent back
at Scrutiny (`409 E09021` otherwise). This creates a `DRAFT` in the current round with
`carried_from` set, the same target, the given note (else the earlier one) and
reason, and `value_at_flag` set to the value **now**, so the next answer is
measured against what the filer last submitted. Raising a chain date again
marks its downstream dates again, as drafting does (#3.3); a linked document
issue is re-linked only when it is raised again too. A live flag
on the same target is `409 E09009`. The draft is edited or withdrawn like any
other; withdrawing it undoes the raise.

**Settling the previous round.** Send back (#4.3), Forward and Register (#4.4)
first settle every flag of the previous round that is `RAISED` or `RESPONDED`:
with a live raised-again draft it becomes `CARRIED`; otherwise it and every
earlier copy in its `carried_from` chain become `RESOLVED`, with
`resolved_by` = the deciding officer and `resolved_at` = the decision time.

The list shows *Awaiting re-scrutiny* with "All items answered" or "N items
contested" until the round is started.

#### 4.6 Edit case title

Removed (spec 0029 #3.3): no PRD asks for it and the frontend does not call
it. `PATCH /scrutiny/cases/{case_id}/title/` is not routed, so it answers `404`
to every caller, and `edit_title` is never in `allowed_actions`. The screens
still show the header action; bringing it back needs a PRD requirement and a
change to spec 0029 first.

### 5. Correction

#### 5.1 Scope

`open_for_correction(case_id, scope, round_id)` stores on the case:

```json
{
  "round_id": "…",
  "mode": "MARKED",
  "fields": ["CHQ-8[0]", "CHQ-9[0]", "LDN-2[0]", "LDN-6[0]", "JUR-9", "JUR-10", "JUR-11"],
  "sections": ["LDN"],
  "records": ["ACC[1]"],
  "documents": ["8c1e…"],
  "required": ["JUR-12"]
}
```

`scope` also carries `oaths`: the flagged oaths, which the filer answers in
correction (#5.2). An oath is not recorded during correction: the filer
chooses there whether it is recorded again at re-signing or kept as filed, and
only the oaths chosen for recording again are asked for at re-signing (#5.3,
`OTH-5`, `SCR-18`). `mode = ALL` for a send back at
Registration opens everything except the oath (`REF-02`, `OTH-5`). While the
case is in `pending_correction`, the filing endpoints accept writes only inside
the scope and refuse the rest with the cases module's own
`FIELD_NOT_OPEN_FOR_CORRECTION` error. A flagged document may be replaced; an
unflagged one may not. The case type translates each write into these refs
(0021 §7): a value with no field id of its own and adding or removing an item
need their whole section open. A party is written whole, so a field flag on a
complainant, accused or witness opens that party's record: `records` holds
`LIT[0]`, `ACC[1]`, `WIT[0]`, and the filer may edit that party but not
another, nor add or remove one, which renumbers the rest and would move the
flag onto someone else. The party's type (`LIT-2`, `ACC-1`) is the exception:
only a flag on that field, or its section, lets the filer change it, in place
(0021 §4.1, `litigant_type`). So is whether a complainant appears in person
(`LIT-1`): changing it to yes also ends their advocates and vakalatnama, and
changing it to no lets the filer add them for that complainant only, kept in
the scope as `advocates_for` (0021 §4.1, §7). And so is whether a complainant
gave a power of attorney (`LIT-10`): changing it to yes lets the filer add the
holder, the holder's ID card (`DCM-10`) and the POA document (`DCM-11`) for that
complainant only, kept as `poa_for`, and changing it to no removes them, so
`LIT-11`–`LIT-16` are no longer shown. A POA holder is open when the record of a complainant
they act for is. An advocate is only added or removed, never edited, so a field
flag in `ADV` puts `ADV` in `sections`. The prayer's values (`PRY-1`, `PRY-2`, `PRY-3`, `PRY-5`)
and the affidavit (`PRY-4`, written through `PUT /cases/{id}/affidavit`) each
open on their own. A document is replaced through
`POST /cases/{case_id}/case-documents/{id}/replace` (0021 §3.3a).

#### 5.2 Responses

* Each write by the filer to an open field sends `case_field_changed(case_id, field_ref, section, old, new, actor, records)`. The receiver records a `CORRECTED` response on the matching raised field flag, or else on the flag on `section`, and moves the flag to `RESPONDED`. `field_ref` is null for a change with no field of its own, which only a section flag answers — or, for a party edit with no section flag, every unresolved field flag on the edited party's `records` (its record indexes; a POA holder's are those of the complainants they act for), and in `ADV` every unresolved field flag in the section: the party write cannot say which of its values changed, so the officer checks them at re-scrutiny. Flags on other parties of the same role are left as they are. Such a response has no `value_after`.
* Replacing a flagged document sends `case_document_replaced(case_id, old_document_id, new_document_id, actor)` → `REUPLOADED`. The receiver matches the flag on its original document or on the latest replacement, so a second replacement is recorded too.
* A flagged oath is answered in correction, before it can be recorded (re-recording happens at re-signing, in `pending_signature`, after the submission this gate controls): `POST /cases/{case_id}/corrections/flags/{flag_id}/rerecord/` → `WILL_RERECORD` — the oath will be recorded again at signing (`SCR-18`, `OTH-5`). Only an `OATH` flag takes it (`400 E09023` otherwise). The other answer for an oath is to keep it as filed: *explain*, below.
* The latest response decides the flag's status: `RESPONDED` when it answers the flag, `RAISED` when it undoes the answer — a `CORRECTED` value equal to `value_at_flag` (never a party write, which has no `value_after`: it always answers), or a `REUPLOADED` that puts the flagged document back. For an oath, the filer switches between recording again and keeping as filed by giving the other answer; the latest one stands.
* Both signals are sent inside the write's transaction, so a response is recorded or rolled back with the write. Cases marks the scope `changed` on every accepted write, which is what lets a `mode = ALL` correction be resubmitted (#5.3).
* The filer may answer a flag without changing anything: `POST /cases/{case_id}/corrections/flags/{flag_id}/explain/` with a `note` → `EXPLAINED`. For an oath this is *keep it as filed*: the oath is not recorded again (`SCR-14`, `OTH-5`).
* When an oath is recorded again at re-signing, cases sends `case_oath_recorded(case_id, oath_id, actor)`. The receiver adds `RERECORDED` to the flag of the latest send back whose latest response is `WILL_RERECORD`, so re-scrutiny and the history show when it was recorded. The flag stays `RESPONDED`. A recording with no such flag, such as a first recording at filing, is ignored.

#### 5.3 Resubmission

`POST /cases/{case_id}/corrections/submit/` (owned here, because the gate is
about flags):

1. The case is in `pending_correction` and its latest round was sent back at Scrutiny or at Registration.
2. Every flag sent back in the round is `RESPONDED` (`SCR-18`), except a date auto-marked by the chain, which is answered when its source is (#3.3) (`409 E09022` with the ids of the unanswered flags); for `mode = ALL`, at least one change (`409 E09012`). The filing's own validations still apply, so a dependent date that no longer fits must be fixed.
   The corrected filing must also pass the completeness check of spec 0021 §6.3 (`400 E07005`, one error per gap), because correction can remove parties, evidence and documents. `return_to_signing` runs it before anything changes, so a refused submission keeps the case in `pending_correction` with its signatures as they were.
3. Complete *Correct defects*; `apps.cases.services.filing.return_to_signing(case, oaths_to_record)` → `pending_signature`. `oaths_to_record` are the oaths whose flag's latest response is `WILL_RERECORD`; an oath kept as filed (`EXPLAINED`) is not in it and carries over (`OTH-5`). Cases clears every signature in the same step (`has_signed = false`, `signature_document_id = null`), so no earlier signature counts for the corrected filing and an e-signature completed before this step is refused (`E07028`, spec 0021 §8). Scrutiny only decides when and which oaths; it never touches signing state. Until 0011 lands, the call goes through `ports.send_to_signing`.

What follows is the engine's ([`0011`](0011-case-workflows.md) #10.2): every
signatory signs again as at filing (`LIFE-13`, `SIG-07`), and each oath in
`oaths_to_record` is recorded again by its complainant (`OTH-3`, `OTH-5`).
The signing SMS follows the same list: only the complainants in
`oaths_to_record` get the *with oath* row; a complainant whose oath was kept as
filed, or was never flagged, gets the row without the oath (efiling §18.3,
v50.57). Cases sends it; this module only supplies the list.
Only when every signature and every such oath is in (`SIG-06`) does `ALL_SIGNED`
send the case to `pending_payment` if the recalculated bill is higher, else
straight to `scrutiny` (`LIFE-12`).

### 6. Registration stage

Applies only to a case forwarded from Scrutiny (`SCR-07`, `SCR-08`). A case
registered at Scrutiny never reaches it. Every action in this stage needs a
Case registerer action at the establishment (#2.2).

#### 6.1 Register

```json
POST /api/v1/registration/cases/{case_id}/register/
{ "courtroom_id": "…", "registration_type": "ECC" }
```

The type chosen at Forward is shown pre-selected and may be changed; it is
final here (`SCR-13`). So is the courtroom (`SCR-16`, `SCR-08`): Forward's
choice is pre-filled, `courtroom_id` may name another active courtroom of the
establishment, and omitted it keeps Forward's choice if still active — the same
rule as #4.4 step 2. Choosing it is part of Register and needs no court action
beyond `registration.register` (spec 0029 #10.1). The courtroom goes through
`apps.cases.services.set_court()` and onto the registration round; the
forwarding round keeps Forward's choice. `register_case`, then `move_case(case,
"register")` → `cognizance`; the round's `decision = REGISTERED`.

The *Register case* timeline states the statutory limit under each step it
governs. Under the cheque's presentation it reads *within 3 months of the
cheque date*, or *beyond 3 months of the cheque date* in warning ink where the
cheque was presented after its validity (`SCR-08a`). Only a step outside its
window takes the warning ink, and the warning stops neither action.

#### 6.2 Send back

```json
POST /api/v1/registration/cases/{case_id}/send-back/
{ "comment": "Affidavit is for a different cheque. Re-check the whole complaint." }
```

One overall comment, required; no field marking (`REF-02`, `E09010`). The case
goes to the filer: `open_for_correction(mode = ALL)` opens everything except
the oath (`OTH-5`); `move_case(case, "registration_send_back")` →
`pending_correction`; `decision = SENT_BACK` (`SCR-08`).

### 7. Read models

#### 7.1 Scrutiny list

`GET /api/v1/scrutiny/cases/?establishment=&tab=registry&claimed=anyone&search=&page=`

| Tab | Rows |
| --- | --- |
| `registry` | open *Scrutinise case* tasks of the establishment |
| `advocate` | cases of the establishment whose latest round was sent back and that have not re-entered scrutiny — in correction, re-signing or paying the balance |
| `closed` | rounds of the establishment decided `FORWARDED` or `REGISTERED`, and cases withdrawn after scrutiny, in the last `scrutiny.closed_tab_days` days |

```json
{
  "count": 6,
  "counts": { "registry": 6, "advocate": 3, "closed": 2 },
  "results": [
    {
      "case_id": "a91e…",
      "filing_number": "F/AHM/2026/00341",
      "parties": "Prateek Agrawal v. Deepak Choudhary",
      "case_type": { "key": "CHEQUE_BOUNCE", "label": "S.138 NI Act" },
      "stage": "UNDER_SCRUTINY",
      "stage_label": "Under scrutiny",
      "reason": "1 item open",
      "advocate": "Adv. Bijini Rejen",
      "with": { "id": "…", "name": "Biju B" },
      "waiting_days": 2,
      "round": 3,
      "task_id": "…"
    }
  ],
  "meta": { "...": "standard envelope" }
}
```

| `stage` | When |
| --- | --- |
| `AWAITING_SCRUTINY` | round 1, not started |
| `UNDER_SCRUTINY` | started |
| `AWAITING_RESCRUTINY` | round > 1, not started |
| `SENT_BACK` | advocate tab |
| `FORWARDED`, `REGISTERED`, `WITHDRAWN` | closed tab |

`reason`: the routing reason on an unstarted round 1; "All items answered" /
"N items contested" on an unstarted re-scrutiny; the case number on a registered row. `waiting_days` counts from the
task's creation (registry), the send back (advocate) or the decision (closed).
`claimed` is `me`, `unassigned` or `anyone`. Default order: longest waiting,
then filing number. Case columns come from one batched
`get_case_summaries` call.

`parties`: the first complainant and the first accused, with "and others" after a side
that has more. An institution is named by its own name and counted once, however many
people act for it. `search` matches the filing number, the case number or a party's name,
an institution's own or that of the person acting for it; the registration list searches
the same way.

#### 7.2 Scrutiny detail

`GET /api/v1/scrutiny/cases/{case_id}/`

```json
{
  "case": { "id": "…", "filing_number": "F/AHM/2026/00341", "parties": "Prateek Agrawal v. Deepak Choudhary",
            "submitted_at": "2026-07-04", "advocate": "Adv. Bijini Rejen" },
  "round": { "id": "…", "stage": "SCRUTINY", "number": 3, "started_by": { "name": "Biju B" },
             "summary": "3 rounds · 1 item open since 7 Jul" },
  "sections": [
    { "id": "CHQ", "title": "Cheque Details", "groups": [
      { "title": "Cheque 1", "fields": [
        { "ref": "CHQ-2[0]", "label": "Amount", "value": "₹ 52,05,000", "value_label": null, "declaration": null,
          "source_document_id": "…", "source_note": "Cheque (front)",
          "reading": { "status": "MISMATCH", "value": "₹ 50,25,000" },
          "flaggable": true, "flag_id": null }
      ] }
    ] }
  ],
  "bundle": [
    { "no": 1, "kind": "GENERATED", "name": "Complaint", "document_id": null, "page": 1, "poor_scan": false, "flag_id": null },
    { "no": 2, "kind": "GENERATED", "name": "Affidavit", "document_id": null, "page": 6, "poor_scan": false, "flag_id": null },
    { "no": 3, "kind": "SCAN", "name": "Bounced cheque", "document_id": "…", "page": null, "poor_scan": true, "flag_id": "…" }
  ],
  "oaths": [
    { "id": "…", "complainant": "Prateek Agrawal", "recorded_by": { "name": "Prateek Agrawal", "capacity": "COMPLAINANT" },
      "recorded_at": "2026-07-04T11:02:00+05:30", "carried_over": false, "flag_id": null }
  ],
  "paper_upload": { "reason": "OTHER", "reason_note": "Complainant has no Aadhaar-linked mobile number", "given_at": "2026-07-03T18:40:00+05:30" },
  "checklist": ["Names match across cheque, ID and notice", "…"],
  "alerts": [
    { "code": "PRESENTED_AFTER_VALIDITY", "severity": "WARNING", "field_refs": ["CHQ-8[0]"],
      "message": "Presented after validity — valid until 04/07/2019" }
  ],
  "courtroom": null,
  "courtrooms": [ { "id": "…", "name": "Courtroom 1" }, { "id": "…", "name": "Courtroom 2" } ],
  "registration_types": [ { "code": "ECC", "label": "eCC Criminal Case" } ],
  "flags": { "draft": [ ], "raised_last_round": [ ] },
  "field_changes": [
    { "ref": "LDN-5[0]", "label": "Whether delivered?", "section_id": "LDN", "before": true, "before_label": null, "after": false, "after_label": null },
    { "ref": "LDN-6[0]", "label": "Delivery of demand notice", "section_id": "LDN", "before": "2026-02-05", "before_label": null, "after": null, "after_label": null }
  ],
  "allowed_actions": ["start", "flag", "send_back", "forward"],
  "workflow_version": 9,
  "meta": { "...": "standard envelope" }
}
```

* `sections` follow the filing form — `LIT`, `ADV`, `ACC`, `CHQ`, `LDN`, `JUR`, `PRY`, `WIT`, `AFF` — and a section the case has nothing in is left out (no `ADV` when every complainant is a party-in-person). Values are what the filer entered, as printed in the complaint (`DOC-01`): a complainant's or POA holder's contact is the primary one, an address an object (`line1`, `city`, `district`, `state`, `pincode`), an accused's, their representative's or a witness's mobile numbers, emails and addresses each a list, primary first and empty when none was given (`ACC-6`, `ACC-7`, `ACC-16`, `ACC-17`, `WIT-5`, `WIT-6`), and the police station of each of those addresses a field of its own (`ACC-13`, `ACC-23`, `WIT-8`: a list in the same order, `null` where none was given; efiling #5 keeps it out of the composite address), rich text as stored. Each record is a group: *Complainant 1*, *Advocate 1*, *Accused 2*, *Witness 1*, *Cheque 1*, *Notice 1*; a section without records is one group named after it. A party's name, age and address carry their identity proof as `source_document_id`; an advocate's fields, the vakalatnama.
* Every value the filer files is shown, under its PRD field id ([`efiling.md`](efiling.md)), in the form's order within its record. A value deliberately left out is listed, with the reason, next to the test that enforces this (`test_every_filed_value_is_shown_to_scrutiny`). `CHQ-4` (bank details same as the previous cheque) is not stored, since the bank is copied onto each cheque, so it is not shown.
* A drop-down value comes with its label next to its code, as the complaint prints it (`DOC-05`): `value_label` on a field, `value_at_flag_label` on a flag and a history item (#7.5), `value_after_label` on a response, `before_label` and `after_label` in `field_changes`. The drop-downs are `LIT-2`, `LIT-5a`, `LIT-17`, `LIT-24a`, `ACC-1`, `ACC-4`, `CHQ-10`, `LDN-1`, `LDN-3`, `LDN-8`, `LDN-10` and `PRY-5`; the label is `null` for every other field and for an empty value. It is worked out when read and never stored, so earlier flags have it too. A response to a section flag has no `value_after_label`, as it does not record which field changed; `field_changes` does.
* `declaration` is what the filer declared instead of giving a value, as text to show beside the empty field: that they know neither a mobile number nor an email address of an accused (`ACC-6` and `ACC-7`; for the person responsible for an institution, declared separately, `ACC-16` and `ACC-17`), or that they give no CIN or PAN (`LIT-18a`). It is `null` for every other field and once the field has a value. It is not flagged on its own: the officer flags the empty field. It is shown on this screen only and is not printed in the complaint (efiling #8).
* `flaggable` is false only for a computed date (`JUR-9…11`), marked only through the date chain (#3.3); every other field can be flagged on its own (`SCR-02`). Each cheque value is mapped in the case type's `correction_fields`, so a flag on it opens just that value for correction; a flag on the IFSC, bank name or branch (`CHQ-5…7`) opens all three, since the IFSC lookup fills in the other two.
* The four Fields tabs group the sections: *Parties* `LIT`, `ADV`, `ACC`, `WIT`; *Case details* `JUR`, `PRY`; *Evidence* `CHQ`, `LDN`; *Affidavit* `AFF`.
* `reading` is present only when a reading module has supplied one: `MATCH`, `MISMATCH`, `UNREADABLE`, `NOT_IN_DOCUMENT`. It is advisory and never gates an action.
* Notes for missing proof (*No postal receipt uploaded*, *No delivery proof uploaded*) come from the plugin, from the filing's own data.
* `bundle` is numbered in bundle order, generated documents first; `poor_scan` is the upload step's mark. A generated document has no `document_id` and cannot be flagged (`DOC-01`): it is a `page` of the signed complaint that `GET /cases/{case_id}/complaint-pdf/` serves — the complaint from page 1, the affidavit on the page its signatures are on. There are none before the case is first sent for signing, and no synopsis until one is generated.
* `checklist` is display only; nothing is stored against it.
* `flags.draft` are this round's drafts; a raised-again one has `carried_from`. `flags.raised_last_round` are the flags the previous round sent back, each with its responses and `raised_again_flag_id` — its draft here, or `null` (#4.5).
* `field_changes` are the fields the last correction changed, in the form's order, each with its value when the case was sent back and now (`SCR-17`), flagged or not: when only `LDN-5` was flagged, the delivery date its new answer cleared is listed too, though `sections` no longer shows it. A value changed and put back is left out, and so is one that did not apply. It is read from the history `apps.cases` keeps of evidence, details sections and the affidavit (`correction.changes_since`), so nothing is stored for it, and that history must be kept while a case is open. A party is written whole, so its fields are not listed. Empty unless the round is open and the previous one sent the case back, so the filer's unsubmitted changes are never listed.
* `oaths` is present only where the state requires an oath: one per complainant, with who recorded it and when; `carried_over` is true when it was not recorded again in a later round (`SCR-14`). Selecting one plays the video in the centre panel.
* `paper_upload` is present only when the case was signed by uploading a physically signed copy (`SCR-15`), read from its last completed signing: a case signed digitally after a correction no longer has it. `reason` is the code the filer picked (`SIG-10`: `OTP_NOT_RECEIVED`, `DSC_NOT_WORKING`, `OTHER_PARTY_CANNOT_SIGN`, `SERVICE_NOT_RESPONDING`, `OTHER`), `reason_note` their own words, and `given_at` when the copy was uploaded.
* `alerts` are the `CHECKS` rule's output for today (#2.4), shown as a warning line under each field in `field_refs`; advisory only (`SCR-05a`).
* `courtrooms` lists the establishment's active courtrooms for the Forward / Register choice; a single courtroom means no choice is shown (`SCR-16`). `courtroom` is the pre-filled one (#2.5): `null` at a first scrutiny, or when the earlier choice is no longer active. `registration_types` lists the state's types; one type means no choice is shown (`SCR-13`).
* `allowed_actions` combine the workflow's available transitions and the roles the caller holds at the establishment: *Forward* for a Scrutiny officer only, *Register* for one who also holds Case registerer (`SCR-11`).

#### 7.3 Registration list

`GET /api/v1/registration/cases/?establishment=&search=&ordering=-waiting_days&page=` — open
*Register case* tasks of the establishment:

| Field | Source |
| --- | --- |
| `case_name`, `filing_number`, `advocates` | case summary |
| `days_since_submitted` | days since the case was filed (the screen's *Days since submitted*) |
| `days_since_cleared` | days since forwarded |
| `courtroom`, `registration_type` | chosen at Forward; either may change at Register |

#### 7.4 Registration detail

`GET /api/v1/registration/cases/{case_id}/` returns:

* `summary` — from `apps.cases.selectors.get_registration_summary`, the synopsis (efiling §15), each drop-down value with its label next to its code (`return_reason_label`, `mode_label`, `non_delivery_reason_label`): parties — each complainant and accused in filing order, a person by their own name and an institution by its name, listed once, an accused institution with the name and designation of each person responsible (`SYN-2a`); cheque date, amount, number, drawee bank, branch and account number (`CHQ-7a`); dishonour presentation date, return date and return reason; `demand_notices`, each demand notice once, listed on its own and not under a cheque, as a notice is tied to no cheque and the counts may differ (`SYN-14…21`, repeated per notice): its dispatch date, mode, tracking number and whether it was delivered (`LDN-5`), then only when it was, its delivery date and whether the accused replied (`LDN-6`, `LDN-9`), and only when it was not, its return date and reason for non-delivery (`LDN-7`, `LDN-8`); the date the cause of action arose (`JUR-9`); jurisdiction under S.142(2) as `JUR-1` answers it — the payee's bank branch and its police station when the payee deposited the cheque, otherwise the branch the first cheque is drawn on and the police station of the drawer's bank branch, with `branch_of` saying whose branch it is, so a value stored for the other basis is not shown; other complaints between the parties, with each one's court and case number when the filer says some are pending (`JUR-7`, `JUR-8`); prayer — compensation and interim compensation under S.143A;
* `scrutiny` — cleared by, rounds (count of scrutiny-stage rounds), days taken from first entry into scrutiny to forward, and `rounds` for *Show rounds* (#7.5);
* `timeline` — cheque dated, presented, returned, notice sent, notice served (on delivery, or on return when not delivered, as `notices[].served_on` in #2.4), cause of action, complaint filed, scrutiny, waiting, each with its date and a qualifier computed by the plugin: *within 3 months of the cheque date* (or *beyond 3 months of the cheque date* with `warning: true`, `SCR-08a`), *within 30 days of the return* (or *beyond 30 days of the return* with `warning: true`: more than 30 days after the return of every cheque returned on or before the dispatch, `LDN-2`), *beyond 1 month of the cause of action*. A cheque's steps come once per cheque, with `cheque_index` its place in `summary.cheques`; a notice's steps once per demand notice, after the cheques', with `notice_index` its place in `summary.demand_notices`; the other index is `null`;
* `courtroom` (pre-filled with Forward's choice while it is active, else `null`; editable) and `courtrooms`, the establishment's active courtrooms (a single one means no choice is shown, `SCR-16`);
* `registration_type` (pre-selected, editable) and `registration_types`;
* `allowed_actions` — `register`, `send_back`;
* `workflow_version`.

#### 7.5 History

`GET /api/v1/scrutiny/cases/{case_id}/history/` builds the round timeline from
[`0011`](0011-case-workflows.md) logs, rounds, flags and responses:

| Entry | Source |
| --- | --- |
| Filed · {filer} | first `submit_for_signing` log |
| Routed to scrutiny · {routing reason} | round 1 created |
| Scrutiny started · {officer} | `started_at` |
| Sent back with N items · round R | decision; each item with `target_ref` (to go to it), `target_label`, what was wrong (`note` or `value_at_flag`) and the filer's answer in that round |
| Resubmitted · {filer} · N items answered | `submit_correction` log; response counts |
| Returned to scrutiny · K items contested | next round created; `EXPLAINED` count |
| Forwarded · {courtroom} · Registered · {case number} · {courtroom} · Sent back at registration | decisions |

An item reads its answer in that round: "corrected 13 Jul", "explained 13 Jul",
"re-uploaded 13 Jul", "to be recorded again at signing" until the oath is
recorded and then "re-recorded 14 Jul", "kept as filed 13 Jul" for an oath
explained, or "not answered" while the case is with the filer. There
is no separate trail for a flag across rounds: a flag raised again appears as a
new item under the next send back. The header summary is
`"{rounds} rounds · {open} items open since {date}"`. Filing parties see the
same timeline without draft flags and without court-only notes.

#### 7.6 Filer correction view

`GET /api/v1/cases/{case_id}/corrections/` — the raised flags of the latest
send back, grouped as the screen groups them (*Flags — advocate fixes*,
*Document issues — advocate re-uploads*), each with note, reason, response
state, and whether its field or document is open; an oath flag offers its two
answers, *Record again at signing* and *Keep as filed* (#5.2); or, for `mode = ALL`, the
Case registerer's comment. Visible to the filing side (`ROLE-01`, `ROLE-03`–`ROLE-05`) and the case's court readers, never to the accused side (see [Access](#access)).

It also says what the filer may change, so the screen unlocks the same fields
the filing endpoints accept (#5.1):

* `open_refs` — the flagged fields, the fields their answers control
  (`JUR-1` opens `JUR-2` to `JUR-6a`; 0021 §7) for the same record, and the
  condonation reason a late filing needs (`JUR-12`). `JUR-9`, `JUR-10` and
  `JUR-11` are left out even when the date chain marked them, since the filer
  cannot edit them (#3.3); their flags are still listed;
* `open_sections` — sections open as a whole;
* `open_records` — parties open as a whole (`ACC[1]`);
* `open_advocates` — ids of the complainants who stopped appearing in person in this correction, whose advocates and vakalatnama may be added (#5.1);
* `open_poa` — ids of the complainants who gave a power of attorney in this correction, whose POA holder, the holder's ID card and the POA document may be added (#5.1).

All five are empty when the case is not in correction, and when `mode = ALL`,
which opens everything except the oath.

### 8. APIs

Mounted under `/api/v1/`, tags `scrutiny` and `registration`, owned by
`apps.scrutiny`, `meta` envelope, standard error shape.

#### 8.1 Scrutiny

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/scrutiny/cases/` | #7.1 |
| GET | `/scrutiny/cases/{case_id}/` | #7.2 |
| GET | `/scrutiny/cases/{case_id}/history/` | #7.5 |
| POST | `/scrutiny/cases/{case_id}/start/` | #4.2 |
| POST | `/scrutiny/cases/{case_id}/flags/` | draft a flag (#3.2) |
| PATCH / DELETE | `/scrutiny/cases/{case_id}/flags/{flag_id}/` | edit / withdraw a draft |
| POST | `/scrutiny/cases/{case_id}/flags/{flag_id}/raise-again/` | #4.5 |
| POST | `/scrutiny/cases/{case_id}/send-back/` | #4.3 |
| POST | `/scrutiny/cases/{case_id}/forward/` | #4.4 |
| POST | `/scrutiny/cases/{case_id}/register/` | #4.4 |
| PATCH | `/scrutiny/cases/{case_id}/title/` | removed (#4.6): not routed, `404` for every caller |

```json
POST /api/v1/scrutiny/cases/{case_id}/flags/
{
  "target_type": "FIELD",
  "target_ref": "CHQ-2[0]",
  "note": "Amount on the cheque reads ₹50,25,000. Correct the figure or explain.",
  "document_issue": { "document_id": "…", "reason_code": "BLURRY_UNREADABLE", "note": "" }
}
```

`document_issue` is optional; when given, a linked `DOCUMENT` flag is drafted
too (*Save both*). The response lists every flag created, including
auto-marked dates.

![Scrutiny queue, open and start sequence](../docs/sequence-diagrams/0024-scrutiny/queue-open-and-start.svg)

![Scrutiny flag and decide sequence](../docs/sequence-diagrams/0024-scrutiny/flag-and-decide.svg)

#### 8.2 Registration

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/registration/cases/` | #7.3 |
| GET | `/registration/cases/{case_id}/` | #7.4 |
| POST | `/registration/cases/{case_id}/start/` | as #4.2, for the Case registerer |
| POST | `/registration/cases/{case_id}/register/` | #6.1 |
| POST | `/registration/cases/{case_id}/send-back/` | #6.2 |

![Registration sequence](../docs/sequence-diagrams/0024-scrutiny/registration.svg)

#### 8.3 Filer side

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/cases/{case_id}/corrections/` | #7.6 |
| POST | `/cases/{case_id}/corrections/flags/{flag_id}/explain/` | #5.2 |
| POST | `/cases/{case_id}/corrections/flags/{flag_id}/rerecord/` | #5.2, oath flags only |
| POST | `/cases/{case_id}/corrections/submit/` | #5.3 |
| GET | `/cases/{case_id}/scrutiny-history/` | #7.5, filer view |

![Correct and resubmit sequence](../docs/sequence-diagrams/0024-scrutiny/correct-and-resubmit.svg)

#### 8.4 Permissions

Who may call each endpoint, the refusals and the open differences from spec
0040 are in the [Access](#access) section, which is the source of truth. In
short:

* **Court.** Every step needs a court action this module declares, held at the case's establishment (#2.2, `RLE-02c`), checked server-side when the step is taken (`RLE-04`), never by staff title (`RLE-08`). Missing it: `403 E09008`.
* **Reading in scrutiny** follows `is_court_reader` (SC-1): before registration anyone allowed an establishment action at the case's establishment, after it the chosen courtroom's staff only (0040 Q-5). An officer who registered a case keeps its row on the *Closed* tab but no longer opens it.
* **Filing side** (`ROLE-01`, `ROLE-03`–`ROLE-05`): corrections, explain, rerecord, submit, history. Court readers also read corrections and history; explain, rerecord and submit are for the filing side only. A clerk has none of these until office access exists (0040 #3.1), unless they filed the case.
* Anyone else, staff of another establishment included: `404 E00105`.
* **Employees only on the lists.** `GET scrutiny/cases/` and `GET registration/cases/` refuse an account that is not an employee's (`User.is_employee`, spec 0042) with `403 E01016` before any court lookup (spec 0040 #2). One case's routes are not gated that way: a citizen gets `404 E00105` there, as any outsider does (A-1).

#### 8.5 Error codes

Domain prefix `09` in `apps.api.errors.DOMAINS`, recorded in
[`0000`](0000-api-coding-spec.md) #9.2 (reserved).

| Code | Name | Status | Raised when |
| --- | --- | --- | --- |
| `E09001` | `ROUND_NOT_OPEN` | 409 | no open round of the right stage |
| `E09002` | `FLAG_NOT_DRAFT` | 409 | editing or withdrawing a raised flag |
| `E09003` | `FLAG_TARGET_UNKNOWN` | 400 | field id, record index, section or document not on the case; `field = target_ref` |
| `E09004` | `FLAG_NOTE_REQUIRED` | 400 | field or section flag without a note; document flag without reason or note |
| `E09005` | `NOTHING_TO_SEND_BACK` | 400 | scrutiny send back with no draft flags |
| `E09006` | `FLAGS_MARKED` | 409 | Forward or Register at Scrutiny while a flag is drafted, new or raised again; carries the count |
| `E09007` | `ACTION_NOT_FOR_ROLES` | 409 | Forward by someone allowed `registration.register` too, or Register at Scrutiny by someone allowed `scrutiny.forward` without it (`SCR-11`) |
| `E09008` | `ROLE_REQUIRED` | 403 | the actor is not allowed the court action at the establishment |
| `E09009` | `FLAG_DUPLICATE` | 409 | a live flag already on the target |
| `E09010` | `SEND_BACK_COMMENT_REQUIRED` | 400 | registration send back without a comment, or with flags |
| `E09011` | `EXPLANATION_REQUIRED` | 400 | `EXPLAINED` without a note |
| `E09012` | `NOTHING_TO_RESUBMIT` | 409 | resubmission after a registration send back with no change |
| `E07005` | `FILING_INCOMPLETE` (spec 0021) | 400 | resubmission of a corrected filing that fails the completeness check |
| `E09013` | `GENERATED_DOCUMENT_NOT_FLAGGABLE` | 400 | flagging the synopsis or complaint PDF |
| `E09014` | `CHECKS_NOT_BOUND` | 500 | logged, never returned: no binding resolves for `CHECKS`, or the bound rule is missing or inactive (#2.4) |
| `E09015` | `CHECKS_EVALUATION_FAILED` | 500 | logged, never returned: the checks rule failed or broke its contract (#2.4) |
| `E09016` | `OATH_NOT_REQUIRED` | 400 | flagging an oath where the state requires none (`OTH-2`) |
| `E09017` | `COURTROOM_REQUIRED` | 400 | Forward or Register without a courtroom and with none pre-filled, or with one that is not an active courtroom of the establishment (`SCR-16`); `field = courtroom_id` |
| `E09018` | `REGISTRATION_TYPE_REQUIRED` | 400 | Forward or Register without a registration type where the state has several, or with an unknown one (`SCR-13`); `field = registration_type` |
| `E09019` | `SCRUTINY_NOT_CONFIGURED` | 503 | a case enters scrutiny and the `ROUTING` rule names no active court establishment: no binding, a missing rule, an evaluation or contract failure, or an unknown or inactive code (#2.5); the submission is rolled back |
| `E09020` | `CASE_NUMBER_TAKEN` | 409 | Register or Register at Scrutiny: the number the series gave was taken by a write outside numbering at the same moment; the decision is rolled back and can be retried |
| `E09021` | `FLAG_NOT_RAISABLE` | 409 | raising again a flag that is not a `RAISED` or `RESPONDED` flag of the previous round sent back at Scrutiny |
| `E09022` | `FLAGS_UNANSWERED` | 409 | resubmission with a flag sent back and not answered; carries the flag ids |
| `E09023` | `RERECORD_NOT_FOR_TARGET` | 400 | choosing to record again on a flag that is not on an oath |
| `E09024` | `COMPUTED_FIELD_NOT_FLAGGABLE` | 400 | flagging or raising again a computed date (`JUR-9…11`) directly; `field = target_ref` or `flag_id` |

Workflow errors (`E08xxx`) from [`0011`](0011-case-workflows.md) pass through
unchanged — a stale version is `412 E08005`.

### 9. Cross-cutting

#### 9.1 Notifications

Through `apps.messaging` on commit. Copy is owned by the PRD's master
notifications table; this module supplies triggers and context.

| Trigger | Recipients | Context |
| --- | --- | --- |
| round 1 opened | filing side | filed, under scrutiny, filing number |
| scrutiny send back | filing side | item count, round |
| registration send back | filing side | Case registerer's comment |
| resubmitted (round > 1 opened) | filing side | — |
| registered | filing side | case number |

Court users are not notified by message; their lists and badge counts are the
notification.

#### 9.2 Configuration

| `config_set` | `config_key` | Default | Notes |
| --- | --- | --- | --- |
| `scrutiny` | `closed_tab_days` | `30` | #7.1 |

That is the only configuration-store value here. Who may act is role
assignment (#2.2); registration types and `oathRequired` are per-state
configuration owned by `apps.cases` (#2.3). Only the advisory checks are a
business rule, bound through `ScrutinyRuleBinding` (#2.4):

| Decision | National default | Kerala HC | Gujarat HC | Punjab & Haryana HC |
| --- | --- | --- | --- | --- |
| `CHECKS` | `SCRUTINY_CHECKS_DEFAULT` | inherits | inherits | inherits |

A state gets its own checks by adding one rule and one binding, with no code
change.

#### 9.3 Audit

* Rounds and flags carry `BaseAuditableModel` history: every draft edit and status change, with the user.
* Raised flags and responses are never deleted.
* Decisions are also in the workflow's append-only transition log, with `round_id` in `metadata`.

#### 9.4 Concurrency

* Every decision locks the round, then the workflow instance (through `move_case`).
* Flag drafting locks the round, so two officers drafting on the same target produce one flag (`E09009`) rather than two.
* `If-Match` on decisions: two officers deciding the same file — one succeeds, the other gets `412 E08005`.
* Registering two cases at once in the same series: the series counter row (`CaseNumberSeries`) is locked, so they get consecutive numbers; a number taken by a write outside numbering is skipped, or refused `409 E09020` if taken at the same moment.

### 10. Testing

* **Routing:** a paid case goes to the establishment with no courtroom; *Scrutinise case* opens for every holder of the Scrutiny officer actions there; Forward and Register require a courtroom of the establishment with none pre-filled at a first scrutiny, and need none when it has one courtroom; Send back sets no courtroom and clears none.
* **Courtroom (`SCR-16`):** Register at Registration with no `courtroom_id` keeps Forward's courtroom, and with another active one moves the case there, needing only `registration.register`; an inactive courtroom or one of another establishment is `E09017`, and so is Forward's choice deactivated since Forward when no other is sent. After a send back at Registration and resubmission, the scrutiny detail pre-fills Forward's choice, Forward or Register without `courtroom_id` uses it, and with another changes it; a further scrutiny send back keeps it pre-filled; a scrutiny send back before any Forward pre-fills nothing.
* **Rounds:** opened on entry to scrutiny and registration, numbered by visit, idempotent on `visit_id`; one open round per case; no flag copied into a new round.
* **Flags:** validation per target type, record index range, generated documents and computed dates refused; note rules; date-chain auto-marking per cheque, to every notice from a cheque's return, and per delivered/undelivered branch; withdrawal of the source removes unedited children no other flag leads to; linked field and document flags saved together and removed independently.
* **Delay alert:** evaluated against today; absent when a condonation prayer exists; adds the delay fields to the scope on send back.
* **Roles:** Scrutiny officer only → Forward and Send back, no Register; Scrutiny officer and Case registerer → Register and Send back, no Forward; Case registerer only → Registration actions only; no role → `403 E09008`; the wrong one of Forward / Register → `409 E09007`; a role change applies at once.
* **Registration type:** one type → no choice, that type used; several → required at Forward with none pre-selected, shown pre-selected and changeable at Register, final there; Register at Scrutiny chooses it once; the case number comes from the chosen type's series.
* **Oath:** absent where `oathRequired` is off (`E09016` on flagging); one entry per complainant with who recorded it and when; flagged one at a time; only flagged oaths are in the correction scope; no oath is recorded during correction; only oaths answered `WILL_RERECORD` are asked for at re-signing, and the case does not leave `pending_signature` until they are recorded; an oath kept as filed (`EXPLAINED`) is not asked for again, its complainant gets no *with oath* SMS, and it carries over; a Registration send back does not reopen the oath; an oath not recorded again shows as carried over in the next round.
* **Paper upload reason:** shown only for a case signed by upload.
* **Checks rule:** binding on the establishment beats the High Court, which beats the national default; each seeded check fires on its fixture, including *Presented after validity — valid until …* under the presentation date; output validated twice; failure degrades to `CHECKS_UNAVAILABLE` without blocking the screen; admin refuses a binding whose rule fails the dry run; `scrutiny_check_policies` reports unbound establishments.
* **Routing rule (#2.5):** the first round goes where the bound rule names; later rounds keep it after the rule changes; no binding, an unknown code, a courtroom's code or a malformed result refuse with `503 E09019` and leave the case in `PENDING_PAYMENT`; admin refuses a `ROUTING` binding naming no active establishment or scoped to an organization; the binding admin refuses deactivating, re-purposing or deleting the active `ROUTING` binding; the business-rule admin refuses renaming, deactivating, breaking or deleting the bound rule; `W002`, `E003`, `W003` fire; the policy command reports a missing `ROUTING` binding.
* **Boundaries:** no rule or setting can grant an action, change where a case is registered, widen the correction scope, or make an alert block.
* **Send back:** raises every draft; scope contains exactly the targets, chain dates and delay fields; case moves to `pending_correction`; *Correct defects* opens; draft flags never visible to the filer before it.
* **Responses:** field change → `CORRECTED`; document replacement → `REUPLOADED`, a second replacement too; *record again at signing* on an oath flag → `WILL_RERECORD` and `RESPONDED`, on any other flag `E09023`; switching an oath between `WILL_RERECORD` and `EXPLAINED` keeps the latest; the oath recorded at re-signing adds `RERECORDED` and leaves the flag `RESPONDED`; a recording at first filing is ignored; explain → `EXPLAINED` shown as contested; multiple edits keep the last; a value changed back to `value_at_flag` or the flagged document put back returns the flag to `RAISED`.
* **Resubmission:** refused `E09022` while any flag sent back is unanswered, listing them; an auto-marked date counts as answered once its source is; a flagged oath answered either way lets it through; `return_to_signing` receives exactly the `WILL_RERECORD` oaths; after a registration send back, refused `E09012` without a change; moves to `pending_signature`; the engine then routes through payment or straight to scrutiny by balance.
* **Re-scrutiny:** raise again creates a draft with `carried_from` and today's value, refuses `E09021` and `E09009`, and is undone by withdrawing the draft; send back, Forward and Register resolve every answered flag not raised again, with its chain, by the deciding officer, and mark raised-again ones `CARRIED`; list stage and reason.
* **Forward and register:** matching the actor's actions only (#2.2); refused `E09006` while any flag is drafted, new or raised again; register assigns the case number in the same transaction as the move; a failure in numbering rolls back the move.
* **Registration stage:** register with the type pre-selected and editable; send back needs a comment, refuses flags, and opens everything except the oath; the timeline shows *beyond 3 months of the cheque date* in warning ink for a cheque presented after validity and blocks nothing.
* **Read models:** tab membership from tasks and rounds; counts; `claimed` filter; batched case summaries (query count for a page of 50); `reading` absent without a reading module; registration timeline qualifiers; the three-round example of the screen reproduced exactly from data.
* **Permissions:** the access matrix test generated from the [Access](#access) table (SC-5); other establishments and outsiders `404 E00105`; filer sees no draft flags or court-only notes.
* **Isolation:** `apps.cases` and `apps.workflows` do not import `apps.scrutiny`.
* **API:** success paths, `meta` envelope, pagination, every code in #8.5 asserted by `code` and `field`, never message ([`0000`](0000-api-coding-spec.md) #13).

Quality checks before committing:

```bash
cd src && DJANGO_SETTINGS_MODULE=config.settings.test pytest
cd src && ruff check . && ruff format .
cd src && python manage.py check
```

---

## Access

In the format of [0040](0040-access-control.md) #5. The rules there (A-1 to
A-11) apply; this section says only what is particular to scrutiny and
registration. It covers every endpoint `apps.scrutiny` serves (`urls.py`).

The table states what the code does today, checked against the code,
SC-1, SC-4 and SC-5 included. *Refused with* lists access and
state refusals only; request validation (`400`) is in #8.5, except a `400` that refuses the step in the case's state (`E09005`, `E09023`, `E07005`). Some request checks run after the action; see the order of refusals below.

The court side reads and acts at the case's **establishment**: there is no
courtroom until Forward or Register picks one (`SCR-16`, 0040 #6.3). Every court
step is one of the actions below. Start is not an action of its own: any action
of the stage allows it (spec 0029 #3.3).

### Court actions

Declared in `apps/scrutiny/court_actions.py` (spec 0029 #3.3, #10.1).

| Action | Level | Scope | PRD role(s) | Allows |
| --- | :-: | --- | --- | --- |
| `scrutiny.flag` | E | — | Scrutiny officer | Draft, edit and withdraw flags on fields, sections, documents and oaths; raise a flag of the previous round again (`SCR-02`, `SCR-03`, `SCR-14`, `SCR-17`). |
| `scrutiny.send_back` | E | — | Scrutiny officer | Send the case back to the filer with the round's flags (`REF-01`, `LIFE-11`). |
| `scrutiny.forward` | E | — | Scrutiny officer | Forward the case for registration, choosing courtroom and registration type (`SCR-06`, `SCR-13`, `SCR-16`). With `registration.register` too, register at Scrutiny instead (`SCR-11`, `SCR-12`). |
| `registration.register` | E | — | Case registerer | Register a forwarded case, choosing the final courtroom and type (`SCR-08`, `SCR-13`, `SCR-16`). |
| `registration.send_back` | E | — | Case registerer | Send a forwarded case back to the filer with one comment (`REF-02`, `SCR-08`). |

Which staff title holds each PRD role in each state is seed data (0040 #6.5).
`registration.register` decides between Forward and Register at Scrutiny: a
holder of both `scrutiny.forward` and `registration.register` may only register
(`SCR-11`).

### Access table

No endpoint opts out of the default gates (0040 #2). The two lists add the
court-collection gate (`EmployeeOnlyMixin`, `403 E01016`); one case's routes do
not.

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Scrutiny list | `GET scrutiny/cases/` | ✗ | ✗ | ✗ | ✗ | ✗ | any of `scrutiny.flag`, `scrutiny.send_back`, `scrutiny.forward`; rows of the establishments where it is held | `403 E01016` (not an employee); `403 E09008` (no such action, or none at `establishment`) | `SCR-09`, `SCR-10`, `RLE-02c` |
| Registration list | `GET registration/cases/` | ✗ | ✗ | ✗ | ✗ | ✗ | any of `registration.register`, `registration.send_back`; rows of the establishments where it is held | `403 E01016`; `403 E09008` | `SCR-07`, `SCR-09`, `RLE-02c` |
| Read a case in scrutiny or registration | `GET scrutiny/cases/{case_id}/`, `scrutiny/cases/{case_id}/history/`, `registration/cases/{case_id}/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R` (SC-1): once registered, the courtroom's staff only (0040 Q-5) | `404 E00105` (registration detail also while the case's latest round is not a registration round, Q-15) | `RLE-06`, `RLE-07` |
| Start at Scrutiny | `POST scrutiny/cases/{case_id}/start/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R` + any of `scrutiny.flag`, `scrutiny.send_back`, `scrutiny.forward` | `404 E00105`; `409 E09001`; `403 E09008` | `SCR-09` |
| Flag | `POST scrutiny/cases/{case_id}/flags/`; `PATCH`, `DELETE scrutiny/cases/{case_id}/flags/{flag_id}/`; `POST …/flags/{flag_id}/raise-again/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + scrutiny.flag` | `404 E00105` (also a flag not on the case); `409 E09001`; `403 E09008`; `409 E09002`, `E09009`, `E09021` | `SCR-02`–`SCR-04`, `SCR-14`, `SCR-17` |
| Send back at Scrutiny | `POST scrutiny/cases/{case_id}/send-back/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + scrutiny.send_back` | `404 E00105`; `409 E09001`; `403 E09008`; `400 E09005`; `412 E08005` | `REF-01`, `LIFE-11` |
| Forward | `POST scrutiny/cases/{case_id}/forward/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + scrutiny.forward`, **without** `registration.register` | `404 E00105`; `409 E09001`; `403 E09008`; `409 E09007` (holds `registration.register`); `409 E09006`; `412 E08005` | `SCR-06`, `SCR-11`, `SCR-16`, `SCR-19` |
| Register at Scrutiny | `POST scrutiny/cases/{case_id}/register/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + scrutiny.forward` **and** `registration.register` | `404 E00105`; `409 E09001`; `403 E09008`; `409 E09007` (no `registration.register`); `409 E09006`, `E09020`; `412 E08005` | `SCR-11`, `SCR-12`, `SCR-19` |
| Edit case title (#4.6). **Removed** (spec 0029 #3.3) | `PATCH scrutiny/cases/{case_id}/title/` | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ (the route is not served) | `404` for every caller (no route) | — (screens only) |
| Start at Registration | `POST registration/cases/{case_id}/start/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R` + any of `registration.register`, `registration.send_back` | `404 E00105`; `409 E09001`; `403 E09008` | `SCR-09` |
| Register | `POST registration/cases/{case_id}/register/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + registration.register` | `404 E00105`; `409 E09001`; `403 E09008`; `409 E09020`; `412 E08005` | `SCR-08`, `SCR-13`, `SCR-16` |
| Send back at Registration | `POST registration/cases/{case_id}/send-back/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + registration.send_back` | `404 E00105`; `409 E09001`; `403 E09008`; `412 E08005` | `REF-02`, `SCR-08` |
| Read corrections and the filer's history | `GET cases/{case_id}/corrections/`, `cases/{case_id}/scrutiny-history/` | ✓ | ✓ | ✗ | ✗ | ✗ (as advocate) | `R` | `404 E00105` | `ROLE-01`, `ROLE-03`–`ROLE-05`, `RLE-06` |
| Answer a flag and resubmit | `POST cases/{case_id}/corrections/flags/{flag_id}/explain/`, `…/rerecord/`, `cases/{case_id}/corrections/submit/` | ✓ while `PENDING_CORRECTION` | ✓ while `PENDING_CORRECTION` | ✗ | ✗ | ✗ (as advocate) | ✗ | `404 E00105` (also a flag not raised in the latest send back); `409 E09001`, `E09022`, `E09012`; `400 E09023`, `E07005` | `SCR-18`, `ROLE-06`, `ROLE-07`, `OTH-5` |

- **`R` in this table** is `cases.access.is_court_reader`: before registration anyone allowed any establishment action at the case's establishment, after it the staff on the chosen courtroom's list only (0040 Q-5). On the court routes it is the first check in every view (`permissions.court_case`); on the filer's routes it is checked through `cases.access.require_filing_reader`. Both routes follow the same rule (SC-1).
- **Order of refusals on a court step:** not a reader `404`; then request validation `400` (and a malformed `If-Match`, `412 E08005`); then no open round of the step's stage `409 E09001`; then the action `403 E09008`; then a stale `If-Match` `412 E08005`. So a reader without the action gets `400` for a body the serializer refuses, and `409 E09001` rather than `403` on a case in another stage.
  - **Exception: checks the service makes.** Some body checks need the case or its round, so the service makes them after the open round and the action (and, on a decision, after the `If-Match` check). For these a reader without the action gets `403 E09008`, not `400`:
    - Send back at Registration: `comment` may be blank or missing in `RegistrationSendBackSerializer`, which refuses only a `flags` key (`400 E09010`, field `flags`). `services.rounds.registration_send_back` refuses a blank comment (`400 E09010`, field `comment`) after `403 E09008` and `412 E08005`. So `{"comment": ""}` gets `403 E09008` from a reader without `registration.send_back`.
    - Forward, Register at Scrutiny and Register: the courtroom (`400 E09017`) and the registration type (`400 E09018`), after `412 E08005`.
    - Flags: the target and note (`400 E09003`, `E09004`, `E09013`, `E09016`, `E09024`); a flag not on the case is `404` only after `403 E09008`.
- **Filing side** is `cases.access.filing_side` (0021 §9.6): the filer (`Case.created_by`), an active complainant or PoA holder who is the user or whose primary mobile on the case is the user's (`signing.signer_q`), an active advocate of a complainant or PoA holder. A clerk who filed the case is its filer; otherwise a clerk has no access (0040 #3.1). The "while" in the last row is a state, not a relationship: on a case not in correction the filing side gets `409 E09001`, not `404`.
- **Endpoints owned elsewhere (A-11).** Submitting a paid case to scrutiny (`POST cases/{case_id}/submit-for-scrutiny/`), every write during correction, replacing a flagged document (`POST cases/{case_id}/case-documents/{case_document_id}/replace/`) and the complaint PDF the bundle points to (`GET cases/{case_id}/complaint-pdf/`) are in `apps.cases`; their rows are in [0021](0021-case-filing-api.md) §13. This module checks only the correction scope those writes obey (#5.1).

### Visibility notes

- **Lists:** `GET scrutiny/cases/` filters rounds to `establishments_of(user, SCRUTINY_STAGE)`, and `GET registration/cases/` to `establishments_of(user, REGISTRATION_STAGE)`, or to the one `establishment` asked for if the caller holds a stage action there (`403 E09008` otherwise). Scrutiny happens at the establishment, so neither filters by `courtrooms_of` (0040 R-2 applies to courtroom lists). A holder at another establishment gets their own establishment's rows, never this one's. Neither list filters by `visible_case_ids` (0040 #4). For open rounds the action filter is narrower. The Closed tab also lists cases registered in the last `scrutiny.closed_tab_days` days, which `is_court_reader` gives to the courtroom's staff only. Those rows stay as a record of the establishment's work (0040 Q-5; 0029 #6.1 lets a module list its own records by its own rule): their columns come from the round and the case summary (filing and case number, parties, advocate, who handled it), never the bundle, orders or documents. Opening one is `404 E00105` unless the caller is on the courtroom's list. This is the one place where a row of this module is not a case its caller reads (0040 #4).
- **Hidden from the filer:** draft flags, court staff names and court-only notes. The corrections view lists only the raised flags of the latest send back (#7.6); the filer's history drops staff names (#7.5).
- **Hidden from the accused side (C-2):** no route of this module reaches the accused side, in any status, registered cases included. The scrutiny detail, which carries the bundle and identity proofs, reaches court readers only. This module therefore meets C-2 and answers the second half of question 6.
- **States:** every court step needs an open round of its stage (`409 E09001`); the filer's answers and resubmission need `PENDING_CORRECTION` (`409 E09001`). Forward and Register at Scrutiny refuse while a flag is marked (`409 E09006`). The registration detail answers `404 E00105` while the case's latest round is not a registration round (Q-15).
- **No staff bypass (A-10):** nothing in `apps.scrutiny` reads `is_staff`, `is_superuser` or groups. A superuser who is not an employee gets what a citizen gets; one who is an employee gets what their actions give.
- **Open questions:** 6, 15 and 0017 Q-18 (SC-1, who reads the bundle).

### Changes to the code

Where the code broke a rule of spec 0040, the change is listed here. The
section landed first, so the target was agreed before the code; SC-1 (both
steps), SC-4 and SC-5 are now built and the table above includes them. SC-2
waits for 0040 C-1.

- **SC-1, one court read rule** (A-7, R-1, R-3). Before this change, `permissions.court_case` decided court reading itself: any of this module's five actions at the latest round's establishment, whatever the status. That differed from `is_court_reader`, which the filer's routes already use, in two ways the probe showed:
  - before registration it was narrower. A court reader holding only another establishment action (for example `requests.approve_registration`) read the case's corrections and history (`200`) but got `404 E00105` on the scrutiny detail and history;
  - after registration it was the other way round. Holders of the establishment's actions kept reading the scrutiny detail, history and registration detail, while the staff on the chosen courtroom's list got `404`. On the filer's routes it is the opposite: the courtroom's staff read and the establishment's do not.

  The change comes in two steps, so that officers kept the cases they registered while 0040 Q-5 (0029 P-5) was open:
  - **First step (built).** `court_case` keeps finding the latest round (a case with none is `404`) and asks `cases.access.is_court_reader(user, case)`. Until Q-5 was answered it also kept the earlier rule beside it: a holder of any of the five actions above at the latest round's establishment read too. Before registration that added nobody, because `is_court_reader` already counts every establishment action there. After registration it kept those holders reading, beside the courtroom's staff. The action checks stay as they are.
  - **Second step (built, 0040 Q-5 answered).** Product decided that establishment holders do not keep reading a registered case: only the chosen courtroom's staff do, as `RLE-06` reads. At most they need a list of the cases they registered, for their records, and those cases must stay on the Closed tab. So `court_case` drops the earlier rule and asks `is_court_reader` alone, and the module has one read rule (R-1). The Closed tab keeps its registered rows and does **not** filter them by `visible_case_ids` (Visibility notes). `is_court_reader` does not change, so no other module changes.

  Effects of the first step:
  - a reader without the step's action gets `403 E09008` on a court step instead of `404` (A-2). Example: a court reader who holds only `requests.approve_registration` now reads the scrutiny detail and gets `403 E09008` on its steps;
  - after registration the courtroom's staff read the scrutiny detail and history, and the registration detail of a case registered at Registration (one registered at Scrutiny has none for anyone, Q-15);
  - **accepted: every establishment action reads the bundle before registration.** `is_court_reader` counts any establishment action, not only this module's five. So an Account approver (`requests.*`) today, and a Fee collector (`payments.view_collections`, 0017) once it lands, read the scrutiny detail of every case at the establishment that is not yet registered. The bundle carries every case document, identity proofs included (#7.2). This follows `RLE-06` and R-1 as written, and these holders already read the case's corrections and history on the filer's routes. Whether counter staff should read cases at all is 0017 Q-18. If Q-18 narrows `is_court_reader`, this module inherits that with no change here.

  Effects of the second step:
  - once a case is registered, a holder of the five actions who is not on the chosen courtroom's list gets `404 E00105` on its scrutiny detail, history and registration detail. That includes the Scrutiny officer who forwarded or registered it and the Case registerer who registered it. Someone who is also on the courtroom's list (for example a Magistrate registering into their own courtroom) keeps reading it, as courtroom staff;
  - the Closed tab is unchanged: the case keeps its row, with its case number, for `scrutiny.closed_tab_days` days, but the row no longer opens;
  - a court step on a registered case (for example a late `start` or `register`) answers these holders `404 E00105` instead of `409 E09001`, since reading is checked first (order of refusals above);
  - the court routes and the filer's routes now agree after registration too: the corrections and the filer's history were already `404` for these holders;
  - before registration nothing changes: a forwarded case waiting at Registration is still read by every establishment action holder.
- **SC-2, ended relationships** (A-4, C-1). The filing side counts a representation whose `to_date` has passed: the probe's ended advocate read corrections and history (`200`) and got past the action gate (`409 E09001`, not `404`). The same query counts a participant with `is_active` and a past `end_date`. No change here: `cases.access.filing_side` gets C-1 and this module inherits it. SC-5 adds the test.
- **SC-3, edit case title** (A-11). No code change. This section used to specify `PATCH scrutiny/cases/{case_id}/title/` and `cases.services.set_case_title`, which were never built. Spec 0029 #3.3 removed the step (no PRD asks for it, the frontend does not call it), and #10.1 and #12 there, with `test_edit_title_is_gone`, keep the route at `404`. #4.6, #8.1, the role table in #2.2 and the Access table now say so: `404` for every caller, `edit_title` never offered. The matrix test (SC-5) covers the row like any other.
- **SC-4, one access module** (A-8). Access lives in three places: `permissions.py` (reading), `services/rounds.require` with the `require_any` in `rounds.start` (actions), and `selectors.allowed_actions` (offers, from `organizations.selectors.actions_of`). Move the action checks and `allowed_actions` into `permissions.py` (`require_action(user, round_, action)`, `require_stage(user, round_)`, `allowed_actions(user, round_)`). Services and selectors call it, so the offers come from the same functions as the refusals.
- **SC-5, tests** (0040 #10):
  - `apps/scrutiny/tests/test_access.py`, the matrix test of this table: each profile column and each court column (`make_user(*duties, at=…)` with each action alone, both PRD roles, none, and another establishment's). Each `✓` passes and each `✗` gets its row's status and code;
  - rule tests: an action held at another establishment `404` (exists in `test_court_access.py`); a reader without the action `403 E09008`; after registration, the courtroom's staff read the scrutiny detail and history, while the officer and the registerer get `404` and the officer keeps the row on the Closed tab (SC-1, 0040 Q-5; `test_after_registration_only_the_courtroom_reads_and_the_officer_keeps_the_row`), and a step on a registered case is `404` to them and `409 E09001` to the courtroom's staff; an ended representation and an ended participant `404` (strict expected failures until C-1); a superuser `404` on one case's routes;
  - the probe used while writing this section (every profile × every endpoint, in scrutiny, in correction, forwarded, registered and before submission) is the shape the matrix test takes.

Files:
- `src/apps/scrutiny/permissions.py` (SC-1, SC-4)
- `src/apps/scrutiny/services/rounds.py`, `services/flags.py`, `selectors.py` (SC-4)
- `src/apps/scrutiny/tests/test_access.py` (SC-5)

---

## Design decisions

| # | Decision | Options | Direction |
| --- | --- | --- | --- |
| 1 | Where scrutiny lives | inside `apps.cases` / inside the engine / own app | Own app — court-side models and endpoints, one-way dependency on cases and workflows |
| 2 | Lists | own queues / pending tasks | Pending tasks (`SCR-09`, `SCR-10`) |
| 3 | Rounds | one review per case / a round per visit | A round per visit of `scrutiny` or `registration` — unlimited (`LIFE-11`) |
| 4 | Flags before send back | raised as created / drafts until sent | Drafts — the officer composes the whole round |
| 5 | Answered flags in a new round | officer resolves each / resolved unless raised again | Resolved at the decision unless raised again (rule change of 2026-12-04, #4.5) |
| 6 | Marked flags at forward or register | block / drop / acknowledge and carry | Block: send back or withdraw first (PRD owner, 2026-12-04) |
| 7 | Correction scope | scrutiny answers "is it editable" / cases stores it | Cases stores it; cases never imports scrutiny |
| 8 | Recording responses | filer marks each item / derived from case changes | Derived from case changes, plus an explicit *explain*, and for an oath an explicit *record again at signing* |
| 8a | Answering a flagged oath | re-record before resubmitting / leave oath flags out of the gate and check at signing / choose in correction, record at signing | Choose in correction (`WILL_RERECORD` or *keep as filed*), record at signing: the oath can only be recorded at re-signing, after the gated submission (`SCR-18`, `OTH-5`, efiling §4) |
| 9 | Date chain | officer marks each date / auto-mark downstream | Auto-mark (`SCR-04`) |
| 10 | Send back at Registration | to filer / to scrutiny | To the filer, everything open except the oath (`SCR-08`, `OTH-5`) |
| 11 | Machine readings | required / advisory pass-through | Advisory; never gate an action |
| 12 | Rejection before registration | allowed / not | Not (scrutiny PRD §6) |
| 13 | Who may act | designations per state / court roles | Court roles held at the establishment (`court-roles.md`); each state assigns them to its own staff titles |
| 14 | Where a case is registered | setting / follows from roles | Follows from roles (`SCR-11`); the `registrationPoint` setting is removed (PRD batch 10) |
| 15 | Courtroom | automatic allocation / chosen by people | Chosen at Forward and at Register, an earlier choice pre-filled, final at registration (`SCR-16`, PRD v3.8); a suggestion comes later |
| 16 | State differences | code branches / configuration / business rules | Roles for who acts; per-state configuration for registration types and the oath; a business rule ([`0019`](0019-business-rules.md)) only for the advisory checks |
| 17 | Which checks rule applies where | per-organization rows in 0019 / bindings owned here | Bindings owned here, resolved up the court hierarchy — 0019 stays domain-free |
| 18 | Advisory checks | hard-coded / rule-driven | Rule-driven, never blocking (`SCR-05a`) |

---

## Open questions

1. The screens show routing reasons — *Filer skipped a warning*, *Low read confidence*, *Random check*, *Not machine-read* — which suggest only some filings are routed to scrutiny. The PRD sends every paid filing there. Is routing selective, and who sets the reason?
2. The screens label the registration send back *Send back to scrutiny*; the PRD sends the case to the filer with everything open (`SCR-08`). Which is right?
3. The *Closed* tab shows a *Withdrawn* filing. Deletion is not allowed after payment (`LIFE-14`). Can a filer withdraw a filing in scrutiny or correction, and what does it become?
4. Should a raised flag carry its own deadline, or does the *Correct defects* task carry one due date for everything?
5. When a resubmission adds the DCA fee (`REF-04`), is the filer told before signing, or only at the payment step?
6. The PRD keeps the ID card court-only (`DCM-9`, `DCM-10`). Should the scrutiny bundle mark it as such? *(The second half, whether the filer-side correction view must hide a flag on it from the accused side, is answered by spec 0040 C-2: the accused side never reaches that view; see [Access](#access).)*
7. Which checks does each state want in the *What to check* panel, and at which severity?
8. Gujarat: the scrutiny PRD says the scrutiny officer and the registrar are the same person, so cases are registered at Scrutiny (`SCR-13`); `court-roles.md` §3.2 gives Case registerer to the Magistrate and not to the Scrutiny officer. Which assignment is intended?
9. ~~After a send back, is the courtroom chosen earlier kept or pre-selected, or does the Scrutiny officer choose afresh (scrutiny PRD `Q-1`)?~~ **Answered** (PRD v3.8): pre-filled and changeable; send back does not clear it (#2.5).
10. ~~At Registration, can the Case registerer change the courtroom the Scrutiny officer chose (scrutiny PRD `Q-2`)?~~ **Answered** (PRD v3.8): yes, at Register, and the courtroom set at registration is final (#6.1).
11. Which states require the oath (e-filing `Q-6`)?
12. ~~A flag raised again and then forwarded or registered instead of sent back: does it travel with the case, is it dropped, or are Forward and Register blocked?~~ **Answered** (PRD owner, 2026-12-04): blocked while any flag is marked (#4.4).
13. ~~Dates auto-marked by the chain (`SCR-04`): must the filer answer each one?~~ **Answered** (PRD owner, 2026-12-04): no; answering the source answers them, and the filing's validations make the filer fix any that no longer fit (#3.3, #5.3).
14. Should the filer's correction view tell the filer a flag was raised again, and show their previous answer (#7.6)?
15. `GET registration/cases/{case_id}/` answers `404 E00105` to a court reader while the case's latest round is not a registration round (in scrutiny, including after a registration send back and resubmission, or registered at Scrutiny), though the same reader opens its scrutiny detail. Spec 0040 A-1 keeps `404` for what the caller cannot see. Should such a visible case be `409 E09001`, as the registration actions answer, or stay `404` because the registration does not exist? ([Access](#access))

---

## Out of scope

* Machine reading, read confidence and AI consistency checks.
* Field editing, signing and payment during correction.
* Case number formats.
* Automatic courtroom allocation and suggestion; moving a registered case to another courtroom.
* Cognizance, notice and dismissal at cognizance.
* Refund notes on a lower recalculated bill.
* Notification copy.
