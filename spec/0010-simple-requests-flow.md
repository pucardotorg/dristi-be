# 0010 — Generic Request & Approval Workflow

## Status

Proposed

## References

- [0014 — File Storage Service](0014-file-storage-service.md) — `apps.files`,
  owns document content and metadata; request documents reference it by
  `file_id`.
- [0005 — Registration and Login](0005-registration-and-login.md) §7: raises
  and resubmits the advocate and clerk registration requests.
- [0029 — Court Roles](0029-court-roles.md) #3, #7, #10.2: court actions and
  approval routing by action.
- [0040 — Access Control](0040-access-control.md): the rules and the format of
  the Access section.
- PRDs:
  - `account-creation-handover.md`: §5.3, `REG-13`, `REG-14`, `REG-14a`,
    `REG-21`–`REG-24`.
  - `court-roles.md`: `RLE-00`, `RLE-02c`, `RLE-04`, `RLE-05`, `RLE-06`, §2
    Account approver.

## Context

Multiple parts of the system need a way for a user to raise a request with
supporting data and documents, have it routed to the right approver based on
rules, and trigger a follow-up action once approved. Rather than building a
bespoke request/approval flow per feature (leave requests, expense claims,
lawyer bar updates, etc.), this module provides one generic engine: a single
`Request` model with type-specific data in a JSON field, lazy per-step
approval routing, and a pluggable hook registered per request type.

The first request type built on this module was `LAWYER_BAR_UPDATE` (§6). It
has since been removed (Q-8); the types in use are the advocate and clerk
registrations, which `apps.users` raises (0005 §7).

## Goals

- One generic model + API surface that serves every request type, so adding
  a new type is configuration (a `RequestType` row, a schema, a hook) rather
  than new tables, serializers, or endpoints.
- Multi-step approval routing where the approver at each step can depend on
  the request's own data (amount, department, requester), not just a fixed
  chain of roles.
- A clear, auditable trail per request: who approved or rejected, when, and
  with what comments.
- A short, human-readable, unique number per request (`KL-REQ-00001`) that
  users and support staff can quote instead of the UUID (§1.1).
- Documents as first-class, access-controlled attachments on a request.
- Support for the full lifecycle a request can go through: draft, submit,
  approve/reject per step, resubmit after rejection, cancel.

## Non-goals

- Building a general-purpose BPM/workflow engine — no arbitrary DAGs,
  parallel branching approval steps, or a visual workflow designer; routing
  is linear, one pending approver at a time, resolved by rule per step.
- Validating document *content* — §8.1 checks document count against
  `min_documents`; verifying a document is the right kind, legible, or
  authentic is a manual reviewer task, not this module.
- Delegation / out-of-office routing in this iteration.
- A notification/reminder system for pending approvals.

## Proposed changes

### 1. Data model

Location: `apps.dristi_requests.models`

```mermaid
classDiagram
  class RequestType {
    +code
    +name
    +schema
    +is_active
    +min_documents
    +api_submittable
  }
  class ApprovalStep {
    +order
    +court_action
    +approver_role
    +approver_group
    +condition
  }
  class Request {
    +request_number
    +data
    +status
    +version
    +current_step
    +created_at
  }
  class RequestDocument {
    +file  (FK files.File)
  }
  class File {
    <<apps.files>>
    +file_name
    +content_type
    +file_size
    +file_type
    +user
  }
  class RequestApproval {
    +step_order
    +approver
    +court_action
    +establishment_id
    +status
    +comments
    +decided_at
  }
  RequestType "1" --> "many" ApprovalStep : template steps
  RequestType "1" --> "many" Request : type of
  Request "1" --> "many" RequestDocument : attaches
  RequestDocument "many" --> "1" File : references by file_id
  Request "1" --> "many" RequestApproval : approval trail
```

Document content and metadata are owned by the file storage service
([0014](0014-file-storage-service.md), `apps.files`). `RequestDocument` only
records which request a file supports, and references the file by `file_id`
with `on_delete=PROTECT`, so `files.delete_file` cannot remove a document a
request still relies on. The uploader and upload time are `File.user` and
`File.created_at`; they are not duplicated here. Consuming modules persist the
`file_id`, never the `RequestDocument` row.

`ApprovalStep` is the **template** — the rules used to resolve who approves
each step. `RequestApproval` is the **instance** — the actual per-request
record of who was asked, and what they decided. Keeping these separate is
what allows routing to depend on the specific request's data.

`ApprovalStep.court_action` routes a step to every holder of that court
action at the establishment (Access). `approver_role` / `approver_group`
remain only for group steps: the registrations of a deployment not yet
switched (Access, RQ-3). An approval opened on a
court-action step has `RequestApproval.establishment_id` set to the
establishment it belongs to, and `RequestApproval.approver` is empty while it is pending and
holds the decider afterwards. An approval opened on a group step has
`approver` set to the assigned approver from the start and `establishment_id`
empty.

The approval keeps the routing it was created with. Access reads the
approval, not its step's current routing: an approval with an
`establishment_id` is a **court-action approval**, and one without is a **group approval**. So
switching a step to a court action (RQ-3) changes only the approvals opened
after the switch.

`RequestType.api_submittable` says whether the generic create endpoint
accepts the type (Access, RQ-4). Types another module raises in-process, such
as the registrations, leave it `false`.

`RequestType.min_documents` is the minimum number of `RequestDocument`
attachments a submission must include, enforced at submit time (see §8.1).

`Request.status`: one of `draft`, `pending`, `approved`, `rejected`,
`cancelled`.

`RequestApproval.status`: one of `pending`, `approved`, `rejected`,
`skipped`.

#### 1.1 Request number

Every `Request` gets a human-readable number alongside its UUID primary key
(issue #141). The UUID stays the identifier in URLs and foreign keys; the
number is what a user sees, quotes on the phone, and what staff search by.

**Format:** `{STATE_CODE}-REQ-{seq:05d}`, e.g. `KL-REQ-00001`.

| Part | Source | Notes |
|---|---|---|
| `STATE_CODE` | configuration store, `config_set = "tenant"`, `config_key = "state_code"` (see below) | Upper-case, 2–3 letters (`^[A-Z]{2,3}$`). One deployment serves one state. |
| `REQ` | constant `REQUEST_NUMBER_KIND` in `apps.dristi_requests.numbering` | Marks the number as a request, as opposed to a case or payment. |
| `seq` | counter row (below) | Starts at 1, zero-padded to 5 digits. Not padding-limited: after `99999` it continues as `100000`. Never resets (no year or type component). |

One sequence covers all request types: the type is already a column, and a
per-type sequence would make two different requests share a number.

**Where the state code lives:** the backend-only configuration store
(`apps.core.models.Configuration`, [0018](0018-configuration-store.md)), not
`PublicConfiguration` ([0034](0034-public-configuration-store.md)) and not an
environment variable.

- *Not an environment variable:* the state is reference data about the
  deployment, and it can be set or corrected in admin without a redeploy, like
  the other operational values in the store.
- *Not `PublicConfiguration`:* only the backend uses it, to build the number.
  Clients get the finished `request_number` and never need the code on its
  own. A `(config_set, config_key)` pair may live in only one of the two
  stores (0034 §1.3). If the frontend needs the state code later, the row
  moves to `PublicConfiguration` and the read below switches to
  `get_public`. Nothing else changes.
- *A generic set, `tenant`:* the code describes the deployment, not requests,
  so other numbers (cases' `filing_number`, say) can read the same row.
  `apps.dristi_requests` owns the read but not the key.

Read at the point of use, never at import time, so an admin edit takes effect
for the next request (0018):

```python
# apps/dristi_requests/numbering.py
from apps.core import services as config

STATE_CODE_SET = "tenant"
STATE_CODE_KEY = "state_code"
STATE_CODE_PATTERN = re.compile(r"^[A-Z]{2,3}$")


def state_code() -> str:
    try:
        value = config.get(STATE_CODE_SET, STATE_CODE_KEY).strip().upper()
    except config.ConfigurationNotFound:
        raise BusinessError(errors.REQUEST_NUMBERING_NOT_CONFIGURED)
    if not STATE_CODE_PATTERN.match(value):
        raise BusinessError(errors.REQUEST_NUMBERING_NOT_CONFIGURED)
    return value
```

- There is **no code default.** A wrong state code would put permanent,
  wrong numbers on requests, so a missing, inactive or malformed row fails
  the creation with `E02008` (503, "Request numbering is not configured.").
  The transaction rolls back and the uploaded documents are discarded (§7.2).
  The value is upper-cased and trimmed before it is checked, so `kl` is
  accepted as `KL`.
- Every environment gets the row from its state's seed folder, in
  `data/seed/<state>/configurations.toml` (`KL`, `GJ`, `PH`;
  `data/seed/README.md`). `core/` seeds none, because no code is right for
  every deployment. Kerala's:

  ```toml
  [seed]
  model = "core.Configuration"

  [[rows]]
  config_set = "tenant"
  config_key = "state_code"
  config_value = "KL"
  description = "Two- or three-letter state code that prefixes human-readable numbers, e.g. KL-REQ-00001."
  ```

- Tests that create requests set the row in a shared fixture.
- **Changing the value** in admin starts a new series under the new prefix
  (below). Existing numbers keep the old code. This is the intended behaviour
  for correcting a mis-seeded value, not something to do routinely, so the
  `description` says so.

**Column:** `Request.request_number = CharField(max_length=32, unique=True,
editable=False)`. Not nullable once the backfill (below) has run. The unique
constraint is the backstop; generation never relies on it.

**Generation:** a counter row, the same pattern as `DMD-`/`PAY-` numbers
(spec 0017 §11), never `max(...) + 1` and never `count() + 1`:

```python
class RequestNumberSequence(BaseModel):
    """The last number handed out for one prefix (e.g. ``KL-REQ``)."""

    prefix = models.CharField(max_length=16, unique=True)
    value = models.PositiveIntegerField(default=0)


def next_request_number() -> str:
    """Allocate the next number. Call inside the creating transaction."""
    prefix = f"{state_code()}-{REQUEST_NUMBER_KIND}"
    rows = RequestNumberSequence.objects.filter(prefix=prefix)
    with transaction.atomic():
        if not rows.update(value=F("value") + 1, updated_at=timezone.now()):
            try:
                with transaction.atomic():
                    RequestNumberSequence.objects.create(prefix=prefix, value=1)
            except IntegrityError:
                # Another transaction created the row first.
                rows.update(value=F("value") + 1, updated_at=timezone.now())
        value = rows.values_list("value", flat=True).get()
    return f"{prefix}-{value:05d}"
```

- The `UPDATE ... SET value = value + 1` takes the row lock and holds it
  until the creating transaction commits, so two concurrent creations wait
  for each other instead of drawing the same number.
- Because the counter is bumped inside `_create_request`'s transaction, a
  creation that rolls back (no approver, invalid data) gives its number
  back: there are no gaps from failed submissions. Gaps can still appear if
  a request row is ever hard-deleted; numbers are never reused.
- The counter is keyed by the full prefix, so a changed state code starts a
  new sequence at `00001` under the new prefix without colliding with
  existing numbers.

**When it is assigned:** once, in `_create_request`, before the `Request`
row is inserted, for drafts as well as submitted requests. It never changes
afterwards: resubmitting (§9.3) bumps `version` but keeps the number, and
cancelled/rejected requests keep theirs.

**Existing rows:** the migration adds the column nullable, backfills
existing requests in `(created_at, id)` order as `{STATE_CODE}-REQ-00001`,
`-00002`, …, sets the counter row to the number of rows backfilled, then
makes the column non-null and unique. The reverse migration drops the
column and the counter table.

The backfill reads the state code from the historical `core.Configuration`
model (`apps.get_model`), with the same normalization and pattern check. It
does not use `apps.core.services`, because a migration must not import live
service code. Migrations usually run before seeding, so the row may not exist
yet. In that case the backfill uses `KL`, the only state deployed today, and
prints a warning. A fresh database has no requests to backfill, so it never
needs the fallback. The fallback is for the migration only; it is never used
at runtime.

**Exposure:**

- Read-only `request_number` on every request representation: the request
  list/detail serializers and the request nested in approval responses. It
  is never accepted as input; a client sending it is ignored like any other
  read-only field.
- `GET /api/v1/dristi-requests/?request_number=KL-REQ-00001` and
  `GET /api/v1/dristi-requests/approvals/?request_number=...` filter by exact,
  case-insensitive match, still scoped to the caller's own requests /
  approvals.
- Admin: shown first in `RequestAdmin.list_display`, read-only on the form,
  and in `search_fields` of `RequestAdmin` and `RequestApprovalAdmin`.
- `Request.__str__` returns the number.

One new error code, in `apps/dristi_requests/errors.py`:

| Code | Status | Message | When |
|---|---|---|---|
| `E02008` | 503 | Request numbering is not configured. | `tenant.state_code` is missing, inactive or malformed when a request is created. |

It is declared on `POST /api/v1/dristi-requests/` with `error_responses`.
A request number is never supplied by a client, so there is no validation
error for it, and a filter that matches nothing returns an empty page.

### 2. Request lifecycle

```mermaid
flowchart TD
    A[Requester creates request] --> B[Submitted, pending<br/>routing resolves approver]
    B --> C[Approver reviews<br/>data and documents]
    C -->|approve| D[Approved<br/>next step or done]
    C -->|reject, with comments| E[Rejected]
    D --> F[Post-approval hook<br/>registered per type]
    E -->|resubmit| B
    E -->|cancel| G[Cancelled]
```

### 3. Approval step resolution (lazy, per-step)

```mermaid
flowchart TD
    S[Request submitted] --> R[Resolve next step<br/>rule lookup for approver]
    R --> C[Create RequestApproval<br/>status = pending]
    C --> D[Approver decides]
    D -->|reject| X[Rejected<br/>request closed]
    D -->|approve| M[Approved<br/>this step complete]
    M -->|more steps exist| R
    M -->|no steps left| H[All steps done<br/>mark approved, run hook]
```

Routing rules (`ApprovalStep.court_action` / `condition`) are evaluated
against the request's `data`, `request_type`, and `requester` at the moment
each step is needed — not all at submission time. A step with a court action
is offered to every holder of it at the establishment (Access). The
`approver_role` / `approver_group` routing remains only for group steps
(Access, Group steps) until Q-10 is answered.

#### Steps decided by a court action (spec 0029 #10.2)

A step may name a court action in `ApprovalStep.court_action` instead of a
group: one of the actions `apps/dristi_requests/court_actions.py` lists in
`DECISION_ACTIONS` (today `requests.approve_registration`, paired with
`requests.reject_registration`). `ApprovalStep.clean()` refuses any other code,
and clears a role or group beside it. The seeded `ADVOCATE_REGISTRATION` and
`CLERK_REGISTRATION` steps use it. No seeded step is routed by a group.

- **Placement.** When the step opens, the request is placed at the court
  establishment where cases go: the one the bound scrutiny `ROUTING` rule
  names (spec 0024 §2.5; account creation PRD `REG-23b`). Each deployment has
  one establishment (`RLE-00`), so this is that establishment. When the rule
  names no active establishment, routing fails (RQ-7). Placing a request by
  the requester's own details is not part of this version (spec 0029 P-3).
- **Pool.** The `RequestApproval` copies `court_action` and records
  `establishment_id`, and names no approver. Routing fails when no one there
  but the requester holds the step's action (`action_holders`), so an
  approval is never opened for no one. A routing failure is `409 E02003` for
  an open type; a closed type, such as a registration, waits unrouted (RQ-7).
- **Queue.** `GET /approvals/` lists, besides the caller's own approvals, the
  pending ones at establishments where the caller holds either decision's
  action (`REG-23a`: every Account approver sees it). Their documents can be
  downloaded by the same people.
- **Decide.** Approving needs `requests.approve_registration` at the
  approval's establishment, rejecting needs `requests.reject_registration`
  (`E02009`, 403 otherwise). Whoever decides is saved as `approver`, so the
  trail and the users hooks read it as before. The approval row lock makes a
  second decision fail with `E02002`; to anyone else the decided approval is
  gone from the queue (404).
- **Already open approvals** keep how they were routed: editing a step does
  not move an approval already waiting.

| Code | Status | Message | When |
|---|---|---|---|
| `E02009` | 403 | You are not allowed this decision at this court. | The caller is not allowed the decision's court action at the approval's establishment, or is the requester. |

#### No access from admin flags (issue #346)

`is_staff` and `is_superuser` grant nothing over this API. A request, its
trail and its documents are read by the requester, an approver on its trail,
and those who may decide it at its court establishment; everyone else gets
`404`. Only the requester may resubmit or cancel. Staff read requests in the
Django admin.

### 4. `decide()` control flow

Location: `apps.dristi_requests.services`

```mermaid
flowchart TD
    Start[decide called] --> V[Validate approval<br/>pending, actor holds the action]
    V -->|decision = rejected| Rej[Set status = rejected<br/>save, return]
    V -->|decision = approved| N[Resolve next step]
    N -->|step exists| Inc[current_step += 1<br/>save]
    N -->|no step| Fin[status = approved<br/>run_post_approval_hooks]
    Inc -.->|next approver's turn| V
```

```python
def decide(approval: RequestApproval, decision: str, actor, comments=""):
    assert approval.status == "pending"
    access.require_decision(actor, approval, decision)  # see Access
    approval.approver = actor

    approval.status = decision
    approval.comments = comments
    approval.decided_at = timezone.now()
    approval.save()

    request = approval.request
    if decision == "rejected":
        request.status = Request.Status.REJECTED
        request.save()
        return

    next_approval = get_or_create_next_step(request)
    if next_approval is None:
        request.status = Request.Status.APPROVED
        request.save()
        run_post_approval_hooks(request)
    else:
        request.current_step += 1
        request.save()
```

### 5. Post-approval hooks (registry pattern)

Location: `apps.dristi_requests.hooks`

```python
POST_APPROVAL_HOOKS = {}


def register_hook(request_type_code):
    def decorator(fn):
        POST_APPROVAL_HOOKS[request_type_code] = fn
        return fn

    return decorator


def run_post_approval_hooks(request: Request):
    hook = POST_APPROVAL_HOOKS.get(request.request_type.code)
    if hook:
        hook(request)
```

Each request type registers independently — adding a new type never
requires editing the core approval engine.

### 6. First request type: `LAWYER_BAR_UPDATE` (removed)

> **Removed (Q-8):** no PRD asks for it, and `REG-18` sends an advocate's
> edits through the registration request. `apply_bar_update` below was never
> registered, so approving one only changed the request's status. The type,
> its approval step and the `BAR_ID_APPROVER` group are no longer seeded
> (`data/seed/core/`), and `data/seed/local/bar_id_approvers.toml` is gone.
> Seeding never deletes, so an environment seeded before then deactivates the
> type in `RequestTypeAdmin` (`data/seed/README.md`). The section is kept as a
> worked example of adding a type.

**Schema** (validated against `Request.data`):

```json
{
  "type": "object",
  "required": ["name", "bar_number"],
  "properties": {
    "name": { "type": "string", "minLength": 1 },
    "bar_number": { "type": "string", "minLength": 1 }
  }
}
```

**Fields:** `name` (text), `bar_number` (text) — both in `data`.
**Documents:** one bar registration document, via `RequestDocument`
(`min_documents = 1` on the `RequestType` row).

**Hook:**

```python
@register_hook("LAWYER_BAR_UPDATE")
def apply_bar_update(request: Request):
    person = resolve_person_for_requester(request.requester)
    person.name = request.data["name"]
    person.bar_number = request.data["bar_number"]
    person.save(update_fields=["name", "bar_number"])
    doc = request.documents.first()
    LawyerBarDocument.objects.create(person=person, request_document=doc)
```

`LAWYER_BAR_UPDATE` requires no dedicated endpoint — it's created purely
through configuration (a `RequestType` row + schema + hook registration) and
submitted through the generic create endpoint below.

### 7. API — Submitter side

Location: `apps.dristi_requests.views`, `apps.dristi_requests.serializers`

| Method & path | Purpose |
|---|---|
| `POST /api/v1/dristi-requests/` | Create a request. Generic across types — `request_type` + `attributes` (JSON string) + `documents[]`, multipart. |
| `GET /api/v1/dristi-requests/` | List the caller's own requests. |
| `GET /api/v1/dristi-requests/{request_id}/` | Retrieve one request. |
| `GET /api/v1/dristi-requests/{request_id}/approvals/` | View the approval trail for a request. |
| `POST /api/v1/dristi-requests/{request_id}/resubmit/` | Resubmit a rejected request (bumps `version`, restarts routing). |
| `POST /api/v1/dristi-requests/{request_id}/cancel/` | Cancel a pending or rejected request. |
| `GET /api/v1/dristi-requests/request-types/` | List available types + schemas, for dynamic form rendering. |
| `GET /api/v1/dristi-requests/request-types/{request_type_id}/` | Retrieve one request type. |
| `GET /api/v1/dristi-requests/{request_id}/documents/{document_id}/` | Download a specific attached document (explicit, authorization-checked). |

Request shape:

```
Content-Type: multipart/form-data

request_type: LAWYER_BAR_UPDATE
attributes:   {"name": "Jane Doe", "bar_number": "KAR/1234/2019"}
documents:    <file1>
documents:    <file2>
```

#### 7.1 Document validation

Documents are validated in the generic create serializer's `validate()`,
after `attributes` has been parsed and schema-checked but before `create()`
runs, so an invalid submission never reaches storage or the database. The
checks live in `apps.dristi_requests.documents.validate_documents`:

| Check | Limit | Error |
|---|---|---|
| Minimum count | `RequestType.min_documents` | 400 on `documents` |
| Maximum count | `settings.FILE_MAX_COUNT_PER_UPLOAD` | 400 on `documents` |
| Size per file | `settings.FILE_MAX_SIZE_BYTES` | 400 on `documents` |
| Content type | PDF or image (see below) | 400 on `documents` |

Accepted content types and the `FileType` each is stored as:

| Content type | `FileType` |
|---|---|
| `application/pdf` | `pdf` |
| `image/jpeg`, `image/png` | `image` |

`apps.files` enforces the same size and count limits, but reports them as
Django `ValidationError`, which DRF renders as a 500. Checking them here first
keeps them a 400 on the `documents` field; anything `apps.files` still rejects
is translated the same way.

The original count-only check, for reference:

```python
class GenericRequestCreateSerializer(serializers.Serializer):
    request_type = serializers.SlugRelatedField(
        slug_field="code", queryset=RequestType.objects.filter(is_active=True)
    )
    attributes = serializers.CharField()
    documents = serializers.ListField(
        child=serializers.FileField(),
        required=False,
        allow_empty=True,
    )

    def validate_attributes(self, value):
        try:
            parsed = json.loads(value)
        except (json.JSONDecodeError, TypeError):
            raise serializers.ValidationError("attributes must be a valid JSON object.")
        if not isinstance(parsed, dict):
            raise serializers.ValidationError("attributes must be a JSON object.")
        return parsed

    def validate(self, attrs):
        request_type = attrs["request_type"]
        validate_against_schema(request_type.schema, attrs["attributes"])

        doc_count = len(attrs.get("documents", []))
        if doc_count < request_type.min_documents:
            raise serializers.ValidationError(
                {
                    "documents": f"{request_type.name} requires at least "
                    f"{request_type.min_documents} document(s), got {doc_count}."
                }
            )
        return attrs
```

The content-type check is on the declared type only; it does not inspect the
bytes. Whether a bar certificate is actually a bar certificate, rather than
any PDF, is either a manual check (the approver looks at it during review) or
a separate, stricter mechanism (see Future TODO: `required_document_types`).

#### 7.2 Storing documents

Storage writes are not transactional, so the order of operations is what
guarantees a failed submission leaves nothing behind:

1. **Upload first, outside the request's transaction.** All documents go to
   `files.upload_file` in a single call, so they are stored all-or-nothing.
   Each is tagged `dristi-requests` and the request type code, and attributed
   to the requester (`user_id`).
2. **Then create the request atomically:** the `Request`, one
   `RequestDocument` per `file_id` (in upload order), and the first approval.
3. **If step 2 fails** (e.g. no approver can be resolved), call
   `files.delete_file` for each uploaded `file_id` and re-raise. Cleanup
   failures are logged, never raised, so they cannot mask the original error.

The committed `File` rows from step 1 are what make step 3 possible: if the
upload ran inside the request's transaction, a rollback would erase the rows
but not the stored objects, leaving them orphaned.

Cancelling, rejecting and resubmitting a request never delete its documents;
they are part of the audit trail. Replacing a document would create a new
`file_id` (0014 §6.3), never modify a stored one.

### 8. API — Approver side

| Method & path | Purpose |
|---|---|
| `GET /api/v1/dristi-requests/approvals/` | List pending approvals offered to the caller (see Access). |
| `GET /api/v1/dristi-requests/approvals/?status=approved&status=rejected` | History of the caller's past decisions. |
| `GET /api/v1/dristi-requests/approvals/{approval_id}/` | Retrieve one approval, with the nested request (data + documents). |
| `POST /api/v1/dristi-requests/approvals/{approval_id}/decide/` | `{"decision": "approved"\|"rejected", "comments": "..."}` |
| `GET /api/v1/dristi-requests/{request_id}/documents/{document_id}/` | Same document-download endpoint as submitter side — authorized to the approvers who can see an approval of the request (see Access). |

### 9. Sequence diagrams

#### 9.1 Submit a request

```mermaid
sequenceDiagram
    actor U as Requester
    participant API as DRF API
    participant F as apps.files
    participant DB as Database
    participant R as Routing resolver

    U->>API: POST /api/v1/dristi-requests/ (multipart: type, attributes, documents[])
    API->>API: Parse attributes JSON, validate against RequestType.schema
    API->>API: validate_documents: count, size, PDF/image type
    API->>F: upload_file(documents) [outside the transaction]
    F-->>API: file_ids
    rect rgb(235, 245, 255)
    note over API,R: transaction.atomic
    API->>DB: next_request_number(): bump counter row (row lock held to commit)
    API->>DB: Create Request (request_number = KL-REQ-nnnnn)
    API->>DB: Create RequestDocument rows (file_id, upload order)
    API->>R: create_first_approval_step(request)
    R->>DB: Create RequestApproval (step_order=0, status=pending)
    end
    alt transaction failed
        API->>F: delete_file(file_id) for each upload
        API-->>U: Error (e.g. 409 no approver), nothing left behind
    else
        API-->>U: 201 Created, Request payload (documents include file_id)
    end
```

#### 9.2 Approver decides

```mermaid
sequenceDiagram
    actor A as Approver
    participant API as DRF API
    participant DB as Database
    participant H as Hook registry

    A->>API: POST /api/v1/dristi-requests/approvals/{approval_id}/decide/ {decision, comments}
    API->>DB: Fetch RequestApproval, assert pending & actor holds the decision's action
    API->>DB: Save decision, comments, decided_at

    alt decision = rejected
        API->>DB: Request.status = rejected
        API-->>A: 200 OK
    else decision = approved
        API->>API: get_or_create_next_step(request)
        alt next step exists
            API->>DB: Create next RequestApproval, current_step += 1
            API-->>A: 200 OK
        else no more steps
            API->>DB: Request.status = approved
            API->>H: run_post_approval_hooks(request)
            H->>DB: Type-specific update (e.g. apply_bar_update)
            API-->>A: 200 OK
        end
    end
```

#### 9.3 Resubmit after rejection

```mermaid
sequenceDiagram
    actor U as Requester
    participant API as DRF API
    participant DB as Database
    participant R as Routing resolver

    U->>API: POST /api/v1/dristi-requests/{request_id}/resubmit/
    API->>DB: Assert status == rejected
    API->>DB: version += 1, status = pending, current_step = 0 (request_number unchanged)
    API->>R: create_first_approval_step(request)
    R->>DB: Create RequestApproval (new round)
    API-->>U: 200 OK, updated Request
```

#### 9.4 Document download

```mermaid
sequenceDiagram
    actor U as Requester or Approver
    participant API as DRF API
    participant DB as Database
    participant F as apps.files

    U->>API: GET /api/v1/dristi-requests/{request_id}/documents/{document_id}/
    API->>DB: Fetch RequestDocument, join Request
    API->>API: access.can_download: requester == user OR an approval of it is visible to user
    alt not authorized
        API-->>U: 404 Not Found
    else authorized
        API->>F: get_file(file_id) + get_file_content(file_id)
        alt file missing or deactivated
            API-->>U: 404 Not Found
        else over FILE_MAX_READ_BYTES
            API-->>U: 413
        else
            API-->>U: 200 OK, stream (recorded content_type + file_name)
        end
    end
```

Access is decided by this module before `apps.files` is asked for anything.
`apps.files` has no access model of its own (0014 Future TODO), so a document
is never served by `file_id` alone.

## Access

In the format of [0040](0040-access-control.md) #5. The rules there (A-1 to
A-11) apply; this section says only what is particular to requests.

A request belongs to its **requester**, not to a case. No row depends on a
case relationship, so the four party columns state one rule, the caller's
own requests (`✓ own rows`), and a case relationship adds nothing to it. The
Clerk column states the same rule. 0040 #5.2 marks it `✗` until office access
exists because a clerk's case access would come through an advocate (0040
#3.1); a request is the clerk's own, not shared through an office, so that
rule does not apply here. The only requests a PRD asks for are advocate and
clerk registrations (`account-creation-handover.md` §5). `apps.users` raises
them ([0005](0005-registration-and-login.md) §7), never a client through this
module's create endpoint.

### Court actions

Declared in `apps/dristi_requests/court_actions.py` (spec 0029 #3.1, #10.2).

| Action | Level | Scope | PRD role(s) | Allows |
| --- | :-: | --- | --- | --- |
| `requests.approve_registration` | E | — | Account approver | Approve an advocate's or clerk's registration, first submission or resubmission (`REG-23a`). |
| `requests.reject_registration` | E | — | Account approver | Reject it, with a free-text reason (`REG-21`, `REG-22`). |

Both are held at the court establishment, never per courtroom (`RLE-02c`,
`REG-23b`). Which staff title holds Account approver in each state is seed
data (0040 #6.5).

### Access table

No endpoint opts out of the default gates (0040 #2).

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Read request types | `GET dristi-requests/request-types/`, `request-types/{request_type_id}/` | any user | any user | any user | any user | any user | any user | `404 E00105` (unknown or inactive type) | — |
| Submit a request | `POST dristi-requests/` | ✓ open types | ✓ open types | ✓ open types | ✓ open types | ✓ open types | ✗ | `403 E02010`; `409 E02003` | — (Q-8) |
| Read own requests | `GET dristi-requests/`, `{request_id}/`, `{request_id}/approvals/` | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✗ | `404 E00105` | `REG-22` |
| Cancel or resubmit | `POST {request_id}/cancel/`, `{request_id}/resubmit/` | ✓ own rows, open types | ✓ own rows, open types | ✓ own rows, open types | ✓ own rows, open types | ✓ own rows, open types | ✗ | `404 E00105`; `403 E02010`; `400 E02001`; `409 E02003` | — (registrations: 0005 §7.4, `REG-23`) |
| Approval queue and history | `GET approvals/`, `approvals/{approval_id}/` | ✗ | ✗ | ✗ | ✗ | ✗ | `requests.approve_registration` or `requests.reject_registration` at the approval's establishment; on a group approval (see Group steps), its assigned approver only; history: own decisions | `404 E00105` | `REG-23a`, `REG-23b`, `RLE-02c`, `RLE-05` |
| Approve | `POST approvals/{approval_id}/decide/` with `decision=approved` | ✗ | ✗ | ✗ | ✗ | ✗ | `requests.approve_registration`, not on own request; on a group approval, its assigned approver | `404 E00105`; `403 E02009`; `400 E02002`, `E02001`; `409 E02003` (open types, RQ-7) | `REG-23a`, `RLE-04`, `RLE-05` |
| Reject | `POST approvals/{approval_id}/decide/` with `decision=rejected` and a reason | ✗ | ✗ | ✗ | ✗ | ✗ | `requests.reject_registration`, not on own request; on a group approval, its assigned approver | `404 E00105`; `403 E02009`; `400 E02002`, `E02001`, `E00002` (no reason) | `REG-21`, `REG-22`, `RLE-04` |
| Download a document | `GET {request_id}/documents/{document_id}/` | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | `requests.approve_registration` or `requests.reject_registration`, while an approval of the request is visible to them; on a group approval, its assigned approver | `404 E00105`; `413 E02005` | `REG-13`, `REG-14`, `REG-14a` |

- **Open types:** request types with `RequestType.api_submittable` set. The registration types (`ADVOCATE_REGISTRATION`, `CLERK_REGISTRATION`) are not open: `apps.users` raises and resubmits them through 0005, which also moves the profile's approval status. Raising, cancelling or resubmitting one through this module's endpoints is `403 E02010`.
- **Court accounts raise no requests.** A caller with no citizen role (`User.role` empty: court staff and system admins, spec 0029 #3.2) is refused with `403 E02010`. No PRD has court staff raise a request, so the endpoint fails closed for them (A-9).
- **Endpoints, not services:** both rules above are checked in the views. `services.create_request` and `services.resubmit` accept every type, because `apps.users` calls them in-process to raise and resubmit registrations (0005 §7.4).
- **Court cell, not `R`:** a registration is not a case record. `RLE-06` lets court staff read cases, orders and lists, so holding some other establishment action (Scrutiny officer, Case registerer) shows no registration and no Bar ID card photo. Only holders of the two actions above, or the assigned approver of a group approval, see them.
- **No court-collection gate:** `GET approvals/` does not add `IsCourtEmployee` (0040 #2). While group approvals exist it is not a court-staff-only collection: a group approval's assigned approver need not be an employee (for example the local superuser in `data/seed/local/bar_id_approvers.toml`). The default gates and the queue's own filter still apply, and anyone with nothing in the queue gets an empty list. The gate can be added once no group approval can be pending (see Group steps).
- **Holding one action only:** the holder sees the approval and may take only that decision. The other decision is `403 E02009`.

### Visibility notes

- **Lists:** `GET dristi-requests/` filters to `requester = user`. `GET approvals/` filters to pending approvals at establishments where the caller holds either action (`selectors.establishments_of(user, actions=…)`), plus pending group approvals assigned to the caller (`establishment_id` empty, `approver = user`), and with `status=approved` / `rejected` to approvals the caller decided. A `request_number` filter never widens either list.
- **Every holder, not one person:** an approval routed by a court action has no assignee while it is pending. It is in the queue of every holder at its establishment, and the first to decide becomes its `approver` (`REG-23a`, `RLE-05`). The row lock in `decide()` stops a second decision (`400 E02002`).
- **Registrants:** an advocate or clerk whose registration is pending or rejected never reaches this module. Default gate 3 refuses them (`REG-24`), and they see and correct their registration through 0005 §7.4, which is a signed-in-only endpoint (0040 #2).
- **Hidden documents:** a request's documents (the Bar ID or clerk ID card photo) reach only the requester and the approvers who can see an approval of it. No staff bypass (A-10).
- **No holder:** the core seed routes registrations by `requests.approve_registration` (RQ-3). While no employee holds it at the establishment (before the court roles are assigned, or after the holders leave), `dristi_requests.W001` warns, `route_unrouted_requests` logs an error, and a registration raised meanwhile waits unrouted (RQ-7): it is never refused and never dropped. Kerala names no Account approver (0040 Q-2; Q-10), so Kerala either gives the action to a title in admin or moves its registration steps to the group (RQ-3).
- **States:** cancel needs `draft`, `pending` or `rejected`; resubmit needs `rejected`; deciding needs a pending approval on a pending request. Each is `400 E02001` or `E02002`.
- **Group steps:** a step routed by the `BAR_ID_APPROVER` group rather than a court action. These are `LAWYER_BAR_UPDATE` (no PRD, Q-8; until Q-8 is answered the only open type) and the registration steps of a deployment that moved them to the group in admin (RQ-3: Kerala until Q-10 is answered, a local or QA stack). Routing assigns one member as `approver` and leaves `establishment_id` empty: a **group approval**. Only that person sees it, decides it (either decision) and downloads its documents. A group approval has no establishment, so the court-action rules above never match it. It stays a group approval after its step is switched back to a court action (RQ-3), so its assigned approver can still decide it. Anyone else is told it does not exist (`404 E00105`, A-1). Routing a group step is the one place this module still reads a group. Group routing goes for registrations when every deployment routes them by the court action (Q-10), and for `LAWYER_BAR_UPDATE` when Q-8 is answered. The group-approval access rule (assigned `approver`, empty `establishment_id`) stays until no pending group approval remains, since one opened before a switch can still be pending after it.
- **Open questions:** Q-8, Q-9, Q-10.

### Changes to the code

The table above is the target. Today's code differs as follows. Each change
lands with this section (0040 #8).

> Q-8 is answered since these were written: `LAWYER_BAR_UPDATE` and the
> `BAR_ID_APPROVER` group are removed, and the core seed already routes the
> registrations by court action. RQ-3, RQ-4 and RQ-7 below still name the type
> as the open type and keep the group; revise them before implementing.

- **RQ-1, default gates:** remove `permission_classes = [IsAuthenticated]` from the four views. It replaces the default gates and skips gates 2 to 4 (0040 #2, A-9). From then on every approver must also hold the current terms, or gate 4 refuses them (`403 E01007`), including their approval queue. This affects every deployment, not only local stacks: an existing approver (a `BAR_ID_APPROVER` member, and an action holder once a deployment switches) who never accepted the current terms is locked out of approvals until they do. They accept through the client's terms screen (`next_step` returns `"terms"`) or `POST /api/v1/users/me/terms/` with `{"terms_accepted": true}`. `docs/production.md` notes this for operators. The local superuser approver is covered under RQ-3.
- **RQ-2, no staff bypass:** remove the `is_staff` / `is_superuser` branches in `RequestViewSet.get_queryset`, `_get_own_request` and `services.can_access_request` (A-10). Remove `requester.groups` and `requester.is_staff` from the routing context in `conditions.py`; no seeded condition uses them (0040 #10, isolation test). The one group read left is `candidate_approvers` routing a group step (see Group steps); the isolation test lists it as a temporary exception until Q-8 and Q-10 are answered.
- **RQ-3, court-action routing.** This overrides spec 0029 #10.2 on two points. 0029 is left unchanged, and this section is the one to follow:
  - *When:* 0029 #10.2 waits for its P-3 (which establishment approves a registration), and until then the steps keep their group. This spec does not wait for P-3: each deployment has one establishment in this version (`RLE-00`, `REG-23b`), so that establishment, the one the scrutiny `ROUTING` rule names, approves every registration, and P-3 matters only once a deployment has several (Q-9).
  - *Who:* 0029 #10.2 changes only `candidate_approvers` (to the action's holders), so today's `resolve_approver` still assigns the approval to the first of them. `REG-23a` gives it to **every** Account approver at the establishment, and `RLE-05` lets any of them act, so this spec offers it to every holder.

  The code changes:
  - `court_actions.py` already declares the two actions (spec 0029 #10.2);
  - `ApprovalStep.court_action` (an action code, blank) is already on main (migration `0003_court_action_routing`). A step with a court action is routed by it, and `approver_role` / `approver_group` are ignored;
  - `RequestApproval.establishment_id` (the establishment, a nullable UUID) is already on main (migration `0003_court_action_routing`); it is set when an approval of a court-action step is opened, to the establishment the scrutiny `ROUTING` rule names (§3 Placement; the deployment's one establishment, `RLE-00`). A rule naming no active establishment is a routing failure;
  - `approver` stays empty until the decision, then holds the decider;
  - `candidate_approvers` / `resolve_approver` are used only for group steps; a court-action step checks that `action_holders(establishment, action)` minus the requester is not empty and assigns nobody. Either check failing is a routing failure, handled by RQ-7.

  Seeding is insert-only (spec 0025), so a seed file cannot move a step that already exists, and data migrations are not used. So:
  - the core seed (`data/seed/core/dristi_requests/approval_steps.toml`) routes both registration steps by `requests.approve_registration`, as on main; `LAWYER_BAR_UPDATE` stays on the `BAR_ID_APPROVER` group. A fresh deployment therefore needs an employee holding the action before its first registration is routed; until then registrations wait unrouted (RQ-7). Gujarat (Scrutiny officer) and Punjab & Haryana (Ahlmad) get it from their 0040 #6.5 court role seeds once an employee holds that title;
  - `ApprovalStep.clean()` clears `approver_role` / `approver_group` when `court_action` is set. It does **not** check for a holder: the `seed` command runs `full_clean()` on every row, and on a fresh database no court roles are assigned yet, so such a check would refuse the seeded registration steps;
  - the holder check is in the admin form instead (`ApprovalStepForm`, used by `ApprovalStepAdmin` and `ApprovalStepInline`): setting or changing a step's `court_action` is refused while no active employee holds the action at the establishment (`action_holders`). So an administrator cannot point a step at an action nobody can take. Editing other fields of a step already on an action is not blocked when its holders leave; `dristi_requests.W001` reports that;
  - a deployment that cannot yet name a holder (Kerala, until Q-10 is answered; a local or QA stack) moves its two registration steps to the `BAR_ID_APPROVER` group in admin (clear `court_action`, set the group), and back to the court action once an employee holds it;
  - approvals pending when a step switches, either way, are not converted and not migrated. They stay group approvals (assigned `approver`, empty `establishment_id`), so their assigned approver still sees and decides them (see Group steps). Approvals opened after the switch use the court action: the next step after an approval, and the approval for a resubmission after a rejection. So the switch does not have to wait for the queue to empty. Nothing re-routes such an approval later: if its assigned approver can no longer act (deactivated, or left the court), an administrator reassigns `approver` on the `RequestApproval` in admin. `establishment_id` is read-only in `RequestApprovalAdmin`, so an approval cannot be turned from one kind into the other by hand;
  - local and QA stacks that route registrations by the group use `data/seed/local/bar_id_approvers.toml`. Its rows are unchanged: its approver is a superuser, not an employee, so it can never hold a court action (`selectors.grants_of`). Like every approver after RQ-1, that superuser must hold the current terms, or gate 4 refuses it (`403 E01007`): `create_superuser` marks registration complete but records no terms, and the admin shows the terms fields read-only. The local setup (`README.md` step 3, `docs/development.md` "Seeding initial data", `data/seed/README.md` "Bar-ID approvers (local / test)", and the header of `bar_id_approvers.toml`) gains a step after creating the superuser: sign in as it and `POST /api/v1/users/me/terms/` with `{"terms_accepted": true}`.
- **RQ-4, open types:** `RequestType.api_submittable` (boolean, default `false`), seeded `true` only for `LAWYER_BAR_UPDATE`. The create, cancel and resubmit **views** call `access.require_open_type(user, request_type)`, which makes two separate checks and refuses with `403 E02010` if **either** fails:
  1. the type is not `api_submittable` (a closed type, whoever the caller is);
  2. the caller has no citizen role (`User.role` empty), whatever the type.

  So a citizen raising `ADVOCATE_REGISTRATION` or `CLERK_REGISTRATION` here is refused, as is court staff raising `LAWYER_BAR_UPDATE`. The first matters most: such a request would skip `apps.users`, its approval would run `accept_registration` on the caller's profile (`users/hooks.py`), and `verification_request_of` could take it for the registration request. The check is never in `services.py`: `apps.users` calls `services.create_request` (`users/tasks.py`) and `services.resubmit` (`users/services/registration.py`) in-process for registrations, and those calls must keep working. `services.decide` does check access (RQ-5), since only the view calls it.

  Seeding and rollout:
  - the `dristi_requests.RequestType` `SeedSpec` in `apps/core/seeding/specs.py` adds `api_submittable` to `fields`. Without it the seed command rejects the `LAWYER_BAR_UPDATE` row as having an unknown field, and a fresh database gets no `LAWYER_BAR_UPDATE`;
  - in an existing database the migration gives every row `false`, and seeding is insert-only (spec 0025), so it never sets the seeded `true` on the `LAWYER_BAR_UPDATE` row that is already there. Without a manual step, create, cancel and resubmit of `LAWYER_BAR_UPDATE` would all return `403 E02010` after the release. So in each existing deployment an administrator ticks `api_submittable` on `LAWYER_BAR_UPDATE` in `RequestTypeAdmin` right after the migration runs. Until then the type fails closed (A-9). No PRD flow uses it (Q-8), and the registration types are not affected. The step is recorded in `docs/production.md`, after the migrate step, and in the `core/dristi_requests/` entry of `data/seed/README.md`. If Q-8 removes the type, this step goes too.
- **RQ-5, one access module** (A-8): `apps/dristi_requests/access.py` holds `visible_requests(user)`, `visible_approvals(user)`, `require_requester(user, request)`, `require_open_type(user, request_type)`, `require_decision(user, approval, decision)` (wraps `organizations.access.require` on a court-action approval; on a group approval, the caller must be the assigned `approver`) and `can_download(user, document)`. Views and `services.decide` call it. Request and approval detail responses return `allowed_actions` (`cancel`, `resubmit`; `approve`, `reject`) built from the same checks (`RLE-07`).
- **RQ-6, errors** in `errors.py`:

  | Code | Status | Message | When |
  |---|---|---|---|
  | `E02009` | 403 | You are not allowed this decision at this court. | The caller sees the approval but does not hold the decision's action, or it is their own request. |
  | `E02010` | 403 | This request type cannot be submitted here. | A closed type is raised, cancelled or resubmitted here, or a court account raises a request. |

  `E02009` is the released `COURT_ACTION_REQUIRED` (spec 0029 #10.2), kept with its code and message; this section only widens when it is raised. `E02010` is new.

  `E02004` is no longer raised by the API: on a group approval, anyone but the assigned approver cannot see the approval and gets `404`. `services.decide` keeps it as a guard for in-process callers. It is never reused.
- **RQ-7, a registration is never lost to routing.** Today a routing failure raises `ApprovalRoutingError` out of `services.create_request`; `users.tasks.request_registration_verification` retries it five times and Dramatiq then drops the message. The profile stays `PENDING` with no request, gate 3 locks the registrant out (`REG-24`), and nothing raises the request again. This happens with an empty `BAR_ID_APPROVER` group today, and would with no court-action holder. The change:
  - for a **closed** type, a routing failure while opening a step (in `submit_request`, `resubmit`, or `decide` after an approval) no longer raises out of the service. The request is saved `pending` with no pending approval (**unrouted**), and a warning is logged. The registration task therefore always creates the request, `verification_request_of` finds it, and retries no longer depend on an approver existing;
  - unrouted is **not** "no steps left". Today all three callers treat `get_or_create_next_step` returning `None` as "approve and run the hook" (`_finalize_approved`). A routing failure must stay distinguishable from that (the callers catch `ApprovalRoutingError` themselves rather than receiving `None`), or an unrouted registration would be accepted with nobody approving it. The tests cover this for all three callers;
  - a new `@cron("*/15 * * * *")` actor, `dristi_requests.tasks.route_unrouted_requests` (no arguments, `max_retries=0`, idempotent, listed in `apps/core/tests/test_schedules.py`), locks each pending request with no pending approval (`select_for_update`), opens its next step and sets `current_step`. It never finalizes: if no step remains, it logs an error and leaves the request for an administrator. The first run after a holder or group member appears routes the backlog;
  - an unrouted request is pending to its requester and in nobody's queue; the registrant stays `PENDING`, which is correct;
  - the 0005 §7.4 resubmission endpoint (`POST /users/me/registration/resubmission/`) therefore never returns `E02003`: an unrouted resubmission answers as a routed one does. 0005 §7.4 needs no new response;
  - an **open** type (`LAWYER_BAR_UPDATE`) keeps `409 E02003` at `POST dristi-requests/`, `resubmit/` and, when its next step cannot be routed, `decide/`, so the client can retry;
  - while the unrouted backlog is not empty, each run of `route_unrouted_requests` logs at `ERROR` how many requests are still unrouted, so the alert repeats until a holder or group member appears;
  - a new system check, `dristi_requests.W001` (a warning, tagged `database`, run with `check --database`), warns when an `ApprovalStep` of an active request type names a court action that no active employee holds at the deployment's establishment. It is 0040's `organizations.W005` for an action routing depends on. It is a warning, not an error, like the `organizations.W00x` checks: `migrate` runs database checks with `fail_level=ERROR` and `docker/entrypoint.sh` runs `migrate` under `set -e` on every `web` start, so an error would stop the API from starting after one staff change (the last holder deactivated or reassigned), and would block the first `migrate` of a deployment whose seeds grant the action to no title (Kerala). Routing already keeps registrations safe meanwhile (above), so the check only alerts. Like `organizations/checks.py`, it returns nothing on `DatabaseError`, since `migrate` runs it before the new columns exist.

## Affected files

- `src/apps/dristi_requests/__init__.py`
- `src/apps/dristi_requests/apps.py`
- `src/apps/dristi_requests/models.py`
- `src/apps/dristi_requests/serializers.py`
- `src/apps/dristi_requests/views.py`
- `src/apps/dristi_requests/urls.py`
- `src/apps/dristi_requests/services.py`
- `src/apps/dristi_requests/documents.py` — the only module that calls `apps.files`
- `src/apps/dristi_requests/migrations/0003_request_document_uses_files.py`
- `src/apps/dristi_requests/numbering.py` — `next_request_number()` (§1.1)
- `src/apps/dristi_requests/errors.py` — `E02008`
- `src/apps/dristi_requests/migrations/0004_request_number.py` — counter table,
  column, backfill
- `data/seed/<state>/configurations.toml` — `tenant.state_code` row
- `data/seed/README.md` — list the new core seed file
- `src/apps/dristi_requests/tests/test_numbering.py`
- `src/apps/dristi_requests/hooks.py`
- `src/apps/dristi_requests/admin.py`
- `src/apps/dristi_requests/tests/__init__.py`
- `src/apps/dristi_requests/tests/test_models.py`
- `src/apps/dristi_requests/tests/test_services.py`
- `src/apps/dristi_requests/tests/test_views.py`
- `src/apps/dristi_requests/tests/test_hooks.py`
- `src/apps/dristi_requests/tests/test_documents.py`
- `src/apps/dristi_requests/court_actions.py` — the two Account approver actions (Access)
- `src/apps/dristi_requests/access.py` — every access check of the module (RQ-5)
- `src/apps/dristi_requests/migrations/0004_requesttype_api_submittable.py` —
  `RequestType.api_submittable` (`ApprovalStep.court_action` and
  `RequestApproval.establishment_id` are already in `0003_court_action_routing`)
- `data/seed/core/dristi_requests/request_types.toml` — `api_submittable`
  (`approval_steps.toml` is unchanged: registrations stay on the court action, RQ-3)
- `src/apps/core/seeding/specs.py` — `api_submittable` in the `RequestType`
  seed fields (RQ-4)
- `docs/production.md` — after the migrate step, the admin step that sets
  `api_submittable` on an existing `LAWYER_BAR_UPDATE` row (RQ-4); existing
  approvers must accept the current terms (RQ-1)
- `data/seed/README.md` — the same step in the `core/dristi_requests/` entry
  (RQ-4); the local approver accepts the current terms in "Bar-ID approvers
  (local / test)" (RQ-1)
- `README.md`, `docs/development.md`, `data/seed/local/bar_id_approvers.toml`
  (header comment) — the local approver accepts the current terms (RQ-1)
- `src/apps/dristi_requests/admin.py` — `ApprovalStepForm` refuses a
  `court_action` nobody holds (RQ-3); `court_action` and `establishment_id`
  read-only in `RequestApprovalAdmin` (RQ-3)
- `src/apps/dristi_requests/models.py` — `ApprovalStep.clean()` clears the
  group beside a court action (RQ-3)
- `src/apps/dristi_requests/tasks.py` — `route_unrouted_requests`, logging at `ERROR` while the backlog is not empty (RQ-7)
- `src/apps/dristi_requests/checks.py` — `dristi_requests.W001` (RQ-7)
- `src/apps/users/tasks.py` — docstring: a missing approver no longer raises
  (RQ-7)
- `src/apps/core/tests/test_schedules.py` — the new cron actor (RQ-7)
- `src/apps/dristi_requests/tests/test_access.py` — the matrix test from the
  access table (0040 #10), including a citizen raising a registration type
  (`403 E02010`, RQ-4), a group approval's assigned approver downloading its
  documents, and a group approval pending when its step switches to a court
  action, still decided by its assigned approver and not by a holder (RQ-3)

## Open questions

1. Should `RequestType` support `required_document_types` (specific document
   categories, not just a count) for types that need more than "any N
   files"?
2. Should a requester's `GET /api/v1/dristi-requests/{request_id}/` response expose *who* is
   currently sitting on the approval, or only aggregate status + comments?
3. If approvers can delegate (e.g. out-of-office), how should `GET
   /api/v1/dristi-requests/approvals/` and `decide()`'s actor check account for delegated-to-me
   items?
4. Document storage: stream through Django (simple, loads the app server) or
   issue short-lived signed URLs from S3/GCS (scales better, but splits
   authorization and byte-serving across two systems)?

   Partly answered: documents are stored by `apps.files`, which streams
   content (0014 §6.1) and defers signed URLs to its own open question 1.
   Downloads stream through Django until that lands.
5. Should every status transition (submit, each decision, resubmit, cancel,
   hook outcome) be logged in a dedicated `RequestAuditLog`, since
   `RequestApproval` rows alone don't capture cancellations or resubmission
   history?
6. Issue #141 suggests formatting the number through business rules
   ([0019](0019-business-rules.md)). This spec uses a fixed format instead:
   a rule cannot allocate the sequence (rules do no I/O, 0019 §4.1), so it
   could only format a number already drawn, and the format is not policy
   that changes between releases. Revisit if states need different formats.
7. The state code is the `tenant.state_code` row in `Configuration`. It is
   admin-editable, and editing it starts a new number series (§1.1). Should
   admin warn about, or restrict, editing it once any number has been
   issued? And when the frontend needs the code (to show the state, say),
   should the row move to `PublicConfiguration`?

8. `LAWYER_BAR_UPDATE` has no PRD and no registered hook. `REG-18` sends an
   advocate's edits through the registration request, not a separate type.
   Remove it (recommended: 0029 #3.3, a feature no PRD asks for is removed),
   leaving no open type, or keep it and name the profiles that may raise it
   and the action that approves it?

   **Answered: removed** (§6). No type is open. The Access section's changes
   still describe it as the one open type (Group steps, RQ-3, RQ-4, RQ-7) and
   keep the `BAR_ID_APPROVER` group for local stacks and Kerala; they are
   revised before they land.
9. Which establishment a registration belongs to once a deployment has more
   than one (0029 P-3). This spec uses the establishment the scrutiny
   `ROUTING` rule names, the deployment's single establishment (`RLE-00`).
10. Kerala names no Account approver (0040 Q-2). Which Kerala title holds
    `requests.approve_registration`? Until this is answered, Kerala gives the
    action to a title in admin, or moves its registration steps to the
    `BAR_ID_APPROVER` group (RQ-3), so registration keeps working there.

## Out of scope

- Parallel or branching (DAG) approval routing — steps are strictly linear.
- Validating document *content* or authenticity — count only.
- Delegation / out-of-office approval routing.
- Notifications or reminders for pending approvals.
- Bulk request creation.

## Future TODO

- Add `required_document_types` to `RequestType` for types needing specific
  document categories, not just a minimum count.
- Support approver delegation.
- Add `RequestAuditLog` for a full transition history independent of
  `RequestApproval`.
- Decide and implement approver-identity visibility on the requester-facing
  API.
- Evaluate signed-URL document storage for scale.
- Notification/reminder system for pending approvals.
- Consolidate the per-app counters (`PaymentSequence`, `CaseNumberSeries`,
  `RequestNumberSequence`) into one generic number generator in `apps.core`.