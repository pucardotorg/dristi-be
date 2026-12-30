# 0045 — Netcore Cloud SMS Gateway Addon (`addon.netcore_sms_gateway`)

## Status

Proposed

## References

- [0009 — Messaging Module](0009-messaging.md) — the consuming module; owns templates, `MessageLog`, queuing, retries and audit
- [0013 — CDAC SMS Gateway Addon](0013-addon-cdac-sms-gateway.md) — the first SMS gateway addon; this spec follows its structure and decisions wherever Netcore allows
- [0025 — Data Seeding Command](0025-data-seeding-command.md) — where SMS templates come from
- [0000 — API Coding Spec](0000-api-coding-spec.md) — style constraints
- The shape of the working request supplied by the gateway operator. Credentials
  are redacted, and the recipient and message are made-up stand-ins, not the
  operator's sample:

  ```bash
  curl -k 'https://api2.sms.gov.in/failsafe/HTTPLink?username=XXXXXX&Signature=XXXXX&Mnumber=9000000000&Dlt_entity_id=XXXXXXXXXX&dlt_template_id=XXXXXXXXXXXXXXXXXXX&message=CS/1/2026%20Test%20Vs%20Sample,%20Listed%20on%2001-01-2026,%20Court:%20Sample%20Court.%20District%20and%20Subordinate%20Courts%20PHC&pin=XXXXXXXX'
  ```

  Never copy real case numbers, party names or mobile numbers into this spec,
  the tests or the fixtures (§13).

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
vocabulary, and log-driven retries. **The only change to `apps.messaging` is
the SMS variable-length cut in the renderer (§5.7).**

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

- Changes to `apps.messaging` models, tasks or migrations. The only change to
  its services is the SMS variable-length cut (§5.7).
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
  |      (SMS: non-link variables cut to 30 characters first, §5.7)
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
| Cutting SMS variables to the DLT length limit (§5.7) | `apps.messaging.services` (renderer) |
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
2. If `NETCORE_SMS_ENABLED` is false, raise `RecipientFilteredError(reason="disabled")`
   without validating the configuration or calling the gateway. The kill-switch
   comes first on purpose: switching SMS off with the credentials left empty is a
   normal setup, and the system checks skip validation when SMS is disabled (§7).
   Validating first would fail every message with `INVALID_CONFIGURATION` while
   `manage.py check` passes.
3. `cfg = resolve_config()`. If `cfg.validate()` reports problems, raise
   `MessagePermanentError(code=INVALID_CONFIGURATION)`.
4. Normalize `recipient["phone_number"]` to a bare 10-digit Indian mobile number.
   The accepted input is `^\+?(91)?([6-9]\d{9})$` after stripping spaces and
   hyphens. A missing or invalid number raises
   `MessagePermanentError(code=INVALID_RECIPIENT)`.
5. If `NETCORE_SMS_USE_DEFAULT_NUMBER` is on, replace the number with
   `NETCORE_SMS_DEFAULT_NUMBER` (non-production only, §6.3).
6. Resolve the template ID (§5.3). If it is missing, raise
   `MessagePermanentError(code=MISSING_TEMPLATE_ID)`.
7. Normalize the body (§5.5). If anything outside ASCII is left, raise
   `MessagePermanentError(code=UNSUPPORTED_CONTENT_TYPE)`.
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
| `message` | `rendered_message.body`, normalized (§5.5) and stripped |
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

**Sent does not mean delivered.** `MessageLog.status = sent` means only that the
gateway answered `API000` (accepted). Delivery reports are out of scope, and the
gateway can accept a body that does not match its DLT template and then drop it
without telling us. So a template whose `content` is edited in admin, without
registering the new wording with DLT, can keep showing `sent` while no SMS
arrives. Editing the `content` of a template that has a `provider_template_id`
must go with a DLT re-registration (§12).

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
   Before raising, log `GATEWAY_REJECTED_PERMANENT` at **ERROR** level (§10).
   These codes usually mean the whole deployment is misconfigured (`API-2`:
   broken credentials), not one bad message, so they must reach alerting
   instead of quietly turning every SMS `failed`.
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

The sample and every seeded SMS template are plain ASCII/English, but the
variables come from user-entered data (case titles, party names). These often
carry characters that only look like ASCII: smart quotes, en and em dashes,
non-breaking spaces. Rejecting them outright would fail real messages
permanently, so the backend normalizes the rendered body first:

1. Unicode NFKC.
2. Curly single and double quotes (`‘ ’ ‚ ‛ “ ” „ ‟`) become `'` and `"`.
3. Dashes and minus signs (`‐ ‑ ‒ – — ― −`) become `-`.
4. Non-breaking and other Unicode spaces (`U+00A0`, `U+2000`–`U+200A`,
   `U+202F`, `U+205F`, `U+3000`) become a plain space.

A body that still has any code point > 127 after this (for example an accented
letter such as `é`, or Devanagari) raises
`MessagePermanentError(code=UNSUPPORTED_CONTENT_TYPE)`. Accented letters are not
stripped to plain ones. The normalized body is what is sent; the addon cannot
write it back to `MessageLog.rendered_content`, which keeps the text as
rendered. So that a DLT mismatch can be traced to the text actually sent,
`GATEWAY_REQUEST` logs `normalized=true` when normalization changed the body
(never the body itself, §10).

The addon does not guess at an unconfirmed Unicode encoding. Adding Unicode later
(a `msgType`-style parameter plus whatever encoding the gateway requires) only
changes this addon.

### 5.6 TLS and timeouts

- TLS 1.2 or higher, using the same `HTTPAdapter` approach as the CDAC client
  (copied, not imported).
- **No transport-level retries.** The adapter is mounted with
  `max_retries=0`, never a `urllib3.Retry` policy. urllib3 treats `GET` as
  idempotent and would silently resend it after a read error, sending a
  duplicate SMS below `apps.messaging`, with no `MessageLog` attempt and no log
  line. CDAC used `POST`, which urllib3 never retries, so copying its adapter
  is not enough on its own. Every retry belongs to `apps.messaging` (§9).
- **No redirects.** The request is sent with `allow_redirects=False`: `requests`
  would otherwise follow a `3xx` and send the query string, PIN included, to
  wherever the redirect points. A `3xx` response is not followed; it is
  classified like any other status outside `NETCORE_SMS_SUCCESS_CODES`, as a
  transient `GATEWAY_ERROR` (§5.4).
- `NETCORE_SMS_VERIFY_SSL=True` by default.
- The sample request uses `curl -k`. If the gateway's certificate chain does not
  verify, set `NETCORE_SMS_CA_BUNDLE` to a PEM bundle that contains the missing
  intermediate or root. Do not turn verification off. `requests` gets
  `verify=<bundle path>`.
- `NETCORE_SMS_VERIFY_SSL=False` is only for local/test. It suppresses
  `InsecureRequestWarning`, and `production.py` rejects it.
- The timeout is a `(connect, read)` tuple: `NETCORE_SMS_CONNECT_TIMEOUT`
  (default `5`s) and `NETCORE_SMS_READ_TIMEOUT` (default `20`s). In `requests`
  a single number applies to connecting and to **each gap between bytes**
  separately, not to the whole request, so it does not bound how long a slow
  response can take. Their sum must stay below `MESSAGING_TASK_TIME_LIMIT`
  (checked, §7).

Transport errors are checked in this order, because `ConnectTimeout` is a
subclass of both `Timeout` and `ConnectionError`, and `SSLError` is a subclass
of `ConnectionError`:

| Exception | Code | Retried? | Meaning |
| --- | --- | --- | --- |
| `requests.ConnectTimeout` | `GATEWAY_CONNECT_TIMEOUT` | yes | The gateway never received the request; a retry cannot send a duplicate. |
| `requests.ReadTimeout` | `GATEWAY_READ_TIMEOUT` | yes, **except for `OTP`** | The gateway may already have accepted and sent the SMS; a retry can send a duplicate (§9). |
| `requests.exceptions.SSLError` | `GATEWAY_TLS_ERROR` | **no** (permanent) | The certificate did not verify or the TLS handshake failed. Retrying cannot fix it; every SMS fails until the trust store or `NETCORE_SMS_CA_BUNDLE` is fixed. |
| `requests.ConnectionError` | `GATEWAY_CONNECTION_ERROR` | yes | |
| any other `RequestException` | `GATEWAY_UNAVAILABLE` | yes | |

A read timeout on a message whose `category` is `OTP` raises
`MessagePermanentError(code=GATEWAY_READ_TIMEOUT)`: the OTP templates are
seeded with `max_retries = 1`, so a retry could send the same code twice about a
minute later. The user asks for a new code instead (`Resend OTP`, after the
cooldown). For every other category a read timeout is a transient
`MessageSendError` with the same code.

`GATEWAY_TLS_ERROR` is permanent and logged at `ERROR` (§10), like
`GATEWAY_REJECTED_PERMANENT`, because it breaks every message for the
deployment.

> **Credentials travel in the URL.** The client must never put
> `str(exc)` or the request URL into an exception message or log line. Both
> include `pin` and `username`. Exception messages use the exception type name
> only (like `DummySMSBackend`), and logged URLs are scheme + host + path.
>
> The `requests` exception must not travel with ours either. Its text holds
> the full URL (`Max retries exceeded with url: /failsafe/HTTPLink?username=…&pin=…`),
> and anything that prints or logs a traceback (`logger.exception`, a test
> failure, a debugger, a future error reporter) includes chained exceptions.
> (`apps.messaging.tasks.send_message` catches every exception and records it
> on the `MessageLog`, so Dramatiq itself does not log it today.)
> `raise … from None` is not enough: it clears `__cause__` and hides the context
> from printed tracebacks, but `__context__` still holds the `requests`
> exception. So the `except` block only records which failure code applies, and
> the client raises its `MessageSendError` **after** leaving the block, so both
> `__cause__` and `__context__` are `None`. (The CDAC client uses `from exc`;
> that is safe there only because its credentials travel in a POST body, not
> the URL.)

### 5.7 Variable length (in `apps.messaging`)

DLT limits each `{#var#}` in a registered template to about 30 characters (open
question 5). A longer value can be accepted with `API000` and then dropped, so
the message shows `sent` but never arrives. Case titles, party names and
application types often run past 30 characters.

The variables are filled into the body before the backend is called, and the
backend gets the finished body without the template text, so it cannot shorten
one variable on its own. The cut therefore happens in
`apps.messaging.services.MessageTemplateRenderer.render()`:

1. It applies only when the template's `message_type` is `SMS`. Email is not
   affected.
2. It runs after `_validate_context` (the schema still checks the values as
   given) and before the subject and body are rendered.
3. It uses a shallow copy of `context`. Every top-level value that is a `str`,
   except the variable named `link`, is cut to `MESSAGING_SMS_VARIABLE_MAX_LENGTH`
   characters (default `30`). Values that are not strings (numbers, dates,
   dicts such as `recipient`) are left as they are.
4. **Cut at a word.** Leading and trailing whitespace is stripped first. A value
   of at most the limit is kept whole. A longer value is cut at the last space
   within the first `limit + 1` characters (so a word that ends exactly at the
   limit is kept), and trailing whitespace is removed. If there is no space in
   that range (one long word), the value is cut hard at the limit. Nothing is
   added (no `...`).
5. `RenderedMessage.context` keeps the original values. `RenderedMessage.body`,
   and so `MessageLog.rendered_content`, holds the cut text, which is what is
   sent.

Example, limit 30:

```text
"Sample Party Name Vs State of Punjab"    ->  "Sample Party Name Vs State of"
"Application for Exemption"               ->  unchanged (25 characters)
"Abcdefghijklmnopqrstuvwxyz0123456789"    ->  "Abcdefghijklmnopqrstuvwxyz0123"
```

The cut is in the renderer, not in this addon, so it applies to every SMS
backend (CDAC also sends DLT templates) and the addon is unchanged by it. The
addon's ASCII normalization (§5.5) runs after the cut. NFKC can make a value a
character or two longer (for example the ligature `ﬁ` becomes `fi`); this is
rare and accepted.

**Links are not cut.** The `{{link}}` variable is always longer than 30
characters (it is built from `FRONTEND_URL`), and cutting it would break the
URL. How link variables meet the DLT limit (a URL variable type, a whitelisted
short link or a shorter path) is decided later (§17, open question 7). Until
then a `{{link}}` value is sent whole.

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
NETCORE_SMS_CONNECT_TIMEOUT = env.int("NETCORE_SMS_CONNECT_TIMEOUT", default=5)
NETCORE_SMS_READ_TIMEOUT = env.int("NETCORE_SMS_READ_TIMEOUT", default=20)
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
| `NETCORE_SMS_CONNECT_TIMEOUT` | no | seconds to establish the connection; default `5` |
| `NETCORE_SMS_READ_TIMEOUT` | no | seconds allowed between bytes of the response; default `20` |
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

`config/settings/production.py` adds the following next to the CDAC guards. The
two names are imported from `.base` explicitly, like the CDAC ones, because the
module's `from .base import *` is not enough for Ruff:

```python
from .base import (  # noqa: F401
    ...
    NETCORE_SMS_USE_DEFAULT_NUMBER,
    NETCORE_SMS_VERIFY_SSL,
)

if NETCORE_SMS_USE_DEFAULT_NUMBER:
    raise ImproperlyConfigured("NETCORE_SMS_USE_DEFAULT_NUMBER must be disabled in production.")
if not NETCORE_SMS_VERIFY_SSL:
    raise ImproperlyConfigured("NETCORE_SMS_VERIFY_SSL must be enabled in production.")
```

### 6.4 Documentation

`MESSAGING_SMS_VARIABLE_MAX_LENGTH` (§5.7) belongs to `apps.messaging`, not
the addon, so it goes with the other `MESSAGING_*` settings in `base.py`, not
in the `NETCORE_SMS_*` block:

```python
MESSAGING_SMS_VARIABLE_MAX_LENGTH = env.int("MESSAGING_SMS_VARIABLE_MAX_LENGTH", default=30)
```

Following `AGENTS.md`: add every variable (plus `MESSAGING_SMS_BACKEND` and
`MESSAGING_SMS_VARIABLE_MAX_LENGTH`) to `.env.example`. In `.env.prod.example`, add `MESSAGING_SMS_BACKEND` and the
required Netcore settings as a commented-out block headed "Only when
`MESSAGING_SMS_BACKEND` is the Netcore backend", since CDAC stays the default
and a CDAC deployment needs none of them. Document every variable in the
`README.md` environment table. Real credentials are
never committed. The `curl` in References is redacted.

---

## 7. Startup validation (`checks.py`)

The checks are registered in `AppConfig.ready()`. They run only when
`MESSAGING_BACKENDS["sms"]` is `NetcoreSMSBackend` and `NETCORE_SMS_ENABLED` is
true. (A disabled gateway is filtered before its configuration is read, §4, so
an empty configuration is valid then.)

| ID | Level | Condition |
| --- | --- | --- |
| `netcore_sms.E001` | error | a required setting (§6.2) is empty |
| `netcore_sms.E002` | error | `NETCORE_SMS_URL` is not an absolute `https://` URL |
| `netcore_sms.E003` | error | override on and `NETCORE_SMS_DEFAULT_NUMBER` is not 10 digits |
| `netcore_sms.E004` | error | `(NETCORE_SMS_CONNECT_TIMEOUT + NETCORE_SMS_READ_TIMEOUT) * 1000 >= MESSAGING_TASK_TIME_LIMIT` |
| `netcore_sms.E005` | error | `NETCORE_SMS_CA_BUNDLE` is set but not a readable file |
| `netcore_sms.W001` | warning | default-number override is on |
| `netcore_sms.W002` | warning | SSL verification is off |
| `netcore_sms.W003` | warning | an active SMS `MessageTemplate` has an empty `provider_template_id` (database check, below) |

E004 is a sanity bound, not a guarantee: the read timeout limits each gap
between bytes, so a response that keeps trickling in can still run longer.

**Database check (W003).** Seeding only inserts rows, so every SMS template
added in a later release arrives with an empty `provider_template_id` and would
otherwise be found only when its first send fails with `MISSING_TEMPLATE_ID`.
W003 is registered with `Tags.database`, like the existing database checks in
`apps.organizations`, `apps.payments` and `apps.dristi_requests`. Django runs
database checks only when asked (`manage.py check --database default`) and from
`migrate`; a plain `manage.py check` skips them, so the other checks still never
touch the database. The message lists the `message_key` of each template
without an ID. It is a warning, not an error, because `migrate` runs before
seeding: a release that adds a template must not be blocked before the template
exists and its ID can be set in admin.

`migrate` also runs database checks **before** it creates any table, and
`docker/entrypoint.sh` runs `migrate` on every deploy. On a new database the
query would raise and stop `migrate`. So, like `payments.W001`
(`apps/payments/checks.py`), W003 returns `[]` when `databases` is empty and
returns `[]` on `DatabaseError` ("not migrated yet").

---

## 8. Failure codes (`constants.py`)

```text
PERMANENT: INVALID_CONFIGURATION, INVALID_RECIPIENT, MISSING_TEMPLATE_ID,
           UNSUPPORTED_CONTENT_TYPE, GATEWAY_REJECTED_PERMANENT, GATEWAY_TLS_ERROR,
           GATEWAY_READ_TIMEOUT (OTP only)
TRANSIENT: GATEWAY_CONNECT_TIMEOUT, GATEWAY_READ_TIMEOUT (not OTP),
           GATEWAY_CONNECTION_ERROR, GATEWAY_UNAVAILABLE, GATEWAY_ERROR,
           GATEWAY_REJECTED, RESPONSE_UNPARSEABLE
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
SMS when retried. That is the `GATEWAY_READ_TIMEOUT` case; a
`GATEWAY_CONNECT_TIMEOUT` never reached the gateway, so retrying it is safe.
CDAC has the same issue, and the gateway offers no idempotency key.

The seeded notification and transaction templates use `max_retries = 0`, so
they are never retried. The four OTP templates use `max_retries = 1`, so a read
timeout on an OTP is made permanent instead (§5.6): no OTP is sent twice, and
the user asks for a new code. The addon itself never retries: the transport
adapter has `max_retries=0` (§5.6).

---

## 10. Logging

The logger is `addon.netcore_sms_gateway`, with an entry in `LOGGING` at `INFO`
like CDAC.

`LOGGING` also sets the `urllib3` logger to `WARNING`. At `DEBUG`, urllib3 logs
every request line, `"GET /failsafe/HTTPLink?username=…&pin=… HTTP/1.1" 200`,
so any environment with root or urllib3 logging at `DEBUG` would leak the
credentials. This entry is project-wide hygiene: it stays even if the addon is
removed.

| Event | Level | Emitted by | Fields |
| --- | --- | --- | --- |
| `FILTERED` | INFO | `backend.py` | `message_id`, `correlation_id`, `gateway=netcore`, `reason` |
| `GATEWAY_REQUEST` | INFO | `client.py` | ids, URL **without query**, masked `Mnumber`, `dlt_template_id`, `prefix_applied`, `normalized` |
| `GATEWAY_RESPONSE` | INFO | `response.py` | ids, `category`, `attempt`, HTTP status, gateway `code`, body (if `PRINT_RESPONSE`) |
| `GATEWAY_REJECTED_PERMANENT` | **ERROR** | `response.py` | ids, gateway `code`, `info` |
| `GATEWAY_TLS_ERROR` | **ERROR** | `client.py` | ids, URL host, exception type name |

`GATEWAY_REJECTED_PERMANENT` is logged for every code in
`NETCORE_SMS_PERMANENT_CODES` (§5.4), and `GATEWAY_TLS_ERROR` for every TLS
failure (§5.6). Both are at `ERROR` so that log-based alerting picks them up:
they usually mean the deployment's credentials, DLT registration or trust store
are broken, and every SMS will fail until someone fixes them.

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
- Exception messages never include the URL, and the `requests` exception is
  never chained to ours: `__cause__` and `__context__` are both `None` (§5.6).
- Redirects are never followed (`allow_redirects=False`), so the query string
  cannot be sent to another host (§5.6).
- The transport adapter never retries (`max_retries=0`), so no request is
  repeated outside `apps.messaging` (§5.6).
- The `urllib3` logger is held at `WARNING`, so its request-line `DEBUG`
  output cannot leak the PIN (§10).
- The default-number override and disabled TLS verification are blocked in
  production.

---

## 12. Onboarding checklist (per deployment)

1. Get from the gateway operator: username, PIN, sender ID (header) and DLT
   entity ID. Put them in the deployment's secret store as `NETCORE_SMS_*`.
2. Set `MESSAGING_SMS_BACKEND=addon.netcore_sms_gateway.backend.NetcoreSMSBackend`.
3. In Django admin, set `provider_template_id` on every active SMS
   `MessageTemplate` to its DLT template ID, and check that each template's text
   matches its DLT registration. Editing a template's text later needs a DLT
   re-registration: the gateway may accept and silently drop a body that does
   not match, and the log will still say `sent` (§5.3).
4. Run `python manage.py check --database default`. It must report no
   `netcore_sms.*` errors, and no `netcore_sms.W003` (it lists any active SMS
   template still without a template ID). Run it again after every release
   that seeds new SMS templates.
5. Make sure alerting watches `ERROR` logs from `addon.netcore_sms_gateway`
   (`GATEWAY_REJECTED_PERMANENT`, §10).
6. If TLS verification fails, add the missing chain as a PEM file and set
   `NETCORE_SMS_CA_BUNDLE`. Do not set `VERIFY_SSL=False`.
7. On staging, send one OTP and one notification with
   `NETCORE_SMS_USE_DEFAULT_NUMBER=True`. This works only while staging runs
   with non-production settings (for now it does): `config.settings.production`,
   which `docker-compose.prod.yml` sets, refuses to start with the override on
   (§6.3). Check that the `MessageLog` rows are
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
  - the kill-switch with every credential empty → `RecipientFilteredError`, not
    `INVALID_CONFIGURATION`
  - empty `provider_template_id` → `MISSING_TEMPLATE_ID` with no HTTP call
  - smart quotes, en/em dashes and non-breaking spaces are normalized to ASCII and sent
  - a body still non-ASCII after normalization (`é`, Devanagari) → `UNSUPPORTED_CONTENT_TYPE`
- client:
  - the query string uses `%20` for spaces
  - a PIN containing `$#&` is percent-encoded and survives a round trip
  - the method is GET
  - TLS 1.2 minimum adapter is mounted, with `max_retries` total of 0 (no
    urllib3 retry policy): a read error after one attempt is not resent
  - the request is sent with `allow_redirects=False`; a `3xx` → `GATEWAY_ERROR`
  - the timeout passed is the `(connect, read)` tuple from settings
  - `verify` is the CA bundle when one is set
  - `ConnectTimeout` → transient `GATEWAY_CONNECT_TIMEOUT`
  - `ReadTimeout` → transient `GATEWAY_READ_TIMEOUT` for `NOTIFICATION` and
    `TRANSACTION`, **permanent** for `OTP`
  - `SSLError` → permanent `GATEWAY_TLS_ERROR`, logged once at `ERROR` (not
    `GATEWAY_CONNECTION_ERROR`, although `SSLError` subclasses `ConnectionError`)
  - other connection errors → `GATEWAY_CONNECTION_ERROR`, other
    `RequestException` → `GATEWAY_UNAVAILABLE`
  - `GATEWAY_REQUEST` carries `normalized=true` only when normalization changed the body
  - for each of these, the raised exception's `__cause__` and `__context__` are `None`
  - exception messages and logs never contain the PIN or the query string
- response:
  - the captured success body (§5.4) → `provider_message_id == "5810019394"`
  - `API000` with an empty `Request ID` → `None`
  - the captured `API-2` body → `MessagePermanentError(GATEWAY_REJECTED_PERMANENT)`,
    `gateway_status == "API-2"`, message `REJECTED:Authentication failure`, and
    one `GATEWAY_REJECTED_PERMANENT` record at `ERROR`
  - an unknown code (for example `API-9`) → transient `GATEWAY_REJECTED`
  - a code added through `NETCORE_SMS_PERMANENT_CODES` becomes permanent
  - parsing tolerates whitespace around separators, a missing `Time` part and
    a trailing newline
  - an unparseable body (HTML error page, empty) → transient `RESPONSE_UNPARSEABLE`
  - a non-200 status → `GATEWAY_ERROR`
  - redaction of an echoed `pin`
  - `PRINT_RESPONSE=False` suppresses the body
- checks: each E/W condition; no checks when Netcore is not the active backend
  - W003 lists only active SMS templates with an empty ID, runs only with
    `--database`, and plain `check` does not query the database
  - W003 returns nothing, without raising, when the messaging tables do not
    exist yet (as during `migrate` on a new database)
- logging: the `urllib3` logger is at `WARNING` in `LOGGING`
- fixtures: every case number, party name and mobile number is made up (no real
  litigant data, see References)

**Renderer (`apps/messaging/tests/test_services.py`, §5.7)**

- an SMS string variable over the limit is cut at the last word boundary, with
  no trailing space and no `...`
- a variable exactly at the limit is kept whole, including when its last word
  ends exactly at the limit
- a single word over the limit is cut hard at the limit
- `{{link}}` is never cut, whatever its length
- non-string values (numbers, dates, dicts) are not changed
- an `EMAIL` template is not affected
- `RenderedMessage.context` keeps the original values; `body` has the cut ones
- `MESSAGING_SMS_VARIABLE_MAX_LENGTH` set through `override_settings` changes
  the limit
- the seeded SMS templates render with every non-link variable at most 30
  characters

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
  `apps.messaging.services`, plus `apps.messaging.models` in `checks.py` only
  (for W003), and never `addon.cdac_sms_gateway`. The CDAC isolation test
  allows one list for every file; the Netcore copy keeps a **per-file**
  allow-list, so `apps.messaging.models` imported anywhere but `checks.py`
  fails the test.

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

- `src/config/settings/base.py`: `INSTALLED_APPS`, `MESSAGING_SMS_BACKEND`,
  `MESSAGING_SMS_VARIABLE_MAX_LENGTH`, the `NETCORE_SMS_*` block, and `LOGGING`
  entries for the addon and `urllib3`
- `src/config/settings/production.py`: guards (§6.3)
- `src/apps/messaging/services.py`: SMS variable-length cut in
  `MessageTemplateRenderer.render()` (§5.7)
- `src/apps/messaging/tests/test_services.py`: renderer tests (§13)
- `.env.example`, `.env.prod.example`, `README.md`

Not modified: `apps.messaging` models, tasks, senders and migrations,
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
- [ ] The kill-switch is checked before the configuration: with `NETCORE_SMS_ENABLED=False` and empty credentials, messages are `filtered`, not `failed`.
- [ ] Smart quotes, dashes and Unicode spaces are normalized to ASCII; a body still non-ASCII after that fails with `UNSUPPORTED_CONTENT_TYPE`.
- [ ] For SMS templates, every string variable except `{{link}}` is cut at a word boundary to `MESSAGING_SMS_VARIABLE_MAX_LENGTH` (default 30) before rendering; `{{link}}` is sent whole; email is unaffected; `MessageLog.rendered_content` shows the cut text.
- [ ] TLS 1.2+ is enforced and verification is on by default. `NETCORE_SMS_CA_BUNDLE` is supported. Disabled verification and the default-number override are rejected in production.
- [ ] The transport never retries on its own (`max_retries=0`) and never follows redirects; a `3xx` is `GATEWAY_ERROR`.
- [ ] The timeout is a `(connect, read)` tuple; connect and read timeouts have separate codes. A read timeout is retried, except for an `OTP`, where it is permanent.
- [ ] A TLS failure is permanent `GATEWAY_TLS_ERROR`, logged at `ERROR`.
- [ ] W003 does not break `migrate` on a new database.
- [ ] The PIN, username and query string never appear in logs, exception messages, chained exceptions (`__cause__` / `__context__`) or `MessageLog.error_message`; the `urllib3` logger is at `WARNING`.
- [ ] Permanent gateway rejections are logged at `ERROR`.
- [ ] `manage.py check` reports invalid configuration when Netcore is active and nothing when it is inactive; `manage.py check --database default` warns (W003) about active SMS templates without a template ID.
- [ ] The spec, tests and fixtures hold no real litigant data.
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
| Plain text only, after normalization | It covers every current template and avoids guessing at an unconfirmed Unicode encoding. Normalizing look-alike punctuation and spaces first keeps user-entered names and titles from failing permanently; accented letters are not altered. |
| Non-link SMS variables cut to 30 characters in the renderer | The backend gets a finished body and cannot find one variable in it. Cutting in `apps.messaging` keeps `MessageLog.rendered_content` equal to what is sent and covers CDAC too, since both send DLT templates. |
| Cut at a word, no `...` | A cut word reads as a typo; `...` would use 3 of the 30 characters. A single word longer than the limit is still cut hard. |
| The limit is a setting | The 30-character figure is not yet confirmed by the operator (open question 5); a setting changes it without a release. |
| `{{link}}` is not cut | Cutting a URL breaks it. Link length is handled separately, later (§17). |
| Kill-switch before configuration | Switching SMS off with empty credentials must filter messages, not fail them; the checks already skip a disabled gateway. |
| No transport retries, no redirects | A `GET` is retried by urllib3 and followed through redirects by `requests` unless told not to, which would duplicate SMS outside `apps.messaging` and could send the PIN to another host. |
| No exception chaining | The `requests` exception text includes the URL and PIN; a chained exception is recorded by tracebacks and worker logs. |
| Separate connect and read timeout codes | Only a read timeout can have sent the SMS. |
| An OTP read timeout is not retried | The OTP templates retry once, so a retry after a read timeout could send the same code twice. The user can ask for a new code. |
| A TLS failure is permanent | A certificate problem never clears on retry and breaks every SMS, so it fails at once and is logged at `ERROR` instead of being retried as a network error. |
| Missing template IDs as a database warning | Found at deploy (`check --database`, `migrate`) instead of at first send, without blocking `migrate`, which runs before seeding. |
| Permanent rejections at `ERROR` | A permanent code usually means the whole deployment is misconfigured, so it must reach alerting. |
| No whitelist/blacklist | The default-number override covers staging. Patterns would mean copying CDAC's filtering module. |

## 17. Out of scope

- Delivery reports, status polling and DLR webhooks.
- Unicode/regional-language SMS.
- Multi-recipient (comma-separated `Mnumber`) sends.
- Gateway failover between CDAC and Netcore.
- Managing DLT template IDs in seed data or through an API.
- Fitting `{{link}}` variables to the DLT variable limit (URL variable type,
  short links or shorter paths). Links are sent whole for now (§5.7); this is
  handled in a later change.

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
5. **Variable length.** DLT is understood to limit each `{#var#}` to about 30
   characters. Non-link variables are cut to `MESSAGING_SMS_VARIABLE_MAX_LENGTH`
   (default 30) in the renderer (§5.7). Ask the operator to confirm the limit,
   so the default can be corrected if needed, and whether URL variables
   (`{{link}}`, always longer than 30) have a different one; the answer feeds
   the later link change (§17).
6. **Message length.** How does the gateway handle bodies over 160 characters
   (multi-part SMS): accepted and split, or rejected? Does it count in GSM-7,
   where `{ } [ ] ~ \ ^ |` each take two characters?
7. **Links in messages.** Five seeded SMS templates send a `{{link}}` built from
   `FRONTEND_URL` (registration approved and rejected, signature pending,
   filing mobile verification OTP, scrutiny errors). Do URLs in SMS have to be whitelisted with DLT under the
   entity, and is a message with an unlisted URL accepted (`API000`) and then
   dropped? If so, each deployment's `FRONTEND_URL` domain must be whitelisted
   before go-live, and this belongs in §12. Links are not cut to the variable
   limit (§5.7); how they fit it is decided in a later change (§17).
