# CIS Integration — Gujarat

**Status:** v0.2 — 2026-12-23; brought to the shape of the Punjab & Haryana document; the results of the Gujarat staging run (CIS field mapping sheet) are written in, and the owner's Punjab & Haryana decisions that are not specific to that state are carried over, marked `[DERIVED]` until confirmed for Gujarat. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the integration with CIS

What DRISTI sends to and receives from CIS, the court's case-management software, in
Gujarat, and when. Punjab & Haryana's is in [`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md). Which numbers CIS generates, and their formats, are in
[`case-numbers.md`](case-numbers.md).

How the data gets from DRISTI into CIS, and who is responsible for it, is in §1.1.

Where a row says what Gujarat's CIS requires or does, that comes from test cases run through
Gujarat's CIS on its staging server, recorded in the
[CIS field mapping](https://docs.google.com/spreadsheets/d/1515Jpra2ucZpqTJQkV8_Mjx6u8yUsxZAR3_aGjyalko/edit)
sheet; the sheet's own suggestions have not yet been reviewed by the person who ran the
tests. Where staging did not show something, the row says so. A row marked `[DERIVED]` and
"as in Punjab & Haryana" carries over the owner's decision for Punjab & Haryana
([`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md)), to be confirmed
for Gujarat.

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

PUCAR's CIS scripts, and what they show about CIS, are described in
[`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md) §1.2. They were written for Punjab & Haryana's CIS at
Panchkula and have not been run against Gujarat's CIS.

In Gujarat, a case reaches CIS today through e-Filing 3.0: the filer files it on the
e-filing portal, and a CIS clerk verifies it, which is when CIS gives it a filing number
and CNR. Whether the scripts put a case into Gujarat's CIS that way, or straight through
CIS's own filing screen, is open (`Q-30`).

### 1.3 Work left

Once the open questions in §3 and §4 are answered, the work left is:

- The scripts are adapted to Gujarat's CIS and send what this PRD settles. This includes setting who each process is for (`CIF-106`), converting a case to eCC (`CIS-16`), and reading back every detail of each NSTEP report (`CIS-03a`).
- The export file's format is defined, and DRISTI produces the export file.
- The import file's format is defined, the scripts produce it, and DRISTI reads it in.
- The scripts are documented: how to run them, and how to read and act on the errors
  they report.

`[OWNER]` Court staff are likely to run the scripts as a batch at the end of each day.

### 1.4 Decisions on how data is sent

Where CIS's fields do not match DRISTI's data one to one, these decide how DRISTI's data is
sent. Each is written in full in the row named. All are `[DERIVED]`: carried over from the
owner's decisions for Punjab & Haryana, or read from the staging run, and still to be
confirmed for Gujarat.

- Gender: the gender of each individual party, collected in e-filing (`CIF-17`, `CIF-21`).
- Institutions: matched by name to the court's CIS list of organisations; where there is no match, the scripts add the organisation, and a near-duplicate entry is accepted (`CIF-18`).
- Organisation type: each type of institution is matched to the nearest CIS organisation type (`CIF-105`).
- An accused with several mobile numbers or emails: the first is sent (`CIF-24`).
- Scrutiny: every round is sent, and the date resubmitted is sent as the date the documents were received again (`CIF-36`, `CIF-39`).
- The case is filed, scrutinised and registered in CIS in the same run, once scrutiny is completed in DRISTI (`CIS-14`, `CIS-23`).
- Allocation: the registration date as the allocation date (`CIS-22`).
- Contested or uncontested: recorded on the order that disposes of the case (`CIF-87`).
- Process: only process sent through NSTEP goes to CIS; the status of process sent any other way is not sent (§3.7).
- Applications: not sent to CIS, neither when filed nor when decided; the order that decides one goes to CIS like any other order (§3.6.3).

### 1.5 Changes to other PRDs for CIS

Data CIS requires that DRISTI did not collect or record, and the PRDs changed so that it
does. These changes apply in every state:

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
| Case submitted (§3.1) | Nothing is sent (`CIS-13`) |
| Scrutiny completed (§3.2) | Sends the filing fields (`CIS-14`) and the scrutiny result (`CIS-23`); gets the filing number and CNR (`CIS-04`) |
| Case registered (§3.3) | Sends registration and party details (`CIS-05`) and allocates the case (`CIS-22`); gets the registration number (`CIS-04a`) |
| Case stage changes (§3.4) | Nothing is sent: the next hearing's purpose shows the stage |
| Hearing held (§3.5) | Sends the hearing's date, who was present, whether there was business and the next hearing (`CIS-07`) |
| Order takes effect: every order (§3.6.1) | Sends the order (`CIS-08`) |
| Order takes effect: Cognizance (§3.6.2) | Converts an eCR EN or eCR MA case to eCC (`CIS-16`); gets its eCC case number (`CIS-04b`) |
| Order takes effect: Application action (§3.6.3) | Nothing is sent: applications are not sent to CIS |
| Order takes effect: Disposal (§3.6.4) | Sends the disposal details and how the case ended (`CIS-11`) |
| Process sent (§3.7) | Process sent through NSTEP goes to CIS (`CIS-03`); its process number (`CIS-24`) and status (`CIS-03a`) come back. Process sent any other way is not sent to CIS |

---

## 3. Touchpoints

Each touchpoint says what DRISTI sends to CIS and what it gets back. Where something is not
known yet, a `[GAP]` row holds its place.

Each touchpoint's fields are in two tables. **Settled** lists the fields DRISTI sends, with
where each value comes from or how it is worked out; e-filing fields are those of
[`efiling.md`](efiling.md). **Still open** lists the rest, each with what is open and how to
resolve it, and one of three kinds: *CIS check*, where only information from CIS is missing
(its codes, or what a field means or accepts); *Possible DRISTI change*, where DRISTI may
have to collect or record data it does not today; and *Owner decision*, where DRISTI has the
data but which value to send is not decided. A field takes the kind of the furthest step it
may need. Every field has an ID. §4.4 lists the open fields by kind. The CIS fields DRISTI
does not send are in §3.8.

### 3.1 Case submitted

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-13` | `[DERIVED]` Nothing is sent to CIS when a case is submitted. The case is filed in CIS once scrutiny is completed (`CIS-14`), because CIS needs the case's type at filing and the type is chosen at scrutiny ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-13`). |

The fields below are those DRISTI sends when scrutiny is completed (`CIS-14`).

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-01` | Case type | The type chosen at scrutiny ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-13`), as CIS's code: eCC 101, eCR EN 102, eCR MA 103. On staging, CIS names the third type eCRMA J |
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
| `CIF-23` | Complainant: email; for an institution, mobile and email | `LIT-6`; for an institution, `LIT-19` and `LIT-20`, when DRISTI has them. CIS does not require them |
| `CIF-24` | Accused: mobile and email | `ACC-6` and `ACC-7`, when DRISTI has them. `[DERIVED]` Where there are several, the first, as in Punjab & Haryana. CIS does not require them |
| `CIF-25` | Case type, and act and section, for a PSS Act case | Gujarat's CIS has no case type of its own for a PSS Act case: the case type is as for any other case (`CIF-01`). Act: Payment and Settlement Act 2007 (CIS code 364); section 25 |
| `CIF-17` | Complainant: gender | `LIT-5a`, for an individual. CIS's codes: 1 Male, 2 Female. CIS shows Male when nothing is sent, so the gender is always sent. `[GAP]` DRISTI's Other: CIS's only other code is 4 Transgender |
| `CIF-21` | Accused: gender | `ACC-2a`, for an individual; for each person responsible for an institution accused, `ACC-14a`. Codes as for `CIF-17` |
| `CIF-105` | Organisation type, for an organisation the scripts add to CIS's list (`CIF-18`) | `[DERIVED]` The CIS type matched to the institution's type (`LIT-17`, `ACC-4`) in the table below |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-04` | Amount and court fee | Owner decision | On staging, the amount field held the cheque amount, and the court fee travelled in a field of its own and was carried to registration. This differs from Punjab & Haryana, where the amount field holds the court fee. The staging sheet suggests sending the amount in dispute (`CHQ-2`, summed) as the amount and the Court Fee charged on the case ([`payment-logic.md`](payment-logic.md) §3.3) as the court fee. Decide. The fee paid (`CIF-104`) follows the same decision |
| `CIF-104` | Fee paid | Owner decision | The same decision as `CIF-04`. On staging, the court fee showed 0 at scrutiny on one case |
| `CIF-103` | Jurisdiction value | Owner decision | CIS calls it Valuation. It is not required, but it is printed on the summons, and CIS takes the amount on a process from it (`CIF-92`). In Punjab & Haryana it is not sent. Decide whether to send the amount in dispute, as the staging sheet suggests, or nothing |
| `CIF-18` | Complainant and accused: institution | CIS check | `[DERIVED]` As in Punjab & Haryana: CIS's ID for the organisation, found by matching the institution's name (`LIT-18`, `ACC-5`) against the court's CIS list of organisations, ignoring case and treating "Limited" and "Ltd" as the same; where there is no match, the scripts add the organisation to the list, as a clerk would, and a near-duplicate entry is accepted. On staging, CIS refuses to save a party whose organisation is not in its list, and the list had only three finance companies. The staging sheet expects NIC or the High Court to add each new company. Check whether the scripts, acting as a clerk, can add an organisation to Gujarat's list |
| `CIF-19` | Advocate: CIS advocate code | Possible DRISTI change | CIS has its own code for each advocate, separate from the bar registration number. On staging, CIS matched the advocate on cases arriving from e-filing to its list and filled the bar registration number itself; an advocate missing from the list was not tested. (1) Check what CIS does when the advocate is not in its list. (2) If it can fail, decide what DRISTI does then. (3) If nothing else resolves it and CIS requires the code, one option is to change advocate registration on DRISTI ([`account-creation.md`](account-creation.md) §5.1) so that the code is added there |
| `CIF-27` | Date of offence | Owner decision | DRISTI has both candidate dates: the date of return (`CHQ-9`) and the date of cause of action (`JUR-9`). CIS does not require it, but CIS prints it on the summons it drafts, and it was blank on every staging case. In Punjab & Haryana it is not sent. Decide whether to send it and, if so, which date |
| `CIF-28` | Cause of action: text | Owner decision | CIS does not require it. At registration CIS calls the field "Important information / subject / reason"; CIS prints the cause of action on the summons it drafts. In Punjab & Haryana it is not sent. Decide whether to send it and, if so, which text |
| `CIF-29` | Relief | Owner decision | CIS does not require it. In Punjab & Haryana it is not sent. Decide whether to send it and, if so, which text: (1) the Final Relief (`PRY-3`); (2) where the filer gave an Interim Relief (`PRY-2`), the Interim Relief and the Final Relief together |

**Organisation types** `[DERIVED]` (`CIF-105`). Gujarat's CIS has 29 organisation types: the
26 of Punjab & Haryana's CIS, and 27 Partnership firm, 28 AOP and 29 Proprietorship. The
matches below follow the owner's for Punjab & Haryana, with the three further types used
where they fit.

| Type of institution | CIS organisation type |
|---|---|
| Public limited company | 23 Public Ltd |
| Private limited company, One-person company | 24 Private Ltd |
| NBFC | 17 Finance companies |
| Cooperative Societies | 20 Coop societies |
| Bank | 15 Other banks |
| Public Sector Undertaking (PSU) | 7 State Govt Corp |
| Partnership | 27 Partnership firm |
| Sole Proprietorship | 29 Proprietorship |
| Unlimited company, Limited liability partnership, Hindu Undivided Family (HUF), NGO | `[GAP]` Not decided. CIS has no "Other" or general type |

*The type only labels the organisation in CIS's list; an approximate one is accepted.*

### 3.2 Scrutiny completed

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-14` | When scrutiny is completed, DRISTI sends CIS the fields in §3.1, so that CIS generates the filing number and CNR. |
| `CIS-23` | When scrutiny is completed, DRISTI sends CIS the scrutiny result, with the fields below. `[DERIVED]` As in Punjab & Haryana, the scripts file the case and record its scrutiny result in the same run, using the filing number and CNR CIS has just generated, and register it in that run where DRISTI registered it at scrutiny ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-11`). |

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-30` | Whether there were objections | Whether the case was sent back ([`scrutiny-registration.md`](scrutiny-registration.md) §5, `SCR-06`) |
| `CIF-31` | Scrutiny date | When the scrutiny officer sent the case back or forwarded it |
| `CIF-32` | Date returned | When the case was sent back |
| `CIF-33` | Date resubmitted | When the filer resubmitted the case |
| `CIF-34` | Objection description | The officer's comments on the fields, sections and documents marked as errors ([`scrutiny-registration.md`](scrutiny-registration.md) §5); where there is more than one, they are joined into one text with a separator. CIS accepts only letters, digits and / @ , - . _ in it; `[DERIVED]` any other character is left out |
| `CIF-35` | CNR or filing number | What CIS has just generated in the same run (`CIS-23`) |
| `CIF-40` | Forward for registration | Yes when the scrutiny officer forwards the case; no when the case is sent back. CIS puts a case in front of registration only when it is yes |
| `CIF-36` | Each round of scrutiny | `[DERIVED]` Every round, each with its own dates and objection text, as in Punjab & Haryana. Gujarat's CIS keeps each round as a numbered row in its objection history |
| `CIF-39` | Date received again | `[DERIVED]` The date resubmitted (`CIF-33`), as in Punjab & Haryana. CIS calls it the Doc. Receipt Date |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-107` | Compliance due date | Possible DRISTI change | CIS refuses to save a scrutiny objection without the date by which the filer must comply. (1) Check whether scrutiny in DRISTI sets such a date ([`scrutiny-registration.md`](scrutiny-registration.md) §5, §8). (2) If it does, send it. (3) If it does not, decide what to send |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-04` | When the scripts have filed the case in CIS, DRISTI reads the filing number and CNR from the import file and records them against the case (case-numbers `CNO-02`, `CNO-05`). On staging, CIS gave them when the clerk verified the e-filing; each of eCC, eCR EN and eCR MA has its own series. |

### 3.3 Case registered

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-05` | When the case is registered, DRISTI sends CIS the fields below. |
| `CIS-22` | Once CIS has registered the case, DRISTI allocates it in CIS to the court it was registered in. On staging, allocation is its own step after registration, and the allocation date and the next date are required. `[DERIVED]` The allocation date is the registration date, and the next date and its purpose are those of the listing (`CIF-54`). |

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-41` | Registration date | When the case is registered |
| `CIF-42` | Each complainant and accused: name and address | Complainant: name `LIT-4` and address `LIT-7`; for an institution, `LIT-18` and `LIT-21`. Accused: name `ACC-2`, for an institution `ACC-5`, and the accused's first address (`ACC-8…12`). Each further complainant and accused goes in as a further party, with whether they are an individual or an institution |
| `CIF-43` | Complainant: mobile | `LIT-3`, for an individual |
| `CIF-44` | Complainant: age | `LIT-5`, for an individual; an institution has no age |
| `CIF-45` | Each complainant and accused: pincode | The address ([`efiling.md`](efiling.md) §5) |
| `CIF-46` | Complainant's advocate: name and bar registration number | `ADV-4` and `ADV-3` |
| `CIF-47` | Accused's advocate: name and bar registration number | The accused's advocate, where one is on the case ([`join-a-case.md`](join-a-case.md)) |
| `CIF-49` | Police or private complaint, and police station | A private complaint; the police station is left empty |
| `CIF-50` | Cause of action: date | `JUR-9` |
| `CIF-51` | Filing date and time | When the case was submitted |
| `CIF-52` | Act and section | For a Section 138 case: Negotiable Instruments Act, section 138 |
| `CIF-53` | Amount and jurisdiction value | As at filing (`CIF-04`, `CIF-103`) |
| `CIF-56` | Case location: state, district and taluka | `[DERIVED]` As in Punjab & Haryana: the court's CIS codes for its state, district and taluka, stored with each court in DRISTI ([`state-configuration.md`](state-configuration.md) §1.10) and given to the scripts. Gujarat is state 24; CIS's district codes are in the staging sheet (Ahmedabad 12, for example); taluka codes were captured for Ahmedabad only |
| `CIF-65` | Complainant's email and an institution's mobile and email; accused's mobile and email | As at filing (`CIF-23`, `CIF-24`) |
| `CIF-67` | Act and section for a PSS Act case | As at filing (`CIF-25`) |
| `CIF-57` | Complainant: gender | As at filing (`CIF-17`) |
| `CIF-59` | Accused: age and gender | Age: none (`CIF-20`). Gender: as at filing (`CIF-21`) |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-54` | Listing date and purpose | Owner decision | CIS refuses to register a case without both. `[DERIVED]` As in Punjab & Haryana, the registration date, with the purpose for summoning the accused. Gujarat's CIS has no "Summoning of accused"; the nearest of its purposes for eCC are 26 Summons-Notice and 98 Process to accused. Decide which |
| `CIF-66` | Date of offence, cause of action text and relief | Owner decision | The same data as `CIF-27`, `CIF-28` and `CIF-29`, resolved the same way |
| `CIF-58` | Each advocate: CIS advocate code | Possible DRISTI change | The same data as `CIF-19`, resolved the same way |
| `CIF-64` | In the local language: each complainant's and accused's name and address | Possible DRISTI change | CIS refuses to save a further complainant or accused without their name and address in Gujarati, and refuses to save the main complainant or accused without them whenever their party details are saved, for example to correct them. A case with one complainant and one accused can be registered without them. Most Section 138 cases have more than one accused. Try these in order: (1) DRISTI fills them in itself: it converts the English text into Gujarati script letter by letter, using an existing library and no AI, and the person registering the case corrects it at Register ([`court-roles.md`](court-roles.md), Case registerer). The result has mistakes; until it is corrected, CIS holds that text. (2) Only if step 1 is not technically feasible, or its result is not acceptable, collect them in Gujarati in e-filing |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-04a` | When the scripts have registered the case in CIS, DRISTI reads its registration number from the import file and records it against the case (case-numbers `CNO-03`). A case registered at Scrutiny gets its filing number and registration number in the same run (case-numbers `CNO-03a`). On staging, the number takes the year of registration, while the CNR keeps the year of filing. |

### 3.4 Case stage changes

`[DERIVED]` Nothing is sent to CIS when the case's stage changes, as in Punjab & Haryana.
Gujarat's CIS has no separate list of case stages: its stages for a case type are the
purposes allowed for that type, so the purpose of the next hearing, which DRISTI sends after
every hearing (`CIF-74`), shows where the case is.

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
| `CIF-70` | Next hearing date | The next hearing ([`order-generation.md`](order-generation.md) §9.2). It is the only field CIS requires on its hearing screen |
| `CIF-71` | Business: what was done at the hearing | The diary entry of the order linked to the hearing ([`order-generation.md`](order-generation.md) `PUB-04`: the Roznama) |
| `CIF-72` | Each accused: whether they appeared | Attendance ([`order-generation.md`](order-generation.md) §9.1) |
| `CIF-73` | Whether the case is adjourned sine die | Yes when the order linked to the hearing records that the case is *Not listed again* ([`order-generation.md`](order-generation.md) §9.2) and does not dispose of the case; otherwise no |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-74` | Next hearing's purpose | CIS check | DRISTI has the next hearing's purpose ([`order-generation.md`](order-generation.md) §9.2). It is sent as the CIS purpose matched to it in the table below. Gujarat's CIS allows 23 purposes for eCC. Still to verify, with the court or by someone who uses CIS: every match in the table, and the purposes not matched yet. Candidate CIS purposes not used in the table: 17 Notice to opponents; 39 Hearing; 43 Documentary evidence; 79 Final hearing/arguments; 94 Defendants evidence; 96 Notice to complainant; 98 Process to accused; 99 Copies to accused; 100 Opening of case by prosecution; 103 Evidence of prosecution; 109 Committal; 110 Framing of charge; 114 Process to witnesses; 192 Lok Adalat |
| `CIF-78` | Whether the hearing had business | Owner decision | CIS refuses to save a hearing without saying whether there was business or no business. DRISTI does not record it. Decide how DRISTI works it out from the hearing or its order. The adjournment reason is not sent (§3.8) |

**Hearing purposes** `[DERIVED]` (`CIF-74`). A proposed match, to verify. DRISTI's list of
hearing purposes ([`order-template-catalogue.md`](order-template-catalogue.md), *Master data*)
does not have to match CIS's, as in Punjab & Haryana; each DRISTI purpose is sent as the CIS
purpose below.

| DRISTI purpose | CIS purpose |
|---|---|
| Plea | 111 Plea |
| Evidence of the complainant | 116 Evidence of complainant |
| Examination of the accused under S. 351 BNSS | 104 Further statement |
| Evidence of the accused | 105 Evidence of defence |
| Arguments | 15 Final arguments |
| Judgement | 16 Judgement |
| Warrant | 55 Warrant of arrest |
| To issue order | 25 Order |
| Appearance, Bail, ADR, Mediation, Review application, Condonation of delay, Admission, Delay condonation and admission, Cognizance, For reports, Execution | Not matched yet (`CIF-74`) |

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
| `CIF-79` | Case | The case's CNR and its latest CIS number (`CIS-04a`, `CIS-04b`) |
| `CIF-80` | Order number and date | The order |
| `CIF-81` | Document type | CIS's order type: 101 Judgement for an order with Judgement in it; 100 Order for any other |
| `CIF-82` | Signed order | The signed order document |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-108` | Whether the order is reportable, whether it is in the local language, and the declaration to publish it | Owner decision | CIS refuses to save an order without these three. DRISTI does not record them. Decide what is sent for each |

#### 3.6.2 Cognizance

The order item Cognizance (#14).

Gujarat's CIS has no step for cognizance: an eCC case gets its case number when it is
registered (`CIS-04a`). An eCR EN or eCR MA case becomes eCC at cognizance (case-numbers
`CNO-04`).

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-16` | When cognizance is taken in a case registered as eCR EN or eCR MA, DRISTI has the scripts convert it to eCC in CIS. CIS asks only for the case and the type to convert it to. Nothing is sent for an eCC case. |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-04b` | When the scripts have converted the case, DRISTI reads its new eCC case number from the import file and records it against the case (case-numbers `CNO-04`). On staging, a converted case gets the next number in the eCC series, not a number tied to its old one. `[GAP]` Whether its CNR changes (`Q-31`). |

#### 3.6.3 Application action

`[DERIVED]` As in Punjab & Haryana, applications are not sent to CIS: neither the filing of an
application nor its decision. The order that decides an application goes to CIS like every
other order (§3.6.1). On staging, an application could be filed in CIS, but its list of
prayers has nothing for a Section 138 case, and the screen that decides an application could
not be reached.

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
| `CIF-85` | Business | The diary entry of the order that disposes of the case ([`order-generation.md`](order-generation.md) `PUB-04`: the Roznama) |
| `CIF-87` | Contested or uncontested | `[Contested]` on the Judgement or Dispose case order item ([`order-template-catalogue.md`](order-template-catalogue.md) #15, #32). CIS refuses to dispose of a case without it |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-86` | Disposal type | CIS check | DRISTI has the case outcome ([`case-lifecycle.md`](case-lifecycle.md) `LCY-13`). It is sent as the CIS disposal type matched to it in the table below. Gujarat's CIS has 45 local disposal types, each mapped to an NJDG code; only part of the list was captured on staging. Verify the matches, and find the types for Transferred and Abated in CIS's full list |
| `CIF-109` | Sentence of each convicted accused | Possible DRISTI change | CIS refuses to record a conviction without a term of imprisonment and a prison; a fine-only sentence could not be saved on staging, and CIS has no field for compensation to the complainant. DRISTI's Judgement records only whether the accused is convicted or acquitted ([`order-template-catalogue.md`](order-template-catalogue.md) #15). (1) Check with NIC how a fine-only Section 138 sentence is recorded in CIS. (2) Decide whether the Judgement order item records the sentence |

**Disposal types** `[DERIVED]` (`CIF-86`). A proposed match, to verify.

| Case outcome | CIS disposal type |
|---|---|
| Convicted | 48 Judgment by conviction |
| Acquitted | 49 Judgment by acquittal |
| Withdrawn | 33 Disposed of as withdrawn |
| Settled | 17 Compromised |
| Dismissed | 11 Dismissed at adm. stage. Dismissed is offered only until cognizance is taken ([`order-template-catalogue.md`](order-template-catalogue.md) #32) |
| Transferred, Abated | Not matched yet (`CIF-86`) |

### 3.7 Process sent

`[DERIVED]` As in Punjab & Haryana, only process sent through NSTEP goes to CIS. Process sent
any other way (post, SMS, email, by hand) is not sent to CIS, nor is its status. Police
(NSTEP) is a channel in Gujarat at launch ([`process.md`](process.md) §13.1).

On staging, no process reached NSTEP: CIS saved the process and its addressee, but never
generated the summons draft, so nothing could be published.

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-03` | Process sent through NSTEP ([`process.md`](process.md) §6.2, Police (NSTEP)) goes to CIS like everything else DRISTI sends (§1.1): the scripts create the process in CIS with the fields below, upload the signed process and publish it, and CIS sends it on to NSTEP. `[DERIVED]` As in Punjab & Haryana, NSTEP delivers it to the police, and a court's own bailiffs serve process through DRISTI itself (By hand, [`process.md`](process.md) §6.2), not through NSTEP. |

Fields sent with process through NSTEP (`CIS-03`).

**Settled** — what DRISTI sends, and where each value comes from or how it is worked out:

| ID | Field | What is sent |
|---|---|---|
| `CIF-88` | Recipient | The person the process is addressed to, and whether they are an accused or a witness |
| `CIF-89` | Act and section | For a Section 138 case: Negotiable Instruments Act, section 138 |
| `CIF-90` | Next date | The date of the hearing the process is issued for |
| `CIF-91` | Signed process | The signed process document |
| `CIF-96` | Act and section for a PSS Act case | As at filing (`CIF-25`) |
| `CIF-94` | Address | `[DERIVED]` As in Punjab & Haryana: the address chosen for the process, as text, with CIS's codes for its state, district and police station. The police station is the one entered for the process ([`process.md`](process.md) `PRC-03`). The codes are sent in case NSTEP uses them to route the process. On staging, Ahmedabad's police station codes were captured; the rest come from NIC. `[GAP]` The police station list for Gujarat is still open ([`efiling.md`](efiling.md) `Q-8`) |
| `CIF-106` | Who the process is for | `[DERIVED]` As in Punjab & Haryana: set from the process's delivery channel ([`process.md`](process.md) §6.2); process sent by Police (NSTEP) is marked for the officer in charge of the police station. CIS's code for it in Gujarat is not known |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-93` | Process type | CIS check | It is sent as the CIS process form matched to the process type in the table below. Gujarat's CIS has 38 criminal process forms, numbered by BNSS section. Verify the matches |
| `CIF-110` | Process fee: whether paid or free, and the amount | CIS check | CIS's process screen has both. Check whether CIS requires them. If it does, send the process fee DRISTI charged ([`payment-logic.md`](payment-logic.md)) |
| `CIF-95` | Date of offence | Owner decision | The same data as `CIF-27`, resolved the same way. CIS prints it on the summons it drafts |
| `CIF-102` | Cause of action: text | Owner decision | The same data as `CIF-28`, resolved the same way. CIS prints it on the summons it drafts |

**Process types** `[DERIVED]` (`CIF-93`). A proposed match, to verify.

| DRISTI process type | CIS process form |
|---|---|
| Summons to an accused | 4000001 Summons to accused [63] |
| Summons to a witness | 4000020 Summons to witness [63, 267] |
| Bailable warrant against an accused | 4000041 Bailable warrant [72–73] |
| Non-bailable warrant against an accused | 4000002 Non-bailable warrant [72–73] |
| Bailable or non-bailable warrant against a witness | 4000008 Warrant to bring witness [90] |
| Proclamation of an accused | 4000003 Proclamation requiring the appearance of an accused [84] |
| Attachment | 4000006 Attachment of the property of an accused [85] |
| Notice (Form 54, Notice to Respondent) | Not matched yet |

Notice and attachment cannot go by Police (NSTEP) ([`process.md`](process.md) §6.3), so they do not reach CIS today.

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-24` | When the scripts have created the process in CIS, DRISTI reads CIS's process number from the import file and records it against the process. |
| `CIS-03a` | The status of process sent through NSTEP comes back from CIS in the import file each time the scripts run, and DRISTI records it in the case ([`process.md`](process.md) §6.2). `[DERIVED]` As in Punjab & Haryana, everything CIS holds about each report comes back. On staging, CIS's NSTEP screen shows the date of service, the status of service, the reason, the NSTEP status and the details of the email sent. Where each goes in DRISTI is in the table below. `[GAP]` The values each status and reason can take (`Q-5`). |

**Where each detail goes** `[DERIVED]` (`CIS-03a`, [`process.md`](process.md) §3.2). As in Punjab & Haryana.

| From CIS | In DRISTI |
|---|---|
| Served or not served | The process's status, from the statuses table below |
| Date of service | The status date of the outcome |
| Reason | The reason (`DSP-09`). `[GAP]` NSTEP's reasons in Gujarat, and their match to DRISTI's (`Q-5`) |
| Photo or signature file, where CIS holds one | The supporting file (`DSP-08`) |
| Remark, how it was served, who served it, the office, the dates published and allocated, the NSTEP status, and the details of the email sent, where CIS holds them | One comment (`DSP-08`), in this order, leaving out any that are empty |
| A report the court rejects in CIS, where Gujarat's CIS records one | The process becomes Errored ([`process.md`](process.md) `DSP-11`), with the rejection remark as its comment; the process may then be resent |

**Statuses** `[DERIVED]` (`CIS-03a`). As in Punjab & Haryana. On staging, CIS sorts process as
Pending, Served or Unserved.

| From CIS | In DRISTI ([`process.md`](process.md) §10.1) |
|---|---|
| Pending, published or allocated | No change: the process stays Sent. If the scripts cannot create or publish the process in CIS, it becomes Errored (process `DSP-11`) |
| Served | Delivered; for a warrant or proclamation, Executed. How it was served goes in the comment |
| Unserved | Not delivered; for a warrant or proclamation, Not executed, with the reason |

### 3.8 Fields not sent

The CIS fields DRISTI does not fill in, and why. On staging, CIS saved the record without them.

| ID | Touchpoint | Field | Why it is not sent |
|---|---|---|---|
| `CIF-20` | Case submitted (§3.1) | Accused: age | DRISTI does not collect it, and CIS does not require it |
| `CIF-22` | Case submitted (§3.1) | In the local language: each party's name and address, the cause of action text and the relief | CIS does not require them at filing; they were blank on every staging case. At registration, the names and addresses are `CIF-64` |
| `CIF-26` | Case submitted (§3.1) | FIR number | The case is a private complaint (`CIF-16`); CIS accepts it blank |
| `CIF-38` | Scrutiny completed (§3.2) | Objections in the local language | CIS does not require them |
| `CIF-48` | Case registered (§3.3) | FIR number, year and date | The case is a private complaint |
| `CIF-55` | Case registered (§3.3) | Each complainant and accused: state and district | `[DERIVED]` CIS does not require them, as in Punjab & Haryana. CIS prints them on the summons it drafts |
| `CIF-60` | Case registered (§3.3) | Each complainant and accused: taluka | CIS does not require it |
| `CIF-61` | Case registered (§3.3) | Each complainant and accused: salutation | CIS does not require it, though it marks it with a star |
| `CIF-62` | Case registered (§3.3) | Each complainant and accused: father's or husband's name, and which of the two | CIS does not require them. CIS prints them on the summons when they are given |
| `CIF-63` | Case registered (§3.3) | Each complainant and accused: nationality | CIS does not require it |
| `CIF-64a` | Case registered (§3.3) | In the local language: the cause of action text and the relief | CIS does not require them |
| `CIF-75` | Hearing held (§3.5) | Each accused: the process issued to them | Gujarat's hearing screen has no such field |
| `CIF-76` | Hearing held (§3.5) | Each accused: status of their examination under section 313 CrPC / section 351 BNSS | Gujarat's hearing screen has no such field |
| `CIF-77` | Hearing held (§3.5) | Whether the hearing was held by video conference | Gujarat's hearing screen has no such field |
| `CIF-78a` | Hearing held (§3.5) | Where the hearing is adjourned, the reason | `[DERIVED]` CIS does not require it, as in Punjab & Haryana. Gujarat's CIS has only two local reasons |
| `CIF-92` | Process sent (§3.7) | Amount | CIS takes it from the case's Valuation (`CIF-103`) |

---

## 4. Open questions

### 4.1 Master data from CIS

Lists of values that DRISTI has to take from CIS, or match to CIS, before it can send data.
The lists of hearing purposes, disposal types, process forms and organisation types are in
the rows that use them (`CIF-74`, `CIF-86`, `CIF-93`, `CIF-105`).

| ID | Master data | Used for | Blocking |
|---|---|---|---|
| `Q-5` | The statuses and reasons that come back from NSTEP through Gujarat's CIS, and which process status and reason in [`process.md`](process.md) each maps to. None came back on staging, because no process could be published | Process through NSTEP (`CIS-03a`) | Yes |

### 4.2 Fields to send

Questions about the fields DRISTI sends to CIS.

None open beyond the fields in §3.

### 4.3 Other open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-30` | Do the scripts put a case into Gujarat's CIS through e-Filing 3.0 and a clerk's verification, or straight through CIS's filing screen (§1.2)? To ask NIC | Yes |
| `Q-31` | When a case is converted from eCR EN or eCR MA to eCC (`CIS-16`), does its CNR stay the same? To ask NIC | Yes |

### 4.4 Open fields by kind

The fields in §3 that are still open, by kind (§3). A field that CIS asks for at more than one touchpoint is counted once, under the row that says how it is resolved.

| Kind | Fields | Count |
|---|---|---|
| CIS check | `CIF-18`, `CIF-74`, `CIF-86`, `CIF-93`, `CIF-110` | 5 |
| Possible DRISTI change | `CIF-19` (also `CIF-58`), `CIF-64`, `CIF-107`, `CIF-109` | 4 |
| Owner decision | `CIF-04` (also `CIF-53`, `CIF-104`), `CIF-103` (also `CIF-53`), `CIF-27` (also `CIF-66`, `CIF-95`), `CIF-28` (also `CIF-66`, `CIF-102`), `CIF-29` (also `CIF-66`), `CIF-54`, `CIF-78`, `CIF-108`; `CIF-105` for Unlimited company, Limited liability partnership, HUF and NGO; `CIF-17` for DRISTI's Other | 10 |

---

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`cis-integration-gujarat` there appears here automatically. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — CIS Integration — Gujarat
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("cis-integration-gujarat")
```

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — CIS Integration — Gujarat
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("cis-integration-gujarat")
```

### Notifications

```superhuman-view
name: Notifications — CIS Integration — Gujarat
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("cis-integration-gujarat")
```

### Events

```superhuman-view
name: Events — CIS Integration — Gujarat
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("cis-integration-gujarat")
```

---

## Change log

- v0.2 — 2026-12-23; brought to the shape of the Punjab & Haryana document (new §1.4, §1.5, §3.8; Settled tables say what is sent), with the results of the Gujarat staging run from the CIS field mapping sheet, and the owner's Punjab & Haryana decisions that are not specific to that state carried over as `[DERIVED]`. §1.1: every touchpoint goes through the export and import files. §1.2: how a case reaches Gujarat's CIS today, and `Q-30`. Case submitted: nothing is sent (`CIS-13`; `Q-1` answered); the case type is the type chosen at scrutiny (`CIF-01`); PSS Act case as eCC with act code 364 (`CIF-25`); gender codes (`CIF-17`, `CIF-21`); mobile and email when present (`CIF-23`, `CIF-24`); institutions and organisation types (`CIF-18`, `CIF-105`, with Gujarat's 29 types); amount, jurisdiction value, date of offence, cause of action and relief are owner decisions with the staging evidence (`CIF-04`, `CIF-103`, `CIF-27`, `CIF-28`, `CIF-29`). Scrutiny: filed, scrutinised and registered in the same run (`CIS-23`); every round, date received again, forward for registration and the characters CIS accepts (`CIF-36`, `CIF-39`, `CIF-40`, `CIF-34`); new compliance due date (`CIF-107`); filing number and CNR read from the import file (`CIS-04`). Registration: new allocation step (`CIS-22`); court location codes (`CIF-56`); listing purpose candidates (`CIF-54`); Gujarati name and address needed for further parties (`CIF-64`); registration number read from the import file (`CIS-04a`). Stage changes are not sent (§3.4; `CIS-06`, `CIF-99`, `CIF-100`, `Q-12` withdrawn). Hearings: proposed purpose match (`CIF-74`; `Q-14` answered); business or no business (`CIF-78`; `Q-11`, `Q-15` answered); no fields for process per accused, section 313 status or video conference (`CIF-75`, `CIF-76`, `CIF-77`). Orders: CIS order types (`CIF-81`); new reportable, local language and publish declaration (`CIF-108`). Cognizance: eCR EN and eCR MA cases converted to eCC (`CIS-16`, `CIS-04b`; `CIF-101`, `Q-22` answered); new `Q-31` on the CNR at conversion. Applications are not sent (§3.6.3; `CIS-09`, `CIF-97`, `CIF-98` withdrawn). Disposal: proposed disposal-type match (`CIF-86`; `Q-16` answered); contested (`CIF-87`); new sentence of each convicted accused (`CIF-109`). Process: only NSTEP process goes to CIS (`CIS-10`, `Q-10`, `Q-13`, `Q-17` withdrawn); proposed process-form match (`CIF-93`); address, who the process is for, new process fee (`CIF-94`, `CIF-106`, `CIF-110`); read-back and statuses as in Punjab & Haryana (`CIS-03a`). New §3.8 Fields not sent, with `CIF-64a` and `CIF-78a`. `Q-3` dropped.
- v0.1 — 2026-12-23; split from the CIS Integration document at its v0.20, which now covers Punjab & Haryana only ([`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md)). Its Gujarat requirements and questions move here with their IDs (`CIS-13`, `CIS-14`, `CIS-04`, `CIS-04a`, `CIS-16`, `CIS-04b`, `CIF-101`, `Q-1`, `Q-22`), with the requirements that covered both states. The Punjab & Haryana-only requirements stay there (`CIS-12`, `CIS-22`, `CIS-01`, `CIS-02`, `Q-26`). §1.2 points to the Punjab & Haryana document for PUCAR's CIS scripts. Earlier versions are in that document's change log.
