# Dristi

A Django-based API project template using:

- **Django 5.2 LTS** + **Django REST Framework** for the API
- **Dramatiq** for background jobs (Redis broker)
- **Redis** for cache and the task queue
- **PostgreSQL** for the database
- **Docker & Docker Compose** for local development and production deployment
- **GitHub Actions** for CI, testing, and publishing Docker images to GHCR

## Quick start

1. **Clone and configure environment:**

   ```bash
   git clone https://github.com/pucardotorg/dristi-be.git
   cd dristi-be
   cp .env.example .env
   ```

2. **Start all services:**

   ```bash
   make up
   ```

   Or without Make:
   ```bash
   docker compose --env-file .env -f docker/docker-compose.yml up -d --build
   ```

   This starts: PostgreSQL, Redis, Django dev server, Dramatiq workers and scheduler, Rustfs (S3-compatible storage), MailHog, Adminer, and monitoring dashboards.

3. **Create an admin user** (first time only):

   ```bash
   make superuser
   ```

   Or without Make:
   ```bash
   docker compose --env-file .env -f docker/docker-compose.yml exec web python manage.py createsuperuser
   ```

   Advocate and clerk registrations are approved by court staff allowed
   `requests.approve_registration` at the court establishment: give that action (and
   `requests.reject_registration`) to a role, and the role to an employee account, in
   admin (see `data/seed/README.md`, *Registration approvers*). A requester is
   never their own approver, so register with a different account.

   Each state deployment also seeds its own folder (fees, applications, the
   advocate signing rule; see `data/seed/README.md`). Without the advocate
   signing rule the `SIG-03` default applies (`cases.W003` warns), e.g. for Kerala:
   ```bash
   docker compose --env-file .env -f docker/docker-compose.yml exec web python manage.py seed /data/seed/kerala/signing/
   ```

4. **Access the application:**

   | Service | URL | Notes |
   |---------|-----|-------|
   | API Root | http://localhost:8000/api/v1/ | Main API endpoint |
   | Swagger UI | http://localhost:8000/api/docs/ | Interactive API docs |
   | OpenAPI Schema | http://localhost:8000/api/schema/ | API specification |
   | Admin Panel | http://localhost:8000/admin/ | Use superuser from step 3 |
   | Health Check | http://localhost:8000/health/ | Service status |

5. **Development tools:**

   | Service | URL | Credentials | Purpose |
   |---------|-----|-------------|---------|
   | MailHog | http://localhost:8025 | - | View test emails |
   | Adminer | http://localhost:9090 | See `.env` postgres credentials | Database UI |
   | Rustfs Console | http://localhost:9001 | `admin` / `admin123` | S3 storage browser |
   | Dramatiq Dashboard | http://localhost:8080 | - | Background jobs monitor |

## Common commands

The project includes a [Makefile](Makefile) with shortcuts for common tasks:

```bash
make up          # Start all services
make down        # Stop all services
make logs        # View logs (press Ctrl+C to exit)
make test        # Run tests
make superuser   # Create Django superuser
make shell       # Open Django shell
make migrate     # Run migrations (rarely needed - runs automatically on startup)
make lint        # Check code quality with ruff
make format      # Format code with ruff
```

Run `make help` to see all available commands.

The Makefile uses podman when it is installed and falls back to docker; force
one with `make up CONTAINER_ENGINE=docker`. On podman, `make up` also prepares
the rustfs data directories and works around a podman-compose bug that leaves
containers stuck in `Created` (see the comments in the Makefile).

Pincode pre-fill needs location data, which the repository does not ship. The
states, districts and pincodes are seeded from TOML with the `seed` command
(`python manage.py seed states.toml districts.toml pincodes.toml`); the data and
its CSV-to-TOML converter live in the
[`dristi-be-experiments`](https://github.com/pucardotorg/dristi-be-experiments)
repo (see [data/seed/README.md](data/seed/README.md)).

## Testing

Tests are pytest, app-scoped under `src/apps/<app>/tests/`; see
[docs/development.md](docs/development.md#running-tests) for how to run them
locally and in Docker. Flow tests — several API calls in sequence, state built
through the `seed` command or services, admin actions in between — live in the
app's `tests/integration/` package and follow
[spec/0037-integration-testing.md](spec/0037-integration-testing.md). They get
the `integration` mark automatically, so the two suites can be run separately:

```bash
cd src
pytest -m integration        # flow suites only
pytest -m "not integration"  # unit suites only
```

A test can also be pinned to an externally tracked scenario ID with
`@pytest.mark.scenario("CMS-PAGES-2")`. Every ID is documented in
`scenarious/app_<domain>.md` (for example
[scenarious/app_cms.md](scenarious/app_cms.md)). Run tests by ID, or regenerate
the ID → test map, with:

```bash
pytest --scenario CMS-PAGES-2                        # one scenario (repeatable)
pytest apps/cms --scenario-report scenario-map.json  # ID → tests map
```

## Scheduled and delayed jobs

Background jobs are Dramatiq actors in `src/apps/<app>/tasks.py`, run by the
`worker` service. Two kinds of jobs run later rather than now. Both are
specified in [spec/0026-dramatiq-crontab.md](spec/0026-dramatiq-crontab.md).

**Periodic job (on a timetable).** Add `@cron(...)` from
[`dramatiq-crontab`](https://github.com/voiio/dramatiq-crontab) on top of the
actor. A separate `scheduler` service (`python manage.py crontab`) enqueues it
on each tick, and the worker runs it:

```python
from dramatiq import actor
from dramatiq_crontab import cron


@cron("*/5 * * * *")  # every 5 minutes, UTC
@actor(max_retries=0)
def expire_stale_transactions() -> int: ...
```

A scheduled actor must:

- live in `<app>/tasks.py` of an installed app;
- take no arguments;
- be idempotent and safe to run twice at once;
- process a bounded batch per run;
- use `max_retries=0`.

Cron expressions are in UTC, and the day of week must be a name (`Sun`), not a
number. Schedules are read when the scheduler starts, so restart it after a
change. See spec 0026 §4 for the full checklist.

**One-off delayed job (for example, "run once, 30 minutes from now").** No
scheduler is needed. Send a delayed message after the transaction commits:

```python
from datetime import timedelta
from functools import partial

from django.db import transaction

transaction.on_commit(
    partial(my_actor.send_with_options, args=(str(obj.pk),), delay=timedelta(minutes=30))
)
```

The message is kept in Redis and runs no earlier than the delay. Delivery is at
least once, and the delay must be under 7 days. To make the job run exactly
once, have the actor re-read the row under `select_for_update` and do nothing
unless the row is still in the state the job was scheduled for. Rescheduling or
cancelling is done by changing that state. See spec 0026 §5.

## Pre-commit hooks

The repo uses [pre-commit](https://pre-commit.com/) to run Ruff (lint with auto-fix, then format) automatically on every `git commit`. The hooks are defined in [.pre-commit-config.yaml](.pre-commit-config.yaml).

One-time setup after cloning:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r src/requirements/local.txt   # includes pre-commit
pre-commit install                          # installs the git hook
```

From then on, each commit runs Ruff on the staged files. If Ruff fixes or reformats anything, the commit is stopped so you can review the changes. Run `git add` and commit again.


## Documentation

- [docs/development.md](docs/development.md) — developer setup, running tests, linting, and background jobs.
- [docs/production.md](docs/production.md) — production deployment guide.
- [docs/architecture.md](docs/architecture.md) — system architecture and component overview.
- [agents.md](agents.md) — conventions and workflows for AI coding assistants.

## Project structure

```
.
├── .github/workflows/      # GitHub Actions
├── docker/                 # Dockerfile, compose files, nginx config
├── src/                    # Django project source
│   ├── config/             # Django settings split by environment
│   ├── apps/
│   │   ├── core/           # Shared utilities, base model, example tasks
│   │   ├── users/          # Custom user model
│   │   └── api/            # DRF API views, serializers, routes
│   ├── requirements/
│   └── manage.py
├── .env.example
├── .env.prod.example
├── pyproject.toml
├── README.md
├── agents.md
├── docs/
│   ├── architecture.md
│   ├── development.md
│   └── production.md
├── .agents/
│   └── skills/
│       └── SKILL.md
```

## Environment variables

Copy `.env.example` to `.env` for local development. See `.env.prod.example` for production variables.

| Variable | Description | Example |
| --- | --- | --- |
| `DJANGO_SETTINGS_MODULE` | Settings module to use | `config.settings.local` |
| `SECRET_KEY` | Django secret key | long random string |
| `ALLOWED_HOSTS` | Comma-separated list of allowed hosts | `localhost,api.example.com` |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins for CSRF-protected requests | `https://api.example.com` |
| `CORS_ALLOWED_ORIGINS` | Comma-separated frontend origins allowed by CORS (local `:3000` is a common default; use your actual frontend port if different) | `https://app.example.com` |
| `CORS_ALLOW_CREDENTIALS` | Allow cross-origin cookies/credentials for browser API calls | `True` |
| `FF_ALPHA_RELEASE` | Release APIs that are under Alpha | `False` |
| `API_DOCS_ENABLED` | Serve the OpenAPI schema (`/api/schema/`) and Swagger UI (`/api/docs/`); both return 404 when off | `False` |
| `DATABASE_URL` | PostgreSQL connection URL | `postgres://user:pass@db:5432/dristi` |
| `CACHE_REDIS_URL` | Redis connection for Django cache | `redis://redis:6379/1` |
| `CACHE_ENABLED` | Enable or disable Django's cache backend. When disabled, Django uses the dummy cache backend. | `True` |
| `CACHE_KEY_PREFIX` | Prefix added to Django cache keys to namespace cached data. | `dristi-dev` |
| `STATE_CACHE_REDIS_URL` | Redis database for state that exists nowhere else, such as case draft sessions. Not affected by `CACHE_ENABLED`; use a database separate from `CACHE_REDIS_URL`, on a server whose `maxmemory-policy` does not evict keys. | `redis://redis:6379/3` |
| `CACHALOT_ENABLED` | Enable or disable django-cachalot automatic ORM query caching. Defaults to `CACHE_ENABLED`. | `True` |
| `CACHALOT_TIMEOUT` | Default lifetime of django-cachalot cached ORM query results, in seconds. | `120` |
| `RULES_EVALUATION_TIMEOUT_SECONDS` | Per-evaluation time limit for business rules, in seconds. A GoRules evaluation that times out still finishes in the background. | `2` |
| `RULES_MAX_EXPRESSION_BYTES` | Maximum UTF-8 size of a stored business rule expression or JDM document. | `262144` |
| `RULES_MAX_CONCURRENT_EVALUATIONS` | Per-process, per-engine limit on business rule evaluations in flight, including timed-out GoRules evaluations still finishing in the background. Further evaluations fail fast until a slot frees. | `16` |
| `RULES_ADMIN_DRY_RUN_REQUIRED` | Require a passing sample evaluation (dry run) before a business rule can be saved in admin. | `True` |
| `DRAMATIQ_BROKER_URL` | Redis connection for Dramatiq | `redis://redis:6379/2` |
| `NOTIFICATIONS_REDIS_URL` | Redis database for in-app notification streams (spec 0031). Use a database separate from the cache and broker. | `redis://redis:6379/4` |
| `NOTIFICATIONS_STREAM_PREFIX` | Key prefix for per-user notification streams | `dristi:notifications` |
| `NOTIFICATIONS_REDIS_SOCKET_CONNECT_TIMEOUT` | Redis connect timeout (s) for the notification stream client | `5` |
| `NOTIFICATIONS_REDIS_SOCKET_TIMEOUT` | Redis socket read timeout (s); must exceed `NOTIFICATIONS_SSE_HEARTBEAT_SECONDS` so a healthy blocking read returns first | `20` |
| `NOTIFICATIONS_STREAM_MAXLEN` | Approx. entries retained per user for `Last-Event-ID` replay | `1000` |
| `NOTIFICATIONS_STREAM_TTL_SECONDS` | Replay-tail lifetime, refreshed on every publish | `604800` |
| `NOTIFICATIONS_SSE_HEARTBEAT_SECONDS` | SSE keep-alive interval; stay below proxy idle timeouts | `15` |
| `NOTIFICATIONS_SSE_RETRY_MS` | SSE client reconnect hint | `3000` |
| `NOTIFICATIONS_SSE_MAX_DURATION_SECONDS` | Max lifetime of one SSE connection before the client reconnects | `1800` |
| `NOTIFICATIONS_SSE_READ_COUNT` | Max entries read from the stream per poll | `100` |
| `NOTIFICATIONS_TASK_TIME_LIMIT` | Dramatiq time limit (ms) for the publish actor | `60000` |
| `EMAIL_URL` | Email backend URL | `smtp://user:pass@smtp:587` |
| `MESSAGING_TEMPLATE_ENGINE` | Template engine for message rendering (`jinja2` or `mustache`) | `jinja2` |
| `MESSAGING_DUMMY_SMS_ENDPOINT` | HTTP endpoint for the dummy SMS backend | `http://httpbin:8080/post` |
| `MESSAGING_EMAIL_BACKEND` | Email backend mode (`smtp` or `django`) | `smtp` |
| `MESSAGING_EMAIL_HOST` | SMTP host for the messaging email backend | `smtp.example.com` |
| `MESSAGING_EMAIL_PORT` | SMTP port for the messaging email backend | `587` |
| `MESSAGING_EMAIL_HOST_USER` | SMTP username for the messaging email backend | `notifications@example.com` |
| `MESSAGING_EMAIL_HOST_PASSWORD` | SMTP password for the messaging email backend | secret |
| `MESSAGING_EMAIL_USE_TLS` | Enable TLS for the messaging SMTP backend | `True` |
| `MESSAGING_EMAIL_USE_SSL` | Enable SSL for the messaging SMTP backend | `False` |
| `MESSAGING_EMAIL_DEFAULT_FROM` | Default sender for messaging emails | `Dristi <notifications@example.com>` |
| `MESSAGING_EMAIL_TIMEOUT` | SMTP connection timeout in seconds | `30` |
| `MESSAGING_RETRY_DELAY_BASE` | Base retry delay in seconds (exponential backoff) | `60` |
| `MESSAGING_RETRY_DELAY_MAX` | Maximum retry delay in seconds | `3600` |
| `MESSAGING_TASK_TIME_LIMIT` | Dramatiq time limit for `send_message` in milliseconds; must exceed any gateway timeout | `600000` |
| `OTP_MAX_ATTEMPTS` | Wrong guesses allowed against one OTP before it is destroyed | `5` |
| `DEPLOYMENT_ENV` | Which deployment this is (`production`, `staging`, `demo`, ...); every deployment runs the production settings, so this tells real production apart. Unset or blank in the production settings means `production`. Only `local`, `test`, `demo` and `staging` may turn on `OTP_FIXED_CODE_ENABLED` | `demo` |
| `OTP_FIXED_CODE_ENABLED` | Demo/audit/automation only: use `OTP_FIXED_CODE` instead of a random registration or sign-in code, with no SMS sent (other codes stay random). Anyone can sign in as any number, so startup refuses it unless `DEPLOYMENT_ENV` is `local`, `test`, `demo` or `staging` | `False` |
| `OTP_FIXED_CODE` | The fixed one-time code (`OTP_LENGTH` digits); used only while `OTP_FIXED_CODE_ENABLED` is on | `123456` |
| `ADVOCATE_SEARCH_THROTTLE_RATE` | Per-user rate of `GET /advocates?search=` (finding an advocate to add to a case); blank disables it | `60/min` |
| `ORDERS_CHANGES_THROTTLE_RATE` | Per-user rate of `GET /orders/{id}/changes/`, the live view each open draft polls every 2 seconds; blank disables it | `120/min` |
| `ORDERS_TEXT_THROTTLE_RATE` | Per-user rate of `PATCH /orders/{id}/text/`, the order text's autosave; blank disables it | `120/min` |
| `PASSWORD_RESET_WINDOW_SECONDS` | How long a verified password-reset code allows the new password to be set, in seconds | `600` |
| `CDAC_SMS_URL` | CDAC gateway endpoint (required when the CDAC backend is active) | `https://msdgweb.mgov.gov.in/esms/sendsmsrequestDLT` |
| `CDAC_SMS_USERNAME` | CDAC username | `dristi` |
| `CDAC_SMS_PASSWORD` | CDAC password; hashed (SHA-1) before transmission, never sent in plaintext | secret |
| `CDAC_SMS_SENDER_ID` | Registered DLT sender ID | `DRISTI` |
| `CDAC_SMS_SECURE_KEY` | Signature key for the SHA-512 request key; never logged | secret |
| `CDAC_SMS_TEMPLATE_ID` | Fallback DLT template ID when the template has none | `1234567890` |
| `CDAC_SMS_MOBILE_PREFIX` | Prefix applied to the recipient number at request time | `91` |
| `CDAC_SMS_ENABLED` | Master kill-switch; `False` marks messages `filtered` without contacting the gateway | `True` |
| `CDAC_SMS_TIMEOUT` | Gateway connect/read timeout in seconds | `30` |
| `CDAC_SMS_VERIFY_SSL` | Verify gateway TLS certificates (rejected in production when `False`) | `True` |
| `CDAC_SMS_SUCCESS_CODES` | Allowed HTTP statuses | `200,201,202` |
| `CDAC_SMS_ERROR_CODES` | Disallowed HTTP statuses | empty |
| `CDAC_SMS_VERIFY_RESPONSE` | Enable the response body substring check | `False` |
| `CDAC_SMS_VERIFY_RESPONSE_CONTAINS` | Literal the gateway body must contain | `MsgID` |
| `CDAC_SMS_PRINT_RESPONSE` | Log the gateway status and body (secrets redacted) | `True` |
| `CDAC_SMS_WHITELIST_NUMBERS` | Allowed recipient patterns (`X` = one digit, `*` = remaining digits); empty allows all | `98765XXXXX` |
| `CDAC_SMS_BLACKLIST_NUMBERS` | Suppressed recipient patterns | `9876*` |
| `CDAC_SMS_USE_DEFAULT_NUMBER` | Redirect every SMS to `CDAC_SMS_DEFAULT_NUMBER` (rejected in production) | `False` |
| `CDAC_SMS_DEFAULT_NUMBER` | 10-digit test recipient used by the override | `9000000000` |
| `S3_API_ENDPOINT` | S3-compatible API endpoint for media uploads | `http://rustfs:9000` |
| `S3_BUCKET` | S3 bucket for media uploads | `dristi-media` |
| `S3_ACCESS_KEY` | S3 access key | `minioadmin` |
| `S3_SECRET_KEY` | S3 secret key | `minioadmin` |
| `FILE_MAX_SIZE_BYTES` | Largest single file `apps.files` will accept (15 MB) | `15728640` |
| `FILE_MAX_COUNT_PER_UPLOAD` | Most files allowed in one `upload_file` call | `10` |
| `FILE_MAX_READ_BYTES` | Largest file `get_file_content()` will open into memory. Defaults to `FILE_MAX_SIZE_BYTES`. | `15728640` |
| `FILE_SYSTEM_USER_ID` | System account (email, mobile number or pk) that background uploads such as generated PDFs are attributed to | `system@dristi.internal` |
| `PDF_EXTERNAL_API_TIMEOUT_SECONDS` | Connect/read timeout for external API and localization calls made by PDF mappings | `10` |
| `PDF_EXTERNAL_API_MAX_RETRIES` | In-call retries for external API / localization / image fetches on timeouts and 5xx | `2` |
| `PDF_EXTERNAL_API_MAX_CALLS_PER_JOB` | Maximum distinct external API calls one document may make | `20` |
| `PDF_IMAGE_DOWNLOAD_TIMEOUT_SECONDS` | Timeout for image downloads | `10` |
| `PDF_IMAGE_MAX_BYTES` | Largest image a PDF mapping will fetch or accept | `5242880` |
| `PDF_FETCH_ALLOWED_HOSTS` | Hosts external API/image URLs may target; empty allows any | `hrms.internal,cdn.internal` |
| `PDF_MAX_RECORDS_PER_DOCUMENT` | Bulk chunk size (records per generated document) | `100` |
| `PDF_BULK_MAX_PARALLEL_CHUNKS` | Bulk chunks in flight per job | `4` |
| `PDF_SYNC_RENDER_TIMEOUT_SECONDS` | Hard deadline for `POST /api/v1/pdf/render/` | `10` |
| `PDF_MAX_REQUEST_DATA_BYTES` | Largest `data` payload accepted by the PDF APIs | `2097152` |
| `PDF_CONFIG_CACHE_TIMEOUT_SECONDS` | Cache lifetime of PDF template configuration | `3600` |
| `PDF_LOCALIZATION_BASE_URL` | Localization service queried by `localization` mappings; empty uses inline messages only | `https://l10n.internal/messages` |
| `PDF_LOCALIZATION_CACHE_TIMEOUT_SECONDS` | Cache lifetime of localization messages per tenant/module/locale | `3600` |
| `PDF_JOB_MAX_RETRIES` | Job-level retries for transient PDF generation failures | `3` |
| `PDF_RETRY_DELAY_BASE_SECONDS` | Base of the exponential backoff between PDF retries | `30` |
| `PDF_RETRY_DELAY_MAX_SECONDS` | Cap of the PDF retry backoff | `900` |
| `PDF_TASK_TIME_LIMIT_MS` | Dramatiq time limit for PDF actors in milliseconds | `600000` |
| `PDF_SIGNATURE_CONTAINER_BYTES` | Signature container reserved by `prepare_for_signing`; must exceed the largest ESP PKCS#7 | `16384` |
| `PDF_SIGNATURE_HASH_ALGORITHM` | ByteRange digest algorithm (`SHA256`, `SHA384`, `SHA512`); must match the ESP request | `SHA256` |
| `PDF_MAX_SIGN_INPUT_BYTES` | Largest PDF accepted by the signing primitives; keep it at or above `FILE_MAX_SIZE_BYTES`, or an accepted upload cannot be signed | `20971520` |
| `CASE_PDF_TENANT_ID` | Tenant (state code) the e-filing complaint PDF is rendered for; the complaint template is seeded from `data/seed/core/pdf` | `kl` |
| `ESIGN_DEFAULT_PROVIDER` | Name of the provider used when a caller does not pass `signing_method` (spec 0038). Resolved in production against the available map (`cdac`, `dsc`). | `cdac` |
| `ESIGN_REGISTERED_PROVIDERS` | Comma-separated provider names registered besides the default, so in-flight transactions keep resolving after the default moves. Add `dsc` only once the registered-DSC binding is on (spec 0038 #18.1; `dsc_esign.E006` refuses it in production before) | `cdac,dsc` |
| `ESIGN_ENABLED_METHODS` | Comma-separated signing methods offered to callers; empty means every registered provider. `dsc` only once the registered-DSC binding is on (spec 0038 #18.1) | `cdac,dsc` |
| `ESIGN_PROVIDER` | **Deprecated** single-provider alias, used only when the three keys above are empty (local/CI default is the mock provider) | `addon.cdac_esign.provider.CDACESignProvider` |
| `ESIGN_MAX_CLIENT_SIGNATURE_BYTES` | Largest client-supplied PKCS#7 accepted at `_complete` (DSC) | `262144` |
| `ESIGN_ENABLED` | Kill switch; initiation returns 503 when disabled | `True` |
| `ESIGN_TRANSACTION_TTL` | Seconds a transaction waits for the ESP callback | `900` |
| `ESIGN_CALLBACK_GRACE_PERIOD` | Seconds a late callback is still accepted | `300` |
| `ESIGN_RESTART_COOLDOWN_SECONDS` | Seconds a signer waits before starting again over their own abandoned `PENDING` attempt (closed the ESP window); `0` restarts at once. Others stay blocked until it ends | `30` |
| `ESIGN_SIGNING_STUCK_TIMEOUT` | Seconds before a row stuck in `SIGNING` is reconciled | `300` |
| `ESIGN_MAX_ATTEMPTS` | Maximum signing attempts per document | `3` |
| `ESIGN_PLACEHOLDER_RETENTION` | Days a prepared (placeholder) PDF is kept after a transaction ends | `7` |
| `ESIGN_UI_REDIRECT_URL` | Server-side redirect target the ESP callback sends the browser to. Required and `https://` in production. | `https://app.example.com/esign/return` |
| `FRONTEND_URL` | Frontend base URL used in links sent by SMS, e.g. where each signatory confirms a physically signed filing (`{FRONTEND_URL}/cases/{case_id}/physical-sign?token=…`) | `https://app.example.com` |
| `ESIGN_CALLBACK_THROTTLE_RATE` | Per-IP throttle for the public callback; blank disables it | `60/min` |
| `ESIGN_CALLBACK_MAX_BODY_BYTES` | Largest callback body accepted | `262144` |
| `ESIGN_SYSTEM_ACTOR_ID` | Actor recorded for callback-leg uploads when a transaction has no signer | `system` |
| `CDAC_ESIGN_URL` | C-DAC ESP endpoint the browser posts the signing form to | `https://esign.cdac.gov.in/...` |
| `CDAC_ESIGN_ASP_ID` | ASP identifier issued by C-DAC | `ASP-123` |
| `CDAC_ESIGN_RESPONSE_URL` | Absolute `https://` callback URL registered with C-DAC | `https://api.example.com/api/v1/esign/_signed/` |
| `CDAC_ESIGN_KEYSTORE_PATH` | PKCS#12 keystore holding the ASP key and certificate | `/run/secrets/asp-keystore.p12` |
| `CDAC_ESIGN_KEYSTORE_PASSWORD` | Keystore password; never logged or persisted | secret |
| `CDAC_ESIGN_RESPONSE_CERT` | C-DAC certificate the response signature is verified against (required in production) | PEM or base64 |
| `CDAC_ESIGN_VERSION` | eSign API version | `2.1` |
| `CDAC_ESIGN_AUTH_MODE` | Authentication mode (`1` = Aadhaar OTP) | `1` |
| `CDAC_ESIGN_HASH_ALGORITHM` | Digest algorithm declared to the ESP; must match `PDF_SIGNATURE_HASH_ALGORITHM` | `SHA256` |
| `CDAC_ESIGN_EKYC_ID_TYPE` | eKYC id type | `A` |
| `CDAC_ESIGN_CONSENT` | Consent flag sent as `sc` | `Y` |
| `CDAC_ESIGN_TXN_TEMPLATE` | Template for the ESP correlation id; must keep `{transaction_id}` | `{module}-{transaction_id}` |
| `CDAC_ESIGN_RESPONSE_MAX_SKEW` | Seconds of clock skew allowed on the response `ts` | `900` |
| `CDAC_ESIGN_VERIFY_RESPONSE_SIGNATURE` | Verify the response XMLDSig; rejected as `False` in production | `True` |
| `CDAC_ESIGN_ALLOW_SHA1_RESPONSE` | Also accept RSA-SHA1 / SHA-1 response signatures. C-DAC signs eSign 2.1 responses with SHA-1, so it must be `True` for them to verify | `False` |
| `CDAC_ESIGN_RESPONSE_FIELD` | Form field the ESP delivers the response document under, when it is not one of the known names | `msg` |
| `DSC_ESIGN_AGENT_URL` | Local pyHanko signing-agent URL returned to the browser as `action_url` when signing with a DSC token (spec 0038) | `http://localhost:1620/sign` |
| `DSC_ESIGN_TRUST_ROOTS` | India CCA trust anchors (PEM bundle or directory) the DSC certificate must chain to. Required in production; without it, untrusted certs are refused unless `DSC_ESIGN_ALLOW_UNTRUSTED_CERT` is set | `/run/secrets/cca-trust-roots.pem` |
| `DSC_ESIGN_ALLOW_UNTRUSTED_CERT` | Accept a certificate that does not chain to a trust root (self-signed). Non-production only; a system check forbids it in production | `False` |
| `DSC_ESIGN_REQUIRE_REGISTERED_CERT` | Require the signing certificate to match the signer's registered DSC via `DSC_ESIGN_IDENTITY_RESOLVER` (spec 0038 #8.1.4). While `False`, a registered `dsc` is `dsc_esign.E006` in production (`W003` elsewhere) | `False` |
| `DSC_ESIGN_IDENTITY_RESOLVER` | Dotted path of a callable returning the acceptable certificate fingerprints for a transaction's signer; required when the binding above is on | *(empty)* |
| `PAYMENT_DEFAULT_PROVIDER` | Name (a key of the `PAYMENT_PROVIDERS` setting) of the provider new payments are started with; empty leaves payments `INITIATED` for an operator. Payments in flight keep their own provider. | `mock` locally, empty in production until a gateway addon ships |
| `PAYMENT_REGISTERED_PROVIDERS` | Comma-separated provider names kept registered besides the default, so payments still pending at a provider that is no longer the default keep resolving through its callback and poller | empty; `egras` while switching away from e-GRAS |
| `PAYMENT_SELECTABLE_PROVIDERS` | Comma-separated, ordered provider names a payer may choose per payment (`provider` on create); empty means the default only. Must include `PAYMENT_DEFAULT_PROVIDER`; every name is registered (spec 0032 #4.2) | `egras,offline` |
| `PAYMENT_COLLECTION_LOOKUP_THROTTLE_RATE` | Per-user rate of failed collection-desk lookups; blank disables it (spec 0032 #15) | `120/min` |
| `PAYMENT_DEFAULT_CURRENCY` | Currency a demand is raised in when none is given | `INR` |
| `PAYMENT_UI_REDIRECT_URL` | Server-side redirect target of the provider callback; `https://` in production | `https://app.example.com/payments/return` |
| `PAYMENT_CALLBACK_THROTTLE_RATE` | Per-IP throttle for the public callback; blank disables it | `60/min` |
| `PAYMENT_PUSH_THROTTLE_RATE` | Throttle for the generic server-to-server push endpoint (spec 0043); blank disables it | `600/min` |
| `PAYMENT_CALLBACK_MAX_BODY_BYTES` | Largest callback body accepted | `65536` |
| `PAYMENT_STATUS_POLL_INTERVAL_SECONDS` | First status-poll interval for a pending payment; doubles each poll | `300` |
| `PAYMENT_STATUS_POLL_MAX_INTERVAL_SECONDS` | Cap of the doubling poll interval | `21600` |
| `PAYMENT_STATUS_POLL_BATCH_SIZE` | Provider transactions checked per poller run | `200` |
| `PAYMENT_BATCH_MAX_DEMANDS` | Most demands one cross-demand payment may cover | `50` |
| `PAYMENT_CONFIRM_THROTTLE_RATE` | Per-user rate of payer-requested status checks (`POST .../confirm/`); blank disables it | `10/min` |
| `PAYMENT_CONFIRM_MIN_INTERVAL_SECONDS` | Least time between two provider checks of one payment asked for by its payer; a check sooner returns the payment as it is | `30` |
| `PAYMENT_MOCK_CALLBACK_BASE_URL` | API origin the mock provider's form posts back to (local only) | `http://localhost:8000` |

## Services included

The Docker Compose stack includes:

- **PostgreSQL 16** - Primary database
- **Redis 7** - Cache and message broker for Dramatiq
- **Rustfs** - S3-compatible object storage for media files
- **MailHog** - Email testing (catches all outgoing emails)
- **Adminer** - Database management UI
- **Dramatiq Dashboard** - Background job monitoring
- **httpbin** - HTTP testing service (for dummy SMS backend)

### e-GRAS payment gateway addon (spec 0022)

The e-GRAS addon (`addon.egras_payment_gateway`) is the real payment provider.
It is enabled from the environment: set `PAYMENT_DEFAULT_PROVIDER=egras` and
`config.settings.production` (and `config.settings.local`) registers `"egras"`
in `PAYMENT_PROVIDERS` for you. The addon's system checks require every value
below only when `"egras"` is a registered provider, so a deployment that is not
yet onboarded with NIC leaves `PAYMENT_DEFAULT_PROVIDER` empty — no provider is
registered, the checks stay silent, and the app boots normally. Local and CI
need no e-GRAS codes.

To stop new e-GRAS payments, or to move to another gateway, change
`PAYMENT_DEFAULT_PROVIDER` but set `PAYMENT_REGISTERED_PROVIDERS=egras` until
`python manage.py payments_provider_usage egras` shows nothing pending (at most
`EGRAS_PENDING_HORIZON` days). Unregistering e-GRAS earlier strands those
payments: their callbacks return 404 and the poller cannot verify them.
`EGRAS_ENABLED=False` is the quicker kill switch and keeps verification running. Removing the `EGRAS_*` block and the `INSTALLED_APPS`
entry removes the integration entirely.

| Variable | Purpose | Example |
| --- | --- | --- |
| `EGRAS_PAYMENT_URL` | NIC e-Challan posting URL the browser submits the form to (UAT: `https://staging.egrashry.nic.in/webpages/EgEChallan_Excise.aspx`) | `https://egrashry.nic.in/webpages/EgEChallan_Excise.aspx` |
| `EGRAS_VERIFY_URL` | SOAP GRN status service used for server-to-server verification (UAT: `https://staging.egrashry.nic.in/grn_status.asmx`) | `https://egrashry.nic.in/grn_status.asmx` |
| `EGRAS_RETURN_URL` | Absolute `https://` callback URL; must end `/api/v1/payments/providers/egras/_callback` | `https://api.example.com/api/v1/payments/providers/egras/_callback` |
| `EGRAS_DEPT_CODE` | 3-character department code from the budget | `DRI` |
| `EGRAS_DTO` / `EGRAS_STO` | 2-digit treasury / sub-treasury codes | `01` / `02` |
| `EGRAS_DDO` | 4-character drawing & disbursing officer code | `DDO1` |
| `EGRAS_OFFICE_NAME` | 8-character office name; defaults to `DTO+STO+DDO` | `0102DDO1` |
| `EGRAS_RESPONSE_KEY_PATH` | Path to the NIC-issued key file for decrypting the encrypted callback (`payRes`); decodes to 16/24/32 bytes | `/run/secrets/egras-response.key` |
| `EGRAS_RESPONSE_KEY_FORMAT` | How the key file stores the key — `raw` bytes (default, matching NIC's reference), or `base64` / `hex` text (whitespace trimmed). Confirm the format with NIC | `raw` |
| `EGRAS_USER_ID` | e-GRAS user id | `guest` |
| `EGRAS_SCHEME_MAP` | JSON: `account_head` or `charge_type` → 17-character scheme code `NNNN-NN-NNN-NN-NN` | `{"COURT_FEE": "0030-01-501-01-00"}` |
| `EGRAS_MAX_SCHEMES` | Government-charge scheme slots per transaction. Keep `1` until NIC confirms the field names of the second and later heads (spec 0022 Q-3); up to `4` once confirmed | `1` |
| `EGRAS_SERVICE_ACCOUNT_MAP` | JSON: `account_head` or `charge_type` → `IFSC-AccountNumber`, for charges credited straight to a bank account as e-GRAS service charges (posted as `SCHEMENAME5…9` / `FEEAMOUNT6…10`; at most 5 accounts; a key may not also be in `EGRAS_SCHEME_MAP`). A challan needs at least one government head besides them | `{"ADVOCATE_WELFARE_FUND": "PUNB0098810-0988102100001192"}` |
| `EGRAS_BANK_OPTIONS` | JSON list of `{code, label, group}` bank/UPI choices issued by NIC (internet-banking aggregator codes, e.g. `0001509` SBI, `0300103` Canara) | `[{"code": "0001509", "label": "SBI", "group": "NET_BANKING"}]` |
| `EGRAS_DEFAULT_BANK` | Bank code used when the client sends none; must be one of the options | `0001509` |
| `EGRAS_APPLICATION_PREFIX` | ≤ 2 alphanumeric characters prefixing the application number | `DR` |
| `EGRAS_REMARKS_TEMPLATE` | Remarks template; `{demand_numbers}` is filled in | `Dristi {demand_numbers}` |
| `EGRAS_PAYER_FALLBACK_CITY` / `_ADDRESS` / `_PINCODE` | Fallbacks when a payer field is empty after sanitisation | `NA` / `NA` / `000000` |
| `EGRAS_TIMEOUT` | Verification connect/read timeout in seconds | `15` |
| `EGRAS_VERIFY_SSL` | TLS certificate verification for the SOAP call; rejected as `False` in production | `True` |
| `EGRAS_PENDING_HORIZON` | Days a payment may stay pending (≥ 8; e-GRAS fails on the 8th day) | `9` |
| `EGRAS_NOT_FOUND_GRACE` | Hours a missing GRN stays `NOT_FOUND` before it is final | `2` |
| `EGRAS_ENABLED` | Kill switch; `False` refuses new payments while verification keeps resolving in-flight ones | `True` |

### SBIePay payment gateway addon (spec 0043)

> **Do not enable `sbiepay` in any environment until Q-1 is confirmed.** The AES
> packet format (checksum input, padding, key encoding) is still an assumption
> taken from the SBI integration kit (spec 0043 #7.1, Q-1); if it is wrong, every
> redirect fails at SBI. Confirm it against the kit's known-answer vectors and
> un-skip `test_kit_published_vectors` before pointing any deployment at SBIePay.

The SBIePay addon (`addon.sbiepay_payment_gateway`) collects through an SBI
merchant account using SBIePay's aggregator-hosted page (card data never touches
Dristi). Enable it from the environment like e-GRAS: set
`PAYMENT_DEFAULT_PROVIDER=sbiepay` (or add `sbiepay` to
`PAYMENT_SELECTABLE_PROVIDERS` next to `egras` / `offline`) and the production
settings register `"sbiepay"` in `PAYMENT_PROVIDERS` for you. The addon's system
checks require every value below only when `"sbiepay"` is a registered provider,
so local and CI need no SBIePay credentials.

The outcome is never taken from the browser or the server push: both are
untrusted hints that only say *which* payment to look up. Authenticity comes
only from the Double Verification (DV) web service, queried by Dristi's own
Merchant Order Number, plus the amount check in `apps.payments`. SBIePay also
posts a server-to-server push to the generic `POST
/api/v1/payments/providers/sbiepay/_push` endpoint (spec 0043 #10), which runs
the same verify-then-apply path and answers `200 OK`.

To stop new SBIePay payments, change `PAYMENT_DEFAULT_PROVIDER` but keep
`PAYMENT_REGISTERED_PROVIDERS=sbiepay` until `python manage.py
payments_provider_usage sbiepay` shows nothing pending (at most
`SBIEPAY_PENDING_HORIZON` days). `SBIEPAY_ENABLED=False` is the quicker kill
switch and keeps callbacks, push and DV resolving in-flight payments. Removing
the `SBIEPAY_*` block, the `INSTALLED_APPS` entry and the `PAYMENT_PROVIDERS`
entry removes the integration entirely.

| Variable | Purpose | Example |
| --- | --- | --- |
| `SBIEPAY_MERCHANT_ID` | SBI-issued merchant id (≤ 20 characters, no spaces); UAT and production differ | `1000020` |
| `SBIEPAY_KEY_PATH` | Path to the mounted file holding the Merchant Encryption Key; never in `.env` | `/run/secrets/sbiepay.key` |
| `SBIEPAY_KEY_FORMAT` | How the key file stores the key — `text` (UTF-8 bytes of the issued string, as the SBI kit does) or `base64` (confirm with SBI, spec 0043 Q-1) | `text` |
| `SBIEPAY_PAYMENT_URL` | Aggregator-hosted listener the browser posts the form to (UAT: `https://test.epay.sbiuat.bank.in/secure/AggregatorHostedListener`) | `https://epay.sbi.bank.in/secure/AggregatorHostedListener` |
| `SBIEPAY_VERIFY_URL` | Double Verification / status-query service (`…/payagg/statusQuery/getStatusQuery`) | `https://epay.sbi.bank.in/payagg/statusQuery/getStatusQuery` |
| `SBIEPAY_RETURN_URL` | Absolute `https://` callback URL (≤ 200 chars); must end `/api/v1/payments/providers/sbiepay/_callback`; sent as both the Success and Fail URL | `https://api.example.com/api/v1/payments/providers/sbiepay/_callback` |
| `SBIEPAY_PUSH_URL` | Push URL registered with SBI; validated only, never sent; must end `/api/v1/payments/providers/sbiepay/_push` | `https://api.example.com/api/v1/payments/providers/sbiepay/_push` |
| `SBIEPAY_PAYMODE` | Transaction-packet pay mode; the hosted page still offers every mode SBI enabled | `NB` |
| `SBIEPAY_ORDER_PREFIX` | ≤ 4 alphanumeric characters prefixing the Merchant Order Number | `DR` |
| `SBIEPAY_MULTI_ACCOUNT_ENABLED` | Split one transaction across several settlement accounts (spec 0043 #4.5); off by default | `False` |
| `SBIEPAY_ACCOUNT_MAP` | JSON: `account_head` or `charge_type` → SBIePay settlement-account identifier (≤ 100 chars). No default account | `{"ADVOCATE_WELFARE_FUND": "AWF-SETTLE-01"}` |
| `SBIEPAY_TIMEOUT` | DV connect/read timeout in seconds | `15` |
| `SBIEPAY_VERIFY_SSL` | TLS certificate verification for the DV call; rejected as `False` in production | `True` |
| `SBIEPAY_PENDING_HORIZON` | Days a payment may stay pending (≥ 7; a BOOKED transaction turns EXPIRED on the 7th day) | `8` |
| `SBIEPAY_NOT_FOUND_GRACE` | Hours a missing / aborted transaction stays `NOT_FOUND` before it is final | `2` |
| `SBIEPAY_ENABLED` | Kill switch; `False` refuses new payments while callbacks, push and DV keep resolving in-flight ones | `True` |

### Offline payment addon (spec 0032)

The offline addon (`addon.offline_payment`) lets a payer pay in person at a
court counter — cash, demand draft or card/UPI — and court staff record it.
Offer it next to e-GRAS with `PAYMENT_SELECTABLE_PROVIDERS=egras,offline`
(payers then send `"provider": "offline"`); the environment settings register
it. Counter staff work the collection desk with court actions held at the
establishment (spec 0017 Access), bundled in a court role such as Fee collector
(`data/seed/example` seeds one for local and QA stacks):
`payments.view_collections`, `payments.record_collection`, and optionally
`payments.record_late_collection` and `payments.cancel_collection`. Court roles
are held only by employee accounts. Staff use the collection APIs under
`/api/v1/payments/collections/`, or the "Collection requests" admin page, which
also needs `is_staff` and no `payments` model permission. Django permissions,
groups and superuser status grant no collection action.

When upgrading from a release that used the `*_payment_collection` Django
permissions: this release switches the desk, so grant the court role (and
`is_staff` for the admin page) immediately after deploying, and check that
`python manage.py check --database default` no longer reports `payments.W001`
(see `docs/production.md`, "The collection desk on court roles").

To stop offering it, remove `offline` from `PAYMENT_SELECTABLE_PROVIDERS` but
keep `PAYMENT_REGISTERED_PROVIDERS=offline` until
`python manage.py payments_provider_usage offline` shows nothing pending (at
most validity + grace + 1 day). Someone must still hold
`payments.record_collection` while it is wound down, or `payments.W001` is
reported. `OFFLINE_PAYMENT_ENABLED=False` refuses new
requests while open ones can still be recorded. Removing the `OFFLINE_PAYMENT_*`
block and the `INSTALLED_APPS` entry removes the integration entirely.

| Variable | Purpose | Example |
| --- | --- | --- |
| `OFFLINE_PAYMENT_ENABLED` | Kill switch for new requests; recording keeps working | `True` |
| `OFFLINE_PAYMENT_LABEL` | Name shown in the provider list | `Pay at the court counter` |
| `OFFLINE_PAYMENT_REFERENCE_PREFIX` | 2–4 upper-case letters starting every payment reference | `OFL` |
| `OFFLINE_PAYMENT_VALIDITY_DAYS` | Days after the issue date the payer may pay (1–90) | `7` |
| `OFFLINE_PAYMENT_RECORDING_GRACE_HOURS` | Hours after validity staff may still record money collected in time (0–168) | `24` |
| `OFFLINE_PAYMENT_METHODS` | Comma-separated subset of `CASH`, `DEMAND_DRAFT`, `POS` | `CASH,DEMAND_DRAFT` |
| `OFFLINE_PAYMENT_COUNTERS` | JSON list of `{code, label, address, hours}` where money is accepted | `[{"code": "EKM-CJM", "label": "CJM Court, Ernakulam"}]` |
| `OFFLINE_PAYMENT_DEFAULT_COUNTER` | Counter used when the payer picks none; one of the codes | `EKM-CJM` |
| `OFFLINE_PAYMENT_INSTRUCTIONS` | Instructions shown to the payer (≤ 500 characters) | `Quote the payment reference at the counter and keep the receipt.` |
| `OFFLINE_PAYMENT_PAYABLE_TO` | In whose favour a demand draft is drawn; required with `DEMAND_DRAFT` | `Chief Judicial Magistrate, Ernakulam` |
| `OFFLINE_PAYMENT_MAX_AMOUNT` | Largest request offered offline; empty for no cap | `50000.00` |
| `OFFLINE_PAYMENT_CASH_MAX_AMOUNT` | Largest amount accepted in cash; empty for no cap | `199999.00` |
| `OFFLINE_PAYMENT_ALLOWED_CHARGE_TYPES` | Comma-separated `ChargeType` values offline may collect; empty allows all | `COURT_FEE,PROCESS_COURT_FEE` |
| `OFFLINE_PAYMENT_RECEIPT_PATTERN` | Regex a receipt number must match after trimming and upper-casing | `^[A-Z0-9][A-Z0-9/-]{0,63}$` |
| `OFFLINE_PAYMENT_DD_MAX_AGE_DAYS` | Oldest demand draft accepted, in days before collection | `90` |

## Docker dependency profiles

The Docker image supports selecting which requirements file to install via the `REQUIREMENTS_FILE` build arg:

- Local compose (`docker/docker-compose.yml`) builds with `requirements/local.txt` (includes dev tools)
- Production compose (`docker/docker-compose.prod.yml`) builds with `requirements/production.txt`
- GitHub image publishing (`.github/workflows/docker-publish.yml`) also builds with `requirements/production.txt`

If you run `docker build` directly without setting `REQUIREMENTS_FILE`, it defaults to `requirements/production.txt`.

## CI/CD

- `.github/workflows/ci.yml` runs linting, Django system checks, and pytest on every push/PR.
- **Test coverage:** pytest measures coverage of `src/` (tests, migrations and settings excluded). CI fails if the total is below **85%** (`fail_under` in `pyproject.toml`). The report is uploaded to [Codecov](https://about.codecov.io/), which shows the coverage of each PR and of the lines it changes. The upload needs a `CODECOV_TOKEN` repository secret (Settings → Secrets and variables → Actions); without it the CI job fails. See [docs/development.md](docs/development.md#test-coverage) to measure coverage locally.
- `.github/workflows/docker-publish.yml` builds and pushes the Docker image to GitHub Container Registry on every push to `main`.
