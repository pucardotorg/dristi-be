# Process — Notice, Summons, Warrant, Proclamation, Attachment

**Status:** v14.23 — 2026-12-29; the links to CIS now point to cis-integration.md and the state CIS mappings. What changed in each version is in the [change log](#change-log) at the end.

**Referenced by ID, from outside this document — do not renumber these sections:**
`PRC-03` (`order-generation.md`), `SGN-01` at §9, `DSP-02` at §10, `EXP-01`/`EXP-02` at
§11, and the channel list at §6 (all four from `saras-2.0-gap-register.md`).

---

# Part A — Overview

*For presenting the workflow — to the program team, or to the court. Nothing here is a
separate design from Part B; it is the same requirements in plain language.*

## A1. What a process is

A **process** is an instrument the court issues to bring a person before it, put them on
notice, or compel an act on them — a notice, a summons, a warrant, a proclamation, an
attachment, or a custom process. Once issued, it goes out over one or more channels, and
the court keeps a record of what was sent, where, and what came back.

## A2. How a process starts

The process has its own workflow, separate from the order's workflow. An order is what
triggers it, but the coupling is loose: the order supplies the inputs and starts the
process workflow, and the process then runs on its own.

A process is one process type, to one recipient, on one channel, at one destination
(§3). What each process starts with — process type, recipient, channel, destination,
police station on a police channel, hearing, party directed to take steps, order and
round, and expiry date — is listed in §3.1; what it gathers over its life is in §3.2.

The order is where these are entered, today on the order screen. One order may pick
several recipients, several channels per recipient, and a recipient may have several
addresses; the order starts one process for each combination (`PRC-02`).

Police is a channel of its own, not a setting on the others. On a police channel the
process goes to the police station, and the police serve or execute it on the recipient.
A warrant is addressed to the police, so it takes police channels — and a summons or a
warrant may also go By hand. An attachment is addressed to the District Magistrate or
Collector and goes by post: RPAD or e-Post. A proclamation is published: By hand it is printed and
affixed; on a police channel it goes to the police, who publish it. Which process type takes which channel is in §6.3.

**The document** — the final PDF of the process that users see — is set by the process
type, the recipient's party type and the channel, and where configured by the value of one of its order item fields, such as a warrant's type. One template is created for all channels, and is used on each unless a channel's own is specified (`TPL-01`, `TPL-02`). The template may use any of the process's attributes, including its order item fields (`TPL-03`).

## A3. The lifecycle, start to finish

```
The order is issued. For each recipient it picks the channels and, on a police
channel, the police station. One process is created per recipient, per channel,
per address (§3); everything below runs per process, independently
        │
        ▼
The system works out the court fee, net of what is already in the case's
pool (§7)
        │
        ├── balance due ──▶ the party directed to take steps pays
        │
        ├── RPAD or Police (RPAD) ──▶ the party hands in the envelope at the
        │   counter, and an Envelope receiver records it (§8)
        ▼
A Process signer signs — the process is now Signed, awaiting send (§9)
        │
        ▼
Send — a Process dispatcher marks it sent (manual channel), or clicks Send
and the system sends it (system channel) (§10)
        │
        ▼
Update status — a Process reporter records the outcome (manual channel), or
the receiving system reports it (system channel) (§10)
        │
        ▼
The process closes on its outcome. Before that, it may be Recalled by a
Process dispatcher, sent or not (§12). If it has not been sent by the expiry date —
by default midnight at the end of the day before the hearing — it expires (§11)
```

## A4. Who does the manual work

Four roles do the manual work ([`court-roles.md`](court-roles.md)). Each is held for
particular process types and channels, so the steps of one process may be done by
different people, or all by one.

- An **Envelope receiver** records receipt of the envelope — RPAD and Police (RPAD) only
  (§8).
- A **Process signer** signs it (§9). Signing is always done by a person.
- A **Process dispatcher** sends it: on a manual channel by marking it sent once it has
  physically gone out, on a system channel by clicking Send, which triggers the system
  calls. The dispatcher also recalls a process that is no longer wanted, sent or not
  (§12).
- A **Process reporter** records the outcome — served or executed, or not — on a manual
  channel. On a system channel, the receiving system is the reporter (§10).

Who holds which role in each state is in [`court-roles.md`](court-roles.md) §3. Each step
reaches the holders of its role as a court-side pending task (`SGN-02`).

## A5. The channels, in plain terms

Every channel has two steps: **send** and **update status**. Each is either **System** —
it happens digitally, through an API call or a report coming back — or **Manual** — a
person records something that happened offline (§6.2). Which channels each state offers,
and when, is in §13.1.

- **SMS / Email** — to the recipient's phone or email address. The dispatcher clicks Send;
  the system sends and tracks it. What counts as delivered is decided at implementation
  (§6.2).
- **RPAD** — physical post to the recipient. The party directed to take steps hands in an
  envelope at the counter; a Process dispatcher marks it posted, and a Process reporter
  records the outcome from the acknowledgement card.
- **e-Post** — the electronic equivalent of RPAD, to the recipient, with no envelope. A
  Process dispatcher marks it sent and a Process reporter records the outcome — usually
  post office staff, who hold those roles for e-Post.
- **Police (RPAD)** — RPAD to the entered police station. The same envelope, dispatcher and
  reporter steps as RPAD; the outcome is the station's service or execution report.
- **Police (NSTEP)** — to the entered police station through NSTEP. The document goes out
  via CIS in an end-of-day batch, and the result comes back from CIS the same way
  ([`cis-integration.md`](cis-integration.md) §2).
- **Police (iCOPS)** — Kerala's equivalent, in place of Police (NSTEP): the police system
  is called directly, and calls back with the result.
- **By hand** — to the recipient's postal address, like RPAD but without the envelope: the
  document is taken there in person. A warrant By hand is taken to the entered police
  station instead. A Process dispatcher marks it sent and a Process
  reporter records the outcome. For a proclamation, which is printed and affixed, a
  Process dispatcher marks it published, which records it sent and executed together.

---

# Part B — Requirements

## 1. Context

A **process** is an instrument the court issues to a person to bring them before it, put
them on notice, or compel an act on them. This document specifies how a process is
created, paid for, signed, dispatched and tracked, for every process type in the Process
category of the order catalogue.

Once issued, it goes out over one or more channels, and the court keeps a record of what
was sent, where, and what came back. That record is the subject of this document.

---

## 2. Process types

| Type | Triggering order |
|---|---|
| Notice | Issue of notice |
| Summons | Issue of summons |
| Warrant | Issue of warrants |
| Proclamation | Issue of proclamation |
| Attachment | Issue of attachment |
| Custom process | Issue of miscellaneous process |

A process type does not itself fix who its recipient may be. That is a restriction held
in backend configuration, not built into the type, and it is not editable from the UI. Today's default restricts proclamation and
attachment to the accused; notice, summons and custom process are open to whichever
party the order names. A state may tighten or loosen these without a schema change.

Order items, their variables and the dropdown behaviour are owned by
[`order-template-catalogue.md`](order-template-catalogue.md).

While a process is live, the case carries the matching **secondary stage** — Notice,
Summons, Warrant, Proclamation or Attachment. Stage rules are owned by
[`case-lifecycle.md`](case-lifecycle.md).

The **recipient** never changes — it's the person the process names: who a summons is
for, who a warrant is against. The recipient is not always the addressee. A summons or
notice is addressed to the recipient; a warrant is addressed to the police,
who execute it on the recipient; an attachment is addressed to the District Magistrate or Collector, who attaches the recipient's property; a proclamation is published, By hand or by the police (§A2). On a police channel the process goes
to the entered police station, but the recipient is still the person it names.

---

## 3. The record

```
Order (Process category)
└── Round ─ everything the order issues together
    └── Process ─ one per recipient, per channel, per address: the atomic
        unit tracking, steps and status updates all happen against
```

A **process** is not one per recipient — it is one per (recipient, channel, address).
There is no separate "channel delivery" layer beneath it; the process itself carries the
status, is the thing signed, and is the thing a pending task points at, precisely so that
tracking, the manual steps and every status update happen at one level, not two.

If an order issues a summons to two people, and one of those two is served at two
addresses, that is **three processes**: one for the first person, and two for the
second — one per address. If the second person is also served by SMS as well as post,
that is a fourth process, since channel differs too. Several processes may carry the
same content (`TPL-01`), but each is signed separately (`SGN-03`).

A **round** is all the processes triggered by the same order. A person may have several
rounds over the life of a case, and several processes within one round. How the register
is displayed on the case is owned by [`view-case.md`](view-case.md) §7.

### 3.1 What a process starts with

Every process is started with each of these, set by the order that triggers it.

| Attribute | Where it comes from | Requirement |
|---|---|---|
| Process type | The order item — notice, summons, warrant, proclamation, attachment or custom process | §2 |
| Recipient | The order — the person the process names | §2, `PRC-02` |
| Channel | The order — one of the channels in §6.2 | `PRC-03`, `PRC-04` |
| Destination | The recipient's record, or a new one added on the order — one mobile number, email address or postal address, of the kind the channel uses | `PRC-05` |
| Police station | The order — police channels only | `PRC-03`, `AUT-04` |
| Hearing | The hearing set in the same order, if it sets one; otherwise the case's existing next hearing | `PRC-06` |
| Party directed to take steps | Worked out by the system, or chosen on the order | `PRC-07`, `AUT-02`, `AUT-03` |
| Order and round | The order that triggered it, and the round it belongs to | §3 |
| Expiry date | Worked out from the hearing's date | `EXP-01` |
| Order item fields | Every other field of the order item that triggered it, as the [order item catalogue](order-template-catalogue.md) defines for that order item — for example a warrant's type, bond amount and number of sureties, or a notice's type | `TPL-03`, `TPL-04` |

None of these changes once the process has started. The one exception is the hearing's
date, which may move: if it moves before the process is signed, the expiry date moves with
it (`EXP-01a`).

### 3.2 What a process gathers over its life

| Attribute | What it holds | Requirement |
|---|---|---|
| Status | The current status, from the vocabulary in §10.1 | `DSP-05` |
| Status history | Every status change, each with its status, status date and remark | `DSP-04` |
| Steps | Each step this process needs before signing — court fee balance, envelope — and whether it is done | `FEE-08`, `STP-03` |
| Signature | The signature, its timestamp and audit record | `SGN-03` |
| Outcome details | An optional comment, an optional file, and a reason where the outcome is negative | `DSP-08`, `DSP-09` |

Signed, Sent, Recalled and every other stage are statuses, not attributes of their own;
each is recorded in the status history.

---

## 4. The flow

```
Order issued, entering channels per recipient, and the police station
for a police channel
        │
        ▼
Order triggers the workflow — one process per recipient, per selected
channel, per address (§3). Everything below runs per process, independently
        │
        ▼
System calculates the court fee against what is already in the case's pool,
and, for e-Post, the channel fee (§7)
        │
        ├── balance due ──▶ party pays                       ┐
        │                                                    │  pending tasks;
        ├── on RPAD or Police (RPAD) ──▶ party hands in the  │  the process
        │   envelope at the counter; an Envelope receiver    │  expires if these
        │   records it (§8)                                  │  are not done by
        ▼                                                    ┘  the expiry date
A Process signer for that process type and channel signs (§9) — now Signed,
awaiting send
        │
        ▼
Send — a distinct backend stage from signing, even where one screen or one
click carries out both (§9, §10). By the system, or by a Process dispatcher
who marks it sent — set per channel (§6.2)
        │
        ▼
Update status — a separate step from send. By the system, from what the
receiving system reports, or by a Process reporter who records the outcome —
status, reason (if negative), a comment and an optional file — when the
acknowledgement or report returns. Set per channel, independently of send
        │
        ▼
This process reaches its own outcome and closes on it — or, if it has not
been sent by the expiry date, expires — independently of every other
process fanned out from the same recipient
```

The spine is the same for every process type and every channel. What varies: who signs —
always a person (§9); whether each of send and update status is done by the system or by
a person, and which person (§6.2, §10); and whether the process admits post-issue judicial
action (§12).

---

## 5. Trigger and channel selection

| ID | Requirement |
|---|---|
| `PRC-01` | Issuing an order of a Process-category type triggers the process workflow. The process workflow is separate from the order's workflow: the order is only its trigger. Each process is started with the attributes in §3.1; the order starts one per combination it selects (`PRC-02`). |
| `PRC-02` | One process is created per recipient, per selected channel, per address (§3). Where the drawer is a company, the company and every person in charge are each a separate recipient, shown as separate options in the recipient dropdown on the order screen (`PRC-03`), and each fanning out the same way. |
| `PRC-03` | An **Order data filler** enters, per recipient, on the order screen ([`court-roles.md`](court-roles.md)): the recipient, and the delivery channels. For a police channel — Police (RPAD), Police (NSTEP) or Police (iCOPS) — and for a warrant By hand, the police station is also entered. At least one channel is required. Several channels may be selected for the same recipient, each becoming its own process, used simultaneously. |
| `PRC-04` | Which channels are available is configured per deployment (§13). The channels offered are those available in the deployment and permitted for the process type (§6.3). |
| `PRC-05` | Each process's destination is taken from the recipient's own record — a mobile number, an email address, or one postal address — or, on a police channel or for a warrant By hand, from the entered police station, or, for an attachment, from the Collector's office entered on the order ([`order-template-catalogue.md`](order-template-catalogue.md) #21). An Order data filler may also add a new destination on the order screen. Where a recipient has more than one address of the kind a selected channel uses, one process is created per address (`PRC-02`). A channel cannot be selected where the recipient has no destination of that kind and none is added. An added destination is saved to the recipient's record, so later rounds offer it. `[OWNER]` |
| `PRC-06` | The process is associated with a hearing: the one set in the same order, where the order sets a new hearing date; otherwise the case's existing next hearing. A change to the case's hearing date changes nothing on the process itself, apart from the expiry date of an unsigned process (`EXP-01a`). A screen that needs the latest hearing date looks it up from the case the process was issued in, and may show it in place of the date at issue. |
| `PRC-07` | The party directed to take steps is worked out by the system wherever it can (`AUT-02`), and is named in the order. That party bears the fees (§7) and the envelope obligation (§8). |
| `PRC-08` | A police-station master is required. It is the list the police station on a police channel is chosen from (`AUT-04`); at launch, it does not work out a station from an address (§15). It covers every state, not only the deployment's own: a recipient may live anywhere, and a police channel can send to a police station in any state, provided that station is in the master (see `Q-15`). |

### 5.1 What the system fills in

The system fills in and pre-selects whatever it can on the order screen, so whoever fills the
order data only chooses where the system cannot tell. This happens in
the pop-up that opens when a Process-category order item is selected.

| ID | Requirement |
|---|---|
| `AUT-01` | Wherever a value on the order screen can be worked out from the case, the system fills it in or pre-selects it. It is only shown as an open choice when the system cannot work it out. |
| `AUT-02` | The party directed to take steps is worked out from the recipient: for the accused, the complainant; for the complainant, the accused; for a witness associated with one side, that side. |
| `AUT-03` | Where the system cannot work out the party directed to take steps — for example, a witness added by the court — it is shown as a choice on the order screen. |
| `AUT-04` | On a police channel, and for a warrant By hand, the police station is pre-filled where one is already held against the recipient's address — entered at e-filing or in an earlier round. Where none is held, it is left blank and chosen from the police-station master (`PRC-08`). At launch, the system does not work out a station from the address (§15). |
| `AUT-05` | **Until the accused has joined the case**, the pop-up pre-selects the accused as the recipient where there is exactly one. Where there is more than one accused, none is pre-selected; the recipient is chosen manually, since a screen may allow only one accused per order item. |
| `AUT-06` | **Once the accused has joined the case**, the pop-up pre-selects the witness where exactly one witness has not yet been examined. Otherwise no recipient is pre-selected and the choice is left open. |
| `AUT-07` | Every address on a selected recipient's record is pre-selected, before and after the accused has joined. As a future enhancement, addresses where we know delivery is not taking place — for example, the address is incorrect — will be excluded (§15). |
| `AUT-08` | Channels are pre-selected by process type, as marked Default in §6.3. |
| `AUT-09` | The pop-up may select several recipients for the same process at once. This is a convenience of the screen only: each recipient still resolves to one process per channel, per address (`PRC-02`, §3). |

Further fill-in and pre-selection rules are added to this section as they are defined.

---

## 6. Delivery channels

### 6.1 The document

| ID | Requirement |
|---|---|
| `TPL-01` | The process document — the final PDF users see — has its template set by the process type, the recipient's party type and the channel. A summons to a witness, for example, can look different from a summons to an accused, and each channel can have its own template. Where configured, the template is also set by the value of one of the process's order item fields (§3.1) — for example, a bailable and a non-bailable warrant each have their own template. |
| `TPL-02` | Templates are not made per channel by default. One template is made for each process type and recipient's party type, and is used on every channel; a channel has its own template only where one is specified. Where a template is set by an order item field (`TPL-01`), one is made for each of that field's values — for example, one for a bailable warrant and one for a non-bailable warrant. |
| `TPL-03` | A process's template may use any of the process's attributes, including its order item fields (§3.1) — for example, a bailable warrant shows the bond amount and the number of sureties. |
| `TPL-04` | A process's order item fields may be shown wherever processes are listed, as any other attribute is. |
| `TPL-05` | [OWNER] Each process document has its own secure link. A secure link cannot be guessed or worked out from the case details, can be revoked, and is short enough that an SMS carrying it fits in a single message. A process sent by SMS or Email carries its secure link. |

The templates themselves are on the [Process Templates](https://docs.superhuman.com/d/_dKtL_rwN6Qw/_suacCO2uUvDZ) page, one row per template, with the states, recipients and channels each is used for.

**Custom templates** — templates a court creates itself, beyond the fixed
PDF templates, deciding who each goes to: they are out of scope for launch.

### 6.2 The channels

Every channel has two separate steps — **send** and **update status** — and each is set
per channel as either **System** or **Manual**, independently of the other (`DSP-01`).
**System** means the step happens digitally — an API call to a gateway, the post office or
the police, or a report coming back from one. **Manual** means a person records in the
system something that happened offline — that the envelope was posted, or what the
acknowledgement card says.

| Channel | Goes to | Send | Next action after signing | Update status |
|---|---|---|---|---|
| SMS | The recipient's mobile number | System — messaging gateway | Send | System — what counts as Delivered is decided at implementation (below) |
| Email | The recipient's email address | System — email service | Send | System — what counts as Delivered is decided at implementation (below) |
| RPAD | The recipient's postal address; for an attachment, the Collector's office entered on the order | Manual — a Process dispatcher marks it sent once the envelope received by an Envelope receiver (§8) is posted | Mark as posted | Manual — a Process reporter records the outcome from the acknowledgement card |
| e-Post | The recipient's postal address; for an attachment, the Collector's office entered on the order | Manual — a Process dispatcher marks it sent | Mark as posted | Manual — a Process reporter records the outcome |
| Police (RPAD) | The entered police station's postal address | Manual — a Process dispatcher marks it sent once the envelope (§8) is posted | Mark as posted | Manual — a Process reporter records the station's service or execution report |
| Police (NSTEP) | The entered police station, through NSTEP | System — via CIS in an end-of-day batch | Send | System — comes back from CIS in the end-of-day batch |
| Police (iCOPS) | The entered police station, through Kerala's iCOPS | System — directly to iCOPS | Send | System — iCOPS calls back (a push, not a poll) |
| By hand | The recipient's postal address — the signed document is taken there in person. For a warrant, the entered police station | Manual — a Process dispatcher marks it sent. There is no envelope (§8) | Mark as handed over. For a proclamation, Mark as published (`DSP-10`) | Manual — a Process reporter records the outcome |

For SMS and Email, what moves a process from Sent to Delivered is decided at
implementation. It may be the gateway's or email service's confirmation that the message
was sent, the recipient opening a link in it, or nothing — leaving the process at Sent.

Where a step is Manual, the person who does it holds the Process dispatcher (send) or
Process reporter (update status) role for that process type and channel
([`court-roles.md`](court-roles.md)). The two may be different people. The executing
officer may hold Process reporter on a police channel and record the outcome through an
interface of their own — Gujarat's SARAS 2.0 proposes an OTP-gated police return portal
(`SG-10`). It is a way of updating status, not a new channel; not in this version.

Today every channel is either System for both steps or Manual for both. Nothing ties the
two together: an e-Post integration that only reports status would make e-Post Manual
send, System update, with no change to how it is sent.

A new delivery mechanism is added as a new channel row.

### 6.3 Which process type allows which channel

| Process type | SMS | Email | RPAD | e-Post | Police (RPAD) | Police (NSTEP) | Police (iCOPS) | By hand |
|---|---|---|---|---|---|---|---|---|
| Notice | ● Default | ● Default | ● Default | ● | | | | |
| Summons | ● Default | ● Default | ● Default | ● | ● | ● | ● | ● |
| Warrant | | | | | ● | ● Default | ● Default | ● |
| Proclamation | | | | | | ● | ● | ● Default |
| Attachment | | | ● Default | ● | | | | |
| Custom process | ● | ● | ● | ● | ● | ● | ● | ● |

● allowed. **Default** — selected by default in the issue-process pop-up (`AUT-08`). Today
each deployment offers only one of Police (NSTEP) and Police (iCOPS) (§13.1), and that
one is selected by default. A deployment may offer both in a later version.

This matrix is a default; a deployment only offers the channels
configured for it (`PRC-04`), and may narrow the matrix further.

---

## 7. Fees and payment

There are two fees:

- **Court fee** — a flat fee for each process.
- **Channel fee** — the cost of delivery. Only e-Post has one, and not at launch.

| ID | Requirement |
|---|---|
| `FEE-01` | The court fee is a flat amount per process type, set in the fee master. For some process types it may be zero. |
| `FEE-02` | A channel fee applies to e-Post only. It is not in the launch scope. |
| `FEE-03` | The channel fee for an e-Post process is supplied by a fee service, treated as a black box: the system asks it for the fee and uses the amount returned. How it calculates the fee is outside this document. |
| `FEE-04` | Court fee paid on a case — at filing or in earlier rounds — is held as a single pool. A process draws from the pool, whatever channel or address the money was originally collected for. What is collected at filing is owned by [`efiling.md`](efiling.md). |
| `FEE-05` | On trigger, the system calculates the court fee for the round — every process in it (§3) — and deducts what is already in the pool. For each e-Post process, it gets the channel fee from the fee service (`FEE-03`). |
| `FEE-06` | Where a balance is due, the system creates a payment pending task on the party directed to take steps. Where nothing is due, the payment step is skipped. |
| `FEE-07` | Where the pool holds more than the round's court fee, the remainder stays in the pool for later rounds. Nothing is refunded. |
| `FEE-08` | A process does not move to signing until its court fee and, where it has one, its channel fee are paid. |

---

## 8. Steps — the envelope

Every RPAD and Police (RPAD) process (§3) needs its own envelope, handed in at the court
counter by the party directed to take steps — addressed to the recipient for RPAD, or to
the entered police station for Police (RPAD). Where the same recipient has two such
processes (two addresses, or RPAD plus Police (RPAD)), that is two envelopes. This happens outside
the system.

| ID | Requirement |
|---|---|
| `STP-01` | Each RPAD and Police (RPAD) process creates its own pending task on the party directed to take steps, to hand in that process's envelope. |
| `STP-02` | An **Envelope receiver** records receipt of the envelope, holding that role for the process's type and channel ([`court-roles.md`](court-roles.md)). Recording receipt closes the task. The party cannot close it. |
| `STP-03` | An RPAD or Police (RPAD) process has exactly one envelope, since a process is one channel at one address (§3). It does not move to signing until that envelope has been received. Other processes in the round do not wait on it. |

---

## 9. Signing

| ID | Requirement |
|---|---|
| `SGN-01` | A process is signed by a **Process signer** who holds that role for its process type and channel ([`court-roles.md`](court-roles.md)). Which staff sign which process types is set there, per state — a warrant may be signed by different people from a summons. Every process for the same recipient on the same channel, whatever its address (§3), carries the same content (`TPL-01`). |
| `SGN-02` | Each manual step of a process — receive the envelope (`STP-02`), sign, send (`DSP-03`), record the outcome (`DSP-03`) — has a court-side **pending task** ([`pending-tasks.md`](pending-tasks.md)) for the holders of that step's role for the process's type and channel ([`court-roles.md`](court-roles.md)), open from when the step is due until it is done. Where the system does a step, no task is created. Doing a step closes its task and creates the next, in the same transaction; expiry of an unsent process closes any open task on it (`EXP-02`). A process's sign task is created once its fee (§7) and envelope (§8) prerequisites are met — when it leaves Pending steps for Pending signature (§10.1). How the court staff's lists of processes are built is for the implementer. |
| `SGN-03` | Each process is signed separately, with its own signature, timestamp and audit record, even where its content is identical to another process's. Several processes may be selected and signed in one action on screen; each is still signed separately underneath. |
| `SGN-04` | Signing and sending are two separate stages, each recorded with its own timestamp: signing moves the process to **Signed** (signed, not yet sent), and sending moves it to **Sent** (§10.1). They stay separate so that the flow is the same on every channel. On some channels they are two separate acts — for RPAD, the signed copy is printed, put in the envelope and posted, and only then marked sent. On others, nothing stands between them — for SMS, the system can send the signed document as soon as it is signed. So whether a screen signs and sends in one click is a UI decision, open only to someone who holds both Process signer and Process dispatcher (`DSP-02`). Either way, the process passes through Signed to Sent, and both are recorded. |

Pending task attributes — name, users, visibility, triggers — are owned by
[`pending-tasks.md`](pending-tasks.md).

---

## 10. Dispatch and status

| ID | Requirement |
|---|---|
| `DSP-01` | Send is a separate act from signing (`SGN-04`). Send and update status are themselves two separate steps. Each is done either by the system or by a person, set per channel (§6.2), independently of the other. |
| `DSP-02` | Where a channel's send is by the system, the system carries out the send — but it is still its own action, separate from signing (`SGN-04`). Whether a screen sends straight after signing or waits for a separate send action is a UI decision. Sign-and-send in one click is offered only to someone who holds both Process signer and Process dispatcher for that process (`SGN-01`, `DSP-03`); anyone else signs, and the process waits at Signed for a dispatcher. Where a channel's status update is by the system, the system updates the process's status from what the receiving system reports — by polling or by callback. |
| `DSP-03` | A **Process dispatcher** sends a process. Where the channel's send is manual, they mark it sent once the document has actually left in that form. Where the send is by the system, they click Send, and the system carries out the send (`DSP-02`). Where a channel's status update is manual, a **Process reporter** records the outcome when the acknowledgement, tracking update or report comes back; where it is by the system, the system is the reporter. Each person must hold that role for the process's type and channel ([`court-roles.md`](court-roles.md)); the dispatcher and reporter may be different people. |
| `DSP-04` | Every process carries its own status, status date and remark, independent of every other process — including another process for the same recipient (§3). There is no status that spans several processes. |
| `DSP-05` | A process's status moves through the vocabulary in §10.1 only. |
| `DSP-06` | A process is closed when it reaches a terminal status. A process not yet sent is also closed when its expiry date passes (`EXP-02`). |
| `DSP-07` | A process's non-delivery does not create a new process. A fresh process requires a fresh order, which starts a new round. |
| `DSP-08` | Setting a process to a terminal outcome status carries the status itself (§10.1), an optional free-text comment, and an optional supporting file upload. This applies whether the status arrives through a person's manual entry or through an automatic webhook/poll report. |
| `DSP-09` | Where the status set is negative — Not delivered or Not executed — an additional **reason** field is required, chosen from a dropdown. The reasons are master data, which may differ by state, process type and channel (§13.2). |
| `DSP-10` | A proclamation By hand is signed, then sent, then Executed — three stages, each recorded separately. Since all that happens physically is that the signed copy is printed and affixed, a Process dispatcher records Sent and Executed together in one action, Mark as published (§6.2). However a proclamation is published — affixed, or in a newspaper — it is recorded Executed; publication in a newspaper is not tracked separately. |
| `DSP-11` | A process is **Errored** when the system tries to send it and the send fails — for example, a technical issue on our side or the receiving system's, the receiving system rejecting it, or an invalid mobile number. This arises only on a channel whose send is by the system (§6.2); where a person sends, a failure at the destination is Not delivered. A process sent by Police (NSTEP) is also Errored when the court rejects its service report in CIS ([`cis-mapping/punjab-haryana.md`](cis-mapping/punjab-haryana.md) `CIS-03a`). An Errored process may be resent by a **Process dispatcher**, as the same process — not a new one, and with no new order. It goes back to Sent. |

### 10.1 Process status vocabulary

| Status | Terminal | Meaning |
|---|---|---|
| Pending steps | no | The party directed to take steps still has a step to do — pay the court fee balance (§7), hand in the envelope (§8), or both, whichever this process needs. It moves on only once every step that applies is done, in any order. A process that needs neither starts at Pending signature. |
| Pending signature | no | Steps done, or none needed; waiting for a Process signer (§9). |
| Signed | no | Signed, not yet sent (`SGN-04`). Where the system sends on signing, the process passes straight through to Sent (`DSP-02`). |
| Sent | no | Dispatched. |
| Delivered | yes | Reached its destination. Depending on the channel: for SMS and Email, whatever is decided at implementation (§6.2); an acknowledgement card signed and returned; a Process reporter's recorded outcome for e-Post; a service/execution report from the station; a Process reporter's recorded outcome for By hand. |
| Not delivered | yes | The attempt reached the destination and failed — refused, addressee not found, returned undelivered. The reason is recorded as the remark. |
| Errored | no | Could not be carried at all — invalid number, the receiving system rejected it — or, for Police (NSTEP), the court rejected the service report in CIS (`DSP-11`). Distinct from Not delivered, where an attempt was made at the destination. The same process may be resent (`DSP-11`). |
| Expired | yes | The expiry date passed before the process was sent (`EXP-02`). |
| Recalled | yes | The process was recalled by a Process dispatcher before an outcome was reached (`PIA-01`). |

For warrant, proclamation and attachment, **Delivered** is labelled *Executed* and **Not
delivered** is labelled *Not executed*. The underlying status is the same.

---

## 11. Expiry

| ID | Requirement |
|---|---|
| `EXP-01` | Every process carries an expiry date. By default it is midnight at the end of the day before its hearing (`PRC-06`) — that is, 00:00 IST on the hearing date. |
| `EXP-01a` | If the hearing date changes before a process is signed, its expiry date moves with it (`EXP-01`). Once a process is signed, its expiry date does not change, and nothing else is done to it. |
| `EXP-02` | When the expiry date passes, a process that has not been sent — Pending steps, Pending signature, Signed or Errored — is marked Expired and closed, and every pending task open on it is closed. A process that has been sent does not expire: it stays open until its outcome is recorded or it is recalled (`PIA-01`). |
| `EXP-03` | A process that expires before it is signed, or that is Signed but expires before it is sent, is never dispatched. |

---

## 12. Post-issue actions

A signed, dispatched process may be overtaken by events.

| ID | Requirement |
|---|---|
| `PIA-01` | **It is no longer wanted** — for example, the court recalls a warrant or grants bail. A **Process dispatcher** recalls it, process by process: they choose one or more processes that have no outcome yet, sent or not, and each chosen process is marked Recalled. A process recalled before it is sent is never dispatched — in effect, a cancellation — and any task open on it closes. A screen may suggest selecting every such process for that recipient in that round, but the choice is the dispatcher's. For a sent process: where the channel's send is by the system, recalling tells the receiving system; where it is manual, the dispatcher recalls it once the recall has been communicated. |

When the hearing date moves, an unsigned process's expiry moves with it and a signed
process's stays, and nothing else is done to a signed process (`EXP-01a`).

---

## 13. What varies by state

### 13.1 Available channels

Which channels each state offers (`PRC-04`): **At launch**, **Post-launch**, **Not at launch** (not planned, but not ruled out) or **Never**.
Each channel's send and status update are set as System or Manual in §6.2.

| Channel | Kerala | Gujarat | Punjab & Haryana |
|---|---|---|---|
| SMS | At launch | At launch | At launch |
| Email | Post-launch | Post-launch | Post-launch |
| RPAD | At launch | At launch | At launch |
| e-Post | Post-launch | Post-launch | Post-launch |
| Police (RPAD) | At launch | At launch | At launch |
| Police (NSTEP) | Not at launch — Police (iCOPS) in its place | At launch | At launch |
| Police (iCOPS) | At launch | Never — iCOPS is Kerala's | Never — iCOPS is Kerala's |
| By hand | At launch | At launch | At launch |

What is collected at filing is owned by [`efiling.md`](efiling.md). Who
holds which role is in [`court-roles.md`](court-roles.md) §3.

### 13.2 Master data: reasons for non-delivery

The reasons offered when a process is recorded Not delivered or Not executed (`DSP-09`).
The list may differ by state, process type and channel. This master is held here until it has a
document of its own.

`[OWNER]` Every state uses the same lists, on every channel. They are Kerala's lists from today's system, with the reasons NSTEP reports added so that none is lost when a result comes back from CIS ([`cis-mapping/punjab-haryana.md`](cis-mapping/punjab-haryana.md) `CIS-03a`):

| Process type | Kerala | Gujarat | Punjab & Haryana |
|---|---|---|---|
| Warrant | Accused not found · Address not found · Door locked · Person not present · Delivery refused · Absconding · SHO sought time · Other | Accused not found · Address not found · Door locked · Person not present · Delivery refused · Absconding · SHO sought time · Other | Accused not found · Address not found · Door locked · Person not present · Delivery refused · Absconding · SHO sought time · Other |
| Every other process type | Address not found · Door locked · Person not present · Delivery refused · Absconding · Other | Address not found · Door locked · Person not present · Delivery refused · Absconding · Other | Address not found · Door locked · Person not present · Delivery refused · Absconding · Other |

---

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`process` there appears here automatically. A downloaded copy of this
document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Process
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("process")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=process -->

*Copy of the rows tagged `process` in the master Pending tasks (Court Side) table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Task name | Due | Created when | Closed when | Users | Category | Link to workflow | Visibility | Action label |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Receive envelope — {processType} to {recipientName} | None | An RPAD or Police (RPAD) process is created (`STP-01`), alongside the citizen-side task to hand in the envelope. | (1) Completed: receipt of the envelope is recorded (`STP-02`). (2) Expired: the process expires (`EXP-02`) or is recalled (`PIA-01`). | Envelope receiver, for the process's type and channel (court-roles `RLE-09`) |  | Opens the process to record receipt of its envelope. | All courtroom employees | Record receipt |
| Sign {processType} — {recipientName} | None | The process's fee (§7) and, for RPAD and Police (RPAD), envelope (§8) prerequisites are met (`SGN-02`). | (1) Completed: the process is signed (`SGN-04`). (2) Expired: the process expires (`EXP-02`) or is recalled (`PIA-01`). | Process signer, for the process's type and channel (court-roles `RLE-09`). Several can be selected and signed in one action, each still signed separately (`SGN-03`). | Sign | Opens the process to sign it. | All courtroom employees | Sign |
| Send {processType} — {recipientName} by {channel} | None | (1) The process is signed (`SGN-04`), on every channel: on a manual channel the dispatcher marks it sent, on a system channel they click Send. (2) Not created where it is signed and sent in one click (`DSP-02`). | (1) Completed: the process is marked sent, or sent (`DSP-03`). (2) Expired: the process expires (`EXP-02`) or is recalled (`PIA-01`). | Process dispatcher, for the process's type and channel (court-roles `RLE-09`) |  | Opens the process to send it, or to mark it sent. | All courtroom employees | Send on a system channel, Mark as sent on a manual one |
| Record outcome — {processType} to {recipientName} by {channel} | None | (1) The process is sent, on a channel whose status update is Manual (§6.2). (2) Not created where the status update is by the system. | (1) Completed: a terminal outcome is recorded (`DSP-08`). (2) Expired: the process expires (`EXP-02`) or is recalled (`PIA-01`). | Process reporter, for the process's type and channel (court-roles `RLE-09`) |  | Opens the process to record its outcome. | All courtroom employees | Record outcome |

<!-- master-table-copy:end -->

The four court-side tasks (`SGN-02`): Receive envelope, Sign, Send and Record outcome.

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Process
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("process")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=process -->

*Copy of the rows tagged `process` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Task name | Due | Created when | Closed when | Users | Category | Link to workflow | Visibility | Action label |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Pay ₹{amount} process fee for {process type} — {case name} | The expiry date of the round's processes (`EXP-01`). What sets that date is open (Q-6). | An order of a Process-category type is issued, and the court fee for the round, net of the case's pool, plus any e-Post channel fee, leaves a balance due (`FEE-05`, `FEE-06`). Nothing is created where nothing is due. | (1) The payment is completed (`FEE-08`). (2) The expiry date (hearing date minus 1 day) passes — the task closes with the processes (`EXP-02`). | All users on the side of the party directed to take steps (`PRC-07`, `AUT-02`). | Pay | Opens the payment modal, showing the amount per process and what the case's pool already covers (`FEE-04`, `FEE-05`). | Same side of case | Pay |
| Submit envelope for {process type} - {case name} | The process's expiry date (`EXP-01`). What sets that date is open (Q-6). | An RPAD or Police (RPAD) process is created — one task per process, so two addresses mean two tasks (`STP-01`, `STP-03`). | (1) Court staff record receipt of the envelope (`STP-02`). The party cannot close the task. (2) The expiry date passes (`EXP-02`). | All users on the side of the party directed to take steps (`PRC-07`, `AUT-02`). | File/Submit | Opens the process details: what the envelope must be addressed to — the recipient's postal address for RPAD, the police station's for Police (RPAD) — and where to hand it in. | Same side of case | View details |

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Process
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("process")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=process -->

*Copy of the rows tagged `process` in the master Notifications table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Trigger | Recipients | Content | Live | Channels | States |
| --- | --- | --- | --- | --- | --- |
| Steps become due on a process — a court fee balance to pay or an RPAD envelope to hand in | Users on the side of the party directed to take steps (`PRC-07`) | `Take steps for the issue of {#processtype} to {#recipient} in case {#casenumber}. Log in at {#link}. - {#courtsignature}` | Yes | SMS, Email | P&H, Gujarat |
| A process's outcome is recorded — Delivered, Not delivered, Executed or Not executed | All users on the case | `Status of {#processtype} to {#recipient} in case {#casenumber} updated to {#status}. - {#courtsignature}` | No | In-app | P&H, Gujarat |
| A process is recalled | All users on the case | `{#processtype} to {#recipient} in case {#casenumber} has been recalled. - {#courtsignature}` | Yes | SMS, In-app | P&H, Gujarat |
| A process is sent to its recipient by SMS | The process's recipient (accused or witness) | `The court has issued a {#processtype} to you in case {#casenumber}. View it at {#processlink} - {#courtsignature}` | Yes | SMS | P&H, Gujarat |

<!-- master-table-copy:end -->

Three process notifications — steps due, outcome recorded, recalled. Errored and Expired
send no notification.

### Events

```superhuman-view
name: Events — Process
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("process")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=process -->

*Copy of the rows tagged `process` in the master Events/Case Updates table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Category | Event | Link to | Associated entity | Details |
| --- | --- | --- | --- | --- |
| Process | {Process Type} Issued | The order which triggered the workflow | Process | The workflow for a notice, summons, warrant, proclamation, attachment or custom process is started. An order triggers it (`PRC-01`). |
| Process | Payment for {Process Type} Completed | The order which triggered the workflow | Process | The party directed to take steps pays the balance due for the round: the court fee, and the channel fee for an e-Post process (`FEE-05`, `FEE-06`). |
| Process | Envelope for {Process Type} received | The order which triggered the workflow | Process | An Envelope receiver records receipt of the envelope for an RPAD or Police (RPAD) process (`STP-02`). |
| Process | {Process Type} Sent | The process document | Process | A Process dispatcher sends the process: clicks Send where the channel sends by system, or marks it sent (posted, handed over or published) once it has actually left (`DSP-03`, §6.2). |
| Process | {Process Type} Status Updated - {Status} | The process document + execution report if available | Process | This event occurs when the process is marked as delivered/executed/not delivered/not executed |
| Process | {Process Type} Expired | The process document | Process | Process steps were not taken in time |
| Process | {Process Type} Recalled |  | Process | A Process dispatcher recalls a process that is no longer wanted, sent or not, before its outcome is recorded (`PIA-01`). |

<!-- master-table-copy:end -->

---

## 14. Open questions

| # | Question | Blocking? |
|---|---|---|
| `Q-15` | The police-station master data for all the states (`PRC-08`) is yet to be received. | No |

---

## 15. Future enhancements

Not at launch. Recorded so they are designed for, not built.

- **Police station from the PIN code.** If an API or dataset is found that maps PIN codes
  to police stations, the system works out the police station from the recipient's
  address on a police channel, in place of leaving it blank (`AUT-04`, `PRC-08`).
- **Exclude addresses where delivery is not taking place.** Ways to stop pre-selecting an
  address where we know delivery is not taking place — for example, an earlier process
  came back because the address is incorrect (`AUT-07`).
- **Revoking a secure link.** In a later version, the system revokes a process document's
  secure link — when, and whether after a set time, is decided then (`TPL-05`).
- **Processes waiting for the court fee.** In a later version, court staff can see the
  processes at Pending steps whose court fee balance the party has not yet paid (§7,
  §10.1). There is no action for court staff on them. It is not needed in Gujarat or
  Punjab & Haryana, which charge no process court fee
  ([`payment-logic.md`](payment-logic.md)).

## Change log

- v14.23 — 2026-12-29; the links to CIS now point to cis-integration.md and the state CIS mappings: the CIS PRDs were split into cis-integration.md (how the integration works) and one mapping per state.
- v14.22 — 2026-12-23; `DSP-11` and §10.1: `[OWNER]` a process sent by Police (NSTEP) is also Errored when the court rejects its service report in CIS, and may then be resent ([`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md) `CIS-03a`).
- v14.21 — 2026-12-23; §6.3: `[OWNER]` a proclamation may also go by Police (NSTEP), as in Panchkula, where proclamations go to the police through NSTEP; §A2 and §2 say that on a police channel the police publish it ([`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md) §3.7).
- v14.20 — 2026-12-23; §13.2: `[OWNER]` the reasons for non-delivery are the same in every state and add the reasons NSTEP reports, so none is lost when a result comes back from CIS ([`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md) `CIS-03a`). A warrant gains Address not found, Door locked, Person not present and Delivery refused; every other process type gains Absconding; Accused absconding is renamed Absconding.
- v14.19 — 2026-12-23; §6.2: the result of process sent by Police (NSTEP) comes back from CIS in the same end-of-day batch that sends it ([`cis-integration-punjab-haryana.md`](cis-integration-punjab-haryana.md) §1.1), not by polling CIS.
- v14.18 — 2026-12-23; [OWNER] new `TPL-05` (§6.1): each process document has its own secure link, which cannot be guessed or worked out from the case details, can be revoked, and fits in a single SMS; a process sent by SMS or Email carries it. Revoking a secure link added to §15 Future enhancements. §6.3: a proclamation may also go by Police (iCOPS), matching its template; the sentences under the matrix that repeated it in words are removed, and §A2 no longer says a proclamation goes By hand only.
- v14.17 — 2026-12-23; [OWNER] §6.1 links to the Process Templates page, which holds every process template needed for launch; `Q-16` (the format of each process type) is answered there and removed.
- v14.16 — 2026-12-23; [OWNER] an attachment's RPAD or e-Post destination is the Collector's office entered on the order, not the recipient's address (`PRC-05`, §6.2).
- v14.15 — 2026-12-22; [OWNER] **an attachment goes by post, not by police** (§A1, §3, §6.3): it is addressed to the District Magistrate or Collector and takes RPAD (default) or e-Post; it no longer takes police channels.
- v14.14 — 2026-12-21; `Q-16`: the question whether a warrant carries a QR code opening the latest hearing date is removed; it now links to [`landing-page.md`](landing-page.md) `WEB-03`, which sets the case page that the summons, warrants and proclamation print and open by QR code.
- v14.13 — 2026-12-18; [OWNER] **a summons may go By hand** (§6.3): the matrix ticks By hand for Summons, and §A2 and the note under the matrix name summons among the process types that take it. *Reason: a summons may be delivered by court staff in person.* [OWNER] **A warrant By hand goes to a police station**: the police station is entered and pre-filled for it as on a police channel, and it is the warrant's destination (`PRC-03`, `PRC-05`, `AUT-04`, §A5, §6.2). *Reason: court staff take the warrant to the police station, and the warrant is addressed to its Station House Officer.*
- v14.12 — 2026-12-12; version history moved from the Status line to this change log, word for word. No requirement changed.
- v14.11 — 2026-11-26; **a process carries its order item's other fields**: §3.1 gains *Order item fields* — every field of the triggering order item beyond the named attributes, such as a warrant's type, bond amount and number of sureties, or a notice's type. They are set when the process starts and do not change. Its template may use them, a template may be chosen by one of their values, and screens listing processes may show them (new `TPL-03`, `TPL-04`; `TPL-01` and A2 aligned). The template is set by the recipient's party type, such as accused or witness, not by the individual recipient (`TPL-01`, `TPL-02`, A2). `TPL-02` rewritten in plain language: one template per process type and recipient's party type, used on every channel unless a channel has its own, and one per value of an order item field that sets the template. `Q-16`: a warrant has two formats, bailable and non-bailable.
- v14.10 — 2026-11-26; §6.3 no longer says a deployment runs Police (NSTEP) or Police (iCOPS) but not both: today each offers one, which is the default, and a deployment may offer both later.
- v14.9 — 2026-11-26; §13.1: Kerala's Police (NSTEP) is **Not at launch**, with Police (iCOPS) in its place — not ruled out later; new value Not at launch.
- v14.8 — 2026-11-26; `Q-16` now includes whether a warrant carries a QR code that opens the latest hearing date, which would need a screen to show it.
- v14.7 — 2026-11-26; **new §13.2 Master data: reasons for non-delivery**, held here until it has a document of its own: the reasons may differ by state, process type and channel; for now every state uses Kerala's lists from today's system, the same on every channel — one for warrant, one for every other process type (`DSP-09`).
- v14.6 — 2026-11-26; **the outcome comment is optional** (`DSP-08`, §3.2), like the supporting file.
- v14.5 — 2026-11-26; **§15 Future enhancements gains a view of processes waiting for the court fee**: court staff see the processes at Pending steps whose court fee balance is unpaid, with no action for them; not needed in Gujarat or Punjab & Haryana, which charge no process court fee.
- v14.4 — 2026-11-16; **§6.2 gains a column, Next action after signing**: Send on SMS, Email, Police (NSTEP) and Police (iCOPS); Mark as posted on RPAD, Police (RPAD) and e-Post; Mark as handed over on By hand, and Mark as published for a proclamation By hand. **Mark as published records Sent and Executed together** for a proclamation By hand, done by a Process dispatcher, in place of a screen recording both when the signed copy is downloaded (`DSP-10`, §A5).
- v14.3 — 2026-11-03; **new §3.1 and §3.2 list a process's attributes** — what it starts with (process type, recipient, channel, destination, police station on a police channel, hearing, party directed to take steps, order and round, expiry date) and what it gathers over its life (status, status history, steps, signature, outcome details), each linked to its requirement. None of the start attributes changes, except that the hearing's date may move (`EXP-01a`). "Address" is now "destination". A2 and `PRC-01` point to §3.1. **The hearing need not be set in the same order** — a process takes the hearing the order sets, if it sets one, otherwise the case's existing next hearing (`PRC-06`). **A new destination may be added on the order screen** (`PRC-05`, `AUT-08`), and is saved to the recipient's record so later rounds offer it. **A hearing-date change changes nothing on the process**, apart from an unsigned process's expiry; a screen looks up the case's latest hearing date where it needs it (`PRC-06`). The warrant's QR code for the latest hearing date is removed from `PRC-06`. **New §15 Future enhancements**: working out the police station from the PIN code, if a PIN-code-to-police-station API or dataset is found; `PRC-08` and `AUT-04` now say "at launch". Also in §15: excluding from pre-selection addresses where we know delivery is not taking place (`AUT-07`). The channels pre-selected per process type move from `AUT-08` into the §6.3 table, marked Default; `AUT-08` no longer restates `PRC-05`. **A template is set per channel too** — by process type, recipient and channel — though one template is created for all channels and used on each unless a channel's own is specified (new `TPL-02`, `TPL-01`, `SGN-01`, §A2). `SGN-04` rewritten in plain language, with RPAD and SMS as the example of why sign and send are separate stages. The note on Gujarat's warrant signer (`SG-04`) is removed from §9. `DSP-11` now says when a process is Errored: a system send that fails, for example on a technical issue. **Only an unsent process expires** — a sent process stays open until its outcome is recorded or it is recalled (`EXP-02`, `DSP-06`, `SGN-02`, §10.1, §4, §A3). **§13.2 Court fee per process type is removed**, with `Q-12`; the fee per process type will have its own document.
- v14.2 — 2026-10-25; **§10.1 splits Pending into Pending steps, Pending signature and Signed**: Pending steps holds a process until every step it needs is done — fee balance paid, envelope received, or both, in any order; a process that needs neither starts at Pending signature. Where the system sends on signing, the process passes through Signed straight to Sent, and both are recorded (`SGN-04`, `SGN-02`).
- v14.1 — 2026-10-25; **Errored is not terminal**: a Process dispatcher may resend the same process (`DSP-11`, §10.1).
- v14 — 2026-10-25; **three process roles, each held per process type and channel** ([`court-roles.md`](court-roles.md)): a **Process signer** signs, a **Process dispatcher** marks sent and records a recall, a **Process reporter** records the outcome (§A4, `SGN-01`, `DSP-03`, `PIA-01`, §6.2). Warrant signer is gone — a warrant is signed by whoever holds Process signer for warrants. The Post Officer no longer appears here; e-Post is dispatched and reported by those roles. The dispatcher either marks a process sent (manual send) or clicks Send, which triggers the system calls (system send); where the status update is by the system, the system is the reporter (§A4, `DSP-03`). Sign-and-send in one click needs both Process signer and Process dispatcher (`DSP-02`). Removed the references to the Sign process screen design (§A4, §9). Status **Failed** renamed **Errored** (§10.1). **A process expires, by default, at midnight at the end of the day before its hearing** (`EXP-01`); `Q-6` resolved. `PIA-02` (warrant on a hearing-date change) removed: what happens to any live process when its hearing moves is `Q-4`. **A hearing-date change moves an unsigned process's expiry; a signed process's expiry stays** (`EXP-01a`). **Recall is process by process** — a Process dispatcher recalls one or more processes with no outcome yet, sent or not — before sending it is in effect a cancellation; a screen may suggest all of the recipient's, but the dispatcher chooses (`PIA-01`); it is no longer a pending task. **§13 cut to the channels available**; fees and roles are configuration owned by the fee master, the e-filing handover and court-roles; §13.1 is a table of available channels per state — Kerala, Gujarat, Punjab & Haryana — each At launch, Post-launch or Never; filled 2026-10-25: SMS, RPAD, Police (RPAD) and By hand at launch everywhere; Email and e-Post post-launch; Police (iCOPS) Kerala only, at launch; Police (NSTEP) Gujarat and Punjab & Haryana, at launch (`Q-5` resolved). New **§13.2 Court fee per process type**, per state: Kerala ₹2 for notice, summons and warrant, ₹0 for proclamation, attachment and custom process; Gujarat and Punjab & Haryana to be confirmed (`Q-12`). Open questions: `Q-1`, `Q-2`, `Q-7`, `Q-8`, `Q-14` resolved; `Q-4` narrowed; `Q-11` moved to [`court-roles.md`](court-roles.md); `Q-13` removed — it returns with the channel-fee requirement. Newspaper publication of a proclamation is recorded Executed, not tracked (`DSP-10`). Resolved open questions removed; open questions now also carry items yet to be done — new `Q-16` (the PDF template per process type); `Q-15` now records that the police-station master data is yet to be received. Part A (A2–A5) rewritten to the latest requirements. `Q-4` closed: nothing else is done to a signed process when the hearing moves (`EXP-01a`). Linked records gains **Notifications** and **Events** views; three notifications drafted in `pending-task-drafts.md` §8 — steps due, outcome recorded, recalled; none for Errored or Expired. Court-side tasks and notifications written to the master tables 2026-10-25; events: Reissued removed, envelope event renamed *Envelope for {Process Type} received*, Issued details include custom process. Custom templates a court creates itself are out of scope for launch (§6.1). Who a process type may name as recipient is backend configuration, not set from the UI (§2). §4 adds who signs to what varies between processes. **By hand has a destination** — the recipient's postal address, like every other postal channel — and fans out per address; it differs only in how it is sent and its outcome recorded (§6.2, `PRC-05`, §A5). **The police-station master covers every state**, since a police channel can send to a station in any state (`PRC-08`); whether we will have that data is `Q-15`. The note on SP/Commissioner offices (`SG-09`) is removed. With more than one accused, none is pre-selected (`AUT-05`). The police station is pre-filled only from one already held against the address, from e-filing or an earlier round, otherwise blank — the system does not work it out from the address (`AUT-04`, `PRC-08`). For SMS and Email, what counts as Delivered is left to implementation (§6.2); `Q-9` closed. The police return portal (`SG-10`) is a way for the executing officer to update status as Process reporter, not a new channel (§6.2). Custom process may also go By hand (§6.3). `FEE-01` reworded: the court fee is flat per process type and may be zero for some. The court fee and channel fee may go through different payment gateways, making them two payments (`FEE-06`, `Q-13`). New role **Envelope receiver** records receipt of the RPAD and Police (RPAD) envelope, in place of "court staff" (`STP-02`, §A4). §6.2 defines System (the step happens digitally, such as an API call) and Manual (a person records something that happened offline). **Each manual step of a process has a court-side pending task** for the holders of that step's role; how staff lists are built is for the implementer (`SGN-02`); a Court Side view is under Linked records and the tasks are drafted in `pending-task-drafts.md`.
- v13 — 2026-10-25; **the process workflow is separate from the order's** — the order triggers it, loosely coupled, and starts each process with one process type, recipient, channel and address, plus the police station on a police channel (§A2, `PRC-01`); A1 and §1 no longer say the court does not deliver.
- v12 — 2026-10-19; order items' variables are no longer locked or optional, and order items carry no template text (see [`dropped-ideas.md`](dropped-ideas.md)); links point at the e-filing handover, after the e-filing, scrutiny and registration handover was split in two.
- v11 — 2026-10-18; **court-side work is named by role** ([`court-roles.md`](court-roles.md)): a warrant is signed by a **Warrant signer**, every other process by a **Process signer** (`SGN-01`); marking sent, recording the outcome and recording a recall are done by a **Process dispatcher** (§6.2, `DSP-03`, `PIA-01`); the channels and police station are order data. The CMO and Magistrate no longer hold permissions here.
- v10 — 2026-09-30; 2026-10-15: **new By hand channel** (§6.2) — no envelope, no destination; the CMO marks it sent and records the outcome. Warrant may take it; **a proclamation takes By hand only**, and a screen may record it Sent and Executed once the signed copy is downloaded (`DSP-10`); `Q-2` resolved for affixation. **System send is still its own step** — whether a screen sends on signing is a UI choice (`DSP-02`). 2026-10-12: **recipient vs addressee clarified** (§2) — the recipient is the person the process names and never changes; a warrant, proclamation or attachment is *addressed* to the police; "addressee" no longer used for the person named (`SGN-01`, `DSP-04`, `PIA-01`, `Q-2`). **police is now a channel, not a flag.** The channels are SMS, Email, RPAD, e-Post, Police (RPAD), Police (NSTEP) and Police (iCOPS) (§6.2); which are available is configured per deployment (`PRC-04`) — Kerala runs Police (iCOPS) in place of Police (NSTEP). **Send and update status are two separate steps**, each set per channel as System or Manual (`DSP-01`, §6.2). A company accused and each of its persons in charge are separate recipient options (`PRC-02`). New §5.1: the system fills in and pre-selects what it can, including the party directed to take steps and the police station from the recipient's address (`AUT-01`–`AUT-04`); a police-station master is required for every state (`PRC-08`). **Fees split into court fee and channel fee** (§7): the court fee is flat per process and held as one pool on the case; the channel fee is e-Post only, from a fee service, not at launch; whether the two are paid separately is open (`Q-13`). Notice takes SMS, Email, RPAD and e-Post only (§6.3). 2026-10-01: **§5.1 pre-selection rules added** (`AUT-05`–`AUT-09`) — recipient, addresses and channels pre-selected in the issue-process pop-up, switching from the accused to the one unexamined witness once the accused has joined. **A warrant no longer prints its returnable date** — it carries a QR code that opens the latest hearing date, so a hearing-date change needs no replacement warrant (`PRC-06`, `PIA-02`; `PIA-03` removed). New **Linked records** section: the module's two citizen-side pending tasks, held in the Pending Tasks master table and tagged `process` there. **Court-side work is not a pending task** — it is a list of processes, segregated by status (`SGN-02`). `STP-03` now gates each process on its own single envelope, not the round's. Each process is signed separately, even where content is identical (`SGN-03`). **The signer is set by process type** — CMO or Magistrate; a warrant is signed by the Magistrate (`SGN-01`). The "via police" flag (`VIA-01`–`VIA-04`) is removed. For a police channel the police station is entered, alongside the recipient (`PRC-03`). A warrant, proclamation or attachment is addressed to the police, so these three take police channels only (§6.3). The template is set by process type + recipient and is the same on every channel (`TPL-01`). WhatsApp and police via e-Post are no longer in the channel list. Miscellaneous process is renamed **custom process**. Supersedes v9 — 2026-09-30 (plain-language rewrite of the via-police explanation) and v8 — 2026-09-27 (warrant always via police; SMS/WhatsApp-to-police gap as a data fact). Earlier: v7 (process as the atomic unit — one per addressee, per channel, per address, §3 — carried forward unchanged); v6 (via police as one flag per process); v5 (recipient chosen per channel); v4–v2 (e-Post manual/Post Officer; status-update fields; `Q-3` resolved); v1 — 2026-09-16 (first draft). Still defines the channel list and the per-process status vocabulary, which `SVC-15` of `view-case.md` records as a gap.
