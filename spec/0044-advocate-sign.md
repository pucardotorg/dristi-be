# 0044 — Advocate Signing of the Complaint (state rule, signature blocks, representation endpoint)

## Status

Implemented (branch `feat/0044-advocate-sign`, on PR #468). Where the build
settled a detail the plan left open, #19 records it.

## References

- PRDs:
  - `efiling-handover.md` v49:
    - `SIG-03`: required signatories are every complainant (or their PoA holder) **and one advocate for each complainant**;
    - `SIG-04`: every party, advocates included, signs the same way;
    - `SIG-05`: every signatory's mobile is verified, and in upload mode each confirms by OTP, the filer entering it on their own screen (v50.51, issue #511);
    - `SIG-06`: no signing order;
    - `SIG-07`: re-signing after a send-back is the same step;
    - `SIG-09`: placement follows the method;
    - `SIG-11`: signing SMS, and advocates always get the *without oath* row;
    - `ROLE-01`: an advocate added on the case sees and edits it;
    - `ROLE-07`: the matrix. Advocate: *Sign digitally ✓*, *Record oath ✗*;
    - `ROLE-08`: a clerk never signs digitally;
    - `FIL-05`, `ADV-1`: the filing advocate and their juniors are auto-added;
    - `ADV-2`: "Advocate for" lists non-PiP complainants;
    - §7: "The advocate–complainant mapping feeds signing (§18)";
    - `DOC-02` (§16.6): one signature line per required signatory, "plus each signing advocate, at least one per represented complainant", labelled `Advocate for Complainant 1`;
    - `OTH-3`: advocates never record an oath;
    - §20.1: tasks follow actions.
  - `signing-methods.md` v2: `SGM-05` (methods per state).
  - `pending-tasks-handover.md`; Coda master *Pending tasks (Citizen side)*, *Sign case file* row: closed when "the signature is no longer needed (another advocate signed for the litigant they represent)".
  - `join-a-case-handover.md`: joining after registration (`JOIN-*`). This spec does **not** build it (#13).
- Specs:
  - [`0019`](0019-business-rules.md): business rules, `BusinessRuleService.evaluate`, and the contract-checked consumer pattern of `cases.services.fee_rules`;
  - [`0020`](0020-person-case-filing-schema.md) §6: `Representation`;
  - [`0021`](0021-case-filing-api.md) §2.2, §4.4, §7, §8, §8.2, §9.6, §13, §14;
  - [`0015`](0015-cdac-esign.md): authorizer contract, access table, ES-10, ES-12;
  - [`0016`](0016-pdf-services.md): the `signatures` block and anchors;
  - [`0025`](0025-data-seeding-command.md): seeding;
  - [`0040`](0040-access-control.md): access tables;
  - [`0041`](0041-pending-tasks-and-signing-tasks.md):
    - #3: `Slot`, `required_signatories`, `slots_of`, D9 and D11;
    - #5: Sign tasks;
    - #10: rollout step 4.

---

## 1. Base branch decision: build on PR #468

### 1.1 What PR #468 already has that this work needs

| Piece in PR #468 | Where | Needed here because |
| --- | --- | --- |
| `Slot(kind, key, name, label, covers)`, `PARTICIPANT` / `ADVOCATE` kinds | `cases/services/signing.py` | Advocate slots are `Slot(kind=ADVOCATE)`. The data shape already reserves them. |
| `required_signatories(case)`: one place decides who signs (D9 applied) | same | Advocate slots are added here. |
| `slot_rows()` / `slots_of(package)`: slots frozen on `ComplaintSigningPackage.signatories` | same | The round's stored slots decide the PDF blocks, the authorizer, the fully-signed check and the tasks. |
| `can_sign_case_filing`, `_check_signed` and `record_signature` read `slots_of(package)`, not `SIGNING_ROLES` | `signing.py`, `filing.py` | The advocate rule plugs into the same reads. |
| `complaint_pdf.build_payload` signature block from `slot_rows(required_signatories(case))` | `complaint_pdf.py` | Advocate blocks appear in the PDF with no template change. |
| `get_signer_case(case_id, user)`: signer access to the package, the preview and recording | `signing.py` | Reused by the advocate record endpoint. |
| `apps.workflows` task store. `ReferenceType.ADVOCATE`. `case` in the open-task uniqueness (D6, because the advocate id repeats across cases). | `workflows/` | Advocate Sign tasks. |
| `sign_tasks.open_sign_tasks` / `reconcile_sign_tasks` / `complete_sign_task` / `expire_sign_tasks`, and `slot_users()`, which returns `[]` for advocate slots ("land with step 4") | `cases/services/sign_tasks.py` | Extended here, not rewritten. |
| `_transition(..., after=)` hook, `_clear_signatures` → expire tasks | `filing.py` | Same lifecycle for advocate tasks. |

Building on `main` would mean reimplementing `Slot`, `required_signatories`,
`slots_of`, the package-slot reads and the task wiring. Every one of those would
then conflict with #468, which the 0041 rollout makes a prerequisite (step 0
→ steps 1–3 → **step 4 = this spec**).

**Prerequisite.** PR #468 is rebased onto `main` and merged first (the
rebase work is tracked in the review comment on #468). This work then
branches from `main`.

---

## 2. Context: what the code does today (`main` + #468)

### 2.1 Every case API and how signing touches it

Every route in `apps/cases/urls.py`, under `/api/v1/`:

| Endpoint | Service | Signing relevance today | Change here |
| --- | --- | --- | --- |
| `GET/POST case-types/…` | `case_types` | — | none |
| `GET cases/` | `CaseListView` → `access.involved_case_ids`, `listing.list_rows` | Lists complainant-side advocates' cases (`my_role=ADVOCATE`). `signatures_*` and `my_signature_owed` come from `signature_progress` (participants only). | `signature_progress` counts advocate slots. `my_signature_owed` is true for an advocate who owes one (#8.6). |
| `GET cases/by-number/{n}/` | `CaseByNumberView` | — | none |
| `GET/DELETE cases/{id}/` | `CasePreviewView`, `filing.delete_draft` | Delete expires Sign tasks (#468). | Advocate tasks expire with the rest (no code change). |
| `POST cases/{id}/validate/` | `filing.validation_errors` | Already requires an advocate or PiP per complainant, and a vakalatnama per represented complainant. | none |
| `POST cases/{id}/submit-for-signing/` | `filing.submit_for_signing` → `_transition(after=open_sign_tasks)` | Opens participant Sign tasks. | Evaluates the advocate rule. Opens advocate tasks. `E07052` when the rule is unavailable. |
| `GET/POST cases/{id}/complaint-pdf/` | `complaint_pdf.render_preview`, `get_or_create_signing_package` | Builds the package and stores `signatories` (slots) and `placeholders` (anchors by slot key). Resets participants' `has_signed`. | Advocate blocks and anchors. Also resets representations. Stores `signing_policy`. |
| `GET cases/{id}/complaint-pdf/signing/` | `get_signing_package` + `ComplaintSigningPackageSerializer` | `signatories[]` keyed `case_participant_id`. `is_me` comes from `signer_ids` (participants only). | Rows gain `signatory_id`, `kind`, advocate fields and `needed`. `is_me` covers advocates. Placeholders gain `signatory_id`. |
| `POST cases/{id}/participants/{pid}/sign/` | `filing.record_signature` | Participant slots only. | Unchanged contract. Its completion check becomes the shared round check (#6). |
| **new** `POST cases/{id}/representations/{rid}/sign/` | `filing.record_advocate_signature` | — | **Added** (#7). |
| `POST cases/{id}/signing-option/physical/` | `physical_sign.switch_to_physical` | Refused once any participant has signed. | Also refused once any representation has signed. |
| `POST cases/{id}/complaint-pdf/physical-upload/` | `physical_sign.upload_signed_copy` | Sends codes to each `package.signatories` row's participant mobile. | Advocate slot → the advocate account's mobile. Resets representations. |
| `POST cases/{id}/physical-sign/send-otp/`, `confirm/` | `physical_sign.send_code`, `confirm` | Token = signed participant id. Completion = every row confirmed. | Token = signed slot key. Completion = the shared round check (#6). Marks representations signed. |
| `POST cases/{id}/physical-sign/resend/` | `physical_sign.resend_code` | Body `case_participant_id`. | Also accepts `signatory_id` (#9). |
| `POST cases/{id}/return-to-draft/` | `filing.return_to_draft` → `_clear_signatures` | Clears participants. Supersedes the package. Expires tasks. | Also clears representations. |
| `POST cases/{id}/submit-for-payment/` | `filing._check_signed` | One `E07006` per unsigned slot. | Advocate coverage problems (#6). |
| `POST cases/{id}/submit-for-scrutiny/`, `GET fees/`, `GET/PUT upfront-processes/` | `fees` | Fees count advocates (`fee_facts`), not signatures. | none |
| `GET/POST/PATCH/DELETE` documents, details, evidence, affidavit, complainants, accused, witnesses, poa-holders, poa-mandates, case-participants | `participants`, `filing` | Writes are refused in `PENDING_SIGN` (`E07001`), so slots cannot change mid-round. | none |
| `POST cases/{id}/advocates/`, `GET representations/`, `DELETE representations/{rid}/` | `participants.add_advocate`, `end_representation` | Writes are draft or correction only. | `RepresentationSerializer` gains read-only `has_signed`. |
| `scrutiny.ports.generated_documents` | reads the latest package | — | none (it reads `current_file`, which now carries advocate signatures too) |
| e-sign `POST esign/_esign/` (`CASE_FILING`) | authorizer `signing.can_sign_case_filing` | Participant slots only. | Advocate slots (#7.2). |

### 2.2 Gaps this spec closes

1. `required_signatories` returns participant slots only. Advocates never sign, against `SIG-03` and `DOC-02`.
2. Nowhere stores an advocate's signature. `CaseParticipant.has_signed` / `signature_document` exist. `Representation` has neither.
3. No endpoint records an advocate signature. The e-sign authorizer refuses advocates. 0015's access table marks the column "✓ own slot once 0041 D11 lands".
4. D11 ("one advocate signature per litigant") is fixed in 0041 #3 as an owner decision "for now". The user wants the rule per state, stored in business rules, seeded from each state's own folder.
5. The PDF signature block has no advocate lines. Its placeholders are keyed by participant id.
6. Physical signing, the case list progress, the signing package serializer, the Sign task users and the signing SMS all assume a participant slot.

---

## 3. Goals

- Complainant-side advocates sign the complaint PDF in **every round**, under the deployment's **state rule** (`ADVOCATE_SIGNING`, a 0019 business rule seeded from `data/seed/<state>/signing/`).
- The complaint PDF **reserves a signature block for each advocate slot**, with the advocate's name and `Advocate for Complainant 1, 2`. Whether an advocate signing for several complainants signs **once in one block** or **once per complainant in separate blocks** is part of the state rule (#4.3).
- Advocates sign through **their own endpoint**, `POST /cases/{id}/representations/{representation_id}/sign/`. Complainants and PoA holders keep `POST …/participants/{id}/sign/`.
- The fully-signed check, the e-sign authorizer, physical signing, the list progress, the signing package and the Sign tasks all read **one** function of the round's stored slots and policy, so they cannot disagree.
- `ROLE-08` (no clerk), `OTH-3` (no advocate oath), `SIG-04` (same mode) and `LIFE-13` (an edit clears everything) hold for advocates too.

## 4. The state rule: `ADVOCATE_SIGNING`

### 4.1 Where it lives

```text
data/seed/kerala/signing/advocate_signing_rules.toml
data/seed/gujarat/signing/advocate_signing_rules.toml
data/seed/punjab_haryana/signing/advocate_signing_rules.toml
```

- Each file seeds `core.BusinessRule` with `code = "ADVOCATE_SIGNING"`. The code is the same in every state. One deployment is one state, so each deployment seeds only its own folder, like `payments/` (data/seed/README "Filing fees, one state per deployment").
- `core/` seeds **no** default. No rule fits every state, the same reasoning as scrutiny `ROUTING`.
- Engine `gorules`, as the fee rules use, so a state can branch on the facts.

### 4.2 Contract (`apps/cases/services/signing_rules.py`)

This follows the pattern of `fee_rules.py`. The contract schemas live in code,
and both the facts and the result are checked against them on every evaluation.
`TestAdvocateSigningRuleContract` asserts that every seeded state file's
`rule_input_schema` / `rule_output_schema` equals the code contract.

Input (facts the case computes; the rule never recomputes them):

```json
{
  "case_type": "CHEQUE_BOUNCE",
  "advocate_count": 2,
  "complainants": [
    {"ordinal": 1, "is_institution": false, "has_poa_holder": true,  "is_party_in_person": false, "advocate_count": 2},
    {"ordinal": 2, "is_institution": true,  "has_poa_holder": false, "is_party_in_person": true,  "advocate_count": 0}
  ]
}
```

- `advocate_count` is the number of distinct active advocates across complainant representations.
- Each complainant row is an active complainant, with the active advocates acting for them.

Output:

```json
{ "advocate_signs": true, "coverage": "ONE_PER_LITIGANT", "block": "PER_ADVOCATE" }
```

| Key | Values | Meaning |
| --- | --- | --- |
| `advocate_signs` | `true` / `false` | `false`: no advocate slot this round. `coverage` and `block` are then ignored, but must still be valid. |
| `coverage` | `ONE_PER_LITIGANT` | `SIG-03`, 0041 D11. Every represented complainant must be covered by **at least one** signed advocate slot whose `covers` includes them. |
| | `EVERY_ADVOCATE` | Every advocate slot must be signed. |
| | `ONE_PER_CASE` | Any one signed advocate slot covers the case. |
| `block` | `PER_ADVOCATE` | One slot, and one PDF block, per advocate. `covers` holds every complainant the advocate represents, and one signature covers them all. |
| | `PER_REPRESENTATION` | One slot and block per (advocate, complainant) pair. `covers` holds that one complainant. An advocate for two complainants has two blocks and signs twice, with two e-sign transactions, one per block. |

### 4.3 Seeded values

`SIG-03` and `DOC-02` are the same in every state PRD we have. So all three
files seed:

```text
advocate_signs = true, coverage = ONE_PER_LITIGANT, block = PER_ADVOCATE
```

Each file states this in its header comment, and a state changes its rule in
admin (0019 #9, dry run first). Seeding is insert-only, so a deployment that
needs another value edits the rule in admin. Example of a branching rule a state
may write: `coverage = complainants exists is_institution ? "EVERY_ADVOCATE" : "ONE_PER_LITIGANT"`.

### 4.4 When it is evaluated, and freezing

- `required_signatories(case)` evaluates the rule (`signing_rules.advocate_policy(case)`) and returns `(slots, policy)`. The existing callers take only the slots, through a thin wrapper.
- `submit_for_signing` and `return_to_signing` evaluate it through `open_sign_tasks`, and `get_or_create_signing_package` evaluates it again.
- The result is **frozen on the package**: new field `ComplaintSigningPackage.signing_policy` (`JSONField`, default `{}`), next to `signatories`. From then on every reader uses `policy_of(package)`, never the live rule. An admin edit mid-round does not change a round in progress, in the same way slots freeze (0041 #3).
- A package with an empty `signing_policy` was built before this change. It is read as `advocate_signs = false`, so its round finishes as it started ("old packages keep their old slots", 0041 #5.2).

### 4.5 Failure: default when missing, fail closed when broken

- **No active rule** (not seeded yet, or deactivated): the `SIG-03` /
  spec 0041 D11 default applies, `advocate_signs = true`,
  `coverage = ONE_PER_LITIGANT`, `block = PER_ADVOCATE`, logged with
  `event=ADVOCATE_SIGNING_RULE_DEFAULTED`. It is the PRD's own rule, so an
  environment deployed before its state folder is seeded keeps filing (PR #506
  review).
- **A rule that exists but fails** (broken expression, or a result outside the
  contract) raises `503 E07052 ADVOCATE_SIGNING_RULE_UNAVAILABLE`, logged with
  `event=ADVOCATE_SIGNING_RULE_UNAVAILABLE`. `submit-for-signing`, the package
  build and `return_to_signing` roll back: a broken rule must not decide who
  signs.

A database system check, `cases.W003` (`Tags.database`, run by
`check --database` and `migrate`), warns when no active `ADVOCATE_SIGNING`
exists (the default is in force, not the state's choice). It errors (`cases.E003`) when the rule exists but a sample evaluation
breaks the contract. This is modelled on `scrutiny.system_checks.check_routing`.

---

## 5. Slots

### 5.1 Building advocate slots (`required_signatories`)

The participant slots are as in #468 (D9 applied). Then, if `policy.advocate_signs`:

1. Read the active `Representation` rows of the case whose `case_participant` is an active `COMPLAINANT`, with `select_related("advocate__user", "case_participant")`.
   - The accused side's advocates never sign the filing.
   - A PoA holder is not represented (`Representation.clean` allows only complainant or accused clients), so coverage is by the complainant, even when their PoA holder signs.
2. Skip representations whose advocate is not `ApprovalStatus.ACCEPTED` or whose user is inactive. A skipped advocate's complainants then rely on their other advocates. If none is left, the round cannot complete: see the guard in point 5.
3. Group the slots:
   - `PER_ADVOCATE`: one slot per advocate.
     - `key` = `AdvocateProfile.pk`;
     - `covers` = their clients' participant ids, ordered by ordinal;
     - `representation_ids` = their representation ids.
   - `PER_REPRESENTATION`: one slot per representation.
     - `key` = `Representation.pk`;
     - `covers` = `(client,)`;
     - `representation_ids` = `(rep,)`.
4. Fill the remaining fields:
   - `name` = `advocate.name or advocate.user.name or "-"`;
   - `label` = `Advocate for Complainant 1, 2` (`DOC-02`, using the same `Complainant N` labels as the participant slots).
5. Order the slots after the participant slots, by the first covered complainant's ordinal, then by advocate name, then by key. This order is deterministic, so the PDF never reshuffles.

**Guard.** The validation check (`validation_errors`, §6.3) adds a problem, `E07005` on
`participants.<id>`: "Complainant #n's advocate is not approved." This applies
when an advocate signature is required for a represented complainant and none
of that complainant's advocates can sign, so the round cannot be started and
then never finish. The check evaluates the rule; if the rule is unavailable it
reports nothing and `submit-for-signing` refuses with `E07052` itself, as the
fee check does.

**Replacing an advocate in correction** (PR #548 review). An advocate can be
rejected, deactivated or made a clerk after filing. If the court then sends the
case back without opening the advocates section (`ADV`), the guard above
refuses `return_to_signing`, and the filer could not change the advocate
(`E07029`). So these writes are accepted whatever the correction scope:

- `add_advocate`, when every client it names has no advocate who can sign:
  their advocates were all rejected, deactivated or made clerks
  (`signing.clients_without_signing_advocate`), or the filer has ended them in
  this replacement. This closes as soon as one of the client's advocates can
  sign.
- `end_representation`, for a representation whose advocate can no longer
  sign, or one added in this replacement (to undo a wrong choice).
- Adding, replacing or removing the client's vakalatnama, while they have no
  advocate who can sign or have an advocate added in this replacement.

This is checked at write time, not opened at send back, so it also covers an
advocate deactivated during the correction. The write is still recorded and
announced like any correction (`correction.check_write(permitted=True)`).

Each such complainant is recorded on the scope (`advocate_replacements`) with
the representations they had when the replacement began. The completeness
check then requires, for each one given a new advocate, a vakalatnama uploaded
after their newest advocate was added: `E07005` on `documents.VAKALATNAMA`.
An earlier vakalatnama does not count, whether it was the old advocate's or
an earlier replacement's (in the same correction or after a return to draft),
so the case is never signed again with the wrong one. The filer uploads it
after adding the advocate.

### 5.2 `Slot` changes

```python
@dataclass(frozen=True)
class Slot:
    kind: str                    # PARTICIPANT | ADVOCATE
    key: uuid.UUID               # participant id | advocate id (PER_ADVOCATE) | representation id (PER_REPRESENTATION)
    name: str
    label: str
    covers: tuple = ()           # advocate slots: complainant participant ids
    advocate_id: uuid.UUID | None = None
    representation_ids: tuple = ()
```

- `slot_rows` writes `kind`, `covers`, `advocate_id` and `representation_ids` for advocate rows.
- Participant rows keep `{key, name, label}`. The PDF template and the old rows are unchanged.
- `slots_of` reads the new keys with defaults.

The key spaces cannot collide within one package: participant, advocate profile
and representation ids are all UUIDs from different tables. The anchors
(`placeholders`) stay keyed by `key`.

### 5.3 PDF signature block

The block needs no template or renderer change. `build_payload` already sets
`data["signatories"] = slot_rows(required_signatories(case))`, and the
`signatures` block (`composer.py`, `python_renderer._signatures`) lays out every
`{key, name, label}`: two to a row, a reserved box of `box_height = 64`, and an
anchor per key. Advocate slots therefore get:

- their own reserved box, with their name and `Advocate for Complainant …`;
- an anchor in `package.placeholders[key]`;
- a placeholder row in the signing package, used by `POST esign/_esign/`.

`PER_ADVOCATE` gives one box per advocate (one signature, "the same" block for
all their complainants). `PER_REPRESENTATION` gives one box per pair (separate
signatures). The template stays `case-complaint` v1. `data.signatories` is still
`[{key, name, label}]`, and the extra keys are ignored by `composer`.

## 6. The round: one function decides

New, in `signing.py`:

```python
@dataclass(frozen=True)
class RoundState:
    signed: frozenset      # slot keys signed (digital) or confirmed (physical)
    needed: frozenset      # unsigned slot keys still required
    not_needed: frozenset  # unsigned advocate slot keys made redundant by coverage
    complete: bool

def round_state(package, signed_keys) -> RoundState: ...
def signed_keys(package) -> set: ...   # digital: participants.has_signed + representations.has_signed;
                                       # physical: package.physical_confirmed
```

Rules:

- **Participant slots.** All of them are always required.
- **Advocate slots, by `coverage`:**
  - `EVERY_ADVOCATE`: every advocate slot is needed until signed.
  - `ONE_PER_LITIGANT`:
    - A complainant is covered once a signed advocate slot covers them.
    - An unsigned advocate slot is **not needed** when every complainant in its `covers` is covered.
    - For example, A covers {1, 2} and B covers {1}. B signs: A is still needed for 2. A signs: B is not needed.
  - `ONE_PER_CASE`: once any advocate slot is signed, every other one is not needed.
- **`complete`** is true when `needed` is empty.

Every reader switches to `round_state`:

| Reader | Today (#468) | Now |
| --- | --- | --- |
| `filing._check_signed` (`submit-for-payment`) | one `E07006` per unsigned participant slot | One `E07006` per key in `needed`. Participant slots on `participants.<id>`, advocate slots on `signatories.<key>`, with message `"{label} has not signed."` |
| `record_signature` completion | no unsigned participant slot | `round_state(...).complete` |
| `record_advocate_signature` completion (#7) | — | same |
| `physical_sign.confirm` completion | every `package.signatories` row confirmed | `round_state(package, physical_confirmed).complete` |
| `can_sign_case_filing` | caller signs as an unsigned participant slot | The caller signs as an unsigned participant slot, **or** owns an advocate slot in `needed` (#7.2). |
| `signature_progress` (list) | participants (on `main`) | `done = len(signed)`, `total = len(signed) + len(needed)`. The total can drop as coverage makes slots not needed. 0021 §2.2 is updated to say so. |
| Sign tasks | complete or expire participants | complete the signer's task; expire each `not_needed` advocate task (#10) |

The `E07006` message changes to "Every required signatory must sign first."
Tests assert codes, not messages.

---

## 7. Advocate signing: the representation endpoint

### 7.1 Storage

Signatures are stored on `Representation`, which already has history
(`SimpleHistory`):

| Field | Type | Notes |
| --- | --- | --- |
| `has_signed` | `BooleanField(default=False)` | |
| `signature_document` | `FK("files.File", PROTECT, null=True, related_name="+")` | the signed copy the advocate's e-sign produced, as on `CaseParticipant` |

- An advocate slot is **signed** when all of its `representation_ids` have `has_signed`. Recording sets every one of them in one write, so "some" never happens.
- Migration: `cases/0010_advocate_signing.py` adds the two fields to `Representation` and `HistoricalRepresentation`, and `signing_policy` to `ComplaintSigningPackage`. It is schema only, with no `RunPython` (AGENTS.md).
- This replaces the separate `AdvocateSignature` model 0041 mentions (D2).

Clearing joins every existing participant clear, with the same `update(...)`:

- `_clear_signatures`;
- `get_or_create_signing_package` (a new round);
- `physical_sign.upload_signed_copy`, which resets `has_signed`.

### 7.2 E-sign authorizer (`can_sign_case_filing`)

The existing conditions stay: the case is `PENDING_SIGN`, it is not `PHYSICAL`,
`file_id` is the open package's `current_file`, and no `CASE_FILING`
transaction is active. Add the advocate branch. The user is allowed if, for
some advocate slot in `round_state(...).needed`:

- `slot.advocate_id`'s `AdvocateProfile.user_id == user.pk`, matched by account only and never by mobile;
- the profile is `ACCEPTED`;
- `user.is_active`;
- `user.role != Role.CLERK` (`ROLE-08`, ES-12; a clerk has no `AdvocateProfile`, but the check is explicit).

So:

- an advocate whose complainants are already covered is refused (`403 E03005`);
- an accused's advocate is refused (no slot);
- a filer who is not that advocate is refused.

### 7.3 `POST /cases/{case_id}/representations/{representation_id}/sign/`

Request (same shape as the participant endpoint):

```json
{ "signature_document_id": "uuid-of-esign-signed-file" }
```

Response `200`:

```json
{
  "representation_id": "uuid",
  "advocate_id": "uuid",
  "signatory_id": "uuid",
  "covers": ["complainant-participant-uuid"],
  "has_signed": true,
  "signed_at": "2026-12-16T10:00:00Z",
  "signature_document_id": "uuid"
}
```

Service `filing.record_advocate_signature(case_id, representation_id, user, signature_document_id)`,
all in one `transaction.atomic()` with the case locked:

1. **Find the case.** `lock_case(get_signer_case(case_id, user))`. A complainant's advocate is on the filing side already. Anyone else gets `404 E00105`.
2. **Find the representation.** It must be active on this case, else `404`. If its client is not an active complainant, refuse with `400 E07053 NOT_A_SIGNING_ADVOCATE` on `representation_id`.
3. **Repeat after the case moved on.** If the slot is already signed and the case is `PENDING_PAYMENT` or `UNDER_SCRUTINY`, refuse with `409 E07007`, mirroring `record_signature`.
4. **Status and mode.** The case must be `PENDING_SIGN` (`409 E07004`) and not `PHYSICAL` (`409 E07044`).
5. **Package.** The open package must exist, else `400 E07038`, as for participants.
6. **Find the slot.** The slot is the advocate slot of `slots_of(package)` whose `representation_ids` contains `representation_id`. If there is none, refuse with `400 E07053`. This happens when the policy says no advocate signature, the package is old, or the advocate was not approved at build.
7. **Slot state.**
   - Slot already signed: `409 E07007` (message "This signatory has already signed.").
   - Slot in `not_needed`: `409 E07054 ADVOCATE_SIGNATURE_NOT_NEEDED`.
8. **E-sign transaction.** Find a `SUCCESS` `ESignTransaction` with `signed_file_id = signature_document_id`, `entity_type = CASE_FILING` and `entity_id = case`. If none, `400 E07009`.
9. **Check the signature** (`_check_advocate_signature`):
   - **Document used elsewhere.** The document is already some participant's `signature_document`, or a representation's outside this slot: `400 E07026`. The participant check (`_check_signature`) gains the mirror check against representations.
   - **Signer.** `esign.signer` must be the slot's advocate account, or `400 E07027`. The match is by account only; the advocate's mobile is never used.
   - **Signed before submission.** `esign.completed_at` is before `_submitted_for_signing_at(case)`: `400 E07028`.
   - **Older copy.** `esign.source_file_id != package.current_file_id`: `400 E07038`.
10. **Record.** Set `has_signed = True` and `signature_document = signature_document_id` on every representation in the slot. Set `package.current_file = signature_document_id`. Compute `state = round_state(...)`. If `state.complete`, set the package `COMPLETE`.
11. **Tasks** (#10):
    - complete this slot's Sign task (`actor = user`);
    - expire every task of a slot in `state.not_needed` with `NO_LONGER_RELEVANT`.
12. **Finish.** `touch(case, user)`. If complete, `enter_payment(case, user)`, the one entry used by participants and paper. Set `signed_at = esign.completed_at` on the response.

Who may **call** it: the filing side (`get_signer_case`). The same holds for the
participant endpoint: anyone on the filing side may record, but only the
advocate's own e-sign can produce an accepted signature (step 9). The access
table row says so (#12).

Swagger (`ParticipantSignView`'s pattern):

```python
@extend_schema(
    request=SignatureSerializer,
    responses={
        200: AdvocateSignedSerializer,
        **error_responses(
            errors.NOT_A_SIGNING_ADVOCATE.example(field="representation_id"),
            errors.ADVOCATE_SIGNATURE_NOT_NEEDED,
            errors.SIGNATURE_NOT_FOUND.example(field="signature_document_id"),
            errors.SIGNATURE_ALREADY_USED.example(field="signature_document_id"),
            errors.SIGNED_BY_SOMEONE_ELSE.example(field="signature_document_id"),
            errors.SIGNED_BEFORE_SUBMISSION.example(field="signature_document_id"),
            errors.SIGNED_OLDER_VERSION.example(field="signature_document_id"),
            errors.INVALID_STATUS_TRANSITION,
            errors.ALREADY_SIGNED,
            errors.WRONG_SIGNING_OPTION,
        ),
    },
)
```

URL: `cases/<uuid:case_id>/representations/<uuid:representation_id>/sign/`,
name `representation-sign`, view `RepresentationSignView`. Tags come from the app.

### 7.4 Client flow (for the frontend)

1. `GET /cases/{id}/complaint-pdf/signing/`. Find the row with `kind = "ADVOCATE"`, `is_me = true` and `needed = true`, and its placeholder by `signatory_id`.
2. `POST /esign/_esign/` with `entity_type = CASE_FILING`, `entity_id = case`, `file_id = current_file_id`, `sign_placeholder = placeholder`.
3. After the ESP callback, `POST /cases/{id}/representations/{row.representation_ids[0]}/sign/` with `signed_file_id`. Any representation id of the slot works.

---

## 8. Signing package and list (read APIs)

### 8.1 `SignatorySerializer` (each `signatories[]` row)

| Field | Participant row | Advocate row |
| --- | --- | --- |
| `signatory_id` (**new**) | participant id | slot key |
| `kind` (**new**) | `PARTICIPANT` | `ADVOCATE` |
| `case_participant_id` | participant id (unchanged) | `null` (now nullable) |
| `advocate_id` (**new**) | `null` | advocate profile id |
| `representation_ids` (**new**) | `[]` | the slot's representations |
| `covers` (**new**) | `[]` | complainant participant ids |
| `name`, `label` | as today | advocate name, `Advocate for Complainant 1, 2` |
| `has_signed` | `CaseParticipant.has_signed` | slot signed |
| `needed` (**new**) | `true` until signed | `false` once signed or not needed |
| `is_me` | `signer_ids` match | `advocate.user == caller` |
| `confirmed` | paper: key in `physical_confirmed` | same |

`signer_ids(case_id, user)` returns slot keys, including advocate slots whose
advocate is the caller. `_signed()` in the serializer reads `signed_keys(package)`.

### 8.2 `SignaturePlaceholderSerializer`

This gains `signatory_id` and `kind`. `case_participant_id` is kept, and is
null for advocate rows. `signer_name` / `reason` = the slot's name / label.

### 8.3 Package

`ComplaintSigningPackageSerializer` gains `signing_policy`
(`{advocate_signs, coverage, block}`), so the screen can say "one advocate per
complainant".

### 8.4 Representations

`RepresentationSerializer` gains read-only `has_signed`.

### 8.5 Case preview

`CasePreviewSerializer.representations` follows `RepresentationSerializer`
(`has_signed`), so it needs no extra work.

### 8.6 `GET /cases/` (`listing.list_rows`)

- `signatures_done` / `signatures_total` come from `signature_progress`, rebuilt on `round_state` (#6).
- `my_signature_owed` is true when the case is `PENDING_SIGN` and `round_state.needed` contains a slot the caller signs as:
  - a participant by `signer_q`;
  - an advocate slot whose advocate is the caller.
- This stays a fixed number of queries per page:
  - one representations query, joined to the caller's `AdvocateProfile`;
  - one query reading the current packages of the page.

---

## 9. Physical signing (`SIG-05`)

Advocates confirm a paper copy by OTP, like every signatory: the code goes to
the advocate's own account number, and is confirmed from their link or entered
by the filer (issue #511, `SIG-05` v50.51: "entered on the uploader's screen").

| Piece | Change |
| --- | --- |
| `signatory_token(case_id, key)` / `participant_from_token` | Sign the **slot key**. Renamed `signatory_from_token`; the old name stays as an alias. Existing links carry participant ids, which are participant slot keys, so they keep working. |
| `_mobile_of(key)` | A participant slot uses the primary case mobile, as today. An advocate slot uses `AdvocateProfile.user.mobile_number`. |
| `_send_codes` at upload | Codes go to every party, and to the fewest advocate slots that cover every complainant (`signing.fewest_advocate_slots`, #471). Every signatory's earlier code is revoked. Another advocate still needed can be sent one with `resend`. |
| `confirm` | Confirms every slot sharing the number, as today. Completion is `round_state(package, physical_confirmed).complete`. On completion, participants in participant slots and the representations of **confirmed** advocate slots get `has_signed = True` and `signature_document = current_file`. |
| `send_code`, `confirm` on a slot in `not_needed` | `409 E07054`. |
| An advocate who can no longer sign | Uses the rule digital signing uses (`signing.advocate_user_ids`: approved, active account, not a clerk). `send-otp`, `resend`, `confirm` and `filer-confirm` refuse them with `409 E07055`. `confirm` checks this again, because they may lose eligibility after the code was sent. `_mobile_of` still returns their number, so codes already sent for a replaced copy are still revoked. At upload, the fewest covering advocates are chosen only among those who can sign, so a co-advocate is asked instead. The upload is refused (`409 E07055`), with confirmation on or off, when those advocates cannot complete the round. |
| Upload with confirmation off | The filer names the advocate rows who signed the copy in `advocate_signatory_ids` (their `signatory_id`s). Each must be an advocate row (`400 E07053`) who can still sign (`409 E07055`, on the field), and together they must make `round_state` complete with every party (`400 E07056`). Every party and only those advocates are confirmed and recorded as signed. A redundant advocate is never marked signed by guesswork (PR #548 review). The field is ignored while confirmation is on. |
| `resend` body | Accepts `signatory_id` (new) or `case_participant_id` (kept). It is `400 E00001` when neither or both are sent. `E07050` covers an advocate account with no mobile. |
| `switch_to_physical` | Also refused (`E07044`) when any representation `has_signed`. |
| `upload_signed_copy` | Also resets `Representation.has_signed`. |

## 10. Sign tasks (0041 step 4)

All of this goes in `cases/services/sign_tasks.py`:

- **Users.**
  - `slot_users(case, slot)` for `ADVOCATE` returns `[advocate.user]` when the user is active and not a clerk.
  - Clerks are never users (`ROLE-08`); office access (`OFC-06`) does not grant signing.
- **Reference** (`_reference(slot)`):
  - `PER_ADVOCATE`: `(ReferenceType.ADVOCATE, advocate_id)`, as 0041 #5.1.
  - `PER_REPRESENTATION`: `(ReferenceType.REPRESENTATION, representation_id)`. This is a new `ReferenceType` value; the `workflows` migration alters only `choices`.
- **Opening.**
  - `open_sign_tasks` opens one task per advocate slot too.
  - `reconcile_sign_tasks` drops its `kind == PARTICIPANT` filter and matches on `(reference_type, reference_id)`, not on `reference_id` alone.
- **Completing.** `complete_sign_task(case, slot, actor)` takes a slot, not a participant id. `record_signature` passes the participant slot. `record_advocate_signature` passes the advocate slot. `physical_sign.confirm` does not complete tasks: paper opens none (#468).
- **Expiring.** `expire_not_needed(case, slots)` expires each `not_needed` slot's task with `NO_LONGER_RELEVANT` (D11 lifecycle in 0041 #5.2).
- **SMS.** `send_signing_sms` for an advocate slot sends `CASE_FILING_SIGNATURE_PENDING_SMS` to the advocate account's mobile. Advocates always get the *without oath* row (`SIG-11`).
- **OTP verification.** `refresh_sign_task_users` is unchanged. `refresh_task_users` (OTP, 0041 #7) binds no person and never touches advocates, who are matched by account.

The task's `slot_label` is `Advocate for Complainant 1, 2`. In `GET /tasks/` the
filer and co-complainants see it with `can_act: false` (`SAME_SIDE`).

## 11. Errors (domain `07`, in `apps/cases/errors.py`)

The codes are the next free ones. `main` and every remote branch stop at
`E07051`.

| Code | Name | Status | When |
| --- | --- | --- | --- |
| `E07052` | `ADVOCATE_SIGNING_RULE_UNAVAILABLE` | 503 | The state's `ADVOCATE_SIGNING` rule is broken or off-contract, so the case cannot enter signing (#4.5). A missing rule uses the `SIG-03` default instead. |
| `E07053` | `NOT_A_SIGNING_ADVOCATE` | 400 | Field `representation_id`. The representation's advocate has no slot this round: an accused's advocate, the policy says advocates do not sign, an old package, or an advocate not approved when the package was built. |
| `E07054` | `ADVOCATE_SIGNATURE_NOT_NEEDED` | 409 | The advocate slot's complainants are already covered (D11 / `ONE_PER_CASE`): signing, a paper code or a confirmation is refused. |
| `E07055` | `ADVOCATE_CANNOT_SIGN` | 409 | Paper signing: the advocate is no longer approved, their account is inactive, or it is a clerk's. A code or confirmation is refused, and so is an upload whose advocates who can sign cannot complete the round (#9). |
| `E07056` | `ADVOCATES_DO_NOT_COVER` | 400 | Field `advocate_signatory_ids`. Upload with confirmation off: the advocates named do not meet the state's rule (#9). |

These existing codes are reused with the same meaning: `E07004`, `E07007`,
`E07009`, `E07026`, `E07027`, `E07028`, `E07038`, `E07039`, `E07044`, `E07046`,
`E07047`, `E07050`. `E07006` keeps its code and its message is updated.
`E07007`'s message becomes "This signatory has already signed." Tests assert
codes and fields.

## 12. Access (spec 0040 format; updates to 0021 §13.2 and 0015's table)

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Record an advocate signature | `POST cases/{id}/representations/{rid}/sign/` | ✓ records it; the signature must be the slot's advocate's own e-sign | ✓ own slot (signs); ✓ records another's | ✗ | ✗ | ✗ (never, `ROLE-08`) | ✗ | `404 E00105`; `409 E07004`, `E07007`, `E07044`, `E07054`; `400 E07009`, `E07026`, `E07027`, `E07028`, `E07038`, `E07053` | `SIG-03`, `ROLE-07`, `ROLE-08` |
| Sign a case filing (0015) | `POST esign/_esign/` `CASE_FILING` | ✓ own unsigned participant slot | **✓ own needed advocate slot** (was "✗, ✓ once D11 lands") | ✗ | ✗ | ✗ | ✗ | `404 E00105`; `403 E03005` | `SIG-03`, `ROLE-08` |
| Confirm a paper signature | `physical-sign/send-otp/`, `confirm/` | link token + code | link token + code (own slot) | — | — | — | — | adds `409 E07054` | `SIG-05` |

0021 §13.2's "Record a signature" row keeps its scope (participants). Its
Complainant's advocate cell keeps "records it; never signs for the client".
Reading the package and the preview is unchanged: advocates are filing side
(`access.filing_side`, #487).

## 13. Non-goals

- **Joining a registered case** (`join-a-case-handover.md`: vakalatnama upload, fee, `JOIN-*`). An advocate on the filing side already sees, edits and lists the case on `main` (#487). After registration, any party's advocate reads it (`case_ids_visible_to`). Advocate signing applies only to the complaint at filing and correction.
- Accused-side advocate signatures, and signing any other document (applications have their own signer, `ALC-28`).
- Method placement (`SIG-09`, signing on every appended document), batch signing (`SGM-04`), DSC enablement (0038 #18.1). The authorizer treats every method alike.
- Office access, and a clerk sending for the advocate's signature (`OFC-06`, `DSB-18`).
- Changing the PDF template version.

## 14. Rollout

Each step is its own PR and is green on its own.

| Step | Content | Needs |
| --- | --- | --- |
| R | **PR #468 rebased onto `main` and merged** (tracked on #468). | — |
| 1 | **Rule.**<br>- `signing_rules.py` (contract, `advocate_policy`, `E07052`);<br>- `data/seed/{kerala,gujarat,punjab_haryana}/signing/advocate_signing_rules.toml`;<br>- autouse test fixture seeding Kerala's (like `fee_rules`);<br>- `cases.W003` / `cases.E003`;<br>- data/seed/README section "Advocate signing, one state per deployment";<br>- README seed command list. | R |
| 2 | **Slots and storage.**<br>- `Slot` fields, advocate slots in `required_signatories`;<br>- `signing_policy` on the package;<br>- `Representation.has_signed` / `signature_document`, migration `0010`;<br>- `round_state`, `signed_keys`, and every reader in #6 switched;<br>- clearing in the three places;<br>- validation guard (#5.1).<br>Advocate blocks now print. Until step 3, a policy with `advocate_signs = true` cannot complete a round, so steps 2 and 3 ship together, or step 2 ships with every state seeded `advocate_signs = false` and step 3 flips the seed. | 1 |
| 3 | **Endpoint and authorizer.** `record_advocate_signature`, `RepresentationSignView`, URL, serializers (#8), `E07053` / `E07054`, the authorizer branch. | 2 |
| 4 | **Paper.** Physical signing for advocate slots (#9). | 2 |
| 5 | **Tasks and SMS.** Advocate tasks and SMS (#10), `ReferenceType.REPRESENTATION`. | 3 |
| 6 | **Specs.**<br>- 0021 §8: new §8.3 "Advocate signatures", D11 moved here from 0041 #3 with its state rule, errors in §7's table, §2.2 progress semantics, §13.2 row, §14 summary;<br>- 0015's access row;<br>- 0041 #3 and #10 (step 4 done, links here);<br>- 0016 none. | with 3 |

## 15. Testing

Assert codes and fields, not messages (AGENTS.md). Run once on PostgreSQL
(`DATABASE_URL`).

**Rule (`test_signing_rules.py`):**
- Each seeded state file's schemas equal the code contract.
- Every seeded rule evaluates on sample facts within the contract.
- A malformed or off-contract rule gives `E07052` on `submit-for-signing`, and the case stays `DRAFT_IN_PROGRESS` with no task; a missing or inactive rule uses the `SIG-03` default.
- The same failure on `return_to_signing` leaves the case `PENDING_CORRECTION`.
- Changing the rule mid-round does not change the open package's slots or policy.
- `cases.W003` / `E003` are reported as specified.

**Slots and PDF:**
- `PER_ADVOCATE`: A for {1, 2} gives one block labelled `Advocate for Complainant 1, 2`, with one anchor.
- `PER_REPRESENTATION` gives two blocks.
- Blocks are in a stable order.
- `advocate_signs = false` gives no advocate block.
- Accused advocates are never slotted.
- An unapproved advocate gets no slot. A complainant left with no signing advocate fails validation (`E07005`).
- A juniors-style second advocate gets their own slot (D11).
- Labels use complainant ordinals after renumbering.

**Round (`round_state`), table-driven over the three coverages:**
- A{1,2}, B{1}: B signs and A is still needed; A signs and B is not needed.
- `EVERY_ADVOCATE` needs both.
- `ONE_PER_CASE`: the first signature completes advocate coverage.
- A PiP complainant needs no advocate.
- A PoA (D9) complainant still needs advocate coverage.

**Endpoint:**
- Happy path, with `current_file` chaining from the previous signer.
- The last signature (advocate or participant, in either order, `SIG-06`) enters payment and raises the bill.
- Every error row in #7.3, by code and field.
- A document reused across participant and representation gives `E07026`.
- A signature by the filer's e-sign on the advocate's slot gives `E07027`.
- `PER_ADVOCATE`: one call marks every representation of the slot.
- Rollback of the call leaves the tasks and the package unchanged.

**Authorizer:**
- An advocate with a needed slot is allowed.
- Refused with `403 E03005`:
  - a not-needed slot;
  - an accused's advocate;
  - a clerk;
  - an inactive or unapproved advocate;
  - a paper case;
  - a stale `file_id`;
  - a concurrent transaction.

**Read APIs:**
- Package `signatories` and placeholders carry `signatory_id`, `kind`, `needed` and `is_me` for the advocate.
- `GET /cases/` gives the advocate `my_signature_owed` and `signatures_total` shrinking under coverage, in a fixed query count.

**Paper:**
- The advocate gets a code at the advocate account's mobile.
- `confirm` by the advocate counts.
- A not-needed advocate gets `E07054`.
- Completion under each coverage.
- `resend` with `signatory_id`; old links with participant ids still work.
- `switch_to_physical` is refused after an advocate e-signature.

**Clearing:**
- `return-to-draft`, a correction's `return_to_signing`, a new package and a new upload clear representation signatures.

**Tasks:**
- One advocate task per slot with `users = [advocate.user]`, completed by the signature.
- The others expire `NO_LONGER_RELEVANT` per coverage.
- `PER_REPRESENTATION` uses `REPRESENTATION` references.
- The SMS goes to the advocate's mobile.

**Isolation:** `apps.users` still does not import `apps.cases`.

## 16. Design decisions

| # | Decision | Instead of | Why |
| --- | --- | --- | --- |
| D1 | The advocate rule is a 0019 business rule `ADVOCATE_SIGNING`, seeded per state under `data/seed/<state>/signing/`; with no rule the `SIG-03` / D11 default applies, and a broken rule fails closed | D11 hard-coded (0041), or a `Configuration` flag | The owner asked for a state rule in business rules, in state folders. It follows the fee-rule precedent: a contract in code, every evaluation checked, and admin edits with a dry run. The default keeps an unseeded environment filing under the PRD's own rule; failing closed on a broken rule stops a filing missing a signature the state requires. |
| D2 | Signatures on `Representation.has_signed` / `signature_document` | A new `AdvocateSignature` model (0041 mention) | It mirrors `CaseParticipant`, so the clearing, history, `E07026` uniqueness and admin all follow the same paths. Rounds are already separated by package and clearing. |
| D3 | The policy is frozen on the package (`signing_policy`) | Re-evaluate the rule on every read | Slots already freeze per round (0041 #3). A mid-round admin edit must not strand a signer or finish a round early. |
| D4 | `block` (`PER_ADVOCATE` / `PER_REPRESENTATION`) in the rule | Always one block per advocate | The PDF "reserves space per signatory, either separate or shared". `DOC-02` allows "at least one per represented complainant". A state can choose separate signatures per complainant with no code change. |
| D5 | A separate `representations/{id}/sign/` endpoint | Overloading `participants/{id}/sign/` | Requested. An advocate is not a participant. The path names the representation that gives the right to sign. |
| D6 | One `round_state` for every reader | Per-reader checks | The fully-signed check, the authorizer, paper, the list and the tasks cannot disagree, as 0041 #3 requires of slots. |
| D7 | Advocates are matched by account only | Mobile matching (`signer_q`) | An advocate is a registered, approved account. Mobile matching exists only for parties without accounts (efiling §18), and is refused for clerks and the filer (ES-12). |
| D8 | Advocates confirm paper by OTP | Exempting advocates | `SIG-05`: every required party confirms by OTP to their own number (entered by the filer since #511). |

## 17. Open questions

| # | Question | Blocks |
| --- | --- | --- |
| Q-1 | Does any state differ from `SIG-03` (one advocate per complainant)? For now all three seeds are identical (#4.3). | the per-state seed values only |
| Q-2 | Must an advocate who is **not needed** still be able to sign voluntarily, for example so their name shows as signed on the PDF? This spec refuses it (`E07054`), following the master task table. | step 3 |
| Q-3 | `PER_REPRESENTATION` means an advocate does one Aadhaar OTP per complainant. Is that acceptable, or should one e-sign fill every block of the advocate (multi-placement, `SIG-09`)? | the `PER_REPRESENTATION` value only |

## 18. Affected files

- `src/apps/cases/services/signing_rules.py` (new): contract and `advocate_policy`.
- `src/apps/cases/services/signing.py`: `Slot` fields, advocate slots, `round_state`, `signed_keys`, `policy_of`, `signer_ids`, `signature_progress`, the authorizer.
- `src/apps/cases/services/filing.py`: `record_advocate_signature`, `_check_signed`, `record_signature` completion, `_clear_signatures`, `_check_signature` uniqueness, validation guard.
- `src/apps/cases/services/complaint_pdf.py`: `signing_policy` on build, representation reset.
- `src/apps/cases/services/physical_sign.py`: slot keys, advocate mobile, completion, `resend` body.
- `src/apps/cases/services/sign_tasks.py`: advocate users, references, completion and expiry, SMS.
- `src/apps/cases/services/listing.py`: `my_signature_owed` for advocates.
- `src/apps/cases/services/checks.py` (or a new `system_checks.py`): `cases.W003` / `E003`.
- `src/apps/cases/models.py`: `Representation.has_signed` / `signature_document`; `ComplaintSigningPackage.signing_policy`.
- `src/apps/cases/migrations/0010_advocate_signing.py`.
- `src/apps/cases/serializers.py`: `SignatorySerializer`, `SignaturePlaceholderSerializer`, `ComplaintSigningPackageSerializer`, `RepresentationSerializer`, `AdvocateSignedSerializer`, `PhysicalSignResendSerializer`.
- `src/apps/cases/views.py`: `RepresentationSignView`. `src/apps/cases/urls.py`: the new route.
- `src/apps/cases/errors.py`: `E07052`–`E07054`, two messages.
- `src/apps/cases/admin.py`: `has_signed` in `RepresentationAdmin.list_filter`.
- `src/apps/workflows/enums.py`: `ReferenceType.REPRESENTATION` (+ choices migration).
- `data/seed/kerala/signing/advocate_signing_rules.toml`, `data/seed/gujarat/signing/…`, `data/seed/punjab_haryana/signing/…`; `data/seed/README.md`; `README.md`.
- Tests:
  - `src/apps/cases/tests/test_signing_rules.py`, `test_advocate_signing.py` (new);
  - updates to `test_filing.py`, `test_physical_sign.py`, `test_complaint_pdf.py`, `test_api.py`;
  - fixture in `tests/conftest.py`.
- Specs: 0021 §2.2, §7, §8 (new §8.3), §13.2, §14; 0015 access row; 0041 #3, #10.

## Related specs

0015, 0016, 0019, 0020, 0021, 0025, 0038, 0040, 0041.

## 19. Implementation notes

What the build settled, in the order a reviewer meets it:

- **Labels follow `ADV-2`**: `Advocate for Complainant 1, Complainant 2`
  (efiling §16.4, §16.8), not the shortened `Complainant 1, 2` used in #5.
- **Missing rule / failing closed** (#4.5): `submit-for-signing` and a
  correction's `return_to_signing` evaluate the rule before the case moves. A
  missing rule uses the `SIG-03` default (PR #506 review: no deploy step
  seeds the state folder); a broken one leaves the case where it was
  (`503 E07052`). The completeness check never fails on the rule. A
  **preview** of a draft shows no advocate block while a broken rule cannot be
  read; the copy to sign always reads it.
- **Advocate Sign tasks open at submit** with the participants', under the
  rule as it stands, and `reconcile_sign_tasks` aligns them to the frozen
  package when it is built (it now also skips slots already signed or no
  longer needed).
- **Physical signing** keeps the link token as the slot key (old participant
  links keep working) and `physical-sign/resend` accepts `signatory_id` or the
  old `case_participant_id`; its errors stay on the field sent. A not-needed
  advocate gets `409 E07054` on send-otp, resend and confirm.
- **`signatures_total` before the package is built** counts participant slots
  only: the rule is not evaluated per listed case. Once the package exists it
  counts every signed or still-needed slot (#6).
- **`E07006` field**: advocate slots report on `signatories.<slot key>`;
  participant slots keep `participants.<id>`.
- **Swagger**: the slot kind enum is pinned as `SigningSlotKindEnum`.
- **Docs** (PR #506 review): 0021 §8 has a new §8.3 with D11 and the
  scrutiny note on empty advocate boxes; 0041's status and rollout step 4
  point here.
- **Paper** (PR #506 review, #471): codes go to the fewest covering advocates.
- **PR #548 review**:
  - With confirmation off, only the advocates the filer names are signed (#9, `E07056`).
  - Paper signing refuses an advocate who can no longer sign (#9, `E07055`).
  - In correction, an advocate who can no longer sign can be replaced, with their vakalatnama, whatever the scope (#5.1).
- **Tests**: Kerala's rule is seeded for every cases test (`conftest.fee_rules`)
  and every scrutiny test (`advocate_signing_rule`), as each deployment seeds
  its own folder. `open_signing_package` freezes the policy and reconciles the
  tasks as the real build does.
