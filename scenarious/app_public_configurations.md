# Public configurations scenarios

Scenario IDs for the public-configuration integration tests (spec 0034, marked
per spec 0037 §15). Each table row maps to a test tagged
`@pytest.mark.scenario("<ID>-<#>")` — row 2 of `PUBCONF-API` is
`PUBCONF-API-2`. IDs are assigned manually; once a test carries one it is
never renumbered or reused.

```bash
cd src
pytest --scenario PUBCONF-API-2                         # run one scenario
pytest apps/core --scenario-report scenario-map.json    # regenerate the ID → test map
```

Per-behavior coverage of the model (normalization, `value_type` checks,
secret-name rejection, one-store-per-pair), the services, the routing and the
schema lives in `apps/core/tests/test_public_configuration.py`; the drop-down
↔ enum drift guard lives in `apps/cases/tests/test_drop_down_seed.py`. The
tables below pin only cross-call flows (spec 0037 §1): the production TOML
seeded through `manage.py seed`, anonymous reads over the two public routes,
and admin actions between calls. The internal counterpart is
`app_configurations.md` (spec 0018).

Every `PublicConfiguration` row is internet-visible; the flows treat
`tenant.state_code` (seeded from `data/seed/<state>/configurations.toml` into the
private store) as the row that must never leak.

## Seeded public configuration — the production TOML, served

ID: PUBCONF-SEED
Endpoints: `GET /api/v1/public-configuration/{config_set}/` · `GET /api/v1/public-configuration/{config_set}/{config_key}/`

| # | Given | When | Then |
|---|-------|------|------|
| 1 | `data/seed/core/public_configurations.toml` (the production TOML) seeded once per module | an anonymous client lists `GET /public-configuration/ui_efiling/` | 200, paginated envelope with `meta`, the `natively_digital_document_submission_on` row with `value_type: "boolean"` and `config_value: "true"` — the production TOML parses, validates and is served (spec 0037 §3) |
| 2 | the seeded production TOML | list `GET /public-configuration/efiling_cheque_bounce/`, then fetch one drop-down's detail | 200; the five drop-down rows ordered by `config_key`; every `config_value` is a JSON **string** on the wire (`value_type: "json"`) that `json.loads` turns into a `{code: label}` object — values stay opaque and uniform for every key (§3.3) |
| 3 | the seeded production TOML | run `manage.py seed` again with the same file, then re-list | `created 0, unchanged 7, skipped 0`; the API responses are unchanged — seeding is insert-only (spec 0025, §6.2) |
| 4 | a module TOML row with a native TOML boolean (`config_value = false`) | seed it, then fetch its detail and call `services.get_public_bool(...)` | the API serves the stored text `"False"` verbatim — booleans are stored as entered and clients compare case-insensitively; the service helper parses it either way (§1.5, §6.2) |
| 5 | a module TOML whose rows include a secret-like key (`gateway.password`) and a pair held in the private store (`tenant.state_code`) | seed it | both rows are skipped with a warning naming the reason ("looks like a secret" / "already exists in Configuration; a key belongs to exactly one store"); the valid row in the same file loads and is served — model `full_clean()` runs during seeding (§6.1) |

Notes:

- Seed once per module from `apps/core/tests/integration/data/*.toml`; the
  module-scoped fixture must depend on `django_db_setup` (spec 0037 §7), and
  the seeded rows are deleted at module teardown — later suites expect the
  tables empty.
- Row 2's codes and labels must match the backend enums (issue #247); that
  drift guard is `apps/cases/tests/test_drop_down_seed.py`, while this row
  pins the seeded → served path and the on-the-wire shape.
- Row 5's cross-store pair needs `tenant.state_code` present, so that module
  seeds `configurations.toml` first (the production load order).
- Tests: `apps/core/tests/integration/test_public_configuration_seed.py`.

## The public read surface

ID: PUBCONF-API
Endpoints: `GET /api/v1/public-configuration/{config_set}/` · `GET /api/v1/public-configuration/{config_set}/{config_key}/` (spec 0034 §3)

| # | Given | When | Then |
|---|-------|------|------|
| 1 | the seeded production TOML | an anonymous client fetches a detail and lists a set | every body carries exactly `config_set`, `config_key`, `value_type`, `config_value` — never `id`, `description`, `is_active`, or audit fields; admin metadata stays server-side (§3.4) |
| 2 | the seeded production TOML | `GET /public-configuration/UI_EFILING/` and `GET /public-configuration/UI_EFILING/NATIVELY_DIGITAL_DOCUMENT_SUBMISSION_ON/` | both 200 — both path parameters are normalized before lookup (§2, §3.3) |
| 3 | the seeded production TOML | list an unknown set; fetch an unknown key; fetch a key that exists only in another set | unknown set → 200 `count: 0`, empty `results` (an unknown set is not an error); unknown key → 404 with the standard error envelope, code `E00105`; wrong-set key → 404 — the row must match **both** path parameters (§3.2, §3.3) |
| 4 | the seeded production TOML | `POST`, `PUT`, `PATCH`, `DELETE` on both routes; `GET /public-configuration/` with no set | 405 on all four write methods on both routes; 404 for the global list — exactly two read-only routes exist (§3.1, §3.5) |
| 5 | `tenant.state_code` seeded into the **private** store | list `GET /public-configuration/tenant/`; fetch `GET /public-configuration/tenant/state_code/` | 200 `count: 0` and 404 — the public API reads only `PublicConfiguration`, even when the private table holds a similarly named row (§3.1, §3.3) |

Notes:

- The `client` fixture carries no credentials: the endpoints are
  `AllowAny`/internet-facing (§3.1).
- Tests: `apps/core/tests/integration/test_public_configuration_api.py`.

## Admin edits drive the public API

ID: PUBCONF-ADMIN
Endpoints: `/admin/core/publicconfiguration/` · the two public routes (spec 0034 §5; spec 0037 §5)

| # | Given | When | Then |
|---|-------|------|------|
| 1 | no `ui_feature_flag` rows | a superuser submits the admin add form for `ui_feature_flag.enable_dark_mode` (boolean, `"false"`) | 302; the very next anonymous requests serve it — the set listing includes it and the detail returns `"false"` (no deploy; cachalot invalidation is the only mechanism, §4); `created_by` / `updated_by` are the admin user |
| 2 | the row from row 1 | the superuser edits the value to `"true"` via the change-view POST | 302; the next detail read returns `"true"` |
| 3 | the row from row 2 | the superuser deactivates it, reads, then reactivates it and reads again | deactivated: detail 404 and the set listing omits it while siblings remain; reactivated: detail 200 again — deactivation does not free the key (§1.2) |
| 4 | — | the superuser submits the add form with `value_type = integer` and `config_value = "abc"` | the form re-renders with "does not parse as Integer", nothing is stored, and the set listing is unchanged — a mismatch is never stored (§1.5) |
| 5 | — | the superuser submits the add form with `config_key = "password"` in set `gateway`; then with `config_key = "token_expiry_minutes"` in set `auth` (integer, `"30"`) | the first re-renders with "looks like a secret" and stores nothing; the second saves and is served — qualifier names about a secret are allowed, secret-shaped names are not (§1.4) |
| 6 | `tenant.state_code` in the private store; a public-only pair | the superuser submits the `Configuration` add form for a pair held publicly, and the `PublicConfiguration` add form for `tenant.state_code` | both re-render with "already exists in Configuration / Public Configuration; a key belongs to exactly one store"; nothing is stored either way — and an inactive row still claims its pair (§1.3) |

Notes:

- Every row POSTs the real admin form with a `force_login` superuser — never
  `objects.update()` behind the admin's back (spec 0037 §5, anti-pattern 4).
- Rows 1–3 read the API from a separate anonymous client in the same test:
  that is what makes them cross-call flows rather than admin CRUD.
- Tests: `apps/core/tests/integration/test_public_configuration_admin_flow.py`.

## One row, two readers — the in-process consumer

ID: PUBCONF-CONSUMERS
Endpoints: `GET /api/v1/public-configuration/{config_set}/{config_key}/` · `apps.cases.conf.natively_digital_on()` (spec 0034 §1.3)

| # | Given | When | Then |
|---|-------|------|------|
| 1 | the production TOML seeded (`ui_efiling.natively_digital_document_submission_on = "true"`) | call `apps.cases.conf.natively_digital_on()` and fetch the same row anonymously | `True` server-side and `"true"` on the wire — the backend reads public values through the service while the frontend fetches the same row over HTTP (§1.3, §2) |
| 2 | the seeded row | a superuser switches it to `"false"` in the public-configuration admin | both readers flip on the next call: `natively_digital_on()` is `False` and the detail serves `"false"` — one admin beat, two audiences (spec 0037 §5) |
| 3 | the seeded row | the superuser deactivates it | the detail is 404 while `natively_digital_on()` returns its documented default `False` — a missing or inactive row counts as off, so a new state does not see the question by accident (`apps/cases/conf.py`) |

Notes:

- The in-process assertion is the cases app's real consumer function, not a
  re-implementation: the flow crosses core (the store), the admin (the beat)
  and cases (the reader).
- Tests: `apps/core/tests/integration/test_public_configuration_consumers.py`.
