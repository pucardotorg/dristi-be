# CIS Integration

**Status:** v0.1 — 2026-12-29; how DRISTI keeps CIS in step, common to every state that uses CIS. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the integration with CIS

How DRISTI and CIS, the court's case-management software, are kept in step, and the
decisions that hold in every state that uses CIS. What is exchanged at each point in a
case, field by field, is in each state's CIS mapping (§6).

Which numbers CIS generates, and their formats, are in [`case-numbers.md`](case-numbers.md).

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

## 2. How CIS is kept in sync

DRISTI does not write to CIS directly.

*PUCAR has no permission to write to CIS, and giving it is not for the court alone: NIC,
which maintains CIS, would also have to agree. Opening CIS to other systems is for the
court to take up with NIC, not PUCAR.*

The court is responsible for keeping CIS in step with DRISTI. DRISTI's part stops at the
data: it makes sure it holds everything CIS needs, and exchanges that data through two
files whose formats are defined as part of this work:

- The **export file**: the data DRISTI hands over for CIS.
- The **import file**: what CIS sends back, such as the numbers it generates, for DRISTI
  to read in.

Between the two sit PUCAR's CIS scripts (§3). Court staff download the export file and
the scripts from DRISTI and run the scripts themselves. The scripts write the export
file's data into the right fields of the right CIS modules, copy files such as orders and
case files into CIS, and produce the import file.

Every exchange with CIS works this way. What DRISTI sends to CIS goes in the export file,
and reaches CIS when court staff next run the scripts. What DRISTI gets from CIS, such as
the numbers CIS generates and the status of a process, comes back in the import file of
that run, and DRISTI records it when it reads that file in.

`[OWNER]` Court staff are likely to run the scripts as a batch at the end of each day.

CIS's own update of NJDG is run by the court and is outside DRISTI.

## 3. PUCAR's CIS scripts

PUCAR wrote a set of scripts that enter §138 cases into CIS: the folder `uploader/V3` in
[`pucardotorg/cis-integration`](https://github.com/pucardotorg/cis-integration). They work
as a court clerk's browser would: a script signs in to CIS, opens the CIS screen for each
step, and saves the screen's fields, and CIS generates the filing number, the CNR and the
other numbers as it does for a clerk.

The scripts are a proof of concept, written to find out what CIS takes at each step, not
the final scripts. They were written for Punjab & Haryana's CIS at Panchkula and have not
been run against Gujarat's CIS. They do not read from DRISTI, and they take shortcuts, such
as fixed and test values. `[CURRENT]`

## 4. Work left

None of this is done yet. Once the open questions in each state's mapping are answered:

- **Make the scripts ready for use in court.** They must read the data from DRISTI's
  export file, send what each state's mapping settles, work with that state's CIS, and
  drop the shortcuts taken in the proof of concept.
- **Define the export file's format**, and build DRISTI's export.
- **Define the import file's format**, have the scripts produce it, and build DRISTI's
  reading of it.
- **Document the scripts:** how to run them, and how to read and act on the errors they
  report.

## 5. Decisions that hold in every state

The owner's judgment calls on what DRISTI sends to CIS and how its data is represented
there, the same in every state. Each state's mapping writes them out in full, in the rows
named, with any decisions of its own.

- **Scrutiny never waits for CIS.** CIS takes a scrutiny result only for a case it has already filed, and needs the case's filing number for it. The scripts run once a day, so a case can be scrutinised in DRISTI before the scripts have filed it in CIS. When that happens, the scripts first file the case, then record the scrutiny result in the same run, using the filing number CIS has just given it (`CIS-23`).
- **Applications are not sent**, neither when they are filed nor when they are decided. The order that decides an application goes to CIS like any other order.
- **Only process sent through Police (NSTEP) goes to CIS.** That process reaches NSTEP through CIS: the scripts create and publish it in CIS, and CIS passes it on. Process sent any other way stays in DRISTI. Everything NSTEP reports back about a process comes into DRISTI (`CIS-03`, `CIS-03a`).
- **Fields CIS does not require are not sent**, even where DRISTI has the data, such as the date of offence, the cause of action and the relief.
- **Institutions are matched to CIS's list by name.** CIS links each institutional party to an entry in the court's own list of organisations. The scripts match the institution's name against that list, ignoring case and treating "Limited" and "Ltd" as the same. Where there is no match, the scripts add the institution to the list, even if that creates a near-duplicate of an entry already there (`CIF-18`).
- **Organisation type is the nearest CIS type.** When the scripts add an institution to CIS's list, CIS asks for its type. Each type of institution goes as the nearest CIS type, listed in each state's mapping. What to send for an unlimited company, an LLP, an HUF or an NGO, which have no match, is still open (`CIF-105`).


## 6. State mappings

Everything that differs between states is in that state's CIS mapping, not here:

| State | Mapping |
|---|---|
| Punjab & Haryana | [`cis-mapping/punjab-haryana.md`](cis-mapping/punjab-haryana.md) |
| Gujarat | [`cis-mapping/gujarat.md`](cis-mapping/gujarat.md) |

Each mapping has:

- the owner's decisions for that state;
- the points in a case where DRISTI and CIS exchange data, and, for each, what DRISTI
  sends and reads back, field by field, with CIS's codes;
- the fields not sent;
- its open questions, and the master data still needed from CIS.

---

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`cis-integration` there appears here automatically. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — CIS Integration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("cis-integration")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=cis-integration -->

*No rows tagged `cis-integration` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — CIS Integration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("cis-integration")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=cis-integration -->

*No rows tagged `cis-integration` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — CIS Integration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("cis-integration")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=cis-integration -->

*No rows tagged `cis-integration` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — CIS Integration
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("cis-integration")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=cis-integration -->

*No rows tagged `cis-integration` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

---

## Change log

- v0.1 — 2026-12-29; written from the common parts of the two state CIS PRDs: what CIS is, how it is kept in sync, PUCAR's scripts, the work left and the decisions that hold in every state. Each state's touchpoints, fields, own decisions and open questions move to `cis-mapping/punjab-haryana.md` and `cis-mapping/gujarat.md`.
