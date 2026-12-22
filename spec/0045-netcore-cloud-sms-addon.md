# 0045 — Netcore Cloud SMS Gateway Addon (`addon.netcore_sms_gateway`)

## Status

Proposed

## References

- [0009 — Messaging Module](0009-messaging.md) — the consuming module; owns templates, `MessageLog`, queuing, retries and audit
- [0013 — CDAC SMS Gateway Addon](0013-addon-cdac-sms-gateway.md) — the first SMS gateway addon; this spec follows its structure and decisions wherever Netcore allows
- [0025 — Data Seeding Command](0025-data-seeding-command.md) — where SMS templates come from
- [0000 — API Coding Spec](0000-api-coding-spec.md) — style constraints
- Working request supplied by the gateway operator (credentials redacted):

  ```bash
  curl -k 'https://api2.sms.gov.in/failsafe/HTTPLink?username=XXXXXX&Signature=XXXXX&Mnumber=8982XXXXXX&Dlt_entity_id=XXXXXXXXXX&dlt_template_id=XXXXXXXXXXXXXXXXXXX&message=Crm/268/2023%20Samita%20Vs%20Kartik,%20Listed%20on%2013-10-2026,%20Court:%20Principal%20Judge%20Family%20Court.%20District%20and%20Subordinate%20Courts%20PHC&pin=XXXXXXXX'
  ```

> **Scope note.** Netcore Cloud is a *gateway*, not a messaging service. It runs
> the government SMS platform at `api2.sms.gov.in` (the NIC "failsafe" HTTP
> link). The addon owns that wire protocol and nothing else. Orchestration,
> templating, queuing, retries and audit stay in
> [0009-messaging.md](0009-messaging.md). The addon is used only through the
> `MESSAGING_BACKENDS["sms"]` setting, like
> [0013](0013-addon-cdac-sms-gateway.md).

## Context

Dristi already delivers SMS through `addon.cdac_sms_gateway` (0013). Some
deployments (for example Punjab & Haryana, `PHC` in the sample request) are given
credentials for the Netcore-run `sms.gov.in` gateway instead of CDAC `msdgweb`.

This gateway is much simpler than CDAC:

- one `GET` request with every field in the query string
- no password hashing, no request signature, no service-type mapping
- the same request for OTP, notification and transaction messages
- DLT entity ID and DLT template ID sent as plain parameters

The messaging module already provides everything else: `MessageTemplate.provider_template_id`,
`MessageLog.provider` / `provider_metadata` / `correlation_id`, the
`MessagePermanentError` / `MessageSendError` / `RecipientFilteredError`
vocabulary, and log-driven retries. **This spec makes no change to
`apps.messaging`.**

## Goals

- Ship `NetcoreSMSBackend` as a standalone, removable addon that implements 0009's
  `SMSSender` contract.
- Keep every Netcore-specific detail (endpoint, parameter names, encoding,
  response parsing, TLS) inside `addon/netcore_sms_gateway/`.
- Read credentials (username, PIN, sender ID, DLT entity ID) from the environment
  only.
- Read the DLT template ID per message from the database
  (`MessageTemplate.provider_template_id`).
- Make SMS gateway selection a per-deployment `.env` choice, so no code change is
  needed to pick CDAC or Netcore.

## Non-goals

- Changes to `apps.messaging` models, tasks, services or migrations.
- Delivery reports (DLR) and status polling.
- Bulk or multi-recipient sends. The gateway accepts comma-separated `Mnumber`,
  but 0009 sends one `MessageLog` per recipient.
- Whitelist/blacklist recipient patterns. CDAC has them, but the addons cannot
  share code (see §1), and staging only needs the default-number override.
- Unicode (regional-language) SMS. See §5.5 and open question 1.
- Running CDAC and Netcore in the same deployment, or failover between them.
- REST endpoints.

---

## 1. Module placement and dependency direction

```text
src/addon/
├── cdac_sms_gateway/          # 0013
└── netcore_sms_gateway/       # THIS SPEC
```

Dependency rules:

```text
addon.netcore_sms_gateway --- imports ----> apps.messaging (senders.sms, services)
addon.netcore_sms_gateway --- never imports --> addon.cdac_sms_gateway (and the reverse)
apps.messaging            --- never imports --> addon.*
config.settings.base      --- references --> "addon.netcore_sms_gateway.backend.NetcoreSMSBackend"
```

The two SMS addons are siblings. Neither imports the other, so each one can be
deleted without affecting the other. Small helpers that look alike in both (for
example phone-number normalization) are duplicated on purpose. If a third gateway
arrives, those helpers can be moved into `apps.messaging` (0013 open question 3).

Django registration:

```python
INSTALLED_APPS = [
    ...
    "addon.cdac_sms_gateway",
    "addon.netcore_sms_gateway",
    ...
]
```

The addon is installed only so it can register system checks. `AppConfig` sets
`name = "addon.netcore_sms_gateway"` and `label = "netcore_sms_gateway"`. It adds
no models, migrations, URLs, admin or middleware.

### 1.1 Layout

```text
src/addon/netcore_sms_gateway/
├── __init__.py
├── apps.py              # AppConfig; ready() imports checks
├── backend.py           # NetcoreSMSBackend(SMSSender)
├── client.py            # NetcoreClient: query string, TLS, timeout, GET
├── config.py            # NetcoreConfig, resolve_config(), validate(), is_active_backend()
├── constants.py         # provider name, parameter names, error codes, log events
├── checks.py            # Django system checks
├── response.py          # response parsing and failure classification
└── tests/
    ├── __init__.py
    ├── test_backend.py
    ├── test_client.py
    ├── test_config.py
    ├── test_checks.py
    ├── test_response.py
    ├── test_delivery.py     # stub broker end-to-end, mocked gateway
    └── test_isolation.py
```

There is no `hashing.py`, `unicode_encoding.py` or `filtering.py`, because the
gateway has no hashing or entity encoding, and the only recipient policy
(kill-switch plus default-number override) is a few lines in `backend.py`.

---

## 2. Where the gateway plugs in

```text
enqueue_sms(message_key, recipient, context)               [apps.messaging]
  |
  +-- MessageLog(status=pending) --> send_message.send(log_id) --> Redis --> worker
                                                                            |
send_message(log_id)                                        [apps.messaging]
  |
  +-- MessageTemplateRenderer --> RenderedMessage
  |      (body, category, recipient, provider_template_id  <-- MessageTemplate row)
  |
  +-- get_backend("sms") --> MESSAGING_BACKENDS["sms"] (string, from env)
                                  |
                                  v
                          NetcoreSMSBackend                 [addon.netcore_sms_gateway]
                                  |
             +--------------------+----------------------+
             |                    |                      |
       kill-switch /        phone + template ID     query parameters
       default number       validation              (credentials from env)
                                  |
                                  v
                          NetcoreClient.get()  -- HTTPS GET, TLS 1.2+, timeout
                                  |
                                  v
                          response.classify() --> provider_message_id | raise
```

The addon runs once per delivery attempt, synchronously, inside the Dramatiq
worker. It never enqueues, never writes `MessageLog`, and never decides retry
policy.

---

## 3. Responsibility boundary

| Concern | Owner |
| --- | --- |
| Template resolution, rendering, context validation | `apps.messaging.services` |
| `MessageLog` lifecycle, statuses, attempts, `provider_metadata` | `apps.messaging.tasks` |
| Enqueue, backoff, retry eligibility | `apps.messaging.tasks` |
| Backend lookup | `apps.messaging.senders` (`MESSAGING_BACKENDS`) |
| DLT template ID per message | `MessageTemplate.provider_template_id` (DB) |
| Credentials, entity ID, URL, transport options | addon `config.py` (env) |
| Kill-switch, default-number override, phone normalization | addon `backend.py` |
| Query-string building, TLS, timeout, GET, secret redaction | addon `client.py` |
| Response parsing and failure classification | addon `response.py` |

Where each value comes from:

| Gateway parameter | Source | Where it is stored |
| --- | --- | --- |
| `username` | `NETCORE_SMS_USERNAME` | env / secret store |
| `pin` | `NETCORE_SMS_PIN` | env / secret store |
| `Signature` | `NETCORE_SMS_SENDER_ID` (the 6-character DLT sender ID / header) | env |
| `Dlt_entity_id` | `NETCORE_SMS_DLT_ENTITY_ID` | env |
| `dlt_template_id` | `RenderedMessage.provider_template_id` | `MessageTemplate.provider_template_id` (DB) |
| `Mnumber` | `RenderedMessage.recipient["phone_number"]`, normalized | `MessageLog.recipient` |
| `message` | `RenderedMessage.body` | `MessageLog.rendered_content` |

---

## 4. Backend contract

```python
# addon/netcore_sms_gateway/backend.py
from apps.messaging.senders.sms import SMSSender


class NetcoreSMSBackend(SMSSender):
    """Deliver SMS through the Netcore-run sms.gov.in failsafe HTTP link."""

    provider_name = "netcore"  # recorded on MessageLog.provider

    def send(self, rendered_message) -> str | None:
        """Deliver one SMS.

        Returns the gateway request ID (stored as MessageLog.provider_message_id),
        or None when the accepted response carries none.

        Raises:
            MessagePermanentError  -- bad configuration, recipient or template; no retry
            MessageSendError       -- transient; apps.messaging schedules a retry
            RecipientFilteredError -- suppressed by policy; not a failure
        """
```

`send()` steps, in order:

1. `self._validate_message_type(rendered_message)`. Do not call `super().send()`,
   because that recurses (same note as CDAC and `DummySMSBackend`).
2. `cfg = resolve_config()`. If `cfg.validate()` reports problems, raise
   `MessagePermanentError(code=INVALID_CONFIGURATION)`.
3. If `NETCORE_SMS_ENABLED` is false, raise `RecipientFilteredError(reason="disabled")`
   without calling the gateway.
4. Normalize `recipient["phone_number"]` to a bare 10-digit Indian mobile number.
   The accepted input is `^\+?(91)?([6-9]\d{9})$` after stripping spaces and
   hyphens. A missing or invalid number raises
   `MessagePermanentError(code=INVALID_RECIPIENT)`.
5. If `NETCORE_SMS_USE_DEFAULT_NUMBER` is on, replace the number with
   `NETCORE_SMS_DEFAULT_NUMBER` (non-production only, §6.3).
6. Resolve the template ID (§5.3). If it is missing, raise
   `MessagePermanentError(code=MISSING_TEMPLATE_ID)`.
7. If the body is not plain text, raise
   `MessagePermanentError(code=UNSUPPORTED_CONTENT_TYPE)` (§5.5).
8. Build the parameters (§5.2), call `NetcoreClient(cfg).get(params, log_context)`,
   and return `response.classify(...)`.

Every `MessageTemplate.category` (`OTP`, `NOTIFICATION`, `TRANSACTION`) is sent
the same way. The gateway has no service type, so no category is rejected.

---

## 5. Wire contract

### 5.1 Endpoint

```text
GET https://api2.sms.gov.in/failsafe/HTTPLink?<query>
```

`GET` is part of the contract and cannot be configured. The URL can be configured
(`NETCORE_SMS_URL`) so a deployment can point at another `sms.gov.in` host that
NIC/Netcore provides.

### 5.2 Query parameters

Parameter names are **case-sensitive** and must match the working request
exactly:

| Parameter | Value |
| --- | --- |
| `username` | `cfg.username` |
| `pin` | `cfg.pin` |
| `Signature` | `cfg.sender_id` |
| `Mnumber` | `cfg.mobile_prefix` + normalized 10-digit number |
| `message` | `rendered_message.body`, stripped |
| `Dlt_entity_id` | `cfg.dlt_entity_id` |
| `dlt_template_id` | resolved template ID (§5.3) |

Encoding rules:

- Build the query with `urllib.parse.urlencode(params, quote_via=urllib.parse.quote)`.
  This encodes spaces as `%20`, as in the working request, instead of `+`.
  Do **not** use `requests`' default `params=` encoding.
- Every value is percent-encoded. This matters for the PIN, which can contain
  reserved characters such as `$` and `#`. An unencoded `#` would cut off the
  rest of the URL. `/`, `,` and `:` in the message are encoded too; the gateway
  decodes them.
- Values are UTF-8 before encoding.
- `mobile_prefix` defaults to empty, because the working request sends a bare
  10-digit `Mnumber`.

### 5.3 DLT template ID

Indian DLT rules require each message to match a template registered under the
sender's entity. Each `MessageTemplate` therefore has its own DLT template ID:

```text
MessageTemplate.provider_template_id  (DB, per message_key)
        |
        +-- non-empty --> dlt_template_id
        |
        +-- empty ------> MessagePermanentError(MISSING_TEMPLATE_ID); no request sent
```

There is **no env fallback** template ID (CDAC has one). The gateway rejects or
silently drops a body that does not match the template ID, so a single fallback
ID would only be correct for one template. Failing loudly is safer.

The template ID depends on the deployment (each state registers its own entity and
templates). It is not seeded in `data/seed/core/messaging/*.toml`. Seeding only
inserts rows and never updates existing ones, so operators set it per deployment
in Django admin (Message templates → *Provider template ID*). The `content` of
each template must match the DLT-registered text, with each `{{variable}}`
standing for a DLT `{#var#}`. Changing the wording of a seeded template means
registering it again with DLT.

### 5.4 Response

The gateway returns a single plain-text line for both acceptance and rejection.
The two captured responses are:

```text
Message Accepted for Request ID=5810019394~code=API000&info=Message accepted successfully&Time=2026/12/21/13/06
Message Rejected for Request ID=~code=API-2&info=REJECTED:Authentication failure&Time=2026/12/22/17/19
```

Structure:

```text
Message <Accepted|Rejected> for Request ID=<digits or empty>~code=<code>&info=<text>&Time=<yyyy/mm/dd/HH/MM>
```

- `Request ID` is the gateway's message ID. It is **empty** on rejection.
- `code` is the gateway result code. `API000` means accepted; any other value
  (for example `API-2`) means rejected. Codes can contain `-`.
- `info` is human-readable. On rejection it is prefixed `REJECTED:`. It never
  contains credentials, so it is safe to log and to store in
  `MessageLog.error_message`.
- `Time` is the gateway's local timestamp. It is logged and not parsed.
- The `&` here are separators inside the body, not URL encoding. Values are
  not percent-encoded.

`response.parse(body)` returns a `GatewayResponse(status, request_id, code, info)`
using one anchored regex (whitespace around `~`, `&` and `=` is tolerated):

```python
_RESPONSE_RE = re.compile(
    r"^\s*Message\s+(?P<status>\w+)\s+for\s+Request\s+ID\s*=\s*(?P<request_id>[^~]*?)\s*"
    r"~\s*code\s*=\s*(?P<code>[^&]*?)\s*"
    r"&\s*info\s*=\s*(?P<info>[^&]*?)\s*"
    r"(?:&\s*Time\s*=\s*(?P<time>.*?))?\s*$",
    re.IGNORECASE,
)
```

`response.classify(status_code, body, cfg, log_context)` checks, in this order:

1. Log `GATEWAY_RESPONSE` with the HTTP status, parsed `code`, `info` and
   `request_id`, and the raw body if `NETCORE_SMS_PRINT_RESPONSE` is on (§10).
2. An HTTP status outside `NETCORE_SMS_SUCCESS_CODES` (default `[200]`) raises a
   transient `MessageSendError(code=GATEWAY_ERROR, gateway_status=<http status>)`.
3. A body that does not match the regex raises a transient
   `MessageSendError(code=RESPONSE_UNPARSEABLE)`. The delivery state is unknown,
   and the raw body is logged for diagnosis.
4. `code == "API000"` is a success. Return `request_id` as
   `provider_message_id`, or `None` if it is empty. The `Accepted` / `Rejected`
   word is logged, but the `code` decides the outcome.
5. `code` in `NETCORE_SMS_PERMANENT_CODES` (default `["API-2"]`) raises
   `MessagePermanentError(code=GATEWAY_REJECTED_PERMANENT, gateway_status=<code>)`
   with `info` as the message. Retrying cannot fix an authentication failure.
6. Any other code raises a transient
   `MessageSendError(code=GATEWAY_REJECTED, gateway_status=<code>)` with `info`
   as the message.

In every rejection case the gateway `code` ends up in
`MessageLog.provider_metadata["gateway_status"]`, and `info` in
`MessageLog.error_message`:

```json
{"failure_code": "GATEWAY_REJECTED_PERMANENT", "gateway_status": "API-2"}
```

`API000` is the gateway's success code and is a constant, not a setting. The
permanent-code list is a setting, so newly identified codes (unregistered
template, wrong entity ID, blocked sender) can be made permanent without a
release (open question 2). Unknown codes stay transient, as in CDAC (0013 #8);
`MessageTemplate.max_retries` limits how often they are retried.

### 5.5 Content type

The sample and every seeded SMS template are plain ASCII/English. A rendered body
with any code point > 127 raises `MessagePermanentError(code=UNSUPPORTED_CONTENT_TYPE)`.
The addon does not guess at an unconfirmed Unicode encoding. Adding Unicode later
(a `msgType`-style parameter plus whatever encoding the gateway requires) only
changes this addon.

### 5.6 TLS and timeouts

- TLS 1.2 or higher, using the same `HTTPAdapter` approach as the CDAC client
  (copied, not imported).
- `NETCORE_SMS_VERIFY_SSL=True` by default.
- The sample request uses `curl -k`. If the gateway's certificate chain does not
  verify, set `NETCORE_SMS_CA_BUNDLE` to a PEM bundle that contains the missing
  intermediate or root. Do not turn verification off. `requests` gets
  `verify=<bundle path>`.
- `NETCORE_SMS_VERIFY_SSL=False` is only for local/test. It suppresses
  `InsecureRequestWarning`, and `production.py` rejects it.
- `NETCORE_SMS_TIMEOUT` (default `30`s) must stay below `MESSAGING_TASK_TIME_LIMIT`
  (checked, §7).

Transport errors are transient: `requests.Timeout` → `GATEWAY_TIMEOUT`,
`requests.ConnectionError` → `GATEWAY_CONNECTION_ERROR`, and any other
`RequestException` → `GATEWAY_UNAVAILABLE`.

> **Credentials travel in the URL.** The client must never put
> `str(exc)` or the request URL into an exception message or log line. Both
> include `pin` and `username`. Exception messages use the exception type name
> only (like `DummySMSBackend`), and logged URLs are scheme + host + path.

---

## 6. Configuration

### 6.1 Selecting the SMS gateway per deployment

`MESSAGING_BACKENDS["sms"]` is hard-coded to CDAC in `base.py` today. This spec
makes it an env setting so a deployment can choose its gateway in `.env`:

```python
# config/settings/base.py
MESSAGING_SMS_BACKEND = env(
    "MESSAGING_SMS_BACKEND", default="addon.cdac_sms_gateway.backend.CDACSMSBackend"
)
MESSAGING_BACKENDS = {
    "email": "apps.messaging.senders.email.SMTPEmailBackend",
    "sms": MESSAGING_SMS_BACKEND,
}
```

The default does not change, so existing CDAC deployments need no edits.
`local.py` and `test.py` still force `DummySMSBackend`. Each addon's checks run
only when that addon is the active backend, so the inactive gateway needs no
credentials.

### 6.2 Gateway settings

All settings are in one `NETCORE_SMS_*` block in `base.py`:

```python
# ---------------------------------------------------------------------------
# Netcore SMS gateway addon (addon.netcore_sms_gateway, spec 0045)
# ---------------------------------------------------------------------------
# Remove this block, the INSTALLED_APPS entry and the LOGGING entry to drop the
# integration.
NETCORE_SMS_URL = env("NETCORE_SMS_URL", default="https://api2.sms.gov.in/failsafe/HTTPLink")
NETCORE_SMS_USERNAME = env("NETCORE_SMS_USERNAME", default="")
NETCORE_SMS_PIN = env("NETCORE_SMS_PIN", default="")
NETCORE_SMS_SENDER_ID = env("NETCORE_SMS_SENDER_ID", default="")
NETCORE_SMS_DLT_ENTITY_ID = env("NETCORE_SMS_DLT_ENTITY_ID", default="")
NETCORE_SMS_MOBILE_PREFIX = env("NETCORE_SMS_MOBILE_PREFIX", default="")
NETCORE_SMS_ENABLED = env.bool("NETCORE_SMS_ENABLED", default=True)
NETCORE_SMS_TIMEOUT = env.int("NETCORE_SMS_TIMEOUT", default=30)
NETCORE_SMS_VERIFY_SSL = env.bool("NETCORE_SMS_VERIFY_SSL", default=True)
NETCORE_SMS_CA_BUNDLE = env("NETCORE_SMS_CA_BUNDLE", default="")
NETCORE_SMS_SUCCESS_CODES = env.list("NETCORE_SMS_SUCCESS_CODES", cast=int, default=[200])
NETCORE_SMS_PERMANENT_CODES = env.list("NETCORE_SMS_PERMANENT_CODES", default=["API-2"])
NETCORE_SMS_PRINT_RESPONSE = env.bool("NETCORE_SMS_PRINT_RESPONSE", default=True)
NETCORE_SMS_USE_DEFAULT_NUMBER = env.bool("NETCORE_SMS_USE_DEFAULT_NUMBER", default=False)
NETCORE_SMS_DEFAULT_NUMBER = env("NETCORE_SMS_DEFAULT_NUMBER", default="")
```

| Setting | Required | Notes |
| --- | --- | --- |
| `NETCORE_SMS_URL` | yes | absolute `https://` URL; default is the failsafe link |
| `NETCORE_SMS_USERNAME` | yes | gateway account username |
| `NETCORE_SMS_PIN` | yes | gateway PIN (secret); never logged |
| `NETCORE_SMS_SENDER_ID` | yes | DLT sender ID / header, sent as `Signature` |
| `NETCORE_SMS_DLT_ENTITY_ID` | yes | DLT principal entity ID, sent as `Dlt_entity_id` |
| `NETCORE_SMS_MOBILE_PREFIX` | no | prepended to `Mnumber`; empty by default |
| `NETCORE_SMS_ENABLED` | no | kill-switch; `False` → `filtered`, no gateway call |
| `NETCORE_SMS_TIMEOUT` | no | connect/read timeout, seconds |
| `NETCORE_SMS_VERIFY_SSL` | no | certificate verification; `False` is rejected in production |
| `NETCORE_SMS_CA_BUNDLE` | no | path to a PEM bundle used instead of the system store |
| `NETCORE_SMS_SUCCESS_CODES` | no | allowed HTTP statuses |
| `NETCORE_SMS_PERMANENT_CODES` | no | gateway `code=` values that fail without retry (§5.4) |
| `NETCORE_SMS_PRINT_RESPONSE` | no | log the response body (redacted) |
| `NETCORE_SMS_USE_DEFAULT_NUMBER` | no | send every SMS to the default number; rejected in production |
| `NETCORE_SMS_DEFAULT_NUMBER` | no | exactly 10 digits when the override is on |

`config.resolve_config()` reads these into a frozen `NetcoreConfig` dataclass and
caches it (`lru_cache`). A `setting_changed` receiver clears the cache for
`NETCORE_SMS_*`, as in CDAC. `__repr__` hides `pin`.

### 6.3 Production guards

`config/settings/production.py` adds the following next to the CDAC guards:

```python
if NETCORE_SMS_USE_DEFAULT_NUMBER:
    raise ImproperlyConfigured("NETCORE_SMS_USE_DEFAULT_NUMBER must be disabled in production.")
if not NETCORE_SMS_VERIFY_SSL:
    raise ImproperlyConfigured("NETCORE_SMS_VERIFY_SSL must be enabled in production.")
```

### 6.4 Documentation

Following `AGENTS.md`: add every variable (plus `MESSAGING_SMS_BACKEND`) to
`.env.example` and the required ones to `.env.prod.example` as empty placeholders,
and document them in the `README.md` environment table. Real credentials are
never committed. The `curl` in References is redacted.

---

## 7. Startup validation (`checks.py`)

The checks are registered in `AppConfig.ready()`. They run only when
`MESSAGING_BACKENDS["sms"]` is `NetcoreSMSBackend` and `NETCORE_SMS_ENABLED` is
true.

| ID | Level | Condition |
| --- | --- | --- |
| `netcore_sms.E001` | error | a required setting (§6.2) is empty |
| `netcore_sms.E002` | error | `NETCORE_SMS_URL` is not an absolute `https://` URL |
| `netcore_sms.E003` | error | override on and `NETCORE_SMS_DEFAULT_NUMBER` is not 10 digits |
| `netcore_sms.E004` | error | `NETCORE_SMS_TIMEOUT * 1000 >= MESSAGING_TASK_TIME_LIMIT` |
| `netcore_sms.E005` | error | `NETCORE_SMS_CA_BUNDLE` is set but not a readable file |
| `netcore_sms.W001` | warning | default-number override is on |
| `netcore_sms.W002` | warning | SSL verification is off |

The checks do not query the database (system checks run before migrations).
Templates with no `provider_template_id` show up at send time as
`MISSING_TEMPLATE_ID` failures. Checking for them is an onboarding step (§12).

---

## 8. Failure codes (`constants.py`)

```text
PERMANENT: INVALID_CONFIGURATION, INVALID_RECIPIENT, MISSING_TEMPLATE_ID,
           UNSUPPORTED_CONTENT_TYPE, GATEWAY_REJECTED_PERMANENT
TRANSIENT: GATEWAY_TIMEOUT, GATEWAY_CONNECTION_ERROR, GATEWAY_UNAVAILABLE,
           GATEWAY_ERROR, GATEWAY_REJECTED, RESPONSE_UNPARSEABLE
FILTERED : disabled
```

These are `MessageSendError.code` values written to
`MessageLog.provider_metadata["failure_code"]` by `apps.messaging.tasks`. They are
not API error codes. The addon has no endpoints, so it needs no `errors.py` and no
domain prefix.

---

## 9. Retry

There is no change from 0009/0013. Transient errors are retried by
`apps.messaging.tasks` up to `MessageTemplate.max_retries` with
`MESSAGING_RETRY_DELAY_BASE` / `MESSAGING_RETRY_DELAY_MAX` backoff. Permanent
errors become `failed`, and filtered messages become `filtered`, with no retry.

A `GET` that times out after the gateway accepted the message can send a duplicate
SMS when retried. CDAC has the same issue. The gateway offers no idempotency key,
and the seeded templates use `max_retries = 0`, which keeps the risk low.

---

## 10. Logging

The logger is `addon.netcore_sms_gateway`, with an entry in `LOGGING` at `INFO`
like CDAC.

| Event | Emitted by | Fields |
| --- | --- | --- |
| `FILTERED` | `backend.py` | `message_id`, `correlation_id`, `gateway=netcore`, `reason` |
| `GATEWAY_REQUEST` | `client.py` | ids, URL **without query**, masked `Mnumber`, `dlt_template_id`, `prefix_applied` |
| `GATEWAY_RESPONSE` | `response.py` | ids, `category`, `attempt`, HTTP status, gateway `code`, body (if `PRINT_RESPONSE`) |

`ENQUEUED` / `SENT` / `FAILED` / `RETRYING` are still emitted by `apps.messaging.tasks`.

Never logged or put into exception text: `pin`, `username`, the full request URL
or query string, or the message body. Recipients are masked as `89******XX`. Before
a response body is logged, `pin=` / `username=` values are redacted in case the
gateway echoes them.

---

## 11. Security

- Credentials come only from env or a secret store and are never committed.
- The PIN is in the query string. This is acceptable only over verified TLS, so
  verification stays on in production and `NETCORE_SMS_CA_BUNDLE` is the fix for
  chain problems. Proxies or load balancers on the egress path must not log
  query strings.
- `NetcoreConfig.__repr__` hides `pin`.
- Exception messages never include the URL (§5.6).
- The default-number override and disabled TLS verification are blocked in
  production.

---

## 12. Onboarding checklist (per deployment)

1. Get from the gateway operator: username, PIN, sender ID (header) and DLT
   entity ID. Put them in the deployment's secret store as `NETCORE_SMS_*`.
2. Set `MESSAGING_SMS_BACKEND=addon.netcore_sms_gateway.backend.NetcoreSMSBackend`.
3. In Django admin, set `provider_template_id` on every active SMS
   `MessageTemplate` to its DLT template ID, and check that each template's text
   matches its DLT registration.
4. Make sure no active SMS template still has an empty template ID, for example:
   `MessageTemplate.objects.filter(message_type="sms", is_active=True, provider_template_id="")`.
5. Run `python manage.py check`. It must report no `netcore_sms.*` errors.
6. If TLS verification fails, add the missing chain as a PEM file and set
   `NETCORE_SMS_CA_BUNDLE`. Do not set `VERIFY_SSL=False`.
7. On staging, send one OTP and one notification with
   `NETCORE_SMS_USE_DEFAULT_NUMBER=True`. Check that the `MessageLog` rows are
   `sent` with a `provider_message_id`. Note any new rejection codes and add the
   ones retrying cannot fix to `NETCORE_SMS_PERMANENT_CODES`.

---

## 13. Testing

**Unit (no network)**

- config: defaults, required-setting validation, URL validation, default-number
  validation, `pin` hidden in `repr`, cache cleared on `override_settings`
- backend:
  - exact parameter names and values, including `Signature` / `Mnumber` / `Dlt_entity_id` / `dlt_template_id` case
  - the same request for `OTP`, `NOTIFICATION` and `TRANSACTION`
  - phone normalization (`+91…`, `91…`, spaces and hyphens, invalid input → `INVALID_RECIPIENT`)
  - mobile prefix, default-number override, kill-switch → `RecipientFilteredError`
  - empty `provider_template_id` → `MISSING_TEMPLATE_ID` with no HTTP call
  - a non-ASCII body → `UNSUPPORTED_CONTENT_TYPE`
- client:
  - the query string uses `%20` for spaces
  - a PIN containing `$#&` is percent-encoded and survives a round trip
  - the method is GET
  - TLS 1.2 minimum adapter is mounted
  - `verify` is the CA bundle when one is set
  - timeout, connection and other errors map to the right codes
  - exception messages and logs never contain the PIN or the query string
- response:
  - the captured success body (§5.4) → `provider_message_id == "5810019394"`
  - `API000` with an empty `Request ID` → `None`
  - the captured `API-2` body → `MessagePermanentError(GATEWAY_REJECTED_PERMANENT)`,
    `gateway_status == "API-2"`, message `REJECTED:Authentication failure`
  - an unknown code (for example `API-9`) → transient `GATEWAY_REJECTED`
  - a code added through `NETCORE_SMS_PERMANENT_CODES` becomes permanent
  - parsing tolerates whitespace around separators, a missing `Time` part and
    a trailing newline
  - an unparseable body (HTML error page, empty) → transient `RESPONSE_UNPARSEABLE`
  - a non-200 status → `GATEWAY_ERROR`
  - redaction of an echoed `pin`
  - `PRINT_RESPONSE=False` suppresses the body
- checks: each E/W condition; no checks when Netcore is not the active backend

**Integration (stub broker, mocked gateway)**

- `enqueue_sms` → worker → addon → `MessageLog.status=sent`, `provider="netcore"`,
  `provider_message_id` set
- a transient rejection is re-enqueued until `max_retries` is used up, then `failed`,
  with `provider_metadata` holding `failure_code` and `gateway_status`
- an `API-2` rejection → `failed` immediately with no retry,
  `provider_metadata == {"failure_code": "GATEWAY_REJECTED_PERMANENT", "gateway_status": "API-2"}`
- a missing template ID → `failed` with no gateway call and no retry
- kill-switch → `filtered` with no gateway call

**Isolation (`test_isolation.py`)**

- no module under `apps.messaging` imports `addon.*`
- non-test modules in the addon import only `apps.messaging.senders.sms` and
  `apps.messaging.services`, and never `addon.cdac_sms_gateway`

**Checks**

```bash
cd src && DJANGO_SETTINGS_MODULE=config.settings.test pytest
cd src && ruff check . && ruff format .
cd src && python manage.py check
```

---

## 14. Affected files

New:

- `src/addon/netcore_sms_gateway/{__init__,apps,backend,client,config,constants,checks,response}.py`
- `src/addon/netcore_sms_gateway/tests/*`

Modified:

- `src/config/settings/base.py`: `INSTALLED_APPS`, `MESSAGING_SMS_BACKEND`, the
  `NETCORE_SMS_*` block, and a `LOGGING` entry
- `src/config/settings/production.py`: guards (§6.3)
- `.env.example`, `.env.prod.example`, `README.md`

Not modified: `apps.messaging` (models, tasks, services, senders, migrations),
`addon.cdac_sms_gateway`, and the seed data.

---

## 15. Acceptance criteria

- [ ] The addon ships as `src/addon/netcore_sms_gateway/` with no models, migrations, URLs or admin.
- [ ] `MESSAGING_SMS_BACKEND` selects the gateway from the env; CDAC is still the default; local/test still use `DummySMSBackend`.
- [ ] The addon does not import `addon.cdac_sms_gateway`; `apps.messaging` does not import any addon.
- [ ] Deleting the addon directory and its settings block leaves CDAC and messaging working.
- [ ] Username, PIN, sender ID and DLT entity ID come only from `NETCORE_SMS_*` env settings.
- [ ] `dlt_template_id` comes from `MessageTemplate.provider_template_id`; if it is empty, the send fails permanently without contacting the gateway.
- [ ] The request is an HTTPS `GET` with exactly the §5.2 parameter names, `%20`-encoded, and a fully percent-encoded PIN.
- [ ] `Mnumber` is the normalized 10-digit number plus the optional prefix.
- [ ] Responses are parsed per §5.4. `API000` sets `provider_message_id` from `Request ID=`; codes in `NETCORE_SMS_PERMANENT_CODES` (default `API-2`) fail without retry; other codes and unparseable bodies are retried. The gateway code is recorded in `provider_metadata` and `info` in `error_message`.
- [ ] Non-ASCII bodies fail with `UNSUPPORTED_CONTENT_TYPE`.
- [ ] TLS 1.2+ is enforced and verification is on by default. `NETCORE_SMS_CA_BUNDLE` is supported. Disabled verification and the default-number override are rejected in production.
- [ ] The PIN, username and query string never appear in logs, exception messages or `MessageLog.error_message`.
- [ ] `manage.py check` reports invalid configuration when Netcore is active and nothing when it is inactive.
- [ ] Unit, integration and isolation tests pass; Ruff is clean.

---

## 16. Design decisions

| Decision | Rationale |
| --- | --- |
| A separate addon, not a mode of the CDAC addon | The wire protocols share nothing (POST + SHA hashing + service types vs. a plain GET). Keeping them apart lets each be removed on its own and keeps both simple. |
| No code shared between the SMS addons | Addons stay removable. The duplicated phone-number and TLS helpers are about 20 lines. |
| Template ID from DB with no env fallback | DLT ties each body to one template ID, so a global fallback would be wrong for every template but one. |
| Credentials from env | One deployment uses one gateway account. Secrets belong in the secret store, not the database. |
| `MESSAGING_SMS_BACKEND` env setting | Choosing a gateway becomes a deployment setting instead of a code change. The default keeps current deployments unchanged. |
| Explicit `quote` encoding | It matches the proven request (`%20`) and protects reserved characters in the PIN. |
| CA bundle setting instead of `-k` | The sample request skips verification. A bundle fixes chain problems without exposing the PIN in the URL to interception. |
| Success is decided by `code=API000`, not the `Accepted` wording | The code is the machine-readable field; the leading text is prose. |
| Known codes permanent, unknown codes transient | `API-2` (authentication failure) can never succeed on retry. Unknown codes follow 0013 and are retried within `max_retries`; the setting lets operators promote codes without a release. |
| Plain text only | It covers every current template and avoids guessing at an unconfirmed Unicode encoding. |
| No whitelist/blacklist | The default-number override covers staging. Patterns would mean copying CDAC's filtering module. |

## 17. Out of scope

- Delivery reports, status polling and DLR webhooks.
- Unicode/regional-language SMS.
- Multi-recipient (comma-separated `Mnumber`) sends.
- Gateway failover between CDAC and Netcore.
- Managing DLT template IDs in seed data or through an API.

## 18. Open questions

1. **Unicode.** Which parameter and encoding does `HTTPLink` need for
   regional-language messages (for example `msgType=UC` with UTF-8 or hex
   content)? This is needed before any non-English template is added.
2. **Permanent rejections.** `API-2` (authentication failure) is known. Which
   other codes mean an unregistered or mismatched template, a wrong entity ID or
   a blocked number? They should be added to the `NETCORE_SMS_PERMANENT_CODES`
   default. Ask the operator for the full code list.
3. **TLS.** Does `api2.sms.gov.in` fail verification from our egress, which would
   explain `curl -k`? If it does, which intermediate or root CA must go in
   `NETCORE_SMS_CA_BUNDLE`?
4. **Shared recipient policy.** Now that there are two SMS addons, should the
   kill-switch and default-number override move into `apps.messaging` (0013 open
   question 3)?
