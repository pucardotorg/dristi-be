# Adjournment Reason

**Status:** v5 — 2026-12-29; the links to CIS now point to the state CIS mappings in cis-mapping/. What changed in each version is in the [change log](#change-log) at the end.

**Type:** Enhancement · **Owner PRD:** [`order-generation.md`](../order-generation.md) (§6, the order data)

## 1. Requirements

The question asks whether any business was conducted in the hearing, or nothing happened
and it was only adjourned. This may or may not match whether the hearing was substantive:
how a substantive hearing is defined is not fully clear, and this question is meant to be
clearer and more direct.

| ID | Requirement |
|---|---|
| `ADJ-01` | A hearing's order data asks "Was the hearing adjourned without any business being done?", with the answer Yes or No. An order outside a hearing does not ask it. |
| `ADJ-02` | The question has no default answer. The order data filler always chooses Yes or No. |
| `ADJ-03` | The answer is mandatory, in the same way as an order item's mandatory fields (order-generation `VAR-05`). |
| `ADJ-04` | When the answer is Yes, the order data filler chooses the reasons for the adjournment from §2. More than one can be chosen. |
| `ADJ-05` | When the answer is Yes, a details field is offered for anything the reasons do not say. It is optional, unless Other is chosen as a reason for the adjournment, in which case it is mandatory. |
| `ADJ-06` | When the answer is Yes, the system pre-selects every reason whose auto-fill rule in §2 applies. The order data filler can remove any of them and add others. |
| `ADJ-07` | For transparency, a reason the system pre-selected may be marked as added by the system, so the order data filler knows which reasons the system chose. |
| `ADJ-08` | `[OWNER]` In version 1, the auto-fill rules (`ADJ-06`, §2) do not have to be built. |

## 2. Adjournment reasons

| # | Reason | Description | Auto-fill rule |
|---|---|---|---|
| 1 | Process update awaited | The court is waiting for a process to come back, of any of the five types: notice, summons, warrant, proclamation or attachment. For example: a summons, notice or witness summons not yet returned; a track consignment report not produced; a warrant or NBW not yet executed or returned; the police asking for more time to execute it; proclamation and attachment steps still under way. | Pre-selected if any process on the case is at *Sent*: dispatched, no outcome yet ([`process.md`](../process.md) §10.1). |
| 2 | Complainant steps pending | The complainant side has not done something the court required of it. For example: steps not taken on a process; process fee or batta not paid; the by-hand warrant petition, a delay petition, the withdrawal petition or the witness schedule not filed; an amendment not carried out; an objection to an application not filed. | Pre-selected if a complainant-side pending task that should have been done before this hearing is still open. Not every pending task counts, only those that matter for the hearing; which ones is decided when it is built. |
| 3 | Accused steps pending | The accused side has not done something the court required of it. For example: bail not taken; vakalath or witness schedule not filed; an objection to an application not filed. | As row 2, for accused-side pending tasks. |
| 4 | External party steps pending | The court is waiting on someone outside the case. For example: the SHO's reply to a show cause notice or OM; LP sanction from the CJM; a report from the mediation centre. | Currently, no logic. Chosen by hand. |
| 5 | Complainant absent | A complainant, or their advocate, did not attend. | Pre-selected if attendance marks any complainant or complainant-side advocate line absent (`ATT-02`). |
| 6 | Accused absent | An accused, or their advocate, did not attend, including when required for plea, s.351 examination, judgment or sentence. | Pre-selected if attendance marks any accused or accused-side advocate line absent (`ATT-02`). |
| 7 | Complainant sought time | The complainant side asked for more time. For example: for evidence, cross-examination or the witness schedule. | Currently, no logic. Chosen by hand. |
| 8 | Accused sought time | The accused side asked for more time. For example: for cross-examination, an objection, defence evidence or the witness schedule. | Currently, no logic. Chosen by hand. |
| 9 | Witness absent | A witness who was due to attend did not. | Currently, no logic. Chosen by hand. Attendance does not list witnesses (`ATT-01`). |
| 10 | Court steps pending | The court has not done something it was due to do. For example: an order or judgment not ready; an order it was due to pass, such as a warrant recall, not yet passed. | As row 2, for court-side pending tasks. |
| 11 | Court not functioning | The court did not function that day. For example: no sitting; a holiday declared; advocates on boycott; a technical failure. | Currently, no logic. Chosen by hand. |
| 12 | Other | Anything the reasons above do not cover. | None. Details become mandatory (`ADJ-05`). |

## 3. Parked

- **High Court stay.** Not a reason yet: it is not clear what should happen when a stay
  is produced.
- **A process held up on the court side** (*Pending signature*, *Signed*, *Errored*). Not
  counted under row 1. Not expected to happen; if it does, it becomes its own reason.

## 4. Open questions

None.

## Related

- [`cis-mapping/gujarat.md`](../cis-mapping/gujarat.md) `CIF-78`: Gujarat's CIS will not
  save a hearing without saying whether it had business, and takes the answer from `ADJ-01`.
- The adjournment reasons themselves are not sent to CIS in either state
  ([`cis-mapping/gujarat.md`](../cis-mapping/gujarat.md) `CIF-78a`,
  [`cis-mapping/punjab-haryana.md`](../cis-mapping/punjab-haryana.md) `CIF-78`).

---

## Appendix: how the list was made

Source: *Adjournment reasons and hearing events: Kollam ONCourts orders*
([Google Doc](https://docs.google.com/document/d/1duUE0-XZhXHcgM_vI53vqIaD_nKyFQaleymaDe1N60s/edit?tab=t.0)),
Table 1, which lists 46 reasons found in Kollam orders. Each was kept, merged into a
reason above, or dropped, as below.

Two rules ran through the decisions:

- **Something that happened in the hearing is not an adjournment.** Where the court acts
  (refers to mediation, hears the matter, escalates or reissues a process), the hearing
  was not merely adjourned.
- **A reason says what was missing, not why.** Medical grounds, a party's death or a
  failed mediation explain why someone did not act; the reason recorded is what they
  did not do.

| Doc group | Doc row | Decision | Why |
|---|---|---|---|
| A | Awaiting return of summons, notice or warrant | → 1 | Waiting for the process to come back. |
| A | Complainant has not taken steps | → 2 | — |
| A | Address problems | Dropped | Not an adjournment: the court escalates or reissues the process. |
| A | Summons or notice returned undelivered | Dropped | As above. |
| A | Track consignment report not produced | → 1 | Waiting for the update on the process. |
| A | Warrant not executed or not returned | → 1 | Waiting for the process to come back. |
| A | Police report: more time sought | → 1 | Waiting for the update on the process. |
| A | Police report: accused absconding | Dropped | The report is in; the next step is to escalate, not adjourn. |
| A | Show cause notice or OM to the SHO; reply awaited | → 4 | Waiting on someone outside the case. |
| A | By-hand warrant petition not filed | → 2 | A step the complainant has not taken. |
| A | Proclamation and attachment steps awaited | → 1 | Proclamation and attachment are processes. |
| A | LP sanction awaited | → 4 | Waiting on someone outside the case (the CJM). |
| B | Has not appeared | → 6 | — |
| B | Has not taken bail | → 3 | A step the accused has not taken. |
| B | Vakalath not filed | → 3 | A step the accused has not taken. |
| B | Not present for plea, s.351 examination, judgment or sentence | → 6 | — |
| B | Not ready for cross-examination, or seeks time | → 8 | — |
| B | Time sought for objection or defence evidence | → 8 | — |
| B | Witness schedule not filed | → 3 or 8 | The court decides: not filed (3) or time asked for (8). |
| B | High Court stay | Parked | Not clear what should happen when a stay is produced. |
| C | Absent or not represented | → 5 | — |
| C | Asks for time for evidence | → 7 | — |
| C | Medical grounds | Not a reason | It explains an absence, a request for time or steps not taken; record that. |
| C | Delay petition not filed | → 2 | Something the complainant should have done. |
| C | Withdrawal petition not filed after settlement | → 2 | Something the complainant should have done. |
| C | Witness schedule or witness summons pending | → 2 or 7 | The court decides, as for the accused. |
| C | Amendment allowed but not carried out | → 2 | Something the complainant should have done. |
| C | Complainant has died | Not a reason | Either the court orders something in the hearing (not an adjournment), or steps already ordered were not taken (2). |
| D | Witness absent | → 9 (new) | Not covered by any other reason. |
| D | Witness summons or NBW issued or awaited | → 1 | A process the court is waiting on. |
| E | Referral to mediation | Not an adjournment | It happened in the hearing. |
| E | Mediation report or progress awaited | → 4, or 2/3 | An outside party (the mediation centre) or a party has to report back; the court decides which. |
| E | Settled, but withdrawal not yet filed | → 2 or 3 | A party has yet to file the withdrawal. |
| E | Mediation failed or terms not complied with | Not a reason | Either the court decides what to do next (not an adjournment), or a party failed to act (2 or 3). |
| F | Objection and hearing pending | → 2 or 3 | If it is pending, someone has not done something. |
| F | Heard and posted for orders | Not an adjournment | It happened in the hearing. |
| F | Hearing advanced on application | Not an adjournment | The hearing was brought forward; something now has to happen in it. |
| F | Warrant recall or amendment petition pending | → 10, or 2/3 | The court's order pending (10), or a party's application pending (2 or 3). |
| G | Orders or judgment not ready | → 10 (new) | One reason for anything the court was due to do and has not. |
| G | Hearings on maintainability, delay, or the s.225 BNSS enquiry | Not a reason | The doc's wording is unclear; it reads as the purpose of the hearing. |
| G | No sitting | → 11 (new) | One reason for the court not functioning that day. |
| G | Advocates on boycott | → 11 | As above. |
| G | Technical failure (order not e-signed or uploaded) | → 11 | As above. |
| H | No reason recorded | Dropped | Not needed. |

## Change log

- v5 — 2026-12-29; the links to CIS now point to the state CIS mappings in cis-mapping/: the CIS PRDs were split into cis-integration.md (how the integration works) and one mapping per state.
- v4 — 2026-12-24; Related now links to the Gujarat and Punjab & Haryana CIS PRDs, which replace `cis-integration.md`: Gujarat's CIS takes whether the hearing had business from `ADJ-01`, and the reasons are not sent to CIS in either state.
- v3 — 2026-12-21; the question now reads "Was the hearing adjourned without any business being done?" (`ADJ-01`); `Q-1` answered and removed; §1 now says how the question relates to a substantive hearing.
- v2 — 2026-12-21; written as requirements (`ADJ-01` to `ADJ-08`, §1). New: the answer is mandatory like an order item's mandatory fields (`ADJ-03`); pre-selected reasons may be marked as added by the system (`ADJ-07`); auto-fill does not have to be built in version 1 (`ADJ-08`). The open question is now `Q-1` (§4).
- v1 — 2026-12-21; first version.
