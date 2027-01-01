# Account Creation

**Status:** v19.6 — 2026-12-31; moving an account to a new mobile number is an enhancement. What changed in each version is in the [change log](#change-log) at the end.
**Date:** 2026-09-17
**Audience:** developers and agents building the registration module

## Sources and precedence

| Precedence | Source | Provides |
| --- | --- | --- |
| 1 | `Account Creation.pdf` | User types, flows, requirements, context |
| 2 — interaction reference | Dristi app prototype: `Pucar-Dristi-2.0`, `apps/dristi-app`, routes `/join`, `/welcome` | Screen behaviour: sign-in, registration, accused onboarding |
| 3 — cross-reference | `efiling.md` §18 | Account creation at signing (implicit creation path) |
| — | Owner decisions, 2026-09-03 | Recorded inline as **[OWNER]**; log in the [change log](#change-log) |
| — | Owner decisions, 2026-09-07 | Entry flow, password reminder; log in the [change log](#change-log) |

Conflicts: the PDF wins over the prototype; owner decisions win over everything.
Marks: `[DERIVED]` inferred, confirm before building · `[GAP]` not specified, blocks
the item · `[CURRENT]` today's behaviour, not automatically a requirement · `[PROTO]`
prototype-only, an interaction reference.

Requirement IDs: `REG-nn` — use in tickets, commits, test names.

---

# 1. Scope

Account creation for all user types: litigants, PoA holders, advocates, clerks, court
staff (what each can do is set by roles, [`court-roles.md`](court-roles.md)), and accused persons arriving via
summons. Covers the entry flow (authenticate first, then route to login or
registration), the registration flow, the advocate/clerk approval workflow, credentials
setup and the password reminder lifecycle, accused onboarding, and password policy.

Out: ongoing session management; password reset via forgot-password flow and account
recovery (the Set Password / Reset Password options in account settings are covered by
`REG-61`); role-based access within the application (see e-filing handover §3); bulk
account creation tooling; Bar Council database synchronisation mechanics;
post-registration profile management; OTP rate limiting and other OTP delivery/security
parameters (not the owner's call — belongs with whoever owns SMS/OTP infrastructure).

---

# 2. User types and registration paths

| User type | Self-registers | Needs approval | Identity verified by |
| --- | --- | --- | --- |
| Litigant | Yes | No | Mobile OTP |
| PoA Holder | Yes | No | Mobile OTP |
| Advocate | Yes | Yes — account approver | Bar ID + photo of Bar ID |
| Clerk | Yes | **Set per state** (§5.4, `REG-25`): with approval by an account approver (default), or without approval | With approval: clerk registration number + photo of clerk ID card. Without approval: mobile OTP |
| Employee | No — created by admin | N/A | HRMS / backend |
| Accused (via summons) | Yes | No | Mobile OTP |

**[OWNER]** PoA Holder is presented as a **separate option** during role selection, but
the registration process and the resulting account are **identical to a litigant's**.
The distinction is presentational only — the system does not create a different kind of
account.

---

# 3. Entry flow — authenticate first, then route

**[OWNER]** The system authenticates before revealing whether an account exists.

| Step | ID | What happens |
| --- | --- | --- |
| 1 | | User enters their mobile number |
| 2 | `REG-55` | System sends an OTP — the **default** authentication method, not password |
| 3 | `REG-55`, `REG-56` | User verifies the OTP, or enters a password instead if they choose. The password option is **always offered**, regardless of whether this number has one set — choosing it never reveals account existence on its own; entering a password for a number with none set simply fails like any other wrong verification |
| 4a | `REG-57` | Verification succeeds, account exists → **logged in** directly |
| 4b | `REG-57` | Verification succeeds, no account → taken to the **registration flow** for their selected role |
| 4c | `REG-56` | Verification fails → generic error; no indication of whether an account exists |

This applies to all self-registering user types (litigant, PoA holder, advocate, clerk,
accused). Employee accounts are backend-created and follow a different login path (§6).

---

# 4. Litigant / PoA Holder registration

**[OWNER]** A simplified flow: verify the phone number, collect the name, done.
Address, ID proof, and other personal details are collected later in downstream flows
(case filing, bail applications) where they are needed and can be verified against
documents.

| ID | Step | Required | Notes |
| --- | --- | --- | --- |
| `REG-01` | Enter mobile number | Yes | Primary key for the account · **completed in the entry flow (§3)** |
| `REG-02` | Verify OTP | Yes | Proves access to the number · **completed in the entry flow (§3)** |
| `REG-03` | Name | Yes | **[OWNER]** collected during registration |
| `REG-04` | Add email | Optional | For case updates and as an alternative login method |
| `REG-05` | Create password | Optional | Can be **skipped** — see password reminder below |
| `REG-06` | Accept terms and conditions | Yes | **[OWNER]** required before account creation |

`REG-07` — the mobile number is the **primary key** for an account. No assumption is
made that the user has sole access to the number or that it is registered in their name.

`REG-08` — no approval or verification needed beyond OTP. Account is usable immediately.

`REG-09` `[DERIVED]` — the registration flow should **prompt** (not require) the user
to set a password and add an email, as fallbacks to SMS OTP. If the user skips password
setup, the reminder lifecycle below applies.

### Password setup — skip and reminder

**[OWNER]** Password setup during registration is offered but can be skipped entirely.

| ID | Requirement |
| --- | --- |
| `REG-58` | If the user skips password setup, the **next time they log in** a pop-up appears with three options: **Set a password** · **Remind me later** · **Don't remind me again**. |
| `REG-59` | **Remind me later** — the pop-up appears again on the next login. Repeats until the user sets a password or selects "Don't remind me again". |
| `REG-60` | **Don't remind me again** — no further pop-ups. |
| `REG-61` | Regardless of the user's reminder preference, **Set Password** and **Reset Password** are always available from **account settings**. |

This applies to all self-registering user types, not only litigants.

### Implicit account creation at signing

From the e-filing handover §18 (`[OWNER]`): account creation for **new complainants**
happens at signing — in digital signing mode, the party logs in with the phone number entered
for them (creating the account if it doesn't exist); in upload mode, per-party OTP
verification creates it. This is the path by which complainants who are not the filer
get accounts. **The registration module must support this implicit creation path** — a
verified phone number is sufficient.

| ID | Requirement |
| --- | --- |
| `REG-62` | **[OWNER]** — the first time the person behind an implicitly-created account logs in themselves (not the other party whose action created it), they are taken through the **registration flow**, not straight into the account — so they can set a password if they want, and accept the terms and conditions (`REG-05`, `REG-06`). |
| `REG-63` | **[OWNER]** — until that registration flow is completed, the account is **not complete**. |

This is the same registration flow as ordinary self-registration (§4) — an implicitly
created account is not a separate, lighter kind of account, only one that started from
a verified phone number instead of the person's own first login.

---

# 5. Advocate & Clerk registration

Two phases: the user submits their details, then an **account approver**
([`court-roles.md`](court-roles.md)) approves. A clerk
follows this flow unless the state sets clerks to register without approval (§5.4).

## 5.1 Submission

| ID | Step / Field | Required | Advocate | Clerk | Notes |
| --- | --- | --- | --- | --- | --- |
| `REG-10` | Enter mobile number | Yes | ✓ | ✓ | Primary key · **completed in the entry flow (§3)** |
| `REG-11` | Verify OTP | Yes | ✓ | ✓ | **Completed in the entry flow (§3)** |
| `REG-12` | Full Name | Yes | ✓ | ✓ | |
| `REG-13` | Bar Registration ID | Yes | ✓ | — | **[OWNER]** not looked up against any database; the account approver verifies it against the Bar ID card photo (`REG-14`) |
| `REG-13a` | Clerk Registration Number | Yes | — | ✓ | **[OWNER]** clerks use their own identifier |
| `REG-14` | Photo of Bar ID card | Yes | ✓ | — | Uploaded; the account approver uses it to verify |
| `REG-14a` | Photo of Clerk ID card | Yes | — | ✓ | **[OWNER]** |
| `REG-15` | Add email | Optional | ✓ | ✓ | |
| `REG-16` | Create password | Optional | ✓ | ✓ | Can be **skipped** — password reminder (§4) applies |
| `REG-16a` | Accept terms and conditions | Yes | ✓ | ✓ | **[OWNER]** |

**[OWNER]** Address and ID proof are **not collected** during registration.

## 5.2 Bar Council database — pre-fill and conflicts

`REG-17` `[CURRENT]` — advocate accounts are **auto-created from the backend** using
the Bar Council database. Accounts are only created when a mobile number exists in the
database.

`REG-18` **[OWNER]** — the **first time** an advocate logs in after their account was
auto-created from the backend, take them through the registration flow again with their
details **pre-filled**. If they edit anything, the updated request goes to an account
approver for verification (same approval flow as a fresh registration).

`REG-19` **[OWNER]** — when an advocate self-registers and the Bar ID is **already in
the system** with a different mobile number, what happens depends on whether that number
has been **verified** — confirmed by OTP, because someone registered with it through the
app or logged in with it on a backend-created account (`REG-18`):

- **Verified** — block the registration. Show an error message telling them the Bar ID is
  already registered and to **contact the help desk**, with the help desk contact details.
- **Not verified** — the account was created from the backend (`REG-17`) and no one has
  ever logged in with that number. The Bar Council database may simply hold the wrong
  number, so do not block: the registration goes ahead with the number the advocate has
  just verified, through the same approval flow as any registration (§5.3). What happens
  to the backend-created account is `Q-2`.

`REG-20` — the case where a Bar ID exists with **no mobile number** does not arise —
backend auto-creation only happens when a mobile number is present (`REG-17`).

## 5.3 Approval lifecycle

| State | Action | Next state |
| --- | --- | --- |
| — | Submit registration | Pending Approval |
| Pending Approval | Account approver approves | Approved — full access |
| Pending Approval | Account approver rejects | Rejected |
| Rejected | User edits details and resubmits | Pending Approval |

`REG-21` — rejections happen when details are incorrect (e.g. Bar ID doesn't match the
photo).

`REG-22` **[OWNER]** — the account approver provides a **free-text rejection reason**.

`REG-23` `[DERIVED]` — rejection–resubmission may repeat without limit.

`REG-23a` — each submission and resubmission raises an **Approve registration** pending
task for the Account approver role, closed when the registration is approved or rejected.
Its attributes are in the Court Side pending-tasks view (§9). It goes to **every** Account
approver at the court establishment, and any of them can act on it
([`court-roles.md`](court-roles.md) `RLE-05`).

`REG-23b` — the **Account approver** role is held **per court establishment**, not per
courtroom ([`court-roles.md`](court-roles.md) `RLE-02c`). Working in, or switching to, a
courtroom does not change whether a person can approve registrations. Each state
deployment has one court establishment in this version (`RLE-00`); placing a registration
at one of several establishments, and splitting registrations among approvers, are not
part of this version.

`REG-24` **[OWNER]** — while **Pending Approval**, the user has **no access** from
their advocate/clerk account. If they also have a litigant account (same phone number),
they can switch to it and deal with any cases they have as a litigant.

## 5.4 Clerk registration — state setting

| ID | Requirement |
| --- | --- |
| `REG-25` | **`clerkApproval`**, set per state deployment: **`required`** (default) or **`notRequired`**. It decides only how a clerk registers. |
| `REG-26` | **`required` — with approval:** the clerk registers through §5 — clerk registration number (`REG-13a`), photo of the clerk ID card (`REG-14a`), and approval by an account approver (§5.3) before the account can be used. |
| `REG-27` | **`notRequired` — without approval:** the clerk registers through the litigant steps of §4 — mobile number and OTP, name, optional email and password, terms and conditions (`REG-01`–`REG-06`). No clerk registration number or ID card photo is collected, there is no approval, and the account is usable immediately (`REG-08`). |
| `REG-28` | Under either setting the result is a **clerk account**: the clerk is offered the same role at sign-in, and what a clerk can do once in — and the clerk-to-advocate mapping that work depends on — is the same. |

---

# 6. Employee accounts

No self-registration. **[OWNER]** Backend-only is acceptable; no UI needed.

| ID | Requirement | Notes |
| --- | --- | --- |
| `REG-30` | Account created via HRMS or backend | No user-facing registration flow |
| `REG-31` | **Roles** assigned during creation, **per courtroom** | One or more roles from [`court-roles.md`](court-roles.md) for each courtroom on the account's list (`REG-35`); they may differ by courtroom (`RLE-02a`), and are changed afterwards the same way (`RLE-03`). The Account approver, Scrutiny officer and Case registerer roles are assigned for the court establishment, not per courtroom (`RLE-02c`, `REG-23b`) |
| `REG-32` | System generates an initial password | |
| `REG-33` | Credentials emailed to the user | User logs in with the emailed password |

`REG-34` `[CURRENT]` — employee login is **password-only**, no mobile number
requirement.

## 6.1 Courtroom mapping and login

Every court employee who works in a courtroom is **mapped to one or more courtrooms**; roles held at the court establishment need no courtroom (`RLE-02c`). Formally, each person
works in one courtroom. In practice this doesn't always hold — one person may need to cover more than one courtroom
— so the design accommodates it:

**Design:** rather than creating separate accounts for each courtroom a person works in,
every employee has **one account** with a list of assigned courtrooms. After login, they
select which courtroom they are working in. This means:

- A person who drafts orders for 2 courtrooms has one account with 2 courtrooms in
  their list, each carrying the **Order drafter** role ([`court-roles.md`](court-roles.md)). They pick one after login and
  see that courtroom's cases. They can switch without logging out.
- A person who scrutinises filings for every courtroom holds the **Scrutiny officer** role
  once, at the court establishment (`RLE-02c`), not once per courtroom.
- A person who is later asked to cover a second courtroom just gets that courtroom added
  to their list, with the roles they hold there — no new account, no architecture change.
- A person in a single courtroom has a list of one — the selector is still there but
  there is only one option.

| ID | Requirement | Notes |
| --- | --- | --- |
| `REG-35` | Each employee account carries a list of **assigned courtrooms**, and any roles it holds at the **court establishment** (`RLE-02c`) | Set during backend creation. The list may be empty for someone who holds only establishment roles |
| `REG-36` | After login, the employee selects which courtroom to work in from their assigned list. The roles they hold in that courtroom apply, together with their establishment roles, which apply whichever courtroom is selected | If the employee is mapped to one courtroom or none, this selection is not needed |
| `REG-37` | The employee can **switch courtrooms** without logging out | |
| `REG-38` | Adding or removing a courtroom from an employee's list, or changing the roles they hold in one or at the establishment, is a backend/admin operation | No self-service |

---

# 7. Accused onboarding

**[OWNER]** Part of this module. The account creation process for an accused arriving
via a summons is the **same** as for a litigant (phone + OTP + name + terms, §4).

The onboarding journey itself — case papers, choices (settle vs contest), hearing date,
where to get help, joining the case — is specified separately in
`join-a-case.md` §2c. It wraps around the same registration steps covered here.

---

# 8. Password policy

**[OWNER]**:

| ID | Rule |
| --- | --- |
| `REG-40` | Minimum **8 characters** |
| `REG-41` | Must not be the user's exact **mobile number** |
| `REG-42` | Must not be the user's exact **name** |
| `REG-43` | Must not be the user's exact **email address** |
| `REG-44` | Checked against a **blacklist of common passwords** |

No other complexity requirements (no mandatory uppercase/special characters).

---

# 9. Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`account-creation` there appears here automatically. A section showing nothing
means nothing is tagged for it yet. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Account Creation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("account-creation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=account-creation -->

*Copy of the rows tagged `account-creation` in the master Pending tasks (Court Side) table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Task name | Due | Created when | Closed when | Users | Link to workflow | Visibility |
| --- | --- | --- | --- | --- | --- | --- |
| Approve registration | +0 days | An advocate submits a registration, a clerk submits one under clerkApproval: required, or either resubmits after a rejection. | The registration is approved, or rejected with a reason (`REG-22`). | Account approver. Which approvers receive it is open (account creation handover Q-3). | Open the registration with its Bar ID or clerk ID card photo. | Only Users |

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Account Creation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("account-creation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=account-creation -->

*No rows tagged `account-creation` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Account Creation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("account-creation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=account-creation -->

*Copy of the rows tagged `account-creation` in the master Notifications table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Trigger | Recipients | Content | Live | Channels | States |
| --- | --- | --- | --- | --- | --- |
| Registration | User trying to register | `Use OTP {#otp} to register your account. Do not share this OTP with anyone. - {#courtsignature}` | Yes | SMS | P&H, Gujarat |
| Login | User trying to log in | `Use OTP {#otp} to log in to your account. Do not share this OTP with anyone. - {#courtsignature}` | Yes | Email, SMS | P&H, Gujarat |
| Account registration request rejected. | The user whose account was rejected | `Your account registration request has been rejected. Login to {#link} to view the reason and resubmit - {#courtsignature}` | Yes | SMS, Email | P&H, Gujarat |
| Account registration request approved. | The user whose account was approved | `Your account registration request has been approved. Login to {#link} to start using your account - {#courtsignature}` | Yes | SMS, Email | P&H, Gujarat |
| A court staff account is created | The court staff member whose account was created | `Your {#OnCourts/SARAS} account has been created. Log in at {#link} with username {#username} and password {#password}. - {#courtsignature}` | Yes | Email | P&H, Gujarat |
| A user asks to reset their password | The user resetting their password | `Use OTP {#otp} to reset your password. Do not share this OTP with anyone. - {#courtsignature}` | Yes | SMS | P&H, Gujarat |

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — Account Creation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("account-creation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=account-creation -->

*No rows tagged `account-creation` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

---

---

# 10. Open questions — `Q`

| # | Question | Blocks |
| --- | --- | --- |
| Q-1 | **Help desk contact details** — what phone number / email / URL should the "contact help desk" error message display when a Bar ID conflict is found? | `REG-19`, §5.2 |
| Q-2 | **Unverified backend-created account** — when a registration goes ahead over one with the same Bar ID (`REG-19`), what happens to that account: replaced by the new one on approval, or merged into it? | `REG-19`, `REG-17` |
| Q-4 | **Advocate ID card and address** — advocates are not asked for an ID card or address (§5.1). Kerala used to collect them until the High Court said it was not necessary, but they may be needed to send summons to an advocate. (a) Should we collect them? (b) Does the court database that advocate accounts are imported from (`REG-17`) hold them? If it does not and we collect them, every imported advocate has to supply them on first login, and each of those becomes a registration request an account approver must verify and approve (`REG-18`) — a large backlog at launch. | §5.1, `REG-17`, `REG-18` |

---

# 11. Not covered

Data model; API contracts; OTP rate limiting, expiry, max-attempts and lockout (not the
owner's call to make in this document); account deactivation/deletion; migration from
the current system's registration data; Bar Council database sync frequency and
ownership; common-password blacklist source; terms and conditions content;
password reset via forgot-password flow and account recovery (the Set Password / Reset
Password entry points in account settings are covered by `REG-61`).

---

# 12. Enhancements

- **Moving an account to a new mobile number.** In a later version, litigants, PoA holders,
  advocates, clerks and accused will be able to move their account to a new mobile number.

## Change log

- v19.6 — 2026-12-31; new §12 Enhancements: litigants, PoA holders, advocates, clerks and accused moving their account to a new mobile number.
- v19.5 — 2026-12-12; version history moved from the Status line to this change log, and the owner decisions log (was §10) merged into it: each decision is its own entry, by date. Open questions is now §10 and Not covered §11. No requirement or decision was reworded.
- v19.4 — 2026-12-03; the notes saying notification copy is pending a notifications master file are removed (§10 Notifications, §12): the wording is in the master Notifications table, shown in §10.
- v19.3 — 2026-11-03; title no longer ends in "Developer & Agent Handover"; file renamed to `account-creation.md`.
- v19.2 — 2026-10-29; open question `Q-4` added: whether to collect an advocate's ID card and address, and whether the court database holds them (§11).
- v19.1 — 2026-10-24; wording: "digital signing mode", not "e-sign mode" — e-sign means Aadhaar-based e-signing only (e-filing handover §18).
- v19 — 2026-10-19; **the Account approver role is held per court establishment** (`REG-23b`), replacing v17's whole state deployment; each state deployment has one establishment in this version, so every Account approver still receives every Approve registration task (`REG-23a`). Employee accounts carry establishment-level roles — Account approver, Scrutiny officer, Case registerer — alongside their courtroom list (`REG-31`, `REG-35`, `REG-36`); §6.1's example no longer has a Scrutiny officer mapped to five courtrooms.
- v18 — 2026-10-19; links point at the e-filing handover, after the e-filing, scrutiny and registration handover was split in two.
- v17 — 2026-10-19; **the Account approver role is held for the whole state deployment** (`REG-23b`), replacing v16's court establishment: every Account approver receives every Approve registration task (`REG-23a`). `Q-3` resolved and removed from §11.
- v16 — 2026-10-19; **the Account approver role is held per court establishment** (`REG-23b`), and the Approve registration task goes to every approver at the registration's establishment (`REG-23a`). How a registration is placed at an establishment is `Q-3`.
- v15 — 2026-10-19; **the Account approver role is not held per courtroom** (`REG-23b`, §5.3): it is held above courtroom level or independent of courtroom, and the Approve registration task goes to every approver in that scope. Which level is `Q-3`, narrowed.
- v14 — 2026-10-19; **Approve registration** court-side pending task added (`REG-23a`, §5.3; row in the Court Side master table, shown in §9). Who receives it is open (`Q-3`).
- 2026-10-19 — owner decision: A court establishment sits above the courtroom. The Account approver, Scrutiny officer and Case registerer roles are held per establishment (`REG-23b`, `REG-31`). Each state deployment has one establishment for now; placing registrations at one of several is for later.
- v13 — 2026-10-18; the clerk setting is renamed **`clerkApproval`**: **`required`** (default — clerk number, ID card photo, account approver approval) or **`notRequired`** (OTP, name, terms; usable at once) — was `clerkRegistration: advocate | litigant` (`REG-25`–`REG-27`, §2, §5).
- v12 — 2026-10-18; **a Bar ID conflict blocks registration only when the existing number is verified** (`REG-19`): a backend-created account no one has logged in to does not block a new registration, which goes through approval as usual; what happens to the old account is `Q-2` (new).
- v11 — 2026-10-18; role names checked against [`court-roles.md`](court-roles.md): §6.1's example now names the **Scrutiny officer** role; no staff title holds a permission.
- v10 — 2026-10-18; **how a clerk registers is set per state** (§5.4, `REG-25`–`REG-28`, new): as an advocate does (registration number, ID card photo, account approver approval — the default), or as a litigant does (OTP, name, terms; no approval). Either way the result is a clerk account. **Court staff are described by roles** from [`court-roles.md`](court-roles.md): approvals are by the **account approver** (§2, §5), and employee accounts carry roles per courtroom (`REG-31`, §6.1).
- 2026-10-18 — owner decision: A Bar ID already in the system with a different mobile number blocks a new registration only when that number has been verified by OTP; a backend-created account no one has logged in to does not block it (`REG-19`).
- v9 — 2026-10-13; `REG-13` no Bar Council database lookup of the Bar Registration ID — verified against the card photo only.
- 2026-10-13 — owner decision: No Bar Council check: the Bar Registration ID is not looked up against the Bar Council database at registration; the scrutiny officer verifies it against the Bar ID card photo (`REG-13`, `REG-14`).
- v8 — 2026-09-27; `REG-34`'s unexplained "reasonable — confirm" dropped · §6.1 courtroom mapping generalised (no longer names Gujarat/a specific courtroom count, states the 1:1-formally/differs-in-practice pattern for any employee role) · §7 accused onboarding trimmed to the account-creation claim only, onboarding-journey detail now points to `join-a-case.md` §2c · **OTP rate limiting removed** (`REG-50`, old §9) — not the owner's call to make here; later sections renumbered (old §10–13 → §9–12).
- v7 — 2026-09-27; §3 entry flow's step table and `REG-55/56/57` table merged into one (they duplicated each other and step 3's wording conflicted with `REG-56`) — the password option in step 3 is now stated as always offered, never conditional on account existence.
- v6 — 2026-09-26; **implicit account creation is not account completion** (`REG-62/63`, §4): the first time that person logs in themselves, they still go through the registration flow (set a password if they want, accept terms and conditions) — their account is not complete until then.
- 2026-09-26 — owner decision: An implicitly-created account (`REG-62/63`) is not complete on creation: the first time that person logs in themselves, they go through the registration flow to set a password if they want and accept terms and conditions.
- v5 — 2026-09-17; §10 Linked records now carries live views of all four master tables (pending tasks court and citizen side, notifications, events), so anything tagged later appears automatically.
- 2026-09-09 — owner decision: Employee accounts mapped to courtrooms (`REG-35…38`) · one account per person with a courtroom list, not separate accounts per courtroom; courtroom selector after login; can switch without logging out · a scrutiny officer handling multiple courtrooms has all of them in their list · scrutiny officer added to employee role list (`REG-31`).
- 2026-09-07 — owner decision: OTP is the default authentication method, not password · authenticate first: the system verifies OTP or password before revealing whether an account exists; no "account not found" message before successful authentication · after successful verification, account exists → logged in, no account → registration flow · password setup during registration can be skipped; if skipped, next login shows a pop-up with "Set a password" / "Remind me later" / "Don't remind me again" · "Remind me later" re-shows the pop-up on next login · Set Password and Reset Password always available in account settings regardless of reminder preference.
- 2026-09-03 — owner decision: Simplified litigant registration confirmed (phone + OTP + name only) · clerks use clerk registration number + clerk ID card photo · address and ID proof dropped for advocate/clerk registration · Bar Council auto-created accounts: first login takes the advocate through registration with pre-filled details; edits require re-verification · Bar ID already registered with a different mobile → error + help desk contact · free text rejection reason from scrutiny officer · no advocate/clerk access while pending approval; can switch to litigant account · backend-only for employee accounts · PoA Holder presented separately but same registration process and account type as litigant · terms and conditions acceptance required · accused onboarding is part of this module, same account creation process · password: min 8 chars, not exact mobile/name/email, common password blacklist.
- v4 — §10 Notifications added; later sections renumbered.
- v3 — entry flow and password reminder added
