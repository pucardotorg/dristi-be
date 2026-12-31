# Case File

**Status:** v42 — 2026-12-31; Gujarat's format is reordered, with a Consolidated Roznama listing all Roznamas, a new All documents section and its individual Roznamas at the end. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the case file

The case file: the documents that make up a case, how they are assembled, ordered and
shown to the court and the parties.

---

# 1. Categories

Every document in the case file falls under one of these categories. The table is not
the order of the case file; that is set for each state (§2, §6).

**Can be linked to** lists only the links that may or may not exist on a given case, such as
between an application and the order that decides it, so that linked documents can be shown
together. Fixed associations, such as a complaint and its original filing documents, or an exhibit
and the document marked, are not listed.

| # | Category | What goes in it | Can be linked to | Possible overlaps |
| --- | --- | --- | --- | --- |
| 1 | Synopsis | The generated synopsis | — | — |
| 2 | Complaint | The original complaint | Orders | — |
| 3 | Original filing documents | All documents filed with the complaint, except the vakalatnama and the delay condonation application, which go into their own categories (4 and 6) | Orders | Exhibits (15): a filing document once marked |
| 4 | Vakalatnamas | All vakalatnamas, including one filed with the complaint | Orders | — |
| 5 | Affidavits | Documents submitted directly with the type Affidavit | Orders | Exhibits (15), once marked |
| 6 | Applications | Pending and disposed, including a delay condonation application filed with the complaint | The documents submitted with it; the objections raised against it; the orders passed on it | Exhibits (15): an attachment once marked |
| 7 | Orders | Published orders only: both normal orders and, in Punjab & Haryana, Zimni orders ([`order-generation.md`](order-generation.md) §5.3). The judgment and Roznama-type orders are not included: they go in Judgment (8) and Individual Roznama PDFs (9) | Any document whose row in this table lists orders | Orders linked to other documents: each is also shown under every document it is linked to (`CFL-04`) |
| 8 | Judgment | The judgment order, shown on its own when there is one | Same as orders (7) | — |
| 9 | Individual Roznama PDFs | In Gujarat, both Roznama-type orders and the Roznamas of normal orders, each as its own PDF | A Roznama-type order cannot be linked to documents ([`order-generation.md`](order-generation.md) `OTY-06`) | — |
| 10 | Recorded statements | Documents submitted through Submit documents with the type *Recorded statement* ([`document-submission.md`](document-submission.md) §3). Later, once a flow for recording statements is built, the documents it generates | Orders | Exhibits (15), once marked |
| 11 | Processes | Notices, summons, warrants, proclamations, attachments and custom processes | Its execution reports; orders | — |
| 12 | Bail bonds | Bail bonds | The documents submitted with it; orders | — |
| 13 | Payment receipts | All payment receipts | Orders | — |
| 14 | Other documents | Directly submitted documents that don't belong in any other category, including memos and Evidence-type submissions | Orders | Exhibits (15), once marked |
| 15 | Exhibits | Any document from a category in §1.2 that has been marked as evidence, whether marked by hand or automatically by a state's rule when some other action happens | — | Every exhibit is also in its original category |
| 16 | Custom sections | The documents picked out by a custom section's rule (`CFL-32`). Each custom section in a state's format is a category of its own | The same as for the category the document would be in without the custom section | The category the document would be in without the custom section, if the custom section sets this (`CFL-33`); Exhibits (15), once marked |
| 17 | Consolidated Roznama | In Gujarat, a single document with a table that lists all the Roznamas on the case. Its format is not yet set (`Q-12`) | — | — |
| 18 | All documents (custom section, Gujarat only) | Every document in these categories, in a single sequence in the order the documents came into the case, not grouped by category: Complaint, Original filing documents, Vakalatnamas, Affidavits, Applications, Recorded statements, Bail bonds, Other documents. The complaint comes first, then the documents filed with it, in the order the filing gives them | The same as for the document's own category | Every document is also in its own category |

*Why All documents: Gujarat is used to reading all the documents in a case in one sequence, without grouping. All documents gives a view close to that, leaving out documents that matter little when reading a case this way.*

## 1.1 Linking to orders

An order can be linked only to documents in these categories. These links decide where the
order is shown in the case file (§2). Nothing else can be linked to an order, but the order's
text can still refer to any document on the case, such as the synopsis or the judgment.

An order linked to an application is associated through it with the documents submitted
with the application and its objection; an order linked to a bail bond, with the documents
submitted with the bond; an order linked to a process, with the process's execution reports.
Those cannot be linked to an order directly.

A document in a custom section (16) can be linked to an order if the category it would be in without the custom section can.

| # | Category an order can be linked to |
| --- | --- |
| 2 | Complaint |
| 3 | Original filing documents |
| 4 | Vakalatnamas |
| 5 | Affidavits |
| 6 | Applications |
| 10 | Recorded statements |
| 11 | Processes |
| 12 | Bail bonds |
| 13 | Payment receipts |
| 14 | Other documents |
| 15 | Exhibits |

## 1.2 Marking as evidence

In this version, only documents in these categories can be marked as evidence
([`evidence-marking.md`](evidence-marking.md)). *Marking a document as evidence is done by
order; if orders could be marked, orders would have to be linked to orders.*

A document in a custom section (16) can be marked as evidence if the category it would be in without the custom section can.

| # | Category whose documents can be marked as evidence |
| --- | --- |
| 3 | Original filing documents |
| 5 | Affidavits |
| 6 | Applications: the documents submitted with an application |
| 10 | Recorded statements |
| 14 | Other documents |

# 2. How the case file is ordered

The case file is shown on screen and downloaded in the same **format**: the sections in
order, the sub-sections of a section, and the kinds of linked document shown under each
document. Each state has its own format, held as configuration (§6).

| ID | Requirement |
| --- | --- |
| `CFL-01` | The case file is a list of **sections**, numbered 1, 2, 3 … in the order the state's format sets. Each section is one category from §1. A category that is not in the state's format is not shown. |
| `CFL-02` | The **documents in a section** are numbered under it: 4.1, 4.2, 4.3 … Unless this PRD says otherwise, they are in the order they came into the case; documents filed with the complaint follow the order the filing gives them. Exhibits are ordered differently (`CFL-09`). Synopsis, Complaint, Judgment and Consolidated Roznama each hold one document, which takes the section's own number. |
| `CFL-03` | **Linked documents.** Under each document come the documents linked to it, numbered one level below it: 4.1.1, 4.1.2 … The format sets which kinds of linked document a section shows, and in what order. For example, under each application: the documents submitted with it, then the objection raised against it, then the orders passed on it. Within one kind, linked documents are in the order filed. All the kinds are numbered in one run, so an application with one submitted document, an objection and two orders has them at 6.1.1 to 6.1.4. |
| `CFL-04` | **Copies.** A document is shown in every place it belongs. An order linked to two documents is shown under each of them, and again under Orders. A download can leave copies out (`CFL-11`). |
| `CFL-05` | **Objections.** An objection is shown only under the application it objects to. Although it is an application type ([`application-lifecycle.md`](application-lifecycle.md) `ALC-37`), it is not shown on its own under Applications. |
| `CFL-06` | **Orders** is split into two sub-sections: **Orders linked to other documents**, the orders with at least one linked document, and **Independent orders**, the orders with none. *This keeps apart the orders that are also shown under the documents they are linked to (`CFL-04`), and gives the orders shown nowhere else a section of their own.* |
| `CFL-07` | **Exhibits** has one sub-section for each exhibit sequence used on the case. Each sub-section is named after its sequence, as [`evidence-marking.md`](evidence-marking.md) §6 gives it. The state's format sets the order of the sub-sections. A sequence built on the witness number, such as CW1/1, CW1/2 … in Punjab & Haryana, gives one sub-section for each witness, in witness-number order: for example, *Exhibits through CW1*, then *Exhibits through CW2*. A state with only one exhibit sequence, such as Gujarat, has no sub-sections under Exhibits: its exhibits are numbered directly under the section (3.1, 3.2 …). |
| `CFL-08` | Sub-sections are numbered under their section (7.1, 7.2) in the order the format sets, and their documents one level below (7.1.1, 7.1.2 …). |
| `CFL-09` | **Exhibits** holds every document that has an exhibit number, in exhibit-number order within each sub-section, or within the section where it has none (`CFL-07`). Wherever a marked document is shown, here and in its own category, its exhibit number follows its name (`CFL-31`). |
| `CFL-35` | A document hidden under [`view-case.md`](view-case.md) `DOC-20` keeps its place, name and number in the case file. Its file is withheld, on screen and in any download, from everyone except holders of Document hider, until it is unhidden (`DOC-23`, `DOC-24`). |

# 3. Viewing the case file

The case file is shown on the case ([`view-case.md`](view-case.md) §6).

## 3.1 Names of documents

| ID | Requirement |
| --- | --- |
| `CFL-19` | Every document in the case file is shown with a name, as the table below gives it, by category in the order of §1. Where a name uses the document's title, the title is set by the PRD that owns the document. A date in a name is in the system's common date format. **Not set** means no PRD says yet what the name is. |
| `CFL-31` | A document **marked as evidence** has its exhibit number added at the end of its name, in brackets: *[name] ([exhibit number])*, for example *Cheque 1 ([exhibit number])*. The exhibit number is in the format set by [`evidence-marking.md`](evidence-marking.md). This applies wherever the document is shown, in Exhibits and in its own category. |

| # | Category | Subcategory | Name in the case file |
| --- | --- | --- | --- |
| 1 | Synopsis | | *Synopsis* |
| 2 | Complaint | | *Complaint* |
| 3 | Original filing documents | | The name of the e-filing upload slot the document was uploaded to, numbered in upload order where a slot holds more than one: for example, *Cheque 1*, *Cheque 2* |
| 4 | Vakalatnamas | | *Vakalatnama - [litigant name]*, whether filed with the complaint or when an advocate joined the case. Each litigant who is not a party-in-person has their own ([`efiling.md`](efiling.md) `DCM-12`, [`join-a-case.md`](join-a-case.md) `JOIN-50a`) |
| 5 | Affidavits | | The title the filer entered (document-submission `DSB-23`) |
| 6 | Applications | | *[application type] - [application number]* ([`application-lifecycle.md`](application-lifecycle.md) `ALC-02`). A Generic application shows the Application title the filer typed in place of its type: *[application title] - [application number]* |
| | | Documents submitted with it | *Document attached: [title]*, where the title is a fixed attachment's field name or the title the filer entered for a supporting document |
| | | Objection raised against it | *Objection - [application number]* |
| 7 | Orders | | *Order: [title] - [date signed]*, with the title set by [`order-generation.md`](order-generation.md) `TIT-07`. A Zimni order in Punjab & Haryana is named the same way |
| 8 | Judgment | | *Order: [title] - [date signed]*, as an order (row 7) |
| 9 | Individual Roznama PDFs | Roznama-type order | *Roznama - [date signed]* |
| | | Roznama of a normal order | *Roznama - [date signed]* |
| 10 | Recorded statements | | *[title]*, as set by the flow the document came through. Through Submit documents, it is the title the filer entered (document-submission `DSB-23`). The name of a statement recorded through a flow for recording statements will be set by that flow |
| 11 | Processes | | *[process type] via [channel] - [date signed]* ([`process.md`](process.md)) |
| | | Execution reports | *Execution report - [date uploaded]* |
| 12 | Bail bonds | | *Bail bond - [litigant name]* |
| | | Documents submitted with it | *Document attached: [title]*; the title is **not set** (`Q-10`) |
| 13 | Payment receipts | | *[receipt number] - [date of payment]* ([`payment-logic.md`](payment-logic.md) `PMT-15`) |
| 14 | Other documents | | The title the filer entered (document-submission `DSB-23`) |
| 15 | Exhibits | | Its name in its own category, with its exhibit number: *[name] ([exhibit number])* (`CFL-31`) |
| 17 | Consolidated Roznama | | *Consolidated Roznama* |

*How names are written, for any name added or changed later. A **colon** follows a fixed label for the kind of document, before a title someone else wrote: Order: [title]. A **hyphen** comes before the detail that tells documents of the same kind apart, such as who it is for, its number or its date: Vakalatnama - [litigant name]. **Brackets** hold only the exhibit number, at the end of the name (`CFL-31`). Commas are not used.*

## 3.2 Viewing a document

| ID | Requirement |
| --- | --- |
| `CFL-21` | Every document can be viewed as its PDF. A document generated from form data — the complaint filed in e-filing, an application — can also be viewed as **data**: what was entered in the form that produced the PDF. The user can switch between the two. |

**[OWNER]** Why the data view: the user entered data, and the system turned it into a PDF.
Showing the data directly is better than making the reader get it back out of the PDF. This
is the start of a move away from reading cases as PDFs.

# 4. Marking as evidence

| ID | Requirement |
| --- | --- |
| `CFL-22` | **Mark as Evidence** is offered on documents in the case file, on the court side, to holders of the Order drafter and Order signer roles ([`court-roles.md`](court-roles.md)). Only documents in the categories listed in §1.2 can be marked; how marking works is set by [`evidence-marking.md`](evidence-marking.md). |
| `CFL-24` | The user can select several documents and mark them as evidence together. |

# 5. Downloading

The case file is downloaded from the case ([`view-case.md`](view-case.md) `ACT-01`).

| ID | Requirement |
| --- | --- |
| `CFL-26` | Any single document in the case file can be downloaded, on the court side and the citizen side. The user can also select several documents and download them together. *Some states may turn off downloading on the citizen side.* |
| `CFL-14` | The whole case file can be downloaded **as individual files**, in one zip file. Each document is downloaded as it is held, so the digital signatures on it stay valid. |
| `CFL-15` | It can also be downloaded **as a single PDF**, with the pages in §5.1 added. The original digital signatures may no longer show as valid in this PDF. A court can choose not to offer this option; the case file is then downloaded only as individual files. |
| `CFL-10` | The downloaded case file follows the same format and numbering as the case file on screen. |
| `CFL-11` | Before downloading, the person can leave out any section, any sub-section, or any kind of linked document: for example, Orders linked to other documents, or the orders under each original filing document. The choice applies to that download only and changes nothing for anyone else. |
| `CFL-12` | Leaving something out does not renumber the rest. Every document keeps the number it has on screen, and the numbers of what was left out are missing from the download. |

## 5.1 Pages generated on download

These pages are generated only when the case file is downloaded as a single PDF (`CFL-15`). They are not documents in the case file.

| # | Page | What it is |
| --- | --- | --- |
| 1 | Index | The index of the case file |
| 2 | Cover page for the case file | One cover page for the case file as a whole |
| 3 | Cover pages for documents or sections | A cover page for each document or section |

# 6. Configuration by state

## 6.1 Format

*Not yet validated with users; it will change.*

Each state has its own format, held as configuration. A state can change the order of its
sections, sub-sections and kinds of linked document, for example to put Orders last, without
a code change.

A prototype shows the case file's index in this format and lets you reorder its sections,
sub-sections and kinds of linked document by dragging:
[Case File Order](https://claude.ai/artifact/DCfw1wa8zijpDt1RsPv7UZ). It is for trying out
the format; this PRD is the requirement.

| Section | Number in Gujarat | Number in Punjab & Haryana | Number in Kerala | Sub-sections, in order | Linked to each document, in order |
| --- | --- | --- | --- | --- | --- |
| Synopsis | 1 | 1 | 1 | — | — |
| Consolidated Roznama | 2 | Not shown | Not shown | — | — |
| Exhibits | 3 | 12 | 12 | One for each exhibit sequence used on the case (`CFL-07`) | Orders linked to it |
| Orders | 4 | 2 | 6 | Orders linked to other documents; Independent orders | — |
| All documents | 5 | Not shown | Not shown | — | Under an application: the documents submitted with it, then the objection raised against it, then the orders passed on it. Under a bail bond: the documents submitted with it, then the orders linked to it. Under any other document: the orders linked to it |
| Complaint | 6 | 3 | 2 | — | Orders linked to it |
| Affidavits | 7 | 5 | 4 | — | Orders linked to it |
| Applications | 8 | 6 | 5 | — | Documents submitted with it; the objection raised against it; orders passed on it |
| Judgment | 9 | 7 | 7 | — | — |
| Recorded statements | 10 | 8 | 8 | — | Orders linked to it |
| Processes | 11 | 9 | 9 | — | Its execution reports; orders linked to it |
| Bail bonds | 12 | 10 | 10 | — | Documents submitted with it; orders linked to it |
| Vakalatnamas | 13 | 11 | 11 | — | Orders linked to it |
| Payment receipts | 14 | 14 | 14 | — | Orders linked to it |
| Individual Roznama PDFs | 15 | Not shown | Not shown | — | — |
| Original filing documents | Not shown | 4 | 3 | — | Orders linked to it |
| Other documents | Not shown | 13 | 13 | — | Orders linked to it |

Consolidated Roznama and Individual Roznama PDFs are shown only in a state that has Roznamas ([`order-generation.md`](order-generation.md) §5.3, §14.2–§14.3).

| ID | Requirement |
| --- | --- |
| `CFL-32` | A state's format can include **custom sections**. Each can be given any name, and has a rule for which documents go in it. For example, a section that holds one particular document filed in e-filing, or one that holds applications of certain types. |
| `CFL-33` | Each custom section sets whether its documents are also shown in the section they would be in without it. Whatever it sets, a document marked as evidence is also shown under Exhibits (`CFL-09`). |
| `CFL-34` | A custom section's rule can be written in code for the state that needs it. It does not have to be something a state can set up or change without a code change. |

*Each custom section is expected to need its own logic, such as finding one particular document filed in e-filing. A general way of defining rules through configuration would be more than is needed.*

# 7. Open questions

| ID | Question | Blocking |
| --- | --- | --- |
| `Q-5` | **Pages generated on download, not yet covered** (§5.1). (1) The cover page for each section or document. (2) The cover page for the case file as a whole. (3) The format of the index. | No |
| `Q-10` | **Names not set by any PRD** (§3.1). What is the title of a document submitted with a bail bond? Until it is set, the case file has no name to show for it. | Yes |
| `Q-12` | **Format of the Consolidated Roznama** (§1). In Gujarat, the Consolidated Roznama is one document with a table of all the Roznamas on the case. Its format, including its columns, is still to be defined. | No |
| `Q-13` | **What All documents holds** (§1). Gujarat is still working out which categories go in it. | No |
| `Q-11` | **Zimni orders** (§2, §6.1). In Punjab & Haryana, should Zimni orders be shown separately from normal orders in the case file? | No |

## Change log

- v42 — 2026-12-31; **[OWNER]** Gujarat: new category Consolidated Roznama (17), a single document with a table of all the Roznamas, named *Consolidated Roznama* and second in Gujarat's format; its format is open (`Q-12`, new). Category 9 renamed from Roznamas to Individual Roznama PDFs and moved to the end of Gujarat's format (15). New category All documents (18), a Gujarat custom section holding the complaint, original filing documents, vakalatnamas, affidavits, applications, recorded statements, bail bonds and other documents in one sequence in the order they came into the case, the complaint first and then the documents filed with it, with the documents submitted with each application and bail bond, the objection raised against each application and the orders linked to each document (§6.1); what it holds is still open (`Q-13`, new). Gujarat's format is now Synopsis, Consolidated Roznama, Exhibits, Orders, All documents, Complaint, Affidavits, Applications, Judgment, Recorded statements, Processes, Bail bonds, Vakalatnamas, Payment receipts, Individual Roznama PDFs; Original filing documents and Other documents are not shown in Gujarat, as All documents holds them. The court setting *Roznama exists as a separate document* is withdrawn: whether a state has Roznamas is set by order-generation.md §5.3 and §14.2–§14.3, and the two Roznama sections are shown only where it has them. §6.1 Court settings removed, so Format is now §6.1. `CFL-07`, `CFL-09`: a state with only one exhibit sequence has no sub-sections under Exhibits; its exhibits are numbered directly under the section. `CFL-02` follows.
- v41 — 2026-12-17; **[OWNER]** §6.2: Punjab & Haryana gets its own numbering column, no longer shared with Kerala. Orders is 2, straight after Synopsis, and Complaint to Applications move down one (3 to 6); Judgment onward is unchanged (7 to 14). Kerala's numbering is unchanged.
- v40 — 2026-12-11; **[OWNER]** new `CFL-35`: a document hidden under [`view-case.md`](view-case.md) `DOC-20` keeps its place, name and number in the case file, but its file is withheld on screen and in downloads from everyone except holders of Document hider. Version history moved from the Status line to this change log.
- v39 — 2026-11-30; `CFL-07` reworded: each Exhibits sub-section is named after its sequence, as evidence-marking.md §6 gives it, and a witness-based sequence gives one sub-section per witness, for example *Exhibits through CW1*.
- v38 — 2026-11-30; `CFL-07`: the state's format sets the order of the exhibit sequences, in place of the order `evidence-marking.md` §6 lists them.
- v37 — 2026-11-29; §3.1, Applications: a supporting document is named by the title the filer entered (the application's Supporting documents now take a title, [`application-lifecycle.md`](application-lifecycle.md) Every application).
- v36 — 2026-11-27; `CFL-07` confirmed, including one sub-section per witness for a witness-based sequence. `CFL-07`: Exhibits is split by exhibit sequence in every state, one sub-section per sequence used on the case, in place of a Kerala-only split by party; `CFL-09` follows. The court setting "Evidence is marked separately by party" is withdrawn (§6.1), and the Exhibits row in §6.2 follows.
- v35 — 2026-11-27; `CFL-22`: Mark as Evidence is offered to holders of the Order drafter and Order signer roles; the Evidence marker role is withdrawn ([`evidence-marking.md`](evidence-marking.md) `EVM-26`). §1.2 note: marking is done by order.
- v34 — 2026-11-27; custom sections are now a requirement (§6.2) rather than a future enhancement: `CFL-32` (a custom section has a name and a rule for which documents go in it, such as one document filed in e-filing or certain application types), `CFL-33` (each custom section sets whether its documents are also shown in the section they would be in without it; a document marked as evidence is always also shown under Exhibits) and `CFL-34` (a custom section's rule can be written in code for the state that needs it); custom sections added to the categories (§1, 16); a document in a custom section can be linked to orders and marked as evidence as the category it would be in without the custom section allows (§1.1, §1.2); §7 Future enhancements removed, and Open questions move to §7.
- v33 — 2026-11-25; Recorded statements (§1) holds documents submitted with the type *Recorded statement* and, once it is built, the documents a flow for recording statements generates; the four kinds are no longer listed. In §3.1, the name of a statement recorded through that flow is left to the flow, and *Deposition of [witness number]* is removed.
- v32 — 2026-11-25; §3.1: a recorded statement from a deposition is named *Deposition of [witness number]*, moved from document-submission `DSB-23`; the names of original filing documents and documents submitted with an application no longer cite `DSB-23`, which now covers only documents submitted directly.
- v31 — 2026-11-23; new §7 **Future enhancements**: in a later version, the format can include custom sections, each with its own name and a rule for which documents go in it, by document type. Open questions move to §8.
- v30 — 2026-11-17; §6.2 links to the case file prototype, where the format can be tried out by dragging sections into a new order.
- v29 — 2026-11-17; an objection is named *Objection - [application number]* (§3.1); `Q-14` answered and removed.
- v28 — 2026-11-17; a Roznama and a process are named with the date they were signed (§3.1); dates in names use the system's common date format (`CFL-19`), which is not an open question; `Q-15` answered and `Q-17` withdrawn, both removed.
- v27 — 2026-11-17; dates in names (§3.1): an order and the judgment take the date signed, a process the day the order that issued it was issued, an execution report the date uploaded, a payment receipt the date of payment, all in the system's common date format (`CFL-19`), which is open (`Q-17`, new); `Q-15` now asks only for a Roznama's date. A Generic application is named by the title the filer typed; `Q-13` answered and removed.
- v26 — 2026-11-17; a Zimni order is named the same way as any other order (§3.1); `Q-11` now asks whether Punjab & Haryana should show Zimni orders separately from normal orders.
- v25 — 2026-11-17; a payment receipt's title is its receipt number, so it is named *[receipt number] - [date]* (§3.1); `Q-10` now asks only about a bail bond's attachments.
- v24 — 2026-11-17; §3.1 keeps two requirements, `CFL-19` (every document is named as the table gives) and `CFL-31` (the exhibit number in brackets); `CFL-27`–`CFL-30` (vakalatnamas, orders, documents attached, payment receipts) withdrawn to dropped-ideas.md, their content now in the table's rows; the section's intro merged into `CFL-19`; a payment receipt is named *[title] - [date]*.
- v23 — 2026-11-17; a document marked as evidence has its exhibit number in brackets at the end of its name, everywhere it is shown (`CFL-31`, new; `CFL-09` points to it); an order's date now follows a hyphen, *Order: [title] - [date]* (`CFL-28`); a note under the §3.1 table says what the colon, hyphen and brackets are for; `Q-16` answered and removed.
- v22 — 2026-11-17; a recorded statement is named by its title, as set by the flow it came through: through Submit documents, the title the filer entered (§3.1); `Q-12` answered and removed.
- v21 — 2026-11-17; §3.1: the names of applications, processes and bail bonds are given as their pattern only.
- v20 — 2026-11-17; names set in §3.1: both kinds of Roznama *Roznama - [date]*; a process *[process type] via [channel] - [date]*; an execution report *Execution report - [date]*; a bail bond *Bail bond - [litigant name]*. `Q-10` now asks only for the titles of a bail bond's attachments and a payment receipt; `Q-11` only about Zimni orders; `Q-15` covers every date in a name.
- v19 — 2026-11-17; Affidavits holds only documents submitted directly with the type Affidavit (§1, §3.1): the affidavits made in e-filing are part of the complaint PDF, not documents of their own ([`efiling.md`](efiling.md) §14b, `LIT-27`); `Q-10` no longer asks their name.
- v18 — 2026-11-17; in §3.1, an application is named by its type and its application number (*Bail - [application number]*), and the judgment as an order (`CFL-28`); `Q-11` now asks only about Roznamas and Zimni orders.
- v17 — 2026-11-17; §3.1 is now **Names of documents**: `CFL-19` says every document is named as the table gives, and a table gives the name of every category and subcategory; *Synopsis* and *Complaint* are named as such; new `CFL-28` (orders: "Order: ", title, date), `CFL-29` ("Document attached: " for documents submitted with an application or bail bond) and `CFL-30` (a payment receipt's name includes its date), taken out of `CFL-19`; new open questions `Q-10`–`Q-16` on the names not yet set.
- v16 — 2026-11-17; a vakalatnama is named "Vakalatnama - " followed by the litigant's name, whether filed with the complaint or on joining the case (`CFL-27`, new, §3.1; `CFL-19` points to it).
- v15 — 2026-11-17; §6.2 renamed **Format** and marked as not yet validated with users; each state has its own format, held as configuration, so a state can reorder its sections without a code change; the court settings are configuration too. **Vakalatnamas** added to it after Bail bonds, with the orders linked to each (12 in Gujarat, 11 in Punjab & Haryana and Kerala); the sections after it move down one; `Q-6` answered and removed. §2 intro says each state has its own format and court settings, both configuration.
- v14 — 2026-11-17; under each application, the documents submitted with it now come before the objection (`CFL-03`, §6.2, §1, §1.1). Recorded statements are four separate kinds: Evidence of the complainant, Witness deposition, Plea and Examination of the accused (§1); `Q-3` answered and removed. `Q-4` (automatic marking) removed: it belongs to evidence-marking.md.
- v13 — 2026-11-17; only documents in five categories can be marked as evidence: original filing documents, affidavits, documents submitted with an application, recorded statements and other documents, as the §1 table already showed (new §1.2, `CFL-22`, Exhibits in §1); the reason: marking may need an order, and orders cannot be linked to orders. §1.1 is now Linking to orders. `CFL-25` (no other action is offered in the case file) withdrawn to dropped-ideas.md. **Marking as evidence** is now a section of its own (new §4, `CFL-22`, `CFL-24`), and downloading a single document or several (new `CFL-26`) moves to Downloading, now §5, noting that some states may turn it off on the citizen side; `Q-5` now also covers the format of the index; `CFL-23` (both actions on documents only) withdrawn to dropped-ideas.md. Configuration by state is now §6, Open questions §7.
- v12 — 2026-11-17; **viewing the case file** moved here from view-case.md §6.1–§6.4 as new §3, unchanged in substance: the index (`DET-09`, `DET-10`, `DET-13` → `CFL-16`–`CFL-18`), what each document shows (`DET-14`, `DET-15` → `CFL-19`, `CFL-20`), viewing a document as PDF or data, with the owner's reason (`DET-11` → `CFL-21`), and the actions on documents (`DET-12`, `DET-16`–`DET-18` → `CFL-22`–`CFL-25`). Later sections renumbered: Downloading §4, Configuration by state §5, Open questions §6. `CFL-16` (an index that shows the selected document) and `CFL-17` (headings two levels deep) then withdrawn to dropped-ideas.md, as §2 sets the structure and `CFL-21` covers opening a document; `CFL-18` (the case file opens on the first document) withdrawn too, leaving where it opens to the UI, and the §3.1 Index heading removed; §3.2–§3.4 are now §3.1–§3.3. `CFL-23` now says sections or sub-sections, not headings. `CFL-19` (Name) links to the titles set by document-submission `DSB-23` and order-generation `TIT-07`, and adds the case file's own: "Order: " with the title and date, "Document attached: " for documents submitted with an application or bail bond, and the date on a payment receipt. `CFL-20` (a document's number: its exhibit number, otherwise a system identifier) withdrawn to dropped-ideas.md, as a document's number is its place in the case file (§2) with any exhibit number beside it (`CFL-09`).
- v11 — 2026-11-17; downloading the whole case file moved here from view-case.md (`DET-19`, `DET-20`): as individual files in a zip, or as a single PDF that a court can choose not to offer (new `CFL-14`, `CFL-15`); the pages in §3.1 are added only to the single PDF.
- v10 — 2026-11-16; `CFL-02` reworded: documents are in the order they came into the case unless the PRD says otherwise, and filing documents follow the filing's order; no longer framed as always adding at the end. `CFL-02` no longer states that a document's number never changes; `CFL-09` no longer describes later-marked exhibits sorting between earlier ones (no sub-numbers such as Exh-5/1), nor how exhibits are referred to. `CFL-13` (an exhibit number never changes) withdrawn to dropped-ideas.md, with `Q-7`: the court may want to edit exhibit numbers. `CFL-06` now gives its reason. `CFL-07` reworded to lead with the condition.
- v9 — 2026-11-16; §1 Orders: possible overlap noted, as an order linked to documents is also shown under each of them.
- v8 — 2026-11-16; a bail bond shows the documents submitted with it, before the orders linked to it (§1, §1.1, §4.2).
- v7 — 2026-11-16; an order can now also be linked to the complaint, vakalatnamas, processes and payment receipts (§1, §1.1); linking to an application or a process also associates the order with what sits under it, which cannot be linked directly; the starting format shows orders under the complaint, each process and each payment receipt (§4.2), and Vakalatnamas will too (`Q-6`).
- v6 — 2026-11-16; new §1.1, the categories an order can be linked to, as a list (any document can be marked as evidence), replacing the note under §1; new `CFL-13`: an exhibit number never changes once allotted; new `Q-7`, to confirm with the courts that numbers never change.
- v5 — 2026-11-16; **how the case file is ordered** (new §2, `CFL-01`–`CFL-09`): sections in the order the state sets, documents numbered under them in the order filed, linked documents one level below, a copy in every place a document belongs, objections only under their application, sub-sections for Orders and Exhibits, Exhibits by exhibit number. **Downloading** (new §3, `CFL-10`–`CFL-12`): same format as on screen; sections and kinds of linked document can be left out for one download, with no renumbering; the pages generated on download are now §3.1. **Configuration by state** (new §4): two court settings and the starting format, without Vakalatnamas for now. `Q-1` and `Q-2` answered and removed; new `Q-6`.
- v4 — 2026-11-16; Index removed from the categories (§1), which are renumbered 1–15; it is a page generated on download (§2).
- v3 — 2026-11-16; new §2, the pages generated only when the case file is downloaded: the index, the cover page for the case file, and a cover page for each document or section; open questions move to §3.
- v2 — 2026-11-16; added `Q-5`: the cover pages of the case file and of each section or document are not yet covered.
- v1 — 2026-11-16; started afresh: the categories of documents that make up the case file, what each can be linked to (orders only to original filing documents, affidavits, applications, recorded statements, bail bonds, other documents and exhibits), and where a document can appear in more than one category (§1). The order of the categories and the format of the case file are not yet decided.
- v0 — 2026-11-04; placeholder, not written yet.
