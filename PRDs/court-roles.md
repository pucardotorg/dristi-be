# Court roles

**Status:** v10.21 — 2026-12-21; `RLE-01` says a role can also give access to a list or screen. What changed in each version is in the [change log](#change-log) at the end.

Court-side permissions are held by **roles**, not by user types: a staff account is given one or more roles, and every PRD names the role an action needs.

Who holds which role is different in every court. In one court the typist types the
order and the bench clerk fills its data; in another the steno does both; in Punjab &
Haryana the same seats have different names (Steno, Reader, Ahlmad). So no PRD says
"the magistrate may" or "the typist may". It names a role, and each court decides which
of its staff hold it.

This document owns the list of court roles and what each one allows. The detail of each
action stays in the PRD that owns it, linked from the table.

---

## 1. How roles work

| ID | Requirement |
|---|---|
| `RLE-00` | Courts are arranged in two levels: a **court establishment** contains one or more **courtrooms**, and each courtroom belongs to one establishment. Each state deployment has **one** court establishment in this version; more than one, and how registrations and filed cases are placed at one, are not part of this version. |
| `RLE-01` | A **role** is a set of actions. Every court-side action that changes something — approving, scrutinising, registering, drafting, filling, signing, conducting a hearing — needs a role. A role can also give access to a list or screen in the navigation panel, such as Dashboard viewer. |
| `RLE-02` | A staff account holds **one or more roles**. Any combination is allowed; there is no fixed bundle. |
| `RLE-02a` | Roles are held **per courtroom**, except those in `RLE-02c`. A staff account is mapped to a list of courtrooms ([`account-creation.md`](account-creation.md) `REG-35`), and each courtroom on the list carries its own set of roles. One person can hold different roles in different courtrooms — for example, order drafter in one and order drafter and order data filler in another. |
| `RLE-02b` | What a person can do follows the courtroom they are working in (`REG-36`). Switching courtroom (`REG-37`) switches the roles that apply. |
| `RLE-02c` | **Exception:** the **Account approver**, **Scrutiny officer** and **Case registerer** roles are held **per court establishment**, not per courtroom. A registration belongs to no courtroom ([`account-creation.md`](account-creation.md) `REG-23b`), and a case has no courtroom until the Scrutiny officer chooses one at the end of scrutiny ([`scrutiny-registration.md`](scrutiny-registration.md) §4). These roles apply whichever courtroom a person is working in. |
| `RLE-03` | Roles are assigned per courtroom — or per establishment, for those in `RLE-02c` — when the account is created, and changed afterwards through the same backend route ([`account-creation.md`](account-creation.md) §6, `REG-30`, `REG-31`). There is no self-service. |
| `RLE-04` | A role is enforced **server-side**. Hiding a control from someone who does not hold the role is not enough. |
| `RLE-05` | Several people may hold the same role in a court. Any of them can take the action. This is how a court keeps working when someone is away: if the person who usually signs orders is on leave, another holder of Order signer signs them, and nothing waits for the absent person. Courts should give each role to more than one person for this reason. |
| `RLE-06` | Anyone with a staff account in the courtroom can open the courtroom's cases and their orders. A case that has no courtroom yet is seen by holders of the establishment's roles (`RLE-02c`). Which items of the navigation panel each person sees, and so which lists and queues they reach, is set by role ([`navigation.md`](navigation.md) §3.1). |
| `RLE-07` | A screen may give different people a different **first action** depending on the roles they hold. That decides what is shown first, not what is allowed: anything a person's roles allow stays reachable. |
| `RLE-08` | No PRD names a staff title (magistrate, typist, bench clerk, CMO, reader, steno, ahlmad) as the holder of a permission. It names the role. Titles appear only where the law or a document needs one — for example, the designation printed under a signature. |
| `RLE-09` | The four process roles — **Envelope receiver**, **Process signer**, **Process dispatcher** and **Process reporter** — are held for a **scope**: some or all process types, on some or all channels ([`process.md`](process.md) §2, §6.2). A person can act on a process only where it falls within their scope. A role written without a scope covers every process type on every channel. Where a channel's send is done by the system, the Process dispatcher clicks Send, which triggers the system calls, instead of marking it sent. Where a channel's status update is done by the system, the system is the Process reporter: the receiving system's report is the recorded outcome. |

---

## 2. The roles

| Role | What it allows | Owning PRD |
|---|---|---|
| **Account approver** | Approve or reject an advocate's or clerk's registration, including a resubmission after rejection. | [`account-creation.md`](account-creation.md) §5.3 |
| **Scrutiny officer** | Scrutinise a filed case: mark fields and documents as errors, send the case back for correction, choose the courtroom the case goes to, and forward it for registration (not offered to someone who also holds Case registerer: they register it themselves). | [`scrutiny-registration.md`](scrutiny-registration.md) `SCR-01`–`SCR-07`, `SCR-16` |
| **Case registerer** | Register a case, which assigns its number and moves it to cognisance, or send it back for correction at registration. | [`scrutiny-registration.md`](scrutiny-registration.md) `SCR-08`, `SCR-11`, `SCR-12` |
| **Order drafter** | Write and edit an order's text, use templates, send it for signing, move it back to draft before it is signed, and discard a draft. | [`order-generation.md`](order-generation.md) §5, §8 |
| **Order data filler** | Fill an order's data: its order items and their fields, the decision on each application, attendance, and the diary entry (A-Diary text, Roznama or Summary). Mark the order data complete, and reopen it before the order is signed. | [`order-generation.md`](order-generation.md) §6, §13 |
| **Next hearing setter** | Set the next hearing's date and purpose, or record that the matter is not listed again, in the order or on the cause list. | [`order-generation.md`](order-generation.md) §9 |
| **Order signer** | Sign orders, one at a time or several at once. In Gujarat, also sign the Roznama of each normal order, and edit its text until it is signed. | [`order-generation.md`](order-generation.md) §12, §14.2 |
| **Hearing controller** | Conduct the day's board: start, end and pass over hearings. | [`order-generation.md`](order-generation.md) §10 |
| **Envelope receiver** | Record receipt of the envelope the party hands in for an RPAD or Police (RPAD) process, within the process types and channels held (`RLE-09`). | [`process.md`](process.md) `STP-02` |
| **Process signer** | Sign process, within the process types and channels held (`RLE-09`). | [`process.md`](process.md) `SGN-01` |
| **Process dispatcher** | Send process — mark it sent, or click Send where the system sends it — and recall a process, sent or not, within the process types and channels held (`RLE-09`). | [`process.md`](process.md) `DSP-03`, `PIA-01` |
| **Process reporter** | Record the outcome of process — served or executed, or not — within the process types and channels held (`RLE-09`). | [`process.md`](process.md) `DSP-03`, `DSP-08`, `DSP-09` |
| **A-Diary editor** | Kerala only. Change an A-Diary entry's text — which also changes the A-Diary text of the order it came from — until that day's A-Diary is signed. | [`a-diary.md`](a-diary.md) `ADY-07`, `ADY-09` |
| **A-Diary signer** | Kerala only. Sign the A-Diary. | [`a-diary.md`](a-diary.md) `ADY-12` |
| **Document submitter** | Submit documents on a case, and sign their own submission. | [`document-submission.md`](document-submission.md) `DSB-04`, `DSB-18` |
| **Document hider** | Hide a document on a case that is not marked as evidence, so that only holders of this role can open its file, and unhide it. | [`view-case.md`](view-case.md) §10.4 |
| **Dashboard viewer** | See the court's dashboard. | [`navigation.md`](navigation.md) §3.2 |
| **Register viewer** | See the court's registers. | [`navigation.md`](navigation.md) §3.4 |
| **Case viewer** | See the list of all cases in the courtroom. | [`navigation.md`](navigation.md) §3.3 |
| **Bulk rescheduler** | Move several hearings to new dates in one step. | [`navigation.md`](navigation.md) `NAV-67` |


---

## 3. Who holds which role, by state

The staff titles in each state, and the roles each one holds. This is reference for setting
up accounts (`RLE-03`); no PRD reads permissions from a title (`RLE-08`). **Not known**
means the title exists there but its roles have not been confirmed. Scrutiny officer and Case registerer are held at the court establishment, every other role in a courtroom (`RLE-02c`).

### 3.1 Kerala

| Staff title | Roles |
|---|---|
| **Magistrate** | Case registerer, Order drafter, Next hearing setter, Order signer, Hearing controller, Process signer for warrants, proclamation and attachment, Document submitter, Document hider, A-Diary editor, A-Diary signer, Dashboard viewer, Register viewer, Case viewer, Bulk rescheduler |
| **Scrutiny officer** | Scrutiny officer, Account approver, Dashboard viewer, Register viewer, Case viewer |
| **Bench clerk / Reader** | Order drafter, Order data filler, Next hearing setter, Hearing controller, Envelope receiver, Process signer except for warrants, proclamation and attachment, Process dispatcher and Process reporter except for e-Post, Document submitter, Document hider, Dashboard viewer, Register viewer, Case viewer, Bulk rescheduler |
| **Typist** | Order drafter, Order data filler, Next hearing setter, Dashboard viewer, Register viewer, Case viewer |
| **Post officer** | Process dispatcher and Process reporter for e-Post |

### 3.2 Gujarat

| Staff title | Roles |
|---|---|
| **Magistrate** | Order drafter, Next hearing setter, Order signer, Hearing controller, Process signer for warrants, proclamation and attachment, Document submitter, Document hider, Dashboard viewer, Register viewer, Case viewer, Bulk rescheduler |
| **Scrutiny officer** | Scrutiny officer, Case registerer, Account approver, Dashboard viewer, Register viewer, Case viewer — one person across five courtrooms today |
| **Bench clerk / Reader** | Order drafter, Order data filler, Next hearing setter, Hearing controller, Envelope receiver, Process signer except for warrants, proclamation and attachment, Process dispatcher and Process reporter except for e-Post, Document submitter, Document hider, Dashboard viewer, Register viewer, Case viewer, Bulk rescheduler |
| **Typist** | Order drafter, Order data filler, Dashboard viewer, Register viewer, Case viewer |
| **Post officer** | Process dispatcher and Process reporter for e-Post |

### 3.3 Punjab & Haryana

| Staff title | Roles |
|---|---|
| **Magistrate** | Order drafter, Next hearing setter, Order signer, Hearing controller, Process signer for warrants, proclamation and attachment, Document submitter, Document hider, Dashboard viewer, Register viewer, Case viewer, Bulk rescheduler |
| **Bench clerk / Reader** | Order drafter, Next hearing setter, Hearing controller, Envelope receiver, Process signer except for warrants, proclamation and attachment, Process dispatcher and Process reporter except for e-Post, Document submitter, Document hider, Dashboard viewer, Register viewer, Case viewer, Bulk rescheduler |
| **Typist / Steno** | Order drafter, Dashboard viewer, Register viewer, Case viewer |
| **Ahlmad** | Scrutiny officer, Case registerer, Order data filler, Account approver, Dashboard viewer, Register viewer, Case viewer |
| **Post officer** | Process dispatcher and Process reporter for e-Post |

---

## 4. Open questions

None open.

## Change log

- v10.21 — 2026-12-21; **[OWNER]** `RLE-01`: a role can also give access to a list or screen in the navigation panel, such as Dashboard viewer.
- v10.20 — 2026-12-11; **[OWNER]** new role **Document hider** (§2): hide a document on a case that is not marked as evidence, so that only holders of the role can open its file, and unhide it ([`view-case.md`](view-case.md) §10.4). Held by the **Magistrate** and the **Bench clerk / Reader** in all three states (§3).
- v10.19 — 2026-12-10; **[OWNER]** new role **Bulk rescheduler** (§2): move several hearings to new dates in one step ([`navigation.md`](navigation.md) `NAV-67`). Held by the **Magistrate** and the **Bench clerk / Reader** in all three states (§3).
- v10.18 — 2026-12-10; **[OWNER]** new role **Case viewer** (§2), for the list of all cases in the courtroom. `RLE-06` no longer says reading is not a role: which navigation items, lists and queues each person sees is set by role in [`navigation.md`](navigation.md) §3.1; anyone in the courtroom can still open its cases and their orders. To start with, every staff title in every state except the Post officer holds Dashboard viewer, Register viewer and Case viewer (§3).
- v10.17 — 2026-12-10; new roles **Dashboard viewer** and **Register viewer** (§2), the one exception to `RLE-06`: the court's dashboard and registers are seen only by their holders. Added to the staff titles in §3 that see Dashboard and Registers in the owner's list of 13 November 2026 (`[DERIVED]`; confirm). Version history moved from the Status line to this change log.
- v10.16 — 2026-11-27; role **Evidence marker** withdrawn: marking a document as evidence, and giving a witness number, are orders, started by an **Order drafter** or **Order signer** ([`evidence-marking.md`](evidence-marking.md) `EVM-26`). Removed from §2 and from every staff title in §3.
- v10.15 — 2026-11-27; Order drafter uses templates, the term now used for shortcuts ([`templates.md`](templates.md)) (§2).
- v10.14 — 2026-11-25; Evidence marker allots an **exhibit number**, the term used in the case file (§2).
- v10.13 — 2026-11-25; Evidence marker marks only documents whose case file category allows it ([`case-file.md`](case-file.md) §1.2).
- v10.12 — 2026-11-25; new role **Document submitter** (§2): submit documents on a case and sign one's own submission ([`document-submission.md`](document-submission.md)); held by the **Magistrate** and the **Bench clerk / Reader** in all three states (§3).
- v10.11 — 2026-11-20; §3: **proclamation and attachment** are signed by the **Magistrate**, with warrants, in all three states; the **Bench clerk / Reader** signs every other process type.
- v10.10 — 2026-11-20; `Q-1` answered: **proclamation and attachment** are signed by the **Bench clerk / Reader**, as Process signer except for warrants, in all three states; only warrants are signed by the Magistrate (§3).
- v10.9 — 2026-11-20; §3: in Kerala the **Scrutiny officer** is also the **Account approver**; in Punjab & Haryana the **Typist / Steno** is also an **Evidence marker**.
- v10.8 — 2026-11-20; role **Application onboarder** withdrawn. Every court act on an application is an order, so choosing what the court does with an application is part of drafting the order, by an **Order drafter** ([`application-lifecycle.md`](application-lifecycle.md) `ALC-22`). Removed from §2 and from every staff title in §3; each title that held it also holds Order drafter.
- v10.7 — 2026-11-03; `RLE-05`: several people holding the same role is how a court keeps working when one of them is on leave; courts should give each role to more than one person. Next hearing setter: enters the next hearing in the order or on the cause list, now that the court setting is gone.
- v10.6 — 2026-11-02; §3 corrected. The Scrutiny officer and the Post officer are not Evidence markers, in any state. In Gujarat and Punjab & Haryana the **Case registerer is the Scrutiny officer**, not the Magistrate. In Punjab & Haryana the **Ahlmad is the Scrutiny officer** (no separate Scrutiny officer title) and holds Order data filler, which the Reader no longer does; the Typist and Steno are one person, **Typist / Steno**, with Order drafter only, and the Ahlmad is not an Evidence marker.
- v10.5 — 2026-11-02; A-Diary editor and A-Diary signer are held in Kerala only: Gujarat and Punjab & Haryana keep no A-Diary ([`order-generation.md`](order-generation.md) `DEN-06`). Order data filler sets the order's diary entry (A-Diary text, Roznama or Summary); Order signer also signs Gujarat's Roznamas, and with Order data filler can edit a Roznama's text until it is signed (`RZN-02`, `RZN-04`).
- v10.4 — 2026-10-30; Evidence marker now links to [`evidence-marking.md`](evidence-marking.md), where marking moved from document submission.
- v10.3 — 2026-10-25; in all three states, **Process dispatcher and Process reporter** are held by the **Post officer for e-Post** and the **Bench clerk / Reader for every other channel** (§3).
- v10.2 — 2026-10-25; new §4 *Open questions*, with `Q-1` (who signs proclamation and attachment), moved from the process handover.
- v10.1 — 2026-10-25; new role **Envelope receiver** — records receipt of the RPAD and Police (RPAD) envelope ([`process.md`](process.md) `STP-02`); held by the Bench clerk / Reader in all three states (§3).
- v10 — 2026-10-25; **process roles are held per process type and channel** (`RLE-09`). New role **Process reporter** records the outcome; **Process dispatcher** now only marks sent and records a recall; **Warrant signer** is removed — the Magistrate holds Process signer for warrants, and the Bench clerk / Reader holds it for every other process type (§3). Wherever a title held Process dispatcher, it now also holds Process reporter, for the same scope. On a system-send channel the dispatcher clicks Send rather than marking sent; the dispatcher recalls processes, sent or not, one or more at a time; where the status update is by the system, the system is the reporter.
- v9.4 — 2026-10-22; **Evidence marker** no longer marks as void, is owned by [`document-submission.md`](document-submission.md), and is held by every court-side staff title in all three states for now.
- v9.3 — 2026-10-20; **Account approver** is held by the Scrutiny officer in Gujarat and the Ahlmad in Punjab & Haryana (§3); Kerala still names no holder. **Process dispatcher** is held by the Reader in Gujarat and Punjab & Haryana.
- v9.2 — 2026-10-20; the **Magistrate** holds A-Diary editor and A-Diary signer in Kerala, Gujarat and Punjab & Haryana (§3).
- v9.1 — 2026-10-20; new role **A-Diary signer** ([`a-diary.md`](a-diary.md) `ADY-12`); not yet mapped to any staff title in §3.
- v9 — 2026-10-20; Hearing controller now starts, ends and passes over hearings (order-generation §10). Order data filler also sets the A-Diary text (order-generation `PUB-04`). New role **A-Diary editor** ([`a-diary.md`](a-diary.md)); not yet mapped to any staff title in §3. 2026-10-19; **a court establishment sits above the courtroom** (`RLE-02c`): the Account approver, Scrutiny officer and Case registerer roles are held per court establishment, not per courtroom, and the Scrutiny officer chooses the courtroom a case goes to; each state deployment has one establishment in this version. Replaces v6's whole-state Account approver.
- v8 — 2026-10-19; links point at the scrutiny and registration handover, after the e-filing, scrutiny and registration handover was split in two.
- v7 — 2026-10-19; new §3, **who holds which role, by state** — one table each for Kerala, Gujarat and Punjab & Haryana, listing each staff title and its roles: Magistrate, Scrutiny officer, Bench clerk / Reader, Typist, Steno, Ahlmad, Post officer.
- v6 — 2026-10-19; the Account approver role is held for the whole state deployment, replacing v5's court establishment (`RLE-02c`).
- v5 — 2026-10-19; the Account approver role is held per court establishment (`RLE-02c`).
- v4 — 2026-10-19; the Account approver role is the exception to per-courtroom roles — held above courtroom level (`RLE-02c`).
- v3 — 2026-10-18; a Scrutiny officer who also holds Case registerer is not offered Forward for registration.
- v2 — 2026-10-18; roles are held **per courtroom** — one account can hold different roles in different courtrooms (`RLE-02a`, `RLE-02b`); the open question is closed.
- v1 — 2026-10-18; first draft.
