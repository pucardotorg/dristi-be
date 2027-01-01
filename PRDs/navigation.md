# Navigation

**Status:** v0.96 — 2026-12-31; `STG-08` links the enhancement for moving an account to a new mobile number. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the navigation panel and the screens it leads to

Marks: unmarked = requirement · `[OWNER]` owner decided · `[DERIVED]` inferred, confirm
before building · `[GAP]` unspecified and blocking.

---

## 1. Context

The navigation panel is how a signed-in person moves between the main parts of DRISTI.
There is one set of items for the citizen side (litigants, advocates and clerks) and one
for the court side (court staff). For each item, this document says who sees it, what it
leads to and, where it leads to a queue of work, what number it shows.

Most items lead to a screen that another PRD owns, such as pending tasks, e-filing,
applications, process or order generation. For those, this document only links to the
owning PRD. A few screens have no PRD of their own, so this document describes them in
full instead of a separate PRD:

- Citizen side: home (§2.3), the list of cases (§2.4), hearings (§2.5), filings (§2.6),
  settings (§2.7) and switching profile (§2.8).
- Court side: all cases (§3.3).

Some items are not there at launch. Each side lists them in a second table, after the
items that are (§2.2, §3.1).

| ID | Requirement |
|---|---|
| `NAV-02` | The navigation panel lists only the items the person may use. On the citizen side this depends on the profile they are using (§2.1); on the court side, on the roles they hold in the courtroom they are working in ([`court-roles.md`](court-roles.md)). |
| `NAV-04` | An item that leads to a queue of work shows how many items in it are waiting for the person. No number is shown when nothing is waiting. What each item counts is in the Count column of §2.2 and §3.1. |

---

## 2. Citizen side

### 2.1 Profiles

Who registers as what is in [`account-creation.md`](account-creation.md) §2. The navigation panel
works off the **profile** a person is using: **Litigant**, **Advocate** or **Clerk**. A
party-in-person and a PoA holder use the Litigant profile.

| ID | Requirement |
|---|---|
| `NAV-10` | **[OWNER]** A person with an approved advocate account, or a clerk account, also has a Litigant profile, and can switch between the two (`NAV-40`). |
| `NAV-11` | A person with only a litigant account has the Litigant profile alone, and is not offered a switch. |
| `NAV-13` | **[OWNER]** Every profile sees the same items and screens, unless a requirement says otherwise. |
| `NAV-14` | **[OWNER]** A person can be a clerk in more than one advocate's office. They do not switch between offices: they see the cases and work of all their offices together. |

### 2.2 Items

| ID | Item | Who sees it | Leads to | Count |
|---|---|---|---|---|
| `NAV-21` | **Home** | Every profile | The home page for the profile (§2.3). | None |
| `NAV-22` | **Take action** | Every profile | The person's pending tasks ([`pending-tasks.md`](pending-tasks.md) §4). | **[OWNER]** Pending tasks that need this person's action and are overdue, due today, or due on the next working day, as on Home (`HOM-30`). |
| `NAV-23` | **Hearings** | Every profile | The person's hearings, day by day (§2.5). | None |
| `NAV-24` | **File a case** | Every profile | The person's filings (§2.6), from which a new filing ([`efiling.md`](efiling.md)) or a bulk filing ([`bulk-filing.md`](bulk-filing.md)) is started. | None |
| `NAV-25` | **Raise application** | Every profile | Choosing a case, then raising an application on it ([`application-lifecycle.md`](application-lifecycle.md) Step 1). | None |
| `NAV-27` | **Join a case** | Every profile | Joining a case from within the app ([`join-a-case.md`](join-a-case.md) §2b). | None |
| `NAV-28` | **Advocate's office** | **[OWNER]** Advocate | The advocate's office ([`office-management.md`](office-management.md) §2). | None |
| `NAV-29` | **Cases** | Every profile | The person's cases (§2.4). | None |
| `NAV-31` | **Account and settings** | Every profile | Shows the person's name and the profile they are using. From it they can open their settings (§2.7), switch profile (§2.8) and sign out. | None |

These items are not in the navigation panel at launch. They are added once the work they lead to is built.

| ID | Item | Who sees it | Leads to | Count |
|---|---|---|---|---|
| `NAV-20` | **Search** | Every profile | Search (§4). What it finds is not defined yet. | None |
| `NAV-26` | **Vakalatnama** | Every profile | The vakalatnamas the person has started, from which they start a new one. | None |

### 2.3 Home

**[OWNER]** Home is the same for every profile: litigant, advocate and clerk.

| ID | Requirement |
|---|---|
| `HOM-01` | **[OWNER]** Home greets the person by their full name and shows today's date. |
| `HOM-02` | Home offers three ways to start something: file a case, which opens a new filing ([`efiling.md`](efiling.md)); raise an application ([`application-lifecycle.md`](application-lifecycle.md)); and join a case ([`join-a-case.md`](join-a-case.md)). |
| `HOM-03` | Home shows the person's hearings today (`HOM-10`) and their pending tasks (`HOM-11`). |
| `HOM-04` | A person with no cases sees a welcome and the two ways to get a case: file a case or join one. They do not see `HOM-03` until they have a case. |

**Your hearings**

| ID | Requirement |
|---|---|
| `HOM-10` | Your hearings shows the hearings on the person's cases today, by courtroom. A clerk sees the hearings of all their advocates' offices (`NAV-14`). |
| `HOM-20` | For each courtroom, Your hearings shows the person's hearings with their item numbers on the courtroom's cause list for the day, and which listings are Ongoing ([`order-generation.md`](order-generation.md) `HRG-01`). When the hearing controller starts, passes over or ends a hearing (order-generation `HRG-02`), Your hearings shows the change without the person reloading the page. |
| `HOM-21` | **[OWNER]** If Your hearings shows that a courtroom has not started for the day, it does so only while every listing in that courtroom's cause list for the day is still Scheduled ([`order-generation.md`](order-generation.md) `HRG-01`). |
| `HOM-22` | **[OWNER]** If Your hearings moves on by itself to the next day on which the person has a hearing, whether or not it is a working day ([`state-configuration.md`](state-configuration.md) §4), it does so only once none of the person's hearings today is still Scheduled, Ongoing or Passed over ([`order-generation.md`](order-generation.md) `HRG-01`). |
| `HOM-25` | **[OWNER]** Each of the person's hearings shows how many open pending tasks on its case the person can see, as on Hearings (`HRS-25`). |

**Pending tasks**

| ID | Requirement |
|---|---|
| `HOM-11` | Home shows the pending tasks on the person's cases ([`pending-tasks.md`](pending-tasks.md) §4), in the groups in `HOM-30` and `HOM-31`. Each task shows what it shows on the pending tasks page ([`pending-tasks.md`](pending-tasks.md) `PTK-40` to `PTK-44`), and the person can act on it from Home where they are one of its users (`PTK-50`). |
| `HOM-30` | **[OWNER]** The first group holds the open tasks the person can act on that are overdue, due today, or due on the next working day. The group is split into those three parts, and each part shows how many tasks it has. Overdue tasks are listed oldest first. The next working day is the earliest day after today that is a working day in any courtroom of the court establishment ([`state-configuration.md`](state-configuration.md) §4). |
| `HOM-31` | **[OWNER]** The second group holds open tasks on the person's cases that the person can see but not act on, under the task's visibility ([`pending-tasks.md`](pending-tasks.md) `PTK-10`). |

### 2.4 Cases

The list of every case the person can see: for a litigant, the cases they are a party to;
for an advocate, the cases they are on and the cases shared with them through office access
([`office-management.md`](office-management.md)); for a clerk, the cases they hold through
office access.

| ID | Requirement |
|---|---|
| `CSL-01` | The list holds every case the person can see under their current profile. Switching profile changes the list. |
| `CSL-08` | `[OWNER]` The list holds every case, at whatever stage, including cases still being filed. A case can therefore appear both here and in the person's filings (§2.6). |
| `CSL-02` | `[OWNER]` Cases are listed by next hearing date, earliest first. Cases with the same next hearing date are listed in order of case number. `[DERIVED]` Cases with no next hearing date come last. |
| `CSL-03` | The list can be searched by any of the fields each case shows (`CSL-10` to `CSL-20`, `CSL-22`). |
| `CSL-09` | The list can be filtered by status, case type, stage and the advocates on the case. |
| `CSL-21` | `[OWNER]` By default, the status filter includes every status except **Pre-registration**. The person can include it to see every case. |

*Cases before registration are already in the person's filings (§2.6), so leaving them
out by default keeps the same case from showing twice.*

| ID | Requirement |
|---|---|
| `CSL-04` | **[OWNER]** An advocate can bookmark a case, and see only their bookmarked cases. It is not a must-have for launch. |
| `CSL-05` | Opening a case shows its overview without leaving the list; from there the person opens the case ([`view-case.md`](view-case.md)). |
| `CSL-06` | An advocate can select several cases and share access to them in one step ([`office-management.md`](office-management.md) `OFC-54`). |

What each case shows:

| ID | Field | Detail |
|---|---|---|
| `CSL-10` | Case number | The case's active number ([`case-numbers.md`](case-numbers.md)). |
| `CSL-11` | Case name | The case title ([`efiling.md`](efiling.md) §16.5). |
| `CSL-20` | Case type | The case's type, such as Section 138 or Section 25 of the Payment and Settlement Systems Act ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md)). |
| `CSL-22` | Courtroom | `[OWNER]` Only where the court establishment has more than one courtroom. The courtroom the case is in, once it has one. |
| `CSL-12` | Status | **Pre-registration**, **Ongoing**, **Long pending register** (Kerala), **Consigned to record room** (Punjab & Haryana) or **Disposed**. Each status covers one or more case stages (below). |
| `CSL-13` | Stage | The case's stage; for a disposed case, its outcome ([`case-lifecycle.md`](case-lifecycle.md) §3.2, §5). |
| `CSL-14` | Advocates | The advocates on record. |
| `CSL-15` | Representation | Whether the person's side is the complainant or the accused. |
| `CSL-16` | Access | Whether the person holds the case through a vakalatnama or through office access. |
| `CSL-17` | Next hearing | Date and purpose. |
| `CSL-18` | Previous hearing | Date. |
| `CSL-19` | Latest update | The most recent case update ([`view-case.md`](view-case.md) §5.2). |

What the overview of a case shows (`CSL-05`):

| ID | Field | Detail |
|---|---|---|
| `CSL-30` | Case number | The case's active number, and its other case numbers ([`case-numbers.md`](case-numbers.md)). |
| `CSL-31` | Stage | As in `CSL-13`. |
| `CSL-32` | Next hearing | Date and purpose, when a hearing is scheduled. |
| `CSL-33` | Complainant | Name and advocates. `[OWNER]` Says if the person is on the complainant's side. |
| `CSL-34` | Accused | Name and advocates. `[OWNER]` Says if the person is on the accused's side. |
| `CSL-35` | Dishonoured amount | For a Section 138 case, the amount of the dishonoured cheque ([`efiling.md`](efiling.md) §9); for a Section 25 PSS Act case, the amount of the failed debit ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `DBT-1`). `[OWNER]` With more than one cheque or failed debit, the total of their amounts. |
| `CSL-36` | Filed | The date the case was filed. |
| `CSL-37` | Pending tasks | The person's open tasks on the case ([`view-case.md`](view-case.md) `OVW-11`). |
| `CSL-38` | Last hearing | Date, purpose and the business of the day. |
| `CSL-39` | Case history | The case's updates, newest first ([`view-case.md`](view-case.md) §12). |

`[DERIVED]` Which case stages each status covers, from the primary stages in
[`case-lifecycle.md`](case-lifecycle.md) §3.2:

| Status | Case stages |
|---|---|
| Pre-registration | Filing, Scrutiny, Pending Correction, Pending Registration |
| Ongoing | Pending Cognizance, Pending Appearance, Bail & Recording of Plea, Mediation, Complainant Evidence, Examination of Accused, Defence Evidence, Arguments, Pending Judgement |
| Long pending register | Moved to Long Pending Register (Kerala only) |
| Consigned to record room | Consigned to Record Room (Punjab & Haryana only) |
| Disposed | Post-Judgement, Post-Disposal |

### 2.5 Hearings

**[OWNER]** Hearings is where the person sees their hearings day by day. It stands in for a
calendar. Your hearings on Home (`HOM-10`) is the same data for today.

| ID | Requirement |
|---|---|
| `HRS-01` | Hearings shows the person's hearings on one day, today when it opens. The person can move a day back or forward, or pick any date. |
| `HRS-02` | The hearings are those on the person's cases. A clerk sees the hearings of all their advocates' offices (`NAV-14`). |
| `HRS-04` | **[OWNER]** At launch a courtroom's day is one slot: each courtroom's hearings for the day are one list, by item number. A later version may divide the day into more slots, so the way hearings are stored and returned allows for it. |
| `HRS-05` | The list can be filtered by courtroom (only where the person has hearings in more than one), status, hearing purpose and case stage; by whether the person is on the case's vakalatnama or reaches it through an advocate's office; and by the advocates on the case's vakalatnama. |

**What the person can do for the day**

| ID | Action | Detail |
|---|---|---|
| `HRS-10` | View the cause list | Opens the courtroom's full cause list for the day. Opened from one of the person's hearings, it shows that hearing's row among the rest. |
| `HRS-11` | Join the courtroom | **[OWNER]** Opens the courtroom's video link. Each courtroom has one link. It rarely changes; when it does, it can be changed without a code change or a new deployment. |

**What each hearing shows**

| ID | Field | Detail |
|---|---|---|
| `HRS-20` | Item number | The hearing's item number on the cause list. |
| `HRS-21` | Case name | Opens the case's overview (`CSL-05`). |
| `HRS-22` | Case type and case number | As in `CSL-20` and `CSL-10`. The case number can be copied. |
| `HRS-23` | Purpose | What the hearing is for. |
| `HRS-24` | Status | Its status on the courtroom's cause list for the day ([`order-generation.md`](order-generation.md) `HRG-01`). |
| `HRS-25` | Pending tasks | **[OWNER]** How many open pending tasks on the case the person can see, under each task's visibility ([`pending-tasks.md`](pending-tasks.md) `PTK-10`). Opening it shows them ([`pending-tasks.md`](pending-tasks.md) §4). |
| `HRS-26` | Vakalatnama | Whether the person is on the case's vakalatnama, and who else is. |
| `HRS-27` | Hearings before it | **[OWNER]** For a hearing still Scheduled, how many listings in that courtroom are still Scheduled and come before it in the cause list's order ([`cause-list-generation.md`](cause-list-generation.md) `CLG-04`). |

**The full cause list**

What View the cause list (`HRS-10`) opens.

| ID | Requirement |
|---|---|
| `HRS-40` | The full cause list shows, for one day, the cause list of every courtroom that has listings that day, with every listing on it, not only the person's ([`cause-list-generation.md`](cause-list-generation.md)). It opens on the day Hearings is showing, and the person can pick another date. |
| `HRS-41` | **[OWNER]** Where more than one courtroom has listings that day, the full cause list shows each courtroom's cause list separately, in the order set in `HRS-44`. |
| `HRS-42` | The person's own listings are marked, and the list says how many of them are the person's. |
| `HRS-43` | The list can be narrowed to the person's own listings, and filtered by case type (where the courtroom hears more than one) and by courtroom (where there is more than one). It can be searched by case name, case number or advocate. |
| `HRS-44` | **[OWNER]** Each courtroom's cause list is in a fixed order. Its listings are grouped by status ([`order-generation.md`](order-generation.md) `HRG-01`) in this order: Ongoing, Scheduled, Passed over, Heard, Abandoned. Within each group, listings are in item order. |
| `HRS-45` | The list shows when it was last updated, and the person can refresh it. |
| `HRS-46` | **[OWNER]** The person can download the day's cause list. Each courtroom's cause list is downloaded as a separate file; what it holds and how it is laid out is in [`cause-list-generation.md`](cause-list-generation.md) §6. |

| ID | Field | Detail |
|---|---|---|
| `HRS-50` | Item number | The listing's item number on the cause list. |
| `HRS-51` | Case name | The case title, marked where the person appears in it. |
| `HRS-52` | Advocates | The advocates on the case. |
| `HRS-53` | Case number and case type | As in `CSL-10` and `CSL-20`. |
| `HRS-54` | Purpose | What the hearing is for. |
| `HRS-55` | Status | Its status on the cause list ([`order-generation.md`](order-generation.md) `HRG-01`). |

**Beside the list**

| ID | Requirement |
|---|---|
| `HRS-30` | `[DERIVED]` Hearings also shows the person's pending tasks that are overdue, due today or due on the next working day, as Take action counts them (`NAV-22`). The person can act on them from here (pending-tasks `PTK-50`). |

### 2.6 Filings

The person's filings: every case they have started filing and that has not yet been
registered, and the cases registered from them.

| ID | Requirement |
|---|---|
| `FLS-01` | The person can start a new filing of each case type the state offers ([`efiling.md`](efiling.md), [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md)), and a bulk filing where the state offers it ([`bulk-filing.md`](bulk-filing.md)). |
| `FLS-02` | Filings are listed by their e-filing status ([`efiling.md`](efiling.md) §4). |
| `FLS-03` | Each filing offers the actions its status allows ([`efiling.md`](efiling.md) §4). |
| `FLS-04` | Several filings pending signature can be signed together, and several pending payment paid together ([`signing-methods.md`](signing-methods.md) §4, [`payment-logic.md`](payment-logic.md)). |
| `FLS-05` | A draft can be deleted as in [`efiling.md`](efiling.md) `LIFE-14`. |
| `FLS-06` | The list can be searched by any of the fields each filing shows (`FLS-10` to `FLS-19`). |

What each filing shows:

| ID | Field | Detail |
|---|---|---|
| `FLS-10` | Case name | The case title ([`efiling.md`](efiling.md) §16.5). |
| `FLS-11` | Case type | The case's type, as in `CSL-20`. |
| `FLS-12` | Number | The case's active number, which changes as the case moves on ([`case-numbers.md`](case-numbers.md)). |
| `FLS-13` | Courtroom | `[OWNER]` Only where the court establishment has more than one courtroom. The courtroom the case is in, once it has one. |
| `FLS-14` | Last saved | The date the filing was last saved. |
| `FLS-15` | Signatures | For a filing waiting for signatures, who has signed and who has not signed yet. |
| `FLS-16` | Court fee | For a filing waiting for payment, the court fee to be paid. |
| `FLS-17` | Filed | For a filing under scrutiny, the date it was filed. |
| `FLS-18` | Defects | For a filing sent back for correction, the number of defects and the date by which they must be corrected. `[OWNER]` That date is the day after the filing was sent back. |
| `FLS-19` | Next hearing | For a registered case, its next hearing, once one is scheduled. |

### 2.7 Settings

The person's own details, sign-in and preferences. Where a requirement names profiles,
only those profiles have it; the rest is the same for every profile (`NAV-13`).

Profile:

| ID | Requirement |
|---|---|
| `STG-01` | A litigant and a clerk can change their name, and the change applies at once. |
| `STG-17` | An advocate can ask to change their name, Bar registration number or Bar Council ID card. The change applies once the court approves it. `[OWNER]` The request cannot be withdrawn, and the advocate can have only one request waiting at a time. |

*`STG-17` may not be in this version: what the advocate sees while a request
is pending, or after it is rejected, has not been worked out.*

| ID | Requirement |
|---|---|
| `STG-02` | A litigant can add or change their address, entered as the address composite ([`efiling.md`](efiling.md) §5). |
| `STG-03` | A litigant can add or change an official ID: its type and a copy of the document. |
| `STG-08` | The person can add or change their email. Their mobile number is shown and cannot be changed, since it is used to sign in; moving an account to a new mobile number is an enhancement for a later version ([`account-creation.md`](account-creation.md) §12). `[OWNER]` A one-time code is not required before the email is changed; engineering may add one if they judge it a security need. |

*The email is used only to send the person messages, and they can correct it at any time,
so changing it carries no risk that needs a code.*

Sign-in and security, and digital signature:

| ID | Requirement |
|---|---|
| `STG-05` | The person can set a password, or change it, after confirming a one-time code sent to their mobile. The password follows the rules for registration ([`account-creation.md`](account-creation.md) `REG-40` onwards). Setting and changing a password are always available (`REG-61`). |
| `STG-09` | A litigant or an advocate can set up, replace or remove their DSC ([`signing-methods.md`](signing-methods.md) §8). |

Preferences:

| ID | Requirement |
|---|---|
| `STG-10` | The person chooses the language of the product. |
| `STG-11` | `[OWNER]` SMS updates cannot be turned off. Once the person has added an email (`STG-08`), they can turn email updates on or off. Turning them off stops every email the product sends them. Before turning them off, they are told that no updates will be sent by email, and confirm. |

Work:

| ID | Requirement |
|---|---|
| `STG-12` | `[OWNER]` For an advocate or a clerk, Settings includes a link to templates ([`templates.md`](templates.md)). |
| `STG-13` | `[OWNER]` An advocate can see whether the outside services the product depends on are working. If it saves engineering effort, Settings can link to the health dashboard for this instead of building its own view. |
| `STG-14` | `[OWNER]` For an advocate, Settings includes a link to office management ([`office-management.md`](office-management.md)). |

Help:

| ID | Requirement |
|---|---|
| `STG-15` | `[OWNER]` Settings includes a link to report a problem. It leads to the way of reporting issues that the programme team sets up; what that is has not been decided. |
| `STG-16` | Settings links to Support, the terms of use and the privacy policy. |
| `STG-06` | The person can switch profile from Settings (§2.8). |

### 2.8 Switching profile

| ID | Requirement |
|---|---|
| `NAV-40` | A person with more than one profile can switch between them at any time. |
| `NAV-41` | After switching, the person is taken to the home page of the new profile. |
| `NAV-42` | Everything the person sees follows the profile they are using: the navigation panel, their cases, their pending tasks, their filings and their notifications. `[DERIVED]` |

---

## 3. Court side

### 3.1 Items

Court staff work in one courtroom at a time, and can switch between their courtrooms ([`account-creation.md`](account-creation.md) §6.1).
The items a person sees depend on the roles they hold there ([`court-roles.md`](court-roles.md) §2).
Each item covers the courtroom the person is working in, except Scrutinise submitted cases
(`NAV-56`), Register cases (`NAV-57`) and Approve registrations (`NAV-60`). Those cover the
whole court establishment, because their roles are held there ([`court-roles.md`](court-roles.md) `RLE-02c`).

| ID | Item | Who sees it | Leads to | Count |
|---|---|---|---|---|
| `NAV-52` | **All cases** | Holders of Case viewer | Every case in the courtroom (§3.3). | None |
| `NAV-54` | **Today's hearings** | Holders of Order drafter, Order data filler, Hearing controller or Next hearing setter | The cause list ([`order-generation.md`](order-generation.md) §10.1). | None |
| `NAV-55` | **Pending orders** | Holders of Order drafter, Order data filler or Order signer `[DERIVED]` | Pending orders ([`order-generation.md`](order-generation.md) §11). | As [`order-generation.md`](order-generation.md) `PND-04` sets. |
| `NAV-56` | **Scrutinise submitted cases** | Holders of Scrutiny officer | Cases waiting for scrutiny ([`scrutiny-registration.md`](scrutiny-registration.md) §5). | Cases waiting with the court. Cases returned to the filer are not counted. |
| `NAV-57` | **Register cases** | Holders of Case registerer who do not also hold Scrutiny officer; someone with both roles registers cases while scrutinising them ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-11`) | Cases waiting to be registered ([`scrutiny-registration.md`](scrutiny-registration.md) §6). | Cases waiting to be registered. |
| `NAV-58` | **Take cognizance** | **[OWNER]** Holders of Order drafter or Order signer | Cases waiting for cognizance ([`cognizance-cheat-sheet.md`](cognizance-cheat-sheet.md)). | **[OWNER]** Cases whose Take Cognizance task is due that day or overdue. |
| `NAV-59` | **Review applications** | **[OWNER]** Holders of Order drafter, Order data filler or Order signer | Applications waiting for the court ([`application-lifecycle.md`](application-lifecycle.md) Step 2). | **[OWNER]** Applications waiting for the court whose review is due that day or overdue. |
| `NAV-60` | **Approve registrations** | Account approver | Advocate and clerk registrations waiting for approval ([`account-creation.md`](account-creation.md) §5.3). | Registrations waiting for approval. |
| `NAV-61` | **Process management** | Holders of Process signer, Envelope receiver, Process dispatcher or Process reporter `[DERIVED]` | Process waiting for the person's step, within the process types and channels they hold ([`court-roles.md`](court-roles.md) `RLE-09`; [`process.md`](process.md) §8–§10). | **[OWNER]** For a Process signer, processes waiting for their signature (Pending signature). For a Process dispatcher, processes ready to send (Signed) and processes whose send failed (Errored, [`process.md`](process.md) `DSP-11`). Each counts only the process types and channels the person holds the role for. Envelope receivers and Process reporters are not counted. Someone who holds more than one of these roles sees the sum. |
| `NAV-62` | **Sign A-Diary** | Holders of A-Diary signer (Kerala only) | The A-Diary ([`a-diary.md`](a-diary.md) §5). | Past days whose A-Diary is not signed. |
| `NAV-69` | **Schedule hearing** | **[OWNER]** Holders of Order drafter or Order signer | Cases in the courtroom with no next hearing date, where the next hearing is set ([`order-generation.md`](order-generation.md) §9.2). | `[DERIVED]` Cases with no next hearing date. |
| `NAV-65` | **Account** | Everyone | Shows the person's name and the courtroom they are working in. **[OWNER]** From it they can switch to another of their courtrooms ([`account-creation.md`](account-creation.md) `REG-37`) and sign out. | None |

These items are not in the navigation panel at launch. They are added once the work they lead to is built.

| ID | Item | Who sees it | Leads to | Count |
|---|---|---|---|---|
| `NAV-50` | **Search** | Everyone | Search (§4). What it finds is not defined yet. | None |
| `NAV-51` | **Dashboard and Registers** | Holders of Dashboard viewer or Register viewer, or both. A person sees the dashboard only if they hold Dashboard viewer, and the registers only if they hold Register viewer. | The court's dashboard (§3.2) and its registers (§3.4). | None |
| `NAV-68` | **Approve copy application** | `[GAP]` No role approves copy applications yet. | Copy applications waiting for approval. | `[DERIVED]` Copy applications waiting for approval. |
| `NAV-66` | **Sign** | **[OWNER]** Holders of a role that signs a document listed here. | Documents waiting for the person's signature. Orders are not signed here; they are signed from Pending orders ([`order-generation.md`](order-generation.md) `SGN-02`). | Documents waiting for the person's signature. |
| `NAV-67` | **Bulk reschedule hearings** | **[OWNER]** Holders of Bulk rescheduler | The bulk rescheduling flow. | None |

*Each document flow that brings a document to Sign will name the role that signs it (`NAV-66`).*

*Schedule hearing will later move into the registers (§3.4) (`NAV-69`).*

*Receiving an envelope and recording an outcome are not counted, because when the envelope or the report arrives is not in the court's control (`NAV-61`).*

*Taking cognizance and scheduling a hearing are done by passing an order, so they go to the roles that draft and sign orders (`NAV-58`, `NAV-69`).*

*A case waiting for cognizance has a date on which it comes before the magistrate. Today that date is the day the case arrives; if the workload gets too high, the cases may be spread over later dates. The count shows the cases due that day or overdue, not every case waiting (`NAV-58`). Applications waiting for the court are counted the same way (`NAV-59`).*

### 3.2 Dashboard

**[OWNER]** The court dashboard is not there at launch (`NAV-51`). What it will show is not decided. [`dashboards-proposal.md`](dashboards-proposal.md)
proposes handing dashboards to another team, and is not for development.

### 3.3 All cases

Every registered case in the courtroom the person is working in. The list works like the
citizen list of cases (§2.4), with the differences below.

| ID | Requirement |
|---|---|
| `ACS-01` | The list holds every registered case of the courtroom, whatever its status. Cases not yet registered are reached from Scrutinise submitted cases and Register cases (`NAV-56`, `NAV-57`). |
| `ACS-03` | Cases are listed as in `CSL-02`. |
| `ACS-02` | The list can be searched by any of the fields each case shows (`ACS-10` to `ACS-13`, `ACS-15` to `ACS-19`). |
| `ACS-05` | The list can be filtered by status, case type, stage and the advocates on the case. |
| `ACS-04` | Opening a case shows its overview without leaving the list; from there the person opens the case ([`view-case.md`](view-case.md)). |
| `ACS-06` | The overview shows the fields in `CSL-30` to `CSL-39`, with two differences. The complainant and accused fields do not say which side the person is on. Pending tasks are the open tasks on the case for the roles the person holds. |

What each case shows:

| ID | Field | Detail |
|---|---|---|
| `ACS-11` | Case number | As in `CSL-10`. |
| `ACS-10` | Case name | As in `CSL-11`. |
| `ACS-15` | Case type | As in `CSL-20`. |
| `ACS-16` | Status | One of the statuses in `CSL-12` other than Pre-registration, since only registered cases are listed. |
| `ACS-12` | Stage | As in `CSL-13`. |
| `ACS-17` | Advocates | As in `CSL-14`. |
| `ACS-13` | Next hearing | As in `CSL-17`. |
| `ACS-18` | Previous hearing | As in `CSL-18`. |
| `ACS-19` | Latest update | As in `CSL-19`. |

### 3.4 Registers

**[OWNER]** The registers are not there at launch (`NAV-51`). Which registers the court keeps, and what each holds, is not decided.

---

## 4. Search

| ID | Requirement |
|---|---|
| `SRC-01` | Search is an item in the navigation panel on both the citizen side (`NAV-20`) and the court side (`NAV-50`). It is not in this version: what search finds has not been defined, and will be defined in a later version. |

---

## 5. Enhancements

- In a later version, Home also offers starting a vakalatnama (`HOM-02`), once Vakalatnama is in the navigation panel (`NAV-26`).
- In a later version, Home also shows the person's week ahead: for each day of the coming week, how many hearings and how many tasks they have.
- In a later version, Home also shows the person's recent cases: the cases they most recently filed or joined, newest first, with what last happened in each.
- In a later version, a person with the Litigant profile alone can ask for an advocate profile from Settings. They give their Bar registration number and a photo of their Bar Council ID card, and an account approver approves it as for a new advocate ([`account-creation.md`](account-creation.md) §5). Once approved, the person has both profiles (`NAV-10`).

  *Not in this version because what the person sees while the request is pending, or
  after it is rejected, has not been worked out.*

---

## 6. Open questions

| ID | Question | Blocking |
|---|---|---|

---

## 7. Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged `navigation` there
appears here automatically. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Navigation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("navigation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=navigation -->

*No rows tagged `navigation` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Navigation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("navigation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=navigation -->

*No rows tagged `navigation` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Navigation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("navigation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=navigation -->

*No rows tagged `navigation` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — Navigation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("navigation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=navigation -->

*No rows tagged `navigation` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

---

## Change log

- v0.96 — 2026-12-31; `STG-08`: moving an account to a new mobile number is an enhancement for a later version, linked to [`account-creation.md`](account-creation.md) §12.
- v0.95 — 2026-12-28; `HRS-46` points to [`cause-list-generation.md`](cause-list-generation.md) §6 for what the download holds and how it is laid out; `Q-31` answered and removed.
- v0.94 — 2026-12-28; `HRS-04`: at launch a courtroom's day is one slot, rather than no slots.
- v0.93 — 2026-12-25; the note giving the reason for a two-day window under the citizen items table is removed: `NAV-22` counts to the next working day.
- v0.92 — 2026-12-25; the courtroom, not the court, is the unit for hearings and cause lists: `HOM-10`, `HOM-20`, `HOM-21`, `HRS-04`, `HRS-05`, `HRS-10`, `HRS-24`, `HRS-27`, `HRS-40`, `HRS-41`, `HRS-43`, `HRS-44` and `Q-31` say courtroom; `CSL-22` and `FLS-13`: the courtroom is shown where the court establishment has more than one courtroom, not by state; `NAV-61`: a Process dispatcher's count includes Errored processes; `NAV-22`: the count uses the next working day, as `HOM-30` does; `HRS-44`: a fixed order, grouped by status, item order within each group; `HRS-45`: last updated and refresh; `HRS-46`: one file per courtroom; `NAV-65`: staff can switch courtroom from Account; `HOM-30`: the next working day is the earliest working day in any courtroom of the establishment; §3.1 says which items cover the courtroom and which the court establishment (court-roles `RLE-02c`); `HRS-41` reworded: each courtroom's cause list is shown separately, in the order set in `HRS-44`.
- v0.91 — 2026-12-25; §2.5 is now Hearings, in place of a calendar: `HRS-01`, `HRS-02`, `HRS-04`, `HRS-05`, `HRS-10`, `HRS-11`, `HRS-20` to `HRS-27` and `HRS-30`; `HRS-40` to `HRS-46` and `HRS-50` to `HRS-55`: the full cause list; new `Q-31` (what the download is); `Q-29` closed: working days are set in [`state-configuration.md`](state-configuration.md) §4; `HRS-27` counts by the cause list's order (cause-list-generation `CLG-04`); `Q-1` closed: the court side has no home page; `HOM-25`: each hearing on Home shows the open pending tasks on its case the person can see. `NAV-23` renamed Hearings. `Q-6` closed; new `Q-30` (hearings before the person's when listings are passed over). §1 lists home and hearings among the screens this document describes.
- v0.90 — 2026-12-24; §2.3 Home written: `HOM-01` to `HOM-04`, `HOM-10` and `HOM-11`, the same for every profile. Starting a vakalatnama, the week ahead and recent cases added to §5 Enhancements. `Q-1` now asks only about the court side. `HOM-10` and `HOM-11` filled out with `HOM-20` to `HOM-22` (Your hearings) and `HOM-30` and `HOM-31` (pending tasks); Your hearings follows the cause list's hearing statuses (order-generation `HRG-01`, `HRG-02`); new `Q-29` (which days are working days). `HOM-01`: full name.
- v0.89 — 2026-12-24; `NAV-22` Take action links to the pending tasks page, [`pending-tasks.md`](pending-tasks.md) §4.
- v0.88 — 2026-12-17; `CSL-04`: bookmarks are for advocates only, and are not a must-have for launch.
- v0.87 — 2026-12-10; §1 Context says what the navigation panel is, that most items link to the PRD that owns their screen, which screens this document describes itself (§2.4, §2.6, §2.7, §2.8, §3.3), and that items not there at launch are in a second table on each side. The opening paragraph above §1 is folded into it.
- v0.86 — 2026-12-10; `STG-14`: the link to office management is in an advocate's Settings only.
- v0.85 — 2026-12-10; `Q-26` removed: what a person is told when no sign-in code can be sent is not a navigation question.
- v0.84 — 2026-12-10; new `NAV-14`: a clerk can be in more than one advocate's office and sees all of them together, with no switching (`Q-3` closed). `NAV-28` Advocate's office is seen by an advocate only (`Q-4` closed). `Q-22` closed: a case before registration can show in both lists, and the status filter leaves it out of the list of cases by default (`CSL-21`).
- v0.83 — 2026-12-10; Vakalatnama (`NAV-26`) moves from Enhancements (§5) to the citizen table of items that come after launch (§2.2).
- v0.82 — 2026-12-10; §3.4 Registers says only that the registers are not there at launch and what they hold is not decided; `RGS-01` withdrawn, `Q-12` closed.
- v0.81 — 2026-12-10; **[OWNER]** §3.3 All cases rewritten to work like the citizen list (§2.4): listed as in `CSL-02` (`ACS-03`); filtered also by advocates (`ACS-05`); opening a case shows its overview, with the fields of `CSL-30` to `CSL-39` (`ACS-04`, new `ACS-06`); new fields Advocates, Previous hearing and Latest update (`ACS-17` to `ACS-19`); Next hearing shows date and purpose (`ACS-13`). Representation, access, courtroom and sharing are not shown. Priority (`ACS-14`) withdrawn; `Q-11` closed.
- v0.80 — 2026-12-10; **[OWNER]** Dashboard and Registers (`NAV-51`) stays one item and comes after launch, with both its parts (§3.2, §3.4); `NAV-77` withdrawn. `Q-12` is no longer blocking.
- v0.79 — 2026-12-10; **[OWNER]** the court dashboard is not there at launch (§3.2): `NAV-51` is now **Registers**, seen by holders of Register viewer; new `NAV-77` **Dashboard**, for holders of Dashboard viewer, in the table of items that come after launch. `Q-10` closed.
- v0.78 — 2026-12-10; `RGS-02` withdrawn: the registers do not include an undated hearings register; cases without a next hearing date are reached from Schedule hearing (`NAV-69`).
- v0.77 — 2026-12-10; `NAV-69` Schedule hearing is seen by holders of Order drafter or Order signer.
- v0.76 — 2026-12-10; **[OWNER]** Search (`NAV-20`, `NAV-50`) moves to the tables of items that come after launch, on both sides; §2.2 gains one. Schedule hearing (`NAV-69`) is an item at launch, to move into the registers later. Approve copy application (`NAV-68`) is an item that comes after launch.
- v0.75 — 2026-12-10; §3.1: Sign (`NAV-66`) and Bulk reschedule hearings (`NAV-67`) move to a second table of items that come after launch.
- v0.74 — 2026-12-10; `NAV-66` Sign and `NAV-67` Bulk reschedule hearings are not there at launch; `NAV-67` leads to the bulk rescheduling flow once it is built. `Q-21` closed.
- v0.73 — 2026-12-10; `NAV-67` Bulk reschedule hearings is seen by holders of the new role Bulk rescheduler ([`court-roles.md`](court-roles.md) §2).
- v0.72 — 2026-12-10; note on `NAV-66`: Sign holds nothing at launch.
- v0.71 — 2026-12-10; `NAV-66` Sign lists documents waiting for the person's signature and is seen by holders of a role that signs one; no document is signed there yet, and each document flow that adds one names its signing role. Forms, bail bonds, witness depositions and evidence are no longer listed. `Q-20` closed.
- v0.70 — 2026-12-10; `NAV-61` count spelled out by role: processes waiting for a Process signer's signature and processes ready for a Process dispatcher to send, summed for someone with both; Envelope receiver and Process reporter are not counted.
- v0.69 — 2026-12-10; `NAV-58` and `NAV-59` also count overdue items; `NAV-59` Review applications is also seen by holders of Order signer.
- v0.68 — 2026-12-10; `NAV-58` Take cognizance is seen by holders of Order drafter or Order signer, and counts cases whose Take Cognizance task is due that day; `NAV-59` Review applications counts applications whose review is due that day. `Q-19` closed.
- v0.67 — 2026-12-10; `NAV-57`: Register cases is not shown to someone who also holds Scrutiny officer, since they register while scrutinising (`SCR-11`).
- v0.66 — 2026-12-10; who sees an item follows the role that does its work: `NAV-57` Register cases, holders of Case registerer; `NAV-62` Sign A-Diary, holders of A-Diary signer. `Q-17`, `Q-18` closed.
- v0.65 — 2026-12-10; `NAV-56`: Scrutinise submitted cases is seen by every holder of Scrutiny officer, including the Punjab & Haryana Ahlmad; `Q-16` closed.
- v0.64 — 2026-12-10; `STG-15`: Settings includes a link to report a problem, leading to whatever the programme team sets up for reporting issues; the report form is no longer described.
- v0.63 — 2026-12-10; `STG-12` and `STG-14`: Settings includes links to templates and to office management; neither is built inside Settings.
- v0.62 — 2026-12-10; `STG-13`: Settings can link to the health dashboard instead of building its own view, if that saves engineering effort.
- v0.61 — 2026-12-10; `STG-14`: for an advocate or a clerk, Settings offers Office management, which opens the office management feature; `STG-16` no longer has a separate office link for advocates.
- v0.60 — 2026-12-10; `STG-13`: Settings links to the health dashboard instead of showing its own view of outside services; `STG-14`: a clerk's Settings links to office management.
- v0.59 — 2026-12-10; `STG-13`: the status of outside services can link to the health dashboard.
- v0.58 — 2026-12-10; `STG-11`: turning email updates off stops every email the product sends the person; `Q-25` closed.
- v0.57 — 2026-12-10; `STG-11`: SMS updates cannot be turned off; email updates can be turned on or off once an email is added. `Q-25` now asks about email only.
- v0.56 — 2026-12-10; `STG-08`: no one-time code is required before the email is changed; engineering may add one.
- v0.55 — 2026-12-10; `STG-07` removed: the advocate does not see the values they asked for. That a request cannot be withdrawn, and only one can wait at a time, moves to `STG-17`.
- v0.54 — 2026-12-10; `STG-07`: an advocate's request to change their details cannot be withdrawn; only one can be waiting at a time.
- v0.53 — 2026-12-10; `STG-01` split: a litigant or clerk changing their name stays in `STG-01`; an advocate asking to change their name and Bar details is now `STG-17`, which with `STG-07` may not be in this version.
- v0.52 — 2026-12-10; §2.7: the table of sections per profile removed; each requirement names the profiles it applies to.
- v0.51 — 2026-12-10; §2.7 Settings rewritten from the dev team's build (dristi-fe-develop PR 129), for the owner's review: sections per profile; `STG-01` an advocate's name and Bar details change on the court's approval; `STG-02` and `STG-03` are for a litigant only; `STG-05` set or change the password by OTP; new `STG-07`–`STG-16` (pending advocate request, email, DSC, language, SMS and email updates, templates, integrations, clerk's offices, report a problem, links). New `Q-25`, `Q-26`.
- v0.50 — 2026-12-10; `CSL-22` and `FLS-13`: the courtroom is shown only in a state with more than one courtroom (today, Gujarat); listed in [`state-configuration.md`](state-configuration.md) §1.1.
- v0.49 — 2026-12-10; new field `CSL-22` Courtroom in the list of cases; `FLS-13` is now Courtroom, in place of Court.
- v0.48 — 2026-12-10; `CSL-02`: cases with the same next hearing date are listed in order of case number, not case name.
- v0.47 — 2026-12-10; `CSL-08` no longer says it is open for discussion.
- v0.46 — 2026-12-10; `NAV-22`: Take action counts pending tasks that are overdue, due today or due in the next 2 days; the number of days is a setting.
- v0.45 — 2026-12-10; `NAV-65` no longer says whether staff can switch courtroom after sign-in; `FLS-18`: corrections are due the day after the filing was sent back; `FLS-06`: no filter by court. Rows that stray Count cells had been added to (`NAV-10`, `NAV-13`, `NAV-68`, `NAV-69`) repaired.
- v0.44 — 2026-12-10; `NAV-55`: Pending orders is also seen by holders of Order signer, who sign orders from it ([`order-generation.md`](order-generation.md) `SGN-02`).
- v0.43 — 2026-12-10; the item tables in §2.2 and §3.1 have a **Count** column saying what each item counts, or None (`NAV-04`); the count text is no longer in Leads to. **Review applications** (`NAV-59`) and **Sign** (`NAV-66`) now show counts.
- v0.42 — 2026-12-10; `NAV-54`: Today's hearings is also seen by holders of Hearing controller and Next hearing setter, and shows no count.
- v0.41 — 2026-12-10; `NAV-52`: All cases is seen by holders of the new role Case viewer ([`court-roles.md`](court-roles.md) §2).
- v0.40 — 2026-12-10; `NAV-51`: Dashboard and Registers is seen by holders of the new roles Dashboard viewer and Register viewer ([`court-roles.md`](court-roles.md) §2); each role shows its own part.
- v0.39 — 2026-12-10; Search stays an item on both sides (`NAV-20`, `NAV-50` restored) and is not in this version on either: what it finds is not defined (`SRC-01`, §4). The Enhancements entry for court-side Search is removed, since §4 now covers both sides.
- v0.38 — 2026-12-10; `SRC-01`: what citizen search finds is not in this version, and will be defined in a later version.
- v0.37 — 2026-12-10; **court-side Search is not in this version**: `NAV-50` and `SRC-02` removed, and court-side Search added to Enhancements (§5); `Q-13` closed. Citizen Search (`NAV-20`, `SRC-01`) stays, with what it finds not yet defined. `NAV-40`, `NAV-41` no longer say where the person switches profile. §3.1 no longer describes its source in the text: the court-side items, and who sees each, follow the owner's list by staff title of 13 November 2026, with each item's role `[DERIVED]` where marked.
- v0.36 — 2026-12-10; §3.3 aligned with the citizen list of cases: `ACS-01` holds every registered case whatever its status; `ACS-02` searches any field shown; new `ACS-05` filters by status, case type and stage; `ACS-03` default order is next hearing date, earliest first, then case name; `ACS-10` links the case title; new fields `ACS-15` Case type and `ACS-16` Status; `ACS-13` reworded.
- v0.35 — 2026-12-10; asking for an advocate profile from Settings (was `STG-04`) moves to Enhancements (§5): what happens while the request is pending, or after it is rejected, is not worked out. `Q-8` closed.
- v0.34 — 2026-12-10; `STG-02`: the address is entered as the address composite in [`efiling.md`](efiling.md) §5, in place of a list of fields.
- v0.33 — 2026-12-10; `FLS-14`: every filing shows the date it was last saved, whatever its status.
- v0.32 — 2026-12-10; `FLS-14` is now Last saved: a draft shows the date it was last saved, in place of its progress and the date by which it should be filed.
- v0.31 — 2026-12-10; what each filing shows (`FLS-11` to `FLS-19`) is written in full sentences; `FLS-12` is the case's active number.
- v0.30 — 2026-12-10; `CSL-11` and `FLS-10`: the case name is the case title as [`efiling.md`](efiling.md) §16.5 composes it.
- v0.29 — 2026-12-10; `FLS-10` renamed Case name, as in the list of cases.
- v0.28 — 2026-12-10; `FLS-06`: the list of filings can be searched by any of the fields each filing shows.
- v0.27 — 2026-12-10; §2.6 links to [`efiling.md`](efiling.md) instead of restating it: `FLS-02` statuses and `FLS-03` actions follow its §4, and `FLS-05` deleting a draft follows `LIFE-14`.
- v0.26 — 2026-12-10; `CSL-35`: with more than one cheque or failed debit, the dishonoured amount is their total.
- v0.25 — 2026-12-10; `CSL-35` is now Dishonoured amount: the cheque amount for a Section 138 case, the failed debit's amount for a Section 25 PSS Act case.
- v0.24 — 2026-12-10; `CSL-33`, `CSL-34`: showing which side the person is on is marked as the owner's decision.
- v0.23 — 2026-12-10; `CSL-33`, `CSL-34` reworded: each says if the person is on that side.
- v0.22 — 2026-12-10; new table in §2.4, what the overview of a case shows (`CSL-30` to `CSL-39`).
- v0.21 — 2026-12-10; case stages and outcomes come from [`case-lifecycle.md`](case-lifecycle.md): `CSL-13` and `ACS-12` link it, the note that no PRD owns them is removed from §2.4, and `Q-5` is closed.
- v0.20 — 2026-12-10; `CSL-12`: new status **Consigned to record room**, Punjab & Haryana only, covering the Consigned to Record Room stage in place of Long pending register; `Q-24` closed.
- v0.19 — 2026-12-10; `CSL-02`: cases are listed by next hearing date, earliest first, then alphabetically by case name; cases with no next hearing date come last. `Q-23` closed.
- v0.18 — 2026-12-10; `CSL-03`: the list can be searched by any of the fields each case shows.
- v0.17 — 2026-12-10; `CSL-12`: the statuses are Pre-registration, Ongoing, Long pending register (where the state has it) and Disposed, each covering one or more case stages, mapped in a new table in §2.4; new `CSL-21`: by default the status filter leaves out Pre-registration. New `Q-24`: which status covers Consigned to Record Room.
- v0.16 — 2026-12-10; §2.4 rewritten: `CSL-02` the order of the list is not decided (new `Q-23`); `CSL-03` covers search only; new `CSL-09` names the filters (status, case type, stage, advocates on the case); new field `CSL-20` Case type.
- v0.15 — 2026-12-10; `CSL-08` notes that it is open for discussion and may change.
- v0.14 — 2026-12-10; `CSL-07` removed: joining a case is reached from the navigation panel (`NAV-27`), not from the list of cases.
- v0.13 — 2026-12-10; `CSL-02`: cases are listed most recently updated first, with no split between live and disposed cases. `CSL-03`: the list can also be searched by case name.
- v0.12 — 2026-12-10; new `CSL-08`: the list of cases holds every case at whatever stage, including cases still being filed, so a case can appear both there and in Filings; the sentence saying a case appears only once it has cleared scrutiny is removed from §2.4. New `Q-22`: whether to show such a case in only one list.
- v0.11 — 2026-12-10; **Cases** is an item in the citizen navigation panel (`NAV-29`): the note questioning it removed and `Q-2` closed.
- v0.10 — 2026-12-10; `NAV-31` renamed **Account and settings**.
- v0.9 — 2026-12-10; new `NAV-13`: every profile sees the same unless a requirement says otherwise; `NAV-23` Calendar for every profile; People renamed **Advocate's office** (`NAV-28`); Vakalatnama is not in this version: `NAV-26`, §2.7 (`VKL-01`, `VKL-02`) and `Q-7` withdrawn, new §5 Enhancements; Settings merged into Account: `NAV-30` withdrawn, `NAV-31` leads to settings; `Q-6` narrowed to what the calendar shows; §2.8–§2.9 renumbered §2.7–§2.8, later sections renumbered.
- v0.8 — 2026-12-10; citizen-side **Search** restored (`NAV-20`); what it finds is not defined yet (`SRC-01`).
- v0.7 — 2026-12-10; no search on the citizen side in this version: `NAV-20` and `SRC-01` withdrawn; §4 now covers court-side search only (`SRC-02`); `Q-2` no longer mentions search.
- v0.6 — 2026-12-10; `NAV-10`: a clerk also has a Litigant profile and can switch to it, as an advocate can; `NAV-12` withdrawn; `Q-3` now asks only about a clerk in more than one office.
- v0.5 — 2026-12-10; `NAV-05` (the panel is the same in every state) withdrawn.
- v0.4 — 2026-12-10; `NAV-01` (when the navigation panel is hidden) and `NAV-03` (hiding an item is not a permission) withdrawn.
- v0.3 — 2026-12-10; the navigation is called the navigation panel throughout.
- v0.2 — 2026-12-09; §3.1 rewritten from the owner's list of court-side items (13 November 2026), by role: Dashboard and Registers are one item (`NAV-51`); Sign process is now Process management (`NAV-61`); new `NAV-66` (Sign), `NAV-67` (Bulk reschedule hearings), `NAV-68` (no Approve copy application), `NAV-69` (no Schedule hearing); new `RGS-02` (undated hearings register); `NAV-53`, `NAV-63`, `NAV-64` and `NAV-70`–`NAV-76` withdrawn; `Q-9`, `Q-14`, `Q-15` closed; new `Q-16`–`Q-21`.
- v0.1 — 2026-12-09; first draft, from the prototype as of 7 December 2026 and the PRDs it links to. Home page not written (`Q-1`).
