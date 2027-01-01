# Payment and Settlement Systems Act Cases — Consolidated PRD

One standalone document for building the PSS Act case type. Assembled from:

- [`payment-settlement-systems-act.md`](https://github.com/pucardotorg/dristi-be/blob/b3f536f7ac3956a02a67777f3e1ab1ba0c3153e1/PRDs/payment-settlement-systems-act.md) **v1.56** (2026-12-31), and
- [`efiling.md`](https://github.com/pucardotorg/dristi-be/blob/b3f536f7ac3956a02a67777f3e1ab1ba0c3153e1/PRDs/efiling.md) **v50.67** (2026-12-31), the Section 138 e-filing PRD it builds on.

A complaint under Section 25 of the Payment and Settlement Systems Act, 2007 (PSS Act) is filed the same way as a complaint under Section 138 of the Negotiable Instruments Act. Only the instrument changes: a debit mandate and a failed debit take the place of the cheque and the cheque return memo.

## Sources and precedence

Marks: `[GAP]` not specified, blocks the item · `[CURRENT]` today's behaviour, not automatically a requirement · `[PROTO]` prototype-only, an interaction reference · `[OWNER]` owner decision.

Requirement IDs (`ROLE/LIFE/FIL/SIG/PAY/DOC/OTH/PSS-*`) and field IDs (`LIT ADV ACC MND DBT LDN JUR PRY WIT DCM SYN`) are for tickets, commits and test names. `SCR-*` and `REF-*` are in [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md).

## 1. Scope

From first draft until the case is paid and enters Scrutiny: data entry (field-level), signing, payment, the generated complaint PDF, interaction patterns; and the filer's side of a correction cycle — re-signing and paying any increase — for a complaint under **Section 25 of the Payment and Settlement Systems Act, 2007**. Scrutiny, registration and what a send-back opens for editing are in [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md).

Out: post-registration stages; digital signing provider internals; payment-gateway integration itself. Signing methods, including batch signing, are in [`signing-methods.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/signing-methods.md).

## 2. Entry context

- `ASM-01` — the user is **already logged in** when the flow starts.
- `ASM-02` **\[OWNER\]** — a **profile switcher on the home screen** precedes the filing flow, so within the flow the user's role is predetermined: **advocate, clerk, or litigant**. A **PoA-holder** and a **party-in-person** can also file a case.

**Case type** (PSS Act):

| ID | Requirement |
| --- | --- |
| `PSS-01` | When starting a filing, the filer chooses the case type: Section 138, Negotiable Instruments Act, or Section 25, Payment and Settlement Systems Act, 2007. |
| `PSS-02` | The case type's short title is **S-25, PSS Act** and its long title is **Section 25 of the Payment and Settlement Systems Act, 2007**. Wherever the product names the case type, a PSS Act case shows these: the short title on screens, the long title in documents. |
| `PSS-04` | **\[OWNER\]** The PSS Act case type is offered in Gujarat and Punjab & Haryana. It is not offered in Kerala. |

Role effects at entry:

| Role | Effect | Trace |
| --- | --- | --- |
| Advocate | PiP for the 1st complainant is **pre-set to No** (editable; an advocate-filed case normally has a represented complainant) | `LIT-1` |
| Advocate | The filing advocate **and their associated junior advocates** are auto-added to the Advocate section (juniors removable), count set accordingly | `FIL-05`, `ADV-1` |
| Clerk | **\[OWNER\]** the advocate(s) the clerk works for are **auto-added the same way** | `ADV-1` |
| Clerk | Cannot sign digitally (only rights difference; everything else allowed, incl. moving to signing and uploading a signed copy). **Enforce server-side** | `ROLE-08` |
| Litigant | **\[OWNER\]** the logged-in litigant **is Complainant 1**, pre-filled from their account | `FIL-04`, §6 |
| Any | The prefills above (PiP, advocates, Complainant 1) are **editable defaults** — nothing is enforced on the form. The one check is at the end: the filer must be **related to the case** before Preview | `FIL-06` |

## 3. Roles and permissions

Filing roles: Advocate · Clerk/Junior Advocate · Litigant · PoA-Holder · Party-in-Person. The court roles that act on a filed case (Scrutiny officer, Case registerer) are in [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md) §2.

**Scope predicates** — a user can view/edit a draft when (regardless of who created it, `ROLE-06`):

| ID | Role | Condition |
| --- | --- | --- |
| `ROLE-01` | Advocate | added as an advocate on the case |
| `ROLE-02` | Clerk / Jr. Advocate | an advocate **they work for** is added on the case |
| `ROLE-03/05` | Litigant / PiP | added as a complainant on the case |
| `ROLE-04` | PoA-Holder | added as a complainant's PoA-holder on the case |

Permission matrix (`ROLE-07` — additionally gated by the predicates and case state):

| Action | Advocate | Clerk | Litigant | PoA | PiP |
| --- | --- | --- | --- | --- | --- |
| Create / view / edit drafts | ✓ | ✓ | ✓ | ✓ | ✓ |
| Delete draft | ✓ ² | ✓ ² | ✓ ² | ✓ ² | ✓ ² |
| Add advocates to case | ✓ | ✓ | ✓ | ✓ | ✓ ¹ |
| Move to signing | ✓ | ✓ | ✓ | ✓ | ✓ |
| Sign digitally | ✓ | **✗** | ✓ | ✓ | ✓ |
| Upload signed document | ✓ | ✓ | ✓ | ✓ | ✓ |
| Record oath ³ | ✗ | ✗ | ✓ | ✓ | ✓ |
| Make payment / correct errors | ✓ | ✓ | ✓ | ✓ | ✓ |

¹ A PiP may add advocates **for other complainants only**.

² **Creator only (preferred)** — unlike other draft actions (which use the scope predicate), delete is ideally restricted to the user who created the draft. If that adds significant complexity, v1 may use the normal scope predicate instead and tighten later. See `LIFE-14`.

³ At signing, only where the state requires an oath (`OTH-2`). Taken by whoever signs for the complainant — the complainant, their PoA holder, or an Institution's authorised representative (`OTH-3`).

**\[OWNER\]** The clerk↔advocate mapping **exists elsewhere in the system** — consume it, don't build it. **When someone is removed from a case, they lose access to it.**

## 4. Case lifecycle

| Initial stage | Action | New stage |
| --- | --- | --- |
| — | Create Draft | Draft |
| Draft | Save Draft | Draft |
| Draft | Delete Draft | *(deleted)* |
| Draft | Proceed to Sign | Pending Signature |
| Pending Signature | Delete Draft | *(deleted)* |
| Pending Signature | Sign digitally | Pending Signature / Pending Payment *(all signatures and oaths in)* |
| Pending Signature | Upload Signed Document (`SIG-05`) | Pending Signature / Pending Payment *(all signatures and oaths in)* |
| Pending Signature | Record oath (`OTH-3`) | Pending Signature / Pending Payment *(all signatures and oaths in)* |
| Pending Payment | Delete Draft | *(deleted)* |
| Pending Payment | Pay | Scrutiny |
| Pending Correction | Save Draft | Pending Correction |
| Pending Correction | Proceed to Sign — once every flag is answered ([`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md) `SCR-18`) | Pending Signature |
| Pending Signature *(after a send-back)* | Sign digitally / Upload Signed Document / Record oath | Pending Signature / Scrutiny *(all signatures and oaths in, fee not increased)* / Pending Payment *(all signatures and oaths in, fee increased)*, per `LIFE-12` |

- What happens at Scrutiny and Registration, and how a case is sent back to Pending Correction, is in [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md) §3.
- `LIFE-12` **\[OWNER\]** — on resubmission the amount is recalculated: **increased → payment step, extra amount collected before Scrutiny; not increased → payment step skipped**. No automatic refund when lower; the system later auto-generates a **refund note** the filer uses to claim the refund.
- `LIFE-13` — corrections require re-signing. **\[OWNER\]** any edit to the case **invalidates all signatures**. The signing step is the same as at filing (`SIG-07`, §18).
- `LIFE-14` **\[OWNER\]** — **Delete Draft.** A draft can be deleted, subject to:
  - **Who:** only the user who **created** the draft — not every user with scope-predicate access. This is the one action where creator identity matters, not association. *However, this is a safety preference, not a hard requirement. If creator-only tracking adds significant complexity, v1 can allow deletion by anyone with edit access (the normal scope predicate) and restrict to creator-only in a later version.*
  - **When:** available in `Draft`, `Pending Signature` and `Pending Payment` — i.e. **up to the point that payment is made**. Once payment completes (case moves to `Scrutiny`), the draft cannot be deleted.
  - **Correction cycles:** a case in `Pending Correction` (sent back at scrutiny or registration) **cannot** be deleted — it has already been through payment and scrutiny.
  - Deletion is permanent. Confirm before executing.

## 5. Form structure

The sections of the form, in order. Each is a screen; repeatable sections carry "N" records.

| # | Section | Specified in |
| --- | --- | --- |
| 1 | Litigant (Complainant) Details — "Complainant N" | §6 |
| 2 | Advocate Details — "Advocate N" | §7 |
| 3 | Accused Details — "Accused N" | §8 |
| 4 | Mandate and Failed Debit — mandate once, then "Failed Debit N" | §9 |
| 5 | Legal Demand Notice — "Demand Notice N" | §10 |
| 6 | Jurisdiction & Limitation | §11 |
| 7 | ADR, Prayer, Other Details | §12 |
| 8 | Witness Details — "Witness N" | §13 |
| 9 | Documents | §14 |
| 10 | **Affidavit — its own screen** **\[OWNER\]** (content: `PRY-4`, §17 template 1; the PiP affidavit stays a field in Litigant, `LIT-27`) | §14b |
| 11 | Synopsis — auto-generated, shown after the case moves to signing | §15 |

**\[OWNER\]** The oath is not a form section: it is recorded during signing, in the states that require it (§18.2).

**Gating** **\[OWNER\]**: **Advocate Details is hard-gated** — locked until Complainant Details is complete (`FIL-01`, option A). "Complete" = every mandatory field of every complainant record passes validation. `FIL-02` — Delay Condonation (in §11) requires Legal Demand Notice completed first. **\[OWNER\]** — **Preview / the complaint PDF is accessible only after all mandatory fields are filled, validations pass, and the filer is related to the case** (`FIL-06`, §16).

**The filer** **\[OWNER\]** — the system already knows who is filing, so the form starts with them on it:

| ID | Requirement |
| --- | --- |
| `FIL-04` | **A litigant filing** is pre-filled as **Complainant 1**: Individual, with their full name (`LIT-4`), phone number (`LIT-3`) and email (`LIT-6`, where their account holds one) taken from their account. The filer completes the rest of the record. The pre-filled values can be edited; the record stays linked to the filer's account unless the record itself is removed. |
| `FIL-05` | **An advocate filing** is pre-added as **Advocate 1** in the Advocate section, with their associated junior advocates (`ADV-1`). A clerk filing has the advocates they work for pre-added the same way. These are prefills, removable; the only check is `FIL-06`. |
| `FIL-06` | **One check, at the end:** before Preview and the complaint PDF open, the filer must be **related to the case** — added as a complainant or party-in-person (`ROLE-03/05`), as a complainant's PoA holder (`ROLE-04`), as an advocate on the case (`ROLE-01`), or as a clerk of an advocate on the case (`ROLE-02`). If they are not, the check says so and names how to fix it: add themselves back in the section they were removed from, or — for a clerk — add an advocate they work for. Enforced server-side. It is not checked section by section — a filer may remove and re-add themselves while drafting. |

**Terminology** **\[OWNER\]**: type is **Individual / Institution** ("Institution", not "Entity").

**Mandatory by default** **\[OWNER\]** — every field is mandatory unless its row says otherwise.

**Address composite** **\[OWNER\]** — one definition, used everywhere an "Address" appears. **Police Station is not part of the composite** — it is a separate field, only where a section specifies it (accused §8, jurisdiction §11, witness §13):

| Field | Type | Notes |
| --- | --- | --- |
| Line 1 | Text |  |
| City/Town | Text |  |
| Pincode | Number, 6-digit |  |
| District | Dropdown | auto-filled from pincode |
| State | Dropdown | auto-filled from pincode |

**Address order** **\[OWNER\]** — wherever two addresses pair: **Permanent address first, then "Is the current address the same as the permanent address?", then Current address** (shown when No). Consistent across the whole form.

**Autofill** **\[OWNER\]** — only the logged-in user's own details are auto-filled, when they are filing for themselves (`FIL-04`, `FIL-05`). No cross-user lookup anywhere.

## 6. Litigant (Complainant) Details — `LIT`

Repeats per complainant. Individual vs Institution branches the section.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| LIT-1 | Are you representing yourself as a Party-in-Person? | Radio Yes/No | — | **Pre-set to No for the 1st complainant if an advocate is filing** — editable, not disabled. Tooltip: "If you have an advocate, select No. You can appoint an advocate at any time during the case." |
| LIT-2 | Complainant Type | Radio Individual/Institution | — | **\[OWNER\]** For a PSS Act case, each new complainant record starts as **Institution** (the case type's default; configurable per case type). A litigant filing for themselves is still pre-filled as an Individual Complainant 1 (`FIL-04`) |
| LIT-3 | Phone Number | Phone | Valid; **not same as any other complainant, accused, advocate, or this complainant's own PoA holder**. **\[OWNER\]** It may be the same as another complainant's PoA holder, since one complainant can hold power of attorney for another. Tooltip: If it is the advocate's number, error "Please do not enter the advocate's number here." | Visible when `LIT-2` is Individual |
| LIT-4 | Full Name | Text | Alphabetic | Visible when `LIT-2` is Individual; self-autofill only (§5) |
| LIT-5 | Age | Number | Positive integer; nothing else | Visible when `LIT-2` is Individual |
| LIT-5a | Gender | Dropdown: Male / Female / Other | — | Visible when `LIT-2` is Individual |
| LIT-5b | Differently abled? | Radio Yes/No | — | Visible when `LIT-2` is Individual; **optional** |
| LIT-6 | Email ID | Email | Valid; optional | Visible when `LIT-2` is Individual |
| LIT-7 | Permanent Address | Address composite (§5) | — | Visible when `LIT-2` is Individual |
| LIT-8 | Is current address same as permanent? | Radio Yes/No | — | Visible when `LIT-2` is Individual |
| LIT-9 | Current Address | Address composite | — | Visible when `LIT-2` is Individual and `LIT-8` is No |
| LIT-10 | Has this litigant transferred Power of Attorney to somebody else? | Radio Yes/No | — | Visible when `LIT-2` is Individual |
| LIT-11 | PoA Phone Number | Phone | Valid | Visible when `LIT-10` is Yes |
| LIT-12 | PoA Holder Full Name | Text | — | Visible when `LIT-10` is Yes |
| LIT-13 | PoA Holder Age | Number | Positive integer; nothing else | Visible when `LIT-10` is Yes |
| LIT-13a | PoA Holder Email | Email | Valid; optional | Visible when `LIT-10` is Yes |
| LIT-14 | PoA Permanent Address | Address composite | — | Visible when `LIT-10` is Yes |
| LIT-15 | PoA current same as permanent? | Radio Yes/No | — | Visible when `LIT-10` is Yes |
| LIT-16 | PoA Current Address | Address composite | — | Visible when `LIT-10` is Yes and `LIT-15` is No |
| LIT-17 | Type of Institution | Dropdown | MDMS: One-person company · Unlimited company · Public limited company · Private limited company · Limited liability partnership · Sole Proprietorship · Hindu Undivided Family (HUF) · Partnership · Public Sector Undertaking (PSU) · NGO · Cooperative Societies · Bank · NBFC | Visible when `LIT-2` is Institution |
| LIT-18 | Institution Name | Text | — | Visible when `LIT-2` is Institution |
| LIT-18a | CIN or PAN | Text, stored upper-case | — | Visible when `LIT-2` is Institution. **\[OWNER\]** **Mandatory, but skippable.** Help text: "This will be used to identify cases belonging to the same complainant." Leaving the section without it asks first; skipping needs a declaration that the filer understands the consequence — "I understand that without it, this case will not be linked to the complainant's other cases." |
| LIT-19 | Phone Number (Institution Contact) | Phone | Valid; optional | Visible when `LIT-2` is Institution |
| LIT-20 | Email ID (Institution Contact) | Email | Valid; optional | Visible when `LIT-2` is Institution |
| LIT-21 | Institution Address | Address composite | — | Visible when `LIT-2` is Institution |
| LIT-22 | Authorised Representative Phone | Phone | — | Visible when `LIT-2` is Institution |
| LIT-23 | Authorised Representative Full Name | Text | — | Visible when `LIT-2` is Institution |
| LIT-24 | Authorised Representative Age | Number | Positive integer; nothing else | Visible when `LIT-2` is Institution |
| LIT-24a | Authorised Representative Gender | Dropdown: Male / Female / Other | — | Visible when `LIT-2` is Institution; **optional** |
| LIT-24b | Authorised Representative Differently abled? | Radio Yes/No | — | Visible when `LIT-2` is Institution; **optional** |
| LIT-25 | Authorised Representative Email | Email | Valid; optional | Visible when `LIT-2` is Institution |
| LIT-25a | Authorised Representative Designation | Text | — | Visible when `LIT-2` is Institution |
| LIT-26 | Authorised Representative Address | Address composite | — | Visible when `LIT-2` is Institution |
| LIT-27 | PiP Affidavit | Rich text, pre-populated from its template ([`templates.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/templates.md) §5.1; starting text §17 template 2), editable, can be reset | — | Visible when `LIT-1` is Yes |

## 7. Advocate Details — `ADV`

**Hard-gated behind Complainant Details (§5).** Hidden/zeroed when every complainant is a PiP.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| ADV-1 | Number of advocates | Stepper | Integer ≥ 0 | Must equal advocates added; **0 + disabled if all litigants are PiP**. **Auto-add the filing advocate and all their associated junior advocates** (removable). **\[OWNER\]** a filing clerk's advocates are auto-added the same way |
| ADV-2 | Advocate for | Dropdown of all non-PiP complainants | — | Preselect all non-PiP complainants |
| ADV-3 | Advocate BAR Registration | Dropdown / search | — | Fetch from backend |
| ADV-4 | Advocate Full Name | Text, auto-filled | — | From BAR registration; **not editable** |

The advocate–complainant mapping feeds signing (§18) and payment (§19).

## 8. Accused Details — `ACC`

Repeats per accused. Individual vs Institution branches.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| ACC-1 | Accused Type | Radio Individual/Institution | — | — |
| ACC-2 | Full Name | Text | Alphabetic; special characters allowed | Visible when `ACC-1` is Individual |
| ACC-2a | Gender | Dropdown: Male / Female / Other | — | Visible when `ACC-1` is Individual |
| ACC-4 | Type of Institution | Dropdown | MDMS: the same values as `LIT-17` | Visible when `ACC-1` is Institution |
| ACC-5 | Institution Name | Text | — | Visible when `ACC-1` is Institution |
| ACC-6 | Mobile Number (contact) | Phone — **\[OWNER\]** repeatable: as many as the filer has | Valid | **At least one of mobile and email**, unless the filer declares they know neither (below) |
| ACC-7 | Email ID (contact) | Email — **\[OWNER\]** repeatable: as many as the filer has | Valid | **At least one of mobile and email**, unless the filer declares they know neither (below) |
| ACC-8…12 | Address | Address composite (§5) — **repeatable: multiple addresses per accused** (process fees are per address, §19) | — | — |
| ACC-13 | Police Station | Dropdown, MDMS: the same list as `JUR-5` | — | per address |
| ACC-14 | Representative Full Name | Text | — | Visible when `ACC-1` is Institution; **repeatable, at least one** (below) |
| ACC-14a | Representative Gender | Dropdown: Male / Female / Other | — | Visible when `ACC-1` is Institution |
| ACC-15 | Representative Designation | Text | Optional | Visible when `ACC-1` is Institution |
| ACC-16 | Representative Mobile | Phone — **\[OWNER\]** repeatable: as many as the filer has | Valid | Visible when `ACC-1` is Institution; **at least one of mobile and email for each person responsible**, unless the filer declares they know neither (below) |
| ACC-17 | Representative Email | Email — **\[OWNER\]** repeatable: as many as the filer has | Valid | Visible when `ACC-1` is Institution; **at least one of mobile and email for each person responsible**, unless the filer declares they know neither (below) |
| ACC-18…22 | Representative Address | Address composite (§5) | — | Visible when `ACC-1` is Institution |
| ACC-23 | Representative Police Station | Dropdown, MDMS: the same list as `JUR-5` | — | per representative address |
| ACC-24 | Resides within jurisdiction — "jurisdiction" links to https://oncourts.kerala.gov.in/about | Radio Yes/No | — | **\[OWNER\]** no in-flow effect on No — information for the magistrate's judgment |

**Missing contacts** **\[OWNER\]** — when the filer has neither phone nor email for an accused, they proceed by declaring they don't know them (§17 template 3). The declaration is **recorded as data in the backend; nothing is added to the case file.** `[PROTO]` dialog + checkbox before Continue.

For an institution accused, the institution and each person responsible are checked separately: each needs a mobile or an email of their own, or the declaration for them.

*Each person responsible later becomes a separate accused and is summoned separately, and the institution can be summoned at its own address.*

**Persons responsible for the institution** **\[OWNER\]** — the representative block (ACC-14…23) is **repeatable**: the filer may add multiple persons responsible for the company (s.141), and **later in the flow each person appears as a separate accused**. An institution accused must have **at least one** person responsible.

## 9. Mandate and Failed Debit — `MND`, `DBT`

### 9.1 Mandate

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

*`MND-2` is optional because a mandate may have no UMRN, such as a paper standing instruction. `MND-9` and `MND-10` exist because some lenders file without the mandate; the reason is recorded for scrutiny.*

### 9.2 Failed Debit

Repeats per failed debit.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| DBT-1 | Amount of the transfer | Number | Positive | Tooltip: The amount the debit was for, which can be an accumulated overdue rather than one instalment |
| DBT-2 | Date the debit was presented | Date picker | On or after the date of mandate (`MND-3`); not in the future | — |
| DBT-3 | Date of dishonour | Date picker | On or after the date the debit was presented (`DBT-2`); not in the future | As on the return memo |
| DBT-4 | Date the bank informed the complainant | Date picker | On or after the date of dishonour (`DBT-3`); not in the future | — |
| DBT-5 | Reason for return | Dropdown: Balance insufficient · Exceeds arrangement · Account closed, inoperative, dormant, blocked or frozen · No such account · Payment stopped (by the accused or by court order) · Mandate cancelled or expired · Account holder deceased · Other | **Warning** if it is not "Balance insufficient" or "Exceeds arrangement" | — |
| DBT-6 | Transaction / sequence number | Text | Optional | — |

*`DBT-6` is kept for a future lookup of the transaction with NPCI.*

*Legal basis for `DBT-5`: Section 25(1) of the PSS Act applies only where the amount in the account is insufficient to honour the transfer, or the transfer exceeds the amount arranged to be paid. Any other reason is a warning and does not stop the filing, because for cheques the Supreme Court has treated "account closed" and "payment stopped" as forms of insufficiency (Laxmi Dyechem v State of Gujarat, (2012) 13 SCC 375). The other reasons are taken from NPCI's NACH return reasons.*

A warning never blocks: it is not a failed validation for gating (§5), and it does not stop Preview, signing or payment.

## 10. Legal Demand Notice — `LDN`

Repeats per demand notice.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| LDN-1 | Nature of debt/liability | Dropdown, MDMS: Loan / advance repayment · Payment for goods supplied · Payment for services rendered · Business / trade transaction · Repayment of borrowed money · Other liability | — | Tooltip: Purpose/underlying transaction for the electronic funds transfer |
| LDN-1a | Nature of debt/liability — other | Text | — | Visible only when `LDN-1` is Other liability. **\[OWNER\]** Kept as its own field, not written into `LDN-1`, so the dropdown values stay queryable |
| LDN-2 | Date of dispatch of demand notice | Date picker | Not in the future. At least one failed debit's date of dishonour (`DBT-3`) must be **on or before** the dispatch date. **Warning** if the dispatch date is **more than 30 days after the date the bank informed the complainant** (`DBT-4`) of every failed debit dishonoured on or before it: *"Demand notice not issued within 30 days of the complainant being informed of the dishonour by the bank."* The same check is shown to the court at cognizance ([cognizance cheat sheet](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/cognizance-cheat-sheet.md) §4) | — |
| LDN-3 | Mode of service | Dropdown, MDMS: Registered post (RPAD) · Speed post · Courier · Email · Hand delivery · Fax | — | — |
| LDN-4 | Tracking number | Text | Optional | Tooltip: Used to track delivery |
| LDN-5 | Whether delivered? | Radio Yes/No | — | — |
| LDN-6 | Date of delivery | Date picker | On or after the date of dispatch (`LDN-2`); not in the future | Visible when `LDN-5` is Yes |
| LDN-7 | Date of Return | Date picker | On or after the date of dispatch (`LDN-2`); not in the future | Visible when `LDN-5` is No; Tooltip: Date on which the demand notice was returned to the delivery agency as undelivered |
| LDN-8 | Reason for non-delivery | Dropdown, MDMS: Unclaimed and returned to sender · Addressee left station without intimation and returned to sender · Address not found · Door locked · Others | — | Visible when `LDN-5` is No |
| LDN-9 | Has the accused replied to the demand notice? | Radio Yes/No | — | — |
| LDN-10 | Has the accused made full or part payment of the amount of the electronic funds transfer? | Dropdown: Part Payment / No Payment Made | — | — |
| LDN-11 | How much payment has already been made? | Number | — | Visible when `LDN-10` is Part Payment |

## 11. Jurisdiction & Limitation — `JUR`

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| JUR-2 | IFSC Code of the Payee's (Complainant's) Branch | Text | **\[OWNER\]** Valid IFSC: 11 characters — four letters, then 0, then six letters or digits; stored in upper case | — |
| JUR-3 | Bank Name | Text | — | Auto from IFSC |
| JUR-4 | Bank Branch | Text | — | Auto from IFSC |
| JUR-5 | Police Station of bank branch | Dropdown, MDMS: the police station list for the state. The lists for Gujarat and Punjab & Haryana are still to be supplied | — | — |
| JUR-6b | Is there any other electronic funds transfer dishonour complaint pending between the same parties? | Radio Yes/No | — | — |
| JUR-7 | Court | Text | — | Visible when `JUR-6b` is Yes; repeatable per case, **at least one case** |
| JUR-8 | Case Number | Text | — | Visible when `JUR-6b` is Yes; repeatable per case, **at least one case** |
| JUR-9 | Date of cause of action | Date picker | — | **Auto-calculated: date of service of the demand notice + 16 days, the day after the 15 days to pay run out; uneditable.** For example, a notice served on 25 Oct gives a cause of action of 10 Nov. The date of service is the date of delivery (`LDN-6`), or the date of return (`LDN-7`) when the notice was not delivered. **\[OWNER\]** When there is more than one demand notice, the earliest of their cause-of-action dates is used |
| JUR-10 | Date of complaint filing | Date picker | — | **Auto-filled: current date; uneditable** |
| JUR-11 | Duration of delay | Number | — | Visible if filed **more than one calendar month after the date of cause of action**; auto-calculated; uneditable. Counted from the date of cause of action in `JUR-9` |
| JUR-12 | Reason for praying condonation of delay | Textarea | — | Visible if delay exists |

The bank block (`JUR-2…5`) is asked **once for the case**, however many failed debits there are.

*Legal basis for the bank block: Section 25(5) of the PSS Act applies Chapter XVII of the Negotiable Instruments Act, and Section 142(2)(a) of that Act places jurisdiction where the branch of the bank in which the payee maintains the account is situated. For a PSS Act case that is the complainant's branch holding the account to be credited, which can be a centralised collection account, so the accused's branch is never asked for. The Supreme Court applied this to a Section 25 case in 2025 (7) TMI 1529 (SC).*

*Legal basis for `JUR-9` and `JUR-11`: Section 25(1)(c)–(d) of the PSS Act gives the accused fifteen days from receiving the demand notice to pay. The day of service is not counted, so the fifteen days end fifteen days after service and the cause of action arises the next day, sixteen days after service. Section 142(1)(b) of the Negotiable Instruments Act, applied by Section 25(5) of the PSS Act, requires the complaint within one month of the cause of action, not counting the day it arises (Saketh India v India Securities, (1999) 3 SCC 1); a later complaint can be taken up only for sufficient cause, which is why it needs a Delay Condonation Application.*

A complaint filed late needs a Delay Condonation Application, which carries its fee ([`payment-logic.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-logic.md)) and the `REF-04` refiling rule ([`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md) §8).

## 12. ADR, Prayer, Other Details — `PRY`

| ID | Field | Type | Validation |
| --- | --- | --- | --- |
| PRY-5 | Would you like to settle the case outside the court through alternative methods of dispute resolution? | Radio Yes/No/Maybe | — |
| PRY-1 | Additional details (Other Details) | **Rich text**. **\[OWNER\]** The filer can insert one of their templates ([`templates.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/templates.md)); its variables are filled from this case | Optional |
| PRY-2 | Interim Relief | Rich text, pre-populated from its template ([`templates.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/templates.md) §5.1; starting text §17 template 4), editable, can be reset | — |
| PRY-3 | Final Relief | Rich text, pre-populated from its template ([`templates.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/templates.md) §5.1; starting text §17 template 5), editable, can be reset | — |
| PRY-4 | Affidavit | Rich text, pre-populated from its template ([`templates.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/templates.md) §5.1; starting text §17 template 1), editable, can be reset — **\[OWNER\]** rendered as its **own screen** (§5, §14b) | — |

## 13. Witness Details — `WIT`

Repeats per witness. Witnesses are optional; for an added witness, name-or-designation and address are required.

Every witness added during e-filing is tagged with the complainant's side ([`view-case.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/view-case.md) `PTY-40`).

| ID | Field | Type | Validation |
| --- | --- | --- | --- |
| WIT-1 | Full Name | Text | Optional if Designation entered |
| WIT-2 | Age | Number | Positive integer; nothing else; optional |
| WIT-3 | What will the witness prove | Text | Optional |
| WIT-4 | Designation | Text | Optional if Name entered |
| WIT-5 | Mobile Number | Phone — **\[OWNER\]** repeatable: as many as the filer has | Valid; optional |
| WIT-6 | Email ID | Email — **\[OWNER\]** repeatable: as many as the filer has | Valid; optional |
| WIT-7 | Address | Address composite (§5) — **mandatory; repeatable (multiple addresses, same as accused)** | — |
| WIT-8 | Police Station | Dropdown, MDMS: the same list as `JUR-5` | Optional; per address |

## 14. Documents — `DCM`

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

*`DCM-P4` shows the instalments paid and bounced, which proves the debt and that the accused knew of the debit. `DCM-P5` proves the transfer was for a debt.*

**Natively digital column** **\[OWNER\]** — a deployment config, `nativelyDigitalColumn`. When on, each uploaded document carries a natively digital attribute (born-digital vs scanned), printed as a column in the complaint PDF's list of documents (§16.4, 3.2). When off, the column and all text about it are absent.

**Aadhaar handling** **\[OWNER\]** — **no masking at launch**: the ID card is stored and appended exactly as uploaded (§16.7), because the court has to be able to check it. No field collects an Aadhaar number, and nothing else may be built on the number (no extraction, no search, no display outside the document). Storage design still uncovered `[GAP]`.

**ID Card visibility** **\[OWNER\]** — the ID card (`DCM-9`, `DCM-10`) is visible only to the court (staff accounts in the courtroom, [`court-roles.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/court-roles.md) `RLE-06`), never to the accused side. `[GAP]` how this is enforced is undecided: whether the accused-facing copy of the complaint PDF omits the appended ID card pages while the court's copy keeps them, or access is controlled at the file level regardless of which PDF it's bundled into.

`[PROTO]` Patterns worth keeping: the checklist is derived from the case data on every commit; Documents-screen uploads write through to the same stored file as intake; this is the flow's only hard block before preview — Continue refuses while a required document is missing, with a visible count.

## 14b. Affidavit — `PRY-4`

**\[OWNER\]** Its own screen — a separate act from the oath (§18.2): the affidavit is the sworn written document tendered with the complaint. It sits directly after Documents. `FIL-03` — like every other mandatory section, this blocks Preview / the complaint PDF until it's complete (§5 Gating).

The field itself — pre-populated rich text, §17 template 1, editable — is owned by `PRY-4` (§12); this section only records the screen-level facts: its title and copy, its gating, and its position in the form order. The party-in-person affidavit is a different thing, a field on the Litigant screen (`LIT-27`), not this screen.

Prints per §16.4; template text at §17.

## 15. Synopsis — `SYN`

Auto-generated; shown after the case moves to signing; cover page of the complaint PDF.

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

**\[OWNER\]** The synopsis does not show the date written on the demand notice, or whether interim compensation under Section 143A is sought.

*The e-filing form collects neither.*

## 16. Generated complaint PDF — `DOC`

This section is the whole specification for the generated complaint PDF: print order, layout, value formatting, cover, signatures, and where the printed document departs from the screens. It **owns none of the fields** — every field, its label, its type, its validation and its visibility are in §6–§15 above. Do not restate a field list here: add the field in its own section and it appears in the PDF by `DOC-01`.

Two numbering schemes meet in this section, so they are kept apart throughout: **§16.x** is a part of this specification; **print §2.4** is a numbered section of the printed document itself, as it appears on the page.

**\[OWNER\]** decisions on the document as a whole:

- It is **always current**: whenever it is viewed it reflects the case data at that moment (regenerate on view / on data change — backend team's design).
- **Preview is reachable only after all mandatory fields are filled and validations pass** (§5).
- **Only the current version is shown.** Every version that was signed is stored and never deleted, so it can be produced for an audit or on request. Unsigned versions are not kept.

A filled sample PDF exists — see §16.9. It illustrates one case and is not normative.

### 16.1 The generative rule — `DOC-01`

**\[OWNER\]** The complaint PDF is **generated from the case's own field set, not a hardcoded template**. It is the case data, printed in a fixed section order, under a fixed layout rule:

1. **Sections print in the order in §16.4.** That order is fixed and does not vary with the data.
2. **Within a section, every field assigned to it in §16.4 prints**, in the order those fields appear in this document's field tables. **\[OWNER\]** §16.4 follows the form's own screen order: one screen is one printed section (Case details print §2.1–2.4 correspond one-to-one with the Mandate and Failed Debit, Legal Demand Notice, Jurisdiction & Limitation, and ADR/Prayer/Other Details screens), and within a section fields print in the order the screen collects them. The exceptions are listed in §16.8.
3. **A field that does not apply to this case does not print at all** — no label, no blank space. "Does not apply" means the form's own visibility logic hid it: the wrong branch (Individual vs Institution), a conditional that is false (`Date of delivery` when the notice was not delivered), a repeat group with no records.
4. **A field that applied but was left empty prints its label with `-`** as the value, so the reader can see the question was asked and not answered. **\[OWNER\]** This is **every** optional field the form showed and the filer left blank — age, email, police station, tracking number, designation, additional details, all of them — not only the ones where the blank is legally material. Expect a case with few optional answers to print a good many dashes; that is accepted. Contrast rule 3: a field the form never showed prints nothing at all, not a dash.
5. **A repeat group prints once per record**, each labelled with its own number (`Failed Debit 1`, `Failed Debit 2`; `Accused 1`, `Accused 2`).
6. **A field added to the flow prints automatically**, in its section, at its position in the field order. Adding a field requires no change to this section. A field removed from the flow stops printing.

**There is no exception list, and none is to be added.** **\[OWNER\]** Rule 2 is literal: a field that only steers the form still prints, as a row like any other — `LIT-1` party-in-person, `LIT-8` and `LIT-15` whether the current address is the same as the permanent one, `LIT-10` whether a Power of Attorney was given, `MND-9` whether the mandate is being filed, `ADV-1` the number of advocates. The same goes for the personal fields — gender (`LIT-5a`, `LIT-24a`, `ACC-2a`, `ACC-14a`), `LIT-5b`/`LIT-24b` differently abled?, `ACC-24` resides within jurisdiction: they print too. There is no category of field that is collected and then held back. **Do not suppress any of them** on the view that they read as noise, or that they are personal; that is a decision already taken.

This also settles what happens when a second address is the same as the first: the question prints with `Yes`, and the current-address field, which the form then hides, prints nothing (rule 3). A reader can see why there is no second address — the question above it says so.

Consequence to build for: the generator must walk the case's own field set, not a hardcoded template. Two cases will have different rows, different row counts and different page breaks. Nothing may assume a fixed row.

**Printed labels** are the field's own label from the field tables in §6–§15 — the PDF never invents wording.

### 16.2 Layout — `DOC-04`

One page size, one type scale, no table borders anywhere. Three layout modes, chosen per field by the rules below — not by hand, per field, in a template.

**Field flow — the default.** Fields flow **left to right across three equal columns, then wrap** to the next row. Label above value: label in the smaller regular face, value beneath it in the body face.

```
Type                     Full Name                Age
Individual               [name]                   [age]

Mobile Number            Email Address            Address
[phone]                  -                        [address line 1, city,
                                                  pincode]
                                                  Police Station
                                                  [police station]
```

- A value that wraps makes its row taller; the next row starts below the tallest cell.
- **An address prints as one field.** Its Police Station (a separate field, per address — §5) prints immediately beneath it in the same cell, not as a new column.
- A repeatable address prints as `Address 1`, `Address 2`, each with its own Police Station beneath it.

**Full width.** A field takes the **whole width**, label above value, when its label or its value will not read in a third of the width: long-text fields (`Interim Relief`, `Final Relief`, `Affidavit`, `Additional details`, `Reason for praying condonation of delay`, `What will this witness prove?`) and long questions (the ADR question, the other-pending-complaint question). A full-width field ends the current row of three and starts a new one after it. Rich-text fields print **as the user left them** — their own paragraphs, lists and lettered clauses preserved, no reformatting, no re-wrapping into the grid.

**Columnar list.** Where a repeat group holds several records of the same two or three short fields, the labels print **once as a header line** and each record prints as one line beneath:

```
Court Name               Case Number
[court]                  [number]
[court]                  [number]
```

Unlike the field flow, the columns are **shared across rows**: every row uses the same column positions, so a long value wraps inside its column rather than moving the layout. A header line must never be the last line on a page — keep it with at least one of its rows.

Used for, and only for: other electronic funds transfer dishonour complaints pending (Court Name · Case Number, `JUR-7`, `JUR-8`) · the document list (print §3.2) · the advocate cards, where the advocates' names stack in one column and their bar registration numbers in the next, row for row, so the third line of one column is the same advocate as the third line of the other. Order is load-bearing there: if the columns fall out of step the document attributes a bar number to the wrong advocate.

**Headings and blocks.**

- Numbered section headings print as in §16.4 (`1.`, `1.1.`, `2.3.`), the number in a larger face than the words.
- Inside a section, a **block heading** in bold names the record or the group (`Complainant 1`, `POA for Complainant 1`, `Mandate`, `Failed Debit 1`, `Payee (Complainant) Bank Details`, `Persons Vicariously liable for the Institution`).
- An empty section — every field inapplicable and no records — **does not print**, not even its heading. The numbering does **not** close the gap: print §3.1 is print §3.1 whether or not print §2.4 printed.

### 16.3 Printing values — `DOC-05`

| Kind | Prints as |
| --- | --- |
| Date | `15 January 2025` — always day, month name, four-digit year. Never a bare `15 March` |
| Amount | `₹4,50,000` — Indian grouping, rupee symbol, no decimals when whole |
| Yes/No | `Yes` / `No` |
| Dropdown | the value's display label, in the case's language |
| Empty but applicable | `-` (`DOC-01` rule 4) |
| Multi-value field | each value on its own line in the same cell, in entry order |

**Never printed:** the missing-contacts declaration, which is recorded as backend data only (§8). That is the only one. Every other field the form showed prints, per `DOC-01`.

**ID card handling** — no masking, appended exactly as uploaded, visible to the court only and not to the accused side: see §14 for the full statement.

### 16.4 The document, in print order — `DOC-06`

| Print order | Printed heading | Fields | Repeats | Print notes |
| --- | --- | --- | --- | --- |
| — | *cover* | §16.5 | once | Centred, stacked, first page |
| — | **Synopsis** | §15, `SYN-*` | per its own logic | A curated subset, not "all fields". Blocks: Parties · Mandate details · Dishonour · Demand Notice · Cause of Action · Prayer/ Relief sought. A block that repeats carries the record in its heading (`Dishonour - Failed Debit 2`, `Demand Notice 1`). The prayer row prints the **Final Relief** field (`PRY-3`) in full, as the user left it; do not condense it |
| 1. | **Party details** |  |  |  |
| 1.1. | Complainant | §6, `LIT-*` | per complainant | Individual and Institution branches print their own fields. A PoA holder prints as a block beneath its complainant (`POA for Complainant N`); an institution's authorised representative likewise (`Authorized Representative for Complainant N`). The party-in-person affidavit (`LIT-27`) prints here, at its position in the field order |
| 1.2. | Advocate (Complainant) | §7, `ADV-2…4` | per advocate card | Advocates representing the same complainants share one card. `ADV-2` "Advocate for" is **the card's heading**, not a row in it — `Advocate for Complainant 1, Complainant 2`. The card then prints `Full Name` (`ADV-4`) and `Bar Registration` (`ADV-3`) in that order — **the reverse of the field order** — with the names stacked in one column and the numbers in the next, row for row. Section omitted when every complainant is party-in-person |
| 1.3. | Accused | §8, `ACC-*` | per accused | Individual and Institution branches. Police Station (`ACC-13`) is per address and prints beneath its address. An institution's persons responsible (`ACC-14…23`) print under the heading `Persons Vicariously liable for the Institution`, one block per person (`Person 1`, `Person 2`) carrying **all** their fields. Each person responsible prints once, in this block |
| 2. | **Case details** |  |  |  |
| 2.1. | Mandate and failed debit details | §9, `MND-1…10`, `DBT-1…6` | mandate once, then per failed debit | The mandate's fields under `Mandate`, then each failed debit's fields under `Failed Debit N` |
| 2.2. | Demand notice details | §10, `LDN-1…11` | per demand notice | Each notice under `Demand Notice N` |
| 2.3. | Jurisdiction and limitation | §11, `JUR-2…12` | bank block once for the case | The bank fields (`JUR-2…5`) print under `Payee (Complainant) Bank Details`. Other pending complaints (`JUR-7`, `JUR-8`) print as a columnar list |
| 2.4. | ADR, prayer and other details | §12, `PRY-1…3`, `PRY-5` | once | Interim Relief and Final Relief print full width, as the user left them |
| 3. | **Evidence** |  |  |  |
| 3.1. | List of witnesses | §13, `WIT-*` | per witness | Whole section omitted when there are no witnesses |
| 3.2. | List of documents | §14, `DCM-*` | one line per uploaded document | Columnar: `S. No.` · `Document Name` · `Natively Digital` (only when `nativelyDigitalColumn` is on, §14). One line per document actually uploaded, in Documents-screen order; a repeated document carries its record's number (`Return memo — Failed Debit 2`); an optional document not uploaded does not appear |
| 4. | **Affidavit** | §12, `PRY-4` | once | Full width, as the user left it. Signature block follows (§16.6) |
| — | *appended documents* | §16.7 |  |  |

Print §4 is the last printed section of the complaint itself; the uploaded documents follow it.

### 16.5 Cover page — `DOC-03`

**\[OWNER\]** Centred and stacked, in this order, on the first page above the Synopsis:

| Line | Value |
| --- | --- |
| Court heading | The court heading for the state, as set in [`state-configuration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/state-configuration.md) §2. Its values come from the court record. **Never hardcoded** — no court name belongs in the generator |
| Case title | `[first complainant's full name] v/s [first accused's full name]` — **full names**, not first names. **\[OWNER\]** `+N others` after either side when there is more than one party on it, `N` being the count of parties on that side beyond the first named one (two complainants → `+1 other`; four accused → `+3 others`) |
| Case number | The case's **active number** at the moment of printing. Which number that is, at each stage and in each state, is in [`case-numbers.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/case-numbers.md). A case has a number from the moment its draft is created, so this line is never empty and needs no placeholder |
| Title of proceeding | **\[OWNER\]** `Complaint under [the case type's long title]` — the case type is a variable, not a hardcoded string. For a PSS Act case this prints **`Complaint under Section 25 of the Payment and Settlement Systems Act, 2007`** (`PSS-02`). Screens use the short title (`S-25, PSS Act`); this line always prints the long title |

**\[OWNER\]** Before the party names are entered, the case title reads **Untitled case** while neither side has a name. When only one side has a name, the other side is shown as a blank line: `[first complainant's full name] v/s _______` or `_______ v/s [first accused's full name]`.

### 16.6 Signature block — `DOC-02`

**\[OWNER\]** Printed after the affidavit text, as **placeholders positioned from the case** — the number of lines and their labels follow the case's signatories, and are not fixed.

- One signature line **per required signatory**: for each complainant, whichever of the complainant, their PoA holder, or the institution's authorised representative is the signatory for that complainant; plus each signing advocate, at least one per represented complainant.
- Each line prints the rule, then the **signatory's name**, then their role and which complainant they sign for — `PoA holder for Complainant 2`, `Advocate for Complainant 1`.
- Lines lay out two to a row, left and right, and wrap to further rows as the count requires.
- A clerk is never a signatory (`ROLE-08`).
- Signing itself, and what invalidates signatures, is §18 (`SIG-*`) and `LIFE-13` — the PDF only has to leave the right number of correctly labelled places.

### 16.7 Appended documents — `DOC-07`

After the complaint, the page **`Documents uploaded by the Complainant.`**, then every uploaded document appended in the print §3.2 order. A document appended here is the file as uploaded; the PDF does not stamp, annotate or re-render it — except the signature placed on its last page where the signing method allows it (§18.1). Exception: the ID card (`DCM-9`, `DCM-10`) — see §14 for its court-only visibility, still open how that's reconciled with a single generated PDF.

### 16.8 Where the printed document differs from the flow

The PDF is not a print-out of the screens. A developer who assumes screen order and print order are the same will get it wrong in the places below, and nowhere else.

**\[OWNER\]** Every Case details screen prints as exactly **one** section, in the screen's own field order (§9→2.1, §10→2.2, §11→2.3, §12→2.4). No screen splits across several print sections. The structural exceptions, none of them a field reordering:

| Form screen | Print sections |
| --- | --- |
| §14 Documents | **print §3.2** the list, **and** the appended files after print §4 — one screen feeds two places in the document. The files are physical attachments that must sit at the end, not inline in the body |
| §15 Synopsis (auto-generated) | the **first page**, before print §1, drawing fields from most of the other screens. It isn't collected on any screen, so "collection order" doesn't apply to it; it stays first by deliberate choice, as the reader's entry point |
| §6 Litigant | **print §1.1**, including the party-in-person affidavit (`LIT-27`). The case's main affidavit (`PRY-4`) is its own screen (§5, screen 10) and prints as **print §4** — so the document carries two affidavits, sections apart. These are two different fields |

**\[OWNER\]** The oath (§18.2) is a recorded video taken at signing, not a form field, and does not appear anywhere in the printed complaint.

**Fields that do not print as their own row.**

| Field | How it prints |
| --- | --- |
| `ACC-13` Police Station | Inside its address's cell, beneath the address (§16.2) |
| `ADV-2` Advocate for | Becomes the **card's heading**, not a row |
| `ADV-4` / `ADV-3` | The card prints `Full Name` before `Bar Registration` — **the reverse of the field order**, and the only place §16.4 overrides `DOC-01` rule 2 inside a section |
| `ACC-14…23` persons responsible | One block per person under a group heading, with every field. Each person prints once, in this block |
| `LIT-9` / `LIT-16` current address | When the answer above is `Yes`, nothing prints |

**Printed, but not a form field at all.** The generator sources these from somewhere other than the field tables:

| Printed | Source |
| --- | --- |
| Court heading | the state's court heading (§16.5) |
| Case title | composed from the party names, with `+N others` (§16.5) |
| Case number | the case's active number (§16.5) |
| `Complaint under Section 25 of the Payment and Settlement Systems Act, 2007` | the case type's long title (`PSS-02`) |
| Synopsis jurisdiction line — "\[branch\] - complainant's bank branch" | composed from `JUR-4` |
| `Duration of delay` | computed from the cause-of-action and filing dates (`JUR-11`) |
| Repeat numbering — `Failed Debit 2`, `Accused 1`, `Address 2`, `S. No.` | the generator's own counters |
| `Natively Digital` | the per-document attribute under the `nativelyDigitalColumn` config (§14); absent when the config is off |
| Signature names and roles | derived from the parties, their PoA holders and representatives, and their advocates (§16.6) |
| `Documents uploaded by the Complainant.` | fixed string on its own page (§16.7) |

**Collected, never printed.** Only the missing-contacts declaration (§8).

### 16.9 The filled sample

[`complaint-pdf-worked-example.pdf`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-settlement-systems-act-reference/complaint-pdf-worked-example.pdf) is the complaint as it comes out for one invented PSS Act case: an NBFC complainant with an authorised representative, one advocate, a borrower and a co-borrower as the accused, an e-NACH mandate with two failed debits, one demand notice that was delivered, a complaint filed within limitation, and no witnesses.

**It is not the specification.** It is produced from §16.1–§16.8, so where it disagrees with them they win and the sample is regenerated ([`build_sample.py`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-settlement-systems-act-reference/build_sample.py) in the same folder). It shows one case, so a field's absence from it means nothing. Every name, number, amount and date in it is invented; nothing in it should be copied into a real document.

## 17. Prefilled text templates

**\[OWNER\]** All prefilled rich-text fields are **editable; the blanks (`___`) are for the user to fill.** Texts 1, 2, 4 and 5 are each the starting text of that field's template for this case type ([`templates.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/templates.md) §5.1).

**1. Affidavit** (→ `PRY-4`, the Affidavit screen):

> I am the complainant / authorised representative of the complainant in the above case and am fully acquainted with the facts and circumstances of the case. I am competent and authorised to swear to this affidavit. The accused initiated the above electronic funds transfer, through a mandate given to their bank, in discharge of a legally enforceable debt or liability. The transfer was initiated in accordance with the procedural guidelines of the system provider and was returned unpaid because the amount in the accused's account was insufficient, or exceeded the amount arranged to be paid. A demand notice was issued to the accused within thirty days of the complainant receiving information of the dishonour from the bank, and the accused failed to pay within fifteen days of its receipt. All other requirements under Section 25 of the Payment and Settlement Systems Act, 2007 have been complied with.
>
> I confirm that the demand notice was served on the last known correct address of the accused(s).
>
> In accordance with Section 225 of the Bharatiya Nagarik Suraksha Sanhita, 2023, I confirm that there is sufficient ground for proceeding against the accused.
>
> In accordance with Section 223 and other relevant provisions of the Bharatiya Nagarik Suraksha Sanhita, 2023, I confirm that the contents of this complaint are true and correct to the best of my knowledge, belief and information.
>
> The physical or electronic records of the documents etc. produced by me with this complaint are in my lawful and proper custody and possession. It is therefore humbly prayed that this Hon'ble Court may be pleased to take cognizance of the offence committed by the accused, and issue process to the accused.

**2. Affidavit for appearing as party in person** (→ `LIT-27`):

> I request permission to appear and argue in person, as a party in person. By educational qualifications I am a \_\_\_\_\_\_\_. I have not engaged any advocate for this case. I give an undertaking that I will maintain decorum of the Court and will not use or express objectionable and unparliamentary language or behavior during the course of hearing in the Court premises or in any pleadings. Kindly grant me permission to appear in person and conduct the proceedings.

**3. Declaration for unavailability of accused's contact details** (→ §8; recorded as backend data, not added to the case file **\[OWNER\]**):

> I confirm that I don't have any knowledge of the electronic contact details of the accused. I confirm that I am unable to locate these contact details with reasonable effort.

**4. Interim Relief** (→ `PRY-2`):

> It is, therefore, most respectfully prayed that this Hon'ble Court may be pleased to: Direct the Accused to pay interim compensation to the Complainant under Section 143A of the Negotiable Instruments Act, 1881, read with Section 25(5) of the Payment and Settlement Systems Act, 2007, during the pendency of the trial, of a sum not exceeding 20% of the amount of the electronic funds transfer i.e. Rs. \_\_\_\_\_\_\_\_\_\_\_\_\_\_, within 60 days of the order or such further period not exceeding 30 days as this Hon'ble Court may allow for sufficient cause shown.

**5. Final Relief** (→ `PRY-3`):

> It is most respectfully prayed that this Hon'ble Court may be pleased to:
>
> (a) Take cognizance of the offence committed by the Accused under Section 25 of the Payment and Settlement Systems Act, 2007;
>
> (b) Issue process/summons against the Accused;
>
> (c) Upon trial, convict and sentence the Accused under Section 25(1) of the said Act to imprisonment which may extend to two years, or with fine which may extend to twice the amount of the electronic funds transfer, or with both;
>
> (d) Direct the Accused to pay compensation under Section 395 of the Bharatiya Nagarik Suraksha Sanhita, 2023, equal to the amount of the transfer with interest at \_\_\_% per annum from the date of dishonour;
>
> (e) Grant such other relief as this Hon'ble Court deems fit.

## 18. Signing — `SIG`

**\[OWNER\]** Two terms, kept apart. **Digital signing** is the broad term: signing in the system by any method — mobile OTP, DSC or Aadhaar e-sign. **E-sign** means **Aadhaar-based e-signing** only, and is one of those methods. Methods: [`signing-methods.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/signing-methods.md).

- `SIG-09` **\[OWNER\]** — **where the signature is placed depends on the signing method** the signatory uses (§18.1). If the method allows it, the signature is placed on every document — the complaint and each attached file; otherwise, once. This changes only where the signature appears, not how signing is done: modes, signatories, verification and every other rule in this section are the same either way.
- `SIG-01/02` — mode choice: **digital signing** or **upload a physically signed copy**; more modes later — don't hard-code a binary. **\[OWNER\]** Upload is a fallback for when digital signing has not worked, not an equal choice: it is reached from the digital signing step ("Unable to sign digitally?"), not offered beside it.
- `SIG-10` **\[OWNER\]** — **upload must be justified.** Before the upload opens, the filer picks why digital signing did not work: the OTP didn't arrive · the DSC isn't working · another party can't sign digitally (offered only where there are other signatories) · the signing service isn't responding · something else. The reason and its time are recorded with the signing and **shown to the scrutiny officer** (`SCR-15`, [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md)).
- `SIG-03` — required signatories: **every complainant** (or their PoA-holder) **and one advocate for each complainant**.
- `SIG-04` **\[OWNER\]** — all parties use the same mode. **Requirement**, not a limitation.
- `SIG-05` **\[OWNER\]** — **every signatory's mobile number is verified.** In digital signing mode this happens as part of signing: the party opens the signing link sent by SMS to that number, or logs in with it, and either verifies the number — no separate OTP. In upload mode nothing does that, so it is done separately: the uploader collects all wet signatures beforehand, and **each complainant confirms with an OTP sent by SMS to their number, entered on the uploader's screen** (§18.3). Where a complainant signs through a PoA holder, or is an institution, the PoA holder or the authorised representative confirms instead, with their own number. Advocates do not confirm. The upload counts as fully signed only when the document is uploaded **and every one of them has confirmed**.

  *A complainant with a PoA holder is not asked, because a PoA is usually given when the complainant cannot act themselves. Their own number is then not verified.*
- `SIG-06` — digital signing is individual; the case advances when all have signed and every required oath is in (§4). **\[OWNER\]** **no mandated signing order.**
- **\[OWNER\]** — **parties cannot change mid-signing**: changing them requires going back to edit, and **any edit invalidates all signatures and oaths** (`LIFE-13`); after a send-back, oaths follow `OTH-5` instead.
- **\[OWNER\]** — **a new complainant's account is created at signing**: in digital signing mode when they sign in with the number entered for them; in upload mode when their OTP is confirmed (`SIG-05`). What follows at their first sign-in is in [`account-creation.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/account-creation.md), Implicit account creation at signing (`REG-62`, `REG-63`).
- `ROLE-08` — clerks cannot sign digitally, by any method; enforce server-side.
- `SIG-07` **\[OWNER\]** — **re-signing after a send-back is the same signing step as at filing.** Once the filer has made the corrections asked for at scrutiny or registration and proceeds to sign (`LIFE-13`), the case goes through this section exactly as it did at e-filing — same mode choice, same signatories, same rules (`SIG-01` to `SIG-06`, `ROLE-08`). Nothing carries over from the earlier round: every edit invalidates all signatures, so every required party signs again. The one exception is the oath, which is not recorded again unless it was flagged (`OTH-5`).
- `SIG-08` **\[OWNER\]** — where the state requires an oath (`OTH-2`), the oath is recorded for each complainant — with their digital signature, or on their own device in upload mode — by whoever signs for them — the complainant, their PoA holder, or an Institution's authorised representative (`OTH-3`, §18.2).
- `SIG-12` **\[OWNER\]** — **signatures do not outlast a change in limitation.** A case waiting for signatures has no time limit. But if it waits so long that its limitation changes (for example, it is now beyond one month from the cause of action, `JUR-11`), every signature and oath already given is invalidated and the case goes back to draft. *Low priority: an edge case that can be handled later.*

Digital signing provider selection, failure modes, retry/timeout: left to engineering at integration time (with §19's gateway equivalents).

### 18.1 How the signature is affixed

| Where | When |
| --- | --- |
| **Every document** — the complaint on its affidavit page, each attached file on its last page | The signing method allows it |
| **Once** — on the affidavit page, covering the whole case file | Otherwise |

Which methods exist, which allow each, and how they are switched on per state: [`signing-methods.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/signing-methods.md).

### 18.2 Oath — `OTH`

**\[OWNER\]** The oath is **not a section of the filing form**. It is recorded during signing, and only in states that require it.

| ID | Requirement |
| --- | --- |
| `OTH-2` | **Per state.** `oathRequired`, set per state, on or off. When off there is no oath anywhere: nothing is asked at signing and nothing is shown at scrutiny. **\[OWNER\]** On in Gujarat; off in Kerala and Punjab & Haryana. |
| `OTH-3` | **Asked at signing.** When a complainant signs digitally, the flow asks them to record the oath as part of that step. In upload mode the oath is recorded on the person's own device, through the link sent to them by SMS (§18.3), not on the uploader's screen where the OTP is entered (`SIG-05`). The OTP and the oath can be done in either order. One oath per complainant record (same complainants as §6); for an Institution complainant the authorised representative takes it, and **for a complainant who signs through a PoA holder, the PoA holder takes it**. Advocates and clerks do not record an oath. A complainant's signature or confirmation is not complete until their oath is recorded. |
| `OTH-4` | **Shown at scrutiny.** Each oath video is shown to the scrutiny officer, who can play it and flag it as an error, one oath at a time (`SCR-14`, [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md)). |
| `OTH-5` | **Not re-recorded on correction unless flagged.** When the filer signs again after a send-back (`SIG-07`), the oath is asked for again only for the complainants whose oath video was flagged as an error at scrutiny, unless the filer kept it as filed ([`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md) `SCR-18`). Otherwise the recorded oath carries over — including after a registration send-back, which opens everything for editing but flags nothing. |

The step shows the oath wording for the complainant to read aloud on camera, so nothing has to be remembered before recording.

> I solemnly affirm that the contents of this complaint, and everything I have stated in support of it, are true to the best of my knowledge and belief, and that I have not concealed anything material to this case.

**\[GAP\]** this wording is a placeholder — a religion-neutral affirmation in the shape of the Oaths Act, 1969 forms, not a verified, court-prescribed script. Confirm the exact required wording (and whether an oath/affirmation choice is needed, per that Act) before this ships.

**\[OWNER\]** The oath is **recorded, never uploaded**: it is taken live through the device's camera in the signing step. There is no option to upload a video recorded elsewhere.

| ID | Field | Type | Validation |
| --- | --- | --- | --- |
| OTH-1 | Oath video | Recorded in the browser through the device's camera — no file upload | **Mandatory where `oathRequired` is on.** Recording stops at 2 minutes |

The oath is a separate act from the affidavit (§14b). It is not part of the `DCM` document list and not appended to the complaint PDF (§16.7) — a video cannot be embedded in a printed document. It is stored with the case file and appears in the case's Documents view.

### 18.3 Signing SMS — `SIG-11`

Which SMS a signatory gets follows from the signing mode (`SIG-01/02`) and whether the state requires an oath (`OTH-2`). The wording is in the master **Notifications** table (§20) — four rows: digital signing and upload, each with and without the oath. The table names the digital signing rows "e-sign"; they cover every digital signing method.

- Advocates never record an oath, so they always get the *without oath* row. In a state with the oath, each person who has to record one — complainant, PoA holder or authorised representative — gets the *with oath* row: at filing, and after a send-back only if their oath is to be recorded again (`OTH-3`, `OTH-5`). There is no separate refiling SMS.
- **\[OWNER\]** In upload mode the SMS carries the OTP, which is entered **on the uploader's screen** (`SIG-05`), and a link to the case file. Where the person has an oath to record, they record it **on their own device** — a phone, or a laptop or desktop with a webcam — through that link (`OTH-3`). In digital signing mode the link or login itself verifies the number (`SIG-05`), so the digital signing SMS carries no OTP.
- Each template has to be registered on the DLT platform before it can be sent.

## 19. Payment — `PAY`

Payment is taken **upfront**: filing fees and upfront process payments are paid before the case goes to Scrutiny. This section sets out how. What is charged — every fee head, amount, condition, cap, slab, process rate and remittance account, per state — is owned by [`payment-logic.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-logic.md), including the rule that Parties in Person are never counted as advocates (`PMT-02`).

### 19.1 Case filing fees

The fee heads and amounts for each state are in [`payment-logic.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-logic.md) §3. For a PSS Act case, use the Section 138 fees for the same state.

### 19.2 Upfront process payments

Whether upfront process payment is on in a state, which process types it offers, their rounds, defaults and what is charged are in [`payment-logic.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-logic.md) §2 and §3. Where it is off, this section does not apply and the step is not shown (`PMT-06`).

Everything in this section is decided **per accused, independently**. What is chosen for one accused says nothing about the others; a case with three accused makes the choice three times, and the bill states each one separately.

#### 19.2.1 Rounds

`PAY-10` For each accused, the filer chooses how many rounds of each process to pay for upfront. The number must be within the state's rounds payable upfront ([`payment-logic.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-logic.md) §3). If the lowest allowed is 0, the filer can skip that process. If it is 1 or more, the filer must pay for at least that many, for every accused. (Example from Kerala, where the PSS Act case type is not offered: Kerala allows 1–4 summons rounds, so each accused needs at least one.)

`PAY-11` The default rounds for each process type are the state's ([`payment-logic.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-logic.md) §3). A default may depend on the case — for example, a notice round that defaults to 1 when Delay Condonation applies, otherwise 0 (Kerala's rule). Like `REF-04` ([`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md) §8), such a default is evaluated **against the clock at the time the bill is drawn**, not cached from an earlier draft — a filing that attracts the DCA during a correction cycle attracts the notice round with it. The filer may still change a default, within `PAY-10`.

#### 19.2.2 Addresses

`PAY-12` **\[OWNER\]** Every process is charged per address. For each process paid upfront, the filer selects which of **that accused's** addresses it goes to, at least one. Its court fee and any channel fee are each charged once per selected address, per round.

`PAY-13` The payment screen must state the multiplication on every line — rate × addresses × rounds — even where a factor is 1, so the filer can see what adding an address or a round would cost before doing it.

#### 19.2.3 Channel fee

A channel fee is what a delivery channel charges, apart from the court fee. Only e-Post has one, and e-Post comes after launch ([`process.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/process.md) `FEE-02`, §13.1).

`PAY-14` No channel fee is collected at launch.

`PAY-15` **\[OWNER\]** Once a channel with a fee is available, the filer may pay its channel fee upfront, separately from the court fee. The rounds they may choose and the default are the state's, per process type ([`payment-logic.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/payment-logic.md) §3); it is expected to be optional everywhere (`PMT-11`). The fee is charged per selected address, per round. The amount comes from the fee service ([`process.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/process.md) `FEE-03`). A channel fee not paid upfront is charged when the court issues the process (`FEE-05`, `FEE-06`).

#### 19.2.4 What prepayment buys

When the court later orders a pre-paid process, one is generated **per selected address** and **no pending payment task is created**. Anything not prepaid is charged later, if and when the court orders that process.

### 19.4 Resubmission

`LIFE-12` (§4): recalculate; **increased → extra amount collected; decreased → no automatic refund**, but the system later **auto-generates a refund note** the filer uses to claim the refund. Payment-affecting fields: the amounts of the electronic funds transfers (`DBT-1`, slab), advocate count, complainant count (caps), DCA attaching, added addresses (process fees). Balance collection is already built in the current system — confirm reuse. Payment failure, timeout, reconciliation: left to engineering at integration time.

## 20. Pending tasks, notifications and events

The filer's pending tasks for signing and payment come from the master Pending Tasks list. The action that changes a case — signing, paying — also creates and closes these tasks, in the same transaction; tasks never move the case. A sign task can close without the case changing stage, when that person's signature is no longer needed. Task attributes and the status lifecycle are in [`pending-tasks.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/pending-tasks.md); the court-side tasks and the correction task are in [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md) §5.

The case-timeline events this flow raises are in the master Events/Case Updates table.

The tables below are copies of the rows tagged for PSS Act cases in the master tables, refreshed each time the PRDs are synced. Every row is also tagged for e-filing, so it applies to §138 cases too. If a row here and the master table disagree, the master table is correct.

### Pending tasks (court side)

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=payment-settlement-systems-act -->

*No rows tagged `payment-settlement-systems-act` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

The court-side tasks for scrutiny and registration are in [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md) §5.

### Pending tasks (citizen side)

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=payment-settlement-systems-act -->

*Copy of the rows tagged `payment-settlement-systems-act` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Task name | Due | Created when | Closed when | Users | Category | Link to workflow | Visibility | Action label |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sign case file for {case name} | +0 days | The user filing the case selects the e-sign mode of signing. | (1) The user completes the signature. (2) The user's signature is no longer needed (if there were an advocate and another advocate signed for the litigant they represent). (3) The case file is moved back to the draft stage. | Specific user whose signature is needed | Sign | Opens the case file signing page. For a complainant in a state that requires the oath, the same page asks them to record it (`OTH-3`). | Same side of case | Sign |
| Complete payment for {case name} | +0 days | All signatures for the case file are completed. | The payment is completed. | All the users on the complainant side | Pay | Opens the payment modal | Same side of case | Pay |
| Record oath for {case name} | +0 days | The filer uploads a physically signed copy of the case file, in a state that requires the oath (`OTH-2`). One task for each complainant, PoA holder or Institution's authorised representative whose oath is due (`OTH-3`). | The person records their oath. The case file is moved back to the draft stage. | Specific user whose oath is due | Sign | Opens the case file signing page at the oath step (`OTH-3`). | Same side of case | Record oath |

<!-- master-table-copy:end -->

### Notifications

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

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=payment-settlement-systems-act -->

*Copy of the rows tagged `payment-settlement-systems-act` in the master Events/Case Updates table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Category | Event | Link to | Associated entity | Details |
| --- | --- | --- | --- | --- |
| Filing | Case Filed | N/A | Case | This occurs once everyone has signed and payment is made |

<!-- master-table-copy:end -->

## 21. Glossary

| Term | Meaning |
| --- | --- |
| PSS Act&#32; | Payment and Settlement Systems Act, 2007. Section 25 makes the dishonour of an electronic funds transfer for insufficiency of funds an offence, and applies the Negotiable Instruments Act's cheque-case rules (Section 25(5)). |
| Mandate&#32; | The accused's standing authority for the complainant to debit their account (`MND-*`, §9.1). |
| NACH / e-NACH&#32; | National Automated Clearing House, NPCI's system for recurring debits; e-NACH is its electronic mandate. |
| ECS&#32; | Electronic Clearing Service, the older RBI system for recurring debits. |
| UPI AutoPay&#32; | Recurring debits authorised through UPI. |
| UMRN&#32; | Unique Mandate Reference Number, given to a registered mandate (`MND-2`). |
| NPCI&#32; | National Payments Corporation of India, which runs NACH and UPI. |
| Failed debit&#32; | A debit under the mandate that was presented and returned unpaid (`DBT-*`, §9.2). |
| Return memo&#32; | The bank's or payment aggregator's memo giving the return reason (`DCM-P2`). |
| DCA | Delay Condonation Application — attaches when filed beyond limitation; carries a fee (§19). |
| LDN | Legal Demand Notice — notice to the accused before filing. |
| MDMS | Master Data Management System — reference data behind dropdowns/config. |
| PoA-Holder | Power-of-Attorney holder; acts and signs on a complainant's behalf. |
| Party-in-Person (PiP) | A complainant representing themselves; never counted as an advocate. |
| Scrutiny | Court-staff defect review before registration — the stage a case enters when payment completes; see [`scrutiny-registration.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/scrutiny-registration.md). |
| Natively digital | Per-document attribute: born-digital vs scanned. Shown only under the `nativelyDigitalColumn` config (§14). |
| Vakalatnama | The document appointing an advocate. |
| Digital signing | Signing in the system by any method — mobile OTP, DSC or Aadhaar e-sign (§18). |
| E-sign | Aadhaar-based e-signing through C-DAC only — one digital signing method, not a synonym for it. |

## 22. Enhancements

- **Less re-entry when a complainant is another complainant's PoA holder.** Today the filer enters that person's details twice: once as a complainant, and again in the other complainant's PoA fields (`LIT-11…16`), with their ID card uploaded again as the PoA holder's (`DCM-10`). In a later version this will be simplified, if this turns out to happen often enough.
- **The filing deadline when its last day is a court holiday.** In a later version, when the last day of the one month to file (`JUR-11`) is a court holiday, the deadline moves to the next day the court is open, and a complaint filed on that day is not late (Section 4 of the Limitation Act, applied by the courts to complaints under Section 142 of the Negotiable Instruments Act). A court holiday is a Sunday, a Saturday when the registry is closed, a public holiday or a holiday of that court. Holidays before the last day do not extend the deadline.

## Change log

- 2027-01-01; §20 tables are now copies refreshed from the master tables at each sync, using the master tables' own column names. No requirement changed.
- 2027-01-01; §20 Notifications brought up to the master Notifications table: every message now ends with `{#courtsignature}`; the Aadhaar signing message names the case number and the upload-OTP message says "Log in at {#link} to view the case file"; the payment-pending message is sent when all signatures and oaths are in and the case moves to Pending Payment, with new wording. Pending tasks and events unchanged.
- 2026-12-31; brought up to `payment-settlement-systems-act.md` v1.56 and `efiling.md` v50.67. Gender is mandatory for an individual complainant (`LIT-5a`) and asked for each individual accused (`ACC-2a`, new) and each person responsible (`ACC-14a`, new), and these print (§16.1); an accused, a person responsible or a witness can have any number of mobile numbers and emails (`ACC-6`, `ACC-7`, `ACC-16`, `ACC-17`, `WIT-5`, `WIT-6`); every witness added during e-filing is tagged with the complainant's side (§13); the prefilled fields come from templates and can be reset (`LIT-27`, `PRY-2`, `PRY-3`, `PRY-4`, §17); the cover's case title reads Untitled case until a party is named (§16.5); `LDN-2`'s 30-day check is also shown at cognizance (§10); the synopsis does not show the demand notice's date or whether Section 143A compensation is sought (§15); new §22 Enhancements.
- 2026-12-09; first version, assembled from `payment-settlement-systems-act.md` v1.52 and `efiling.md` v50.59.
