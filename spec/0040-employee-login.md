# 0040 — Employee Accounts and Login (`apps.users`)

## Status

Proposed

Builds on `main` at `3ae6516`: spec 0005 (registration and login) and spec 0029
(court actions, roles and assignments) are merged. Settles 0029's open question
`O-1` (#6).

## References

- PRDs (`prds` branch): `account-creation.md` v19.3 (§1, §3, §6, §6.1, §10
  entries of 2026-09-03 and 2026-09-09, §12; `REG-30`–`REG-38`, `REG-40`–`REG-44`),
  `court-roles.md` v10.16 (`RLE-02a`–`RLE-03`, `RLE-06`)
- Specs: [`0000`](0000-api-coding-spec.md) §9, [`0005`](0005-registration-and-login.md)
  §2, §4.1, §4.4, §4.5, [`0029`](0029-court-roles.md) #3.2, #9.1, #9.2, `O-1`

> **Scope note.** This spec owns **how a court employee gets an account and
> logs in**, in its first, minimal form: an administrator creates the account in
> Django admin with a password, and the employee logs in with **mobile number and
> password** through the existing login. What an employee may do once logged in
> (courtroom lists, roles, actions, `GET /court-roles/me/`) is spec 0029 and is
> not changed here, except that court access now requires an employee account
> (#6). Email login, a generated and emailed password, and a forced first-login
> change are deferred (#Later).

## Context

The PRD splits accounts in two. Citizens (litigant, PoA holder, advocate,
clerk, accused) register themselves by mobile number and OTP (`account-creation.md`
§3–§5); that is spec 0005. **Employees** do not register: the account is created
"via HRMS or backend" (`REG-30`), the owner accepts backend-only with no UI (§6,
decision of 2026-09-03), and employees "follow a different login path" (§3):

| ID | Requirement (PRD) | This spec |
| --- | --- | --- |
| `REG-30` | Account created via HRMS or backend; no user-facing registration flow | Met: created in admin (#3) |
| `REG-31` | Roles assigned during creation, per courtroom; establishment roles | Met by 0029's admin |
| `REG-32` | System generates an initial password | **Deferred**: the administrator sets it (#3) |
| `REG-33` | Credentials emailed to the user | **Deferred**: handed over by the administrator |
| `REG-34` `[CURRENT]` | Employee login is password-only, no mobile number requirement | **Not followed for now**: mobile number + password (#4) |
| `REG-35` | Each account carries assigned courtrooms and establishment roles | Met by 0029 |
| `REG-36`, `REG-37` | Employee selects, and can switch, the courtroom to work in | Client-held (#7) |
| `REG-38` | Courtroom and role changes are backend/admin only | Met by 0029's admin |
| `REG-40`–`REG-44` | Password policy | Applied to the password the administrator sets (#3) |

`REG-34` is marked `[CURRENT]`: it describes today's system and is "not
automatically a requirement" (PRD, *Sources and precedence*). Keeping the mobile
number as the employee's login identifier reuses the login, account table and
admin that exist, and leaves nothing to undo when email login is added (#Later).

**What exists today** (`main`):

- `User` is identified by `mobile_number` (`USERNAME_FIELD`, required, unique).
  `POST /sessions/` takes `mobile_number` plus an OTP or a password, tried
  against `ModelBackend` and `OTPBackend` (0005 §4.1).
- The User admin (`apps/users/admin.py`) lists every account and shows the
  courtroom and role inlines of 0029 read-only; assignments are made on their
  own admin pages. It shows `password` read-only, so an administrator cannot
  give an account a password.
- Nothing marks an employee. A citizen (`User.role` set) is refused court
  access, but an account that never finished registration cannot be told apart
  from an employee (0029 #3.2, `O-1`).
- `is_staff` is not a marker for employees. It lets an account into Django admin,
  and `apps.dristi_requests` treats it as "may see every request and its
  documents" (`services.can_access_request`, the viewset queryset). Court
  employees must not have it.

## Goals

- Mark employee accounts, so court access and the citizen flows can tell them
  from citizens (closes 0029 `O-1`).
- Let an administrator, logged in to Django admin, create an employee account
  with a password, and reset that password.
- Let the employee log in with mobile number and password through the existing
  `POST /sessions/`.
- Keep employees out of the citizen registration flow and the terms gate.
- Make court access require an employee account.

## Non-goals

- **HRMS integration** (`REG-30`). `create_employee` (#2) is the seam a future
  sync calls.
- **Email login, generated and emailed passwords, forced first-login change**
  (`REG-32`, `REG-33`, `REG-34`): #Later.
- **Server-side "current courtroom"** (`REG-36`, `REG-37`): the client holds it (#7).
- Roles, actions and assignments themselves (0029).
- Account deactivation (PRD §12): an administrator unticks `is_active`, as today.

## The flow

```
Administrator (is_staff, Django admin)            Employee (no admin access)
──────────────────────────────────────            ──────────────────────────
1. Logs in to /admin/ (mobile + password)
2. Employees › Add: mobile number, name,
   email (optional), password + confirmation
3. Assigns courtrooms and roles on the 0029
   admin pages (shown on the employee's page)
4. Hands the mobile number and password to   ──▶ 5. POST /sessions/
   the employee                                      { mobile_number, password }
                                                  6. Reads GET /court-roles/me/,
                                                     picks a courtroom, works
7. Later: untick is_active on the
   employee's page to remove access
```

Only the administrator has `is_staff`. An employee account is created with
`is_staff=False` and cannot open Django admin.

## Proposed changes

### 1. Marking an employee account

```python
class User(AbstractBaseUser, PermissionsMixin, BaseModel):
    ...
    is_employee = models.BooleanField(default=False, editable=False)
```

* One new column; `mobile_number`, `email` and `USERNAME_FIELD` are unchanged.
* `is_employee` is set only by `create_employee` (#2) and the rollout action
  (#8), never from a request body or an editable admin field, and never cleared.
* Database constraint `users_user_employee_is_not_citizen`:
  `NOT is_employee OR (role IS NULL AND registration_status = 'COMPLETE')`.
  An employee is never also a citizen user type and never sees the citizen
  wizard, on every write path.
* `GET /users/me/` and the `POST /sessions/` response add `is_employee`, so the
  client knows to read `GET /court-roles/me/` and show the courtroom choice (#7).

### 2. Creating an employee account (`REG-30`)

```python
# apps/users/services/managers.py
class UserManager(BaseUserManager):
    def create_employee(self, mobile_number, password, *, name, email=None): ...
```

In one transaction it creates the account with `is_employee=True`,
`registration_status=COMPLETE`, `role=None`, `is_staff=False`,
`is_superuser=False`, and the password hashed (`set_password`). The password is
checked against `AUTH_PASSWORD_VALIDATORS` (`REG-40`–`REG-44`) by the admin form
before this is called (#3).

Roles and courtrooms are then assigned on 0029's admin pages (`REG-31`,
`REG-35`, `REG-38`); this spec adds nothing to them.

### 3. Admin

The existing User table and `UserAdmin` are reused; no new table.

* **Employees**: a proxy model `Employee` of `User`, with its own admin entry,
  so employees and citizens are listed apart. Its queryset is
  `is_employee=True`.
  * **Add form**: mobile number, name, email (optional), password and
    confirmation. A subclass of Django's `BaseUserCreationForm` on `Employee`:
    the two passwords must match and pass the password validators. Saving calls
    `create_employee`; the success message points to the courtroom and role
    admin pages.
  * **Change page**: name, mobile number, email and `is_active`; the 0029
    courtroom and role inlines and court access summary, as on the User admin;
    `is_employee` read-only. The password is not shown or changed there:
    resetting a forgotten password is #Later.
  * `is_staff` and `is_superuser` are not on the employee forms.
* **Users** (citizens): `is_employee` in the list and filter, read-only, and
  the "Convert to employee account" action (#8).
* Django admin itself logs in by `USERNAME_FIELD` (mobile + password) as today.
  The administrator's account is a `createsuperuser` account or one given
  `is_staff` and the user permissions; it does not need to be an employee's.

### 4. Login (`POST /sessions/`, unchanged)

`POST /sessions/ { "mobile_number": "…", "password": "…" }` already logs an
employee in through `ModelBackend`. No change to the endpoint, the serializer or
`AUTHENTICATION_BACKENDS`; the response gains `is_employee` (#1).

**OTP stays open to employees.** `OTPBackend` and the OTP password reset
(`/auth/otp/request/`, `/auth/password-reset/`, 0005 §4.5) are keyed by mobile
number and work for an employee as for a citizen, so an employee who forgets
the password can reset it by OTP until #Later. Whether to keep it is `Q-2`.

### 5. Citizen flows and gates

An employee account is created `COMPLETE` with no `role`, so the citizen
registration paths already refuse it, with no new code:

| Entry point | Employee account |
| --- | --- |
| `POST /users/` (create account by OTP) | `409 E01002`, as for any complete account |
| `POST /litigants/`, `/power-of-attorneys/`, `/advocates/`, `/clerks/` | `409 E01004`, as for any complete account |

The constraint in #1 keeps it that way: an employee cannot be edited back to
`PENDING_PROFILE` or given a citizen `role`.

**Terms gate.** Employees do not accept the citizen terms and conditions (the
PRD asks it of self-registering users only, `REG-06`). `HasAcceptedCurrentTerms`
passes for `is_employee`, and `next_step()` returns no `"terms"` for them;
otherwise every court endpoint would answer an employee with the terms error.

### 6. Court access requires an employee account (0029 `O-1`)

0029 #3.2 refuses court access to a citizen (`User.role` set) and notes that an
unfinished registration "is not caught". With `is_employee` the rule becomes
positive:

* `citizen_problem(user)` in `apps.organizations.models` is replaced by
  `court_access_problem(user)`: anything but an active employee account cannot
  hold a `CourtroomAssignment` or a `RoleAssignment`. Model `clean()` refuses
  it, so admin and seeders do too.
* The selectors (`grants_of`, `can`, `courtrooms_of`, `staff_of_courtroom`,
  `action_holders`, `court_access_summary`) count only active employee
  accounts: an assignment left on any other account grants nothing.
* `organizations.W002` (an account that registered as a citizen after being
  given court access) widens to "an active assignment held by an account that
  is not an employee's", and lists them. It is the rollout check of #8.
* **The user picker offers employees only.** The "User" field on the
  Courtroom assignment and Role assignment admin pages is an autocomplete
  served by `UserAdmin`, and today searches every account (litigants,
  advocates, unfinished registrations, the superuser). `UserAdmin.get_search_results`
  narrows it to active employees when the request comes from those two fields
  (`model_name` / `field_name` `courtroomassignment` / `user` and
  `roleassignment` / `user`); every other user search is unchanged. This is a
  convenience only: `court_access_problem` above still refuses a non-employee
  on save.

### 7. Choosing and switching courtroom (`REG-36`, `REG-37`)

**The client holds the current courtroom; the server keeps no state for it.**

* After login the client reads `GET /court-roles/me/` (0029 #9.2). With more
  than one listed courtroom it shows the choice; with one or none it skips it.
* Switching is a client action with no call.
* Every check already runs against the court of the thing acted on (0029 #7),
  and establishment roles apply whichever courtroom is chosen (`RLE-02c`). A
  list that is per courtroom takes the courtroom as a query parameter and is
  checked against it.

### 8. Rollout of existing staff accounts

Court access may already be assigned in admin to accounts that are not
marked (`data/seed` seeds no accounts or assignments). No data migration
(`AGENTS.md`); instead, right after deploying:

1. `manage.py check --database` (also run by `migrate`): `organizations.W002`
   lists every active assignment held by an account that is not an employee's.
   Until converted, those accounts have no court access.
2. In the User admin, the action **"Convert to employee account"** marks each
   one: it skips an account with `role` set (a citizen) and sets `is_employee`
   and `registration_status=COMPLETE`. An account with no usable password logs
   in by OTP, or resets its password by OTP (#4).
3. `W002` is clear.

### 9. Implementation steps

| Step | Contents | Depends on |
| --- | --- | --- |
| 1 | `is_employee`, constraint and migration (#1); `create_employee` (#2); Employee admin and convert action (#3, #8); `is_employee` in responses; court access for employees only: `clean()`, services, selectors, `W002`, assignment pickers (#6) | — |
| 2 | Terms gate passes employees (#5) | 1 |

No new error codes and no new settings.

### 10. Testing

* **Model**: the constraint refuses an employee with a `role` or not
  `COMPLETE`; `is_employee` is not settable through the User admin form.
* **Admin**: adding an employee creates the account with the fields of #2 and a
  hashed password; mismatched or weak passwords, a taken mobile number and an
  email taken in another case are refused on the form; the change page shows no
  password; `is_staff` cannot be set from the employee forms; making an employee
  a citizen from the User admin is a form error, not a 500; the convert action
  skips a citizen.
* **Login**: an employee logs in by mobile number and password, and by OTP;
  the response carries `is_employee`; an inactive employee gets `401 E01003`.
* **Citizen paths** (#5): `POST /users/` and each registration endpoint refuse
  an employee with `E01002` / `E01004`.
* **Terms gate**: an employee without accepted terms reaches a court endpoint;
  `next` is not `"terms"`.
* **Court access** (#6): a non-employee cannot be given an assignment; the
  assignment pickers list only active employees, other user searches all users;
  selectors ignore one held by a non-employee; `organizations.W002` reports it.
* Integration (spec 0037): create an employee in admin → assign a courtroom and
  role → log in by mobile + password → `GET /court-roles/me/` lists them.

## Design decisions

- **Same `User` table, a proxy for the admin.** `AUTH_USER_MODEL` is one model;
  sessions, `request.user`, every foreign key (assignments, audit fields,
  history, scrutiny, orders) and the login already point at it. A separate
  employee table with its own credentials would mean a second login system.
  Employee-only data (an HRMS id, a designation) can go later in an
  `EmployeeProfile` one-to-one with `User`, as citizens have profiles (0005).
- **`is_employee`, not `is_staff`.** `is_staff` opens Django admin and, in
  `apps.dristi_requests`, every request and its documents. The administrator
  needs it; court employees must not have it.
- **A boolean, not a user-type enum.** `User.role` already is the citizen user
  type (0029 #3.2) and stays so; one flag answers "is this an employee's
  account?" without overlapping it.
- **Mobile number as the employee's login, for now.** It reuses `ModelBackend`,
  `POST /sessions/` and `USERNAME_FIELD` unchanged. Adding email login later is
  an addition (a backend and a second identifier), not a change to this one.
- **Administrator-set password, for now.** The administrator knows the
  password they hand over, and nothing makes the employee change it. Accepted
  for the first release; #Later removes it.
- **Client-held current courtroom.** Server state would duplicate what every
  check already derives from the resource.

## Open questions

| # | Question | Proposed | Blocks |
| --- | --- | --- | --- |
| Q-1 | Does every employee have a mobile number of their own? | Assumed yes for now; email login (#Later) covers those who do not | #2 |
| Q-2 | Should employees use OTP login and OTP password reset? | Yes for now: it is their only recovery until #Later | #4 |
| Q-3 | Can an employee also be a litigant or accused in a case? One account per mobile number means the employee's number cannot also register as a citizen | Separate citizen account on a different number; confirm | #5 |
| Q-4 | Who is the administrator in each deployment, and how is that account created? | `createsuperuser` per environment, or an `is_staff` account with the user permissions | #3 |

## Later

Each is an addition on top of this spec; nothing here is undone.

- **Email login** (`REG-34`): `EmailPasswordBackend`, `POST /sessions/` by
  `email`, case-insensitive unique email, nullable mobile for employees, a login
  throttle, and an identifier-choice error.
- **Username login** (an alternative to email login): employees log in with a
  username the administrator chooses instead of their mobile number.
  `USERNAME_FIELD` stays `mobile_number`, so citizens, Django admin login and
  `createsuperuser` are unchanged. The changes:

  | Area | Change |
  | --- | --- |
  | Model | `username = CharField(max_length=64, null=True, blank=True)`, set only for employees; `UniqueConstraint(Lower("username"))`; constraint `NOT is_employee OR username IS NOT NULL`; a validator for allowed characters (letters, digits, `.`, `_`, `-`) |
  | Mobile number | Optional for employees: nullable, with constraint `is_employee OR mobile_number IS NOT NULL`. `__str__` falls back to the username; the readers of `user.mobile_number` outside `apps.users` (`cases.selectors`, `cases.serializers`, `parties.services`, `dristi_requests.conditions`, `organizations.admin`) must allow for none |
  | Backend | `UsernamePasswordBackend`: case-insensitive lookup, employees and active accounts only, a dummy hash on an unknown username so timing does not reveal it |
  | `POST /sessions/` | Body carries exactly one of `mobile_number` or `username`; `otp` only with `mobile_number`; anything else is a new `400` identifier-choice error. Every failure is `401 E01003` |
  | Throttle | Login attempts limited per identifier and per IP (`SESSION_LOGIN_THROTTLE_RATE`), as usernames are guessable |
  | Admin | `username` on the Employee add form and change page; mobile number optional there |
  | Rollout | Existing employees are given a username in admin; a check lists employees without one. Mobile + password keeps working for them until it is switched off |
  | Recovery | An employee without a mobile number has no OTP reset; administrator-side reset (#Later) is then needed |

  Renaming an employee's username or mobile number in admin needs nothing
  more: the session hash is derived from the password, so existing sessions
  stay valid, and the next login uses the new identifier.
- **Generated, emailed password** (`REG-32`, `REG-33`): `issue_password`, an
  email template, and redaction of the password from `MessageLog.context`.
- **Administrator password reset**: a "Set password" page on the employee's
  admin page (Django's `AdminPasswordChangeForm`).
- **First-login change and expiry**: `password_change_required`,
  `initial_password_expires_at`, `POST /users/me/password/` and a
  `HasNoPendingPasswordChange` gate.
- Refusing employees on the OTP paths, if `Q-2` is answered no.
- `EmployeeProfile` when HRMS sync arrives.

## Out of scope

- HRMS synchronisation (`REG-30`) and bulk creation tooling (PRD §1).
- Lockout after repeated failures (PRD §12).

## Affected files

| File | Change |
| --- | --- |
| `src/apps/users/models.py` | `is_employee`, constraint; `Employee` proxy |
| `src/apps/users/migrations/00xx_employee_accounts.py` | schema only |
| `src/apps/users/services/managers.py` | `create_employee` |
| `src/apps/users/services/permissions.py` | terms gate and `next_step()` pass employees |
| `src/apps/users/serializers.py` | `is_employee` in the session and `GET /users/me/` responses |
| `src/apps/users/admin.py` | Employee admin, add and change forms, convert action, `is_employee` read-only; `get_search_results` narrows the assignment pickers |
| `src/apps/users/views.py` | `is_employee` in the session response |
| `src/apps/organizations/models.py`, `selectors.py`, `checks.py` | `court_access_problem`, selectors count employees only, `W002` widened |
| `spec/0029-court-roles.md` | `O-1` closed, #3.2 updated |

## Related specs

- [`0005`](0005-registration-and-login.md) — citizen registration and login; employees use its login unchanged and are refused by its registration paths.
- [`0029`](0029-court-roles.md) — what an employee may do; its `O-1` is settled here (#6).
- [`0037`](0037-integration-testing.md) — the end-to-end employee flow in #10.
