# 0016 — PDF Service (`apps.pdf`)

## Status

Proposed

## References

- Specs:
  - [`0000`](0000-api-coding-spec.md) #6 (authentication), #7 (versioning), #9 (errors);
  - [`0014`](0014-file-storage-service.md) (document storage);
  - [`0015`](0015-cdac-esign.md) (signing primitives consumer);
  - [`0021`](0021-case-filing-api.md) (complaint PDF, rendered in-process);
  - [`0033`](0033-applications.md) #6.5 (application PDF, rendered in-process);
  - [`0040`](0040-access-control.md) #2, #5, #9 (the Access section).

## Context

Several Dristi flows need to produce documents — orders, summons, notices, certificates, case bundles and bulk registers. Rather than letting each module assemble its own PDF, this spec introduces a **generic, configuration-driven PDF module**, `apps.pdf`, that any other module can call.

The module is intentionally generic: it does not know what a "summons" or an "order" is. A caller supplies a configuration key plus request data, and the module produces a document.

Shape of the module:

* All PDF concerns live in one app: API, job persistence, data mapping, localization, QR, images, bulk handling and rendering.
* Rendering is **pure Python**, in-process. No external renderer service or additional runtime is introduced.
* Asynchronous work uses the project standard **Dramatiq**.
* **Configuration lives in the database**, not in files bundled with the code, so new document types can be added and refreshed without a deployment.
* Generated documents are **not stored by this module**. Persisting bytes and returning a document identifier is the responsibility of the File Storage Service described in [`0014`](0014-file-storage-service.md); `apps.pdf` only keeps the returned `file_id`.
* Because this module owns every PDF-format concern in the project, it also owns the **low-level signing primitives** — reserving a signature container, computing the ByteRange digest, and embedding a PKCS#7 blob — consumed by the eSign module in [`0015`](0015-cdac-esign.md) (#14). It does not orchestrate signing, hold keys, or talk to an ESP.

## Goals

* Provide REST APIs to create a PDF job, poll its status, and generate a document synchronously without storing it.
* Provide REST APIs to download and delete a document produced by this module.
* Persist job state (`PDFJob`) and per-record state for bulk jobs (`PDFJobRecord`) using the Django ORM.
* Store both the *format configuration* (document structure) and the *data configuration* (how request data is mapped into the structure) in the database, with versioning.
* Provide a declarative mapping toolkit: direct/JSONPath mapping, external API mapping, derived values, date formatting, localization, image mapping and QR mapping.
* Run generation in Dramatiq actors so that external API calls, image downloads, rendering and document persistence never block the HTTP request.
* Avoid regenerating an identical document, using a version-aware reuse key.
* Support bulk generation with chunking, fan-out, per-chunk status, merge, partial success, retry and cancellation.
* Delegate all document persistence, retrieval and deletion to `apps.files` per [`0014`](0014-file-storage-service.md).
* Provide synchronous, in-process PDF signature primitives (`prepare_for_signing`, `embed_signature`) for [`0015`](0015-cdac-esign.md), without owning any signing credential or ESP integration.

## Non-goals

* A rendering path outside Python — no external renderer process, sidecar service, or headless browser.
* eSign orchestration, signing keys/keystores, ESP protocols, Aadhaar/eKYC, or signature validation of existing documents. This module only exposes the PDF-format primitives in #14; everything else about signing belongs to [`0015`](0015-cdac-esign.md).
* Storing generated documents in this module's own tables or on local disk beyond transient temp files.
* A WYSIWYG template editor UI.
* Owning object storage, buckets, or storage paths (owned by `apps.files`).

---

## Proposed changes

### 1. App layout

Location: `apps.pdf` (registered as `"apps.pdf"` in `INSTALLED_APPS`).

```text
apps/pdf/
├── __init__.py
├── apps.py                     # name = "apps.pdf"
├── models.py                   # PDFTemplate, PDFTemplateVersion, PDFJob, PDFJobRecord
├── serializers.py
├── views.py
├── urls.py
├── admin.py
├── tasks.py                    # Dramatiq actors
├── services/
│   ├── __init__.py
│   ├── config_loader.py        # DB-backed config load + cache
│   ├── generator.py            # orchestration for one document
│   ├── bulk.py                 # chunking, fan-out, merge, aggregation
│   ├── reuse.py                # reuse-key computation / stale detection
│   ├── documents.py            # persistence via apps.files
│   ├── signing.py              # signature container + ByteRange hash + PKCS#7 embed (#14)
│   └── mapping/
│       ├── __init__.py         # DataMapper facade
│       ├── direct.py
│       ├── external_api.py
│       ├── derived.py
│       ├── qr.py
│       ├── image.py
│       ├── localization.py
│       └── formatting.py       # date/number/case transforms
├── renderer/
│   ├── __init__.py             # PDFRenderer interface
│   ├── python_renderer.py      # default pure-Python implementation
│   ├── fonts.py
│   └── merge.py                # merge / split
├── migrations/
└── tests/
```

Rules:

* Views only validate input, create/read jobs, and enqueue work. No mapping or rendering logic in views or serializers.
* Each mapping type is its own module with a narrow interface, so behaviour can be tested independently.
* The renderer never talks to the database, to `apps.files`, or to external services. It receives a resolved document model and returns bytes.

### 2. Data model

```mermaid
classDiagram
    class PDFTemplate {
        +id
        +key
        +name
        +description
        +is_active
    }

    class PDFTemplateVersion {
        +id
        +template
        +version
        +format_config
        +data_config
        +is_active
        +created_at
    }

    class PDFJob {
        +id
        +key
        +template_version
        +tenant_id
        +entity_id
        +status
        +reuse_key
        +request_data
        +file_ids
        +total_count
        +completed_count
        +failed_count
        +error_code
        +error_message
        +queued_at
        +started_at
        +completed_at
    }

    class PDFJobRecord {
        +id
        +job
        +sequence
        +status
        +file_id
        +error_message
    }

    PDFTemplate "1" --> "many" PDFTemplateVersion
    PDFTemplateVersion "1" --> "many" PDFJob
    PDFJob "1" --> "many" PDFJobRecord : records
```

All models inherit `apps.core.models.BaseModel` (UUID primary key, `created_at`, `updated_at`, explicit `Meta.ordering`) per [`0000`](0000-api-coding-spec.md) #3. Bounded enums use `TextChoices`.

#### 2.1 `PDFTemplate` / `PDFTemplateVersion`

| Field                                 | Description                                                          |
| ------------------------------------- | -------------------------------------------------------------------- |
| `PDFTemplate.key`                     | Stable configuration key used by callers (`?key=`); unique           |
| `PDFTemplate.is_active`               | Whether the template can be used for new jobs                        |
| `PDFTemplateVersion.version`          | Monotonic integer, unique per template                               |
| `PDFTemplateVersion.format_config`    | `JSONField` describing document structure                            |
| `PDFTemplateVersion.data_config`      | `JSONField` describing how request data populates the structure      |
| `PDFTemplateVersion.is_active`        | Exactly one active version per template (enforced by constraint)     |

Storing configuration in the database satisfies the requirement that new document types can be introduced and refreshed without code deployment. Editing a configuration **creates a new version**; versions are immutable once used by a job, so an old job always describes what was actually rendered.

#### 2.2 `PDFJob`

| Field                | Description                                                            |
| -------------------- | ---------------------------------------------------------------------- |
| `id`                 | Job identifier returned to the caller                                  |
| `key`                | Configuration key requested                                            |
| `template_version`   | Version actually used for generation                                   |
| `tenant_id`          | Tenant that requested generation                                       |
| `requested_by`       | User who requested the job; the only user who reaches it through the API (Access) |
| `organization`       | Optional organization passed to `apps.files` on upload; grants nothing |
| `entity_id`          | Optional business entity the document belongs to (searchable)          |
| `status`             | See #3                                                                 |
| `reuse_key`          | Deterministic hash used for regeneration avoidance (#7)                |
| `request_data`       | Request payload required by the worker, minus authorization headers    |
| `file_ids`           | `JSONField(list)` of `apps.files` file identifiers                     |
| `total_count`        | Number of documents/records expected (1 for single generation)         |
| `completed_count`    | Successfully generated records                                         |
| `failed_count`       | Failed records                                                         |
| `error_code`         | Short machine-readable failure reason                                  |
| `error_message`      | Safe, non-sensitive failure description                                |
| `queued_at` / `started_at` / `completed_at` | Lifecycle timestamps                            |

Indexes: `(tenant_id, key, entity_id)`, `(reuse_key)`, `(status)`.

`file_ids` holds **only** identifiers returned by `apps.files`. No bucket, key, path or URL is stored here.

#### 2.3 `PDFJobRecord`

One row per bulk chunk/record: `sequence`, `status`, `file_id`, `error_message`. Unique on `(job, sequence)`. Enables per-chunk retry, partial success reporting, and cancellation checks.

### 3. Job status lifecycle

```text
CREATED ──> QUEUED ──> PROCESSING ──> COMPLETED
                             │
                             ├──> PARTIAL_SUCCESS   (bulk: some records failed)
                             └──> FAILED

CREATED / QUEUED / PROCESSING ──> CANCELLED
```

* `PARTIAL_SUCCESS` is only reachable for bulk jobs with more than one record.
* Terminal states are `COMPLETED`, `PARTIAL_SUCCESS`, `FAILED`, `CANCELLED`.
* Transitions are performed through a small helper on the model so invalid transitions raise rather than silently overwrite.

### 4. APIs

Mounted under the versioned API namespace (`/api/v1/pdf/...`) per [`0000`](0000-api-coding-spec.md) #7, with `drf-spectacular` annotations and the `pdf` tag. All responses carry the standard `meta` envelope.

| Method | Path                          | Purpose                                            |
| ------ | ----------------------------- | -------------------------------------------------- |
| POST   | `/api/v1/pdf/jobs/`           | Create a generation job (async)                    |
| GET    | `/api/v1/pdf/jobs/`           | Search jobs by `entity_id`, `key`, `tenant_id`, `status` |
| GET    | `/api/v1/pdf/jobs/{id}/`      | Retrieve one job                                   |
| POST   | `/api/v1/pdf/jobs/{id}/cancel/` | Request cancellation                             |
| POST   | `/api/v1/pdf/render/`         | Synchronous render, returns bytes, nothing stored  |
| GET    | `/api/v1/pdf/jobs/{id}/download/` | Download a generated document                  |
| DELETE | `/api/v1/pdf/jobs/{id}/`      | Delete the job's generated documents               |

#### 4.1 Create job

```json
POST /api/v1/pdf/jobs/
{
  "key": "case-summons",
  "tenant_id": "kl",
  "entity_id": "case-123",
  "locale": "en_IN",
  "data": { "...": "caller supplied payload" },
  "force_regenerate": false
}
```

Response (`202 Accepted`):

```json
{
  "id": "job-uuid",
  "key": "case-summons",
  "tenant_id": "kl",
  "entity_id": "case-123",
  "status": "QUEUED",
  "file_ids": [],
  "total_count": 1,
  "created_at": "2026-09-22T10:30:00+05:30",
  "completed_at": null,
  "allowed_actions": ["cancel"],
  "meta": { "...": "standard envelope" }
}
```

If an eligible completed job already exists for the computed reuse key and `force_regenerate` is false, the existing job is returned with `200 OK` and `reused: true`.

Flow:

```text
POST /api/v1/pdf/jobs/
        │
        ▼
Validate payload (serializer)
        │
        ▼
Resolve active PDFTemplateVersion for key
        │
        ▼
Template open to the API? (403 E04012 if not, Access PD-3)
        │
        ▼
Compute reuse_key
        │
        ├── Reusable job found ──> return existing job (200, reused=true)
        │
        └── Not found
                │
                ▼
        Create PDFJob (CREATED -> QUEUED) inside transaction.atomic()
                │
                ▼
        Enqueue Dramatiq actor after commit
                │
                ▼
        Return job id (202)
```

#### 4.2 Search / retrieve job

`GET /api/v1/pdf/jobs/?entity_id=case-123` returns the caller's own jobs for a business entity; `GET /api/v1/pdf/jobs/{id}/` returns one of the caller's jobs. Every job endpoint reaches only the caller's own jobs (Access). Callers poll retrieve to learn when `file_ids` are available. List responses use the project default page-number pagination and `-created_at` ordering.

#### 4.3 Synchronous render

```json
POST /api/v1/pdf/render/
{
  "key": "case-summons",
  "tenant_id": "kl",
  "data": { "...": "" }
}
```

Returns `application/pdf` bytes. No `PDFJob` row is created and **nothing is sent to `apps.files`**. This endpoint exists for small, interactive, latency-tolerant documents only; it must enforce a hard timeout and reject configurations flagged as bulk-only or known to require external API fan-out. Limits are listed under open questions.

#### 4.4 Download and delete

Download and delete do not re-implement storage. They delegate to `apps.files`:

* Download resolves `PDFJob.file_ids` (or `PDFJobRecord.file_id` when `sequence` is supplied) and streams content obtained from the File Storage Service content accessor.
* Delete asks the File Storage Service to remove the referenced documents and then clears `file_ids` / marks the job as no longer downloadable.

Because [`0014`](0014-file-storage-service.md) currently lists deletion and content access as open items, this module depends on those being added there. Until they exist, `apps.pdf` must not delete objects directly from object storage — see #6.

#### 4.5 Error codes

Errors use the standard shape of [`0000`](0000-api-coding-spec.md) #9.1.
Validation, authentication, not-found and throttling use the common `E00…`
codes; this module's codes (domain `04`) are defined in `apps/pdf/errors.py`.
A `PDFError.code` (#13, `PDF_TEMPLATE_NOT_FOUND` …) is the reason recorded on
`PDFJob.error_code` and in logs; `errors.api_error()` maps it to the API code
below and keeps its `safe_message`.

| Code | Failure code | Status | Raised when |
| --- | --- | --- | --- |
| `E04001` | `PDF_TEMPLATE_NOT_FOUND` | 404 | no active template version for `key` |
| `E04002` | `PDF_INVALID_REQUEST_DATA` | 400 | `data` fails the template's `request_schema`; `field` = `data` |
| `E04003` | `PDF_SYNC_RENDER_NOT_ALLOWED` | 400 | template is bulk, uses `external_api` mappings or sets `sync_render: false` (#4.3) |
| `E04004` | `PDF_SYNC_RENDER_TIMEOUT` | 504 | synchronous render exceeded `PDF_SYNC_RENDER_TIMEOUT_SECONDS` |
| `E04005` | `PDF_INVALID_TRANSITION` | 409 | cancelling a terminal job |
| `E04006` | — | 409 | deleting the documents of a job that is not terminal |
| `E04007` | — | 404 | download: no document at that `index`/`sequence`, or it no longer exists |
| `E04008` | `PDF_DEPENDENCY_UNAVAILABLE` | 503 | a mapping dependency failed during a synchronous render |
| `E04009` | `PDF_STORAGE_UNAVAILABLE` | 502 | the File Storage Service failed, e.g. some documents could not be deleted (retry the request) |
| `E04010` | `PDF_INVALID_CONFIG` | 500 | the stored template configuration is invalid |
| `E04011` | `PDF_RENDER_FAILED` | 500 | the renderer failed on a validated configuration |

* An unknown job id, and another user's job id, are the common not-found
  (`E00105`), so ids cannot be probed (#13). `PDF_JOB_NOT_FOUND` maps there too.
* Serializer checks on `data` use the common codes: not a JSON object is
  `E00012`, over `PDF_MAX_REQUEST_DATA_BYTES` is `E00006`, both on `data`.
* Any other `PDFError` reaching a view is `500 E00100`. The signing errors of
  #14.3 never reach a PDF endpoint.

### 5. Generation pipeline

The worker performs:

```text
PDFJob (QUEUED)
   │
   ▼
Re-load job, check status (idempotency / cancellation)
   │
   ▼
Load format_config + data_config from PDFTemplateVersion (cached)
   │
   ▼
Build render context via DataMapper
   │      ├── DirectMapper          (JSONPath, strings, arrays, columns, lists, labels, case transforms)
   │      ├── ExternalAPIMapper     (GET/POST, dynamic params, JSONPath on response)
   │      ├── DerivedMapper         (computed/functional values)
   │      ├── FormattingMapper      (dates, numbers)
   │      ├── LocalizationMapper    (tenant/module/locale lookups)
   │      ├── ImageMapper           (fetch + normalize images)
   │      └── QRMapper              (resolve value -> QR image)
   │
   ▼
Render template fragments (text placeholders)
   │
   ▼
Render document -> PDF bytes (PDFRenderer)
   │
   ▼
Merge / split if required
   │
   ▼
Persist via apps.files -> file_id           (see #6)
   │
   ▼
Update PDFJob (file_ids, counts, status, completed_at)
```

`DataMapper` is a facade:

```text
DataMapper.map(data_config, request_data, context) -> dict
```

Each sub-mapper handles exactly one declared mapping type and is unit tested in isolation with fixture configurations, so mapping behaviour is pinned by tests rather than implied by the renderer.

External API mapping uses the project's standard HTTP client with an explicit connect/read timeout, bounded retries (#10), and propagation of tenant/locale/correlation context (#12). It must never be given unbounded concurrency; per-job fan-out is capped by configuration.

### 6. Document persistence (File Storage Service integration)

This module does **not** implement storage. All generated bytes are handed to the File Storage Service defined in [`0014`](0014-file-storage-service.md), which owns object storage, metadata, tags and paths.

```mermaid
sequenceDiagram
    participant W as Dramatiq worker (apps.pdf)
    participant R as PDFRenderer
    participant F as apps.files (0014)
    participant DB as Database

    W->>R: render(document_model)
    R-->>W: PDF bytes
    W->>F: upload_file(payload)
    F-->>W: file_id
    W->>DB: PDFJob.file_ids += [file_id], status = COMPLETED
```

Rules for the integration:

* `apps.pdf` calls the in-process service functions `upload_file()`, `get_file()` and the content accessor described in [`0014`](0014-file-storage-service.md) #2/#6. It must not import `apps.files.storage` or touch the storage backend directly.
* Uploads are made with `file_type` = the PDF document type from the `FileType` enum, `user_id` = the requesting user or the system actor used for background generation, `organization_id` = the organization derived from request context when available.
* Tags are used to make generated documents discoverable, for example `pdf`, the template `key`, and the `entity_id`.
* The only thing persisted in `apps.pdf` is the returned `file_id` (in `PDFJob.file_ids` / `PDFJobRecord.file_id`). Buckets, keys and storage paths remain internal to `apps.files`.
* Download and delete in #4.4 are thin pass-throughs to the File Storage Service. Any capability `apps.pdf` needs and `0014` does not yet expose (content streaming, deletion) must be added to `apps.files` as a service function rather than re-implemented here.
* A job is only marked `COMPLETED` after `upload_file()` has returned a `file_id`. If the upload fails, the record/job fails (or retries per #10) and no `file_id` is recorded.
* Wherever a future iteration of `0014` gains a REST layer, `apps.pdf` still uses the service functions; it does not call the file APIs over HTTP.

### 7. Regeneration avoidance

Reuse is **version-aware** so that a configuration change makes older documents stale automatically.

```text
reuse_key = hash(
    tenant_id
    + key
    + entity_id
    + template_version.version
    + canonicalized significant request data
)
```

Behaviour:

* A new request that matches an existing `COMPLETED` job's `reuse_key` returns that job and its `file_ids` instead of generating again.
* A bumped `PDFTemplateVersion.version` changes the hash, so the document is regenerated on next request.
* `force_regenerate: true` always creates a new job.
* `CANCELLED`, `FAILED` and `PARTIAL_SUCCESS` jobs are never reused.
* Which request fields are "significant" is declared in `data_config`, so callers cannot accidentally break reuse with volatile fields such as timestamps.

### 8. Rendering

Rendering is defined behind an interface so the concrete library is an implementation detail:

```text
class PDFRenderer:
    def render(self, document, context) -> bytes
```

Requirements on the default pure-Python renderer:

* Text blocks, headings, styled runs, tables (including column widths and repeated headers), lists, images, QR images, page headers/footers, page breaks, margins and page size/orientation.
* Registered custom fonts, including the Indic fonts required by localized documents. Fonts are declared in a single `PDF_FONTS` mapping in `apps.pdf.renderer.fonts` and shipped with the app.
* Deterministic output for the same input, so tests can assert on structure.
* Merge and split operations for bulk and multi-part documents.

`format_config` is a **renderer-neutral document description** owned by this spec: it describes blocks, tables, styles and page setup, not the API of any particular rendering library. This keeps configurations portable if the rendering library is ever swapped. The formal `format_config` JSON schema is finalized during implementation and validated on save (#9). The specific Python rendering library is listed under open questions; the interface above keeps that choice reversible.

### 9. Configuration loading

```text
PDFConfigLoader.load(key) -> (format_config, data_config, template_version)
PDFConfigLoader.load_version(template_version_id)
```

* Configuration is read from the database, cached in the Django cache (Redis, per [`0012`](0012-redis-caching.md)) keyed by `template_version.id`.
* Cache entries are immutable because versions are immutable; activating a new version changes the lookup for `key`, so no manual invalidation of old entries is needed. The `key -> active version` lookup is invalidated on save.
* `format_config` and `data_config` are validated on save (admin/serializer level) so invalid configuration is rejected at authoring time rather than inside a worker.
* No runtime reload endpoint and no restart is required: adding or activating a version takes effect for new jobs immediately.

### 10. Background processing, idempotency and retry

Actors live in `apps/pdf/tasks.py`:

```text
generate_pdf(job_id)                 # single document
generate_bulk_pdf(job_id)            # plans chunks, fans out
generate_pdf_record(job_id, sequence)# one bulk chunk
finalize_bulk_pdf(job_id)            # merge + aggregate status
```

Rules:

* Enqueue **after** the database transaction commits, using `transaction.on_commit(...)`, so a worker never sees a missing row.
* Actors receive identifiers only. Large payloads stay in `PDFJob.request_data` / the database; they are never pushed through the broker.
* Actors are idempotent: they re-read the job, return immediately if it is already in a terminal state, and use `select_for_update` (or a status-conditional update) to claim work so duplicate deliveries do not produce duplicate documents.
* Retry is **dependency-specific**, not global:

  | Failure                                   | Behaviour                     |
  | ----------------------------------------- | ----------------------------- |
  | External API / localization timeout, 5xx  | Retry with backoff (bounded)  |
  | File Storage Service transient failure    | Retry with backoff (bounded)  |
  | Image download failure                    | Retry, then configurable fail or placeholder |
  | Database connectivity                     | Retry with backoff            |
  | Invalid configuration / schema error      | No retry, job `FAILED`        |
  | Invalid request data                      | No retry, job `FAILED`        |
  | Renderer error on valid config            | Retry once, then `FAILED`     |

* Exhausted retries move the job (or record) to `FAILED` with an `error_code` and a sanitized `error_message`.

### 11. Bulk generation

```text
Create bulk PDFJob
      │
      ▼
Split records by max-records-per-document
      │
      ├── PDFJobRecord 1 ──> generate_pdf_record
      ├── PDFJobRecord 2 ──> generate_pdf_record
      └── PDFJobRecord N ──> generate_pdf_record
      │
      ▼
finalize_bulk_pdf: merge if configured
      │
      ▼
Persist result(s) via apps.files
      │
      ▼
COMPLETED / PARTIAL_SUCCESS / FAILED
```

* `PDF_MAX_RECORDS_PER_DOCUMENT` controls chunking: 1000 records at 100 per document produces 10 chunks.
* Chunks run in parallel across Dramatiq workers, bounded by `PDF_BULK_MAX_PARALLEL_CHUNKS`.
* Each chunk updates its own `PDFJobRecord`, so a failed chunk can be retried without regenerating the whole job.
* If some chunks succeed and others exhaust retries, the parent job becomes `PARTIAL_SUCCESS` with `completed_count` / `failed_count` and the successfully produced `file_ids`. Whether merge should still happen for a partial job is listed under open questions.

### 12. Cancellation

* `POST /api/v1/pdf/jobs/{id}/cancel/` sets `status = CANCELLED` if the job is in `CREATED`, `QUEUED` or `PROCESSING`; terminal jobs return a conflict response.
* Workers check cancellation at chunk boundaries and before persisting output:

```text
if job.status == PDFJobStatus.CANCELLED:
    return
```

* Already-running chunks are allowed to finish their in-flight work but their output is not persisted and no further chunks are scheduled.
* Documents already persisted for a cancelled job are cleaned up through the File Storage Service delete path (#6).

### 13. Request context, authentication and security

* Every endpoint runs the default gates of [`0040`](0040-access-control.md) #2 (signed in, registration finished, not awaiting approval, current terms), and every job endpoint reaches only the caller's own jobs, with no staff override. The Access section is the source of truth.
* The module captures and propagates tenant id, user identity, locale and correlation/request id to external API calls, localization lookups and log records.
* Authorization headers/tokens are **never** persisted in `PDFJob.request_data`; the worker re-acquires service credentials from configuration.
* `error_message` must not contain tokens, full external payloads, or personal data.
* Rendered documents are treated as potentially sensitive: access goes through the job download endpoint and the File Storage Service, not through predictable public URLs.

### 14. Signing primitives (consumed by [`0015`](0015-cdac-esign.md))

Location: `apps.pdf.services.signing`. Two synchronous, in-process functions,
called directly by `apps.esign`:

```text
prepare_for_signing(document: bytes, placeholder: dict) -> PreparedDocument
embed_signature(prepared_document: bytes, pkcs7: bytes, field_name: str) -> bytes
```

`PreparedDocument` carries `prepared_document` (bytes), `document_hash` (hex
digest) and `field_name` (the signature field that was created).

Boundary rules:

* **No job, no storage, no key material.** These functions create no `PDFJob`
  row, never call `apps.files`, and never see a private key, certificate, PIN or
  ESP payload. Bytes in, bytes out. The caller stores the results and owns the
  transaction lifecycle.
* They are **not** exposed over REST. eSign is an in-process consumer; adding an
  HTTP surface would make a signing primitive publicly reachable for no benefit.
* They are independent of the template/rendering pipeline (#5) and of
  `format_config`: the input is an arbitrary existing PDF, not a rendered one.

#### 14.1 `prepare_for_signing`

1. Validate the input: parses as a PDF, not encrypted or password protected,
   within `PDF_MAX_SIGN_INPUT_BYTES`, and the requested page exists.
2. Create a signature field at the requested placement and reserve an empty
   signature container of `PDF_SIGNATURE_CONTAINER_BYTES`.
3. Compute the digest over the resulting PDF ByteRange using
   `PDF_SIGNATURE_HASH_ALGORITHM` and return it as a lowercase hex string.
4. Return the prepared bytes unchanged thereafter — the prepared document must be
   stored and later passed back verbatim, because the hash is only valid for
   those exact bytes.

`placeholder` schema (validated; unknown keys rejected):

```json
{
  "page": 1,
  "x": 380, "y": 60, "width": 160, "height": 60,
  "reason": "Approved",
  "location": "District Court, Ernakulam",
  "signer_name": "Presiding Officer"
}
```

A negative `page` addresses pages from the end (`-1` = last page). Coordinates
are in PDF points from the bottom-left of the page and must lie inside the page
box. The appearance drawn into the field is a simple text block built from
`signer_name`, `reason` and `location`; nothing is fetched or localized here.

#### 14.2 `embed_signature`

1. Validate that `prepared_document` contains exactly one empty reserved
   container matching `field_name`, and that `pkcs7` fits inside it.
2. Insert the PKCS#7 blob into the reserved container without re-writing or
   re-compressing any other byte, so the ByteRange digest stays valid.
3. Return the signed PDF bytes.

Rules:

* **Incremental update only.** If the document already carries signatures, they
  must remain valid; the module must never rewrite or flatten an already signed
  document.
* A PKCS#7 blob larger than the reserved container is an error, never a silent
  re-preparation — re-preparing would change the hash the ESP already signed.
* The function is pure and deterministic: the same prepared document and blob
  always produce the same output, which is what makes the eSign callback safe to
  replay.

#### 14.3 Errors

`PDFSigningError` subclasses, mapped by the caller to its own failure codes:
`PDFNotParsable`, `PDFEncrypted`, `PDFPageOutOfRange`, `PDFInvalidPlaceholder`,
`PDFSignatureFieldMissing`, `PDFSignatureContainerTooSmall`. Messages must not
include document content.

### 15. Configuration settings

New settings read in `config.settings.base` from environment variables, documented in `.env.example`, `.env.prod.example` (where required in production) and `README.md`:

```text
PDF_EXTERNAL_API_TIMEOUT_SECONDS
PDF_EXTERNAL_API_MAX_RETRIES
PDF_IMAGE_DOWNLOAD_TIMEOUT_SECONDS
PDF_IMAGE_MAX_BYTES
PDF_MAX_RECORDS_PER_DOCUMENT
PDF_BULK_MAX_PARALLEL_CHUNKS
PDF_SYNC_RENDER_TIMEOUT_SECONDS
PDF_CONFIG_CACHE_TIMEOUT_SECONDS
PDF_LOCALIZATION_BASE_URL
PDF_LOCALIZATION_CACHE_TIMEOUT_SECONDS
PDF_SIGNATURE_CONTAINER_BYTES
PDF_SIGNATURE_HASH_ALGORITHM
PDF_MAX_SIGN_INPUT_BYTES
```

Signing settings (#14):

| Setting | Default | Notes |
| --- | --- | --- |
| `PDF_SIGNATURE_CONTAINER_BYTES` | `16384` | reserved container size; must exceed the largest PKCS#7 blob the ESP returns, with margin |
| `PDF_SIGNATURE_HASH_ALGORITHM` | `SHA256` | must agree with the algorithm the consumer declares to its ESP ([`0015`](0015-cdac-esign.md) #11.1 enforces this via a system check) |
| `PDF_MAX_SIGN_INPUT_BYTES` | — | guard against signing very large PDFs in-process |

### 16. Observability

* Structured log lines per job with job id, key, template version, tenant, status transition and duration.
* Counters/timers for jobs created, reused, completed, failed, cancelled; per-dependency latency for external API, localization, render and file persistence.
* Slow-render and retry-exhaustion events logged at warning level with the `error_code`.
* Signing primitives log only the operation, page, container size and outcome — never document bytes, hashes of unrelated data, or PKCS#7 content.

### 17. Affected files

Initial implementation is expected to add:

```text
apps/pdf/__init__.py
apps/pdf/apps.py                     # name = "apps.pdf"
apps/pdf/models.py
apps/pdf/serializers.py
apps/pdf/views.py
apps/pdf/urls.py
apps/pdf/admin.py
apps/pdf/tasks.py
apps/pdf/services/*.py               # includes services/signing.py
apps/pdf/services/mapping/*.py
apps/pdf/renderer/*.py
apps/pdf/migrations/__init__.py
apps/pdf/tests/__init__.py
apps/pdf/tests/test_config_loader.py
apps/pdf/tests/test_direct_mapping.py
apps/pdf/tests/test_external_api_mapping.py
apps/pdf/tests/test_localization.py
apps/pdf/tests/test_qr_generation.py
apps/pdf/tests/test_image_mapping.py
apps/pdf/tests/test_renderer.py
apps/pdf/tests/test_reuse.py
apps/pdf/tests/test_signing.py
apps/pdf/tests/test_tasks.py
apps/pdf/tests/test_bulk.py
apps/pdf/tests/test_api.py
```

and to update:

```text
config/settings/base.py       # INSTALLED_APPS += ["apps.pdf"], PDF_* settings
config/urls.py                # include apps.pdf urls under /api/v1/
.env.example
.env.prod.example
README.md
```

The content accessor and delete function this module depends on are specified in [`0014`](0014-file-storage-service.md) #6.1/#6.2; if missing, they are added in `apps/files/services.py` as an amendment to that spec, not duplicated here.

### 18. Testing

* **Unit:** each mapper (direct/JSONPath, external API, derived, formatting, localization, image, QR), reuse-key computation, status transitions, config validation.
* **Renderer:** text, tables, images, QR, fonts, page breaks, headers/footers, merge and split.
* **Integration:** `create job -> worker -> apps.files -> job COMPLETED` with external services mocked and a fake/in-memory file storage backend.
* **API:** create (new and reused), search by job id and entity id, retrieve, cancel, synchronous render, download, delete; response shape including `meta`; pagination on search. Access is covered by the matrix test of the Access section (PD-7).
* **Bulk:** below max records, exactly max records, above max records, multiple chunks, failed chunk, chunk retry, cancellation mid-run, partial success.
* **Failure:** file persistence failure leaves no `file_id` and no `COMPLETED` status; invalid configuration does not retry; duplicate task delivery produces exactly one document.
* **Signing (#14):** container reserved and hash computed over the ByteRange; hash is stable for the same prepared bytes and changes when the document changes; embedding produces a PDF whose signature verifies against the reserved ByteRange; an over-sized PKCS#7 is rejected rather than re-prepared; an already signed document keeps its earlier signature valid; encrypted PDF, non-PDF input, out-of-range page and invalid placeholder each raise the documented error; no `PDFJob` row and no `apps.files` call is made.

Quality checks before committing:

```bash
cd src && DJANGO_SETTINGS_MODULE=config.settings.test pytest
cd src && ruff check . && ruff format .
cd src && python manage.py check
```

---

## Access

In the format of [0040](0040-access-control.md) #5. The rules there (A-1 to
A-11) apply; this section says only what is particular to the PDF service. It
covers every endpoint `apps.pdf` serves (`apps/pdf/urls.py`).

The PDF service owns no case, order or application. It renders whatever data
the caller sends, through a template the caller names. A **job** belongs to the
user who requested it (`PDFJob.requested_by`), not to a case: `entity_id` is a
free label the caller chooses and grants nothing. So every row that reads or
acts on a job states one rule, the caller's own jobs (`✓ own rows`), and a case
relationship or court action adds nothing to it. The Clerk column states the
same rule, for the reason [0010](0010-simple-requests-flow.md) gives for
requests: a job is the clerk's own, not shared through an office (0040 #3.1).

Documents of a case are not served here. Modules render their own documents
in-process and serve them through their own endpoints, which their own access
tables cover (A-11):

| Document | Rendered by | Served by, and its access table |
| --- | --- | --- |
| Complaint PDF (`case-complaint`) | `apps.cases.services.complaint_pdf` (`render_sync` in-process) | `cases/{id}/complaint-pdf/…`, [0021](0021-case-filing-api.md) |
| Application PDF (`application-default` and per-type templates) | `apps.applications.services.rendering` (in-process) | `applications/{id}/…`, [0033](0033-applications.md) |
| Signing primitives (#14) | called in-process by `apps.esign` | no endpoint; signing rows are in [0015](0015-cdac-esign.md) |

### Court actions

None. This module declares no court action and checks none. Court staff call
it as any other signed-in user, and reach only their own jobs.

### Access table

No endpoint opts out of the default gates (0040 #2), and none adds
`IsCourtEmployee`: no route is a court collection. Every row is also refused,
before the row's own rule, by the default gates: `403 E00102` (anonymous: the
first authentication class, Session, sends no `WWW-Authenticate` header, so DRF
answers `403`, not `401`),
`403 E01006` (registration not finished), `403 E00104` (advocate or clerk
`PENDING` or `REJECTED`), `403 E01007` (current terms not accepted; employees
are not asked, spec 0042).

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Render without storing | `POST pdf/render/` | any user, API templates only (PD-3) | any user, API templates only | any user, API templates only | any user, API templates only | any user, API templates only | any user, API templates only | `404 E04001`; `403 E04012` (PD-3); `400 E04002`, `E04003`, `E00012`, `E00006`; `504 E04004`; `503 E04008` | — (Q 20) |
| Create a job | `POST pdf/jobs/` | any user, API templates only (PD-3) | any user, API templates only | any user, API templates only | any user, API templates only | any user, API templates only | any user, API templates only | `404 E04001`; `403 E04012` (PD-3); `400 E04002`, `E00012`, `E00006` | — (Q 20) |
| Read own jobs | `GET pdf/jobs/`, `pdf/jobs/{id}/` | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | `404 E00105`; `400 E00005` (unknown `status` filter) | — |
| Download a document | `GET pdf/jobs/{id}/download/` | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | `404 E00105`; `404 E04007`; `400 E00001`, `E00009` (`sequence` / `index`) | — |
| Cancel | `POST pdf/jobs/{id}/cancel/` | ✓ own rows, not terminal | ✓ own rows, not terminal | ✓ own rows, not terminal | ✓ own rows, not terminal | ✓ own rows, not terminal | ✓ own rows, not terminal | `404 E00105`; `409 E04005` | — |
| Delete the documents | `DELETE pdf/jobs/{id}/` | ✓ own rows, terminal | ✓ own rows, terminal | ✓ own rows, terminal | ✓ own rows, terminal | ✓ own rows, terminal | ✓ own rows, terminal | `404 E00105`; `409 E04006`; `502 E04009` | — |

- **Not served:** `PUT` and `PATCH pdf/jobs/{id}/` answer `405 E00106` to a caller past the gates. `urls.py` uses `SimpleRouter` (PD-6), so there are no `.json`-style format-suffix routes and no second API root; `apps.api`'s router answers `api/v1/`.
- **Own rows:** `PDFJob.objects.owned_by(user)` filters by `requested_by`. Every detail action resolves its job through `get_object()` on that queryset, and `cancel_job` and `delete_job_documents` check it again inside their own reads, so a race with the view's lookup cannot reach another user's job. Another user's job id and an unknown id give the same `404 E00105` (A-1). A job created in-process with no user (`requested_by` empty) is reachable by nobody through the API.
- **Any user:** the render and create rows are open to every caller past the gates, with no relationship, because the caller supplies all the data. No PRD asks for these endpoints (Q 20). They accept only templates with `api_enabled` (PD-3). The seeded `case-complaint` and `application-default` are off the API and answer `403 E04012`, so no signed-in user can render the court application or complaint layout with made-up parties through these endpoints.

### Visibility notes

- **Lists:** `GET pdf/jobs/` filters by `requested_by = user`, then by the `entity_id`, `key`, `tenant_id` and `status` filters. No filter widens it: `?entity_id=` of a case the caller is a party to shows only the caller's own jobs for it.
- **Reuse never crosses users:** `find_reusable_job` looks only at the requester's own completed jobs. The same request from a second user creates a new job (`202`), never the first user's (`200`, `reused: true`).
- **Hidden fields:** none per profile. The caller sees `file_ids`, `organization_id`, the error fields and chunk detail of their own jobs only; `request_data` is never returned. `apps.files` has no access model (0014), so a `file_id` is safe only because no endpoint serves a file by id to anyone but its job's owner.
- **What a template may read** (A-1, C-2): mappings run with the service's rights, not the caller's. An `image` mapping with `source_type: file` reads any `apps.files` id, and an `external_api` mapping calls with service credentials (`PDF_SERVICE_CREDENTIALS`). A template reachable through the API that takes such an id from `data` would let any caller copy into their PDF a file or record they cannot see, an identity proof included. Neither seeded template does. PD-3 and PD-4 keep it so.
- **Outbound fetches:** with `PDF_FETCH_ALLOWED_HOSTS` empty (the default in `base.py`), an `image` URL taken from `data` may name any host (PD-4).
- **States:** cancel needs `CREATED`, `QUEUED` or `PROCESSING` (`409 E04005`); delete needs a terminal job (`409 E04006`).
- **No staff bypass:** nothing in `apps.pdf` reads `is_staff`, `is_superuser` or groups (A-10); `test_staff_and_superusers_have_no_override` pins it. System admins read jobs in the read-only `PDFJobAdmin` and edit templates in `PDFTemplateAdmin` / `PDFTemplateVersionAdmin` (0040 #9).
- **Open questions:** 20, 21, 22.

### Changes to the code

The table above was agreed first, and the changes below then brought the code
to it (0040 #8 has a module fix its code with its access section; here the
section landed first). They are implemented.

- **PD-1, authentication:** remove `authentication_classes = [SessionAuthentication, TokenAuthentication]` from `PDFJobViewSet` and `PDFRenderView`, so they use `REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"]`. `rest_framework.authtoken` is not in `INSTALLED_APPS` (Token is not wired: the `REST_FRAMEWORK` comment in `base.py`; spec 0000 #6 still lists it as a baseline default), so today a request to a PDF endpoint with no authenticated session that carries `Authorization: Token …` raises in `TokenAuthentication` and answers `500 E00100` instead of `403 E00102`. A request that `SessionAuthentication` authenticates never reaches `TokenAuthentication`, because DRF stops at the first authenticator that returns a user, so its `Token` header is ignored. `apps/core/views.py`, `apps/locations/views.py` and `apps/organizations/views.py` carry the same override; their specs fix them.
- **PD-2, one access module** (A-8): `apps/pdf/access.py` holds `visible_jobs(user)` (`PDFJob.objects.owned_by` and `services.jobs._owned` call it) and `require_api_template(key)` (PD-3), which answers `404 E04001` for a key with no active template and version, as the service does, before `403 E04012`. Views and services call it. `PDFJobSerializer` gains `allowed_actions` (`RLE-07`), built from the same checks: `download` when the job has a document, `cancel` when it is not terminal, `delete` when it is terminal and has documents. `DELETE` itself still accepts a terminal job with none and answers `200`; `allowed_actions` only hides that no-op.
- **PD-3, API templates only** (A-9): `PDFTemplate.api_enabled` (boolean, default `false`). `POST pdf/render/` and `POST pdf/jobs/` refuse a template without it with a new `403 E04012`, "This template cannot be generated through the API." The check is in the views, not in `services.jobs`: in-process callers (`render_sync`, `create_job`, `generator.render_document_with_anchors`) are not limited. The seeded `case-complaint` and `application-default` rows stay `false`: cases and applications render them in-process from their own data, after their own checks. A deployment that wants a template on the API ticks it in admin. Seeding is insert-only (spec 0025), so existing rows get `false` from the migration and nothing else changes for them. Whether the endpoints stay at all is Q 20.
- **PD-4, what an API template may read:** `PDFTemplateVersion` validation on save refuses an `api_enabled` template whose `image` mapping has `source_type: file` when the file id is taken from `data`, and any `external_api` mapping on it that uses `credentials`: every outbound call sends the request's `tenant_id` as `X-Tenant-Id`, which the caller chooses and nothing checks, so even a fixed URL is not safe. Turning `api_enabled` on runs the same check: `PDFTemplate` validation, run on save as `PDFTemplateVersion`'s is, refuses the change when the template's active version fails it, and allows it when the version passes or there is none. Any version saved or activated later goes through the version check. A reference is taken from `data` when it reads `data`, `meta`, `request`, `record` or `records`, a `direct` mapping, or an earlier target that is itself taken from `data`; anything else unknown counts as taken from `data` too (fail closed, A-9). Only values built from constants pass; a target named like a Jinja global (`dict`, `range`, ...) replaces the global, so reading that name reads the target. Tests in `apps/pdf/tests/test_models.py` cover both enablement cases. `pdf.W001` reads templates, so it runs with `check --database`. A new system check, `pdf.W001`, warns under production settings when an `api_enabled` template fetches image URLs and `PDF_FETCH_ALLOWED_HOSTS` is empty.
- **PD-5, `organization_id`:** `PDFJobCreateSerializer` accepts any `Organization` id and stores it on the job, with no check that the caller has anything to do with it. Nothing reads it for access today, and no in-tree caller sends it. It is removed from the API body; a request that sends it has it ignored, and in-process callers keep `JobRequest.organization_id`. Resolving it from the caller instead stays open (Q 21).
- **PD-6, router:** switch `urls.py` from `DefaultRouter` to `SimpleRouter`, which registers no API root and no format-suffix routes. Today `DefaultRouter` adds a second `api/v1/` root, shadowed by `apps.api`'s, that would answer if that one moved, and `.json` suffix routes no client uses.
- **PD-7, tests:** `apps/pdf/tests/test_access.py`, the matrix test of the table (0040 #10): each gate refusal with its code; own rows `✓` for a litigant, an approved advocate, an approved clerk, a court employee with and without actions; another user's job, an unknown id, `is_staff` and `is_superuser` all `404 E00105` on retrieve, download, cancel and delete; `PUT` and `PATCH` `405 E00106`; a non-API template `403 E04012` on render and create (PD-3); a `Token` header on an anonymous request (no session, no `force_authenticate`) gives `403 E00102`, not `500` (PD-1).

Files:
- `src/apps/pdf/views.py` (PD-1, PD-2, PD-3)
- `src/apps/pdf/access.py` (new), `models.py`, `services/jobs.py`, `serializers.py` (PD-2)
- `src/apps/pdf/models.py`, a migration, `admin.py`, `errors.py`, `data/seed/core/pdf/*.toml` comments (PD-3)
- `src/apps/pdf/services/validation.py`, `models.py`, `checks.py`, `tests/test_models.py` (PD-4)
- `src/apps/pdf/serializers.py` (PD-5)
- `src/apps/pdf/urls.py` (PD-6)
- `src/apps/pdf/tests/test_access.py` (PD-7)

---

## Design decisions

| #  | Decision              | Options                                          | Direction                                     |
| -- | --------------------- | ------------------------------------------------ | --------------------------------------------- |
| 1  | Rendering runtime     | In-process Python / external renderer process     | In-process Python only                        |
| 2  | Format config schema  | Library-specific dialect / renderer-neutral schema | Renderer-neutral schema owned by this spec    |
| 3  | Template engine       | Logic-less (Mustache-style) / Jinja2              | Jinja2 (Django-native)                        |
| 4  | Background processing | Celery / Dramatiq                                 | Dramatiq (project standard)                   |
| 5  | Config storage        | Files in repo / database                          | Database, versioned                           |
| 6  | Config reload         | Restart / dynamic                                 | Dynamic via new active version + cache        |
| 7  | DB access             | Raw SQL / ORM                                     | Django ORM                                    |
| 8  | Document storage      | Own storage / File Storage Service                | File Storage Service ([`0014`](0014-file-storage-service.md)) |
| 9  | Localization          | Direct integration / internal abstraction         | Internal service abstraction                  |
| 10 | Bulk processing       | Single task / fan-out                             | Fan-out with per-record rows                  |
| 11 | Regeneration          | Existence check / version-aware                   | Version-aware reuse key                       |
| 12 | Retry                 | Global / dependency-specific                      | Dependency-specific                           |
| 13 | Sync rendering        | Not offered / limited endpoint                    | Limited endpoint with hard timeout            |
| 14 | API contract          | RPC-style verbs / project REST conventions        | Project REST conventions                      |
| 15 | Signing primitives    | Owned by eSign / owned by this module             | This module (#14) — it already owns PDF bytes; eSign keeps keys and ESP flow |
| 16 | Signing surface       | REST endpoint / in-process functions              | In-process functions only                     |

---

## Open questions

1. Which Python rendering library should back `PythonRenderer`, given the required table, font and layout features?

2. What is the minimum viable `format_config` JSON schema for the first set of documents, and which layout features can be deferred?

3. Which module and document type is the first consumer, and does it need bulk generation on day one?

4. Which `FileType` enum value in [`0014`](0014-file-storage-service.md) should generated documents use, and which tags are mandatory?

5. Who is the `user_id` for documents generated by a background worker with no interactive user?

6. Does the File Storage Service need a content-streaming function, a signed URL, or both to support the download endpoint?

7. Deletion is out of scope in [`0014`](0014-file-storage-service.md) today — when will `delete_file()` be available, and should `apps.pdf` soft-delete jobs until then?

8. What are the realistic maximum bulk record counts, and what chunk size and parallelism follow from them?

9. For a bulk job with failed chunks, should the merged document be produced from the successful chunks or withheld until all chunks succeed?

10. Should a cancelled job's already-persisted documents be deleted immediately or retained for audit?

11. Which request fields count as "significant" for the reuse key, and should this be per template or global?

12. Should `PDFTemplateVersion` be editable through Django admin only, or should an authenticated configuration API be provided?

13. Which fonts and scripts must be supported initially, and where are the font files sourced and licensed from?

14. Should the synchronous render endpoint be allowed for configurations that require external API mapping at all, and what is its size/time limit?

15. Should `tenant_id` remain a plain string, or become a foreign key to an existing tenant/organization model?

16. Should localization values be cached per tenant/locale/module in Redis, and with what TTL?

17. What is the largest PKCS#7 blob the C-DAC ESP returns, so `PDF_SIGNATURE_CONTAINER_BYTES` can be fixed with margin? (Tracked as open question 5 in [`0015`](0015-cdac-esign.md).)

18. Does the chosen rendering/manipulation library support incremental update and ByteRange signing well enough for #14, or does signing need a second, purpose-specific PDF library?

19. Should signature appearance (#14.1) support an uploaded signature image in a later iteration, and would that image come from `apps.files`?

20. Does any client need the REST generation endpoints (`POST pdf/render/`, `pdf/jobs/`)? Every in-tree consumer (cases, applications, e-sign) calls the service in-process, and no PRD asks for a generic generation API. If none does, the endpoints could be removed instead of limited to API templates (Access, PD-3).

21. Should `organization_id` on job creation be dropped from the API, or derived from the caller (their courtroom, their office) instead of taken from the request (Access, PD-5)?

22. Should a template that is not open to the API answer `403 E04012` (A-2: the key is configuration, not a secret) or `404 E04001` as if it did not exist (Access, PD-3)? This spec proposes `403`.

---

## Out of scope

* Any rendering runtime outside the Django process (external renderer service, headless browser).
* Object storage implementation, buckets, storage paths, and file metadata ownership.
* eSign orchestration, ESP integration, signing keys/keystores, and Aadhaar/eKYC (owned by [`0015`](0015-cdac-esign.md)).
* Verifying or validating signatures on existing documents, LTV, and timestamp-authority integration.
* A REST surface for the signing primitives in #14.
* A template authoring UI or visual designer.
* Non-PDF output formats (DOCX, XLSX, HTML export).
* Document watermarking and redaction.
* Long-term archival or retention policy for generated documents.
