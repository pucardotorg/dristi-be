# 0039 — Court Orders (`apps.orders`)

## Status

Implemented, with the divergences and open follow-ups in *Implementation notes* at the end.

## References

- PRDs: `order-generation.md` v8.6 (`ORD-`, `ROL-`, `TXT-`, `SHC-`, `TIT-`, `OTY-`, `ITM-`, `VAR-`, `APL-`, `DFT-`, `SND-`, `PLC-`, `ATT-`, `NXT-`, `CLS-07`, `CLS-08`, `CLS-10`, `CLS-12`, `PND-`, `SGN-`, `CMP-`, `PUB-`, `DEN-`, `RZN-`, `RZT-`, §15, `ENH-`, `Q-12`) and v8.16 for §5.1 *Templates* (`SHC-01`, `SHC-04`, `SHC-05`), `templates.md` v2.8 (`TMP-01`–`TMP-03`, `TMP-09`, `TMP-12`–`TMP-15`, `TMP-17`), `order-template-catalogue.md` (order items, variables — #10 *Issue of warrants* and #12 *Issue of notice* as of version 24 — combination restrictions, workflow trigger order, hearing purposes), `court-roles.md` (`RLE-`), `a-diary.md` (`ADY-05`, `ADY-09`), `signing-methods.md` (`SGM-`), `cognizance-cheat-sheet.md` (§6), `case-lifecycle.md` (§3, §5), `application-lifecycle.md` (`ALC-16`, `ALC-19`, `ALC-21`, `ALC-22`), `process.md` v14.11 (`PRC-01`–`PRC-03`, `PRC-06`, `TPL-03`, `TPL-04`, `AUT-`, §3.1 *Order item fields*), `pending-task-drafts.md` (§1–§3), `view-case.md` (§8), `pending-tasks.md`
- Specs: [`0028`](0028-warrant-and-summons.md) §5.1 (a process item's values), §5.2 and §11.7 (its error codes): the convention this spec follows for every process item;
  [`0040`](0040-access-control.md): the access rules (A-1 to A-11, C-1, C-2), the default gates (#2), case access (#4) and the format of this spec's *Access* section (#5); with [`0029`](0029-court-roles.md) #3, #6 (court actions and reading), [`0015`](0015-cdac-esign.md) *Access* (the `ORDER` authorizer's row), [`0017`](0017-orders-management.md) *Access* (a cost's demand), [`0023`](0023-hearings.md) (attendance) and [`0042`](0042-employee-login.md) (`IsCourtEmployee`)
- Issue [#192](https://github.com/pucardotorg/dristi-be/issues/192): the order generation PRD's backend changes from v8.4 to v8.6

> **Scope note.** An order is always an order **of one case**, and, when it is
> passed in a hearing, of that hearing. This module owns the order: its text,
> its order data, its signature and the moment it is triggered. It fixes dates
> only through [`0023`](0023-hearings.md), moves the case only through
> [`0011`](0011-case-workflows.md) events, and signs only through
> [`0015`](0015-cdac-esign.md). What each order item's workflow does once
> triggered — a summons, an accepted application, a cost — belongs to the
> module that owns that thing and is reached through a registered handler.

## Context

From cognizance to judgement, every decision the court takes is an order: taking
cognizance, issuing summons, granting bail, accepting an application, fixing the
next date, dismissing, convicting. An order has two parts, worked separately by
people holding different roles (`order-generation.md` §1):

| Part | What it is | Who works it | What reads it |
| --- | --- | --- | --- |
| **Order text** | The words of the order, typed as one rich-text document. What is signed | Order drafter | Parties, the diary entry, the case file |
| **Order data** | Order items and their fields, decisions on applications, attendance, the next hearing, the diary entry | Order data filler; Next hearing setter | The workflows the order triggers |

Every order also has a **type**, set per state: *Normal* everywhere, *Roznama*
in Gujarat, *Zimni* in Punjab & Haryana (`OTY-01`). The type changes only the
diary entry, whether documents can be linked, the number series and the PDF
heading (`OTY-02`, `OTY-06`, `RZT-04`, `RZT-05`).

Every order has one **diary entry**, a summary of the order, named per state:
*A-Diary text* (Kerala), *Roznama* (Gujarat), *Summary* (Punjab & Haryana). It is
the order text by default and never triggers anything (`PUB-04`, `DEN-04`). How
it is signed differs by state (`DEN-06`):

| State | A normal order's diary entry | A Roznama / Zimni-type order |
| --- | --- | --- |
| Kerala | collected into the day's A-Diary, signed once a day (`a-diary.md`) | — |
| Gujarat | its own document, the **Roznama**, signed by an order signer once the order is triggered (`RZN-01`–`RZN-06`) | signed once, as the order; its diary entry is its text (`RZT-01`–`RZT-05`) |
| Punjab & Haryana | stored and shown, never signed (`DEN-07`) | Zimni: as a normal order |

Nothing in the order data is written into the order text, and nothing compares
them (`TXT-05`, `TXT-06`). The order's workflows go out only once the order is
**signed** and its order data is **complete**, in either order (`CMP-04`).

```text
                                  ┌─▶ Awaiting signature ── Sign ─────────────┐
Drafting ── Send for signing ─────┤     (order signer)                         ├─▶ Triggered
(order        (text, next         └─▶ Order data to fill ── Mark complete ─────┘   (workflows go out;
 drafter)      hearing and              (order data filler)                          next hearing
  │   ▲        attendance                                                             announced)
  │   │        settled)
  │   └──── Move back to draft — any time before signing
  └──── Discard ──▶ removed; nothing recorded on the case
```

The court screens make the work concrete.

**Order screen** — one order, in a hearing or outside one (`ORD-11`–`ORD-20`).

| Element | What it shows |
| --- | --- |
| Header | cause title, case number, case stage; in a hearing, the item number on the day's board and the purpose; the order's type where the state has more than one; *Next case* (owned by [`0023`](0023-hearings.md) #6.4) |
| **Order** view | one page as it will print: court heading, attendance lines, the typed text, the next hearing line, the signature block (*Magistrate · Not signed*) |
| Editor | paragraphs, numbered and lettered lists, emphasis, tables; inserting the drafter's own templates with a typing shortcut; *Templates* dialog (`SHC-01`, `SHC-05`, `TMP-15`) |
| Side panel | *Case file* (with *Link* on each document, unless the type forbids links), *Case history* (last order highlighted, filter to orders, each order's diary entry), *Data flags* |
| **Order data** view | the order items (*Suggested*, search, categories), each with its fields; pending applications; the diary entry with *The [diary entry] and order text are the same*; the order text read only beside it |
| Footer | *Saved*; **Send for signing** |
| After sending | both views read only; where the templates sat, the order's **signature** and **order data** status |

**Pending orders** — every order not yet triggered, for everyone on the court side (`PND-01`–`PND-08`).

| Element | What it shows |
| --- | --- |
| Tabs | **Drafting**, **Awaiting signature**, **Order data to fill**, **Triggered**, each with a count |
| Row | title · case · type, where the state has more than one · *Signature* (Not sent / Awaiting / Signed) · *Order data* (Not complete / Complete) · the viewer's move (*Continue drafting*, *Sign*, *Fill order data*) |
| Gujarat | the Roznama of each triggered normal order, under *Awaiting signature* and labelled *Roznama*, until it is signed (`PND-01`, `RZN-02`) |
| Bulk | *Sign selected* (DSC only, `SGN-06`), orders and Roznamas together; *Add order items* to several hearing orders (`ITM-10`) |
| Opened order | text read only on one side, order data on the other, signature then order data above both, and a line saying whose move it is |

The PRDs fix the rules:

* One draft order per hearing, shared by everyone working it, and each person with it open sees the others' changes live (`DFT-01`, `DFT-02`); outside a hearing, several drafts may stand open on a case (`DFT-03`). A draft is not an order: nothing is numbered, published, notified or triggered from it (`DFT-07`), and a draft does not expire (`NXT-15`).
* Only the order drafter writes the order text. Order items, decisions, attendance and the next hearing never change the words (`TXT-05`).
* Order items come from a configured catalogue. An order item the case cannot take is listed with its reason, not hidden (`ITM-03`). Combinations the catalogue forbids are refused with the configured message (`ITM-07`).
* The system fills single-valued facts and values it already holds; it never guesses a choice (`VAR-01`–`VAR-03`). The stored value drives the workflow (`VAR-07`).
* Every order has a type, preselected from where it was started and changeable by the order drafter until it is signed. A Roznama-type order has no linked documents and no separate diary entry (`OTY-03`, `OTY-05`, `OTY-06`, `DEN-03`).
* The next hearing is a date and a purpose, or *Not listed again*. It is one value per order, entered by a next hearing setter in the order or on the cause list, where it can be entered only once the hearing has started, except in bulk (`PLC-04`, `PLC-05`). From the moment it is set it is held provisionally and counted in the day's load (`NXT-10`, `NXT-11`).
* Sending for signing needs non-empty text, a settled next hearing and, in a hearing, complete attendance (`SND-02`, `SND-03`, `ATT-04`). It opens *Sign order* and *Fill order data*, worked in parallel (`SND-07`).
* Signing needs the order signer role, does not need the order data, and is what makes it an order of the court: numbered, dated and stored as a signed PDF (`SGN-01`, `SGN-04`, `PUB-01`). With Aadhaar e-sign orders are signed one at a time; bulk signing needs a DSC (`SGN-06`).
* When the order is signed **and** its order data is complete, its workflows are triggered at once, hearing-date order items first and case-closing ones last, and nothing changes after — except the diary entry, through the A-Diary in Kerala, or until its Roznama is signed in Gujarat (`CMP-04`, `CMP-05`, `PUB-03`, `ADY-09`, `RZN-04`).
* A diary entry never carries order data and never triggers a workflow; all diary entries can be listed together, whatever the order's type (`DEN-04`, `DEN-05`).
* A signed order is never edited or withdrawn; a later order may correct it, with no link recorded (`PUB-06`).
* Case stage changes are not order workflows: a listener reads order events and moves the stage (`PUB-05`).
* Every action is gated by a court role held in the courtroom, enforced server-side (`ROL-06`, `RLE-04`).

### What this module does and does not decide

`apps.orders` knows **what the court ordered, in which words, with which order
items and values, who signed it and when it was triggered**. It does not decide
whether a date is available — [`0023`](0023-hearings.md) does. It does not move
the case's stage — it dispatches events and [`0011`](0011-case-workflows.md)'s
definition decides. It does not run a summons, raise an application's workflow,
or keep the A-Diary register — those modules react to it. It never compares the
order text with the order data. It does keep every order's diary entry, and signs
Gujarat's Roznamas, because both are part of the order (`PUB-04`, §14.2 of the PRD).

## Goals

* Create one draft order per hearing, and any number per case outside a hearing, each with its own type, text and order data.
* Store the order text as sanitised rich text, saved as it is typed, show changes live to everyone with the draft open, and render the page and the signed PDF from one renderer.
* Hold the order types each state offers, with what each changes: linked documents, diary entry, number series and PDF heading.
* Hold the order-item catalogue — items, fields, availability, categories, suggested hearing purposes, combination restrictions, trigger phase — as TOML seed data loaded by the `seed` command ([`0025`](0025-data-seeding-command.md)) and editable in admin.
* Add, edit and remove order items through one service, whether a person or a later reading layer adds them, with availability and combination checked on the server.
* Fill defaults from the record without guessing, and check mandatory fields only when the order data is marked complete.
* Hold the next hearing through [`0023`](0023-hearings.md) from the moment it is set, as one value edited from the order or the cause list.
* Gate sending for signing, signing and marking complete on the PRD's conditions, and open and close the three pending tasks through [`0011`](0011-case-workflows.md).
* Sign one order at a time with Aadhaar e-sign through [`0015`](0015-cdac-esign.md), allot the order or Roznama number and date, and keep the signed PDF.
* Keep every order's diary entry, list them together, and in Gujarat sign the Roznama of each normal order once the order is triggered.
* Trigger each order item's workflow exactly once, in the configured order, through handlers registered by the owning modules.
* Dispatch case-stage events and cancel open hearings for case-closing orders, after every other workflow.
* Serve the order screen, Pending orders, the case's orders, the diary entries and each person's templates, and the bulk actions of Pending orders and the cause list.
* Expose REST APIs following [`0000`](0000-api-coding-spec.md), with registered error codes.

## Non-goals

* Generating the cause list, running hearings, attendance marks and the court calendar — [`0023`](0023-hearings.md).
* What each order item's workflow does once triggered: processes (`process.md`), application workflows (`application-lifecycle.md`), document submission (`document-submission.md`).
* Kerala's A-Diary register, its editing and its signing (`a-diary.md`) — this module only supplies an order's diary entry and keeps it in step.
* DSC signing and batch e-sign (`signing-methods.md` `SGM-02`, `SGM-04`); [`0015`](0015-cdac-esign.md) lists DSC as a non-goal.
* A reading layer that turns order text into order items and fills their fields (`ITM-12`, `ENH-02`) — only the seam it will use, including unconfirmed items.
* Compressed copies of PDFs for the side panel (`ENH-01`).
* Sharing templates, choosing their screens, and variables in the order text's templates (`templates.md` §4, `TMP-14`, `TMP-17`).
* The Additional details templates of e-filing and bulk filing, their variables and the filer's default template (`TMP-06`–`TMP-08`, `TMP-13a`, `TMP-18`–`TMP-20`): one templates feature serves both, and it moves out of this module before those screens use it (*Implementation notes*).
* The *Data flags* side-panel tab (`ORD-15`, not yet defined).
* Notification copy (the PRD's master table).
* Case outcome values beyond what an order item states (`case-lifecycle.md` §5, `OQ-2`).
* The cause list screen and its loading (`CLS-13`) — [`0023`](0023-hearings.md); this module supplies the order status per listing (#10.6).

---

## Proposed changes

### 1. App layout and boundaries

```text
apps/orders/
├── apps.py                 # name = "apps.orders"; registers the ORDER esign authorizer
├── models.py               # Order, OrderItem, OrderLinkedDocument, TextTemplate,
│                           # OrderType, OrderItemType, OrderItemCombinationRule,
│                           # OrderWorkflowRun, OrderRoznama, OrderNumberCounter
├── enums.py
├── errors.py               # E14xxx (#11.6)
├── signals.py              # order_signed, order_triggered
├── handlers/
│   ├── base.py             # OrderItemHandler contract, registry (#1.2)
│   ├── builtin.py          # handlers owned here: hearing date, stage, cost, witness batta,
│   │                       # mandatory submission, no-workflow items (#9.3)
│   └── checks.py           # system check: every workflow item has a handler
├── services/
│   ├── drafting.py         # create, type, text, title, links, discard
│   ├── diary.py            # diary entry, Gujarat Roznama (#6.6, #8.4)
│   ├── items.py            # add, edit, remove, defaults, availability, combinations
│   ├── next_hearing.py     # set, clear, not listed again (#6.4)
│   ├── lifecycle.py        # send for signing, move back, mark complete, reopen, trigger
│   ├── signing.py          # prepare, start e-sign, record signature, numbering (#8);
│   │                       # orders and Roznamas alike
│   ├── live.py             # draft change feed (#5.4)
│   ├── triggering.py       # workflow runs (#9)
│   ├── templates.py        # a person's own templates (#3.6)
│   └── bulk.py             # bulk items, text, next hearing (#10)
├── rendering.py            # the page and PDF renderer, one source (#5.3)
├── selectors.py            # pending lists, counts, case orders, diary entries,
│                           # contracts for other modules
├── permissions.py          # court roles in the courtroom (#2)
├── tasks.py                # Dramatiq actors (#12.7)
├── serializers.py · views.py · urls.py · admin.py
├── migrations/             # schema only: reference data is seeded, never migrated (#3.11)
└── tests/
```

Dependency rules:

```text
apps.orders ── imports ──> apps.cases.selectors / services
apps.orders ── imports ──> apps.hearings.services / selectors        (0023 #1)
apps.orders ── imports ──> apps.workflows.services / selectors       (0011)
apps.orders ── imports ──> apps.esign, apps.pdf, apps.files services (0015, 0016, 0014)
apps.orders ── imports ──> apps.payments.services                   (0017, costs only)
apps.orders ── imports ──> apps.organizations.selectors              (court roles)
apps.applications, apps.processes, apps.submissions ── import ──> apps.orders.handlers / selectors / signals
apps.orders ── never imports ──> apps.applications, apps.processes, apps.submissions, apps.adiary
apps.cases, apps.hearings, apps.workflows ── never import ──> apps.orders
```

Rules:

* `Order.case → cases.Case` and `Order.court → organizations.Organization` are the only foreign keys into other domain apps, with `on_delete=PROTECT`. `Order.hearing → hearings.Hearing` is allowed because orders already depends on hearings; hearings stores the order as a plain `order_id` ([`0023`](0023-hearings.md) #2.1).
* Applications, processes and documents are referenced by plain `UUIDField` ids.
* A module whose thing an order item acts on registers an `OrderItemHandler` from its `AppConfig.ready()` (#1.2). Orders calls the handler; it never imports the module.
* Modules that react to an order as a whole — the A-Diary, applications closing *Decide application*, case-update events — subscribe to `apps.orders.signals`.
* Views validate input, call a service, and serialize the result. Status, versions, numbers, dates and task changes are written only by `services/`.
* An isolation test asserts the import rules.

#### 1.1 Contracts consumed

| Module | Function | Used for |
| --- | --- | --- |
| `apps.cases` | `selectors.get_case_summaries(case_ids)` | header and list rows: number, title, courtroom |
| | `selectors.order_context(case_id)` | facts for defaults and availability: parties by type, joined flags, witnesses (examined or not), registered, cognizance taken (`VAR-01`–`VAR-03`, `AUT-05`, `AUT-06`) |
| | `selectors.case_documents(case_id)` | linking documents (`ORD-17`) |
| | `selectors.state_code(case_id)` | the order types and diary-entry rules of the case's state (#2.2) |
| | `selectors.delay_applicable(case_id)` | the cognizance preset (#5.2) |
| | `services.record_outcome(case_id, outcome, order_id)` | case-closing items with a stated outcome (#9.4) |
| `apps.hearings` | `listing.hold`, `change`, `release`, `validate`, `confirm`, `attach_order`, `cancel_open_hearings` | the next hearing (#6.4) and case closure ([`0023`](0023-hearings.md) #7) |
| | `courtroom.attendance_complete`, `courtroom.lock_attendance` | `ATT-04`, and the roll at triggering ([`0023`](0023-hearings.md) #6.5) |
| | `selectors.get_hearing`, `selectors.next_hearing` | hearing orders; the default next hearing outside a hearing (`ORD-08`) |
| `apps.workflows` | `TaskService.open`, `complete`, `expire`, `complete_for` | the three order tasks (#12.1), item tasks, `take_cognizance` |
| | `selectors.current_stages(case_ids)` | the case stage (key, label) in the header and list rows, batched; whether the case is in the Long Pending Register (#6.1) |
| | `CaseWorkflowService.dispatch` | stage events (#9.4) |
| `apps.esign` | initiation service; transaction selector; `register_entity_authorizer("ORDER", …)` | Aadhaar e-sign (#8.1) |
| `apps.pdf` | in-process render of template `court-order` | the PDF to sign (#5.3) |
| `apps.files` | `upload_file`, `get_file` | storing the rendered and signed PDFs |
| `apps.payments` | `DemandService.raise_demand` | *Cost* (#9.3) |
| `apps.organizations` | `selectors.actions_of`, `is_court_reader`, `grants_of`, `courtrooms_of` ([`0029`](0029-court-roles.md) #6) | court actions and reading, per courtroom (#2.1) |
| `apps.core` | configuration store ([`0018`](0018-configuration-store.md)) | signing methods, limits (#12.4) |

`order_context`, `case_documents`, `state_code`, `delay_applicable` and `record_outcome` do
not exist yet on `apps.cases`. They are the first work this spec needs from the
cases module. [`0011`](0011-case-workflows.md) has `stage_history(case_id)` but no
batched current-stage read; `current_stages(case_ids)` is needed for list rows,
returning `{case_id: {key, label}}` from each instance's current visit.

`apps.esign` sends no completion signal today; the order learns of a signature
when the client confirms it (#8.1). An `esign_succeeded` signal on commit in
[`0015`](0015-cdac-esign.md) would let a receiver call the same service; this
spec does not depend on it.

#### 1.2 Order item handlers

```python
@dataclass(frozen=True)
class ItemContext:
    case_id: UUID
    order_id: UUID
    hearing_id: UUID | None  # the hearing the order is passed in; never a process's hearing
    target_type: str  # "" or "APPLICATION"
    target_id: UUID | None
    listed_hearing_id: UUID | None  # the hearing the order lists; set for execute only
    order_date: date | None  # the order's date once signed; None before (the business date applies)
    moves_hearing_id: UUID | None  # the scheduled hearing the order's next hearing moves, if any


@dataclass(frozen=True)
class Problem:
    field: str  # values.<key>, values.recipients[i].<key>, or target_id
    code: str  # this module's short code ("REQUIRED"), or the owning module's ("E12003")
    message: str


@dataclass(frozen=True)
class RunResult:
    status: Literal["DONE", "FAILED"]
    payload: dict = field(default_factory=dict)  # ids created, e.g. process ids, demand id
    error_code: str = ""


class OrderItemHandler(ABC):
    item_codes: ClassVar[tuple[str, ...]]

    def unavailable_reason(self, ctx: ItemContext) -> tuple[str, str] | None:
        return None  # ITM-03: (code, message)

    def validate_target(self, ctx: ItemContext) -> list[Problem]:
        return []  # ITM-04

    def defaults(self, ctx: ItemContext) -> dict:
        return {}  # VAR-02, VAR-03

    def asked(self, ctx: ItemContext, values: dict) -> set[str] | None:
        return None  # VAR-05: the keys asked for these answers; None = every field

    def validate(self, ctx: ItemContext, values: dict, *, complete: bool) -> list[Problem]:
        return []

    def summary(self, ctx: ItemContext, values: dict) -> str: ...  # the item's line in lists

    @abstractmethod
    def execute(self, ctx: ItemContext, values: dict, *, run_id: UUID) -> RunResult: ...
```

Rules:

* `execute` is called once per item when the order is triggered (#9), in a Dramatiq actor, and must be **idempotent on `run_id`**: a redelivered run returns the first result.
* `validate(…, complete=False)` checks shape on every save; `complete=True` adds the item-specific completeness checks at *Mark complete* (`CMP-02`). Mandatory fields of the catalogue are checked by this module before the handler is called (#6.3).
* A handler reads its module's own data; it receives ids and values only, never an `Order` instance.
* `hearing_id` is the hearing the order is passed in, which has just been held. A workflow tied to the next hearing — every process (`PRC-06`) — reads `listed_hearing_id` instead: the hearing the order's `HEARING` step confirmed (#9.2) when the order holds a date; else, outside a hearing, the case's scheduled hearing the order follows (`ORD-08`); else `None`, the case not being listed again. It is set only for `execute`, after the `HEARING` step, and is `None` before triggering. A handler never falls back to [`0023`](0023-hearings.md)'s `next_hearing(case)`, which returns a hearing still in progress first. Where the order holds a date its `HEARING` step has not confirmed, the item step fails (`HEARING_STEP_NOT_DONE`) rather than run.
* A problem of the handler's own carries its module's registered error code — for the processes handler `E12002`–`E12006`, `E12017` and `E12020` ([`0028`](0028-warrant-and-summons.md) #11.7), with `field` under `values` — so the client can tell, for example, a channel not allowed (`E12003`) from a missing warrant type (`E12020`). This module reports it with that code (#11.6), and drops its own `REQUIRED` for a field the handler reports on, so one missing value is one problem (#6.3). This module's own checks (#6.3) and built-in handlers (#9.3), and a placeholder standing in for a module not built yet, use short codes such as `REQUIRED`, `INVALID` and `NOT_IN_CASE`, which are not registered and are reported as `E14011` or `E14012`.
* `registry.register(handler)` refuses a second handler for a code. A system check fails when an active `OrderItemType` with `has_workflow = True` has no handler (`orders.E001`). Items with no workflow use the built-in no-op handler.

### 2. Court roles and settings

#### 2.1 Roles

The court roles of [`court-roles.md`](court-roles.md) used here are held **per
courtroom** (`RLE-02a`); the order's courtroom is the case's courtroom, chosen
at scrutiny ([`0024`](0024-scrutiny.md) #2.5). One account may hold several, and
any holder can act (`RLE-02`, `RLE-05`). A role held in another courtroom grants
nothing here (`RLE-02b`).

Code checks court actions, never roles ([`0029`](0029-court-roles.md) #3.2): each
PRD role below is a bundle of the actions `apps/orders/court_actions.py` declares,
at `COURTROOM` level, and courts build their staff titles from them. They are read
at the order's courtroom with `apps.organizations.selectors.actions_of(user,
court_id)`. Setting the next hearing is `hearings.set_next`, which
[`0029`](0029-court-roles.md) #3.3 gives to hearings; `apps/hearings/court_actions.py`
declares it.

| Role (group) | Court actions | Actions in this module |
| --- | --- | --- |
| Order drafter | `orders.edit_text`, `orders.send_for_signing`, `orders.move_to_draft`, `orders.discard_draft` | create a draft; change its type; edit the text; edit the title; link documents; send for signing; move back to draft; discard; keep their own templates; bulk text (`ROL-01`, `OTY-05`, `SHC-05`, `CLS-12`) |
| Order data filler | `orders.fill_data`, `orders.mark_data_complete`, `orders.reopen_data` | add, edit and remove order items; confirm items a reading layer added; set the diary entry; mark the order data complete and reopen it; edit the title; bulk order items; edit a Gujarat Roznama's text until it is signed (`ROL-02`, `ITM-10`, `ITM-12`, `PUB-04`, `RZN-04`) |
| Next hearing setter | `hearings.set_next` | set the next hearing or *Not listed again*, in the order or on the cause list, singly or in bulk (`ROL-03`, `PLC-04`, `CLS-10`) |
| Order signer | `orders.sign` | sign orders; in Gujarat, sign Roznamas and edit their text until they are signed (`ROL-04`, `SGN-01`, `RZN-02`, `RZN-04`) |

Within a duty, the step names its action: creating, editing the text, title or
type, linking documents and bulk text need `orders.edit_text`; adding, editing,
removing and confirming items, the diary entry and bulk items need
`orders.fill_data`; the title takes either.

Templates are personal: they need `orders.edit_text` in some courtroom, and a
person sees and maintains only their own (`TMP-13`).

Attendance is marked on [`0023`](0023-hearings.md)'s endpoint (#6.5 there)
with `hearings.mark_attendance`, which hearings declares under the Order data
filler group; each state's seed gives it to every title holding
`orders.fill_data`. Starting, ending and passing over hearings is the
hearing controller's, in [`0023`](0023-hearings.md).

Roles are checked when the action is taken; a role change applies at once
(`RLE-03`). Reading is not a role: any staff of the courtroom sees its orders
(`RLE-06`). *Access* states who may call each endpoint. A person without a
role sees what it would change, read only, and `allowed_actions` omits it
(`ROL-06`, `RLE-07`).

#### 2.2 Order types and diary entries by state

Which types a state offers, and how a diary entry is named and signed there, is
per-state data, not a court setting. It is held in `OrderType` (#3.9), seeded from
`data/seed/core/orders/order_types.toml` (#3.11) and keyed by the state code of the
case's establishment:

| State | Types | Diary entry is called | A normal order's entry is signed | Source |
| --- | --- | --- | --- | --- |
| Kerala | `NORMAL` | A-Diary text | in the day's A-Diary (`a-diary.md`) | `OTY-01`, `DEN-06` |
| Gujarat | `NORMAL`, `ROZNAMA` | Roznama | as its own document, by an order signer (#8.4) | `OTY-01`, `DEN-06`, `RZN-` |
| Punjab & Haryana | `NORMAL`, `ZIMNI` | Summary | never | `OTY-01`, `DEN-06`, `DEN-07` |

More types may be added per state (`OTY-04`) by adding rows.

The next hearing has no court setting any more: it is one value per order,
written from the order (#6.4) or the cause list (#10.5) by a next hearing
setter, and a change in one shows in the other (`PLC-04`). Whether the cause
list shows the column is each person's choice (`CLS-04`).

#### 2.3 Boundary: what decides, what enforces

| Concern | Decided by | Enforced by | Never |
| --- | --- | --- | --- |
| Who may type, fill, set the next hearing, sign | court roles in the courtroom | `permissions.py`, server-side | a staff title (`RLE-08`); hiding a control |
| Which order items exist, their fields, categories, suggested purposes, combination restrictions, trigger phase | the catalogue (`order-template-catalogue.md`) | `services.items` | code branches per item |
| Whether an item is available to this case now | the owning handler's `unavailable_reason` (#6.1) | `services.items` | the screen alone |
| Whether a date can be held, confirmed or is full | [`0023`](0023-hearings.md) | `apps.hearings.services.listing` | this module |
| What an item does once triggered | the handler of the owning module | `services.triggering` | the order text |
| What a stage-moving item means for the case | the [`0011`](0011-case-workflows.md) definition | `CaseWorkflowService.dispatch` | this module writing a stage |
| Where the next hearing is entered | the next hearing setter, in the order or on the cause list (`PLC-04`) | `services.next_hearing`, one value per order | a court setting; two values |
| Which types an order may have, and what each changes | `OrderType` for the state (#2.2) | `services.drafting` | the type changing workflows (`OTY-02`) |
| Whether text and data agree | the people who type and fill them (`TXT-06`) | nothing | a check, a warning or a block |

Some things nothing can change:

* Nothing is triggered until the order is signed **and** its order data is complete (`CMP-04`).
* A signed order's text, type, number, date and PDF never change (`PUB-06`). A triggered order changes in nothing but its diary entry: through the A-Diary in Kerala (`ADY-09`), or until its Roznama is signed in Gujarat (`RZN-04`).
* A diary entry never triggers a workflow, and signing a Roznama triggers nothing (`DEN-04`, `RZN-03`).
* Nothing writes into the order text but an order drafter (`TXT-05`); bulk text (#10.4) is an order drafter's action.
* Every workflow of an order runs at most once.

### 3. Data model

```mermaid
classDiagram
    class Order {
        +case FK cases.Case
        +court FK organizations.Organization
        +hearing FK hearings.Hearing
        +order_type FK
        +title
        +title_overridden
        +text
        +text_version
        +data_version
        +status
        +data_complete
        +next_hearing_state
        +next_hearing_date
        +next_hearing_purpose
        +moves_hearing_id
        +diary_same_as_text
        +diary_text
        +number
        +order_date
        +signing_file_id
        +signed_file_id
        +signed_by
        +signed_at
        +triggered_at
    }
    class OrderItem {
        +order FK
        +item_type FK
        +position
        +target_type
        +target_id
        +values
        +added_by_source
        +confirmed
    }
    class OrderType {
        +state_code
        +code
        +label
        +allows_linked_documents
        +separate_diary_entry
        +number_series
        +pdf_heading
        +preselect_from
    }
    class OrderRoznama {
        +order FK
        +status
        +number
        +signing_file_id
        +signed_file_id
        +signed_by
        +signed_at
    }
    class OrderItemType {
        +code
        +label
        +category
        +availability
        +target_type
        +field_schema
        +has_workflow
        +trigger_phase
        +stage_event
        +closes_case
        +suggested_for_purposes
    }
    class OrderItemCombinationRule {
        +kind
        +item_types
        +message
    }
    class OrderLinkedDocument {
        +order FK
        +document_id
    }
    class TextTemplate {
        +owner FK
        +name
        +body
        +case_type
        +screens
    }
    class OrderWorkflowRun {
        +order FK
        +order_item FK
        +step
        +sequence
        +status
        +attempts
        +result
        +error_code
    }
    Order --> OrderType
    Order "1" --> "0..1" OrderRoznama
    Order "1" --> "*" OrderItem
    OrderItem --> OrderItemType
    OrderItemCombinationRule "*" --> "*" OrderItemType
    Order "1" --> "*" OrderLinkedDocument
    Order "1" --> "*" OrderWorkflowRun
    OrderWorkflowRun --> OrderItem : optional
```

All models inherit `apps.core.models.BaseModel`. `Order`, `OrderItem`,
`OrderRoznama`, `TextTemplate` and the catalogue models also inherit
`BaseAuditableModel`.
Every bounded enum is a `TextChoices` in `apps/orders/enums.py`.

#### 3.1 `Order`

| Field | Type | Notes |
| --- | --- | --- |
| `case` | `FK("cases.Case", on_delete=PROTECT, related_name="orders")` | `ORD-01` |
| `court` | `FK("organizations.Organization", on_delete=PROTECT, related_name="orders")` | the case's courtroom at creation; roles are read here |
| `hearing` | `FK("hearings.Hearing", null=True, on_delete=PROTECT, related_name="+")` | the hearing it was drafted in; `NULL` outside a hearing (`ORD-05`–`ORD-07`) |
| `order_type` | `FK(OrderType, on_delete=PROTECT)` | preselected at creation, changeable until signed (#5.8, `OTY-03`, `OTY-05`) |
| `title` | `CharField(255)` | the default title until edited (#5.5, `TIT-07`) |
| `title_overridden` | `BooleanField(default=False)` | set when someone edits the title; the default no longer follows the items (`TIT-07`) |
| `text` | `TextField(blank=True)` | sanitised HTML (#5.3) |
| `text_version` | `PositiveIntegerField(default=0)` | concurrency token for text writes (#5.4) |
| `data_version` | `PositiveIntegerField(default=0)` | concurrency token for order data writes |
| `status` | `CharField(16, choices=OrderStatus)` | `DRAFT`, `SENT_FOR_SIGNING`, `SIGNED`, `TRIGGERED`, `DISCARDED` (#4) |
| `data_complete` | `BooleanField(default=False)` | `CMP-01` |
| `data_completed_by` / `data_completed_at` | `FK(User, null=True)` / `DateTimeField(null=True)` | |
| `next_hearing_state` | `CharField(16, choices=NextHearingState)` | `UNSET`, `LISTED`, `NOT_LISTED_AGAIN` (`NXT-01`) |
| `next_hearing_date` | `DateField(null=True)` | with `LISTED` |
| `next_hearing_purpose` | `CharField(50, blank=True)` | a `HearingPurpose.code`, with `LISTED` |
| `moves_hearing_id` | `UUIDField(null=True)` | outside a hearing: the hearing the date was moved from (`ORD-08`) |
| `next_hearing_entered_from` | `CharField(16, blank=True)` | `ORDER` or `CAUSE_LIST`: where it was last written (`PLC-04`) |
| `next_hearing_entered_by` / `_at` | | who set it, for the audit |
| `diary_same_as_text` | `BooleanField(default=True)` | *The [diary entry] and order text are the same* (`PUB-04`); read as true for a type without a separate entry, the stored choice kept for a change back (`DEN-03`) |
| `diary_text` | `TextField(blank=True)` | used when the option is off; sanitised as the order text |
| `sent_for_signing_by` / `_at` | | latest send |
| `number` | `CharField(128, blank=True)` | allotted at the first signing attempt and kept, from the type's series — an order number, or a Roznama number for a Roznama-type order (#8.3, `RZT-04`); unique when non-empty |
| `order_date` | `DateField(null=True)` | the business date it was signed (`PUB-01`) |
| `signing_file_id` | `CharField(64, blank=True)` | `apps.files` id of the PDF prepared for the current signing (#8.1) |
| `signed_file_id` | `CharField(64, blank=True)` | the signed PDF |
| `signing_method` | `CharField(16, blank=True)` | `AADHAAR_ESIGN`, `DSC` (`SGN-05`) |
| `signed_by` / `signed_at` | `FK(User, null=True)` / `DateTimeField(null=True)` | |
| `signer_designation` | `CharField(128, blank=True)` | printed under the signature (`RLE-08`) |
| `triggered_at` | `DateTimeField(null=True)` | `CMP-04` |
| `discarded_by` / `discarded_at` | | `DFT-06` |

Constraints:

| Name | Constraint | Why |
| --- | --- | --- |
| `orders_one_per_hearing` | `UniqueConstraint(hearing, condition=Q(hearing__isnull=False) & ~Q(status=DISCARDED))` | one draft order per hearing (`DFT-01`) |
| `orders_number_unique` | `UniqueConstraint(number, condition=~Q(number=""))` | |
| `orders_signed_has_file` | `CheckConstraint`: `status NOT IN (SIGNED, TRIGGERED) OR signed_file_id != ''` | |
| `orders_triggered_is_complete` | `CheckConstraint`: `status != TRIGGERED OR data_complete` | `CMP-04` |
| `orders_next_hearing_shape` | `CheckConstraint`: `LISTED` ⇔ date and purpose set | `NXT-02` |

A Roznama-type order with linked documents is refused in the service, not by a
constraint, because the links are another table (#5.6, `OTY-06`).

Indexes: `(court, status)`, `(case, -created_at)`, `(court, data_complete, status)`.

`Meta.ordering = ("-created_at",)`.

#### 3.2 `OrderItem`

| Field | Type | Notes |
| --- | --- | --- |
| `order` | `FK(Order, on_delete=CASCADE, related_name="items")` | |
| `item_type` | `FK(OrderItemType, on_delete=PROTECT)` | |
| `position` | `PositiveSmallIntegerField` | the sequence it was added in, 1, 2, 3 (`ITM-08`); gaps are closed on removal |
| `target_type` | `CharField(16, blank=True)` | `APPLICATION` for contextual items (`ITM-04`) |
| `target_id` | `UUIDField(null=True)` | the application |
| `values` | `JSONField(default=dict)` | the fields' values, keyed by the catalogue's field keys (`VAR-07`) |
| `added_by_source` | `CharField(16, choices=ItemSource)` | `PERSON`, `PRESET` (added in advance, `ORD-10a`), `BULK` (`ITM-10`), `SYSTEM` (`ORD-08`), `READER` (a later reading layer, `ITM-12`) |
| `confirmed` | `BooleanField(default=True)` | false while an item or field added by `READER` awaits a person; the order data cannot be marked complete while any item is unconfirmed (`ITM-12`) |
| `unconfirmed_fields` | `JSONField(default=list)` | keys of fields the reading layer filled and nobody has confirmed |

`UniqueConstraint(order, position)`.

#### 3.3 `OrderItemType` — the catalogue

Seeded from `order-template-catalogue.md` by `data/seed/core/orders/` (#3.11);
edited in admin; retired with `is_active = False`, never deleted.

| Field | Type | Notes |
| --- | --- | --- |
| `code` | `CharField(50, unique=True)` | upper snake case, e.g. `ISSUE_OF_SUMMONS` |
| `label` | `CharField(128)` | "Issue of summons" |
| `category` | `CharField(32, choices=ItemCategory, blank=True)` | `FILINGS`, `DISPOSAL`, `CASE_MANAGEMENT`, `PROCESS`, `MISCELLANEOUS`; empty for contextual items |
| `availability` | `CharField(16, choices=Availability)` | `DROPDOWN`, `CONTEXTUAL`, `BOTH` (withdrawal) |
| `target_type` | `CharField(16, blank=True)` | `APPLICATION` for contextual items |
| `field_schema` | `JSONField` | the item's fields (#6.3) |
| `has_workflow` | `BooleanField` | needs a handler (#1.2) |
| `trigger_phase` | `CharField(8, choices=TriggerPhase)` | `FIRST`, `NORMAL`, `LAST` — the catalogue's *Workflow trigger order* |
| `stage_event` | `CharField(64, blank=True)` | the [`0011`](0011-case-workflows.md) event dispatched when triggered (#9.4) |
| `closes_case` | `CharField(32, blank=True)` | the [`0023`](0023-hearings.md) `CancellationReason` passed to `cancel_open_hearings`, empty if the item does not take the case off the list; any other value is refused in admin (`clean`) |
| `outcome` | `CharField(16, blank=True)` | the case outcome it records, e.g. `DISMISSED` |
| `suggested_for_purposes` | `ManyToManyField("hearings.HearingPurpose", blank=True)` | *Suggested* (`ITM-02`) |
| `sequence` | `PositiveSmallIntegerField` | display order within its category |
| `states` | `JSONField(default=list)` | the catalogue's *States* (rev 25): the state codes (`tenant.state_code`) whose deployment offers the item; empty, every state. An item the state does not offer is left out of the catalogue (#6.1) and refused when added (`409 E14008`, `NOT_IN_STATE`) |

The seed (`data/seed/core/orders/order_item_types.toml`), from the catalogue:

| `code` | Category | Availability | Phase | `stage_event` | `closes_case` |
| --- | --- | --- | --- | --- | --- |
| `MANDATORY_SUBMISSIONS` | Filings | dropdown | normal | | |
| `REFERRAL_TO_ADR` | Disposal | dropdown | last | `MEDIATION_ORDERED` | *(question 6)* |
| `SCHEDULING_OF_HEARING_DATE` | Case management | dropdown | first | | |
| `RESCHEDULING_OF_HEARING_DATE` | Case management | dropdown | first | | |
| `CASE_TRANSFER` | Case management | dropdown | last | `CASE_DISPOSED` | `CASE_TRANSFERRED` |
| `CASE_SETTLEMENT` | Disposal | dropdown | last | `CASE_DISPOSED` | `CASE_DISPOSED` |
| `ISSUE_OF_SUMMONS` · `ISSUE_OF_WARRANTS` · `ISSUE_OF_NOTICE` · `ISSUE_OF_PROCLAMATION` · `ISSUE_OF_ATTACHMENT` · `ISSUE_OF_MISCELLANEOUS_PROCESS` | Process | dropdown | normal | | |
| `WITHDRAWAL_OF_CASE` | Disposal | both | last | `CASE_DISPOSED` | `CASE_DISPOSED` |
| `COGNIZANCE` | Case management | dropdown | normal | `COGNIZANCE_TAKEN` | |
| `JUDGEMENT` | Disposal | dropdown | last | `JUDGEMENT_PASSED` | `CASE_DISPOSED` |
| `DISMISS_CASE` | Case management | dropdown | last | `CASE_DISPOSED` | `CASE_DISPOSED` |
| `BAIL` | Filings | dropdown | normal | | |
| `COST` · `WITNESS_BATTA` | Miscellaneous | dropdown | normal | | |
| `MOVE_TO_LONG_PENDING_REGISTER` *(Kerala only)* | Case management | dropdown | last | `MOVED_TO_LPR` | `LONG_PENDING_REGISTER` |
| `MOVE_OUT_OF_LONG_PENDING_REGISTER` *(Kerala only)* | Case management | dropdown | normal | `MOVED_OUT_OF_LPR` | |
| `ABATE_CASE` | Disposal | dropdown | last | `CASE_DISPOSED` | `CASE_DISPOSED` |
| `APPLICATION_ACTION` | — | contextual | normal | | |

*Application action* is catalogue #27 (rev 22): the one item through which an
order acts on an application, whatever its type and outcome. It replaces
*Accept application* (#5), *Reject application* (#6), *Acceptance of bail* (#13)
and *Dismiss application* (#26), which are withdrawn and not seeded. Its fields
are `ALC-38`'s questions ([`0033`](0033-applications.md) #8.2): `onboard`,
`decides`, `outcome`, `cis_outcome`, `bring_back_on`, `respond`, `respond_by`, each
`mandatory: false` and asked as the applications handler's `asked` says. A
database seeded with the four withdrawn items keeps them until they are set
`is_active = False` in admin (`orders.W002`); a database seeded before the
questions were added needs them added to the item's `field_schema` in admin. The
*Long pending register* items carry `states = ["KL"]`.

`suggested_for_purposes` is seeded from the catalogue's *Hearing purpose → actions*
table. The section workflows (⚙) are not order items and are not seeded.

The catalogue is one per deployment in this version (question 8).

#### 3.4 `OrderItemCombinationRule`

One row per restriction in the catalogue's *Combination restrictions* (`ITM-07`).

| Field | Type | Notes |
| --- | --- | --- |
| `code` | `CharField(50, unique=True)` | upper snake case; the natural key the seed command matches by (#3.11) |
| `kind` | `CharField(16, choices=RuleKind)` | `EXCLUSIVE` — at most one item from the set per order; `NO_REPEAT` — no item of the set twice; `ONE_PER_TARGET` — at most one item from the set per application |
| `item_types` | `ManyToManyField(OrderItemType)` | |
| `message` | `CharField(255)` | with `{adding}` and `{existing}` placeholders |

Seeded (`data/seed/core/orders/combination_rules.toml`): rule 1 (`EXCLUSIVE`, the case-closing items), rule 2 (`EXCLUSIVE` and
`NO_REPEAT`, Cognizance and Dismiss case), rule 3 (`EXCLUSIVE`, Scheduling and
Rescheduling), rule 4 (`ONE_PER_TARGET`, Application action: one per application).
Rule 5 (no restriction) needs no row.

#### 3.5 `OrderLinkedDocument`

`order` (`FK`, `CASCADE`), `document_id` (`UUIDField`, a case document of the
order's case). `UniqueConstraint(order, document_id)`. `ORD-17`. Only on an
order whose type allows links (`OTY-06`).

#### 3.6 `TextTemplate`

A template is a piece of saved text with a name, owned by the user who created
it, inserted where they type (`templates.md`, `SHC-01`). On the order text it
has no variables and is inserted with a typing shortcut: a key followed by its
name (`TMP-15`, `TMP-17`).

| Field | Type | Notes |
| --- | --- | --- |
| `owner` | `FK(User, on_delete=CASCADE, related_name="text_templates")` | the person who created it; only they see, use and maintain it, on any device (`TMP-13`) |
| `name` | `CharField(64)` | `^[a-z0-9][a-z0-9-]*$`; what the template is called up by (`TMP-01`) |
| `body` | `TextField` | formatted text (`TMP-02`): sanitised HTML, same allow-list and size limit as order text (`400 E14027`, `400 E14020`, `field = body`) |
| `case_type` | `CharField(32, blank=True)` | one case type, or empty for every case type (`TMP-09`); offered only in a case of that type (`TMP-12`) |
| `screens` | `ArrayField(CharField(32))` | the screens it is offered on: the one it was created on, `ORDER_TEXT` here; set by the server, never chosen by the user (`TMP-14`) |

`UniqueConstraint(owner, Lower("name"))`. Templates have no workflow and no
order data (`SHC-04`). Which key calls one up is the editor's (`TMP-15`). The
order drafter adds, edits and deletes their templates from a *Templates* dialog
(`SHC-05`, #11.2). `owner`, `case_type` and `screens` together are the
template's scope (`TMP-03`).

`templates.md` makes this one feature for the order text and the Additional
details of e-filing and bulk filing (`TMP-17`–`TMP-19`). The model carries
nothing order-specific, so those screens can use it with their own `screens`
value. It lives in this module only until they do: they cannot import
`apps.orders`, so it moves to a module of its own first (*Implementation
notes*).

#### 3.7 `OrderWorkflowRun`

One row per step of an order's triggering (#9), created in the trigger
transaction. Append-only except for status, attempts and result.

| Field | Type | Notes |
| --- | --- | --- |
| `order` | `FK(Order, on_delete=PROTECT, related_name="runs")` | |
| `order_item` | `FK(OrderItem, null=True, on_delete=PROTECT)` | empty for the hearing and stage steps |
| `step` | `CharField(16, choices=RunStep)` | `HEARING`, `ITEM`, `STAGE` |
| `sequence` | `PositiveSmallIntegerField` | execution order (#9.2) |
| `status` | `CharField(16, choices=RunStatus)` | `PENDING`, `RUNNING`, `DONE`, `FAILED`, `BLOCKED` |
| `attempts` | `PositiveSmallIntegerField(default=0)` | |
| `result` | `JSONField(default=dict)` | the handler's `payload` |
| `error_code` | `CharField(64, blank=True)` | |

`UniqueConstraint(order, sequence)`.

#### 3.8 `OrderNumberCounter`

`court`, `series` (`ORDER`, `ROZNAMA`), `year`, `last_value`;
`UniqueConstraint(court, series, year)`. Incremented under
`select_for_update()` (#8.3).

#### 3.9 `OrderType`

Seeded by `data/seed/core/orders/order_types.toml` (#2.2, #3.11); edited in admin;
retired with `is_active = False`.

| Field | Type | Notes |
| --- | --- | --- |
| `state_code` | `CharField(8)` | e.g. `KL`, `GJ`, `PH` |
| `code` | `CharField(16)` | `NORMAL`, `ROZNAMA`, `ZIMNI` |
| `label` | `CharField(64)` | shown on the screen and in lists |
| `allows_linked_documents` | `BooleanField` | false for Roznama (`OTY-06`) |
| `separate_diary_entry` | `BooleanField` | false for Roznama: the diary entry is always the order text (`DEN-03`) |
| `diary_entry_label` | `CharField(32)` | *A-Diary text*, *Roznama*, *Summary* (`PUB-04`) |
| `signs_diary_entry` | `BooleanField` | true for Gujarat's Normal: its Roznama is signed separately (`DEN-06`, `RZN-01`) |
| `number_series` | `CharField(16)` | `ORDER`, or `ROZNAMA` (`RZT-04`) |
| `pdf_heading` | `CharField(32)` | *Order* or *Roznama* (`RZT-05`) |
| `default_title` | `CharField(64)` | *Order*, *Roznama*, *Zimni* — the title with no items (`TIT-07`) |
| `preselect_from` | `ArrayField(CharField(16))` | where the order is preselected to this type: `HEARING`, `APPLICATION_ONBOARDING` (`OTY-03`) |

`UniqueConstraint(state_code, code)`. Each state has exactly one `NORMAL`; every order whose type is not chosen falls back to it, so admin refuses to retire it, change its `code` or move it to another state (`OrderType.clean`).

#### 3.10 `OrderRoznama`

Gujarat only: the Roznama of a **normal** order, a separate signed document
(`RZN-01`–`RZN-06`). Created when its order is triggered, for an order whose
type has `signs_diary_entry`.

| Field | Type | Notes |
| --- | --- | --- |
| `order` | `OneToOneField(Order, on_delete=PROTECT, related_name="roznama")` | |
| `status` | `CharField(16, choices=RoznamaStatus)` | `AWAITING_SIGNATURE`, `SIGNED` |
| `number` | `CharField(128, blank=True)` | an internal number from the `ROZNAMA` series, no legal significance (`RZN-05`) |
| `signing_file_id` / `signed_file_id` | `CharField(64, blank=True)` | as on `Order` (#8.1) |
| `signing_method` | `CharField(16, blank=True)` | |
| `signed_by` / `signed_at` | `FK(User, null=True)` / `DateTimeField(null=True)` | |

Its text is the order's diary entry (#6.6); it has no text of its own.

#### 3.11 Seed data

Reference data is loaded by `manage.py seed`, never by a data migration
(`AGENTS.md`, spec [`0036`](0036-migrations-cleanup.md)). Migrations in
`apps/orders/migrations/` create tables only. The files live beside the other
core reference data and load with `manage.py seed data/seed/core/`:

```text
data/seed/core/
└── orders/
    ├── order_types.toml              # OrderType: Kerala, Gujarat, Punjab & Haryana (#2.2)
    ├── order_item_types.toml         # OrderItemType: the catalogue (#3.3)
    └── combination_rules.toml        # OrderItemCombinationRule: rules 1-4 (#3.4)
```

Each model is registered in `apps/core/seeding/specs.py` (`SeedSpec`):

| Model | Natural key | Load order | By code |
| --- | --- | --- | --- |
| `orders.OrderType` | `(state_code, code)` | 30 | |
| `orders.OrderItemType` | `code` | 40 (after `hearings.HearingPurpose`, 30) | `suggested_for_purposes` → `HearingPurpose.code` |
| `orders.OrderItemCombinationRule` | `code` | 50 (after item types) | `item_types` → `OrderItemType.code` |

* Seeding is insert-only: a row that exists is left exactly as it is. A deployment that already has the catalogue changes a field, a message or a suggested purpose in admin; re-seeding never overwrites it.
* `field_schema` is a TOML table (`[rows.field_schema]` / inline); no JSON text is needed. `preselect_from` is a list of strings.
* Court roles are not seeded here: they are per environment ([`0029`](0029-court-roles.md) #11). Each state's folder (`data/seed/<state>/court_roles.toml`, `court_role_actions.toml`) seeds its staff titles holding the actions of their PRD roles of #2.1.
* A new item, type or rule is a new TOML row plus, for an item with a workflow, a handler. A test loads the directory with `--strict` and checks every seeded item with `has_workflow` has a handler, so a catalogue row cannot ship without one.
* The session test database seeds `core/orders` with the other core folders (`src/conftest.py`).

### 4. Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> DRAFT: create
    DRAFT --> SENT_FOR_SIGNING: send for signing
    SENT_FOR_SIGNING --> DRAFT: move back to draft
    DRAFT --> DISCARDED: discard
    SENT_FOR_SIGNING --> SIGNED: sign [order data not complete]
    SENT_FOR_SIGNING --> TRIGGERED: sign [order data complete]
    SIGNED --> TRIGGERED: mark order data complete
    TRIGGERED --> [*]
    DISCARDED --> [*]
```

`data_complete` moves independently while the order is not triggered:

```text
not complete ── mark complete ──> complete ── reopen (before signing) ──> not complete
complete ── text edited, or sent for signing again ──> not complete      (SND-06, SND-08)
```

| Action | From → To | Role | Where |
| --- | --- | --- | --- |
| create | — → `DRAFT` | order drafter | #5.1, #5.2 |
| edit text | `DRAFT` | order drafter | #5.4 |
| change type | `DRAFT`, `SENT_FOR_SIGNING` | order drafter | #5.8 (`OTY-05`) |
| edit order data | `DRAFT`, `SENT_FOR_SIGNING`, `SIGNED`, while `data_complete` is false | order data filler | #6 (`CMP-06`) |
| set next hearing | `DRAFT` only | next hearing setter | #6.4 |
| mark complete | any but `TRIGGERED`, `DISCARDED` | order data filler | #6.7 |
| reopen | `DRAFT`, `SENT_FOR_SIGNING` | order data filler | #6.7 (`CMP-05`) |
| send for signing | `DRAFT` → `SENT_FOR_SIGNING` | order drafter | #7.1 |
| move back to draft | `SENT_FOR_SIGNING` → `DRAFT` | order drafter | #7.2 |
| discard | `DRAFT` → `DISCARDED` | order drafter | #5.7 |
| sign | `SENT_FOR_SIGNING` → `SIGNED` or `TRIGGERED` | order signer | #8 |
| trigger | → `TRIGGERED` | system, on sign or mark complete | #9 |
| edit diary entry | until triggered; after, only through the A-Diary (Kerala) or until the Roznama is signed (Gujarat) | order data filler; also order signer for a Roznama | #6.6 |
| sign Roznama | Gujarat, normal order, `TRIGGERED`, Roznama `AWAITING_SIGNATURE` → `SIGNED` | order signer | #8.4 |

The Pending orders **stage** is read from these facts, never stored (`PND-02`):

| Stage | When |
| --- | --- |
| Drafting | `status = DRAFT` |
| Awaiting signature | `status = SENT_FOR_SIGNING` |
| Order data to fill | `status IN (SENT_FOR_SIGNING, SIGNED)` and not `data_complete` |
| Triggered | `status = TRIGGERED` |

An order sent for signing with incomplete data is in two stages at once
(`PND-02`). In Gujarat, a triggered normal order whose Roznama is
`AWAITING_SIGNATURE` is also listed under *Awaiting signature*, as a Roznama
(`PND-01`, `RZN-02`).

Rules:

* Every action runs in `transaction.atomic()` under `select_for_update()` on the order. Anything not in the table is `409 E14001` with `allowed_actions`.
* The next hearing is frozen once sent for signing: it was a condition of sending (`SND-03`). Changing it needs a move back to draft.
* `TRIGGERED` and `DISCARDED` are terminal. Rows are never deleted.
* This lifecycle is not a [`0011`](0011-case-workflows.md) workflow: a case has many orders, and this state machine is small and fixed (as [`0023`](0023-hearings.md) #3).

### 5. Drafting

#### 5.1 In a hearing

```json
POST /api/v1/orders/
{ "hearing_id": "6f1c…" }
```

* The hearing must have been started — `started_at` set (`HRG-09`); otherwise `409 E14004`.
* If the hearing already has a live order, it is returned with `200`, so everyone opening the listing works one draft (`DFT-01`). Otherwise `201`.
* `case` and `court` come from the hearing. `listing.attach_order(hearing, order)` records it on the hearing ([`0023`](0023-hearings.md) #7).
* The type is preselected as the state's type with `HEARING` in `preselect_from` — Roznama in Gujarat, Zimni in Punjab & Haryana — else Normal (`OTY-03`, #5.8).
* Opens *Draft order* (#12.1).

#### 5.2 Outside a hearing

```json
POST /api/v1/orders/
{
  "case_id": "a91e…",
  "preset": { "kind": "COGNIZANCE", "action": "TAKE_COGNIZANCE" }
}
```

* The case must be registered and have a courtroom (`409 E14003`).
* Each call creates a new draft (`DFT-03`, `ORD-10`).
* `preset` is optional. It loads order items **in advance**, as `PRESET`, removable like any other (`ORD-06`, `ORD-10a`). It is not stored: *opened from* is not an attribute of the order.
* The type is Normal, except for `preset.kind = APPLICATION` with `"onboarding": true` — the order opened while taking an application on file (`ALC-07`, `ALC-08`) — which preselects the state's type with `APPLICATION_ONBOARDING` (`OTY-03`). An `order_type` in the body overrides the preselection.

| `preset.kind` | `action` | Items added in advance |
| --- | --- | --- |
| `COGNIZANCE` | `TAKE_COGNIZANCE` | *Application action* on the delay condonation application (`delay_application_id`), only when delay applies · *Cognizance* · *Issue of summons* (cognizance cheat sheet §6) |
| `COGNIZANCE` | `ISSUE_NOTICE` | *Issue of notice* |
| `COGNIZANCE` | `DISMISS_CASE` | *Dismiss case* |
| `APPLICATION` | — (an `action` is refused, `400 E14011`) | *Application action*, with `target_id = application_id` ([`0033`](0033-applications.md) #8.1, `ALC-32`); its outcome is a question on the item, not a preset |

The cheat sheet's *Scheduling of hearing* item is not added as an item: outside
a hearing the next hearing is set on the order and the item follows from it
(#6.4).

#### 5.3 Text and rendering

* `text` is HTML restricted to an allow-list: `p`, `br`, `strong`, `em`, `u`, `ol` (with `type="a"` for lettered), `ul`, `li`, `table`, `thead`, `tbody`, `tr`, `th`, `td` (`colspan`, `rowspan`). Everything else is stripped on save by a server-side sanitiser (`nh3`), never trusted from the client (`TXT-02`).
* What a browser's editor writes for the same things is rewritten before sanitising, not stripped, so what was typed is what is signed (`ORD-13`): `b` and `i` (from `execCommand`) become `strong` and `em`, and each `div` (Chromium and WebKit start each new line with one) becomes a `p`. A `div` holding a paragraph, list or table is unwrapped, its loose lines becoming paragraphs between those blocks.
* Paragraphs inside a list item or a table cell (`<li><p>…</p><p>…</p></li>`, as editors write them) are kept: each starts a new line of the item or cell in the PDF, so their words never run together (`ORD-13`).
* A header cell (`th`) prints bold in the PDF, as the page shows it (`ORD-13`).
* At most config `orders.text_max_bytes` (`400 E14020`, `field = text`).
* Tables hold at most 10,000 cells in all, each row counted as wide as its table's widest row, as the PDF draws it (`400 E14027`, `field = text`): a few bytes of ragged rows would otherwise cost the signing worker millions of PDF cells.
* What is accepted can be signed (`400 E14027`, `field = text`): a table has at most 20 columns, which the PDF gives equal shares of the page; a paragraph, a list item or a table row (its cells together) prints as at most about 500 lines, its breaks and its text wrapped to its width, as the PDF lays each out whole in time that grows with the square of its lines; and elements nest at most 20 deep, past which the HTML parser would silently drop text the page shows. A table row taller than a page breaks across pages.
* `rendering.render_page(order)` builds the page from the record — court heading, case header, attendance lines (from [`0023`](0023-hearings.md), people not required left out, empty lines left out, `ATT-03`), the text, the next hearing line, and the signature block — as HTML. The same HTML is the data of the `apps.pdf` template `court-order`. The detail endpoint returns it as `rendered_html`, so the page and the signed PDF never disagree (`ORD-13`). Heading and signature block are never typed.

#### 5.4 Saving and concurrency

```json
PATCH /api/v1/orders/{id}/text/
If-Match: "t-14"
{ "text": "<p>Heard. The accused is present …</p>" }
```

* Order drafter; `status = DRAFT`.
* `If-Match` carries `text_version`; a mismatch is `412 E14002` and the client reloads (`DFT-02`). Order data writes use `data_version` the same way, so the drafter and the filler working the same draft never block each other.
* A text change on an order whose `data_complete` is true sets it false (`SND-06`).
* Saves are idempotent: the same text is a no-op that does not bump the version, whatever `If-Match` it carries, so a save retried after its response was lost succeeds (`ORD-20`).

Concurrent editing of the same part is refused rather than merged; this is the
least effort that handles it (`DFT-02`). How two people editing at the same
moment is handled is left to the build team (`Q-12`); question 11 records the
choice this spec proposes.

**Live view.** Everyone with a draft open sees the others' changes as they are
typed — in a hearing, the magistrate watches the typist's text (`DFT-02`). The
client saves the text every few seconds while it is typed (`ORD-20`), and
`services.live` publishes each save:

```text
GET /api/v1/orders/{id}/changes/?since=<text_version>.<data_version>
```

returns `304` when nothing changed, else the current `text`, `rendered_html`,
versions and the order data that changed, with an `ETag` of the two versions.
Clients poll it every 2 seconds while the order is open, as [`0023`](0023-hearings.md)
#6.4 does for *Next case*. It also returns `editing`: the user who saved the
text most recently and when, so the screen can open read only for everyone
else while someone is typing (`Q-12`). Push is out of scope in this version.

* The client's versions come from `since`, or from `If-None-Match` carrying the last `ETag` (any of several listed). A client sending neither gets the whole body.
* The order data — `items`, with their problems, and `next_hearing` — is sent only when `data_version` differs from the client's. While a draft is typed only `text_version` moves, so the polls of everyone watching it never recheck the items.
* The response is built from what it shows, not from the order screen (#10.2): no case summary, documents, diary entry or actions, and the caller's court actions are not looked up. An item's `problems` can also change with the case (a party added), which moves no version: the poll shows them at the next data change, and the order screen (`GET /orders/{id}/`) always has them fresh. Its queries do not grow with the items: the case's people and the hearing purposes are read once for all of them (`apps/orders/facts.py`).
* `GET /changes/` and `PATCH /text/` are throttled per user (`ORDERS_CHANGES_THROTTLE_RATE`, `ORDERS_TEXT_THROTTLE_RATE`, default `120/min` each; `429 E00110`).

#### 5.5 Title

Until `title_overridden`, the title is recomputed on every item change and on
a type change (`TIT-07`):

| Order items | Default title |
| --- | --- |
| none | the type's `default_title`: *Order*, *Roznama*, *Zimni* |
| one | that item's label, e.g. *Issue of summons* |
| more than one | the first item's label, then *and other items*, e.g. *Issue of summons and other items* |

`PATCH /orders/{id}/title/` sets it and `title_overridden = true`; from then on
it is never changed automatically (`TIT-07`). Editable until triggered
(`TIT-05`), by an order drafter or an order data filler.

#### 5.6 Linked documents

`POST /orders/{id}/documents/ {"document_id"}` and
`DELETE /orders/{id}/documents/{document_id}/`, order drafter, until signed. The
document must be in the case file (`400 E14021`) (`ORD-17`). An order whose type
does not allow links refuses them (`409 E14023`, `OTY-06`).

#### 5.7 Discard

`POST /orders/{id}/discard/`, order drafter, `DRAFT` only (`DFT-06`):
`status = DISCARDED`; held date released with `DRAFT_DISCARDED`
([`0023`](0023-hearings.md) #7.4); *Draft order* expired. Nothing is recorded on
the case. A hearing whose order was discarded may get a new one.

#### 5.8 Type

```json
PATCH /api/v1/orders/{id}/type/
{ "order_type": "ROZNAMA", "remove_linked_documents": true }
```

Order drafter, until the order is signed (`OTY-05`). The type must be one the
case's state offers (`400 E14024`, `field = order_type`). Kerala offers only
Normal, so no choice is shown there.

* Changing to a type that does not allow links, on an order that has some, needs `remove_linked_documents = true`; without it, `409 E14025` with the documents that would be removed, so the screen can warn (`OTY-07`). With it, the links are removed in the same transaction.
* Changing to a type without a separate diary entry makes the entry read as the order text but leaves `diary_same_as_text` and `diary_text` as chosen, so changing back restores the separate entry (`DEN-03`).
* An un-overridden title follows the new type (#5.5). The number series is read at signing, so nothing else changes (`OTY-02`).
* The heading on the page changes with the type, so the change bumps `text_version` (never `data_version`, so a filler's write is not refused): the next `/changes/` poll of everyone with the order open returns the new `rendered_html` (#5.4). The response carries the new version for the drafter's next text save.

The type does not change items, workflows, tasks or the lifecycle (`OTY-02`).

### 6. Order data

#### 6.1 The catalogue for this order

`GET /api/v1/order-items/?order={id}` returns every active item the state
offers (`OrderItemType.states`) with, for this order:

```json
{
  "code": "RESCHEDULING_OF_HEARING_DATE",
  "label": "Rescheduling of hearing date",
  "category": "CASE_MANAGEMENT",
  "suggested": false,
  "available": false,
  "unavailable_reason": { "code": "IN_HEARING", "message": "Set the next date under Next hearing." },
  "field_schema": { "...": "#6.3" }
}
```

* `suggested` — the item is associated with the hearing's purpose, the *Suggested* list (`ITM-02`). Outside a hearing, nothing is suggested from the purpose. A later reading layer will also mark items it finds in the text (`ITM-02`, `ENH-02`).
* `available` / `unavailable_reason` — from the handler (`ITM-03`), then from combination rules against the items already on the order (`ITM-07`). Unavailable items are listed, never hidden.

Availability reasons owned by built-in rules:

| Item | Unavailable when | Reason |
| --- | --- | --- |
| Scheduling of hearing date | in a hearing (`ORD-09`) | `IN_HEARING` |
| Rescheduling of hearing date | in a hearing, or the case has no scheduled hearing | `IN_HEARING`, `NO_HEARING_SCHEDULED` |
| Application action | the case has no application pending (catalogue #27, `APL-01`); with a target, the application is not open | `NO_PENDING_APPLICATION`, `APPLICATION_NOT_OPEN` (from the applications handler) |
| Cognizance | cognizance already taken | `COGNIZANCE_TAKEN` |
| Moving out of LPR | the case's workflow stage is not `long_pending_register` | `NOT_IN_LPR` |

#### 6.2 Adding, editing and removing items

```json
POST /api/v1/orders/{id}/items/
If-Match: "d-6"
{
  "item_type": "ISSUE_OF_WARRANTS",
  "values": {
    "recipients": [
      { "recipient_type": "ACCUSED", "recipient_id": "9c42…", "party_taking_steps": "COMPLAINANT",
        "channels": ["SMS", "RPAD"], "addresses": ["a1…"],
        "new_destinations": [], "police_station": null }
    ],
    "warrant_type": "BAILABLE", "bond_amount": "10000.00", "sureties": 2
  }
}
```

`services.items.add(order, item_type, target, values, source, actor)`, the only
way in, for a person, a preset, a bulk action or a later reading layer
(`ITM-12`). The reading layer may also fill fields of an existing item through
`services.items.update(…, source=READER)`:

1. Order data editable: not triggered, and `data_complete` false (`409 E14013`; reopen first, `ITM-09`).
2. Item active and available (`409 E14008`, with the reason; `field = item_type`).
3. Contextual items need a target the handler accepts (`400 E14010`, `field = target_id`, `ITM-04`).
4. Combination rules against the items on the order (`409 E14009` with the configured message).
5. Merge `handler.defaults()` under the given values (#6.3); validate shape (`400 E14011`, `field = values.<key>`, or `values.recipients[i].<key>` for a process item's recipient), and the handler's `validate(complete=False)`, whose own codes are kept (#11.6).
6. Append at the next `position`; recompute the title; bump `data_version`.

An item that asks for nothing is added with empty values (`ITM-05`). The same
item may be added more than once where no rule forbids it (`ITM-06`).

An item added by `READER` is stored with `confirmed = false`; fields it fills
are listed in `unconfirmed_fields`. `POST /orders/{id}/items/{item_id}/confirm/`
by an order data filler confirms the item and every field; a person's own edit
of a field confirms that field. Nothing in this version adds `READER` items;
the columns exist so the reading layer needs no migration (`ITM-12`, `ENH-02`).

`PATCH /orders/{id}/items/{item_id}/` replaces `values`; `DELETE` removes the
item and its future workflow (`ITM-09`). Removing an item never touches the
text.

#### 6.3 Fields and defaults

`field_schema` lists an item's fields, from the catalogue's *Variables by
order item*:

```json
{
  "fields": [
    { "key": "paying_party", "label": "Paying party", "input": "ENUM", "options": ["COMPLAINANT", "ACCUSED"], "mandatory": true },
    { "key": "amount", "label": "Amount", "input": "AMOUNT", "mandatory": true },
    { "key": "receiving_party", "label": "Receiving party", "input": "ENUM", "options": ["COMPLAINANT", "ACCUSED", "COURT"], "mandatory": true },
    { "key": "pay_by", "label": "Date by which it must be paid", "input": "DATE", "mandatory": true }
  ]
}
```

| `input` | Value | Source |
| --- | --- | --- |
| `TEXT`, `DATE`, `AMOUNT`, `ENUM` | string, ISO date, decimal string, option | typed |
| `BOOLEAN` | a JSON `true` or `false` — not a string or a number | typed, e.g. *Application action*'s *Onboard the application?* |
| `INTEGER` | a JSON whole number from 1 to 9999 — not a boolean, a decimal or a string | typed, e.g. a bailable warrant's number of sureties |
| `MASTER` | a master-data code (`master` names the list) | dropdown |
| `PARTY`, `PARTIES` | participant id(s), filtered by `party_types` | the case's people |
| `HEARING_PURPOSE` | a purpose code | [`0023`](0023-hearings.md) purposes |
| `RECORD` | — | read only, from the record or the target (`[Application Number]`, `[Original Hearing Date]`) |
| `PROCESS_RECIPIENTS` | a list, one entry per person, in the shape [`0028`](0028-warrant-and-summons.md) #5.1 takes (below) | owned by the processes handler (`PRC-03`, `PRC-05`, `PRC-07`, `AUT-`) |

Rules:

* Single-valued facts — court, cause title, case number, date, judge, complainant, accused, this hearing's date — are not fields; the renderer and the handlers read them from the record (`VAR-01`).
* Defaults come from the handler and are preselected, not silently stored: they are returned in the item and saved only with the item (`VAR-02`).
* A party is defaulted only where the case has exactly one candidate of that kind; an application only where the item was reached from it (`VAR-03`, `AUT-05`, `AUT-06`).
* `mandatory` fields are checked at *Mark complete*, not on save (`VAR-05`, `VAR-06`, `CMP-02`).
* `mandatory` is true or false. A field mandatory only on a condition — a bailable warrant's bond amount — is `mandatory: false`, and the condition is the handler's to check in `validate(complete=True)`; the processes handler does so with `E12020` ([`0028`](0028-warrant-and-summons.md) #5.2). The schema has no conditional rule, so the same missing value is never reported twice.
* A field asked only on a condition (`ALC-38`) carries `asked_when: {"field": <an earlier key>, "equals": <a value>}`, a hint for the screen to show it. The handler's `asked(ctx, values)` decides: a field it does not return is neither checked nor mandatory, and a value given for it is kept but ignored. `None` (the default) asks every field.
* A mandatory field the handler also reports on is reported once, with the handler's problem and code: this module's `REQUIRED` for that field is dropped. A warrant with no `warrant_type` is reported as the processes handler's `E12020` ([`0028`](0028-warrant-and-summons.md) #5.2), not also as `REQUIRED`; the field stays `mandatory: true`, so the screen still marks it. Until `apps.processes` registers, the placeholder leaves a missing warrant type to this module's check, which reports it as `REQUIRED` (`E14012`).

**Process items.** Every item of the Process category — *Issue of summons*,
*warrants*, *notice*, *proclamation*, *attachment* and *miscellaneous process* —
follows [`0028`](0028-warrant-and-summons.md) #5.1, the convention for process
items: one `PROCESS_RECIPIENTS` field keyed `recipients`, plus the item's other
fields. There is no flat `party_names` or `party_taking_steps` field: the person,
the party directed to take steps, the channels, the addresses and the police
station can differ per person, so they are given per recipient.

| Key in a `recipients` entry | Value | |
| --- | --- | --- |
| `recipient_type` | `ACCUSED`, `ACCUSED_PERSON_IN_CHARGE`, `WITNESS`, `COMPLAINANT` or `null` | the person's party type ([`0028`](0028-warrant-and-summons.md) #3.3); it sets the process's template (`TPL-01`). The handler's default gives it; whether the person may be named as that type is the processes handler's (`E12002`) |
| `recipient_id` | the participant's id | required; a person at most once in the list |
| `party_taking_steps` | `COMPLAINANT`, `ACCUSED` or `null` | `null` where the system works it out (`AUT-02`, `AUT-03`) |
| `channels` | channel codes | at least one, at completion (`PRC-03`, `PRC-04`) |
| `addresses` | address ids from the person's record | (`PRC-05`, `AUT-07`) |
| `new_destinations` | `{ "kind", "value" }`: a mobile, email or postal address added on the order screen | saved to the person's record by the processes handler (`PRC-05`) |
| `police_station` | a police-station code or `null` | for a police channel (`PRC-08`, `AUT-04`) |

This module checks the shape only. Whether the person may be named, and whether
the channels, destinations and police station hold, is the processes handler's
(`E12002`–`E12006`, `E12017`). Keys this module does not know are left to it.

The item's other fields reach the handler as given, at triggering, and are
copied onto each process it starts (`process.md` §3.1, `TPL-03`, `TPL-04`):

| Item | Field | `input` | `mandatory` | Notes |
| --- | --- | --- | --- | --- |
| *Issue of warrants* (catalogue #10) | `warrant_type` | `ENUM` `BAILABLE`, `NON_BAILABLE` | yes | sets the warrant's template (`TPL-01`) |
| | `bond_amount` | `AMOUNT` | no | a bailable warrant only, and then mandatory: the handler's rule |
| | `sureties` | `INTEGER` | no | a bailable warrant only, and then mandatory: the handler's rule |
| *Issue of notice* (catalogue #12) | `notice_type` | `ENUM` `DELAY_CONDONATION` | yes | the only notice type, and the handler's default; more may be added to the options later |
| *Issue of miscellaneous process* (catalogue #25) | `process_type_detail` | `MASTER` `process_types` | yes | the type of process |

A non-bailable warrant with a bond amount or sureties is refused too, as
[`0028`](0028-warrant-and-summons.md) #5.2 refuses it.

#### 6.4 The next hearing

```json
PUT /api/v1/orders/{id}/next-hearing/
{ "state": "LISTED", "date": "2026-11-03", "purpose": "EVIDENCE_OF_COMPLAINANT" }
```

```json
{ "state": "NOT_LISTED_AGAIN" }
```

Next hearing setter, `status = DRAFT`. There is one next-hearing value per
order: this endpoint and the cause list (#10.5) both call
`services.next_hearing.set()`, so a change in one place shows in the other
(`PLC-04`). Each write records `next_hearing_entered_from` (`ORDER`,
`CAUSE_LIST`), shown on the order, and is checked against `data_version`:

* **In a hearing** — `LISTED` calls `listing.hold(case, date, purpose, order, previous_hearing_id = order.hearing)`; a hold already on the order is changed in place ([`0023`](0023-hearings.md) #7.1, #7.2). Scheduling and Rescheduling items are not offered (`NXT-03`).
* **Outside a hearing** — the next hearing starts as the case's listed hearing (`selectors.next_hearing(case)`), read only (`ORD-08`). Until the order holds a date of its own, it follows that hearing: sending for signing, starting a signing and confirming one read it again, so another order having moved it is printed as moved, and its cancellation leaves the next hearing unsettled (`409 E14006`). Setting a different date or purpose holds it with `moves_hearing_id` set and adds a *Rescheduling of hearing date* item, `SYSTEM`, its original and new dates filled from the change. Where the case has no listed hearing, setting a date holds a new one and adds *Scheduling of hearing date*. Returning to the listed hearing releases the hold and removes the item.
* `NOT_LISTED_AGAIN` releases any hold (`DATE_REMOVED`) and records the decision (`NXT-01`).
* A date without a purpose, or a purpose without a date, is refused (`400 E14011`, `NXT-02`).
* [`0023`](0023-hearings.md) errors (`E10003`–`E10009`, `E10014`) pass through unchanged; its `warnings` (full day, adjournment limit) are returned in the response.

The hold is what the date picker counts (`NXT-11`); nothing is announced until
the order is triggered (`PUB-07`).

#### 6.5 Attendance

Marked on [`0023`](0023-hearings.md)'s `PUT /hearings/{id}/attendance/` by an
order data filler. This module reads `attendance_complete(hearing)` at *Send
for signing* (`ATT-04`), renders the lines on the page, and calls
`lock_attendance(hearing)` when the order is triggered.

#### 6.6 Diary entry

`PUT /orders/{id}/diary-entry/ {"same_as_text": false, "text": "…"}`, order
data filler, until triggered (`PUB-04`). With `same_as_text`, the entry is the
order text in full, with its attendance and next hearing lines, and is composed
on read by `selectors.diary_entry(order_id)`; it is never shortened (`PUB-04`,
`ADY-04`). The screen labels it with the type's `diary_entry_label`.

* On a type without a separate entry (Roznama), `same_as_text = false` is refused (`409 E14026`): the entry is always the order text (`DEN-03`, `RZT-02`).
* A diary entry is text only. It carries no order data and triggers nothing (`DEN-04`).
* The entry is checked and saved as the order text is (#5.3): its structure (`400 E14027`) and size (`400 E14020`), `field = text`. Its write is checked against `data_version` (`If-Match: "d-N"`, `412 E14002`) and bumps it, as every order-data write (#12.5).

After triggering, the entry changes only in two ways:

* **Kerala** — the A-Diary owns it. `services.diary.set_entry_text(order_id, text, actor)` is the one function it calls when an A-Diary editor changes the entry (`ADY-09`): it stores the text and turns `diary_same_as_text` off when the text now differs. The order text never changes. The A-Diary module checks its own role and the signed-day rule.
* **Gujarat** — while the order's Roznama is `AWAITING_SIGNATURE`, an order data filler or an order signer may edit it on the same endpoint (`RZN-04`, `CMP-05`); after the Roznama is signed, `409 E14014`. Editing it clears any signing started on the old text (#8.4).

In Punjab & Haryana the Summary is fixed once the order is triggered
(`409 E14014`).

`GET /api/v1/diary-entries/?court=&date=&state_type=&page=&page_size=` lists diary entries of
triggered orders together, newest first and a page at a time, whatever the order's type (`DEN-05`): case, hearing
date and purpose, entry text, next hearing, the order, its type, and, in
Gujarat, the Roznama's status and number. In Gujarat a list of Roznamas
therefore includes both Roznama-type orders and the Roznamas of normal orders.
The case history (`ORD-15`, `DEN-08`) reads the same selector, so every order
of every type shows its entry.

#### 6.7 Marking the order data complete

`POST /orders/{id}/data/complete/`, order data filler, any time before
triggering (`CMP-01`):

1. Every catalogue-mandatory field answered and every handler's `validate(complete=True)` clean; otherwise `409 E14012` with each problem's item, `field` and message (`CMP-02`). A handler's problem keeps its own module's code (#1.2, #11.6).
2. Where the order is already signed and holds a date, `listing.validate(order)` must pass (`409` with the [`0023`](0023-hearings.md) code).
3. `data_complete = true`; complete *Fill order data* if open.
4. Signed → trigger (#9).

`POST /orders/{id}/data/reopen/` sets it false until the order is signed
(`CMP-05`); after signing, `409 E14016`.

### 7. Sending for signing

#### 7.1 Send

`POST /orders/{id}/send-for-signing/`, order drafter, `DRAFT`:

1. Text not empty after sanitising (`400 E14005`, `SND-02`).
2. Next hearing settled — `LISTED` or `NOT_LISTED_AGAIN` (`409 E14006`); with `LISTED`, `listing.validate(order)` passes (`SND-03`).
3. In a hearing, `attendance_complete(hearing)` (`409 E14007`, `ATT-04`).
4. `status = SENT_FOR_SIGNING`; `sent_for_signing_*`.
5. Complete *Draft order*; open *Sign order*; open *Fill order data* unless `data_complete` (#12.1, `SND-07`). On a send after a move back, `data_complete` is first set false, keeping the values (`SND-08`).

The order data need not be filled (`SND-04`).

#### 7.2 Move back to draft

`POST /orders/{id}/move-to-draft/`, order drafter, `SENT_FOR_SIGNING` only;
after signing `409 E14016` (`SND-05`):

* `status = DRAFT`; `signing_file_id` cleared, so a signing begun on the old text can never be recorded (#8.1).
* Expire *Sign order* and *Fill order data*; open *Draft order* again — a new task, since a closed task does not reopen (`SND-08`, pending-task drafts §1).

### 8. Signing

#### 8.1 Aadhaar e-sign, one order

```json
POST /api/v1/orders/{id}/sign/
{ "method": "AADHAAR_ESIGN" }
```

Order signer, `SENT_FOR_SIGNING`:

1. `method` is enabled for the state (config `signing.methods`, `signing-methods.md` `SGM-05`); else `400 E14017`.
2. Where the order holds a date, `listing.validate(order)` passes.
3. Allot the number if none (#8.3), in a transaction of its own, so the counter's row lock is not held while the PDF renders; set the order date to the business date. A next hearing that is the case's listed hearing is read again (#6.4); with no listed hearing left, `409 E14006`.
4. Render the page with number, date, the type's `pdf_heading` (*Order* or *Roznama*, `RZT-05`) and the signer's name and designation; store it with `apps.files`; set `signing_file_id`. Text saved before a limit of #5.3 that it breaks may not render: `400 E14028`, `field = text`, and the number is kept.
5. Call the `apps.esign` initiation service in-process with `entity_type = ORDER`, `entity_id = order.id`, `file_id = signing_file_id` and the signature-block placement. Return its `esign_url`, `form_fields` and `transaction_id` unchanged ([`0015`](0015-cdac-esign.md) #6.1).

The order registers an `ORDER` authorizer with `apps.esign`
(`register_entity_authorizer`), so a direct call to `/esign/_esign/` for an
order is refused unless the user is allowed `orders.sign` in its courtroom and the
order is `SENT_FOR_SIGNING`. The authorizer also receives the `file_id` and
refuses any file but the one the order is about to sign — its `signing_file_id`
(the Roznama's, in #8.4). A retry of an earlier attempt passes only while that
file is still current: once `signing_file_id` is cleared, no signature on the
old file could be recorded, so the order is signed again.

When the browser returns, the client calls:

```json
POST /api/v1/orders/{id}/sign/confirm/
{ "transaction_id": "0f9d…" }
```

`services.signing.record_signature(order, transaction, actor)`, idempotent:

* The transaction is `SUCCESS`, for this order, by this user, and its source file is the order's current `signing_file_id`. A transaction from before a move back, or still pending, is `409 E14015`.
* Already recorded for this transaction → the order unchanged.
* `status = SIGNED`, `signed_file_id`, `signed_by`, `signed_at`, `signing_method`; complete *Sign order*; on commit send `order_signed`.
* `data_complete` → trigger (#9) in the same transaction.

A signing begun on one business date and confirmed on the next is refused and
signed again, so the order date on the page is the day it was signed. So is one
whose attendance, or whose listed hearing (#6.4), has changed since it began.

#### 8.2 Several orders at once

Bulk signing needs a DSC (`SGN-03`, `SGN-06`); batch e-sign does not apply to
orders. No spec yet provides DSC signing ([`0015`](0015-cdac-esign.md)
Non-goals). `record_signed_file` takes the signed file and the method and
nothing specific to e-sign, so a DSC module can call it per order. It does not
yet sign a Roznama — in Gujarat order and Roznama are signed in bulk together
(`RZN-02`) — nor allot the number and set the order date (#8.3): the DSC module
adds a step that prepares the file to sign, as `start_signing` does, and a
Roznama variant. The bulk endpoint is deferred until then (question 2).

#### 8.3 Number and date

* The number is allotted at the first signing attempt, from `OrderNumberCounter(court, series, year)` under `select_for_update()`, and kept by the order through retries and moves back. It is never reused.
* The series is the type's `number_series`: `ORDER` for Normal and Zimni, `ROZNAMA` for a Roznama-type order (`RZT-04`). A Gujarat Roznama of a normal order takes its internal number from the same `ROZNAMA` series (`RZN-05`).
* The format is formatted by `ORDERS_NUMBER_FORMATTER`, a dotted path in settings, per state and series. `case-numbers.md` does not define order or Roznama numbers yet (question 1); the defaults are `{court_code}/ORD/{seq}/{year}` and `{court_code}/RZN/{seq}/{year}`.
* A type changed before signing changes the series only if no number has been allotted yet; a number allotted on a signing attempt is cleared on a type change, since the type can only change before signing (`OTY-05`).
* A draft that was moved back after an attempt and then discarded leaves a gap. This is accepted.

#### 8.4 Gujarat: signing the Roznama of a normal order

When a normal order is triggered and its type has `signs_diary_entry`, an
`OrderRoznama` is created as `AWAITING_SIGNATURE` and a *Sign Roznama* task is
opened for the holders of `orders.sign` (`RZN-01`). Nothing about it is signed before then.

```json
POST /api/v1/orders/{id}/roznama/sign/          { "method": "AADHAAR_ESIGN" }
POST /api/v1/orders/{id}/roznama/sign/confirm/  { "transaction_id": "…" }
```

Order signer. The same steps as #8.1, on the Roznama:

1. Allot its internal number from the `ROZNAMA` series if none (`RZN-05`).
2. Render the diary entry in the order's format, headed *Roznama* (`RZN-06`); set the Roznama's `signing_file_id`; start e-sign with `entity_type = ORDER`, `entity_id = order.id` and the Roznama's file.
3. Confirm checks the transaction against the Roznama's current `signing_file_id`, then sets `status = SIGNED`, `signed_file_id`, `signed_by`, `signed_at`, and completes *Sign Roznama*.

Signing a Roznama triggers no workflow and changes nothing on the order
(`RZN-03`). An edit of the diary entry before it is signed clears
`signing_file_id`, so a signature on the old text cannot be recorded (#6.6).
A Roznama-type order has no `OrderRoznama`: it is signed once, as the order
(`RZT-03`).

### 9. Triggering

#### 9.1 When

An order is triggered the moment it is both signed and its order data is
complete — by the signature if the data was complete, or by *Mark complete* if
it was signed (`CMP-04`). `services.lifecycle._trigger(order)` runs inside that
transaction, under the order lock, so the two can never both trigger:

1. `status = TRIGGERED`, `triggered_at`; the title is fixed (`TIT-05`).
2. Expire any open order task.
3. In a hearing, `lock_attendance(hearing)`.
4. Write the `OrderWorkflowRun` rows (#9.2).
5. Gujarat, normal order: create its `OrderRoznama` and open *Sign Roznama* (#8.4).
6. On commit: send `order_triggered`, enqueue `run_order_workflows(order_id)`.

Nothing about the order changes after this except its diary entry (#6.6).

#### 9.2 Order of steps

From the catalogue's *Workflow trigger order* (`PUB-03`):

| Seq | Step | What |
| --- | --- | --- |
| 1 | `HEARING` | `listing.confirm(order)` when the order holds a date — the next hearing, or a Scheduling / Rescheduling item. First, so every other workflow sees the new date |
| 2… | `ITEM`, phase `NORMAL` | every other item, in `position` order |
| … | `ITEM`, phase `LAST` | the case-closing items |
| last | `STAGE` | case-stage events and hearing cancellation (#9.4) |

`run_order_workflows` runs the steps in sequence, each in its own transaction,
calling the handler with `run_id = run.id`:

* A step already `DONE` is skipped, so a redelivered message finishes rather than repeats.
* A step is claimed (`RUNNING`) under its row lock, and the lock is released before the step runs. A delivery that finds a claim younger than the lease (15 minutes) stops. A delivery that finds an older claim takes it over, even when the earlier worker is still running, so one step can run in two deliveries at once; the stale worker's final write is skipped, but its handler calls still run, so item handlers must be idempotent for the same `run_id`. The `STAGE` step records each action it completes in `result.done` and skips those on a re-run; each stage event carries an `idempotency_key` for its receivers.
* A failed `HEARING` step marks every later step `BLOCKED`: processes and tasks point at the hearing. Any other failure is recorded and the next step runs.
* A failed step is retried up to config `orders.run_max_retries` with backoff, then stays `FAILED`, logged at error with `order_id` and `error_code`. An admin action retries it; a `BLOCKED` step runs once the hearing step succeeds.
* The enqueue on commit is robust: a broker failure is logged and neither fails the trigger request nor stops the callbacks after it. `sweep_stranded_runs` (every 5 minutes) re-enqueues an order with a step `PENDING`, `RUNNING` or retryably `FAILED` and untouched for longer than the lease, unless another of its steps holds a claim inside the lease. Marking steps `BLOCKED` leaves a `DONE` step and a claim inside the lease alone.

`listing.confirm` is passed the `reason_code` and `sought_by` for a move:
`PARTY_APPLICATION` and the applicant's side when the same order accepts an
Advance / Prepone or Postpone application, else `JUDICIAL_DIRECTION` and
`COURT` ([`0023`](0023-hearings.md) #8.1).

#### 9.3 Handlers

| Item | Handler owned by | What `execute` does |
| --- | --- | --- |
| Scheduling · Rescheduling of hearing date | here | done by the `HEARING` step; the item step is a no-op |
| Issue of summons · warrants · notice · proclamation · attachment · miscellaneous process | `apps.processes` | starts one process per recipient, channel and destination, with each recipient's party taking steps and the item's other fields, e.g. a warrant's type, bond amount and sureties (`PRC-01`, `PRC-02`, `TPL-03`); its hearing is `ctx.listed_hearing_id`, never `ctx.hearing_id` (`PRC-06`, #1.2) — [`0028`](0028-warrant-and-summons.md) #5.3 |
| Application action | `apps.applications` | applies the `ALC-38` answers: onboard, defer review, set or move the decision date, dismiss, accept or reject, with the linked order; on acceptance, triggers the application type's workflow (`ALC-16`, `ALC-19`) — [`0033`](0033-applications.md) #8.3 |
| Bail | `apps.applications` | the bail workflow (catalogue #17) |
| Mandatory submissions and responses | here | opens *Mandatory submission* for the directed party's side, due on the deadline, `reference = ("ORDER_ITEM", item_id)`; the submissions module completes it with `complete_for` |
| Cost | here | raises a `COST` demand on the case, `reference_type = ORDER`, `user_id` the paying side, and opens *Pay cost* ([`0017`](0017-orders-management.md) #6.1) |
| Witness batta | here | opens *Witness batta* for the paying side; closed by `POST /orders/{id}/items/{item_id}/confirm-paid/` from that side — the money is not paid through the system |
| Cognizance · Judgement · Dismiss case · Withdrawal · Settlement · Transfer · ADR · Abate · LPR | here | no item work; their effect is the `STAGE` step |

#### 9.4 Stage events and closing the case

The `STAGE` step, last:

1. For each item with a `stage_event`, `CaseWorkflowService.dispatch(case, event, context={"order_id", "item_code"})`. The definition decides what it means; an event with no effect is normal ([`0011`](0011-case-workflows.md) #4.2, #10.3).
2. *Cognizance* or *Dismiss case* completes the case's open `take_cognizance` task; *Issue of notice* leaves it open (cognizance cheat sheet §6).
3. For a `closes_case` item, `listing.cancel_open_hearings(case, reason, order_id)` ([`0023`](0023-hearings.md) #7.6).
4. For an item with an `outcome`, `apps.cases.services.record_outcome(case, outcome, order)`.

This module never writes a stage or `Case.status` (`PUB-05`).

#### 9.5 Signals

`apps.orders.signals`, sent on commit with `order_id` and `case_id` only:

| Signal | When | Typical receiver |
| --- | --- | --- |
| `order_signed` | signature recorded | notifications; case-update events |
| `order_triggered` | triggered | Kerala's A-Diary creates the entry for the hearing's day (`ADY-05`); applications close *Decide application* (`ALC-21`); case-update events |
| `diary_entry_changed` | a diary entry edited after triggering (#6.6) | case history |
| `roznama_signed` | Gujarat Roznama signed (#8.4) | case-update events |

Receivers read the order back through `apps.orders.selectors`; they never trust
the payload alone.

### 10. Pending orders and bulk actions

#### 10.1 Pending orders

`GET /api/v1/orders/pending/?court=&tab=awaiting_signature&search=&page=`

```json
{
  "count": 12,
  "counts": { "drafting": 5, "awaiting_signature": 12, "order_data": 9, "triggered": 31 },
  "results": [
    {
      "id": "…",
      "kind": "ORDER",
      "type": { "code": "NORMAL", "label": "Normal" },
      "title": "Cognizance and other items",
      "case": { "id": "…", "display_number": "ST/241/2026", "title": "Sunil Varghese v. Anand Traders" },
      "hearing": { "id": "…", "date": "2026-10-08", "sequence": 4 },
      "signature": "AWAITING",
      "order_data": "NOT_COMPLETE",
      "stages": ["AWAITING_SIGNATURE", "ORDER_DATA_TO_FILL"],
      "my_action": "sign",
      "updated_at": "…"
    }
  ],
  "meta": { "...": "standard envelope" }
}
```

* Tabs follow #4's stage table (`PND-02`, `PND-03`). `triggered` covers the last config `orders.triggered_tab_days` days.
* `kind` is `ORDER` or, in Gujarat, `ROZNAMA` for the Roznama of a triggered normal order, listed under `awaiting_signature` from triggering until signed; its `id` is the order's, and `my_action` is `sign_roznama` (`PND-01`, `RZN-02`).
* `type` is shown where the state has more than one type (`PND-03`).
* `signature` is `NOT_SENT`, `AWAITING` or `SIGNED`; `order_data` is `NOT_COMPLETE` or `COMPLETE`; they read the same for everyone (`PND-03`).
* `my_action` is the viewer's move at that stage, by role: `continue_drafting`, `sign`, `fill_order_data`, or none (`PND-05`).
* Without `tab`, the list opens on the viewer's move: `awaiting_signature` for an order signer, `order_data` for an order data filler, else `drafting` (`PND-04`).
* Case columns come from one batched `get_case_summaries` call.

`GET /orders/pending/counts/?court=` returns the counts and `badge` — the number
of orders at the viewer's own stage, or none for a person with no move here
(`PND-04`).

#### 10.2 Opening an order

`GET /orders/{id}/` serves both views and the opened pending order (`PND-08`):

```json
{
  "id": "…",
  "status": "SENT_FOR_SIGNING",
  "stages": ["AWAITING_SIGNATURE", "ORDER_DATA_TO_FILL"],
  "whose_move": "Awaiting signature by an order signer, and order data by an order data filler",
  "type": { "code": "NORMAL", "label": "Normal", "allows_linked_documents": true },
  "title": "Cognizance and other items",
  "case": { "id": "…", "display_number": "ST/241/2026", "title": "…", "case_type": "CHEQUE_BOUNCE",
            "stage": { "key": "cognizance", "label": "Cognizance" } },
  "hearing": { "id": "…", "date": "2026-10-08", "sequence": 4, "purpose": { "code": "COGNIZANCE", "label": "Cognizance" } },
  "text": "<p>…</p>",
  "rendered_html": "<section class=\"order-page\">…</section>",
  "items": [
    { "id": "…", "position": 1, "item_type": { "code": "COGNIZANCE", "label": "Cognizance" }, "values": {}, "confirmed": true, "problems": [] },
    { "id": "…", "position": 2, "item_type": { "code": "ISSUE_OF_WARRANTS", "label": "Issue of warrants" },
      "values": { "recipients": [ { "recipient_type": "ACCUSED", "recipient_id": "9c42…", "party_taking_steps": "COMPLAINANT", "channels": ["POLICE_ICOPS"] } ],
                  "warrant_type": "BAILABLE" },
      "problems": [ { "field": "values.recipients[0].police_station", "code": "E12005", "message": "…" },
                    { "field": "values.bond_amount", "code": "E12020", "message": "…" } ] }
  ],
  "next_hearing": { "state": "LISTED", "date": "2026-11-03", "purpose": { "code": "APPEARANCE", "label": "Appearance" },
                    "entered_from": "CAUSE_LIST" },
  "attendance_complete": true,
  "diary_entry": { "label": "A-Diary text", "same_as_text": true, "separate_allowed": true, "text": "…" },
  "roznama": null,
  "linked_documents": [ { "document_id": "…", "name": "Vakalatnama" } ],
  "data_complete": false,
  "number": "", "order_date": null, "signed_file_id": "",
  "text_version": 14, "data_version": 6,
  "allowed_actions": ["move_to_draft", "add_item", "mark_complete"],
  "meta": { "...": "standard envelope" }
}
```

`problems` lists the item's missing mandatory fields, the handler's own
problems with their module's codes (#1.2), and an unconfirmed item or field, so
the screen can say what is missing before *Mark complete* (`CMP-02`, `ITM-12`).
`case.case_type` picks the templates the order text offers (#3.6, `TMP-12`). `roznama` is present in Gujarat once a normal order is
triggered: status, number and signed file. `allowed_actions` combines the
status and the caller's roles (`ROL-06`).

#### 10.3 Bulk order items

```json
POST /api/v1/orders/bulk/items/
{ "order_ids": ["…", "…"], "items": [ { "item_type": "ISSUE_OF_SUMMONS" } ] }
```

Order data filler; hearing orders of one courtroom only (`ITM-10`, `PND-07`;
orders of more than one, `400 E14029`, `field = order_ids`). An order in a
courtroom the caller is not staff of is skipped as `E00105`, like an id that does
not exist, before the courtroom and role are checked (#11.4). Each item is added to each order through `services.items.add` with `BULK`, its
defaults worked out against that order's case. Each order is its own
transaction. The response lists `done` and `skipped` per order, with the reason
(`E14001`, `E14008`, `E14009`, `E14013`). Fields that need input are left for
each order. Adding items in bulk never marks any order's data complete: each
order is opened and marked complete on its own (`ITM-10`, `CMP-01`).

#### 10.4 Bulk text

```json
POST /api/v1/orders/bulk/text/
{ "court": "c0f2…", "hearing_ids": ["…", "…"], "text": "<p>Called. No representation.</p>" }
```

Order drafter (`CLS-12`). For each listing: the hearing's draft — created if the
hearing has started and has none — gets the text appended at the end of its
text. A listing whose order is sent for signing or signed, or whose hearing has
not started, is skipped and named. Nothing is sent for signing. Appending
counts as a text edit (`SND-06`).

#### 10.5 Bulk next hearing from the cause list

```json
POST /api/v1/orders/bulk/next-hearing/
{ "court": "c0f2…", "hearing_ids": ["…"], "state": "LISTED", "date": "2026-11-03", "purpose": null }
```

Next hearing setter (`PLC-04`, `CLS-10`). The same service as the order's own
endpoint (#6.4), so both edit the one value. For each listing, the hearing's
draft is set through `services.next_hearing.set()`; `purpose: null` keeps each
order's current purpose, or the hearing's own when it has none. An order
already sent for signing is skipped and named. The [`0023`](0023-hearings.md)
bulk end and pass over is a separate call in the same dialog.

The cause list's *Next hearing* column writes one listing:

```json
PUT /api/v1/hearings/{hearing_id}/next-hearing/
{ "state": "LISTED", "date": "2026-11-03", "purpose": "APPEARANCE" }
```

It needs the hearing to have been started, and writes that hearing's order
(`409 E14004` otherwise, `PLC-05`). The bulk action is the exception: on a
listing not yet started, it creates the hearing's draft to hold the value
(`PLC-05`), without starting the hearing. That draft is the hearing's one order
(`DFT-01`); the order drafter writes its text once the hearing starts
(question 12).

#### 10.6 The cause list's order column

`selectors.order_status_for_hearings(hearing_ids)` gives [`0023`](0023-hearings.md)
the *Orders* column and filter for a whole day in one call: per hearing, `NONE`
or the order's stages — `DRAFTING`, `AWAITING_SIGNATURE`, `ORDER_DATA_TO_FILL`,
`TRIGGERED` — an order sent for signing matching both of its stages, plus the
order id and next hearing (`CLS-07`, `CLS-08`). The cause list is fetched a
day at a time (`CLS-13`), so this is batched, never per row. 0023's
`has_order` filter (`none`, `draft`, `recorded`) should take these values
instead.

### 11. APIs

Mounted under `/api/v1/` per [`0000`](0000-api-coding-spec.md) #7, owned by
`apps/orders/urls.py` — including `/cases/{case_id}/orders/` and
`/hearings/{hearing_id}/next-hearing/`, so `apps.cases` and `apps.hearings`
stay unaware of orders —
with the `orders` tag, the `meta` envelope and the standard error shape.

#### 11.1 Orders

| Method | Path | Purpose | Who |
| --- | --- | --- | --- |
| POST | `/orders/` | #5.1, #5.2 | order drafter |
| GET | `/orders/{id}/` | #10.2 | court staff of the courtroom; parties, signed orders only |
| PATCH | `/orders/{id}/text/` | #5.4 | order drafter |
| PATCH | `/orders/{id}/title/` | #5.5 | order drafter, order data filler |
| POST / DELETE | `/orders/{id}/documents/` · `…/{document_id}/` | #5.6 | order drafter |
| POST | `/orders/{id}/discard/` | #5.7 | order drafter |
| POST | `/orders/{id}/items/` | #6.2 | order data filler |
| PATCH / DELETE | `/orders/{id}/items/{item_id}/` | #6.2 | order data filler |
| PUT | `/orders/{id}/next-hearing/` | #6.4 | next hearing setter |
| PATCH | `/orders/{id}/type/` | #5.8 | order drafter |
| GET | `/orders/{id}/changes/` | live view (#5.4) | court staff of the courtroom |
| POST | `/orders/{id}/items/{item_id}/confirm/` | confirm a reading-layer item (#6.2) | order data filler |
| PUT | `/orders/{id}/diary-entry/` | #6.6 | order data filler; for a Gujarat Roznama after triggering, also order signer |
| POST | `/orders/{id}/data/complete/` · `/data/reopen/` | #6.7 | order data filler |
| POST | `/orders/{id}/send-for-signing/` | #7.1 | order drafter |
| POST | `/orders/{id}/move-to-draft/` | #7.2 | order drafter |
| POST | `/orders/{id}/sign/` · `/sign/confirm/` | #8.1 | order signer |
| POST | `/orders/{id}/roznama/sign/` · `/roznama/sign/confirm/` | #8.4, Gujarat | order signer |
| POST | `/orders/{id}/items/{item_id}/confirm-paid/` | witness batta (#9.3) | the paying side's parties (*Access*) |

#### 11.2 Lists, bulk and catalogue

| Method | Path | Purpose | Who |
| --- | --- | --- | --- |
| GET | `/orders/pending/` | #10.1 | court staff |
| GET | `/orders/pending/counts/` | #10.1 | court staff |
| POST | `/orders/bulk/items/` | #10.3 | order data filler |
| POST | `/orders/bulk/text/` | #10.4 | order drafter |
| POST | `/orders/bulk/next-hearing/` | #10.5 | next hearing setter |
| PUT | `/hearings/{hearing_id}/next-hearing/` | the cause list's column (#10.5) | next hearing setter |
| GET | `/diary-entries/` | #6.6 (`DEN-05`), paginated | court staff |
| GET | `/order-items/` | the catalogue; with `?order=`, availability (#6.1); `?search=`, `?category=` | court staff |
| GET / POST | `/templates/?screen=ORDER_TEXT&case_type=&search=` | the caller's own templates: list — with `case_type`, those for it and for every case type (`TMP-12`) — and search; add, offered on the order text (`SHC-05`, `TMP-13`, `TMP-14`) | order drafter |
| PATCH / DELETE | `/templates/{id}/` | change the name, text or case type, never the screens; remove; owner only (`SHC-05`, `TMP-13`, `TMP-14`) | order drafter |
| GET | `/cases/{case_id}/orders/` | the case's orders, newest first (view case §8) | court staff; parties |

#### 11.3 The case's orders

`/cases/{case_id}/orders/` returns, per order of every type: `id`, `type`,
`title`, `number`, `order_date`, `status`, the diary entry as *Business of the
Day* once triggered, `signed_file_id`, and in Gujarat the signed Roznama's file
(view case `ORD-07`–`ORD-10`, `DEN-08`). Court staff see
every order but discarded ones, with `status` mapped to *Draft in progress*,
*Pending signature* or *Published* (view case `ORD-04`–`ORD-06`). Parties see
signed orders only (`PUB-02`). Filter `?kind=` is not offered: notifications
are not orders.

#### 11.4 Permissions

*Access* (below #13) is the statement of who may call each endpoint, in the
format of [`0040`](0040-access-control.md) #5. In short, every endpoint runs
the four default gates (0040 #2), and on top, in `permissions.py`:

* **Court staff** — the people on the order's courtroom's list (`is_court_reader`, [`0029`](0029-court-roles.md) #6). They read every order of the courtroom (`RLE-06`). Each action needs its court action in that courtroom, checked server-side (`RLE-04`, `ROL-06`); without it, `403 E14019`.
* **Parties** — the filer, the case's active parties and their advocates (`cases.selectors.case_ids_visible_to`, 0040 #4). Read signed orders only; the paying side's parties confirm a witness batta.
* **Everyone else**, and staff of another courtroom — `404 E00105` on an order, never `403`, so the API does not reveal an order exists. A role held in another courtroom grants nothing here (`RLE-02b`). Routes that name a courtroom rather than an order refuse with `403 E14019`; create and the cause-list column do so today for a hearing or case too, which *Access* OR-1 changes to `404`.

#### 11.5 Serializer responsibilities

Serializers check shape only: UUIDs, dates, enum values, HTML size, template
name pattern, duplicate-free id lists. Availability, combinations, mandatory
fields, lifecycle and roles are checked in the services under the order lock.
`status`, `data_complete`, `number`, `order_date`, every `*_file_id`, every
`*_by` / `*_at`, `text_version`, `data_version` and `position` are read only.

#### 11.6 Error codes

Codes are defined in `apps/orders/errors.py` with `apps.api.errors.define()`
under domain prefix `14`, reserved for `apps.orders` in
[`0000`](0000-api-coding-spec.md) #9.2 and added to `apps.api.errors.DOMAINS`
before the first code is defined. (`11` is `apps.core`, spec 0030; `12` is
`apps.processes`, [`0028`](0028-warrant-and-summons.md); `13` is
`apps.applications`, spec 0033.)

| Code | Name | Status | Raised when |
| --- | --- | --- | --- |
| `E14001` | `INVALID_ORDER_ACTION` | 409 | the action is not allowed in the order's status; carries `allowed_actions` |
| `E14002` | `ORDER_STALE` | 412 | `If-Match` differs from `text_version` or `data_version` |
| `E14003` | `CASE_NOT_IN_COURTROOM` | 409 | an order on a case not yet registered or with no courtroom |
| `E14004` | `HEARING_NOT_STARTED` | 409 | a hearing order before the hearing has started (`HRG-09`) |
| `E14005` | `ORDER_TEXT_EMPTY` | 400 | send for signing with no text (`SND-02`); `field = text` |
| `E14006` | `NEXT_HEARING_NOT_SETTLED` | 409 | send for signing without a date and purpose or *Not listed again* (`SND-03`) |
| `E14007` | `ATTENDANCE_INCOMPLETE` | 409 | send for signing a hearing order whose roll is not fully marked (`ATT-04`) |
| `E14008` | `ITEM_NOT_AVAILABLE` | 409 | item inactive or unavailable to the case; carries the reason (`ITM-03`); `field = item_type` |
| `E14009` | `ITEM_COMBINATION_NOT_ALLOWED` | 409 | a combination rule is broken; message is the configured one (`ITM-07`) |
| `E14010` | `ITEM_TARGET_INVALID` | 400 | contextual item without, or with an unacceptable, application; `field = target_id` |
| `E14011` | `ITEM_VALUES_INVALID` | 400 | a value of the wrong shape, or half a next hearing; `field = values.<key>`; a handler's own problems keep their code (rules below) |
| `E14012` | `MANDATORY_FIELDS_MISSING` | 409 | mark complete with problems; carries them, `field = items[<position>].<field>` (`CMP-02`); a handler's own problems keep their code (rules below) |
| `E14013` | `ORDER_DATA_COMPLETE` | 409 | changing order data that is marked complete; reopen first |
| `E14014` | `DIARY_ENTRY_LOCKED` | 409 | editing a diary entry after triggering where the state does not allow it, or after its Roznama is signed (#6.6) |
| `E14015` | `SIGNATURE_NOT_VALID_FOR_ORDER` | 409 | confirming a transaction that is not a success, not this order's (or its Roznama's) current signing file, or not the caller's |
| `E14016` | `ORDER_ALREADY_SIGNED` | 409 | move back to draft or reopen order data after signing |
| `E14017` | `SIGNING_METHOD_NOT_ENABLED` | 400 | the method is not enabled for the state (`SGM-05`); `field = method` |
| `E14018` | `TEMPLATE_NAME_TAKEN` | 409 | the caller already has a template with that name; `field = name` |
| `E14019` | `ROLE_REQUIRED` | 403 | the caller lacks the role the action needs in the courtroom |
| `E14020` | `ORDER_TEXT_TOO_LARGE` | 400 | text (order text, diary entry, template body) over `text_max_bytes`; `field` is the text's |
| `E14021` | `DOCUMENT_NOT_ON_CASE` | 400 | linking a document that is not in the case file; `field = document_id` |
| `E14022` | `BULK_TOO_LARGE` | 400 | more orders or listings than `bulk_max_orders` |
| `E14023` | `LINKS_NOT_ALLOWED_FOR_TYPE` | 409 | linking a document to an order whose type allows none (`OTY-06`) |
| `E14024` | `ORDER_TYPE_NOT_OFFERED` | 400 | a type the case's state does not offer; `field = order_type` |
| `E14025` | `LINKED_DOCUMENTS_WOULD_BE_REMOVED` | 409 | changing to a type without links, without `remove_linked_documents`; carries the documents (`OTY-07`) |
| `E14026` | `DIARY_ENTRY_IS_ORDER_TEXT` | 409 | a separate diary entry on a type that has none (`DEN-03`) |
| `E14027` | `ORDER_TEXT_STRUCTURE_UNSUPPORTED` | 400 | text (order text, diary entry, template body) with a list or table that is not at the top level — inside a list item, a cell, another list or formatting — with anything but items in a list or rows of cells in a table, with a list item outside a list, or with tables that would draw more than 10,000 cells in all (each row padded to its table's widest): the PDF draws only those, so the signed page would differ from the one the court saw (`ORD-13`); also a table of more than 20 columns, a block over about 500 lines, or nesting over 20 deep (#5.3); `field` is the text's |
| `E14028` | `ORDER_NOT_PRINTABLE` | 400 | the PDF to sign cannot be rendered: text saved before a limit of #5.3 that it breaks; `field = text` |
| `E14029` | `BULK_ACROSS_COURTROOMS` | 400 | bulk order items on orders of more than one courtroom (#10.3); `field = order_ids` |

Rules:

* Released codes never change meaning and are never reused.
* [`0023`](0023-hearings.md) `E100xx` codes raised by `listing` pass through unchanged on the next hearing, send, sign and complete endpoints ([`0023`](0023-hearings.md) #7.7, #10.6).
* A handler's problem carrying a registered code — the owning module's, e.g. [`0028`](0028-warrant-and-summons.md)'s `E12002`–`E12006`, `E12017`, `E12020` — is reported with that code as its `errors[].code`, under the item's `field`, in the `400 E14011` and `409 E14012` responses alike; the response's status stays the orders error's. A problem with a short code of this module's (#1.2) is reported as `E14011` or `E14012`. Clients branch on each entry's `code` ([`0000`](0000-api-coding-spec.md) #9.1).
* Every endpoint declares its codes with `error_responses(...)` ([`0000`](0000-api-coding-spec.md) #10.1).
* An order the caller may not see is `404 E00105`, never an orders code.

### 12. Cross-cutting

#### 12.1 Pending tasks

Opened and closed through [`0011`](0011-case-workflows.md) `TaskService`, with
`reference = ("ORDER", order_id)` and users from
`{"type": "court_action", "action": …}` at the order's courtroom ([`0029`](0029-court-roles.md) #10.4). Attributes follow
`pending-task-drafts.md` §1–§3, now in the master table (`order-generation.md`
§15):

| `task_key` | Name | Users | Opened | Completed | Expired |
| --- | --- | --- | --- | --- | --- |
| `draft_order` | `Draft order — {title}` | `orders.edit_text` | draft created; moved back to draft (`DFT-05`) | sent for signing | discarded; triggered |
| `sign_order` | `Sign order — {title}` | `orders.sign` | sent for signing (`SND-07`) | signed | moved back to draft |
| `fill_order_data` | `Fill order data — {title}` | `orders.fill_data` | sent for signing, unless the data is complete | marked complete | moved back to draft; reopened data reopens a new task while sent for signing |
| `sign_roznama` | `Sign Roznama — {title}` *(proposed)* | `orders.sign` | Gujarat: a normal order triggered (`RZN-01`) | Roznama signed | — |

`sign_roznama` is not yet in the master table; question 13. All are court side, no due date, visibility `COURTROOM`. Item tasks —
*Mandatory submission*, *Pay cost*, *Witness batta* — are citizen side, opened
by the handlers (#9.3) with `reference = ("ORDER_ITEM", item_id)`.

#### 12.2 Notifications

Through `apps.messaging` on commit. Copy is owned by the PRD's master
notifications table; this module supplies triggers and context.

| Trigger | Recipients | Context |
| --- | --- | --- |
| order signed | parties and advocates of the case | case number, title, order date |
| item task opened (mandatory submission, cost, witness batta) | the directed side | what, amount, by when |

The next hearing is announced by [`0023`](0023-hearings.md) on confirm
(`HEARING_SCHEDULED`, `HEARING_RESCHEDULED`), never by this module, and never
before triggering (`PUB-07`). Court users are not messaged; Pending orders and
the badge are their notification.

#### 12.3 Audit

* `Order`, `OrderItem`, `OrderRoznama` and `TextTemplate` carry `BaseAuditableModel` history: every type change, item change, status change, next-hearing change, diary-entry change and bulk text append, with the user.
* A text autosave (`PATCH /orders/{id}/text/`, every few seconds, `ORD-20`) writes no history row, unless it reopens order data marked complete (`SND-06`): a row holds the whole text (up to `orders.text_max_bytes`), so one per autosave would grow the history table by hundreds of rows per drafting session. The text as it stood is in the row of the next send, move back, sign, trigger or discard; the latest save's author and time are `text_saved_by` and `text_saved_at`.
* `OrderWorkflowRun` rows are never deleted.
* Orders are never deleted; discarding is a status.

#### 12.4 Configuration

Configuration store ([`0018`](0018-configuration-store.md)), coerced at the read boundary:

| `config_set` | `config_key` | Default | Notes |
| --- | --- | --- | --- |
| `signing` | `methods` | `AADHAAR_ESIGN` | comma-separated; owned by `signing-methods.md` `SGM-05` |
| `orders` | `text_max_bytes` | `262144` | #5.3 |
| `orders` | `triggered_tab_days` | `30` | #10.1 |
| `orders` | `bulk_max_orders` | `200` | #10.3–#10.5 |
| `orders` | `run_max_retries` | `3` | #9.2 |
| `orders` | `live_poll_seconds` | `2` | #5.4; the client's poll interval |

Order types and their diary-entry rules are data (`OrderType`, #2.2), not
configuration. The `nextHearingEntry` court setting no longer exists (`PLC-04`).

Settings: `ORDERS_NUMBER_FORMATTER` (#8.3), defaulting to the built-in
formatter. No new environment variables. Nothing here is a secret.

#### 12.5 Concurrency

* Every lifecycle action and every order data write locks the order row with `select_for_update()` and re-reads its status.
* Sign and mark complete may arrive together; the lock makes exactly one of them trigger.
* Text and data have separate versions; `If-Match` on each (#5.4). The next hearing written from the order and from the cause list share `data_version`, so two setters cannot overwrite each other unseen.
* Roznama signing and diary-entry edits lock the order row, so an edit and a signature on the old text cannot both succeed.
* Number allotment locks its counter row; the partial unique constraint on `number` is the backstop.
* SQLite (`config.settings.test`) ignores `select_for_update()`; concurrency tests assert the constraints and the re-read checks.

#### 12.6 Caching

`orders_ordertype`, `orders_orderitemtype`, `orders_orderitemcombinationrule` and their
many-to-many tables are added to `CACHALOT_ONLY_CACHABLE_TABLES`
([`0012`](0012-redis-caching.md)). Orders, items, runs and templates are not
cached.

#### 12.7 Background processing

Dramatiq actors in `apps/orders/tasks.py`, enqueued on commit, taking ids only,
idempotent:

```text
run_order_workflows(order_id)     # #9.2
sweep_stranded_runs()             # #9.2; @cron("*/5 * * * *"), max_retries=0 (0026)
```

#### 12.8 Admin

* `OrderType`, `OrderItemType`, `OrderItemCombinationRule`: editable, `AuditUserAdminMixin`, `SimpleHistoryAdmin`. Saving checks that `field_schema` is valid, and that an item with `has_workflow` has a handler.
* `Order`, `OrderItem`, `OrderRoznama`, `OrderWorkflowRun`: read only, with a *Retry failed step* action that calls the service. Admin never edits, signs or triggers an order.

### 13. Testing

* **Lifecycle:** every allowed action from #4; every other returns `409 E14001` with `allowed_actions`; terminal statuses accept nothing; Pending-orders stage read from the three facts, including both stages at once.
* **Drafting:** one live order per hearing, a second create returns it; not before the hearing starts; several drafts per case outside a hearing; presets add removable `PRESET` items, delay acceptance only when delay applies; text sanitised to the allow-list; `If-Match` on text and data independently; a text edit resets `data_complete`; discard releases the hold and expires the task.
* **Live view:** a save by one user appears on another's `/changes/` poll; `304` when nothing changed, by `since` or `If-None-Match`; `editing` names the last saver; order data only when `data_version` moved; a fixed number of queries per poll however many items; both endpoints throttled.
* **Type:** preselected per state from a hearing, from application onboarding, otherwise Normal; Kerala offers Normal only; a type the state does not offer refused; changeable until signed only; changing to Roznama with links refused without `remove_linked_documents` and removes them with it; links refused on a Roznama-type order; a Roznama-type order refuses a separate diary entry.
* **Title:** no items gives the type's default, one gives its label, more gives *{first} and other items*; follows type changes; never changes after an edit; fixed after triggering.
* **Items:** availability reasons for each built-in rule and from a stub handler, unavailable items listed with their reason; each seeded combination rule refused with its message; contextual target required; defaults filled only with exactly one candidate; process items take one `recipients` entry per person in the shape of [`0028`](0028-warrant-and-summons.md) #5.1, refuse the old flat keys, a recipient twice and a recipient not in the case; `INTEGER` takes whole numbers from 1 only; a bailable warrant completes only with its bond amount and sureties, a non-bailable one only without; a mandatory field the handler also reports on is reported once, with the handler's code; `recipient_type` takes 0028's four types only; a notice defaults to its only notice type; mandatory fields not checked on save but at mark complete; no edit while complete; removal closes the position gap; an unconfirmed item or field blocks mark complete until confirmed.
* **Next hearing:** hold on set, change on edit, release on *Not listed again* and on discard; outside a hearing, defaults to the listed hearing, a change adds a Rescheduling item and a return removes it, no listed hearing adds Scheduling; half an answer refused; a value set on the cause list shows on the order and the other way round; the cause-list column refused before the hearing starts (`E14004`) but the bulk action allowed; [`0023`](0023-hearings.md) errors and warnings passed through.
* **Send and move back:** each precondition (`E14005`, `E14006`, `E14007`); tasks opened, completed and expired as #12.1; re-send resets complete data and keeps values; move back after signing refused.
* **Signing:** method gate; authorizer refuses a direct e-sign for someone without the role or for an order not sent for signing; confirm refuses a pending transaction, another order's, another user's, or one from before a move back; confirm is idempotent; number allotted once and kept across retries; next-day confirm refused; a Roznama-type order numbered from the `ROZNAMA` series and headed *Roznama*.
* **Gujarat Roznama:** created and listed only once its normal order is triggered; none for a Roznama-type order; signed by an order signer; signing triggers nothing; its text editable by an order data filler or order signer until signed and not after (`E14014`); an edit clears a signing begun on the old text; internal number from the `ROZNAMA` series.
* **Triggering:** triggers by signature when complete and by completion when signed, exactly once under a race; attendance locked; runs written in phase order; hearing step first, closing items then stage step last; a redelivered actor skips done steps; a failed hearing step blocks the rest, another failure does not; an item's `listed_hearing_id` is the hearing the `HEARING` step confirmed, not the hearing still in progress, else the case's scheduled hearing outside a hearing, else `None` when not listed again, and an item step fails rather than run before the `HEARING` step is done; admin retry; `order_triggered` once, on commit only.
* **Handlers:** registry refuses duplicates; system check fails for a workflow item without a handler; a handler's registered error code is kept in `E14011` and `E14012` responses, a short code is not; built-in handlers for mandatory submission, cost (demand and task) and witness batta (task and confirm by the paying side only).
* **Stage step:** each seeded `stage_event` dispatched once; `take_cognizance` completed by Cognizance and Dismiss case, not by Issue of notice; `cancel_open_hearings` for each `closes_case` item with its reason; no write to stage or `Case.status`.
* **Diary entry:** same-as-text composes the text with attendance and next hearing lines in full; separate text kept; label per state; Kerala's A-Diary edit path turns the option off and never touches the order text; Punjab & Haryana's Summary fixed after triggering; `/diary-entries/` lists every type together, and in Gujarat both Roznama-type orders and Roznamas of normal orders.
* **Pending orders:** tabs and counts; type on each row; Gujarat Roznamas listed from triggering until signed; default tab and badge by role; `my_action` per role; batched case summaries (query count for a page of 50).
* **Cause list column:** `order_status_for_hearings` for a day in one query; an order sent for signing matches both of its stages.
* **Bulk:** items added per order with each case's defaults, skipped orders reported; bulk text appends, creates drafts for started hearings, skips sent and unstarted; bulk next hearing keeps or sets purposes, skips sent orders, and reaches listings not yet started; bulk items never mark data complete; size limit.
* **Templates:** per person; name unique per owner case-insensitively; nobody else sees or changes them; a template for one case type listed only with that case type, one for every case type always; offered on the screen it was created on, which an edit cannot change; the order detail carries the case type.
* **Permissions:** each action allowed with its role in the courtroom and `403 E14019` without it, including a role held only in another courtroom; staff of another courtroom and outsiders `404 E00105`; parties see signed orders only. The matrix test of the *Access* table is *Access* OR-6.
* **Seed:** `data/seed/core/orders/` loads with `--strict` and a second run changes nothing; the catalogue seeds exactly the items, categories, phases, `stage_event`s and `closes_case` values of #3.3, the combination rules of #3.4, and one `NORMAL` type for every state; every seeded `suggested_for_purposes` code is a seeded hearing purpose; every item with `has_workflow` has a handler.
* **Isolation:** `apps.orders` does not import applications, processes, submissions or the A-Diary; `apps.cases`, `apps.hearings` and `apps.workflows` do not import `apps.orders`.
* **API:** success paths, `meta` envelope, pagination, filters, read-only fields; every code in #11.6 asserted by `code` and `field`, never message ([`0000`](0000-api-coding-spec.md) #13).

Quality checks before committing:

```bash
cd src && DJANGO_SETTINGS_MODULE=config.settings.test pytest
cd src && ruff check . && ruff format .
cd src && python manage.py check
```

---

## Access

In the format of [0040](0040-access-control.md) #5. The rules there (A-1 to
A-11) apply; this section says only what is particular to orders. It covers
every endpoint `apps/orders/urls.py` serves, including
`GET cases/{case_id}/orders/` and `PUT hearings/{hearing_id}/next-hearing/`,
which this module owns (#11). It replaces #11.4 as the statement of who may
call what.

An order belongs to its case, and is worked by the staff of the case's
courtroom (`Order.court`). The two sides have different rules:

- **Court side.** `R` (0040 #6.3) here is the courtroom's list:
  `permissions.is_staff` calls `is_court_reader(user, None, order.court_id)`.
  An order exists only on a registered case with a courtroom (#5.2), so the
  establishment's holders never read one (0040 R-3). Every act needs its court
  action at the order's courtroom, read with `actions_of` (A-5, A-6). A role
  can be assigned at a courtroom only to someone on its list
  (`organizations.models.assignment_problems`), so holding an action there
  always means being `R` there.
- **Party side.** A party reads a case's **signed** orders, and nothing of a
  draft (`PUB-02`, `DFT-07`). "Party" is `cases.selectors.case_ids_visible_to`:
  the filer, an active complainant, accused or PoA holder linked to the user,
  and an active advocate of any party (0040 #4). A case with orders is
  registered, so the accused side's "once filed" always holds. A witness is
  not a party (0040 #3). A party acts on an order in one way only: the paying
  side confirms a witness batta (#9.3).

Endpoints served elsewhere that this module's work depends on:
- `POST esign/_esign/` with `entity_type=ORDER` is [0015](0015-cdac-esign.md)'s
  row *Sign an order*. It runs this module's authorizer,
  `permissions.can_sign_via_esign`, so it never reaches further than
  `POST orders/{id}/sign/` and, for a Gujarat Roznama awaiting its signature,
  `roznama/sign/` below.
- Attendance (`ATT-04`) is marked on [0023](0023-hearings.md)'s
  `PUT hearings/{id}/attendance/`, with `hearings.mark_attendance`.
- The demand a *Cost* item raises is read and paid under
  [0017](0017-orders-management.md)'s Access section.
- Retrying a failed workflow step is a Django admin action (#12.8), under the
  operator's admin permissions (0040 #9). It is not an API.

### Court actions

Declared in `apps/orders/court_actions.py` ([0029](0029-court-roles.md) #3).

| Action | Level | Scope | PRD role(s) | Allows |
| --- | :-: | --- | --- | --- |
| `orders.edit_text` | C | — | Order drafter | Create a draft; edit its text, title and type; link documents; bulk text; keep one's own templates (`ROL-01`, `OTY-05`, `CLS-12`, `TMP-13`). |
| `orders.send_for_signing` | C | — | Order drafter | Send a draft for signing (`SND-01`–`SND-07`). |
| `orders.move_to_draft` | C | — | Order drafter | Move an order sent for signing back to draft (`SND-05`). |
| `orders.discard_draft` | C | — | Order drafter | Discard a draft (`DFT-06`). |
| `orders.fill_data` | C | — | Order data filler | Add, edit, remove and confirm order items; set the diary entry; edit the title; bulk order items; edit a Gujarat Roznama's text until it is signed (`ROL-02`, `ITM-10`, `ITM-12`, `PUB-04`, `RZN-04`). |
| `orders.mark_data_complete` | C | — | Order data filler | Mark the order data complete (`CMP-01`). |
| `orders.reopen_data` | C | — | Order data filler | Reopen complete order data before signing (`CMP-05`). |
| `orders.sign` | C | — | Order signer | Sign orders and, in Gujarat, Roznamas; edit a Roznama's text until it is signed (`ROL-04`, `SGN-01`, `RZN-02`, `RZN-04`). |

- All are held at a courtroom: an action held at Courtroom A allows nothing
  at Courtroom B (`RLE-02b`).
- Checked here but owned by hearings: `hearings.set_next` (Next hearing
  setter), for the next hearing on the order, in bulk and on the cause list.
  Its row is in the Court column below with its owner's name.
- The title takes `orders.edit_text` **or** `orders.fill_data` (#5.5). A
  diary entry of a triggered order takes `orders.fill_data` **or**
  `orders.sign` (#6.6). Every other step takes one action.

### Access table

No endpoint opts out of the default gates (0040 #2). Each refuses an
anonymous caller with `403 E00102` (session authentication sends no
`WWW-Authenticate`, so never `401`), an unfinished registration with
`403 E01006`, an advocate or clerk awaiting approval with `403 E00104`, and a
citizen who owes the current terms with `403 E01007`. No route adds the
court-collection gate yet (OR-2).

| Part | Endpoints | Filing side | Complainant's advocate | Accused side | Accused's advocate | Clerk | Court | Refused with | PRD |
| --- | --- | :-: | :-: | :-: | :-: | :-: | --- | --- | --- |
| Read an order | `GET orders/{id}/` | ✓ signed only | ✓ signed only | ✓ signed only | ✓ signed only | ✗ (as advocate) | R, every status | `404 E00105` | `PUB-02`, `RLE-06`, `PND-08` |
| Read the case's orders | `GET cases/{case_id}/orders/` | ✓ signed rows | ✓ signed rows | ✓ signed rows | ✓ signed rows | ✗ (as advocate) | R at the case's courtroom: every order but discarded ones (any reader of the case after OR-5) | `404 E00105` | view case `ORD-04`–`ORD-10`, `DEN-08`, `PUB-02` |
| Watch a draft live | `GET orders/{id}/changes/` | ✗ | ✗ | ✗ | ✗ | ✗ | R | `404 E00105`; `403 E14019` (a party on an order it can read, after OR-8); `429 E00110` | `DFT-02` |
| Read the catalogue | `GET order-items/`; with `?order=` | ✗ | ✗ | ✗ | ✗ | ✗ | on any courtroom's list; with `?order=`, R at the order's courtroom | `403 E14019`; `404 E00105` (`?order=`; a party on an order it can read gets `403 E14019` after OR-8) | `ITM-02`, `ITM-03` |
| Create a draft | `POST orders/` with `hearing_id` or `case_id` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.edit_text` at the hearing's or case's courtroom | `404 E00105`; `403 E14019`; `409 E14003`, `E14004`, `E14008`, `E14009` (presets); `400 E14010`, `E14011` (presets), `E14024` | `ROL-01`, `DFT-01`, `DFT-03`, `ORD-10` |
| Draft the text | `PATCH orders/{id}/text/`, `type/`; `POST orders/{id}/documents/`, `DELETE orders/{id}/documents/{document_id}/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.edit_text` | `404 E00105`; `403 E14019`; `409 E14001`, `E14023`, `E14025`; `412 E14002`; `400 E14020`, `E14021`, `E14024`, `E14027`; `429 E00110` (text) | `ROL-01`, `TXT-05`, `OTY-05`, `ORD-17` (links: question 9) |
| Edit the title | `PATCH orders/{id}/title/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.edit_text` or `orders.fill_data` | `404 E00105`; `403 E14019`; `409 E14001` | `TIT-05`, `TIT-07` (question 9) |
| Discard | `POST orders/{id}/discard/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.discard_draft` | `404 E00105`; `403 E14019`; `409 E14001` | `DFT-06` |
| Send for signing | `POST orders/{id}/send-for-signing/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.send_for_signing` | `404 E00105`; `403 E14019`; `400 E14005`; `409 E14001`, `E14006`, `E14007`, 0023 `E100xx` | `SND-02`, `SND-03`, `ATT-04` |
| Move back to draft | `POST orders/{id}/move-to-draft/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.move_to_draft` | `404 E00105`; `403 E14019`; `409 E14001`, `E14016` | `SND-05` |
| Fill the order data | `POST orders/{id}/items/`; `PATCH`, `DELETE orders/{id}/items/{item_id}/`; `POST orders/{id}/items/{item_id}/confirm/`; `PUT orders/{id}/diary-entry/` before triggering | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.fill_data` | `404 E00105`; `403 E14019`; `409 E14001`, `E14008`, `E14009`, `E14013`, `E14026`; `412 E14002`; `400 E14010`, `E14011`, `E14020`, `E14027` | `ROL-02`, `ITM-03`–`ITM-12`, `PUB-04` |
| Mark complete | `POST orders/{id}/data/complete/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.mark_data_complete` | `404 E00105`; `403 E14019`; `409 E14001`, `E14012`, 0023 `E100xx` | `CMP-01`, `CMP-02` |
| Reopen | `POST orders/{id}/data/reopen/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.reopen_data` | `404 E00105`; `403 E14019`; `409 E14001`, `E14016` | `CMP-05` |
| Set the next hearing | `PUT orders/{id}/next-hearing/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + hearings.set_next` (hearings) | `404 E00105`; `403 E14019`; `409 E14001`; `412 E14002`; `400 E14011`; 0023 `E10003`–`E10009`, `E10014` | `ROL-03`, `PLC-04`, `NXT-01` |
| Edit a triggered order's diary entry | `PUT orders/{id}/diary-entry/` on a `TRIGGERED` order | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.fill_data` or `orders.sign`; only while a Gujarat Roznama awaits its signature | `404 E00105`; `403 E14019`; `409 E14014`; `412 E14002` | `RZN-04`, `ADY-09`, `DEN-07` |
| Sign | `POST orders/{id}/sign/`, `sign/confirm/` | ✗ | ✗ | ✗ | ✗ | ✗ (never, `ROLE-08`) | `R + orders.sign` | `404 E00105`; `403 E14019`; `400 E14017`, `E14028`; `409 E14001`, `E14006`, `E14015`, `E14016` | `SGN-01`, `SGN-04`, `SGM-05` |
| Sign a Roznama (Gujarat) | `POST orders/{id}/roznama/sign/`, `roznama/sign/confirm/` | ✗ | ✗ | ✗ | ✗ | ✗ (never) | `R + orders.sign` | `404 E00105`; `403 E14019`; `400 E14017`, `E14028`; `409 E14001`, `E14014`, `E14015`, `E14016` | `RZN-02`, `RZN-05`, `RZN-06` |
| Confirm a witness batta paid | `POST orders/{id}/items/{item_id}/confirm-paid/` | ✓ paying side's parties only, once triggered | ✗ (question 15) | ✓ paying side's parties only, once triggered | ✗ (question 15) | ✗ | ✗ | `404 E00105`; `403 E14019` (`E14030` after OR-3); `409 E14001`, today before the side check (OR-3) | catalogue *Witness batta*, #9.3 |
| Pending orders | `GET orders/pending/`, `orders/pending/counts/` with `?court=` | ✗ | ✗ | ✗ | ✗ | ✗ | R at `court` | `403 E14019` | `PND-01`–`PND-08`, `RLE-06` |
| Diary entries | `GET diary-entries/` with `?court=` | ✗ | ✗ | ✗ | ✗ | ✗ | R at `court` | `403 E14019` | `DEN-05` |
| Bulk order items | `POST orders/bulk/items/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.fill_data` at the orders' one courtroom; orders elsewhere skipped as `E00105` | `403 E14019` (on the orders' courtroom without the action); a caller on none of the orders' courtrooms gets `200` with every order skipped as `E00105`; `400 E14022`, `E14029`; per order: `E00105`, `E14001`, `E14008`, `E14009`, `E14010`, `E14011`, `E14013` | `ITM-10`, `PND-07` |
| Bulk text | `POST orders/bulk/text/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + orders.edit_text` at `court` | `403 E14019`; `400 E14022`, `E14027`; per listing: `E00105`, `E14001`, `E14004`, `E14020` | `CLS-12` |
| Next hearing from the cause list | `POST orders/bulk/next-hearing/`; `PUT hearings/{hearing_id}/next-hearing/` | ✗ | ✗ | ✗ | ✗ | ✗ | `R + hearings.set_next` (hearings) at `court`, or at the hearing's courtroom | `404 E00105` (unknown hearing); `403 E14019`; `409 E14004`; `412 E14002`; `400 E14011`, `E14022`; 0023 `E100xx`; per listing: `E00105`, `E14001` | `PLC-04`, `PLC-05`, `CLS-10` |
| Own templates | `GET`, `POST templates/`; `PATCH`, `DELETE templates/{id}/` | ✗ | ✗ | ✗ | ✗ | ✗ | `orders.edit_text` at any courtroom; own rows | `403 E14019`; `404 E00105` (another's template); `409 E14018`; `400 E14020`, `E14027` | `SHC-05`, `TMP-13`, `TMP-14` |

- **Reading comes first.** On every route by order id, a caller who cannot
  read the order gets `404 E00105` before any other check, so a draft is
  hidden from parties, and every order from staff of another courtroom
  (`RLE-02b`). A party who can read a signed order and calls a court act on
  it gets `403 E14019` (A-2), except on the live view and the catalogue,
  which answer `404` today (OR-8).
- **Action before state.** A court reader without the action gets
  `403 E14019` whatever the order's status. The status codes (`409 E14001`
  with `allowed_actions`, and the rest) reach only holders. Two exceptions:
  today confirm-paid checks the order is triggered before the side, so
  every reader of an untriggered order gets `409 E14001` (OR-3 changes it);
  and `POST orders/` with `case_id` checks the case's state before the
  action, by design, since no one holds an action on a case with no
  courtroom (OR-1).
- **Create and the cause-list column** name a hearing or a case, not an
  order. Today they check the action first and answer `403 E14019` to
  everyone without it, outsiders included, and `POST orders/` answers
  `409 E14003` for a case with no courtroom before any check. The `404 E00105`
  in their rows is the target (OR-1).
- **Collections** (`pending/`, `pending/counts/`, `diary-entries/`,
  `order-items/` without `?order=`, `bulk/*`, `templates/`) name a courtroom
  or no entity, so they refuse with `403`, never `404`. A citizen gets
  `403 E14019` today, except on `bulk/items/`, which answers `200` with every
  order skipped; after OR-2 a citizen gets `403 E01016` on all of them.
- **The paying side** of a witness batta is the item's `paying_party`:
  complainants and PoA holders when it is `COMPLAINANT`, accused when it is
  `ACCUSED`, each an active participant linked to the caller
  (`services.items.confirm_paid`). A filer who is not a party, and the
  advocates of either side, are refused (question 15). Only once the order is
  triggered and the item's workflow step is done (`409 E14001` before).
- **Clerks:** no case access until office access exists (0040 #3.1). After
  it, a clerk reads signed orders as their advocate does. A clerk never signs
  (`ROLE-08`). This module has no clerk-specific rule.
- **Templates** are a person's own (`TMP-13`), reached only through
  `orders.edit_text` held anywhere. A drafter is told another's template does
  not exist (`404 E00105`). No case relationship reaches them.

### Visibility notes

- **Lists:**
  - `GET orders/pending/`, `pending/counts/` and `diary-entries/` list the
    orders of the courtroom in `?court=` (`Order.court`), for a caller on its
    list. They do not use 0040 #4's `visible_case_ids`: orders are listed per
    courtroom, and a party has no list here.
  - `GET cases/{case_id}/orders/` gives court readers of the case's
    courtroom every order but discarded ones, and parties the signed and
    triggered ones (`selectors.case_orders`).
  - `POST orders/bulk/items/` drops every order outside the caller's
    courtrooms before checking the action, and reports it skipped as
    `E00105`, as if it did not exist.
  - `GET templates/` lists only the caller's own (`owner = user`).
- **Hidden fields:** a party's view of an order (`selectors.party_view`) has
  its id, type, title, number, date, status label, signed file and text. It
  has no order data, items, next hearing, diary entry, linked documents,
  versions or `allowed_actions`. A party never sees a linked document through
  this module, so C-2 (identity proofs) does not arise here. The case's list
  (`GET cases/{case_id}/orders/`) also gives parties a triggered order's
  diary entry as `business_of_the_day` and a signed Roznama's file
  (`roznama_file_id`), as view case `DEN-08` asks. Court readers see
  linked documents as they see the case file. Court readers may open a
  discarded order by id; the case's list leaves it out.
- **`allowed_actions`** (A-8, `RLE-07`) on the order screen is built from
  `permissions.ACTION_GRANTS`, the same map the views check
  (`services.common.allowed_for_roles_view`). Pending orders' `my_action` and
  the default tab come from the caller's actions at `court`.
- **States:** the text, the next hearing, discarding and sending need
  `DRAFT`; the type and links need the order unsigned, the title untriggered
  (#5.5, #5.6, #5.8); order items need it untriggered and not complete
  (`409 E14013`); signing needs `SENT_FOR_SIGNING`; a Roznama needs a
  triggered Gujarat normal order whose Roznama awaits its signature. A diary entry is checked against
  its own rule (#6.6, `409 E14014` after triggering), not `E14013`. Moving
  back or reopening a signed order is `409 E14016`. Anything else is
  `409 E14001` with `allowed_actions` (#4).
- **Ended relationships:** parties are read through `case_ids_visible_to`,
  which today counts a participant or representation whose `end_date` or
  `to_date` has passed while `is_active` is still true. Such a person still
  reads signed orders. 0040 C-1 fixes this in `apps.cases`, and orders follows
  it with no change (OR-4). The batta's own side check has the same gap (OR-3).
- **System admins** (0040 #9): nothing in `apps.orders` reads `is_staff`,
  `is_superuser` or groups for an API (A-10). A superuser or `is_staff`
  account with no court role is `404 E00105` on every order and `403 E14019`
  on every collection (`200` with every order skipped on `bulk/items/`),
  once past the default gates. The order admin is read only. Its *Retry
  failed step* needs the model's Django change permission,
  which is the operator's (#12.8).
- **Open questions:** 9, 15; 0040 Q-1.

### Changes to the code

The table above is the target. Today's code differs as follows. Each change
lands with this section (0040 #8). The probe that found them called every
route above with `APIClient` as each profile.

- **OR-1, not visible is `404`** (A-1). Today `POST orders/` and
  `PUT hearings/{hearing_id}/next-hearing/` call `permissions.require_role`
  on the hearing's or case's courtroom, which checks the action only. Anyone
  without it, a stranger included, gets `403 E14019` for a hearing or case
  that exists and `404 E00105` for one that does not, so any signed-in user
  can tell whether an id is real. `POST orders/` with a `case_id` whose case
  has no courtroom answers `409 E14003` to anyone, so it also tells them the
  case is not yet registered. The change:
  - both views look up the hearing (its case) or case, then call
    `apps.cases.access.require_case_viewer(case_id, user)` (0040 #4) and
    answer `404 E00105` to a caller who cannot read the case;
  - with a `case_id`, the case's state comes next (`409 E14003`: not
    registered, or no courtroom), since no one can hold a courtroom action
    on a case with no courtroom (`actions_of(user, None)` is empty) and
    `require_role` would otherwise answer every reader `403`. So `E14003`
    reaches only a reader of the case: before registration, a court reader
    of its establishment (`cases.access.is_court_reader`; parties read only
    once it is registered);
  - then `require_role` (`403 E14019`), and for a hearing, `409 E14004`;
  - `require_role`'s docstring, which states the `403` for outsiders as
    intended, goes.
  `bulk/text/` and `bulk/next-hearing/` name a courtroom, not a case or
  hearing (each hearing not in `court` is skipped as `E00105`), so they keep
  `403 E14019`.
- **OR-2, the court-collection gate** (0040 #2). Pending orders, their
  counts, diary entries, the catalogue without `?order=`, the three bulk
  routes and the templates are used only by court staff, yet a citizen passes
  the default gates and is refused only after the courtroom lookup, with
  `403 E14019`, or on `bulk/items/` not at all (`200`, every order skipped).
  Pending orders, counts, diary entries, the catalogue and the templates say
  "You need the order drafter role" (`role_error("create")`), which names a
  role reading does not need. The change:
  - `OrderViewSet`, `TemplateViewSet`, `DiaryEntriesView` and
    `OrderItemCatalogueView` add `IsCourtEmployee` (`EmployeeOnlyMixin`, or
    `with_employee_gate()` for the `APIView`s; the catalogue only without
    `?order=`), so a citizen gets `403 E01016` first;
  - `EmployeeOnlyMixin` gates every `detail=False` route and has no way to
    leave one out, so `OrderViewSet.get_permissions` returns the default
    gates for `create`: create names a case and answers `404` (OR-1);
  - `TemplateViewSet` lists `partial_update` and `destroy` in
    `employee_actions`: a template is never a citizen's, so nothing is hidden
    by gating its detail routes;
  - for an employee not on the courtroom's list, the collections keep
    `403 E14019` but say what is missing ("You are not on this courtroom's
    list"), not a drafter role. The code and status do not change.
- **OR-3, the paying side of a witness batta** (A-4, A-8, C-1).
  `services.items.confirm_paid` keeps its own "on the paying side" query,
  `CaseParticipant.objects.active().filter(role__in=…, person__user=user)`,
  which 0040 #4 rules out ("No module keeps its own copy"). It ignores
  `end_date`, so a complainant removed from the case can still confirm. A
  party not on the paying side, and any court reader, is refused with
  `403 E14019` "You need the order data filler role", which a filler also
  gets. The change:
  - the side check moves to `permissions.py`. It asks `apps.cases` for the
    caller's live participations on the case (a selector applying C-1's
    dates) and maps them to a side with `cases.selectors.PARTY_SIDES`, so it
    follows A-4 when C-1 lands. Whether advocates count waits for question 15;
  - the side check comes before the state check, so a caller who is not on
    the paying side is refused with `403` whatever the order's status;
    `test_confirm_paid_is_only_for_a_witness_batta_of_a_triggered_order`
    calls it as staff and changes to a paying-side party;
  - the refusal is a new code `E14030` `NOT_PAYING_SIDE`, 403, "Only the
    paying side can confirm this payment.", declared on the endpoint
    (`error_responses`). `E14019` stays for court actions;
  - a party reaches this from its *Witness batta* task (#9.3), not from the
    order view, which has no `allowed_actions` for parties; the check still
    lives in `permissions.py` only (A-8).
- **OR-4, ended relationships** (A-4, C-1): no change in `apps.orders`. It
  reads parties only through `case_ids_visible_to`, so it follows C-1 when it
  lands. The matrix test (OR-6) carries the case and is marked expected to
  fail until then.
- **OR-5, who reads the case's orders** (A-1, 0040 #4). `CaseOrdersView`
  asks only "staff of `case.court_id`" or "party" (`case_ids_visible_to`,
  with no status condition). So:
  - a court reader of a case not yet registered (an establishment action
    holder in scrutiny or registration, 0040 #6.3), with or without a chosen
    courtroom, reads the case but gets `404 E00105`;
  - a party of a case that is not yet filed or registered (the accused of a
    draft) gets `200 []`, which tells them the case exists.

  It becomes `require_case_viewer` first, which counts parties only once the
  case is registered, then the courtroom's list for the staff rows. The
  establishment reader gets `200` and an empty list, since an order needs a
  registered case with a courtroom (#5.2); the accused of a draft gets
  `404 E00105`.
- **OR-6, tests** (0040 #10):
  - `apps/orders/tests/test_access.py`, the matrix test of the table: each
    `✓` passes and each `✗` gets its row's status and code, with the Court
    column from `make_staff(*roles, court=…)`. Today `test_api.py` covers
    roles, the sibling courtroom and parties on signed orders, but not every
    row or profile: no accused-side, PoA or clerk caller, no witness, and no
    gate refusal.
  - Rule tests: an outsider and staff of another courtroom get `404` on
    create and on the cause-list column (OR-1); a citizen gets `403 E01016` on
    every collection (OR-2); the other side and a court reader get
    `403 E14030` on confirm-paid, on a triggered order and on one that is not
    (OR-3), and an advocate of the paying side as question 15 decides; a party
    gets `403` on the live view and the catalogue of a signed order (OR-8); the
    accused of a draft gets `404` on the case's orders (OR-5); a participant
    or advocate whose end or to date has passed gets `404` (OR-4, expected to
    fail until C-1); an establishment reader gets `200 []` for a case with no
    courtroom (OR-5); a superuser and an `is_staff` account with no court role
    get `404` on an order (A-10).
- **OR-7, naming** (0040 #10 isolation test): `permissions.is_staff(user,
  court_id)` is renamed `is_court_staff`. The isolation test 0040 #10 plans
  (not written yet) will look for `is_staff` reads outside `organizations`;
  the helper is a court-list check, not Django's flag, and its name should
  not need an exception.
- **OR-8, a readable order answers `403`, not `404`** (A-2).
  `GET orders/{id}/changes/` and `GET order-items/?order=` raise `NotFound`
  for anyone who is not court staff, so a party gets `404 E00105` on a signed
  order it reads through `GET orders/{id}/`. Both answer `403 E14019` to a
  caller `visible_order` lets see the order but who is not staff.

Files:
- `src/apps/orders/views.py`, `permissions.py` (OR-1, OR-2, OR-5, OR-8)
- `src/apps/orders/services/items.py`, `permissions.py`, `errors.py`, `views.py`, `src/apps/cases/selectors.py` (a live-participation selector) (OR-3)
- `src/apps/orders/permissions.py`, `services/bulk.py`, `views.py`, `tests/test_foundation.py` (OR-7, the rename)
- `src/apps/orders/tests/test_access.py`, `test_api.py` (OR-6)

---

## Design decisions

| # | Decision | Options | Direction |
| --- | --- | --- | --- |
| 1 | Text and data | one document generated from items / two parts worked separately | Two parts; nothing writes the text but the drafter, nothing compares them (`TXT-05`, `TXT-06`) |
| 2 | Order status | store each tab / store a status and derive tabs | Store `status` and `data_complete`; Pending-orders stages are derived (`PND-02`) |
| 3 | Order lifecycle | [`0011`](0011-case-workflows.md) workflow / service transition table | Service table — many orders per case, one fixed machine (as [`0023`](0023-hearings.md)) |
| 4 | Concurrent editing | last write wins / edit lock / optimistic versions | Optimistic, with separate text and data versions, so drafter and filler never collide (`DFT-02`); simultaneous typing is the build team's call (`Q-12`) |
| 5 | Rich text | editor JSON / sanitised HTML | Sanitised HTML on an allow-list — renders straight into the PDF |
| 6 | Page and PDF | client preview + server PDF / one renderer | One server renderer for both (`ORD-13`) |
| 7 | Catalogue | constants in code / business rules / models | Models seeded from TOML by the `seed` command (no data migration) and edited in admin; availability that needs case facts in handlers |
| 8 | Item workflows | orders calls each module / modules register handlers | Registered handlers; orders imports no consumer module |
| 9 | Next hearing outside a hearing | separate Scheduling item / next hearing with derived item | Next hearing on the order; the Scheduling or Rescheduling item follows from it (`ORD-08`) |
| 10 | Date before triggering | stored on the order only / held in hearings | Held as a `PROVISIONAL` hearing in [`0023`](0023-hearings.md) from the moment it is set (`NXT-10`) |
| 11 | Triggering | inline / outbox of runs | Runs written in the trigger transaction, executed by one idempotent actor in catalogue order |
| 12 | Failed hearing confirm | stop everything / carry on / block dependants | Block later steps until it succeeds; validate the date at send, sign and complete to make it rare |
| 13 | Case stage | orders writes it / events | Events through [`0011`](0011-case-workflows.md) (`PUB-05`) |
| 14 | Learning of a signature | esign signal / client confirm | Client confirm, checked against the current signing file; a 0015 signal can call the same service later |
| 15 | Order number timing | at signature / at first signing attempt | First attempt — the number must be on the PDF that is signed |
| 16 | Fill-order-data task on first send with complete data | always open / open only if incomplete | Only if incomplete; a re-send resets completion and opens it (`SND-08`) |
| 17 | Permissions | staff titles / court roles per courtroom | Court roles per courtroom (`court-roles.md`) |
| 18 | Order type | a flag per state / a table of types | `OrderType` rows per state, carrying what each type changes, so a state adds a type with no code (`OTY-04`) |
| 19 | Gujarat Roznama of a normal order | a second order / a field on the order / its own row | Its own row, `OrderRoznama`: it has its own number, signature and PDF, and signing it triggers nothing (`RZN-`) |
| 20 | Where the next hearing is entered | court setting / one value, two places | One value per order, written from the order or the cause list (`PLC-04`); the setting is gone |
| 21 | Live drafts | WebSocket / polling with versions | Polling `/changes/` with an `ETag`, as [`0023`](0023-hearings.md) does; push later (`DFT-02`) |
| 22 | Templates (once shortcuts) | per courtroom / per person; a feature per screen / one feature | Per person, scoped by case type and by the screen it was created on, in one model every screen that has templates reuses (`TMP-03`, `TMP-13`, `TMP-14`, `TMP-17`–`TMP-19`) |
| 23 | Reading layer | not modelled / modelled now | `READER` source and `confirmed` flags now, so it needs no migration (`ITM-12`) |
| 24 | A process item's hearing | `ctx.hearing_id` / the handler reads the case's next hearing / `ctx.listed_hearing_id` | `listed_hearing_id`, worked out by this module from its own `HEARING` step: the order's own hearing has just been held, and [`0023`](0023-hearings.md)'s `next_hearing` returns it while it is still in progress (`PRC-06`) |
| 25 | A field mandatory only on a condition | a conditional rule in `field_schema` / the handler's check | The handler's, in `validate(complete=True)`, with its own code (`E12020`): the owning module already enforces it, and one check reports it once. Where a field is both catalogue-mandatory and the handler's (a warrant's type), the handler's problem replaces `REQUIRED` |

---

## Open questions

1. What are the order and Roznama number formats, and is each per courtroom, per case or per establishment? `case-numbers.md` covers neither.
2. Which DSC signing module will sign orders in bulk (`SGN-03`, `SGM-02`), and should it share a provider contract with [`0015`](0015-cdac-esign.md)?
3. Is a cost payable to a complainant or accused collected through the system, or confirmed like witness batta?
4. Which case outcome does *Judgement* record — convicted or acquitted — and where is it entered, since the item has no fields (`case-lifecycle.md` `OQ-2`)?
5. The cognizance presets carry *Scheduling of hearing*; this spec makes the next hearing the source and derives the item. Is that the intended reading of `ORD-08` and `ORD-09`?
6. Does *Referral of case to ADR* take the case off the list and cancel its open hearings, given a case can come back from ADR (`order-template-catalogue.md`, combination notes)?
7. When the hearing step fails at triggering (the held date became a holiday after signing), who fixes it, and how is it shown to the court?
8. Does each court get its own catalogue, or edit the system default ("system default or set up by the court", `order-generation.md` §1.3)?
9. Who may edit the title and link documents — order drafter only, or also order data filler?
10. Should the order signer be offered an unsigned preview PDF, or is the page enough (`ORD-13`)?
11. Simultaneous editing (`Q-12`): this spec proposes that the draft opens read only for everyone except the person who saved the text in the last few seconds, as the PRD suggests. Is that acceptable to the build team?
12. A bulk next hearing on a listing not yet started creates its draft (`PLC-05`). Is that intended, or should the value be held on the hearing until its order is drafted?
13. *Sign Roznama* is not in the Pending Tasks master table. Should it be a task of its own, or covered by *Sign order*?
14. In Gujarat, does a Roznama-type order also go into the list of Roznamas only once triggered, or from when it is signed?
15. Who on the paying side may confirm a witness batta paid: only its parties (today), or also their advocates and, for the complainant side, a filer who is not a party? `ROLE-07` lets an advocate pay, and the batta is paid outside the system (*Access*, OR-3).

---

## Out of scope

* Cause list generation, hearing controls, attendance marks, the court calendar.
* The workflows of processes, applications, bail and document submission, beyond calling their handlers.
* Kerala's A-Diary register, entry editing and A-Diary signing.
* DSC and batch signing.
* The reading layer that suggests order items and fills fields from text (`ENH-02`).
* Compressed PDFs (`ENH-01`).
* The *Data flags* tab.
* Notification copy.
* Sharing templates, choosing their screens, variables in the order text's templates, and the Additional details templates of e-filing and bulk filing (`templates.md` §4, `TMP-06`–`TMP-08`, `TMP-13a`, `TMP-18`–`TMP-20`).
* Real-time push for live drafts.
* Linking a correcting order to the order it corrects (`PUB-06`).

---

## Implementation notes

What was built, where it differs from the text above, and what is left. The spec
above is unchanged where the build follows it.

### Changes made to this spec

* **Renumbered** from 0025 to 0039: 0025 is the data seeding command, and 0033, 0037 and 0038 are held by specs on other branches.
* **Seeding, not migrations** (#3.11): the catalogue, order types and combination rules are TOML under `data/seed/core/orders/`, registered as `SeedSpec`s and loaded by `manage.py seed`.
* **Error domain `14`**, not `11`: `11` is `apps.core` (`E11001` exists); `12` and `13` are claimed by specs 0028 and 0033.
* `OrderItemCombinationRule.code` is added as the seed's natural key.
* **Process items follow [`0028`](0028-warrant-and-summons.md) #5.1** (#6.2, #6.3, #10.2): one `recipients` field with an entry per person plus the item's other fields, replacing the flat `party_names` and `party_taking_steps`; *Issue of warrants* gains `warrant_type`, `bond_amount` and `sureties` and *Issue of notice* a `notice_type` of `DELAY_CONDONATION` (catalogue #10, #12); *Issue of miscellaneous process*'s `process_type` is `process_type_detail`. New input `INTEGER`; a conditional mandatory rule is the handler's (decision 25).
* **`ItemContext.listed_hearing_id`** (#1.2, #9.3, decision 24): the hearing a process is linked to (`PRC-06`).
* **A handler's own error code is kept** in `E14011` and `E14012` responses and in an item's `problems` (#1.2, #11.6).
* **Shortcuts are templates** (#3.6, order-generation v8.16 §5.1, `templates.md`): `OrderShortcut` is `TextTemplate`, its `scope` is `screens`, set by the server; `case_type` is added; `/shortcuts/` is `/templates/`; `E14018` is `TEMPLATE_NAME_TAKEN` (unreleased, same number). Blanks (`SHC-03`) are gone. The order detail's `case` carries `case_type`.
* **Court roles per courtroom through [`0029`](0029-court-roles.md)** (#2.1, `RLE-02b`): orders declares its court actions (`apps/orders/court_actions.py`) and `hearings.set_next` is declared by hearings; access is read with `apps.organizations.selectors` at the order's courtroom, and reading is the courtroom's list (`is_court_reader`). The Django-group placeholder, which made a role holder act in every courtroom of the establishment, and the `ORDER_DRAFTER` / `ORDER_SIGNER` groups are gone. The order tasks name the court action whose holders get them.
* **Application action** (#3.3, #3.4, #5.2; catalogue rev 22, order-generation v8.8 `ITM-04`): one `APPLICATION_ACTION` item replaces the four withdrawn application items, rule 4 is one per application, and the `APPLICATION` preset takes no action ([`0033`](0033-applications.md) #8.1).
* **Application action wired** (#1.2, #3.3, #6.1, #6.3, #9.3; issue #366): `apps.applications` registers its handler, replacing the placeholder; the item's fields are `ALC-38`'s questions, with input `BOOLEAN` and the `asked_when` hint; handlers gain `asked`, and `ItemContext` gains `order_date` and `moves_hearing_id`; `unavailable_reason` is `NO_PENDING_APPLICATION` with no application pending; `selectors.live_items_targeting` feeds 0033's `pending_order`, counting a triggered order whose item step has yet to run; `orders.W002` warns while a withdrawn application item is still active.
* **States** (#3.3, #6.1; catalogue rev 25): `OrderItemType.states`; the *Long pending register* items are Kerala's only.
* **Editor markup** (#5.3, `ORD-13`): `b`, `i` and `div` are rewritten to `strong`, `em` and `p` before sanitising.
* **Live view** (#5.4): `If-None-Match`, order data only when it changed, a body built for the poll, per-user throttles.

### Built as specified

Every model, the lifecycle table, drafting with presets, text sanitising (`nh3`) and the single renderer for page and PDF, the catalogue with availability and combination rules, order data with defaults and completion checks, the next hearing held through `apps.hearings`, send / move back / sign (Aadhaar e-sign, idempotent confirm checked against the current signing file) / mark complete / trigger exactly once under the order lock, numbering, the Gujarat Roznama, runs written in the trigger transaction and executed by an idempotent actor with blocking and retry, Pending orders and counts, the case's orders, diary entries, bulk items / text / next hearing, templates, the live-view poll, the `ORDER` e-sign authorizer, admin, `E14001`-`E14029`, and `order_status_for_hearings`. The row-lock guarantees (#12.5) are tested on PostgreSQL only.

### Divergences

| Area | Spec | Build | Why |
| --- | --- | --- | --- |
| Arrays | `ArrayField` for `OrderType.preselect_from`, `TextTemplate.screens` | `JSONField` lists; template screens filtered in Python | local tests run on SQLite (`AGENTS.md`) |
| Extra fields | — | `Order.next_hearing_held`, `Order.text_saved_by/at`, `OrderType.diary_entry_in_a_diary` | whether a hold exists; the live view's `editing`; Kerala's A-Diary path versus Punjab & Haryana's fixed Summary after triggering (#6.6) |
| Combination rule 2 | one rule, kinds `EXCLUSIVE` and `NO_REPEAT` | two rows, one per kind | a rule has one `kind`; `NO_REPEAT` is checked first so a repeat reads "twice" |
| Handler contract | `ItemContext` of six fields; `unavailable_reason` returns text | adds `item_id` and `source`; returns `(code, message)` | the reason needs a code (#6.1); some items depend on who adds them |
| Scheduling / Rescheduling items | Rescheduling available outside a hearing when a hearing is scheduled | only the system adds them, from the next hearing; a person gets `E14008 FOLLOWS_NEXT_HEARING` | question 5 read as proposed: one source for the date |
| Cognizance, Long Pending Register | `order_context` and the workflow stage | read from the case's own triggered orders | no `apps.workflows`; `Case` has no such flags |
| `apps.cases` contracts | `order_context`, `case_documents`, `state_code`, `delay_applicable`, `record_outcome` | first four added as selectors; `order_context` has no *joined* or *examined* flags, so a process item's default recipient follows `AUT-05` only (the accused, where there is exactly one) and never `AUT-06` (the one unexamined witness once the accused has joined); `state_code` is `tenant.state_code`; `delay_applicable` reads the filing's `condonation_reason`; `record_outcome` is a stand-in | not modelled yet |
| Court roles | `apps.organizations.selectors.court_roles` returning roles | court actions through `apps.organizations.selectors.actions_of` ([`0029`](0029-court-roles.md)); `hearings.set_next` and `hearings.mark_attendance` declared in `apps/hearings/court_actions.py` | 0029 checks actions, never roles |
| Pending tasks, stage events | `apps.workflows` | `ports.py`: logged only; stage events also sent as `case_stage_event` | `apps.workflows` does not exist |
| Process, bail, withdrawal-from-application handlers | registered by their modules | placeholders that fail with `HANDLER_MODULE_NOT_AVAILABLE` and warn with `orders.W001`; a real handler replaces a placeholder | those modules are not built |
| Move reason at confirm | `PARTY_APPLICATION` when the order accepts an Advance / Postpone application | always `JUDICIAL_DIRECTION` / `COURT` | needs the applications module |
| `apps.hearings` | `listing.hold ...` only | adds `listing.detach_order`, `selectors.scheduled_hearing`, `get_hearings`, `attendance_lines`, and `started_at` / `order_id` on `HearingRef` | a discarded order must free its hearing; list rows are batched |
| Cause-list column | 0023's `has_order` filter takes the stages | the selector exists; the filter is not wired | `apps.hearings` may not import `apps.orders` |
| E-sign methods | enabled methods may include DSC | a method other than Aadhaar e-sign is refused by `/sign/`; DSC modules call `signing.record_signed_file` | DSC signing does not exist (question 2) |
| Signer designation | from the role (`RLE-08`) | `Magistrate` | no designations yet |
| Field values | `MASTER` lists and `PROCESS_RECIPIENTS` checked by the owner | `MASTER` is checked for shape only. Until `apps.processes` registers its handler, a placeholder checks that each recipient is a party or witness of the case, and at completion that each has a channel and that a bailable warrant has its bond amount and sureties and a non-bailable one neither, with short codes (`NOT_IN_CASE`, `REQUIRED`, `NOT_ALLOWED`); its `execute` fails with `HANDLER_MODULE_NOT_AVAILABLE` | no master-data store; `apps.processes` not merged |
| Esign tests | — | generic payloads use entity type `OTHER` | `ORDER` now has a real authorizer |

### Open follow-ups

* **PRDs ahead of this spec.** The repo's `PRDs/` are v8.3; this spec cites v8.6, and v8.16 for §5.1 *Templates*; `origin/prds` is v8.16, with catalogue version 32. Not yet reflected: v8.11's `ORD-09`, which leaves when each item is offered to the catalogue's new *Logic* column (catalogue 26); catalogue 28–32's evidence-marking and witness-number items #28–#31; and the rest of v8.7–v8.15. v8.8's *Application action* (catalogue #27) and catalogue 25's *States* are seeded, and [`0033`](0033-applications.md)'s handler answers #27's questions. v8.7 and v8.9 (cause-list latency, load counts by purpose) belong to hearings.
* **Access changes OR-1 to OR-8** (*Access*): `404` for a hearing or case the caller cannot read on create and the cause-list column, the court-collection gate, the witness batta's side check and code, who reads the case's orders, the matrix test, a rename, and `403` for a party on the live view and catalogue of a readable order.
* Replace each stand-in in `ports.py` when its module lands, and register the real handlers from `AppConfig.ready()`.
* **The processes handler** ([`0028`](0028-warrant-and-summons.md)), when it registers: pass `ctx.listed_hearing_id` to `start_from_order_item` as the round's hearing and drop its fallback to `next_hearing(case)`, which returns a hearing still in progress; return its refusals from `validate()` as `Problem`s with its own codes instead of raising on the first one; agree the notice type code `DELAY_CONDONATION`.
* **Templates move to a module of their own** before e-filing and bulk filing use them for Additional details (`TMP-18`, `TMP-19`): those modules cannot import `apps.orders`. That module's spec owns variables, filling them and reporting the unfilled (`TMP-06`–`TMP-08`, `TMP-20`), the filer's default template (`TMP-13a`), its own API and roles; this module keeps the order text's checks on a template's body. One templates feature, not one per screen.
* **Re-seeding** never overwrites an item's `field_schema` (#3.11): a database seeded before the process items took their [`0028`](0028-warrant-and-summons.md) shape keeps the old fields until they are edited in admin or the rows are seeded afresh.
* Wire 0023's `has_order` filter to `selectors.order_status_for_hearings` through a registration in `apps.hearings`.
* The A-Diary calls `services.diary.set_entry_text`; it is ready and unused.
* DSC and bulk signing endpoints (#8.2), and the *Data flags* tab, are not built.
* PDF tables ignore `colspan` / `rowspan` (the HTML keeps them); the signature box is fixed at the foot of the last page.
* `TXT-02` lists, lettered lists and tables can only be used at the top level of the text: a list nested in a list item (a numbered list with lettered sub-items), or a list or table in a cell, is refused with `E14027`, as the PDF renderer draws items and cells as flat text.
* The *Cognizance* rule (`COGNIZANCE_TAKEN`) is checked when an item is added, as the catalogue's combination restrictions are (`ITM-07`). Two draft orders of one case that both hold *Cognizance* before either triggers can both trigger, and the second repeats the `COGNIZANCE_TAKEN` stage event; the PRDs fix no rule at trigger time (`CMP-04`, `CMP-05`).
* Open questions 1-14 above are unchanged and still open; 15 is added with *Access*.
