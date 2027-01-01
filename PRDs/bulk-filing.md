# Bulk Filing

**Status:** v8.57 — 2027-01-01; Linked records added; its pending tasks and notifications are still to be written (`Q-21`). What changed in each version is in the [change log](#change-log) at the end.
**Date:** 2026-10-24
**Audience:** developers and agents building bulk filing (front end and backend)

## Sources and precedence

| Source | Provides |
| --- | --- |
| Owner decisions, 2026-10-24 | Everything in this document, marked **[OWNER]** where it is a decision |
| [`efiling.md`](efiling.md) | Every field, validation, document, fee and signing rule a case carries. Field IDs (`ACC-13`, `CHQ-9`, `DCM-12`) are that handover's |
| [`signing-methods.md`](signing-methods.md) | The signing methods and batch signing |
| Bulk filing prototype, `Pucar-Dristi-2.0` `main`, `apps/dristi-app/src/app/filings/bulk/` | The batch screens |

This document owns **the batch and the Excel format**. Everything a case is, and
everything that happens to it once it exists, belongs to the e-filing handover. Where the
two disagree on a field, the e-filing handover wins.

Marks: `[DERIVED]` inferred, confirm before building · `[OWNER]` owner decision.

---

# 1. What bulk filing is

Bulk filing creates many cases at once from one Excel file, or from the API. It files both
case types: Section 138 of the Negotiable Instruments Act, and Section 25 of the Payment
and Settlement Systems Act ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md)),
in the states where that case type is offered (`PSS-04` there). Each case it creates is an
ordinary draft of the e-filing flow.

| ID | Requirement |
| --- | --- |
| `BLK-01` | **[OWNER]** **Once filed, a case filed in bulk is indistinguishable from one filed individually**: the same fields, documents, complaint PDF, synopsis, affidavit, signatures, payment record and case state, and the same rules from then on, such as scrutiny, refiling and editability. The only additions are the case's **source** and **batch number** (`BLK-01a`). |
| `BLK-01b` | **[OWNER]** **Before it is filed, a bulk case follows the e-filing handover except where this document says otherwise.** Every validation, warning and derived value applies to it, including limitation, delay condonation and fees. |
| `BLK-01a` | **[OWNER]** **Every case records its source** — **Individual**, **Excel** or **API** — and a case filed in bulk records its **batch number**. They are used to track cases and to show each one in the right place on screen, since screens may list bulk and individual cases separately. They are not printed in any document. |
| `BLK-02` | **[OWNER]** Anyone who can draft an individual case can file in bulk (e-filing handover §3). |
| `BLK-03` | **[OWNER]** There is no product limit on cases per batch. Any limit is set by engineering. |

# 2. The batch

| ID | Requirement |
| --- | --- |
| `BLK-04` | **[OWNER]** **When a batch is created, every case in it has the same set of complainants and the same set of advocates.** A set may hold more than one complainant or advocate. Cases for a different set go in a different batch. |
| `BLK-04c` | **[OWNER]** **Every case in a batch has the same case type.** Cases of the other case type go in a different batch. |
| `BLK-04a` | **[OWNER]** Each batch has a **batch number**: `B/[count]/[year]`, where the count is of the filer's own batches in that year, in the order the filer creates them — `B/1/2026`, `B/2/2026`, `B/3/2026` — and starts again at 1 each year (`B/1/2027`). Each filer's count is their own, so two filers can each have a `B/1/2026`. The filer refers to the batch by it, and a case filed in bulk carries it (`BLK-01a`).<br>*This format is a proposal, not a requirement from the court. If engineering has a better format, they can use it.* |
| `BLK-04b` | **[OWNER]** Each case created from an Excel file has a **draft number**: its batch number, then `R` and the number of the Excel row it came from — for example `B/7/2026-R12` for row 12 of batch `B/7/2026`'s file. The filer can match each row of the file to its case by it. It is shown to the filer and can be searched by. Like the batch number, it is not printed in any document; the case still has its ordinary filing number (e-filing handover §16). |
| `BLK-08` | **[OWNER]** **The cases of a batch move through the steps together.** A batch is at one step at a time. Within that step the filer works on its cases one by one, or several together where the step allows it, so at any moment some cases may have finished the step and others not. The batch goes on to the next step once every case in it has finished the current one. If a change means a case has to go through a step again, such as a case edited after it was signed, the batch goes back to that step. The one exception is Fix & check (§3.7) and Add documents (§3.8): each case moves between these two on its own (`BLK-11b`, `BLK-11f`), and the batch goes on to Review (§3.9) once every case has finished Add documents. A case leaves the batch when it is filed, or when the filer takes it out, which they can do at any step until it is filed. A case taken out becomes an individual filing at the step it had reached, keeping everything it has, and is finished or deleted like any individual filing. A batch ends when every case has left it.<br>*Every restriction must have a reason, and the aim is the simplest approach with the fewest edge cases. Moving the batch on only at the end of a step means the oath always covers exactly the cases in the batch. Fix & check and Add documents are the exception because nothing is done there for the whole batch, so letting a case add its documents while others are still being fixed adds no edge cases. Taking a case out is how a case that cannot keep up, such as one a signatory will not sign yet, stops holding the rest back without being lost. Design may also let several cases taken out together form a new batch, so they can still be signed and paid for together.* |

# 3. From upload to filing

A batch goes through these steps, in this order. Once the batch is created, the steps are
done for its cases; whether its cases can be at different steps is set as `BLK-08` says.

| Step | Sub-step | Section | Done for | When it applies |
| --- | --- | --- | --- | --- |
| Set up | Batch details | §3.1 | The batch | Excel filing only |
| Add cases | Excel file | §3.2 | The batch | Excel filing only |
| | Match columns | §3.3 | The batch | Excel filing only, for a file that is not in the template's layout |
| | Match values | §3.4 | The batch | Excel filing only, when the file has values that are not on a column's fixed list |
| | Additional details | §3.5 | The batch | Always; the filer can skip it |
| | Batch overview | §3.6 | The batch | Always |
| Fix & check | | §3.7 | Each case | Always |
| Add documents | | §3.8 | Each case | Always |
| Sign | Review | §3.9 | Each case | Always |
| | Sign | §3.10 | Each case (bulk options available) | Always |
| Pay | | §3.11 | Each case (bulk options available) | Always |

A batch can also be sent through the API, from the filer's own system. It starts at
Additional details (§3.5); §5 sets out how the flow works for it.

## 3.1 Batch details

| ID | Requirement |
| --- | --- |
| `BLK-05` | **[OWNER]** **Batch details** are the details every case in the batch shares, listed in the table below. |
| `BLK-05a` | **[OWNER]** The filer enters the batch details once, before choosing the Excel file, and every case the batch creates gets them. |
| `BLK-05b` | **[OWNER]** The only documents among the batch details are those that go with the complainants and advocates. Every other document is added for each case on Add documents (§3.8). |
| `BLK-05c` | **[OWNER]** Once the batch is created, its batch details can be viewed but not changed for the batch. |
| `BLK-06` | **[OWNER]** Once the drafts are created, each case's complainants and advocates can be changed in that case like any other field, as in the e-filing flow. A change to one case does not change the others. |

| Detail | What the filer enters | E-filing reference |
| --- | --- | --- |
| Case type | Section 138 or Section 25 PSS Act | [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `PSS-01` |
| Complainants | Every field of the Complainant section, including power of attorney | §6 |
| Advocates | Every field of the Advocate section, including whom each advocate appears for. When an advocate files, they and their junior advocates are already added. When a clerk files, the advocates the clerk works for are already added. Any of these advocates can be removed. | §7, `ADV-2`, `FIL-05` |
| ADR preference | Whether the complainant is open to ADR | `PRY-5` |
| Complainant ID cards | One for each complainant | `DCM-9` |
| PoA holder ID cards | One for each PoA holder | `DCM-10` |
| PoA authorisations | One for each power of attorney | `DCM-11` |
| Vakalatnamas | One for each complainant who is not a party-in-person | `DCM-12` |

## 3.2 Excel file

| ID | Requirement |
| --- | --- |
| `BLK-10` | The filer chooses the Excel file; §4 sets out its format. A file in the template's layout goes on to the next step that applies. A file in any other layout, for example a lender's own report, goes to Match columns first (§3.3). |
| `BLK-10j` | **[OWNER]** If the file cannot be read, for example because it is damaged, protected by a password or of the wrong type, the filer is shown an error message, and can close it and try again with a file. |
| `BLK-40` | **[OWNER]** **Uploading an Excel file again replaces the batch's drafts.** Its draft cases, their documents and every change made on Fix & check are discarded, and a draft is created for every row of the new file. Only cases already filed are not touched. Rows are not matched to existing cases. |

## 3.3 Match columns

This step comes only for a file that is not in the template's layout.

| ID | Requirement |
| --- | --- |
| `BLK-38` | For each column of the template (§4.3), the filer sees which column of their file is matched to it. Columns are matched by their header names where possible.<br>*How they are matched is left to engineering: any simple way of matching a header name to a template column will do. Matching columns automatically is not a hard requirement, since the filer can always pick the column (`BLK-38a`).* |
| `BLK-38a` | The filer can pick a different column of their file for any template column, or leave the template column unmatched. If it is left unmatched, its field is empty in every case, and the filer enters the value for each case on Fix & check. |
| `BLK-38b` | For a template column whose values come from a list, the filer can choose one value from that list instead of a column of their file; that value is used for every row. |
| `BLK-38c` | Repeated sections, such as a second cheque, are found from numbered columns (§4.2), and the filer can correct how many of each the file holds. |

## 3.4 Match values

Some template columns take a value from a fixed list, for example
Accused type (Individual or Institution) or the reason a cheque was returned. A filer's own
file often uses its own words for these, such as `COMPANY` for Institution or `A/C CLOSED`
for Account closed. A value that is not on the list comes to this step for the filer to
match (`BLK-33`). If every value in the file is on its list, this step does not come.

| ID | Requirement |
| --- | --- |
| `BLK-39` | Each value that is not on its column's list is shown, and the filer maps it to a value from that list. |
| `BLK-39a` | A value left unmapped is invalid, and is treated as `BLK-34` says. |

## 3.5 Additional details

This step is optional.

*Additional details will be renamed later. The prototype already calls this step, and the
field it fills, Facts of the case.*

| ID | Requirement |
| --- | --- |
| `BLK-10a` | **[OWNER]** E-filing has an Additional details field for each case (`PRY-1`). Here the filer chooses one of their templates or writes a new one, and it is used for every case in the batch. What a template is, and its variables, are set in [`templates.md`](templates.md). In each case, every variable is filled with that case's own value. |
| `BLK-10h` | **[OWNER]** Where a case has no value for a variable, or more than one value, such as two accused or two cheques, that variable is left in the case's text as written ([`templates.md`](templates.md) `TMP-20`), and the case is marked **Needs fixing** on Fix & check (`BLK-12b`) until the filer resolves it. |
| `BLK-10e` | **[OWNER]** The filer writes and edits the text once, for the whole batch. It cannot be changed for one case on this step. The filer can preview how the text reads in any case of the batch. If the preview proves too costly to build, this requirement can be dropped.<br>*It may be costly because, at this step, the file has been read but no case has been created yet. Some values a variable can use are only worked out when the cases are created, such as the bank's name from an IFSC, the district from a pincode or the date of cause of action. To preview a case, the system has to work these out early for that row, and again each time the template changes.* |
| `BLK-10f` | **[OWNER]** If some rows of the file already have their own Additional details, the filer chooses whether those rows keep their own text or take the batch's. Rows with no text of their own take the batch's. |

## 3.6 Batch overview

| ID | Requirement |
| --- | --- |
| `BLK-10b` | Before creating the batch, the filer sees how many cases will be created, and how many of those will need fixing or have warnings on Fix & check (§3.7). The filer also sees how many rows were discarded (`BLK-36`). |
| `BLK-10g` | Creating the batch creates one draft case per row. |
| `BLK-10k` | **[OWNER]** If every row of the file is discarded or blank (`BLK-36`), no batch is created. |
| `BLK-10l` | **[OWNER]** If creating the batch stops partway, the drafts already made stay in the batch, and the filer uploads the file again to it. As with any upload again (`BLK-40`), those drafts are discarded and every row of the file is read again. |
| `BLK-10m` | **[OWNER]** If the filer leaves before creating the batch, what they have entered is kept as an unfinished batch in the list of the filer's batches. The filer can come back to it or delete it. |

## 3.7 Fix & check

| ID | Requirement |
| --- | --- |
| `BLK-12` | The filer sees every case of the batch that is at Fix & check. For each case, the filer sees what makes it Needs fixing (`BLK-12b`) and which warnings it has (`BLK-12c`). |
| `BLK-12a` | Opening a case shows it in the e-filing screens, at the first section with something to fix. |
| `BLK-12b` | A case is marked **Needs fixing** when a required value is missing or invalid, or when its Additional details has a variable that could not be filled (`BLK-10h`). It cannot go ahead until that is fixed. |
| `BLK-12c` | A case is marked **To check** when it has an e-filing warning (for example `CHQ-10`, `CHQ-11`). The filer can skip the warning, and the case goes ahead. |
| `BLK-12d` | Changes to a case are saved automatically.<br>*Individual filing already saves automatically, although the e-filing handover does not state it as a requirement. The same can be reused here.* |
| `BLK-12e` | **[OWNER]** On Fix & check, the filer can change anything in a case, including its Additional details text. A change affects only that case, not the rest of the batch. |

## 3.8 Add documents

Every case goes through this step in the same way. Cases differ only in which documents
they already have when they arrive: every case has the documents uploaded with the batch details in §3.1 (`BLK-11a`),
and a case filed through the API has all of its mandatory documents (`BLK-11g`).

| ID | Requirement |
| --- | --- |
| `BLK-11b` | **[OWNER]** A case comes to Add documents once nothing is left to fix in its details (§3.7).<br>*Fixing a case's details can change which documents it needs.* |
| `BLK-11` | A case's documents, mandatory and optional, are the same as on the Documents step of individual filing, and which ones apply follows from the case's data: e-filing handover §14 for a Section 138 case, [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) §7 for a Section 25 PSS Act case. |
| `BLK-11a` | The documents uploaded with the batch details (§3.1) are already attached to every case. |
| `BLK-11g` | **[OWNER]** A case filed through the API comes with all of its mandatory documents, and may also come with optional ones (`BLK-41`). Any other optional document can be added on Add documents (`BLK-11c`). |
| `BLK-11c` | Until a case is filed, the filer can add any of its documents, mandatory or optional (`BLK-11`), and view and replace any document it has, including those uploaded with the batch details. A change affects only that case. Changing a document of a case that already has signatures invalidates them (`BLK-14b`). |
| `BLK-11e` | **[OWNER]** Documents can be added only for the sections the case already has. For example, a document for a second cheque can be added only once the second cheque has been added to the case on Fix & check.<br>*This keeps one way of changing a case's sections, so there are fewer paths that can go wrong.* |
| `BLK-11f` | **[OWNER]** The filer can go back from Add documents to a case's details on Fix & check. The documents already added to the case are kept. |
| `BLK-11d` | **Sorting:** the cases on Add documents are sorted by whether they still miss a document. Cases missing one or more documents come first, then cases that have all their documents. |

## 3.9 Review

| ID | Requirement |
| --- | --- |
| `BLK-13` | The filer reads each case's synopsis and complaint PDF, one case at a time, as in individual filing's Preview: e-filing handover §15 and §16 for a Section 138 case, [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) §8 and §9 for a Section 25 PSS Act case. |

## 3.10 Sign

| ID | Requirement |
| --- | --- |
| `BLK-14` | Each signatory can sign all or some of the cases that are ready to sign. They sign with a signing option switched on for the state ([`signing-methods.md`](signing-methods.md) §5). A signatory can sign several cases together only with an option that allows bulk signing ([`signing-methods.md`](signing-methods.md) `SGM-15`); with any other option, they sign one case at a time. |
| `BLK-14a` | **[OWNER]** Where the state requires an oath (e-filing handover `OTH-2`), one oath can be taken for all or some of the cases that need it, as with signing (`BLK-14`). The oath itself is as in individual filing (e-filing handover §18.2). |
| `BLK-14b` | **[OWNER]** A case waiting for signatures or an oath has no time limit. Editing it invalidates every signature and oath already given (e-filing handover `LIFE-13`, §18), and so does a change in its limitation (e-filing handover `SIG-12`). |

## 3.11 Pay

| ID | Requirement |
| --- | --- |
| `BLK-15` | **[OWNER]** The filer pays for the chosen cases together, in one payment gateway transaction. |
| `BLK-15a` | **[OWNER]** The system generates **a receipt for each case**, each carrying the shared gateway transaction ID. |
| `BLK-15b` | **[OWNER]** Upfront process payments take the defaults of e-filing handover §19.2 for every accused. |
| `BLK-15c` | Each case is filed separately when the payment completes. |

# 4. The Excel format

## 4.1 The file

| ID | Requirement |
| --- | --- |
| `BLK-20` | The filer downloads the template from the bulk filing screen. It is generated for the filer's state: its dropdowns carry each column's fixed list for that state. |
| `BLK-20a` | **[OWNER]** Each case type has its own template, with the columns in §4.3 for that case type. |
| `BLK-21` | The template has three sheets: **Cases**, where the cases go; **Lists**, holding each dropdown's values; and **Instructions**, describing each column and how repeated sections are numbered (§4.2). |
| `BLK-22` | **Cases**: row 1 holds the column headers (§4.3). Row 2 describes what each column takes — type, format, and when it is required. Row 3 is an example case. From row 4, **one row per case**. |
| `BLK-23` | Upload accepts `.xlsx` and `.csv`. In an `.xlsx`, the sheet named **Cases** is read; failing that, the first sheet with rows. |

## 4.2 Repeated sections

| ID | Requirement |
| --- | --- |
| `BLK-24` | **[OWNER]** A section that repeats in a case is a group of columns, and every instance of a group carries **every field of that section**. The template includes: |

| Group | Case type | Instances in the template |
| --- | --- | --- |
| Accused | Both | 2 |
| Address, per accused | Both | 1 |
| Person responsible, per accused | Both | 1 |
| Cheque | Section 138 | 1 |
| Failed debit | Section 25 PSS Act | 1 |
| Demand notice | Both | 1 |
| Witness | Both | 1 |
| Other pending case | Both | 1 |

| ID | Requirement |
| --- | --- |
| `BLK-25` | **[OWNER]** These counts keep the sheet a workable width. They are configuration, changed when filers' cases show a different need (for example 3 cheques instead of 1). The API accepts any number. |
| `BLK-26` | **Every repeated thing carries its number in the header**, next to the thing it counts, including the first: `Accused 1 name`, `Accused 2 name`, `Accused 1 address 1 pincode`, `Accused 1 person responsible 1 name`, `Cheque 1 amount`, `Demand notice 1 dispatch date`, `Witness 1 name`. |
| `BLK-27` | A file may have more instances of a group than the template, numbered the same way (for example `Cheque 2 amount` when the template has one cheque). They are read like any other column. |
| `BLK-27a` | If a case has more of something than the file carries, for example a second cheque in a file with columns for only one, the filer adds it on Fix & check. |
| `BLK-28` | **[OWNER]** A case has a group, for example a second accused, when at least one of that group's cells in its row is filled. That group's required columns must then be filled for the case. If every cell of a group is blank, the case does not have that group, and its required columns do not apply. |

## 4.3 Columns

`N` is the instance number (§4.2). Each column takes its field's type, format, list values
and conditions from the [e-filing handover](efiling.md), or, for a section that a PSS Act
case replaces, from [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md);
the template's row 2 states them for the filer. A group or column marked for one case type
is only in that case type's template. A group's required columns apply only when the group is present
(`BLK-28`).

**[OWNER]** The template has one mobile column and one email column for each accused, person
responsible and witness (`ACC-6`, `ACC-7`, `ACC-16`, `ACC-17`, `WIT-5`, `WIT-6`), though e-filing
allows several of each.

**Accused N** — 20 columns per accused: 11 for the accused, 9 for their person responsible

| Header | Field |
| --- | --- |
| Accused N type | `ACC-1` |
| Accused N name | `ACC-2`; `ACC-5` for an institution |
| Accused N gender | `ACC-2a` |
| Accused N institution type | `ACC-4` |
| Accused N mobile | `ACC-6` |
| Accused N email | `ACC-7` |
| Accused N address 1 line | `ACC-8…12` |
| Accused N address 1 city | `ACC-8…12` |
| Accused N address 1 pincode | `ACC-8…12` |
| Accused N address 1 police station | `ACC-13` |
| Accused N resides within jurisdiction | `ACC-24` |
| Accused N person responsible 1 name | `ACC-14` |
| Accused N person responsible 1 designation | `ACC-15` |
| Accused N person responsible 1 gender | `ACC-14a` |
| Accused N person responsible 1 mobile | `ACC-16` |
| Accused N person responsible 1 email | `ACC-17` |
| Accused N person responsible 1 address line | `ACC-18…22` |
| Accused N person responsible 1 address city | `ACC-18…22` |
| Accused N person responsible 1 address pincode | `ACC-18…22` |
| Accused N person responsible 1 police station | `ACC-23` |

Each person responsible also becomes a separate accused in the case, as in the e-filing
handover §8. `[DERIVED]` That accused is created from the person-responsible columns; the
person is not entered again as Accused 2.

**Cheque N** — Section 138 only; 8 columns per cheque

| Header | Field |
| --- | --- |
| Cheque N number | `CHQ-3` |
| Cheque N date | `CHQ-1` |
| Cheque N amount | `CHQ-2` |
| Cheque N drawer bank IFSC | `CHQ-5` |
| Cheque N drawer account number | `CHQ-7a` |
| Cheque N presentation date | `CHQ-8` |
| Cheque N return date | `CHQ-9` |
| Cheque N return reason | `CHQ-10` |

**Mandate** — Section 25 PSS Act only; 8 columns, once per case

| Header | Field |
| --- | --- |
| Mandate type | PSS `MND-1` |
| Mandate UMRN | PSS `MND-2` |
| Mandate date | PSS `MND-3` |
| Mandate loan or agreement number | PSS `MND-4` |
| Mandate accused's bank IFSC | PSS `MND-5` |
| Mandate accused's account number | PSS `MND-8` |
| Mandate filed with the complaint | PSS `MND-9` |
| Mandate reason not filed | PSS `MND-10` |

**Failed debit N** — Section 25 PSS Act only; 6 columns per failed debit

| Header | Field |
| --- | --- |
| Failed debit N amount | PSS `DBT-1` |
| Failed debit N presentation date | PSS `DBT-2` |
| Failed debit N dishonour date | PSS `DBT-3` |
| Failed debit N date bank informed | PSS `DBT-4` |
| Failed debit N return reason | PSS `DBT-5` |
| Failed debit N transaction number | PSS `DBT-6` |

**Demand notice N** — 11 columns per notice

| Header | Field |
| --- | --- |
| Demand notice N nature of debt | `LDN-1` |
| Demand notice N dispatch date | `LDN-2` |
| Demand notice N mode of service | `LDN-3` |
| Demand notice N tracking number | `LDN-4` |
| Demand notice N delivered | `LDN-5` |
| Demand notice N delivery date | `LDN-6` |
| Demand notice N return date | `LDN-7` |
| Demand notice N reason for non-delivery | `LDN-8` |
| Demand notice N accused replied | `LDN-9` |
| Demand notice N payment after notice | `LDN-10` |
| Demand notice N amount paid | `LDN-11` |

**Jurisdiction and limitation** — 8 columns for Section 138, 6 for Section 25 PSS Act; once per case

| Header | Field |
| --- | --- |
| Deposited in complainant's account | `JUR-1`; Section 138 only |
| Complainant branch IFSC | `JUR-2` |
| Complainant branch police station | `JUR-5` |
| Drawer branch police station | `JUR-6a`; Section 138 only |
| Other complaint pending between the same parties | `JUR-6b` |
| Other pending case 1 court | `JUR-7` |
| Other pending case 1 case number | `JUR-8` |
| Reason for condonation of delay | `JUR-12` |

**ADR, prayer and other details** — 4 columns

| Header | Field |
| --- | --- |
| Additional details | `PRY-1` |
| Interim relief | `PRY-2` |
| Final relief | `PRY-3` |
| Affidavit | `PRY-4` |

**[OWNER]** In e-filing, interim relief, final relief and the affidavit start with standard
text that has blanks for the filer to fill (e-filing handover §17). For these three columns,
the system takes the text in the sheet as the complete text for that case. These three
columns and Additional details are plain text: each line break in a cell starts a new
paragraph.

**Witness N** — 9 columns per witness

| Header | Field |
| --- | --- |
| Witness N name | `WIT-1` |
| Witness N designation | `WIT-4` |
| Witness N age | `WIT-2` |
| Witness N what they will prove | `WIT-3` |
| Witness N mobile | `WIT-5` |
| Witness N email | `WIT-6` |
| Witness N address 1 line | `WIT-7` |
| Witness N address 1 city | `WIT-7` |
| Witness N address 1 pincode | `WIT-7` |

**In the template:** for Section 138, 2 × 20 accused + 8 cheque + 11 demand notice + 8
jurisdiction + 4 + 9 witness = **80 columns**; for Section 25 PSS Act, 2 × 20 accused + 8
mandate + 6 failed debit + 11 demand notice + 6 jurisdiction + 4 + 9 witness = **84
columns**. Each further instance adds: accused 20, cheque 8, failed debit 6, witness 9,
person responsible 9, demand notice 11, accused address 4, witness address 3, other
pending case 2.

The system derives the rest, so they have no column: district and state from a pincode;
bank name and branch from an IFSC; the advocate's name from their Bar registration; the
cause of action, filing date and delay (`JUR-9`…`JUR-11`); the fees; the synopsis.

## 4.4 Reading values

| ID | Requirement |
| --- | --- |
| `BLK-30` | Headers are matched ignoring case, spacing and punctuation. Columns can be in any order. Columns that match no template column are ignored. |
| `BLK-31` | **Dates** are read from an Excel date, or from text in a date format the system accepts. Text in any other form is invalid (`BLK-34`).<br>*Which text formats are accepted is left to engineering; it is not a requirement of this document. Where possible, the format should have the month written in letters, such as `07-Mar-2026`. A date written only in numbers, such as `07-03-2026`, is 7 March in the Indian order but 3 July in the US order, and a filer or a spreadsheet can mix the two up without noticing.* |
| `BLK-32` | **Identifiers** — mobile, pincode, cheque number, UMRN, account number, IFSC — are read as text, so leading zeros and long account numbers are kept. **Amounts** are numbers; commas are ignored. |
| `BLK-33` | **List values** are matched to the column's list ignoring case. Values that match none go to the **Match values** step (`BLK-39`, §3). |
| `BLK-34` | **[OWNER]** **An invalid value is ignored**: the field is left empty. If the field is required, the case is marked **Needs fixing** on Fix & check. A value in a column that does not apply to the case — a delivery date when the notice was not delivered, an institution type for an individual — is ignored the same way. |
| `BLK-35` | **[OWNER]** **Every row is imported as a draft**, with whatever values it has, except the rows discarded or skipped in `BLK-36`, and any rows left out under a threshold engineering adds (`BLK-36a`). What it lacks is fixed on Fix & check. |

## 4.5 Rows

| ID | Requirement |
| --- | --- |
| `BLK-36` | In a file in the template's layout, row 2 (column descriptions) and row 3 (the example case) are discarded. Blank rows are skipped. Before the batch is created, the filer sees how many rows were discarded. |
| `BLK-36a` | **[OWNER]** A threshold for rows that have too little in them to be a case may be helpful, for example a row missing key values, or a row with only one filled cell. Such a row would not be imported. This document does not set any threshold. If engineering sees a need for one, they can add it. If they do, the filer sees each row left out under it before the batch is created, with its row number in the file and the reason, and can download those rows to correct. |

# 5. Filing through the API

A filer's own system, such as a lender's case management software, can send a batch to
DRISTI through the API instead of the filer uploading an Excel file. The API itself, its
request format, how a sending system is identified and what it gets back, is specified
separately. This section sets out how the bulk filing flow works for a batch sent through it.

| ID | Requirement |
| --- | --- |
| `BLK-41` | **[OWNER]** The API request can carry everything a case has in individual filing: the batch details (§3.1) and, for each case, every field the filer would enter, with any number of each repeated section (`BLK-25`), and its documents, mandatory and optional. The mandatory documents must be included (`BLK-11g`). |
| `BLK-42` | **[OWNER]** Every validation of individual filing is applied by the API, when the request is received. The API refuses a request that fails any of them, for example one with a missing required value, a value not on its fixed list, or dates out of order, such as a cheque's date of return before its date of presentation (e-filing handover `CHQ-9`). So a case sent through the API arrives with no invalid or missing values, and nothing is left for the filer to match: Match columns and Match values (§3.3, §3.4) do not apply. Warnings are not validations: a case with a warning arrives and is marked To check (`BLK-12c`). |
| `BLK-43` | **[OWNER]** A batch sent through the API starts at Additional details (§3.5). From there it goes through the same steps as a batch from an Excel file (§3). |
| `BLK-44` | Wherever this document speaks of a row of the file, for a batch sent through the API it means one case in the request, and the file means the request. |
| `BLK-45` | **[OWNER]** The API uses OAuth: the filer logs in to DRISTI once and allows their own system to file for their account, and can revoke that access at any time. The API has the same permissions as the filer's account and no others. Anyone with an account can already file a case, so this is not a new permission. A batch arrives as draft cases in that account. Nothing is filed until the filer signs and pays in DRISTI (§3.10, §3.11), and e-filing `FIL-06` applies to every case. Each advocate is sent as their Bar registration number, and DRISTI matches it to the advocate, the same as searching for an advocate in e-filing (`ADV-3`). A bar number with no match is refused (`BLK-42`). What the sending system gets back is open (`Q-20`). |

# 6. Enhancements

- **Templates.** Later versions of templates, such as sharing them, are in
  [`templates.md`](templates.md) §7.

# 7. Open questions

| ID | Question | Blocking |
| --- | --- | --- |
| `Q-7` | If the filer skips a warning (To check) and then changes the data it was about, does the warning come back? | No |
| `Q-14` | After uploading again (`BLK-40`), a draft number (`BLK-04b`) can point to a different case than before, since it follows the row of the new file. Is that acceptable, or must a draft number never be reused within a batch? | No |
| `Q-20` | For a batch sent through the API, not yet decided: how the sending system matches each case to its own record, since the draft number (`BLK-04b`) exists only for Excel rows; whose list of batches it arrives in, and how the filer learns it has arrived; whether the sending system learns each case's status and filing number; and whether it can add cases to a batch, withdraw one, or send a batch again, as an Excel file can be uploaded again (`BLK-40`). | Yes |
| `Q-21` | **To do:** bulk filing's pending tasks and notifications are not written yet. Which tasks and notifications a batch creates, for example at signing and payment (§3.10, §3.11), is to be decided and added to the master tables, tagged `bulk-filing` (Linked records). | Yes |

# Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged `bulk-filing`
there appears here automatically. A downloaded copy of this document is a snapshot.

## Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Bulk Filing
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("bulk-filing")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=bulk-filing -->

*No rows tagged `bulk-filing` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Bulk Filing
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("bulk-filing")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=bulk-filing -->

*No rows tagged `bulk-filing` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Notifications

```superhuman-view
name: Notifications — Bulk Filing
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("bulk-filing")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=bulk-filing -->

*No rows tagged `bulk-filing` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Events

```superhuman-view
name: Events — Bulk Filing
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("bulk-filing")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=bulk-filing -->

*No rows tagged `bulk-filing` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Change log

- v8.57 — 2027-01-01; new **Linked records** section: live views of the four master tables (pending tasks court side and citizen side, notifications, events), filtered on `bulk-filing`, each with a copy of its rows for readers on GitHub. No rows are tagged `bulk-filing` yet; writing them is a to-do (`Q-21`, new).
- v8.56 — 2026-12-30; §5: **new `BLK-45`, permissions for a batch sent through the API.** The API uses OAuth: the filer allows their own system to file for their account and can revoke that access. The API has the account's permissions and no others, which is not a new permission since anyone with an account can file. A batch arrives as drafts and nothing is filed until the filer signs and pays in DRISTI; `FIL-06` applies. Advocates are sent as Bar registration numbers and matched by DRISTI, as in e-filing `ADV-3`; an unmatched number is refused.
- v8.55 — 2026-12-23; §4.3: each accused group gains **Accused N gender** (`ACC-2a`) and **Accused N person responsible 1 gender** (`ACC-14a`), now asked in e-filing ([`efiling.md`](efiling.md) v50.64): 20 columns per accused (11 for the accused, 9 for the person responsible), 80 columns in the Section 138 template and 84 in the Section 25 PSS Act template.
- v8.54 — 2026-12-22; §4.3: the template has one mobile column and one email column for each accused, person responsible and witness, though e-filing now allows several ([`efiling.md`](efiling.md) v50.63). No column changed.
- v8.53 — 2026-12-17; §6: the link to later versions of templates points to [`templates.md`](templates.md) §7, its Enhancements section after a restructure. No requirement changed.
- v8.52 — 2026-12-12; version history moved from the Status line to this change log, word for word. No requirement changed.
- v8.51 — 2026-12-07; **`BLK-08`: the cases of a batch move through the steps together.** The batch is at one step at a time and goes on once every case has finished the current step, and goes back to a step that a case has to go through again, such as after an edit to a signed case; within a step, cases can be at different points, such as some signed and others not. The one exception: each case moves between Fix & check and Add documents on its own. Until it is filed, a case can be taken out at any step and becomes an individual filing at the step it had reached, no longer deleted. A batch ends when every case has left it.
- v8.50 — 2026-12-07; **`BLK-08` no longer sets how far a batch's cases can move apart**: design and engineering settle it, aiming for the simplest approach with the fewest edge cases, and every restriction must have a reason; the questions it must answer are listed, with a suggested approach in which the batch moves together and a case can be removed, and deleted, at any step until it is filed. `BLK-08b` (a batch with every case removed no longer exists) is folded into it. The §3 opening no longer says each case moves on its own. `Q-19` is removed, answered by `BLK-08`.
- v8.49 — 2026-12-07; **new §5 Filing through the API**: what the API request carries, which is everything a case has, including optional documents (`BLK-41`, `BLK-11g`), that every validation is applied by the API, which refuses a request failing any of them, so that Match columns and Match values do not apply (`BLK-42`), where the batch starts (`BLK-43`), and what "a row of the file" means for it (`BLK-44`), all taken from the paragraph in §3, which now points to §5. Enhancements is now §6 and Open questions §7. New open question `Q-20`: what is not yet decided for API batches.
- v8.48 — 2026-12-07; `BLK-14a`: one oath can be taken for all or some of the cases that need it, as with signing; it applies only where the state requires an oath. `BLK-14b`: editing a case, or a change in its limitation, invalidates its oaths as well as its signatures, as in e-filing.
- v8.47 — 2026-12-07; `BLK-36a` (new): a threshold for rows with too little in them to be a case may be helpful; this document sets none, and engineering can add one, in which case the filer sees each row it leaves out, with its row number and reason, and can download them; `BLK-35` names it as an exception.
- v8.46 — 2026-12-07; `BLK-31`: which text date formats are accepted is left to engineering; the formats once listed are removed, and the note asks for the month in letters where possible, so that Indian and US date orders are not confused.
- v8.45 — 2026-12-07; `BLK-14`: each signatory can sign all or some of the cases that are ready to sign; a signatory signs several cases together only with a signing option that allows bulk signing ([`signing-methods.md`](signing-methods.md) `SGM-15`), and otherwise one case at a time.
- v8.44 — 2026-12-07; `BLK-13`: the filer reads each case's synopsis and complaint PDF as in individual filing's Preview, with links to each case type's synopsis and complaint PDF sections; it no longer says this is how the court will read the case.
- v8.43 — 2026-12-07; **§3.8 Add documents rewritten.** An opening paragraph says every case goes through the step the same way, differing only in the documents it arrives with. Rows are reordered by when they apply; IDs unchanged. `BLK-11` names a case's documents, mandatory and optional, for both case types (PSS §7 for a Section 25 case), taking in the first half of `BLK-11e`. `BLK-11c` says the documents uploaded with the batch details can be replaced in a case, and that a change affects only that case. `BLK-11b` and `BLK-11e` give their reasons in italics. `BLK-11g`: an API case comes with all of its mandatory documents. `BLK-11f` says the filer can go back from Add documents to a case's details on Fix & check, and the documents already added are kept; what happens there is §3.7's. `BLK-11a` and the opening paragraph say "the documents uploaded with the batch details".
- v8.42 — 2026-12-07; `BLK-11c`: documents can be added and replaced until the case is filed, not only until it is signed; changing one in a case that has signatures invalidates them (`BLK-14b`).
- v8.41 — 2026-12-07; the §3 step table no longer singles out cases by where they start: every case goes through Fix & check the same way, whatever it needs fixing, and through Add documents the same way, whichever documents it already has (`BLK-11a`, `BLK-11g`).
- v8.40 — 2026-12-07; `BLK-11d` is written as the sorting of the cases on Add documents; `BLK-11c` says a case that has all its documents can still have documents added and replaced until it is signed.
- v8.39 — 2026-12-07; **a case whose Additional details has a variable that could not be filled is Needs fixing** (`BLK-12b`), matching `BLK-10h`; `BLK-12` shows what makes each case Needs fixing. **On Fix & check the filer can change anything in a case, including its Additional details text, and the change affects only that case** (`BLK-12e`, new). `BLK-12d`: changes are saved automatically, reusing individual filing's autosave.
- v8.38 — 2026-12-07; `BLK-12` reworded: it names the cases shown (those at Fix & check) and what is shown for each (missing or invalid required values, and warnings); no change in meaning.
- v8.37 — 2026-12-07; `BLK-10e`: the Additional details text is written and edited once for the whole batch and cannot be changed for one case on this step; the preview of how it reads in a case is a requirement that can be dropped if too costly to build, and the note says why it may be.
- v8.36 — 2026-12-07; `BLK-38a` reworded: a template column can be left unmatched, and its value is then entered for each case on Fix & check; no change in meaning.
- v8.35 — 2026-12-07; `BLK-38` notes that matching columns by header name is left to engineering and is not a hard requirement.
- v8.34 — 2026-12-07; new open question `Q-19` (§6): whether V1 keeps a batch's cases at the same step, and what happens to a case taken out of a batch.
- v8.33 — 2026-12-07; §3.1 batch details table, Advocates row: which advocates are already added is reworded; no change in meaning.
- v8.32 — 2026-12-07; **a case filed through the API comes with all of its documents** (`BLK-11g`). The §3 step table says when Fix & check and Add documents leave the filer nothing to do, and that Sign and Pay, done for each case, have bulk options (`BLK-14`, `BLK-15`).
- v8.31 — 2026-12-07; **§3.6 is renamed Batch overview**, so it is not confused with Fix & check (§3.7). In the §3 step table, Additional details applies always, and the filer can skip it. No requirement changes.
- v8.30 — 2026-12-07; **the batch number is `B/[count]/[year]`** (`BLK-04a`): the filer's own count of batches in the year, starting again each year, for example `B/7/2026`; the draft number follows (`BLK-04b`, `B/7/2026-R12`). The format is a proposal; engineering can use a better one.
- v8.29 — 2026-12-07; **`BLK-01` covers a case once filed**: from then on it is indistinguishable from one filed individually; **before filing, a bulk case follows the e-filing handover except where this document says otherwise** (`BLK-01b`, new). **Every row of the file becomes a draft** (`BLK-35`), whatever it lacks: `BLK-35a` (a file without the essential columns creates no cases) and `BLK-37` (a row with no accused name is not imported) are dropped. `BLK-10b` and `BLK-10g` no longer refer to them; `BLK-10k` now says no batch is created when every row is discarded or blank (`BLK-36`).
- v8.28 — 2026-12-07; **bulk filing covers Section 25 PSS Act cases too** (§1): every case in a batch has the same case type (`BLK-04c`, new), chosen in the batch details (§3.1); each case type has its own template (`BLK-20a`, new). The PSS template has a **Mandate** group, once per case, and a **Failed debit N** group in place of Cheque N (§4.2, §4.3): 80 columns. **The jurisdiction bank details are columns once per case** (§4.3), as in e-filing: complainant branch IFSC (`JUR-2`), complainant branch police station (`JUR-5`) and drawer branch police station (`JUR-6a`) move out of Cheque N, which has 8 columns; the Section 138 template stays at 76. `BLK-32` reads the UMRN as text. **A row repeating an earlier row's cheque number and amount is imported like any other row** (`BLK-37`).
- v8.27 — 2026-12-07; **the steps are grouped as the filer sees them** (§3): Set up, Add cases, Fix & check, Add documents, Sign and Pay, with the batch steps and Review as sub-steps; the step table gains a Sub-step column. **Renamed:** Create batch is now **Check** (§3.6), Case details is now **Fix & check** (§3.7), Documents is now **Add documents** (§3.8), and every reference to them follows (`BLK-05b`, `BLK-10b`, `BLK-10h`, `BLK-11b`, `BLK-11f`, `BLK-27a`, `BLK-34`, `BLK-35`, `BLK-38a`, `BLK-40`). No requirement changes. §3.5 notes that Additional details will be renamed later.
- v8.26 — 2026-12-04; `BLK-15c`: each case is filed separately when the payment completes; numbering is left to [`case-numbers.md`](case-numbers.md).
- v8.25 — 2026-11-27; `BLK-10h`: a variable that cannot be filled is left in the case's text as written ([`templates.md`](templates.md) `TMP-20`); `BLK-10e` says variables.
- v8.24 — 2026-11-27; **Additional details templates are defined in [`templates.md`](templates.md)** (§3.5): `BLK-10a` links there; `BLK-10c`, `BLK-10i` and `BLK-10d` are dropped, since templates.md now covers variables, their format, ownership and the default template; `BLK-10h` says variable. `Q-18` (the default template's text) moves to templates.md. §5: both enhancements move to templates.md; individual filing is now in this version.
- v8.23 — 2026-11-18; the template has no column for the accused's age, which e-filing no longer asks (`ACC-3` dropped): 18 columns per accused, 76 in the template (§4.3).
- v8.22 — 2026-11-17; a vakalatnama is needed only for a complainant who is not a party-in-person (§3.1), as in e-filing `DCM-12`.
- v8.21 — 2026-11-13; the template's dropdowns carry each column's fixed list for the state, not only MDMS values (`BLK-20`).
- v8.20 — 2026-11-13; the step table (§3) says separately whether each step is done for the batch or for each case, and when it applies. **Filing through the API** (§3): a batch filed through the API starts at Additional details, with its batch details, cases and documents in the API request, which the API validates; a case filed through the API may already have some of its documents (`BLK-11g`, new); for an API batch, a row of the file means one case in the request, and the file means the request.
- v8.19 — 2026-11-13; **Documents takes only what the case's sections allow** (`BLK-11e`, new): the same documents as individual filing's Documents step; a document for a section the case does not have, such as a second cheque, needs that section added on Case details first. **A case changed after reaching Documents goes back to Case details** until fixed (`BLK-11f`, new); its documents are kept (`Q-6` removed). A case waiting for signatures has no time limit (`BLK-14b`, new; `Q-9` removed). `Q-10`, `Q-11` and `Q-12` (failed signing, failed payment, filing failing after payment) are removed: the e-filing handover leaves signing and payment failures to engineering (§21). `Q-8` (a batch document going out of date) is removed: batch details cannot be changed once the batch exists (`BLK-05c`), so such a document is replaced in each case (`BLK-11c`).
- v8.18 — 2026-11-13; **open questions answered**: batch details stay unchangeable once the batch is created (`BLK-05c`; `Q-1` removed); a file that cannot be read shows an error, and the filer can close it and try again (`BLK-10j`, new; `Q-2` removed); if no row can be created, no batch is created (`BLK-10k`, new; `Q-3` removed); if creating the batch stops partway, the filer uploads the file again to it (`BLK-10l`, new; `Q-4` removed); what the filer entered before leaving is kept as an unfinished batch in the filer's list of batches (`BLK-10m`, new; `Q-5` removed).
- v8.17 — 2026-11-13; **a batch with every case removed no longer exists** (`BLK-08b`, new; answers `Q-16`). `Q-15`, two people changing the same case, is removed: it is for engineering, as for a case filed individually.
- v8.16 — 2026-11-13; **repeated sections reworded** (§4.2): `BLK-27` is split, with a case that has more than the file carries now in `BLK-27a` (new); `BLK-28` says more plainly when a case has a group. The note on interim relief, final relief and the affidavit (§4.3) is reworded. No requirement changes. `BLK-35` is split: the rule for rows stays in `BLK-35`, now pointing to `BLK-37`, and a file with no column for an essential field moves to `BLK-35a` (new), with a note that the essential fields will be refined over time.
- v8.15 — 2026-11-13; **Additional details templates** (§3.5): the filer chooses a saved template or writes a new one, whose fields each stand for an e-filing field (`BLK-10a`, reworded); any e-filing field can be used, identified by its e-filing section and its name within it, replacing a small set of fields (`BLK-10c`; `Q-17` removed); only text in the template's field format is a field, and engineering settles the format (`BLK-10i`, new); fields are filled for every case as the template is edited, which can be scaled back if too costly (`BLK-10e`); a field with no value, or more than one value, in a case is left unfilled and the case needs fixing (`BLK-10h`, new).
- v8.14 — 2026-11-13; **Match columns matches the filer's columns to the template's columns** (§4.3), not to every field of a case (`BLK-38`, `BLK-38a`, `BLK-38b`, `BLK-30`); `BLK-38b` says plainly that one value from a column's list can be used for every row instead of a column of the file. §3.4 explains with an example when Match values comes. List values are matched to the column's fixed list ignoring case only, no longer spacing and punctuation (`BLK-33`, `BLK-39`, §3).
- v8.13 — 2026-11-13; **uploading again leaves only filed cases untouched** (`BLK-40`): signed cases not yet filed are replaced too. This answers `Q-13` (a partly signed case), which is removed.
- v8.12 — 2026-11-13; **the first four steps apply to Excel filing only** (§3): Batch details, Excel file, Match columns and Match values do not apply to API filing.
- v8.11 — 2026-11-13; **restructured: each step of §3 has its own subsection** (§3.1–§3.11), with an overview table of the steps; requirements that held several rules are split into one row each, keeping their wording and their IDs, with new letters for the added rows (`BLK-05a…c`, `BLK-10g`, `BLK-11a…d`, `BLK-12a…d`, `BLK-14a`, `BLK-15a…c`, `BLK-38a…c`, `BLK-39a`). Batch details (`BLK-05`, `BLK-06`, the table) move from §2 to §3.1; uploading again (`BLK-40`) moves from §4.7 to §3.2; Match columns and Match values move from §4.6 to §3.3 and §3.4; §4.6 and §4.7 are removed. **Additional details templates** (§3.5): the fields are a small set of values every case always has (`BLK-10c`, new; list to do, `Q-17`); each filer has a default template (text to do, `Q-18`) and can write their own, which belong to them only (`BLK-10d`, new). New §5 Enhancements: sharing templates, and templates in individual filing. Open questions are now §6.
- v8.10 — 2026-11-13; **§3 lists every step before the batch is created**: Excel file (`BLK-10`), Match columns (`BLK-38`, moved from §4.6), Match values (`BLK-39`, moved from §4.6; it applies whenever list values match none of the state's values, not only to other layouts), Additional details (`BLK-10a`, explained as e-filing's `PRY-1` written once for the batch as a template; §3.1 removed) and Create batch (`BLK-10b`, new; the second half of the old `BLK-10`). §4.6 now points to these steps. No requirement changes.
- v8.9 — 2026-11-13; **edge cases and failures specific to bulk filing** added as open questions `Q-2`…`Q-16` (§5): an unreadable file, partial creation, leaving before creating, a case edited after reaching Documents, skipped warnings, out-of-date batch documents, unfinished or failed signing, failed or unconfirmed payment, filing failing after payment, uploading again with a partly signed case, reused draft numbers, two people on one batch, an empty batch.
- v8.8 — 2026-11-13; **§3 reorganised for reading**: rows are full sentences; the seven steps are listed first, with batch details (§2) as step 1; Upload is now **Excel file** (`BLK-10`); Additional details for the batch moves to its own §3.1 (`BLK-10a`); `BLK-11` says what a case needs and what the filer can do, no longer how the screen looks. No requirement changes.
- v8.7 — 2026-11-13; **case reference dropped** (`BLK-07` withdrawn, see [`dropped-ideas.md`](dropped-ideas.md)): its exact need is not known yet, and alongside the draft number (`BLK-04b`), which matches each Excel row to its case, a second reference would confuse filers; it may come back later. The template loses its Case reference column (78 columns, §4.3). In a file in the template's layout, rows 2 and 3 are discarded, no longer rows whose reference starts with `EXAMPLE` (`BLK-22`, `BLK-36`). A row is no longer left out for lacking or repeating a reference (`BLK-37`).
- v8.6 — 2026-11-13; **the batch places no restriction on its cases** (`BLK-08`, rewritten): until a case is filed, it can be removed from the batch and can move ahead without the rest. `BLK-08a` (removal until signed) is folded into it and withdrawn.
- v8.5 — 2026-11-13; **batch details are listed in their own table** (§2), with `BLK-05` as the rule; the meaning is unchanged.
- v8.4 — 2026-11-13; **batch number is `B` and the filer's own count** (`BLK-04a`): `B1`, `B2`…, replacing `BLK-<year>-<nnnn>`. **Draft number** for each case from an Excel file (`BLK-04b`, new): batch number, then `R` and the Excel row, for example `B7-R12`, so each row matches one case; shown to the filer, not printed.
- v8.3 — 2026-11-13; brought in line with the bulk filing prototype of 2026-11-12. **Case details comes before Documents** (§3; `BLK-11` and `BLK-12` swap places, IDs unchanged): a case joins Documents once nothing is left to fix in its details. **Batch details are entered before the file and cannot be changed for the batch once it is created** (`BLK-05`). **Additional details can be written once for the batch** (`BLK-10a`, new). **A case can be removed from a batch** until it is signed (`BLK-08a`, new). Before the batch is created, the filer sees how many cases will be created and how many need fixing or have warnings (`BLK-10`). **A file with no column for the accused's name, the cheque number or the cheque amount creates no cases** (`BLK-35`). **Rows that cannot be created** now also include a row with neither a case reference nor an accused name, and a row repeating a cheque number and amount (`BLK-37`, no longer `[DERIVED]`). New §5 Open questions, `Q-1`.
- v8.2 — 2026-11-10; the person-responsible columns follow e-filing's IDs: address `ACC-18…22`, police station `ACC-23`.
- v8.1 — 2026-11-03; title no longer ends in "Developer & Agent Handover".
- v8 — 2026-10-24; **uploading again** (`BLK-40`): signed and filed cases are not touched, and rows are not matched to existing cases; BQ-1 answered, so the open questions section is removed.
- v7 — 2026-10-24; §4.3 lists each column's header and field ID only; type, format and when it is required come from the e-filing handover.
- v6 — 2026-10-24; **a vakalatnama for each complainant** of the batch (`BLK-05`), as in the e-filing flow, instead of one for the batch.
- v5 — 2026-10-24; `BLK-05` says plainly that the only documents entered for the batch are those that go with the complainant and advocate details; every other document is uploaded per case.
- v4 — 2026-10-24; **clubbing batches removed** (was `BLK-09`).
- v3 — 2026-10-24; **complainants and advocates are the same across a batch only when it is created** (`BLK-04`, `BLK-06`): once the drafts exist, each case's complainants and advocates can be changed in that case.
- v2 — 2026-10-24; **source and batch number** (`BLK-01a`, `BLK-04a`): every case records whether it came from Individual, Excel or API filing, and a bulk case carries its batch number (`BLK-<year>-<nnnn>`), for tracking and for placing it on screen; neither is printed.
- v1 — 2026-10-24; first version. Bulk filing of S-138 cases and the Excel format for it: one sheet, one row per case, fixed numbered column groups (78 columns in the template). Replaces `bulk-filing-problem-statement.md` and the multi-sheet format in `docs/bulk-upload-spec.md`, both withdrawn. The API is specified separately.
