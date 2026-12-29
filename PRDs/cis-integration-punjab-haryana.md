# CIS Integration — Punjab & Haryana

**Status:** v0.25 — 2026-12-29; §1.4 rewritten as the owner's judgment calls, each explained. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the integration with CIS

What DRISTI sends to and receives from CIS, the court's case-management software, in
Punjab & Haryana, and when. Gujarat's is in [`cis-integration-gujarat.md`](cis-integration-gujarat.md). Which numbers CIS generates, and their formats, are in
[`case-numbers.md`](case-numbers.md).

How the data gets from DRISTI into CIS, and who is responsible for it, is in §1.1.

The CIS fields in §3 are those of Punjab & Haryana's CIS, as filled in by PUCAR's CIS
scripts for Panchkula (§1.2). Where a row says what CIS requires, that was checked against a
copy of Panchkula's CIS 4.0, with its data as of 15 April 2026.

---

## 1. Context

CIS (Court Information System, version 4.0) is maintained by NIC and used in district
courts. It records case details, registration, case status, and orders and judgments.
Each court runs its own CIS instance, which syncs to NJDG (National Judicial Data Grid).
`[CURRENT]`

DRISTI does not replace CIS. CIS remains the court's official record and the route by
which case data reaches NJDG. DRISTI runs the case workflow, and court staff work in
DRISTI alone, without also entering the same data in CIS.

*NJDG must keep receiving complete data for every case, and CIS is the only route to it.*

Kerala does not integrate with CIS.

### 1.1 How CIS is kept in sync

DRISTI does not write to CIS directly.

*PUCAR has no permission to write to CIS, and giving it is not for the court alone: NIC,
which maintains CIS, would also have to agree. Opening CIS to other systems is for the
court to take up with NIC, not PUCAR.*

The court is responsible for keeping CIS in step with DRISTI. DRISTI's part stops at the
data: it makes sure it holds everything CIS needs, and exchanges that data through two
files whose formats are defined as part of this work:

- The **export file**: the data DRISTI hands over for CIS.
- The **import file**: what CIS sends back, such as the numbers it generates, for DRISTI
  to read in.

Between the two sit PUCAR's CIS scripts (§1.2). Court staff download the export file and
the scripts from DRISTI and run the scripts themselves. The scripts write the export
file's data into the right fields of the right CIS modules, copy files such as orders and
case files into CIS, and produce the import file.

Every touchpoint in §3 works this way. What DRISTI sends to CIS goes in the export file,
and reaches CIS when court staff next run the scripts. What DRISTI gets from CIS, such as
the numbers CIS generates and the status of a process, comes back in the import file of
that run, and DRISTI records it when it reads that file in.

CIS's own update of NJDG is run by the court and is outside DRISTI.

### 1.2 PUCAR's CIS scripts

PUCAR wrote a set of scripts that enter §138 cases into Punjab & Haryana's CIS at
Panchkula, to find out what CIS takes at each step: the folder `uploader/V3` in
[`pucardotorg/cis-integration`](https://github.com/pucardotorg/cis-integration). They
are a test of CIS, not part of DRISTI. The CIS fields in §3, and what §3 says "the CIS
scripts" send, come from them.

They work as a court clerk's browser would. A script signs in to CIS through its normal
sign-in page, opens the CIS screen for the step, and sends the screen's fields to CIS
under CIS's own field names, as the screen itself does when the clerk saves it. CIS then
does what it does for a clerk: it generates the filing number and the CNR, and the
script reads what CIS sends back.

The steps run in this order, each as its own script: filing, allocation, selecting the
court, scrutiny objections, registration, case proceedings (a hearing or a disposal),
uploading orders, and making, uploading and publishing a process. Other scripts only read
from CIS: the proceedings of a case, the status of a process, and an advocate's CIS code.

Today, the data each step sends is written by hand in JSON files in the repository's `Data`
folder; the scripts do not read from DRISTI. Between steps, a script builds the next
step's file from what CIS sent back at the step before.

Two limits matter when reading §3:

- Some values in the scripts are fixed or test values. What the scripts send is a record
  of what CIS accepted, not of what DRISTI should send.
- When run against a CIS on the operator's own machine that answers "Server busy", the
  filing script writes the case straight into CIS's database with fixed values. A filing
  made that way does not show that CIS accepted the data.

The scripts do not cover a change of the case's stage or the decision of an application.

### 1.3 Work left

Once the open questions in §3 and §4 are answered, the work left is:

- The scripts are updated to send what this PRD settles. This includes setting who each process is for (`CIF-106`), which the process script does not do today, and reading back every detail of each NSTEP report (`CIS-03a`).
- The export file's format is defined, and DRISTI produces the export file.
- The import file's format is defined, the scripts produce it, and DRISTI reads it in.
- The scripts are documented: how to run them, and how to read and act on the errors
  they report.

`[OWNER]` Court staff are likely to run the scripts as a batch at the end of each day.

### 1.4 Decisions on how data is sent

The owner's judgment calls on what DRISTI sends to CIS and how its data is represented
there. Each is written in full in the row or section named.

- **Scrutiny never waits for CIS.** CIS takes a scrutiny result only for a case it has already filed, and needs the case's filing number for it. The scripts run once a day, so a case can be scrutinised in DRISTI before the scripts have filed it in CIS. When that happens, the scripts first file the case, then record the scrutiny result in the same run, using the filing number CIS has just given it (`CIS-23`).
- **Applications are not sent**, neither when they are filed nor when they are decided. The order that decides an application goes to CIS like any other order (§3.6.3).
- **Only process sent through Police (NSTEP) goes to CIS.** That process reaches NSTEP through CIS: the scripts create and publish it in CIS, and CIS passes it on. Process sent any other way stays in DRISTI. Everything NSTEP reports back about a process comes into DRISTI (§3.7, `CIS-03a`).
- **Fields CIS does not require are not sent**, even where DRISTI has the data, such as the date of offence, the cause of action and the relief (§3.8).
- **The amount is the court fee, not the amount in dispute.** CIS has one amount field. In Panchkula, clerks fill it with the court fee in almost every §138 case, so DRISTI sends the Court Fee charged on the case (`CIF-04`, `CIF-53`).
- **Institutions are matched to CIS's list by name.** CIS links each institutional party to an entry in the court's own list of organisations. The scripts match the institution's name against that list, ignoring case and treating "Limited" and "Ltd" as the same. Where there is no match, the scripts add the institution to the list, even if that creates a near-duplicate of an entry already there (`CIF-18`).
- **Organisation type is the nearest CIS type.** When the scripts add an institution to CIS's list, CIS asks for its type. Each type of institution goes as the nearest CIS type: for example, Bank as Other Banks, and Public Sector Undertaking as State Government Corporations. What to send for an unlimited company, an LLP, an HUF or an NGO, which have no match, is still open (`CIF-105`).
- **Assigning the case to a court, when it is filed.** CIS records the date each case was assigned to a court, and a first date with a purpose. DRISTI has no hearing at that point, so the day the case is filed in CIS is sent as both dates, with the purpose 6 Appearance. This is what Panchkula's clerks usually do (`CIS-22`).
- **Next date at registration.** When a case is registered, CIS records the date the case is next listed before the court, and what for. DRISTI sets no hearing at registration, so the registration date itself is sent as that date, as Panchkula's clerks almost always do. The purpose is 99 Summoning of accused: the next step in the case is cognizance and summoning the accused, and CIS has no purpose for cognizance (`CIF-54`).
- **Settled goes as 27 Dismissed as withdrawn being fully satisfied.** CIS has no disposal type for a settled case; this is the nearest (`CIF-86`).

### 1.5 Changes to other PRDs for CIS

Data CIS requires that DRISTI did not collect or record, and the PRDs changed so that it does:

| Data | Changed in | For |
|---|---|---|
| Gender: mandatory for an individual complainant; asked for each individual accused and each person responsible for an institution accused | [`efiling.md`](efiling.md) v50.64 (`LIT-5a`, `ACC-2a`, `ACC-14a`); [`application-lifecycle.md`](application-lifecycle.md) v53, Edit Litigant Details | `CIF-17`, `CIF-21` |
| Whether the case was contested or uncontested, on Judgement and Dispose case | [`order-template-catalogue.md`](order-template-catalogue.md) (46), #15 and #32 | `CIF-87` |

---

## 2. Touchpoints at a glance

The points in a case's life where DRISTI and CIS exchange data, in the order a case
usually meets them.

| Touchpoint | What is exchanged |
|---|---|
| Case submitted (§3.1) | Sends the filing fields (`CIS-12`) and allocates the case (`CIS-22`); gets the CIS filing number and CNR (`CIS-01`) |
| Scrutiny completed (§3.2) | Sends the scrutiny result (`CIS-23`) |
| Case registered (§3.3) | Sends registration and party details (`CIS-05`); gets the case number (`CIS-02`) |
| Case stage changes (§3.4) | Nothing is sent: the next hearing's purpose shows the stage |
| Hearing held (§3.5) | Sends the hearing's date, who was present and the next hearing (`CIS-07`) |
| Order takes effect: every order (§3.6.1) | Sends the order (`CIS-08`) |
| Order takes effect: Cognizance (§3.6.2) | Nothing is sent separately (§3.4) |
| Order takes effect: Application action (§3.6.3) | Nothing is sent: applications are not sent to CIS |
| Order takes effect: Disposal (§3.6.4) | Sends the disposal details and how the case ended (`CIS-11`) |
| Process sent (§3.7) | Process sent through NSTEP goes to CIS (`CIS-03`); its process number (`CIS-24`) and status (`CIS-03a`) come back. Process sent any other way is not sent to CIS |

---

## 3. Touchpoints

Each touchpoint says what DRISTI sends to CIS and what it gets back. Where something is not
known yet, a `[GAP]` row holds its place.

Each touchpoint's fields are in two tables. **Settled** lists the fields DRISTI sends, with where each value comes from or how it is worked out; e-filing fields are those of
[`efiling.md`](efiling.md). **Still open** lists the rest, each with what is open and how to
resolve it, and one of three kinds: *CIS check*, where only information from CIS is missing
(its codes, or what a field means or accepts); *Possible DRISTI change*, where DRISTI may
have to collect or record data it does not today; and *Owner decision*, where DRISTI has the
data but which value to send is not decided. A field takes the kind of the furthest step it
may need. Every field has an ID. §4.4 lists the open fields by kind. The CIS fields DRISTI does not send are in §3.8.

### 3.1 Case submitted

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-12` | When a case is submitted, DRISTI sends CIS the fields below, so that CIS generates the filing number and CNR. |
| `CIS-22` | Once CIS has filed the case, DRISTI allocates it in CIS to the court it was filed in. `[OWNER]` The allocation date and the first date are both the day the case is filed in CIS, and the first date's purpose is 6 Appearance, as Panchkula's clerks mostly do. |

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-01` | Case type | For a Section 138 case: NACT (Negotiable Instruments Act) |
| `CIF-02` | Act and section | For a Section 138 case: Negotiable Instruments Act, section 138 |
| `CIF-03` | Filing date and time | When the case is submitted |
| `CIF-05` | Complainant: name | `LIT-4`; for an institution, `LIT-18` |
| `CIF-06` | Complainant: age | `LIT-5`, for an individual; an institution has no age |
| `CIF-07` | Complainant: mobile | `LIT-3`, for an individual |
| `CIF-08` | Complainant: address | `LIT-7`; for an institution, `LIT-21` |
| `CIF-09` | Complainant: party in person | `LIT-1` |
| `CIF-10` | Number of further complainants | The number of complainants on the case, less one |
| `CIF-11` | Accused: name | `ACC-2`; for an institution, `ACC-5` |
| `CIF-12` | Accused: address | The accused's first address (`ACC-8…12`) |
| `CIF-13` | Number of further accused | The number of accused on the case, less one |
| `CIF-14` | Advocate: name and bar registration number | `ADV-4` and `ADV-3` |
| `CIF-15` | Cause of action: date | `JUR-9` |
| `CIF-16` | Police or private complaint, and police station | A private complaint; the police station is left empty |
| `CIF-23` | Complainant: email; for an institution, mobile and email | `LIT-6`; for an institution, `LIT-19` and `LIT-20`, when DRISTI has them. CIS does not require them. A mobile number must have 10 digits |
| `CIF-24` | Accused: mobile and email | `ACC-6` and `ACC-7`, when DRISTI has them. **[OWNER]** Where there are several, the first. CIS does not require them. A mobile number must have 10 digits |
| `CIF-25` | Case type, and act and section, for a PSS Act case | Case type COMA (Complaint Act); act: Payment and Settlement Systems Act, 2007 (CIS code 776); section 25, sent as text |
| `CIF-04` | Amount | `[OWNER]` The Court Fee charged on the case ([`payment-logic.md`](payment-logic.md) §3.3), not the amount in dispute. In Panchkula, CIS's amount field holds the court fee in almost every Section 138 case, most often ₹10 |
| `CIF-17` | Complainant: gender | `LIT-5a`, for an individual. CIS's codes: 1 Male, 2 Female; `[DERIVED]` 3 Other |
| `CIF-21` | Accused: gender | `ACC-2a`, for an individual; for each person responsible for an institution accused, `ACC-14a`. Codes as for `CIF-17` |
| `CIF-18` | Complainant and accused: institution | `[OWNER]` CIS's ID for the organisation. CIS links each institutional party to an entry in the court's own list of organisations, not to a type. The scripts find the entry by matching the institution's name (`LIT-18`, `ACC-5`) against that list, ignoring case and treating "Limited" and "Ltd" as the same. Where there is no match, the scripts add the organisation to the court's list, as a clerk would, and use the new entry. CIS requires its name and its CIS organisation type (`CIF-105`); the scripts also send the address, mobile and email DRISTI has. A near-duplicate entry in CIS's list is accepted |
| `CIF-105` | Organisation type, for an organisation the scripts add to CIS's list (`CIF-18`) | `[OWNER]` The CIS type matched to the institution's type (`LIT-17`, `ACC-4`) in the table below |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-19` | Advocate: CIS advocate code | Possible DRISTI change | CIS has its own code for each advocate, separate from the bar registration number. (1) Check whether looking up CIS's code by the bar registration number (`ADV-3`) always finds the advocate. (2) If it can fail, decide what DRISTI does then. (3) If nothing else resolves it and CIS requires the code, one option is to change advocate registration on DRISTI ([`account-creation.md`](account-creation.md) §5.1) so that the code is added there |

**Organisation types** `[OWNER]` (`CIF-105`). Each type of institution is sent as the CIS organisation type below.

| Type of institution | CIS organisation type |
|---|---|
| Public limited company | 23 Public Limited Companies |
| Private limited company, One-person company | 24 Private Limited Companies |
| NBFC | 17 Finance Companies |
| Cooperative Societies | 20 Cooperative Societies |
| Bank | 15 Other Banks |
| Public Sector Undertaking (PSU) | 7 State Government Corporations |
| Unlimited company, Limited liability partnership, Sole Proprietorship, Hindu Undivided Family (HUF), Partnership, NGO | `[GAP]` Not decided. CIS requires a type and has no "Other" or general type |

*The type only labels the organisation in CIS's list; an approximate one is accepted.*

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-01` | When the scripts have filed the case in CIS, DRISTI reads the CIS filing number and the CNR from the import file and records them against the case (case-numbers `CNO-14a`, `CNO-14b`). DRISTI's own filing number, given when the draft was created, stays the case's active number (case-numbers `CNO-14`, `CNO-16`). |

### 3.2 Scrutiny completed

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-23` | When scrutiny is completed, DRISTI sends CIS the scrutiny result, with the fields below. `[OWNER]` Where the case is not yet filed in CIS when scrutiny is completed, the scripts file it and record its scrutiny result in the same run, using the filing number and CNR CIS has just generated. The scrutiny result does not wait for DRISTI to read them in. |

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-30` | Whether there were objections | Whether the case was sent back ([`scrutiny-registration.md`](scrutiny-registration.md) §5, `SCR-06`) |
| `CIF-31` | Scrutiny date | When the scrutiny officer sent the case back or forwarded it |
| `CIF-32` | Date returned | When the case was sent back |
| `CIF-33` | Date resubmitted | When the filer resubmitted the case |
| `CIF-34` | Objection description | The officer's comments on the fields, sections and documents marked as errors ([`scrutiny-registration.md`](scrutiny-registration.md) §5); where there is more than one, they are joined into one text with a separator |
| `CIF-35` | CNR or filing number | What DRISTI read from CIS (`CIS-01`); where the case is filed in CIS in the same run, what CIS has just generated (`CIS-23`) |
| `CIF-40` | Forward for registration | Yes when the scrutiny officer forwards the case; no when the case is sent back |
| `CIF-36` | Each round of scrutiny | `[OWNER]` Every round, each with its own dates and objection text |
| `CIF-39` | Date received again | `[OWNER]` The date resubmitted (`CIF-33`) |

**Still open:** none.

### 3.3 Case registered

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-05` | When the case is registered, DRISTI sends CIS the fields below. |

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-41` | Registration date | When the case is registered |
| `CIF-42` | Each complainant and accused: name and address | Complainant: name `LIT-4` and address `LIT-7`; for an institution, `LIT-18` and `LIT-21`. Accused: name `ACC-2`, for an institution `ACC-5`, and the accused's first address (`ACC-8…12`) |
| `CIF-43` | Complainant: mobile | `LIT-3`, for an individual |
| `CIF-44` | Complainant: age | `LIT-5`, for an individual; an institution has no age |
| `CIF-45` | Each complainant and accused: pincode | The address ([`efiling.md`](efiling.md) §5) |
| `CIF-46` | Complainant's advocate: name and bar registration number | `ADV-4` and `ADV-3` |
| `CIF-47` | Accused's advocate: name and bar registration number | The accused's advocate, where one is on the case ([`join-a-case.md`](join-a-case.md)) |
| `CIF-49` | Police or private complaint, and police station | A private complaint; the police station is left empty |
| `CIF-50` | Cause of action: date | `JUR-9` |
| `CIF-51` | Filing date and time | When the case was submitted |
| `CIF-52` | Act and section | For a Section 138 case: Negotiable Instruments Act, section 138 |
| `CIF-53` | Amount and jurisdiction value | Amount: as at filing (`CIF-04`). Jurisdiction value: none, as at filing (`CIF-103`) |
| `CIF-56` | Case location: state, district and taluka | `[OWNER]` The court's CIS codes for its state, district and taluka, stored with each court in DRISTI ([`state-configuration.md`](state-configuration.md) §1.10) and given to the scripts. Each court's CIS records its own codes for its establishment, so they are taken from there when the court is set up. Panchkula: state 6 (Haryana), district 1 (Panchkula), taluka 2 (Panchkula) |
| `CIF-65` | Complainant's email and an institution's mobile and email; accused's mobile and email | As at filing (`CIF-23`, `CIF-24`) |
| `CIF-67` | Act and section for a PSS Act case | As at filing (`CIF-25`) |
| `CIF-54` | Listing date and purpose | `[OWNER]` The registration date, with purpose 99 Summoning of accused |
| `CIF-57` | Complainant: gender | As at filing (`CIF-17`) |
| `CIF-59` | Accused: age and gender | Age: none, as at filing (`CIF-20`). Gender: as at filing (`CIF-21`) |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-58` | Each advocate: CIS advocate code | Possible DRISTI change | The same data as `CIF-19`, resolved the same way. CIS does not require it at registration |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-02` | When the scripts have registered the case in CIS, DRISTI reads its case (registration) number from the import file and records it against the case (case-numbers `CNO-15`). |

### 3.4 Case stage changes

`[OWNER]` Nothing is sent to CIS when the case's stage changes. Punjab & Haryana's CIS has
no case stages in use: the purpose of the next hearing, which DRISTI sends after every
hearing (`CIF-74`), shows where the case is.

### 3.5 Hearing held

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-07` | For each hearing, DRISTI sends CIS the fields below. Hearings and their states are in [`order-generation.md`](order-generation.md) §10. |

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-68` | Date of the hearing | The hearing |
| `CIF-69` | Who was present | Attendance ([`order-generation.md`](order-generation.md) §9.1) |
| `CIF-70` | Next hearing date | The next hearing ([`order-generation.md`](order-generation.md) §9.2) |
| `CIF-71` | Business: what was done at the hearing | The diary entry of the order linked to the hearing ([`order-generation.md`](order-generation.md) `PUB-04`: the Summary) |
| `CIF-72` | Each accused: whether they appeared | Attendance ([`order-generation.md`](order-generation.md) §9.1) |
| `CIF-73` | Whether the case is adjourned sine die | Yes when the order linked to the hearing records that the case is *Not listed again* ([`order-generation.md`](order-generation.md) §9.2) and does not dispose of the case; otherwise no |
| `CIF-75` | Each accused: the process issued to them, with its date | The summons or warrant issued to that accused by the order linked to the hearing, with the order's date, as CIS's code: 1 bailable warrant, 2 non-bailable warrant, 3 summons. Where more than one was issued, the latest. Any other process type: none. `[DERIVED]` The codes' labels are in CIS's encrypted code; they are read from Panchkula's data, where each code matches the processes CIS made for that accused that day |
| `CIF-77` | Whether the hearing was held by video conference | Always no |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-74` | Next hearing's purpose | CIS check | DRISTI has the next hearing's purpose ([`order-generation.md`](order-generation.md) §9.2). It is sent as the CIS purpose matched to it in the table below. Still to verify, with the court or by someone who uses CIS. Needs matching: Condonation of delay; Admission; Delay condonation and admission; Cognizance; For reports; Execution. Candidate CIS purposes: 2 Office report; 4 Preliminary hearing; 27 Consideration; 99 Summoning of accused; 107 Preliminary evidence; 113 Consideration on interim application/s; 120 Awaiting further orders; 128 Execution of bailable warrant; 129 Execution of non bailable warrants |

**Hearing purposes** `[OWNER]` (`CIF-74`). DRISTI's list of hearing purposes
([`order-template-catalogue.md`](order-template-catalogue.md), *Master data*) does not have to
match CIS's; each DRISTI purpose is sent as the CIS purpose below.

| DRISTI purpose | CIS purpose |
|---|---|
| Appearance | 6 Appearance |
| Bail | 108 Consideration on bail application |
| Plea | 90 Consideration on notice of accusation |
| Evidence of the complainant | 110 After charge evidence |
| Examination of the accused under S. 351 BNSS | 92 Statement of accused u/s 313 Cr.P.C. |
| Evidence of the accused | 93 Defence evidence |
| Arguments | 94 Final argument |
| Judgement | 46 Judgement |
| ADR | 26 Reference to ADRM/Mediation |
| Mediation | 26 Reference to ADRM/Mediation |
| Warrant | 100 Bailable warrant of accused, or 101 Non bailable warrant of accused, from the warrant type of the warrant the order issues ([`order-template-catalogue.md`](order-template-catalogue.md) #10) |
| Review application | 113 Consideration on interim application/s |
| To issue order | 47 Order |
| Condonation of delay, Admission, Delay condonation and admission, Cognizance, For reports, Execution | Not matched yet (`CIF-74`) |

### 3.6 Order takes effect

An order takes effect when it is signed and its order data is complete
([`order-generation.md`](order-generation.md) `CMP-04`). Every order goes to CIS (§3.6.1).
Some order items also change what goes to CIS or what comes back (§3.6.2 to §3.6.4); the
order items are listed in [`order-template-catalogue.md`](order-template-catalogue.md).

#### 3.6.1 Every order

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-08` | When an order takes effect, DRISTI sends it to CIS with the fields below. |

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-79` | Case | The case's CNR and its CIS case number (`CIS-02`) |
| `CIF-80` | Order date | The order. CIS numbers each case's orders itself |
| `CIF-81` | Document type | Copy of judgment (CIS code 6) for an order with Judgement in it; copy of order (8) for any other |
| `CIF-82` | Signed order | The signed order document |

#### 3.6.2 Cognizance

The order item Cognizance (#14). Nothing is sent to CIS for it separately: CIS learns of it through the next hearing's purpose (§3.4).

#### 3.6.3 Application action

`[OWNER]` Applications are not sent to CIS: neither the filing of an application nor its
decision. The order that decides an application goes to CIS like every other order (§3.6.1).

#### 3.6.4 Disposal

The order items that dispose of the case: Judgement (#15) and Dispose case (#32), whatever
its disposal type — the triggers of the Post-Judgement and Post-Disposal stages in [`case-lifecycle.md`](case-lifecycle.md) §3.

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-11` | When the case is disposed of, DRISTI sends CIS the fields below. |

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-83` | Date of decision | The date of the order that disposes of the case |
| `CIF-84` | Who was present | Attendance ([`order-generation.md`](order-generation.md) §9.1) |
| `CIF-85` | Business | The diary entry of the order that disposes of the case ([`order-generation.md`](order-generation.md) `PUB-04`: the Summary) |
| `CIF-86` | Disposal type | The CIS disposal type matched to the case outcome ([`case-lifecycle.md`](case-lifecycle.md) `LCY-13`) in the table below |
| `CIF-87` | Contested or uncontested | `[Contested]` on the Judgement or Dispose case order item ([`order-template-catalogue.md`](order-template-catalogue.md) #15, #32) |

**Still open:** none.

**Disposal types** `[OWNER]` (`CIF-86`). Each case outcome is sent as the CIS disposal type below.

| Case outcome | CIS disposal type |
|---|---|
| Convicted | 24 Convicted |
| Acquitted | 25 Acquitted |
| Withdrawn | 34 Dismissed as of withdrawn |
| Settled | 27 Dismissed as withdrawn being fully satisfied |
| Transferred | 1 Transfer |
| Abated | 29 Proceedings dropped/abated |
| Dismissed | `[DERIVED]` 1005 Dismissed |

### 3.7 Process sent

`[OWNER]` Only process sent through NSTEP goes to CIS. Process sent any other way (post, SMS,
email, by hand) is not sent to CIS, nor is its status.

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-03` | Process sent through NSTEP ([`process.md`](process.md) §6.2, Police (NSTEP)) goes to CIS like everything else DRISTI sends (§1.1): the scripts create the process in CIS with the fields below, upload the signed process and publish it, and CIS sends it on to NSTEP. `[OWNER]` NSTEP delivers it to the police. A court's own bailiffs serve process through DRISTI itself (By hand, [`process.md`](process.md) §6.2), not through NSTEP. |

Fields sent with process through NSTEP (`CIS-03`).

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-88` | Recipient | The person the process is addressed to |
| `CIF-89` | Act and section | For a Section 138 case: Negotiable Instruments Act, section 138 |
| `CIF-90` | Next date | The date of the hearing the process is issued for |
| `CIF-91` | Signed process | The signed process document |
| `CIF-96` | Act and section for a PSS Act case | As at filing (`CIF-25`) |
| `CIF-94` | Address | `[OWNER]` The address chosen for the process, as text, with CIS's codes for its state, district and police station. The police station is the one entered for the process ([`process.md`](process.md) `PRC-03`). CIS requires only the text; the codes are sent in case NSTEP uses them to route the process. `[GAP]` The police station list for Punjab & Haryana is still open ([`efiling.md`](efiling.md) `Q-8`) |
| `CIF-106` | Who the process is for | `[OWNER]` Set from the process's delivery channel ([`process.md`](process.md) §6.2): process sent by Police (NSTEP) is marked for the officer in charge of the police station. Only that channel is sent to CIS today (§3.7). `[DERIVED]` CIS's stored code for it is not confirmed |
| `CIF-93` | Process type | The CIS code matched to the process type in the table below; the scripts look up CIS's other settings for the type themselves |

**Still open:** none.

**Process types** `[OWNER]` (`CIF-93`). Each process type is sent as the CIS code below.

| DRISTI process type | CIS code |
|---|---|
| Summons to an accused | 2000041 Summons to an accused 138 |
| Summons to a witness | 2000020 Summons to witness |
| Bailable warrant against an accused | 2000049 Bailable warrants at the first instance |
| Non-bailable warrant against an accused | 2000042 Warrant of arrest of accused 138 |
| Bailable warrant against a witness | 2000050 Bailable warrants of arrest of witness |
| Non-bailable warrant against a witness | 2000068 Non-bailable warrant of arrest of witness |
| Proclamation of an accused | 200003 Proclamation requiring the appearance of a person accused |
| Attachment | 200007 Order authorising an attachment by the district magistrate or collector |
| Notice (Form 54, Notice to Respondent) | 2000054 Notice to Respondent |

Notice and attachment cannot go by Police (NSTEP) ([`process.md`](process.md) §6.3), so they do not reach CIS today; their codes are listed for when process sent by other channels goes to CIS.

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-24` | When the scripts have created the process in CIS, DRISTI reads CIS's process number from the import file and records it against the process. |
| `CIS-03a` | The status of process sent through NSTEP comes back from CIS in the import file each time the scripts run, and DRISTI records it in the case ([`process.md`](process.md) §6.2). `[OWNER]` Everything CIS holds about each report comes back: whether it was served, the date of service, the reason, the full remark written by whoever served it (the service or execution report), who served it and from which office, where CIS names them, the NSTEP status, the dates the process was published and allocated, whether the report was accepted or rejected in CIS and the remark on a rejection, and the photo or signature file, where CIS holds one. Where each goes in DRISTI is in the table below. |

**Where each detail goes** (`CIS-03a`, [`process.md`](process.md) §3.2).

| From CIS | In DRISTI |
|---|---|
| Served or not served | The process's status, from the statuses table below |
| Date of service | The status date of the outcome |
| Reason | The reason (`DSP-09`), from the reasons table below |
| Photo or signature file | The supporting file (`DSP-08`) |
| Remark, how it was served, who served it, the office, the dates published and allocated, and the NSTEP status | `[OWNER]` One comment (`DSP-08`), in this order, leaving out any that are empty: the remark · How served: … · Served by: …, the office · Published: the date · Allocated: the date · NSTEP status: … |
| Accepted or rejected in CIS, and the remark on a rejection | `[OWNER]` A report the court rejects in CIS sets the process to Errored ([`process.md`](process.md) `DSP-11`), with the rejection remark as its comment; the process may then be resent. An accepted report changes nothing further. Panchkula's CIS has never recorded either |

**Statuses from NSTEP** (`CIS-03a`). Each report from NSTEP says served or not served, with a reason.

| From CIS | In DRISTI ([`process.md`](process.md) §10.1) |
|---|---|
| Published | No change: the process stays Sent. `[OWNER]` If the scripts cannot create or publish the process in CIS, it becomes Errored (process `DSP-11`) |
| Allocated | No change: the process stays Sent |
| Served | Delivered; for a warrant or proclamation, Executed. `[OWNER]` How it was served (on the party, a family member, by affixing, through a messaging app and so on) goes in the comment (see the table above) |
| Not served | Not delivered; for a warrant or proclamation, Not executed, with the reason below |

| Reason from NSTEP | Reason in DRISTI ([`process.md`](process.md) §13.2) |
|---|---|
| Not found at the given address, wrong address, address incorrect, address changed, not residing, incomplete particulars | Address not found, for a warrant too |
| Door locked, nobody at the address | Door locked, for a warrant too |
| Person not available, gone abroad, no responsible person | Person not present, for a warrant too |
| Refused | Delivery refused, for a warrant too |
| Absconding, avoiding service | Absconding |
| `[OWNER]` No attempt was made: short date, not allocated in time, insufficient time, received after the returnable date, law and order duty | Other |
| Anything else, including dead, transferred or retired, does not pertain | Other |

### 3.8 Fields not sent

The CIS fields DRISTI does not fill in, and why. CIS saves the record without them.

| ID | Touchpoint | Field | Why it is not sent |
|---|---|---|---|
| `CIF-103` | Case submitted (§3.1) | Jurisdiction value | CIS does not require it at filing |
| `CIF-20` | Case submitted (§3.1) | Accused: age | DRISTI does not collect it, and CIS does not require it |
| `CIF-22` | Case submitted (§3.1) | In the local language: each party's name and address, the cause of action text and the relief | `[OWNER]` The local language is not needed in Punjab & Haryana. Panchkula's CIS has none set |
| `CIF-26` | Case submitted (§3.1) | FIR number | The case is a private complaint (`CIF-16`) |
| `CIF-27` | Case submitted (§3.1) | Date of offence | `[OWNER]` CIS does not require it |
| `CIF-28` | Case submitted (§3.1) | Cause of action: text | `[OWNER]` CIS does not require it |
| `CIF-29` | Case submitted (§3.1) | Relief | `[OWNER]` CIS does not require it |
| `CIF-104` | Case submitted (§3.1) | Fee paid | CIS does not require it |
| `CIF-38` | Scrutiny completed (§3.2) | Objections in the local language | CIS does not require them |
| `CIF-48` | Case registered (§3.3) | FIR number, year and date | The case is a private complaint |
| `CIF-60` | Case registered (§3.3) | Each complainant and accused: taluka | CIS does not require it |
| `CIF-61` | Case registered (§3.3) | Each complainant and accused: salutation | CIS does not require it |
| `CIF-62` | Case registered (§3.3) | Each complainant and accused: father's or husband's name, and which of the two | CIS does not require them |
| `CIF-63` | Case registered (§3.3) | Each complainant and accused: nationality | CIS does not require it |
| `CIF-64` | Case registered (§3.3) | In the local language: each complainant's and accused's name and address, and the cause of action text | As at filing (`CIF-22`) |
| `CIF-55` | Case registered (§3.3) | Each complainant and accused: state and district | `[OWNER]` CIS does not require them |
| `CIF-66` | Case registered (§3.3) | Date of offence, cause of action text and relief | As at filing (`CIF-27`, `CIF-28`, `CIF-29`) |
| `CIF-78` | Hearing held (§3.5) | The hearing's outcome and, where it is adjourned, the reason | CIS does not require them. In Panchkula, an adjournment reason is recorded for under 3% of hearings |
| `CIF-76` | Hearing held (§3.5) | Each accused: status of their examination under section 313 CrPC / section 351 BNSS | CIS does not require it. In Panchkula, of about 8,700 hearings listed for the examination of the accused, fewer than 800 have the status recorded |
| `CIF-92` | Process sent (§3.7) | Amount | CIS fills it from the case |
| `CIF-102` | Process sent (§3.7) | Cause of action: text | CIS does not require it |
| `CIF-95` | Process sent (§3.7) | Date of offence | CIS does not require it |

---

## 4. Open questions

### 4.1 Master data from CIS

Lists of values that DRISTI has to take from CIS, or match to CIS, before it can send data.

None open.

### 4.2 Fields to send

Questions about the fields DRISTI sends to CIS.

None open.

### 4.3 Other open questions

None open.

### 4.4 Open fields by kind

The fields in §3 that are still open, by kind (§3). A field that CIS asks for at more than one touchpoint is counted once, under the row that says how it is resolved.

| Kind | Fields | Count |
|---|---|---|
| CIS check | `CIF-74` | 1 |
| Possible DRISTI change | `CIF-19` (also `CIF-58`) | 1 |
| Owner decision | `CIF-105`, for Unlimited company, Limited liability partnership, Sole Proprietorship, HUF, Partnership and NGO | 1 |

---

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`cis-integration-punjab-haryana` there appears here automatically. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — CIS Integration — Punjab & Haryana
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("cis-integration-punjab-haryana")
```

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — CIS Integration — Punjab & Haryana
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("cis-integration-punjab-haryana")
```

### Notifications

```superhuman-view
name: Notifications — CIS Integration — Punjab & Haryana
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("cis-integration-punjab-haryana")
```

### Events

```superhuman-view
name: Events — CIS Integration — Punjab & Haryana
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("cis-integration-punjab-haryana")
```

---

## Change log

- v0.25 — 2026-12-29; §1.4 rewritten as the owner's judgment calls on what is sent and how, each with its reason: added scrutiny never waiting for CIS (`CIS-23`), fields not sent (§3.8) and Settled (`CIF-86`); removed gender, contested or uncontested (both in §1.5), several mobiles and scrutiny rounds. The case-stage rule in §3.4 is now marked `[OWNER]`.
- v0.24 — 2026-12-23; §1.1: every touchpoint goes through the export and import files, reaching CIS when court staff next run the scripts and coming back in that run's import file. `CIS-03`: process sent through NSTEP goes to CIS the same way; the scripts create, upload and publish it, and CIS sends it on to NSTEP. `CIS-01`, `CIS-02`, `CIS-24` and `CIS-03a`: the filing number and CNR, the case number, the process number and process statuses are read from the import file once the scripts have filed the case, registered it or created the process. New `Q-28`: whether NSTEP delivers to the police or to the court's own process servers. `CIS-23`, `CIF-35`: where a case is not yet filed in CIS when scrutiny is completed, the scripts file it and record the scrutiny result in the same run, using the numbers CIS has just generated. `CIF-18` settled: an institution is matched by name to the court's CIS list of organisations, ignoring case and treating "Limited" and "Ltd" as the same; with no match the scripts add the organisation to the list, accepting a near-duplicate entry. §1.4 lists it. §3.4: `[DERIVED]` nothing is sent when the case's stage changes, since CIS has no case stages in use and the next hearing's purpose shows where the case is; `CIS-06`, `CIF-99`, `CIF-100` and `Q-12` are withdrawn, and Cognizance (§3.6.2) is not sent separately. New `CIF-105`: which CIS organisation type each of DRISTI's institution types maps to, for an organisation the scripts add. §4.4 now counts 7 CIS checks and 1 owner decision. §3.5: new table matching DRISTI's hearing purposes to CIS's (`CIF-74`); six purposes are still to be verified, and `CIF-74` lists them and the candidate CIS purposes. `CIF-76`, `CIF-78`: the examination status of each accused, and the hearing's outcome and adjournment reason, are not sent, since CIS does not require them; `Q-11` and `Q-15` are answered and removed. `CIF-86`: new §3.6.4 table matching each case outcome to a CIS disposal type; Settled goes as 27 Dismissed as withdrawn being fully satisfied, and Dismissed as 1005 Dismissed (`[DERIVED]`); `Q-16` is answered and removed. §3.6.3: `[OWNER]` applications are not sent to CIS, neither when filed nor when decided; `CIS-09`, `CIF-97` and `CIF-98` are withdrawn, and §1.4 lists the decision. `CIF-93`: new §3.7 table matching each process type to a CIS process code. `CIF-94`: a process's address is sent as text with CIS's state, district and police station codes, in case NSTEP routes by them; `Q-28` also asks whether it does. §4.4 now counts 2 CIS checks. `CIS-03a`: new §3.7 tables for what NSTEP's statuses and reasons become in DRISTI; a report where no attempt was made is Not delivered with reason Other, and how a process was served goes in the remark; `Q-5` is answered and removed. §3.7: `[OWNER]` only process sent through NSTEP goes to CIS; the status of process sent any other way is not sent; `CIS-10`, `Q-10`, `Q-13` and `Q-17` are withdrawn, and §1.4 lists the decision. `Q-28` now describes both kinds of NSTEP report. `Q-14` is answered and removed: the two lists do not have to match. §2 updated. New `CIF-106`: who a process is for is set from its delivery channel, and process sent by Police (NSTEP) is marked for the officer in charge of the police station. `CIF-94`: the police station is the one entered for the process (process `PRC-03`). `CIS-03a`: everything CIS holds about an NSTEP report comes back, including the full remark, who served it and the photo or signature file. §1.3: the process script must set `CIF-106`. `CIS-03a`: a new table says where each detail of an NSTEP report goes in DRISTI; the remark, how it was served, who served it, the office, the date allocated and the NSTEP status make one comment; a report the court rejects in CIS sets the process to Errored. §3: the Settled tables list only what is sent; the 22 fields DRISTI does not send, with why, move to a new §3.8 Fields not sent. `CIS-03a` reasons: Door locked, Person not present and Delivery refused apply to a warrant too, now in Punjab & Haryana's warrant list (process v14.20). Address problems become Address not found and absconding becomes Absconding, for every process type (process v14.20). `CIS-03a`: Published leaves the process Sent, and the publishing date goes in the comment; a process the scripts cannot create or publish in CIS becomes Errored. `CIS-03`: `[OWNER]` NSTEP delivers to the police, and court bailiffs serve process through DRISTI itself; `Q-28` is answered and removed, and how NSTEP routes a process is no longer asked, since DRISTI sends the codes and who the process is for either way. §3.7: a note under the process types says notice and attachment cannot go by Police (NSTEP), so do not reach CIS today; a proclamation can (process v14.21). `CIS-22`: `[OWNER]` the case is allocated with the filing date as allocation date and first date, and purpose 6 Appearance; `Q-26` answered and removed, and §1.4 lists it. `CIF-105` settled `[OWNER]`: a table matches each type of institution to a CIS organisation type, Bank to 15 Other Banks, PSU to 7 State Government Corporations, and types with no match go with no type; §1.4 lists it. `CIF-75` settled: CIS's codes 1 bailable warrant, 2 non-bailable warrant, 3 summons, read from Panchkula's data. `Q-3` removed, with the 19 touchpoints it cited. §4.4 now counts one CIS check and one possible DRISTI change. `CIF-105`: CIS requires an organisation type, so the six types with no CIS match are open (§4.4), not sent without a type. `CIF-56`: the court's location codes are stored with each court in DRISTI and given to the scripts; each court's codes are taken from its own CIS.
- v0.23 — 2026-12-23; owner decisions, moved to Settled: the amount is the Court Fee charged on the case (`CIF-04`; `CIF-53` at registration, which said the amount in dispute); gender is sent from e-filing, where it is now mandatory for an individual complainant and asked for each individual accused and person responsible (`CIF-17`, `CIF-21`, `CIF-57`, `CIF-59`; [`efiling.md`](efiling.md) v50.64); the date of offence, cause of action text and relief are left empty (`CIF-27`, `CIF-28`, `CIF-29`, `CIF-66`); every scrutiny round is sent (`CIF-36`); the date resubmitted is sent as the date received again (`CIF-39`); the listing at registration is the registration date with purpose 99 Summoning of accused (`CIF-54`); parties' state and district are left empty (`CIF-55`); contested or uncontested comes from the Judgement or Dispose case order item (`CIF-87`; [`order-template-catalogue.md`](order-template-catalogue.md) (46)). New `CIF-104`: the fee paid, split out of `CIF-04`; CIS does not require it, so none is sent. New §1.4 lists the owner's decisions on how data is sent, other than fields left empty; new §1.5 lists the changes made to other PRDs so that DRISTI has the data CIS requires. §3.6.4 names the order items that dispose of the case as they now are: Judgement (#15) and Dispose case (#32). §4.4 recounted: 11 CIS checks, 3 possible DRISTI changes, no owner decisions.
- v0.22 — 2026-12-23; answers from a copy of Panchkula's CIS 4.0 (data as of 15 April 2026), noted under the scope. Move to Settled: CIS does not require, and DRISTI sends none of, the jurisdiction value at filing (`CIF-103`), the accused's age (`CIF-20`), anything in the local language (`CIF-22`, `CIF-64`; `[OWNER]` the local language is not needed in Punjab & Haryana), objections in the local language (`CIF-38`), taluka, salutation, father's or husband's name and nationality (`CIF-60` to `CIF-63`), or the date of offence and cause of action text on a process (`CIF-95`, `CIF-102`); mobile and email are sent when DRISTI has them, and a mobile must have 10 digits (`CIF-23`, `CIF-24`, `CIF-65`); a PSS Act case is case type COMA, act code 776, section 25 as text (`CIF-25`, `CIF-67`, `CIF-96`); the FIR number is empty (`CIF-26`); *Forward for registration* (was the objection flag) is yes only when the case is forwarded (`CIF-40`); the court's location codes are stored with each court, with Panchkula's given (`CIF-56`); video conference is always no (`CIF-77`); CIS fills a process's amount from the case (`CIF-92`). `CIF-80` is the order date only, since CIS numbers orders itself; `CIF-81` gives CIS's document type codes. Become owner decisions: `CIF-36` (CIS records each scrutiny round separately), `CIF-39` (CIS's *Doc. Receipt Date*) and `CIF-55` (party state and district, not required). Updated with what CIS shows: `CIF-54`, `CIF-57`, `CIF-58`, `CIF-59`, `CIF-74`, `CIF-94`, `Q-14`. §4.4 recounted: 11 CIS checks, 6 possible DRISTI changes, 7 owner decisions.
- v0.21 — 2026-12-23; split by state: this document, renamed from `cis-integration.md`, now covers Punjab & Haryana only, and Gujarat's CIS integration moves to [`cis-integration-gujarat.md`](cis-integration-gujarat.md). The Gujarat requirements and questions move there with their IDs: `CIS-13`, `CIS-14`, `CIS-04`, `CIS-04a`, `CIS-16`, `CIS-04b`, `CIF-101`, `Q-1` and `Q-22`. Rows that covered both states lose their Gujarat half (`CIF-35`, `CIF-71`, `CIF-79`, `CIF-85`, `CIS-09`, `CIF-97`), and rows that named Punjab & Haryana no longer do. §2 has one column. §3.6.2 says that cognizance goes to CIS as a stage change. §4.4 counts 21 CIS checks.
- v0.20 — 2026-12-22; `CIF-24`: an accused can now have several mobile numbers and emails ([`efiling.md`](efiling.md) v50.63); where there are several, DRISTI sends the first to CIS.
- v0.19 — 2026-12-09; the case always goes to CIS when it is submitted: holding it back until Register is withdrawn, since it would mean backdating the case in CIS. `CIF-22`: if CIS's filing form requires the local-language text, DRISTI fills it in itself, converting the English text into the local script letter by letter with an existing library and no AI, and the person registering the case corrects it at Register (`CIF-64`); only if that is not technically feasible, or its result is not acceptable, is the text collected in e-filing. `CIF-35` (the CNR or filing number sent with the scrutiny result) is settled and moves to Settled; §4.4 counts 4 owner decisions.
- v0.18 — 2026-12-09; new §1.1, *How CIS is kept in sync*: DRISTI does not write to CIS directly, and why; the court is responsible for keeping CIS in step with DRISTI; DRISTI holds the data CIS needs and exchanges it through an export file and an import file, whose formats are defined as part of this work; court staff download the export file and the scripts from DRISTI and run them; CIS's update of NJDG is outside DRISTI. The scope line points to §1.1 instead of saying this is defined elsewhere. The CIS scripts move to §1.2 and the work left to §1.3, which now names the export and import files and says court staff are likely to run the scripts.
- v0.17 — 2026-12-09; new §1.1 describes PUCAR's CIS scripts: what they are for, how they enter data in CIS, the steps they cover, where their data comes from, and the limits that matter when reading §3. New §1.2 lists the work left once the open questions are answered, including documentation on running the scripts and reading their errors, and says the scripts are likely to run as a daily batch started by hand. The source line under the scope now points to it.
- v0.16 — 2026-12-08; each Still open table in §3 has one column, *What is open, and how to resolve*, and a new *Kind* column: CIS check, Possible DRISTI change or Owner decision; §3's introduction says what each kind means. Where CIS asks for the same data at more than one touchpoint, the later rows point to the first, which says how it is resolved. New §4.4 lists the open fields by kind, counting each once. `CIF-56`: DRISTI stores CIS's location codes with each court. §3.6.3 has its own Still open table: new `CIF-97` (the outcome) and `CIF-98` (any other fields CIS takes), and `CIS-09`'s `[GAP]` points to them. §3.4 and §3.6.2 have Still open tables too: new `CIF-99` and `CIF-100` (`CIS-06`) and `CIF-101` (`CIS-16`, Gujarat). `CIF-92` (the amount on a process) moves to Still open: check whether CIS fills it itself from the case; new `CIF-102` does the same for the cause of action text on a process. `CIF-04` (court fee in CIS's amount field) moves to Still open: check what the filing form's amount field is for. New `CIF-103`: the jurisdiction value at filing. `CIF-86` uses only the CIS disposal types that apply to a Section 138 or PSS Act case. `CIF-22` and `CIF-64` also cover the local-language cause of action text, and `CIF-22` the local-language relief. `CIF-37` is withdrawn: how the objections are joined is settled in `CIF-34`. `CIF-60`: the step that sent the whole address as the taluka is removed, since CIS takes the taluka as a code. `Q-24` and `Q-25` are withdrawn, replaced by the kinds; `Q-26` now asks only which allocation date, first date and purpose are sent (`CIS-22`). `CIF-22`: if CIS's filing form requires the local-language text, DRISTI first tries sending the case to CIS at Register, and only if that cannot be done collects the text in e-filing. It names the requirements that change if the case goes to CIS only at Register. `CIF-28` and the cause of action text in `CIF-66`: find out what CIS uses the field for. `CIF-29` and the relief in `CIF-66`: the Final Relief, or the Interim Relief and Final Relief together. `CIF-54`: the CIS scripts' default listing date and purpose are no longer given as what DRISTI sends.
- v0.15 — 2026-12-08; the version history moves from the top of the document to this change log; the Status line at the top gives only the current version. The fields DRISTI sends to CIS, and what comes back, are written out from Punjab & Haryana's CIS forms as filled in by PUCAR's CIS scripts (source line under the scope). Field tables, each split into fields that are settled and fields still open, added under `CIS-12` (case submitted), `CIS-05` (registered), `CIS-07` (hearing), `CIS-08` (every order), `CIS-11` (disposal) and `CIS-03` (process through NSTEP); `CIS-14` now sends the same fields as §3.1. New `CIS-22` (allocation in CIS, Punjab & Haryana), `CIS-23` (scrutiny result) and `CIS-24` (CIS's process number comes back); `CIS-03a` names the statuses that come back. Fields CIS has that DRISTI does not collect, or whose value is not decided, are `[GAP]` rows pointing to new `Q-25` and `Q-26`; CIS's own codes are new `Q-24`. `Q-4`, `Q-18`, `Q-19`, `Q-20`, `Q-21` and `Q-23` answered and removed; `Q-13`, `Q-14`, `Q-15`, `Q-16` and `Q-3` updated with what the scripts show. Case type and act and section are by case type; a PSS Act case's CIS codes are open (`Q-24`). On CIS's filing form the court fee goes in its amount field, and the CIS scripts write the cheque amount into the FIR number field (`CIF-26`). §3.2 now has field tables under `CIS-23` (scrutiny result); the objection description is the officer's comments joined into one text. At registration, amount and jurisdiction value both take the amount in dispute (`CIF-53`), and so does the amount sent with a process (`CIF-92`). A hearing's business is the diary entry of the order linked to it (`CIF-71`), and a disposal's is the diary entry of the order that disposes of the case (`CIF-85`). At a hearing, whether each accused appeared comes from attendance (`CIF-72`); the process issued to them is open (`CIF-75`). A case is adjourned sine die when its next hearing is *Not listed again* and it is not disposed of (`CIF-73`). A case is sent to CIS as a private complaint with no police station, at filing and at registration (`CIF-16`, `CIF-49`); the FIR number is to be sent empty, once CIS is confirmed to accept it (`CIF-26`). Every field in the tables has an ID (`CIF-01` to `CIF-96`), and each Still open table has a *How to resolve* column. The advocate code is CIS's own ID for an advocate, looked up by bar registration number. At Register, each party's name and address in the local language is to be typed in (§3.3). If CIS's filing form requires it, the case is sent to CIS at Register rather than when it is submitted (`CIF-22`). Optional e-filing fields (the complainant's gender and email, an institution's mobile and email, the accused's mobile and email) are Still open, and `Q-25` now covers fields DRISTI collects only as optional. §2 updated.
- v0.14 — 2026-12-04; `Q-9` (the court's actions from the June report) removed; not a question for this PRD.
- v0.13 — 2026-12-04; how DRISTI writes to CIS and what happens when CIS can't be reached or rejects data are out of scope (defined elsewhere): §4 *Applies to every touchpoint* removed, `Q-6` and `Q-8` withdrawn. Open questions (now §4) split into master data from CIS (§4.1), fields to send (§4.2) and other questions (§4.3). New `Q-14` to `Q-17` (hearing purposes, hearing outcomes and adjournment reasons, case outcomes, process dispatch statuses) and `Q-18` to `Q-23` (fields at each touchpoint, split out of `Q-1` and `Q-3`); `Q-1`, `Q-3` and `Q-11` narrowed. The `[GAP]` notes in `CIS-05`, `CIS-07`, `CIS-08`, `CIS-10`, `CIS-11`, `CIS-14` and `CIS-16` point to the new questions.
- v0.12 — 2026-12-04; new `Q-13`: which fields go to CIS with process sent through NSTEP and with each dispatch status; `CIS-03` and `CIS-10` point to it.
- v0.11 — 2026-12-04; §1: Kerala does not integrate with CIS (`Q-7` answered).
- v0.10 — 2026-12-04; a requirement that applies in both Gujarat and Punjab & Haryana no longer names them; §3's introduction says a requirement that names no state applies in both, and `Q-12` no longer names them either (`CIS-05`, `CIS-06`, `CIS-07`, `CIS-08`, `CIS-11`, `CIS-03`, `CIS-10`, `CIS-03a`).
- v0.9 — 2026-12-04; Gujarat and Punjab & Haryana are taken to exchange the same data with CIS except where a difference is known (the case numbers): `CIS-05`, `CIS-06`, `CIS-07`, `CIS-08`, `CIS-10` and `CIS-11` now cover both states, and the Gujarat gap rows `CIS-15`, `CIS-17` to `CIS-21` are withdrawn. `[DERIVED]` marks removed throughout. New `Q-12`: CIS's list of case stages and how DRISTI's primary stages map to it (`CIS-06`). `Q-1` now asks only Gujarat's number-related gaps (`CIS-13`, `CIS-14`, `CIS-16`); `Q-3` is no longer limited to Punjab & Haryana. §2 updated.
- v0.8 — 2026-12-04; §3 says only what is exchanged at each touchpoint: a *Gets from CIS* part with nothing known to come back is removed (§3.4, §3.5, §3.6.1, §3.6.3, §3.6.4), and so are the lines saying a state has no exchange (§3.2, §3.6.2) or pointing to another touchpoint (§3.6.2).
- v0.7 — 2026-12-04; §3.1 no longer says when Gujarat gets its first numbers from CIS.
- v0.6 — 2026-12-04; cognizance, application decided and case disposed are no longer touchpoints of their own: each is an order item, so they are now parts of one touchpoint, **Order takes effect** (§3.6), when an order is signed and its order data complete (order-generation `CMP-04`). §3.6.1 covers every order (`CIS-08`, `CIS-19`, which now say "takes effect" rather than "signed"), then Cognizance (`CIS-16`, `CIS-04b`), Application action (`CIS-09`) and Disposal (`CIS-11`, `CIS-21`). Seven touchpoints; stage changes are now §3.4, hearings §3.5, process §3.7. No ID changed.
- v0.5 — 2026-12-04; every touchpoint in §3 now has a *Sends to CIS* and a *Gets from CIS* part. Where it isn't known what is sent, a `[GAP]` row holds the place: new `CIS-12` (P&H fields at submission, `[DERIVED]`) and `CIS-13` to `CIS-21` (Gujarat, one per touchpoint); known requirements carry a `[GAP]` note for their open detail. `CIS-03` now covers sending process through NSTEP via CIS; the status coming back is new `CIS-03a`. §2 points to the new IDs.
- v0.4 — 2026-12-04; restructured by touchpoint: §2 is a table of every point where DRISTI and CIS exchange data, by state, and §3 has one section per touchpoint, replacing the earlier sections by direction and the workflow. `CIS-04` now covers only completion of scrutiny; the Gujarat registration number is `CIS-04a` and the case number `CIS-04b`. The report's kinds of data become `[DERIVED]` requirements `CIS-05` to `CIS-11` (registration details, stage changes, hearings, orders, application outcomes, process status, disposal). New touchpoint for stage changes ([`case-lifecycle.md`](case-lifecycle.md) §3). New `Q-10` (which channels' process status goes to CIS) and `Q-11` (hearing outcome and adjournment reason).
- v0.3 — 2026-12-04; brought in line with case-numbers v3.12 and process §6.2. New `CIS-04`: in Gujarat, DRISTI gets the filing number and CNR at completion of scrutiny, the registration number at registration (both together at Register for a case registered at Scrutiny) and the case number at cognizance. `CIS-02` is no longer `[DERIVED]` (case-numbers `CNO-15`). `CIS-03`: process to the police through NSTEP goes out via CIS and its status comes back through CIS in Gujarat as well as Punjab & Haryana, as process §6.2 sets out. §1.1: Gujarat and Kerala rows say what is already settled; §2: only step 4 is `[DERIVED]`; §4: the process row links process §6.2. `Q-1` and `Q-5` narrowed to what is still open.
- v0.2 — 2026-12-04; Punjab & Haryana filing number settled: DRISTI gives the case its filing number at draft, and the filing number CIS returns at submission is stored with the case (case-numbers `CNO-14`, `CNO-14b`). §2 steps 1–2 and `CIS-01` say so; the state summary lists the CIS filing number; the conflict note and `Q-2` are removed.
- v0.1 — 2026-12-04; structure drafted. Punjab & Haryana content comes from PUCAR's report to the P&H High Court Computer Committee (8 June 2026) and is marked `[DERIVED]` until confirmed. Gujarat is mostly open. Not ready for development.
- v0 — 2026-10-30; placeholder, not written yet.
