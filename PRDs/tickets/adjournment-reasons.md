# [DRISTI] Record whether a hearing was adjourned, and why

**Type:** Enhancement · **Owner PRD:** [`order-generation.md`](../order-generation.md) (§6, the order data)

## What

Add one question to the order data of a hearing's order: **"Was the hearing adjourned?"**
(Yes / No).

The question asks whether anything at all happened in the hearing, meaning some action
was taken, or nothing happened and it was only adjourned. This is separate from whether
the hearing was substantive. Its wording is open (see below).

If the answer is **Yes**:

- A list of **adjournment reasons** is shown. More than one can be chosen.
- A **details** text box is always shown, for anything the reasons do not say.
- If **Other** is chosen, the details text box is mandatory.

## Adjournment reasons

| # | Reason | Description | Auto-fill |
|---|---|---|---|
| 1 | Process update awaited | The court is waiting for a process to come back, of any of the five types: notice, summons, warrant, proclamation or attachment. For example: a summons, notice or witness summons not yet returned; a track consignment report not produced; a warrant or NBW not yet executed or returned; the police asking for more time to execute it; proclamation and attachment steps still under way. | Ticked if any process on the case is at *Sent*: dispatched, no outcome yet ([`process.md`](../process.md) §10.1). |
| 2 | Complainant steps pending | The complainant side has not done something the court required of it. For example: steps not taken on a process; process fee or batta not paid; the by-hand warrant petition, a delay petition, the withdrawal petition or the witness schedule not filed; an amendment not carried out; an objection to an application not filed. | Ticked if a complainant-side pending task that should have been done before this hearing is still open. Not every pending task counts, only those that matter for the hearing; which ones is decided when it is built. |
| 3 | Accused steps pending | The accused side has not done something the court required of it. For example: bail not taken; vakalath or witness schedule not filed; an objection to an application not filed. | As row 2, for accused-side pending tasks. |
| 4 | External party steps pending | The court is waiting on someone outside the case. For example: the SHO's reply to a show cause notice or OM; LP sanction from the CJM; a report from the mediation centre. | Currently, no logic. Chosen by hand. |
| 5 | Complainant absent | A complainant, or their advocate, did not attend. | Ticked if attendance marks any complainant or complainant-side advocate line absent (`ATT-02`). |
| 6 | Accused absent | An accused, or their advocate, did not attend, including when required for plea, s.351 examination, judgment or sentence. | Ticked if attendance marks any accused or accused-side advocate line absent (`ATT-02`). |
| 7 | Complainant sought time | The complainant side asked for more time. For example: for evidence, cross-examination or the witness schedule. | Currently, no logic. Chosen by hand. |
| 8 | Accused sought time | The accused side asked for more time. For example: for cross-examination, an objection, defence evidence or the witness schedule. | Currently, no logic. Chosen by hand. |
| 9 | Witness absent | A witness who was due to attend did not. | Currently, no logic. Chosen by hand. Attendance does not list witnesses (`ATT-01`). |
| 10 | Court steps pending | The court has not done something it was due to do. For example: an order or judgment not ready; an order it was due to pass, such as a warrant recall, not yet passed. | As row 2, for court-side pending tasks. |
| 11 | Court not functioning | The court did not function that day. For example: no sitting; a holiday declared; advocates on boycott; a technical failure. | Currently, no logic. Chosen by hand. |
| 12 | Other | Anything the reasons above do not cover. | None. The details text box becomes mandatory. |

**The court chooses the reason, not the system.** Where the same event could fall under
two reasons (a witness schedule not filed could be *steps pending* or *sought time*), the
court picks. Auto-fill only pre-ticks reasons; how a pre-ticked reason is confirmed is left
to the design.

## Open question

1. **The wording of the question.** "Was the hearing adjourned?" is the working wording.
   What it has to convey is whether any action was taken in the hearing, or nothing
   happened and it was only adjourned. It must not read as asking whether the hearing was
   substantive. What is the right wording for that?

## Parked

- **High Court stay.** Not a reason yet: it is not clear what should happen when a stay
  is produced.
- **A process held up on the court side** (*Pending signature*, *Signed*, *Errored*). Not
  counted under row 1. Not expected to happen; if it does, it becomes its own reason.

## Related

- [`cis-integration.md`](../cis-integration.md) `CIF-78`, `Q-15`: sending the hearing's
  adjournment reason to CIS, and CIS's own list of reasons, which is not yet known.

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
