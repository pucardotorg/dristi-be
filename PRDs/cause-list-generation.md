# Cause List Generation

**Status:** v1.13 — 2026-12-28; new §6, the cause list download. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the cause list

How a courtroom's cause list for a day is generated, ordered, published and revised. This
version covers **ordering** (§1 to §5) and the **cause list download** (§6). Which matters are
listed on a day, and publishing and revising the list, are not written yet.

The cause list screen, including how it groups hearings by status, is in
[`order-generation.md`](order-generation.md) §10.1.

## 1. How the order is worked out

1. Hearings are scheduled for a courtroom on a day.
2. All of that day's hearings for the courtroom are passed to the **cause list generator**.
3. The cause list generator sorts them using the sort configured for the court establishment (§3, §4).
4. It returns the same hearings in order. Each hearing's position is its **item number**
   for the day: hearing 1, hearing 2, and so on.
5. Each time a hearing is added to the day, steps 2–4 run again on the whole day (§5).

## 2. The cause list generator

| ID | Requirement |
|---|---|
| `CLG-01` | The **cause list generator** is a separate step with one job: it takes a courtroom's hearings for a day and returns the same hearings in order. Nothing else decides the item numbers. |
| `CLG-02` | The cause list generator takes, for each hearing, only the fields the criteria in §3 need: the case's stage, the hearing purpose, the case's date of filing, its date of registration, its active case number (`CLG-11`), and the name of the first advocate listed for the complainant side (`CLG-17`). |
| `CLG-03` | The cause list generator is built so that **more inputs and more criteria can be added** in later versions without changing how the rest of the system uses it. |
| | *As more sophisticated sorts are built — for example, ones that take into account how long each hearing will take — the cause list generator's interface will expand.* |
| `CLG-04` | A hearing's item number is its position in the order the cause list generator returned. It does **not change** when the hearing's status changes. Grouping by status on the cause list screen is a display of the list, not a reordering ([`order-generation.md`](order-generation.md) `CLS-02`). |
## 3. Sort criteria

A sort has **levels**. Level 1 orders all the hearings. Level 2 orders hearings that are
equal at level 1, and level 3 orders hearings that are equal at levels 1 and 2. Each level
uses one criterion from the master list below. This is the complete list in this version.

| ID | Criterion | How hearings are ordered |
|---|---|---|
| `CLG-05` | **Stage of the case** | Each stage in the master list of stages ([`case-lifecycle.md`](case-lifecycle.md) §3) has a **sequence number**. Hearings whose case is at the stage with the lowest sequence number come first. |
| `CLG-06` | **Hearing purpose** | Each hearing purpose in the master list of hearing purposes ([`order-template-catalogue.md`](order-template-catalogue.md), *Master data*) has a **sequence number** — for example, admission first and evidence last. Hearings whose purpose has the lowest sequence number come first. |
| `CLG-07` | **Date of filing** | Earliest first, compared to the finest precision the recorded time has. |
| `CLG-08` | **Date of registration** | Earliest first, compared to the finest precision the recorded time has. |
| `CLG-09` | **Case number** | Each case number type in the state's master list has a **sequence number** (Kerala: CMP, then ST, then LP). Hearings are grouped by the type of their case's active case number, lowest sequence first. Within each type, the number is read according to that type's format, not compared as plain text: where the format includes a year, the earliest year comes first, and within a year the lowest sequence number comes first. For example: CMP/3/2025, CMP/58/2025, CMP/3/2026, then ST/1/2025. Case number types and their formats are in [`case-numbers.md`](case-numbers.md). |
| `CLG-17` | **Advocate** | Alphabetical by the name of the case's advocate on the complainant side. Where the complainant side has more than one advocate, the first advocate listed is used. |
| | | *The complainant side is used because it is there that one advocate usually has many cases of the same complainant, which can then be taken up together. Names are used rather than Bar IDs because the name is what people see on the list.* |
| | | *No rule sets the order in which a case's advocates are listed. Where the complainant side has more than one advocate, which one counts as first may vary, so some unpredictability in where such a case falls is to be expected.* |

| ID | Requirement |
|---|---|
| `CLG-10` | Two hearings with exactly the same date of filing or date of registration, at the finest precision recorded, may come out in **either order**. |
| `CLG-11` | Where a case has more than one case number, the case number used is the one **marked active** for the case. Usually this is the latest number the case was given, but another can be marked active. |
| `CLG-12` | If every level of the sort is equal for two hearings, they may come out in **either order**. A court establishment that wants no ties uses date of filing, date of registration or case number as its last level. |

*A sort that ends on case number never ties, and one that ends on a date almost never does.
A court that chooses a sort that can tie, for example hearing purpose alone, has chosen to
accept that order within the tie.*

## 4. Configuring the sort

| ID | Requirement |
|---|---|
| `CLG-13` | The sort is configured **per court establishment**: up to three levels, each one criterion from §3. A state deployment can set one sort for all its court establishments. Every courtroom in a court establishment uses its sort, on every day. |
| `CLG-16` | The sequence numbers of stages and of hearing purposes are configured per state deployment. |

| State | Level 1 | Level 2 | Level 3 |
|---|---|---|---|
| Kerala | Case number (CMP, then ST, then LP) | — | — |
| Gujarat | *(open, `Q-3`)* | | |
| Punjab & Haryana | Hearing purpose | Date of registration | — |

## 5. Adding hearings to a day

| ID | Requirement |
|---|---|
| `CLG-14` | Hearings can be added to a day's cause list **until midnight at the start of that day**. For example, at 9 pm a hearing can still be added for the next day. |
| `CLG-15` | **Every time a hearing is added**, the cause list generator runs again on all of the day's hearings, and the day gets fresh item numbers. |
| | *Running the whole sort again on every addition is acceptable because today's sort is cheap.* |

## 6. The cause list download

A person can download a courtroom's cause list for a day from the full cause list on Hearings ([`navigation.md`](navigation.md) `HRS-46`). The file's layout is set by a template. This section lists every data point a template can work with, the rules the file follows, and the templates.

### 6.1 The file

| ID | Requirement |
|---|---|
| `CLD-01` | Each courtroom's cause list for a day is downloaded as a separate file ([`navigation.md`](navigation.md) `HRS-46`). |
| `CLD-03` | Every data point in §6.2 is available to the template. How much of each the file shows, how the listings are ordered or grouped, and how each is shown, is set by the template; for example, it may show the first accused followed by "and 1 Other". |
| `CLD-06` | **[OWNER]** The file is generated afresh on every download. It holds every hearing listed in that courtroom for that day at the moment of download. The system has no cut-off after which the list is fixed, and a file can be downloaded for any date. |

*In practice a day's cause list may become final around 5 pm, once no more hearings are added, but the system does not rely on that.*

The UI may choose not to offer a download for a date far ahead, where the hearings are likely to change.

### 6.2 Data points

#### 6.2.1 The courtroom and the day

| ID | Data point | Detail |
|---|---|---|
| `CLD-10` | Court heading | `{court_heading}`, as set per state ([`state-configuration.md`](state-configuration.md) §2). The same value the process templates print. |
| `CLD-11` | Court address | `{court_address}` ([`state-configuration.md`](state-configuration.md) §2.2). The same value the process templates print. |
| `CLD-12` | Magistrate name | The name of the courtroom's magistrate ([`state-configuration.md`](state-configuration.md) §2.2). |
| `CLD-13` | Magistrate designation | The designation of the courtroom's magistrate ([`state-configuration.md`](state-configuration.md) §2.2). |
| `CLD-14` | Date | The day the cause list is for. |
| `CLD-15` | Generated at | The date and time the file was generated (`CLD-06`). |
| `CLD-16` | Slot | The slot's name and its hours, for example Morning Slot, 11:00 – 17:00. At launch a courtroom's day is one slot ([`navigation.md`](navigation.md) `HRS-04`; [`state-configuration.md`](state-configuration.md) §2.2). |

#### 6.2.2 Each listing

| ID | Data point | Detail |
|---|---|---|
| `CLD-20` | Item number | The listing's item number for the day (`CLG-04`). |
| `CLD-21` | Hearing purpose | Why the case is listed that day ([`order-generation.md`](order-generation.md) §9.2). |
| `CLD-22` | Previous hearing date | The date of the case's last hearing ([`navigation.md`](navigation.md) `CSL-18`). |
| `CLD-23` | Previous hearing purpose | The purpose of the case's last hearing ([`navigation.md`](navigation.md) `CSL-38`). |

#### 6.2.3 The case

| ID | Data point | Detail |
|---|---|---|
| `CLD-30` | Case number | The case's active number ([`navigation.md`](navigation.md) `CSL-10`). |
| `CLD-31` | Case name | The case title ([`navigation.md`](navigation.md) `CSL-11`). |
| `CLD-32` | Case type | The case type's short title, for example S-138, NI Act or S-25, PSS Act ([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `PSS-02`; [`navigation.md`](navigation.md) `CSL-20`). |
| `CLD-33` | Case stage | The case's stage ([`navigation.md`](navigation.md) `CSL-13`). |
| `CLD-34` | Date filed | The date the case was filed ([`navigation.md`](navigation.md) `CSL-36`). |
| `CLD-35` | Date of registration | The date the case was registered. |
| `CLD-36` | Pending applications | The number of each application pending on the case ([`order-generation.md`](order-generation.md) §6.3). |
| `CLD-37` | Case number type | The type of the case's active case number, for example CMP, ST or LP in Kerala (`CLG-09`). |

#### 6.2.4 The people

| ID | Data point | Detail |
|---|---|---|
| `CLD-40` | Complainants | Every complainant on the case. |
| `CLD-41` | Accused | Every accused on the case. |
| `CLD-42` | Advocates | Every advocate on the case, each with their side: complainant or accused. |

#### 6.2.5 Orders

**[OWNER]** Both the order from the previous hearing and the case's latest order are given, even when they are the same order
([`order-generation.md`](order-generation.md) §1.1). The template uses one of them. For each:

| ID | Data point | Detail |
|---|---|---|
| `CLD-50` | Order ID | The order's identifier, so that the same order given twice can be recognised. |
| `CLD-51` | Order date | The order's date ([`order-generation.md`](order-generation.md) `PUB-01`). |
| `CLD-52` | Diary entry | The order's summary: A-Diary text (Kerala), Roznama (Gujarat), Summary (P&H) ([`order-generation.md`](order-generation.md) `PUB-04`, §14.1). |
| `CLD-53` | Order PDF | **[OWNER]** The signed order itself ([`order-generation.md`](order-generation.md) `PUB-01`). |

### 6.3 Templates

One default template, and a template for each state built from it. Values in [square brackets] are placeholders, not real cases.

**[OWNER]** In every template, the Advocates column shows the first advocate on each side, each marked (C) for the complainant's side or (A) for the accused's side.

#### 6.3.1 Default template

---

[High Court emblem] &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; [Deployment logo]

**`{court_heading}`**

`{court_address}`

**Cases listed on [D Month YYYY]**

| No. | Case number | Case type | Case name | Advocates | Hearing purpose |
|---|---|---|---|---|---|
| **[Slot name]** | | | | | **[start time] – [end time]** |
| 1 | [Case number] | [Case type] | [Case name] | [Advocate] (C)<br>[Advocate] (A) | [Hearing purpose] |
| 2 | [Case number] | [Case type] | [Case name] | [Advocate] (C) | [Hearing purpose] |
| 3 | [Case number] | [Case type] | [Case name] | [Advocate] (C)<br>[Advocate] (A) | [Hearing purpose] |

*Disclaimer: This is a system-generated cause list, generated on [D Month YYYY] at [hh:mm], and is subject to change.*

---

#### 6.3.2 Kerala

Kerala's cause list is sorted by case number first, not by hearing purpose (§4). So when this template groups the listings by hearing purpose, the item numbers within a group are not in order, as in the example below. This is not ideal, and should be fixed before go-live; it is left as it is for now.

---

[High Court emblem] &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; [Deployment logo]

**`{court_heading}`**

`{court_address}`

**Cases listed on [D Month YYYY]**

| No. | Case number | Case name | Advocates | Pending applications |
|---|---|---|---|---|
| **[Slot name]** | | | | **[start time] – [end time]** |
| | | **[Hearing purpose 1]** | | |
| 1 | [Case number] | [Case name] | [Advocate] (C)<br>[Advocate] (A) | [Application number]<br>[Application number] |
| 4 | [Case number] | [Case name] | [Advocate] (C) | |
| | | **[Hearing purpose 2]** | | |
| 2 | [Case number] | [Case name] | [Advocate] (C)<br>[Advocate] (A) | [Application number] |
| 3 | [Case number] | [Case name] | [Advocate] (A) | |

*Disclaimer: This is a system-generated cause list, generated on [D Month YYYY] at [hh:mm], and is subject to change.*

---

#### 6.3.3 Punjab & Haryana

Punjab & Haryana's cause list is sorted by hearing purpose first (§4). So all the hearings for one purpose already sit next to each other in the cause list, and when this template groups the listings by hearing purpose, each group's item numbers run on without gaps: for example 1, 2 under the first purpose and 3 under the next.

---

**`{court_heading}`**

`{court_address}`

**Cases listed on [D Month YYYY]**

| No. | Case number | Case name | Date of registration | Advocates |
|---|---|---|---|---|
| **[Slot name]** | | | | **[start time] – [end time]** |
| | | **[Hearing purpose 1]** | | |
| 1 | [Case number] | [Case name] | [D Month YYYY] | [Advocate] (C)<br>[Advocate] (A) |
| 2 | [Case number] | [Case name] | [D Month YYYY] | [Advocate] (C) |
| | | **[Hearing purpose 2]** | | |
| 3 | [Case number] | [Case name] | [D Month YYYY] | [Advocate] (C)<br>[Advocate] (A) |

*Disclaimer: This is a system-generated cause list, generated on [D Month YYYY] at [hh:mm], and is subject to change.*

---

### 6.4 Left out

Left out on purpose: hearing status, other case numbers, case status, dishonoured amount, and of an order its number, title, type, order items, order text, attendance, the next hearing it set and the documents linked to it. CNR, Police Station and FIR number are also left out, as on the process templates: DRISTI does not hold them.

## 7. Enhancements

| ID | Enhancement |
|---|---|
| `ENH-01` | In a later version, each courtroom can configure its own sort, and a courtroom can use a different sort on different days. |
| `ENH-03` | In a later version, with a more expensive sort, the cause list generator may run less often — for example, once at the end of the day, or after a number of hearings have been added — instead of on every addition. |

## 8. Open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-1` | What is the sequence of the hearing purposes in the master list ([`order-template-catalogue.md`](order-template-catalogue.md), *Master data*), and which of them does each state use? | Yes, for any court that sorts on hearing purpose, including Punjab & Haryana |
| `Q-3` | What is the sorting logic for Gujarat? | Yes, for Gujarat |

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`cause-list-generation` there appears here automatically. A downloaded copy of this
document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Cause List Generation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("cause-list-generation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=cause-list-generation -->

*No rows tagged `cause-list-generation` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Cause List Generation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("cause-list-generation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=cause-list-generation -->

*No rows tagged `cause-list-generation` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Cause List Generation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("cause-list-generation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=cause-list-generation -->

*No rows tagged `cause-list-generation` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — Cause List Generation
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("cause-list-generation")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=cause-list-generation -->

*No rows tagged `cause-list-generation` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Change log

- v1.13 — 2026-12-28; new §6 **The cause list download** (`CLD-01` to `CLD-53`): one file per courtroom per day, generated afresh on every download; every data point a template can use; a default template and templates for Kerala and Punjab & Haryana; what is left out on purpose. Enhancements is now §7 and Open questions §8.
- v1.12 — 2026-12-12; version history moved from the Status line to this change log, word for word. No requirement changed.
- v1.11 — 2026-12-01; note under `CLG-17`: no rule sets the order in which a case's advocates are listed, so where the complainant side has more than one advocate, which one is used may vary.
- v1.10 — 2026-12-01; new criterion `CLG-17`, **advocate**: hearings are ordered alphabetically by the name of the first advocate listed for the complainant side, with the reason. `CLG-02` adds that name to the generator's inputs; the note under `CLG-03` and `ENH-02` no longer give placing one advocate's cases together as later work (`ENH-02` moved to [`dropped-ideas.md`](dropped-ideas.md)). No state's sort uses it yet.
- v1.9 — 2026-11-27; the master list of hearing purposes is held in the order item catalogue's *Master data*: `CLG-06` links to it, and `Q-1` now asks for the sequence of its hearing purposes and which of them each state uses.
- v1.8 — 2026-11-20; `Q-2` (sequences of stages and case number types) and `Q-5` (who marks the active case number) removed; `Q-3` reworded.
- v1.7 — 2026-11-20; new `CLG-16`: the sequence numbers of stages and hearing purposes are configured per state deployment. `Q-1` now asks for the master list of hearing purposes and their sequence; `Q-2` no longer covers hearing purposes.
- v1.6 — 2026-11-20; the note on why the whole sort can run again on every addition now sits directly under `CLG-15`.
- v1.5 — 2026-11-20; §4: Punjab & Haryana sorts by hearing purpose, then date of registration; `Q-3` now asks only about Gujarat.
- v1.4 — 2026-11-20; `CLG-07`, `CLG-08`, `CLG-10`: dates are compared to the finest precision the recorded time has, not to a fixed unit.
- v1.3 — 2026-11-20; note directly under `CLG-03`: the cause list generator's interface will expand as more sophisticated sorts are built, for example grouping one advocate's cases or taking hearing duration into account.
- v1.2 — 2026-11-20; the step that orders the day's hearings is called the **cause list generator** throughout (§1, §2, `CLG-01`–`CLG-04`, `CLG-15`, `ENH-03`).
- v1.1 — 2026-11-20; `CLG-09`: a case number is read according to its type's format — within a type, earliest year first, then lowest sequence number — not compared as plain text (`Q-4` answered).
- v1 — 2026-11-19; **ordering the cause list** written (§1–§5): the day's hearings are ordered by a separate step that takes the hearings in and returns them in order (`CLG-01`–`CLG-04`); each court establishment builds its sort from up to three levels, chosen from four criteria — stage, hearing purpose, date of filing or date of registration, and case number (`CLG-05`–`CLG-13`); hearings can be added until midnight before the day, and every addition reorders the whole list (`CLG-14`, `CLG-15`). Kerala's sort is case number (§4). Which matters are listed, and publishing and revising the list, are not written yet.
- v0 — 2026-10-30; placeholder, not written yet.
