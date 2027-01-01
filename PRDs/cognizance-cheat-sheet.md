# Cognizance Cheat Sheet

**Status:** v12 — 2026-12-24; Gujarat's criminal miscellaneous application type is named eCRMA J. What changed in each version is in the [change log](#change-log) at the end.

**Product Owner:** Anshumanth Rao · Ayushi Singhal
**Contributors:** Ayushi Singhal · Anshumanth Rao
**Design:** Om Kumar

---

## 1. Context

The Cognizance Cheat Sheet gives a judge the case facts needed to decide whether to take
cognizance, in one screen, without opening the case file.

---

## 2. Where it lives

A new **Take Cognizance** option under the Actions area of the Magistrate's Home Screen.

Its tabs depend on how many registration types the state has
([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-13`).

**One registration type** (Kerala, Punjab & Haryana) — two tabs, split by delay:

| Tab | Contains | Columns |
|---|---|---|
| **Without Delay** | Cases where the complaint was filed within one calendar month of the date of accrual of cause of action | Case name · Case number · Advocates |
| **With Delay** | Cases where the complaint was filed more than one calendar month after the date of accrual of cause of action | Case name · Case number · Advocates · Days of delay |

**More than one registration type** (Gujarat) — one tab per type. A case sits on the tab
of the type it was registered as; the type is final at Register (`SCR-13`).

| Tab | Registration type | Columns |
|---|---|---|
| **Criminal case** | eCC | Case name · Case number · Advocates |
| **Criminal inquiry** | eCR EN | Case name · Case number · Advocates |
| **Criminal miscellaneous applications** | eCRMA J | Case name · Case number · Advocates |

The tabs are the state's configured registration types, so a state that adds a type gets
a tab for it.

---

## 3. What makes a case appear

Listing is driven by the **pending task**, not by the case stage. Every case with an open
`Take Cognizance` pending task appears, in the tab §2 puts it in. A case
leaves the list when the task closes.

Stage is not the filter because a case can move to a later stage before cognizance is
taken or the case is dismissed.

The `Take Cognizance` task is defined in the **Pending Tasks** table, which is the single
source of truth for every pending task. Its row is embedded below as a live view of that
table and reflects any change made there.

```superhuman-view
name: Pending tasks (Court Side) — Cognizance
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("cognizance-cheat-sheet")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=cognizance-cheat-sheet -->

*Copy of the rows tagged `cognizance-cheat-sheet` in the master Pending tasks (Court Side) table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Task name | Due | Created when | Closed when | Users | Link to workflow | Visibility |
| --- | --- | --- | --- | --- | --- | --- |
| Take Cognizance | +0 days | Case is registered | (1) Cognizance is taken. (2) Case is dismissed. | Magistrate | Opens the case in the cognizance view. | Only Users |

<!-- master-table-copy:end -->

Where the tabs split by delay, delay status is evaluated from the date of accrual of cause of action
and the date of complaint filing, on the same basis as the filing form: one **calendar
month** from the date of cause of action.

> **Note.** The Actions area also carries a Delay Condonation tab driven by its own
> pending task, which lists the same cases as the With Delay tab. We may want to remove
> that tab.

---

## 4. Fields

The fields visible on a case in the Cognizance tab. They depend on the case type
([`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) `PSS-01`). Every
field is read from the filing; the `Source` column gives the filing field ID, from
[`efiling.md`](efiling.md) for a Section 138 case and from
[`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) for a PSS Act case.

### Every tab: Section 138 case

| # | Field | Tooltip | Logic | Source |
|---|---|---|---|---|
| 1 | Date of Complaint Filing | | If the complaint was filed more than one calendar month after the date of accrual of cause of action, show the text: *The complaint is outside the limitation period* | `JUR-10` |
| 2 | Date on Cheque | | Repeats per cheque | `CHQ-1` |
| 3 | Date of Presentation/Deposit of cheque | | Repeats per cheque | `CHQ-8` |
| 4 | Date on Return Memo | | Repeats per cheque | `CHQ-9` |
| 5 | Reason for Return of Cheque | | Repeats per cheque. If the reason is neither "Funds insufficient" nor "Exceeds arrangement", show the message: *The cheque was returned for a reason other than insufficient funds or exceeding the arrangement.* | `CHQ-10` |
| 6 | Date of Dispatch of Demand Notice | | If the demand notice was dispatched more than 30 days after the date on the return memo of every cheque returned on or before the dispatch date, show the message: *Demand notice not issued within 30 days of the return of the cheque as unpaid.* | `LDN-2`, checked against `CHQ-9` |
| 7 | Date of Delivery of Demand Notice | | Show when the demand notice was delivered | `LDN-6`, shown on `LDN-5` = Yes |
| 8 | Date of Return of Demand Notice | Date on which the demand notice was returned to the post office as undelivered. | Show when the demand notice was not delivered | `LDN-7`, shown on `LDN-5` = No |
| 9 | Reason for Non-Delivery of Demand Notice | | Show when the demand notice was not delivered | `LDN-8`, shown on `LDN-5` = No |
| 10 | Bank Branch | | Show the complainant's bank branch if the complainant deposited the cheque in their own account; otherwise show the accused's bank branch | `JUR-4` or `CHQ-7`, switched on `JUR-1` |

### Every tab: PSS Act case

| # | Field | Tooltip | Logic | Source |
|---|---|---|---|---|
| P1 | Date of Complaint Filing | | If the complaint was filed more than one calendar month after the date of accrual of cause of action, show the text: *The complaint is outside the limitation period* | `JUR-10` |
| P2 | Date of Mandate | | Shown once | `MND-3` |
| P3 | Date the Debit was Presented | Date on which the complainant sent the debit request to the accused's bank under the mandate. | Repeats per failed debit | `DBT-2` |
| P4 | Date of Dishonour | | Repeats per failed debit | `DBT-3` |
| P5 | Date the Bank Informed the Complainant | | Repeats per failed debit | `DBT-4` |
| P6 | Reason for Return | | Repeats per failed debit. If the reason is neither "Balance insufficient" nor "Exceeds arrangement", show the message: *The debit was returned for a reason other than insufficient balance or exceeding the arrangement.* | `DBT-5` |
| P7 | Date of Dispatch of Demand Notice | | If the demand notice was dispatched more than 30 days after the date the bank informed the complainant of every failed debit dishonoured on or before the dispatch date, show the message: *Demand notice not issued within 30 days of the complainant being informed of the dishonour by the bank.* | `LDN-2`, checked against `DBT-4` |
| P8 | Date of Delivery of Demand Notice | | Show when the demand notice was delivered | `LDN-6`, shown on `LDN-5` = Yes |
| P9 | Date of Return of Demand Notice | Date on which the demand notice was returned to the post office as undelivered. | Show when the demand notice was not delivered | `LDN-7`, shown on `LDN-5` = No |
| P10 | Reason for Non-Delivery of Demand Notice | | Show when the demand notice was not delivered | `LDN-8`, shown on `LDN-5` = No |
| P11 | Bank Branch | | The complainant's bank branch | `JUR-4` |

### Cases with a delay only

Shown on the With Delay tab, and on any registration-type tab when the complaint was filed
more than one calendar month after the date of accrual of cause of action. The same for
both case types.

| # | Field | Tooltip | Logic | Source |
|---|---|---|---|---|
| 11 | Duration of Delay | | Shown in days | `JUR-11` |
| 12 | Reason for praying condonation of delay | | | `JUR-12` |

---

## 5. Files

Documents reachable from the Cognizance tab.

### Section 138 case

All three are mandatory at filing.

| Document | Instances | Source |
|---|---|---|
| Cheque | One per cheque | `DCM-1` |
| Return memo | One per cheque | `DCM-2` |
| Demand notice | One per demand notice | `DCM-3` |

### PSS Act case

| Document | Instances | Source |
|---|---|---|
| Debit mandate | One, when it was filed with the complaint | `DCM-P1`, shown on `MND-9` = Yes |
| Return memo | One per failed debit | `DCM-P2` |
| Demand notice | One per demand notice | `DCM-3` |

---

## 6. Actions

Each tab has one **positive** action that moves the case forward, and one **negative**
action that ends it. The negative action is always Dismiss Case.

**Delay tabs** carry exactly those two actions. There is never a second positive action
on a delay tab.

| Tab | Positive action | Negative action |
|---|---|---|
| Without Delay | Take Cognizance | Dismiss Case |
| With Delay | Issue Notice | Dismiss Case |

**Registration-type tabs** carry three: the tab's positive action first, the other
positive action, and Dismiss Case. The tab's positive action is the recommended one; the
judge may still choose the other, for example to hear the parties before taking
cognizance on an eCC.

| Tab | Positive action | Also offered | Negative action |
|---|---|---|---|
| Criminal case (eCC) | Take Cognizance | Issue Notice | Dismiss Case |
| Criminal inquiry (eCR EN) | Issue Notice | Take Cognizance | Dismiss Case |
| Criminal miscellaneous applications (eCRMA J) | Issue Notice | Take Cognizance | Dismiss Case |

**The positive action is configurable per state, on each tab independently.** A state can
replace Take Cognizance with Issue Notice, or Issue Notice with Take Cognizance, on any
tab. The values above are the defaults.

### Order items

Every action opens the order screen with its items pre-loaded as a composite order. The
judge can edit the order before issuing it.

| Action | Order items pre-loaded |
|---|---|
| Take Cognizance | Application action (#27) on the delay condonation application — only when the case has one · Cognizance (`TAKE_COGNIZANCE`) · Issue of summons (`SUMMONS`) · Scheduling of hearing (`SCHEDULE_OF_HEARING_DATE`) |
| Issue Notice | Issue of notice (`NOTICE`) · Scheduling of hearing (`SCHEDULE_OF_HEARING_DATE`) |
| Dismiss Case | Dismiss case (`DISMISS_CASE`) |

**Both positive actions carry a scheduling of hearing item.** It behaves like any other
item in the composite order, and its hearing date is a required field the judge fills in
on the order screen. Dismiss Case carries no scheduling item.

**Taking cognizance auto-adds the issue of summons.** The judge does not add it.

**Taking cognizance on a case with a delay condonation application auto-adds an
Application action (#27) on it**, pre-answered: onboard Yes, decides Yes, outcome Accepted
([`application-lifecycle.md`](application-lifecycle.md) `ALC-38`).

Issuing a notice leaves the case on its tab — the Take Cognizance task stays open until
cognizance is taken or the case is dismissed.

### View Case

The screen also carries a **View Case** button, which opens the full case file. It is not
an order action and changes nothing on the case.

---

## 7. Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged
`cognizance-cheat-sheet` there appears here automatically. A section showing nothing
means nothing is tagged for it yet. A downloaded copy of this document is a snapshot.

### Pending tasks (Citizen-Side)

The court-side task that drives this screen is in §3.

```superhuman-view
name: Pending tasks (Citizen-Side) — Cognizance
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("cognizance-cheat-sheet")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=cognizance-cheat-sheet -->

*No rows tagged `cognizance-cheat-sheet` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Cognizance
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("cognizance-cheat-sheet")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=cognizance-cheat-sheet -->

*No rows tagged `cognizance-cheat-sheet` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — Cognizance
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("cognizance-cheat-sheet")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=cognizance-cheat-sheet -->

*Copy of the rows tagged `cognizance-cheat-sheet` in the master Events/Case Updates table, 1 Jan 2027, for readers outside the PUCAR Dashboard. The master table is the source of truth.*

| Category | Event | Link to | Associated entity | Details |
| --- | --- | --- | --- | --- |
| Orders | Cognizance Taken | The order taking cognizance | Order | Order issued to take cognizance |

<!-- master-table-copy:end -->


---

## 8. Open questions

None currently.

## Change log

- v12 — 2026-12-24; Gujarat's criminal miscellaneous application type is eCRMA J, as CIS names it, not eCR MA.
- v11 — 2026-12-24; **a Payment and Settlement Systems Act case shows its own fields and files.** §4: the existing table is headed for a Section 138 case, and a new table lists the fields for a PSS Act case (`P1`–`P11`): the date of mandate once; for each failed debit, the date presented (with a tooltip), the date of dishonour, the date the bank informed the complainant and the reason for return; the 30-day demand-notice check counted from the date the bank informed the complainant; always the complainant's bank branch. The delay fields (11, 12) apply to both. §5: a PSS Act case shows the debit mandate when it was filed, a return memo per failed debit and the demand notices. **Two Section 138 rows change:** row 5 shows a warning when the return reason is neither "Funds insufficient" nor "Exceeds arrangement"; row 6's 30-day check is worded as in e-filing `LDN-2` (late for every cheque returned on or before the dispatch date). Owner decisions, 2026-12-24.
- v10 — 2026-12-12; version history moved from the Status line to this change log, word for word. No requirement changed.
- v9 — 2026-12-04; §6 Take Cognizance: when the case has a delay condonation application, an Application action (#27, [`order-template-catalogue.md`](order-template-catalogue.md)) on it is added, pre-answered to accept it (`application-lifecycle.md` `ALC-38`); the generic *Accept application* item is no longer named.
- v8 — 2026-10-24; **tabs follow the registration type** (§2): where the state registers cases as more than one type (`SCR-13`), there is one tab per type, each with its own default positive action, and every type tab offers both positive actions (§6); otherwise the two delay tabs stay. Delay fields show on any case filed late (§4).
- v7 — 2026-10-19; *Accept application* is an order item, not an order template; links point at the e-filing handover, after the e-filing, scrutiny and registration handover was split in two.
- v6 — 2026-09-17; the §3 pending-task view now filters on the PRD label rather than the task name, so newly tagged tasks appear; §7 Linked records added with views of the remaining master tables.
- v5 — one positive action per tab, swappable per state on either tab; both positive actions now schedule a hearing and ask for the date; cognizance auto-adds the issue of summons.
- v4 — the 30-day demand-notice check runs from the date on the return memo.
- v3 — actions restructured as positive/negative, View Case button added, days of delay added as a column, pending task details replaced with a live view of the Pending Tasks table, Date of Receipt of Information about Return removed.
- v2 — fresh deployment, no data migration.
- v1 — converted from the `Cognizance Cheat Sheet` PRD.
