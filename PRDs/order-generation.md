# Order generation

**Status:** v8.22 — 2026-12-25; `NXT-04` links to the court's working days. What changed in each version is in the [change log](#change-log) at the end.

Scope is the generation of a single order — typing it, filling its order data, signing
it, and triggering its workflows. A judgement is drafted on this same screen, like
any other order. Order items, variables, categories and
hearing associations are not specified here; they are configuration owned by
[`order-template-catalogue.md`](order-template-catalogue.md). The workflows individual
orders trigger are each specified separately. Who may do what is stated in roles, owned
by [`court-roles.md`](court-roles.md).

Sources: order screen E ("Full-page editor") and the Pending orders flow in
`Pucar-Dristi-2.0` (`main`; `apps/dristi-app/src/components/employee/order-editor.tsx`,
`pending-order-screen.tsx`, `pending-orders-screen.tsx`,
`src/lib/employee/pending-orders.ts`), the order template catalogue, and the old system's
Composite Order PRD (`Composite Order.pdf`) for the combination restrictions and the
workflow trigger order.

---

## 1. Context

An order is the court's decision, recorded in writing and signed. It has two parts, and
they are worked separately:

- **The order text** — the words of the order, typed as a document. This is the record:
  what is signed. By default it is also the order's diary entry (`PUB-04`).
- **The order data** — the order items and their values, the
  decision on each application, attendance and the next hearing. This drives the
  workflows. Nothing in the order data is written into the order text.

The two are typed and filled by people holding different roles, at different times. An
order's workflows go out only once **both** the order is signed **and** its order data is
marked complete (§13).

### 1.1 What an order carries

| Attribute | What it holds | Owned by |
|---|---|---|
| Case | The case the order belongs to | `ORD-01` |
| Hearing | A link to the hearing in which the order was drafted. Blank if the order was not drafted in a hearing | `ORD-05`, `ORD-06` |
| Title | Taken from its order items; editable until the order is triggered | §5.2 |
| Type | Normal, or the state's other type: Roznama (Gujarat), Zimni (P&H) | §5.3 |
| Order text | The words of the order, typed by the order drafter. The record: what is signed | §5 |
| Order items | Zero or more items from the catalogue, each with its fields and its workflow. Acting on a pending application is one of them — the *Application action* ([`order-template-catalogue.md`](order-template-catalogue.md) #27), whose questions are in [`application-lifecycle.md`](application-lifecycle.md) `ALC-38` (§6.3) | §6.1–§6.3 |
| Attendance | Present, absent or not required, for each person on the roll — in a hearing only | §9.1 |
| Next hearing date | The date the case is posted to, or *Not listed again*. Held provisionally until the order is triggered | §9.2, §9.3 |
| Next hearing purpose | Why the case is posted to that date. Blank if it is not listed again | §9.2 |
| Diary entry | A summary of the order. Named per state: A-Diary text (Kerala), Roznama (Gujarat), Summary (P&H). The same as the order text by default, or typed separately | `PUB-04`, §14.1 |
| Linked documents | Documents from the case file linked to the order. A Roznama-type order has none | `ORD-17`, `OTY-06` |
| Status | Drafting, Awaiting signature, Order data to fill, Triggered — read from whether it is sent for signing, signed, and its order data complete | `PND-02` |
| Number | The order's number, given when the order is signed. A Roznama-type order has a Roznama number instead | `PUB-01`, `RZT-04` |
| Date | The order's date, given when the order is signed | `PUB-01` |
| Signed PDF | The signed order as stored | `PUB-01` |
| Signed Roznama PDF | Gujarat, normal orders only: the signed Roznama, with its own internal number. Blank until the Roznama is signed | `RZN-01`, `RZN-05`, `RZN-06` |

Attendance, the next hearing date and purpose, and the diary entry are order data. Attendance and the next
hearing are also printed on the order (`PLC-02`).

### 1.2 How an order moves

```
                                  ┌─▶ Awaiting signature ── Sign ─────────────┐
Drafting ── Send for signing ─────┤     (order signer)                         ├─▶ Triggered
(order        (text, next         └─▶ Order data to fill ── Mark complete ─────┘   (workflows go out;
 drafter)      hearing and              (order data filler)                          next hearing
  │   ▲        attendance                                                             announced)
  │   │        settled)
  │   └──── Move back to draft — any time before signing. Sending for signing again
  │         recreates both tasks and puts completed order data back to not complete.
  │
  └──── Discard ──▶ removed; nothing is recorded on the case
```

- Once sent for signing, an order sits in **both** *Awaiting signature* and *Order data to
  fill* until each is done; the two are worked in parallel (`SND-07`, `PND-02`).
- Signing does not need the order data to be complete, and the order data can be completed
  before or after signing (`SGN-04`, `CMP-01`).
- An order is **triggered** the moment it is both signed and its order data complete
  (`CMP-04`). Nothing changes after that (`CMP-05`).

### 1.3 Configuration and scope

Everything on this screen depends on configuration being in place: the order items the
court has, the fields each asks for, the category each sits in, the hearing purposes each
is associated with, the workflow each triggers, which of them cannot stand in the same
order, and the sequence their workflows run in. That configuration — system default or
set up by the court — is owned by
[`order-template-catalogue.md`](order-template-catalogue.md), and nothing in this document
restates it.

**The order items and variables are not final.** The catalogue is still being worked on, so
nothing here depends on what it happens to hold today. Where this screen needs something
the configuration does not yet carry, it is written below as a requirement **on the
configuration**.

What is out of scope, and where it belongs:

| Out of scope | Owner |
|---|---|
| The order items themselves — variables, categories, hearing associations, combination restrictions, workflow trigger order | [`order-template-catalogue.md`](order-template-catalogue.md) |
| What each order's workflow does once triggered | A document per workflow; process orders are in [`process.md`](process.md) |
| Which roles exist and what each allows | [`court-roles.md`](court-roles.md) |
| Taking an application on file, and the application's own lifecycle | [`application-lifecycle.md`](application-lifecycle.md) |
| Generating the cause list — which matters are listed on a day, and in what sequence. The cause list screen and its hearing controls are in §10. | Ordering: [`cause-list-generation.md`](cause-list-generation.md). Which matters are listed on a day: not written yet. |
| Case stages the order moves | [`case-lifecycle.md`](case-lifecycle.md) |
| Order and application number formats | [`case-numbers.md`](case-numbers.md) |
| Pending task attributes and visibility | [`pending-tasks.md`](pending-tasks.md) |
| The A-Diary register (Kerala) — its entries, editing and signing | [`a-diary.md`](a-diary.md) |

| ID | Requirement |
|---|---|
| `ORD-01` | The screen produces **one order**. An order carries order text and order data. Its order data carries zero or more **order items**, each taken from the configured catalogue. |
| `ORD-02` | Each order item may trigger its own workflow. Several order items in one order trigger several workflows. |
| `ORD-03` | An order item is the unit that carries fields and a workflow. The order is the unit that is numbered, signed and published. |
| `ORD-04` | An order may consist of text alone, with no order items. |

---

## 2. Where the screen is used

The same screen serves every order, whatever opened it.

| ID | Requirement |
|---|---|
| `ORD-05` | **In a hearing.** The screen is opened on a listing the court has called, from the day's cause list. The order it produces belongs to that hearing. |
| `ORD-06` | **Outside a hearing.** The screen is opened from the case (*New order*), or from the work that calls for an order — taking cognizance, deciding an application, dismissing an application at admission, a pending task. It opens with that context already in its order data: the application to be decided, the act being ordered. |
| `ORD-07` | An order raised outside a hearing belongs to the case and names no hearing. |
| `ORD-08` | Outside a hearing, **attendance** and **Next case** (§10) are absent. The **next hearing** is on the order as it is in a hearing (§9.2), set by default to the hearing the case is already listed for. It can be changed; changing it adds a *Rescheduling of hearing date* order item to the order, its original and new dates filled from that change. |
| `ORD-09` | Which order items are offered follows from the situation, as set for each order item in the Logic column of [`order-template-catalogue.md`](order-template-catalogue.md). Inside a hearing the next date is set as the next hearing (`NXT-03`). |
| `ORD-10` | A case may carry any number of orders over its life. |
| `ORD-10a` | An order item loaded by the work that opened the screen — the decision on the application it was opened from, the cognizance act — is **added in advance**, not required. It can be removed like any other order item. |

---

## 3. Roles

This screen uses six roles from [`court-roles.md`](court-roles.md). A person may hold any
number of them, and sees the controls for every role they hold.

| ID | Role | What it does on this screen and in Pending orders |
|---|---|---|
| `ROL-01` | **Order drafter** | Types and edits the order text; manages their templates; sends the order for signing; moves it back to draft before it is signed; discards a draft. |
| `ROL-02` | **Order data filler** | Adds, edits and removes order items and their fields; decides applications; marks attendance; sets the diary entry (`PUB-04`); marks the order data complete and reopens it before signing; adds order items to several orders at once. |
| `ROL-03` | **Next hearing setter** | Sets the next hearing's date and purpose, or records that the matter is not listed again, in the order or on the cause list (§9). |
| `ROL-04` | **Order signer** | Signs orders, one at a time or several at once. |
| `ROL-05` | **Hearing controller** | Starts, ends and passes over hearings (§10). |
| `ROL-06` | All of these are **enforced server-side**, not by hiding the control. A person without a role sees what that role would change, read only. |

---

## 4. The screen

```
┌────────────────────────────────────────────────────────────────────────────┐
│ Complainant v Accused                         [Side panel] [Next case ›]   │
│ Item 4 · Case ST/241/2026 · Stage Evidence · Purpose Evidence              │
├──────────────────────────────────────────┬─────────────────────────────────┤
│ [ Order | Order data ]   Type / for a     │ Case file · Overview ·          │
│                          template  [Templates]  History · Hearings        │
│ ┌──────────────────────────────────────┐ │                                 │
│ │ B I • 1.  ⊞                          │ │ [Search the case file]          │
│ │      Before the JMFC Court 1         │ │ Applications                    │
│ │  ST/241/2026 · A v B · 6 Oct 2026    │ │   Bail — by the accused   Link  │
│ │ ──────────────────────────────────── │ │ 1 Complaint                     │
│ │  ATTENDANCE  Complainant ◉P ○A …     │ │ 2 Vakalatnama                   │
│ │                                      │ │ …                               │
│ │  Heard. The accused is present and   │ │                                 │
│ │  is enlarged on bail on executing a  │ │                                 │
│ │  bond for ₹50,000 …                  │ │                                 │
│ │ ──────────────────────────────────── │ │                                 │
│ │  NEXT HEARING  Purpose [▾] Date [▾]  │ │                                 │
│ │                       Magistrate     │ │                                 │
│ │                       Not signed     │ │                                 │
│ └──────────────────────────────────────┘ │                                 │
├──────────────────────────────────────────┴─────────────────────────────────┤
│                                       Saved          [Send for signing]   │
└────────────────────────────────────────────────────────────────────────────┘
```

| ID | Requirement |
|---|---|
| `ORD-11` | The header states which matter this is: cause title, case number, case stage ([`case-lifecycle.md`](case-lifecycle.md) §3), and — in a hearing — the listing's item number on the day's board and what the matter was listed for. It carries the side panel's switch and, in a hearing, the **Next case** button (§10). |
| `ORD-12` | The screen has two views, switched above the page: **Order** and **Order data**. |
| `ORD-13` | **Order** shows the order as one page, as it will print: the court's heading at the top, the signature block at the foot, and the order text between them. The heading and signature block are rendered from the record and are never typed. The heading is the court heading for the state, as set in [`state-configuration.md`](state-configuration.md) §2. The page is the same rendering the signed PDF uses; the two never disagree about what the document says. |
| `ORD-15` | Beside the page, in the Order view, a **side panel** carries the case in three tabs. **Case file** — the same case file as the case's Case File section ([`view-case.md`](view-case.md) §6). **Case history** — the case history ([`view-case.md`](view-case.md) §12), with the case's last order highlighted and a filter to show only orders. **Data flags** — not yet defined; things like attendance history. The side panel can be put away to give the page the width. |
| `ORD-16` | A filed document opens in the side panel itself, readable beside the order, and returns to the list. |
| `ORD-17` | Any document in the case file can be **linked to the order**, if the order's type allows it (`OTY-06`). |
| `ORD-18` | In the **Order data** view, the order text is shown read only beside the order data (§6), so whoever fills the data can see what the order says. The side panel is not shown in this view. |
| `ORD-19` | Once the order has been sent for signing, both views are read only, and the screen shows where the order stands: its **signature** and its **order data** (§11). |
| `ORD-20` | The draft saves itself as it is worked, and the footer says that it has. |

---

## 5. The order text

| ID | Requirement |
|---|---|
| `TXT-01` | The order text is **one body of rich text**, typed by the order drafter. It is editable from the moment the screen opens. |
| `TXT-02` | The editor supports paragraphs, numbered and lettered lists, emphasis and tables. Its toolbar stays in view as a long order scrolls. |
| `TXT-03` | An empty page shows, at the first line, where to click and type, and how to insert a template. It disappears as soon as anything is typed or inserted. |
| `TXT-04` | **The order text is the record.** There is no second wording of the order itself. Which text each screen shows is left to that screen. The diary entry is a separate text, which by default is the same (`PUB-04`). |
| `TXT-05` | **Nothing writes into the order text but the order drafter.** Adding an order item, deciding an application, marking attendance or setting the next hearing changes the order data, never the words. Where attendance and the next hearing are shown on the page, they are shown as their own parts of the page, outside the typed text (§9). |
| `TXT-06` | **In this version, nothing checks the order text against the order data.** They may say different things, and the system does not warn or block when they do. The order data drives the workflows, and the order text is the record people read. Keeping them consistent is the job of the people who type and fill them. A later version may suggest order items from the order text (`ITM-12`, `ENH-02`). |

### 5.1 Templates

| ID | Requirement |
|---|---|
| `SHC-01` | The order drafter can insert their **templates** into the order text. For what a template is and its scope (the case types, users and screens it applies to), see [`templates.md`](templates.md). On the order text, a template has no template variables (templates §3) and can be inserted while typing with a typing shortcut (templates `TMP-15`, `TMP-17`). |
| `SHC-04` | A template has no workflow and no order data. It saves typing and nothing else. |
| `SHC-05` | The order drafter can add, edit and delete their templates from a **Templates** dialog on the screen. |

### 5.2 The order's title

An order carrying several order items needs a name, because a register or a list cannot
show an order by its order item when it has three.

| ID | Requirement |
|---|---|
| `TIT-01` | Every order carries a **title**. |
| `TIT-02` | The title is taken from the order items in the order data (§6.1), and is **editable** until the order is triggered (`TIT-05`). Its default is set by `TIT-07`. |
| `TIT-07` | **The default title** follows the order items: |
| | With no order items — the order's type. A normal order is titled *Order*. Any other type is titled with the type's name, such as *Roznama* or *Zimni*. |
| | With one order item — that order item's name. |
| | With more than one — the first order item's name followed by *and other items*. For example, *Issue of summons and other items*. |
| | Once someone edits the title, it is no longer changed automatically. |
| `TIT-05` | The title can be edited until the order is **triggered** — signed and its order data complete (`CMP-04`) — since order items can still be added after signing (`CMP-06`). Once triggered it is fixed. |
| `TIT-06` | Wherever orders are listed, the list shows the **title**. |

### 5.3 The order's type

| ID | Requirement |
|---|---|
| `OTY-01` | Every order has a **type**. The types are set per state: |
| | Kerala — *Normal* only. No choice is offered. |
| | Gujarat — *Normal* or *Roznama*. |
| | Punjab & Haryana — *Normal* or *Zimni*. |
| `OTY-02` | Apart from the diary entry (`DEN-03`) and linked documents (`OTY-06`), the type changes nothing about the order. An order of any type has order text and order data, is signed as an order, and triggers its workflows the same way (§11–§13). |
| `OTY-03` | Where a state offers a choice, the type is preselected by where the order was started: *Roznama* / *Zimni* when started from a hearing or while taking an application on file; *Normal* otherwise. It can be changed. |
| `OTY-04` | More types can be added later, per state. |
| `OTY-05` | The type can be changed by the order drafter until the order is signed. This is safe: the Roznama of a normal order does not come for signing until its order is signed (`RZN-01`). |
| `OTY-06` | Whether documents can be linked to an order (`ORD-17`) is set per type. A Roznama-type order cannot have linked documents. Normal and Zimni-type orders can. |
| | **Why:** the Roznama type exists so that not everything has to be a full order, which would make the case file much larger. In the case file, all the Roznama text is shown together at the beginning, while orders appear alongside the applications and other documents they are linked to. A Roznama linked to documents would have to appear among them too, which defeats its purpose. If an order needs to be linked to a document, the order drafter changes its type to *Normal*. |
| `OTY-07` | If the order drafter changes an order with linked documents to the Roznama type, they are warned that its linked documents will be removed. If they go ahead, the type changes and the links are removed. |

---

## 6. The order data

The Order data view carries, top to bottom: the order items, the pending applications and the diary entry (`PUB-04`).

### 6.1 Order items

| ID | Requirement |
|---|---|
| `ITM-01` | Order items are chosen from the configured catalogue. Three ways in: the suggested order items, a search across every order item, and the categories, browsable as lists. |
| `ITM-02` | **Suggested** lists the order items that configuration associates with what this hearing was listed for. It is a shortcut to part of the same catalogue. Every other order item stays reachable through the search and the categories. |
| | Once the reading layer of `ITM-12` is built (`ENH-02`), *Suggested* will also list the order items it finds likely from the order text. |
| `ITM-03` | An order item the case cannot take is **listed with the reason**, not hidden and not offered. The reason is the order item's condition in the Logic column of [`order-template-catalogue.md`](order-template-catalogue.md), or the combination restriction it would break (`ITM-07`). |
| `ITM-04` | *Application action* (catalogue #27) is found and chosen like any other order item. Once chosen, it asks which application it applies to before it is added. It also arrives already applied, from the work that opened the screen — an application's Review application or Decide application task ([`application-lifecycle.md`](application-lifecycle.md) `ALC-32`). How it is offered is left to the design. |
| `ITM-05` | Adding an order item that asks for fields opens it in a dialog to fill them. One that asks for nothing is added at once. |
| `ITM-06` | An order may carry several order items, including more than one of the same order item — two summonses to two witnesses are two order items. |
| `ITM-07` | Configuration holds which order items cannot stand in the same order, and which cannot be repeated in one — the *Combination restrictions* section of [`order-template-catalogue.md`](order-template-catalogue.md). The screen refuses the addition and shows the configured message. |
| `ITM-08` | Order items are listed in the sequence they were added, numbered. That sequence is what decides the order their workflows are triggered in (`PUB-03`). |
| `ITM-09` | An order item can be reopened, edited and removed until the order data is marked complete. Removing it takes it and its workflow out of the order. |
| `ITM-10` | Several orders can be given the same order items at once, from Pending orders: the order data filler selects hearing orders, chooses one or more order items, and each is added to every selected order as that order's own order data would add it, filled against that order's case and people. An order item that asks for fields is filled **on each order, one by one**. Adding order items in bulk does not mark any order's data complete: the order data filler opens each order and marks it complete there (`CMP-01`). |
| `ITM-12` | **Built to take a reading layer later.** A later version will read the order text for set language — anything from simple keywords to AI — match it to order items, and list them or add them to the order data. It may also fill an order item's fields from what the text says. A person must confirm every order item it adds and every field it fills: until then it is shown as unconfirmed, and the order data cannot be marked complete (`CMP-01`). It is not built in this version, but the order data must not stand in its way: an order item can be listed or added, and its fields filled, by something other than a person working on the screen, through the same rules that govern a person's addition (`ITM-03`, `ITM-07`). |

### 6.2 Fields

| ID | Requirement |
|---|---|
| `VAR-01` | **The system fills single-valued facts.** Court name, cause title, case number, current date, judge name and designation, complainant name, accused name, the date of this hearing. Nobody types these. |
| `VAR-02` | **The system fills values it has already collected.** The application number and type when the order item was reached from that application; the next hearing's date and purpose once they are set; values a workflow collected when the screen was opened from that workflow's task. |
| `VAR-03` | **The system never guesses a choice.** A party reference fills automatically only where the case holds exactly one candidate of that kind; with more than one, the order data filler chooses. An application number is filled only where the order item was reached from that application — never by taking the only application standing on the matter. |
| `VAR-04` | Everything left is asked for as a field typed to the variable: a party selector, a date picker, an amount in rupees, a dropdown from master data, or free text. |
| `VAR-05` | A field the catalogue marks **mandatory to enter** must be answered before the order data can be marked complete (`CMP-02`). |
| `VAR-06` | Any other field may be left unanswered. |
| `VAR-07` | A value is stored on the order item as data. **The stored value drives the workflow.** |

### 6.3 Pending applications

| ID | Requirement |
|---|---|
| `APL-01` | The order data lists the applications still pending on the matter, under the order items. |
| `APL-02` | Certain actions can be taken on each pending application from here. What they are, and what each does, is owned by [`application-lifecycle.md`](application-lifecycle.md). |

---

## 7. The draft

| ID | Requirement |
|---|---|
| `DFT-01` | **One draft order per hearing**, shared by everyone working it. The person typing the order and the person filling its order data work the same draft, and each sees the other's changes. |
| `DFT-02` | Ideally, **concurrent editing of a draft is blocked**. In practice several people are not expected to change the same draft at once, so this needs only the least effort that handles it; how is left to the build team. |
| | Several people may have the same draft **open** at once, and each **sees the others' changes live**, as they are typed. For example, in a hearing the magistrate opens the order to see what the typist is typing while dictating it. How two people editing at the same moment is handled is left to the build team (`Q-12`). |
| `DFT-03` | Outside a hearing, a draft belongs to the case. **Several draft orders may stand open on one case at the same time**, each its own draft. |
| `DFT-04` | A draft is saved and survives a reload, a sign-out and a change of device. It is not held in the browser. |
| `DFT-05` | Once a draft order is created, it is listed in **Pending orders** under *Drafting* (§11). It has a **pending task** while it is listed there, which is cleared when the order is sent for signing or the draft is discarded. Moving an order back to draft (`SND-05`) brings the task back, and the order is listed under *Drafting* again. |
| `DFT-06` | A draft may be discarded by the order drafter. Discarding removes it; it issues nothing and records nothing on the case. |
| `DFT-07` | **A draft is not an order.** Nothing is numbered, published, notified or triggered from a draft. |

---

## 8. Sending for signing

| ID | Requirement |
|---|---|
| `SND-01` | Drafting ends with **Send for signing**, the only primary action on the footer. It asks for confirmation, saying that the order goes to the order signer in Pending orders, that it can be moved back to draft until it is signed, and that its order data is triggered once it is signed and its order data is complete. |
| `SND-02` | An order cannot be sent for signing while its text is empty. |
| `SND-03` | An order cannot be sent for signing until the next hearing is settled — a date and a purpose, or *Not listed again* — whether it was entered in the order or on the cause list (`PLC-04`). In a hearing, the order also cannot be sent for signing until attendance is complete (`ATT-04`). |
| `SND-04` | The order data does not have to be filled, or complete, for the order to be sent for signing. |
| `SND-05` | Once sent for signing, the order text is **read only**. To change it, the order drafter **moves it back to draft**; this is possible until the order is signed, and takes it out of the signer's list until it is sent for signing again. |
| `SND-06` | **Editing the text puts completed order data back to incomplete.** The order data was completed against words that are no longer the order's, so it has to be looked at again. |
| `SND-07` | Sending for signing creates **two pending tasks**: one to **sign the order**, for the order signer, and one to **fill the order data**, for the order data filler. They are worked in parallel; neither waits for the other. |
| `SND-08` | Each task is cleared when its work is done: the signing task when the order is signed, the order data task when the order data is marked complete. Moving the order back to draft (`SND-05`) clears both. Sending it for signing again creates both again. Order data that had been marked complete goes back to **not complete**: the values entered stay, but it has to be looked at again against text that may have changed, and marked complete again. |

---

## 9. Attendance and the next hearing

Attendance and the next hearing are always on the order. The next hearing can also be
entered on the cause list.

| ID | Requirement |
|---|---|
| `PLC-02` | Attendance is entered at the top of the page, under the court's heading, and the next hearing at the foot, above the signature block. Both are **printed on the order** as lines of their own — *Present: …*, *Absent: …*, *Next hearing: …* — and the next hearing has to be settled before the order is sent for signing (`SND-03`). |
| `PLC-04` | The next hearing can be entered in **two places**: on the order screen, at the foot of the order (`PLC-02`), and on the cause list, in the *Next hearing* column. Anyone holding **next hearing setter** (`ROL-03`) can enter it in either place. Both places edit the **same value**: a change made in one shows in the other. There is no court setting for this. A person who does not want to enter it on the cause list hides the column (`CLS-04`). |
| `PLC-05` | On the cause list, the next hearing can be entered only once the listing's hearing has been **started** (`HRG-02`), as its order can only be drafted then (`HRG-09`). The exception is a bulk action (`CLS-10`), which can set the next hearing on listings that have not been started. |

### 9.1 Attendance — in a hearing only

| ID | Requirement |
|---|---|
| `ATT-01` | The roll lists **every complainant**, **every accused** and **every PoA holder** on the case. Under each complainant and each accused it lists **one advocate line**, even where that party has several advocates. A party with no advocate — appearing in person — has no advocate line. |
| `ATT-02` | Each person on the roll is marked **present**, **absent** or **not required**. The screen may leave *not required* out as a choice, and set a person to not required when neither present nor absent is marked. A single action marks everyone not yet marked as present. |
| `ATT-02a` | **Not in this version:** the *People required* column of the hearing-purpose table in [`order-template-catalogue.md`](order-template-catalogue.md) will later mark people **not required** automatically for each hearing purpose. Not signed off; until it is, nobody is marked not required automatically. |
| `ATT-03` | On the page (`PLC-02`), attendance shows as a **Present** line and an **Absent** line, naming each person and the office they appear in. People not required are not printed, and a line with nobody on it is not printed. |
| `ATT-04` | **Attendance must be complete before the order is sent for signing**: every person on the roll marked present, absent or not required (`SND-03`). |

### 9.2 The next hearing

| ID | Requirement |
|---|---|
| `NXT-01` | The order carries where the matter is posted to: a date and a purpose, or an explicit decision not to list it again. |
| `NXT-02` | Both facts are needed. A date without a purpose, or a purpose without a date, is half an answer and is not printed or recorded as settled. |
| `NXT-03` | In a hearing this is the only place the next date is set; the *Scheduling of hearing date* order item is not offered (`ORD-09`). Outside a hearing the next hearing starts at the hearing the case is already listed for, and changing it is a rescheduling (`ORD-08`). |
| `NXT-04` | Which days are the court's working days is set in [`state-configuration.md`](state-configuration.md) §4. Whether the date offered is constrained by the judge's availability or the slot's purpose is not set yet. |

### 9.3 Dates held before the order is triggered

The next date is **announced once the order's workflows are triggered** (`PUB-07`): until
then, nothing is listed and no party is told. But a court sets these dates one matter at a
time through the day, and the orders are often signed at the end of it. If the bench has
already set the same date for fifty matters, the fifty-first must not be picked in
ignorance of them.

| ID | Requirement |
|---|---|
| `NXT-10` | A next hearing date set on a draft order creates a **provisional listing** on that date from the moment it is set. Provisional, not scheduled: no cause list entry, no notification, nothing final. |
| `NXT-11` | Everything that reads a day's load counts provisional listings alongside confirmed ones — the date picker first of all, so the bench setting the fifty-first sees the fifty it has just set. |
| `NXT-12` | A day's load is available as two separate counts, confirmed listings and provisional listings. Each screen that shows a day's load chooses whether to show them apart or as one total. For now, screens show one total. |
| | *Screens show one total, not provisional and confirmed listings apart, because once a date is set on a draft order the order is almost always signed, so a provisional listing rarely goes away.* |
| `NXT-12a` | A day's load is also available broken down by hearing purpose. A screen that shows a day's load may show this breakdown. |
| `NXT-13` | Changing the date moves the provisional listing. Discarding the draft, or removing the next date from it, releases it. |
| `NXT-14` | A provisional listing becomes the scheduled hearing when the order's workflows are triggered. |
| `NXT-15` | A provisional listing that is never triggered does not expire; it lives and dies with the order that holds it. **A draft does not expire.** |

---

## 10. Hearings — in a hearing only

The hearing controls — **Start hearing**, **End hearing** and **Pass over** — are on the
cause list, the day's board, and nowhere else. The order screen carries none of them, only
the **Next case** button (`HRG-10`).

```
                  ┌──────────── Start hearing ─────────────┐
                  ▼                                        │
Scheduled ──▶ Ongoing ──── End hearing ──▶ Heard           │
    │            │                                         │
    └────────────┴──── Pass over ──▶ Passed over ──────────┘

Still Scheduled, Ongoing or Passed over at midnight ──▶ Abandoned
```

| ID | Requirement |
|---|---|
| `HRG-00` | The hearing controls are shown only to a person holding **hearing controller** (`ROL-05`), on the cause list. Inside the case, on the order screen, there is only the **Next case** button (`HRG-10`). |
| `HRG-01` | A listing on the day's board is **Scheduled**, **Ongoing**, **Passed over**, **Heard** or **Abandoned**. |
| `HRG-02` | **Start hearing** makes a Scheduled or Passed over listing Ongoing. **End hearing** makes an Ongoing listing Heard. A hearing is always started before it is ended. **Pass over** makes a Scheduled or Ongoing listing Passed over. |
| `HRG-03` | **Heard is final.** An ended hearing cannot be started again. |
| `HRG-04` | **Passed over** sets a listing aside unheard, to be returned to later the same day: it is started again with Start hearing. On the day's board it sits after the listings still to be heard. |
| `HRG-05` | **Abandoned** is the fallback for a listing not finished on its day. At midnight, every listing of that day still Scheduled, Ongoing or Passed over becomes Abandoned. |
| `HRG-06` | **Several hearings may be Ongoing at once.** The backend allows it. The screen may add a restriction later; it does not at first. |
| `HRG-07` | Several listings can be ended or passed over in **one action** from the cause list. |
| `HRG-08` | **Every change is timed.** Each start, pass over, end and abandonment is recorded with its time. The time a matter was heard is the sum of the periods it was Ongoing. |
| `HRG-09` | Once a hearing is started, the order drafter can open its order and start drafting. Ending or passing over the hearing does not require the order to be complete, sent for signing or signed; the draft stays on the listing and can be returned to. |
| `HRG-10` | The order screen's header carries a **Next case** button. It is not a hearing control: it opens the next Ongoing hearing on the day's board, and is **disabled while there is none**. Once there is one, it names it — its item number on the day's board. It changes without its user doing anything: someone starting a hearing enables it. The screen keeps it current while it is open, rather than waiting for a reload. **The delay must be as small as possible**: to the person on the order screen, the change should appear instantaneous. |


### 10.1 The cause list screen

This is the **court-side** cause list screen, used by court staff in the courtroom.
The cause list for a day is **generated elsewhere**, and this screen assumes it exists. How
it is generated — which matters are listed and in what sequence — is not specified here.

| ID | Requirement |
|---|---|
| `CLS-01` | The screen shows one courtroom's cause list for one day, chosen by date. It opens on today. |
| `CLS-02` | Listings are grouped **by status**, in this order: Ongoing, Scheduled, Passed over, Heard, Abandoned (`HRG-01`). **Within each group**, they keep the sequence the cause list was generated in. |
| `CLS-03` | The columns are chosen from this **superset**: **S. no.** — the item number on the day's board; **Case name**, which opens the case overview (`CLS-11`); **Case number**; **Advocates**; **Purpose** — what the matter is listed for; **Stage** — the case's stage ([`case-lifecycle.md`](case-lifecycle.md) §3); **Status** (`HRG-01`); **Orders** — opens the listing's order (`HRG-09`); **Action** — the hearing controls (`HRG-02`); **Next hearing** — entered here by a next hearing setter (`PLC-04`, `CLS-06`). Attendance is not a column: it is entered on the order (`PLC-02`). |
| `CLS-04` | **Columns are configurable per person.** Each person shows, hides and reorders the columns they are offered. S. no. and Case name are always shown, but can be moved. |
| `CLS-05` | **The choice is sticky per person**: it is saved for them and is what they see the next time they open the cause list. A person who has changed nothing sees a default set. |
| `CLS-06` | **What a person is offered follows their roles.** **Action**, and ending or passing over several listings at once (`HRG-07`), only to a hearing controller (`HRG-00`). Adding the same text to several orders (`CLS-12`) only to an order drafter. **Next hearing** only to a next hearing setter, who can enter it there (`PLC-04`). Every other column is offered to every court user who opens the screen. |
| `CLS-07` | **Filters.** The list can be filtered on **any column where it makes sense**: **Status** (`HRG-01`) — also offered as quick choices above the list, *All* and each status with how many listings it has; **Advocate** (the advocates on the day's list); **Purpose**; **Stage** ([`case-lifecycle.md`](case-lifecycle.md) §3); **Orders** — *No order*, or the order's status: *Drafting*, *Awaiting signature*, *Order data to fill*, *Triggered* (§1.1, `PND-02`). An order sent for signing can match both *Awaiting signature* and *Order data to fill*; and **Next hearing**, where it is a column (`CLS-06`) — set or not yet set. **Case name** and **Case number** are found by a **search**. S. no. and Action are not filtered. Each filter can take one or more values. Applied filters are shown as chips, each removable, with *Clear all*. A filter that matches nothing says so and offers to clear the filters; a day with nothing listed says so. |
| `CLS-08` | **Row actions.** In the **Action** column: *Start hearing* on a Scheduled or Passed over listing, *End hearing* on an Ongoing one, and a disabled *Hearing ended* on a Heard one (`HRG-02`, `HRG-03`). *Pass over* sits in a menu on the row, on Scheduled and Ongoing listings only. The **Orders** column shows the listing's order with its status (§1.1), or that it has none, and opens it once the hearing has started (`HRG-09`). |
| `CLS-09` | **Bulk selection.** A hearing controller or an order drafter can switch the list into **bulk mode**. Each row then has a checkbox, and one checkbox selects every listing the current filters show, across pages. Only selected listings the filters still show are acted on. A bar at the foot says how many are selected. |
| `CLS-10` | **Bulk actions.** One dialog applies to the selected listings: **Hearing** — *Leave as it is*, *End hearing* or *Pass over* — and, only for a next hearing setter (`PLC-04`), the **next hearing date** (with each day's load and *Not listed again*) and **purpose**, or *Leave each purpose as it is*. **Ending a Scheduled listing in bulk starts and ends it with the same press**: both are recorded, at the same time (`HRG-08`). A listing that cannot take the chosen hearing action — End needs Scheduled or Ongoing, Pass over needs Scheduled or Ongoing (`HRG-02`) — is named in the dialog and left as it is; the next hearing still applies to it. The action is applied with one press, *Apply to {n} hearings*, and what was done is reported. |
| `CLS-11` | **The case overview.** Clicking a listing opens a **case overview** over the list. Opening it changes nothing. It shows: the cause title, status, item number, case number and purpose; the **next hearing** date and purpose, to a next hearing setter (`PLC-04`); the **case history**, the same as the order screen's *Case history* tab (`ORD-15`): the full history, with the case's last order highlighted and a filter to show only orders; the **Data flags**, the same as the order screen's *Data flags* tab (`ORD-15`), not yet defined; and **case details** — stage, the parties with their advocates, the cheque amount and the filing date. Its foot has **View case**, which opens the case, and, for a hearing controller, the listing's hearing controls: *Start hearing* or *End hearing* as its status allows, and *Pass over* (`CLS-08`). It closes on its close button, Escape, or a click outside it. |
| `CLS-12` | **Bulk text for order drafters.** An order drafter can select listings in bulk mode and **add the same text to each one's order**, at the end of its order text. An order already sent for signing, or signed, is left out and named in the dialog. Nothing is sent for signing, and what was added is reported. |
| `CLS-13` | **The whole day is fetched at once, as far as is reasonable.** The cause list for the courtroom and day is loaded in one go, up to a set limit on the number of hearings. The limit is set high enough that a normal day's hearings all fall within it. |
| | When the whole day has been loaded, search, filters, grouping and paging all run in the browser, on the list already loaded, so they respond without a further request. A day over the limit is loaded in parts, and search and filters then run on the server. |
| `CLS-14` | **The cause list keeps itself current.** While a person has the cause list open, changes other people make to the day's listings appear on it as they happen, without a reload: a hearing started, ended or passed over (`HRG-02`), a listing's order and its status (§1.1), and a next hearing entered (`PLC-04`). For example, when the hearing controller starts a hearing, the order drafter's cause list shows it Ongoing and lets them open its order (`HRG-09`) without doing anything. **The delay must be as small as possible**: to the person watching, the change should appear instantaneous. How this is done is left to the build team. |

---

## 11. Pending orders

Every order that has not yet run its course is in **one list**, for everyone on the court
side. Each person sees the other people's steps.

```
                                  ┌──▶ Awaiting signature ──┐
Drafting ──▶ sent for signing ────┤      (signer)           ├──▶ Triggered
 (drafter)                        └──▶ Order data to fill ──┘     (nothing changes)
                                         (filler)
```

| ID | Requirement |
|---|---|
| `PND-01` | Pending orders lists **every order** typed on the order screen — a hearing's or not — from its first text until its workflows are triggered. In Gujarat it also lists the Roznama of each normal order, from when its order is triggered until it is signed (`RZN-01`). |
| `PND-02` | An order's **stage** is read from three facts: whether it has been sent for signing, whether it is signed, and whether its order data is complete. **Drafting**: not sent for signing. Once sent for signing, it sits in **Awaiting signature** until it is signed, and in **Order data to fill** until its order data is complete — in **both at once** while both are outstanding (`SND-07`). **Triggered**: signed and order data complete. |
| `PND-03` | The list is tabbed by stage. Each row shows the order's title, its case, and two columns that read the same for everyone: its **signature** and its **order data**. Where the state offers more than one order type, each row also shows its type, and each Roznama is labelled as a Roznama (`RZN-02`). |
| `PND-04` | Each person opens the list on the stage that is their move: an order signer on *Awaiting signature*, an order data filler on *Order data to fill*. The count shown against Pending orders in the navigation is the number of orders at that stage. A person with no move here gets no count. |
| `PND-05` | Each row offers the one act that is the viewer's move at that stage: a draft opens back on the order screen; an order awaiting signature can be signed; an order whose data is to fill opens to fill it. |
| `PND-06` | An order signer with a DSC can select several orders awaiting signature and sign them in one action (`SGN-03`). |
| `PND-07` | An order data filler can select several hearing orders and add the same order items to each (`ITM-10`). Any further input those order items need is entered on each order one by one, and each order is opened to mark its order data complete. |
| `PND-08` | Opening a pending order shows its text read only on one side, its order data on the other, and where it stands — signature, then order data — above both. A line under it says where it stands and whose move it is. |

---

## 12. Signing

| ID | Requirement |
|---|---|
| `SGN-01` | Only a person holding **order signer** may sign. Enforced server-side. |
| `SGN-02` | An order is signed from Pending orders, once it is **sent for signing**. The confirmation says what signing will do: issue the order, and trigger its order data at once if it is complete, or once it is completed if not. |
| `SGN-03` | Several orders may be signed in one action, with a DSC (`SGN-06`), up to the maximum number of documents for one DSC signing action ([`signing-methods.md`](signing-methods.md) `SGM-21`). |
| `SGN-04` | Signing does not need the order data to be complete. |
| `SGN-05` | Court-side users may sign with **Aadhaar-based e-sign**, with a **DSC**, or by **uploading a signed copy**. All three are offered; the signer chooses. How a DSC is set up and linked is in [`signing-methods.md`](signing-methods.md) §8. |
| `SGN-06` | **With Aadhaar e-sign, orders are signed one at a time.** C-DAC accepts one document per authentication. Signing several orders in one action (`SGN-03`) needs a DSC. The batch-certificate approach of [`batch-esign-proposal.md`](../signing/batch-esign-proposal.md) does not apply to orders. |
| `SGN-07` | A signed copy is uploaded for one order at a time. |

---

## 13. Completing the order data and triggering

| ID | Requirement |
|---|---|
| `CMP-01` | The order data filler **marks the order data complete** when it is filled. This can be done at any time once the order exists — before or after it is signed. |
| `CMP-02` | The order data cannot be marked complete while an order item has a mandatory field unanswered (`VAR-05`). The screen names what is missing and where to set it. |
| `CMP-04` | **Triggering needs both**: the order signed, and its order data complete. When both are true, the workflows are triggered at once with no further step — by the signature, if the order data was already complete; by marking it complete, if the order was already signed. |
| `CMP-05` | Completed order data can be **reopened** by the order data filler until the order is signed. Once the order is signed and its order data complete, the workflows have gone out and nothing changes. The one exception is the Roznama of a normal order in Gujarat, whose text stays editable until it is signed (`RZN-04`). |
| `CMP-06` | Order data can be filled while the order awaits signature, and after it is signed, until it is triggered. |

---

## 14. Once triggered — what the order becomes

| ID | Requirement |
|---|---|
| `PUB-01` | Signature is what makes it an order of the court. The order is numbered, dated and stored as a signed PDF. A Roznama-type order is numbered with a Roznama number instead (`RZT-04`). The number format is owned by [`case-numbers.md`](case-numbers.md). |
| `PUB-02` | The signed order joins the case record and becomes visible to the parties on the case. |
| `PUB-03` | **Each order item's workflow is triggered when the order is triggered (`CMP-04`), and never before.** An order carrying three order items triggers three workflows, each reading the values stored against its own order item (`VAR-07`). The sequence they are triggered in is configuration — the *Workflow trigger order* section of [`order-template-catalogue.md`](order-template-catalogue.md) — because a hearing-date change has to land before the workflows that use the new date, and a case-closing order after everything else. |
| `PUB-04` | Every order has one **diary entry**. It is named per state: *A-Diary text* in Kerala, *Roznama* in Gujarat, *Summary* in Punjab & Haryana. It is **its own text**, separate from the order text. An option, *The [diary entry] and order text are the same*, is **checked by default**: the entry is then the order text in full, including its attendance and next hearing lines. Unchecking it lets the order data filler type a different text. The option and the separate text are part of the **Order data** view. The entry is **kept in full and never shortened**. Whether a screen shortens it while showing it is left to that screen. In Kerala the entry and this text stay in sync: editing the entry in the A-Diary changes this text, not the order text (`ADY-09`). The A-Diary register, its editing and its signing are owned by [`a-diary.md`](a-diary.md). |
| `PUB-05` | Case stage changes are not workflows. A listener reads order events and moves the stage; stage rules are owned by [`case-lifecycle.md`](case-lifecycle.md). |
| `PUB-06` | A signed order cannot be edited or withdrawn. The court may pass a later order correcting it; the system records **no link** between the two, and neither order is marked as superseding or superseded. |
| `PUB-07` | The next hearing in the order data is **announced when the order is triggered** and becomes the scheduled hearing then. Before that it is held provisionally (§9.3). |

### 14.1 The diary entry

| ID | Requirement |
|---|---|
| `DEN-03` | For an order of type **Roznama**, the option to type a different text is not offered: its entry is always the order text. No separate Roznama document is generated or signed for it. |
| `DEN-04` | A diary entry never carries order data and never triggers a workflow. Workflows belong only to the order. |
| `DEN-05` | All diary entries can be listed together, whatever the type of the order they belong to. In Gujarat, a list of Roznamas includes both Roznama-type orders and the Roznamas of normal orders. |
| `DEN-06` | How a normal order's entry is signed is set per state: |
| | Kerala — collected into the day's A-Diary and signed once a day ([`a-diary.md`](a-diary.md)). |
| | Gujarat — signed as a document of its own by the order signer, not collected into a register (§14.2). |
| | Punjab & Haryana — not signed. |
| `DEN-07` | In Punjab & Haryana, the Summary is kept and shown on screens, so that a long order can be shown by its summary. |
| `DEN-08` | The case history lists every order, of every type, and shows each order's diary entry text. Filtering it to orders only (`ORD-15`) still lists every order, so no Roznama or Zimni is left out. |

### 14.2 Gujarat: the Roznama of a normal order

| ID | Requirement |
|---|---|
| `RZN-01` | The Roznama of a normal order comes for signing **once the order is signed and its order data is complete** — that is, once the order is triggered. Until then, nothing about it is signed. |
| `RZN-02` | It is signed by a person holding **order signer**, from Pending orders, alongside the orders awaiting signature. The list shows each item's type, so a Roznama can be told from an order. Roznamas can be signed in bulk alongside orders, under the same rules (`SGN-03`, `SGN-06`). |
| `RZN-03` | Signing the Roznama of a normal order doesn't trigger workflows. The workflows belong to the order and are triggered by it. |
| `RZN-04` | The Roznama's text can be edited until the Roznama is signed, including after its order is signed and triggered. This is the one part of the order data that stays editable after triggering. It can be edited by the order data filler or the order signer. |
| `RZN-05` | A Roznama gets an internally generated number. The number has no legal significance. |
| `RZN-06` | The signed Roznama PDF follows the order's format, headed *Roznama* instead of *Order*. |

### 14.3 Gujarat: a Roznama-type order

| ID | Requirement |
|---|---|
| `RZT-01` | A Roznama-type order is drafted, sent for signing, signed, filled and triggered like any order (§8, §11–§13). |
| `RZT-02` | Its Roznama is its order text. No separate Roznama document is generated or signed for it (`DEN-03`). |
| `RZT-03` | It appears in Pending orders once, as an order. It never comes for signing a second time as a Roznama. |
| `RZT-04` | It is numbered with a **Roznama number** (`RZN-05`), not an order number (`PUB-01`). |
| `RZT-05` | Its signed PDF is headed *Roznama* instead of *Order*, as for the Roznama of a normal order (`RZN-06`). |

---

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`order-generation` there appears here automatically. A downloaded copy of this
document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Order generation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("order-generation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=order-generation -->

*Copy of the rows tagged `order-generation` in the master Pending tasks (Court Side) table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Task name | Due | Created when | Closed when | Users | Category | Link to workflow | Visibility | Action label |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Draft order — {orderTitle} | None | (1) A draft order is created, from a hearing or from the case (`DFT-05`). (2) An order sent for signing is moved back to draft (`SND-05`). A new task is created, because a closed task does not reopen. | (1) Completed: the order is sent for signing (`SND-01`). (2) Expired: the draft is discarded (`DFT-06`). | Order drafter |  | Opens the draft on the order screen. | All courtroom employees | Continue drafting |
| Sign order — {orderTitle} | None | The order is sent for signing (`SND-01`, `SND-07`), including each time it is sent for signing again after being moved back to draft. | (1) Completed: the order is signed (`SGN-02`). (2) Expired: the order is moved back to draft (`SND-05`). | Order signer. Several can be signed in one action only with a DSC; with Aadhaar e-sign, one at a time (`SGN-03`, `SGN-06`). | Sign | Opens the order in Pending orders to sign it. | All courtroom employees | Sign |
| Fill order data — {orderTitle} | None | (1) The order is sent for signing (`SND-07`), alongside Sign order; the two are worked in parallel. (2) Each time it is sent for signing again after being moved back to draft. Order data that was marked complete goes back to not complete, keeping its values (`SND-08`). | (1) Completed: the order data is marked complete (`CMP-01`). (2) Expired: the order is moved back to draft (`SND-05`). | Order data filler |  | Opens the order in Pending orders to fill its order data. | All courtroom employees | Fill order data |

<!-- master-table-copy:end -->

The three court-side tasks: **Draft order** (`DFT-05`), and **Sign order** and **Fill
order data**, created together when the order is sent for signing and worked in parallel
(`SND-07`, `SND-08`). Task attributes and the status lifecycle are in
[`pending-tasks.md`](pending-tasks.md).

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Order generation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("order-generation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=order-generation -->

*No rows tagged `order-generation` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Order generation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("order-generation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=order-generation -->

*Copy of the rows tagged `order-generation` in the master Notifications table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Trigger | Recipients | Content | Live | Channels | States |
| --- | --- | --- | --- | --- | --- |
| An order is signed that does not set a new hearing date (the date is left as it was, or the case is not listed again) | All users on the case | `An order has been issued in case {#casenumber}. Log in at {#link} to view it. - {#courtsignature}` | Yes | SMS | P&H, Gujarat |
| An order is signed that sets the next hearing date | All users on the case | `An order has been issued in case {#casenumber}. The next hearing is on {#date}. Log in at {#link} to view it. - {#courtsignature}` | Yes | SMS | P&H, Gujarat |

<!-- master-table-copy:end -->

The order issued notifications, with and without the next hearing date.

### Events

```superhuman-view
name: Events — Order generation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("order-generation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=order-generation -->

*Copy of the rows tagged `order-generation` in the master Events/Case Updates table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Category | Event | Link to | Associated entity | Details |
| --- | --- | --- | --- | --- |
| Orders | Order Issued - {Title} | The order | Order | Magistrate issues order |

<!-- master-table-copy:end -->

---

## 15. Enhancements

Not needed for this version. Each can be written as a separate ticket and built by someone
outside the core team.

| ID | Enhancement |
|---|---|
| `ENH-01` | **Compressed PDFs.** PDFs shown on the order screen, such as the case file in the side panel (`ORD-15`), are fetched as a compressed copy, so they load quickly. The original file is kept unchanged. |
| `ENH-02` | **Suggesting order items from the order text.** The reading layer of `ITM-12`: the order text is read, matching order items are suggested or added to the order data, and their fields are filled from the text, each confirmed by a person (`ITM-12`). |

---

## 16. Open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-12` | **For the build team to decide.** When more than one person has a draft open (`DFT-02`), can more than one of them edit at the same moment — for example, can the magistrate correct the text while the typist is typing — and if so, how are their changes combined? One possible way: while one person is editing the draft, it opens for everyone else read only, as it does once the order is sent for signing (`ORD-19`), with the editor's changes shown live. | No |

## Change log

- v8.22 — 2026-12-25; `NXT-04`: the court's working days are set in [`state-configuration.md`](state-configuration.md) §4; whether the judge's availability or the slot's purpose constrains the date offered is not set yet. §1: generating the cause list points to cause-list-generation.md for ordering; which matters are listed on a day is not written yet.
- v8.21 — 2026-12-22; §15 *Pending tasks* is replaced by the standard **Linked records** section: live views of the four master tables (court-side and citizen-side pending tasks, notifications, events), filtered to this document. The notifications view shows the order issued notifications, with and without the next hearing date. Enhancements is now §15 and Open questions §16.
- v8.20 — 2026-12-17; `SHC-01`: the link to template variables points to [`templates.md`](templates.md) §3, after a restructure there. No requirement changed.
- v8.19 — 2026-12-10; `SGN-05`: orders can also be signed by uploading a signed copy, and DSC setup and linking link to signing-methods.md §8; `SGN-07` (new): a signed copy is uploaded for one order at a time; `SGN-03`: signing several orders with a DSC is up to the maximum in signing-methods.md `SGM-21`.
- v8.18 — 2026-12-09; `ORD-11`, `CLS-03`, `CLS-07`: the case stage links to case-lifecycle.md §3, which owns the stages. Version history moved from the top of the document to this change log.
- v8.17 — 2026-11-30; `ORD-13`: the order's heading is the court heading for the state, set in state-configuration.md §2.
- v8.16 — 2026-11-27; `SHC-01` refers to templates.md for what a template is and its scope; `SHC-05`: the order drafter can add, edit and delete their templates.
- v8.15 — 2026-11-27; `SHC-01`: on the order text a template has no template variables, so they are not confused with order item variables (§6).
- v8.14 — 2026-11-27; `SHC-03` dropped: a template is plain text with no blanks ([`templates.md`](templates.md) `TMP-02`).
- v8.13 — 2026-11-27; `SHC-01` points to the table in templates §1.1 (`TMP-17`) for what the order text gets.
- v8.12 — 2026-11-27; **shortcuts are now templates** (§5.1), defined in [`templates.md`](templates.md): `SHC-01` links there and says that on the order text a template has no variables and can be inserted with a typing shortcut; `SHC-03`, `SHC-04` and `SHC-05` say template; `SHC-06`, `SHC-06a`, `SHC-07` and `SHC-08` are dropped, since templates.md now covers the owner, sharing, screens and variables. `ROL-01`, `TXT-03` and the §4 sketch say template.
- v8.11 — 2026-11-27; `ORD-09` no longer states when *Scheduling of hearing date* is offered: when each order item is offered is set in the Logic column of the order item catalogue, which `ORD-09` now points to. `ITM-03`: the reason an order item is not offered is its condition in that Logic column, or a combination restriction, in place of a list of availability rules.
- v8.10 — 2026-11-27; `ORD-09`: *Scheduling of hearing date* is offered only when the case has no hearing scheduled; a scheduled hearing is moved with *Rescheduling of hearing date*. `ITM-04` names *Application action* (catalogue #27) in place of "contextual order items — the accept and reject ones", which the catalogue no longer has; the behaviour is unchanged.
- v8.9 — 2026-11-20; `NXT-12`: a day's load is available as separate confirmed and provisional counts, each screen chooses whether to show them apart or as one total, and for now screens show one total (it previously said a provisional listing is distinguishable wherever a day's load is shown). New `NXT-12a`: a day's load is also available by hearing purpose. The reason for one total is given under `NXT-12`.
- v8.8 — 2026-11-10; the order data's list of order items now names the single *Application action* (catalogue #27) in place of Accept application and Reject application.
- v8.7 — 2026-11-06; new `CLS-14`: the cause list shows other people's changes live, without a reload — hearings started, ended or passed over, orders and their status, and the next hearing, with as little delay as possible, so that it appears instantaneous. `HRG-10`: the same for the Next case button. §10.1: the cause list screen is the court-side one, used by court staff; `CLS-06`: columns not limited by role are offered to every court user who opens it, rather than to everyone.
- v8.6 — 2026-11-03; §1.1: *Hearing* is a link to the hearing the order was drafted in, blank outside one; *Next hearing* split into date and purpose; *Number* and *Date* split; the diary entry is described as a summary of the order; new *Signed Roznama PDF* (Gujarat, normal orders). "Set moving" replaced by "triggered" throughout. `SHC-01`, `SHC-03`, `TXT-03`: no longer name the keys that insert a shortcut, or how a blank is marked. `TXT-06`: says up front that nothing checks the order text against the order data in this version. New `TIT-07`: the default title — the order's type with no order items (*Order* for a normal order), the order item's name with one, the first order item's name followed by *and other items* with more; an edited title is no longer changed automatically (`TIT-02` aligned). New `OTY-06`: whether documents can be linked is set per type; a Roznama-type order cannot have linked documents, with the reason (`ORD-17`, `OTY-02` and §1.1 aligned). New `OTY-07`: changing an order with linked documents to the Roznama type warns that the links will be removed. `ITM-01`, `ITM-02`: *Likely at this hearing* renamed *Suggested*; once the reading layer is built, it also lists order items read from the order text. `ITM-05`: no longer says what the dialog tells people. `ITM-10`: adding order items in bulk does not mark any order's data complete. `ITM-12`: the reading layer may also fill an order item's fields; a person confirms everything it adds or fills before the order data can be marked complete. `DFT-02`: several people may have the same draft open, and each sees the others' changes live — for example, the magistrate watching the typist type a dictated order; simultaneous editing is left to the build team (`Q-12`). The `nextHearingEntry` court setting is removed (old text in [`dropped-ideas.md`](dropped-ideas.md)): a next hearing setter enters the next hearing in the order or on the cause list, both editing the same value (`PLC-04`); on the cause list, only once the hearing has started, except in a bulk action (new `PLC-05`). §9 intro, `ROL-03`, `SND-03`, `CLS-06`, `CLS-10` and `CLS-11` aligned. `CLS-07`, `CLS-08`: the Orders filter and column use the order's status instead of *draft* or *recorded*. New `CLS-13`: the day's cause list is fetched in one go, up to a limit set high enough for a normal day, with search, filters and paging in the browser; a day over the limit is loaded in parts. New `RZT-04`, `RZT-05`: a Roznama-type order is numbered with a Roznama number, and its PDF is headed *Roznama* (`Q-8`, `Q-9` answered; `PUB-01` and §1.1 aligned). `Q-10` answered: a Zimni-type order's Summary can be typed differently, as for any order — no change needed. New §16 *Enhancements*: compressed PDFs (`ENH-01`) and suggesting order items from the order text (`ENH-02`). Open questions are now §17.
- v8.5 — 2026-11-02; order types and the diary entry, folded in from the review draft `order-types.md`. New §5.3 *The order's type* (`OTY-01`–`OTY-05`): Normal, Roznama (Gujarat) or Zimni (P&H), preselected by where the order was started, changeable by the order drafter until signed; the type changes nothing else. The *A-Diary text* is now the order's **diary entry**, named per state — A-Diary text (Kerala), Roznama (Gujarat), Summary (P&H) — in §1, §1.1, `ROL-02`, `TXT-04`, §6 and `PUB-04`. New §14.1 *The diary entry* (`DEN-03`–`DEN-08`): none separate on a Roznama-type order, never any workflows, listed together whatever the type, signed per state, P&H's Summary kept and shown, every order's entry in the case history. New §14.2 *Gujarat: the Roznama of a normal order* (`RZN-01`–`RZN-06`): signed on its own by the order signer once its order is triggered, in bulk too; no workflows; editable until signed by the order data filler or the order signer; an internal number; a PDF in the order's format. New §14.3 *Gujarat: a Roznama-type order* (`RZT-01`–`RZT-03`). `PND-01`, `PND-03`: Gujarat's Roznamas listed, and each row's type shown. `CMP-05`: exception for the Roznama's text. New open questions `Q-8`–`Q-10`.
- v8.4 — 2026-10-29; `SHC-01`/`SHC-06`/`SHC-07`: a shortcut has an owner and a scope; it belongs to the person who created it, and its scope lists the screens it applies to, starting with the screen it was created on; no courtroom set; sharing (`SHC-06a`) and variables (`SHC-08`) noted for a later version; the feature is reused on other screens, advocates' included (old text in [`dropped-ideas.md`](dropped-ideas.md)). `ORD-19`: no longer says where on the screen the order's status is shown. `SHC-02` (inline vs paragraph insertion) removed: `SHC-01` covers it.
- v8.3 — 2026-10-25; `DFT-05`: a draft *has* a pending task while it is listed under *Drafting*, rather than being listed *through* one — how the list is built is not fixed.
- v8.2 — 2026-10-20; `PUB-04`: editing the entry in the A-Diary changes the order's A-Diary text; the two stay in sync (`ADY-09`).
- v8.1 — 2026-10-19; `ORD-08`: outside a hearing the next hearing is on the order as in a hearing, defaulting to the case's listed hearing; changing it adds a *Rescheduling of hearing date* order item (`NXT-03` aligned). `ORD-10a`: an order item added by the work that opened the screen is added in advance, not required, and can be removed (`APL-04` aligned). `ORD-14` (signature block status) removed. `ORD-15`: the side panel has three tabs — Case file, Case history (last order highlighted, filter to orders) and Data flags (not yet defined). `ORD-17`: no rule against unlinking a decided application. `ORD-18` reworded. `ITM-12`: the order data is built to take a later layer that reads the order text and lists or adds order items. `TIT-02`: the title comes from the order data's order items and is editable; how it follows them is left to the design (`TIT-03`, `TIT-04` removed). `ITM-04`: contextual order items can be chosen like any other, then ask what they apply to. `TIT-05`: the title is editable until the order is triggered, not just until signing (`Q-6` resolved). `ITM-11` removed: every order item just has variables, including what its workflow needs. `VAR-05`/`VAR-06`: no locked or optional variables; a field is mandatory to enter or not (old text in [`dropped-ideas.md`](dropped-ideas.md)). Template wording removed from the scope, out-of-scope table and `APL-06`: order items carry no template text. §6.3 cut to two rows: pending applications are listed, and the actions on them are owned by application-lifecycle.md (old rows in [`dropped-ideas.md`](dropped-ideas.md)). `DFT-02`: concurrent editing is ideally blocked, with the least effort that handles it, instead of last write wins. `DFT-05`: a draft is listed under *Drafting* in Pending orders through a pending task, cleared on sending for signing or discarding, and back when the order is moved back to draft. `SND-07`/`SND-08`: sending for signing creates a signing task and an order data task, worked in parallel; moving back to draft clears both, and sending for signing again recreates both. `ATT-02`–`ATT-04`: attendance is present, absent or not required, and must be complete before the order is sent for signing; the screen may default anyone unmarked to not required. `PND-02`: an order sent for signing sits in both *Awaiting signature* and *Order data to fill* until each is done. `Q-4`: People required will later mark people not required; not signed off. `SND-08`: sending for signing again after moving back to draft puts completed order data back to not complete, keeping its values. Bare "sent"/"sending" for orders replaced by "sent for signing" throughout. `PLC-01`/`PLC-03` removed: attendance and the next hearing are always on the order; only where the next hearing is entered (`PLC-04`) is a court setting. `PLC-04` reworded to say where and who. `ATT-01`: the roll lists every complainant, accused and PoA holder, with one advocate line per complainant and per accused; a party in person has none. §10 rewritten: Start hearing, End hearing and Pass over; Next case only takes people to the next started hearing. Which person sees which control is `Q-7`. §10 extended: statuses (Scheduled, Ongoing, Passed over, Heard, Abandoned), controls on the cause list only, several hearings Ongoing at once, ending in bulk, times recorded; pass over follows DRISTI 1.0. `ITM-10`/`PND-07`: order items added to several orders at once still have their fields filled, and each order marked complete, one order at a time. `SGN-06`: with Aadhaar e-sign orders are signed one at a time, bulk signing needs a DSC, and the batch-certificate approach does not apply to orders (`Q-2` resolved). `CMP-02` cut to mandatory fields only; `SND-03`: the next hearing must be settled before sending for signing, whether entered in the order or on the cause list. `CMP-03` (summary of what triggering will do) removed. `PUB-04`/`TXT-04`: the A-Diary entry is its own text, the same as the order text by default (an option, checked by default), and can be typed separately; shown cut at about one paragraph, with the order opened for the rest; set by the order data filler in the Order data view. Which text each screen shows is left to the screens (`PUB-04`, `TXT-04`). `NXT-15`: a draft does not expire (`Q-1` resolved). `SHC-06`/`SHC-07`: shortcuts are saved per courtroom; personal sets and who maintains the courtroom's set stay `Q-5`. `Q-4` moved to `ATT-02a` as a later-version note. `HRG-00`: hearing controls are shown only to the hearing controller, on the cause list (`Q-7` resolved). Out-of-scope table: conduct of the hearing is now §10, leaving only the cause list as a screen; the judgement has no screen of its own — it is drafted on this screen. `Q-3` resolved: the A-Diary register is owned by the new [`a-diary.md`](a-diary.md). `SHC-07`: any order drafter maintains the courtroom's shortcuts; no personal shortcuts in this version (`Q-5` resolved). New §10.1 *The cause list screen* (`CLS-01`–`CLS-06`): grouped by status, then the generated sequence; a superset of columns, configurable and sticky per person; Action and Next hearing offered by role. Generating the cause list stays out of scope. New §15 *Pending tasks*: Draft order, Sign order and Fill order data, as a live view of the master Pending Tasks (Court Side) list; open questions are now §16. §10.1 extended: filters (`CLS-07`), row actions (`CLS-08`), bulk selection and bulk actions (`CLS-09`, `CLS-10`), the case overview (`CLS-11`). `CLS-11`: the overview's case history is the order screen's *Case history* tab (`ORD-15`), replacing the separate last-hearing section. `HRG-02`/`CLS-10`: a hearing is always started before it is ended; ending a Scheduled listing in bulk starts and ends it with the same press. `CLS-07`: any column can be filtered where it makes sense, status included. `CLS-11`: the overview also shows the Data flags. New §1.1 *What an order carries* (its attributes) and §1.2 *How an order moves* (the state diagram), as a summary. `PUB-04`: the A-Diary entry is kept in full, never cut at a paragraph; shortening while showing is left to each screen. §1.1: *Opened from* is not an attribute of the order, and a decision on an application is an order item, not a separate attribute. Signature and order data completeness are folded into the order's *Status*. Pending tasks are not part of the order (§15). `PND-03`: a row no longer shows where the order comes from. `CLS-11`: the overview's foot carries Pass over too. `CLS-12`: an order drafter can add the same text to several orders from the cause list.
- v8 — 2026-10-18; rewritten to order screen E and the Pending orders flow. An order is now **order text** and **order data**, worked separately: order items, decisions, attendance and the next hearing are order data and never write into the text (§1, §5, §6). Shortcuts (`/` + name + Tab) are back (§5.1). Drafting ends with **Send for signing**; signing happens in **Pending orders** (§11, §12). Workflows are triggered only when the order is signed **and** its order data is marked complete, in either order (§13); the next hearing is announced then. Where attendance and the next hearing are entered, and whether the next hearing is entered on the cause list, are court settings (§9). Users are replaced by **roles** from [`court-roles.md`](court-roles.md) (§3). Preview, *Sign now* and the signing list are gone: the page is the document.
- v7 — 2026-09-17; an order dismissing an application at admission identifies it by kind, filer and filing date, never by the application number; changing a decision on an application does not rewrite text already written; the attendance roll is a fixed four rows in this version; the typist's hearing control is disabled until the next hearing has started and then names it, so it updates live; the order carries a title (§7.1); typing shortcuts dropped. v6 — 2026-09-17; *Likely at this hearing* is only the configured hearing association, with no ranking behind it; an order item with no template writes nothing into the order text; there is no free item — extra text is simply typed; removing an order item leaves the text it wrote, and deleting that text does not remove the order item; re-answering an order item's variables does not rewrite the text already in the order; "order item" used throughout; recital language removed. The combination restrictions and the workflow trigger order from the old system's Composite Order PRD are now in [`order-template-catalogue.md`](order-template-catalogue.md), as draft configuration. v5 — 2026-09-17; the two configuration gaps — what a conditional variable governs, and an order item for dismissal at admission — are stated as requirements on the template work rather than as open questions; templates and variables are not treated as final anywhere in this document.
- v4 — 2026-09-17; the hearing control is one button — end this hearing, start the next and go to it for the magistrate and the bench clerk, go to the next for the typist — and the difference between users is which action they are given first, not what they are allowed to do. Only signing is restricted.
- v3 — 2026-09-17; no user restriction on the admission stage of an application — any of the three may take one on file or dismiss it, and a dismissal has to come with an order.
- v2 — 2026-09-17; no Business of the Day line — the order's own text is the record and becomes the A-Diary entry; an edit that changes an operative value in the text stands against the drafter; a next date held provisionally from the moment it is set and announced on signature; dismissal at admission designed as an order; the application's CMP number assigned only on being taken on file; a signed order corrected only by a fresh order with no link recorded; several draft orders allowed on a case; court users sign with Aadhaar e-sign or DSC.
- v1 — 2026-09-17; first draft.
