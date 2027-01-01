# State configuration

**Status:** v1.11 — 2026-12-29; the links to CIS now point to the state CIS mappings in cis-mapping/. What changed in each version is in the [change log](#change-log) at the end.

DRISTI is one national core, configured for each state. This document lists every way the
product differs between states. Where another PRD owns a difference, this document names
it and links to that PRD, which holds the values; they are not repeated here. Where no
other PRD owns a difference, it is set out here in full.

---

## 1. Differences owned by other PRDs

Each row names what differs between states and links to the section that sets it. The
values are in the linked section.

### 1.1 Courts and staff

| What differs | Set in |
|---|---|
| Staff titles and the roles each holds | [`court-roles.md`](court-roles.md) §3 |
| Registration types | [`scrutiny-registration.md`](scrutiny-registration.md) `SCR-13` |
| Case number formats, when they are given and where they come from | [`case-numbers.md`](case-numbers.md) §1–§3 |
| Clerk registration with or without approval (`clerkApproval`) | [`account-creation.md`](account-creation.md) §5.4 `REG-25`–`REG-28` |

### 1.2 Filing

| What differs | Set in |
|---|---|
| Case types offered (the Section 25 PSS Act case type) | [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `PSS-04` |
| Oath required (`oathRequired`) | [e-filing handover](efiling.md) §18.2 `OTH-2` |
| Natively digital column in the list of documents (`nativelyDigitalColumn`) | [e-filing handover](efiling.md) §14 |
| Bulk filing template and its dropdown lists | [`bulk-filing.md`](bulk-filing.md) `BLK-20` |
| Signing methods offered | [`signing-methods.md`](signing-methods.md) §5 `SGM-05` |

### 1.3 Fees and payment

| What differs | Set in |
|---|---|
| Fee heads, amounts, conditions and accounts | [`payment-logic.md`](payment-logic.md) `PMT-01`, §3 |
| Upfront process payment: offered or not, rounds and defaults | [`payment-logic.md`](payment-logic.md) `PMT-05`–`PMT-14`, §3 |
| Application fees, per application type | [`payment-logic.md`](payment-logic.md) §4 |
| Process court fee, per process type | [`payment-logic.md`](payment-logic.md) §4 |

### 1.4 Cognizance, hearings and cause lists

| What differs | Set in |
|---|---|
| Cognizance tabs, which follow the registration types | [`cognizance-cheat-sheet.md`](cognizance-cheat-sheet.md) §2 |
| Positive action on each cognizance tab | [`cognizance-cheat-sheet.md`](cognizance-cheat-sheet.md) §6 |
| Cause list sort order | [`cause-list-generation.md`](cause-list-generation.md) §4 `CLG-13` |
| Order of stages and hearing purposes | [`cause-list-generation.md`](cause-list-generation.md) `CLG-16` |
| Hearing purposes used | [`order-template-catalogue.md`](order-template-catalogue.md) "Master data" |
| Moved to Long Pending Register (stage 16) | [`case-lifecycle.md`](case-lifecycle.md) §3 |
| Consigned to Record Room (stage 17) | [`case-lifecycle.md`](case-lifecycle.md) §3 |

### 1.5 Orders and diary entries

| What differs | Set in |
|---|---|
| Order types (Normal, Roznama, Zimni) | [`order-generation.md`](order-generation.md) §5.3 `OTY-01`–`OTY-04` |
| Name of the diary entry | [`order-generation.md`](order-generation.md) `PUB-04` |
| How a normal order's diary entry is signed | [`order-generation.md`](order-generation.md) `DEN-06`, `DEN-07` |
| Roznama | [`order-generation.md`](order-generation.md) §14.2–§14.3 |
| Order items offered | [`order-template-catalogue.md`](order-template-catalogue.md) "Order items" |
| Notice types offered | [`order-template-catalogue.md`](order-template-catalogue.md) #12 Issue of notice |

### 1.6 Applications

| What differs | Set in |
|---|---|
| Application types offered, and state versions of a type (Bail) | [`application-lifecycle.md`](application-lifecycle.md) "Application types" |
| Application number formats | [`application-lifecycle.md`](application-lifecycle.md) "Number formats by state" |
| CIS outcome recorded when an application is decided | [`application-lifecycle.md`](application-lifecycle.md) `ALC-36` |

### 1.7 Processes and delivery

| What differs | Set in |
|---|---|
| Delivery channels offered, per process type | [`process.md`](process.md) §13.1 |
| Reasons for non-delivery | [`process.md`](process.md) §13.2 |
| Who may receive each process type | [`process.md`](process.md) §2 |
| Post offices for e-Post | [`e-post.md`](e-post.md) `EPR-01`, §4.1 |

### 1.8 Evidence and the case file

| What differs | Set in |
|---|---|
| Exhibit sequences and their names | [`evidence-marking.md`](evidence-marking.md) §6 |
| Witness number sequences and their names | [`evidence-marking.md`](evidence-marking.md) §6 |
| Unmarking and renumbering offered or not | [`evidence-marking.md`](evidence-marking.md) `EVM-27` |
| Case file format | [`case-file.md`](case-file.md) §1, §6 |

### 1.9 CIS integration

| What differs | Set in |
|---|---|
| What goes to and from CIS, and how the CIS scripts fill it in, for example whether names and addresses are sent in the local language | [`cis-mapping/punjab-haryana.md`](cis-mapping/punjab-haryana.md); [`cis-mapping/gujarat.md`](cis-mapping/gujarat.md) |

### 1.10 Differences no PRD sets yet

These differ by state, but no PRD sets them:

- Order and Roznama number formats.
- The deployment's name in messages and links (SARAS, OnCourts).
- e-Post rates ([`e-post.md`](e-post.md) `Q-9`).
- Which states offer bulk filing.
- The court establishments and courtrooms in each state, by name, and each establishment's CIS codes for its state, district and taluka ([`cis-mapping/punjab-haryana.md`](cis-mapping/punjab-haryana.md) `CIF-56`).

---

## 2. Court heading

The court heading is printed on the application ([`application-lifecycle.md`](application-lifecycle.md) "Application template"), the complaint ([e-filing handover](efiling.md) §16.5) and the order ([`order-generation.md`](order-generation.md) `ORD-13`).

Each state sets two headings, as wording built from the values below, and can change them without a change to the system:

- one for a document generated once the case's courtroom is known;
- one for a document generated before it is known, for example a complaint or a Delay Condonation Application generated during e-filing. This heading cannot use [courtroom], [magistrate name] or [designation].

A document prints the heading that applies when it is generated. In a state with one courtroom, the courtroom is known from filing, so only the first heading is used.

[court name], [court establishment] and [courtroom] are the names of the court establishment and of the courtroom the case is in ([`court-roles.md`](court-roles.md) `RLE-00`). [magistrate name] and [designation] are those of the magistrate of the courtroom the case is in. [place] is the place associated with the courtroom or the court establishment the case is in.

Each state's headings as configured today:

| State | Courtroom known | Courtroom not known | Values today |
|---|---|---|---|
| Kerala | Before the [court name] | Not used: one courtroom | [court name]: Special Court of Judicial Magistrate of the First Class, for the trial of cases under section 138 of NI Act, 1881 at Kollam ("24X7 ON Court") |
| Gujarat | Before the [courtroom], [court establishment] | Before the SARAS N. I. Courts, [court establishment] | [courtroom]: SARAS N. I. Court No. 1, No. 2, No. 3 or No. 4. [court establishment]: CJM Courts, Ahmedabad City |
| Punjab & Haryana | In the court of [magistrate name], [designation], [place] | Not used: one courtroom | [magistrate name]: not known. [designation]: JMIC. [place]: Panchkula |

### 2.1 SMS sign-off

Every SMS ends with the state's sign-off, `{#courtsignature}` in the master Notifications table (Linked records). The wording must match the state's DLT-registered SMS templates.

| State | Sign-off |
|---|---|
| Gujarat | *(open)* (`Q-4`) |
| Punjab & Haryana | ON Courts, District and Subordinate Courts PHC |

---

### 2.2 Courtroom details

**[OWNER]** Each courtroom has:

- an **address**, printed as `{court_address}` on the process templates and on the cause list download;
- a **magistrate**, with a name and a designation;
- **slots**: the parts its day is divided into, each with a name and hours. At launch every courtroom has one slot, and its hours can differ from one courtroom to another.

How and where these are kept is for the developers to decide.

## 3. Languages

Each state offers a primary language, a secondary language and any other languages, from
English, Hindi, Malayalam and Gujarati.

| State | Primary | Secondary | Other |
|---|---|---|---|
| Kerala | English | Malayalam | None |
| Gujarat | English | Gujarati | Hindi |
| Punjab & Haryana | English | Hindi | None |

---

## 4. Courtroom working days

**[OWNER]** Every courtroom has a list of its non-working days: the days of the week it does
not sit, and its holidays. Every other day is a working day for that courtroom. Wherever a
PRD counts working days, for example the next working day, it uses this list.

**[OWNER]** The list does not stop a hearing being listed on a non-working day, and that
day stays a non-working day. Anything that uses the list must allow for a hearing on a
non-working day.

The list is kept as data for each courtroom, not in the system's code. Someone fills it in by
hand and changes it whenever needed, without a change to the system or a new deployment.

---

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`state-configuration` there appears here automatically. A section showing nothing
means nothing is tagged for it yet. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — State Configuration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("state-configuration")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=state-configuration -->

*No rows tagged `state-configuration` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — State Configuration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("state-configuration")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=state-configuration -->

*No rows tagged `state-configuration` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — State Configuration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("state-configuration")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=state-configuration -->

*No rows tagged `state-configuration` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — State Configuration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("state-configuration")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=state-configuration -->

*No rows tagged `state-configuration` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

---

## 5. Open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-2` | Gujarat: how many SARAS N. I. Courts are there, and what are they called? High Court notification A.0751/2008 of 5 December 2024 sets up five; this document lists four. | No |
| `Q-3` | Punjab & Haryana: are Panchkula, Mohali and Chandigarh separate court establishments, each with its own [place]? [`court-roles.md`](court-roles.md) `RLE-00` allows one establishment per state. | No |
| `Q-4` | Gujarat: what is the SMS sign-off (§2.1)? It must match the wording in Gujarat's DLT-registered SMS templates. | No |

---

## Change log

- v1.11 — 2026-12-29; the links to CIS now point to the state CIS mappings in cis-mapping/: the CIS PRDs were split into cis-integration.md (how the integration works) and one mapping per state.
- v1.10 — 2026-12-28; §2.2 Court address becomes Courtroom details: each courtroom has an address, a magistrate with a name and a designation, and slots (one at launch, hours per courtroom); how they are kept is for the developers. The per-state address table and `Q-5` are removed.
- v1.9 — 2026-12-25; new §2.2 Court address: each courtroom's address, printed as `{court_address}` on the process templates and the cause list download, kept as data and changed without a change to the system; new `Q-5` asks for each courtroom's address.
- v1.8 — 2026-12-25; new §4 Courtroom working days: each courtroom's non-working days are kept as data and changed by hand whenever needed. A hearing can still be listed on a non-working day; anything that uses the list must allow for it. Open questions renumbered §5. §1 no longer lists the courtroom in a citizen's lists of cases and filings: it is shown wherever an establishment has more than one courtroom (navigation `CSL-22`, `FLS-13`).
- v1.7 — 2026-12-24; §1.8: the witness number sequences row now covers their names too, set in evidence-marking §6.
- v1.6 — 2026-12-23; new §1.9 CIS integration: what goes to and from CIS, and how the CIS scripts fill it in, is set in the two state CIS documents, for example whether names and addresses are sent in the local language; it is no longer listed under differences no PRD sets, which becomes §1.10. §1.10: the court establishments line adds each establishment's CIS codes for its state, district and taluka.
- v1.5 — 2026-12-23; §1.9: the CIS integration line links its two state documents, one for Punjab & Haryana and one for Gujarat.
- v1.4 — 2026-12-22; new §2.1 **SMS sign-off**: each state's sign-off, which ends every SMS (`{#courtsignature}` in the master Notifications table). Punjab & Haryana: ON Courts, District and Subordinate Courts PHC. Gujarat open (new `Q-4`).
- v1.3 — 2026-12-18; §1.5 lists the notice types offered, which differ by state ([`order-template-catalogue.md`](order-template-catalogue.md) #12 Issue of notice).
- v1.2 — 2026-12-10; §1.1 lists the courtroom shown in a citizen's lists of cases and filings, only where the state has more than one courtroom ([`navigation.md`](navigation.md) `CSL-22`, `FLS-13`).
- v1.1 — 2026-12-09; §1 lists the Consigned to Record Room stage, Punjab & Haryana only, and the Long Pending Register stage under its new name, Moved to Long Pending Register ([`case-lifecycle.md`](case-lifecycle.md) §3).
- v1 — 2026-11-30; first version. §2 **Court heading** moves here from court-roles.md: each state sets two headings, from a set of values: one for documents generated once the case's courtroom is known, one for documents generated before; a state with one courtroom uses only the first. §1 lists the other ways states differ, each linked to the PRD that sets it. §3 **Languages**: each state's primary, secondary and other languages.
