# CIS Integration

**Status:** v0.14 — 2026-12-04; `Q-9` (the court's actions from the June report) removed; not a question for this PRD. **Status:** v0.13 — 2026-12-04; how DRISTI writes to CIS and what happens when CIS can't be reached or rejects data are out of scope (defined elsewhere): §4 *Applies to every touchpoint* removed, `Q-6` and `Q-8` withdrawn. Open questions (now §4) split into master data from CIS (§4.1), fields to send (§4.2) and other questions (§4.3). New `Q-14` to `Q-17` (hearing purposes, hearing outcomes and adjournment reasons, case outcomes, process dispatch statuses) and `Q-18` to `Q-23` (fields at each touchpoint, split out of `Q-1` and `Q-3`); `Q-1`, `Q-3` and `Q-11` narrowed. The `[GAP]` notes in `CIS-05`, `CIS-07`, `CIS-08`, `CIS-10`, `CIS-11`, `CIS-14` and `CIS-16` point to the new questions. **Status:** v0.12 — 2026-12-04; new `Q-13`: which fields go to CIS with process sent through NSTEP and with each dispatch status; `CIS-03` and `CIS-10` point to it. **Status:** v0.11 — 2026-12-04; §1: Kerala does not integrate with CIS (`Q-7` answered). **Status:** v0.10 — 2026-12-04; a requirement that applies in both Gujarat and Punjab & Haryana no longer names them; §3's introduction says a requirement that names no state applies in both, and `Q-12` no longer names them either (`CIS-05`, `CIS-06`, `CIS-07`, `CIS-08`, `CIS-11`, `CIS-03`, `CIS-10`, `CIS-03a`). **Status:** v0.9 — 2026-12-04; Gujarat and Punjab & Haryana are taken to exchange the same data with CIS except where a difference is known (the case numbers): `CIS-05`, `CIS-06`, `CIS-07`, `CIS-08`, `CIS-10` and `CIS-11` now cover both states, and the Gujarat gap rows `CIS-15`, `CIS-17` to `CIS-21` are withdrawn. `[DERIVED]` marks removed throughout. New `Q-12`: CIS's list of case stages and how DRISTI's primary stages map to it (`CIS-06`). `Q-1` now asks only Gujarat's number-related gaps (`CIS-13`, `CIS-14`, `CIS-16`); `Q-3` is no longer limited to Punjab & Haryana. §2 updated. **Status:** v0.8 — 2026-12-04; §3 says only what is exchanged at each touchpoint: a *Gets from CIS* part with nothing known to come back is removed (§3.4, §3.5, §3.6.1, §3.6.3, §3.6.4), and so are the lines saying a state has no exchange (§3.2, §3.6.2) or pointing to another touchpoint (§3.6.2). v0.7 — 2026-12-04; §3.1 no longer says when Gujarat gets its first numbers from CIS. v0.6 — 2026-12-04; cognizance, application decided and case disposed are no longer touchpoints of their own: each is an order item, so they are now parts of one touchpoint, **Order takes effect** (§3.6), when an order is signed and its order data complete (order-generation `CMP-04`). §3.6.1 covers every order (`CIS-08`, `CIS-19`, which now say "takes effect" rather than "signed"), then Cognizance (`CIS-16`, `CIS-04b`), Application action (`CIS-09`) and Disposal (`CIS-11`, `CIS-21`). Seven touchpoints; stage changes are now §3.4, hearings §3.5, process §3.7. No ID changed. **Status:** v0.5 — 2026-12-04; every touchpoint in §3 now has a *Sends to CIS* and a *Gets from CIS* part. Where it isn't known what is sent, a `[GAP]` row holds the place: new `CIS-12` (P&H fields at submission, `[DERIVED]`) and `CIS-13` to `CIS-21` (Gujarat, one per touchpoint); known requirements carry a `[GAP]` note for their open detail. `CIS-03` now covers sending process through NSTEP via CIS; the status coming back is new `CIS-03a`. §2 points to the new IDs. v0.4 — 2026-12-04; restructured by touchpoint: §2 is a table of every point where DRISTI and CIS exchange data, by state, and §3 has one section per touchpoint, replacing the earlier sections by direction and the workflow. `CIS-04` now covers only completion of scrutiny; the Gujarat registration number is `CIS-04a` and the case number `CIS-04b`. The report's kinds of data become `[DERIVED]` requirements `CIS-05` to `CIS-11` (registration details, stage changes, hearings, orders, application outcomes, process status, disposal). New touchpoint for stage changes ([`case-lifecycle.md`](case-lifecycle.md) §3). New `Q-10` (which channels' process status goes to CIS) and `Q-11` (hearing outcome and adjournment reason). v0.3 — 2026-12-04; brought in line with case-numbers v3.12 and process §6.2. New `CIS-04`: in Gujarat, DRISTI gets the filing number and CNR at completion of scrutiny, the registration number at registration (both together at Register for a case registered at Scrutiny) and the case number at cognizance. `CIS-02` is no longer `[DERIVED]` (case-numbers `CNO-15`). `CIS-03`: process to the police through NSTEP goes out via CIS and its status comes back through CIS in Gujarat as well as Punjab & Haryana, as process §6.2 sets out. §1.1: Gujarat and Kerala rows say what is already settled; §2: only step 4 is `[DERIVED]`; §4: the process row links process §6.2. `Q-1` and `Q-5` narrowed to what is still open. v0.2 — 2026-12-04; Punjab & Haryana filing number settled: DRISTI gives the case its filing number at draft, and the filing number CIS returns at submission is stored with the case (case-numbers `CNO-14`, `CNO-14b`). §2 steps 1–2 and `CIS-01` say so; the state summary lists the CIS filing number; the conflict note and `Q-2` are removed. v0.1 — 2026-12-04; structure drafted. Punjab & Haryana content comes from PUCAR's report to the P&H High Court Computer Committee (8 June 2026) and is marked `[DERIVED]` until confirmed. Gujarat is mostly open. Not ready for development. v0 — 2026-10-30; placeholder, not written yet.
**Audience:** developers and agents building the integration with CIS

What DRISTI sends to and receives from CIS, the court's case-management software, in
each state, and when. Which numbers CIS generates, and their formats, are in
[`case-numbers.md`](case-numbers.md).

How DRISTI writes to CIS, and what happens when CIS can't be reached or rejects the data,
are outside this PRD; they are defined elsewhere.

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
| Case submitted (§3.1) | Sends: open (`CIS-13`) | Sends the fields CIS needs (`CIS-12`); gets the CIS filing number and CNR (`CIS-01`) |
| Scrutiny completed (§3.2) | Sends the fields CIS needs (`CIS-14`, open); gets the filing number and CNR (`CIS-04`) | None known |
| Case registered (§3.3) | Sends registration and party details (`CIS-05`); gets the registration number (`CIS-04a`) | Sends registration and party details (`CIS-05`); gets the case number (`CIS-02`) |
| Case stage changes (§3.4) | Sends each stage change (`CIS-06`) | Sends each stage change (`CIS-06`) |
| Hearing held (§3.5) | Sends the hearing's date, outcome and adjournment reason (`CIS-07`) | Sends the hearing's date, outcome and adjournment reason (`CIS-07`) |
| Order takes effect: every order (§3.6.1) | Sends the order (`CIS-08`) | Sends the order (`CIS-08`) |
| Order takes effect: Cognizance (§3.6.2) | Sends: open (`CIS-16`); gets the case number (`CIS-04b`) | Sent as a stage change (§3.4) |
| Order takes effect: Application action (§3.6.3) | Whether Gujarat records an outcome for CIS is open (`CIS-09`) | Sends the outcome for CIS (`CIS-09`) |
| Order takes effect: Disposal (§3.6.4) | Sends the disposal details and how the case ended (`CIS-11`) | Sends the disposal details and how the case ended (`CIS-11`) |
| Process sent (§3.7) | Process to the police through NSTEP goes via CIS (`CIS-03`), and its status comes back (`CIS-03a`); sends each process's dispatch status (`CIS-10`) | Process to the police through NSTEP goes via CIS (`CIS-03`), and its status comes back (`CIS-03a`); sends each process's dispatch status (`CIS-10`) |
---

## 3. Touchpoints

Each touchpoint says what DRISTI sends to CIS and what it gets back. A requirement that
names no state applies in Gujarat and Punjab & Haryana. Where something is not known yet, a
`[GAP]` row holds its place.

### 3.1 Case submitted

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-12` | Punjab & Haryana: when a case is submitted, DRISTI sends CIS the fields CIS needs to generate the filing number and CNR. `[GAP]` Which fields (`Q-4`). |
| `CIS-13` | `[GAP]` Gujarat: whether DRISTI sends anything to CIS when a case is submitted (`Q-1`). |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-01` | Punjab & Haryana: when a case is submitted, DRISTI gets the CIS filing number and the CNR from CIS and records them against the case (case-numbers `CNO-14a`, `CNO-14b`). DRISTI's own filing number, given when the draft was created, stays the case's active number (case-numbers `CNO-14`, `CNO-16`). |

### 3.2 Scrutiny completed

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-14` | `[GAP]` Gujarat: when scrutiny is completed, DRISTI sends CIS the fields CIS needs to generate the filing number and CNR. Which fields (`Q-18`). |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-04` | Gujarat: when scrutiny is completed, DRISTI gets the filing number and CNR from CIS and records them against the case (case-numbers `CNO-02`, `CNO-05`). |

### 3.3 Case registered

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-05` | When the case is registered, DRISTI sends CIS the case's registration and party details. `[GAP]` Which fields (`Q-19`). |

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
| `CIS-07` | For each hearing, DRISTI sends CIS its date, its outcome and, where it is adjourned, the reason. `[GAP]` CIS's lists of hearing outcomes and adjournment reasons (`Q-15`), where DRISTI records them (`Q-11`), and which fields are sent (`Q-20`). Hearings and their states are in [`order-generation.md`](order-generation.md) §10. |

### 3.6 Order takes effect

An order takes effect when it is signed and its order data is complete
([`order-generation.md`](order-generation.md) `CMP-04`). Every order goes to CIS (§3.6.1).
Some order items also change what goes to CIS or what comes back (§3.6.2 to §3.6.4); the
order items are listed in [`order-template-catalogue.md`](order-template-catalogue.md).

#### 3.6.1 Every order

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-08` | When an order takes effect, DRISTI sends it to CIS. `[GAP]` What goes with it besides the signed document (`Q-21`). |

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
| `CIS-11` | When the case is disposed of, DRISTI sends CIS the disposal details and the case outcome ([`case-lifecycle.md`](case-lifecycle.md) §5). `[GAP]` Which fields (`Q-23`), and which of CIS's case outcomes each of DRISTI's maps to (`Q-16`). |

### 3.7 Process sent

**Sends to CIS**

| ID | Requirement |
|---|---|
| `CIS-03` | Process sent to the police through NSTEP goes out via CIS ([`process.md`](process.md) §6.2, Police (NSTEP)). `[GAP]` Which fields go to CIS with it (`Q-13`). |
| `CIS-10` | DRISTI sends CIS each process's dispatch status — issued, served or returned. `[GAP]` CIS's list of dispatch statuses (`Q-17`), for which channels (`Q-10`), and which fields go with each status (`Q-13`). |

**Gets from CIS**

| ID | Requirement |
|---|---|
| `CIS-03a` | The status of process sent through NSTEP comes back through CIS, and DRISTI records it in the case ([`process.md`](process.md) §6.2). `[GAP]` Which statuses come back (`Q-5`). |

---

## 4. Open questions

### 4.1 Master data from CIS

Lists of values that DRISTI has to take from CIS, or match to CIS, before it can send data.

| ID | Master data | Used for | Blocking |
|---|---|---|---|
| `Q-12` | CIS's list of case stages, and which CIS stage each of DRISTI's primary stages ([`case-lifecycle.md`](case-lifecycle.md) §3) maps to | Stage changes (`CIS-06`) | Yes |
| `Q-14` | CIS's list of hearing purposes, and whether DRISTI's master list of hearing purposes ([`order-template-catalogue.md`](order-template-catalogue.md), *Master data*) must match it | Hearings (`CIS-07`); the next hearing purpose in an order ([`order-generation.md`](order-generation.md) §9.2) | Yes |
| `Q-15` | CIS's lists of hearing outcomes and adjournment reasons | Hearings (`CIS-07`) | Yes |
| `Q-16` | CIS's list of case outcomes, and which one each of DRISTI's case outcomes ([`case-lifecycle.md`](case-lifecycle.md) §5) maps to | Disposal (`CIS-11`) | Yes |
| — | The outcome of a decided application for CIS: whether Gujarat records one, and Punjab & Haryana's list of values. Asked in [`application-lifecycle.md`](application-lifecycle.md) `Q-15` | Application action (`CIS-09`) | — |
| `Q-17` | CIS's list of process dispatch statuses (issued, served, returned are the ones the report names), and which CIS status each process status in [`process.md`](process.md) maps to | Process dispatch status (`CIS-10`) | Yes |
| `Q-5` | The statuses that come back from NSTEP through CIS, and which process status in [`process.md`](process.md) each maps to | Process through NSTEP (`CIS-03a`) | Yes |

### 4.2 Fields to send

At each of these, the fields DRISTI sends to CIS are not known yet.

| ID | Touchpoint | Question | Blocking |
|---|---|---|---|
| `Q-4` | Case submitted (§3.1), Punjab & Haryana | Which fields does CIS need to return the filing number and CNR (`CIS-12`)? | Yes |
| `Q-18` | Scrutiny completed (§3.2), Gujarat | Which fields does CIS need to generate the filing number and CNR (`CIS-14`)? | Yes |
| `Q-19` | Case registered (§3.3) | Which registration and party details are sent (`CIS-05`)? | Yes |
| `Q-20` | Hearing held (§3.5) | Which fields are sent for a hearing (`CIS-07`)? | Yes |
| `Q-21` | Order takes effect (§3.6.1) | What is sent with an order besides the signed document (`CIS-08`)? | Yes |
| `Q-22` | Cognizance (§3.6.2), Gujarat | Which fields does CIS need to generate the case number (`CIS-16`)? | Yes |
| `Q-23` | Disposal (§3.6.4) | Which disposal details are sent (`CIS-11`)? | Yes |
| `Q-13` | Process sent (§3.7) | Which fields are sent with process through NSTEP (`CIS-03`), and with each dispatch status (`CIS-10`)? | Yes |

### 4.3 Other open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-1` | Gujarat: does DRISTI send anything to CIS when a case is submitted (`CIS-13`)? | Yes |
| `Q-3` | Are there touchpoints beyond those in §3? The Punjab & Haryana report counts 19 points where DRISTI sends data to CIS without listing them. Is there a written field mapping? | Yes |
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
