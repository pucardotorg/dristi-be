# 0015 — eSign Module and CDAC eSign Addon (`apps.esign` + `addon.cdac_esign`)

## Status

Proposed

## References

- [0002 — Audit Fields Base Model](0002-audit-fields-base-model.md) — `apps.core.models.BaseModel`
- [0012 — Redis Caching](0012-redis-caching.md) — caching/exclusion rules
- [0014 — File Storage Service](0014-file-storage-service.md) — `apps.files`, owns document persistence and the `file_id` reference
- [0016 — PDF Service](0016-pdf-services.md) — `apps.pdf`, owns signature-container preparation and PKCS#7 embedding
- [0038 — DSC Token Signing](0038-dsc-esign.md) — adds the provider registry, `GET esign/methods/` and
  `POST esign/transactions/{id}/_complete/`; their access is stated in this spec's Access section
- [0040 — Access Control](0040-access-control.md) — the rules (A-1 to A-11), the default gates (#2),
  signing as a court act (#6.4), `esign.E002` (#7) and the format of the Access section (#5)
- [0029 — Court Roles](0029-court-roles.md) #3, #6 — court actions checked by the owning modules' authorizers
- Owning modules' signing rules, which this module asks for and never repeats:
  [0021](0021-case-filing-api.md) §8 and [0041](0041-pending-tasks-and-signing-tasks.md) (case filing),
  [0039](0039-court-order.md) #8.1 (orders), [0033](0033-applications.md) (applications),
  [0028](0028-warrant-and-summons.md) #7.2 (processes)
- PRDs:
  - `court-roles.md`: `RLE-02b`, `RLE-06`, `RLE-07`, `RLE-08`, `RLE-09`.
  - `efiling-handover.md`: §3 `ROLE-08`, `SIG-03`, §18.
  - `order-generation.md`: `SGN-01`–`SGN-06`.
  - `application-lifecycle.md`: `ALC-28`.
  - `process-handover.md`: `SGN-02`, `SGN-03`, as 0028 #7.2 cites them.
  - `signing-methods.md`: `SGM-02`, `SGM-05`.

> **Scope note.** The domain (transaction lifecycle, APIs, recovery, audit) lives
> in `apps.esign`. Everything CDAC-specific (eSign 2.1 XML, XMLDSig signing,
> response parsing, gateway form contract) lives in `addon.cdac_esign` behind a
> provider interface, exactly as 0013 does for SMS. PDF manipulation
> ([`apps.pdf`](0016-pdf-services.md)) and file persistence
> ([`apps.files`](0014-file-storage-service.md)) are **separate modules of this
> project**, consumed in-process through their published service functions; this
> spec neither implements nor re-specifies them.

## Context

Dristi must let a user electronically sign a PDF (order, judgment, filing,
vakalatnama) using the C-DAC eSign ESP, which performs Aadhaar eKYC + OTP in the
user's browser and returns a PKCS#7 signature to a callback URL.

Consequences that shape the design:

- Signing is a **three-legged browser flow**: our API returns form data, the
  browser leaves Dristi for C-DAC, and C-DAC POSTs back to our callback. State
  must therefore be persisted, correlated by a transaction ID, and recoverable.
- The hash sent to C-DAC is computed over a **PDF ByteRange of a prepared PDF**
  that already reserves an empty signature container. Preparation and embedding
  belong to the PDF Service module; this module only orchestrates.
- The callback is a **browser form POST**, not a JSON API call. It cannot carry
  our session/token auth and its response must be something a browser can
  render or follow.
- C-DAC can retry or replay the callback, so processing must be idempotent and
  concurrency-safe.

## Goals

- Own the eSign transaction lifecycle, state machine, and audit trail in
  `apps.esign`.
- Expose an initiation API, a callback endpoint, a status endpoint, and a retry
  action, all following 0000.
- Keep every C-DAC wire detail inside `addon.cdac_esign`, selected by a settings
  string, so a second ESP (or a mock) is a configuration change.
- Depend on the PDF Service and File Storage modules only through interfaces.
- Verify the C-DAC response cryptographically before trusting it.
- Make duplicate callbacks, partial failures, and abandoned transactions safe
  and recoverable.

## Non-goals

- Implementing PDF parsing, ByteRange computation, signature-container
  reservation, or PKCS#7 embedding (PDF Service module).
- Implementing document storage (File Storage module).
- Aadhaar authentication, OTP handling, or any C-DAC UI.
- DSC/HSM/token-based signing, bulk signing, long-term validation (LTV),
  timestamp authority (TSA) integration, or signature verification of
  previously signed documents.
- Kafka or any new broker. Redis/Dramatiq only, and only for the sweeper.

---

## 1. Module placement and dependency direction

```text
src/
├── apps/
│   ├── core/
│   ├── esign/                     # THIS SPEC — domain, models, APIs
│   ├── pdf/                       # 0016 — PDF Service (signing primitives)
│   ├── files/                     # 0014 — File Storage Service
│   └── ...
├── addon/
│   ├── cdac_sms_gateway/          # 0013
│   └── cdac_esign/                # THIS SPEC — CDAC wire protocol
└── config/settings/base.py        # the only wiring point
```

```text
addon.cdac_esign  -- imports -->  apps.esign (provider base class, dataclasses, exceptions)
apps.esign        -- never imports --> addon.*
apps.esign        -- imports -->  apps.pdf / apps.files *service functions only*
config.settings   -- references --> "addon.cdac_esign.provider.CDACESignProvider"
```

`apps.esign` is a normal domain app (models + migrations + DRF routes).
`addon.cdac_esign` is an installed app only so it can register system checks; it
contributes no models, migrations, URLs, or admin. Deleting
`src/addon/cdac_esign/` plus its settings entries must leave `apps.esign`
working on the mock provider.

### 1.1 Layout

```text
src/apps/esign/
├── apps.py                      # name = "apps.esign"
├── models.py                    # ESignTransaction
├── serializers.py
├── views.py                     # initiate, callback, status, retry
├── permissions.py               # entity authorizer registry, check_can_sign (Access)
├── urls.py
├── admin.py
├── constants.py                 # statuses, error codes, log events
├── exceptions.py
├── providers/
│   ├── base.py                  # ESignProvider ABC + request/response dataclasses
│   ├── registry.py              # get_provider() via ESIGN_PROVIDER setting
│   └── mock.py                  # MockESignProvider (local/test default)
├── services/
│   ├── initiation.py
│   ├── callback.py
│   └── recovery.py
├── clients/
│   ├── pdf.py                   # adapter over apps.pdf signing services (0016)
│   └── files.py                 # adapter over apps.files services (0014)
├── tasks.py                     # expiry sweeper, placeholder cleanup
├── migrations/
└── tests/

src/addon/cdac_esign/
├── apps.py                      # name = "addon.cdac_esign", label = "cdac_esign"
├── provider.py                  # CDACESignProvider(ESignProvider)
├── config.py                    # CDACESignConfig, resolve_config() (cached, redacting repr)
├── request_builder.py           # <Esign> 2.1 XML
├── xml_signer.py                # enveloped XMLDSig using ASP key
├── response_parser.py           # <EsignResp> parsing
├── response_verifier.py         # XMLDSig verification against the CDAC cert
├── keystore.py                  # PKCS#12 loading from deployment secrets
├── constants.py                 # CDAC error/result codes, XML names
├── checks.py                    # Django system checks
└── tests/
```

---

## 2. End-to-end flow

```text
Dristi UI
   |  POST /api/v1/esign/_esign/  {entity, file_id, sign_placeholder}
   v
apps.esign initiation service
   |
   +-- files.get_content(file_id)                        [apps.files, 0014]
   +-- pdf.prepare_for_signing(pdf, placeholder)         [apps.pdf, 0016]
   |        -> prepared_pdf, document_hash, field_name
   +-- files.upload(prepared_pdf)    -> placeholder_file_id
   +-- ESignTransaction.objects.create(status=PENDING)
   +-- provider.build_request(transaction, hash)         [addon.cdac_esign]
   |        -> <Esign ver="2.1"> XML, XMLDSig-signed with ASP key
   v
response: {esign_url, form_fields, transaction_id, cdac_transaction_id}
   |
   v
browser auto-submits form ---> C-DAC ESP ---> Aadhaar eKYC + OTP + consent
                                                   |
                                                   v
                        POST /api/v1/esign/_signed/  (form-urlencoded, no session)
                                                   |
apps.esign callback service                        v
   +-- provider.parse_response(payload) -> ESignProviderResponse
   +-- provider.verify_response(payload)            (XMLDSig, CDAC cert)
   +-- lock transaction (select_for_update) -> status=SIGNING
   +-- files.get_content(placeholder_file_id)
   +-- pdf.embed_signature(prepared_pdf, pkcs7, field_name)
   +-- files.upload(signed_pdf) -> signed_file_id
   +-- status=SUCCESS
   v
HTTP 302 -> ESIGN_UI_REDIRECT_URL?transaction_id=..&status=SUCCESS
```

The source PDF is never modified or overwritten. Every artefact is a new
`apps.files` record with its own `file_id`.

---

## 3. Provider interface (`apps.esign.providers.base`)

```python
@dataclass(frozen=True)
class ESignInitiation:
    esign_url: str                 # ESP endpoint the browser posts to
    form_fields: dict[str, str]    # field name -> value, posted as-is
    provider_transaction_id: str   # correlation id echoed back by the ESP
    request_audit: dict            # non-sensitive request metadata to persist


@dataclass(frozen=True)
class ESignProviderResponse:
    provider_transaction_id: str
    success: bool
    signature: str | None          # base64 PKCS#7, present only on success
    signer_certificate: str | None # base64 X.509 of the signer
    error_code: str
    error_message: str
    signed_at: datetime | None
    response_audit: dict


class ESignProvider(ABC):
    name: ClassVar[str]

    @abstractmethod
    def build_initiation(self, transaction, document_hash: str) -> ESignInitiation: ...

    @abstractmethod
    def parse_response(self, payload: Mapping[str, str]) -> ESignProviderResponse: ...

    @abstractmethod
    def verify_response(self, payload: Mapping[str, str]) -> None:
        """Raise ESignResponseUntrusted if the ESP response is not authentic."""
```

Selection mirrors `MESSAGING_BACKENDS`:

```python
ESIGN_PROVIDER = "addon.cdac_esign.provider.CDACESignProvider"
# local/test default: "apps.esign.providers.mock.MockESignProvider"
```

`registry.get_provider()` resolves the string lazily with `import_string` and
caches it. An unset or unimportable provider raises
`ESignProviderNotConfigured`.

---

## 4. PDF Service and File Storage contracts consumed

Both modules are called **in-process** through their service functions, wrapped
in narrow adapters so the domain stays indifferent to their internals (and to a
future REST layer, which `apps.esign` would still not use).

### 4.1 PDF Service (`apps.pdf`, [`0016`](0016-pdf-services.md) #14)

```python
# apps/esign/clients/pdf.py — adapter over apps.pdf.services.signing
class PDFClient(Protocol):
    def prepare_for_signing(
        self, document: bytes, placeholder: dict
    ) -> PreparedDocument:
        """Reserve an empty signature container and return the ByteRange hash.

        Returns prepared_document (bytes), document_hash (hex digest over the
        PDF ByteRange, algorithm per PDF_SIGNATURE_HASH_ALGORITHM), field_name.
        """

    def embed_signature(
        self, prepared_document: bytes, pkcs7: bytes, field_name: str
    ) -> bytes:
        """Insert the PKCS#7 blob into the reserved container. Returns the signed PDF."""
```

Requirements placed on 0016 by this spec: create a signature field, reserve a
container large enough for a C-DAC PKCS#7 blob, compute the ByteRange digest,
accept a detached PKCS#7, produce a valid signed PDF, and preserve existing
signatures when a document is signed more than once (incremental update). These
are synchronous, bytes-in/bytes-out functions: no `PDFJob` row is created and
`apps.pdf` neither stores nor fetches the document.

### 4.2 File Storage Service (`apps.files`, [`0014`](0014-file-storage-service.md) #2)

```python
# apps/esign/clients/files.py — adapter over apps.files.services
class FileClient(Protocol):
    def get_metadata(self, file_id: str) -> dict: ...   # get_file(): content_type, size, ...
    def get_content(self, file_id: str) -> bytes: ...   # get_file_content()
    def upload(self, content: bytes, *, filename: str,
               file_type: str, user_id: str, organization_id: str | None,
               tags: list[str]) -> str: ...             # upload_file() -> file_id
    def delete(self, file_id: str) -> None: ...         # delete_file(), cleanup only
```

Adapter responsibilities:

- Call `upload_file()` with the single-file batch shape of [`0014`](0014-file-storage-service.md) #3 and return the one `file_id`; the domain never sees the batch envelope.
- `file_type` is `pdf` (`FileType.PDF`) for the placeholder and
  `digitally_signed` (`FileType.DIGITALLY_SIGNED`) for the signed output, passed
  as the lower-case stored values in `apps.esign.constants` (guarded by
  `esign.E007`, see [`0014`](0014-file-storage-service.md) #1.2); tags are `esign`, the `module`, and the `entity_id`, so
  artefacts are discoverable through `search_file`.
- `user_id` is `transaction.signer_id`. The callback leg has **no authenticated
  request user**, so the signer captured at initiation — not the request — is the
  actor for the signed-PDF upload; when no signer is set, the configured system
  actor is used.
- Map module exceptions to `ESignPDFError` / `ESignFileStorageError`, enforce the
  configured size limits, and never log document bytes.

This spec depends on 0014 exposing `get_file_content()` and `delete_file()`; both
are required amendments there ([`0014`](0014-file-storage-service.md) #6.1, #6.2).

---

## 5. `ESignTransaction` model

Location: `apps.esign.models`. Inherits `apps.core.models.BaseModel` (UUID pk,
`created_at`/`updated_at`/`created_by`/`updated_by`).

| Field | Type | Notes |
| --- | --- | --- |
| `organization_id` | `UUIDField(null=True, blank=True, db_index=True)` | organization the signing belongs to; nullable, since not every document is organization scoped |
| `module` | `CharField(64)` | initiating Dristi module/page |
| `entity_type` | `CharField(32, choices=EntityType, blank=True)` | what is being signed; `EntityType` enum below |
| `entity_id` | `CharField(64, blank=True, db_index=True)` | id of that entity |
| `signer` | `FK(AUTH_USER_MODEL, null=True, on_delete=PROTECT)` | user who initiated signing |
| `provider` | `CharField(32)` | `ESignProvider.name`, e.g. `cdac` |
| `provider_transaction_id` | `CharField(128)` | id sent to / echoed by the ESP; unique per `provider` (#5.2) |
| `source_file_id` | `CharField(64)` | `apps.files` id of the original PDF, never mutated |
| `placeholder_file_id` | `CharField(64, blank=True)` | `apps.files` id of the prepared PDF |
| `signed_file_id` | `CharField(64, blank=True)` | `apps.files` id of the final signed PDF |
| `sign_placeholder` | `JSONField(default=dict, blank=True)` | signature placement (#6.2) |
| `document_hash` | `CharField(128, blank=True)` | hex hash sent to the ESP |
| `signature_field_name` | `CharField(128, blank=True)` | returned by PDF Service |
| `status` | `CharField(16, choices=Status)` | #5.1 |
| `attempt_count` | `PositiveSmallIntegerField(default=1)` | ESP attempts for this document |
| `retry_of` | `FK("self", null=True, blank=True, on_delete=SET_NULL)` | previous failed/expired transaction |
| `request_audit` | `JSONField(default=dict, blank=True)` | non-sensitive request metadata |
| `response_audit` | `JSONField(default=dict, blank=True)` | ESP status/result/error, signer cert subject |
| `failure_code` | `CharField(64, blank=True)` | internal code (#10) |
| `failure_message` | `TextField(blank=True)` | safe, user-presentable detail |
| `expires_at` | `DateTimeField()` | initiation time + `ESIGN_TRANSACTION_TTL` |
| `callback_received_at` | `DateTimeField(null=True, blank=True)` | first callback |
| `completed_at` | `DateTimeField(null=True, blank=True)` | reached `SUCCESS` |

`Meta.ordering = ["-created_at"]`.

`EntityType` is a `TextChoices` enum rather than a free string, so signable
document kinds stay a bounded, reportable set:

```text
ORDER
JUDGEMENT
SUMMONS
NOTICE
WARRANT
VAKALATNAMA
APPLICATION
CASE_FILING
OTHER
```

New kinds are added to the enum with a migration; `OTHER` exists so an early
consumer is never blocked, not as a permanent home.

`organization_id` mirrors [`0014`](0014-file-storage-service.md) #1.1: a plain
nullable identifier, not a foreign key, so the eSign module does not depend on
the organization app's schema.

Neither the PKCS#7 blob, the signed XML request, the raw callback body, nor any
key material is stored on the model. `request_audit`/`response_audit` hold codes
and metadata only.

### 5.1 State machine

```text
PENDING ──callback accepted──> SIGNING ──signed PDF stored──> SUCCESS
   │                              │
   │                              └── any failure ──> FAILURE
   ├── TTL elapsed, no callback ──> EXPIRED
   └── any pre-callback failure ──> FAILURE
```

| Status | Meaning |
| --- | --- |
| `PENDING` | prepared PDF stored, ESP request issued, awaiting callback |
| `SIGNING` | callback accepted and being processed (concurrency guard) |
| `SUCCESS` | signature embedded and signed PDF stored — terminal |
| `FAILURE` | could not complete; placeholder retained for retry |
| `EXPIRED` | no callback within TTL; retryable |

Rules:

- `SUCCESS` is terminal. No transition leaves it.
- `SIGNING` is only enterable from `PENDING` under `select_for_update()`.
- `FAILURE` and `EXPIRED` never transition; **retry creates a new row** with
  `retry_of` set and the same `placeholder_file_id` (#9). This keeps
  `(provider, provider_transaction_id)` unique and preserves every attempt for
  audit.
- Transitions are enforced in a model method (`mark_signing()`, `mark_success()`,
  `mark_failed()`, `mark_expired()`); illegal transitions raise
  `ESignInvalidTransition`.

### 5.2 Constraints and indexes

- `UniqueConstraint("provider", "provider_transaction_id")` — an ESP id is only
  unique within the ESP that issued it, so the pair is the real identity.
- `CheckConstraint`: `status != SUCCESS OR signed_file_id != ""`.
- `CheckConstraint`: `status NOT IN (SIGNING, SUCCESS) OR placeholder_file_id != ""`.
- Index on `(status, expires_at)` for the sweeper.
- Index on `(entity_type, entity_id)` and `(organization_id, created_at)` for lookups.
- Non-DB invariants (placement validity, hash format) live in `clean()`.

---

## 6. APIs

All routes live in `apps/esign/urls.py`, are included under `/api/v1/`, are
tagged `esign` in Swagger, and carry the standard `meta` envelope — except the
callback, which is not a JSON API (#6.3).

### 6.1 `POST /api/v1/esign/_esign/` — initiate

Default gates ([0040](0040-access-control.md) #2). Who may start signing
which entity is decided by the entity's owning module (Access). Request:

```json
{
  "organization_id": "3b1e...",
  "module": "orders",
  "entity_type": "ORDER",
  "entity_id": "9f2c...",
  "file_id": "abc-123",
  "sign_placeholder": {
    "page": 1,
    "position": "bottom-right",
    "x": 380, "y": 60, "width": 160, "height": 60,
    "reason": "Approved", "location": "District Court, Ernakulam"
  }
}
```

Serializer validation checks only the request itself: required scalars present
(`organization_id` optional and nullable; `entity_type` a valid `EntityType` and
`entity_id` non-blank, both required, ES-2; `file_id` non-blank) and
`sign_placeholder` matches the declared schema. It does not look up the file.

The service then runs, in this order:

1. The entity type's authorizer decides whether the caller may sign this
   `file_id` for this entity (Access, ES-3). No authorizer means nobody may sign
   (`403 E03005`, A-9). The authorizer compares the `file_id` with the file the
   entity is waiting to have signed. It never reads storage, so its answer is
   the same whether the id exists or not.
2. Only after the authorizer allows the caller is the file looked up: a
   `file_id` that resolves to nothing through `get_file()` is `400 E00011` on
   `file_id`, and a `content_type` other than `application/pdf` is `400 E03003`
   on `file_id`. Page and coordinates are checked against the document when
   the PDF Service prepares it (`E03004`).

3. Once the document is prepared and stored, the authorizer is asked again,
   in the transaction that creates the row, with the entity locked by the
   owning module's registered `lock` (Access, the authorizer contract): the
   entity may have left signing meanwhile (a case returned to draft, switched
   to paper or deleted). A refusal there creates no row, deletes the stored
   copy, and is the same `403 E03005` or `404 E00105`.

A caller who may not sign the entity therefore gets `404 E00105` or
`403 E03005` for every `file_id`. They cannot learn whether a file exists, its
type or its page count (Access, ES-11). `organization_id` is a label stored on
the row, never an input to the access decision: an authorizer finds the court
from the entity itself.

Response `201`:

```json
{
  "transaction_id": "0f9d...",
  "provider_transaction_id": "orders-0f9d...",
  "expires_at": "2026-09-22T18:10:00+05:30",
  "esign_url": "https://esign.cdac.in/...",
  "form_method": "POST",
  "form_fields": {
    "eSignRequest": "<signed XML, raw>",
    "aspTxnID": "orders-0f9d...",
    "Content-Type": "application/xml"
  },
  "meta": { "timestamp": "...", "app_version": "...", "spec_version": "1.0" }
}
```

The UI treats `form_fields` as opaque and posts them verbatim to `esign_url`.
No provider-specific knowledge in the client.

### 6.2 `GET /api/v1/esign/transactions/{id}/` — status

Default gates; scoped to the transaction's signer (`signer = user`). Anyone
else, the owning module's other users included, is told it does not exist
(`404 E00105`, Access). Returns status,
`signed_file_id` when `SUCCESS`, `failure_code`/`failure_message`
otherwise. This is the endpoint the UI polls after the browser returns, and it
is the only supported way for a client to learn the outcome. Excluded from
caching (per [`0012`](0012-redis-caching.md)) because it is read-after-write on a
volatile row.

### 6.3 `POST /api/v1/esign/_signed/` — ESP callback

- `AllowAny`, `@csrf_exempt`, authentication classes emptied. Trust comes from
  the response signature, not from the caller. This is the "provider callback,
  signature-verified" opt-out from the default gates allowed by
  [0040](0040-access-control.md) #2, and the only one in this module (Access).
- Accepts `application/x-www-form-urlencoded` (and `application/xml`), because
  C-DAC posts a browser form.
- The transaction is identified **only** from the verified ESP response. Any
  client-supplied `file_id`, transaction id, or redirect target in the query
  string is ignored.
- Response is a `302` to `ESIGN_UI_REDIRECT_URL` with
  `transaction_id` and `status` query parameters (allow-listed host, configured
  server-side — never taken from the request). If no redirect URL is configured,
  return a minimal HTML page. A JSON `meta` envelope is explicitly not used
  here; this is documented in the Swagger annotation.
- Throttled per IP, and payload size limited, since the endpoint is public.

### 6.4 `POST /api/v1/esign/transactions/{id}/_retry/` — retry

Default gates; only the transaction's signer (`404 E00105` for anyone else).
Creates a new transaction from a `FAILURE`/`EXPIRED` one, reusing
the existing placeholder PDF (re-prepared if it is gone, #9), and returns the same body as #6.1. Rejects retry
of `PENDING`/`SIGNING`/`SUCCESS` rows and enforces `ESIGN_MAX_ATTEMPTS`. The
entity type's authorizer is asked again, for the signer and the original
`source_file_id`, in the transaction that creates the new row and with the
entity locked, as #6.1 step 3: a signer who has since lost
the right (relationship ended, A-4; action withdrawn; the entity moved on) is
refused with `403 E03005`, or `404 E00105` if they can no longer see the entity.

---

## 7. CDAC wire contract (`addon.cdac_esign`)

### 7.1 Request XML (eSign API 2.1)

```xml
<Esign ver="2.1" sc="Y" ts="2026-09-22T17:40:03" txn="orders-0f9d..."
       ekycId="" ekycIdType="A" aspId="ASP-ID" AuthMode="1"
       responseSigType="pkcs7" responseUrl="https://.../api/v1/esign/_signed/">
  <Docs>
    <InputHash id="1" hashAlgorithm="SHA256"
               docInfo="Order 9f2c...">HEX_HASH</InputHash>
  </Docs>
</Esign>
```

- `ver="2.1"`, `hashAlgorithm="SHA256"`, `AuthMode="1"` (Aadhaar OTP),
  `ekycIdType="A"`, `responseSigType="pkcs7"`, `sc="Y"` (consent) are the
  defaults; each is a config key so C-DAC can change them without code changes.
- `ts` is IST, `yyyy-MM-dd'T'HH:mm:ss`, with no timezone suffix, taken from the
  same clock source as `expires_at`.
- `txn` is `provider_transaction_id`; format `{module}-{transaction_uuid}`
  truncated to the ESP limit, with the template configurable. The UUID keeps it
  collision-free and traceable.
- `InputHash` is the hex digest supplied by the PDF Service. The document itself
  is never sent to C-DAC.
- The structure supports multiple `InputHash` elements; this iteration emits
  exactly one and the parser rejects a response carrying a different count.

### 7.2 Request signing

The XML is signed with an **enveloped XMLDSig** signature (`signxml` or
`xmlsec`) using the ASP private key and certificate loaded from a PKCS#12
keystore: inclusive C14N 1.0, SHA-256 digest, RSA-SHA256 signature, a single
enveloped transform, and the ASP `X509Certificate` in `KeyInfo` (matching the
C-DAC 2.1 reference ASP, minus its SHA-1). The signed XML is posted **raw** (not
base64) in the `eSignRequest` form field; the 2.1 form endpoint does not decode
it and rejects a base64 value with "Invalid transaction for e-authentication
Process".

Key material is loaded once from deployment-managed secrets (file path or
injected value), cached in memory, never written to the DB, Git, logs, API
responses, or `request_audit`, and the config dataclass redacts it in `repr`.

### 7.3 Response

```xml
<EsignResp status="1" ts="..." txn="orders-0f9d..." resCode="..."
           errCode="" errMsg="">
  <UserX509Certificate>BASE64</UserX509Certificate>
  <Signatures><DocSignature id="1" error="">BASE64_PKCS7</DocSignature></Signatures>
</EsignResp>
```

Parsing rules:

- `status == "1"` is success; anything else is failure with `errCode`/`errMsg`
  mapped to an internal failure code and a generic user-facing message.
- Success requires a non-empty `DocSignature` whose `error` is empty or `NA`
  (case-insensitive; eSign API 2.1 #3.4.1 fills error fields with `NA` on
  success, and C-DAC does so for `DocSignature@error` too); otherwise
  `ESIGN_SIGNATURE_MISSING`.
- `DocSignature` and `UserX509Certificate` are base64 that C-DAC may wrap in
  CRLF lines; whitespace is removed before decoding. `DocSignature` must then
  decode and start as a PKCS#7 `SignedData` before being handed to the PDF
  Service.
- The `UserX509Certificate` subject/serial are recorded in `response_audit`;
  the full certificate is not persisted.
- Unknown extra elements are ignored; unparsable XML is
  `ESIGN_CALLBACK_MALFORMED`.

---

## 8. Callback processing

```text
raw form POST
   |
   +-- 1. parse payload            -> ESignProviderResponse
   +-- 2. verify_response()        -> XMLDSig valid against configured CDAC cert
   +-- 3. lookup by (provider, provider_transaction_id) (select_for_update)
   +-- 4. state gate (#8.2)
   +-- 5. mark SIGNING, commit                         [tx 1]
   +-- 6. files.get_content(placeholder) ; pdf.embed_signature ; files.upload
   +-- 7. mark SUCCESS + signed_file_id                [tx 2]
   v
302 -> UI
```

External calls sit **between** two short DB transactions rather than inside one,
because a network call cannot participate in a Postgres transaction and must not
hold a row lock. `SIGNING` is the durable marker that makes step 6 recoverable.

### 8.1 Verification before trust

A callback is rejected unless **all** of these hold:

1. The response XMLDSig verifies against the configured C-DAC certificate
   (`CDAC_ESIGN_RESPONSE_CERT`), with the expected digest/signature algorithms.
2. `txn` is present and matches an existing `(provider, provider_transaction_id)`.
3. `ts` is within `CDAC_ESIGN_RESPONSE_MAX_SKEW` of now.
4. The transaction has not expired beyond `ESIGN_CALLBACK_GRACE_PERIOD`.
5. The payload is well-formed and the signature count matches the request.

Signature verification is mandatory in production (a system check enforces that
the certificate is configured) and may be disabled only in local/test.

### 8.2 Idempotency and concurrency

| Current status | Behaviour |
| --- | --- |
| `PENDING` | process normally |
| `SIGNING` | another worker holds it — return the redirect without reprocessing |
| `SUCCESS` | no-op; redirect with `status=SUCCESS` (never produce a second signed file) |
| `FAILURE` / `EXPIRED` | reject with `ESIGN_TRANSACTION_NOT_PROCESSABLE`; the user must retry explicitly |

`select_for_update()` on the status gate serialises concurrent callbacks; the
first wins and the rest observe a non-`PENDING` status. Combined with the unique
`(provider, provider_transaction_id)` pair this guarantees at most one signed
file per transaction.

### 8.3 Interceptor deployments

If the deployment terminates C-DAC traffic at a separate interceptor, the
interceptor may only do transport/auth/allow-listing and must forward the
unmodified payload to `/api/v1/esign/_signed/`. The business logic is identical
in both models; nothing in `apps.esign` branches on it.

---

## 9. Failure, expiry, and recovery

- Any failure before the transaction row exists returns a DRF error and stores
  nothing.
- Any failure after it exists sets `FAILURE` with `failure_code` and a safe
  `failure_message`, keeps `placeholder_file_id`, and leaves the source
  document untouched.
- The placeholder PDF is **retained** on failure so a retry does not re-prepare
  the source. Deletion happens only through the cleanup policy below.
- `tasks.expire_stale_transactions` (Dramatiq, periodic) moves `PENDING` rows
  past `expires_at` + grace to `EXPIRED`.
- `tasks.cleanup_placeholders` (Dramatiq, periodic) calls `delete_file()` for the
  placeholder files of terminal transactions older than
  `ESIGN_PLACEHOLDER_RETENTION` and clears the id. Never deletes source or
  signed files.
- `tasks.reconcile_signing_transactions` handles the crash window in #8: a row
  stuck in `SIGNING` past a timeout is moved to `FAILURE` with
  `ESIGN_SIGNING_INTERRUPTED`, so the retry path (not a partial write) resolves
  it. Because `signed_file_id` is written in the same transaction as `SUCCESS`, a
  crash between upload and commit can leave an orphaned `apps.files` record; it
  is unreferenced and left to the storage module's retention policy.
- Retry (#6.4) creates a new row: new `provider_transaction_id`, `retry_of` set,
  `attempt_count = parent.attempt_count + 1`, same placeholder and hash. A
  missing placeholder does not by itself fail a retry:
  - The placeholder counts as missing when its id is blank (cleared by
    `cleanup_placeholders`) or its file cannot be read.
  - Once the new row is claimed, a missing placeholder is re-prepared from the
    attempt's `source_file_id` and stored `sign_placeholder`. The row then gets
    the new placeholder, hash and field name, and the retry returns `201`.
  - The retry fails with `400 E03025` (`ESIGN_PLACEHOLDER_MISSING`) in exactly
    two cases: the attempt has no `source_file_id`, or the source document is
    not found in storage. The document cannot be rebuilt then, and the caller
    must start a new signature.
  - Any other failure while re-preparing returns its own code. For example,
    storage being unavailable is `502 E03007` and a preparation failure is
    `502 E03006`.
  - On every failure the claimed row is recorded as `FAILURE` with that code,
    like any other failure after a row exists.

---

## 10. Error codes

`apps.esign.constants`:

```text
Initiation: ESIGN_INVALID_REQUEST, ESIGN_SOURCE_NOT_FOUND, ESIGN_NOT_A_PDF,
            ESIGN_INVALID_PLACEHOLDER, ESIGN_NOT_PERMITTED,
            ESIGN_PDF_PREPARATION_FAILED, ESIGN_FILE_STORAGE_UNAVAILABLE,
            ESIGN_FILE_STORAGE_REJECTED,
            ESIGN_PROVIDER_NOT_CONFIGURED, ESIGN_REQUEST_BUILD_FAILED,
            ESIGN_REQUEST_SIGNING_FAILED
Callback:   ESIGN_CALLBACK_MALFORMED, ESIGN_RESPONSE_UNTRUSTED,
            ESIGN_RESPONSE_STALE, ESIGN_TRANSACTION_NOT_FOUND,
            ESIGN_TRANSACTION_NOT_PROCESSABLE, ESIGN_PROVIDER_REJECTED,
            ESIGN_SIGNATURE_MISSING, ESIGN_SIGNATURE_INVALID,
            ESIGN_PDF_EMBED_FAILED, ESIGN_SIGNED_UPLOAD_FAILED,
            ESIGN_SIGNING_INTERRUPTED
Initiation: ESIGN_SUPERSEDED (recorded on an attempt its own signer restarted)
Retry:      ESIGN_NOT_RETRYABLE, ESIGN_MAX_ATTEMPTS_EXCEEDED,
            ESIGN_PLACEHOLDER_MISSING
```

C-DAC `errCode` values are mapped to these in `addon/cdac_esign/constants.py`;
the raw code is kept in `response_audit` for support. API responses never expose
key material, stack traces, raw ESP payloads, or infrastructure details.

These failure codes are what a transaction records in `failure_code` (returned
by the status endpoint, #6.2) and what the audit log carries. The JSON endpoints
report a failure in the standard error body of spec 0000 section 9, under the
registered code `apps.esign.errors` maps it to (`E03001`–`E03027`, one per
failure code, with the HTTP status listed in `views.ERROR_STATUS`). Validation
errors on the initiation request use the common field codes; `file_id` that
resolves to nothing is `E00011`, a non-PDF source `E03003`, both on `file_id`
and both reported only after the authorizer has allowed the caller (#6.1,
ES-11); file storage being unavailable while it is checked is the service
failure `E03007` (502), not a validation error. Storage *refusing* a payload this module built (a
`ValidationError`, e.g. an unknown `file_type`) is `E03027` (500): a defect, not an
outage. Its message carries the storage module's field-level reason. The callback (#6.3)
is not a JSON API and answers a rejection in plain text with the failure code.

Access refusals follow [0040](0040-access-control.md) A-1 and A-2: a
transaction that is not the caller's, or an entity the authorizer says the
caller cannot see, is `404 E00105`; an entity the caller can see but may not
sign, or an entity type with no authorizer, is `403 E03005`
(`ESIGN_NOT_PERMITTED`). See Access.

---

## 11. Configuration

Domain settings (`apps.esign`), `ESIGN_` prefix:

| Setting | Default | Notes |
| --- | --- | --- |
| `ESIGN_PROVIDER` | mock | dotted path to the provider class |
| `ESIGN_ENABLED` | `True` | kill switch; initiation returns 503 when off |
| `ESIGN_TRANSACTION_TTL` | `900` s | drives `expires_at` |
| `ESIGN_CALLBACK_GRACE_PERIOD` | `300` s | late-callback tolerance |
| `ESIGN_SIGNING_STUCK_TIMEOUT` | `300` s | reconciliation threshold |
| `ESIGN_MAX_ATTEMPTS` | `3` | per source document |
| `ESIGN_RESTART_COOLDOWN_SECONDS` | `30` s | how old a signer's own `PENDING` attempt must be before they may start again over it; `0` = at once |
| `ESIGN_PLACEHOLDER_RETENTION` | `7` d | cleanup policy |
| `ESIGN_UI_REDIRECT_URL` | `""` | server-side allow-listed redirect target |
| `ESIGN_CALLBACK_THROTTLE_RATE` | `60/min` | public endpoint protection |

Addon settings (`addon.cdac_esign`), `CDAC_ESIGN_` prefix — matching the
`CDAC_SMS_` convention of 0013:

| Setting | Required | Notes |
| --- | --- | --- |
| `CDAC_ESIGN_URL` | yes | ESP endpoint the browser posts to |
| `CDAC_ESIGN_ASP_ID` | yes | ASP identifier |
| `CDAC_ESIGN_RESPONSE_URL` | yes | absolute `https://` callback URL |
| `CDAC_ESIGN_KEYSTORE_PATH` | yes | PKCS#12 with ASP key + cert |
| `CDAC_ESIGN_KEYSTORE_PASSWORD` | yes | secret; never logged |
| `CDAC_ESIGN_RESPONSE_CERT` | yes (prod) | C-DAC cert used to verify responses |
| `CDAC_ESIGN_VERSION` | no (`2.1`) | |
| `CDAC_ESIGN_AUTH_MODE` | no (`1`) | Aadhaar OTP |
| `CDAC_ESIGN_HASH_ALGORITHM` | no (`SHA256`) | must match PDF Service digest |
| `CDAC_ESIGN_EKYC_ID_TYPE` | no (`A`) | |
| `CDAC_ESIGN_CONSENT` | no (`Y`) | |
| `CDAC_ESIGN_TXN_TEMPLATE` | no | `{module}-{transaction_id}` |
| `CDAC_ESIGN_RESPONSE_MAX_SKEW` | no (`900` s) | `ts` freshness window |
| `CDAC_ESIGN_VERIFY_RESPONSE_SIGNATURE` | no (`True`) | rejected as `False` in production |

`resolve_config()` returns a cached frozen dataclass with a redacting `__repr__`.
Every setting is documented in `.env.example`, `.env.prod.example`, and
`README.md`.

### 11.1 Startup validation

System checks registered in each app's `AppConfig.ready()`, so
`python manage.py check` fails fast in containers. Error level when
`CDACESignProvider` is the active provider and eSign is enabled:

- all required `CDAC_ESIGN_*` values present;
- `CDAC_ESIGN_URL` and `CDAC_ESIGN_RESPONSE_URL` are absolute `https://` URLs;
- keystore exists, opens with the given password, and holds a key + cert;
- ASP certificate is not expired (warning within 30 days of expiry);
- `CDAC_ESIGN_HASH_ALGORITHM` matches `PDF_SIGNATURE_HASH_ALGORITHM`
  ([`0016`](0016-pdf-services.md) #15), since the ESP is told which algorithm
  produced the hash it receives;
- production: response-signature verification enabled, response cert present,
  mock provider not selected, `ESIGN_UI_REDIRECT_URL` set and `https://`.

Checks are silent when the addon is installed but not the active provider, so
local/CI need no C-DAC credentials or keystore.

---

## 12. Security

- The callback is unauthenticated by necessity; authenticity comes solely from
  XMLDSig verification, `txn` correlation, timestamp freshness, and state gating.
- A callback can never select a different document: the `file_id`s come from the
  stored transaction, never from the request.
- Redirect targets are server-side configuration, preventing open redirect.
- ASP key material: secrets-injected, memory-cached, never persisted, logged,
  returned, or serialised.
- Never logged: private key, keystore password, Aadhaar number, OTP, signed
  request XML, raw callback body, PKCS#7 blob, document bytes.
- Status and retry endpoints are scoped so one user cannot read or retry another
  user's transaction.
- Signing fails closed: an entity type with no registered authorizer cannot be
  signed, and every authorizer checks the exact `file_id`, so no one can obtain
  a signed copy of a document they were not asked to sign (Access).
- No staff bypass: `is_staff` and `is_superuser` grant nothing in this module's
  API. Support reads transactions in the read-only Django admin
  ([0040](0040-access-control.md) #9).
- Public callback is throttled and body-size limited.
- Transaction rows are excluded from ORM caching to avoid stale status reads.

---

## 13. Logging

One structured line per stage on the `apps.esign` / `addon.cdac_esign` loggers,
always carrying `transaction_id`, `provider_transaction_id`, `organization_id`,
`module`, and `status`:

```text
ESIGN_INITIATED, PDF_PREPARED, PLACEHOLDER_STORED, PROVIDER_REQUEST_BUILT,
CALLBACK_RECEIVED, CALLBACK_VERIFIED, CALLBACK_REJECTED, SIGNATURE_EMBEDDED,
SIGNED_STORED, ESIGN_SUCCEEDED, ESIGN_FAILED, ESIGN_EXPIRED, ESIGN_RETRIED
```

Monitoring uses these plus `ESignTransaction` aggregates: counts by `status` and
`failure_code`, `PENDING`→`SUCCESS` latency, expiry rate, retry rate. No
dedicated metrics backend in this iteration.

---

## Access

In the format of [0040](0040-access-control.md) #5. The rules there (A-1 to
A-11) apply; this section says only what is particular to e-sign. It covers
every endpoint of `apps.esign`, including those [0038](0038-dsc-esign.md) adds
(`GET esign/methods/`, `POST esign/transactions/{id}/_complete/`).

E-sign signs documents that belong to other modules. This module owns no
case, order or application, and does not decide who signs them. Each signable
`EntityType` has **one owning module**, which registers an **authorizer** with
`apps.esign.permissions` at app-ready time. `check_can_sign` asks it before the
file is looked up, the document is prepared or anything is stored, on
initiation and again on retry. File errors (`E00011`, `E03003`) are reported
only to a caller the authorizer allowed (#6.1, ES-11). The rows
below for each entity type restate the owner's rule so the tables line up; the
owner's spec is the source of truth, and its own access table carries the same
row for its signing endpoint.

| `EntityType` | Owning module | Authorizer | Owner's rule |
| --- | --- | --- | --- |
| `CASE_FILING` | `apps.cases` | `cases.services.signing.can_sign_case_filing` | [0021](0021-case-filing-api.md) §8, [0041](0041-pending-tasks-and-signing-tasks.md) |
| `ORDER` | `apps.orders` | `orders.permissions.can_sign_via_esign` | [0039](0039-court-order.md) #8.1, #8.4 |
| `APPLICATION` | `apps.applications` | `applications.services.signing.can_sign_application` | [0033](0033-applications.md) #6.7 |
| `SUMMONS`, `WARRANT`, `NOTICE` | `apps.processes` | not yet registered | [0028](0028-warrant-and-summons.md) #7.2 |
| `JUDGEMENT`, `VAKALATNAMA`, `OTHER` | none yet | none | open questions 7, 8 |

A **transaction** belongs to its **signer** (`ESignTransaction.signer`), not
to a case. The rows that read or act on a transaction state one rule, the
caller's own transactions (`✓ own rows`), and a case relationship or court
action adds nothing to it.

### Court actions

None. This module declares no court action. Signing as a court act is checked
against the owning module's action, the same one its own signing endpoint
checks ([0040](0040-access-control.md) #6.4): `orders.sign` (orders),
`process.sign` (processes), and later `a_diary.sign` (A-Diary). Signing
methods (`SGM-05`) narrow how to sign, never who.

### Access table

One endpoint opts out of the default gates: the ESP callback (0040 #2,
"payment and e-sign provider callbacks (signature-verified)").

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Read signing methods | `GET esign/methods/` | any user | any user | any user | any user | any user | any user | — | `SGM-05` |
| Sign a case filing | `POST esign/_esign/` with `entity_type=CASE_FILING`, `entity_id` = the case | ✓ own unsigned slot only, while `PENDING_SIGN` | ✗ (✓ own slot once 0041 D11 lands) | ✗ | ✗ | ✗ (never, `ROLE-08`, even when the number entered for a party is the clerk's; ES-12) | ✗ | `404 E00105`; `403 E03005`; `409 E03011` (a signatory waiting for another signer) | `SIG-03`, `ROLE-08`, efiling §18 |
| Sign an order | `POST esign/_esign/` with `entity_type=ORDER`; normally reached through `POST orders/{id}/sign/` (0039) | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.sign` (orders) at the order's courtroom, while `SENT_FOR_SIGNING` or its Roznama awaits signature | `404 E00105`; `403 E03005`; `409 E03011` | `SGN-01`–`SGN-06`, `RLE-02b` |
| Sign an application | `POST esign/_esign/` with `entity_type=APPLICATION`; normally through `POST applications/{id}/sign/` (0033) | ✓ raiser only (PiP) | ✓ raiser only | ✓ raiser only (PiP) | ✓ raiser only | ✗ (never, `ALC-28`) | ✗ | `404 E00105`; `403 E03005`; `409 E03011` | `ALC-28` |
| Sign a process | `POST esign/_esign/` with `entity_type` `SUMMONS`, `WARRANT` or `NOTICE`; normally through `POST processes/{id}/sign/` (0028) | ✗ | ✗ | ✗ | ✗ | ✗ | `R + process.sign` (processes) for the process's type × channel, while `PENDING_SIGNATURE` | `404 E00105`; `403 E03005`; `409 E03011` | `SGN-03`, `RLE-09` |
| Sign anything else | `POST esign/_esign/` with `entity_type` `JUDGEMENT`, `VAKALATNAMA` or `OTHER` | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | `403 E03005` (no authorizer, A-9) | — (questions 7, 8) |
| Read own transaction | `GET esign/transactions/{id}/` | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | ✓ own rows | `404 E00105` | — |
| Retry own transaction | `POST esign/transactions/{id}/_retry/` | ✓ own rows, if the authorizer still allows | ✓ own rows, if the authorizer still allows | ✓ own rows, if the authorizer still allows | ✓ own rows, if the authorizer still allows | ✓ own rows, if the authorizer still allows | ✓ own rows, if the authorizer still allows | `404 E00105`; `403 E03005`; `400 E03023`, `E03024`, `E03025`; `409 E03011` | — |
| Complete with a client signature | `POST esign/transactions/{id}/_complete/` (0038 #6.3) | ✓ own rows (certificate: see note) | ✓ own rows (certificate: see note) | ✓ own rows (certificate: see note) | ✓ own rows (certificate: see note) | ✓ own rows (certificate: see note) | ✓ own rows (certificate: see note) | `404 E00105`; `403 E03032`; `400 E03029`, `E03030`, `E03031`, `E03014`; `409 E03016`, `E03011`; `413` | `SGM-02` |
| ESP callback. Gate opt-out: `AllowAny`, reached by the ESP, trusted only through the verified response signature (#8.1) | `POST esign/_signed/` | — | — | — | — | — | — | plain text with the failure code: `400` (`ESIGN_CALLBACK_MALFORMED`, `ESIGN_RESPONSE_UNTRUSTED`, `ESIGN_RESPONSE_STALE`), `404` (`ESIGN_TRANSACTION_NOT_FOUND`), `409` (`ESIGN_TRANSACTION_NOT_PROCESSABLE`); `413` | — |

- **Rows with "normally reached through".** The owning module's signing endpoint calls the initiation service in-process, after its own checks. A direct call to `/esign/_esign/` runs the same authorizer, so it can never reach further than the owner's endpoint (0039 #8.1, 0033, 0028 #7.2).
- **Case filing:** the signer is the participant's own account, or for a person without one the account of the mobile number entered for them on the case (efiling §18). Such a signer counts as the filing side for this row even though their account is not yet linked to the case. The server enforces two refusals on that match (`signer_q`, ES-12), at initiation, on retry and again when the signature is recorded:
  - an account whose `User.role` is `CLERK` signs nothing (`ROLE-08`);
  - the case's filer (`Case.created_by`) is never matched by mobile number. A filer signs only as a participant linked to their own account (`"self": true`, `FIL-04`), so a filer who is not a party signs nothing.

  Filing also refuses, before signing starts, a complainant's or PoA holder's number that is the filer's or a clerk's (0021 #6.3, ES-12). For the rest, the server binds a party to the number entered for them, which the party proves by logging in with it (`SIG-05`). It cannot tell a party from someone else who holds that number, such as a second account the filer controls. Aadhaar e-sign shows the real signer's name on the certificate for scrutiny to check. The authorizer checks who may sign before anything in progress: anyone who is not an unsigned signatory of the case, on its current copy, gets `403 E03005` whether or not a signature is under way, and learns nothing about it. A signatory who may sign but must wait, because **another** signer's attempt is live or one is already `SIGNING`, gets `409 E03011` ("A signing request for this document is already in progress."). A signer's own `PENDING` attempt is not "another": having closed the ESP window, they may start again once it is `ESIGN_RESTART_COOLDOWN_SECONDS` old (`409 E03011` with the seconds left until then), and the earlier attempt is failed as `ESIGN_SUPERSEDED` (States). One signer at a time, on the signing package's current file. The advocate column becomes `✓ own slot` when 0041 D11 adds advocate slots (`slots_of(package)`).
- **Application and process rows** describe the rules 0033 and 0028 state. `apps.applications` registers its authorizer. Until `apps.processes` registers one, the process row is refused for everyone (`403 E03005`, A-9).
- **Retry** asks the authorizer again for the transaction's signer and its original `source_file_id`. A signer whose relationship has ended (A-4), whose action was withdrawn, or whose entity has moved on cannot start a new attempt. A retry is refused for an entity the signer can no longer see with `404 E00105`.
- **Completion** (callback and `_complete`) does not ask the authorizer again (Design decisions). The signature has no effect until the owner records it (ES-6). For `_complete` this relies on the registered-DSC binding (Own certificate, below): the owner checks the account, the binding checks the certificate.
- **Signer details are the server's** (ES-10): the "Digitally signed by …" name on the page comes from the signer's account, never from the request. Otherwise a signer allowed to sign an entity could make the signed PDF show someone else's name. The authorizer and the owner's record step check the file and the signer, not the visible text.
- **Own certificate:** for a `CLIENT_SIGNATURE` provider, the certificate in the CMS must be the signer's registered DSC (0038 #8.1.4, `SGM-16`). This is identity, not a role: `403 E03032`. **It is not enforced yet.** `DSC_ESIGN_REQUIRE_REGISTERED_CERT` defaults to `False`, and no `DSC_ESIGN_IDENTITY_RESOLVER` exists, because where a signer's DSC is held is open (0038 #18.1). Without the binding, `_complete` accepts any CCA-trusted certificate on any of the caller's transactions, and the owner's record step checks only the account (`ESignTransaction.signer`), not whose certificate signed. So:
  - `dsc` is not offered for any entity type, case filing included, until 0038 #18.1 is answered and the binding is on (`SGM-19`: DSC is chosen only once a DSC is linked);
  - once ES-13 lands, a production deploy that registers `dsc` with the binding off fails `manage.py check`. Until then nothing stops it, so the deployment must not register `dsc`.

### Visibility notes

- **Lists:** none. There is no list endpoint. A transaction is reached only by id, through a queryset filtered to `signer = user` (status, retry, complete). Support reads every transaction in the read-only Django admin (0040 #9).
- **Hidden from the entity's other users:** another signer of the same case, another judge of the courtroom and the owning module's other users never see a transaction that is not theirs (`404 E00105`). Owning modules read transactions in-process, by id, when they record a signature.
- **Hidden fields:** the status body carries `source_file_id` and `signed_file_id`, but only to the signer. Who may download a file is decided by the module that owns the entity. `apps.files` has no access model (0014).
- **The authorizer contract** (ES-3): it is called with `user`, `entity_type`, `entity_id`, `organization_id` and `file_id`. It returns `True` to allow and `False` for `403 E03005`, or raises `NotFound` (`404 E00105`) when the caller cannot see the entity (A-1). It refuses every `file_id` but the one the entity is about to sign, comparing ids only: it never reads the file from storage, so its answer does not depend on whether the file exists (ES-11). It finds the case or court from the entity, never from the client-supplied `organization_id`. It is asked once before any PDF work and again just before the attempt is created. An owning module whose entity can leave signing in between also registers a `lock` (`register_entity_authorizer(..., lock=...)`), called with `entity_id` in that transaction to lock the entity's row, so its own writes, which take the same lock, cannot run between the second answer and the new row. `apps.cases` locks the case (`lock_case_filing`), as every write on it does.
- **Owners check again at record** (ES-6): the endpoint that records a signature (`orders/{id}/sign/confirm/`, the case filing's record-signature endpoint, `applications/{id}/sign/confirm/`, `processes/{id}/sign/confirm/`) checks that:
  - the transaction is `SUCCESS` and is for this entity type and id;
  - its signer is the person whose signature is recorded;
  - its `source_file_id` is the entity's current file;
  - that person may still sign under the live rule.
- **No holder:** an entity type whose owning app is installed but registered no authorizer is reported by `esign.E009` (ES-5).
- **States:** a live attempt on the same document is `409 E03011`, unless every live attempt on it is the caller's own and `PENDING` and the newest is at least `ESIGN_RESTART_COOLDOWN_SECONDS` old (default 30; `0` = at once; before then `409 E03011` says how many seconds are left): then `POST esign/_esign/` starts a new one and fails those as `ESIGN_SUPERSEDED` (`E03033`, recorded on the row, never raised), once the new document is prepared, so a late callback for them is refused (`409`). A `SIGNING` attempt always blocks, its signer included. The owning module may withdraw a document from signing (a case returned to draft, switched to paper or deleted, 0021 §7): its `PENDING` attempts are failed as `ESIGN_ABANDONED` (`E03034`, recorded on the row, never raised), so a late callback for them is refused (`409`); a `SIGNING` one is left to finish and the withdrawal is refused. `_retry` never supersedes; a terminal or wrong-provider transaction is `409 E03016`; a retry of a live, already retried or exhausted attempt is `400 E03023` or `E03024`. A retry whose placeholder is missing re-prepares it (#9). It is `400 E03025` only when the document cannot be rebuilt: the attempt has no `source_file_id`, or the source is gone from storage. The kill switch (`503 E03026`) is not an access rule.
- **No staff bypass:** nothing in `apps.esign` reads `is_staff`, `is_superuser` or groups (A-10). System admins read transactions in Django admin only.
- **Open questions:** 7, 8, 9, 10.

### Changes to the code

The table above is the target. Today's code differs as follows. 0040 #8 has a
module fix its code with its access section; here the section lands first, so
the target is agreed before the code, and the changes below follow in later
code changes.

**ES-2 lands first**, with ES-11 and their tests (ES-9), ahead of the other
changes and on its own if they are not ready. It closes a hole that is open in today's code: any signed-in
user can have any PDF signed (ES-2). It is safe to land alone, because every
in-process caller already passes an entity type that has an authorizer
(`apps.orders`, `apps.applications`). A case filing is signed by a direct call,
but cases records only a `CASE_FILING` transaction (`services/filing.py`), so a
working client already passes that type. `apps.processes` does not exist yet.

- **ES-1, default gates:** remove `permission_classes = [IsAuthenticated, IsAuthenticatedAndRegistered]` from `ESignInitiateView`, `ESignTransactionStatusView`, `ESignRetryView`, `ESignMethodsView` and `ClientSignatureCompleteView`. The override replaces the default gates and skips gates 3 and 4, so today an advocate awaiting approval, or a user who owes the current terms, can start and complete a signature (0040 #2, A-9). `ESignCallbackView` keeps `AllowAny` and empty authentication classes, with the 0040 #2 reason in a comment next to them.
- **ES-2, fail closed:** `check_can_sign` raises `ESignNotPermitted` (`403 E03005`) when `resolve_authorizer` returns `None`. Today it returns, so a blank `entity_type` and every type without an authorizer (`SUMMONS`, `WARRANT`, `NOTICE`, `JUDGEMENT`, `VAKALATNAMA`, `OTHER`) can be signed by any signed-in user, on any PDF whose `file_id` they know. Today that user also gets back a signed copy (`signed_file_id`).
  - `ESignInitiateSerializer` makes `entity_type` (no blank) and `entity_id` (non-blank) required. Today both default to `""`.
  - `initiate_esign` refuses a blank `entity_type` or `entity_id` for in-process callers too. Every current caller passes both.
- **ES-3, authorizer contract**, in `apps/esign/permissions.py`:
  - `register_entity_authorizer` raises `TypeError` for a callable that does not take `file_id`. `check_can_sign` always passes it, and `_accepts` goes.
  - An authorizer may raise `rest_framework.exceptions.NotFound`. `check_can_sign` lets it through, so the caller gets `404 E00105` (A-1). `False` stays `403 E03005` (A-2).
  - `cases.services.signing.can_sign_case_filing` raises `NotFound` for an unknown case, or a caller who is neither a viewer of it (`case_ids_visible_to`) nor a `signer_q` match on an active participant of the case in `SIGNING_ROLES` (its slots, `slots_of(package)`, once 0041 step 0 lands). It returns `False` for anyone else it refuses. Today it returns `False` for both. The `signer_q` half matters: a party without an account signs from the account of their mobile number (efiling §18). That account has no `Person.user` link to the case, so `require_case_viewer` alone would hide the case from the very person asked to sign. It is limited to `SIGNING_ROLES`, the same set `get_signer_case` uses at record (ES-6, 0041 #7), because `signer_q` itself matches any participant: an accused or witness whose number is entered on the case is not a signer and must get `404 E00105` before filing (A-1), not `403`.
  - `applications.services.signing.can_sign_application` raises `NotFound` for an unknown application, or one `access.can_see` hides from the caller (0033). It returns `False` for a visible application in the wrong state, on the wrong file, or whose *Raised by* is someone else. Today it returns `False` for all of these.
  - `orders.permissions.can_sign_via_esign` raises `NotFound` for an unknown order, or one the orders read rule (0039) hides from the caller, staff of another court included (A-5). It returns `False` for a visible order without `orders.sign`, in the wrong state, or on the wrong file. Today it returns `False` for all of these.
- **ES-4, no settings override:** remove `ESIGN_ENTITY_AUTHORIZERS` from `config/settings/base.py` and `conf.entity_authorizers()`. `resolve_authorizer` reads only the in-process registry. Today a deployment setting wins over the owning app and could change who signs. That is code-level per-deployment access, which 0040 #6.1 rules out, and a second place for the rule (A-8). It is empty in every settings module and is not documented in `.env.example` or `README.md`, so nothing else changes.
- **ES-5, system check `esign.E009`** (0040 #7, A-9): an `Error` for each `EntityType` whose owning app (the table above, held as app labels in `apps.esign.constants`, no imports) is installed but has registered no authorizer. An owner's entry is added to that map in the same change that builds its signing (0033, 0028), not before. Otherwise installing an owner's app before its signing exists would fail `manage.py check` and block every deploy. The map starts with `cases`, `orders` and `applications`, which all register theirs today; `processes` is added when 0028 builds its signing. Types with no owning module (`JUDGEMENT`, `VAKALATNAMA`, `OTHER`) are not reported; they are refused at runtime. 0040 #7 calls this check `esign.E002`, but `esign.E002` already reports a provider that cannot be resolved (`checks.py`), and a released check id is not reused (question 10).
- **ES-6, owners check again at record:** no change in `apps.esign`. Today orders' `record_signature` already does all four checks of the visibility notes. 0033 and 0028 state the same checks for their confirm steps and must keep them when built.
  - Cases' `record_signature` does the checks through `_check_signature` (the transaction's signer must be the participant's signer) and the package's `current_file_id`.
  - Its gate needs one change. It calls `require_case_editor`, which matches only `person__user`, so a signer matched by mobile number (`signer_q`) can start signing (ES-3) but gets `404` when recording. The gate becomes `signing.get_signer_case(case_id, user)`, as [0041](0041-pending-tasks-and-signing-tasks.md) #7 describes: the filing side, or a `signer_q` match on an active signing participant of the case. `_check_signature` still ties the transaction to the participant.
  - The same gate applies to `GET cases/{id}/complaint-pdf/` for that signer (0041 #7). That endpoint's row belongs to 0021's access table.
- **ES-7, `allowed_actions`** (A-8, `RLE-07`): `ESignTransactionSerializer` gains `allowed_actions`, built from the same functions the views call:
  - `retry` when the row is `FAILURE` or `EXPIRED`, has not been retried, has attempts left, no other attempt on the same document is live (`reject_if_in_progress`, the `409 E03011` check retry makes), and its authorizer still allows the signer. The live-attempt check is needed on its own: the `ORDER` authorizer does not look at transactions, so after an order's attempt fails and a fresh one is pending on the same file, the failed row would otherwise offer a retry that returns `409`;
  - `complete` when its provider is `CLIENT_SIGNATURE` and the row is `PENDING` within its window.

  Initiation needs none: its `completion` field already tells the browser the next step (0038 #6.1).
- **ES-8, errors:** no new code. `E03005` keeps its message and now also covers an entity type with no authorizer. `404 E00105` for a hidden transaction or entity is generated from the views (`get_object_or_404`, `NotFound`), so `error_responses` declares only `E03005` on initiate and retry, as today.
- **ES-10, server-controlled signer details:** `sign_placeholder.signer_name` becomes the visible "Digitally signed by …" line and the signature's name (`apps.pdf.services.signing`). Today the client sets it.
  - On `POST esign/_esign/`, initiation sets it from the signer's account (`user.name`) and ignores any value in the request. If the account has no name, the line is left out.
  - Owning modules that call the service in-process keep passing their own value. Orders already passes the actor's name.
  - A retry reuses the attempt's prepared PDF, or re-prepares it from the stored placement, so the name cannot change on retry.
  - `reason`, `location` and the placement stay with the caller. They describe the signature; they do not identify the signer.
- **ES-11, file checks after the authorizer** (A-1, #6.1): today `ESignInitiateSerializer.validate_file_id` reads the file's metadata during `is_valid()`, before `initiate_esign` calls `check_can_sign`. A caller who cannot see the entity therefore learns from a known `file_id` whether the file exists (`400 E00011`) and whether it is a PDF (`400 E03003`). Placement against the page (`E03004`) is already checked only when the PDF is prepared, after the authorizer, and stays there.
  - `validate_file_id` goes. The serializer keeps `file_id` as a required, non-blank string.
  - `initiate_esign` already calls `check_can_sign` before `reject_if_in_progress` and `prepare_document`, so the file lookup and the PDF check in `prepare_document` now come after the authorizer.
  - `ESignInitiateView` reports, from initiation, `ESignSourceNotFound` as `400 E00011` on `file_id` and `ESignNotAPDF` as `400 E03003` on `file_id`. These are the codes and fields the serializer returns today, so clients see no change. Storage being unavailable stays `502 E03007`. Retry keeps its own handling (#9).
  - Authorizers decide from the entity and the `file_id` value alone and never read storage (the authorizer contract, Visibility notes). Today's three (`can_sign_case_filing`, `can_sign_via_esign`, `can_sign_application`) already compare ids only.
- **ES-12, case filing signers** (`ROLE-08`, efiling §18), in `apps.cases`. Today `signer_q(user)` matches a participant with no account by the mobile number entered for them, whoever holds that number. Nothing in `apps.cases` reads `User.role`. So a clerk who files and enters their own number for a complainant passes `can_sign_case_filing`, gets an e-signature, and has it recorded: `record_signature` → `_check_signature` → `is_signer` uses the same `signer_q`. A non-party filer who enters their own number can do the same.
  - `signing.signer_q(user)` matches nothing for an account whose `User.role` is `CLERK`. Every caller then gets the rule from one place:
    - `can_sign_case_filing` refuses a clerk, `403 E03005` for one who can see the case, `404 E00105` for one who cannot (ES-3);
    - `record_signature` refuses a clerk's transaction with `400 E07027` (`_check_signature` → `is_signer`);
    - `signer_ids` and `get_signing_package` no longer treat a clerk as a signatory.
  - The mobile-number half of `signer_q` never matches the case's filer: it adds `~Q(case__created_by=user)`. A filer signs only as a participant whose `person.user` is them (`"self": true`, `FIL-04`).
  - Both refusals are made at signing time, not only at filing, because they can only be checked against accounts as they stand then. An account's mobile number can change after the case passed validation, and a clerk can register a number after it was entered.
  - The filing completeness check refuses these numbers early, so a case is not submitted with a party who can never sign. [0021](0021-case-filing-api.md) #6.3 gains the rule, beside `_shared_number_errors` in `services/filing.py`. No own mobile number of an active complainant (an institution's authorised representative included) or PoA holder may be:
    - the filer's account number, unless that participant's person is the filer's (`person.user = created_by`);
    - the number of an active account whose role is `CLERK`.
- **ES-13, no DSC without the binding** (`SGM-16`; 0038 #8.1.4, #11.1), in `addon/dsc_esign/checks.py`. When `dsc` is registered and `DSC_ESIGN_REQUIRE_REGISTERED_CERT` is `False`, the check reports `dsc_esign.E006` (an `Error`) under production settings (`is_production_settings()`) and `dsc_esign.W003` (a `Warning`) elsewhere, as `E003`/`W001` do for a missing resolver. Today a deployment can add `dsc` to `ESIGN_REGISTERED_PROVIDERS` (`production.py` allows it) with the binding off, and `_complete` then accepts any CCA-trusted certificate on the caller's own transaction, whoever the certificate belongs to. `.env.prod.example` registers only `cdac`. Its comment, the one in `production.py` and the README's `cdac,dsc` examples for `ESIGN_REGISTERED_PROVIDERS` and `ESIGN_ENABLED_METHODS` say `dsc` can be added with no code change; they gain "once the registered-DSC binding is on (0038 #18.1)".
- **ES-9, tests:**
  - `apps/esign/tests/test_access.py`, the matrix test of the rows this module owns: methods, own transaction, retry, complete, callback and "anything else". Each `✓` passes and each `✗` gets its row's status and code (0040 #10).
  - Rule tests with a stub authorizer for each outcome: `True`; `False` (403); `NotFound` (404); no authorizer (403); an authorizer without `file_id` (rejected at registration). Also: a blank `entity_type` is a 400, and a pending advocate is refused at gate 3.
  - The entity-type rows are tested by their owners, through a direct `POST esign/_esign/` call, in the owner's own matrix test: `apps/cases/tests`, `apps/orders/tests`, and later applications and processes. They cover: a party's ended relationship is 404 (A-4), `orders.sign` held in another courtroom is 404 (A-5), and a clerk is refused.
  - A direct initiation with another `signer_name` produces a PDF showing the signer's own name (ES-10). A mobile-matched signer can record their signature (ES-6, cases tests).
  - File checks after the authorizer (ES-11). A caller the stub authorizer refuses gets `403 E03005` for a missing `file_id`, a non-PDF and a PDF alike, and `404 E00105` for all three when the authorizer raises `NotFound`. An allowed caller gets `400 E00011` and `400 E03003` on `file_id`.
  - `allowed_actions` (ES-7): a `FAILURE` row whose authorizer allows the signer offers `retry`, and stops offering it once a fresh attempt on the same file is `PENDING`; a retry of it then gets `409 E03011`.
  - Retry with a missing placeholder (#9):
    - placeholder gone, source present: `201`, with a new placeholder on the new row;
    - placeholder and source both gone: `400 E03025`, and the claimed row is `FAILURE`.
  - Case filing signers (ES-12), in the cases matrix test:
    - a clerk files the case and enters their own mobile number for a complainant with no account, then tries to sign: `403 E03005`. The case is built directly in `PENDING_SIGN`, because validation now refuses that number; the same state arises when a number becomes a clerk's after validation;
    - a clerk whose number a litigant filer entered for a complainant: `404 E00105`;
    - an accused not linked to an account, signed in with the number entered for them on the case, tries to sign while it is `PENDING_SIGN`: `404 E00105` (ES-3, A-1);
    - a filer who is not a party, with their own number entered for a complainant: `403 E03005`;
    - `record_signature` with a clerk's `SUCCESS` transaction: `400 E07027`;
    - in 0021's completeness tests, the filer's number and a clerk's number on a complainant or PoA holder are each reported (`E07005`, field `participants.{id}`), and a filer added as the complainant with `"self": true` is not.
  - Today's esign tests initiate with `OTHER` (the default in `tests/base.py`) or `JUDGEMENT`, neither of which has an authorizer, so after ES-2 they are refused. `tests/base.py` registers a permissive authorizer for `OTHER`, and the tests that used `JUDGEMENT` or no entity use `OTHER`. The `INVOICE` cases stay, as invalid-choice tests.
  - No DSC without the binding (ES-13): `dsc` registered with the binding off is `dsc_esign.E006` under production settings and `dsc_esign.W003` otherwise; with the binding on and a resolver set, neither is reported.

Files:
- `src/apps/esign/views.py` (ES-1)
- `src/apps/esign/permissions.py`, `serializers.py`, `services/initiation.py` (ES-2, ES-3)
- `src/apps/esign/conf.py`, `src/config/settings/base.py` (ES-4)
- `src/apps/esign/checks.py`, `constants.py` (ES-5)
- `src/apps/esign/serializers.py` (ES-7)
- `src/apps/cases/services/signing.py`, `src/apps/orders/permissions.py`, `src/apps/applications/services/signing.py` (ES-3)
- `src/apps/cases/services/filing.py`, `src/apps/cases/services/signing.py` (`get_signer_case`) (ES-6)
- `src/apps/esign/services/initiation.py`, `serializers.py` (ES-10)
- `src/apps/esign/serializers.py`, `views.py` (ES-11)
- `src/apps/cases/services/signing.py` (`signer_q`), `src/apps/cases/services/filing.py` (completeness) (ES-12)
- `src/addon/dsc_esign/checks.py`, `src/addon/dsc_esign/tests/test_checks.py`, `src/config/settings/production.py`, `.env.prod.example`, `README.md` (ES-13)
- `src/apps/esign/tests/test_access.py`, `tests/base.py`, and the owners' access tests (ES-9)

---

## 14. Testing

**Unit (no network, providers/clients mocked)**
- model: legal and illegal transitions, `SUCCESS` terminality, constraints,
  unique `(provider, provider_transaction_id)`, `EntityType` choices,
  nullable `organization_id`, `clean()` invariants.
- request builder: every required attribute/value, IST timestamp format, hex hash
  placement, txn template and truncation, single `InputHash`.
- XML signer: enveloped signature present, algorithms, cert in `KeyInfo`,
  missing/invalid keystore handling.
- response parser: success, `status != 1`, empty `DocSignature`, `error`
  attribute set, malformed XML, signature-count mismatch, non-base64 payload.
- response verifier: valid signature, tampered XML, wrong cert, stale `ts`.
- config/checks: defaults, missing required keys, redacted repr, each check
  failure mode, silence when the addon is inactive, production guards.
- initiation service: happy path, missing source, non-PDF, invalid placeholder,
  PDF Service failure, File Storage failure, provider build failure, permission
  denial — and that a transaction row exists with the right terminal state.
- callback service: unknown txn, untrusted signature, stale timestamp, provider
  rejection, missing signature, embed failure, upload failure.

**Integration (DB + stub broker, PDF/File Storage/provider mocked)**
- full flow: initiate → callback → `SUCCESS` with a `signed_file_id`, and
  a source file that is byte-identical afterwards.
- duplicate callback: second delivery produces no second signed file and returns
  the same redirect.
- concurrent callbacks: two parallel requests, exactly one embed call.
- expiry sweeper, `SIGNING` reconciliation, placeholder cleanup.
- retry: new row, `retry_of` chain, placeholder reused, `ESIGN_MAX_ATTEMPTS`.
- API contract: `meta` envelope on JSON endpoints, callback returns a 302 (and
  is exempt from the envelope), auth/permission behaviour, throttling.
- isolation: no module under `apps.esign` imports `addon.*`; deleting the addon
  leaves the app working on the mock provider.
- access: the matrix and rule tests of Access (ES-9).

**Security**
- key material absent from responses, logs, and DB rows;
- callback cannot target another document or transaction;
- a `SUCCESS` transaction cannot be re-signed;
- redirect target cannot be influenced by the request.

**Manual / end-to-end** against the C-DAC test ESP: real Aadhaar OTP flow, real
callback, signed PDF opens in a PDF reader with a valid signature covering the
whole document, and the source PDF unchanged.

```bash
cd src && DJANGO_SETTINGS_MODULE=config.settings.test pytest
cd src && ruff check . && ruff format .
cd src && python manage.py check
```

---

## 15. Acceptance criteria

- [ ] `apps.esign` owns the model, state machine, APIs, recovery, and audit.
- [ ] All C-DAC specifics live in `addon.cdac_esign`; `apps.esign` never imports `addon.*`.
- [ ] Provider is selected purely by `ESIGN_PROVIDER`; the mock provider is the local/test default.
- [ ] No PDF parsing or file persistence code exists in this module; `apps.pdf` and `apps.files` are used through their service functions only.
- [ ] Initiation prepares the PDF, stores the placeholder, creates a `PENDING` row, and returns opaque `form_fields` + `esign_url`.
- [ ] Source document is never modified; placeholder and signed PDFs are new `apps.files` records.
- [ ] Request XML matches #7.1 and is enveloped-XMLDSig signed with the ASP key from a PKCS#12 keystore.
- [ ] Callback is `AllowAny` + CSRF-exempt, accepts form-urlencoded, verifies the response signature, and returns a 302 to a server-configured URL.
- [ ] Verification rejects untrusted, stale, malformed, unknown, or non-processable callbacks.
- [ ] Transaction is identified only from the verified response; request-supplied ids are ignored.
- [ ] Duplicate and concurrent callbacks produce exactly one signed file.
- [ ] `SUCCESS` always carries a `signed_file_id` (DB-enforced).
- [ ] Failures record `failure_code`/`failure_message`, retain the placeholder, and are retryable.
- [ ] Retry creates a new transaction linked by `retry_of`, bounded by `ESIGN_MAX_ATTEMPTS`.
- [ ] Sweeper expires stale `PENDING` rows and reconciles stuck `SIGNING` rows.
- [ ] `manage.py check` fails on invalid eSign/C-DAC configuration and is silent when the addon is inactive.
- [ ] Key material, Aadhaar data, OTP, PKCS#7, and document bytes never appear in logs, DB, or API responses.
- [ ] JSON endpoints carry the `meta` envelope, are tagged `esign`, and are documented in `drf-spectacular` (callback documented as a non-envelope redirect).
- [ ] Unit, integration, security, and isolation tests pass; Ruff clean.
- [ ] No Kafka dependency; Dramatiq/Redis used only for the periodic tasks.
- [ ] Every JSON endpoint runs the default gates; the callback is the only opt-out (Access, ES-1).
- [ ] An entity type with no authorizer cannot be signed; `entity_type` and `entity_id` are required (ES-2).
- [ ] Not visible is `404 E00105`, visible but not allowed is `403 E03005` (ES-3).
- [ ] A caller the authorizer refuses learns nothing about the `file_id` (ES-11).
- [ ] A clerk never signs a case filing, and a filer signs only as a participant linked to their own account (ES-12).
- [ ] `dsc` is not registered in production without the registered-DSC binding (ES-13).
- [ ] The access table, `permissions.py` and the matrix test agree (ES-9).

---

## 16. Design decisions

| Decision | Rationale |
| --- | --- |
| Domain in `apps.esign`, wire protocol in `addon.cdac_esign` | Mirrors 0009/0013. The transaction lifecycle is a Dristi domain concern that outlives any ESP; the XML and keystore are swappable integration detail. |
| Provider interface instead of a bare CDAC client | Gives a mock provider for local/CI without C-DAC credentials, and makes a second ESP a settings change. |
| PDF and storage consumed via narrow adapters | `apps.pdf` and `apps.files` are separate modules of this project; adapters keep the domain indifferent to their internals and to any future REST layer. |
| Signing primitives live in `apps.pdf`, not here | Container reservation and the ByteRange digest are PDF-format concerns belonging to the module that already owns PDF bytes; duplicating them would guarantee drift. `apps.pdf` in turn holds no keys and never talks to an ESP. |
| PDF Service computes the hash | The digest is defined over the PDF ByteRange, which only the module reserving the container can compute. Duplicating it here would guarantee drift. |
| Extra `SIGNING` state | External calls cannot run inside a DB transaction; a durable in-progress marker is what makes crash recovery and concurrency safety possible. |
| `EXPIRED` state + sweeper | The common real-world outcome is a user abandoning the C-DAC screen. Without it, `PENDING` grows forever and retry eligibility is undefined. |
| Retry creates a new row, not a mutation | `(provider, provider_transaction_id)` is unique and each ESP attempt has its own id and audit trail; mutating in place would destroy history and break the constraint. |
| `entity_type` is an enum, `organization_id` is nullable | The set of signable documents is known and worth constraining; organization scope is not universal, so forcing it would push callers into inventing placeholder values. |
| Response XMLDSig verification is mandatory | The callback is a public, unauthenticated endpoint. Without verification, anyone who learns a `txn` could inject a signature. This was the largest gap in the original draft. |
| Callback returns a 302, not a `meta` envelope | The caller is a browser mid-navigation, not an API client. Forcing the JSON envelope here would leave the user staring at raw JSON. |
| Redirect URL is server-side config | Taking it from the request would make a public endpoint an open redirect. |
| Status endpoint is the UI's source of truth | The browser leaves the app during signing, so the outcome must be fetchable after return rather than pushed. |
| Placeholder retained on failure, cleaned by policy | Re-preparing the source on every retry wastes work and risks a different hash; unbounded retention wastes storage. |
| Provider transaction id embeds the internal UUID | Guarantees uniqueness and makes support lookups trivial in both systems. |
| Single `InputHash` this iteration | Multi-document signing needs its own model (one transaction, many documents) and is deferred rather than half-supported. |
| Who may sign is asked of the entity's owning module, through a registered authorizer | An access table of signers kept in this module | The owner already knows its signers (a case's slots, an order's courtroom and `orders.sign`). A copy here would drift (0040 A-8). |
| No authorizer means nobody may sign | Unregistered types open to any signed-in user | 0040 A-9. An open type let any user sign any PDF whose `file_id` they knew and get a signed copy back. |
| Authorizers are registered in code only | A settings override (`ESIGN_ENTITY_AUTHORIZERS`) that wins over the app | Who signs is the owning module's rule. Per-state differences are seeded court roles (0040 #6.1), never a deployment setting. |
| Completion does not ask the authorizer again; the owner checks again when it records the signature | Re-checking on the callback and `_complete` | The callback has no user, and an authorizer that refuses while an e-sign of the entity is in progress would refuse its own transaction. A signature has no effect until the owner records it, and the owner checks the live rule then. The owner checks the account; for `_complete`, the registered-DSC binding checks the certificate (Own certificate, ES-13). |

## 17. Out of scope

- PDF Service and File Storage implementations.
- Multi-document / bulk signing in one C-DAC transaction.
- DSC/HSM/token signing, TSA timestamps, LTV, signature verification of existing PDFs.
- Additional ESPs, ESP failover, or DB-managed ESP configuration.
- Signature appearance rendering beyond the placement data passed to the PDF Service.
- Aadhaar/OTP handling, C-DAC UI, and any consent-artefact archival requirement.
- Asynchronous (queue-based) signing of the main flow; only maintenance tasks are async.

## 18. Open questions

1. Does the deployment terminate C-DAC traffic at an interceptor (#8.3), or does
   C-DAC post directly to Django? This decides only the ingress config, but it
   must be settled before the callback URL is registered with C-DAC.
2. Is one signature per transaction sufficient for orders that need multiple
   signatories, or do we need a sign-request aggregate now?
3. Should the signed PDF replace the entity's current document reference
   automatically, or does the calling module own that update? (This spec assumes
   the caller owns it and only returns `signed_file_id`.)
4. Is a consent/eKYC artefact required to be archived for legal audit beyond the
   signer certificate metadata we retain?
5. What is C-DAC's actual PKCS#7 blob size, so `PDF_SIGNATURE_CONTAINER_BYTES`
   ([`0016`](0016-pdf-services.md) #15) can be set with an adequate margin?
6. Should `ESignTransaction` rows be pruned or archived after a retention period,
   like the `MessageLog` question in 0009?
7. `JUDGEMENT` and `VAKALATNAMA` have no owning module yet, and so no
   authorizer. Once ES-2 lands they cannot be signed. Which module owns each:
   judgments in orders (0039) or their own spec, and vakalatnamas in join a
   case (`JOIN-*`) or in case filing (0021)?
8. `OTHER`: 0028 #7.2 signs process types outside the enum as `OTHER`. Should
   0028 add each process type to `EntityType` instead (recommended: an
   authorizer for `OTHER` would make processes the owner of a catch-all), or may
   processes register the `OTHER` authorizer?
9. A litigant whose account is created at signing (efiling §18, account
   creation "implicit account creation at signing") meets default gate 4: they
   must accept the current terms before they can sign (ES-1). Is that the
   intended flow, or is terms acceptance part of the signing page?
10. `0040` #7 names the "no authorizer" check `esign.E002`, but `esign.E002`
    already reports a provider that cannot be resolved. This spec uses
    `esign.E009` (ES-5). Should 0040 #7 be corrected to match?

## 19. Implementation phases

1. **Domain skeleton** — `apps.esign`, model + migration + state machine, admin,
   constants, exceptions, provider ABC/registry, mock provider, unit tests.
2. **Module adapters** — `apps.pdf` and `apps.files` adapters against the agreed
   service functions, with fakes for tests. Blocked on
   [`0016`](0016-pdf-services.md) #14 and
   [`0014`](0014-file-storage-service.md) #6.1/#6.2 landing.
3. **APIs** — initiate, status, callback, retry; serializers, permissions,
   throttling, Swagger, envelope tests.
4. **CDAC addon** — keystore, request builder, XML signer, response parser and
   verifier, config, system checks, unit tests.
5. **Resilience** — expiry sweeper, `SIGNING` reconciliation, placeholder
   cleanup, retry, concurrency and duplicate-callback tests.
6. **Hardening and rollout** — security tests, production guards, docs/env
   updates, end-to-end run against the C-DAC test ESP.
7. **Access** — ES-1 to ES-13 (Access), with the owners' authorizer changes in
   `apps.cases`, `apps.orders` and `apps.applications` in the same change. ES-2
   and ES-11 go first, on their own if need be (Changes to the code).
