# CIS Integration

**Status:** v0.15 — 2026-12-08; the fields DRISTI sends to CIS, and what comes back, written out for every touchpoint, each split into settled and still open, with an ID for every field. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the integration with CIS

What DRISTI sends to and receives from CIS, the court's case-management software, in
each state, and when. Which numbers CIS generates, and their formats, are in
[`case-numbers.md`](case-numbers.md).

How DRISTI writes to CIS, and what happens when CIS can't be reached or rejects the data,
are outside this PRD; they are defined elsewhere.

The CIS fields in §3 are those of Punjab & Haryana's CIS, as filled in by PUCAR's CIS
scripts for Panchkula ([`pucardotorg/cis-integration`](https://github.com/pucardotorg/cis-integration)).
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
[`efiling.md`](efiling.md). **Still open** lists the rest: fields that need CIS's own code
(`Q-24`), fields DRISTI does not collect or collects only as optional (`Q-25`), and fields
where DRISTI has the data but which value to send is not decided (`Q-26`). Every field has an
ID, and each open field says how it is to be resolved.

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
| `CIF-04` | Court fee (CIS's *amount* field), and fee paid | The case filing fee ([`efiling.md`](efiling.md) §19.1) |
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

| ID | Field | What is open | How to resolve |
|---|---|---|---|
| `CIF-17` | Complainant: gender | From `LIT-5a`, which is optional, so it may be empty; needs CIS's gender code (`Q-24`, `Q-25`) | Check whether CIS requires gender; if it does, make `LIT-5a` mandatory. Then get CIS's gender codes and match DRISTI's values to them |
| `CIF-18` | Complainant and accused: type of institution | From `LIT-17` and `ACC-4`; needs CIS's organisation code (`Q-24`) | Get CIS's code list and match DRISTI's values to it |
| `CIF-19` | Advocate: CIS advocate code | CIS's own code for the advocate, separate from the bar registration number (`Q-24`) | Check whether looking up CIS's code by the bar registration number (`ADV-3`) always finds the advocate. If it can fail, decide what DRISTI does then. If the lookup can fail, nothing else resolves it and CIS requires the code, one option is to change advocate registration on DRISTI ([`account-creation.md`](account-creation.md) §5.1) so that the code is added there |
| `CIF-20` | Accused: age | Not collected (`Q-25`) | Check whether CIS requires it; if it does, collect it in e-filing |
| `CIF-21` | Accused: gender | Not collected (`Q-25`) | Check whether CIS requires it; if it does, collect it in e-filing |
| `CIF-22` | Name and address of each party in the local language | Not collected (`Q-25`) | Check whether CIS's filing form requires it. If it does, DRISTI does not send the case to CIS when it is submitted; it sends it at Register, once the text has been typed in (`CIF-64`) |
| `CIF-23` | Complainant: email; for an institution, mobile and email | `LIT-6`; for an institution, `LIT-19` and `LIT-20`. All are optional, so they may be empty (`Q-25`) | Check whether CIS requires them; if it does, make them mandatory in e-filing |
| `CIF-24` | Accused: mobile and email | `ACC-6` and `ACC-7`. At least one is given, unless the filer declares they know neither; then both are empty (`Q-25`) | Check whether CIS requires them; if it does, decide what DRISTI sends when the filer knows neither |
| `CIF-25` | Case type, and act and section, for a PSS Act case | CIS's case type for a PSS Act case ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `PSS-01`), and its code for section 25 of the Payment and Settlement Systems Act, 2007 (`Q-24`) | Get CIS's case type and act code for a PSS Act case |
| `CIF-26` | FIR number | A §138 case is a private complaint and has no FIR number, but the CIS scripts write the cheque amount (`CHQ-2`) into this field | Send it empty, as at registration (`CIF-48`); check that CIS accepts an empty FIR number once the case is marked as a private complaint (`CIF-16`) |
| `CIF-27` | Date of offence | Which date: the date of return (`CHQ-9`) or the date of cause of action (`JUR-9`) (`Q-26`) | Decide which date to send |
| `CIF-28` | Cause of action: text | Which text (`Q-26`) | Decide which text to send |
| `CIF-29` | Relief | Which text (`Q-26`) | Decide which text to send |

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

**Still open** `[GAP]`:

| ID | Field | What is open | How to resolve |
|---|---|---|---|
| `CIF-35` | CNR or filing number | Identifies the case in CIS. DRISTI gets it from CIS when the case is submitted (`CIS-01`); if the case is sent to CIS only at Register (`CIF-22`), there is none at scrutiny | If the case is sent to CIS only at Register, decide whether the scrutiny result is sent then too, once CIS has the case |
| `CIF-36` | Each round of scrutiny | A case can be sent back more than once. CIS's form takes one set of dates at a time and saves to an objection history, but the CIS scripts send only one round, so whether a second submission adds a round or replaces the first is not known | Find out whether CIS records each round separately, then decide whether DRISTI sends every round or only the last |
| `CIF-37` | Objections | CIS takes the objections as one text. DRISTI has one comment for each field, section or document marked as an error ([`scrutiny-registration.md`](scrutiny-registration.md) §5) | Decide how the comments are put into one text; one option is to join them, each with the item it is about |
| `CIF-38` | Objections in the local language | Not collected (`Q-25`) | Check whether CIS requires it; if it does, add it to scrutiny ([`scrutiny-registration.md`](scrutiny-registration.md) §5) |
| `CIF-39` | Date received again | CIS has a field for the date the court received the case back, separate from the date resubmitted; on DRISTI these may be the same (`Q-26`) | Find out what CIS means by it, then decide which date DRISTI sends |
| `CIF-40` | Objection flag | A flag the CIS scripts always set to yes; what it means is not known | Find out what it means, then decide which value DRISTI sends |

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

| ID | Field | What is open | How to resolve |
|---|---|---|---|
| `CIF-54` | Listing date and purpose | DRISTI has no listing date or purpose when a case is registered. The CIS scripts send the next date CIS already holds for the case (the first date given at allocation, `CIS-22`), or else the registration date, with purpose code 6, Appearance (`Q-26`) | Check whether CIS requires them. If it does, decide what DRISTI sends. One option is the date the case becomes due for cognizance after registration, with the purpose Cognizance. CIS's list of purposes for Punjab & Haryana has no Cognizance, so it would be matched to one of CIS's purposes (`Q-14`) |
| `CIF-55` | Each complainant and accused: state and district | From the address ([`efiling.md`](efiling.md) §5); needs CIS's codes (`Q-24`) | Get CIS's code list and match DRISTI's values to it |
| `CIF-56` | Case location: state, district and taluka | The court's; needs CIS's codes (`Q-24`) | Get CIS's codes for each court's state, district and taluka |
| `CIF-57` | Complainant: gender | From `LIT-5a`, which is optional, so it may be empty; needs CIS's gender code (`Q-24`, `Q-25`) | Check whether CIS requires gender; if it does, make `LIT-5a` mandatory. Then get CIS's gender codes and match DRISTI's values to them |
| `CIF-58` | Each advocate: CIS advocate code | CIS's own code for the advocate, separate from the bar registration number (`Q-24`) | Check whether looking up CIS's code by the bar registration number (`ADV-3`) always finds the advocate. If it can fail, decide what DRISTI does then. If the lookup can fail, nothing else resolves it and CIS requires the code, one option is to change advocate registration on DRISTI ([`account-creation.md`](account-creation.md) §5.1) so that the code is added there |
| `CIF-59` | Accused: age and gender | Not collected (`Q-25`) | Check whether CIS requires it; if it does, collect it in e-filing |
| `CIF-60` | Each complainant and accused: taluka | Not collected (`Q-25`) | Try these in order, each only if the one before does not work: (1) check whether CIS accepts it blank; (2) send the same value DRISTI sends from the address ([`efiling.md`](efiling.md) §5); (3) look the taluka up from the pincode; (4) collect it in e-filing |
| `CIF-61` | Each complainant and accused: salutation | Not collected (`Q-25`). The CIS scripts send salutation code 1 when they have none | Avoid collecting it if at all possible. Try these in order: (1) check whether CIS accepts it blank; (2) check whether one fixed value can be sent for everyone, as the CIS scripts do; (3) only if nothing else works, collect it in e-filing |
| `CIF-62` | Each complainant and accused: father's or husband's name, and which of the two | Not collected (`Q-25`). The CIS scripts send the name blank | Avoid collecting it if at all possible. Check whether CIS accepts it blank, as the CIS scripts send it; only if nothing else works, collect it in e-filing |
| `CIF-63` | Each complainant and accused: nationality | Not collected (`Q-25`). The CIS scripts send it blank | Avoid collecting it if at all possible. Try these in order: (1) check whether CIS accepts it blank, as the CIS scripts send it; (2) check whether one fixed value can be sent for everyone; (3) only if nothing else works, collect it in e-filing |
| `CIF-64` | Each complainant and accused: name and address in the local language | Not collected (`Q-25`) | At Register, the person registering the case types in each party's name and address in the local language ([`court-roles.md`](court-roles.md), Case registerer) |
| `CIF-65` | Complainant's email and an institution's mobile and email; accused's mobile and email | Complainant: `LIT-6`; for an institution, `LIT-19` and `LIT-20`; all are optional, so they may be empty. Accused: `ACC-6` and `ACC-7`; at least one is given, unless the filer declares they know neither, and then both are empty (`Q-25`) | Check whether CIS requires them. If it does, make the complainant's mandatory in e-filing, and decide what DRISTI sends for an accused when the filer knows neither |
| `CIF-66` | Date of offence, cause of action text and relief | Which date: the date of return (`CHQ-9`) or the date of cause of action (`JUR-9`); which text for the cause of action and for the relief (`Q-26`) | Decide which date and which texts to send |
| `CIF-67` | Act and section for a PSS Act case | CIS's case type for a PSS Act case ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `PSS-01`), and its code for section 25 of the Payment and Settlement Systems Act, 2007 (`Q-24`) | Get CIS's case type and act code for a PSS Act case |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-04a` | Gujarat: when the case is registered, DRISTI gets the registration number from CIS and records it against the case (case-numbers `CNO-03`). A case registered at Scrutiny gets its filing number and registration number together, at Register (case-numbers `CNO-03a`). |
| `CIS-02` | Punjab & Haryana: when the case is registered, DRISTI gets its case (registration) number from CIS and records it against the case (case-numbers `CNO-15`). |

### 3.4 Case stage changes

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-06` | When the case's primary stage changes ([`case-lifecycle.md`](case-lifecycle.md) §3), DRISTI sends the new stage to CIS. `[GAP]` CIS's list of case stages, and which CIS stage each primary stage maps to (`Q-12`); the report names cognizance, bail, evidence, arguments and disposal. |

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

| ID | Field | What is open | How to resolve |
|---|---|---|---|
| `CIF-74` | Next hearing's purpose | The next hearing's purpose ([`order-generation.md`](order-generation.md) §9.2); needs CIS's purpose code (`Q-14`) | Match DRISTI's hearing purposes to CIS's list of purposes. Use only the small set of CIS's purposes that apply to a Section 138 or PSS Act case, not CIS's whole list |
| `CIF-75` | Each accused: the process issued to them, with its date | CIS takes one process per accused at each hearing, from its own list, separate from the process types in §3.7; only Summons (code 3) is known (`Q-24`) | Get CIS's list, using only the values that apply to a Section 138 or PSS Act case, and match DRISTI's process types to it. Where an accused has had more than one process, send the latest |
| `CIF-76` | Each accused: status of their examination under section 313 CrPC / section 351 BNSS | CIS's values for this status are not known; the CIS scripts send 1 by default. DRISTI does not record the status (`Q-24`, `Q-25`) | Check whether CIS requires it. If it does, get CIS's values, then check whether DRISTI can work the status out from the hearing or its order; only if it cannot, decide where DRISTI records it |
| `CIF-77` | Whether the hearing was held by video conference | Not recorded (`Q-25`) | Try these in order: (1) check whether CIS requires it; (2) if it does, check whether DRISTI can always send no; (3) only if it cannot, decide where DRISTI records it |
| `CIF-78` | The hearing's outcome and, where it is adjourned, the reason | Where DRISTI records them (`Q-11`), and whether CIS takes them (`Q-15`) | Try these in order: (1) get CIS's list of adjournment reasons; (2) check whether DRISTI can tell that a hearing was adjourned from whether its order added any order items; (3) if it cannot, check whether CIS requires it. If CIS does not, leave it for a later version. If CIS does, the order records whether the hearing was adjourned and, if so, the reason, chosen from CIS's list; both are required |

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
| `CIS-16` | `[GAP]` Gujarat: what DRISTI sends to CIS when cognizance is taken, so that CIS generates the case number (`Q-22`). |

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
| `CIS-09` | In states that record an outcome for CIS, when an application is decided, DRISTI sends that outcome to CIS. The outcome, and its list of values per state, are in [`application-lifecycle.md`](application-lifecycle.md) `ALC-36`; an application dismissed at review is recorded as Disposed (`ALC-19`). `[GAP]` Whether Gujarat records one, and Punjab & Haryana's list of values (application-lifecycle `Q-15`). |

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

| ID | Field | What is open | How to resolve |
|---|---|---|---|
| `CIF-86` | Disposal type | The case outcome ([`case-lifecycle.md`](case-lifecycle.md) §5); which CIS disposal type each outcome maps to (`Q-16`) | Match each case outcome to a CIS disposal type |
| `CIF-87` | Contested or uncontested | Not recorded (`Q-25`) | Check whether CIS requires it; if it does, decide where DRISTI records it |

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
| `CIF-92` | Amount | The amount in dispute, as at registration (`CIF-53`): the sum of all cheque amounts (`CHQ-2`) or, for a PSS Act case, of all transfer amounts ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `DBT-1`) |

**Still open** `[GAP]`:

| ID | Field | What is open | How to resolve |
|---|---|---|---|
| `CIF-93` | Process type | The process type ([`process.md`](process.md)); needs CIS's process type code (`Q-24`) | Get CIS's code list and match DRISTI's values to it |
| `CIF-94` | Address | The address chosen for the process; needs CIS's location codes and police station code (`Q-24`) | Get CIS's code list and match DRISTI's values to it |
| `CIF-95` | Date of offence | Which date: the date of return (`CHQ-9`) or the date of cause of action (`JUR-9`) (`Q-26`) | Decide which date to send |
| `CIF-96` | Act and section for a PSS Act case | CIS's case type for a PSS Act case ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `PSS-01`), and its code for section 25 of the Payment and Settlement Systems Act, 2007 (`Q-24`) | Get CIS's case type and act code for a PSS Act case |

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
| `Q-24` | CIS's own codes for: the case type, and the act and section, of a PSS Act case; state, district and taluka; police station; gender; salutation; type of institution; advocate; process type; the process issued to an accused, as recorded at a hearing; the status of an accused's examination under section 313 CrPC / section 351 BNSS. DRISTI's values have to be matched to them | Case submitted (`CIS-12`), case registered (`CIS-05`), process (`CIS-03`) | Yes |

### 4.2 Fields to send

Questions about the fields DRISTI sends to CIS.

| ID | Touchpoint | Question | Blocking |
|---|---|---|---|
| `Q-22` | Cognizance (§3.6.2), Gujarat | Which fields does CIS need to generate the case number (`CIS-16`)? | Yes |
| `Q-13` | Process sent (§3.7) | Which fields are sent with each dispatch status (`CIS-10`)? | Yes |
| `Q-25` | Case submitted, case registered, hearing held, disposal | Which of the fields DRISTI does not collect, or collects only as optional, does CIS require? If CIS requires one, DRISTI has to collect it, or make it mandatory. Not collected: each party's salutation, father's or husband's name, nationality, taluka, and name and address in the local language; the accused's age and gender; each accused's status of examination under section 313 CrPC / section 351 BNSS; whether a hearing was held by video conference; whether a disposal was contested. Optional: the complainant's gender (`LIT-5a`) and email (`LIT-6`); an institution's mobile and email (`LIT-19`, `LIT-20`); the accused's mobile and email (`ACC-6`, `ACC-7`), both empty when the filer declares they know neither. | Yes |
| `Q-26` | Case submitted, case registered, hearing held | DRISTI has the data for these fields, but which value to send is not decided: the date of offence (the date of return, `CHQ-9`, or the date of cause of action, `JUR-9`); the text of the cause of action and of the relief; the allocation date, first date and purpose (`CIS-22`); the listing date and purpose at registration. | Yes |

### 4.3 Other open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-1` | Gujarat: does DRISTI send anything to CIS when a case is submitted (`CIS-13`)? | Yes |
| `Q-3` | Are there touchpoints beyond those in §3? The Punjab & Haryana report counts 19 points where DRISTI sends data to CIS without listing them. | Yes |
| `Q-11` | No PRD yet records a hearing's outcome or the reason it was adjourned. Where in DRISTI are they recorded (`CIS-07`)? | Yes |
| `Q-10` | Process dispatch status (`CIS-10`): is it sent to CIS for process on every channel, or only some? | No |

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
