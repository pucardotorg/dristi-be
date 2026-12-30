# Seed data

TOML files loaded by the `seed` management command (spec 0025) to insert
**initial** reference data into an environment:

```sh
python manage.py seed data/seed/example/            # a directory of *.toml
python manage.py seed data/seed/example/locations.toml   # a single file
python manage.py seed --list                        # list seedable models
```

Seeding is **insert-only**: a row whose natural key already exists is left
exactly as it is. Changing seeded data is a manual admin task.

## File format

Each file names its target model in a `[seed]` table and lists rows under
`[[rows]]`:

```toml
[seed]
model = "locations.Location"   # app_label.ModelName (see `seed --list`)

[[rows]]
code = "IN"
name = "India"
location_type = "country"

[[rows]]
code = "IN_KL"
name = "Kerala"
location_type = "state"
parent = "IN"                  # a foreign key given as the parent's code
```

- **Foreign keys** (`parent`, …) are given as the related row's natural key.
- **Many-to-many** fields take a list of codes, e.g. an organization's
  `jurisdictions = ["IN_KL"]` or a page's `categories = ["help"]`.
- A referent may be defined earlier in the same file, or already exist in the
  database. An unresolved reference skips just that row.
- Across models, referents load first (locations before organizations, page
  categories before pages), so a whole directory can be seeded in one run.
- For several files of the **same** model, they load in the order you pass
  them, so dependent data can be split across files, e.g.
  `seed states.toml districts.toml pincodes.toml`. (Files picked up from a
  directory load in sorted-name order.)
- **JSON fields** (`data_schema`, `schema`, `condition`, `rule_input_schema`,
  …) are written as TOML tables or inline tables. A text field holding JSON
  (`config_value`, a gorules `rule_expression`) is written as a JSON string,
  for a long one a multi-line literal string (`'''{ ... }'''`).

Run `seed --list` for every seedable model and its natural key.

### Foreign keys in the natural key

Some models are identified partly by a foreign key, which is given by the
related row's natural key. An approval step is keyed by its request type's code
and its order:

```toml
[seed]
model = "dristi_requests.ApprovalStep"

[[rows]]
request_type = "ADVOCATE_REGISTRATION"   # RequestType.code
order = 0
court_action = "requests.approve_registration"
```

A step routed by a group names it with `approver_group` (the `auth.Group`
name) instead of `court_action`.

A nullable foreign key in the key may be left out, and then matches NULL. A
scrutiny rule binding without an `organization` is the national default:

```toml
[seed]
model = "scrutiny.ScrutinyRuleBinding"

[[rows]]
decision = "CHECKS"                  # no organization: national default
rule_code = "SCRUTINY_CHECKS_DEFAULT"
```

The `example/` folder is a small, self-contained set used by the tests and as a
worked example of the format.

## Initial data every environment needs

`core/` holds reference data the application needs in every environment,
seeded instead of shipped as data migrations:

- `core/languages.toml` — the supported languages and the default one
  (spec 0030). Language resolution fails until it is loaded.
- `core/public_configurations.toml` — per-state switches and e-filing
  drop-down options the frontend reads from the public configuration API
  (spec 0034), seeded with Kerala's values.
  `ui_efiling.natively_digital_document_submission_on` shows the natively
  digital question on e-filing documents. It is seeded `false`; a state that
  needs it sets the row to `true` in the admin (re-seeding never overwrites
  it, so an environment seeded earlier keeps its value until changed there).
  `ui_efiling.paper_signing_confirmation_on` decides whether each signer of a
  paper-signed complaint confirms it by OTP (efiling SIG-05). It is seeded
  `false`, and a missing row also counts as off: uploading the signed copy
  then signs the complaint and moves the case to payment, with no SMS. A state
  that needs the OTP confirmation (Kerala, for example) sets the row to `true`
  in the admin after seeding; the frontend reads the same row.
  The `*_drop_down` rows (entity types and the cheque bounce evidence lists)
  each mirror a backend enum; change both together
  (`apps/cases/tests/test_drop_down_seed.py` checks they match). Seeding is
  insert-only, so an environment that already has a row needs the change made
  in admin as well.
- `core/additional_attributes.toml` — the additional attributes each model
  accepts, e.g. a bank location's `address` (issue #249) and a police
  station's `police_district` (issue #250). A row's
  `additional_attributes` are rejected until their keys are defined, so this
  loads before other models whatever order the files are given in.
- `core/cms/` — the default page categories and placeholder pages.
- `core/dristi_requests/` — the request types (advocate and clerk
  registration) and their approval steps, decided by a court action. Court
  access is not groups: scrutiny, orders, hearings and registration approval
  read court roles assigned per court (spec 0029). Neither type is
  `api_submittable`: `apps.users` raises the registrations, and users cannot
  raise them through `POST /dristi-requests/` (`E02010`, spec 0010 Access, RQ-4).
- `core/hearings/hearing_purposes.toml` — the hearing purposes.
- `core/applications/` — the application types offered in every state (spec
  0033 #3.1). Types offered in only some states, and each state's numbers, fee
  and CIS outcomes, are in that state's folder (see *Applications, one state per
  deployment* below).
- `core/messaging/` — the SMS templates (account, case filing, hearings,
  applications). `CASE_FILING_SIGN_CONFIRM_CODE_SMS` (a paper signer's code
  with no link, issue #511) must be registered on DLT before production use;
  an environment seeded earlier needs this folder seeded again to get it.
- `core/pdf/` — the PDF templates: the complaint (`case-complaint`) and the
  application (`application-default`), the same layout in every state.
- `core/orders/` — the order types each state offers (`order_types.toml`:
  Kerala, Gujarat, Punjab & Haryana), the order item catalogue
  (`order_item_types.toml`, from `PRDs/order-template-catalogue.md`) and its
  combination rules (`combination_rules.toml`) (spec 0039 #3.11). An item with
  `has_workflow = true` needs a handler in `apps/orders/handlers`; a test checks
  every seeded one has one. Items cite hearing purposes by code in
  `suggested_for_purposes`, so they load after `core/hearings/`.
  *Application action* (catalogue #27) replaces Accept application, Reject
  application, Acceptance of bail and Dismiss application. Seeding is
  insert-only and order items protect their type, so on an environment seeded
  earlier, set those four to `is_active = False` in admin
  (`manage.py check --database default` warns with `orders.W002` until then),
  and add the `ALC-38` question fields to `APPLICATION_ACTION`'s `field_schema`
  from this file.
- `core/scrutiny/` — the national `SCRUTINY_CHECKS_DEFAULT` rule and its
  binding.
- `core/workflows/task_definitions.toml` — the pending-task definitions the
  filing opens (spec 0041): `sign_complaint` and `pay_case_filing`. Without
  them no Sign or payment task appears (the filing still works);
  `manage.py check --database default` warns with `workflows.W001` until they
  are seeded.

This data used to be inserted by data migrations (spec 0036). Add new
reference data here, not in a migration.

```sh
python manage.py seed data/seed/core/
```

## The state code, one state per deployment

`tenant.state_code` prefixes request numbers (`KL-REQ-00001`, spec 0010) and
picks the state's order types (`state_code` in `core/orders/order_types.toml`).
It differs by state, so `core/` does not seed it: each state's folder does, in
its `configurations.toml` (`KL`, `GJ`, `PH`). Creating a request fails
(`E02008`) until it is loaded:

```sh
python manage.py seed data/seed/kerala/configurations.toml          # Kerala
python manage.py seed data/seed/gujarat/configurations.toml         # Gujarat
python manage.py seed data/seed/punjab_haryana/configurations.toml  # Punjab & Haryana
```

Seeding is insert-only: an environment that already has the row keeps it, so
change the code in admin (Configurations, `tenant` / `state_code`). A changed
code starts a new number series; existing numbers keep the old one.

## A Punjab & Haryana deployment

`punjab_haryana/` holds what a Punjab & Haryana deployment needs for advocate
registration, court roles, scrutiny and case registration, on top of `core/`.
The two load in either order:

```sh
python manage.py seed data/seed/core/
python manage.py seed data/seed/punjab_haryana/
```

- `configurations.toml` — `tenant.state_code = "PH"` (see "The state code").
- `locations.toml` — India, Punjab, Haryana, Chandigarh and the Chandigarh
  and Panchkula districts, under the same codes as the pincode `states.toml`
  and `districts.toml`, which therefore load on top unchanged.
- `pincodes.toml` — a few Chandigarh and Panchkula pincodes, so an address
  there finds its district's police stations without the full pincode set.
- `police_stations.toml` — demo Chandigarh police stations and the final
  list of Panchkula's seven, with placeholder codes (see "Loading police
  stations").
- `organizations.toml` — the High Court of Punjab and Haryana (`PH_HC`), the
  District Court, Panchkula (`PKL_DC`), the one court establishment
  (`RLE-00`), the **Special NI Act Court, Panchkula** (`PKL_NI_COURT`,
  `case-numbers.md` §3), and its first courtroom (`PKL_NI_COURT_CR1`). Add
  more courtrooms under `PKL_NI_COURT` in admin.
- `scrutiny_routing_rules.toml` and `scrutiny_routing_bindings.toml` — every
  filed case goes to `PKL_NI_COURT` (see "Where filed cases go").
- `court_roles.toml` and `court_role_actions.toml` — the state's staff titles
  (`court-roles.md` §3.3) as deployment-wide roles, with their actions (see
  "Court levels, roles and assignments"). Assign the Scrutiny officer at
  `PKL_NI_COURT` and every other title at `PKL_NI_COURT_CR1` (or another of its
  courtrooms) on the person's list. The **Ahlmad** holds
  `requests.approve_registration` and `requests.reject_registration`, so it
  decides advocate and clerk registrations at `PKL_NI_COURT` (see "Registration
  approvers").
- `payments/` — the filing fee rules (below).

Registration types (`SCR-13`) are set in code (`apps/scrutiny/ports.py`), not
seeded; Punjab & Haryana's one type, NACT, is not there yet.

## Applications, one state per deployment

What differs between states for applications (`PRDs/state-configuration.md`
§1.6, `application-lifecycle.md` "Application types" and "Number formats by
state", `payment-logic.md` §4) is seeded from the state's own folder:

- `applications/application_types.toml` — the types only some states offer:
  Case Transfer (Kerala, Gujarat), Interim Compensation (Gujarat, Punjab &
  Haryana). The common types are in `core/applications/`.
- `applications/configurations.toml` — the application number formats and
  scopes, the application fee (Gujarat ₹3, Punjab & Haryana ₹20; Kerala's is not
  known, so none is charged), and the CIS outcome list (Punjab & Haryana only).

```sh
python manage.py seed data/seed/kerala/applications/          # Kerala
python manage.py seed data/seed/gujarat/applications/         # Gujarat
python manage.py seed data/seed/punjab_haryana/applications/  # Punjab & Haryana
```

Every value is provisional in the PRD (`Q-5`, `Q-13`, `Q-15`). Seeding is
insert-only: change a value in admin afterwards.

## Advocate signing, one state per deployment

Who signs the complaint besides the complainants (efiling `SIG-03`, `DOC-02`;
spec 0044 #4) is the business rule `ADVOCATE_SIGNING`, read by
`apps.cases.services.signing_rules`. Each state seeds its own, under the same
code everywhere:

```sh
python manage.py seed data/seed/kerala/signing/          # Kerala
python manage.py seed data/seed/gujarat/signing/         # Gujarat
python manage.py seed data/seed/punjab_haryana/signing/  # Punjab & Haryana
```

The rule returns `advocate_signs`, `coverage` (`ONE_PER_LITIGANT`: any one of
a complainant's advocates covers them; `EVERY_ADVOCATE`; `ONE_PER_CASE`) and
`block` (`PER_ADVOCATE`: one signature block per advocate; `PER_REPRESENTATION`:
one per advocate and complainant). All three states seed `true`,
`ONE_PER_LITIGANT`, `PER_ADVOCATE`, as `SIG-03` reads. Each signing round
freezes the policy with its signatories, so an edit applies from the next
round. `core/` seeds no rule: until a deployment has one, the `SIG-03`
default applies (advocates sign, one per complainant, one block each) and
`manage.py check --database` warns (`cases.W003`). A rule that exists but
breaks its contract refuses every submission for signing (`503 E07052`) and is
an error (`cases.E003`).
Seeding is insert-only: change the rule in admin (dry run first).

## Filing fees, one state per deployment

Each state is its own deployment, and each seeds **only its own** filing fee
rules (payment-logic.md v2.13, efiling.md §19):

```sh
python manage.py seed data/seed/kerala/payments/          # Kerala
python manage.py seed data/seed/gujarat/payments/         # Gujarat
python manage.py seed data/seed/punjab_haryana/payments/  # Punjab & Haryana
```

Each directory holds the same two business rules (spec 0019), read by
`apps.cases.services.fee_rules`:

- `FILING_UPFRONT_PROCESSES` — whether upfront process payment is offered at
  filing, and each process type's rounds payable upfront and default
  (`PMT-05`–`PMT-14`, `PAY-10`, `PAY-11`). On in Kerala only: off in Gujarat
  (`PMT-14`) and in Punjab & Haryana (`PMT-09`, where the flat Process Fees
  (Talwana) covers every process).
- `FILING_FEES` — the bill's lines from the facts of the case: fee heads,
  amounts, conditions, caps, the complaint-fee slab and remittance accounts
  where known.

Amounts live in the rules, not in code (`PMT-01`): change a fee by editing the
rule in the admin, with a dry run first. Seeding is insert-only, so a change to
a file here reaches an existing deployment only through the admin. Accounts the
PRD marks *Not known* are left out. Until they are known (payment-logic.md
`Q-1`), the e-GRAS provider finds those lines by charge type, and only through
`EGRAS_SCHEME_MAP`: a charge type with no entry there fails the payment
permanently (`EGRAS_SCHEME_UNMAPPED`), so map every charge type the state's
rules bill before collecting. Until a deployment
has its rules, the case stays in Pending Payment and asking for payment is
refused with `E07040`.

## Registration approvers (spec 0029 #10.2)

Advocate and clerk registrations route their approval step by the court action
`requests.approve_registration` (`court_action` on the step in
`core/dristi_requests/approval_steps.toml`). The approval waits at the court
establishment where cases go: the one the scrutiny `ROUTING` rule names
(`example/scrutiny_routing_rules.toml` names `ERN_NI_COURT`). Everyone allowed
`requests.approve_registration` or `requests.reject_registration` there sees it;
any of them may decide (approving and rejecting are checked separately). Give
the two actions to any role, then assign that role to employees at the
establishment or one of its courtrooms (see *Court levels, roles and
assignments* below). Each state's `court_role_actions.toml` gives them to the
title its PRD names: `SCRUTINY_OFFICER` in Gujarat, `AHLMAD` in Punjab &
Haryana. Kerala names no holder yet, so a stack seeded with Kerala's roles (as
below) gives the two actions to a role in admin first. While the `ROUTING` rule
names no active court establishment, or no one there other than the registrant
holds `requests.approve_registration`, a registration is not refused: it waits
unrouted, in nobody's queue, and the `route_unrouted_requests` schedule (every
15 minutes) opens its step once someone does (spec 0010 RQ-7).
`manage.py check --database default` warns about it (`dristi_requests.W001`).

Seeding is insert-only: on an environment seeded before this change, edit the
two steps in admin (Approval steps): set `court_action` to
`requests.approve_registration`; the approver role and group are cleared on
save. The admin refuses the change until an employee holds the action at the
establishment. Approvals already pending stay with the group member they were
assigned to, who still decides them; only approvals opened afterwards go to the
court action.

The `LAWYER_BAR_UPDATE` request type and the `BAR_ID_APPROVER` group are no
longer seeded (spec 0010 Q-8). Seeding never deletes, so an environment seeded
before then still has them: untick `is_active` on the `LAWYER_BAR_UPDATE`
request type in admin. The empty group may be left or deleted.

## Court levels, roles and assignments (spec 0029)

Court access is per environment, so nothing here is in `core/`. Mark an
organization's place in the court hierarchy with `court_level`
(`ESTABLISHMENT`, or `COURTROOM` under an establishment):

```toml
[seed]
model = "organizations.Organization"

[[rows]]
code = "ERN_NI_COURT"
organization_type = "magistrate_court"
name = "NI Act Court, Ernakulam"
parent = "ERN_DC"
court_level = "ESTABLISHMENT"

[[rows]]
code = "ERN_NI_COURT_CR1"
organization_type = "magistrate_court"
name = "Courtroom 1"
parent = "ERN_NI_COURT"
court_level = "COURTROOM"
```

Roles (`organizations.CourtRole`) are keyed by `code` and `establishment`; leave
`establishment` out for a deployment-wide role. Their actions
(`organizations.CourtRoleAction`) name the role as `CODE`, or
`CODE.ESTABLISHMENT_CODE` for an establishment's own role, and an action
declared in some app's `court_actions.py`:

```toml
[seed]
model = "organizations.CourtRoleAction"

[[rows]]
role = "BENCH_CLERK"
action = "process.sign"
scope = { process_types = ["NOTICE", "SUMMONS"] }
```

Test accounts get access with `organizations.CourtroomAssignment` (`user` by
mobile number, `courtroom` by code), then `organizations.RoleAssignment`
(`user`, `organization`, `role`). A role at a courtroom needs the courtroom on
the user's list first; the files load in that order. Seeding is insert-only:
change roles and assignments in admin afterwards.

A state's court roles are its staff titles (`court-roles.md` §3), which differ
by state, so they live in that state's folder, not in `core/` or `example/`.
`kerala/`, `gujarat/` and `punjab_haryana/` each seed their titles
(`court_roles.toml`) and each title's actions (`court_role_actions.toml`), from
that state's §3 table. Only actions some app declares today are listed; a module
that declares a PRD role's actions (process, evidence, A-Diary, application
onboarding, account approval) adds them to these files in the same pull request
(spec 0029 #3.4). Each deployment seeds its own folder:

```sh
python manage.py seed data/seed/kerala/court_roles.toml data/seed/kerala/court_role_actions.toml
```

Then assign the titles to staff in admin: the Scrutiny officer at the
establishment, every other title at a courtroom on the person's list.

The roles are deployment-wide, so a local stack seeds Kerala's, with its state
code, next to `example/`, whose `ERN_NI_COURT` establishment and courtrooms
the roles are then assigned at:

```sh
python manage.py seed data/seed/example/ data/seed/kerala/configurations.toml data/seed/kerala/court_roles.toml data/seed/kerala/court_role_actions.toml
```

### Where filed cases go

Scrutiny places every filed case at the establishment its `ROUTING` business
rule names (spec 0024 §2.5). The rule returns the establishment's **code**
(`{"establishment": "ERN_NI_COURT"}`), which is the same in every environment,
and a national-default `scrutiny.ScrutinyRuleBinding` with
`decision = "ROUTING"` points at it. `example/scrutiny_routing_rules.toml` and
`example/scrutiny_routing_bindings.toml` are the example state's pair.

`core/` seeds no routing rule, because no establishment is right for every
deployment: each state adds its own pair in its folder, next to the
organizations it names. Without one, every submission for scrutiny is refused
(`503 E09019`), and `manage.py check --database` warns (`scrutiny.W002`).
Change where cases go in admin afterwards, by editing the bound rule or
pointing the binding at another rule. The admin refuses only these:

- **The binding:** saving it with a rule that names no active court
  establishment; deactivating it, changing its decision, or deleting it.
- **The bound rule:** an edit after which it names no active court
  establishment; renaming, deactivating or deleting it.

Nothing guards the establishment itself: changing its code or deactivating it
in organizations, like any change made outside admin, is caught only by
`manage.py check --database` (`scrutiny.E003`), which `migrate` also runs.

## Loading pincodes

Pincodes (and the states and districts above them) are loaded from TOML like
any other locations. The raw `states.toml`, `districts.toml` and
`pincodes.toml` — and the one-time CSV-to-TOML converter that builds them from
India Post's directory — live in the
[`dristi-be-experiments`](https://github.com/pucardotorg/dristi-be-experiments)
repo (they may move to a dedicated seed-data repo later). Load them in order:

```sh
python manage.py seed states.toml districts.toml pincodes.toml
```

`states.toml` must load first, then `districts.toml` (whose `parent` is a state
code), then `pincodes.toml` (whose `parent` is a district code).

## Loading banks

Bank branches (issue #249, spec 0007 section 8) are `bank` locations keyed by
IFSC, each under its district. `banks/kerala.toml` and
`banks/punjab_haryana.toml` (Punjab, Haryana and Chandigarh) are generated
from [razorpay/ifsc](https://github.com/razorpay/ifsc) by `ifsc_to_toml.py`
(in `dristi-be-experiments`, next to the pincode converter) and loaded after
`core/additional_attributes.toml` (which defines `address`) and the state's
districts. Keep bank files out of the state folders: those load whole with
`--strict`, and a bank whose district is not loaded yet is skipped.

```toml
[[rows]]
code = "AUBL0002670"
name = "AU Small Finance Bank - M G ROAD KOCHI"
short_name = "AUBL0002670"
location_type = "bank"
parent = "IN_KERALA_ERNAKULAM"
additional_attributes = { address = "BUILDING DOOR NOS. 62/5202 ..., MG ROAD, KOCHI, KERALA" }
```

```sh
python manage.py seed data/seed/core/
python manage.py seed states.toml districts.toml
python manage.py seed data/seed/banks/kerala.toml
python manage.py seed data/seed/banks/punjab_haryana.toml
```

Locations load in batches, so the ~9,000 Kerala banks take about 10 seconds
and the ~13,000 Punjab & Haryana banks a little longer.

## Loading police stations

Police stations (issue #250, spec 0007 section 9) are `police_station`
locations keyed by their 8-digit code from V1's MDMS master, each under its
revenue district (railway police and CID under the state). Only Kerala is
seeded: `kerala/police_stations.toml` is kept in this repo and loads after
`core/` (which defines `police_district`) and the Kerala state and districts:

```toml
[[rows]]
code = "15996001"
name = "THRISSUR EAST"
location_type = "police_station"
parent = "IN_KERALA_THRISSUR"
additional_attributes = { police_district = "THRISSUR CITY" }
```

```sh
python manage.py seed data/seed/core/
python manage.py seed states.toml districts.toml
python manage.py seed data/seed/kerala/police_stations.toml
```

`punjab_haryana/police_stations.toml` holds demo stations for Chandigarh and
the final list of Panchkula's stations (under `IN_CHANDIGARH_CHANDIGARH` and
`IN_HARYANA_PANCHKULA`). It
loads with the rest of `punjab_haryana/`, whose `locations.toml` and
`pincodes.toml` supply the districts and a few pincodes, so
`seed data/seed/core/` then `seed data/seed/punjab_haryana/` is all it needs.
A station's code must be 8 digits, or the row is skipped. With no official
codes, the demo stations use `99000001` onwards: no real scheme produces the 99
prefix, so the real Punjab & Haryana codes can be loaded later without clashing.
