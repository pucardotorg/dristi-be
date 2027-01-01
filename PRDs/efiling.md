# E-Filing

**Status:** v50.67 — 2026-12-31; the filing-deadline holiday rule is an enhancement. What changed in each version is in the [change log](#change-log) at the end.

**Date:** 2026-10-19
**Audience:** developers and agents building the e-filing module (front end and backend)

## Sources and precedence

| Precedence | Source (reference files in `efiling-reference/` unless noted) | Provides |
| --- | --- | --- |
| 1 — **source of truth** | `E-Filing Fields.xlsx` (cell content only — **all threaded comments are void**, per owner) | Every field: type, validation, visibility, migration |
| 2 | `E-filing, Scrutiny and Registration.pdf` | Roles, workflow states, functional requirements |
| 2 | `Payment Logic.pdf` | Fee heads, amounts, slabs |
| 2 | `Templates (1).pdf` | Pre-populated textbox templates |
| 2 | `Templates.pdf` | Complaint PDF — an earlier filled sample |
| — illustration | `complaint-pdf-worked-example.pdf` | The generated complaint PDF as it comes out, produced from §16; invented data, **not normative** (§16.9) |
| 3 — interaction reference | Dristi app prototype: `Pucar-Dristi-2.0` @ `feature/e-filing-new`, `apps/dristi-app`, routes `/filings/**` | Screen behaviour: navigation, upload-first intake, OCR provenance, autosave, sign/pay |
| — | Owner decisions, 2026-08-25/26 | Recorded inline as **[OWNER]**; log in the [change log](#change-log) |

Conflicts: xlsx wins over the PDFs, both win over the prototype; owner decisions win
over everything. Marks: `[DERIVED]` inferred, confirm before building · `[GAP]` not
specified, blocks the item · `[CURRENT]` today's behaviour, not automatically a
requirement · `[PROTO]` prototype-only, an interaction reference · `[OWNER]` owner
decision.

Requirement IDs (`ROLE/LIFE/FIL/VAL/SIG/PAY/DOC-*`) and field IDs
(`<sheet>-<Sl. No.>`: `LIT ADV ACC CHQ LDN JUR PRY WIT DCM SYN`) — use in tickets,
commits, test names. `SCR-*` and `REF-*` are in [`scrutiny-registration.md`](scrutiny-registration.md).

---

# 1. Scope

From first draft until the case is paid and enters Scrutiny: data entry (field-level),
signing, payment, the generated complaint PDF, interaction patterns; and the filer's side
of a correction cycle — re-signing and paying any increase. Scrutiny, registration and
what a send-back opens for editing are in [`scrutiny-registration.md`](scrutiny-registration.md). **[OWNER]** s.138 NI Act. A complaint under Section 25 of the Payment and Settlement Systems Act, 2007 is filed through this same flow, with the differences in [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md).

Out: post-registration stages; digital signing provider internals; payment-gateway integration
itself. Signing methods, including batch signing, are in [`signing-methods.md`](signing-methods.md).

---

# 2. Entry context

- `ASM-01` — the user is **already logged in** when the flow starts.
- `ASM-02` **[OWNER]** — a **profile switcher on the home screen** precedes the filing
  flow, so within the flow the user's role is predetermined: **advocate, clerk, or
  litigant**. A **PoA-holder** and a **party-in-person** can also file a case.

Role effects at entry:

| Role | Effect | Trace |
| --- | --- | --- |
| Advocate | PiP for the 1st complainant is **pre-set to No** (editable; an advocate-filed case normally has a represented complainant) | `LIT-1` |
| Advocate | The filing advocate **and their associated junior advocates** are auto-added to the Advocate section (juniors removable), count set accordingly | `FIL-05`, `ADV-1` |
| Clerk | **[OWNER]** the advocate(s) the clerk works for are **auto-added the same way** | `ADV-1` |
| Clerk | Cannot sign digitally (only rights difference; everything else allowed, incl. moving to signing and uploading a signed copy). **Enforce server-side** | `ROLE-08` |
| Litigant | **[OWNER]** the logged-in litigant **is Complainant 1**, pre-filled from their account | `FIL-04`, §6 |
| Any | The prefills above (PiP, advocates, Complainant 1) are **editable defaults** — nothing is enforced on the form. The one check is at the end: the filer must be **related to the case** before Preview | `FIL-06` |

---

# 3. Roles and permissions

Filing roles: Advocate · Clerk/Junior Advocate · Litigant · PoA-Holder ·
Party-in-Person. The court roles that act on a filed case (Scrutiny officer, Case
registerer) are in [`scrutiny-registration.md`](scrutiny-registration.md) §2.

**Scope predicates** — a user can view/edit a draft when (regardless of who created it,
`ROLE-06`):

| ID | Role | Condition |
| --- | --- | --- |
| `ROLE-01` | Advocate | added as an advocate on the case |
| `ROLE-02` | Clerk / Jr. Advocate | an advocate **they work for** is added on the case |
| `ROLE-03/05` | Litigant / PiP | added as a complainant on the case |
| `ROLE-04` | PoA-Holder | added as a complainant's PoA-holder on the case |

Permission matrix (`ROLE-07` — additionally gated by the predicates and case state):

| Action | Advocate | Clerk | Litigant | PoA | PiP |
| --- | :---: | :---: | :---: | :---: | :---: |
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

**[OWNER]** The clerk↔advocate mapping **exists elsewhere in the system** — consume it,
don't build it. **When someone is removed from a case, they lose access to it.**

---

# 4. Case lifecycle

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
| Pending Correction | Proceed to Sign — once every flag is answered ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-18`) | Pending Signature |
| Pending Signature *(after a send-back)* | Sign digitally / Upload Signed Document / Record oath | Pending Signature / Scrutiny *(all signatures and oaths in, fee not increased)* / Pending Payment *(all signatures and oaths in, fee increased)*, per `LIFE-12` |

- What happens at Scrutiny and Registration, and how a case is sent back to Pending
  Correction, is in [`scrutiny-registration.md`](scrutiny-registration.md) §3.
- `LIFE-12` **[OWNER]** — on resubmission the amount is recalculated: **increased →
  payment step, extra amount collected before Scrutiny; not increased → payment step
  skipped**. No automatic refund when lower; the system later auto-generates a **refund
  note** the filer uses to claim the refund.
- `LIFE-13` — corrections require re-signing. **[OWNER]** any edit to the case
  **invalidates all signatures**. The signing step is the same as at filing (`SIG-07`,
  §18).
- `LIFE-14` **[OWNER]** — **Delete Draft.** A draft can be deleted, subject to:
  - **Who:** only the user who **created** the draft — not every user with scope-predicate
    access. This is the one action where creator identity matters, not association.
    *However, this is a safety preference, not a hard requirement. If creator-only
    tracking adds significant complexity, v1 can allow deletion by anyone with edit
    access (the normal scope predicate) and restrict to creator-only in a later version.*
  - **When:** available in `Draft`, `Pending Signature` and `Pending Payment` — i.e.
    **up to the point that payment is made**. Once payment completes (case moves to
    `Scrutiny`), the draft cannot be deleted.
  - **Correction cycles:** a case in `Pending Correction` (sent back at scrutiny or
    registration) **cannot** be deleted — it has already been through payment and scrutiny.
  - Deletion is permanent. Confirm before executing.

---

# 5. Form structure

Sections in order — each a screen; repeatable sections carry "N" records:

1. Litigant (Complainant) Details — "Complainant N" (§6)
2. Advocate Details — "Advocate N" (§7)
3. Accused Details — "Accused N" (§8)
4. Cheque and Return Memo — "Cheque N" (§9)
5. Legal Demand Notice — "Demand Notice N" (§10)
6. Jurisdiction & Limitation (§11)
7. ADR, Prayer, Other Details (§12)
8. Witness Details — "Witness N" (§13)
9. Documents (§14)
10. **Affidavit — its own screen** **[OWNER]** (§14b; content: `PRY-4`, §17 template 1;
    the PiP affidavit stays a field in Litigant, `LIT-27`)
11. Synopsis — auto-generated, shown after the case moves to signing (§15)

**[OWNER]** The oath is not a form section: it is recorded during signing, in the states
that require it (§18.2).

**Gating** **[OWNER]**: **Advocate Details is hard-gated** — locked until Complainant
Details is complete (`FIL-01`, option A). `[DERIVED]` "complete" = every mandatory field
of every complainant record passes validation. `FIL-02` — Delay Condonation (in §11)
requires Legal Demand Notice completed first. **[OWNER]** — **Preview / the complaint
PDF is accessible only after all mandatory fields are filled, validations pass, and
the filer is related to the case** (`FIL-06`, §16).

**The filer** **[OWNER]** — the system already knows who is filing, so the form starts
with them on it:

| ID | Requirement |
| --- | --- |
| `FIL-04` | **A litigant filing** is pre-filled as **Complainant 1**: Individual, with their full name (`LIT-4`), phone number (`LIT-3`) and email (`LIT-6`, where their account holds one) taken from their account. The filer completes the rest of the record. The pre-filled values can be edited; the record stays linked to the filer's account unless the record itself is removed. |
| `FIL-05` | **An advocate filing** is pre-added as **Advocate 1** in the Advocate section, with their associated junior advocates (`ADV-1`). A clerk filing has the advocates they work for pre-added the same way. These are prefills, removable; the only check is `FIL-06`. |
| `FIL-06` | **One check, at the end:** before Preview and the complaint PDF open, the filer must be **related to the case** — added as a complainant or party-in-person (`ROLE-03/05`), as a complainant's PoA holder (`ROLE-04`), as an advocate on the case (`ROLE-01`), or as a clerk of an advocate on the case (`ROLE-02`). If they are not, the check says so and names how to fix it: add themselves back in the section they were removed from, or — for a clerk — add an advocate they work for. Enforced server-side. It is not checked section by section — a filer may remove and re-add themselves while drafting. |

**Terminology** **[OWNER]**: type is **Individual / Institution** ("Institution", not
"Entity").

**Mandatory by default** **[OWNER]** — every field is mandatory unless its row says
otherwise.

**Address composite** **[OWNER]** — one definition, used everywhere an "Address"
appears. **Police Station is not part of the composite** — it is a separate field, only
where a sheet specifies it (accused §8, jurisdiction §11, witness §13):

| Field | Type | Notes |
| --- | --- | --- |
| Line 1 | Text | |
| City/Town | Text | |
| Pincode | Number, 6-digit | |
| District | Dropdown | auto-filled from pincode |
| State | Dropdown | auto-filled from pincode |

**Address order** **[OWNER]** — wherever two addresses pair: **Permanent address first,
then "Is the current address the same as the permanent address?", then Current address**
(shown when No). Consistent across the whole form.

**Autofill** **[OWNER]** — only the logged-in user's own details are auto-filled, when
they are filing for themselves (`FIL-04`, `FIL-05`). No cross-user lookup anywhere.

---

# 6. Litigant (Complainant) Details — `LIT`

Repeats per complainant. Individual vs Institution branches the section.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| LIT-1 | Are you representing yourself as a Party-in-Person? | Radio Yes/No | — | **Pre-set to No for the 1st complainant if an advocate is filing** — editable, not disabled. Tooltip: "If you have an advocate, select No. You can appoint an advocate at any time during the case." |
| LIT-2 | Complainant Type | Radio Individual/Institution | — | **[OWNER]** Each new complainant record starts with the case type's default: none for Section 138 NI Act; **Institution** for Section 25 PSS Act ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md)). The default is configurable per case type. A litigant filing for themselves is still pre-filled as an Individual Complainant 1 (`FIL-04`) |
| LIT-3 | Phone Number | Phone | Valid; **not same as any other complainant, accused, advocate, or this complainant's own PoA holder**. **[OWNER]** It may be the same as another complainant's PoA holder, since one complainant can hold power of attorney for another. Tooltip: If it is the advocate's number, error "Please do not enter the advocate's number here." | Visible when `LIT-2` is Individual |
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
| LIT-18a | CIN or PAN | Text, stored upper-case | — | Visible when `LIT-2` is Institution. **[OWNER]** **Mandatory, but skippable.** Help text: "This will be used to identify cases belonging to the same complainant." Leaving the section without it asks first; skipping needs a declaration that the filer understands the consequence — "I understand that without it, this case will not be linked to the complainant's other cases." |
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
| LIT-27 | PiP Affidavit | Rich text, pre-populated from its template ([`templates.md`](templates.md) §5.1; starting text §17 template 2), editable, can be reset | — | Visible when `LIT-1` is Yes |

---

# 7. Advocate Details — `ADV`

**Hard-gated behind Complainant Details (§5).** Hidden/zeroed when every complainant is
a PiP.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| ADV-1 | Number of advocates | Stepper | Integer ≥ 0 | Must equal advocates added; **0 + disabled if all litigants are PiP**. **Auto-add the filing advocate and all their associated junior advocates** (removable). **[OWNER]** a filing clerk's advocates are auto-added the same way |
| ADV-2 | Advocate for | Dropdown of all non-PiP complainants | — | Preselect all non-PiP complainants |
| ADV-3 | Advocate BAR Registration | Dropdown / search | — | Fetch from backend |
| ADV-4 | Advocate Full Name | Text, auto-filled | — | From BAR registration; **not editable** |

The advocate–complainant mapping feeds signing (§18) and payment (§19).

---

# 8. Accused Details — `ACC`

Repeats per accused. Individual vs Institution branches.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| ACC-1 | Accused Type | Radio Individual/Institution | — | — |
| ACC-2 | Full Name | Text | Alphabetic; special characters allowed | Visible when `ACC-1` is Individual |
| ACC-2a | Gender | Dropdown: Male / Female / Other | — | Visible when `ACC-1` is Individual |
| ACC-4 | Type of Institution | Dropdown | MDMS: the same values as `LIT-17` | Visible when `ACC-1` is Institution |
| ACC-5 | Institution Name | Text | — | Visible when `ACC-1` is Institution |
| ACC-6 | Mobile Number (contact) | Phone — **[OWNER]** repeatable: as many as the filer has | Valid | **At least one of mobile and email**, unless the filer declares they know neither (below) |
| ACC-7 | Email ID (contact) | Email — **[OWNER]** repeatable: as many as the filer has | Valid | **At least one of mobile and email**, unless the filer declares they know neither (below) |
| ACC-8…12 | Address | Address composite (§5) — **repeatable: multiple addresses per accused** (process fees are per address, §19) | — | — |
| ACC-13 | Police Station | Dropdown, MDMS: the same list as `JUR-5` | — | per address |
| ACC-14 | Representative Full Name | Text | — | Visible when `ACC-1` is Institution; **repeatable, at least one** (below) |
| ACC-14a | Representative Gender | Dropdown: Male / Female / Other | — | Visible when `ACC-1` is Institution |
| ACC-15 | Representative Designation | Text | Optional | Visible when `ACC-1` is Institution |
| ACC-16 | Representative Mobile | Phone — **[OWNER]** repeatable: as many as the filer has | Valid | Visible when `ACC-1` is Institution; **at least one of mobile and email for each person responsible**, unless the filer declares they know neither (below) |
| ACC-17 | Representative Email | Email — **[OWNER]** repeatable: as many as the filer has | Valid | Visible when `ACC-1` is Institution; **at least one of mobile and email for each person responsible**, unless the filer declares they know neither (below) |
| ACC-18…22 | Representative Address | Address composite (§5) | — | Visible when `ACC-1` is Institution |
| ACC-23 | Representative Police Station | Dropdown, MDMS: the same list as `JUR-5` | — | per representative address |
| ACC-24 | Resides within jurisdiction — "jurisdiction" links to https://oncourts.kerala.gov.in/about | Radio Yes/No | — | **[OWNER]** no in-flow effect on No — information for the magistrate's judgment |

**Missing contacts** **[OWNER]** — when the filer has neither phone nor email for an
accused, they proceed by declaring they don't know them (§17 template 3). The
declaration is **recorded as data in the backend; nothing is added to the case file.**
`[PROTO]` dialog + checkbox before Continue.

For an institution accused, the institution and each person responsible are checked
separately: each needs a mobile or an email of their own, or the declaration for them.

*Each person responsible later becomes a separate accused and is summoned separately, and
the institution can be summoned at its own address.*

**Persons responsible for the institution** **[OWNER]** — the representative block
(ACC-14…23) is **repeatable**: the filer may add multiple persons responsible for the
company (s.141), and **later in the flow each person appears as a separate accused**.
An institution accused must have **at least one** person responsible.

---

# 9. Cheque and Return Memo — `CHQ`

Repeats per cheque.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| CHQ-1 | Date on cheque | Date picker | **[OWNER]** Not in the future | Tooltip: As written on the cheque |
| CHQ-2 | Amount | Number | Positive | Tooltip: As written on the cheque |
| CHQ-3 | Cheque Number | Number | 6-digit | Tooltip: First set of six digits printed at the bottom |
| CHQ-4 | Bank details same as previous cheque? | Radio Yes/No | — | Default **No**; **not shown for 1st cheque** |
| CHQ-5 | IFSC Code | Text | **[OWNER]** Valid IFSC: 11 characters — four letters, then 0, then six letters or digits; stored in upper case | **[OWNER]** lookup fires **automatically** on a valid IFSC (no fetch button); or carried from previous cheque |
| CHQ-6 | Bank Name | Text | — | Auto from IFSC / previous cheque |
| CHQ-7 | Bank Branch | Text | — | Auto from IFSC / previous cheque |
| CHQ-7a | Bank Account Number | Text | — | As on the cheque; feeds SYN-9 and complaint PDF §2.1 |
| CHQ-8 | Date of presentation/deposit | Date picker | **≥ CHQ-1**; **[OWNER]** not in the future; **warning** if after the cheque's validity (`CHQ-11`) | — |
| CHQ-9 | Date of return | Date picker | **≥ CHQ-8**; **[OWNER]** not in the future | Tooltip: As on the return memo |
| CHQ-10 | Return reason | Dropdown, MDMS: Funds insufficient · Exceeds arrangement · Refer to drawer · Drawer's signature differs · Payment stopped by drawer · Account closed · No such account · Other reasons | **Warning if neither "Funds insufficient" nor "Exceeds arrangement"** | — |

`CHQ-11` **[OWNER]** **Presentation within the cheque's validity — a warning.** A cheque is valid for presentation for **3 months from its date** (`CHQ-1`); the
last valid day is the day before the same date three months on. When the date of
presentation (`CHQ-8`) is later than that, the system **warns** and does nothing else: it
is not a failed validation for gating (§5), and it does not stop Preview, signing or
payment. The same condition is shown to everyone who reviews the case:

| Who | Where | What they see |
| --- | --- | --- |
| Filer | Under `CHQ-8`, per cheque — the same treatment as the `CHQ-10` warning | *"Presented after the cheque's validity. It was valid for presentation until [last valid day], 3 months from its date. Check that S-138 still applies before filing."* |
| Scrutiny officer | `SCR-05a` ([`scrutiny-registration.md`](scrutiny-registration.md)) | A warning line under the cheque's presentation date |
| Case registerer | `SCR-08a` ([`scrutiny-registration.md`](scrutiny-registration.md)) | The presentation step of the case timeline, in warning ink |

---

# 10. Legal Demand Notice — `LDN`

Repeats per demand notice.

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| LDN-1 | Nature of debt/liability | Dropdown, MDMS: Loan / advance repayment · Payment for goods supplied · Payment for services rendered · Business / trade transaction · Repayment of borrowed money · Other liability | — | Tooltip: Purpose/underlying transaction for the cheque |
| LDN-1a | Nature of debt/liability — other | Text | — | **[OWNER]** Visible only when `LDN-1` is Other liability. Kept as its own field, not written into `LDN-1`, so the dropdown values stay queryable |
| LDN-2 | Date of dispatch of demand notice | Date picker | **[OWNER]** Not in the future. **[OWNER]** At least one cheque's date of return (CHQ-9) must be **on or before** the dispatch date. **[OWNER]** **Warning** if the dispatch date is **more than 30 days after the date of return** (CHQ-9) of every cheque returned on or before it: *"Demand notice not issued within 30 days of the return of the cheque as unpaid."* The same check is shown to the court at cognizance ([cognizance cheat sheet](cognizance-cheat-sheet.md), row 6) | — |
| LDN-3 | Mode of service | Dropdown, MDMS: Registered post (RPAD) · Speed post · Courier · Email · Hand delivery · Fax | — | — |
| LDN-4 | Tracking number | Text | Optional | Tooltip: Used to track delivery |
| LDN-5 | Whether delivered? | Radio Yes/No | — | — |
| LDN-6 | Date of delivery | Date picker | ≥ LDN-2; **[OWNER]** not in the future | Visible when `LDN-5` is Yes |
| LDN-7 | Date of Return | Date picker | ≥ LDN-2; **[OWNER]** not in the future | Visible when `LDN-5` is No; Tooltip: Date on which the demand notice was returned to the delivery agency as undelivered |
| LDN-8 | Reason for non-delivery | Dropdown, MDMS: Unclaimed and returned to sender · Addressee left station without intimation and returned to sender · Address not found · Door locked · Others | — | Visible when `LDN-5` is No |
| LDN-9 | Has the accused replied to the demand notice? | Radio Yes/No | — | — |
| LDN-10 | Has the Drawer made full or part payment due under the cheque? | Dropdown: Part Payment / No Payment Made | — | — |
| LDN-11 | How much payment has already been made? | Number | — | Visible when `LDN-10` is Part Payment |

---

# 11. Jurisdiction & Limitation — `JUR`

| ID | Field | Type | Validation | Logic |
| --- | --- | --- | --- | --- |
| JUR-1 | Did the Payee (Complainant) deposit the cheque in their bank account? | Radio Yes/No | — | Drives the s.142(2) jurisdiction basis: deposited → payee's bank branch; else → drawer's |
| JUR-2 | IFSC Code (complainant's branch) | Text | **[OWNER]** Valid IFSC: 11 characters — four letters, then 0, then six letters or digits; stored in upper case | Visible when `JUR-1` is Yes; **[OWNER]** automatic lookup |
| JUR-3 | Bank Name | Text | — | Visible when `JUR-1` is Yes; auto from IFSC |
| JUR-4 | Bank Branch | Text | — | Visible when `JUR-1` is Yes; auto from IFSC |
| JUR-5 | Police Station of bank branch | Dropdown, MDMS (Kerala: [police station codes](https://github.com/pucardotorg/dristi/issues/3072)) | — | Visible when `JUR-1` is Yes |
| JUR-6a | Police Station of Drawer (Accused) bank branch | Dropdown, MDMS: the same list as `JUR-5` | — | **[OWNER]** Visible when `JUR-1` is **No** |
| JUR-6b | Is there any other cheque dishonour complaint pending between the same parties? | Radio Yes/No | — | — |
| JUR-7 | Court | Text | — | Visible when `JUR-6b` is Yes; repeatable per case, **at least one case** |
| JUR-8 | Case Number | Text | — | Visible when `JUR-6b` is Yes; repeatable per case, **at least one case** |
| JUR-9 | Date of cause of action | Date picker | — | **Auto-calculated: date of service of the demand notice + 16 days, the day after the 15 days to pay run out; uneditable.** For example, a notice served on 25 Oct gives a cause of action of 10 Nov. The date of service is the date of delivery (`LDN-6`), or the date of return (`LDN-7`) when the notice was not delivered. **[OWNER]** When there is more than one demand notice, the earliest of their cause-of-action dates is used |
| JUR-10 | Date of complaint filing | Date picker | — | **Auto-filled: current date; uneditable** |
| JUR-11 | Duration of delay | Number | — | Visible if filed **more than one calendar month after the date of cause of action**; auto-calculated; uneditable. Counted from the date of cause of action in `JUR-9` |
| JUR-12 | Reason for praying condonation of delay | Textarea | — | Visible if delay exists |

A complaint filed late needs a Delay Condonation Application, which carries its fee ([`payment-logic.md`](payment-logic.md)) and the `REF-04` refiling rule ([`scrutiny-registration.md`](scrutiny-registration.md) §8).

**[OWNER]** The bank-details block (JUR-1…5 / JUR-6a) is asked **once for the case**,
however many cheques there are. It does not repeat per cheque. JUR-1 decides which branch
grounds jurisdiction: deposited → the payee's branch; not deposited → the drawer's.

*Legal basis for `JUR-9` and `JUR-11`: clause (c) of the proviso to Section 138 of the
Negotiable Instruments Act gives the drawer fifteen days from receiving the demand notice
to pay. The day of service is not counted, so the fifteen days end fifteen days after
service and the cause of action arises the next day, sixteen days after service. Section
142(1)(b) requires the complaint within one month of the cause of action, not counting
the day it arises (Saketh India v India Securities, (1999) 3 SCC 1); a later complaint can
be taken up only for sufficient cause, which is why it needs a Delay Condonation
Application.*

---

# 12. ADR, Prayer, Other Details — `PRY`

| ID | Field | Type | Validation |
| --- | --- | --- | --- |
| PRY-5 | Would you like to settle the case outside the court through alternative methods of dispute resolution? | Radio Yes/No/Maybe | — |
| PRY-1 | Additional details (Other Details) | **Rich text**. **[OWNER]** The filer can insert one of their templates ([`templates.md`](templates.md)); its variables are filled from this case | Optional |
| PRY-2 | Interim Relief | Rich text, pre-populated from its template ([`templates.md`](templates.md) §5.1; starting text §17 template 4), editable, can be reset | — |
| PRY-3 | Final Relief | Rich text, pre-populated from its template ([`templates.md`](templates.md) §5.1; starting text §17 template 5), editable, can be reset | — |
| PRY-4 | Affidavit | Rich text, pre-populated from its template ([`templates.md`](templates.md) §5.1; starting text §17 template 1), editable, can be reset — **[OWNER]** rendered as its **own screen** (§5) | — |

---

# 13. Witness Details — `WIT`

Repeats per witness. Witnesses are optional; for an added witness, name-or-designation
and address are required.

Every witness added during e-filing is tagged with the complainant's side ([`view-case.md`](view-case.md) `PTY-40`).

| ID | Field | Type | Validation |
| --- | --- | --- | --- |
| WIT-1 | Full Name | Text | Optional if Designation entered |
| WIT-2 | Age | Number | Positive integer; nothing else; optional |
| WIT-3 | What will the witness prove | Text | Optional |
| WIT-4 | Designation | Text | Optional if Name entered *(sheet wording corrected)* |
| WIT-5 | Mobile Number | Phone — **[OWNER]** repeatable: as many as the filer has | Valid; optional |
| WIT-6 | Email ID | Email — **[OWNER]** repeatable: as many as the filer has | Valid; optional |
| WIT-7 | Address | Address composite (§5) — **mandatory; repeatable (multiple addresses, same as accused)** | — |
| WIT-8 | Police Station | Dropdown, MDMS: the same list as `JUR-5` | Optional; per address |

---

# 14. Documents — `DCM`

| ID | Document | Mandatory | Instances / visibility |
| --- | --- | --- | --- |
| DCM-1 | Cheque | Yes | = number of cheques |
| DCM-2 | Cheque return memo | Yes | **[OWNER]** = number of **cheques** (sheet's "demand notices" was an error) |
| DCM-3 | Legal Demand Notice | Yes | = number of demand notices |
| DCM-4 | Proof of dispatch of demand notice | Yes | = number of demand notices |
| DCM-5 | Proof of delivery of demand notice (AD Card or Tracking Report) | No | = number of demand notices; Tooltip: Includes documents showing delivery was attempted but unsuccessful |
| DCM-6 | Reply to the demand notice | No | = number of demand notices; visible when a reply was received |
| DCM-7 | Proof of debt / liability | **No** | Always |
| DCM-8 | Proof of reasons for delay | No | Visible when there is delay |
| DCM-9 | ID Card — Complainant | Yes | = number of complainants |
| DCM-10 | ID Card — PoA holder | Yes | = number of PoAs |
| DCM-11 | Power of Attorney Authorisation | Yes | = number of PoAs |
| DCM-12 | Vakalatnama | Yes | = number of complainants who are not a party-in-person; none when every complainant is |
| DCM-13 | Other documents | No | As many as the user adds |

**Natively digital column** **[OWNER]** — a deployment config, `nativelyDigitalColumn`,
**on for Kerala**. When on, each uploaded document carries a natively digital attribute
(born-digital vs scanned), printed as a column in the complaint PDF's list of documents
(§16.4, 3.2). When off, the column and all text about it are absent. **Aadhaar
handling** **[OWNER]** — **no masking at launch**: the ID card is stored and appended
exactly as uploaded (§16.7), because the court has to be able to check it. No field
collects an Aadhaar number, and nothing else may be built on the number (no extraction,
no search, no display outside the document). Storage design still uncovered `[GAP]`.

**ID Card visibility** **[OWNER]** — the ID card (`DCM-9`, `DCM-10`) is visible only to
the court (staff accounts in the courtroom, [`court-roles.md`](court-roles.md) `RLE-06`), never to
the accused side. `[GAP]` how this is enforced is undecided: whether the accused-facing
copy of the complaint PDF omits the appended ID card pages while the court's copy keeps
them, or access is controlled at the file level regardless of which PDF it's bundled
into. This is one narrow carve-out inside the still-open "accused-side experience after
registration" question (§21) — it decides the ID card only, not the rest of what the
accused side can see.

`[PROTO]` Patterns worth keeping: the checklist is derived from the case data on every
commit; Documents-screen uploads write through to the same stored file as intake; this
is the flow's only hard block before preview — Continue refuses while a required
document is missing, with a visible count.

---

# 14b. Affidavit — `PRY-4`

**[OWNER]** Its own screen — a separate act from the oath (§18.2): the affidavit is the
sworn written document tendered with the complaint (compare the P&H case files, where
"CW tendered into preliminary evidence his affidavit Ex.CA" is its own order-sheet entry,
distinct from any deposition). It sits directly after Documents. `FIL-03` — like every other mandatory section,
this blocks Preview / the complaint PDF until it's complete (§5 Gating).

The field itself — pre-populated rich text, §17 template 1, editable — is owned by
`PRY-4` (§12); this section only records the screen-level facts: its title and copy, its
gating, and its position in the form order. The party-in-person affidavit is a different
thing, a field on the Litigant screen (`LIT-27`), not this screen.

Prints per §16.4; template text at §17.

---

# 15. Synopsis — `SYN`

Auto-generated; shown after the case moves to signing; cover page of the complaint PDF.

| ID | Section | Field | Logic |
| --- | --- | --- | --- |
| SYN-1/2 | Parties | Complainant Name (`LIT-4` / `LIT-18`) · Accused Name (`ACC-2` / `ACC-5`) | repeat per party |
| SYN-2a | — | Persons Vicariously liable for the Institution: Name (`ACC-14`) · Designation (`ACC-15`) | Only for an Institution accused; per person responsible, under their institution |
| SYN-3 | — | Complainant's Advocate Name (`ADV-4`) | all advocate names |
| SYN-4…9 | Cheque Details | Date on cheque (`CHQ-1`) · Amount (`CHQ-2`) · Cheque number (`CHQ-3`) · Bank Name (`CHQ-6`) · Bank Branch (`CHQ-7`) · Bank Account Number (`CHQ-7a`) | repeat per cheque |
| SYN-10…12 | Dishonour | Date of presentation (`CHQ-8`) · Date on return memo (`CHQ-9`) · Return reason (`CHQ-10`) | **[OWNER]** repeat per cheque |
| SYN-13 | Dishonour | Bank Branch (Complainant) (`JUR-4`) | **[OWNER]** repeat per cheque as needed; exists only when `JUR-1` is Yes |
| SYN-14…21 | Demand Notice | Dispatch date (`LDN-2`) · Mode of service (`LDN-3`) · Tracking number (`LDN-4`) · Delivered? (`LDN-5`) · Delivery date (`LDN-6`, Y) · Accused replied? (`LDN-9`, delivered) · Return date (`LDN-7`, N) · Non-delivery reason (`LDN-8`, N) | repeat per demand notice |
| SYN-22…25 | Cause of Action | Cause-of-action date (`JUR-9`) · Jurisdiction under s.142(2) (deposited → complainant's branch, `JUR-4`; else accused's, `CHQ-7`; bracket whose) · Other complaint pending? (`JUR-6b`) · Court and Case Number (`JUR-7`, `JUR-8`; if Yes, per case) | — |
| SYN-26 | — | Prayer / Relief sought | **[OWNER]** prints the **Final Relief** field (`PRY-3`) |

Every synopsis field now has a collecting field (SYN-9 ← `CHQ-7a`) and explicit
multi-count logic. PoA holders do not appear in the parties list. An institution's persons responsible
appear under it (`SYN-2a`), as in the complaint PDF (§16.4 row 1.3).

---

# 16. Generated complaint PDF — `DOC`

This section is the whole specification for the generated complaint PDF: print order,
layout, value formatting, cover, signatures, and where the printed document departs from
the screens. It **owns none of the fields** — every field, its label, its type, its
validation and its visibility are in §6–§15 above, read from `E-Filing Fields.xlsx`.
Do not restate a field list here: add the field in its own section and it appears in the
PDF by `DOC-01`.

Two numbering schemes meet in this section, so they are kept apart throughout:
**§16.x** is a part of this specification; **print §2.4** is a numbered section of the
printed document itself, as it appears on the page.

**[OWNER]** decisions on the document as a whole:

- It is **always current**: whenever it is viewed it reflects the case data at that
  moment (regenerate on view / on data change — backend team's design).
- **Preview is reachable only after all mandatory fields are filled and validations
  pass** (§5).
- **Only the current version is shown.** Every version that was signed is stored and
  never deleted, so it can be produced for an audit or on request. Unsigned versions are
  not kept.

A filled sample PDF exists — see §16.9. It illustrates one case and is not normative.

## 16.1 The generative rule — `DOC-01`

**[OWNER]** The complaint PDF is **generated from the case's own field set, not a
hardcoded template**. It is the case data, printed in a fixed section order, under a
fixed layout rule:

1. **Sections print in the order in §16.4.** That order is fixed and does not vary with
   the data.
2. **Within a section, every field assigned to it in §16.4 prints**, in the order those
   fields appear in this document's field tables. **[OWNER]** §16.4 follows the form's
   own screen order: one screen is one printed section (Case details print §2.1–2.4
   correspond one-to-one with the Cheque & Return Memo, Legal Demand Notice,
   Jurisdiction & Limitation, and ADR/Prayer/Other Details screens), and within a
   section fields print in the order the screen collects them. There are exactly two
   named exceptions, plus one structural one that isn't a reordering at all — the full
   list is §16.8.
3. **A field that does not apply to this case does not print at all** — no label, no
   blank space. "Does not apply" means the form's own visibility logic hid it: the wrong
   branch (Individual vs Institution), a conditional that is false (`Date of delivery`
   when the notice was not delivered), a repeat group with no records.
4. **A field that applied but was left empty prints its label with `-`** as the value, so
   the reader can see the question was asked and not answered. **[OWNER]** This is
   **every** optional field the form showed and the filer left blank — age, email,
   police station, tracking number, designation, additional details, all of them — not
   only the ones where the blank is legally material. Expect a case with few optional
   answers to print a good many dashes; that is accepted. Contrast rule 3: a field the
   form never showed prints nothing at all, not a dash.
5. **A repeat group prints once per record**, each labelled with its own number
   (`Cheque 1`, `Cheque 2`; `Accused 1`, `Accused 2`).
6. **A field added to the e-filing flow prints automatically**, in its section, at its
   position in the field order. Adding a field requires no change to this section. A
   field removed from the flow stops printing.

**There is no exception list, and none is to be added.** **[OWNER]** Rule 2 is literal:
a field that only steers the form still prints, as a row like any other — `LIT-1`
party-in-person, `LIT-8` and `LIT-15` whether the current address is the same as the
permanent one, `LIT-10` whether a Power of Attorney was given, `CHQ-4` whether the bank
details match the previous cheque, `ADV-1` the number of advocates. The same goes for the
personal fields — gender (`LIT-5a`, `LIT-24a`, `ACC-2a`, `ACC-14a`), `LIT-5b`/`LIT-24b` differently
abled?, `ACC-24` resides within jurisdiction: they print too. There is no category of
field that is collected and then held back. **Do not suppress any of them** on the view
that they read as noise, or that they are personal; that is a decision already taken.

This also settles what happens when a second address is the same as the first: the
question prints with `Yes`, and the current-address field, which the form then hides,
prints nothing (rule 3). A reader can see why there is no second address — the question
above it says so.

Consequence to build for: the generator must walk the case's own field set, not a
hardcoded template. Two cases will have different rows, different row counts and
different page breaks. Nothing may assume a fixed row.

**Printed labels** are the field's own label from the field tables in §6–§15 — the PDF
never invents wording.

## 16.2 Layout — `DOC-04`

One page size, one type scale, no table borders anywhere. Three layout modes, chosen per
field by the rules below — not by hand, per field, in a template.

**Field flow — the default.** Fields flow **left to right across three equal columns,
then wrap** to the next row. Label above value: label in the smaller regular face, value
beneath it in the body face.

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
- **An address prints as one field.** Its Police Station (a separate field, per address —
  §5) prints immediately beneath it in the same cell, not as a new column.
- A repeatable address prints as `Address 1`, `Address 2`, each with its own Police
  Station beneath it.

**Full width.** A field takes the **whole width**, label above value, when its label or
its value will not read in a third of the width: long-text fields (`Interim Relief`,
`Final Relief`, `Affidavit`, `Additional details`, `Reason for praying condonation of
delay`, `What will this witness prove?`) and long questions (the ADR question, the
other-pending-complaint question). A full-width field ends the current row of three and
starts a new one after it. Rich-text fields print **as the user left them** — their own
paragraphs, lists and lettered clauses preserved, no reformatting, no re-wrapping into
the grid.

**Columnar list.** Where a repeat group holds several records of the same two or three
short fields, the labels print **once as a header line** and each record prints as one
line beneath:

```
Court Name               Case Number
[court]                  [number]
[court]                  [number]
```

Unlike the field flow, the columns are **shared across rows**: every row uses the same
column positions, so a long value wraps inside its column rather than moving the layout.
A header line must never be the last line on a page — keep it with at least one of its
rows.

Used for, and only for: other cheque-dishonour complaints pending (Court Name · Case
Number) · the document list (print §3.2) · the advocate cards, where the advocates' names
stack in one column and their bar registration numbers in the next, row for row, so the
third line of one column is the same advocate as the third line of the other. Order is
load-bearing there: if the columns fall out of step the document attributes a bar number
to the wrong advocate.

**Headings and blocks.**

- Numbered section headings print as in §16.4 (`1.`, `1.1.`, `2.3.`), the number in a
  larger face than the words.
- Inside a section, a **block heading** in bold names the record or the group
  (`Complainant 1`, `POA for Complainant 1`, `Cheque 1`, `Payee (Complainant) Bank
  Details`, `Persons Vicariously liable for the Institution`).
- An empty section — every field inapplicable and no records — **does not print**, not
  even its heading. The numbering does **not** close the gap: print §3.1 is print §3.1
  whether or not print §2.4 printed.

## 16.3 Printing values — `DOC-05`

| Kind | Prints as |
| --- | --- |
| Date | `15 January 2025` — always day, month name, four-digit year. Never a bare `15 March` |
| Amount | `₹4,50,000` — Indian grouping, rupee symbol, no decimals when whole |
| Yes/No | `Yes` / `No` |
| Dropdown | the value's display label, in the case's language |
| Empty but applicable | `-` (`DOC-01` rule 4) |
| Multi-value field | each value on its own line in the same cell, in entry order |

**Never printed:** the missing-contacts declaration, which is recorded as backend data
only (§8). That is the only one. Every other field the form showed prints, per `DOC-01`.

**ID card handling** — no masking, appended exactly as uploaded, visible to the court
only and not to the accused side: see §14 for the full statement.

## 16.4 The document, in print order — `DOC-06`

| Print order | Printed heading | Fields | Repeats | Print notes |
| --- | --- | --- | --- | --- |
| — | *cover* | §16.5 | once | Centred, stacked, first page |
| — | **Synopsis** | §15, `SYN-1…26` | per its own logic | A curated subset, not "all fields" — the only section whose contents are listed field by field elsewhere. Blocks: Parties · Cheque details · Dishonour · Demand Notice · Cause of Action · Prayer/ Relief sought. A block that repeats carries the record in its heading (`Cheque details - Cheque 2`, `Dishonour - Cheque 2`, `Demand Notice 1`), or a reader cannot tell which dishonour belongs to which cheque. The prayer row prints the **Final Relief** field (`PRY-3`) in full, as the user left it: there is no summary field, no summarisation rule, and none is to be written — do not condense it |
| 1. | **Party details** | | | |
| 1.1. | Complainant | §6, `LIT-*` | per complainant | Individual and Institution branches print their own fields. A PoA holder prints as a block beneath its complainant (`POA for Complainant N`); an institution's authorised representative likewise (`Authorized Representative for Complainant N`). The party-in-person affidavit (`LIT-27`) prints here, at its position in the field order |
| 1.2. | Advocate (Complainant) | §7, `ADV-2…4` | per advocate card | Advocates representing the same complainants share one card. `ADV-2` "Advocate for" is **the card's heading**, not a row in it — `Advocate for Complainant 1, Complainant 2`. The card then prints `Full Name` (`ADV-4`) and `Bar Registration` (`ADV-3`) in that order — **the reverse of the field order** — with the names stacked in one column and the numbers in the next, row for row. Section omitted when every complainant is party-in-person |
| 1.3. | Accused | §8, `ACC-*` | per accused | Individual and Institution branches. Police Station (`ACC-13`) is per address and prints beneath its address. An institution's persons responsible (`ACC-14…23`) print under the heading `Persons Vicariously liable for the Institution`, one block per person (`Person 1`, `Person 2`) carrying **all** their fields — name, designation, mobile, email, address and police station. **[OWNER]** Each person responsible prints once, in this block |
| 2. | **Case details** | | | |
| 2.1. | Cheque and return memo details | §9, `CHQ-1…10` | per cheque | Each cheque under `Cheque N`, with the cheque's number in the heading |
| 2.2. | Demand notice details | §10, `LDN-1…11` | per demand notice | Each notice under `Demand Notice N` |
| 2.3. | Jurisdiction and limitation | §11, `JUR-1…12` | bank block once for the case | The bank fields (`JUR-2…5`) print under `Payee (Complainant) Bank Details`. Other pending complaints (`JUR-7`, `JUR-8`) print as a columnar list |
| 2.4. | ADR, prayer and other details | §12, `PRY-1…3`, `PRY-5` | once | Interim Relief and Final Relief print full width, as the user left them |
| 3. | **Evidence** | | | |
| 3.1. | List of witnesses | §13, `WIT-*` | per witness | Whole section omitted when there are no witnesses |
| 3.2. | List of documents | §14, `DCM-*` | one line per uploaded document | Columnar: `S. No.` · `Document Name` · `Natively Digital` (only when `nativelyDigitalColumn` is on, §14). One line per document actually uploaded, in Documents-screen order; a repeated document carries its record's number (`Cheque 2`, `ID Card — Complainant 2`); an optional document not uploaded does not appear. |
| 4. | **Affidavit** | §12, `PRY-4` | once | Full width, as the user left it. Signature block follows (§16.6) |
| — | *appended documents* | §16.7 | | |

Print §4 is the last printed section of the complaint itself; the uploaded documents
follow it.

## 16.5 Cover page — `DOC-03`

**[OWNER]** Centred and stacked, in this order, on the first page above the Synopsis:

| Line | Value |
| --- | --- |
| Court heading | The court heading for the state, as set in [`state-configuration.md`](state-configuration.md) §2. Its values come from the court record. **Never hardcoded** — no court name belongs in the generator |
| Case title | `[first complainant's full name] v/s [first accused's full name]` — **full names**, not first names. **[OWNER]** `+N others` after either side when there is more than one party on it, `N` being the count of parties on that side beyond the first named one (two complainants → `+1 other`; four accused → `+3 others`) — corrects the earlier `& Ors.` wording, which is not what prints |
| Case number | The case's **active number** at the moment of printing. Which number that is, at each stage and in each state, is in [`case-numbers.md`](case-numbers.md). A case has a number from the moment its draft is created, so this line is never empty and needs no placeholder |
| Title of proceeding | **[OWNER]** `Complaint under [the case type's long title]` — the case type is a variable, not a hardcoded string, so the platform can carry more case types than §138 later. Each case type carries two titles: a **short title** for screens (`Complaint under S-138, NI Act`) and a **long title**, the full statutory form, for PDFs (`Complaint under Section 138 of the Negotiable Instruments Act, 1881`) — this line always prints the long title |

**[OWNER]** Before the party names are entered, the case title reads **Untitled case**
while neither side has a name. When only one side has a name, the other side is shown as
a blank line: `[first complainant's full name] v/s _______` or
`_______ v/s [first accused's full name]`.

## 16.6 Signature block — `DOC-02`

**[OWNER]** Printed after the affidavit text, as **placeholders positioned from the
case** — the number of lines and their labels follow the case's signatories, and are not
fixed.

- One signature line **per required signatory**: for each complainant, whichever of the
  complainant, their PoA holder, or the institution's authorised representative is the
  signatory for that complainant; plus each signing advocate, at least one per
  represented complainant.
- Each line prints the rule, then the **signatory's name**, then their role and which
  complainant they sign for — `PoA holder for Complainant 2`, `Advocate for
  Complainant 1`.
- Lines lay out two to a row, left and right, and wrap to further rows as the count
  requires.
- A clerk is never a signatory (`ROLE-08`).
- Signing itself, and what invalidates signatures, is §18 (`SIG-*`) and `LIFE-13` — the
  PDF only has to leave the right number of correctly labelled places.

## 16.7 Appended documents — `DOC-07`

After the complaint, the page **`Documents uploaded by the Complainant.`**, then every
uploaded document appended in the print §3.2 order. A document appended here is the file
as uploaded; the PDF does not stamp, annotate or re-render it — except the signature
placed on its last page where the signing method allows it (§18.1). Exception: the ID card
(`DCM-9`, `DCM-10`) — see §14 for its court-only visibility, still open how that's
reconciled with a single generated PDF.

## 16.8 Where the printed document differs from the flow

The PDF is not a print-out of the screens. A developer who assumes screen order and print
order are the same will get it wrong in the places below, and nowhere else.

**[OWNER]** Every Case details screen prints as exactly **one** section, in the screen's
own field order (§9→2.1, §10→2.2, §11→2.3, §12→2.4). No screen splits across several
print sections, and no screen's own field order is disturbed, anywhere in Case details. Two structural exceptions
remain, plus the Party details exception below — none of them a field reordering:

| Form screen | Print sections |
| --- | --- |
| §14 Documents | **print §3.2** the list, **and** the appended files after print §4 — one screen feeds two places in the document. This one can't be merged: the files are physical attachments that must sit at the end, not inline in the body |
| §15 Synopsis (auto-generated) | the **first page**, before print §1, drawing fields from most of the other screens. Synopsis isn't collected on any screen at all — it exists only as a generated summary — so "collection order" doesn't apply to it; it stays first by deliberate choice, as the reader's entry point |
| §6 Litigant | **print §1.1**, including the party-in-person affidavit (`LIT-27`). The case's main affidavit (`PRY-4`) is its own screen (§5, screen 10) and prints as **print §4** — so the document carries two affidavits, sections apart. These are two different fields, not one field split in two, so there is nothing to merge here |

**[OWNER]** The oath (§18.2) is a recorded video taken at signing, not a form field, and
does not appear anywhere in the printed complaint.

**Fields that do not print as their own row.**

| Field | How it prints |
| --- | --- |
| `ACC-13` Police Station | Inside its address's cell, beneath the address — not as a separate cell (§16.2) |
| `JUR-2…5` payee bank details | Collected per cheque as needed, printed **once** with the cheque numbers in the block heading when several cheques share an account |
| `ADV-2` Advocate for | Becomes the **card's heading** (`Advocate for Complainant 1, Complainant 2`), not a row |
| `ADV-4` / `ADV-3` | The card prints `Full Name` before `Bar Registration` — **the reverse of the field order**, and the only place §16.4 overrides `DOC-01` rule 2 inside a section |
| `ACC-14…23` persons responsible | One block per person under a group heading, with every field — not a two-column name-and-designation list. **[OWNER]** Each person prints once, in this block |
| `LIT-9` / `LIT-16` current address | When the answer above is `Yes` the form hides it, so nothing prints. The question printing `Yes` is what tells the reader why |

**Printed, but not a form field at all.** The generator sources these from somewhere
other than the field tables, and a developer looking for them in `E-Filing Fields.xlsx`
will not find them:

| Printed | Source |
| --- | --- |
| Court heading | the state's court heading (§16.5) |
| Case title | composed from the party names, with `+N others` (§16.5) |
| Case number | the case's active number (§16.5) |
| `Complaint under Section 138 of the Negotiable Instruments Act, 1881` | the case type's long title (§16.5) — not a fixed string; varies with the case type once more than §138 is live |
| Synopsis jurisdiction line — "[branch] - complainant's bank branch" | composed: the branch, plus whose branch it is, derived from `JUR-1` |
| `Duration of delay` | computed from the cause-of-action and filing dates (`JUR-11`) |
| Repeat numbering — `Cheque 2`, `Accused 1`, `Address 2`, `S. No.` | the generator's own counters |
| `Natively Digital` | the per-document attribute under the `nativelyDigitalColumn` config (§14); absent when the config is off |
| Signature names and roles | derived from the parties, their PoA holders and representatives, and their advocates (§16.6) |
| `Documents uploaded by the Complainant.` | fixed string on its own page (§16.7) |

**Collected, never printed.** Only the missing-contacts declaration, which is recorded as
backend data and never reaches the case file (§8).

## 16.9 The filled sample

[`complaint-pdf-worked-example.pdf`](efiling-reference/complaint-pdf-worked-example.pdf),
built by `efiling-reference/build_sample.py`.

A filled sample PDF accompanies this handover: **the complaint as it actually comes
out** — eight pages, real typography, the three-column grid, the page breaks where they
fall. It was produced by applying §16.1–§16.8 to one invented case, so it shows the rules
rather than restating them.

**It is not the specification.** It is derived from §16.1–§16.8, not the other way round.
If it disagrees with them, they win and the sample is the thing to regenerate. It renders
one case, so **absence from it means nothing** — a field's behaviour comes from its row
in §6–§15, not from whether it appears in the sample.

**The data is invented.** Every name, address, phone number, amount, cheque number, IFSC
code and date in it is made up, and the case does not exist. It is not a filing, not a
template to file from, and nothing in it should be copied into a real document.

**The case it renders**, chosen to exercise the awkward parts:

| | |
| --- | --- |
| Complainants | two — an individual who has given a Power of Attorney, and a private limited company with an authorised representative |
| Advocates | three, all on one card, acting for both complainants |
| Accused | two — an individual with two addresses (one without a police station), and a partnership firm with two persons vicariously liable |
| Cheques | two, drawn the same day on the same account, the second answering `Yes` to "bank details same as previous cheque?" |
| Demand notice | returned undelivered, and part payment made against the cheques |
| Other proceedings | one pending between the same parties |
| Limitation | filed 13 days beyond one calendar month, so delay condonation applies |
| Witness | known by designation, not by name — so `Full Name` prints `-` |
| Optional fields | several left blank, printing `-` per `DOC-01` rule 4 |

**What to look at in it:**

- **Page 1** — the case title reads `Anilkumar Sasidharan +1 other v/s Devadas Nair +3
  others`, and the cover's title of proceeding is the case type's long title (§16.5). The
  prayer row prints the whole Final Relief field, as §16.4 requires.
- **Pages 2–4** — `Is current address same as permanent? / Yes` with no current address
  printed after it (`DOC-01` rules 2 and 3 together); `Number of advocates / 3` printing
  as an ordinary row; the authorised representative's long labels wrapping inside their
  column; police stations printing beneath their addresses; the two persons vicariously
  liable printing once each, under the firm.
- **Page 4** — `Bank details same as previous cheque? / Yes` on cheque 2, inside §2.1
  Cheque and return memo details; Nature of debt printing first in §2.2 Demand notice
  details, where the screen collects it; the not-delivered branch of the demand notice and
  the part-payment rows.
- **Page 5** — one bank block for both cheques in §2.3, followed by the pending complaint
  and the delay rows; §2.4 ADR, prayer and other details.
- **Pages 6–7** — the list of documents, with one vakalatnama for each complainant; four
  signature lines, because Complainant 1 signs through a PoA holder, Complainant 2
  through its authorised representative, and each needs an advocate.

If a rule in §16.1–§16.8 changes, the sample is the thing to regenerate — it is an
illustration, not a build artefact, and §16.1–§16.8 are complete enough to rebuild it
from, which is the point of them.

---

# 17. Prefilled text templates (verbatim, `Templates (1).pdf`)

**[OWNER]** All prefilled rich-text fields are **editable; the blanks (`___`) are for
the user to fill.** Texts 1, 2, 4 and 5 are each the starting text of that field's
template, one for all users ([`templates.md`](templates.md) §5.1).

**1. Affidavit** (→ `PRY-4`, the Affidavit screen):

> I am the complainant / authorised representative of the complainant in the above case
> and am fully acquainted with the facts and circumstances of the case. I am competent
> and authorised to swear to this affidavit. The accused issued the above cheque in
> discharge of a legally enforceable debt or liability. It has been dishonoured due to
> insufficiency of funds. A demand notice has been issued to the accused, but she/he has
> failed to make the payment due under the cheque. All other requirements under Section
> 138 of the Negotiable Instruments Act, 1881 have been complied with.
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

Note: the text hard-codes "insufficiency of funds" and cites BNSS 2023. **[OWNER]** no
automatic variance — **the user edits the text** where the return reason or the
applicable code differs.

**2. Affidavit for appearing as party in person** (→ `LIT-27`):

> I request permission to appear and argue in person, as a party in person. By
> educational qualifications I am a _______. I have not engaged any advocate for this
> case. I give an undertaking that I will maintain decorum of the Court and will not use
> or express objectionable and unparliamentary language or behavior during the course of
> hearing in the Court premises or in any pleadings. Kindly grant me permission to
> appear in person and conduct the proceedings.

**3. Declaration for unavailability of accused's contact details** (→ §8; recorded as
backend data, not added to the case file **[OWNER]**):

> I confirm that I don't have any knowledge of the electronic contact details of the
> accused. I confirm that I am unable to locate these contact details with reasonable
> effort.

**4. Interim Relief** (→ `PRY-2`):

> It is, therefore, most respectfully prayed that this Hon'ble Court may be pleased to:
> Direct the Accused to pay interim compensation to the Complainant under Section 143A
> of the Negotiable Instruments Act, 1881, during the pendency of the trial, of a sum
> not exceeding 20% of the cheque amount i.e. Rs. ______________, within 60 days of the
> order or such further period not exceeding 30 days as this Hon'ble Court may allow for
> sufficient cause shown.

**5. Final Relief** (→ `PRY-3`):

> It is most respectfully prayed that this Hon'ble Court may be pleased to:
> (a) Take cognizance of the offence committed by the Accused under Section 138 of the
> Negotiable Instruments Act, 1881;
> (b) Issue process/summons against the Accused and direct him/her to appear before this
> Hon'ble Court;
> (c) Upon trial, convict and sentence the Accused under Section 138 of the Negotiable
> Instruments Act, 1881, to imprisonment for a term which may extend to two years, or
> with fine which may extend to twice the amount of the cheque, or with both;
> (d) Direct the Accused to pay compensation to the Complainant under Section 395 of the
> Bharatiya Nagarik Suraksha Sanhita, 2023, equivalent to the cheque amount along with
> interest ______% per annum from the date of dishonour;
> (e) Grant such other and further relief(s) as this Hon'ble Court may deem fit and
> proper in the facts and circumstances of the case.

---

# 18. Signing — `SIG`

**[OWNER]** Two terms, kept apart. **Digital signing** is the broad term: signing in
the system by any method — mobile OTP, DSC or Aadhaar e-sign. **E-sign** means
**Aadhaar-based e-signing** only, and is one of those methods. Methods:
[`signing-methods.md`](signing-methods.md).

- `SIG-09` **[OWNER]** — **where the signature is placed depends on the signing method**
  the signatory uses (§18.1). If the method allows it, the signature is placed on
  every document — the complaint and each attached file; otherwise, once. This changes
  only where the signature appears, not how signing is done: modes, signatories,
  verification and every other rule in this section are the same either way.
- `SIG-01/02` — mode choice: **digital signing** or **upload a physically signed copy**;
  more modes later — don't hard-code a binary. **[OWNER]** Upload is a fallback for when
  digital signing has not worked, not an equal choice: it is reached from the digital
  signing step ("Unable to sign digitally?"), not offered beside it.
- `SIG-10` **[OWNER]** — **upload must be justified.** Before the upload opens, the filer
  picks why digital signing did not work: the OTP didn't arrive · the DSC isn't working ·
  another party can't sign digitally (offered only where there are other signatories) ·
  the signing service isn't responding · something else. The reason and its time are recorded
  with the signing and **shown to the scrutiny officer** (`SCR-15`,
  [`scrutiny-registration.md`](scrutiny-registration.md)).
- `SIG-03` — required signatories: **every complainant** (or their PoA-holder) **and one
  advocate for each complainant**.
- `SIG-04` **[OWNER]** — all parties use the same mode. **Requirement**, not a
  limitation.
- `SIG-05` **[OWNER]** — **every signatory's mobile number is verified.** In digital signing
  mode this happens as part of signing: the party opens the signing link sent by SMS to that
  number, or logs in with it, and either verifies the number — no separate OTP. In
  upload mode nothing does that, so it is done separately: the uploader collects all
  wet signatures beforehand, and **each complainant confirms with an OTP sent by SMS
  to their number, entered on the uploader's screen** (§18.3). Where a complainant signs
  through a PoA holder, or is an institution, the PoA holder or the authorised
  representative confirms instead, with their own number. Advocates do not confirm. The
  upload counts as fully signed only when the document is uploaded **and every one of
  them has confirmed**.

  *A complainant with a PoA holder is not asked, because a PoA is usually given when the
  complainant cannot act themselves. Their own number is then not verified (`Q-9`).*
- `SIG-06` — digital signing is individual; the case advances when all have signed and every required oath is in (§4). **[OWNER]**
  **no mandated signing order.**
- **[OWNER]** — **parties cannot change mid-signing**: changing them requires going back
  to edit, and **any edit invalidates all signatures and oaths** (`LIFE-13`); after a
  send-back, oaths follow `OTH-5` instead.
- **[OWNER]** — **a new complainant's account is created at signing**: in digital signing
  mode when they sign in with the number entered for them; in upload mode when their OTP
  is confirmed (`SIG-05`). What follows at their first sign-in is in
  [`account-creation.md`](account-creation.md), Implicit account creation at signing
  (`REG-62`, `REG-63`).
- `ROLE-08` — clerks cannot sign digitally, by any method; enforce server-side.
- `SIG-07` **[OWNER]** — **re-signing after a send-back is the same signing step as at
  filing.** Once the filer has made the corrections asked for at scrutiny or
  registration and proceeds to sign (`LIFE-13`), the case goes through this section
  exactly as it did at e-filing — same mode choice, same signatories, same rules
  (`SIG-01` to `SIG-06`, `ROLE-08`). Nothing carries over from the earlier round:
  every edit invalidates all signatures, so every required party signs again. The one
  exception is the oath, which is not recorded again unless it was flagged (`OTH-5`).
- `SIG-08` **[OWNER]** — where the state requires an oath (`OTH-2`), the oath is
  recorded for each complainant — with their digital signature, or on their own device in upload mode — by whoever
  signs for them — the complainant, their PoA holder, or an Institution's authorised
  representative (`OTH-3`, §18.2).
- `SIG-12` **[OWNER]** — **signatures do not outlast a change in limitation.** A case
  waiting for signatures has no time limit. But if it waits so long that its limitation
  changes (for example, it is now beyond one month from the cause of action, `JUR-11`),
  every signature and oath already given is invalidated and the case goes back to draft.
  *Low priority: in our years of operation in Kerala this has never happened, so it is an
  edge case that can be handled later.*

Digital signing provider selection, failure modes, retry/timeout: left to engineering at
integration time (with §19's gateway equivalents).

## 18.1 How the signature is affixed

| Where | When |
| --- | --- |
| **Every document** — the complaint on its affidavit page, each attached file on its last page | The signing method allows it |
| **Once** — on the affidavit page, covering the whole case file | Otherwise |

Which methods exist, which allow each, and how they are switched on per state:
[`signing-methods.md`](signing-methods.md).

## 18.2 Oath — `OTH`

**[OWNER]** The oath is **not a section of the filing form**. It is recorded during
signing, and only in states that require it.

| ID | Requirement |
| --- | --- |
| `OTH-2` | **Per state.** `oathRequired`, set per state, on or off. When off there is no oath anywhere: nothing is asked at signing and nothing is shown at scrutiny. **[OWNER]** On in Gujarat; off in Kerala and Punjab & Haryana. |
| `OTH-3` | **Asked at signing.** When a complainant signs digitally, the flow asks them to record the oath as part of that step. In upload mode the oath is recorded on the person's own device, through the link sent to them by SMS (§18.3), not on the uploader's screen where the OTP is entered (`SIG-05`). The OTP and the oath can be done in either order. One oath per complainant record (same complainants as §6); for an Institution complainant the authorised representative takes it, and **for a complainant who signs through a PoA holder, the PoA holder takes it**. Advocates and clerks do not record an oath. `[DERIVED]` a complainant's signature or confirmation is not complete until their oath is recorded. |
| `OTH-4` | **Shown at scrutiny.** Each oath video is shown to the scrutiny officer, who can play it and flag it as an error, one oath at a time (`SCR-14`, [`scrutiny-registration.md`](scrutiny-registration.md)). |
| `OTH-5` | **Not re-recorded on correction unless flagged.** When the filer signs again after a send-back (`SIG-07`), the oath is asked for again only for the complainants whose oath video was flagged as an error at scrutiny, unless the filer kept it as filed ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-18`). Otherwise the recorded oath carries over — including after a registration send-back, which opens everything for editing but flags nothing. |

The step shows the oath wording for the complainant to read aloud on camera, so nothing
has to be remembered before recording.

> I solemnly affirm that the contents of this complaint, and everything I have stated
> in support of it, are true to the best of my knowledge and belief, and that I have
> not concealed anything material to this case.

**[GAP]** this wording is a placeholder — a religion-neutral affirmation in the shape of
the Oaths Act, 1969 forms, not a verified, court-prescribed script. Confirm the exact
required wording (and whether an oath/affirmation choice is needed, per that Act) before
this ships.

**[OWNER]** The oath is **recorded, never uploaded**: it is taken live through the
device's camera in the signing step. There is no option to upload a video recorded
elsewhere.

| ID | Field | Type | Validation |
| --- | --- | --- | --- |
| OTH-1 | Oath video | Recorded in the browser through the device's camera — no file upload | **Mandatory where `oathRequired` is on.** Recording stops at 2 minutes |

The oath is a separate act from the affidavit (§14b). It is not part of the `DCM`
document list and not appended to the complaint PDF (§16.7) — a video cannot be embedded
in a printed document. It is stored with the case file and appears in the case's
Documents view.

## 18.3 Signing SMS — `SIG-11`

Which SMS a signatory gets follows from the signing mode (`SIG-01/02`) and whether the
state requires an oath (`OTH-2`). The wording is in the master **Notifications** table
(§20.1) — four rows: digital signing and upload, each with and without the oath. The
table names the digital signing rows "e-sign"; they cover every digital signing method.

- Advocates never record an oath, so they always get the *without oath* row. In a state
  with the oath, each person who has to record one — complainant, PoA holder or
  authorised representative — gets the *with oath* row: at
  filing, and after a send-back only if their oath is to be recorded again (`OTH-3`, `OTH-5`). There
  is no separate refiling SMS.
- **[OWNER]** In upload mode the SMS carries the OTP, which is entered **on the
  uploader's screen** (`SIG-05`), and a link to the case file. Where the person has an
  oath to record, they record it **on their own device** — a phone, or a laptop or
  desktop with a webcam — through that link (`OTH-3`). In digital signing mode the link or
  login itself verifies the number (`SIG-05`), so the digital signing SMS carries no OTP.
- Each template has to be registered on the DLT platform before it can be sent.

---

# 19. Payment — `PAY`

Payment is taken **upfront**: filing fees and upfront process payments are paid before
the case goes to Scrutiny. This section sets out how. What is charged — every fee head,
amount, condition, cap, slab, process rate and remittance account, per state — is owned
by [`payment-logic.md`](payment-logic.md), including the rule that Parties in Person are
never counted as advocates (`PMT-02`).

## 19.1 Case filing fees

The fee heads and amounts for each state are in [`payment-logic.md`](payment-logic.md) §3.

## 19.2 Upfront process payments

Whether upfront process payment is on in a state, which process types it offers, their
rounds, defaults and what is charged are in [`payment-logic.md`](payment-logic.md) §2 and
§3. Where it is off, this section does not apply and the step is not shown (`PMT-06`).

Everything in this section is decided **per accused, independently**. What is chosen
for one accused says nothing about the others; a case with three accused makes the
choice three times, and the bill states each one separately.

### 19.2.1 Rounds

`PAY-10` For each accused, the filer chooses how many rounds of each process to pay for
upfront. The number must be within the state's rounds payable upfront
([`payment-logic.md`](payment-logic.md) §3). If the lowest allowed is 0, the filer can
skip that process. If it is 1 or more, the filer must pay for at least that many, for
every accused. For example, Kerala allows 1–4 summons rounds, so each accused needs at
least one.

`PAY-11` The default rounds for each process type are the state's
([`payment-logic.md`](payment-logic.md) §3). A default may depend on the case — for
example, Kerala's notice defaults to 1 round when Delay Condonation applies, otherwise 0.
Like `REF-04` ([`scrutiny-registration.md`](scrutiny-registration.md) §8), such a default
is evaluated **against the clock at the time the bill is drawn**, not cached from an
earlier draft — a filing that attracts the DCA during a correction cycle attracts the
notice round with it. The filer may still change a default, within `PAY-10`.

### 19.2.2 Addresses

`PAY-12` **[OWNER]** Every process is charged per address. For each process paid
upfront, the filer selects which of **that accused's** addresses it goes to, at least
one. Its court fee and any channel fee are each charged once per selected address, per
round.

`PAY-13` The payment screen must state the multiplication on every line — rate ×
addresses × rounds — even where a factor is 1, so the filer can see what adding an
address or a round would cost before doing it.

### 19.2.3 Channel fee

A channel fee is what a delivery channel charges, apart from the court fee. Only e-Post
has one, and e-Post comes after launch ([`process.md`](process.md) `FEE-02`, §13.1).

`PAY-14` No channel fee is collected at launch.

`PAY-15` **[OWNER]** Once a channel with a fee is available, the filer may pay its
channel fee upfront, separately from the court fee. The rounds they may choose and the
default are the state's, per process type ([`payment-logic.md`](payment-logic.md) §3);
it is expected to be optional everywhere (`PMT-11`). The fee is charged per selected
address, per round. The amount comes from the fee service
([`process.md`](process.md) `FEE-03`). A channel fee not paid upfront is charged when
the court issues the process (`FEE-05`, `FEE-06`).

### 19.2.4 What prepayment buys

When the court later orders a pre-paid process, one is generated **per selected
address** and **no pending payment task is created**. Anything not prepaid is charged
later, if and when the court orders that process.

## 19.4 Resubmission

`LIFE-12` (§4): recalculate; **increased → extra amount collected; decreased → no
automatic refund**, but the system later **auto-generates a refund note** the filer
uses to claim the refund. Payment-affecting fields `[DERIVED]`: cheque amounts (slab),
advocate count, complainant count (caps), DCA attaching, added addresses (process
fees). Balance collection is already built in the current system — confirm reuse.
Payment failure, timeout, reconciliation: left to engineering at integration time.

---

# 20. Pending tasks, notifications and events

## 20.1 Pending tasks, notifications and events

The filer's pending tasks for signing and payment, as a live view of the master Pending
Tasks list. The action that changes a case — signing, paying — also creates and closes
these tasks, in the same transaction; tasks never move the case. A sign task can close
without the case changing stage, when that person's signature is no longer needed.
Task attributes and the status lifecycle are in `pending-tasks.md`; the
court-side tasks and the correction task are in [`scrutiny-registration.md`](scrutiny-registration.md) §5.

```superhuman-view
name: Pending tasks (Citizen-Side) — E-Filing
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("efiling")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=efiling -->

*Copy of the rows tagged `efiling` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Task name | Due | Created when | Closed when | Users | Category | Link to workflow | Visibility | Action label |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Sign case file for {case name} | +0 days | The user filing the case selects the e-sign mode of signing. | (1) The user completes the signature. (2) The user's signature is no longer needed (if there were an advocate and another advocate signed for the litigant they represent). (3) The case file is moved back to the draft stage. | Specific user whose signature is needed | Sign | Opens the case file signing page. For a complainant in a state that requires the oath, the same page asks them to record it (`OTH-3`). | Same side of case | Sign |
| Complete payment for {case name} | +0 days | All signatures for the case file are completed. | The payment is completed. | All the users on the complainant side | Pay | Opens the payment modal | Same side of case | Pay |
| Record oath for {case name} | +0 days | The filer uploads a physically signed copy of the case file, in a state that requires the oath (`OTH-2`). One task for each complainant, PoA holder or Institution's authorised representative whose oath is due (`OTH-3`). | The person records their oath. The case file is moved back to the draft stage. | Specific user whose oath is due | Sign | Opens the case file signing page at the oath step (`OTH-3`). | Same side of case | Record oath |

<!-- master-table-copy:end -->

The notifications this module triggers, as a live view of the master Notifications
table. Do not invent notification copy — the master table is the source of truth and
the place to edit it.

```superhuman-view
name: Notifications — E-Filing
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("efiling")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=efiling -->

*Copy of the rows tagged `efiling` in the master Notifications table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Trigger | Recipients | Content | Live | Channels | States |
| --- | --- | --- | --- | --- | --- |
| User opts for Aadhaar signing for the case file | All users required to sign the case file | `Case file {#casenumber} is pending your signature. Log in at {#link} to sign. - {#courtsignature}` | Yes | Email, SMS | P&H, Gujarat |
| User opts for "Upload signed copy of the case file" and triggers verification OTP | Complainant, POA holder or Institution's authorised representative whose mobile number is being verified | `Use OTP {#otp} to verify your mobile number and complete case filing for {#casenumber}. Log in at {#link} to view the case file - {#courtsignature}` | Yes | SMS, Email | P&H, Gujarat |
| User opts for Aadhaar signing for the case file, in a state that requires the oath | Each complainant (or Institution's authorised representative) who must record the oath | `Case file is pending your oath and signature. Login or use link {#link} to record your oath and sign. Keep a camera ready. - {#courtsignature}` | Yes | SMS, Email | Gujarat |
| User opts for "Upload signed copy of the case file" and triggers verification OTP, in a state that requires the oath | Complainant, POA holder or Institution's authorised representative whose mobile number is being verified and who must record the oath | `Share OTP {#otp} with the person filing case {#casenumber} to verify your number. Record your oath at {#link}. Keep a camera ready. - {#courtsignature}` | Yes | SMS | Gujarat |
| All signatures and oaths are in, and the case moves to Pending Payment | All users on the complainant side | `Payment for case {#casenumber} is pending. The case will be filed only after payment. Log in at {#link} to pay. - {#courtsignature}` | Yes | SMS, Email | P&H, Gujarat |
| Case is filed (payment completed; the case goes to scrutiny) | All users on the complainant side | `Case {#casenumber} has been filed and is pending scrutiny. - {#courtsignature}` | No | In-app | P&H, Gujarat |

<!-- master-table-copy:end -->

The case-timeline events this module raises, from the master Events/Case Updates table:

```superhuman-view
name: Events — E-Filing
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("efiling")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=efiling -->

*Copy of the rows tagged `efiling` in the master Events/Case Updates table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Category | Event | Link to | Associated entity | Details |
| --- | --- | --- | --- | --- |
| Filing | Case Filed | N/A | Case | This occurs once everyone has signed and payment is made |

<!-- master-table-copy:end -->

All three tables are the single source of truth. A downloaded copy of this document is a
snapshot of them.

---

# 21. Open questions — `Q`

Items pending delivery:

| # | Item | Blocks |
| --- | --- | --- |
| Q-1 | Pending references (owner will supply later): Event List (Coda), "PUCAR Integrations" | §19, §20.1 |
| Q-8 | **Police station lists for Gujarat and Punjab & Haryana**, for `JUR-5`, `JUR-6a`, `ACC-13`, `ACC-23` and `WIT-8` | The police station dropdowns in those states |
| Q-9 | **How to catch a wrong number for a complainant who signs through a PoA holder.** In upload mode only the PoA holder confirms by OTP (`SIG-05`), so the complainant's own number (`LIT-3`) is never verified | Nothing now; to be fixed later |

**Left to engineering at integration time** (owner): payment failure/timeout/
reconciliation; digital signing provider, failure modes, retry; gateway and digital signing integration
specs; complaint-PDF regeneration mechanics.

**Not covered by any source**: data model; API contracts (incl. idempotency on
payment/signing); MDMS schemas/ownership; NFRs (upload limits, audit logging — likely
legally required, retention); test scenarios; migration of
in-flight cases; Aadhaar storage/masking (viewer restriction now decided, §14 — the
enforcement mechanism is not); bulk filing; accused-side experience after registration
(narrowed by the same §14 decision, otherwise still open).

---

# 22. Interaction patterns from the prototype

All `[PROTO]` (`Pucar-Dristi-2.0` @ `feature/e-filing-new`); backend seams in
`apps/dristi-app/src/lib/filing/README.md`. The prototype predates several owner
decisions: it free-navigates (now hard-gated), never gates preview (now gated on
mandatory+validations), lets the cause-of-action date be typed (spec: uneditable), uses
an explicit IFSC fetch button (spec: automatic). Its fee dialog was rebuilt to §19.2
on 2026-09-03 and now matches it.

- **Upload-first intake**: documents requested up front (per-cheque and per-party
  cards); dropped files fill empty required slots in order; six types are machine-read
  with real progress. Outcome copy: low confidence is a signal, not the outcome — any
  fields filled reads as success ("Read · 7 fields filled in your form"); only zero
  fields + low confidence reads as failure with Re-upload. Intake never blocks; the
  Documents section is the hard gate.
- **Machine-read provenance (core pattern)**: a prefilled-unedited field carries a
  review marker (dashed border, "Machine filled, not yet verified"); clicking opens the
  **source panel** — the uploaded page with the read region spotlighted, an editable
  value box, document chips, Replace/Open-original. Any edit retires the marker
  permanently. Extraction writes only into empty machine-owned fields; removing a
  document takes back only untouched values. No design-system primitive exists yet
  (open DS request).
- **Autosave/resume**: clone → apply → recompute derived documents → debounced write
  (300 ms), flushed on tab-hide; indicator shows the real write state. `lastStep`
  follows the URL; "Continue draft" resumes in place.
- **Repeatable entities**: tabs for heavy records (status dot, meta, remove disabled at
  one record, confirm dialog naming what is lost); inline lists for light rows
  (contacts, addresses); advocates as stacked cards.
- **Validation posture**: advisory by default — warnings never block (non-funds return
  reason "Check that S-138 still applies", limitation state, blurry-scan detection,
  lookup failures that hand fields back for typing). PIN lookup auto-fills district/
  state only into blank or previously PIN-filled fields, silent on failure, politely
  announced. Directory comboboxes accept anything typed.
- **Preview**: synopsis cards with read-only per-section review sheets (entered values +
  source thumbnails) and the composed court document; print is the PDF path.
- **Sign & pay (sandbox)**: signatory rail derived from the case; mode-choice dialog
  stating consequences for other parties; upload mode with per-party phone
  confirmations (now spec, §18); fee dialog with per-line rate × addresses ×
  rounds, priced per accused (§19.2); simulated payment; success dialog with
  generated case number. Every sandbox surface says so in place.
- **Dashboard**: continue-draft cards ("X vs Y", last saved, "Up to `<step>`", % bar),
  discard-draft with confirm, start-a-new-case cards, recently-filed table whose status
  honestly reads "Submitted from this browser — registry status is not connected yet".

---

# 23. Glossary

| Term | Meaning |
| --- | --- |
| DCA | Delay Condonation Application — attaches when filed beyond limitation; carries a fee (§19). |
| LDN | Legal Demand Notice — notice to the accused before filing. |
| MDMS | Master Data Management System — reference data behind dropdowns/config. |
| PoA-Holder | Power-of-Attorney holder; acts and signs on a complainant's behalf. |
| Party-in-Person (PiP) | A complainant representing themselves; never counted as an advocate. |
| Scrutiny | Court-staff defect review before registration — the stage a case enters when payment completes; see [`scrutiny-registration.md`](scrutiny-registration.md). |
| Natively digital | Per-document attribute: born-digital vs scanned. Shown only under the `nativelyDigitalColumn` config (§14). |
| Vakalatnama | The document appointing an advocate. |
| Digital signing | Signing in the system by any method — mobile OTP, DSC or Aadhaar e-sign (§18, [`signing-methods.md`](signing-methods.md)). |
| E-sign | Aadhaar-based e-signing through C-DAC only — one digital signing method, not a synonym for it. |

---

# 24. Enhancements

- **Less re-entry when a complainant is another complainant's PoA holder.** Today the
  filer enters that person's details twice: once as a complainant, and again in the
  other complainant's PoA fields (`LIT-11…16`), with their ID card uploaded again as the
  PoA holder's (`DCM-10`). In a later version this will be simplified, if this turns out
  to happen often enough.
- **The filing deadline when its last day is a court holiday.** In a later version, when
  the last day of the one month to file (`JUR-11`) is a court holiday, the deadline moves
  to the next day the court is open, and a complaint filed on that day is not late
  (Section 4 of the Limitation Act, applied by the courts to complaints under Section 142
  of the Negotiable Instruments Act). A court holiday is a Sunday, a Saturday when the
  registry is closed, a public holiday or a holiday of that court. Holidays before the
  last day do not extend the deadline.

## Change log

- v50.67 — 2026-12-31; §24 Enhancements: the filing deadline (`JUR-11`) moving to the next day the court is open when its last day is a court holiday, as in [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) §12.
- v50.66 — 2026-12-24; §13: every witness added during e-filing is tagged with the complainant's side, linked to view-case `PTY-40`.
- v50.65 — 2026-12-24; **a cheque returned as "Exceeds arrangement" raises no warning** (`CHQ-10`, §9): the warning shows only when the return reason is neither "Funds insufficient" nor "Exceeds arrangement", since Section 138 covers both. Owner decision, 2026-12-24.
- v50.64 — 2026-12-23; **gender is mandatory for an individual complainant** (`LIT-5a`, no longer optional) **and asked for each individual accused and each person responsible for an institution accused** (`ACC-2a`, `ACC-14a`, new, §8). Owner decision: CIS requires gender for each individual party ([`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md) `CIF-17`, `CIF-21`). The list of personal fields that print (§16.1) includes the new fields.
- v50.63 — 2026-12-22; **an accused, an accused institution's person responsible or a witness can have any number of mobile numbers and emails** (`ACC-6`, `ACC-7`, `ACC-16`, `ACC-17`, §8; `WIT-5`, `WIT-6`, §13). Owner decision, given in reply to [dristi-be issue 524](https://github.com/pucardotorg/dristi-be/issues/524) item 14.
- v50.62 — 2026-12-17; **the prefilled fields come from templates** ([`templates.md`](templates.md) §5.1): `LIT-27`, `PRY-2`, `PRY-3` and `PRY-4` are pre-populated from their template and can be reset; §17's texts 1, 2, 4 and 5 are the starting text of each template.
- v50.61 — 2026-12-12; the owner decisions log (was §20.2) is merged into this change log: each decision is its own entry, by date, with its batch number; batches 2–4 have no date and sit after batch 1. §20 is now Pending tasks, notifications and events. The scrutiny and registration decisions are in the change log of [`scrutiny-registration.md`](scrutiny-registration.md#change-log). No decision was reworded.
- v50.60 — 2026-12-10; §16.5: the case title reads **Untitled case** while neither side has a name, and a blank line stands in for a side whose name is not entered yet. Version history moved from the Status line to this change log.
- v50.59 — 2026-12-04; `Q-6` answered: the oath is required in Gujarat only (`OTH-2`).
- v50.58 — 2026-12-04; the oath counts as part of the signature: going back to edit before filing invalidates oaths as well as signatures (§18), and so does a change in limitation (`SIG-12`); after a send-back, `OTH-5` still applies.
- v50.57 — 2026-12-04; a flagged oath the filer keeps as filed is not recorded again, and gets no *with oath* SMS (`OTH-5`, §18.3; [`scrutiny-registration.md`](scrutiny-registration.md) `SCR-18`).
- v50.56 — 2026-12-04; `SIG-06`: the case advances when all have signed and every required oath is in; §18 account creation at signing now links [`account-creation.md`](account-creation.md) (`REG-62`, `REG-63`) for what follows at first sign-in.
- v50.55 — 2026-12-04; `SIG-05`: in upload mode each complainant confirms by OTP — or their PoA holder or an institution's authorised representative instead; advocates do not confirm. New open question `Q-9`: a complainant's own number is not verified when a PoA holder signs for them.
- v50.54 — 2026-12-04; §4: the case moves on from Pending Signature only once all signatures and oaths are in, whether signed digitally or uploaded, at filing or in the correction loop; **Record oath** is its own action in Pending Signature, since it can come last.
- v50.53 — 2026-12-04; §4: Proceed to Sign from Pending Correction needs every scrutiny flag answered ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-18`).
- v50.52 — 2026-12-04; §16 complaint PDF: only the current version is shown; every signed version is stored and never deleted, for audit or on request; unsigned versions are not kept.
- v50.51 — 2026-12-04; **in upload mode the OTP is entered on the uploader's screen** (`SIG-05`, §18.3); the oath is still recorded on each person's own device, through the SMS link, and the OTP and the oath can be done in either order (`OTH-3`, `SIG-08`).
- v50.50 — 2026-12-04; `SYN-13`: the complainant's bank branch exists only when `JUR-1` is Yes.
- v50.49 — 2026-12-04; `Q-7` closed: the cause of action (`JUR-9`) stays the date of service + 16 days.
- v50.48 — 2026-12-04; `DOC-03` cover page: the case number line prints the case's active number and links [`case-numbers.md`](case-numbers.md) for which number that is per stage and state; it no longer names the filing and registration numbers itself; the cover's variables table says the same.
- 2026-12-04 — owner decision: in upload mode each party's OTP is entered on the uploader's screen; the oath is still recorded on each person's own device, through the SMS link, before or after the OTP. Supersedes batch 14's OTP on the party's own device.
- v50.47 — 2026-12-03; **non-delivery reasons listed** (`LDN-8`), copied from the MDMS sheet; `JUR-5` links Kerala's police station codes.
- v50.46 — 2026-12-03; **police station lists for Gujarat and P&H are an open question** (`Q-8`, new); `JUR-6a`, `ACC-13`, `ACC-23` and `WIT-8` use the same police station list as `JUR-5`; `Q-1` no longer waits on the MDMS sheet, which has been received.
- v50.45 — 2026-12-03; **modes of service listed** (`LDN-3`): six values.
- v50.44 — 2026-12-03; **nature of debt listed** (`LDN-1`): six values, the last being Other liability, which shows `LDN-1a`.
- v50.43 — 2026-12-03; **cheque return reasons listed** (`CHQ-10`): eight values in the wording of the RBI's cheque return reason codes (CTS procedural guidelines, Annex VII); the warning now names "Funds insufficient", the list's value, in place of "Insufficient Funds".
- v50.42 — 2026-12-03; **institution types follow the MDMS sheet** (`LIT-17`): its 11 types, plus Bank and NBFC; Proprietorship, Partnership firm, LLP and Society / trust are replaced by the sheet's names, and Society / trust is no longer listed. `ACC-4` (accused) takes the same values.
- v50.41 — 2026-12-03; `Q-1` no longer lists the notifications master file (it is the master Notifications table, §20.1); the batch 17 decision now says "two notifications", with channels and wording in that table.
- v50.40 — 2026-12-01; new open question `Q-7` (§21): the date of cause of action in `JUR-9` is to be confirmed.
- v50.39 — 2026-12-01; **the synopsis shows an institution accused's persons responsible under it**, with name and designation (`SYN-2a`, §15), as the complaint PDF does (§16.4 row 1.3); they are not listed again as their own accused.
- v50.38 — 2026-12-01; **the date of cause of action is the date of service + 16 days**, the day after the 15 days to pay run out (`JUR-9`; it was service + 15). A complaint filed on the last day of the one-month deadline is no longer shown as late. The legal basis is under the §11 table.
- v50.37 — 2026-11-30; §16.5: the cover's first line is the **court heading**, set per state in state-configuration.md §2, in place of the court name; the §16.8 source table follows.
- v50.36 — 2026-11-28; **wording only, no change to what prints**: the print notes in §16.4 (rows 1.2, 1.3, 2.1, 2.2, 2.3, 2.4, 3.2) no longer repeat the general print rules of §16.1.
- v50.35 — 2026-11-28; **each person responsible prints once in the complaint PDF**, in the block under their institution (§16.4, §16.8, §20.2). **The filled sample is regenerated** (§16.9) to the current rules, from a script kept next to it (`efiling-reference/build_sample.py`); the pages it points to are updated.
- 2026-11-28 — owner decision (batch 23): in the complaint PDF, persons responsible print only under their institution, not again as their own accused; they become separate accused later in the case, for summons and evidence. Supersedes batch 8's duplicate printing.
- v50.34 — 2026-11-27; **Additional details takes templates** (`PRY-1`, §12): the filer can insert one of their templates from [`templates.md`](templates.md), with its variables filled from this case.
- v50.33 — 2026-11-23; every synopsis field (§15) names the form field it comes from.
- v50.32 — 2026-11-23; §14 and §16.1 no longer say what the ID card and Institution used to be called; the field tables already give their names.
- v50.31 — 2026-11-23; the delay paragraph under §11 no longer repeats the one-month rule in `JUR-11`; it says a late complaint needs a Delay Condonation Application, with links to its fee and refiling rule.
- v50.30 — 2026-11-23; the note on why the earliest cause-of-action date is used is removed from §11.
- v50.29 — 2026-11-23; `JUR-11` says "one calendar month".
- v50.28 — 2026-11-23; `JUR-9` names the demand notice fields it is calculated from (`LDN-6`, `LDN-7`).
- v50.27 — 2026-11-23; `JUR-9` and `JUR-11` say they are auto-calculated, `JUR-10` that it is auto-filled.
- v50.26 — 2026-11-23; `LDN-8` no longer says it is mandatory when shown, since every visible field is mandatory unless marked optional; `LDN-7`'s tooltip is the full sentence.
- v50.25 — 2026-11-23; a warning is called a warning (`CHQ-8`, `CHQ-11`, `LDN-2`); no rule changed.
- v50.24 — 2026-11-23; tooltip text starts with a capital letter; a field shown in every case no longer says "Always visible" in its logic (`ADV-1`, `ACC-6`, `ACC-7`, `CHQ-8`, `CHQ-9`, `CHQ-10`, `LDN-1`, `LDN-9`, `LDN-10`, `JUR-6b`). No rule changed.
- v50.23 — 2026-11-23; **conditional fields say when they are visible**, naming the field that controls them (§6, §8, §10, §11); the Complainant and Accused tables' last column is now "Logic", as in the other sections. No change to when any field shows.
- v50.22 — 2026-11-23; **an IFSC must be valid**: 11 characters — four letters, then 0, then six letters or digits — stored in upper case (`CHQ-5`, `JUR-2`).
- v50.21 — 2026-11-23; **no date of a past event can be in the future**: `CHQ-1`, `CHQ-8`, `CHQ-9` (§9), `LDN-2`, `LDN-6`, `LDN-7` (§10).
- v50.20 — 2026-11-23; **with more than one demand notice, the date of cause of action is the earliest of their cause-of-action dates** (`JUR-9`, §11); `JUR-11` now counts the delay from that date, and the `[DERIVED]` mark on the rule is removed.
- v50.19 — 2026-11-18; **an accused needs at least one of mobile or email**, or the missing-contacts declaration (`ACC-6`, `ACC-7`, §8); **when another complaint is pending between the same parties, at least one must be listed, with its court and case number** (`JUR-7`, `JUR-8`, §11); **for an institution accused, the institution and each person responsible each need their own mobile or email, or the declaration** (`ACC-16`, `ACC-17`, §8).
- v50.18 — 2026-11-18; **Section 25 PSS Act cases use this flow** with the differences in [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) (§1). **The complainant type starts at the case type's default** (`LIT-2`): Institution for a PSS Act case, none for Section 138; a filing litigant is still pre-filled as an Individual (`FIL-04`). **Institution types listed, with Bank and NBFC added** (`LIT-17`).
- v50.17 — 2026-11-18; **an institution accused needs at least one person responsible** (`ACC-14`, §8); **the accused's age is no longer asked** (`ACC-3` dropped, see [`dropped-ideas.md`](dropped-ideas.md)); **a witness address takes an optional police station** (`WIT-8`, new, §13; §5).
- 2026-11-18 — owner decision (batch 22): an accused needs a mobile number or an email, not both; the missing-contacts declaration is needed only when the filer has neither (`ACC-6`, `ACC-7`). When another complaint is pending between the same parties (`JUR-6b` = Yes), at least one must be listed, with its court and case number (`JUR-7`, `JUR-8`). The person responsible's designation stays optional (`ACC-15`). For an institution accused, the institution and each person responsible need their own mobile or email, or the declaration (`ACC-16`, `ACC-17`), since each person responsible is later summoned as a separate accused. The ADR question keeps Yes, No and Maybe (`PRY-5`).
- 2026-11-18 — owner decision (batch 21): an institution accused needs at least one person responsible (`ACC-14`). The accused's age is not asked (`ACC-3` dropped). A witness address takes an optional police station (`WIT-8`), so a filer who knows it can enter it.
- v50.16 — 2026-11-17; **one vakalatnama, mandatory, for each complainant who is not a party-in-person** (`DCM-12`, §14).
- v50.15 — 2026-11-13; **signatures are invalidated if the case's limitation changes while it waits for them** (`SIG-12`, new, §18; low priority).
- v50.14 — 2026-11-10; **every field is mandatory unless its row says otherwise** (§5); the explicit Mandatory marks on the police station fields `ACC-13`, `JUR-5` and `JUR-6a` are removed, since the default now covers them. **The representative's police station is its own row** (`ACC-23`), split out of the representative's address (now `ACC-18…22`), as §5 keeps the police station out of the address composite.
- v50.13 — 2026-11-06; `SIG-09`: where the signature is placed follows the signing method **the signatory uses**, no longer the method enabled for the state, since each signatory chooses among the methods available to them ([`signing-methods.md`](signing-methods.md) §3).
- v50.12 — 2026-11-06; **one complainant can be another complainant's PoA holder** (`LIT-3`, §6): a complainant's phone number may now match the PoA holder of a different complainant, but still not their own PoA holder's. New §24 Enhancements: less re-entry when a complainant is another's PoA holder.
- v50.11 — 2026-11-06; **Nature of debt/liability has an Other option** (`LDN-1`) with its own text field for what the debt is (`LDN-1a`, new, §10).
- 2026-11-06 — owner decision (batch 20): one complainant can be another complainant's PoA holder; the PoA holder's details are entered in the PoA fields as for any PoA holder (`LIT-3`).
- v50.10 — 2026-11-04; `PAY-15` no longer caps channel-fee rounds at the court-fee rounds paid upfront (see [`dropped-ideas.md`](dropped-ideas.md)).
- v50.9 — 2026-11-04; `PAY-15`: the upfront channel fee's rounds and default are the state's, per process type, in [`payment-logic.md`](payment-logic.md) — expected optional everywhere — no longer a fixed opt-in default.
- v50.8 — 2026-11-04; **§19.2.3 E-post is now Channel fee**: no channel fee is collected at launch (`PAY-14`); once a channel with a fee is available, paying it upfront is opt-in, per selected address and round, up to the rounds whose court fee is paid upfront, with the amount from the fee service (`PAY-15`, `[OWNER]`). The ₹100 placeholder and "delivery is by e-post" are removed; `Q-1` no longer waits on the e-post charge.
- v50.7 — 2026-11-04; **every process is charged per address** (`PAY-12`, now `[OWNER]`): the filer selects addresses for each process paid upfront, not only summons.
- v50.6 — 2026-11-04; **`PAY-12` is no longer specific to summons and e-post**: any process the state charges per address (Kerala: summons) takes address selection, and its court fee and any channel fee are charged per selected address, per round.
- v50.5 — 2026-11-04; `PAY-10` reworded in plain language, with Kerala's summons as the example; meaning unchanged.
- v50.4 — 2026-11-04; **`PAY-11` takes default rounds from the state's table** in [`payment-logic.md`](payment-logic.md); a default that depends on the case, such as Kerala's notice on Delay Condonation, is still evaluated when the bill is drawn.
- v50.3 — 2026-11-04; **`PAY-10` follows the state's range of rounds payable upfront**: a mandatory summons round applies only where the range's minimum is 1 or more; with a minimum of 0 the filer may opt out entirely.
- v50.2 — 2026-11-04; **fee figures move to [`payment-logic.md`](payment-logic.md)** (§19): the Kerala case-filing fee table, remittance accounts, process court fee and upfront rounds table are removed and linked; the Parties-in-Person rule is now `PMT-02` there. Upfront process payment may be off in a state, and then §19.2 does not apply (`PMT-06`); `PAY-10` applies where summons is offered upfront. §19.2.1 is now "Rounds". `Q-5` removed — the payment PRD carries those questions.
- v50.1 — 2026-11-03; title no longer ends in "Developer & Agent Handover"; file renamed to `efiling.md`.
- 2026-11-03 — owner decision (batch 20): Nature of debt/liability has an Other option, with the filer's answer in a separate text field.
- v50 — 2026-10-30; **jurisdiction bank details are asked once for the case** (§11, §20.2): the bank block (`JUR-1…5` / `JUR-6a`) no longer repeats per cheque; the complaint PDF prints one block (§16.4, §16.9). The ADR question (`PRY-5`) is now **Yes/No/Maybe** (§12, §20.2).
- 2026-10-30 — owner decision (batch 19): the jurisdiction bank-details block is asked once for the case and does not repeat per cheque. Replaces batch 3's "repeat per cheque as needed".
- 2026-10-30 — owner decision (batch 19): the ADR question (`PRY-5`) has a third option, **Maybe**.
- v49 — 2026-10-24; **digital signing and e-sign are different terms** (§18, §23): digital signing covers every method — mobile OTP, DSC, Aadhaar e-sign; e-sign means Aadhaar-based e-signing only. Mode choice, the upload fallback, clerk rights, mobile verification and the signing SMS now say digital signing. §1, §3, §4, §18, §21, §23.
- v48 — 2026-10-24; **where the signature is placed follows the signing method** (`SIG-09`, §18.1): on every document — the complaint on its affidavit page, each attached file on its last page — if the method allows it; otherwise once. The methods themselves move to a new PRD, [`signing-methods.md`](signing-methods.md). Replaces Simple / Multi-page. §1, §16.7, §18, §20.2.
- v47 — 2026-10-24; **two new SMS to all users on the complainant side**: payment pending (the filer exits or the session expires before paying) and case filed (payment completed, case goes to scrutiny); rows added to the master Notifications table, draft. §20.1, §20.2.
- 2026-10-24 — owner decision (batch 18): where the signature is placed follows the signing method enabled for the state — on every document if the method allows it, otherwise once on the affidavit page. Replaces Simple / Multi-page. The methods are in [`signing-methods.md`](signing-methods.md).
- 2026-10-24 — owner decision (batch 18): digital signing is the broad term — mobile OTP, DSC and Aadhaar e-sign; e-sign means Aadhaar-based e-signing only. The mode is digital signing or upload.
- 2026-10-24 — owner decision (batch 17): two notifications to all users on the complainant side — payment pending, when the filer exits or the session expires before the filing payment is completed; and case filed, when payment completes and the case goes to scrutiny. Channels and wording in the master Notifications table (§20.1).
- v46 — 2026-10-19; **the oath moves into Signing** as §18.2 (was §14a; `OTH` IDs unchanged), signing SMS is now §18.3; the scrutiny officer plays and flags each oath separately (`OTH-4` → `SCR-14`) and sees the reason for a paper upload (`SIG-10` → `SCR-15`). §5, §14b, §16.8, §18, §20.2.
- v45 — 2026-10-19; **the PoA holder records the oath** for a complainant who signs through them (`OTH-3`, `SIG-08`, `SIG-11`); **Record oath** added to the §3 permission matrix — complainant, PoA holder or Institution representative, never advocate or clerk; a leftover paragraph offering oath upload is removed from §14a (it contradicted `OTH-1`). §3, §14a, §18, §20.2.
- v44 — 2026-10-19; **the oath is recorded, never uploaded** (§14a, `OTH-1`); **signing SMS** (§18.2, `SIG-11`, new) — e-sign and upload, each with and without the oath, held in the master Notifications table (the two oath rows are new); in upload mode each party confirms the OTP and records the oath **on their own device** (phone or computer with a camera), through the link (`SIG-05`). §14a, §18, §20.2.
- v43 — 2026-10-19; **the signature is affixed Simple or Multi-page** (`SIG-09`, §18.1) — how it appears on the document, not how signing is done; Simple affixes it once for the entire case file; upload of a physically signed copy is a fallback reached from e-sign and **must be justified** with a reason (`SIG-10`); every signatory's mobile number is verified — by the SMS link or login in e-sign, by a separate phone OTP in upload mode (`SIG-05`). Multi-page to follow. §18, §20.2.
- v42 — 2026-10-19; **the oath moves to signing** (§14a, rewritten): no longer a form section; each complainant records it at their e-sign or OTP confirmation (`OTH-3`, `SIG-08`), only where the state requires it (`oathRequired`, `OTH-2`, `Q-6`); shown to the scrutiny officer (`OTH-4`); not re-recorded on correction unless flagged as an error (`OTH-5`, `SIG-07`). Affidavit is now form section 10, with its own sidebar heading. §5, §14a, §14b, §16.8, §18, §20.2, §21.
- v41 — 2026-10-19; **payment calculation is per state and not finalised** (§19): the upfront mechanism stays; every fee head, amount, slab, cap, rate and remittance account in §19 is a Kerala illustration, to be built as per-state configuration (`Q-5`, new). §19, §10 (DCA fee), §20.2, §21, §23.
- v40 — 2026-10-19; **pending tasks follow actions** (§20.1): the action that changes a case creates and closes its tasks in the same transaction; tasks never move the case.
- v39 — 2026-10-19; **split into two documents** — scrutiny, registration and editability on send-back (old §20.1–§20.4, the court-side columns of the §3 matrix and rows of the §4 lifecycle, and their decisions-log and glossary entries) move to [`scrutiny-registration.md`](scrutiny-registration.md); requirement IDs unchanged. §20 now holds this module's pending tasks, notifications, events and decisions log. The answered Q-2 to Q-4 rows are removed from §21.
- 2026-10-19 — owner decision (batch 16): the oath section moves into Signing (§18.2). The scrutiny officer plays and flags each oath separately, and sees the reason for a paper upload.
- 2026-10-19 — owner decision (batch 16): where a complainant signs through a PoA holder, the PoA holder records the oath. Advocates and clerks never do. Added to the §3 permission matrix.
- 2026-10-19 — owner decision (batch 15): two ways of affixing the signature, Simple and Multi-page — how the signature appears on the document, not how signing is done. Simple = affixed once for the entire case file. Upload of a physically signed copy is a fallback that must be justified with a reason. Mobile numbers are verified for every signatory: by the SMS link or login in e-sign, by a separate phone OTP in upload mode. Multi-page to follow.
- 2026-10-19 — owner decision (batch 14): the oath is no longer a form section. It is recorded during signing — at each complainant's e-sign or OTP confirmation — only in states that require it (`oathRequired`, `Q-6`). Shown to the scrutiny officer; not re-recorded on correction unless flagged as an error. Supersedes the v17/v18 Oath section. Later the same day: the oath is recorded, never uploaded; in upload mode each party confirms the OTP and records the oath on their own device (phone or computer with a camera), through a link sent by SMS.
- 2026-10-19 — owner decision (batch 13): upfront payment stays as the mechanism; the payment calculation is not finalised and differs per state. §19's figures are a Kerala illustration, to be built as per-state configuration (`Q-5`). Supersedes the figures settled in batches 3 and 5 as requirements.
- v38 — 2026-10-18; **no Forward for someone holding both roles** (`SCR-11`, §20.3a): a person with the Scrutiny officer and Case registerer roles registers or sends back at Scrutiny; Forward for registration is not offered, since it would only reach themselves. §3, §4, §20.2, §20.3a.
- v37 — 2026-10-18; **join-a-case fees removed** — they belong to joining a case, not e-filing; §19.3 (upfront process payments) is now §19.2. Two leftovers from the role change aligned: the §4 Scrutiny action is "Forward for registration", as in `SCR-06`; Q-3's answer routes to the Scrutiny officer role holders, not a designated officer.
- v36 — 2026-10-18; **proof of debt / liability is optional** (`DCM-7`, §14); **natively digital is a column config only** — `nativelyDigitalColumn`, on for Kerala; when off, the complaint PDF's list of documents has no Natively Digital column and no text about it (§14, §16.4). §14, §16, §20.
- v35 — 2026-10-18; **Additional details is a rich text area** (`PRY-1`, §12).
- v34 — 2026-10-18; **the 30-day demand-notice warning is back** (`LDN-2`, §10): warning, never a block, when the notice was dispatched more than 30 days after the cheque's date of return (`CHQ-9`), matching the cognizance cheat sheet. §10, §20.
- v33 — 2026-10-18; **role effects at entry are prefills, not checks** — when an advocate files, PiP for Complainant 1 is pre-set to No but editable, no longer disabled (`LIT-1`); the filing advocate's juniors and a filing clerk's advocates are still auto-added and removable (`FIL-05`, `ADV-1`). `FIL-06` (filer related to the case, checked once before Preview) is the only check; its fix text now covers a clerk. §2, §5, §6, §7.
- v32 — 2026-10-18; **the `registrationPoint` config is removed** — whether a case can be registered at Scrutiny now follows from roles (`SCR-11`, §20.3a): a person who holds both the Scrutiny officer and Case registerer roles in the courtroom can register the case straight from Scrutiny, or forward it; anyone else forwards it to Registration. §3, §4, §20.2, §20.3.
- v31 — 2026-10-18; **court-side permissions are named by role** ([`court-roles.md`](court-roles.md)): scrutiny actions need the **Scrutiny officer** role, registering and the registration send-back need the **Case registerer** role (§3, §20); staff titles no longer hold permissions.
- v30 — 2026-10-18; **cheque presented after its 3-month validity is a warning, never a block** (`CHQ-11`, new, §9): shown to the filer under `CHQ-8`, to the scrutiny officer under the presentation date (`SCR-05a`, new), and to the magistrate on the case timeline (`SCR-08a`, new).
- v29 — 2026-10-18; **the filer is on the form from the start, and must be on it at the end** (§5): a litigant filing is pre-filled as Complainant 1 from their account (`FIL-04`); an advocate filing is pre-added as Advocate 1 (`FIL-05`); one check before Preview requires the filer to be related to the case (`FIL-06`).
- v28 — 2026-10-18; **every age field is a positive integer, with no other validation** (`LIT-5`, `LIT-13`, `LIT-24`, `ACC-3`, `WIT-2`) — no upper limit, no minimum beyond 1; the authorised representative's age is now a number.
- 2026-10-18 — owner decision (batch 12): proof of debt / liability (`DCM-7`) is optional · natively digital is a column config only (`nativelyDigitalColumn`), on for Kerala; off removes the column and its text.
- 2026-10-18 — owner decision (batch 11): the 30-day dispatch warning is restored on `LDN-2`, counted from the date of return (`CHQ-9`), as on the cognizance cheat sheet. Supersedes batch 2's removal.
- v27 — 2026-10-08; **CIN or PAN for an institutional complainant** (`LIT-18a`, new, §6): mandatory, with a note that it identifies cases belonging to the same complainant; the filer may skip it only after declaring they understand the consequence.
- v26 — 2026-10-08; **re-signing after a send-back is the e-filing signing step, unchanged** (`SIG-07`, new, §18; `LIFE-13`, §4): after corrections, the case goes back to signing and runs it exactly as at filing — same mode choice, signatories and rules; every party signs again.
- v25 — 2026-09-28; **§16.10 removed** — everything in it (`ACC-5` renamed, the added fields, "print per `DOC-01`") was already stated in §8's field table, §16.2's terminology note and the batch-8 log (§20); the section restated settled history rather than specifying anything. **§16.9's sample PDF regenerated** against the merged §16.4 print order: same invented case, eight pages instead of nine, case title reads `+1 other`/`+3 others`, and Case details is one section per screen (§2.1–2.4). Link now points at the repo copy (`efiling-reference/complaint-pdf-worked-example.pdf`); the Coda-hosted copy is the stale pre-merge version and needs re-syncing.
- v24 — 2026-09-28; two owner corrections to §16.5, the cover page: (1) the **case title's multi-party suffix is `+N others`**, not `& Ors.` — `& Ors.` never actually printed; (2) **title of proceeding is now a case-type variable, not a fixed string** — each case type carries a short title (screens) and a long title (PDFs), so the platform can hold more case types than §138 later without rewriting this line. `CASE_TYPE.proceedingTitleShort`/`proceedingTitleLong` (`options.ts`) and `court-document.tsx` updated to match.
- v23 — 2026-09-28; **§16.4 print order now follows the wizard's own screen order** (`DOC-01`, `DOC-06`, §16.1, §16.4, §16.8): Cheque & Return Memo, Legal Demand Notice, Jurisdiction & Limitation, and ADR/Prayer/Other Details each print as one section instead of splitting across several (print §2.1–2.4 replace the old §2.1–2.9); within each, fields print in the screen's own collection order — `LDN-1` Nature of debt now prints first, where it's collected, instead of last. Two exceptions stand: the advocate card still prints Full Name before Bar Registration (reversed from collection order, by owner decision), and Synopsis still prints first (it isn't collected on any screen, so "collection order" doesn't apply to it). The Documents screen's split — list at §3.2, files appended after §4 — is unchanged; it's a physical-attachment necessity, not a reordering. **§16.9's sample PDF is now stale against this structure** and needs regenerating; nothing in §16.1–§16.8 depends on it. Prototype code (`court-document.tsx`) updated to match.
- v22 — 2026-09-28; **§16.9 links the filled sample** — the heading now points straight at `complaint-pdf-worked-example.pdf` instead of naming it in the heading text, pulled down from an edit made directly on the Superhuman Docs page.
- v21 — 2026-09-27; **ID card is court-only** (`DCM-9`, `DCM-10`, §14): visible to the court, never to the accused side — new owner decision, partially resolving the open "Aadhaar storage/masking" and "accused-side experience" questions (§21). How it's enforced against a single generated complaint PDF is still open.
- v20 — 2026-09-27; **doc hygiene**: the `Status` (New/Existing/Deleted) column is dropped from every field table — it's development history, not a requirement, and cluttered the read. Moved wholesale to a new `docs/kerala-migration-plan.md`, grouped by section, to pick up later; nothing is lost. The Autofill note (§5) is restated as a plain requirement instead of "X is removed, Y replaces it" — the removal narrative added nothing and only confused. JUR-8's Logic cell ("ditto") is spelled out in full — a repeated value written as a placeholder read as unprofessional.
- v19 — 2026-09-27; **Police Station made mandatory** (`ACC-13`, `JUR-5`, `JUR-6a`): all three were optional; per the owner, wherever a Police Station field exists it is now required. §8, §11 updated.
- v18 — 2026-09-27; **Oath repositioned, Affidavit gets its own section** (`OTH`, new §14a; `PRY-4` screen-level facts, new §14b): both move to after Documents, in that order, and both stay full, separate sections — an oath (administered at deposition) and an affidavit (a document tendered as evidence) are distinct acts, per the P&H case files. They only share one sidebar heading, "Affidavit", as a navigation grouping. Corrects v17, which placed Oath between Witnesses and Documents as a standalone section, and corrects an intermediate edit the same day that folded it under Affidavit as if subordinate to it — neither was right. §5 updated.
- v17 — 2026-09-26; **new mandatory section, Oath** (`OTH`, new §13a, `FIL-03`): a per-complainant video of the complainant reciting the oath, its own screen between Witnesses and Documents in the form order (§5) — blocks Preview like every other mandatory section. Not a document on the `DCM` list and not appended to the complaint PDF — a video cannot be embedded in a printed document; it is stored with the case file and reviewed like any other upload. Wording is a placeholder pending legal confirmation — see the note under §13a.
- v16 — 2026-09-23; **registration point is now configurable** (`SCR-11/12`): under `registrationPoint: scrutiny`, the scrutiny officer's second action is **Register** (not Forward) — it assigns the case number and moves the case straight to Cognisance, and the magistrate's separate Registration stage/task is skipped entirely. Default remains `registrationPoint: magistrate` — today's behaviour, unchanged. §3, §4, §20.2, §20.3 updated; new §20.3a; glossary gains **Registration**.
- v15 — 2026-09-18; **the complaint-PDF specification is merged into §16**, which now carries the whole thing as §16.1–§16.10 — generative rule, layout, value formatting, print order, cover, signatures, appended documents, the form↔print divergence map, and the filled sample. The separate `complaint-pdf-template.md` is deleted; there is no second document to keep in step. New IDs `DOC-04` layout, `DOC-05` value formatting, `DOC-06` print order, `DOC-07` appended documents; `DOC-01/02/03` unchanged.
- v14 — 2026-09-18; owner decisions: `ACC-5` renamed **Institution Name** · no masking of the ID card at launch (not a deferred call) · optional personal fields print · persons vicariously liable print in full, one block per person.
- v13 — 2026-09-18; `DOC-01` extended: the print rule is **literal** — form-steering fields (`LIT-1`, `LIT-8`, `LIT-10`, `LIT-15`, `CHQ-4`, `ADV-1`) print like any other and no exception list is to be maintained. The template spec now carries a form↔print divergence map (its §8) and a filled worked-example PDF (its §10).
- v12 — 2026-09-18; §16 rewritten: the complaint PDF is generated from the case's own field set rather than a hardcoded template (`DOC-01`), signature placeholders are positioned per required signatory (`DOC-02`), cover derivations decided — no hardcoded court name, full names in the title, whatever case number exists (`DOC-03`); documents DCM-9/DCM-10 renamed "ID Card"; blank optional fields print `-`; reference-folder paths corrected to `efiling-reference/`; owner decisions batch 8 logged.
- 2026-09-18 — owner decision (batch 8): complaint PDF: `ACC-5` renamed **Institution Name** (from the sheet's "Company Name") so the accused and complainant sides name it alike · optional personal fields (`LIT-5a/5b`, `LIT-24a/24b`, `ACC-24`) **print** — there is no category of field that is collected and then held back · persons vicariously liable print **one block per person with every field**, the same details appearing again in that person's own accused block · the document is **generated from the case's own field set**, not a hardcoded template — fixed section order, every applicable field of each section printed in form order, three-column field flow, new fields appear without a template change (`DOC-01`) · signature block is placeholders positioned per required signatory (`DOC-02`) · court name never hardcoded, case title uses **full names**, cover prints whatever case number exists — the system-generated filing number before registration (`DOC-03`) · "Institution" terminology applies to the printed document too · documents DCM-9/DCM-10 are named **"ID Card"**, not "Aadhaar Card" · Police Station (`ACC-13`) prints beneath its address on the accused · the sample's condensed synopsis prayer is not a requirement (batch 3 stands: it prints `PRY-3`) · an optional field the form **showed** and the filer left blank prints its label with `-`, all 24 of them, not only the blanks that are legally material; a field the form never showed prints nothing · **No masking of the ID card at launch** — it is appended as uploaded so the scrutiny officer can check it · the print rule is **literal**: form-steering fields (party-in-person, same-address, PoA given?, bank details same as previous cheque?, number of advocates) print like any other field — not worth an exception list, and nobody is to suppress them later.
- v11 — 2026-09-17; the hand-written pending-task table in §20.2 replaced with live views of the master Pending Tasks tables (court and citizen side); §20.5 now carries live views of the master Notifications and Events tables
- 2026-09-03 — owner decision (batch 5): upfront process payment: process court fee = **12.50** for each of notice, summons and warrant · the whole upfront choice is **per accused, independently**, and the mandatory summons round is **per accused** (three accused = at least three rounds) · defaults per accused = 1 summons round (mandatory) + 1 warrant round; notice defaults to 1 round **when Delay Condonation applies**, else 0 · filer selects which of that accused's addresses summons goes to, and the bill states the multiplication (rate × addresses × rounds) on every line · delivery is **e-post only**, no channel choice, INR 100/address/round placeholder · e-post is opted in/out **separately from the summons court fee**, round by round, floor at the mandatory first round (batch 3 stands). Supersedes batch 2's "defaults = 1 summons round (all addresses) + 1 warrant round" only in that the choice is now per accused and per address. §19.3 rewritten.
- owner decision (batch 4, undated): clerk↔advocate mapping assumed to exist elsewhere in the system · removal from a case removes access · affidavit variance handled by user editing, no automation · remaining references to be supplied later; file closed.
- owner decision (batch 3, undated): "one month" = one **calendar month** · account creation for new complainants happens at signing (e-sign login / upload OTP) · ACC-24 = information only, magistrate decides · synopsis dishonour rows repeat per cheque · jurisdiction bank details repeat per cheque as needed · synopsis prayer prints the Final Relief field · one summons round mandatory, court **and** channel fee.
- owner decision (batch 2, undated): police station out of the address composite · 30-day dispatch warnings removed · ADR field added (PRY-5) · witness address added, mandatory, repeatable like accused · DCM-2 = number of cheques · same-mode signing is a requirement · no signing order; parties can't change mid-signing, edits invalidate all signatures · upload-mode per-party phone-OTP confirmations in spec · welfare caps per complainant; complaint-fee slab on the sum of cheques · complaint PDF always current, preview gated on mandatory+validations, no version retention · templates editable, blanks user-filled · upfront model: notice ×1, summons ≤4 rounds per address, warrants ≤4 rounds, court fee each, e-post channel fee later, defaults = 1 summons round (all addresses) + 1 warrant round · payment/e-sign failure handling left to engineering.
- 2026-08-25/26 — owner decision (batch 1): s.138 only · profile switcher precedes the flow, role predetermined; PoA-holder and PiP can file · clerks' advocates auto-added · logged-in litigant = Complainant 1 · drafts deletable · refile payment: balance if increased, else skipped · FIL-01 = hard gate · affidavit its own screen; PiP affidavit a Litigant field · OTP cross-user autofill removed · "Institution" terminology · one address composite · permanent first, current next · PoA email + representative designation added · missing accused contacts recorded as backend data only · multiple persons responsible, each later a separate accused · bank account number added as cheque field · IFSC lookup automatic · LDN dispatch: ≥ 1 cheque returned on/before dispatch · JUR-6a when deposited = No · xlsx comments void.
