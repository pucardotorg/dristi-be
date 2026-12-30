# 0042 — Employee Accounts and Login (`apps.users`)

## Status

Proposed

Builds on `main`, with spec 0005 (registration and login) and spec 0029 (court
actions, roles and assignments) merged. Step 1 of #9 is implemented in PR #417,
step 2 in PR #447.
Settles 0029's open question `O-1` (#1).

## References

- PRDs (`prds` branch): `account-creation.md` v19.3 (§1, §3, §6, §6.1, §12;
  `REG-06`, `REG-30`–`REG-38`, `REG-40`–`REG-44`), `court-roles.md` v10.16
  (`RLE-02c`, `RLE-06`)
- Specs: [`0005`](0005-registration-and-login.md) §2, §4.1, §4.4, §4.5,
  [`0029`](0029-court-roles.md) #3.2, #6, #9.1, #9.2, `O-1`,
  [`0040`](0040-access-control.md) #2, #5, #9 (Access section),
  [`0010`](0010-simple-requests-flow.md) RQ-2, [`0023`](0023-hearings.md) and
  [`0024`](0024-scrutiny.md) (the court-collection gate)

> **Scope note.** This spec owns **how a court employee gets an account and
> logs in**: an administrator creates it in Django admin with a password, and
> the employee logs in with mobile number and password through the existing
> `POST /sessions/`. What an employee may do once logged in is spec 0029,
> except that court access now requires an employee account (#5).

## Context

Citizens register themselves by mobile number and OTP (spec 0005). Employees
do not register: their account is created "via HRMS or backend" (`REG-30`),
backend-only with no UI (PRD §6, decision of 2026-09-03).

| ID | Requirement (PRD) | This spec |
| --- | --- | --- |
| `REG-30` | Account created via HRMS or backend | Created in admin (#3) |
| `REG-31`, `REG-35`, `REG-38` | Courtrooms and roles per account, changed by admin only | 0029's admin, unchanged |
| `REG-32`, `REG-33` | System-generated password, emailed | Out of scope: the administrator sets it |
| `REG-34` `[CURRENT]` | Password-only login, no mobile number | Not followed yet: mobile number + password (#4) |
| `REG-36`, `REG-37` | Choose and switch courtroom | Client-held (#6) |
| `REG-40`–`REG-44` | Password policy | Applied by the add form (#3) |

`REG-34` is marked `[CURRENT]`, which the PRD says is "not automatically a
requirement". Logging in by mobile number reuses `USERNAME_FIELD`,
`ModelBackend` and `POST /sessions/` unchanged.

### Why `is_employee` is needed

Before this spec nothing on `User` said "this is a court employee", and every
existing field already means something else:

- **`User.role`** is the citizen user type (litigant, PoA holder, advocate,
  clerk). It picks the profile table and the registration wizard (0005). 0029
  #3.2 refuses court access only to accounts with a `role`, so an account with
  none passed. That includes a citizen who verified an OTP and never finished
  the wizard. Such an account could be given court roles, and could not be told
  apart from an employee (0029 `O-1`).
- **`is_staff`** opens Django admin, and when this spec was written
  `apps.dristi_requests` treated it as "may see every request and its
  documents" (`services.can_access_request`, the request viewset; removed by
  [0010](0010-simple-requests-flow.md) RQ-2, since 0040 A-10 allows no staff
  bypass in the API). Giving it to every bench clerk would have opened admin
  and every litigant's requests to them, and still opens admin. The
  administrator needs `is_staff` and is not a court employee.
- **Django groups** are permission sets, not account types.

Court access, the admin and the client all need to ask "is this an employee's
account?":

- The selectors grant court actions only to employees (#5).
- The assignment admin offers only employees (#5).
- The Employees admin lists employees apart from citizens (#3).
- Login and `GET /users/me/` tell the client to show the courtroom choice (#4).
- The terms gate lets employees through (#4).

A dedicated flag answers that question without changing what `role` or
`is_staff` mean.

## Goals

- Mark employee accounts (`is_employee`).
- Create an employee in Django admin, with a password that meets the policy.
- Log in by mobile number and password through the existing login.
- Keep employees out of the citizen registration flow and the terms gate.
- Allow court access only to employee accounts.

## Non-goals

- HRMS integration (`REG-30`): `create_employee` (#2) is the seam a sync calls.
- Server-side current courtroom (`REG-36`, `REG-37`): the client holds it (#6).
- Roles, actions and assignments (0029).
- Deactivation: an administrator unticks `is_active`, as for any account.

## Proposed changes

### 1. `User.is_employee`

```python
class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    ...
    is_employee = models.BooleanField(default=False, editable=False)
```

* Set only by `create_employee` (#2) and the convert action (#7). It is never
  set from a request or an editable admin field, and never cleared.
* Constraint `users_user_employee_is_not_citizen`:
  `NOT is_employee OR (role IS NULL AND registration_status = 'COMPLETE')`.
  `User.clean()` checks the same rule. A form without `is_employee` skips the
  constraint during validation, so without `clean()` the save would fail with
  an `IntegrityError`.
* `mobile_number`, `email` and `USERNAME_FIELD` are unchanged.

### 2. `UserManager.create_employee`

```python
def create_employee(self, mobile_number, password, *, name, email=None, **extra_fields): ...
```

Creates the account with `is_employee=True`, `registration_status=COMPLETE`,
`role=None`, `is_staff=False` and `is_superuser=False`, and hashes the
password. A name is required. The caller validates the password.

### 3. Admin

The same `users_user` table; `Employee` is a proxy model with its own admin.

* **Users › Employees** lists `is_employee=True` accounts only.
  * Add form: mobile number, name, email (optional), password twice
    (`BaseUserCreationForm`, so the password validators apply). A mobile number
    or email that another account holds is refused; email is compared without
    case. Saving calls `create_employee`. The add view hides the password from
    error reports (`sensitive_post_parameters`).
  * Change page: mobile number, name, email, `is_active`; the 0029 courtroom and
    role lists and effective court actions, read-only. No password field.
  * `is_staff` and `is_superuser` are on neither form.
* **Users**: `is_employee` read-only, in the list and the filter, and the
  **Convert to employee account** action (#7).
* Courtrooms and roles are assigned on 0029's Courtroom assignments and Role
  assignments pages.

### 4. Login, responses and gates

* `POST /sessions/ {mobile_number, password}` logs an employee in through
  `ModelBackend`, unchanged. OTP login and the OTP password reset (0005 §4.5)
  also work, since they are keyed by mobile number (`Q-2`).
* The `POST /sessions/` response and `GET /users/me/` add `is_employee`.
* The citizen registration endpoints already refuse an employee. It is
  `COMPLETE` with no `role`, so `POST /users/` answers `409 E01002` and
  `/litigants/`, `/power-of-attorneys/`, `/advocates/` and `/clerks/` answer
  `409 E01004`.
* **Terms gate.** `HasAcceptedCurrentTerms` is in the default permission
  classes, so every view that does not set its own (scrutiny, hearings, orders)
  answers `403 E01007` to an account without the current terms. The PRD asks
  for terms only from self-registering users (`REG-06`). `owes_terms(user)` is
  true only for an account that is not an employee's and lacks the current
  terms. `HasAcceptedCurrentTerms` and `next_step()` both use it, so the gate
  and `next` agree: an employee passes, and `next` is never `"terms"` for one,
  even after the terms version changes. Citizens, and staff accounts not yet
  converted (#7), are gated as before.
* `has_current_terms` in `GET /users/me/` still reports whether the current
  terms were accepted, so it is `false` for most employees. Clients route on
  `next`, not on this field. `POST /users/me/terms` still records an employee's
  acceptance like anyone else's.

### 5. Court access requires an employee account

* `citizen_problem` becomes `court_access_problem(user)`. A citizen is refused
  as before. Any other account that is not an employee's is told to become one.
  It is used by both assignment models' `clean()`, the services and `W002`, so
  admin and seeding refuse too.
* The selectors count only active employee accounts. An assignment left on any
  other account grants nothing. This covers `grants_of`, `can`, `courtrooms_of`,
  `staff_of_courtroom`, `action_holders` and `court_access_summary`.
* `organizations.W002` reports active assignments held by accounts that are not
  employees'.
* The User picker on the Courtroom assignments and Role assignments pages lists
  active employees only (`UserAdmin.get_search_results`, keyed on the
  autocomplete's `model_name` and `field_name`).

### 6. Choosing and switching courtroom (`REG-36`, `REG-37`)

The client reads `GET /court-roles/me/` after login. It shows the courtroom
choice when more than one courtroom is listed, and switches without a call.
Every check already runs against the court of the thing acted on (0029 #7). A
per-courtroom list takes the courtroom as a query parameter.

### 7. Rollout

No data migration (`AGENTS.md`). Right after deploying:

1. `manage.py check --database` (also run by `migrate`) lists, as
   `organizations.W002`, every assignment held by an unmarked account. Until
   converted, those accounts have no court access.
2. Users admin › **Convert to employee account** on each. It sets `is_employee`
   and `COMPLETE` and skips citizens. An account without a password logs in, or
   resets it, by OTP.

### 8. Testing

* Model: the constraint and `clean()` refuse a citizen role or an unfinished
  registration on an employee; `is_employee` is not a User admin form field.
* Admin: add creates the account of #2; mismatched or weak passwords, a taken
  mobile number and an email taken in another case are refused; the change page
  has no password; the list shows employees only; convert skips citizens.
* Responses: `is_employee` in login and `GET /users/me/`.
* Court access: a non-employee cannot be assigned; selectors ignore a
  non-employee's assignment; `W002` reports it; the pickers list active
  employees only.
* Terms gate: an employee without accepted terms reaches a scrutiny endpoint;
  `next` is not `"terms"`, also after the terms version changes; a citizen and
  an unconverted staff account are still sent to `"terms"`.

### 9. Implementation steps

| Step | Contents | Depends on | PR |
| --- | --- | --- | --- |
| 1 | #1, #2, #3, #5, #7, and `is_employee` in responses (#4) | — | #417 |
| 2 | Terms gate passes employees (#4) | 1 | #447 |

Neither step is deployed on its own: step 2 merges before the first deployment,
so no client sees an employee sent to the terms screen.

Neither step adds an error code or a setting. `E01016` (`IsCourtEmployee`)
came later, with the court-collection gate of 0040 #2 (Access).

## Access

In the format of [0040](0040-access-control.md) #5. The rules there (A-1 to
A-11) apply; this section says only what is particular to employee accounts.

This spec adds no endpoint. It changes what four rows of
[0005](0005-registration-and-login.md)'s Access table (seven endpoints)
answer an employee, and the default gate 4 for every endpoint. Per 0040 #5, it
repeats only the rows it changes; only their Court column says more than
0005's, and 0005's table is the source of truth for the rest.

### Court actions

None. This spec declares no court action and checks none. What it decides is
who can hold one: the selectors grant 0029 actions only to active employee
accounts (#5). Every module's Court column therefore stands for an employee's
account holding the action; an assignment on any other account grants nothing,
`is_staff` and `is_superuser` included (0040 #9).

### Access table

The rows of 0005's table that change for an employee. No endpoint opts out of
anything new.

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Sign in. Gate opt-out: `AllowAny` (0005) | `POST sessions/` | ✓ own account | ✓ own account | ✓ own account | ✓ own account | ✓ own account | ✓ own account, by password or OTP; `is_employee: true`, `next` never `"terms"` | `400 E00001` (`mobile_number` not in the `+91` format, such as `"abc"`), `E00002` (`mobile_number`), `E00003` (`null` `mobile_number`, `otp` or `password`), `E00004` (blank `mobile_number`, `otp` or `password`), `E00006` (`mobile_number` over 16 characters, `otp` over 10, `password` over 128), `E01008`; `401 E01003`; `403 E01013` (advocate or clerk `PENDING`; never an employee) | `REG-34` (not followed, #4), `REG-55`–`REG-57` |
| Read own account. Gate opt-out: signed-in only (0005) | `GET users/me/` | ✓ own account | ✓ own account | ✓ own account | ✓ own account | ✓ own account | ✓ own account; `is_employee: true` | `403 E00102` | — |
| Create or resume an account. Gate opt-out: `AllowAny` (0005) | `POST users/` | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ (an employee's account is `COMPLETE`) | `400 E00001`, `E00002` (`mobile_number`, `otp`); `401 E01001`; `409 E01002` | `REG-30` |
| Finish registration. Gate opt-out: signed-in only (0005) | `POST litigants/`, `power-of-attorneys/`, `advocates/`, `clerks/` | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ (an employee's account is `COMPLETE` with no `role`) | `403 E00102`; `409 E01004`; for a `PENDING_PROFILE` account, 0005's `400` and `415` codes | `REG-30` |

- **Gate 4 for every endpoint** (#4): `HasAcceptedCurrentTerms` lets an
  employee through without the current terms (`owes_terms`), so no Court
  column anywhere is refused `403 E01007`, and login's `next` is never
  `"terms"` for one. Citizens, and `is_staff` or superuser accounts not
  converted to an employee's (#7), are still gated (`403 E01007`,
  `next: "terms"`). `POST users/me/terms/` records an employee's acceptance
  like anyone else's (`200`).
- **Gates 2 and 3** never refuse an employee: the account is `COMPLETE`
  (#1), and gate 3 applies only to advocate and clerk profiles.
- **The court-collection gate** of 0040 #2 lives in this app
  (`apps.users.services.permissions`): `IsCourtEmployee`, which refuses an
  account that is not an employee's with `403 E01016`, and
  `EmployeeOnlyMixin`, which adds it to a viewset's collection routes and to
  the detail actions the viewset names in `employee_actions`, those whose
  object is not hidden from anyone. Other detail routes keep the view's
  permissions, so their lookup answers `404` to an outsider, citizen or
  employee (A-1). `apps.users` applies the gate to none of its own endpoints.
  The modules that add it list it in their own tables: scrutiny and
  registration lists ([0024](0024-scrutiny.md)), the hearings board and its
  collections, and a court's calendar and calendar entries, which are detail
  actions ([0023](0023-hearings.md)). A citizen gets `403 E01016` there
  before any court lookup. An employee passes it and may still hold nothing
  at the court asked about; that is the owning module's check.
- **Password reset** (0005 §4.5) works for an employee as for anyone, by OTP
  (Q-2). There is no administrator reset through the API (Out of scope).

### Visibility notes

- **Creating employees:** no endpoint creates or converts an employee.
  `is_employee` is never read from a request, is not an editable admin field
  (#1), and is set only by `create_employee` (the Employees admin, #3) and the
  **Convert to employee account** action (#7). Both are Django admin, used by
  a system admin with `is_staff` and the user permissions (0040 #9, Q-4).
  They are recorded differently today, and neither as 0040 #9 requires:
  - **Creation** through the Employees add form gets a Django admin log
    entry (an addition) and sets `created_by` and `updated_by`.
  - **Conversion** is a bulk `QuerySet.update()`. It writes no admin log
    entry and sets only `updated_by` and `updated_at`, which the account's
    next edit overwrites. After that, nothing says who converted the account
    or when.
  - **Model history:** neither. `User` inherits `BaseModel`, not
    `BaseAuditableModel`, so it has no history table.

  Only an employee's account can hold a court action (#5), so the missing
  audit is fixed in EL-1 (Changes to the code).
- **Courtrooms and roles:** assigned on 0029's admin pages only (`REG-31`,
  `REG-35`, `REG-38`). The User picker there lists active employees only (#5).
- **Current courtroom:** client-held (#6). No endpoint stores it, so it
  grants nothing: each check uses the court of the thing acted on.
- **Fixed OTP:** on a deployment with `OTP_FIXED_CODE_ENABLED` (0005 Access),
  anyone who knows an employee's mobile number can log in as that employee by
  OTP, and so act as the court. Production settings refuse the setting outside
  `OTP_FIXED_CODE_ALLOWED_ENVS`.
- **Open questions:** Q-2 (OTP login for employees), Q-4 (who the
  administrator is).

### Changes to the code

The access table needs no change to the code. Probed with `APIClient` against
the test database, an employee with and without a court action gets the rows
above: login `200` by password and by OTP with `is_employee: true` and
`next: null` without the current terms; `GET users/me/` `200`;
`POST users/` `409 E01002`; the four completion endpoints `409 E01004`; a
default-gated endpoint (the advocate search) `200` without the terms, where an
unconverted staff account and a superuser get `403 E01007`. No matrix test
covers these rows yet: the matrix test of 0005's table (0005 Access, RL-3), a
later code change, will cover the Court column with an employee with and
without an action, and an unconverted staff account.

The audit of employee accounts differs from 0040 #9 (Visibility notes). The
fix follows in a later code change:

- **EL-1, audit the creation and conversion of employees** (0040 #9): every
  admin change is to be in the model's history (spec 0004) and the Django
  admin log. Today `User` has no model history, and **Convert to employee
  account** writes no admin log entry. Give `User` model history, which
  covers creation, conversion and every later edit on the Employees and Users
  pages, and keep the password hash out of it. Have the convert action write
  a change entry to the admin log for each account it converts, naming
  `is_employee`, and record its change in the model history too, which a bulk
  `update()` skips. Test that creating and converting an employee each leave
  an admin log entry and a history row naming the administrator.

Files: `src/apps/users/models.py`, a migration in `src/apps/users/migrations/`,
`admin.py`, `tests/test_employees.py` (EL-1).

## Design decisions

| Decision | Alternatives rejected |
| --- | --- |
| A new `is_employee` flag | `is_staff`: opens admin and every request (Context). `User.role = EMPLOYEE`: `role` drives citizen profiles and the wizard. Groups: permission sets, not account types. |
| Same `User` table, `Employee` proxy for the admin | A separate employee table with its own credentials: a second login system, and every foreign key to `User` (assignments, audit fields, scrutiny, orders) would need to point at both. Employee-only data can later go in an `EmployeeProfile` one-to-one with `User`. |
| Mobile number as the login identifier | Email or username now: a new backend, a nullable mobile number and a throttle. These can be added later without undoing this. |
| Administrator-set password | Generated and emailed (`REG-32`, `REG-33`): needs the email template, redaction from `MessageLog`, expiry and a forced first-login change. |
| Client-held current courtroom | Server state: it would duplicate what each check derives from the resource. |

## Open questions

| # | Question | Proposed |
| --- | --- | --- |
| Q-1 | Does every employee have a mobile number of their own? | Assumed yes; email or username login otherwise |
| Q-2 | Should employees keep OTP login and OTP password reset? | Yes, until an administrator reset exists |
| Q-3 | An employee who is also a litigant: one account per mobile number | A separate citizen account on another number |
| Q-4 | Who is the administrator in each deployment? | A `createsuperuser` account, or `is_staff` with the user permissions |

## Out of scope

- HRMS synchronisation and bulk creation (PRD §1).
- Administrator password reset (Django's `AdminPasswordChangeForm` on the
  employee page).
- Generated, emailed passwords; forced first-login change and expiry
  (`password_change_required`, `POST /users/me/password/`).
- Email login (`REG-34`): an email backend, `POST /sessions/` by `email`, a
  case-insensitive unique email, a nullable mobile number for employees, and a
  login throttle.
- Username login: a `username` field for employees only, unique without case,
  plus a username backend and a throttle. `POST /sessions/` takes exactly one
  of `mobile_number` or `username`. The mobile number becomes optional for
  employees, so the readers of `user.mobile_number` outside `apps.users` must
  allow for none. Renaming a username or mobile number in admin keeps existing
  sessions, since the session hash comes from the password.
- Lockout after repeated failures (PRD §12).

## Affected files

- `src/apps/users/models.py` (`is_employee`, constraint, `clean()`, `Employee`
  proxy), `migrations/0002_employee_accounts.py`, `services/managers.py`
  (`create_employee`), `admin.py` (Employee admin, convert action, assignment
  pickers), `views.py` and `serializers.py` (`is_employee`),
  `services/permissions.py` (terms gate, step 2)
- `src/apps/organizations/models.py`, `services.py`, `selectors.py`,
  `checks.py` (`court_access_problem`, employee-only selectors, `W002`)
- Tests: `src/apps/users/tests/test_employees.py`; the court-access factories
  in `organizations`, `scrutiny` and `orders` create or mark employees
- `spec/0029-court-roles.md` (#3.2 and `O-1` point here)

## Related specs

- [`0005`](0005-registration-and-login.md) — citizen registration and login;
  employees use its login and are refused by its registration paths.
- [`0029`](0029-court-roles.md) — what an employee may do; `O-1` settled here.
- [`0037`](0037-integration-testing.md) — the end-to-end employee flow.
- [`0040`](0040-access-control.md) — access rules; the court-collection gate
  (#2) is defined in this app.
- [`0010`](0010-simple-requests-flow.md) — RQ-2 removed the request module's
  `is_staff` bypass (Context).
- [`0023`](0023-hearings.md), [`0024`](0024-scrutiny.md) — apply the
  court-collection gate to their collections.
