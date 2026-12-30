# 0008 — Organization Module

## Status

Proposed

## Context

Dristi needs an organization hierarchy to represent judicial bodies (for example, Supreme Court, High Court, District Court), model parent-child administrative structure, and map each organization to one or more jurisdictions.

The location hierarchy introduced in `0007-location.md` already models geography. Organizations should reuse that module for jurisdiction mapping instead of duplicating location data.

## Goals

- Introduce an `Organization` model with hierarchical parent-child structure.
- Enforce globally unique organization `code` values in uppercase snake_case.
- Support fixed organization types relevant to courts.
- Associate each organization with one or more `Location` rows as jurisdiction.
- Expose read-only APIs (GET only), aligned with the location API style.

## Non-goals

- Write APIs (create/update/delete) for organizations.
- Role/user membership in organizations (see [`0029`](0029-court-roles.md)).
- Case assignment rules by organization.
- Historical versioning of organizational boundaries.

## Proposed changes

### 1. App layout

Create a dedicated Django app for organizations:

```
src/apps/organizations/
├── __init__.py
├── apps.py
├── models.py          # Organization
├── admin.py           # register Organization
├── serializers.py     # Organization serializers
├── views.py           # read-only viewset
├── urls.py            # route registration
└── tests/
    └── test_organization.py
```

`Organization` inherits from `BaseModel`, `BaseExtendableModel`, and `BaseActivatableModel`.

Register `apps.organizations` in `src/config/settings/base.py` under `INSTALLED_APPS` and mount URLs under `/api/v1/organizations/` in `src/config/urls.py`.

### 2. `OrganizationType` choices

| Value | DB value | Label |
|-------|----------|-------|
| `SUPREME_COURT` | `supreme_court` | Supreme Court |
| `HIGH_COURT` | `high_court` | High Court |
| `DISTRICT_COURT` | `district_court` | District Court |
| `SESSION_COURT` | `session_court` | Session Court |
| `MAGISTRATE_COURT` | `magistrate_court` | Magistrate Court |

### 3. `Organization` model

Organization: `apps.organizations.models`

Inherits from `BaseModel`, `BaseExtendableModel`, and `BaseActivatableModel`.

| Field | Type | Notes |
|-------|------|-------|
| `code` | `CharField(max_length=50, unique=True)` | Stable unique machine identifier, uppercase snake_case only. |
| `organization_type` | `CharField(max_length=50)` | One of the organization type choices above. |
| `name` | `CharField(max_length=255)` | Full display name. |
| `short_name` | `CharField(max_length=100, blank=True)` | Optional short display name. |
| `description` | `TextField(blank=True)` | Optional descriptive text. |
| `parent` | `ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="children")` | Null means top-level organization. Child has one parent; parent has many children. |
| `jurisdictions` | `ManyToManyField("locations.Location", related_name="organizations")` | One organization maps to one or more locations from `0007-location.md`. |
| `is_active` | `BooleanField(default=True)` | Inherited from `BaseActivatableModel`. |

Constraints:

- `code` is unique across all organizations.
- A child organization has exactly one parent; top-level organization has `parent = null`.
- A parent can have multiple children.
- `parent` is protected from deletion while children exist.
- Jurisdiction relationship is many-to-many with `Location`.

Validation (`clean()` / `save()`):

- `code` must match `^[A-Z0-9_]+$` (uppercase snake_case).
- `organization_type` must be one of the supported choices.
- `self.parent != self`.
- Prevent circular parent chains (`self` cannot appear in its ancestor path).
- Jurisdiction set should contain at least one location for active organizations (validated at serializer/admin level; DB-level min-count constraint is not available for Django M2M).

### 4. Hierarchy semantics

- If `parent_id` is null, the organization is a parent/root organization.
- If `parent_id` is set, the organization is a child of that parent.
- A parent organization can have multiple child organizations.
- A child organization can have only one parent organization.

### 5. Model methods

| Method | Purpose |
|--------|---------|
| `get_ancestors()` | Return ordered list from root to immediate parent. |
| `get_descendants()` | Return all nested children recursively. |
| `is_root()` | `True` when `parent is None`. |
| `get_full_name()` | Concatenate ancestors and name, e.g. `"India Supreme Court / Patna Bench"`. |

### 6. Admin interface

Register `Organization` in `apps.organizations.admin` with:

- List display: `code`, `name`, `short_name`, `organization_type`, `parent`, `is_active`.
- List filters: `organization_type`, `is_active`.
- Search fields: `code`, `name`, `short_name`.
- Filter horizontal / autocomplete for `jurisdictions`.
- Read-only: audit fields from `BaseModel`.

Deletion behavior:

- Because `parent` uses `PROTECT`, deleting a parent organization with children raises `ProtectedError`.

### 7. API surface (read-only for v1)

Base path: `/api/v1/organizations/`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/organizations/` | List organizations. Supports filtering by `organization_type`, `parent_id`, `parent_code`, `jurisdiction_id`, `jurisdiction_code`, and `is_active`. |
| GET | `/organizations/{id}/` | Retrieve an organization by `id`. |
| GET | `/organizations/code/{code}/` | Retrieve an organization by unique `code`. |
| GET | `/organizations/{id}/children/` | List direct children by organization `id`. |
| GET | `/organizations/code/{code}/children/` | List direct children by organization `code`. |
| GET | `/organizations/{id}/ancestors/` | List ancestor chain from root to immediate parent by `id`. |
| GET | `/organizations/code/{code}/ancestors/` | List ancestor chain from root to immediate parent by `code`. |
| GET | `/organizations/{id}/jurisdictions/` | List jurisdiction locations for an organization by `id`. |
| GET | `/organizations/code/{code}/jurisdictions/` | List jurisdiction locations for an organization by `code`. |

No write endpoints are included in v1. Organizations are seeded from `data/seed/<state>/organizations.toml` (spec 0025) and managed in Django admin.

Query examples:

- `GET /organizations/?organization_type=high_court`
- `GET /organizations/?parent_code=SUPREME_COURT_INDIA`
- `GET /organizations/?jurisdiction_code=BR`
- `GET /organizations/?is_active=false`

Filter validation:

- `parent_id` and `parent_code` are mutually exclusive.
- `jurisdiction_id` and `jurisdiction_code` are mutually exclusive.

### 8. Example data

| code | organization_type | name | short_name | parent code | jurisdictions |
|------|-------------------|------|------------|-------------|---------------|
| `SUPREME_COURT_INDIA` | `supreme_court` | Supreme Court of India | SCI | — | `IN` |
| `PATNA_HIGH_COURT` | `high_court` | High Court of Judicature at Patna | Patna HC | `SUPREME_COURT_INDIA` | `BR` |
| `PATNA_DISTRICT_COURT` | `district_court` | District Court Patna | Patna DC | `PATNA_HIGH_COURT` | `PATNA` |

## Access

In the format of [0040](0040-access-control.md) #5. The rules there (A-1 to
A-11) apply; this section says only what is particular to organizations.

An organization is reference data, not a case record. No row depends on a
case relationship, so the party columns, the Clerk column and the Court
column all state the same rule, and a case relationship or a court action
adds nothing to it. The Clerk column is not `✗` here: 0040 #3.1 withholds
case access from clerks, and nothing in this module is reached through a
case. `Court: any user` would hold even without the read opt-out below: a
court employee's account is created `COMPLETE` with no role, so it has no
approval to wait on, and it never owes the terms (0042 #1, #2, #4). It
passes gates 2–4 anyway; the opt-out matters for citizens.

`GET court-roles/me/` is served by the same app but is specified in
[0029](0029-court-roles.md) #9.2; its row belongs to 0029, not to this
section. 0029 has no Access section yet. Until it does, that endpoint opts
out of the default gates to signed-in only (`IsAuthenticated`): any account
past gate 1 may call it, and an account with no court access gets an empty
list. An anonymous caller gets `403 E00102`, not `401`: the view uses the
default session authentication, which sends no `WWW-Authenticate` header
(`test_court_roles_api.py`).

### Court actions

None. Court staff only read organizations, like everyone else. The app hosts
the court-action registry (`apps.organizations.court_actions`, spec 0029 #3)
but declares no action of its own.

### Access table

Every read opts out of the default gates (0040 #2) with
`IsAuthenticatedOrReadOnly`: the court hierarchy feeds court pickers and
prefill before sign-up. The opt-out replaces all four gates, so a caller who
is anonymous, has not finished registering, is awaiting approval or has not
accepted the current terms can still read. So in the Read row, `any user`
also covers anonymous callers and callers the default gates 2–4 would stop.
Writes are not offered at all.

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Read organizations. Gate opt-out: `IsAuthenticatedOrReadOnly`, court pickers and prefill before sign-up; anonymous callers allowed | `GET organizations/`, `organizations/{id}/`, `organizations/code/{code}/`, and the `children/`, `ancestors/`, `jurisdictions/` routes by `{id}` and by `code/{code}` | any user | any user | any user | any user | any user | any user | `404 E00105` (unknown `id` or `code`); `400 E00001`, `E00005` (invalid filters) | — |
| Write organizations | `POST`, `PUT`, `PATCH`, `DELETE` on any route above | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ | `403 E00102` (anonymous); `405 E00106` (signed in) | — |

- **Lists:** `GET organizations/` and the `children/`, `ancestors/` and `jurisdictions/` lists apply no visibility filter: every organization is public. The list includes inactive organizations unless the caller passes `is_active=true`; detail and code lookups, children and ancestors return inactive organizations too, and the jurisdiction lists return inactive locations.
- **Hidden fields:** none. Every caller gets the same fields, anonymous ones included, so `additional_attributes` is public. No organization attribute is defined yet (`data/seed/core/additional_attributes.toml`), so it is always `{}` today; define only public attributes on `organizations.organization`. The `jurisdictions/` lists return locations with their `additional_attributes`, as the location API does (0007).
- **Writes:** organizations change only through seeding (spec 0025) and Django admin, by a system admin (0040 #9). No API view or service branches on `is_staff` or `is_superuser` (A-10).
- **Anonymous writes:** the viewset authenticates with session first, which sends no `WWW-Authenticate` header, so an anonymous write is `403 E00102`, not `401`.
- **Matrix test:** `src/apps/organizations/tests/test_access.py` (0040 #10), not written yet. Every column reads every route and is refused every write with `405 E00106`; an anonymous write gets `403 E00102`. It also reads every route as the callers the opt-out exists for: anonymous, registration unfinished, awaiting approval, and terms not accepted. Every refusal asserts the error code. Until then, `test_organization_api.py` covers the reads anonymously and the write refusals by HTTP status only.

## Affected files

- `src/config/settings/base.py`
- `src/config/urls.py`
- `src/apps/organizations/__init__.py`
- `src/apps/organizations/apps.py`
- `src/apps/organizations/models.py`
- `src/apps/organizations/admin.py`
- `src/apps/organizations/serializers.py`
- `src/apps/organizations/views.py`
- `src/apps/organizations/urls.py`
- `src/apps/organizations/tests/test_organization.py`
- `src/apps/organizations/tests/test_access.py`

## Open questions

- Should any organization types be restricted to specific parent types (for example, District Court must belong under a High Court)?
- Should inactive locations be allowed in jurisdiction mappings for active organizations?

## Out of scope

- User membership/roles inside organizations — specified in [`0029`](0029-court-roles.md).
- Organization-specific workflow configuration.
- Temporal jurisdiction history.

## Related specs

- `0001-additional-attributes.md` — defines `BaseExtendableModel`.
- `0002-audit-fields-base-model.md` — defines `BaseModel`.
- `0006-active-flag-model.md` — defines `BaseActivatableModel`.
- `0007-location.md` — location hierarchy used by organization jurisdictions.
- `0025-data-seeding-command.md` — seeds organizations from `data/seed/`.
- `0029-court-roles.md` — court actions, roles and `GET court-roles/me/`, served by this app.
- `0040-access-control.md` — access rules and the format of the Access section.
