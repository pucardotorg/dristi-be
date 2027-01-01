# Case Lifecycle

**Status:** v2.1 — 2026-12-23; the Proclamation stage gives the reason it lasts until bail. What changed in each version is in the [change log](#change-log) at the end.

---

## 1. Context

A case on DRISTI progresses through a series of stages that together form the case lifecycle. These stages help users understand where a case currently stands in the judicial process and enable stage-wise tracking and analysis.

---

## 2. Triggers

A trigger is an event in a case that changes its stages. Each stage has a start trigger, and some also have an end trigger. What each does is different for primary stages (§3.1) and secondary stages (§4.1).

---

## 3. Primary Stages

### 3.1 Rules

| ID | Requirement |
|---|---|
| `LCY-01` | A case lifecycle is a progression of mutually exclusive primary stages (for example: Filing → Scrutiny → Pending Cognizance → Pending Appearance → Complainant Evidence → Pending Judgement → Post-Judgement). At any point in time, a case is in exactly one primary stage. |
| `LCY-02` | The primary stage is shown to users as the case's Stage. |
| `LCY-03` | Whenever the start trigger of a primary stage occurs, that stage becomes the case's primary stage, replacing whichever primary stage the case was in before. |
| `LCY-04` | Some primary stages have an end trigger: the point at which the stage would have ended and the next stage should have started. In the expected flow, a stage's end trigger and the next stage's start trigger occur on the same day, and are often the same event. |
| `LCY-05` | An end trigger does not change the primary stage by itself; only a start trigger does. |
| `LCY-06` | A case is flagged when its current stage's end trigger occurs but no other primary stage's start trigger occurs on the same day. The case stays in its current stage. |
| `LCY-07` | A case is flagged when another primary stage's start trigger occurs and replaces the current stage, but the current stage's end trigger does not occur on the same day. The case moves to the new stage. |
| `LCY-17` | Once a case is in Post-Judgement, Post-Disposal, Moved to Long Pending Register or Consigned to Record Room, the start trigger of another primary stage moves it only if the current stage's end trigger has occurred since the case entered it. Until then, the case stays in the stage. |
| `LCY-18` | When one order or action sets off the start triggers of two or more primary stages, the case moves to the one that comes latest in §3.2. Triggers set off by separate orders or actions take effect in the order they occur (`LCY-03`). |

*`LCY-05`: an end trigger does not change the stage because unforeseen case flows mean the next stage's start trigger will not always occur.*

*`LCY-17`: a case that has reached one of these stages stays there until a trigger is defined that explicitly moves it out.*

### 3.2 List of primary stages

| # | Primary Stage | What it is | Start Trigger | End Trigger | Notes |
|---|---|---|---|---|---|
| 1 | Filing | The case has not been filed yet: it is being drafted, signed or paid for by the filer ([`efiling.md`](efiling.md) §4). | A draft case file is created | Case is submitted for scrutiny | Covers the e-filing statuses Draft, Pending Signature and Pending Payment ([`efiling.md`](efiling.md) §4). |
| 2 | Scrutiny | A court officer is checking the submitted complaint for defects, such as a missing document, before deciding whether it can go forward. | Case is submitted or resubmitted for scrutiny | The scrutiny officer forwards the case for registration, registers it, or sends it back for defect correction ([`scrutiny-registration.md`](scrutiny-registration.md) §3) | Whether the scrutiny officer registers the case or forwards it for registration depends on whether they also hold the Case registerer role at the court establishment ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-11`). A case registered at Scrutiny moves straight to Pending Cognizance. |
| 3 | Pending Correction | The case has been sent back at Scrutiny or Pending Registration. It is with the filer, waiting for the defects to be corrected and the complaint resubmitted. | Case is sent back for defect correction by the scrutiny officer or the Case registerer | Case is resubmitted for scrutiny | Covers the e-filing status Pending Correction, and Pending Signature and Pending Payment when they follow a send-back ([`efiling.md`](efiling.md) §4). |
| 4 | Pending Registration | Scrutiny is complete and the case has been forwarded for registration. It is waiting for the Case registerer to register it: confirm its registration type, give it the numbers its state gives at registration, and assign it to a courtroom ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-08`). | Scrutiny officer forwards the case for registration | Case is registered | Only a case forwarded for registration enters this stage. A case registered at Scrutiny, by someone who holds both the Scrutiny officer and Case registerer roles, never does ([`scrutiny-registration.md`](scrutiny-registration.md) `SCR-11`). |
| 5 | Pending Cognizance | The case is registered and is waiting for the judge to decide, from the complaint and the documents filed with it, whether there is ground to proceed — for example, whether the complaint was filed within one month of the cause of action, or whether a delay needs to be condoned. If there is, the judge takes cognizance of the offence; if not, the judge dismisses the complaint. | Case is registered | Cognizance is taken, OR the case is dismissed | |
| 6 | Pending Appearance | The court is trying to get the accused to appear, for example by issuing summons or warrants. | Cognizance is taken, OR the primary stage is Bail & Recording of Plea, its end trigger occurs, and at least one accused has not yet joined the case | An accused who has not yet joined joins the case | With more than one accused, a case can move between this stage and Bail & Recording of Plea more than once. See the [worked example](#appendix-more-than-one-accused). |
| 7 | Bail & Recording of Plea | The accused has come on record, in person or through an advocate. The accused's plea is recorded, and the accused gives an assurance (bail) that they will keep attending. | The primary stage is Pending Appearance AND a user belonging to the Accused side joins the case | A Bail application has been accepted for every accused who has joined the case ([`application-lifecycle.md`](application-lifecycle.md), Application types) | In the case of multiple accused, even a single advocate/litigant from the Accused side joining the case moves the case from Pending Appearance to this stage. Once the case moves on to evidence, the primary stage follows the case as a whole: an accused who has still not appeared is not shown in it. See the [worked example](#appendix-more-than-one-accused). |
| 8 | Mediation | The court has sent the case to mediation, for the parties to try to settle. | Case is referred to mediation<br>Mechanism: a Referral of case to ADR order item with the mode Mediation ([`order-template-catalogue.md`](order-template-catalogue.md) #2) | The case moves to Post-Disposal, Complainant Evidence, Examination of Accused, Defence Evidence or Arguments | |
| 9 | Complainant Evidence | The complainant's evidence is being put on record: the complainant and their witnesses are examined, and cross-examined by the defence. | Hearing is scheduled with purpose = Complainant Evidence | The complainant's evidence is completed, and all of the complainant's witnesses have been examined | Until the system can record this end trigger, treat the stage as having no end trigger: cases are not flagged for it under `LCY-06` or `LCY-07`. |
| 10 | Examination of Accused | The judge questions the accused about the evidence against them. | Hearing is scheduled with purpose = Examination of Accused | The examination of the accused is completed | Until the system can record this end trigger, treat the stage as having no end trigger: cases are not flagged for it under `LCY-06` or `LCY-07`. |
| 11 | Defence Evidence | The accused's evidence is being put on record: defence witnesses are examined and cross-examined. | Hearing is scheduled with purpose = Defence Evidence | The defence evidence is completed, and all of the defence witnesses have been examined | Until the system can record this end trigger, treat the stage as having no end trigger: cases are not flagged for it under `LCY-06` or `LCY-07`. |
| 12 | Arguments | Evidence is closed, and both sides make their final arguments. | Hearing is scheduled with purpose = Arguments | — | |
| 13 | Pending Judgement | The case is listed for judgement to be pronounced. | Hearing is scheduled with purpose = Judgement | Judgement order is passed | |
| 14 | Post-Judgement | Judgement has been delivered. | Judgement order is passed | — | |
| 15 | Post-Disposal | The case has ended without a judgement: it was dismissed, withdrawn, settled, transferred or abated. | Case is dismissed, OR case is withdrawn, OR case is settled, OR case is transferred, OR case is abated<br>Mechanism: a Dispose case order item, with the matching disposal type ([`order-template-catalogue.md`](order-template-catalogue.md) #32) | — | |
| 16 | Moved to Long Pending Register | The case has been moved to the long pending register, usually because the accused has not appeared for a long time. | Case is moved to the long pending register<br>Mechanism: the Moving case to long pending register order item ([`order-template-catalogue.md`](order-template-catalogue.md) #22) | Case is moved out of the long pending register<br>Mechanism: the Moving case out of long pending register order item ([`order-template-catalogue.md`](order-template-catalogue.md) #23) | Kerala only. The order items that move a case into and out of the long pending register are offered in Kerala only. Once the case is moved out, it stays in this stage until another primary stage's start trigger occurs (`LCY-17`). |
| 17 | Consigned to Record Room | The case has been consigned to the record room. | Case is consigned to the record room<br>Mechanism: the Consign case to record room order item ([`order-template-catalogue.md`](order-template-catalogue.md) #33) | Case is restored from the record room<br>Mechanism: the Restore case from record room order item ([`order-template-catalogue.md`](order-template-catalogue.md) #34) | Punjab & Haryana only, where it is used in place of Long Pending Register. The order items that consign a case to and restore it from the record room are offered in Punjab & Haryana only. |

---

## 4. Secondary Stages

### 4.1 Rules

| ID | Requirement |
|---|---|
| `LCY-08` | Alongside the primary stage, a case can be in secondary stages: procedural processes, such as notices, summons or warrants, that run without changing the primary stage. |
| `LCY-09` | Secondary stages can occur at different points in the lifecycle and are triggered independently of changes to the primary stage. |
| `LCY-10` | More than one secondary stage can be active at the same time. |
| `LCY-11` | Whenever the start trigger of a secondary stage occurs, that secondary stage becomes active. Other active secondary stages are not affected. |
| `LCY-12` | The end trigger of a secondary stage ends that secondary stage. |

### 4.2 List of secondary stages

| # | Secondary Stage | Start Trigger | End Trigger | Remarks |
|---|---|---|---|---|
| 1 | Delay Condonation | Case is registered AND the condition for delay condonation being required is met | Delay is condoned, OR the case is dismissed | Whether this stage is needed is open (`Q-3`). |
| 2 | Notice | Notice workflow is triggered | Every active notice has reached a terminal state (delivered, expired, or status updated) | |
| 3 | Summons | Summons workflow is triggered | Every active summons has reached a terminal state (served, expired, or status updated) | |
| 4 | Warrant | Warrant workflow is triggered | Every active warrant has reached a terminal state (executed, expired, or status updated) | |
| 5 | Proclamation | Proclamation workflow is triggered | A Bail application has been accepted for every accused against whom a proclamation was issued | The stage shows that an accused is a proclaimed person. *`[OWNER]` An accused remains a proclaimed person until they appear.* To be confirmed (`Q-4`). |
| 6 | Attachment | Attachment workflow is triggered | Every active attachment has reached a terminal state (completed, expired, or status updated) | |
| 7 | *(none)* | The end trigger for one of the other secondary stages occurs, following which the list of secondary stages becomes empty (no secondary stage is active) | The start trigger for any of the other secondary stages occurs | This represents the empty state between secondary stages. |

---

## 5. Case Outcome

| ID | Requirement |
|---|---|
| `LCY-13` | A case has a case outcome, kept separately from its stages. The outcomes are Convicted and Acquitted, the results of the Judgement order item, and Dismissed, Withdrawn, Settled, Transferred and Abated, the disposal types of the Dispose case order item ([`order-template-catalogue.md`](order-template-catalogue.md) #15, #32). |

---

## 6. Tracking and Analysis

| ID | Requirement |
|---|---|
| `LCY-14` | For a specific case, a list of every primary and secondary stage the case entered, with the date each stage started and the date it was replaced or ended. |
| `LCY-15` | A stage-wise analysis of how long cases remain in each primary and secondary stage. |
| `LCY-16` | A list of the cases flagged under `LCY-06`, and a list of the cases flagged under `LCY-07`. |

---

## 7. Open Questions

| ID | Question | Blocking |
|---|---|---|
| `Q-3` | Is the Delay Condonation secondary stage needed at all? Taking cognizance usually also condones the delay ([`cognizance-cheat-sheet.md`](cognizance-cheat-sheet.md) §6), so the stage would run alongside Pending Cognizance and end with it. | No |
| `Q-4` | Is the Proclamation secondary stage's end trigger correct: a Bail application has been accepted for every accused against whom a proclamation was issued (§4.2)? | No |

---

## Appendix: more than one accused

This works through how the triggers for Pending Appearance and Bail & Recording of Plea (§3.2) behave when a case has two accused, A1 and A2, for anyone checking them later.

1. Cognizance is taken. The case moves to **Pending Appearance**.
2. A1 joins the case. The case moves to **Bail & Recording of Plea**. This also meets Pending Appearance's end trigger, since an accused who had not joined has joined, so nothing is flagged.
3. A Bail application is accepted for A1. This meets Bail & Recording of Plea's end trigger, since every accused who has joined has bail. A2 has not joined, so the case moves back to **Pending Appearance**. Nothing is flagged.
4. A2 joins the case. The case moves to **Bail & Recording of Plea** again.
5. A Bail application is accepted for A2. Every accused has joined and has bail, so the case stays in Bail & Recording of Plea until the start trigger of a later stage moves it on, such as a hearing scheduled with purpose Complainant Evidence, or a referral to mediation.

If A2 never joins, the court eventually schedules a Complainant Evidence hearing while the case is in Pending Appearance. That start trigger replaces Pending Appearance as usual. Pending Appearance's end trigger has not occurred, so the case is flagged (`LCY-07`). After that, the primary stage no longer shows that A2 has not appeared.

The end triggers are worded per accused for this reason:

- If Pending Appearance ended only when every accused had joined, step 2 would flag every case with more than one accused.
- If Bail & Recording of Plea ended only when every accused had bail, step 3 would be flagged.

The condition that the primary stage is Bail & Recording of Plea stops a bail order passed later, for example during evidence, from moving the case back to Pending Appearance.

---

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged `case-lifecycle`
there appears here automatically. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Case Lifecycle
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("case-lifecycle")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=case-lifecycle -->

*No rows tagged `case-lifecycle` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Case Lifecycle
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("case-lifecycle")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=case-lifecycle -->

*No rows tagged `case-lifecycle` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Case Lifecycle
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("case-lifecycle")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=case-lifecycle -->

*No rows tagged `case-lifecycle` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — Case Lifecycle
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("case-lifecycle")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=case-lifecycle -->

*No rows tagged `case-lifecycle` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

---

## References

- Whimsical board (case stage names, from before the stages were renamed in v2): https://whimsical.com/case-stage-names-GaWnc9Rvzgx62HcpvvMyFA

---

## Change log

- v2.1 — 2026-12-23; §4.2, Proclamation: the note no longer says the stage outlasts the proclamation because a proclamation is put up quickly; it gives the owner's reason instead, that an accused remains a proclaimed person until they appear.
- v2 — 2026-12-09; brought into the house format: rules are now requirements `LCY-01` to `LCY-16` (§3.1, §4.1, §5, §6), sections numbered, open questions renamed `Q-1` and `Q-2` and then answered: `Q-1` by `LCY-17` (a case moved out of the long pending register stays in that stage until another stage's start trigger occurs), `Q-2` by confirming the list of case outcomes in `LCY-13`, now linked to the order items that set them; Linked records added, and the Source line removed. End triggers added back to the primary stages in §3, with the rule that an end trigger does not change the stage by itself. New column in the §3 table explaining what each primary stage is. Scrutiny and Pending Registration note that registering at Scrutiny depends on the roles held (scrutiny-registration `SCR-11`). Pending Cognizance ends when cognizance is taken or the case is dismissed. With more than one accused, Pending Appearance starts again when Bail & Recording of Plea ends with an accused still to join, and ends when an accused who has not joined joins. Filing and Pending Correction name the e-filing statuses they cover. Bail & Recording of Plea ends when a Bail application has been accepted for every accused who has joined. New appendix works through a case with more than one accused. New `LCY-17`: once a case is in Post-Judgement, Post-Disposal or Long Pending Register, another stage's start trigger moves it only after the current stage's end trigger has occurred; this replaces the same condition repeated on five hearing-purpose stages. Post-Disposal's start trigger reworded, and now includes a case that is abated. Long Pending Register renamed Moved to Long Pending Register, with its triggers named after the order items that move a case in and out. The Delay Condonation secondary stage ends when the delay is condoned. New open questions: `Q-3`, whether the Delay Condonation secondary stage is needed; `Q-4`, whether the Proclamation secondary stage's new end trigger is correct. Proclamation now ends when a Bail application has been accepted for every accused against whom a proclamation was issued. New stage 17, Consigned to Record Room (Punjab & Haryana only, in place of Long Pending Register), held in the same way under `LCY-17`. Mediation moves up to stage 8, after Bail & Recording of Plea; the trial stages are now 9 to 12. Mediation ends when the case moves to Post-Disposal or to one of the trial stages (Complainant Evidence, Examination of Accused, Defence Evidence or Arguments). Complainant Evidence, Examination of Accused and Defence Evidence get end triggers: each ends when its evidence or examination is completed. Triggers that rest on an order item now state the event first and the order item as its mechanism. Scrutiny starts on submission or resubmission; Pending Correction starts on a send-back by the scrutiny officer or the Case registerer; Pending Registration starts when the case is forwarded for registration. Delay Condonation also ends if the case is dismissed. Until the end triggers of Complainant Evidence, Examination of Accused and Defence Evidence can be recorded, those stages are not flagged for them. Five stages renamed to say what the case is waiting for: Pending Correction (was Defect Correction), Pending Registration, Pending Cognizance, Pending Appearance and Pending Judgement. Discrepancies between a stage's end trigger and the next stage's start trigger on the same day are flagged and listed for tracking (`LCY-06`, `LCY-07`, `LCY-16`). New `LCY-18`: when one order or action sets off the start triggers of two or more primary stages, the case moves to the one latest in §3.2.
- v1 — 2026-11-27; stage 16, Long Pending Register, is Kerala only.
- v0 — undated; converted from the PUCAR functional spec (PDF, undated). V1-specific event names removed; end triggers removed from primary stages; Post-Judgement, Post-Disposal, and Long Pending Register made sticky.
