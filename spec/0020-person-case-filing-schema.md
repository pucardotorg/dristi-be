# Person, Case Filing, and Evidence Management Schema

## Status
Proposed

## 1. Goal

Model the complete lifecycle of case filing and participant management, such that:

- Any human can exist in the system before registration (as accused, witness, etc.) and later claim their record.
- Participant data is frozen at filing time while person records remain current.
- Power of attorney relationships, advocate representation, and participant roles are tracked separately and can change over time.
- Case documents and evidence are categorized and linked to cases with type-specific metadata.
- Address records are immutable snapshots to preserve what was served at what address.
- Multiple case types can be supported without altering the core case table.

This spec builds on:
- **0002**: BaseModel for audit fields (`created_by`, `updated_by`, `created_at`, `updated_at`)
- **0004**: Simple Audit History for version tracking and change history
- **0005**: User model for registered accounts
- **0006**: Active flag pattern for soft deletes
- **0008**: Organization model
- **0014**: File storage service for document management

## 2. Core Identity: The `person` Table

### 2.1 Purpose

One row per human being the system knows of, whether registered or not. A person can be a litigant, an accused named in a filing, a witness, a power of attorney holder, or hold multiple roles across different cases.

### 2.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `name` | varchar(256) | NULLABLE | Full name; a blank value is stored as NULL. Optional here because a witness may be named by designation alone; every other case role requires its participant's name (§4) |
| `phone_number` | varchar(16) | NULLABLE | E.164 (`+`, country code, number, digits only), any country; a blank value is stored as NULL |
| `email_address` | varchar(256) | NULLABLE | |
| `relation` | varchar(16) | NULLABLE | Relationship type (S/O, D/O, W/O, etc.) |
| `relative_name` | varchar(256) | NULLABLE | Father's / spouse's / guardian's name; required when `relation` is set |
| `date_of_birth` | date | NULLABLE | Not after today's date in India (IST); `TIME_ZONE` is UTC, so the server's date is not used |
| `age` | smallint | NULLABLE, CHECK 0–150 | Approximate age, only when the date of birth is unknown ("aged about 45"); cleared whenever `date_of_birth` is set |
| `gender` | varchar(32) | NULLABLE | One of: MALE, FEMALE, OTHER |
| `institution_id` | uuid | FK → institution, NULLABLE | When acting for an institution (see §3) |
| `designation` | varchar(128) | NULLABLE | Role within the institution, e.g. Director, Branch Manager, Authorised Signatory |
| `disability_status` | boolean | NULLABLE | Whether the person is differently abled; NULL when not answered |
| `verification_level` | varchar(16) | NOT NULL, default ASSERTED | See §2.3 |
| `user_id` | uuid | FK → app_user, NULLABLE, UNIQUE | NULL until they register |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel (spec 0002) |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel (spec 0002) |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel (spec 0002) |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel (spec 0002) |

### 2.3 Verification Levels

Identity verification is a spectrum. The `verification_level` field records how we know this person is who they claim to be:

| Level | What Happened | Example |
|-------|---------------|---------|
| `ASSERTED` | Someone typed a name into a form. No contact, no proof. | An accused named by the complainant at filing |
| `CONTACTED` | We sent something to a number and it reached them | A surety who opened an SMS link and signed |
| `VERIFIED` | OTP confirmed — they control that number | A complainant who filed, a POA at filing |

### 2.4 Design Decisions

**Why `user_id` is nullable and unique:**
- An accused can exist in the system before they ever register (`user_id = NULL`).
- When they do register, their existing `person` row links to their new `User` record via `user_id`.
- The uniqueness constraint ensures one person cannot claim multiple user accounts.

**Why `phone_number` is nullable:**
- Not every person has a phone number at creation (a minor, an uncontacted party).

**Why `age` alongside `date_of_birth`:**
- The exact date of birth of an accused or witness is often unknown, while the complaint still states an approximate age ("aged about 45"). `age` records that. When the date of birth is known it is the only source of truth: `age` is cleared on save, and today's age is computed from the date of birth (`Person.current_age`, which the API returns as `age`). Storing both would let the stored age go stale at the next birthday and contradict the date of birth. Because any age changes over time, `case_participant.age_at_filing` freezes the age that was true on the filing date (§4).

**Why `disability_status` is a nullable boolean:**
- The filing form asks only whether the person is differently abled, not the kind of disability, so a true or false is all that is recorded. The question may go unanswered, and "not answered" must not read as "no", so a missing value is stored as NULL. It is current data on the person, not frozen on the participant: the case returns it from the person and a PATCH changes it there (spec 0021 §4.1). Earlier values were converted: `NONE` to false, any kind of disability (`VISUAL`, `HEARING`, `MOBILITY`, `COGNITIVE`, `OTHER`) to true.

**Why `phone_number` is any E.164 number, not an Indian mobile:**
- A party may live abroad, or be reachable only on a landline. Unlike a `User`'s login number (spec 0005), this number is only for contacting the person, so any country is accepted. The model validator and a `CHECK` constraint use the same pattern, `^\+[1-9][0-9]{6,14}$`.

**Why every save is validated:**
- The rules that need more than one field (a relation needs the relative's name, a designation needs an institution) and the date-of-birth check run in `full_clean()`, which Django calls only from forms. `Person.save()` and `Institution.save()` call it themselves, so a plain `create()` from a service cannot store a record that breaks them. Names are trimmed first, so a whitespace-only name is rejected as missing.

**Why the API does not show who entered a person or institution:**
- Records are often entered by the other side (the complainant's advocate records the accused). `created_by` / `updated_by` stay in the database, the history tables and the admin, but serializers do not expose them.

**Why addresses are FKs, not embedded:**
- Immutability requirement (see §7) — addresses are snapshots, not live fields.
- Multiple persons can share an address without duplication.

**Why `designation` lives on `person`:**
- It describes the person's role at the institution in `institution_id` (for example, the Director who files for a company), so it is only meaningful when `institution_id` is set.
- Like the rest of `person`, it holds current data. If a filing must preserve the designation as it was at filing time, it belongs in the participant snapshot (§4).

### 2.5 Open Questions

**Uniqueness constraints:**
The current schema permits duplicate persons with the same name and no phone number. Matching logic is implemented at the application layer, and is deliberately narrow:
- The only `person` a party write reuses is the **filer's own**: when the filer adds themselves (`"self": true`, spec 0021 §4.1), their `person` is fetched by `user_id`, or created from their account at `VERIFIED` if they have none yet. A client never sends another person's id, so a filer cannot attach, or read back, someone else's record.
- Every other party gets a **new** row at `ASSERTED`, with no attempt to match by name or phone.
- The `person` row holds current data and may change; what a case must keep is its own copy, the participant's `*_at_filing` snapshot (§4.4), which only the case's own writes change. Today a party write changes one thing on the person, which has no snapshot: any person's `disability_status`, on create and on PATCH, also when the person is the filer (`"self": true`). A person has no addresses: each case keeps them as its contacts (§4.6). A person another user has registered and claimed is changed only by that user, by an advocate filing the case who actively represents them, or by a filer who is an active complainant on the case.
- An individual complainant's or POA holder's permanent address is their first address on the case unless the write sends a different `permanent_address`, which is then stored as a `PERMANENT_ADDRESS` contact (§4.6). Only they have one.
- Duplicate asserted records resolve when the person registers and claims their row (a separate flow, not part of case filing).

## 3. Legal Entities: The `institution` Table

### 3.1 Purpose

One row per non-human party the system knows of: a company, LLP, partnership firm, proprietorship, society or trust, and so on. An institution can be a complainant or an accused in a case, and acts through people (`person.institution_id` with a `designation`).

### 3.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `entity_type` | varchar(32) | NULLABLE | See §3.3. May be left out while a filing is drafted; the case filing completeness check asks for it (spec 0021 §6.3). A reused institution with none takes the type the next filer sends; one stored is never replaced |
| `entity_name` | varchar(256) | NULLABLE | Registered / legal name. May be left out while a filing is drafted (stored as null, never blank); the case filing completeness check asks for the case's name for it (`case_participant.entity_name_at_filing`). A reused institution with none takes the name the next filer sends; one stored is never replaced |
| `pan` | varchar(10) | NULLABLE, UNIQUE | Permanent Account Number, e.g. `AAACA1234A`; uppercase, `^[A-Z]{5}[0-9]{4}[A-Z]$` |
| `cin` | varchar(21) | NULLABLE, UNIQUE | Corporate Identification Number, companies only, e.g. `U72200KA2010PTC052651`; uppercase, `^[LU][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6}$` |
| `pan_cin_skip_declared` | boolean | NOT NULL, default false | The filer declared they will give neither a PAN nor a CIN (the complainant form's skip checkbox). Then both are null |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel (spec 0002) |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel (spec 0002) |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel (spec 0002) |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel (spec 0002) |

**Constraints:**
- `CHECK (entity_type IS NULL OR entity_type IN (...))` — values from §3.3
- `CHECK` on the `pan` and `cin` patterns when not null; both are stored uppercase with spaces removed
- `UNIQUE (pan)` and `UNIQUE (cin)` where not null
- `CHECK`: when `pan_cin_skip_declared` is true, `pan` and `cin` are both null
- Index on `entity_name` — lookup when naming a party at filing

### 3.3 Entity Types (enum)

Initial set, to be confirmed:

| Value | Meaning |
|-------|---------|
| `PRIVATE_LIMITED_COMPANY` | Company limited by shares whose shares are not offered to the public (e.g. "ABC Pvt Ltd") |
| `PUBLIC_LIMITED_COMPANY` | Company limited by shares whose shares may be offered to the public, listed or unlisted (e.g. "ABC Ltd") |
| `LLP` | Limited liability partnership registered under the LLP Act, 2008 |
| `PARTNERSHIP_FIRM` | Registered or unregistered partnership firm |
| `PROPRIETORSHIP` | Sole proprietorship trading under a business name |
| `SOCIETY_TRUST` | Registered society, cooperative society, or public/private trust |
| `OTHER_ENTITY` | Any legal entity not covered above (e.g. government department, local body, bank) |

### 3.4 Design Decisions

**Why `pan` and `cin`, and how they are matched:**
They identify an entity better than its spelled name, so they are how an institution is reused rather than duplicated. Every company, firm, trust and society has a PAN; only companies have a CIN, so they are two optional columns rather than one, and a company with both is still one row. When a party write names an institution with a PAN or CIN matching an existing row, that row is linked instead of a new one being created:
- The existing row's stored details (name, contact, address) are **not** returned: they may have been entered by another filer, possibly the other side.
- The existing row is not changed. The participant snapshot uses the name sent in this request (§4.4), even if it differs from the stored name, since the PAN or CIN is the better identifier.
- With no PAN or CIN, a new institution is always created.

**Why a skip declaration:**
A filer may choose not to give a complainant institution's PAN or CIN, and the form records that as an explicit choice (PRD LIT-18a). So a **complainant** institution has a PAN, a CIN (or both), or `pan_cin_skip_declared = true`, never none of them (`E00002` on `pan`). This is checked by the party write, not the table: the accused's form asks for no PAN or CIN, and one institution can be the complainant in one case and the accused in another. On every institution the declaration cannot come with a PAN or CIN, which it contradicts (`E00001` on `pan_cin_skip_declared`; a `CHECK` too). Both rules are checked before matching, since a matched row is linked without being saved. An institution declared this way has nothing to be matched by, so it is never reused.

**Why an institution has no address, phone or email of its own:**
A company or firm named as a party is served at its registered office, which need not be the address of whoever signs for it, so it is recorded for the institution rather than reached through a linked person. But one institution row is shared by every filing that names it (§3.4), possibly by opposing sides, so its phone numbers, emails and addresses are recorded per case, as `case_contact` rows carrying the institution and the case (§4.6). Each filing sees, and edits, only its own.

**Why `institution` and `person` keep full history:**
Both are edited over the life of a case (a party's name or number is corrected, a company renamed), and a court record must show what the record said when a notice went out. Both use `BaseAuditableModel` (spec 0004): every insert, update and delete is copied to `parties_historicalperson` / `parties_historicalinstitution` with who made it and when. `address` needs no history table: it is immutable, so every past version is still its own row.

**Why a separate table instead of `organization` (spec 0008):**
`Organization` models the court hierarchy: its `OrganizationType` holds only court types, and it carries a parent chain and jurisdictions. Litigant entities share none of that. Keeping them separate means a court can never be recorded as a party by mistake, and each table only has the fields it needs.

**Why an institution's number is not validated as a mobile number:**
Unlike a person's, an institution's number (a `MOBILE_NUMBER` contact owned by the institution, §4.6) is often a landline or a toll-free line, so the Indian mobile pattern from spec 0005 does not apply. It is still restricted to digits and grouping characters (`+`, parentheses, spaces, hyphens), so letters such as `080-CALL-NOW` are rejected.

## 4. Case Participation: The `case_participant` Table

### 4.1 Purpose

One person's (or institution's) involvement in one case, in one role. Complainants, accused, witnesses and POA holders all have a row here; role-specific data that needs its own columns lives in a table of its own (the `witness` table, §4.5; POA mandates, §5; advocate representation, §6). This table freezes participant data at filing time, while the `person` table remains current.

### 4.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `case_id` | uuid | FK → cases, NOT NULL, ON DELETE CASCADE | |
| `person_id` | uuid | FK → person, NULLABLE | The individual party, or the person acting for an institution |
| `institution_id` | uuid | FK → institution, NULLABLE | The institution party; COMPLAINANT and ACCUSED only |
| `role` | varchar(32) | NOT NULL | COMPLAINANT, ACCUSED, WITNESS, POA_HOLDER |
| `ordinal` | smallint | NOT NULL | 1, 2, 3… per role (complainant #1, accused #2) |
| `name_at_filing` | varchar(256) | NULLABLE | Frozen snapshot of name: the person's, or the institution's when there is no person; 256 wide, as `person.name` and `institution.entity_name`, so any stored name fits. Required for every role but WITNESS; a witness needs this or `designation_at_filing` |
| `gender_at_filing` | varchar(32) | NULLABLE | Frozen snapshot of gender |
| `age_at_filing` | smallint | NULLABLE | Frozen snapshot of age: from `person.date_of_birth` when known, else `person.age` |
| `designation_at_filing` | varchar(128) | NULLABLE | The acting person's designation at the institution, e.g. Director; required to file when both `person_id` and `institution_id` are set on a COMPLAINANT (its authorised representative, PRD LIT-25a); optional for a person responsible for an ACCUSED institution (PRD ACC-15) |
| `entity_name_at_filing` | varchar(256) | NULLABLE | The institution's name as the filer entered it; set only when `institution_id` is set, and may be left out while drafting (the case filing completeness check asks for it). With no person it equals `name_at_filing` |
| `additional_details` | jsonb | NOT NULL, default '{}' | Role-specific data (see §4.3) |
| `start_date` | timestamp | NOT NULL, default now() | When participant was added |
| `end_date` | timestamp | NULLABLE | When participant was removed |
| `is_party_in_person` | boolean | NOT NULL, default false | Appearing without an advocate |
| `poa_given` | boolean | NULLABLE; NULL until answered, and NULL for everything but an individual complainant (CHECK) | The filer's answer to "Has this litigant transferred Power of Attorney to somebody else?" (PRD LIT-10). A yes needs the complainant's POA holder, the holder's identity proof and a POA document, which the completeness check asks for |
| `resides_within_jurisdiction` | boolean | NULLABLE; NOT NULL and default true for an accused, NULL for every other role (CHECK) | The filer's answer to "Does the accused reside within the jurisdiction of this court?" (BNSS s.225). A column, not `additional_details`, because scrutiny acts on it: an accused outside jurisdiction means process is postponed for inquiry |
| `contact_details_unknown_declared` | boolean | NOT NULL, default false; true only for an ACCUSED with a `person_id` (CHECK), and only while that person has no mobile number or email of their own on the case (application rule, §4.6) | The filer's declaration that they do not know this accused person's own phone number or email (PRD ACC-6/7, ACC-16/17), made instead of giving one |
| `institution_contact_details_unknown_declared` | boolean | NOT NULL, default false; true only for an ACCUSED with an `institution_id` (CHECK), and only while the institution has no mobile number or email of its own on the case (application rule, §4.6) | The same declaration for the accused institution's own contacts. The case's answer for the institution, so every active accused participant of one institution on a case holds the same value; the party writes keep them alike, as they do `entity_name_at_filing` (spec 0021 §4.2) |
| `party_in_person_affidavit` | text | NULLABLE | A complainant's affidavit asking to appear in person (rich text, stored as sent, sanitized wherever rendered); COMPLAINANT only; required by the completeness check when `is_party_in_person` is true |
| `has_signed` | boolean | NOT NULL, default false | True once they have e-signed, or uploaded a signed copy of, the case filing |
| `signature_document_id` | uuid | FK → file, nullable, ON DELETE PROTECT | The signed filing the e-sign service stored (spec 0021 §8). When it was signed is recorded on that e-sign transaction (`completed_at`), not repeated here |
| `is_active` | boolean | NOT NULL, default true | Soft delete flag (spec 0006) |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel |

Date of birth is optional when filing: a party may be added with only an approximate age, or with neither.

**What the combinations of `person_id` and `institution_id` mean:**

| `person_id` | `institution_id` | Meaning |
|---|---|---|
| set | NULL | An individual party |
| NULL | set | An institution party, with no one named to act for it yet |
| set | set | An institution party and the person acting for it (its director, CEO or authorised signatory); `designation_at_filing` is required to file for a complainant's |

**Constraints:**
- `CHECK (person_id IS NOT NULL OR institution_id IS NOT NULL)` — at least one must be set; both may be
- `CHECK (institution_id IS NULL OR role IN ('COMPLAINANT', 'ACCUSED'))` — witnesses and POA holders are always individuals
- `CHECK (role IN ('COMPLAINANT', 'ACCUSED', 'WITNESS', 'POA_HOLDER'))`
- `UNIQUE (case_id, role, ordinal)` WHERE `is_active = true` — each active ordinal is unique per role per case; removed rows keep their old ordinal
- Index on `(case_id, role, is_active)` — common query pattern

**Application-layer rules:**
- The same person cannot be both a complainant and an accused on one case, nor hold the same role twice on it (while active). An institution likewise, with one exception: an **accused** institution is one participant for each person summoned for it (its authorised representatives, of any designation), plus at most one with no person. They share the institution, so its contacts on the case (§4.6) are theirs together, and a change to the institution, or to the case's name for it, applies to all of them. A complainant may also be the POA holder for a co-complainant (§5).
- Every party needs at least one address contact (§4.6) to be filed: notices and summons must be served somewhere, witnesses included. This too is asked for by the completeness check, not on save. An individual is served at their own; an institution at its own in the case, whether or not a person acts for it.
- `name_at_filing` is required for COMPLAINANT, ACCUSED and POA_HOLDER. A witness is often known only by their post ("Branch manager, SBI Kottayam"), so a witness needs a `name_at_filing` or a `designation_at_filing`; their phone number is optional. Witnesses are optional; these apply to each witness who is added. None of these is checked on save (the name and designation columns are nullable); the completeness check (spec 0021 §6.3) asks for them.
- A person acting for an institution needs an address of their own, and a complainant institution's authorised representative, who acts and signs for it, a `designation_at_filing` too (PRD LIT-25a). A person responsible for an accused institution may leave the designation out (PRD ACC-15). A complainant institution needs an authorised representative, with their own mobile number and age, and an accused institution at least one person responsible. None of these is checked on save; the completeness check (spec 0021 §6.3) asks for them.

### 4.3 Role-Specific `additional_details`

The `additional_details` JSONB column stores data that varies by role and has no column of its own. Witness data has its own table (§4.5).

**For `ACCUSED`:**
```json
{
  "previous_convictions": false,
  "bail_status": "granted"
}
```

**For `POA_HOLDER`:**
```json
{
  "scope": "Limited to this case only",
  "relationship_to_principal": "Business partner"
}
```

### 4.4 Design Decisions

**What the snapshot is, and why data is frozen (`name_at_filing`, etc.):**
The `*_at_filing` columns are a frozen copy of the party's details as they stand for this case. Court records must not change with people: if a summons went to a phone number in January and the person changes it in June, the case must still show the January number. The `person` row holds current data and may change (§2.5); `case_participant` holds the case's copy, which a change to the person never rewrites. Editing a participant edits its snapshot and its contacts, including an individual complainant's or POA holder's permanent address.

An institution reused by its PAN or CIN keeps the details stored when it was first created, which may have been entered by another filer. `entity_name_at_filing` records the name this filer entered, so the case shows, and the filer can correct, their own value without changing the shared row. The institution's other details (type, contact number, email, PAN, CIN) are read from the shared row itself, so they may be another filer's (spec 0021 §6.1).

**How a party's person is resolved:**
- The filer adding themselves (`"self": true`): their own `person`, created from their account at `VERIFIED` the first time. Not allowed for an accused.
- Anyone else: a new `person` at `ASSERTED`.
- An institution: matched by `pan` or `cin` when given, otherwise created (§3.4).
- The `person`, institution, address and `case_participant` rows of one party write are created in one transaction: all of them are saved, or none.

**Where the address comes from:**
The request's `addresses` are the addresses for service of notice, in order. Each goes through the address service, so an identical address reuses its row (§7.4), and is stored as an `ADDRESS` contact (§4.6). A newly created `person` gets the first mobile number and email as theirs; an existing `person`'s are left unchanged. District and state are not looked up from the pincode when saving: the client pre-fills them from the pincode lookup endpoint, so a slow or unavailable India Post API never blocks adding a party. When the filer adds themselves without an address, the case address is taken from their profile, once profiles carry one.

**Why both `person_id` and `institution_id`:**
A participant can be a natural person, a legal entity, or both: when an individual files on behalf of a company, `institution_id` points to the company and `person_id` to the individual, whose role there is recorded in `designation_at_filing`. When the filer is that individual (`"self": true` with an institution), the designation is recorded only in the snapshot; the filer's own `person` row is not changed.

**Why `age_at_filing` is computed, and when:**
A stored age goes stale. `age_at_filing` is computed when the participant is added and on each edit: from the date of birth when it is known, else the stated age. When submission is built, it will be recomputed on the filing date.

**Why `ordinal` is separate from `role`, and how it is kept gap-free:**
"All accused" and "accused #2" are both queryable without parsing a combined field. The ordinal resets per role: complainant #1, complainant #2, accused #1, accused #2. While the case is a draft, removing a participant renumbers the remaining active participants of that role to 1…n, so the cause title never reads "Accused No. 1, 3 and 4". Uniqueness applies to active rows only, so a removed row keeps its old ordinal without blocking anyone. Everything that refers to a participant (a representation, a mandate, a linked document) uses its id, never its ordinal, so renumbering breaks no link. After submission writes are refused, so ordinals are fixed; history keeps every earlier value.

**What removing a participant does:**
Removal is a soft delete (`is_active = false`, `end_date = now()`). It also ends the participant's active representations (§6) and the mandates in which they are the represented party (§5); removing a POA holder ends their mandates. Witnesses are not tied to a party (§4.5), so removing a party leaves them in place.

### 4.5 Witnesses: The `witness` Table

#### 4.5.1 Purpose

Witness-specific data, one row per witness. Every witness is also a `case_participant` (role `WITNESS`), which holds their ordinal, snapshot and address; this table adds what only a witness has. Like `cheque_bounce_case` for `cases`, its primary key is the participant's id, so the relationship is strictly one to one.

#### 4.5.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `case_participant_id` | uuid | PK, FK → case_participant, ON DELETE CASCADE | The witness's participant row (role = 'WITNESS') |
| `side` | varchar(16) | NOT NULL, CHECK in (`COMPLAINANT`, `ACCUSED`) | Whose witness: the complainant's or the accused's. The case is the witness participant's `case_id` |
| `what_will_witness_prove` | text | NOT NULL, default '' | What the witness's evidence will establish; optional, empty when not given |
| `additional_details` | jsonb | NOT NULL, default '{}' | Anything else about the witness |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel |

**Application-layer rules:**
- `case_participant_id` must have `role = 'WITNESS'`.
- While active, a person cannot be a witness twice for the same side of a case.

#### 4.5.3 Design Decisions

**Why a separate table:**
`side` and `what_will_witness_prove` apply only to witnesses. As columns on `case_participant` they would be empty for every other role; in `additional_details` `side` could not be a checked, required field. A table of their own keeps it enforced by the database.

**Why `side`, not the calling party:**
A witness is called by a side of the case, not by one complainant or accused. Filing always records the complainant's side (spec 0021 §4.3); a witness added later may be the accused's. Recording the side does not tie the witness to a party who may later be removed or renumbered. A witness re-called by the other side is a new participant with its own `witness` row and the other side. A witness may also have a designation (their job title), kept as `case_participant.designation_at_filing`; it may stand in for the witness's name (§4.2).

### 4.6 Contacts: The `case_contact` Table

Every mobile number, email and address of a party in a case, one row each, for every role. A party may have several of each; they are ordered, and the first is the primary.

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `case_id` | uuid | FK → cases, NOT NULL, ON DELETE CASCADE | The case the contact is recorded for |
| `case_participant_id` | uuid | FK → case_participant, NULLABLE, ON DELETE CASCADE | Set for a person's contact |
| `institution_id` | uuid | FK → institution, NULLABLE, ON DELETE PROTECT | Set for an institution's own contact, and on the contacts of the person acting for it |
| `contact_type` | varchar(32) | NOT NULL | `MOBILE_NUMBER`, `EMAIL`, `ADDRESS` or `PERMANENT_ADDRESS` (an individual complainant's or POA holder's, only while it differs from their first `ADDRESS`; one at most, with a participant and no institution) |
| `value` | varchar(256) | NULLABLE | The number or email; NULL for an address |
| `address_id` | uuid | FK → address, NULLABLE, ON DELETE PROTECT | The address; set only for `ADDRESS` |
| `ordinal` | smallint | NOT NULL | 1, 2, 3… per owner and type; 1 is the primary |
| `is_active` | boolean | NOT NULL, default true | Until the case is first filed, a replaced contact is changed in place or deleted; once filed, it is deactivated, not deleted (spec 0021 §4.1) |
| `created_by`, `updated_by`, `created_at`, `updated_at` | | | From `BaseModel` / `BaseAuditableModel` (full history) |

**Whose a contact is:**

| `case_participant_id` | `institution_id` | Owner |
|---|---|---|
| set | NULL | An individual party: complainant, accused, witness or POA holder |
| set | set | The person acting for that institution (its representative) |
| NULL | set | The institution itself, in this case |

**Constraints:**
- `CHECK (case_participant_id IS NOT NULL OR institution_id IS NOT NULL)`
- `CHECK` that an `ADDRESS` row has `address_id` and no `value`, and a `MOBILE_NUMBER` or `EMAIL` row a `value` and no `address_id`
- For each owner while active: no value, or address of one type, twice, and one row per `(contact_type, ordinal)`. Separate unique indexes per owner kind, since NULLs never clash: on `case_participant_id` for a person's, on `(case_id, institution_id)` for an institution's own

**Application-layer rules:**
- The participant is on the same case, and an institution is the participant's own or that of an active participant on the case.
- A person's mobile number is in E.164 form (`person.phone_number`'s rule); an institution's may be a landline (§3).
- Every address of an accused, their institution's included, needs a `police_station`.
- Every party needs an address (§4.2). An accused person may declare their own contact details unknown only while they have no mobile number or email of their own, and an accused institution its own only while it has none on the case; neither counts the other's. To be filed, every accused person and every accused institution needs a mobile number or email of their own, or their declaration (PRD ACC-6/7, ACC-16/17; spec 0021 §6.3).

**Why per case, with `case_id`:**
An institution is one row shared by every filing that names it, so its contacts cannot live on it without one filing seeing, or overwriting, another's. `case_id` plus `institution_id` identifies the institution's own contacts in one case, as `case_participant_id` identifies a person's.

**Why one table for all three types:**
One pattern serves every kind of contact: ordering, the primary, replacing a list, soft delete and history are written once, and a new type is a new `contact_type` value. An address stays a foreign key to the immutable `address` table (§7), so it is validated and deduplicated there and cannot be deleted while a case uses it.

## 5. Power of Attorney: The `poa_mandate` Table

### 5.1 Purpose

Records the authority one participant holds to act for another. A POA holder may act for some parties on a case and not others, so this is a separate table, not a column on `case_participant`.

### 5.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `case_id` | uuid | FK → cases, NOT NULL | Denormalized for query performance |
| `poa_participant_id` | uuid | FK → case_participant, NOT NULL | The POA holder (role = 'POA_HOLDER') |
| `represented_participant_id` | uuid | FK → case_participant, NOT NULL | The party being represented: a COMPLAINANT or ACCUSED |
| `is_active` | boolean | NOT NULL, default true | Active until revoked |
| `granted_at` | timestamp | NOT NULL, default now() | When mandate was granted |
| `revoked_at` | timestamp | NULLABLE | When mandate was revoked |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel |

**Constraints:**
- `CHECK (poa_participant_id != represented_participant_id)` — cannot represent oneself
- `UNIQUE (poa_participant_id, represented_participant_id)` WHERE `is_active = true` — one active mandate per holder and party
- Index on `(case_id, is_active)`

**Application-layer rules:**
- `poa_participant_id` must have `role = 'POA_HOLDER'`; `represented_participant_id` must be an active COMPLAINANT or ACCUSED on the same case.
- The holder's person must not be the represented participant's person: a person cannot hold a mandate for themselves under another role.
- Revoking a holder's last active mandate also ends the holder's participant row: a POA holder with no one to act for is no longer a party.

### 5.3 Design Decisions

**Why `case_id` is denormalized:**
Derivable via `poa_participant_id → case_participant → case_id`, but kept so "all POAs on this case" needs no join. This is a read-heavy query pattern.

**Why `is_active` instead of deleting:**
POA history is part of the case record. Who had authority when is material to service of notice and procedural compliance.

**Why no document column:**
The signed POA document is uploaded as a case document of type `POA_DOCUMENT` (§9.3), not linked to a mandate. The filing UI collects signed documents only when the full set of case documents is downloaded and uploaded back, so there is no step at which a document can be tied to one particular mandate. A `document_id` will be added here when documents can be matched to mandates (for example by reading them with OCR).

## 6. Advocate Representation: The `representation` Table

### 6.1 Purpose

Tracks which advocate represents which party in which case. Many-to-many relationship because one advocate can represent multiple parties, and a party can change advocates.

### 6.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `case_id` | uuid | FK → cases, NOT NULL | Denormalized for query performance |
| `advocate_id` | uuid | FK → advocate_profile (spec 0005), NOT NULL | The representing advocate; must be ACCEPTED |
| `case_participant_id` | uuid | FK → case_participant, NOT NULL | The client: a COMPLAINANT or ACCUSED |
| `is_active` | boolean | NOT NULL, default true | Active until advocate withdraws |
| `from_date` | timestamp | NOT NULL, default now() | When representation began |
| `to_date` | timestamp | NULLABLE | When representation ended |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel |

**Constraints:**
- `UNIQUE (advocate_id, case_participant_id)` WHERE `is_active = true` — the same advocate cannot represent the same client twice at once
- Index on `(case_id, is_active)` — "all active advocates on this case"
- Index on `(advocate_id, is_active)` — "all active cases for this advocate"
- Index on `(case_participant_id, is_active)` — "who represents this party"

**Application-layer rules:**
- `advocate_id` must be an `AdvocateProfile` with `approval_status = ACCEPTED`; PENDING and REJECTED advocates cannot represent anyone.
- The client must be an active COMPLAINANT or ACCUSED on the same case.
- No self-representation: the advocate's user must not be the client person's user. A party appearing for themselves is marked `is_party_in_person` instead.
- A client marked `is_party_in_person = true` cannot be given an advocate; the request is rejected.
- A client may have several active advocates (for example a senior and a junior advocate).
- An advocate cannot act for both sides: while active, the same advocate cannot represent a complainant and an accused on one case.

### 6.3 Design Decisions

**Why three rows for three clients:**
If advocate A represents complainants #1, #2, and #3, that's three `representation` rows with the same `advocate_id`. This keeps queries simple: "who does advocate A represent" is just `WHERE advocate_id = A`.

**Why `is_active` and `to_date` coexist:**
`is_active = false` is a soft delete for administrative removal. `to_date` is the historical record of when representation ended. An advocate who withdrew has `to_date` set and `is_active = false`; one who was administratively removed has only `is_active = false`.

**Why `case_id` is denormalized:**
Same reason as `poa_mandate`: "all advocates on this case" is a common query and should not require joining through `case_participant`.

**Why no vakalatnama column:**
As for POA documents (§5.3), the signed vakalatnama is uploaded as a case document of type `VAKALATNAMA` (§9.3). It cannot yet be tied to one advocate's representation, so a `vakalatnama_document_id` will be added when documents can be matched to representations.

## 7. Immutable Addresses: The `address` Table

### 7.1 Purpose

A single recorded address. Rows are **immutable snapshots**: once written, never updated. A new address means a new row.

### 7.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `line1` | varchar(255) | NOT NULL, may be blank | Street address / locality |
| `city` | varchar(100) | NOT NULL, may be blank | City or town |
| `pincode` | varchar(6) | NOT NULL, may be blank | Indian postal code |
| `district` | varchar(100) | NOT NULL, may be blank | Auto-filled from pincode, then stored |
| `state` | varchar(100) | NOT NULL, may be blank | Auto-filled from pincode, then stored |
| `police_station` | varchar(255) | NOT NULL, may be blank | Police station with jurisdiction over the address, needed for service of notice. Required to file for accused addresses, as stored (a value of only invisible characters is blank), by the case filing completeness check (spec 0021 §6.3); complainant, POA holder and witness addresses may leave it blank |
| `hash` | varchar(64) | NOT NULL, UNIQUE | SHA-256 of the canonical form, see §7.4 |
| `created_at` | timestamp | NOT NULL, default now() | Creation timestamp only, no `updated_at` |
| `created_by` | uuid | FK → app_user, NULLABLE, ON DELETE PROTECT | Who first recorded the address; no `updated_by` |

**Constraints:**
- `CHECK (pincode = '' OR pincode ~ '^[1-9][0-9]{5}$')` — 6 digits, not starting with 0, or none yet

**Partial addresses:** any content field may be blank (`""`, never null), so a
party can be saved with an address known only in part while a case is drafted;
the case filing completeness check (spec 0021 §6.3) asks for the rest. An
address with every field blank is refused. A blank value is hashed like any
other (§7.4), so two addresses known equally far share a row, as two complete
ones do, and completing one creates a new row rather than changing it.
- `UNIQUE (hash)` — one row per distinct address
- `CHECK (hash ~ '^[0-9a-f]{64}$')` — a row written without its hash is refused
- Index on `pincode` for geolocation queries

### 7.3 Design Decisions

**Why immutable:**
Court records require stable addresses. If notice was served to 123 Main St in January, the case file must forever show that address, even if the person has since moved. Editing an address creates a new row and repoints the FK.

**Why `address` does not inherit `BaseModel`:**
Spec 0000 makes `BaseModel` the default, but its audit fields do not fit an immutable row: `updated_at` and `updated_by` would never change, and its `created_by` is `ON DELETE SET_NULL`, which would rewrite the row when a user is deleted. `Address` declares its own UUID `id`, `created_at` and a `PROTECT` `created_by` instead, and orders newest first like `BaseModel`.

**Why auto-fill district and state:**
Pincodes are stored as `pincode` locations under their district (spec
[`0007`](0007-location.md)), so no third-party API is called. At entry time the
client calls `GET /api/v1/locations/code/PIN_{pincode}/ancestors/?is_active=true`,
which returns the country, state and district, and pre-fills `district` and
`state` from it; the values are then stored on the address. This denormalizes
the data but makes queries faster. A `404` means the pincode is not loaded or
is deactivated, and the user enters district and state by hand.

The earlier India Post lookup (`GET /api/v1/pincodes/{pincode}/`) is removed.

**Why no `updated_at` or `updated_by`:**
Rows are never updated. The absence of these fields, and of BaseModel itself, is intentional — it signals immutability to future maintainers.

**Why `created_by` is `ON DELETE PROTECT`:**
`SET_NULL` would rewrite existing rows when a user is deleted, breaking immutability. A user who recorded an address is deactivated rather than deleted.

**How immutability is enforced:**
`Address.save()` inserts only and raises `AddressImmutableError` on an existing row; `Address.delete()` always raises. To change an address, call `address.revise(created_by=user, **changes)`, which returns the row holding the new values, and repoint the FK at it. The admin allows adding and viewing only. Bulk `QuerySet.update()` / `.delete()` and raw SQL bypass these checks; a database trigger rejecting `UPDATE` and `DELETE` would close that gap if needed. `bulk_create()` also skips `save()`, so the manager overrides it to normalize and hash each row itself; the `CHECK` on `hash` refuses any other insert that arrives without one.

### 7.4 Deduplication Strategy

Two addresses with identical content reuse the same row. Create addresses through the manager rather than `Address.objects.create`:

```python
address, created = Address.objects.get_or_create_address(
    created_by=request.user,
    line1=line1,
    city=city,
    pincode=pincode,
    district=district,
    state=state,
    police_station=police_station,
)
```

**Canonical form:** each content field (`line1`, `city`, `state`, `pincode`, `district`, `police_station`) is put in Unicode NFC form, cleared of invisible characters (zero-width space U+200B, word joiner U+2060, byte-order mark U+FEFF), trimmed, and has inner whitespace collapsed to one space; `pincode` keeps no spaces (`"560 001"` → `"560001"`). Values are stored in this form with their original case.

NFC matters for Indian scripts: the same visible Malayalam or Hindi text can arrive as different code points depending on the keyboard or input method (`"क़"` precomposed, or `"क"` plus a nukta), and without it they would be stored as different addresses. The zero-width joiner and non-joiner (U+200D, U+200C) are kept, because Malayalam and Devanagari use them to choose how letters join.

**Hash:** SHA-256 of the canonical fields joined by a unit separator (`\x1f`), stored in `hash` with a unique index. Only whitespace is normalized: `"12  MG Road"` and `"12 MG Road"` are the same address, but `"12 mg road"` is a different one. Case is significant on purpose. If it were ignored, whoever typed an address first would fix its casing for everyone after, and a case-only correction (`revise(city="Bengaluru")` on a row stored as `"bengaluru"`) could never be saved, so badly cased addresses would be printed on notices. `save()` always recomputes the hash, so a stored hash always matches the stored values.

**Behaviour:**
- An existing match is returned as is, keeping its original `created_by`. `created_by` is not part of the hash, so two users recording the same address share one row.
- Because one row can be shared by unrelated parties (a complainant and an accused at the same place), `created_by` only says who entered it first, not who owns it. The API does not expose it; it is kept for audit in the database and admin.
- A case-only change is a different address, so `revise()` creates a new row for it and leaves the original untouched.
- `revise()` goes through the same path, so revising to an address that already exists returns that row, and a revision with no changes returns the original.
- Concurrent callers are safe: the unique index makes the losing insert fall back to the existing row.
- A direct duplicate insert fails at the unique index; model validation (and so the admin add form) reports "This address already exists." instead.

## 8. Core Case Record: The `cases` Table

### 8.1 Purpose

One filing. Holds only what every dispute type shares; type-specific data goes in its own table (e.g., `cheque_bounce_case`).

### 8.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `case_type` | varchar(32) | NOT NULL | CHEQUE_BOUNCE for now; says which detail table to join |
| `filing_number` | varchar(64) | UNIQUE, NULLABLE | Generated at submission, NULL while draft |
| `cnr_number` | varchar(64) | UNIQUE, NULLABLE | National case number |
| `status` | varchar(32) | NOT NULL | See §8.3 |
| `court_id` | varchar(64) | NULLABLE | FK to court master data |
| `filed_at` | timestamp | NULLABLE | When submission completed, NULL while draft |
| `registered_at` | timestamp | NULLABLE | When court accepted the case |
| `affidavit` | text | NULLABLE | The sworn affidavit filed with the complaint (rich text, stored as sent, sanitized wherever rendered); required by the completeness check |
| `created_by` | uuid | FK → app_user, NOT NULL | The filer (from BaseModel) |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel |

**Indexes:**
- `(status, created_by)` — "my drafts", "my pending cases"
- `(filing_number)` — unique constraint also serves as index
- `(case_type, status)` — case type queries

### 8.3 Case Status Lifecycle

Case statuses and their transitions are not hardcoded. They are driven by the
workflow configuration in [0011 — Case Workflows](0011-case-workflows.md)
(`WorkflowDefinition` / `WorkflowState` / `WorkflowTransition` per
`case_type`), with the case's current state held by `CaseWorkflowInstance`.
`cases.status` is a projection of that state, written only by the workflow
engine (0011 §3.3); the §138 lifecycle is 0011 §10.

**Why `created_by` is NOT NULL:**
Every case has a filer. System-created cases (migrations, imports) should use a dedicated system user (see spec 0002, §5).

**Why `court_id` is nullable:**
Drafts may not have a court assigned yet. Could be tightened with a constraint: `CHECK (status != 'FILED' OR court_id IS NOT NULL)`.

## 9. Case Documents: The `case_document` Table

### 9.1 Purpose

Documents filed as part of the case itself. A classification layer over the document store (spec 0014). A document belongs to the case, and may also say whose it is (`case_participant_id`) or which evidence item it supports (`case_evidence_id`).

### 9.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `case_id` | uuid | FK → cases, NOT NULL, ON DELETE CASCADE | |
| `document_id` | uuid | FK → document, NOT NULL, ON DELETE PROTECT | From file storage service (spec 0014) |
| `document_type` | varchar(64) | NOT NULL | See §9.3 |
| `case_participant_id` | uuid | FK → case_participant, NULLABLE, ON DELETE SET NULL | Whose document: an identity proof, vakalatnama or POA document (§9.3) |
| `case_evidence_id` | uuid | FK → case_evidence, NULLABLE, ON DELETE SET NULL | The evidence item it supports: a demand notice's dispatch, delivery or reply papers (§9.3). An evidence item's own scan is linked from the evidence (`case_evidence.case_document_id`, §11) |
| `is_active` | boolean | NOT NULL, default true | Soft delete — documents get replaced during scrutiny |
| `additional_details` | jsonb | NOT NULL, default '{}' | Type-specific metadata; `is_digital` (born digital, not a scan) and `display_name` (the uploader's name for it) when sent |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel |

**Constraints:**
- `UNIQUE (case_id, document_id)` — the same file can't be filed twice under one case
- Index on `(case_id, document_type, is_active)` — "show me this case's active return memos"

### 9.3 Document Types (enum)

The `document_type` field drives upload checklists and completeness gates:

**For cheque bounce cases:**
- `BOUNCED_CHEQUE`
- `RETURN_MEMO`
- `LEGAL_DEMAND_NOTICE`
- `PROOF_OF_DISPATCH`
- `PROOF_OF_DELIVERY_OF_DEMAND_NOTICE`
- `REPLY_TO_DEMAND_NOTICE`
- `PROOF_OF_DEBT`
- `AFFIDAVIT`
- `VAKALATNAMA` (when an advocate represents a party)
- `POA_DOCUMENT` (when a POA holder acts for a party)
- `OTHER_SUPPORTING_DOCUMENT`
- `IDENTITY_PROOF` (each complainant's)
- `PROOF_OF_TRANSACTION` (a loan agreement, invoice or ledger behind the debt)

New case types add new enums without altering the table structure.

**Links.** Some types belong to a party or an evidence item, and may be linked to it:

| Document type | `case_participant_id` (role) | `case_evidence_id` (evidence type) |
|---|---|---|
| `IDENTITY_PROOF` | COMPLAINANT | — |
| `VAKALATNAMA`, `POA_DOCUMENT` | COMPLAINANT or ACCUSED (the party represented) | — |
| `PROOF_OF_DISPATCH`, `PROOF_OF_DELIVERY_OF_DEMAND_NOTICE`, `REPLY_TO_DEMAND_NOTICE` | — | LEGAL_DEMAND_NOTICE |

An evidence item's own scan (`BOUNCED_CHEQUE`, `RETURN_MEMO`, `LEGAL_DEMAND_NOTICE`) is not linked here but from the evidence, `case_evidence.case_document_id` (§11), so it is recorded in one place and two links can never disagree. Any other link is refused (`E07031`), before the file is stored; so is a participant of the wrong role (`E07016`), or one that is unknown, on another case or removed (`E07010`), and evidence of the wrong type (`E07030`), or unknown, on another case or removed (`E07032`). Removing a participant or an evidence item unlinks the documents linked to it; they stay on the case. The completeness check counts a per-party or per-notice document only when it is linked (spec 0021 §6.3). A vakalatnama is still linked to the party, not to one `representation`; a POA document to the represented party, not to one `poa_mandate`.

### 9.4 Design Decisions

**Why `document_type` is an enum:**
It drives the upload checklist UI and the completeness gate before preview. An unrecognized value would silently break both, so the set must be closed.

**Why optional links on this table, not separate tables:**
Every document is still a case document, filed and listed with the case. Two nullable foreign keys say whose it is or what it supports, which is enough for the per-complainant and per-notice checks, without a `participant_document` or `evidence_document` table for each kind. `ON DELETE SET NULL`, since participants and evidence are soft-deleted; a hard delete only drops the link.

**Why `ON DELETE PROTECT` on `document_id`:**
Deleting the underlying file should not cascade to case records. If a document must be removed from the case, set `is_active = false`.

## 10. Cheque Bounce Cases: The `cheque_bounce_case` Table

### 10.1 Purpose

Cheque-bounce-specific data. One row per case, with `case_id` as both PK and FK to enforce a strict 1:1 relationship with `cases`.

### 10.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK, FK → cases, ON DELETE CASCADE | |
| `jurisdiction_limitation` | jsonb | NOT NULL, default '{}' | Section 3 of e-filing form |
| `adr_other_prayer` | jsonb | NOT NULL, default '{}' | Section 4 of e-filing form |
| `additional_details` | jsonb | NOT NULL, default '{}' | Anything else not promoted to columns |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel |

### 10.3 JSONB Structure

Each JSONB column corresponds to one section of the filing form, stored as it is
displayed. The schemas each section is validated against are in spec 0021 §5.3.
A value sent as `""` is not given, so it is not stored (spec 0021 §6.4).

**`jurisdiction_limitation`:**
```json
{
  "cheque_deposited_by_payee": true,
  "payee_ifsc_code": "HDFC0000512",
  "payee_bank_name": "HDFC Bank",
  "payee_bank_branch": "Kochi",
  "payee_bank_police_station": "Ernakulam Central",
  "other_complaints_pending": false,
  "cause_of_action_date": "2024-02-21",
  "complaint_filing_date": "2024-04-10",
  "condonation_reason": "The complainant was hospitalised from 1 to 30 March 2024."
}
```

**`adr_other_prayer`:**
```json
{
  "adr_preference": "NO",
  "interim_relief": "<p>Direct the Accused to pay interim compensation under Section 143A ...</p>",
  "final_relief": "<p>Take cognizance of the offence committed by the Accused under Section 138 ...</p>"
}
```

### 10.4 Design Decisions

**Why one JSONB column per UI section:**
Data is stored the way it is read back. Fetching "Section 3" data means reading one JSONB column, not reassembling it from scattered fields.

**Why `case_id` is the PK:**
Enforces 1:1 with `cases`. No separate `cheque_bounce_case_id`; the case ID is the identifier.

**When to promote fields to columns:**
If a field drives frequent queries or filtering (e.g., "all cases where limitation is non-compliant"), promote it from JSONB to a real column with an index. Start with JSONB for flexibility; promote as query patterns emerge.

## 11. Case Evidence: The `case_evidence` Table

### 11.1 Purpose

Evidence attached to a case: the cheque, return memo, demand notice, postal acknowledgment, affidavits, and other supporting material. Type-specific details are stored in JSONB; frequently queried fields may later be promoted to columns.

### 11.2 Schema

| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| `id` | uuid | PK | |
| `case_id` | uuid | FK → cases, NOT NULL, ON DELETE CASCADE | |
| `case_document_id` | uuid | FK → case_document, NULLABLE | The evidence's own scan; must be of its type: `BOUNCED_CHEQUE` for a cheque, `RETURN_MEMO`, `LEGAL_DEMAND_NOTICE` (`E07030` otherwise); unique among active evidence: two items never share a scan (`cases_case_evidence_unique_active_scan`) |
| `evidence_type` | varchar(64) | NOT NULL | CHEQUE, RETURN_MEMO, LEGAL_DEMAND_NOTICE, etc. |
| `ordinal` | smallint | NOT NULL | Cheque #1, cheque #2, demand notice #1 |
| `evidence_info` | jsonb | NOT NULL, default '{}' | Type-specific details, see §11.3 |
| `is_active` | boolean | NOT NULL, default true | Soft delete |
| `additional_details` | jsonb | NOT NULL, default '{}' | Future extensibility |
| `created_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `updated_by` | uuid | FK → app_user, NULLABLE | From BaseModel |
| `created_at` | timestamp | NOT NULL, auto | From BaseModel |
| `updated_at` | timestamp | NOT NULL, auto | From BaseModel |

**Constraints:**
- `UNIQUE (case_id, evidence_type, ordinal, is_active)` WHERE `is_active = true`
- Index on `(case_id, evidence_type, is_active)`

### 11.3 Evidence Info Structure by Type

The schemas each type is validated against are in spec 0021 §5.2. For cheque
bounce, each cheque has one `RETURN_MEMO`, matched to it by `ordinal`. A
`LEGAL_DEMAND_NOTICE` is not tied to any cheque: one notice may cover several
cheques, so their counts need not match, and nothing links them.

**For `evidence_type = 'CHEQUE'`:**
```json
{
  "cheque_date": "2024-01-15",
  "amount": 50000,
  "cheque_number": "456789",
  "ifsc_code": "SBIN0001234",
  "bank_name": "State Bank of India",
  "bank_branch": "MG Road",
  "bank_account_number": "30012345678"
}
```

**For `evidence_type = 'RETURN_MEMO'`:**
```json
{
  "presentation_date": "2024-01-18",
  "return_date": "2024-01-22",
  "return_reason": "FUNDS_INSUFFICIENT"
}
```

**For `evidence_type = 'LEGAL_DEMAND_NOTICE'`:**
```json
{
  "nature_of_debt": "LOAN_OR_ADVANCE_REPAYMENT",
  "dispatch_date": "2024-02-01",
  "mode_of_service": "REGISTERED_POST",
  "tracking_number": "RR123456789IN",
  "is_delivered": true,
  "delivery_date": "2024-02-05",
  "accused_replied": false,
  "payment_status": "NO_PAYMENT_MADE"
}
```

### 11.4 Design Decisions

**Why separate from `case_document`:**
`case_document` classifies uploads; `case_evidence` structures the legal evidence with metadata. A cheque scan is both a document (classification) and evidence (legal artifact with amount, date, bank). Keeping them separate follows single responsibility.

**Why `ordinal`:**
Supports multiple instances of the same evidence type. "Cheque #1" and "Cheque #2" are queryable, sortable, and displayable in order.

**When to promote `evidence_info` fields to columns:**
If queries filter by amount (`WHERE evidence_info->>'amount' > 100000`), promote `amount` to a real `numeric(15,2)` column with an index. Same for `cheque_date` if date-range queries are common.

**Why link to `case_document_id`:**
A piece of evidence may have no uploaded file yet (entered as metadata before scanning), so the FK is nullable. When the file is uploaded, link it. The scan must be of the evidence's own type, so a proof of dispatch can never stand in for a cheque. Other papers about the evidence, such as a notice's proof of delivery, point the other way, through `case_document.case_evidence_id` (§9.3).

## 12. Migration Path

### 12.1 Existing User Model

This spec assumes spec 0005's `User` model is already in place:
- `mobile_number` as `USERNAME_FIELD`
- Role field: `LITIGANT`, `POWER_OF_ATTORNEY`, `ADVOCATE`, `CLERK`
- Profile tables: `AdvocateProfile`, `ClerkProfile`, `LitigantProfile`, `PowerOfAttorneyProfile`

The `person.user_id` FK points to this existing model.

### 12.2 Backfill Strategy

**Not shipped:** no deployment holds real user data yet, so no backfill
migration exists. Litigants get a `person` row as the filing flow creates
them. The steps below apply only if `person` is introduced to a deployment that
already has registered users.

When introducing `person` to an existing deployment with registered users:

1. Create all new tables with FKs nullable.
2. For each `User` where `role = LITIGANT`:
   ```sql
   INSERT INTO person (person_id, name, phone_number, user_id, verification_level, ...)
   SELECT gen_random_uuid(), u.name, u.mobile_number, u.id, 'VERIFIED', ...
   FROM users_user u
   WHERE u.role = 'LITIGANT';
   ```
3. For advocates and clerks, their professional profiles already exist — link via `user_id` but do not duplicate into `person` unless they are also parties to a case.

### 12.3 Adding New Case Types

To add a second case type (e.g., civil suit):

1. Define a new `civil_suit_case` table with `case_id` as PK/FK.
2. Add `'CIVIL_SUIT'` to the `case_type` enum.
3. Define new `document_type` and `evidence_type` values for that case type.
4. No changes to core tables (`cases`, `case_participant`, `representation`, etc.).

## 13. Scenarios Covered

| # | Scenario | Tables Involved | Key Fields |
|---|----------|-----------------|------------|
| 1 | An accused is named at filing, has never registered | `person`, `case_participant` | A new `person` with `user_id = NULL`, `verification_level = ASSERTED` |
| 2 | That accused later registers and claims their record | `person`, `users_user` | `person.user_id` set, `verification_level = VERIFIED`. The claim flow is not part of case filing: filing only guarantees the starting state of scenario 1 |
| 3 | A complainant files with OTP verification | `person`, `case_participant`, `users_user` | `person.user_id` set, `verification_level = VERIFIED` |
| 4 | Complainant's witness | `case_participant`, `witness` | `case_participant.role = WITNESS`; `witness.side = COMPLAINANT`, `what_will_witness_prove` set |
| 5 | Power of attorney holder acts for two parties | `poa_mandate` (2 rows) | Same `poa_participant_id`, different `represented_participant_id` |
| 6 | Advocate represents three complainants | `representation` (3 rows) | Same `advocate_id`, different `case_participant_id` |
| 7 | Notice served to a specific address, person later moves | `address` (2 rows), the case's `ADDRESS` contact unchanged | Immutable address preserves service record |
| 8 | Person's phone number changes | `person.phone_number` updated | The case's `MOBILE_NUMBER` contact unchanged |
| 9 | Multiple cheques in one case | `case_evidence` | `evidence_type = CHEQUE`, `ordinal = 1/2/3` |
| 10 | Case transitions through scrutiny | `cases.status` | DRAFT_IN_PROGRESS → PENDING_SIGN → ... → REGISTERED |
| 11 | Document replaced during scrutiny | `case_document` | Old row: `is_active = false`, new row: `is_active = true` |
| 12 | Institution as complainant, represented by CEO | `case_participant`, `person`, `institution` | `institution_id` set (reused when its PAN or CIN matches), `person_id` set for the CEO, `designation_at_filing` set if given (required to file, spec 0021 §6.3). A CEO entered by the filer is a new `person` with `institution_id` and `designation` set; when the filer is the CEO (`self`), their own `person` is unchanged and the designation is only in the snapshot |

## 14. Validation Rules

### 14.1 Application-Layer Checks

- `case_participant`: At least one of `person_id` or `institution_id` must be set; when both are set on a COMPLAINANT, `designation_at_filing` is required to file. Only COMPLAINANT and ACCUSED may have an `institution_id`.
- `case_participant`: The same person cannot be a complainant and an accused on one case, nor hold one role twice there while active. The completeness check (spec 0021 §6.3), not save, asks for `name_at_filing` (a witness needs it or `designation_at_filing`) and for the address contact.
- `witness`: an active person is a witness at most once per side of a case.
- `poa_mandate`: The represented participant is an active COMPLAINANT or ACCUSED on the same case, and not the holder's own person.
- `representation`: The client is an active COMPLAINANT or ACCUSED on the same case, not marked `is_party_in_person`, not the advocate themselves, and not on the opposite side from another active client of the same advocate.
- `person.designation`: Only meaningful when `person.institution_id` is set.
- `poa_mandate`: `poa_participant_id` must have `role = 'POA_HOLDER'`.
- `representation`: `advocate_id` must point to an `AdvocateProfile` (spec 0005) with `approval_status = ACCEPTED`.
- `case_evidence.ordinal`: Must be unique per `(case_id, evidence_type)` when `is_active = true`.
- `person.phone_number`: When not null, must be an E.164 number (`+`, country code, number), any country (§2.4).
- `institution.pan` / `institution.cin`: When not null, must match their formats (§3.2).

### 14.2 Database Constraints

Implement via `CHECK` constraints and triggers:
- `person`: `CHECK ((phone_number IS NULL) OR (phone_number ~ '^\+[1-9][0-9]{6,14}$'))`
- `case_participant`: `CHECK (person_id IS NOT NULL OR institution_id IS NOT NULL)`, plus the role and designation checks in §4.2
- `case_participant`: `UNIQUE (case_id, role, ordinal) WHERE is_active`
- `poa_mandate`: `UNIQUE (poa_participant_id, represented_participant_id) WHERE is_active`
- `representation`: `UNIQUE (advocate_id, case_participant_id) WHERE is_active`
- `institution.entity_type`: `CHECK (entity_type IS NULL OR entity_type IN ('PRIVATE_LIMITED_COMPANY', 'PUBLIC_LIMITED_COMPANY', 'LLP', ...))`
- `address.pincode`: `CHECK (pincode = '' OR pincode ~ '^[1-9][0-9]{5}$')`
- `cases.status`: `CHECK (status IN ('DRAFT_IN_PROGRESS', 'PENDING_SIGN', ...))`

## 15. References

- **Spec 0002**: BaseModel audit fields
- **Spec 0005**: User model and registration
- **Spec 0006**: Active flag pattern for soft deletes
- **Spec 0008**: Organization model
- **Spec 0014**: File storage service for document management
- **All India Pincode Directory** (source for the pincode seed data): https://www.data.gov.in/catalog/all-india-pincode-directory

## 16. Future Enhancements

### 16.1 Separate Witness Table
If witness-specific data grows (testimony dates, cross-examination notes), extract to:
```sql
CREATE TABLE witness (
  witness_id uuid PRIMARY KEY,
  case_participant_id uuid REFERENCES case_participant,
  what_will_prove text,
  testimony_date date,
  ...
);
```

### 16.2 Evidence Versioning
Track amendments to evidence records:
```sql
ALTER TABLE case_evidence ADD COLUMN version smallint DEFAULT 1;
ALTER TABLE case_evidence ADD COLUMN supersedes_evidence_id uuid REFERENCES case_evidence;
```

### 16.3 Audit History Integration
All tables that are edited during a filing keep a full change history (spec 0004): `person` and `institution` (§3.4), `cases`, `case_document`, `cheque_bounce_case`, `case_evidence`, and `case_participant`, `witness`, `poa_mandate` and `representation`.
