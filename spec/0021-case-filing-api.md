# Case Filing API — Entry Points and Draft Management

## Status
Proposed

## 1. Goal

Provide REST endpoints for the complete case filing journey, from draft creation through participant management to submission, such that:

- Users can join existing registered cases or start new filings.
- **Draft initialization is lightweight** — clicking "start filing" creates only a session ID in cache, not database entries.
- **Lazy case creation** — the `cases` table and type-specific detail table are created atomically with the first substantive data entry (document upload, participant addition, evidence entry, or case details), not when the user clicks "start filing."
- Documents, participants, evidence, and case details can be managed independently across multiple sessions.
- The preview assembles the complete filing without revealing stale cached data.
- Validation gates submission and clearly reports what is incomplete.
- New case types reuse the same endpoints without code changes, only configuration.

This spec builds on:
- **0000**: API coding standards (error responses, pagination, filtering)
- **0005**: User model and authentication
- **0014**: File storage service for document uploads
- **0019**: Person, case filing, and evidence schema
- **0011**: Case workflows (for status transitions beyond draft)

## 2. Entry Points: Join vs. File

After login, the client offers two paths: **Join a case** and **File a case**.

### 2.1 Join a Case

The user provides a case number to join an existing, already-registered case as a participant.

```
GET /cases/by-number/{case_number}
```
PLEASE NOTE: This "case number" 

**Path Parameters:**
- `case_number` (string): The court-assigned case number (e.g., `CC/123/2024`)

**Response (200 OK):**
```json
{
  "case_id": "550e8400-e29b-41d4-a716-446655440000",
  "case_number": "CC/123/2024",
  "case_type": "CHEQUE_BOUNCE",
  "status": "REGISTERED",
  "filed_at": "2024-03-15T10:30:00Z",
  "court_id": "COURT_001"
}
```

**Error Responses:**
- `404 Not Found`: Case number does not exist, or case is not yet registered (drafts and cases under scrutiny are not joinable).

**Business Rules:**
- Only looks up `cases.case_number`, which is assigned at registration (spec 0017 §7.2).
- Cases with `status IN ('DRAFT_IN_PROGRESS', 'PENDING_SIGN', 'PENDING_PAYMENT', 'UNDER_SCRUTINY')` return 404.
- The endpoint returns only metadata; the user becomes a participant via subsequent calls to party endpoints.

### 2.2 File a Case

Shows the user's earlier filings and lets them create a new draft.

![Start a filing sequence](../docs/sequence-diagrams/0021-case-filing-api/start-a-filing.svg)

```
GET  /cases?status=DRAFT_IN_PROGRESS,PENDING_SIGN&created_by=me
POST /cases
```

**GET /cases (List User's Filings):**

Lists every case the caller may read as its filing side or as a party
(`access.visible_case_ids(user, courts=False)`, §13.3), not only the ones they
created:
- the cases they filed;
- the cases they are a live complainant on, or a PoA holder acting for a
  complainant on, by their account (`person.user`), or, while their person has
  no account yet, by the mobile number the filer entered for them
  (`access.signer_q`, efiling §18);
- the cases they represent a complainant on, as a live advocate;
- once registered, the cases they are a party on, on either side, or a live
  advocate of a party on (`JOIN-28`).

A relationship counts only while it is live (§9.6). Each is a case they can
open (§9.6). A case is listed once however the caller is on it; `DELETED`
cases are never listed. Court staff's cases are not listed here: they work
from the scrutiny, registration and hearing lists (§13.3).

Query Parameters:
- `status` (comma-separated): Filter by case status
- `created_by=me`: Show only cases I created (the Drafts list)
- `page`: Page number (spec 0000 §11). The project's default page-number
  pagination applies: 20 items per page, not configurable per request.

**Response (200 OK):**
```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "case_id": "uuid",
      "case_type": "CHEQUE_BOUNCE",
      "filing_number": "FIL/2024/001234",
      "case_number": null,
      "cnr_number": null,
      "status": "DRAFT_IN_PROGRESS",
      "court_id": "uuid",
      "filed_at": null,
      "registered_at": null,
      "created_at": "2024-03-10T14:22:00Z",
      "updated_at": "2024-03-12T09:15:00Z",
      "party_title": "Rajesh Kumar vs ABC Pvt Ltd",
      "cause_of_action_date": "2024-02-21",
      "my_role": "FILER",
      "filing_side": true,
      "signatures_done": null,
      "signatures_total": null,
      "my_signature_owed": false,
      "amount_due": null
    }
  ],
  "meta": {
    "timestamp": "2024-03-12T14:45:00.000000+05:30",
    "app_version": "abc123def",
    "spec_version": "1.0"
  }
}
```

`count` is the total across pages; `next` and `previous` are the URLs of the
neighbouring pages (with the same filters), or `null`. `meta` is the standard
response envelope (spec 0000 §8), not pagination data.

Two fields serve the Drafts list, and appear only here, not in
`GET /cases/by-number` (which any user may call):
- `party_title`: "first complainant vs first accused", by the party names
  recorded on the case of the active participants numbered 1: the institution's
  (`entity_name_at_filing`) when there is one, else the person's
  (`name_at_filing`). `null` until the case has both a complainant and an accused.
- `cause_of_action_date`: from the case type's details (`CHEQUE_BOUNCE`:
  `jurisdiction_limitation.cause_of_action_date`), for the limitation deadline.
  `null` until that section is saved.

Both are read with subqueries in the list query, so a page costs a fixed
number of queries however many cases it holds.

The rest of a row is the caller's own view of the case, so the frontend routes
each row and offers its actions without opening every case
(`services.listing.list_rows`, read for the whole page at once, again in a
fixed number of queries):
- `my_role`: the caller's part on the case, the first of `FILER` (they
  created it), `ADVOCATE` (they represent a party), `POA_HOLDER`,
  `COMPLAINANT`, `ACCUSED`.
- `filing_side`: whether they may change the filing and move it on (§9.6):
  `true` for the filing side; `false` for a registered case the caller reads
  as the accused side or the accused's advocate.
- `signatures_done` / `signatures_total`: signatures made and needed this
  round, by the same rule as the fully-signed check (§8): every active
  complainant and POA holder; on paper, each one's confirmation. `null` while
  the case is a draft.
- `my_signature_owed`: the case is `PENDING_SIGN` and one of the signatures
  still missing is the caller's.
- `amount_due`: what is still to pay on the case's open filing bill while it
  is `PENDING_PAYMENT`, as a decimal string; `null` otherwise, or before the
  bill is raised.

**Note:**
This endpoint lists only cases that have been created in the database (i.e., have at least one saved data entry). Draft sessions (created via `POST /cases` but not yet populated with data) are not included in this listing because they exist only in cache, not in the `cases` table.

**POST /cases (Initialize Client-Side Draft):**

Initializes a client-side draft session without creating database entries. Database entries are created only when the user saves their first piece of actual information.

**Request Body:**
```json
{
  "case_type": "CHEQUE_BOUNCE",
  "court_id": "uuid-of-court-organization"
}
```

`court_id` is optional: the id of the court (an `Organization`) the case is to
be filed in. An unknown or inactive id is a 400.

**Response (201 Created):**
```json
{
  "draft_session_id": "550e8400-e29b-41d4-a716-446655440000",
  "case_type": "CHEQUE_BOUNCE",
  "court_id": "uuid-of-court-organization",
  "created_at": "2024-03-15T10:30:00Z"
}
```

**Implementation:**
1. Generate a `draft_session_id` (UUID) on the server
2. Store minimal session info in Redis/cache with TTL (e.g., 24 hours):
   ```json
   {
     "draft_session_id": "uuid",
     "case_type": "CHEQUE_BOUNCE",
     "court_id": "uuid or null",
     "created_by": "user_id",
     "created_at": "timestamp"
   }
   ```
   When the first save creates the case, `court_id` from the draft is set on it.
3. Return `draft_session_id` to client

**No database entries created yet:**
The `cases` table and type-specific detail table (e.g., `cheque_bounce_case`) are NOT created at this point. They are created atomically when the user saves their first piece of information (document upload, participant addition, evidence entry, or case details).

**Why lazy creation:**
Users may click "start filing" and then abandon the process, or may take time to gather information. Creating database entries immediately would leave orphaned draft records. By deferring creation until the first meaningful action, we:
- Reduce database clutter from abandoned drafts
- Ensure every draft in the database has at least one piece of substantive data
- Maintain atomicity between case creation and the first data entry

**Subsequent calls:**
Once a case is created (after the first data entry), all subsequent endpoints use the `case_id` directly. Clients should:
- Store the returned `case_id` from the first successful data-entry call
- Use `case_id` for all subsequent operations on that filing
- The `draft_session_id` becomes obsolete once a `case_id` is obtained

**Error Responses:**
- `400 Bad Request`: Unknown `case_type`

## 3. Step 1: Document Upload

Every upload requires a case ID and a `document_type`. Only **case-level documents** use these endpoints. Vakalatnamas and POA documents are uploaded here too, as case documents (§3.4).

![Upload documents sequence](../docs/sequence-diagrams/0021-case-filing-api/upload-documents.svg)

### 3.1 Upload Document

```
POST /cases/{case_id_or_draft_session_id}/case-documents
```

**Request (multipart/form-data):**
- `file`: The uploaded file (PDF, image)
- `document_type`: One of the enum values (see §3.4)
- `case_participant_id` (optional): whose document it is, for an identity proof, vakalatnama or POA document (§3.4)
- `case_evidence_id` (optional): the evidence item it supports, such as a demand notice's proof of delivery (§3.4). An evidence item's own scan is not linked here: link it from the evidence (`case_document_id`, §5.1)
- `is_digital` (optional, boolean): the file was born digital, not scanned
- `display_name` (optional): the uploader's name for the document, e.g. for an "Other document"

**Response (201 Created):**
```json
{
  "case_id": "uuid",
  "case_document_id": "uuid",
  "document_id": "uuid",
  "document_type": "BOUNCED_CHEQUE",
  "case_participant_id": null,
  "case_evidence_id": "uuid",
  "file_name": "cheque_scan.pdf",
  "file_size": 245678,
  "is_digital": false,
  "display_name": null,
  "created_at": "2024-03-15T11:00:00Z"
}
```

**Transaction Steps:**
1. **Check if case exists:**
   - If path parameter is a valid `case_id` (exists in `cases` table), proceed with existing case
   - If path parameter is a `draft_session_id` (exists in cache/Redis), create the case first:
     a. Retrieve draft session metadata from cache
     b. **Atomically create case and type-specific table:**
        - Insert into `cases`:
          - `case_type` from draft session
          - `status = 'DRAFT_IN_PROGRESS'`
          - `created_by` from draft session
          - `filed_at = NULL`, `filing_number = NULL`
        - Insert into type-detail table (e.g., `cheque_bounce_case` with `case_id` matching the cases row, all JSONB columns defaulting to `{}`)
     c. Delete draft session from cache (case ID replaces it)

2. Upload file to storage service (spec 0014), get back `document_id`.
3. Insert `case_document` row with `(case_id, document_id, document_type, is_active=true)`, its links, and `is_digital` / `display_name` in `additional_details`. A link that does not fit the type is refused and the stored file deleted again.
4. Clear case preview cache (§6.2).

**Why case creation happens here:**
If document upload is the first action, the case must exist before we can link the document to it. This ensures atomicity: document upload → case creation → document linking all succeed or all fail together.

**Error Responses:**
- `400 Bad Request`: Unknown `document_type`, or the file fails the shared `apps.files` check: it must be a PDF, JPEG, PNG, WebP or HEIC/HEIF (phone photos) whose content matches its type (leading bytes), with a matching extension, within the size limit (`FILE_MAX_SIZE_BYTES`, 15 MB by default). Other uploads in the system (registration, requests) take PDF, JPEG and PNG only. The declared content type and the file name are only hints, so a renamed or mislabelled file is refused.
- `400 Bad Request`: a link that does not fit: a type that cannot be linked there (`E07031`), a participant of the wrong role (`E07016`) or not on the case (`E07010`), evidence of the wrong type (`E07030`) or not on the case (`E07032`)
- `409 Conflict` (`E07001`): the case has been filed (§7); `E07029` in correction, outside the scope the court opened (§7)
- `404 Not Found`: Neither case nor draft session exists for the provided ID
- `413 Payload Too Large`: File exceeds size limit

### 3.2 List Documents

```
GET /cases/{case_id}/case-documents?document_type={type}
```

**Query Parameters:**
- `document_type` (optional): Filter by type

**Response (200 OK):**
```json
{
  "results": [
    {
      "case_document_id": "uuid",
      "document_id": "uuid",
      "document_type": "BOUNCED_CHEQUE",
      "file_name": "cheque_scan.pdf",
      "file_url": "https://storage.example.com/...",
      "created_at": "2024-03-15T11:00:00Z"
    }
  ]
}
```

Used for in-step previews and completeness checks.

The list, the detail and the stream below share one access rule: whoever may
read the case (`require_case_viewer`, the "Read the filing" row of §9.6). A
caller who can open one document can list them all, and the reverse.

```
GET /cases/{case_id}/case-documents/{case_document_id}
```

One document, in the same shape as a list item. Whoever may read the case
(`require_case_viewer`, the "Read the filing" row of §9.6) may read its
documents: the filing side, every party once registered, and the court staff
`RLE-06` names. A removed document, or one filed on another case, is `404`.

```
GET /cases/{case_id}/case-documents/{case_document_id}/stream?download={bool}
```

The uploaded file itself, with its stored content type and file name, under
the same access rule. Sent `inline` so the browser can show a PDF or image;
`download=true` sends it as an attachment. A file over `FILE_MAX_READ_BYTES` is
`413` with `E07048`; a stored file that no longer exists is `404`.

### 3.3 Change or Delete Document

```
PATCH /cases/{case_id}/case-documents/{case_document_id}
```

Changes a document's links and details without uploading the file again, for
example to link an identity proof uploaded before its complainant was saved,
or to correct an "Other document"'s name. Any of these may be sent:

```json
{
  "case_participant_id": "uuid",
  "case_evidence_id": null,
  "is_digital": true,
  "display_name": "Bank statement, March"
}
```

- A field left out is kept; `null` removes a link or a detail. A blank `display_name` removes it too, and a name is trimmed.
- The links are checked exactly as on upload (§3.1 errors: `E07031`, `E07016`, `E07010`, `E07030`, `E07032`).
- The file and `document_type` cannot change (`E07024` on the field); upload a new document instead.
- An empty body is refused (`E00002`). Only a case not yet filed can be changed (`E07001`, §7).

**Response (200 OK):** the document, as in §3.1.

```
DELETE /cases/{case_id}/case-documents/{case_document_id}
```

**Response (204 No Content)**

The document is addressed under its case. A document of another case, or on
a case the caller did not create, returns 404.

**Implementation:**
Soft delete: sets `is_active = false`. The underlying `document` row is not deleted (spec 0017 §8.4). Evidence linked to the document is unlinked (`case_document_id` set to null) in the same transaction, so no evidence points at a document that is no longer part of the case.

### 3.3a Replace Document

```
POST /cases/{case_id}/case-documents/{case_document_id}/replace
Content-Type: multipart/form-data

file: <binary>
```

**Response (201 Created):** the new document, as in §3.1.

Files a new upload in place of the document: a new `CaseDocument` of the same
`document_type` is created, the old one is soft-deleted (its file kept), and
the evidence linked to the old one is linked to the new one, in one
transaction. The upload is checked as in §3.1. This is how a filer re-uploads a
document the court flagged (spec 0024 #5.2); in correction only a flagged
document may be replaced, unless the documents section is open (`E07029`).

### 3.4 Document Type Enum

The `document_type` must be one of:

**For cheque bounce cases:**
- `BOUNCED_CHEQUE`
- `RETURN_MEMO`
- `LEGAL_DEMAND_NOTICE`
- `PROOF_OF_DISPATCH`
- `PROOF_OF_DELIVERY_OF_DEMAND_NOTICE`
- `REPLY_TO_DEMAND_NOTICE`
- `PROOF_OF_DEBT`
- `AFFIDAVIT`
- `VAKALATNAMA`
- `POA_DOCUMENT`
- `OTHER_SUPPORTING_DOCUMENT`
- `IDENTITY_PROOF`
- `PROOF_OF_TRANSACTION` (loan agreement, invoice or ledger)

**Links** (spec 0020 §9.3). `IDENTITY_PROOF` is linked to its complainant or POA holder;
`VAKALATNAMA` and `POA_DOCUMENT` to the complainant or accused they are for.
`BOUNCED_CHEQUE`, `RETURN_MEMO` and `LEGAL_DEMAND_NOTICE` may be linked to their
own evidence type, and `PROOF_OF_DISPATCH`, `PROOF_OF_DELIVERY_OF_DEMAND_NOTICE`
and `REPLY_TO_DEMAND_NOTICE` to a demand notice. The completeness check counts
these documents only when they are linked (§6.3). The advocate (§4.4) and POA
holder (§4.5) endpoints still take no document: a vakalatnama or POA document is
uploaded here and linked to the party, not to one representation or mandate.

Each case type lists the document types it accepts, in the case type registry,
and `GET /case-types/{case_type}` serves that list. A known type the case type
does not accept is a 400. New case types extend this enum without changing the
endpoint.

## 4. Step 2: Party Management

Complainants, accused, witnesses and POA holders are all rows in `case_participant` (spec 0020 §4), differing by `role`; witnesses also have a `witness` row (spec 0020 §4.5). Advocates are `representation` rows (spec 0020 §6) and POA authority is `poa_mandate` rows (spec 0020 §5).

![Parties sequence](../docs/sequence-diagrams/0021-case-filing-api/parties.svg)

Adding a party uses a **per-role endpoint** under the case, for frontend clarity (see §9.2). Like documents and evidence, the case id in the path may be a draft session id: adding the first party creates the case (§9.1). Once something exists it is changed under its case, by its own id; an id of another case returns 404:

```
POST   /cases/{case_id_or_draft_session_id}/complainants
POST   /cases/{case_id_or_draft_session_id}/accused
POST   /cases/{case_id_or_draft_session_id}/witnesses
POST   /cases/{case_id_or_draft_session_id}/advocates
POST   /cases/{case_id_or_draft_session_id}/poa-holders

GET    /cases/{case_id}/participants?role={role}
GET    /cases/{case_id}/representations
GET    /cases/{case_id}/poa-mandates

PATCH  /cases/{case_id}/case-participants/{case_participant_id}
DELETE /cases/{case_id}/case-participants/{case_participant_id}
DELETE /cases/{case_id}/representations/{representation_id}
DELETE /cases/{case_id}/poa-mandates/{poa_mandate_id}
```

**Rules for every party write:**
- Anyone on the filing side (§9.6) can add, change or remove parties, whoever created the case (efiling `ROLE-06`, `ROLE-07`); other users' cases and items return 404.
- Writes are refused with `409 Conflict` (`E07001`) once the case has left `DRAFT_IN_PROGRESS`, except inside the correction scope of a case sent back (`E07029` outside it, §7).
- All rows a write creates or changes (person, institution, address, participant, witness, mandate, representation) are saved in one transaction: all of them, or none.
- Every successful write sets the case's `updated_at` and `updated_by`.
- Responses never include `created_by` / `updated_by`, nor the stored details of a reused institution (spec 0020 §3.4).
- List endpoints use the project's default page-number pagination (spec 0000 §11).

### 4.1 Complainants

```
POST /cases/{case_id_or_draft_session_id}/complainants
```

**POST Request Body (an individual):**
```json
{
  "person": {
    "name": "Rajesh Kumar",
    "date_of_birth": "1985-06-15",
    "age": null,
    "gender": "MALE",
    "relation": "SON_OF",
    "relative_name": "Ram Kumar"
  },
  "mobile_numbers": ["+919876543210"],
  "email_addresses": ["rajesh@example.com"],
  "addresses": [
    {
      "line1": "123 MG Road",
      "city": "Bengaluru",
      "pincode": "560001",
      "district": "Bengaluru Urban",
      "state": "Karnataka",
      "police_station": "Cubbon Park"
    }
  ],
  "is_party_in_person": false,
  "additional_details": {}
}
```

**POST Request Body (the filer, adding themselves):**
```json
{
  "self": true,
  "addresses": [{ ... }]
}
```

**POST Request Body (an institution, acting through a person):**
```json
{
  "institution": {
    "entity_type": "PRIVATE_LIMITED_COMPANY",
    "entity_name": "ABC Pvt Ltd",
    "pan": "AAACA1234A",
    "cin": "U72200KA2010PTC052651",
    "pan_cin_skip_declared": false,
    "mobile_numbers": ["080-22334455"],
    "email_addresses": ["legal@abc.example"],
    "addresses": [{ ... registered office ... }]
  },
  "person": { "name": "Priya Sharma", ... },
  "designation": "Director",
  "mobile_numbers": ["+919812345678"]
}
```

**Contacts** (spec 0020 §4.6): `mobile_numbers`, `email_addresses` and `addresses` are lists, in order; the first of each is the primary. At the top level they are the individual's; inside `institution`, the institution's own **for this case** (a reused institution's contacts in other cases are never shown or changed). Every party, every role, has the same lists:
- Addresses may be left out, or partly filled in, while the case is drafted (§6.4). To be filed, an individual needs at least one address and an institution at least one of its own; the person acting for it needs their own too. The completeness check (§6.3) asks for them. An institution with no person has no top-level lists (`E07023`).
- A person's mobile numbers are in E.164 form; an institution's may be landlines (`E00001` on `mobile_numbers[1]`, say). Nothing may appear twice in one list, emails compared ignoring case (`E07034` on the repeat).
- Every address of an accused, their institution's included, needs a `police_station` to be filed; it may be left blank while drafting, and the completeness check (§6.3) asks for it.
- A new person keeps the first mobile number and email as their own (`person.phone_number`, `email_address`). A person has no addresses: each case keeps them as its contacts (spec 0020 §4.6).

Exactly one of `person` or `self` describes the individual, and either may be left out when `institution` is given. `designation` is accepted only when both an individual and an institution are given; it is required to file for a complainant's authorised representative (PRD LIT-25a; spec 0020 §4.2; asked for by §6.3, not on save), and optional for a person responsible for an accused institution (PRD ACC-15). `date_of_birth` and `age` are both optional. `person.name` may be left out while drafting; every party but a witness needs a name to file.

`permanent_address` (an address, optional) is accepted only for an individual complainant (`E07023` otherwise): send it when the permanent address differs from their first address (PRD LIT-8, LIT-15). It is the case's, a `PERMANENT_ADDRESS` contact of the participant (spec 0020 §4.6), stored only while it differs from their first address; left out, or equal to the first address, their first address is their permanent address too. The person row, and the participant's other cases, are not changed. PATCH `/cases/{case_id}/case-participants/{id}` may send `permanent_address` for an individual complainant or POA holder; the participant's other contacts and snapshot are unchanged. `null` makes it the participant's first address again (after any change to `addresses` in the same request), as when it is left out on create; for a party with no permanent address, `null` is accepted and changes nothing. It is refused (`E07023`) for any other participant. Like the other contacts it is the case's copy, so it may be changed for a person another user has claimed.

**Response (201 Created):**
```json
{
  "case_participant_id": "uuid",
  "case_id": "uuid",
  "person_id": "uuid",
  "institution_id": null,
  "role": "COMPLAINANT",
  "ordinal": 1,
  "name_at_filing": "Rajesh Kumar",
  "gender_at_filing": "MALE",
  "age_at_filing": 39,
  "designation_at_filing": null,
  "entity_name_at_filing": null,
  "mobile_numbers": ["+919876543210"],
  "email_addresses": ["rajesh@example.com"],
  "addresses": [{ "address_id": "uuid", "line1": "123 MG Road", "city": "Bengaluru", "district": "Bengaluru Urban", "state": "Karnataka", "pincode": "560001", "police_station": "Cubbon Park" }],
  "institution": null,
  "disability_status": null,
  "is_party_in_person": false,
  "party_in_person_affidavit": null,
  "additional_details": {},
  "is_active": true,
  "created_at": "2024-03-15T12:00:00Z"
}
```

**Transaction Steps:**

1. **Resolve the case type and check the case is editable** (404 if the id is neither the filer's case nor their live draft; 409 if submitted), and validate the whole body, before anything is written.

2. **Get or create the case** (same as §3.1, step 1): an existing case is used as is; a draft session creates the case and its type-specific detail row.

3. **Resolve the person** (spec 0020 §2.5):
   - `"self": true`: the filer's own `person`, fetched by `user_id`, or created from their account (name, mobile number) at `VERIFIED` the first time. Its stored values are not changed by this request.
   - `person`: a new `person` at `ASSERTED`, with no attempt to match. When given together with an institution, it is created with `institution_id` and `designation` set.
   - The same person cannot be both complainant and accused, nor complainant twice, on one case.

4. **Resolve the institution**, when given (spec 0020 §3.4): an existing institution with the same `pan` or `cin` is linked; otherwise a new one is created. A reused institution's row is not changed, except that an `entity_type` or `entity_name` it was stored without takes the one sent; a stored value is never replaced.
   - A `pan` and a `cin` that belong to two different institutions are refused (400).
   - For a **complainant** institution, at least one of `pan`, `cin` or `"pan_cin_skip_declared": true` is required to file, and asked for by the completeness check (§6.3), not on save; an accused institution needs none of them. For any institution, the declaration with a `pan` or `cin` is refused (`E00001` on `institution.pan_cin_skip_declared`). The same applies to `institution` in PATCH (re-link).
   - The same institution cannot be both complainant and accused, nor hold one role twice, on one case.

5. **Write the addresses** through the address service (spec 0020 §7): an identical address reuses its row. District and state are not looked up here; the client pre-fills them from `GET /pincodes/{pincode}`. When the filer adds themselves without an address, it will come from their profile once profiles carry one; until then they have none until one is sent, and the completeness check (§6.3) asks for it.

6. **Create the participant:**
   - `role = 'COMPLAINANT'`, the next free `ordinal` for this role on this case
   - snapshot: `name_at_filing` (the person's name, or the institution's when there is no person), `gender_at_filing`, `age_at_filing` (from the date of birth when known, else the stated age), `designation_at_filing`, and, when an institution is given, `entity_name_at_filing` as sent (not the stored name of a reused institution; when none is sent, the stored name of the one matched, if it has one)
   - `start_date = now()`
   - one `case_contact` row per mobile number, email and address, in order: the person's (with `institution_id` too for the person acting for an institution), and the institution's own (with `case_id` and `institution_id`, no participant)

7. **Touch the case** (`updated_at`), and clear the preview cache.

**PATCH `/cases/{case_id}/case-participants/{case_participant_id}`:**
Updates only the participant's own data. The `person` and `institution` rows are **never** changed by it (spec 0020 §2.5). Any of these may be sent:

```json
{
  "name_at_filing": "Rajesh S. Kumar",
  "gender_at_filing": "MALE",
  "age_at_filing": 40,
  "designation_at_filing": "Managing Director",
  "entity_name_at_filing": "ABC Private Ltd",
  "mobile_numbers": ["+919876543210", "+919812345678"],
  "email_addresses": ["rajesh@example.com"],
  "addresses": [{ "line1": "456 New Street", "city": "Bengaluru", "pincode": "560002", "district": "...", "state": "...", "police_station": "..." }],
  "is_party_in_person": true,
  "party_in_person_affidavit": "<p>I request permission to appear and argue in person ...</p>",
  "additional_details": {},
  "side": "ACCUSED",
  "what_will_witness_prove": "...",
  "institution": { "entity_type": "PRIVATE_LIMITED_COMPANY", "entity_name": "ABC Pvt Ltd", "pan": "AAACA1234A", "cin": null, "mobile_numbers": ["080-22334455"] },
  "institution_contacts": { "mobile_numbers": ["080-22334455"], "email_addresses": [], "addresses": [{ ... }] }
}
```

- **`institution_contacts`** replaces the institution's own lists in this case and changes nothing else: the participant stays linked to the same institution. Use it to edit a company's mobile numbers, emails or addresses. `institution` is for correcting *which* company the party is (it re-links, and without a PAN or CIN always creates a new institution row, since there is nothing to match). `institution_contacts` is accepted only for a participant with an institution (`E07023`), its errors are reported under it (`institution_contacts.addresses[0].pincode`), and a list may not be sent both here and inside `institution` (`E00001`).

- A contact list sent **replaces** that whole list, written in order. Until the case is first filed, the case's rows are a working copy changed in place: a row keeps its id while it holds the same number, email or address, takes a new value when the list changes, and is deleted when the list gets shorter (every change is in the history table). Once filed, only a correction writes, and the old rows are deactivated (kept as the record of what was filed) and new ones written. An `address` row itself is never changed: an edited address is another row (spec 0020 §7), which the contact then points at. A list left out is unchanged, and a list sent unchanged writes nothing. Inside `institution`, the lists replace the institution's own in this case. The rules on create apply: nothing twice, and a list may be emptied (`addresses: []`) or hold an address with no police station while drafting; the completeness check (§6.3) asks for them. An accused person may keep `contact_details_unknown_declared` only while no mobile number or email of their own is left, and an accused institution its declaration (§4.2) only while none of its own is left on the case; the institution's contacts do not count for the person, nor theirs for it.
- `side` and `what_will_witness_prove` apply only to witnesses (§4.3) and update the `witness` row.
- `institution` **re-links** a participant that already has an institution, for example after a mistyped PAN or CIN. It is resolved exactly as on create (step 4): an existing institution with the `pan` or `cin` is linked, otherwise a new one is created. Neither institution row, nor the person acting for it, is changed. The participant keeps its id and ordinal, so its representations, mandates and linked documents stay in place, and the case's contacts of the old institution move to the new one. If the new institution already has contacts on the case, those moved are added after them, leaving out any it already holds; a list sent in the same request replaces the new institution's list and the old institution's contacts of that type are not moved. `entity_name_at_filing` is taken from the `entity_name` sent, and for an institution with no person so is `name_at_filing`, as on create, unless the same request sets them; an `entity_name` that is `null` or blank gives the name stored for the institution linked, if it has one; with no `entity_name` sent, both are kept. A person acting for the institution keeps their own name and contacts. The role checks apply to the new institution (`E07013`, `E07014` on `institution`).
- `role` and `person` cannot be changed, and an individual cannot become an institution or the reverse (`E07023` on `institution`); remove the participant and add it again instead.
- Setting `is_party_in_person` to true is refused while the participant has an active advocate.
- `poa_given` (boolean or `null`) is the answer to "Has this litigant transferred Power of Attorney to somebody else?" (PRD LIT-10). Accepted on create and on PATCH for an individual complainant only (`E07023` for another role, or a complainant institution, unless `null`); `null`, or left out, is not answered. It is returned on every participant. It does not add a holder: POA holders are added under §4.5.
- `designation_at_filing` is accepted only for a person acting for an institution, or a witness.
- `disability_status` is accepted only for a participant with a person (`E07023` otherwise, and for a person another user has claimed, unless the filer is that user, an advocate actively representing the participant on this case, or an active complainant on this case) and is set on the person; `null` means not answered. On create it is `person.disability_status`, null when left out.
- `contact_details_unknown_declared` is accepted only for an accused with a person (`E07023` otherwise; an institution's is sent inside `institution` or `institution_contacts`, §4.2), and only while that person has no phone number or email of their own (`E00001`).
- `entity_name_at_filing` is accepted only when the participant has an institution (`E07023` otherwise); `null` or `""` clears it while drafting.
- `party_in_person_affidavit` (rich text) is accepted only for a complainant (`E07023` otherwise), here and when the complainant is added; `null` clears it, and empty editor output is stored as sent. It is stored whether or not the complainant is party-in-person, and required by the completeness check (§6.3) only when they are. For an institution with no person acting for it, `name_at_filing` and `entity_name_at_filing` are the same value: changing one changes the other.

**DELETE `/cases/{case_id}/case-participants/{case_participant_id}`:**
Soft delete: sets `is_active = false`, `end_date = now()`. Then, in the same transaction:
- the remaining active participants of that role are **renumbered** 1…n, so ordinals stay gap-free (spec 0020 §4.4);
- the participant's active representations end (`is_active = false`, `to_date = now()`), and so do the mandates in which they are the represented party; removing a POA holder revokes all their mandates;
- a POA holder left with no active mandate is removed too;
- documents linked to the participant (an identity proof, a vakalatnama) are unlinked, and stay on the case.

Witnesses are not tied to a party (§4.3), so removing a party leaves them in place.

### 4.2 Accused

```
POST /cases/{case_id_or_draft_session_id}/accused
```

Same contract as complainants (§4.1), but `role = 'ACCUSED'`.

**Key Differences:**
1. `"self": true` is not accepted: a filer cannot name themselves as accused.
2. The accused is always a **new** `person` at `ASSERTED`; they are named by the complainant, not self-identifying.
3. An institution may be accused, with or without a person acting for it. Unlike a complainant institution, it may be accused **more than once**: once for each person summoned for it (its representatives, any number, of the same designation or not), plus at most one participant for the institution with no person (`E07013` for a second). All of them share one `institution_id`, so its contacts on this case are theirs together. This is the only way an accused person and institution are linked.
4. A person acting for an accused institution needs an address of their own to be filed; it may be left out or cleared while drafting, and the completeness check (§6.3) asks for it. Their `designation` is optional (PRD ACC-15). To be filed, an accused institution names at least one such person.
5. **Another representative** of an institution already accused on the case is added with `institution_id` in place of `institution`: `{"institution_id": "uuid", "person": {...}, "designation": "Director"}`. The institution, the case's name for it (`entity_name_at_filing`), its contacts and the declaration that they are unknown (point 8) are reused; `person` is required (`E00002`). The id must be an institution accused on this case (`E00011` otherwise); `institution_id` is refused for any other role (`E07023`), and with `institution` (`E00001`). The frontend has the id from any participant response.
6. **Changing the institution** with PATCH `institution` changes it for everyone summoned for it. One with no PAN or CIN, sent without one, is edited in place (type, name, skip declaration; only those sent, `null` clearing one): no other filing can ever match it, so it keeps its id and no row is left behind. Otherwise the participant is re-linked as for a complainant, and the institution's other participants on the case follow it. A change to `entity_name_at_filing` is likewise applied to all of them.
7. `resides_within_jurisdiction` (boolean, optional, default `true`) records the filer's answer to "Does the accused reside within the jurisdiction of this court?" (BNSS s.225; the court decides jurisdiction on the facts). It can be changed with PATCH. It is accepted only for an accused (`E07023` for any other role), and is `null` for every other role.
8. `contact_details_unknown_declared` (boolean, optional, default `false`) records the filer's declaration that they do not know an accused person's own phone number or email (PRD ACC-6/7, ACC-16/17). It is accepted only for an accused with a person (`E07023` otherwise, an institution with no person included, whatever the value sent, `false` too), and only while that person has no phone number or email of their own (`E00001` on the field otherwise); an institution's number does not count. It can be changed with PATCH; clear it in the same PATCH that adds a phone number or email.

   An accused institution's own contacts are declared unknown apart from its people's, with `contact_details_unknown_declared` inside `institution` (on create, or PATCH) or `institution_contacts` (PATCH): `{"institution_contacts": {"contact_details_unknown_declared": true}}`. It is the case's answer for the institution (`case_participant.institution_contact_details_unknown_declared`, spec 0020 §4.2), so a write through any of its participants sets it for all of them, a person responsible added later takes it, and a re-link keeps it for everyone who follows. A re-link into an institution already accused on the case (by a PAN or CIN that matches it) takes that institution's declaration, for the participant and for those who follow, and never replaces it; one sent with the re-link wins. If the contacts the re-link carries over give a declared institution a mobile number or email, the re-link is refused whole (`E00001` on `institution.contact_details_unknown_declared`). It is accepted only for an accused (`E07023` under the field it was sent in otherwise), once per request (`E00001` on `institution_contacts.contact_details_unknown_declared` when sent in both), and only while the institution has no mobile number or email of its own on the case: a write that would leave both is refused whole, `E00001` on `<field>.contact_details_unknown_declared`. Left out of a write, it is kept. Every participant response shows it as `institution.contact_details_unknown_declared`, `null` for a complainant.

### 4.3 Witnesses

```
POST /cases/{case_id_or_draft_session_id}/witnesses
```

**POST Request Body:**
```json
{
  "person": { ... },
  "mobile_numbers": ["+919876543210"],
  "addresses": [{ ... }],
  "side": "COMPLAINANT",
  "designation": "Branch manager",
  "what_will_witness_prove": "Eyewitness to the transaction on 2024-01-15",
  "additional_details": {}
}
```

**Implementation:**
- Same steps as §4.1, with `role = 'WITNESS'`, plus a `witness` row (spec 0020 §4.5) holding `side`, `what_will_witness_prove` and `additional_details`.
- `side` is required: `COMPLAINANT` (the complainant's witness) or `ACCUSED` (the accused's witness).
- `designation` is optional (the witness's job title) and is kept as `designation_at_filing`. To be filed, a witness needs a `name` or a `designation`; either may be left out or cleared while drafting (§6.3 asks for one). `mobile_numbers` is optional and may be emptied.
- `what_will_witness_prove` is optional; left out or blank, it is stored empty.
- A witness is always an individual: `institution` is not accepted. `"self": true` is. `is_party_in_person` does not apply to a witness and is refused.
- To be filed, a witness needs at least one address; while drafting it may be left out (§6.3 asks for it). The `police_station` is optional (PRD WIT-7).
- A complainant or accused may also be a witness. The same person may be a witness more than once on a case (a witness recalled by the other side is a new participant, spec 0020 §4.5.3), but not twice for the same side while active (`E07033`).
- `additional_details` is stored on the `witness` row; the participant's own `additional_details` stays `{}`. On PATCH, a witness's `additional_details` likewise changes the `witness` row.

**Response (201 Created):** the participant, as in §4.1, with a `witness` block (`null` for every other role, here and in `GET /cases/{id}/participants`):
```json
{
  "case_participant_id": "uuid",
  "role": "WITNESS",
  ...
  "witness": {
    "side": "COMPLAINANT",
    "what_will_witness_prove": "Eyewitness to the transaction on 2024-01-15",
    "additional_details": {}
  }
}
```

### 4.4 Representation (Advocates)

```
POST   /cases/{case_id_or_draft_session_id}/advocates
DELETE /cases/{case_id}/representations/{representation_id}
```

**POST Request Body:**
```json
{
  "advocate_id": "uuid",
  "client_participant_ids": ["uuid1", "uuid2", "uuid3"]
}
```

**Response (201 Created):**
```json
{
  "representation_ids": ["uuid1", "uuid2", "uuid3"],
  "advocate_id": "uuid"
}
```

**Finding the advocate.** The filer finds `advocate_id` with:

```
GET /advocates?search={name or bar registration number}
```

It returns approved advocates only, as `{id, name, bar_registration_id}` (no
contact details), paginated, matching the text case-insensitively anywhere in the
profile name, the account name or the bar registration number. `search` needs at
least 2 characters (`E00007`). It needs a complete registration and is
rate-limited per user (`ADVOCATE_SEARCH_THROTTLE_RATE`, default `60/min`; `429`
beyond it). `POST /advocates` remains the advocate registration endpoint.

**Validation** (spec 0020 §6), before anything is written:
- `advocate_id` is an `AdvocateProfile` with `approval_status = ACCEPTED`; PENDING and REJECTED advocates are refused.
- Each client is an active COMPLAINANT or ACCUSED on this case, is not marked `is_party_in_person`, and is not the advocate themselves (the advocate's user is not the client person's user).
- The advocate does not already actively represent that client. A client may have several advocates.

**Transaction Steps:**
1. Get or create the case (same as §3.1, step 1).
2. For each client, insert a `representation` row with `case_id`, `advocate_id`, `case_participant_id`, `is_active = true`, `from_date = now()`.
3. Return the created `representation_ids`.

**Why multiple rows:**
Three clients = three rows with the same `advocate_id` (spec 0020 §6.3).

**The vakalatnama:** uploaded as a case document of type `VAKALATNAMA` (§3), not with this request. The filing UI collects signed documents only when the full set of case documents is downloaded and uploaded back, so a vakalatnama cannot yet be tied to one representation (spec 0020 §6.3). With no document to change, a representation has no PATCH; changing the advocate or a client is DELETE then POST.

**DELETE:**
Sets `is_active = false`, `to_date = now()`. Rows are never hard-deleted.

### 4.5 Power of Attorney Holders

```
POST   /cases/{case_id_or_draft_session_id}/poa-holders
DELETE /cases/{case_id}/poa-mandates/{poa_mandate_id}
```

**POST Request Body:**
```json
{
  "person": {
    "name": "Suresh Patel",
    ...
  },
  "mobile_numbers": ["+919123456789"],
  "addresses": [{ ... }],
  "represented_participant_ids": ["uuid1", "uuid2"],
  "additional_details": {}
}
```
`"self": true` may replace `person` when the filer is the POA holder, including a filer who is already a complainant acting for a co-complainant: they get a separate POA_HOLDER participant.

**Response (201 Created):**
```json
{
  "case_participant_id": "uuid",
  "poa_mandate_ids": ["uuid1", "uuid2"],
  "person_id": "uuid",
  "role": "POA_HOLDER"
}
```

**Validation** (spec 0020 §5), before anything is written:
- Each represented participant is an active COMPLAINANT or ACCUSED on this case, and is not the holder's own person.
- A POA holder is always an individual: `institution` is not accepted. An address, a name, a mobile number and an age are needed to file, not to save (§6.3). `permanent_address` works as for a complainant (§4.1): left out, it is their first address.

**Transaction Steps:**
1. Get or create the case (same as §3.1, step 1).
2. Resolve the person (§4.1, step 3): the filer's own with `self`, otherwise a new `person` at `ASSERTED`.
3. Write the addresses and create the `case_participant` with `role = 'POA_HOLDER'`, and its contacts (§4.1, steps 5–6).
4. For each represented participant, insert a `poa_mandate` row with `case_id`, `poa_participant_id`, `represented_participant_id`, `is_active = true`, `granted_at = now()`.

**Why multiple mandate rows:**
One POA acting for 2 of 3 complainants = 2 `poa_mandate` rows pointing to the same `poa_participant_id`.

**The POA document:** uploaded as a case document of type `POA_DOCUMENT` (§3), not with this request, for the same reason as the vakalatnama (§4.4).

**DELETE:**
Revokes the mandate: `is_active = false`, `revoked_at = now()`. Revoking a holder's last active mandate also removes the holder's participant row (§4.1 DELETE), since a POA holder with no one to act for is no longer a party.

## 5. Step 3: Case Details and Evidence

![Cheque and case details sequence](../docs/sequence-diagrams/0021-case-filing-api/cheque-and-case-details.svg)

### 5.1 Evidence (Sections 1 & 2: Cheques, Notices)

```
POST   /cases/{case_id_or_draft_session_id}/evidence
GET    /cases/{case_id}/evidence?evidence_type={type}
PATCH  /cases/{case_id}/case-evidence/{case_evidence_id}
DELETE /cases/{case_id}/case-evidence/{case_evidence_id}
```

GET lists the case's active evidence by type, then `ordinal`. `evidence_type`
may name several types, separated by commas (`CHEQUE,RETURN_MEMO`). Each item
carries `case_evidence_id`, `evidence_type`, `ordinal`, `evidence_info` exactly
as saved and `case_document_id`. Removing evidence does not renumber the rest,
so an ordinal stays the same for as long as the evidence exists: a cheque, its
return memo and its demand notice can be paired by it.

Adding, listing, updating and removing evidence all happen under the case.
Evidence of another case, or on a case the caller did not create, returns 404.

On POST, `evidence_type` is sent in the request body only, never as a query
parameter. The `evidence_type` query parameter exists on GET, as a filter.

For cheque bounce, each cheque has one `RETURN_MEMO`, matched to it by
`ordinal`: cheque #1, return memo #1. A `LEGAL_DEMAND_NOTICE` is not tied to
any cheque; one notice may cover several cheques, and nothing links them.

**POST Request Body (Cheque):**
```json
{
  "evidence_type": "CHEQUE",
  "case_document_id": "uuid-of-uploaded-scan",
  "evidence_info": {
    "cheque_date": "2024-01-15",
    "amount": 50000,
    "cheque_number": "456789",
    "ifsc_code": "SBIN0001234",
    "bank_name": "State Bank of India",
    "bank_branch": "MG Road",
    "bank_account_number": "30012345678"
  }
}
```

**POST Request Body (Return Memo):**
```json
{
  "evidence_type": "RETURN_MEMO",
  "case_document_id": "uuid",
  "evidence_info": {
    "presentation_date": "2024-01-18",
    "return_date": "2024-01-22",
    "return_reason": "FUNDS_INSUFFICIENT"
  }
}
```

**POST Request Body (Demand Notice):**
```json
{
  "evidence_type": "LEGAL_DEMAND_NOTICE",
  "case_document_id": "uuid",
  "evidence_info": {
    "nature_of_debt": "LOAN_OR_ADVANCE_REPAYMENT",
    "dispatch_date": "2024-02-01",
    "mode_of_service": "REGISTERED_POST",
    "tracking_number": "RR123456789IN",
    "is_delivered": true,
    "delivery_date": "2024-02-05",
    "accused_replied": false,
    "payment_status": "NO_PAYMENT_MADE"
  }
}
```

**Response (201 Created):**
```json
{
  "case_evidence_id": "uuid",
  "case_id": "uuid",
  "evidence_type": "CHEQUE",
  "ordinal": 1,
  "evidence_info": { ... },
  "created_at": "2024-03-15T13:00:00Z"
}
```

**Transaction Steps:**
1. Resolve the case type from the `case_id` or the draft session (404 if neither belongs to the caller).

2. Validate before writing anything: the case type must accept `evidence_type`, and what is sent in `evidence_info` must be well-formed for its schema (§5.2). Missing values are allowed (§6.4). A failure is a 400 and creates no case.

3. **Get or create the case:**
   - If path parameter is a valid `case_id`, proceed with existing case
   - If path parameter is a `draft_session_id`, atomically create case and type-specific table (same as §4.1, step 1)

4. Assign next `ordinal` for `(case_id, evidence_type)`: one more than the highest active ordinal, with the case row locked so concurrent adds cannot take the same number.

5. Insert `case_evidence` row.

6. Clear preview cache.

**Why one endpoint for all evidence:**
New case types add new `evidence_type` values and their schemas, not new endpoints or tables. This replaces type-specific calls like `POST /cheque_bounce`.

**PATCH:**
Updates `evidence_info`, `case_document_id`, or both; at least one must be sent (`E00002`), and nothing else (`E07024`). `case_document_id` links a document uploaded after the evidence was entered (spec 0020 §11.4), and `null` unlinks it; leaving it out keeps the current link. The document must be an active document of the same case (`E07003`, also for an unknown id), of the evidence's scan type (`E07030`). This is the only way a scan is linked: the document side does not record it (spec 0020 §9.3). Changing `evidence_type` is not allowed; delete and recreate instead.

**DELETE:**
Soft delete: sets `is_active = false`. Documents linked to it (a notice's dispatch, delivery or reply papers) are unlinked, and stay on the case.

**GET:**
Lists evidence, optionally filtered by `evidence_type`.

### 5.2 Evidence Info Schemas

Each `evidence_type` has a schema. On POST/PATCH it is applied without its
`required` rules (§6.4): what is sent must be well-formed, but any value may be
left out. The completeness check (§6.3) applies it in full. The
schemas live in code, in the case type registry
(`apps/cases/services/case_types.py`), and are served to clients by
`GET /case-types/{case_type}` so forms are built from the same source the
server validates against.

All schemas are strict (`"additionalProperties": false`): an unknown key is a
400, so a typo is reported rather than silently stored. Text fields must
contain a non-whitespace character (`"pattern": "\\S"`); an empty or
whitespace-only value is a 400 with code `E00004` ("This field may not be
blank.") on that field. Dates are `YYYY-MM-DD`. Every problem is reported at once,
under `evidence_info`.

A field with a fixed code list is a `oneOf` of `{ "const": code, "title": label }`
options, so clients read both the allowed codes and their display labels from
the schema. A value outside the list is a 400 with code `E00005` on that field.

**`CHEQUE`** (as written on the cheque leaf, plus the drawer's bank and account):
```json
{
  "type": "object",
  "required": [
    "cheque_date", "amount", "cheque_number", "ifsc_code", "bank_name", "bank_branch",
    "bank_account_number"
  ],
  "properties": {
    "cheque_date": { "type": "string", "format": "date" },
    "amount": { "type": "number", "exclusiveMinimum": 0 },
    "cheque_number": { "type": "string", "pattern": "^[0-9]{6}$" },
    "ifsc_code": { "type": "string", "pattern": "^[A-Z]{4}0[A-Z0-9]{6}$" },
    "bank_name": { "type": "string", "pattern": "\\S" },
    "bank_branch": { "type": "string", "pattern": "\\S" },
    "bank_account_number": { "type": "string", "pattern": "^[0-9]{9,18}$" }
  },
  "additionalProperties": false
}
```
`bank_account_number` (PRD CHQ-7a) is required to file, like the other
required fields: a draft may be saved without it, and the completeness check
(§6.3) asks for it.
`cheque_number` is the six-digit number, not the full MICR line.
`bank_account_number` is the drawer's account the cheque is drawn on, 9 to 18
digits with no spaces or separators, sent as a string so leading zeros are kept.

**`RETURN_MEMO`** (from the memo the bank issued when the cheque was dishonoured):
```json
{
  "type": "object",
  "required": ["presentation_date", "return_date", "return_reason"],
  "properties": {
    "presentation_date": { "type": "string", "format": "date" },
    "return_date": { "type": "string", "format": "date" },
    "return_reason": {
      "oneOf": [
        { "const": "FUNDS_INSUFFICIENT", "title": "Funds insufficient" },
        { "const": "EXCEEDS_ARRANGEMENT", "title": "Exceeds arrangement" },
        { "const": "ACCOUNT_CLOSED", "title": "Account closed" },
        { "const": "PAYMENT_STOPPED_BY_DRAWER", "title": "Payment stopped by drawer" },
        { "const": "SIGNATURE_DIFFERS", "title": "Drawer's signature differs / incomplete" },
        { "const": "AMOUNT_MISMATCH", "title": "Amount in words and figures differ" },
        { "const": "REFER_TO_DRAWER", "title": "Refer to drawer" },
        { "const": "POST_DATED_OR_STALE", "title": "Cheque post-dated / stale" }
      ]
    }
  },
  "additionalProperties": false
}
```

**`LEGAL_DEMAND_NOTICE`** (nature of debt, the statutory notice, and any payment against the cheque):
```json
{
  "type": "object",
  "required": [
    "nature_of_debt", "dispatch_date", "mode_of_service",
    "is_delivered", "accused_replied", "payment_status"
  ],
  "properties": {
    "nature_of_debt": {
      "oneOf": [
        { "const": "LOAN_OR_ADVANCE_REPAYMENT", "title": "Loan / advance repayment" },
        { "const": "GOODS_SUPPLIED", "title": "Payment for goods supplied" },
        { "const": "SERVICES_RENDERED", "title": "Payment for services rendered" },
        { "const": "BUSINESS_OR_TRADE_TRANSACTION", "title": "Business / trade transaction" },
        { "const": "BORROWED_MONEY_REPAYMENT", "title": "Repayment of borrowed money" },
        { "const": "OTHER_LIABILITY", "title": "Other liability" }
      ]
    },
    "nature_of_debt_other": { "type": "string", "pattern": "\\S" },
    "dispatch_date": { "type": "string", "format": "date" },
    "mode_of_service": {
      "oneOf": [
        { "const": "REGISTERED_POST", "title": "Registered post (RPAD)" },
        { "const": "SPEED_POST", "title": "Speed post" },
        { "const": "COURIER", "title": "Courier" },
        { "const": "EMAIL", "title": "Email" },
        { "const": "HAND_DELIVERY", "title": "Hand delivery" },
        { "const": "FAX", "title": "Fax" }
      ]
    },
    "tracking_number": { "type": "string", "pattern": "\\S" },
    "is_delivered": { "type": "boolean" },
    "delivery_date": { "type": "string", "format": "date" },
    "return_date": { "type": "string", "format": "date" },
    "non_delivery_reason": {
      "oneOf": [
        { "const": "ADDRESSEE_NOT_AVAILABLE", "title": "Addressee not available" },
        { "const": "REFUSED", "title": "Refused to accept" },
        { "const": "ADDRESS_INCOMPLETE_OR_INCORRECT", "title": "Address incomplete / incorrect" },
        { "const": "LEFT_WITHOUT_INSTRUCTIONS", "title": "Left without instructions" },
        { "const": "UNCLAIMED", "title": "Unclaimed" },
        { "const": "LOST_IN_TRANSIT", "title": "Item lost in transit" },
        { "const": "OTHER", "title": "Other" }
      ]
    },
    "accused_replied": { "type": "boolean" },
    "payment_status": {
      "oneOf": [
        { "const": "PART_PAYMENT", "title": "Part Payment" },
        { "const": "NO_PAYMENT_MADE", "title": "No Payment Made" }
      ]
    },
    "part_payment_amount": { "type": "number", "exclusiveMinimum": 0 }
  },
  "additionalProperties": false,
  "allOf": [
    {
      "if": { "properties": { "nature_of_debt": { "const": "OTHER_LIABILITY" } }, "required": ["nature_of_debt"] },
      "then": { "required": ["nature_of_debt_other"] }
    },
    {
      "if": { "properties": { "is_delivered": { "const": true } }, "required": ["is_delivered"] },
      "then": { "required": ["delivery_date"] }
    },
    {
      "if": { "properties": { "is_delivered": { "const": false } }, "required": ["is_delivered"] },
      "then": { "required": ["return_date", "non_delivery_reason"] }
    },
    {
      "if": { "properties": { "payment_status": { "const": "PART_PAYMENT" } }, "required": ["payment_status"] },
      "then": { "required": ["part_payment_amount"] }
    }
  ]
}
```
`nature_of_debt_other` is the filer's own description of the debt, required
when `nature_of_debt` is `OTHER_LIABILITY`. Sent with any other nature of debt
it is refused on save (`E07023`), so no stale description is kept.
`delivery_date` is required when `is_delivered` is true; the 15-day payment
window runs from it. When the notice was not delivered, `return_date` (when it
came back to the delivery agency undelivered) and `non_delivery_reason` are
required instead. `part_payment_amount` is required when `payment_status` is
`PART_PAYMENT`. A field sent when its condition does not hold (a `return_date`
on a delivered notice, an amount with `NO_PAYMENT_MADE`) is accepted and stored.

**Not yet enforced:**
- Date ordering (presentation not before the cheque date, return not before
  presentation, delivery not before dispatch) cannot be expressed in JSON
  Schema, and the first rule spans two evidence rows.
- `amount` is a JSON number; a money-safe representation (integer paise or a
  decimal string) is an open question.

### 5.3 Case Details (Sections 3 & 4: Type-Specific JSON)

```
PUT /cases/{case_id_or_draft_session_id}/details/{section}
GET /cases/{case_id}/details/{section}
GET /cases/{case_id}/details
```

GET on one section returns `{"case_id", "section", "data"}`, as PUT does; `data`
is `{}` until the section is first saved. A section the case type does not have
is `400` (`E07002` on `section`). GET without a section returns every section,
one key each.

The request body is the whole section object; it replaces what was stored, it
is not merged with it.

**PUT Request Body (Section 3: Jurisdiction & Limitation):**
```json
{
  "cheque_deposited_by_payee": true,
  "payee_ifsc_code": "HDFC0000512",
  "payee_bank_name": "HDFC Bank",
  "payee_bank_branch": "Kochi",
  "payee_bank_police_station": "Ernakulam Central",
  "other_complaints_pending": true,
  "other_complaints": [{ "court": "JMFC-II, Kochi", "case_number": "CC/482/2025" }],
  "cause_of_action_date": "2024-02-21",
  "complaint_filing_date": "2024-04-10",
  "condonation_reason": "The complainant was hospitalised from 1 to 30 March 2024."
}
```

**PUT Request Body (Section 4: ADR, Other Details & Prayer):**
```json
{
  "adr_preference": "NO",
  "other_details": "",
  "interim_relief": "<p>Direct the Accused to pay interim compensation under Section 143A ...</p>",
  "final_relief": "<p>Take cognizance of the offence committed by the Accused under Section 138 ...</p>"
}
```

**Response (200 OK):**
```json
{
  "case_id": "uuid",
  "section": "jurisdiction_limitation",
  "data": { ... }
}
```

**Implementation:**
1. Resolve the case type from the `case_id` or the draft session (404 if neither belongs to the caller).

2. Validate before writing anything (a failure is a 400 and creates no case):
   - `{section}` must be one of the case type's sections. For `CHEQUE_BOUNCE`: `jurisdiction_limitation`, `adr_other_prayer`.
   - What the body holds must be well-formed for that section's schema (below), whose `required` rules are left to the completeness check (§6.4). Errors are reported under `data`.

3. **Get or create the case:**
   - If path parameter is a valid `case_id`, proceed with existing case
   - If path parameter is a `draft_session_id`, atomically create case and type-specific table (same as §4.1, step 1)

4. Replace that JSONB column on the type-detail table (`cheque_bounce_case.jurisdiction_limitation`).

5. Clear preview cache.

**Section schemas (`CHEQUE_BOUNCE`):** like the evidence schemas, these live in
the case type registry, are served by `GET /case-types/{case_type}`, and are
strict (`"additionalProperties": false`).

`jurisdiction_limitation` (which court can hear the case, and whether the complaint is in time):
```json
{
  "type": "object",
  "required": [
    "cheque_deposited_by_payee", "other_complaints_pending",
    "cause_of_action_date", "complaint_filing_date"
  ],
  "properties": {
    "cheque_deposited_by_payee": { "type": "boolean" },
    "payee_ifsc_code": { "type": "string", "pattern": "^[A-Z]{4}0[A-Z0-9]{6}$" },
    "payee_bank_name": { "type": "string", "pattern": "\\S" },
    "payee_bank_branch": { "type": "string", "pattern": "\\S" },
    "payee_bank_police_station": { "type": "string", "pattern": "\\S" },
    "drawer_bank_police_station": { "type": "string", "pattern": "\\S" },
    "other_complaints_pending": { "type": "boolean" },
    "other_complaints": {
      "type": "array",
      "minItems": 1,
      "items": {
        "type": "object",
        "required": ["court", "case_number"],
        "properties": {
          "court": { "type": "string", "pattern": "\\S" },
          "case_number": { "type": "string", "pattern": "\\S" }
        },
        "additionalProperties": false
      }
    },
    "cause_of_action_date": { "type": "string", "format": "date" },
    "complaint_filing_date": { "type": "string", "format": "date" },
    "condonation_reason": { "type": "string", "pattern": "\\S" }
  },
  "additionalProperties": false,
  "allOf": [
    {
      "if": { "properties": { "cheque_deposited_by_payee": { "const": true } }, "required": ["cheque_deposited_by_payee"] },
      "then": { "required": ["payee_ifsc_code", "payee_bank_name", "payee_bank_branch", "payee_bank_police_station"] }
    },
    {
      "if": { "properties": { "cheque_deposited_by_payee": { "const": false } }, "required": ["cheque_deposited_by_payee"] },
      "then": { "required": ["drawer_bank_police_station"] }
    },
    {
      "if": { "properties": { "other_complaints_pending": { "const": true } }, "required": ["other_complaints_pending"] },
      "then": { "required": ["other_complaints"] }
    }
  ]
}
```
Jurisdiction follows the branch where the cheque was presented and the
complainant holds the account, so the payee's bank details and the police
station of the payee's branch (`payee_bank_police_station`) are required when
the payee deposited the cheque. Otherwise the police station of the drawer's
(accused's) branch, `drawer_bank_police_station`, is required instead.

`other_complaints` lists each other S.138 complaint pending between the same
parties, with its `court` and `case_number` (PRD JUR-7/8), both required. It is
required, with at least one entry, when `other_complaints_pending` is true.

`complaint_filing_date` is the date of filing the complaint as entered on the
form. It is separate from the case's `filed_at`, which the server sets at
submission. It must be on or after `cause_of_action_date`; an earlier date is a
400 with code `E00001` on `data.complaint_filing_date`.

`condonation_reason` is required when `complaint_filing_date` is more than one
calendar month after `cause_of_action_date`: the complaint is then outside the
limitation period (NI Act s.142(b)) and the court must be asked to condone the
delay. One month runs to the same day of the next month, or to that month's last
day when it is shorter (31 January to 28 or 29 February). A filing date within
it needs no reason (one may still be sent). JSON Schema cannot compare or subtract dates, so the schema
served to clients lists these fields but not these two rules; the server
applies them. A filing date before the cause of action is refused on every
save; a missing `condonation_reason`, like other missing required fields, is
reported only by the completeness check (§6.3).

`cause_of_action_date` must be exactly 16 days after the service of the demand
notice: the day after the drawer's 15 days to pay run out (NI Act s.138(c),
PRD JUR-9). A notice served on 25 Oct gives 10 Nov. Service is the notice's
`delivery_date`, or its `return_date` when `is_delivered` is false. With several
notices, the earliest service counts (PRD JUR-11). Any other date, earlier or
later, is reported by the completeness check only, on
`details.jurisdiction_limitation`, since the notices are saved separately from
this section: "cause_of_action_date: The cause of action date must be 16 days
after the service of demand notice #1 on 2024-02-05: 2024-02-21."

Once the section is saved, the server derives `cause_of_action_date` from the
notices and stores it again on every evidence write that can change it. An
evidence write (add, change or remove) whose derived date the section would
refuse is refused with `409 Conflict` and `E07051`, on `evidence_info`, and
nothing is saved. For example, a later delivery date that puts the cause of
action after `complaint_filing_date` is refused: "With this change,
cause_of_action_date would be 2024-03-12: The complaint filing date cannot be
before the cause of action date." In correction, a derived date that makes the
filing late adds the delay fields (`JUR-11`, `JUR-12`) to the scope's
`required`, so the filer can write `condonation_reason` (§7).

`other_complaints_pending` records whether another Section 138 complaint is
pending between the same parties.

`adr_other_prayer` (willingness to settle, other details for the court, and the relief sought):
```json
{
  "type": "object",
  "required": ["adr_preference", "interim_relief", "final_relief"],
  "properties": {
    "adr_preference": { "enum": ["YES", "NO", "MAYBE"] },
    "other_details": { "type": "string" },
    "interim_relief": { "type": "string", "pattern": "\\S" },
    "final_relief": { "type": "string", "pattern": "\\S" }
  },
  "additionalProperties": false
}
```
`adr_preference`, `interim_relief` and `final_relief` are required to file
(asked for by §6.3, not on save), with some visible text: editor output that renders empty (`<p><br></p>`) is refused by the completeness check, and saved as sent. `other_details`, `interim_relief` and `final_relief` hold rich-text editor
output and are stored as sent; they must be sanitized wherever they are
rendered (preview, PDFs).

**Open questions:**
- `payee_bank_police_station` and `drawer_bank_police_station` are free text;
  if police stations become master data they should hold the station's id.
- `complaint_filing_date` is entered by the filer and not compared with
  `filed_at` or with today.

**Why section-based:**
The endpoint doesn't mention "cheque bounce," so a second dispute type (e.g., civil suit) reuses the same endpoint with its own sections.

**GET /cases/{case_id}/details:**
Returns all sections for the case type:
```json
{
  "jurisdiction_limitation": { ... },
  "adr_other_prayer": { ... }
}
```

### 5.4 Affidavit

```
PUT /cases/{case_id_or_draft_session_id}/affidavit
GET /cases/{case_id}/affidavit
```

GET returns `{"case_id", "affidavit"}`; `affidavit` is `null` until it is first
saved.

The sworn affidavit filed with the complaint (its own screen in the filing
flow). It is a column on the case, not a details section. The body replaces
what was stored:

```json
{ "affidavit": "<p>I, the complainant, state on oath ...</p>" }
```

**Response (200 OK):**
```json
{ "case_id": "uuid", "affidavit": "<p>I, the complainant, state on oath ...</p>" }
```

As with the details sections, the first save on a draft session creates the
case; a blank or `null` affidavit is saved as sent (§6.4); a submitted
case is a 409. The text is rich-text editor output, stored as sent and
sanitized wherever it is rendered. It is returned in the preview
(`GET /cases/{id}`, `affidavit`) and required by the completeness check
(§6.3).

### 5.5 Promoted Columns: Open Design Question

Spec 0017 §9.4 notes that `cheque_bounce_case` currently has promoted columns:
- `bank_account_number`
- `cheque_number`
- `return_memo_date`
- `drawee_bank`

Since cheques are now `case_evidence` rows and a case can have multiple cheques, these columns would duplicate data from one of them.

**Options:**

**(a) Drop promoted columns:**
Remove them from `cheque_bounce_case`. Searches on amount/date index into `case_evidence.evidence_info`.

**(b) Keep as derived values:**
Maintain them as values from `CHEQUE` ordinal 1 (or earliest `return_memo_date` across all cheques). The service updates them whenever cheque evidence changes. The client never writes them directly.

**Recommendation:** Start with (a). Add indexes on `case_evidence`:
```sql
CREATE INDEX ON case_evidence ((evidence_info->>'amount')::numeric) WHERE evidence_type = 'CHEQUE';
CREATE INDEX ON case_evidence ((evidence_info->>'cheque_date')::date) WHERE evidence_type = 'CHEQUE';
```

Promote to columns (option b) only if query performance requires it.

## 6. Preview and Validation

![Preview and submit sequence](../docs/sequence-diagrams/0021-case-filing-api/preview-and-submit.svg)

### 6.1 Full Assembled Filing

```
GET /cases/{case_id}
```

**Response (200 OK):**
```json
{
  "case_id": "uuid",
  "case_type": "CHEQUE_BOUNCE",
  "filing_number": "FIL/2024/001234",
  "status": "DRAFT_IN_PROGRESS",
  "filed_at": null,
  "created_at": "2024-03-15T10:30:00Z",
  "updated_at": "2024-03-15T14:22:00Z",
  "participants": [
    {
      "case_participant_id": "uuid",
      "role": "COMPLAINANT",
      "ordinal": 1,
      "name_at_filing": "Rajesh Kumar",
      "mobile_numbers": ["+919876543210"],
      "email_addresses": [],
      "addresses": [{
        "address_id": "uuid",
        "line1": "123 MG Road",
        "city": "Bangalore",
        "pincode": "560001"
      }],
      "permanent_address": null,
      "disability_status": null,
      "institution": null,
      "is_party_in_person": false,
      "is_active": true
    }
  ],
  "representations": [
    {
      "representation_id": "uuid",
      "advocate_id": "uuid",
      "advocate_name": "Adv. Sharma",
      "bar_registration_id": "KA/1234/2015",
      "client_participant_id": "uuid",
      "is_active": true
    }
  ],
  "poa_mandates": [
    {
      "poa_mandate_id": "uuid",
      "poa_participant_id": "uuid",
      "poa_holder_name": "Suresh Patel",
      "represented_participant_id": "uuid",
      "is_active": true
    }
  ],
  "evidence": [
    {
      "case_evidence_id": "uuid",
      "evidence_type": "CHEQUE",
      "ordinal": 1,
      "evidence_info": {
        "cheque_number": "456789",
        "amount": 50000.00,
        "cheque_date": "2024-01-15"
      }
    }
  ],
  "documents": [
    {
      "case_document_id": "uuid",
      "document_type": "BOUNCED_CHEQUE",
      "file_name": "cheque_scan.pdf",
      "file_url": "https://..."
    }
  ],
  "details": {
    "jurisdiction_limitation": { ... },
    "adr_other_prayer": { ... }
  }
}
```

**Data Sources:**
- `cases` and type-detail table joined
- Active `case_participant` rows (where `is_active = true`)
- Active `representation` and `poa_mandate` rows
- Active `case_evidence` rows
- Active `case_document` rows

**Participant data is frozen:**
`name_at_filing` comes from `case_participant`, and the contact lists from the case's `case_contact` rows, **not** `person`. The preview shows the case as it was filed (spec 0017 §3.4). `disability_status` is the person's answer, read from the person: null when not answered, or for an institution with no person.

Each participant (here and in every participant response) carries `mobile_numbers`, `email_addresses` and `addresses` (written out, primary first): the person's on this case, empty for an institution with no person. It also carries `institution`, or null for an individual: the institution's own row, `entity_name`, `entity_type`, `pan`, `cin` and `pan_cin_skip_declared`, plus its own `mobile_numbers`, `email_addresses` and `addresses` **in this case**. The row is read from the shared institution, not frozen, so a reused institution shows the name and type stored when it was first created, which may have been entered by another filer; the case's own name for it stays `entity_name_at_filing`. A type or name left out is filled by the next filer who sends one (§4.1), which clears the cached preview of every filing the institution is on. Its contacts are this case's only. `pan`, `cin` and `pan_cin_skip_declared` are shown for a complainant only (null for an accused, whose form does not ask for them). Its `contact_details_unknown_declared`, the case's declaration that none of the institution's mobile numbers or emails is known (§4.2), is shown for an accused only (null for a complainant).

Each participant also carries `permanent_address`, written out like an address: their stored `PERMANENT_ADDRESS` contact on this case (an individual complainant or POA holder), and null when it is the same as their first address or there is none. Each representation carries the advocate's `bar_registration_id`.

### 6.2 Caching Strategy

The assembled result is cached under `case:{case_id}:preview` with a TTL (e.g., 1 hour).

**Cache Invalidation:**
Every write endpoint (POST/PATCH/DELETE on documents, participants, evidence, details) clears this cache entry. This ensures:
- The preview cannot be stale.
- Repeated opens don't re-query the database.

**Implementation:**
```python
from django.core.cache import cache


def clear_case_preview_cache(case_id):
    cache.delete(f"case:{case_id}:preview")
```

### 6.3 Completeness Validation

```
POST /cases/{case_id}/validate
```

**Response (200 OK when valid):**
```json
{
  "is_valid": true,
  "errors": []
}
```

**Response (200 OK when invalid):**
```json
{
  "is_valid": false,
  "errors": [
    {
      "field": "participants.complainants",
      "message": "At least one active complainant is required"
    },
    {
      "field": "evidence.cheque",
      "message": "At least one cheque evidence is required"
    },
    {
      "field": "documents.BOUNCED_CHEQUE",
      "message": "Document type BOUNCED_CHEQUE is required but not uploaded"
    },
    {
      "field": "participants.3f1c2a9e-7b4d-4e8a-9c61-2d5f8a0b7e14",
      "message": "Complainant #1 has no advocate and is not marked as party-in-person"
    }
  ]
}
```

**Validation Checks:**

1. **Participants:**
   - At least one active complainant (`role = 'COMPLAINANT'`, `is_active = true`)
   - At least one active accused (`role = 'ACCUSED'`, `is_active = true`)
   - Each active complainant, accused and POA holder has a `name_at_filing`.
   - Witnesses are optional. Each active witness has a `name_at_filing` or a `designation_at_filing`; the mobile number is optional.
   - Every institution of an active party has the case's name for it, `entity_name_at_filing` ("Accused #1's institution has no name."). For an institution with no person acting for it, this is reported instead of "has no name".
   - Every active party has an address contact: an individual their own, an institution its own on this case ("Accused #2 has no address.").
   - Every complainant institution has an authorised representative, a person acting for it ("Complainant #1's institution has no authorised representative."). It is reported instead of the representative's details below.
   - Every active complainant person, an institution's authorised representative included, and every active POA holder has a mobile number of their own; an institution's own number does not count ("Complainant #1 has no mobile number.", "POA holder #1 has no mobile number.").
   - Every active complainant person, an institution's authorised representative included, and every active POA holder has an `age_at_filing`, from their date of birth or a stated age ("Complainant #1 has no age.", "POA holder #1 has no age.").
   - An individual complainant's mobile numbers are theirs alone (PRD LIT-3): none is a mobile number of another active complainant, accused or witness, their own or their institution's on this case ("Complainant #1's mobile number is also Accused #2's institution's."), nor of a POA holder acting for that complainant. A POA holder acting only for a co-complainant may share it. Every number is compared by its digits alone, without India's +91 country code or the leading 0 of a domestic number, so an institution's number written as dialled locally and grouped (`098765 43210`) matches the E.164 form (`+919876543210`); this applies to the advocate comparison below too. The same person in another role (a complainant who is also a co-complainant's POA holder) shares it rightly. Two complainants sharing a number are each reported; a complainant sharing one with a witness is reported on the complainant. The accused's, POA holders' and witnesses' numbers are not compared with each other.
   - No mobile number of an individual complainant, accused, POA holder or witness, nor of an accused institution, is that of an advocate actively representing anyone on the case, on either side ("Witness #1: Please do not enter the advocate's number here."; "Accused #2's institution: Please do not enter the advocate's number here.", once per institution). An advocate who is the participant shares it rightly. A complainant institution's numbers, and its authorised representative's, are not compared.
   - No own mobile number of a signatory is one that cannot sign for them (`ROLE-08`, efiling §18; [0015](0015-cdac-esign.md) Access, ES-12). The signatories are an active complainant person (an institution's authorised representative included) and an active POA holder. A party with no account signs from the account of the number entered for them. So none of these numbers may be:
     - the filer's account number (`Case.created_by.mobile_number`), unless the participant's person is the filer's own (`person.user = created_by`, added with `"self": true`): "Complainant #1's mobile number is the filer's. Enter the complainant's own number, or add the filer as this complainant.";
     - the number of an active account whose role is `CLERK`, since a clerk never signs: "POA holder #1's mobile number cannot be used to sign for this party.". The message does not say whose number it is.

     Numbers are compared by digits, as above. The e-sign authorizer and `record_signature` refuse both again at signing (`access.signer_q`), because an account's number or role can change after this check.
   - Every person acting for an institution, a complainant's authorised representative or a person responsible for an accused institution, has an address of their own besides the institution's ("Accused #2 acts for an institution but has no address of their own.").
   - Every accused institution names at least one person responsible for it ("Accused #1's institution names no person responsible.").
   - Every accused person, an individual or a person responsible for an accused institution, has a mobile number or an email of their own, or `contact_details_unknown_declared` ("Accused #1 has no mobile number or email, and their contact details are not declared unknown."). The institution's contacts do not count for them.
   - Every accused institution has a mobile number or an email of its own on this case, or its declaration (§4.2), reported once, on its first participant ("Accused #1's institution has no mobile number or email, and its contact details are not declared unknown."). Its people's contacts, or their declarations, do not count for it (PRD ACC-6/7, ACC-16/17).
   - Every address of an active accused, their institution's included, has a `police_station` ("Accused #1 has an address with no police station."). A witness's address may leave it blank.
   - Every address of an active party (their own, their institution's on this case, and an individual complainant's or POA holder's permanent address) has `line1`, `city`, `state`, `pincode` and `district` ("Complainant #1 has an incomplete address (missing city, pincode).").
   - An individual complainant's or POA holder's permanent address is their first address unless one of its own is stored (§6.4), so it is never missing while they have an address; a stored one that is incomplete is reported ("Complainant #1 has an incomplete permanent address (missing pincode).").
   - A complainant institution's authorised representative has a `designation_at_filing` ("Complainant #2 acts for an institution but has no designation."). A person responsible for an accused institution may have none (PRD ACC-15).
   - Every institution of an active party has an `entity_type` ("Accused #1's institution has no entity type.").
   - A complainant institution has a `pan`, a `cin` or `pan_cin_skip_declared` ("Complainant #1: Enter a PAN or a CIN, or declare that neither is given.").
   - None of these is checked on save (§6.4).

2. **Representation:**
   - Each complainant either:
     - Has an active `representation` row, OR
     - `is_party_in_person = true`
   - A complainant with `is_party_in_person = true` has a `party_in_person_affidavit`.
   - Each complainant with an active `representation` has an active `VAKALATNAMA` linked to them (`case_participant_id`, §3.4). An unlinked vakalatnama counts for no one.

3. **POA Mandates:**
   - Each party represented by an active `poa_mandate` has an active `POA_DOCUMENT` linked to them.
   - Each complainant with `poa_given = true` (PRD LIT-10) has an active `poa_mandate` held by an active POA holder ("Complainant #1 has given a power of attorney but has no POA holder.", on `participants.<id>`), and an active `POA_DOCUMENT` linked to them ("Complainant #1 has given a power of attorney but has no POA document.", on `documents.POA_DOCUMENT`). A complainant with `poa_given` false or not answered is asked for neither.
   - Each active POA holder who holds at least one active `poa_mandate` has an active `IDENTITY_PROOF` linked to them (PRD DCM-10; "POA holder #1 has no identity proof.", once per holder, on `documents.IDENTITY_PROOF`), whatever the complainant's `poa_given` says: a holder added without it, or acting for a complainant institution (which has no `poa_given`), signs too. A holder whose every mandate is revoked acts for no one and is not asked.

4. **Evidence (cheque bounce specific):**
   - At least one `CHEQUE`, one `RETURN_MEMO` and one `LEGAL_DEMAND_NOTICE` evidence row
   - Each cheque, return memo and demand notice has its own scan linked (`case_evidence.case_document_id`), of its scan type: `BOUNCED_CHEQUE`, `RETURN_MEMO`, `LEGAL_DEMAND_NOTICE`. A missing one is reported on the item (`documents.<TYPE>`, e.g. "Cheque #2 has no scan linked."), so these three scan types are not also reported as missing required documents. No two active items share a scan: linking one already in use is refused when saving (`E07035` on `case_document_id`), and a database rule enforces it.
   - Each evidence row has required fields in `evidence_info` (validated against schema §5.2)
   - Date order, which JSON Schema cannot express, so the schemas served to clients omit it. Within one item it is refused on every save, as `E00001` on the later date (`evidence_info.return_date`, `evidence_info.delivery_date`): a return memo's `return_date` is not before its `presentation_date` (CHQ-9 ≥ CHQ-8), and a demand notice's `delivery_date` or `return_date` is not before its `dispatch_date` (LDN-6, LDN-7 ≥ LDN-2). Across items it is checked only here, on `evidence.RETURN_MEMO` and `evidence.LEGAL_DEMAND_NOTICE`, as the other item may not be saved yet: a return memo's `presentation_date` is not before the `cheque_date` of the cheque with the same `ordinal` (CHQ-8 ≥ CHQ-1), and each demand notice has at least one return memo with a `return_date` on or before its `dispatch_date` (LDN-2; not asked while no return memo has a `return_date`, as the memo's own missing date is reported)
   - Each cheque has a return memo of the same `ordinal`, which carries its presentation date, return date, reason (PRD CHQ-8..10) and scan (DCM-2): "Cheque #2 has no return memo.", on `evidence.RETURN_MEMO`. Each return memo has a cheque of the same `ordinal`: "Return memo #3 has no cheque of the same number." These are checked here only, as the other item may not be saved yet. A demand notice is paired with no cheque, and is not otherwise checked against one

5. **Documents:**
   - Every required `document_type` from the checklist exists as an active `case_document`
   - Checklist for `CHEQUE_BOUNCE`, each asked for as its evidence item's own scan (4. above):
     - `BOUNCED_CHEQUE`
     - `RETURN_MEMO`
     - `LEGAL_DEMAND_NOTICE`
   - Each active complainant has an active `IDENTITY_PROOF` linked to them; so does each active POA holder with an active mandate (§6.3, 3).
   - Each active `LEGAL_DEMAND_NOTICE` evidence has an active `PROOF_OF_DISPATCH` linked to it (`case_evidence_id`, PRD DCM-4): "Demand notice #2 has no proof of dispatch.", on `documents.PROOF_OF_DISPATCH`. An unlinked one, or one linked to another notice, does not count.
   - A `PROOF_OF_DELIVERY_OF_DEMAND_NOTICE` is optional (PRD DCM-5), delivered or not.
   - Per-party and per-notice errors are on `documents.<TYPE>`, with a message naming the party or notice, e.g. "Complainant #2 has no identity proof."

6. **Case Details:**
   - `jurisdiction_limitation` and `adr_other_prayer` JSONs pass their schemas (defined per case type)
   - `jurisdiction_limitation` has a `complaint_filing_date` on or after `cause_of_action_date`, and a `condonation_reason` when it is more than one calendar month after (§5.3)
   - `cause_of_action_date` is exactly 16 days after the earliest service of a demand notice: its delivery date, or its return date if undelivered (§5.3)

7. **Affidavit:**
   - The case has an `affidavit` (§5.4); reported on the field `affidavit`.

### 6.4 Saving a Partly Filled Filing

A filer may save any part of the filing with as much of it as they have
filled in: every save checks only that what is sent is well-formed (types,
formats, choice codes, unknown keys, fields that do not apply to the role,
contradictions such as a filing date before the cause of action). Nothing a
filing must have is required on save: a party's name, address or police
station, any field of an address, a complainant institution's authorised
representative's designation, an institution's `entity_type`, a complainant
institution's PAN/CIN, any `required` key of a details section or of
`evidence_info` (and the conditional ones), the condonation reason, the
case affidavit or the party-in-person affidavit. The completeness check
(§6.3) reports each one, and submit-for-signing refuses the case until it
passes.

When a party's `addresses` are replaced, a permanent address of its own (a
stored `PERMANENT_ADDRESS` contact) stays, unless it has become their new
first address, when it is no longer stored. Without one, the permanent
address is the first address, so completing a partly entered address
completes both, and a party saved with no address has their first address
later sent as their permanent one too. Nothing about it is kept on the
person, so no other case changes.

What still has to be sent is what says what is being saved: `case_type`,
`evidence_type`, a witness's `side`, a party's `person`, `self` or
`institution`, the
represented and client participant ids, and at least one field of an address
that is sent (`E00002` on `addresses[0]` for an address with nothing in it).
An address may be partly filled in: its blank fields are stored as `""`
(spec 0020 §7.2), and a pincode that is given must still be valid. An
institution's `entity_name` may be left out too; the completeness check
(§6.3) asks for it.

A form sends an input left empty as `""`, which a save reads as not given
rather than refusing it as blank or malformed:

- In a details section or `evidence_info`, a key of the schema whose value
  is `""` (at any depth) is dropped before the data is checked and stored, so
  the completeness check reports a required one as missing. A key the schema
  does not have is still refused, `""` or not (`E00001`). Whitespace-only text
  is still refused as blank (`E00004`).
- A field of a party, evidence, document or draft body that does not take
  blank text (a date, a number, a choice, an id, `designation`, the
  `*_at_filing` snapshot) reads `""` as `null` when it takes `null`, so on
  PATCH it clears the field; otherwise, when it may be left out, as left out.
  A choice is never stored blank (`person.gender: ""` is `null`). Text fields
  that take blank text (an address field, an affidavit) keep it.
- A `""` entry in `mobile_numbers` or `email_addresses` is left out of the
  list; errors on the others keep the positions as sent.
- What has to be sent still refuses `""`: `evidence_type` is `E00005`, and
  a witness's `side` on create is `E00005` (on PATCH, `""` leaves it
  unchanged).

**When to call:**
Client calls this before attempting to submit for signing. Invalid cases cannot advance to `PENDING_SIGN`.

## 7. Status Transitions

Draft creation sets `status = 'DRAFT_IN_PROGRESS'`. Moving through the lifecycle requires additional endpoints.

**Only drafts can be changed.** Every write by the filing side (§9.6) (uploading, replacing or removing a document, adding, changing or removing evidence or a party, saving a details section) is refused with `409 Conflict` and code `E07001` once the case has left `DRAFT_IN_PROGRESS`, except inside the correction scope of a case sent back (below), so what is signed, paid for and reviewed cannot change underneath it. In `PENDING_SIGN` the filer changes the filing by calling `return-to-draft` first (efiling §4, §18; `LIFE-13`: every signature is cleared); a case filed before (`filed_at` set, re-signing after a correction) returns to `PENDING_CORRECTION` instead and keeps its correction scope (spec 0011 §10.2, `edit_during_resigning`), and a filed case is never a draft again. In `PENDING_PAYMENT` the efiling PRD allows only Delete Draft or Pay. A write never moves the case back to draft by itself. Reads are unaffected.

**Correction.** A case the court sent back (`PENDING_CORRECTION`, spec 0024 #5) also takes writes, but only inside the correction scope stored on it by `services.correction.open_for_correction`. The case type maps each part of the filing to the court's section code (`correction_sections`: evidence type, details section, participant role, documents, advocates, the affidavit) and each value the court flags on its own to its field id (`correction_fields`: `CHEQUE.amount` → `CHQ-3`, indexed by record as `CHQ-3[0]`; `adr_other_prayer.interim_relief` → `PRY-2`; the affidavit, `PUT /cases/{id}/affidavit`, → `PRY-4` in section `AFF`). With `mode = ALL` everything is open. With `mode = MARKED`:

- a value may change when its ref is in `fields` or `required`, or its section is in `sections`; a derived value that makes the filing late adds the delay fields to `required` (§5.3);
- adding or removing an item, changing a party, or changing a value with no field id needs its whole section in `sections`; an item may also be added when one of its own values is in `fields` (a return memo the court flagged as missing, `CHQ-8[0]`);
- a document may be replaced (§3.3a) when it is in `documents` or the documents section is open.

Anything else is refused with `409 Conflict` and `E07029`, on the request field outside the scope (`evidence_info.cheque_number`, `data.other_complaints_pending`). A write that changes nothing passes. Each accepted write marks the scope `changed` and, in the write's transaction, sends `signals.case_field_changed(case_id, field_ref, section, old, new, actor)` once per changed value (`field_ref` is null for a change with no field id) or `signals.case_document_replaced(case_id, old_document_id, new_document_id, actor)`; scrutiny records the filer's answers from them. Once the case returns to `PENDING_SIGN` it is read-only again. Every successful write also sets the case's `updated_at` (and `updated_by`), which listings show and the concurrent-modification check (§10.4) relies on.

**Error codes** (domain `07`, spec 0000 §9). Errors use the standard body; besides the common codes, the case filing endpoints return:

| Code | Status | When |
| --- | --- | --- |
| `E07001` | 409 | The case has been filed, so it can no longer be changed (outside a correction). |
| `E07002` | 400 | A document type, evidence type or details section this case's type does not accept (`field` names which). |
| `E07003` | 400 | `case_document_id` is not an active document of the same case. |
| `E07004` | 409 | The case is not in the status this step starts from (§7, §8). |
| `E07005` | 400 | Submit for signing, or a correction returned to signing (§7): the filing is incomplete. One error per gap, on its part of the filing (`participants.accused`, `documents.VAKALATNAMA` …), as `POST /validate` lists them (§6.3). |
| `E07006` | 400 | Submit for payment: a signer has not signed. One error per signer, on `participants.<id>`. |
| `E07007` | 409 | The participant has already signed (§8). |
| `E07008` | 400 | Only complainants and POA holders sign the filing (§8). |
| `E07009` | 400 | The document is not an e-signed copy of this case's filing (§8). |
| `E07010` | 400 | A referenced participant is not an active participant of this case. |
| `E07011` | 400 | A party is listed more than once. |
| `E07012` | 400 | Only a complainant or an accused may be an institution. |
| `E07013` | 400 | The person or institution already holds this role on the case. |
| `E07014` | 400 | The person or institution would be both a complainant and an accused, or the advocate would represent both. |
| `E07015` | — | Retired (a witness was called by a party, now by a side). Never reused. |
| `E07016` | 400 | The participant does not have the role this needs (a complainant or an accused; a witness; a POA holder). |
| `E07017` | — | Retired ("already a witness called by this party"), replaced by `E07033`. Never reused. |
| `E07018` | 400 | A party cannot act for themselves (a POA holder for themselves, an advocate for themselves). |
| `E07019` | 400 | The filer cannot name themselves as accused. |
| `E07020` | 400 | The POA holder or advocate already acts for this party. |
| `E07021` | 400 | The advocate is not approved. |
| `E07022` | 400 | A party appearing in person cannot have an advocate (nor be marked in person while they have one). |
| `E07023` | 400 | The field does not apply to this participant (witness fields on another role, `is_party_in_person` on a witness or POA holder, `poa_given` on anyone but an individual complainant, a designation on a non-witness without an institution). |
| `E07024` | 400 | The field is not accepted by this endpoint, or cannot be changed. |
| `E07025` | 400 | Both `person` and `"self": true` were sent. |
| `E07026` | 400 | The signed document is already recorded for another participant (§8). |
| `E07027` | 400 | The e-sign transaction's signer is not the participant's user account (§8). |
| `E07028` | 400 | The e-signature was completed before the case last entered `PENDING_SIGN` (§8). |
| `E07029` | 409 | The case is in correction and this write is outside the scope the court opened (§7). `field` names the part of the request outside it. |
| `E07051` | 409 | An evidence write would make a derived detail break the section's rules, such as a cause of action after the complaint filing date (§5.3). Nothing is saved. |
| `E07030` | 400 | A document's type does not fit what it is linked to: an evidence scan of another type (a proof of dispatch as a cheque's scan), or a document linked to evidence of the wrong type (§3, §5). |
| `E07031` | 400 | This document type cannot be linked there (a cheque scan to a participant or to evidence: a scan is linked from its evidence; an "other document" to evidence). |
| `E07032` | 400 | The linked evidence is not an active evidence item of this case. |
| `E07033` | 400 | The person is already a witness for this side. |
| `E07034` | 400 | A mobile number, email or address is given more than once in one list (spec 0020 §4.6). |
| `E07035` | 400 | The document is already the scan of another active evidence item; each item has its own (spec 0020 §11.4). |
| `E07040` | 503 | The state's filing fee rules are missing, inactive or broken, so the bill cannot be drawn (§8.1). The case does not move on unpaid. |
| `E07041` | 409 | Upfront process payment is not offered in this state (payment-logic.md `PMT-06`). |
| `E07042` | 400 | An upfront process choice cannot be billed: rounds outside the state's range, a process type not offered, an address that is not the accused's, or none selected (`PAY-10`, `PAY-12`). On the request field (`processes[0].rounds`), or as `E07005` on `upfront_processes.<case_participant_id>.<PROCESS_TYPE>` in the completeness check. |
| `E07043` | 409 | Submit for scrutiny: the filing bill is not paid yet (§8.1). |
| `E07052` | 403 | `POST /cases` from an employee account: it may not start a filing (§13.3, §13.4 CS-6). An employee files their own case from a citizen account. |
| `E07053` | 403 | The caller may read the case but is not on its filing side: a write, a filing step, signing, deleting the filing, or the corrections and scrutiny timeline (§9.6, spec 0040 A-2). Anyone who may not read the case gets `404 E00105`. |

A details section or `evidence_info` that breaks its schema is reported with common codes (`E00004` blank text, `E00012` wrong type, `E00005` value not allowed, `E00001` otherwise), each on the path to the offending value, such as `evidence_info.cheque_number`. A missing key is not an error on save (§6.4); the completeness check reports it.

```
POST /cases/{case_id}/submit-for-signing
POST /cases/{case_id}/submit-for-payment
POST /cases/{case_id}/submit-for-scrutiny
```

**Implementation Options:**

**(a) Dedicated endpoints in this service:**
Each transition validates preconditions and updates `cases.status`:
- `submit-for-signing`: Requires validation to pass (§6.3)
- `submit-for-payment`: Requires all participants to have `has_signed = true`
- `submit-for-scrutiny`: Requires payment confirmation
- `return_to_signing(case)` (a service, not an endpoint; scrutiny calls it when the filer submits a correction, spec 0024 #5.3): requires `PENDING_CORRECTION` (`E07004` otherwise) and validation to pass again (§6.3, `E07005`), since correction can remove parties, evidence and documents; then moves the case to `PENDING_SIGN` with every signature cleared (§8)

**(b) Delegate to workflow service:**
Call the existing workflow service (spec 0011) with a transition event. The workflow service owns status changes and enforces state machine rules.

**Recommendation:** Start with (a) for simplicity. The status values and transitions are well-defined (spec 0017 §7.3), so reimplementing them here is low risk. Migrate to (b) if other case types introduce complex branching or approval chains.

## 8. Signing

After submission for signing, parties e-sign the case:

```
POST /cases/{case_id}/participants/{case_participant_id}/sign
```

**Request Body:**
```json
{
  "signature_document_id": "uuid-from-esign-service"
}
```

**Response (200 OK):**
```json
{
  "case_participant_id": "uuid",
  "has_signed": true,
  "signed_at": "2024-03-16T10:00:00Z",
  "signature_document_id": "uuid"
}
```

**Implementation:**
Integration with eSign service (spec 0015) is assumed to happen before this call; this endpoint records the outcome. `signature_document_id` is the signed filing the e-sign service stored (`esign_transaction.signed_file_id`). It is accepted only when a `SUCCESS` e-sign transaction produced it for this case's filing (`entity_type = CASE_FILING`, `entity_id = case_id`); otherwise `400`.

The call sets `case_participant.has_signed = true` and stores the file as `case_participant.signature_document_id` (spec 0020 §4), so each signed copy stays linked to the participant who signed it. When it was signed is recorded on that e-sign transaction (`completed_at`), not repeated here; the response's `signed_at` is read from it.

Only complainants and POA holders sign; the accused and witnesses never do, so signing one of them is `400` (`E07008`). Signing is accepted only while the case is `PENDING_SIGN` (`409`, `E07004` otherwise), and once per participant each time the case is sent for signing (`409`, `E07007`). A document no matching e-sign transaction produced is `400` (`E07009`).

One e-signed document stands for one signer, so a matching transaction is still refused when:

- the document is already recorded as another participant's `signature_document_id` (`400`, `E07026`);
- the participant's person has a user account and the transaction's `signer` is a different user (`400`, `E07027`); a person without an account is not matched;
- the transaction's `completed_at` is before the case last entered `PENDING_SIGN` (`400`, `E07028`), so a signature of an earlier draft is never accepted.

A corrected case returns to `PENDING_SIGN` through `return_to_signing` (§7), which clears every signature in the same transaction (`has_signed = false`, `signature_document_id = null`; spec 0024 `LIFE-13`, `SIG-07`). Every signer then signs the corrected filing again, and `E07028` refuses an e-signature completed before that return. Clearing signatures is owned here, not by scrutiny: a case is never back in `PENDING_SIGN` with an earlier signature still counted. The earlier e-sign transactions are kept.

**Who signs: the round's slots (spec 0041 #3, D9).** Who must sign is a list of
*slots*, worked out by `signing.required_signatories(case)` and stored on the
round's signing package when it is built (`package.signatories`). The complaint
PDF's signature blocks, the e-sign authorizer, the fully-signed check, the case
list's signature counts and the Sign tasks all read `slots_of(package)`, so
they cannot disagree.

- Each active complainant has a slot, **except a complainant who gave a PoA**:
  their active PoA holder signs in their place (`SIG-03` "or their
  PoA-holder", `OTH-3`). The complainant keeps everything else on the filing
  side — they read, edit and pay.
- A PoA holder is one slot even when acting for several complainants,
  labelled with each ("PoA holder for Complainant 1, 2"). A PoA holder who
  acts for no active complainant signs for no one and has no slot.
- Slots are ordered complainants first, then PoA holders, each by ordinal.
- A participant without a slot is refused as `400 E07008`, as the accused is.
- Advocate slots (`SIG-03` "and one advocate for each complainant", D11) are
  added by advocate signing (#471, spec 0044); until then only participant
  slots exist and no advocate signature is waited for.

When every participant slot of the round has `has_signed = true`, the case can advance to `PENDING_PAYMENT`.

### 8.1 Payment (efiling §19, payment-logic.md)

The **last signature** moves the case to `PENDING_PAYMENT` and raises the filing
bill as one `apps.payments` demand (spec 0017, `reference_type = CASE_FILING`,
`reference_id = case_id`). The bill is paid through `apps.payments`
(`POST /payments/demands/{demand_id}/payments/`); when the demand is fully paid,
its `payment_completed` signal moves the case to `UNDER_SCRUTINY` and sets
`filed_at`. Nothing due raises no demand and goes straight to scrutiny.
`submit-for-payment` raises the bill if it is not yet raised (never twice), and
`submit-for-scrutiny` files a paid case for a client that saw the payment first;
it is refused while the bill is unpaid (`E07043`). The case stores the demand id
(`FilingDemand`) and acts only on that demand. The demand is raised with no
actor, so it cannot be cancelled over REST; any participant may pay it.

**Deleting a filing before payment** (`LIFE-14`): `DELETE /cases/{id}/`
cancels the case's open `CASE_FILING` demand first (`fees.cancel_open_bill`),
so it can no longer be paid, and marks its `FilingDemand` `CANCELLED`. A bill
with anything paid on it is not cancelled (`409 E06021`), and the case is then
not deleted.

**What is charged** is per-state configuration (`PMT-01`): two business rules
(spec 0019) seeded from `data/seed/<state>/payments/` into that state's
deployment, under the same codes everywhere:

- `FILING_UPFRONT_PROCESSES`: whether upfront process payment is offered
  (`PMT-05`), and per process type the rounds payable upfront and the default
  (`PMT-08`, `PAY-10`, `PAY-11`), which may depend on the case (Kerala's notice
  on delay condonation). On in Kerala only (payment-logic v2.13 §3.1); off in
  Gujarat (`PMT-14`) and Punjab & Haryana (`PMT-09`).
- `FILING_FEES`: the bill's lines from the case's facts: distinct advocates of
  the complainants (a party in person never counts, `PMT-02`), advocates per
  complainant (for the caps), the sum of the cheque amounts (the complaint-fee
  slab), whether delay condonation applies against today (`REF-04`), the number
  of affidavits, and the upfront process rounds and addresses per accused.

`apps.cases.services.fee_rules` checks both sides against its contract on every
evaluation, as scrutiny does for its CHECKS rule. A rule that cannot be read
refuses the payment step (`E07040`); the signature that triggered it stands, and
the case waits in `PENDING_PAYMENT`.

**Upfront process payment** (efiling §19.2) is chosen per accused and process
type: `rounds` within the state's range and `address_ids`, the accused's own
addresses. A process type the filer has not chosen is billed at the state's
default, at every address of the accused. Each line states rate x addresses x
rounds (`PAY-13`). The lines are `PROCESS_COURT_FEE` demand items, so once paid
they are the case's process court fee pool (`PMT-04`, `FEE-04`), read with
`apps.payments.selectors.paid_total`. Drawing on the pool when the court issues
a process is the processes module's ([`0028`](0028-warrant-and-summons.md) #6.1).

The upfront **channel fee** (`PMT-10`, `PMT-11`, efiling `PAY-15`) is not
modelled: none is collected at launch (`PMT-13`, `PAY-14`), and its rounds,
defaults and fee service are not known (payment-logic `Q-11`). When it comes it
needs its own range per process type in `FILING_UPFRONT_PROCESSES`, its own
choice per accused, and `EPOST_FEE` lines.

**Resubmission** (`LIFE-12`): after a correction the bill is drawn again and
what was already paid on the case's filing bills is netted off, account by
account. A line's account is its `account_head`, or its charge type where it has
none. Money paid into one account is never set against another's: an account
that now gets more is billed its full increase, even where another account now
gets less. Process court fee lines share one account, so what was paid on them
works as the case's pool (`PMT-04`). An increase is raised as a new demand for
the balance; no account getting more skips payment. Nothing is refunded.

This reads `LIFE-12`'s "increased" **per account**, not on the bill's total, on
purpose: each fee goes to a different head of account (welfare funds, court fee,
stipend stamp), and an account paid too little is not made good by another paid
too much. So the same or a lower total can still collect a balance. For
example, first paid Advocate Welfare Fund ₹100 + Court Fee ₹150 (₹250); after
correction ₹150 + ₹100 (still ₹250): ₹50 is collected for the welfare fund, and
the court fee's ₹50 surplus is not moved to it. Any surplus waits for the
refund note (`LIFE-12`); it is never set against another account.

```
GET /cases/{case_id}/fees
```

```json
{
  "case_id": "uuid",
  "case_status": "PENDING_PAYMENT",
  "currency": "INR",
  "lines": [
    { "charge_type": "COMPLAINT_FEE", "description": "Complaint Fee — cheques totalling ₹50000",
      "quantity": "1.00", "unit_amount": "250.00", "amount": "250.00",
      "quantity_breakdown": {}, "account_head": "" },
    { "charge_type": "PROCESS_COURT_FEE", "description": "Summons — Accused #1 (Suresh Patel)",
      "quantity": "2.00", "unit_amount": "2.00", "amount": "4.00",
      "quantity_breakdown": { "addresses": 2, "rounds": 1 }, "account_head": "" }
  ],
  "total_amount": "254.00",
  "already_paid": "0.00",
  "amount_due": "254.00",
  "problems": [],
  "demand": { "demand_id": "uuid", "demand_number": "DMD-2026-000001", "status": "RAISED",
              "total_amount": "254.00", "paid_amount": "0.00", "due_amount": "254.00" }
}
```

```
PUT /cases/{case_id}/upfront-processes
{ "processes": [ { "case_participant_id": "uuid", "process_type": "SUMMONS",
                   "rounds": 2, "address_ids": ["uuid", "uuid"] } ] }
```

Returns the same body as `GET`: `offered`, the `process_types` with their
rounds, and each accused with their addresses and processes (`is_default` until
chosen).

### 8.2 Signing options

`POST /cases/{case_id}/submit-for-signing` takes an optional body
`{"signing_option": "DIGITAL" | "PHYSICAL"}` (`DIGITAL` when left out), stored as
`case.signing_option` and returned on every case response and on the signing
package (`signing_option`). Every party signs the same way (efiling `SIG-04`):

* **`DIGITAL`**: Aadhaar e-sign or DSC through `apps.esign`, recorded per
  signer with `POST /cases/{id}/participants/{pid}/sign` (§8). DSC is not
  offered until the registered-DSC binding is on ([0015](0015-cdac-esign.md)
  Access, "Own certificate"; [0038](0038-dsc-esign.md) #18.1).
* **`PHYSICAL`**: the printed complaint PDF is signed on paper:
  1. `POST /cases/{id}/complaint-pdf/` prepares the copy to sign; `GET` downloads it.
  2. `POST /cases/{id}/complaint-pdf/physical-upload/` (multipart: `file` PDF,
     `reason`, `reason_note`) stores the signed scan as the package's current file
     and sends every signatory a one-time code by SMS (template
     `CASE_FILING_MOBILE_VERIFICATION_OTP_SMS`) to the mobile number entered for
     them on the case, with a link of their own
     `{FRONTEND_URL}/cases/{id}/physical-sign?token={token}`. `token` is the
     signatory's `case_participant_id` signed for this case (Django `Signer`,
     salt bound to the case id), so the confirm page knows who is confirming
     without a login and an id cannot be guessed or moved to another case.
     `reason` is why digital signing was not used (`SIG-10`): `OTP_NOT_RECEIVED`,
     `DSC_NOT_WORKING`, `OTHER_PARTY_CANNOT_SIGN`, `SERVICE_NOT_RESPONDING`, or
     `OTHER` with `reason_note`. Uploading again replaces the copy, revokes
     every code sent for the earlier copy, and every confirmation starts over.
     Codes are sent after the upload commits; a failed send is logged and never
     undoes the upload (the signatory asks again with `send-otp`). Each code
     is bound to the case and the uploaded copy (OTP scope `{case_id}:{file_id}`):
     one number can sign on several cases, and a code sent for one case, or for
     a replaced copy, confirms nothing else. Signatories
     sharing a mobile number get one code, and confirming with it confirms all
     of them.
  3. Each signatory confirms on their own device, without logging in (the code
     proves the number, `SIG-05`): `POST /cases/{id}/physical-sign/confirm/`
     `{"token", "otp"}`. A new code:
     `POST /cases/{id}/physical-sign/send-otp/` `{"token"}`.
  3a. **A signatory with no link** (their SMS never arrived: wrong number, gateway
     failure, or skipped inside the number's 30-second resend window at upload)
     cannot ask with `send-otp`. The filing side resends it:
     `POST /cases/{id}/physical-sign/resend/` `{"case_participant_id"}` → `202`.
     * **Who to resend to.** The frontend takes the id from the signing
       package's `signatories[]`, the same rows as the eSign screen. Each row's
       `confirmed` says whether that signatory has confirmed (null on a digital
       case); a row with `confirmed: false` can be resent to.
     * **What is sent.** That signatory's own link and a fresh code for the
       current copy, to the number entered for them (the same SMS as at upload).
     * **What is not changed.** The copy, other signatories and confirmations
       already made stay as they are; no new upload is needed.
     * **Nothing in the response.** It never holds the token or the code, so
       the signatory still confirms on their own device (`SIG-05`).
     * **Refusals.**
       * `409 E07047`: that signatory has already confirmed.
       * `409 E07050`: that signatory has no mobile number on the case, so
         nothing can be sent (the number is corrected through
         `return-to-draft`).
       * `429 E01005`: inside the number's resend window (with `Retry-After`).
       * `400 E07046` on `case_participant_id`: not a signatory.
       * `409 E07044` / `E07045` / `E07004`: as for `send-otp`.
       * `404`: off the filing side.
  4. When the last signatory confirms, every signatory counts as signed and the
     case moves to `PENDING_PAYMENT` in the same transaction, through the same
     entry to payment as the last digital signature (`filing.enter_payment`).

The digital steps refuse a physical case, and the physical steps a digital one
(`409 E07044`).

**Switching option mid-round.** A case in `PENDING_SIGN` may switch from
`DIGITAL` to `PHYSICAL` with `POST /cases/{id}/signing-option/physical/`, only
while nobody has signed digitally: upload is the fallback when digital signing has
not worked (`SIG-01/02`), and every party signs the same way. Once anyone has
signed, or while a digital signature is in progress (`409 E07039`, as
`return-to-draft`), the case returns to draft (`return-to-draft`) and is
submitted again with the new option. `return-to-draft` and a correction's return to signing clear
the option, so each round chooses again (`SIG-07`).

| Code | Status | When |
| --- | --- | --- |
| `E07044` | 409 | The step does not apply to the case's signing option, or a switch to physical after someone signed |
| `E07045` | 409 | A confirmation before the signed copy was uploaded |
| `E07046` | 400 | The code is wrong or expired (or sent for an earlier upload), or the link token is invalid / not a signatory's |
| `E07047` | 409 | The signatory has already confirmed this copy |
| `E07050` | 409 | Resend to a signatory with no mobile number on the case: nothing can be sent |

## 9. Design Decisions and Open Questions

### 9.1 Lazy Case Creation Pattern

**Decision:**
Case records (`cases` table and type-specific detail table) are created only when the user saves their first piece of substantive data, not when they click "start filing."

**Rationale:**
- **Reduces database clutter:** Users may click "start filing" and then abandon the process without entering any data. Creating database entries immediately would leave orphaned draft records with no content.
- **User experience:** Users often need time to gather documents and information. They may start the process on one device and resume on another, or may pause for hours or days before continuing.
- **Atomicity:** The first data entry and case creation happen in a single transaction, ensuring every case in the database has at least one piece of data.

**Implementation:**
1. `POST /cases` creates a `draft_session_id` stored in Redis/cache with metadata (case_type, created_by, timestamp).
2. First data-entry endpoint (documents, participants, evidence, details) checks if path parameter is:
   - A `case_id` (exists in database) → proceed normally
   - A `draft_session_id` (exists in cache) → atomically create case + detail table, then proceed with data entry
3. Client stores the returned `case_id` and uses it for all subsequent operations.

**Tradeoffs:**
- **Pro:** Cleaner database, fewer abandoned drafts
- **Pro:** Better reflects user intent (case starts when they commit to it)
- **Con:** Slightly more complex endpoint logic (ID resolution at each entry point)
- **Con:** Draft sessions in cache can be lost if cache expires (24hr TTL is acceptable given user can restart)

**Alternative considered:** Create case immediately on `POST /cases`
- Simpler endpoint logic
- But creates many orphaned drafts for abandoned filings
- Rejected in favor of lazy creation

### 9.2 Per-Role Endpoints vs. Single Participant Endpoint

This spec uses **per-role endpoints**:
- `POST /cases/{id}/complainants`
- `POST /cases/{id}/accused`
- `POST /cases/{id}/witnesses`

**Alternative:** Single endpoint with `role` in body:
```
POST /cases/{id}/participants
{
  "role": "COMPLAINANT",
  "person": { ... }
}
```

**Tradeoffs:**

| Aspect | Per-Role | Single Endpoint |
|--------|----------|-----------------|
| Frontend clarity | Clear resource paths, easy to route | Requires body inspection |
| Schema validation | Tighter per-role schemas (witness has `side`, complainant does not) | Must validate role-specific fields dynamically |
| Future extensibility | New roles = new endpoints | New roles = extend enum, no new routes |
| Spec 0017 alignment | Follows "no new X per case type" principle partially | Fully aligned with table design |

**Recommendation:** Per-role endpoints for MVP. The frontend benefits outweigh the routing overhead. Consolidate to single endpoint if the route proliferation becomes unmanageable.

### 9.3 Fixing ASSERTED Person Records

When the filer corrects a typo in an accused's name, only `case_participant.name_at_filing` changes. The `person` row keeps the typo at `verification_level = ASSERTED`.

**Is this a problem?**
No. Spec 0017 §2.5 says:
> The rule: match and reuse only when identity is proven; otherwise create a new row. Never update a person row to make a case record correct.

The `person` row is fixed when the accused registers and claims it themselves.

### 9.4 Handling Multiple Cheques

When a case has 3 cheques, does the client:
- (a) Call `POST /cases/{id}/evidence` three times, or
- (b) Send an array of cheques in one call?

**Recommendation:** (a) — three separate calls. This keeps the endpoint simple and aligns with PATCH (which updates one evidence row). Batch creation can be added later if performance requires it.

### 9.5 Address Auto-Fill Failure

_Resolved: pincodes are pre-filled from the locations table (spec 0007), so there is no external service to be unavailable. Kept for history._

If the India Post Pincode API is unavailable, should the call:
- (a) Fail with 503 Service Unavailable, or
- (b) Proceed with `district` and `state` left as client-provided values?

**Recommendation:** (b). Auto-fill is a convenience, not a hard dependency. Log the failure, proceed with user input, and validate format only (§10.2).

### 9.6 Preview Permission Model

Who can call `GET /cases/{case_id}`, and the filing's other reads (details,
documents, evidence, affidavit, participants, representations, POA mandates,
complaint PDF)?
- The creator (`created_by`)
- Live participants on the filing side: complainants, and PoA holders with a
  live mandate for a complainant (`case_participant.person_id → person.user_id`)
- Live advocates of a complainant (`representation.advocate → advocate_profile.user_id`)
- A live complainant, or a PoA holder acting for one, whose person has no
  account yet, from the account whose mobile number is their primary mobile
  on the case (`access.signer_q`, efiling §18: each party logs in with the
  number entered for them), from the first draft. They are on the filing side
  (below).
- Once the case is `REGISTERED`: every party on either side, a live
  complainant or accused who is the user, a PoA holder acting for one of them,
  and a live advocate of any party (`access.case_ids_visible_to`, which
  `cases.selectors` re-exports for hearings and orders).
  Registration is the cut-off for joining (`JOIN-08a`) and case viewing
  starts there (View Case §1); an accused who joins then has immediate access
  (`JOIN-28`), and the case and its documents are open to every associated
  party (View Case `ASM-02`, `DET-12`). Witnesses are not parties.
- Court staff of the case, by court role (spec 0029 #10.3, `RLE-06`): once
  the case has entered scrutiny at an establishment (`case.establishment_id`,
  set when its first scrutiny round opens), anyone allowed an establishment
  action there, through scrutiny and registration (registration happens at
  the establishment, scrutiny PRD `SCR-07`); once the case is `REGISTERED`,
  the staff on the list of the courtroom the Scrutiny officer chose.
  A case not yet submitted for scrutiny has no court reader. The Django
  permission `cases.view_case` grants nothing here (`RLE-08`).

**Live relationships** (spec 0040 A-4, efiling §3: "when someone is removed
from a case, they lose access to it"). A participant counts while `is_active`
and its `end_date` is empty or still to come. A representation counts while
`is_active`, its `to_date` is empty or still to come, and its client is a live
participant. A PoA holder counts only while a live mandate (`is_active`, not
revoked, for a live party) gives them someone to act for, and is on that
party's side (0040 #3, `ROLE-04`): a holder for the accused is on the accused
side, and one acting for no one is on neither. Removal through the API ends
all of these at once; the dates also cover rows changed in the admin or
imported.

**Who can change the filing.** Every write, and every step that moves the
case on (validate, submit-for-signing, signing, submit-for-payment,
submit-for-scrutiny, return to draft, correction), is open to the **filing
side**, whoever created the case (efiling `ROLE-06`, `ROLE-07`): the creator,
a live complainant who is the user, a PoA holder acting for a complainant who
is the user, and a live advocate of a complainant (`access.filing_side`). A
complainant or PoA holder whose person has no account yet is the user whose
mobile number is their primary mobile on the case (`access.signer_q`, efiling
§18), until they claim their person
record; an OTP login binds nothing (spec 0041 #7, D7). Writes also need the case to be editable (§7). The accused,
their advocates, witnesses and court staff never change it: reading a case
grants no write. A draft session, before its first save creates the case, is
its creator's alone. A clerk acts through the advocate they work for
(`ROLE-02`) once clerks are linked to advocates; until then a clerk has no
access to anyone else's case, but may start a filing and is then its filer
(efiling `ROLE-07`; a clerk's account is also their Litigant profile,
navigation `NAV-10`). An employee account may not start a filing
(`403 E07052`, §13.3).

**Deleting a filing** (`LIFE-14`): `DELETE /cases/{id}/` returns `204`. Only its
creator (`403 E07049` for the rest of the filing side), and only while it is
`DRAFT_IN_PROGRESS`, `PENDING_SIGN` or `PENDING_PAYMENT` and has never been
filed (`409 E07004`): a case back in signing after a correction was paid for
already. Refused while a signature is being made (`409 E07039`). A case pending
payment has its open bill cancelled first (§8.1). The case becomes `DELETED`:
the row is kept for its bills, payments and history, but no one finds it again
(`404`), and it is not listed.

Before registration, the accused and their advocates do not see the case. The
accused is entered by the filer as an asserted person and can register and
claim that record (spec 0020 scenario 2) while the case is still with the
complainant's side: being drafted, under scrutiny, or sent back for
correction, when the filer is changing it. Until registered, the filing is
the filing side's and its court staff's alone. The corrections asked for and
the scrutiny timeline (spec 0024 §8.4) stay the filing side's and the court's
even after registration. Witnesses never read the filing here. Anyone who may
not read the case gets `404 E00105`, so its existence is not disclosed. Someone
who reads it but may not do what they asked (the accused side once registered,
court staff) gets `403 E07053` (spec 0040 A-1, A-2).

Implemented in `apps.cases.access`, the one place that decides who is on a
case (0040 A-8): `require_case_editor` (the filing side, plus `ensure_editable`
for writes), `require_case_viewer` (the filing side; else, once registered,
`case_ids_visible_to`; else `is_court_reader` through
`apps.organizations.selectors`) and `require_filing_reader` (the filing side
or `is_court_reader`, never other parties; scrutiny's corrections and
history). The live filters (`live_participant_q`, `live_representation_q`,
`live_mandate_q`), `filing_side_participant_q`, `signer_q`,
`case_ids_visible_to`, `filing_side_case_ids`, `visible_case_ids`, `may_file`
and the e-sign authorizer `can_sign_case_filing` live there too. The filing
side:
```python
Q(created_by=user)
| Q(pk__in=live complainants, and PoA holders acting for one, matched by signer_q(user))
| Q(pk__in=live representations by the user of a live complainant)
```

## 10. Validation and Error Handling

Every error uses the standard body of spec 0000 §9.1: an `errors` array of
`{code, message, field}` items plus `meta`. The case filing codes (domain `07`)
are listed in §7.

A party write naming no one is `E00002` (required) on that field. A missing
address, police station or designation is not an error on save (§6.4); the
completeness check reports it. Format errors (a
phone number, a PAN, a pincode) keep the common field codes.

Request bodies are JSON (`application/json`), except a document upload, which
is multipart because it carries the file. Any other body is refused with
`415`: a form body reads a boolean that was left out as false (or null), so a
PATCH would change fields it never sent.

### 10.1 Document Type Validation

Unknown `document_type` values are rejected with 400; a type the case's type
does not accept is `E07002`:

```json
{
  "errors": [
    {
      "code": "E07002",
      "message": "'AFFIDAVIT' is not accepted for CHEQUE_BOUNCE cases. Must be one of: BOUNCED_CHEQUE, ...",
      "field": "document_type"
    }
  ],
  "meta": {"timestamp": "...", "app_version": "...", "spec_version": "1.0"}
}
```

### 10.2 Address Validation

Pincode format is enforced (6 digits, not starting with 0):

```python
import re


def validate_pincode(pincode):
    if not re.match(r"^[1-9][0-9]{5}$", pincode):
        raise ValidationError("Pincode must be 6 digits and not start with 0")
```

### 10.3 Evidence Info Schema Validation

Use JSON Schema validation:

```python
from jsonschema import validate, ValidationError as JSONSchemaError

EVIDENCE_SCHEMAS = {
    "CHEQUE": {...},  # from §5.2
    "RETURN_MEMO": {...},
}


def validate_evidence_info(evidence_type, evidence_info):
    schema = EVIDENCE_SCHEMAS.get(evidence_type)
    if not schema:
        raise ValidationError(f"Unknown evidence_type: {evidence_type}")
    try:
        validate(instance=evidence_info, schema=schema)
    except JSONSchemaError as e:
        raise ValidationError(f"Invalid evidence_info: {e.message}")
```

### 10.4 Concurrent Modification

Use optimistic locking on `cases.updated_at`:

```
PATCH /cases/{case_id}/case-participants/{participant_id}
If-Unmodified-Since: Wed, 15 Mar 2024 12:00:00 GMT
```

If the case was modified after that timestamp, return:
```
412 Precondition Failed
{
  "error": "ConcurrentModificationError",
  "detail": "The case was modified by another user. Refresh and try again."
}
```

## 11. Performance Considerations

### 11.1 Eager Loading

The preview endpoint (`GET /cases/{id}`) joins across many tables. Use `select_related` and `prefetch_related`:

```python
case = (
    Case.objects.select_related("cheque_bounce_case")
    .prefetch_related(
        Prefetch("case_participant_set", queryset=CaseParticipant.objects.filter(is_active=True)),
        "representation_set__advocate",
        "poa_mandate_set",
        "case_evidence_set",
        "case_document_set__document",
    )
    .get(pk=case_id)
)
```

### 11.2 Pagination for Evidence and Documents

Evidence and document lists use the project's default page-number pagination
(spec 0000 §11), the same as `GET /cases`: 20 items per page, selected with
`page`:

```
GET /cases/{id}/evidence?evidence_type=CHEQUE&page=1
GET /cases/{id}/case-documents?page=2
```

But the full preview (`GET /cases/{id}`) returns everything — it's cached and intended for one-time assembly.

### 11.3 Database Indexes

Create indexes to support query patterns:

```sql
-- Joining evidence to cases
CREATE INDEX ON case_evidence (case_id, evidence_type, is_active);

-- Joining participants to cases
CREATE INDEX ON case_participant (case_id, role, is_active);

-- Finding a user's cases
CREATE INDEX ON cases (created_by, status);

-- Joining representations
CREATE INDEX ON representation (case_id, is_active);
CREATE INDEX ON representation (advocate_id, is_active);
```

## 12. Testing Scenarios

### 12.1 Happy Path

1. User creates draft: `POST /cases` with `case_type=CHEQUE_BOUNCE`
2. Uploads cheque scan: `POST /cases/{id}/case-documents` with `document_type=BOUNCED_CHEQUE`
3. Adds complainant: `POST /cases/{id}/complainants`
4. Adds accused: `POST /cases/{id}/accused`
5. Adds evidence: `POST /cases/{id}/evidence` with `evidence_type=CHEQUE`
6. Updates case details: `PUT /cases/{id}/details/jurisdiction_limitation`
7. Validates: `POST /cases/{id}/validate` → returns `is_valid: true`
8. Submits for signing: `POST /cases/{id}/submit-for-signing` → status becomes `PENDING_SIGN`

### 12.2 Validation Failures

- Submit without complainant → 400, "At least one complainant required"
- Submit without cheque evidence → 400, "At least one CHEQUE evidence required"
- Upload unknown document type → 400, "Invalid document_type"

### 12.3 Concurrent Modification

- User A opens preview
- User B adds a complainant
- User A tries to PATCH accused with stale `If-Unmodified-Since`
- Returns 412, user A refreshes and retries

### 12.4 Person Matching

- Filer adds themselves as complainant (`"self": true`) for the first time → their `person` is created from their account at `verification_level=VERIFIED`, linked to `user_id`
- Filer adds themselves again, on this or another case → the same `person` row is reused, unchanged
- Filer adds accused "John Doe" → new `person` row created with `verification_level=ASSERTED`, never matched
- Filer adds a company with a PAN that an existing institution has → that institution is linked; its stored details are not returned

## 13. Access

In the format of spec [`0040`](0040-access-control.md) #5. The rules behind
it are §9.6; the checks are `apps.cases.access` (`require_case_viewer`,
`require_case_editor`, `require_filing_reader`, `visible_case_ids`,
`require_may_file`). Paths are under `/api/v1/`. Every endpoint runs the
default gates (0040 #2); none opts out. Every relationship counts only while
it is live (§9.6). The matrix test is `apps/cases/tests/test_access.py`.

### 13.1 Court actions this module declares

None. Court staff only read the filing; scrutiny and registration act through
their own actions (spec 0024, `scrutiny.*`, `registration.*`).

### 13.2 Access table

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Look up | `GET case-types/`, `case-types/{case_type}/`, `advocates/?search=` | any user | any user | any user | any user | any user | any user | — | — |
| Find a case to join | `GET cases/by-number/{case_number}/` (metadata only) | any user, registered cases only | any user | any user | any user | any user | any user | `404 E00105` before registration | `JOIN-08a`, `JOIN-10`, `JOIN-11` |
| List my filings | `GET cases/` | ✓ the cases they filed or are a complainant, or a PoA holder acting for one, on; also those whose number the filer entered for them (`access.signer_q`); `created_by=me` keeps the ones they filed | ✓ the cases they represent a complainant on | ✓ once registered (`my_role` `ACCUSED` or `POA_HOLDER`, `filing_side: false`) | ✓ once registered (`my_role` `ADVOCATE`, `filing_side: false`) | ✗ (empty list) | ✗ (their courts' cases are not listed here, §13.3) | — | `LIFE-14`, `JOIN-28`, efiling §18 |
| Start a filing | `POST cases/` (draft session; the case is created on first save, §9.1) | any user | any user | any user | any user | any user (then the case's filer; office access to their advocate's cases waits, 0040 #3.1) | ✗ (an employee account; their own case is filed from a citizen account, §13.3) | `403 E07052` | `FIL-06`, `ROLE-07`, `NAV-10` |
| Read the filing | `GET cases/{id}/`, `details/`, `details/{section}/`, `case-documents/`, `case-documents/{id}/`, `case-documents/{id}/stream/`, `evidence/`, `affidavit/`, `participants/`, `representations/`, `poa-mandates/`, `complaint-pdf/` | ✓; also a complainant or PoA holder with no account yet, matched by the number entered for them (`access.signer_q`) | ✓ | ✓ once registered | ✓ once registered | ✗ (as advocate) | R | `404 E00105` | `ROLE-01`–`ROLE-07`, `JOIN-28`, `ASM-02`, `DET-12` |
| Read the file being signed | `GET cases/{id}/complaint-pdf/` (spec 0041 §7) | as *Read the filing*: every signer is on the filing side, one with no account yet by the number entered for them (`access.signer_q`) | as *Read the filing* | as *Read the filing* (an accused matched by their own number is no signer) | as *Read the filing* | ✗ | R | `404 E00105` | `SIG-03`, 0040 A-1, A-4 |
| Edit the filing | `POST cases/{id}/case-documents/`, `complainants/`, `accused/`, `witnesses/`, `advocates/`, `poa-holders/`, `evidence/`; `PUT details/{section}/`, `affidavit/`; `PATCH`/`DELETE case-participants/{id}/`, `case-documents/{id}/`, `case-evidence/{id}/`; `POST case-documents/{id}/replace/`; `DELETE representations/{id}/`, `poa-mandates/{id}/` | ✓ while editable | ✓ while editable | ✗ | ✗ | ✗ (as advocate) | ✗ | `404 E00105`; `403 E07053`; `409 E07001`; `409 E07029` outside the correction scope | `ROLE-06`, `ROLE-07`, `LIFE-13` |
| Delete the filing | `DELETE cases/{id}/` | ✓ creator only, until paid | `403 E07049` | ✗ | ✗ | ✗ | ✗ | `404 E00105`; `403 E07053`; `403 E07049`; `409 E07004`, `E07039`, `E06021` | `LIFE-14` |
| Read the bill | `GET cases/{id}/fees/`, `upfront-processes/` | ✓ | ✓ | ✓ once registered | ✓ once registered | ✗ (as advocate) | R | `404 E00105`; `503 E07040` | `PAY-13`, efiling §19.2 |
| Choose upfront processes | `PUT cases/{id}/upfront-processes/` | ✓ while editable | ✓ while editable | ✗ | ✗ | ✗ (as advocate) | ✗ | `404 E00105`; `403 E07053`; `409 E07001`, `E07029`, `E07041`; `400 E07042`; `503 E07040` | `PAY-10`, `PAY-12` |
| Check and move on | `POST cases/{id}/validate/`, `submit-for-signing/`, `submit-for-payment/`, `submit-for-scrutiny/`, `return-to-draft/` | ✓ (as for every write: also a complainant or POA holder matched by the number entered for them) | ✓ | ✗ | ✗ | ✗ (as advocate) | ✗ | `404 E00105`; `403 E07053`; `409 E07004`; `400 E07005`, `E07006`; `409 E07039` | `LIFE-13`, `SIG-07`, §4 |
| Prepare the copy to sign | `POST cases/{id}/complaint-pdf/` | ✓ | ✓ | ✗ | ✗ | ✗ | ✗ | `404 E00105`; `403 E07053`; `409 E07004` | `SIG-03` |
| Open the copy being signed | `GET cases/{id}/complaint-pdf/signing/` | ✓, every signer among them, one with no account yet matched by the number entered for them (`access.signer_q`, efiling §18) | ✓ | ✗ (an accused or witness matched by their own number is refused) | ✗ | ✗ (as advocate) | ✗ | `404 E00105` (also no package prepared yet); `403 E07053` | `SIG-03` |
| Sign on paper | `POST cases/{id}/signing-option/physical/`, `complaint-pdf/physical-upload/`, `physical-sign/resend/` | ✓ | ✓ | ✗ | ✗ | ✗ (as advocate) | ✗ | `404 E00105`; `403 E07053`; `409 E07004`, `E07044`, `E07045`, `E07047`, `E07050`; `400 E07046`; `429 E01005` | `SIG-01/02`, `SIG-05`, `SIG-10` |
| Confirm a paper signature | `POST cases/{id}/physical-sign/send-otp/`, `physical-sign/confirm/` | open, no login: the signatory's link `token` and phone code (`SIG-05`) | — | — | — | — | — | `400 E07046`; `409 E07044`, `E07045`, `E07047`; `429 E01005` | `SIG-05` |
| Record a signature | `POST cases/{id}/participants/{id}/sign/` | ✓ for a slot of the round (§8, spec 0041 #3), whose own e-sign made the signature (the e-sign authorizer lets only them sign); also the signer of a slot matched by the number entered for them (`access.signer_q`) | ✓ records it; never signs for the client (§8) | ✗ (`404`, not `400`, before registration: the case is not disclosed) | ✗ | ✗ (never signs, `ROLE-08`) | ✗ | `404 E00105`; `403 E07053`; `409 E07004`; `400 E07008` (a participant with no slot), `E07027`; `409 E07007` | `SIG-03`, `ROLE-08` |
| Read the corrections and timeline | `GET cases/{id}/corrections/`, `scrutiny-history/` (spec 0024 #7.5, #7.6) | ✓ | ✓ | ✗ (`403 E07053` once registered) | ✗ (`403 E07053` once registered) | ✗ (as advocate) | R | `404 E00105`; `403 E07053` | `SCR-*`, 0024 §8.4 |
| Answer the corrections | `POST cases/{id}/corrections/flags/{flag_id}/explain/`, `corrections/flags/{flag_id}/rerecord/`, `corrections/submit/` | ✓ in `PENDING_CORRECTION` | ✓ in `PENDING_CORRECTION` | ✗ | ✗ | ✗ (as advocate) | ✗ | `404 E00105`; `403 E07053`; `409 E09001`; `400 E09011`, `E09023`; `409 E09012` | `SCR-*` |

Filing side, columns and marks: 0040 #3 and #5.2. Witnesses are `✗` on every
row. A `✗` is `404 E00105` for a caller who may not read the case, and
`403 E07053` for one who may: the accused side and the accused's advocate once
registered, and court readers (0040 A-1, A-2). The refusal comes before the
request body is read (§13.4 CS-8).

### 13.3 Visibility notes

- **Lists:** `GET cases/` lists `visible_case_ids(user, courts=False)` (§2.2):
  the filing side's cases from the first draft and, once registered, the
  cases the caller is a party or a party's advocate on; `created_by=me` keeps
  the ones they created. A court reader's courts' cases are never listed here
  (product, 2026-12): court staff work from the scrutiny, registration and
  hearing lists, so `GET cases/` uses only the parties' part of
  `visible_case_ids` (0040 #4), whose court part other modules' lists use.
- **PoA holders:** a holder acts for the side of the parties their live
  mandates represent (§9.6). One for a complainant is on the filing side; one
  for the accused is on the accused side, so reads the case only once
  registered and never changes it; one acting for no one reads nothing. The
  contact list (`selectors.get_case_contacts`) puts a holder on the side they
  act for, and the Pay task (spec 0041 #5.4) goes to the filing side's holders
  only.
- **Matched by mobile:** a complainant or POA holder the filer entered by
  name and number, with no account linked yet, is on the filing side from
  the account of that number, from the first draft (efiling §18): they read,
  edit, sign, return to draft, submit and pay like a complainant with an
  account, and see the case's demands (spec 0017 #13). Verifying the number by
  OTP binds no person record (spec 0041 #7, D7): the match stays by number
  until the person claims their record.
- **Before registration:** the case is the filing side's and its court
  staff's alone. An accused who claimed their record (spec 0020 scenario 2),
  any advocate of an accused, and a PoA holder acting for an accused, gets
  `404` on every endpoint above, as on the case's payments (spec 0017 #13).
- **Court readers by stage:** from the first scrutiny round
  (`Case.establishment_id`) to registration, anyone holding an establishment
  action there; once `REGISTERED`, the staff of the case's courtroom
  (`Case.court_id`). Not before the case is submitted for scrutiny.
- **Hidden from the accused side:** corrections and the scrutiny timeline,
  always. Identity proofs (`IDENTITY_PROOF`, `DCM-9`, `DCM-10`) are still
  served to every reader, in `case-documents/` and inside `complaint-pdf/`.
  Hiding them from the accused side (0040 #4 C-2) is on hold until product
  decides (CS-4).
- **The bill:** the accused side and the accused's advocate read `fees/` and
  `upfront-processes/` once registered, like the rest of the filing (product,
  2026-12: nothing on it is hidden from them). No screen shows it to them
  today. Payment receipts, once the case file holds them, follow *Read the
  filing*.
- **Court employees:** an employee account (`User.is_employee`, spec 0042)
  does not start a filing (`403 E07052`). A clerk's does: efiling `ROLE-07`
  lets a clerk create a draft, and a clerk's account is also their Litigant
  profile (navigation `NAV-10`). An employee who has a case of their own files it
  from a citizen account registered to their personal mobile number. The two
  accounts are not linked, and the system does not treat them as one person,
  so no account holds both court and party access (product, 2026-12).
- **States:** writes only in `DRAFT_IN_PROGRESS`, and in `PENDING_CORRECTION`
  inside the scope the court opened (§7). In `PENDING_SIGN` the filer calls
  `return-to-draft` first (back to `PENDING_CORRECTION` if it was filed
  before); from `PENDING_PAYMENT` on, writes are refused.
- **Open:** a clerk's access waits for office access (`ROLE-02` vs `OFC-03`,
  0040 Q-1). Identity proofs and the accused side wait for product (CS-4).

### 13.4 Changes to the code

The table above is what the code does. Each change below landed with this
section (0040 #8), except CS-4, on hold for product; each item says what the
code did before and what changed. The probe that found them called every
route above with `APIClient` as each profile, in `DRAFT_IN_PROGRESS`,
`PENDING_SIGN`, `PENDING_PAYMENT`, `UNDER_SCRUTINY`, `PENDING_CORRECTION` and
`REGISTERED`. CS-1 is relied on by orders (0039 Access OR-3, OR-4) and
payments (0017 Access PY-5).

- **CS-1, live relationships** (done; A-4, 0040 #4 C-1). `access.filing_side` and
  `selectors.case_ids_visible_to` count a participant or a representation
  through `.active()`, which checks only `is_active`. A complainant whose
  `end_date` has passed, or an advocate whose `to_date` has passed, still
  reads, edits, signs and lists the case. The same goes for an accused whose
  `end_date` has passed, who still reads it once it is registered. Removal
  through the API clears `is_active` (`services.deactivate`), so the gap shows
  only when a date is set and `is_active` is left on: admin edits, an end date
  set in the future, imported rows. The change:
  - `access` gets the live filters: a participant counts while `is_active` and
    `end_date` is empty or in the future; a representation counts while
    `is_active`, `to_date` is empty or in the future, and its client
    participant is live (`live_participant_q`, `live_representation_q`); a
    PoA mandate counts while `is_active`, not revoked and for a live party
    (`live_mandate_q`). `filing_side`, `case_ids_visible_to`,
    `filing_side_case_ids`, `can_sign_case_filing`, `signing.signer_ids` and
    `is_signer`, the signing slots (`signing.required_signatories`,
    `signature_progress`), the list rows (`listing.list_rows`) and the Pay
    task's users (`pay_tasks.pay_task_users`) use them;
  - `ActivatableQuerySet.active()` stays as it is: other models use it.
- **CS-2, a PoA holder's side** (done; 0040 #3). `FILING_SIDE_ROLES` includes
  `POA_HOLDER` whoever the holder acts for, and `selectors.PARTY_SIDES` maps
  every PoA holder to the complainant side. `PoaMandate.clean` accepts an
  accused as the represented party, so a PoA holder for the accused is on the
  filing side: they read the draft, edit it and read the corrections and the
  scrutiny timeline, which §13.3 hides from the accused side always. The
  change: a PoA holder is on the side of the parties their live mandates
  represent. `filing_side` counts a `POA_HOLDER` only with a live mandate for
  a complainant. `case_ids_visible_to` already counts every PoA holder as a
  party, so one for an accused reads the case once registered as the accused
  side; that does not change. `PARTY_SIDES` becomes a per-holder lookup, and
  the contact list (`get_case_contacts`) and the advocates column
  (`get_case_advocates`) follow.
- **CS-3, a PoA holder with no live mandate** (done; 0040 #3: "with an active
  `PoaMandate`"). `filing_side` never looks at mandates. Through the API a
  holder is never left without one: `revoke_mandate` and `remove_participant`
  remove a holder whose last mandate goes (`participants._remove`). A mandate
  revoked any other way (admin, imported rows) leaves the holder active, and
  they keep reading and editing the filing (`200`). The change lands with
  CS-2: the mandate check is in the same filter.
- **CS-4, identity proofs** (on hold; 0040 #4 C-2, `DCM-9`, `DCM-10`). **On hold**
  until product decides which complaint PDF the accused side gets; nothing
  here changes the code until then. An `IDENTITY_PROOF` document reaches the
  accused, the accused's PoA holder and the accused's advocate once
  registered. It reaches them in `case-documents/`, `case-documents/{id}/`
  and `/stream/`, in the `documents` of `GET cases/{id}/`, and inside the
  complaint PDF (`complaint_pdf.DOCUMENT_ORDER` appends them). The proposed
  change: `access` gets `sees_identity_proofs(user, case)` (the filing side or a court reader).
  `CaseDocumentListView` and `filing.get_preview` leave the documents out for
  anyone else, and `filing.get_viewable_document` (so `open_document` too)
  answers `404 E00105`. The filter goes in `get_preview`, after the cache is
  read, not in `preview_data`: the cached preview is one per case and shared
  by every reader. The open question is `complaint-pdf/`: once the case has
  moved to signing it serves the stored signing file, whose identity proofs
  are merged into the signed bytes, so the accused side can get either a
  newly rendered, unsigned copy without them, or no complaint PDF. All of
  CS-4 lands together, after the decision.
- **CS-5, `visible_case_ids` and the list** (done; 0040 #4). It did not exist.
  `GET cases/` filtered by `involved_case_ids` (the filing side), so a
  registered case read by its accused side or its court readers was not
  listed. The change: `access.visible_case_ids(user)`, a lazy queryset that
  covers the filing side (including a match by number), `case_ids_visible_to`
  for registered cases, and the cases of each court where the user is a court
  reader, by stage (0040 #4), the same rule as `is_court_reader` (a
  registered case with no courtroom falls back to its establishment). `GET cases/` filters by its parties' part only:
  the filing side and, for registered cases, `case_ids_visible_to`. It never
  lists a court reader's courts' cases (product, 2026-12; §13.3 Lists), so a
  court reader's list stays as it is today. `created_by=me` keeps its
  meaning. The *List my filings* row (Accused side and Accused's advocate:
  the registered cases they are a party or advocate on) and the Lists note
  change with it. `GET cases/` calls `visible_case_ids(user, courts=False)`.
  In each row, `my_role` gains `ACCUSED`, and `ADVOCATE` now covers an
  advocate of any party (§2.2).
- **CS-6, who may start a filing** (done; *Start a filing* row, Court `✗`).
  `POST cases/` had no check (`CaseListView.post`, `services.start_draft`).
  An establishment action holder or a courtroom's staff got `201`, and their
  first save made them the case's filer, with every filing-side right. The
  change: `start_draft` refuses an employee account (`User.is_employee`) with
  `403 E07052` (`access.require_may_file`). A clerk is not refused, although
  the proposal did: efiling `ROLE-07` lets a clerk create a draft, and a
  clerk's account is also their Litigant profile (navigation `NAV-10`), which
  the API cannot tell apart from their clerk profile. A clerk who files is
  the case's filer (0040 #3.1, spec 0024). The check runs before the body
  is read, and again when the first save would create the case from a draft
  session started before the account became an employee's. A draft session is its
  creator's alone, so the first save needs no other check. Product
  confirmed the employee rule (2026-12): an employee files their own case
  from a separate citizen account, so nothing handles one account holding
  both court and party access (§13.3 Court employees).
- **CS-7, visible but not allowed is `403`** (done; A-2, 0040 #5.2 `✗`). Some
  callers can read the case but may not act on it: the accused side and the
  accused's advocate once registered, and court readers. They get
  `404 E00105` from every write, transition, signing step, `DELETE cases/{id}/`
  and the corrections routes, because `require_case_editor` and
  `require_filing_reader` raised `NotFound` for anyone not on the filing side.
  The change: when a caller is not on the filing side, both checks ask
  whether they read the case (a party once registered, or a court reader).
  A reader gets `403 E07053` ("Only the case's filing side can do this.").
  Everyone else still gets `404 E00105`. The
  *Refused with* column of the affected rows adds it. Scrutiny's
  `filing_case_for_action` calls `require_case_editor` (through
  `scrutiny.ports.filing_side_case_for_action`) and changes with it.
- **CS-8, the access check before the body** (done; A-1). Seventeen write routes
  in `views.py` validate the body before the service's access check: the
  `POST`s on `case-documents/`, `case-documents/{id}/replace/`, `evidence/`,
  `complainants/`, `accused/`, `witnesses/`, `poa-holders/`, `advocates/`,
  `submit-for-signing/`, `participants/{id}/sign/`, `return-to-draft/`,
  `complaint-pdf/physical-upload/` and `physical-sign/resend/`;
  `PATCH case-documents/{id}/`; and `PUT affidavit/`, `details/{section}/`
  and `upfront-processes/`. `PATCH case-participants/{id}/` and
  `case-evidence/{id}/` already check first. The token-gated
  `physical-sign/send-otp/` and `confirm/` read the token from the body, so
  they stay as they are. An outsider who sends a bad body gets `400 E00002` (or `E00001`, `E00005`), not
  `404 E00105`. Nothing is disclosed, because a case id that does not exist
  answers the same, but the order differs from every other refusal. The
  change: each view calls `services.check_write_access` before validating:
  the filing side, whatever the status, or the creator of a live draft
  session, passes; a reader gets `403 E07053` and anyone else `404 E00105`.
  The write still checks the status (`409 E07001`) once the body is valid.
- **CS-9, endpoints with no row** (done; A-11). `GET fees/` and
  `GET upfront-processes/` (`require_case_viewer`), `PUT upfront-processes/`
  (`require_case_editor`) and the scrutiny-served
  `POST corrections/flags/{flag_id}/rerecord/` had no row. Done in this
  section: *Read the bill* and *Choose upfront processes* are added, and
  *Answer the corrections* lists `rerecord/`. Product confirmed (2026-12)
  that the accused side reads the bill once registered (§13.3 The bill), so
  no code changes. The payment demand itself stays with the paying side
  (0017 #13).
- **CS-10, one access module** (done; A-8). Access rules also live outside
  `access.py`: `selectors.case_ids_visible_to` and `filing_side_case_ids`,
  and `signing.signer_q`, `get_signer_case` and `can_sign_case_filing`. The
  change: `access` owns them. `selectors` re-exports `case_ids_visible_to`
  and `filing_side_case_ids` for other modules (spec 0023 #1.1), and the
  services and `apps.payments` import from `access`. `get_signer_case`'s
  second branch (the signer of a slot while `PENDING_SIGN`) admitted nobody
  `filing_side` did not already admit, because slot participants are
  `SIGNING_ROLES`, matched by the same `signer_q`. Without it the function was
  `require_case_editor(case_id, user, editable=False)`, so it is gone and its
  callers (`complaint-pdf/`, `complaint-pdf/signing/`, `record_signature`)
  call that. `complaint-pdf/` reads through `require_case_viewer` alone.
  `can_sign_case_filing` answers `404` to anyone who may not read the case
  (`can_read`), so an accused matched by their own number before
  registration now gets `404`, not `403 E03005` (0040 A-1).
- **CS-11, the matrix and rule tests** (done; 0040 #10). `apps/cases/tests/test_access.py`
  did not exist. The change: a matrix test generated from §13.2, with one
  case per row, column and stage (draft, under scrutiny, registered), using
  the `organizations` court factories (`make_role`, `assign`) for the Court
  columns: the cases app may not import scrutiny, even in tests. Next to it, rule tests: not visible gives `404`;
  visible without the right gives `403` (CS-7); an ended relationship gives
  `404` (CS-1); a PoA holder of the accused or with no live mandate is not on
  the filing side (CS-2, CS-3); `GET cases/` lists a registered case to its accused side and
  never lists a court reader's courts' cases (CS-5); an employee cannot start
  a filing, a clerk can (CS-6); a malformed body from an outsider gets
  `404` (CS-8). The identity-proof tests come with CS-4. Scrutiny's matrix
  (`apps/scrutiny/tests/test_access.py`) expects `403 E07053` where a reader
  got `404`, and its SC-2 tests are no longer expected failures.

## 14. API Summary

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/case-types` | Every case type: sections, document types, evidence schemas |
| GET | `/case-types/{case_type}` | One case type's sections, document types, required document and evidence types, evidence schemas |
| GET | `/advocates?search=` | Find an approved advocate by name or bar number (§4.4) |
| GET | `/cases/by-number/{case_number}` | Join existing case |
| GET | `/cases?status=...&created_by=me` | List user's filings (DB cases only) |
| POST | `/cases` | Initialize draft session (returns draft_session_id) |
| GET | `/cases/{id}` | Preview full filing |
| DELETE | `/cases/{id}` | Delete the filing, up to payment; creator only; cancels its open bill (`LIFE-14`) |
| POST | `/cases/{id}/validate` | Completeness check |
| POST | `/cases/{id_or_draft}/case-documents` | Upload document (creates case if first action) |
| GET | `/cases/{id}/case-documents?document_type=` | List documents |
| GET | `/cases/{case_id}/case-documents/{case_document_id}` | One document's details |
| GET | `/cases/{case_id}/case-documents/{case_document_id}/stream` | Stream the uploaded file |
| DELETE | `/cases/{case_id}/case-documents/{case_document_id}` | Remove document |
| POST | `/cases/{id_or_draft}/complainants` | Add complainant (creates case if first action) |
| POST | `/cases/{id_or_draft}/accused` | Add accused (creates case if first action) |
| POST | `/cases/{id_or_draft}/witnesses` | Add witness (creates case if first action) |
| POST | `/cases/{id_or_draft}/poa-holders` | Add POA holder and their mandates (creates case if first action) |
| GET | `/cases/{id}/participants?role=` | List participants, optionally of one role |
| PATCH | `/cases/{case_id}/case-participants/{participant_id}` | Update a participant's case data (never the person) |
| DELETE | `/cases/{case_id}/case-participants/{participant_id}` | Remove a participant (soft); renumbers that role |
| POST | `/cases/{id_or_draft}/advocates` | Add an advocate for one or more clients (creates case if first action) |
| GET | `/cases/{id}/representations` | List advocates and their clients |
| DELETE | `/cases/{case_id}/representations/{representation_id}` | End a representation |
| GET | `/cases/{id}/poa-mandates` | List POA mandates |
| DELETE | `/cases/{case_id}/poa-mandates/{mandate_id}` | Revoke a mandate |
| POST | `/cases/{id_or_draft}/evidence` | Add evidence (creates case if first action) |
| PATCH | `/cases/{case_id}/case-evidence/{case_evidence_id}` | Update evidence |
| DELETE | `/cases/{case_id}/case-evidence/{case_evidence_id}` | Remove evidence |
| GET | `/cases/{id}/evidence?evidence_type=` | List evidence, of one type or several (comma-separated) |
| PUT | `/cases/{id_or_draft}/details/{section}` | Update case details (creates case if first action) |
| GET | `/cases/{id}/details/{section}` | Get one details section |
| GET | `/cases/{id}/details` | Get all case details |
| PUT | `/cases/{id_or_draft}/affidavit` | Replace the case's affidavit (creates case if first action) |
| GET | `/cases/{id}/affidavit` | Get the case's affidavit |
| POST | `/cases/{id}/submit-for-signing` | Advance to signing |
| POST | `/cases/{id}/participants/{id}/sign` | Record signature |
| POST | `/cases/{id}/signing-option/physical` | Switch a case pending signature to signing on paper |
| POST | `/cases/{id}/complaint-pdf/physical-upload` | Upload the physically signed copy; SMS every signatory |
| POST | `/cases/{id}/physical-sign/resend` | Filing side: resend one signatory their SMS (link and a fresh code) |
| POST | `/cases/{id}/physical-sign/send-otp` | Signatory, from their link: a new code |
| POST | `/cases/{id}/physical-sign/confirm` | Signatory, from their link: confirm with the code |
| POST | `/cases/{id}/submit-for-payment` | Move to payment and raise the bill (also done by the last signature) |
| POST | `/cases/{id}/submit-for-scrutiny` | File a paid case (also done by payment) |
| GET | `/cases/{id}/fees` | The filing bill, line by line, and the demand to pay (§8.1) |
| GET | `/cases/{id}/upfront-processes` | Upfront process options and each accused's rounds and addresses (§8.1) |
| PUT | `/cases/{id}/upfront-processes` | Set upfront process rounds and addresses (draft, or correction with the accused open) |

## 15. References

- **Spec 0000**: API coding standards
- **Spec 0005**: User model and authentication
- **Spec 0011**: Case workflows
- **Spec 0014**: File storage service
- **Spec 0015**: eSign integration
- **Spec 0017**: Person, case filing, and evidence schema
- **Spec 0007**: Locations, including pincodes
