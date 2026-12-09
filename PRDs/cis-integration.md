# CIS Integration

**Status:** v0.19 — 2026-12-09; the case always goes to CIS when it is submitted; `CIF-22`: if CIS requires the local-language text, DRISTI fills it in itself, to be corrected at Register, and only if that is not feasible or acceptable is it collected in e-filing. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the integration with CIS

What DRISTI sends to and receives from CIS, the court's case-management software, in
each state, and when. Which numbers CIS generates, and their formats, are in
[`case-numbers.md`](case-numbers.md).

How the data gets from DRISTI into CIS, and who is responsible for it, is in §1.1.

The CIS fields in §3 are those of Punjab & Haryana's CIS, as filled in by PUCAR's CIS
scripts for Panchkula (§1.2).
Gujarat is taken to use the same fields until a difference is known.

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

The scripts cover Punjab & Haryana's CIS only. They do not cover a change of the case's
stage or the decision of an application.

### 1.3 Work left

Once the open questions in §3 and §4 are answered, the work left is:

- The scripts are updated to send what this PRD settles.
- The export file's format is defined, and DRISTI produces the export file.
- The import file's format is defined, the scripts produce it, and DRISTI reads it in.
- The scripts are documented: how to run them, and how to read and act on the errors
  they report.

`[OWNER]` Court staff are likely to run the scripts as a batch at the end of each day.

---

## 2. Touchpoints at a glance

The points in a case's life where DRISTI and CIS exchange data, in the order a case
usually meets them. In Punjab & Haryana, PUCAR's report to the High Court counts 19 such
points without listing them (`Q-3`); the touchpoints below are those that can be traced
to a source today.

| Touchpoint | Gujarat | Punjab & Haryana |
|---|---|---|
| Case submitted (§3.1) | Sends: open (`CIS-13`) | Sends the filing fields (`CIS-12`) and allocates the case (`CIS-22`); gets the CIS filing number and CNR (`CIS-01`) |
| Scrutiny completed (§3.2) | Sends the filing fields (`CIS-14`) and the scrutiny result (`CIS-23`); gets the filing number and CNR (`CIS-04`) | Sends the scrutiny result (`CIS-23`) |
| Case registered (§3.3) | Sends registration and party details (`CIS-05`); gets the registration number (`CIS-04a`) | Sends registration and party details (`CIS-05`); gets the case number (`CIS-02`) |
| Case stage changes (§3.4) | Sends each stage change (`CIS-06`) | Sends each stage change (`CIS-06`) |
| Hearing held (§3.5) | Sends the hearing's date, outcome and adjournment reason (`CIS-07`) | Sends the hearing's date, outcome and adjournment reason (`CIS-07`) |
| Order takes effect: every order (§3.6.1) | Sends the order (`CIS-08`) | Sends the order (`CIS-08`) |
| Order takes effect: Cognizance (§3.6.2) | Sends: open (`CIS-16`); gets the case number (`CIS-04b`) | Sent as a stage change (§3.4) |
| Order takes effect: Application action (§3.6.3) | Whether Gujarat records an outcome for CIS is open (`CIS-09`) | Sends the outcome for CIS (`CIS-09`) |
| Order takes effect: Disposal (§3.6.4) | Sends the disposal details and how the case ended (`CIS-11`) | Sends the disposal details and how the case ended (`CIS-11`) |
| Process sent (§3.7) | Process to the police through NSTEP goes via CIS (`CIS-03`); its process number (`CIS-24`) and status (`CIS-03a`) come back; sends each process's dispatch status (`CIS-10`) | Process to the police through NSTEP goes via CIS (`CIS-03`); its process number (`CIS-24`) and status (`CIS-03a`) come back; sends each process's dispatch status (`CIS-10`) |

---

## 3. Touchpoints

Each touchpoint says what DRISTI sends to CIS and what it gets back. A requirement that
names no state applies in Gujarat and Punjab & Haryana. Where something is not known yet, a
`[GAP]` row holds its place.

Each touchpoint's fields are in two tables. **Settled** lists the fields DRISTI has and
sends as they are, with the field each value is taken from; e-filing fields are those of
[`efiling.md`](efiling.md). **Still open** lists the rest, each with what is open and how to
resolve it, and one of three kinds: *CIS check*, where only information from CIS is missing
(its codes, or what a field means or accepts); *Possible DRISTI change*, where DRISTI may
have to collect or record data it does not today; and *Owner decision*, where DRISTI has the
data but which value to send is not decided. A field takes the kind of the furthest step it
may need. Every field has an ID. §4.4 lists the open fields by kind.

### 3.1 Case submitted

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-12` | Punjab & Haryana: when a case is submitted, DRISTI sends CIS the fields below, so that CIS generates the filing number and CNR. |
| `CIS-22` | Punjab & Haryana: once CIS has filed the case, DRISTI allocates it in CIS to the court it was filed in, with an allocation date, a first date and the first date's purpose. `[GAP]` Which allocation date, first date and purpose are sent (`Q-26`). |
| `CIS-13` | `[GAP]` Gujarat: whether DRISTI sends anything to CIS when a case is submitted (`Q-1`). |

**Settled** — DRISTI has these and sends them as they are:

| ID | Field | Taken from |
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

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-04` | Amount, court fee and fee paid | CIS check | DRISTI has the case filing fee ([`efiling.md`](efiling.md) §19.1). The CIS scripts send it in CIS's amount field, and the fee paid in a separate court fee field. At registration, the same amount field takes the amount in dispute (`CIF-53`), so the scripts may have it wrong at filing. (1) Check what the filing form's amount field is for. (2) If it is the court fee, send the case filing fee; if it is the amount in dispute, send that, as at registration (`CIF-53`), and send the case filing fee as the fee paid |
| `CIF-103` | Jurisdiction value | CIS check | The CIS scripts send it empty. At registration, the same field takes the amount in dispute (`CIF-53`). (1) Check whether CIS's filing form requires it. (2) If it does, send the amount in dispute, as at registration (`CIF-53`) |
| `CIF-17` | Complainant: gender | Possible DRISTI change | DRISTI has `LIT-5a`, which is optional, so it may be empty. (1) Check whether CIS requires gender. (2) If it does, make `LIT-5a` mandatory. (3) Get CIS's gender codes and match DRISTI's values to them |
| `CIF-18` | Complainant and accused: type of institution | CIS check | DRISTI has `LIT-17` and `ACC-4`. Get CIS's list of organisation codes and match DRISTI's values to it |
| `CIF-19` | Advocate: CIS advocate code | Possible DRISTI change | CIS has its own code for each advocate, separate from the bar registration number. (1) Check whether looking up CIS's code by the bar registration number (`ADV-3`) always finds the advocate. (2) If it can fail, decide what DRISTI does then. (3) If nothing else resolves it and CIS requires the code, one option is to change advocate registration on DRISTI ([`account-creation.md`](account-creation.md) §5.1) so that the code is added there |
| `CIF-20` | Accused: age | Possible DRISTI change | DRISTI does not collect it. (1) Check whether CIS requires it. (2) If it does, collect it in e-filing |
| `CIF-21` | Accused: gender | Possible DRISTI change | DRISTI does not collect it. (1) Check whether CIS requires it. (2) If it does, collect it in e-filing |
| `CIF-22` | In the local language: each party's name and address, the cause of action text and the relief | Possible DRISTI change | DRISTI does not collect them at filing. The cause of action and relief are the texts chosen in `CIF-28` and `CIF-29`. (1) Check whether CIS's filing form requires them. (2) If it does, DRISTI fills them in itself: it converts the English text into the local language's script letter by letter, using an existing library and no AI, and the person registering the case corrects it at Register (`CIF-64`). The result has mistakes, and the cause of action and relief come out as English words written in the local script, not translated. Until Register, CIS holds that text. (3) Only if step 2 is not technically feasible, or its result is not acceptable, collect them in the local language in e-filing |
| `CIF-23` | Complainant: email; for an institution, mobile and email | Possible DRISTI change | DRISTI has `LIT-6`; for an institution, `LIT-19` and `LIT-20`; all may be empty. (1) Check whether CIS requires them. (2) If it does, make them mandatory in e-filing |
| `CIF-24` | Accused: mobile and email | Possible DRISTI change | DRISTI has `ACC-6` and `ACC-7`; both may be empty. (1) Check whether CIS requires them. (2) If it does, decide what DRISTI sends when they are empty |
| `CIF-25` | Case type, and act and section, for a PSS Act case | CIS check | CIS's case type for a PSS Act case ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `PSS-01`), and its code for section 25 of the Payment and Settlement Systems Act, 2007, are not known. Get them from CIS |
| `CIF-26` | FIR number | CIS check | A §138 case is a private complaint and has no FIR number, but the CIS scripts write the cheque amount (`CHQ-2`) into this field. Send it empty, as at registration (`CIF-48`), and check that CIS accepts an empty FIR number once the case is marked as a private complaint (`CIF-16`) |
| `CIF-27` | Date of offence | Owner decision | DRISTI has both candidate dates: the date of return (`CHQ-9`) and the date of cause of action (`JUR-9`). Decide which to send |
| `CIF-28` | Cause of action: text | Owner decision | Find out what CIS uses this field for, separately from the date of cause of action (`CIF-15`), then decide what DRISTI sends |
| `CIF-29` | Relief | Owner decision | Decide which text to send. The options are: (1) the Final Relief (`PRY-3`); (2) where the filer gave an Interim Relief (`PRY-2`), the Interim Relief and the Final Relief together |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-01` | Punjab & Haryana: when a case is submitted, DRISTI gets the CIS filing number and the CNR from CIS and records them against the case (case-numbers `CNO-14a`, `CNO-14b`). DRISTI's own filing number, given when the draft was created, stays the case's active number (case-numbers `CNO-14`, `CNO-16`). |

### 3.2 Scrutiny completed

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-14` | Gujarat: when scrutiny is completed, DRISTI sends CIS the fields in §3.1, so that CIS generates the filing number and CNR. |
| `CIS-23` | When scrutiny is completed, DRISTI sends CIS the scrutiny result, with the fields below. |

**Settled** — DRISTI has these and sends them as they are:

| ID | Field | Taken from |
|---|---|---|
| `CIF-30` | Whether there were objections | Whether the case was sent back ([`scrutiny-registration.md`](scrutiny-registration.md) §5, `SCR-06`) |
| `CIF-31` | Scrutiny date | When the scrutiny officer sent the case back or forwarded it |
| `CIF-32` | Date returned | When the case was sent back |
| `CIF-33` | Date resubmitted | When the filer resubmitted the case |
| `CIF-34` | Objection description | The officer's comments on the fields, sections and documents marked as errors ([`scrutiny-registration.md`](scrutiny-registration.md) §5); where there is more than one, they are joined into one text with a separator |
| `CIF-35` | CNR or filing number | What DRISTI got from CIS: in Punjab & Haryana when the case was submitted (`CIS-01`), in Gujarat when scrutiny was completed (`CIS-04`) |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-36` | Each round of scrutiny | CIS check | A case can be sent back more than once. CIS's form takes one round of dates at a time and keeps an objection history, but the CIS scripts send only one round. (1) Find out whether CIS records each round separately. (2) Decide whether DRISTI sends every round or only the last |
| `CIF-38` | Objections in the local language | Possible DRISTI change | DRISTI does not collect them. (1) Check whether CIS requires them. (2) If it does, add them to scrutiny ([`scrutiny-registration.md`](scrutiny-registration.md) §5) |
| `CIF-39` | Date received again | CIS check | CIS has a field for the date the court received the case back, separate from the date resubmitted (`CIF-33`); on DRISTI these may be the same. (1) Find out what CIS means by it. (2) Decide which date DRISTI sends |
| `CIF-40` | Objection flag | CIS check | The CIS scripts always set it to yes. (1) Find out what it means. (2) Decide which value DRISTI sends |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-04` | Gujarat: when scrutiny is completed, DRISTI gets the filing number and CNR from CIS and records them against the case (case-numbers `CNO-02`, `CNO-05`). |

### 3.3 Case registered

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-05` | When the case is registered, DRISTI sends CIS the fields below. |

**Settled** — DRISTI has these and sends them as they are:

| ID | Field | Taken from |
|---|---|---|
| `CIF-41` | Registration date | When the case is registered |
| `CIF-42` | Each complainant and accused: name and address | Complainant: name `LIT-4` and address `LIT-7`; for an institution, `LIT-18` and `LIT-21`. Accused: name `ACC-2`, for an institution `ACC-5`, and the accused's first address (`ACC-8…12`) |
| `CIF-43` | Complainant: mobile | `LIT-3`, for an individual |
| `CIF-44` | Complainant: age | `LIT-5`, for an individual; an institution has no age |
| `CIF-45` | Each complainant and accused: pincode | The address ([`efiling.md`](efiling.md) §5) |
| `CIF-46` | Complainant's advocate: name and bar registration number | `ADV-4` and `ADV-3` |
| `CIF-47` | Accused's advocate: name and bar registration number | The accused's advocate, where one is on the case ([`join-a-case.md`](join-a-case.md)) |
| `CIF-48` | FIR number, year and date | None: the case is a private complaint |
| `CIF-49` | Police or private complaint, and police station | A private complaint; the police station is left empty |
| `CIF-50` | Cause of action: date | `JUR-9` |
| `CIF-51` | Filing date and time | When the case was submitted |
| `CIF-52` | Act and section | For a Section 138 case: Negotiable Instruments Act, section 138 |
| `CIF-53` | Amount and jurisdiction value | The amount in dispute: the sum of all cheque amounts (`CHQ-2`) or, for a PSS Act case, of all transfer amounts ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `DBT-1`) |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-54` | Listing date and purpose | Owner decision | DRISTI has no listing date or purpose when a case is registered. (1) Check whether CIS requires them. (2) If it does, decide what DRISTI sends. One option is the date the case becomes due for cognizance after registration, with the purpose Cognizance. CIS's list of purposes for Punjab & Haryana has no Cognizance, so it would be matched to one of CIS's purposes (`Q-14`) |
| `CIF-55` | Each complainant and accused: state and district | CIS check | DRISTI has them in the address ([`efiling.md`](efiling.md) §5). Get CIS's codes and match DRISTI's values to them |
| `CIF-56` | Case location: state, district and taluka | CIS check | The court's. Get CIS's codes for each court's state, district and taluka. Once they are known, DRISTI stores them with each court |
| `CIF-57` | Complainant: gender | Possible DRISTI change | The same data as `CIF-17`, resolved the same way. Check CIS's registration form on its own: it may require the field even where the filing form does not, and then DRISTI can no longer leave it empty |
| `CIF-58` | Each advocate: CIS advocate code | Possible DRISTI change | The same data as `CIF-19`, resolved the same way. Check CIS's registration form on its own: it may require the field even where the filing form does not, and then DRISTI can no longer leave it empty |
| `CIF-59` | Accused: age and gender | Possible DRISTI change | The same data as `CIF-20` and `CIF-21`, resolved the same way. Check CIS's registration form on its own: it may require the fields even where the filing form does not, and then DRISTI can no longer leave them empty |
| `CIF-60` | Each complainant and accused: taluka | Possible DRISTI change | DRISTI does not collect it. Try these in order: (1) check whether CIS accepts it blank; (2) look the taluka up from the pincode; (3) collect it in e-filing |
| `CIF-61` | Each complainant and accused: salutation | Possible DRISTI change | DRISTI does not collect it. Avoid collecting it if at all possible. Try these in order: (1) check whether CIS accepts it blank; (2) check whether DRISTI can send a value on its own, without anyone having to enter it; (3) only if nothing else works, collect it in e-filing |
| `CIF-62` | Each complainant and accused: father's or husband's name, and which of the two | Possible DRISTI change | DRISTI does not collect it. Avoid collecting it if at all possible. (1) Check whether CIS accepts it blank. (2) Only if it does not, collect it in e-filing |
| `CIF-63` | Each complainant and accused: nationality | Possible DRISTI change | DRISTI does not collect it. Avoid collecting it if at all possible. Try these in order: (1) check whether CIS accepts it blank; (2) check whether one fixed value can be sent for everyone; (3) only if nothing else works, collect it in e-filing |
| `CIF-64` | In the local language: each complainant's and accused's name and address, and the cause of action text | Possible DRISTI change | DRISTI does not collect them at filing. At Register, the person registering the case types in each party's name and address, and the cause of action text, in the local language ([`court-roles.md`](court-roles.md), Case registerer) |
| `CIF-65` | Complainant's email and an institution's mobile and email; accused's mobile and email | Possible DRISTI change | The same data as `CIF-23` and `CIF-24`, resolved the same way. Check CIS's registration form on its own: it may require the fields even where the filing form does not, and then DRISTI can no longer leave them empty |
| `CIF-66` | Date of offence, cause of action text and relief | Owner decision | The same data as `CIF-27`, `CIF-28` and `CIF-29`, resolved the same way |
| `CIF-67` | Act and section for a PSS Act case | CIS check | The same data as `CIF-25`, resolved the same way |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-04a` | Gujarat: when the case is registered, DRISTI gets the registration number from CIS and records it against the case (case-numbers `CNO-03`). A case registered at Scrutiny gets its filing number and registration number together, at Register (case-numbers `CNO-03a`). |
| `CIS-02` | Punjab & Haryana: when the case is registered, DRISTI gets its case (registration) number from CIS and records it against the case (case-numbers `CNO-15`). |

### 3.4 Case stage changes

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-06` | When the case's primary stage changes ([`case-lifecycle.md`](case-lifecycle.md) §3), DRISTI sends the new stage to CIS. `[GAP]` The fields are still open (`CIF-99`, `CIF-100`). |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-99` | Case stage | CIS check | DRISTI has the primary stage ([`case-lifecycle.md`](case-lifecycle.md) §3). Get CIS's list of case stages and match each primary stage to one of them (`Q-12`); the report names cognizance, bail, evidence, arguments and disposal |
| `CIF-100` | Other fields CIS takes when the case's stage changes | CIS check | The CIS scripts do not cover a change of stage, so it is not known which other fields CIS takes. Find out from CIS's form |

### 3.5 Hearing held

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-07` | For each hearing, DRISTI sends CIS the fields below. Hearings and their states are in [`order-generation.md`](order-generation.md) §10. |

**Settled** — DRISTI has these and sends them as they are:

| ID | Field | Taken from |
|---|---|---|
| `CIF-68` | Date of the hearing | The hearing |
| `CIF-69` | Who was present | Attendance ([`order-generation.md`](order-generation.md) §9.1) |
| `CIF-70` | Next hearing date | The next hearing ([`order-generation.md`](order-generation.md) §9.2) |
| `CIF-71` | Business: what was done at the hearing | The diary entry of the order linked to the hearing ([`order-generation.md`](order-generation.md) `PUB-04`: the Summary in Punjab & Haryana, the Roznama in Gujarat) |
| `CIF-72` | Each accused: whether they appeared | Attendance ([`order-generation.md`](order-generation.md) §9.1) |
| `CIF-73` | Whether the case is adjourned sine die | Yes when the order linked to the hearing records that the case is *Not listed again* ([`order-generation.md`](order-generation.md) §9.2) and does not dispose of the case; otherwise no |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-74` | Next hearing's purpose | CIS check | DRISTI has the next hearing's purpose ([`order-generation.md`](order-generation.md) §9.2). Match DRISTI's hearing purposes to CIS's list of purposes (`Q-14`). Use only the small set of CIS's purposes that apply to a Section 138 or PSS Act case, not CIS's whole list |
| `CIF-75` | Each accused: the process issued to them, with its date | CIS check | CIS takes one process per accused at each hearing, from its own list, separate from the process types in §3.7; only Summons (code 3) is known. (1) Get CIS's list, using only the values that apply to a Section 138 or PSS Act case. (2) Match DRISTI's process types to it. Where an accused has had more than one process, send the latest |
| `CIF-76` | Each accused: status of their examination under section 313 CrPC / section 351 BNSS | Possible DRISTI change | DRISTI does not record it, and CIS's values for it are not known. (1) Check whether CIS requires it. (2) If it does, get CIS's values. (3) Check whether DRISTI can work the status out from the hearing or its order. (4) Only if it cannot, decide where DRISTI records it |
| `CIF-77` | Whether the hearing was held by video conference | Possible DRISTI change | DRISTI does not record it. Try these in order: (1) check whether CIS requires it; (2) if it does, check whether DRISTI can always send no; (3) only if it cannot, decide where DRISTI records it |
| `CIF-78` | The hearing's outcome and, where it is adjourned, the reason | Possible DRISTI change | DRISTI does not record either (`Q-11`), and whether CIS takes them is not known (`Q-15`). Try these in order: (1) get CIS's list of adjournment reasons; (2) check whether DRISTI can tell that a hearing was adjourned from whether its order added any order items; (3) if it cannot, check whether CIS requires it. If CIS does not, leave it for a later version. If CIS does, the order records whether the hearing was adjourned and, if so, the reason, chosen from CIS's list; both are required |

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

**Settled** — DRISTI has these and sends them as they are:

| ID | Field | Taken from |
|---|---|---|
| `CIF-79` | Case | The case's CNR and its CIS case number (`CIS-02`; in Gujarat, `CIS-04b`) |
| `CIF-80` | Order number and date | The order |
| `CIF-81` | Document type | Copy of judgment for an order with Judgement in it; copy of order for any other |
| `CIF-82` | Signed order | The signed order document |

#### 3.6.2 Cognizance

The order item Cognizance (#14).

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-16` | Gujarat: when cognizance is taken, DRISTI sends CIS what it needs to generate the case number. `[GAP]` The fields are still open (`CIF-101`). |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-101` | The fields CIS needs to generate the case number, Gujarat | CIS check | Not known: the CIS scripts are Punjab & Haryana's (`Q-22`). Find out from Gujarat's CIS which fields it needs |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-04b` | Gujarat: when cognizance is taken, DRISTI gets the case number from CIS and records it against the case (case-numbers `CNO-04`). A case dismissed without cognizance being taken gets no case number. |

#### 3.6.3 Application action

The order item that decides an application
([`application-lifecycle.md`](application-lifecycle.md) `ALC-33`).

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-09` | In states that record an outcome for CIS, when an application is decided, DRISTI sends that outcome to CIS. The outcome, and its list of values per state, are in [`application-lifecycle.md`](application-lifecycle.md) `ALC-36`; an application dismissed at review is recorded as Disposed (`ALC-19`). `[GAP]` The fields are still open (`CIF-97`, `CIF-98`). |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-97` | Outcome of the application | CIS check | DRISTI records it as order data in states that record one (application-lifecycle `ALC-36`). Whether Gujarat records one, and Punjab & Haryana's list of values, are not known (application-lifecycle `Q-15`). Get them from CIS and match DRISTI's values to them |
| `CIF-98` | Other fields CIS takes when an application is decided | CIS check | The CIS scripts do not cover deciding an application, so it is not known which other fields CIS takes. Find out from CIS's form |

#### 3.6.4 Disposal

The order items that dispose of the case: Judgement (#15), Dismiss case (#16), Withdrawal
of case (#11), Case settlement (#8) and Case transfer (#7) — the triggers of the
Post-Judgement and Post-Disposal stages in [`case-lifecycle.md`](case-lifecycle.md) §3.

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-11` | When the case is disposed of, DRISTI sends CIS the fields below. |

**Settled** — DRISTI has these and sends them as they are:

| ID | Field | Taken from |
|---|---|---|
| `CIF-83` | Date of decision | The date of the order that disposes of the case |
| `CIF-84` | Who was present | Attendance ([`order-generation.md`](order-generation.md) §9.1) |
| `CIF-85` | Business | The diary entry of the order that disposes of the case ([`order-generation.md`](order-generation.md) `PUB-04`: the Summary in Punjab & Haryana, the Roznama in Gujarat) |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-86` | Disposal type | CIS check | DRISTI has the case outcome ([`case-lifecycle.md`](case-lifecycle.md) §5). Match each case outcome to a CIS disposal type (`Q-16`). Use only the small set of CIS's disposal types that apply to a Section 138 or PSS Act case, not CIS's whole list |
| `CIF-87` | Contested or uncontested | Possible DRISTI change | DRISTI does not record it. (1) Check whether CIS requires it. (2) If it does, decide where DRISTI records it |

### 3.7 Process sent

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-03` | Process sent to the police through NSTEP goes out via CIS ([`process.md`](process.md) §6.2, Police (NSTEP)), with the fields below. |
| `CIS-10` | DRISTI sends CIS each process's dispatch status — issued, served or returned. `[GAP]` CIS's list of dispatch statuses (`Q-17`), for which channels (`Q-10`), and which fields go with each status (`Q-13`). |

Fields sent with process through NSTEP (`CIS-03`).

**Settled** — DRISTI has these and sends them as they are:

| ID | Field | Taken from |
|---|---|---|
| `CIF-88` | Recipient | The person the process is addressed to |
| `CIF-89` | Act and section | For a Section 138 case: Negotiable Instruments Act, section 138 |
| `CIF-90` | Next date | The date of the hearing the process is issued for |
| `CIF-91` | Signed process | The signed process document |

**Still open** `[GAP]`:

| ID | Field | Kind | What is open, and how to resolve |
|---|---|---|---|
| `CIF-92` | Amount | CIS check | CIS's process form carries the case's amount, with the case's date of offence and cause of action. The CIS scripts fill it with the amount CIS already holds for the case, read back from CIS before the process is made. (1) Check whether CIS fills it itself from the case. (2) If DRISTI has to send it, send the amount in dispute, as at registration (`CIF-53`) |
| `CIF-102` | Cause of action: text | CIS check | CIS's process form carries the case's cause of action text, as it does the amount (`CIF-92`). The CIS scripts fill it with the text CIS already holds for the case. (1) Check whether CIS fills it itself from the case. (2) If DRISTI has to send it, it is the same data as `CIF-28`, resolved the same way |
| `CIF-93` | Process type | CIS check | DRISTI has the process type ([`process.md`](process.md)). Get CIS's codes and match DRISTI's values to them |
| `CIF-94` | Address | CIS check | DRISTI has the address chosen for the process. Get CIS's location codes and police station codes, and match DRISTI's values to them |
| `CIF-95` | Date of offence | Owner decision | The same data as `CIF-27`, resolved the same way |
| `CIF-96` | Act and section for a PSS Act case | CIS check | The same data as `CIF-25`, resolved the same way |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-24` | When CIS generates the process, DRISTI gets CIS's process number and records it against the process. |
| `CIS-03a` | The status of process sent through NSTEP comes back through CIS, and DRISTI records it in the case ([`process.md`](process.md) §6.2): the service status and its reason, the NSTEP status, and the dates the process was published, allocated and served. `[GAP]` The values each status can take (`Q-5`). |

---

## 4. Open questions

### 4.1 Master data from CIS

Lists of values that DRISTI has to take from CIS, or match to CIS, before it can send data.

| ID | Master data | Used for | Blocking |
|---|---|---|---|
| `Q-12` | CIS's list of case stages, and which CIS stage each of DRISTI's primary stages ([`case-lifecycle.md`](case-lifecycle.md) §3) maps to | Stage changes (`CIS-06`) | Yes |
| `Q-14` | Whether DRISTI's master list of hearing purposes ([`order-template-catalogue.md`](order-template-catalogue.md), *Master data*) must match CIS's, and which CIS purpose each maps to. Punjab & Haryana's CIS list (129 purposes) is in the CIS scripts' `Data/case-proceeding-purpose-codes.json` | Hearings (`CIS-07`); the next hearing purpose in an order ([`order-generation.md`](order-generation.md) §9.2) | Yes |
| `Q-15` | CIS's lists of hearing outcomes and adjournment reasons. CIS's proceedings form, as the scripts fill it in, has no field for either: does CIS take them at all? | Hearings (`CIS-07`) | Yes |
| `Q-16` | Which CIS disposal type each of DRISTI's case outcomes ([`case-lifecycle.md`](case-lifecycle.md) §5) maps to. Punjab & Haryana's CIS types: Acquitted, Convicted, Compounded, Compounded and disposed of, Discharged, Dismissed for want of prosecution, Dismissed in default for want of prosecution, Settled by ADR, Settled in Lok Adalat, Disposed otherwise. Withdrawn, Transferred and Abated have no type of their own | Disposal (`CIS-11`) | Yes |
| — | The outcome of a decided application for CIS: whether Gujarat records one, and Punjab & Haryana's list of values. Asked in [`application-lifecycle.md`](application-lifecycle.md) `Q-15` | Application action (`CIS-09`) | — |
| `Q-17` | CIS's list of process dispatch statuses (issued, served, returned are the ones the report names), and which CIS status each process status in [`process.md`](process.md) maps to | Process dispatch status (`CIS-10`) | Yes |
| `Q-5` | The statuses that come back from NSTEP through CIS, and which process status in [`process.md`](process.md) each maps to | Process through NSTEP (`CIS-03a`) | Yes |

### 4.2 Fields to send

Questions about the fields DRISTI sends to CIS.

| ID | Touchpoint | Question | Blocking |
|---|---|---|---|
| `Q-22` | Cognizance (§3.6.2), Gujarat | Which fields does CIS need to generate the case number (`CIS-16`)? | Yes |
| `Q-13` | Process sent (§3.7) | Which fields are sent with each dispatch status (`CIS-10`)? | Yes |
| `Q-26` | Case submitted (§3.1), Punjab & Haryana | Which allocation date, first date and purpose does DRISTI send when it allocates the case in CIS (`CIS-22`)? | Yes |

### 4.3 Other open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-1` | Gujarat: does DRISTI send anything to CIS when a case is submitted (`CIS-13`)? | Yes |
| `Q-3` | Are there touchpoints beyond those in §3? The Punjab & Haryana report counts 19 points where DRISTI sends data to CIS without listing them. | Yes |
| `Q-11` | No PRD yet records a hearing's outcome or the reason it was adjourned. Where in DRISTI are they recorded (`CIS-07`)? | Yes |
| `Q-10` | Process dispatch status (`CIS-10`): is it sent to CIS for process on every channel, or only some? | No |

### 4.4 Open fields by kind

The fields in §3 that are still open, by kind (§3). A field that CIS asks for at more than one touchpoint is counted once, under the row that says how it is resolved.

| Kind | Fields | Count |
|---|---|---|
| CIS check | `CIF-04`, `CIF-103`, `CIF-18`, `CIF-25` (also `CIF-67`, `CIF-96`), `CIF-26`, `CIF-36`, `CIF-39`, `CIF-40`, `CIF-55`, `CIF-56`, `CIF-74`, `CIF-75`, `CIF-86`, `CIF-97`, `CIF-98`, `CIF-99`, `CIF-100`, `CIF-101`, `CIF-92`, `CIF-102`, `CIF-93`, `CIF-94` | 22 |
| Possible DRISTI change | `CIF-17` (also `CIF-57`), `CIF-19` (also `CIF-58`), `CIF-20` (also `CIF-59`), `CIF-21` (also `CIF-59`), `CIF-22`, `CIF-23` (also `CIF-65`), `CIF-24` (also `CIF-65`), `CIF-38`, `CIF-60`, `CIF-61`, `CIF-62`, `CIF-63`, `CIF-64`, `CIF-76`, `CIF-77`, `CIF-78`, `CIF-87` | 17 |
| Owner decision | `CIF-27` (also `CIF-66`, `CIF-95`), `CIF-28` (also `CIF-66`), `CIF-29` (also `CIF-66`), `CIF-54` | 4 |

---

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged `cis-integration`
there appears here automatically. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — CIS Integration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("cis-integration")
```

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — CIS Integration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("cis-integration")
```

### Notifications

```superhuman-view
name: Notifications — CIS Integration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("cis-integration")
```

### Events

```superhuman-view
name: Events — CIS Integration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("cis-integration")
```

---

## Change log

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
