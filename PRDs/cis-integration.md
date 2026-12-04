# CIS Integration

**Status:** v0.2 — 2026-12-04; Punjab & Haryana filing number settled: DRISTI gives the case its filing number at draft, and the filing number CIS returns at submission is stored with the case (case-numbers `CNO-14`, `CNO-14b`). §2 steps 1–2 and `CIS-01` say so; the state summary lists the CIS filing number; the conflict note and `Q-2` are removed. v0.1 — 2026-12-04; structure drafted. Punjab & Haryana content comes from PUCAR's report to the P&H High Court Computer Committee (8 June 2026) and is marked `[DERIVED]` until confirmed. Gujarat is mostly open. Not ready for development. v0 — 2026-10-30; placeholder, not written yet.
**Audience:** developers and agents building the integration with CIS

What DRISTI sends to and receives from CIS, the court's case-management software, in
each state, and when. Which numbers CIS generates, and their formats, are in
[`case-numbers.md`](case-numbers.md).

---

## 1. Context

CIS (Court Information System, version 4.0) is maintained by NIC and used in district
courts. It records case details, registration, case status, and orders and judgments.
Each court runs its own CIS instance, which syncs to NJDG (National Judicial Data Grid).
`[CURRENT]`

DRISTI does not replace CIS. CIS remains the court's official record and the route by
which case data reaches NJDG. DRISTI runs the case workflow, and court staff work in
DRISTI alone, without also entering the same data in CIS. `[DERIVED]`

*NJDG must keep receiving complete data for every case, and CIS is the only route to it.*

### 1.1 By state

| State | Integration with CIS |
|---|---|
| Gujarat | CIS generates the filing number, registration number, case number and CNR (case-numbers `CNO-06`). Everything else is open: what DRISTI sends to CIS, when, and how (`Q-1`). |
| Punjab & Haryana | CIS generates its own filing number, the CNR, the case number and the CRM number (case-numbers §3). DRISTI sends case data to CIS at 19 points in the case's life (§4). The detail is open (`Q-3` to `Q-6`). |
| Kerala | Open: whether Kerala integrates with CIS once it moves to this version (`Q-7`). |

---

## 2. Workflow

How a Punjab & Haryana case moves between DRISTI and CIS. `[DERIVED]`

1. The advocate or institution files the case in DRISTI. DRISTI gives the case its filing number when the draft is created (case-numbers `CNO-14`).
2. When the case is submitted, DRISTI sends CIS the minimum fields it needs. CIS returns its own filing number and the CNR, and DRISTI records both against the case (case-numbers `CNO-14a`, `CNO-14b`).
3. When the case is registered, CIS generates the case (registration) number and DRISTI records it.
4. Every later event in the case happens in DRISTI and is sent to CIS when it occurs (§4).

---

## 3. From CIS to DRISTI

| ID | Requirement |
|---|---|
| `CIS-01` | Punjab & Haryana: when a case is submitted, DRISTI gets the CIS filing number and the CNR from CIS and records them against the case (case-numbers `CNO-14a`, `CNO-14b`). |
| `CIS-02` | `[DERIVED]` Punjab & Haryana: when a case is registered, DRISTI gets its case (registration) number from CIS and records it against the case. |
| `CIS-03` | Punjab & Haryana: the status of process published to NSTEP comes back to CIS, and DRISTI shows it in the case. |

`CIS-03` is from Garvita in #design, 26 Nov 2026. Which statuses come back, and when, is
open (`Q-5`).

What DRISTI gets from CIS in Gujarat is open (`Q-1`).

---

## 4. From DRISTI to CIS

`[DERIVED]` In Punjab & Haryana, DRISTI generates all other case data and sends it to CIS.
The report counts 19 points in a case's life where this happens. It names the kinds of
data, but not the 19 points or the fields sent at each (`Q-3`):

- the case's registration and party details
- hearing dates, outcomes and adjournment reasons
- process dispatch status (issued, served, returned)
- orders and judgments
- stage changes (cognizance, bail, evidence, arguments, disposal)
- disposal details and how the case ended

Other PRDs already name data that is kept for CIS:

| Data | Owning PRD |
|---|---|
| The outcome of a decided application, from a per-state list of values | [`application-lifecycle.md`](application-lifecycle.md) `ALC-36` (`Q-15` there) |
| An application dismissed at review, recorded as Disposed | [`application-lifecycle.md`](application-lifecycle.md) `ALC-19` (`Q-15` there) |
| Process published on CIS, which CIS passes on to NSTEP. Punjab & Haryana has no separate NSTEP integration. | [`process.md`](process.md) (not yet written there; `Q-5`) |

What DRISTI sends to CIS in Gujarat is open (`Q-1`).

---

## 5. Open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-1` | Gujarat: what DRISTI gets from CIS and sends to it, when, and by what method. Does any of the Punjab & Haryana design apply? | Yes |
| `Q-3` | Punjab & Haryana: what are the 19 points where DRISTI sends data to CIS, and which fields go at each? Is there a written field mapping? | Yes |
| `Q-4` | Punjab & Haryana: which fields does CIS need at submission to return the filing number and CNR? | Yes |
| `Q-5` | Punjab & Haryana process and NSTEP: which process statuses come back from NSTEP through CIS, and when does DRISTI read them? | Yes |
| `Q-6` | How does DRISTI write to CIS: through a database at the court that staff sync to CIS on a schedule (the report's recommendation), by filling CIS's own forms automatically, or by writing to CIS's database directly? Has the High Court or NIC agreed to one? With the first option, data reaches CIS and NJDG only when staff run the sync, and staff have one more task to do. | Yes |
| `Q-7` | Kerala: does Kerala integrate with CIS once it moves to this version? | No |
| `Q-8` | What happens when CIS can't be reached or rejects the data: at submission, when no filing number or CNR comes back, and later, when an event fails to reach CIS. Who is told, and what can they do? | Yes |
| `Q-9` | To do (from the June report): has the P&H High Court provided an empty CIS instance for testing, introduced PUCAR to NIC's CIS team, and named IT staff for the work? Has the testing visit to Panchkula happened? | No |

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
