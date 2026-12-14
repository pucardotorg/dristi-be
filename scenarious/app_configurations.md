# Configurations scenarios

Scenario IDs for the configuration-store integration tests (spec 0018, marked
per spec 0037 §15). Each table row maps to a test tagged
`@pytest.mark.scenario("<ID>-<#>")` — row 2 of `CONF-ADMIN` is `CONF-ADMIN-2`.
IDs are assigned manually; once a test carries one it is never renumbered or
reused.

```bash
cd src
pytest --scenario CONF-ADMIN-2                          # run one scenario
pytest apps/core --scenario-report scenario-map.json    # regenerate the ID → test map
```

The `Configuration` store is internal-only: no HTTP API exists, by design
(spec 0018 §10). Per-behavior coverage of the model, the coercion helpers and
the admin form lives in `apps/core/tests/test_configuration.py`. The tables
below pin only cross-call flows (spec 0037 §1, shapes 2–3): state seeded
through `manage.py seed`, service reads at the point of use, and admin actions
between those reads. The public counterpart is `app_public_configurations.md`
(spec 0034).

## Seeded configuration — read through the service

ID: CONF-SEED
Endpoints: none (internal store) — `apps.core.services.get` / `get_set` / `get_int`

| # | Given | When | Then |
|---|-------|------|------|
| 1 | `data/seed/kerala/configurations.toml` (the production TOML) seeded once per module | `services.get("tenant", "state_code")` and `services.get_set("tenant")` | `"KL"`; `{"state_code": "KL"}` — the production TOML parses and resolves (spec 0037 §3) |
| 2 | a module TOML with a native TOML integer (`pdf.max_records_per_pdf = 100`) and a dotted set (`gateway.cdac.timeout_seconds`) | seed it, then `get_int("pdf", "max_records_per_pdf")` and `get("gateway.cdac", "timeout_seconds")` | `100` and `"30"` — native TOML types are coerced to text on seed; values stay opaque strings, typed only at the read boundary (spec 0018 §2, §5) |
| 3 | the seeded module TOML | run `manage.py seed` again with the same file, then re-read | `created 0, unchanged N, skipped 0`; the service reads are unchanged — seeding is insert-only (spec 0025) |
| 4 | the seeded rows | `get("PDF", "Max_Records_Per_PDF")` and `get("GATEWAY.CDAC", "Timeout_Seconds")` | both resolve to the stored lowercase rows — lookup normalization mirrors save normalization (§1.2, §3.1) |
| 5 | a seeded row holding `pdf.max_records_per_pdf = "abc"` | `get(...)`; `get_int(...)` with a default; `get_int(...)` without one | `get` returns `"abc"` (the store is opaque); `get_int` raises `ConfigurationValueError` and does **not** fall back to the default — a malformed value is loud, a missing one uses the default (§3.2) |

Notes:

- Seed once per module from `apps/core/tests/integration/data/*.toml`; the
  module-scoped fixture must depend on `django_db_setup` (spec 0037 §7).
- The seeded rows are deleted at module teardown: later suites
  (`apps/core/tests/test_configuration.py`, the `REQ-NUMBER` flow in
  dristi_requests) expect those tables to start empty.
- Row 1 deliberately seeds the production file; the rest use the module TOML
  so test keys stay out of production data.
- Tests: `apps/core/tests/integration/test_configuration_seed.py`.

## Admin edits drive service reads

ID: CONF-ADMIN
Endpoints: `/admin/core/configuration/` — `apps.core.services.get` / `get_int` / `get_set` (spec 0018 §6; spec 0037 §5)

| # | Given | When | Then |
|---|-------|------|------|
| 1 | an empty `pdf` set | a superuser submits the admin add form with `PDF` / `Max_Records_Per_PDF` / `100` | 302; the next `get_int("pdf", "max_records_per_pdf")` returns `100`; the row is stored trimmed and lowercased; `created_by` / `updated_by` are the admin user (`AuditUserAdminMixin`) |
| 2 | the row from row 1 | the superuser edits the value to `250` via the change-view POST | 302; the next `get_int` returns `250` — no deploy and no stale read: cachalot invalidation is the only mechanism (§4) |
| 3 | the row from row 2 | the superuser deactivates it via the change-view POST | `get()` raises `ConfigurationNotFound`; `get(default=...)` returns the default; `get_set("pdf")` omits the key — an inactive row is indistinguishable from a missing one (§3.1) |
| 4 | the deactivated row from row 3 | the superuser reactivates it | `get()` returns it again — deactivation does not free the key; the operator reactivates rather than creating a duplicate (§1.2) |
| 5 | the active `pdf.max_records_per_pdf` row | the superuser submits the add form with the same pair in different casing (`PDF` / `MAX_RECORDS_PER_PDF`) | the form re-renders with the uniqueness error and no second row exists — uniqueness is case-insensitive after normalization (§1.2) |
| 6 | — | the superuser submits the add form with `config_key = "has space"` | the form re-renders with the machine-friendly-name error and nothing is stored (§7) |

Notes:

- Every row POSTs the real admin form with a `force_login` superuser — never
  `objects.update()` behind the admin's back (spec 0037 §5, anti-pattern 4).
- The service reads happen at the point of use, in the same process, right
  after each admin POST: that is what makes rows 2–4 caching assertions, not
  just CRUD.
- Tests: `apps/core/tests/integration/test_configuration_admin_flow.py`.
