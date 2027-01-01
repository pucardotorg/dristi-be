# Payment and Settlement Systems Act Cases

**Status:** v1.57 — 2027-01-01; no open questions; the filing-deadline holiday rule is an enhancement. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents adding the Payment and Settlement Systems Act case type

A complaint under Section 25 of the Payment and Settlement Systems Act, 2007 (PSS Act) is
filed the same way as a complaint under Section 138 of the Negotiable Instruments Act. Only
the instrument changes: a debit mandate and a failed debit take the place of the cheque
and the cheque return memo.

**How this document relates to [`efiling.md`](efiling.md).** Everything in `efiling.md`
applies to a PSS Act case, except the sections this document writes out. A section that
is exactly the same for a PSS Act case is listed in §1 and not repeated. A section with
any change is written out here in full, and for a PSS Act case this document's version is
the one that applies. A field that is the same as in `efiling.md` keeps its ID there
(`LDN-3`); a field that exists only for a PSS Act case has a new ID (`MND-1`, `DBT-1`, or
the section's prefix with `P`, such as `DCM-P1`).

---

# 1. Section map

| `efiling.md` section | For a PSS Act case |
| --- | --- |
| §1 Scope | As in `efiling.md` |
| §2 Entry context | Written out here, §2 |
| §3 Roles and permissions | As in `efiling.md` |
| §4 Case lifecycle | As in `efiling.md` |
| §5 Form structure | Written out here, §3 |
| §6 Litigant (Complainant) Details | As in `efiling.md`. The complainant type's default for a PSS Act case is set there (`LIT-2`) |
| §7 Advocate Details | As in `efiling.md` |
| §8 Accused Details | As in `efiling.md` |
| §9 Cheque and Return Memo | Replaced by Mandate and Failed Debit, §4 |
| §10 Legal Demand Notice | Written out here, §5 |
| §11 Jurisdiction & Limitation | Written out here, §6 |
| §12 ADR, Prayer, Other Details | As in `efiling.md`; the pre-populated texts for `PRY-2`, `PRY-3` and `PRY-4` are in §10 |
| §13 Witness Details | As in `efiling.md` |
| §14 Documents | Written out here, §7 |
| §14b Affidavit | As in `efiling.md`; the pre-populated text for `PRY-4` is in §10 |
| §15 Synopsis | Written out here, §8 |
| §16 Generated complaint PDF | Written out here, §9 |
| §17 Prefilled text templates | Templates 2 and 3 as in `efiling.md`; templates 1, 4 and 5 are in §10 |
| §18 Signing | As in `efiling.md` |
| §19 Payment | As in `efiling.md`, with the amount of the electronic funds transfer where §19.4 says cheque amounts; **[OWNER]** the fees for a PSS Act case are those for a Section 138 case in the same state ([`payment-logic.md`](payment-logic.md)) |
| §20 Pending tasks, notifications and events | As in `efiling.md` |

---

# 2. Entry context

`ASM-01` and `ASM-02`, and the role effects at entry, are as in `efiling.md` §2.

| ID | Requirement |
| --- | --- |
| `PSS-01` | When starting a filing, the filer chooses the case type: Section 138, Negotiable Instruments Act, or Section 25, Payment and Settlement Systems Act, 2007. |
| `PSS-02` | The case type's short title is **S-25, PSS Act** and its long title is **Section 25 of the Payment and Settlement Systems Act, 2007**. Wherever the product names the case type, a PSS Act case shows these: the short title on screens, the long title in documents. |
| `PSS-04` | **[OWNER]** The PSS Act case type is offered in Gujarat and Punjab & Haryana. It is not offered in Kerala. |

---

# 3. Form structure

The sections of the form, in order. Each is a screen.

| # | Section | Specified in |
| --- | --- | --- |
| 1 | Litigant (Complainant) Details | `efiling.md` §6 |
| 2 | Advocate Details | `efiling.md` §7 |
| 3 | Accused Details | `efiling.md` §8 |
| 4 | Mandate and Failed Debit | §4 |
| 5 | Legal Demand Notice | §5 |
| 6 | Jurisdiction & Limitation | §6 |
| 7 | ADR, Prayer, Other Details | `efiling.md` §12 |
| 8 | Witness Details | `efiling.md` §13 |
| 9 | Documents | §7 |
| 10 | Affidavit | `efiling.md` §14b |
| 11 | Synopsis, auto-generated and shown after the case moves to signing | §8 |

The rest of `efiling.md` §5 applies as written: the oath, gating (`FIL-01`, `FIL-02`,
`FIL-06`), the filer (`FIL-04`, `FIL-05`, `FIL-06`), terminology, mandatory by default,
the address composite, address order and autofill.

---

# 4. Mandate and Failed Debit — `MND`, `DBT`

## 4.1 Mandate

Asked once for the case.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| MND-1 | Type of mandate | Dropdown: NACH / e-NACH / ECS / UPI AutoPay / Standing instruction | — | — |
| MND-2 | UMRN (mandate reference number) | Text | Optional | Tooltip: As printed on the mandate and the return memo |
| MND-3 | Date of mandate | Date picker | Not in the future | — |
| MND-4 | Loan / agreement number | Text | Optional | Tooltip: Used to group cases on the same loan together |
| MND-5 | IFSC Code (accused's bank) | Text | Valid IFSC: 11 characters — four letters, then 0, then six letters or digits; stored in upper case | — |
| MND-6 | Bank Name | Text | — | Auto from IFSC |
| MND-7 | Bank Branch | Text | — | Auto from IFSC |
| MND-8 | Bank Account Number | Text | — | — |
| MND-9 | Is the mandate being filed with the complaint? | Radio Yes/No | — | — |
| MND-10 | Reason the mandate is not being filed | Text | — | Visible when `MND-9` is No |

*`MND-2` is optional because a mandate may have no UMRN, such as a paper standing
instruction. `MND-9` and `MND-10`
exist because some lenders file without the mandate; the reason is recorded for
scrutiny.*

## 4.2 Failed Debit

Repeats per failed debit.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| DBT-1 | Amount of the transfer | Number | Positive | Tooltip: The amount the debit was for, which can be an accumulated overdue rather than one instalment |
| DBT-2 | Date the debit was presented | Date picker | On or after the date of mandate (`MND-3`); not in the future | — |
| DBT-3 | Date of dishonour | Date picker | On or after the date the debit was presented (`DBT-2`); not in the future | As on the return memo |
| DBT-4 | Date the bank informed the complainant | Date picker | On or after the date of dishonour (`DBT-3`); not in the future | — |
| DBT-5 | Reason for return | Dropdown:<br>• Balance insufficient<br>• Exceeds arrangement<br>• Account closed, inoperative, dormant, blocked or frozen<br>• No such account<br>• Payment stopped (by the accused or by court order)<br>• Mandate cancelled or expired<br>• Account holder deceased<br>• Other | **Warning** if it is not "Balance insufficient" or "Exceeds arrangement" | — |
| DBT-6 | Transaction / sequence number | Text | Optional | — |

*`DBT-6` is kept for a future lookup of the transaction with NPCI.*

*Legal basis for `DBT-5`: Section 25(1) of the PSS Act applies only where the amount in
the account is insufficient to honour the transfer, or the transfer exceeds the amount
arranged to be paid. Any other reason is a warning and does not stop the filing, because
for cheques the Supreme Court has treated "account closed" and "payment stopped" as forms
of insufficiency (Laxmi Dyechem v State of Gujarat, (2012) 13 SCC 375). The other reasons
are taken from NPCI's NACH return reasons.*

---

# 5. Legal Demand Notice — `LDN`

Repeats per demand notice.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| LDN-1 | Nature of debt/liability | Dropdown, MDMS: the same values as [`efiling.md`](efiling.md) `LDN-1` | — | Tooltip: Purpose/underlying transaction for the electronic funds transfer |
| LDN-1a | Nature of debt/liability — other | Text | — | Visible only when `LDN-1` is Other liability |
| LDN-2 | Date of dispatch of demand notice | Date picker | Not in the future.<br>At least one failed debit's date of dishonour (`DBT-3`) must be **on or before** the dispatch date.<br>**Warning** if the dispatch date is **more than 30 days after the date the bank informed the complainant** (`DBT-4`) of every failed debit dishonoured on or before it: *"Demand notice not issued within 30 days of the complainant being informed of the dishonour by the bank."* The same check is shown to the court at cognizance ([cognizance cheat sheet](cognizance-cheat-sheet.md) §4) | — |
| LDN-3 | Mode of service | Dropdown, MDMS: the same values as [`efiling.md`](efiling.md) `LDN-3` | — | — |
| LDN-4 | Tracking number | Text | Optional | Tooltip: Used to track delivery |
| LDN-5 | Whether delivered? | Radio Yes/No | — | — |
| LDN-6 | Date of delivery | Date picker | On or after the date of dispatch (`LDN-2`); not in the future | Visible when `LDN-5` is Yes |
| LDN-7 | Date of Return | Date picker | On or after the date of dispatch (`LDN-2`); not in the future | Visible when `LDN-5` is No; Tooltip: Date on which the demand notice was returned to the delivery agency as undelivered |
| LDN-8 | Reason for non-delivery | Dropdown, MDMS: the same values as [`efiling.md`](efiling.md) `LDN-8` | — | Visible when `LDN-5` is No |
| LDN-9 | Has the accused replied to the demand notice? | Radio Yes/No | — | — |
| LDN-10 | Has the accused made full or part payment of the amount of the electronic funds transfer? | Dropdown: Part Payment / No Payment Made | — | — |
| LDN-11 | How much payment has already been made? | Number | — | Visible when `LDN-10` is Part Payment |

---

# 6. Jurisdiction & Limitation — `JUR`

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| JUR-2 | IFSC Code of the Payee's (Complainant's) Branch | Text | **[OWNER]** Valid IFSC: 11 characters — four letters, then 0, then six letters or digits; stored in upper case | — |
| JUR-3 | Bank Name | Text | — | Auto from IFSC |
| JUR-4 | Bank Branch | Text | — | Auto from IFSC |
| JUR-5 | Police Station of bank branch | Dropdown, MDMS: the same list as [`efiling.md`](efiling.md) `JUR-5` | — | — |
| JUR-6b | Is there any other electronic funds transfer dishonour complaint pending between the same parties? | Radio Yes/No | — | — |
| JUR-7 | Court | Text | — | Visible when `JUR-6b` is Yes; repeatable per case, **at least one case** |
| JUR-8 | Case Number | Text | — | Visible when `JUR-6b` is Yes; repeatable per case, **at least one case** |
| JUR-9 | Date of cause of action | Date picker | — | **Auto-calculated: date of service of the demand notice + 16 days, the day after the 15 days to pay run out; uneditable.** For example, a notice served on 25 Oct gives a cause of action of 10 Nov. The date of service is the date of delivery (`LDN-6`), or the date of return (`LDN-7`) when the notice was not delivered. **[OWNER]** When there is more than one demand notice, the earliest of their cause-of-action dates is used |
| JUR-10 | Date of complaint filing | Date picker | — | **Auto-filled: current date; uneditable** |
| JUR-11 | Duration of delay | Number | — | Visible if filed **more than one calendar month after the date of cause of action**; auto-calculated; uneditable. Counted from the date of cause of action in `JUR-9` |
| JUR-12 | Reason for praying condonation of delay | Textarea | — | Visible if delay exists |

The bank block (`JUR-2…5`) is asked **once for the case**, however many failed debits
there are.

*Legal basis for the bank block: Section 25(5) of the PSS Act applies Chapter XVII of the
Negotiable Instruments Act, and Section 142(2)(a) of that Act places jurisdiction where the
branch of the bank in which the payee maintains the account is situated. For a PSS Act
case that is the complainant's branch holding the account to be credited, which can be a
centralised collection account, so the accused's branch is never asked for. The Supreme
Court applied this to a Section 25 case in 2025 (7) TMI 1529 (SC).*

*Legal basis for `JUR-9` and `JUR-11`: Section 25(1)(c)–(d) of the PSS Act gives the
accused fifteen days from receiving the demand notice to pay. The day of service is not
counted, so the fifteen days end fifteen days after service and the cause of action arises
the next day, sixteen days after service. Section 142(1)(b) of the Negotiable Instruments
Act, applied by Section 25(5) of the PSS Act, requires the complaint within one month of
the cause of action, not counting the day it arises (Saketh India v India Securities,
(1999) 3 SCC 1); a later complaint can be taken up only for sufficient cause, which is
why it needs a Delay Condonation Application.*

A complaint filed late needs a Delay Condonation Application, which carries its fee ([`payment-logic.md`](payment-logic.md)) and the `REF-04` refiling rule ([`scrutiny-registration.md`](scrutiny-registration.md) §8).

---

# 7. Documents — `DCM`

| ID | Document | Mandatory | Instances / visibility |
| --- | --- | --- | --- |
| DCM-P1 | Debit mandate (NACH / ECS form, e-mandate report, standing instruction) | Yes | Visible when `MND-9` is Yes |
| DCM-P2 | Return memo | Yes | = number of failed debits; Tooltip: The bank's or payment aggregator's memo with the return reason |
| DCM-3 | Legal Demand Notice | Yes | = number of demand notices |
| DCM-4 | Proof of dispatch of demand notice | Yes | = number of demand notices |
| DCM-5 | Proof of delivery of demand notice (AD Card or Tracking Report) | **Yes** | = number of demand notices; Tooltip: Includes documents showing delivery was attempted but unsuccessful |
| DCM-6 | Reply to the demand notice | No | = number of demand notices; visible when a reply was received |
| DCM-7 | Proof of debt / liability | No | Always |
| DCM-P4 | Loan account statement | No | Always |
| DCM-P5 | Loan agreement or sanction letter | No | Always |
| DCM-8 | Proof of reasons for delay | No | Visible when there is delay |
| DCM-9 | ID Card — Complainant | Yes | = number of complainants |
| DCM-10 | ID Card — PoA holder | Yes | = number of PoAs |
| DCM-11 | Power of Attorney Authorisation | Yes | = number of PoAs |
| DCM-P3 | Authority of the representative | Yes | = number of Institution complainants; Tooltip: Board resolution, power of attorney or letter of authority |
| DCM-12 | Vakalatnama | Yes | = number of complainants who are not a party-in-person; none when every complainant is |
| DCM-13 | Other documents | No | As many as the user adds |

*`DCM-P4` shows the instalments paid and bounced, which proves the debt and that the
accused knew of the debit. `DCM-P5` proves the transfer was for a debt.*

The rules after the documents table in `efiling.md` §14 apply as written: the natively
digital column, Aadhaar handling and ID card visibility.

---

# 8. Synopsis — `SYN`

`[DERIVED]` Auto-generated; shown after the case moves to signing; cover page of the
complaint PDF.

| ID | Section | Field | Logic |
| --- | --- | --- | --- |
| SYN-1/2 | Parties | Complainant Name (`LIT-4` / `LIT-18`) · Accused Name (`ACC-2` / `ACC-5`) | repeat per party |
| SYN-P14 | — | Persons Vicariously liable for the Institution: Name (`ACC-14`) · Designation (`ACC-15`) | Only for an Institution accused; per person responsible, under their institution |
| SYN-P13 | — | Authorised Representative Name (`LIT-23`) | per Institution complainant |
| SYN-3 | — | Complainant's Advocate Name (`ADV-4`) | all advocate names |
| SYN-P1…7 | Mandate Details | Type of mandate (`MND-1`) · UMRN (`MND-2`) · Date of mandate (`MND-3`) · Loan / agreement number (`MND-4`) · Bank Name (`MND-6`) · Bank Branch (`MND-7`) · Bank Account Number (`MND-8`) | once |
| SYN-P8…12 | Dishonour | Amount (`DBT-1`) · Date presented (`DBT-2`) · Date of dishonour (`DBT-3`) · Date the bank informed the complainant (`DBT-4`) · Reason for return (`DBT-5`) | repeat per failed debit |
| SYN-14…21 | Demand Notice | Dispatch date (`LDN-2`) · Mode of service (`LDN-3`) · Tracking number (`LDN-4`) · Delivered? (`LDN-5`) · Delivery date (`LDN-6`, Y) · Accused replied? (`LDN-9`, delivered) · Return date (`LDN-7`, N) · Non-delivery reason (`LDN-8`, N) | repeat per demand notice |
| SYN-22…25 | Cause of Action | Cause-of-action date (`JUR-9`) · Jurisdiction: the complainant's branch where the amount was to be credited (`JUR-4`) · Other complaint pending? (`JUR-6b`) · Court and Case Number (`JUR-7`, `JUR-8`; if Yes, per case) | — |
| SYN-26 | — | Prayer / Relief sought | prints the **Final Relief** field (`PRY-3`) |

`[OWNER]` The synopsis does not show the date written on the demand notice, or whether
interim compensation under Section 143A is sought.

*The e-filing form collects neither.*

---

# 9. Generated complaint PDF — `DOC`

`efiling.md` §16.1–§16.3 and §16.5–§16.7 apply as written. The title of proceeding on the
cover (`DOC-03`) prints the case type's long title (`PSS-02`). §16.4 and §16.8 are written
out below, and §9.3 is the filled sample for a PSS Act case.

## 9.1 The document, in print order — `DOC-06`

| Print order | Printed heading | Fields | Repeats | Print notes |
| --- | --- | --- | --- | --- |
| — | *cover* | `efiling.md` §16.5 | once | Centred, stacked, first page |
| — | **Synopsis** | §8, `SYN-*` | per its own logic | A curated subset, not "all fields". Blocks: Parties · Mandate details · Dishonour · Demand Notice · Cause of Action · Prayer/ Relief sought. A block that repeats carries the record in its heading (`Dishonour - Failed Debit 2`, `Demand Notice 1`). The prayer row prints the **Final Relief** field (`PRY-3`) in full, as the user left it; do not condense it |
| 1. | **Party details** | | | |
| 1.1. | Complainant | `efiling.md` §6, `LIT-*` | per complainant | Individual and Institution branches print their own fields. A PoA holder prints as a block beneath its complainant (`POA for Complainant N`); an institution's authorised representative likewise (`Authorized Representative for Complainant N`). The party-in-person affidavit (`LIT-27`) prints here, at its position in the field order |
| 1.2. | Advocate (Complainant) | `efiling.md` §7, `ADV-2…4` | per advocate card | Advocates representing the same complainants share one card. `ADV-2` "Advocate for" is **the card's heading**, not a row in it — `Advocate for Complainant 1, Complainant 2`. The card then prints `Full Name` (`ADV-4`) and `Bar Registration` (`ADV-3`) in that order — **the reverse of the field order** — with the names stacked in one column and the numbers in the next, row for row. Section omitted when every complainant is party-in-person |
| 1.3. | Accused | `efiling.md` §8, `ACC-*` | per accused | Individual and Institution branches. Police Station (`ACC-13`) is per address and prints beneath its address. An institution's persons responsible (`ACC-14…23`) print under the heading `Persons Vicariously liable for the Institution`, one block per person (`Person 1`, `Person 2`) carrying **all** their fields. Each person responsible prints once, in this block |
| 2. | **Case details** | | | |
| 2.1. | Mandate and failed debit details | §4, `MND-1…10`, `DBT-1…6` | mandate once, then per failed debit | The mandate's fields under `Mandate`, then each failed debit's fields under `Failed Debit N` |
| 2.2. | Demand notice details | §5, `LDN-1…11` | per demand notice | Each notice under `Demand Notice N` |
| 2.3. | Jurisdiction and limitation | §6, `JUR-2…12` | bank block once for the case | The bank fields (`JUR-2…5`) print under `Payee (Complainant) Bank Details`. Other pending complaints (`JUR-7`, `JUR-8`) print as a columnar list |
| 2.4. | ADR, prayer and other details | `efiling.md` §12, `PRY-1…3`, `PRY-5` | once | Interim Relief and Final Relief print full width, as the user left them |
| 3. | **Evidence** | | | |
| 3.1. | List of witnesses | `efiling.md` §13, `WIT-*` | per witness | Whole section omitted when there are no witnesses |
| 3.2. | List of documents | §7, `DCM-*` | one line per uploaded document | Columnar: `S. No.` · `Document Name` · `Natively Digital` (only when `nativelyDigitalColumn` is on, `efiling.md` §14). One line per document actually uploaded, in Documents-screen order; a repeated document carries its record's number (`Return memo — Failed Debit 2`); an optional document not uploaded does not appear |
| 4. | **Affidavit** | `efiling.md` §12, `PRY-4` | once | Full width, as the user left it. Signature block follows (`efiling.md` §16.6) |
| — | *appended documents* | `efiling.md` §16.7 | | |

## 9.2 Where the printed document differs from the flow

Every Case details screen prints as exactly **one** section, in the screen's own field
order (§4→2.1, §5→2.2, §6→2.3, `efiling.md` §12→2.4). The structural exceptions are as in
`efiling.md` §16.8: Documents feeds both print §3.2 and the appended files; the Synopsis
is the first page; the party-in-person affidavit prints in §1.1 and the case's affidavit
in §4. The oath does not appear in the printed complaint.

**Fields that do not print as their own row.**

| Field | How it prints |
| --- | --- |
| `ACC-13` Police Station | Inside its address's cell, beneath the address (`efiling.md` §16.2) |
| `ADV-2` Advocate for | Becomes the **card's heading**, not a row |
| `ADV-4` / `ADV-3` | The card prints `Full Name` before `Bar Registration` |
| `ACC-14…23` persons responsible | One block per person under a group heading, with every field. Each person prints once, in this block |
| `LIT-9` / `LIT-16` current address | When the answer above is `Yes`, nothing prints |

**Printed, but not a form field at all.**

| Printed | Source |
| --- | --- |
| Court heading | the state's court heading (`efiling.md` §16.5) |
| Case title | composed from the party names, with `+N others` (`efiling.md` §16.5) |
| Case number | the case's active number (`efiling.md` §16.5) |
| `Complaint under Section 25 of the Payment and Settlement Systems Act, 2007` | the case type's long title (`PSS-02`) |
| Synopsis jurisdiction line — "[branch] - complainant's bank branch" | composed from `JUR-4` |
| `Duration of delay` | computed from the cause-of-action and filing dates (`JUR-11`) |
| Repeat numbering — `Failed Debit 2`, `Accused 1`, `Address 2`, `S. No.` | the generator's own counters |
| `Natively Digital` | the per-document attribute under the `nativelyDigitalColumn` config (`efiling.md` §14) |
| Signature names and roles | derived from the parties, their PoA holders and representatives, and their advocates (`efiling.md` §16.6) |
| `Documents uploaded by the Complainant.` | fixed string on its own page (`efiling.md` §16.7) |

**Collected, never printed.** Only the missing-contacts declaration (`efiling.md` §8).

## 9.3 The filled sample

[`complaint-pdf-worked-example.pdf`](payment-settlement-systems-act-reference/complaint-pdf-worked-example.pdf)
is the complaint as it comes out for one invented PSS Act case: an NBFC complainant with an
authorised representative, one advocate, a borrower and a co-borrower as the accused, an
e-NACH mandate with two failed debits, one demand notice that was delivered, a complaint
filed within limitation, and no witnesses. It is produced from §9.1, §9.2 and `efiling.md`
§16.1–§16.3 and §16.5–§16.7, so where it disagrees with them they win and the sample is
regenerated (`build_sample.py` in the same folder). It shows one case, so a field's absence
from it means nothing. Every name, number, amount and date in it is invented.

---

# 10. Prefilled text templates

All prefilled rich-text fields are **editable; the blanks (`___`) are for the user to
fill.** Templates 2 (party-in-person affidavit) and 3 (missing contact details) are as in
`efiling.md` §17. Each text below is the starting text of that field's template for this
case type ([`templates.md`](templates.md) §5.1).

**1. Affidavit** (→ `PRY-4`):

> I am the complainant / authorised representative of the complainant in the above case
> and am fully acquainted with the facts and circumstances of the case. I am competent
> and authorised to swear to this affidavit. The accused initiated the above electronic
> funds transfer, through a mandate given to their bank, in discharge of a legally
> enforceable debt or liability. The transfer was initiated in accordance with the
> procedural guidelines of the system provider and was returned unpaid because the amount
> in the accused's account was insufficient, or exceeded the amount arranged to be paid.
> A demand notice was issued to the accused within thirty days of the complainant
> receiving information of the dishonour from the bank, and the accused failed to pay
> within fifteen days of its receipt. All other requirements under Section 25 of the
> Payment and Settlement Systems Act, 2007 have been complied with.
>
> I confirm that the demand notice was served on the last known correct address of the
> accused(s).
>
> In accordance with Section 225 of the Bharatiya Nagarik Suraksha Sanhita, 2023, I
> confirm that there is sufficient ground for proceeding against the accused.
>
> In accordance with Section 223 and other relevant provisions of the Bharatiya Nagarik
> Suraksha Sanhita, 2023, I confirm that the contents of this complaint are true and
> correct to the best of my knowledge, belief and information.
>
> The physical or electronic records of the documents etc. produced by me with this
> complaint are in my lawful and proper custody and possession. It is therefore humbly
> prayed that this Hon'ble Court may be pleased to take cognizance of the offence
> committed by the accused, and issue process to the accused.

**4. Interim Relief** (→ `PRY-2`):

> It is, therefore, most respectfully prayed that this Hon'ble Court may be pleased to:
> Direct the Accused to pay interim compensation to the Complainant under Section 143A
> of the Negotiable Instruments Act, 1881, read with Section 25(5) of the Payment and
> Settlement Systems Act, 2007, during the pendency of the trial, of a sum not exceeding
> 20% of the amount of the electronic funds transfer i.e. Rs. ______________, within 60
> days of the order or such further period not exceeding 30 days as this Hon'ble Court
> may allow for sufficient cause shown.

**5. Final Relief** (→ `PRY-3`):

> It is most respectfully prayed that this Hon'ble Court may be pleased to:
> (a) Take cognizance of the offence committed by the Accused under Section 25 of the
> Payment and Settlement Systems Act, 2007;
> (b) Issue process/summons against the Accused;
> (c) Upon trial, convict and sentence the Accused under Section 25(1) of the said Act to
> imprisonment which may extend to two years, or with fine which may extend to twice the
> amount of the electronic funds transfer, or with both;
> (d) Direct the Accused to pay compensation under Section 395 of the Bharatiya Nagarik
> Suraksha Sanhita, 2023, equal to the amount of the transfer with interest at ___% per
> annum from the date of dishonour;
> (e) Grant such other relief as this Hon'ble Court deems fit.

---

# 11. Open questions — `Q`

None open.

# 12. Enhancements

- **The filing deadline when its last day is a court holiday.** In a later version, when
  the last day of the one month to file (`JUR-11`) is a court holiday, the deadline moves
  to the next day the court is open, and a complaint filed on that day is not late
  (Section 4 of the Limitation Act, applied by the courts to complaints under Section 142
  of the Negotiable Instruments Act). A court holiday is a Sunday, a Saturday when the
  registry is closed, a public holiday or a holiday of that court. Holidays before the
  last day do not extend the deadline.

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`payment-settlement-systems-act` there appears here automatically. A downloaded copy of
this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Payment and Settlement Systems Act Cases
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("payment-settlement-systems-act")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=payment-settlement-systems-act -->

*No rows tagged `payment-settlement-systems-act` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Payment and Settlement Systems Act Cases
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("payment-settlement-systems-act")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=payment-settlement-systems-act -->

*Copy of the rows tagged `payment-settlement-systems-act` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Task name | Due | Created when | Closed when | Users | Category | Link to workflow | Visibility | Action label |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sign case file for {case name} | +0 days | The user filing the case selects the e-sign mode of signing. | (1) The user completes the signature. (2) The user's signature is no longer needed (if there were an advocate and another advocate signed for the litigant they represent). (3) The case file is moved back to the draft stage. | Specific user whose signature is needed | Sign | Opens the case file signing page. For a complainant in a state that requires the oath, the same page asks them to record it (`OTH-3`). | Same side of case | Sign |
| Complete payment for {case name} | +0 days | All signatures for the case file are completed. | The payment is completed. | All the users on the complainant side | Pay | Opens the payment modal | Same side of case | Pay |
| Record oath for {case name} | +0 days | The filer uploads a physically signed copy of the case file, in a state that requires the oath (`OTH-2`). One task for each complainant, PoA holder or Institution's authorised representative whose oath is due (`OTH-3`). | The person records their oath. The case file is moved back to the draft stage. | Specific user whose oath is due | Sign | Opens the case file signing page at the oath step (`OTH-3`). | Same side of case | Record oath |

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Payment and Settlement Systems Act Cases
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("payment-settlement-systems-act")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=payment-settlement-systems-act -->

*Copy of the rows tagged `payment-settlement-systems-act` in the master Notifications table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Trigger | Recipients | Content | Live | Channels | States |
| --- | --- | --- | --- | --- | --- |
| User opts for Aadhaar signing for the case file | All users required to sign the case file | `Case file {#casenumber} is pending your signature. Log in at {#link} to sign. - {#courtsignature}` | Yes | Email, SMS | P&H, Gujarat |
| User opts for "Upload signed copy of the case file" and triggers verification OTP | Complainant, POA holder or Institution's authorised representative whose mobile number is being verified | `Use OTP {#otp} to verify your mobile number and complete case filing for {#casenumber}. Log in at {#link} to view the case file - {#courtsignature}` | Yes | SMS, Email | P&H, Gujarat |
| User opts for Aadhaar signing for the case file, in a state that requires the oath | Each complainant (or Institution's authorised representative) who must record the oath | `Case file is pending your oath and signature. Login or use link {#link} to record your oath and sign. Keep a camera ready. - {#courtsignature}` | Yes | SMS, Email | Gujarat |
| User opts for "Upload signed copy of the case file" and triggers verification OTP, in a state that requires the oath | Complainant, POA holder or Institution's authorised representative whose mobile number is being verified and who must record the oath | `Share OTP {#otp} with the person filing case {#casenumber} to verify your number. Record your oath at {#link}. Keep a camera ready. - {#courtsignature}` | Yes | SMS | Gujarat |
| All signatures and oaths are in, and the case moves to Pending Payment | All users on the complainant side | `Payment for case {#casenumber} is pending. The case will be filed only after payment. Log in at {#link} to pay. - {#courtsignature}` | Yes | SMS, Email | P&H, Gujarat |
| Case is filed (payment completed; the case goes to scrutiny) | All users on the complainant side | `Case {#casenumber} has been filed and is pending scrutiny. - {#courtsignature}` | No | In-app | P&H, Gujarat |

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — Payment and Settlement Systems Act Cases
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("payment-settlement-systems-act")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=payment-settlement-systems-act -->

*Copy of the rows tagged `payment-settlement-systems-act` in the master Events/Case Updates table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Category | Event | Link to | Associated entity | Details |
| --- | --- | --- | --- | --- |
| Filing | Case Filed | N/A | Case | This occurs once everyone has signed and payment is made |

<!-- master-table-copy:end -->

## Change log

- v1.57 — 2027-01-01; Linked records: under each live view, a copy of the master table's rows tagged `payment-settlement-systems-act`, for readers on GitHub who cannot open the PUCAR Dashboard. No requirement changed.
- v1.56 — 2026-12-31; `Q-10` closed: the synopsis (§8) does not show the date written on the demand notice or whether interim compensation under Section 143A is sought, since the form collects neither; new §12 Enhancements: the filing deadline (`JUR-11`) moving to the next day the court is open when its last day is a court holiday.
- v1.55 — 2026-12-24; `LDN-2` (§5) says the same 30-day check is shown to the court at cognizance, with a link to the cognizance cheat sheet. No rule changed.
- v1.54 — 2026-12-17; §10: each prefilled text is the starting text of that field's template for this case type ([`templates.md`](templates.md) §5.1).
- v1.53 — 2026-12-12; version history moved from the Status line to this change log, word for word. No requirement changed.
- v1.52 — 2026-12-04; `Q-11` closed: the cause of action (`JUR-9`) stays the date of service + 16 days.
- v1.51 — 2026-12-04; cover page variables: the case number is the case's active number (`efiling.md` §16.5).
- v1.50 — 2026-12-03; nature of debt (`LDN-1`), mode of service (`LDN-3`), reason for non-delivery (`LDN-8`) and the police station (`JUR-5`) take the same values as in e-filing; `LDN-1a` shows when `LDN-1` is Other liability.
- v1.49 — 2026-12-01; **jurisdiction is the complainant's branch that holds the account to be credited**, as in §6 (`Q-3` removed); **the reasons for return of a failed debit are listed in `DBT-5`** (`Q-5` removed); the legal basis for `DBT-5` (§4.2) and for the bank block (§6) is given under their tables; **the date of cause of action is the date of service + 16 days**, the day after the 15 days to pay run out (`JUR-9`; it was service + 15); the one-month filing deadline (`JUR-11`) applies to a PSS Act case (`Q-8` removed); the legal basis for both is under the §6 table; **the synopsis shows each Institution complainant's authorised representative** (`SYN-P13`, §8); **the synopsis shows an institution accused's persons responsible under it**, with name and designation (`SYN-P14`, §8), as the complaint PDF does (§9.1 row 1.3); `Q-10` narrowed to the notice date and the Interim Relief prayer; new open question `Q-11`: the date of cause of action in `JUR-9` is to be confirmed.
- v1.48 — 2026-12-01; the complaint cover's first line is the **court heading**, as in `efiling.md` §16.5 ("Printed, but not a form field at all").
- v1.47 — 2026-11-28; **Section 138 cases do not ask for the representative's authority document**; it stays in the PSS flow only (`DCM-P3`; `Q-9` removed).
- v1.46 — 2026-11-28; **the fees for a PSS Act case are those for a Section 138 case in the same state** (§1, §19 row; `Q-4` removed); the representative's authority is collected only as a document (`DCM-P3`; `Q-6` removed); `Q-8` reworded.
- v1.45 — 2026-11-28; **the PSS Act case type is offered in Gujarat and Punjab & Haryana**, not in Kerala (`PSS-04`, new; `Q-1` removed); `Q-9` reworded; `Q-10` is blocking.
- v1.44 — 2026-11-28; the print-order table (§9.1) is written out in full, with every row's print notes in this document: the party rows no longer point to `efiling.md` §16.4, and notes that only restated the general print rule are removed; no change to what prints. Each person responsible prints once, in the block under their institution (§9.1 row 1.3, §9.2), as in `efiling.md`.
- v1.43 — 2026-11-28; **a filled sample of a PSS Act complaint** (§9.3, new), replacing the pointer to the §138 sample; the bank block in the jurisdiction section prints as `Payee (Complainant) Bank Details`, matching `JUR-2` (§9.1).
- v1.42 — 2026-11-23; new open question `Q-10`: the synopsis (§8) still needs review.
- v1.41 — 2026-11-23; the synopsis (§8) no longer has `SYN-13`: the complainant's branch shows once, as the jurisdiction under Cause of Action.
- v1.40 — 2026-11-23; every synopsis field (§8) names the form field it comes from.
- v1.39 — 2026-11-23; the documents section (§7) no longer lists the ID card's name among the e-filing rules it carries over.
- v1.38 — 2026-11-23; `DCM-P3`: the kinds of authority are its tooltip, and its count is no longer marked `[DERIVED]`.
- v1.37 — 2026-11-23; documents (§7) reordered: the loan documents (`DCM-P4`, `DCM-P5`) follow proof of debt, and the representative's authority (`DCM-P3`) follows the Power of Attorney Authorisation.
- v1.36 — 2026-11-23; new open question `Q-9`: whether Section 138 cases also need the representative's authority document (`DCM-P3`).
- v1.35 — 2026-11-23; what a return memo is (`DCM-P2`) is now its tooltip.
- v1.34 — 2026-11-23; `DCM-P1` says only when it is visible; one instance is the default.
- v1.33 — 2026-11-23; **ADR, Prayer, Other Details and the Affidavit screen are as in e-filing**, apart from their pre-populated texts (§10): the written-out sections are removed and the section map (§1) and form structure (§3) point to `efiling.md`. Sections renumbered: Documents §7, Synopsis §8, Generated complaint PDF §9, Prefilled text templates §10, Open questions §11.
- v1.32 — 2026-11-23; the delay paragraph under §6 no longer repeats the one-month rule in `JUR-11`; it says a late complaint needs a Delay Condonation Application, with links to its fee and refiling rule.
- v1.31 — 2026-11-23; new open question `Q-8`: the one-month deadline for filing the complaint, kept as for Section 138, to be confirmed for a PSS Act case.
- v1.30 — 2026-11-23; the note on why the earliest cause-of-action date is used is removed from §6.
- v1.29 — 2026-11-23; `JUR-11` says "one calendar month".
- v1.28 — 2026-11-23; `JUR-9` names the demand notice fields it is calculated from (`LDN-6`, `LDN-7`).
- v1.27 — 2026-11-23; `JUR-9` and `JUR-11` say they are auto-calculated, `JUR-10` that it is auto-filled.
- v1.26 — 2026-11-23; **when another complaint is pending between the same parties, at least one must be listed, with its court and case number** (`JUR-7`, `JUR-8`, §6), as in e-filing.
- v1.25 — 2026-11-23; `JUR-2` is labelled "IFSC Code of the Payee's (Complainant's) Branch".
- v1.24 — 2026-11-23; **a demand notice is not tied to an accused**: `Q-2` removed, with its note in §5.
- v1.23 — 2026-11-23; `LDN-8` no longer says it is mandatory when shown, since every visible field is mandatory unless marked optional; `LDN-7`'s tooltip is the full sentence.
- v1.22 — 2026-11-23; the `[OWNER]` marks are removed from the validation of `LDN-6` and `LDN-7`.
- v1.21 — 2026-11-23; a warning is called a warning (`DBT-5`, `LDN-2`); no rule changed.
- v1.20 — 2026-11-23; **a demand notice can be dispatched on the day of dishonour** (`LDN-2`): at least one failed debit's date of dishonour must be on or before the dispatch date, and the 30-day warning looks at every failed debit dishonoured on or before it.
- v1.19 — 2026-11-23; `LDN-2`'s validation puts each rule on its own line; no rule changed.
- v1.18 — 2026-11-23; tooltip text starts with a capital letter; a field shown in every case has "—" as its logic instead of "Always visible" (`LDN-1`, `LDN-9`, `LDN-10`, `JUR-2`, `JUR-5`, `JUR-6b`).
- v1.17 — 2026-11-23; `DBT-4` has no logic text; the 30-day check that uses it is `LDN-2` (§5).
- v1.16 — 2026-11-23; **the debit can be presented on the date of mandate** (`DBT-2`: on or after `MND-3`).
- v1.15 — 2026-11-23; date comparisons are written in words, with the field they compare against named (`DBT-2`, `DBT-3`, `DBT-4`, `LDN-6`, `LDN-7`); no rule changed.
- v1.14 — 2026-11-23; the `[OWNER]` and `[DERIVED]` marks are removed from the validation of `MND-1`…`MND-10` and `DBT-1`…`DBT-4` (§4).
- v1.13 — 2026-11-23; conditional fields say when they are visible: `LDN-6`, `LDN-7`, `LDN-8`, `LDN-11` (§5), `JUR-7`, `JUR-8` (§6).
- v1.12 — 2026-11-23; **the loan / agreement number is optional** (`MND-4`), with a tooltip saying it is used to group cases on the same loan; `Q-7` removed.
- v1.11 — 2026-11-23; `MND-10` says it is visible when `MND-9` is No.
- v1.10 — 2026-11-23; `MND-5` and `JUR-2` no longer describe the IFSC lookup; the bank name and branch fields already say they are filled from the IFSC.
- v1.9 — 2026-11-23; **an IFSC must be valid**: 11 characters — four letters, then 0, then six letters or digits — stored in upper case (`MND-5`, `JUR-2`).
- v1.8 — 2026-11-23; new open question `Q-7`: whether the loan / agreement number (`MND-4`) is mandatory.
- v1.7 — 2026-11-23; **no date of a past event can be in the future**: `MND-3`, `DBT-2`, `DBT-3`, `DBT-4` (§4), `LDN-2`, `LDN-6`, `LDN-7` (§5).
- v1.6 — 2026-11-23; the date of mandate is checked only on the date the debit was presented (`DBT-2`, after `MND-3`); `MND-3` has no validation of its own.
- v1.5 — 2026-11-23; `MND-2` and `DBT-1` carry tooltips; why `MND-2` is optional moves below the mandate table (§4.1); `MND-8` has no logic text.
- v1.4 — 2026-11-23; the form's sections (§3) are a table; no change to the sections or their order.
- v1.3 — 2026-11-23; **the short title is S-25, PSS Act** (`PSS-02`), following the pattern of S-138, NI Act; `PSS-02` now also says the product names the case type by these titles. `PSS-03` withdrawn (see [`dropped-ideas.md`](dropped-ideas.md)): every section that mentions a cheque is written out here, and the §19 row of the section map (§1) now names the one remaining place.
- v1.2 — 2026-11-23; `PSS-02` no longer says what the short title is not.
- v1.1 — 2026-11-23; **with more than one demand notice, the date of cause of action is the earliest of their cause-of-action dates** (`JUR-9`, §6); `JUR-11` now counts the delay from that date, and the `[DERIVED]` mark on the rule is removed.
- v1 — 2026-11-18; first version: e-filing of a complaint under Section 25 of the Payment and Settlement Systems Act, 2007, written over [`efiling.md`](efiling.md). New: case type at entry (§2), Mandate and Failed Debit (§4, `MND`, `DBT`); Legal Demand Notice, Jurisdiction & Limitation, ADR and Prayer, Documents, Affidavit, Synopsis and the complaint PDF written out for this case type (§5–§11).
- v0 — 2026-11-05; placeholder, not written yet.
