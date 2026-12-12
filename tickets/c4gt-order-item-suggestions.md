# [DRISTI] Suggest order items from what the judge's order says

## Ticket Contents

### Description

**DRISTI** is a platform for filing and running cheque-dishonour cases (Section 138 of the
Negotiable Instruments Act) in Indian district courts. It is built by **PUCAR** and is
being rolled out in Gujarat and Punjab & Haryana, with Kerala already running an earlier
version.

At every hearing, the court produces an **order**. On DRISTI's order screen, an order has
two parts, filled by different people:

- **The order text.** The words of the order, typed by court staff (often dictated by the
  magistrate). This is the legal record, and it is what gets signed.
- **The order data.** A structured list of **order items** picked from a catalogue
  (*Issue of summons*, *Issue of warrants*, *Cost*, *Referral of case to ADR*, *Dispose
  case*, *Judgement* and so on), each with its own fields (who the summons goes to, the
  bond amount, the cost and who pays it). The order data is what the system acts on. Once
  the order is signed, each order item starts its own workflow: summonses are sent out,
  payment tasks are created, the case is closed.

Today, the person filling the order data reads the order text and picks every order item
and fills every field by hand. The text already says what is needed. If it reads
*"Issue bailable warrant against the accused for ₹10,000 with one surety"*, someone
still has to find *Issue of warrants*, choose *Bailable*, type 10000 and choose 1. A busy
court may have 50 to 100 such orders a day, so this is slow and repetitive, and it is
easy to miss an item.

**This ticket asks you to build the "reading layer"**: something that reads the order text
and suggests the order items it calls for, with their fields filled in from the text
where the text states them. A person always confirms every suggestion. How you read the
text is up to you, from simple keyword and pattern rules to an AI or LLM approach. A good
submission probably has a rules-based baseline and shows whether a smarter approach beats
it.

### Where it happens

The **Order data** view of the order screen, in the **Items** card (refer to prototype in Wireframes/Mockups section).
On the left, the order text is shown read-only. On the right, the **Items** card has:

- a search across the catalogue,
- a *Likely at this hearing* list (in the prototype), which today
  only shows the items usually ordered for this hearing's purpose (for example,
  *Arguments* suggests *Referral of case to ADR* and *Dispose case*).

Your suggestions replace this with a **Suggested** list with items found in the order text.
  
### Rules your feature must follow

These come from [`order-generation.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/order-generation.md) and are not up for change in this ticket.

1. **A person confirms everything** (`ITM-12`). Nothing you suggest becomes part of the
   order data until a person accepts it. A field you fill in is a proposal that the
   person can see and change. If your feature adds items to the order data
   automatically (stretch goal), they are shown as *unconfirmed*, and the order data
   cannot be marked complete while any item is unconfirmed.
2. **Never write into the order text** (`TXT-05`). The order text belongs to the person
   who typed it. Your feature only reads it.
3. **Follow the same rules as a person** (`ITM-03`, `ITM-07`). Some items cannot be
   offered on a given case (for example, *Cognizance* once cognizance has been taken),
   and some cannot stand together in one order (for example, *Judgement* and *Dispose
   case*). The prototype already enforces these. Your suggestions must go through the
   same checks, and must not get around them.
4. **Never guess a choice** (`VAR-03`). Fill a field only when the text clearly states it.
   If the text says "the accused" and the case has two accused, leave the party for the
   person to choose.
5. **The catalogue is not final** (catalogue `Q-1`). Order items, their fields and their
   names are still changing. The matching must be driven by configuration (for example,
   a phrase list or examples per order item), not hard-coded into the logic, so that
   adding or renaming an item does not need a code change.
6. **The text changes while people watch.** The order text is often typed live while
   the person filling the order data watches it (`DFT-02`). Suggestions should update as
   the text changes, without blocking typing. A suggestion that someone dismissed should
   not keep coming back for the same words.

### Goals

- [ ] **Read the order text and detect order items.** Detect at least these items:
  *Issue of summons*, *Issue of warrants*, *Issue of notice*, *Issue of proclamation*,
  *Issue of attachment*, *Bail*, *Cost*, *Witness batta*, *Referral of case to ADR*,
  *Dispose case*, *Judgement*, *Cognizance*, *Mandatory submissions and responses*.
- [ ] **Handle what the text does not order.** Negations and narration should not
  produce suggestions. Examples: *"No need to issue summons as the accused is present"*,
  *"The earlier warrant is recalled"*, *"Counsel prayed for an adjournment to file a
  bail application"*.
- [ ] **Fill fields from the text** where it states them. Examples: warrant type, bond
  amount and number of sureties; cost amount, who pays, who receives and by when; ADR
  mode; disposal type (Withdrawn, Settled, Dismissed and so on); judgement result.
- [ ] **Accept or dismiss.** Accepting opens the item's existing fields dialog
  with the values read from the text already filled in. Saving that dialog is the
  person's confirmation. Dismissing removes the suggestion.
- [ ] **Keep the engine pluggable.** Build the reader as a module with a clear interface
  (input: order text, case context and catalogue configuration; output: suggestions),
  so the rules-based engine and any AI engine can be swapped without touching the screen. 
- [ ] **Build an evaluation set and report.** Create a labelled set of at least 50
  sample order texts, each with the order items and field values it should produce, and
  report the precision and recall of each engine you build.

### Expected Outcome

The person filling the order data opens **Order data** and finds the order items that the
order text calls for already waiting in **Suggested**, with their fields filled in from
the text and the source words shown. They check each suggestion, accept or dismiss it, and
add anything that was missed through the existing search. Picking items by hand becomes
checking them.

What we expect to receive:

1. The reading module, with a rules-based engine and, if you choose, an AI engine behind
   the same interface.
2. The feature built into the prototype's Items card, as a pull request to
   `pucardotorg/dristi-fe-design`.
3. The evaluation set and a short report: precision and recall per engine, the cases
   where each engine fails, and for any AI engine its speed and cost per order.
4. A short design note explaining how a new order item gets its matching configuration.

### Acceptance Criteria

- [ ] On the prototype's order screen, typing an order such as *"Accused absent.
  Issue bailable warrant against the accused for ₹10,000 with one surety. Complainant to
  pay cost of ₹500 to the accused within two weeks."* shows *Issue of warrants*
  (Bailable, ₹10,000, 1 surety) and *Cost* (₹500, Complainant to Accused, with a date)
  in Suggested, each with its source words shown.
- [ ] No suggestion is added to the order data without a person's action. The order text
  is never changed by the feature.
- [ ] A suggestion for an item the case cannot take, or one that would break a
  combination restriction, is either not offered or is shown with its reason, exactly as
  the screen already does for a person's choice.
- [ ] A party field is filled only where the case has exactly one candidate matching the
  text.
- [ ] Adding a new order item to the catalogue configuration with its phrases makes it
  detectable with no code change.
- [ ] Suggestions update within about a second of the text changing, and typing never
  waits for them.
- [ ] The rules-based engine runs with no network access and no paid service.
- [ ] Results on the evaluation set are reported. Target: precision of at least 90% for
  order items, so that wrong suggestions stay rare. Recall is reported as it comes.
- [ ] Code follows the prototype repo's conventions (read its `CLAUDE.md` and existing
  tests), with unit tests for the reading module.

### Implementation Details

- **Start simple.** A phrase and pattern list per order item, with simple negation
  handling and extraction of amounts (₹10,000, Rs. 500, "ten thousand"), dates ("within
  two weeks", "on or before 15.01.2027") and party references ("the complainant", "the
  accused", "accused no. 2"), will likely cover most orders. Then try whether an NLP or
  LLM approach does better on the cases the rules miss.
- **Context the reader can use:** the hearing's purpose, the case's parties (complainants,
  accused, witnesses), the order items already in the order, and the catalogue
  configuration with each item's fields and allowed values.
- **Out of scope:** the production app and the backend services;
  checking or warning about differences between the order text and the order data.
- **Language and legal terms.** Orders use Indian court English with many abbreviations
  ("NBW" for non-bailable warrant, "R/P" for registered post, "adjd." for adjourned,
  "Ld. counsel" for learned counsel). The mentors can help you build up this vocabulary.

### Mockups / Wireframes

- Live prototype: https://dristi-fe-design.vercel.app/employee/hearings/h-254/order . Click on the settings icon at the bottom of the expanded sidebar and ensure that the court is set to **PUNJAB AND HARYANA**  and that the user is working as **STENO/TYPIST**. Then switch to **ORDER DATA** tab at the top.
- How a suggestion looks is up to you. Keep to the prototype's existing components and
  the PUCAR design system (`pucardotorg/dristi-design-system`).

### References and Reading
- Order generation PRD, especially §6.1 (`ITM-01`, `ITM-02`, `ITM-03`, `ITM-07`, `ITM-12`)
  and §16 (`ENH-02`):
  [`order-generation.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/order-generation.md)
- Order item catalogue: every order item, its fields, the combination restrictions and
  the likely items for each hearing purpose:
  [`order-template-catalogue.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/order-template-catalogue.md)

- Prototype source: https://github.com/pucardotorg/dristi-fe-design (Next.js,
  TypeScript). The relevant code is in `apps/dristi-app/src/`:
  - `components/employee/order-items.tsx`: the Items card, including the suggested list
  - `components/employee/order-item-fields.tsx`: the fields dialog for an order item
  - `lib/employee/order-templates.ts`: the catalogue as the prototype holds it, and
    `likelyTemplatesFor` (today's hearing-purpose suggestions)
  - `lib/employee/order-composer.ts`: order items, their values and the
    mandatory-field check

---

### Product Name

DRISTI

### Organisation Name

PUCAR

### Domain

Justice / Courts (GovTech)

### Tech Skills Needed

TypeScript, React / Next.js, NLP (rule-based text extraction), and optionally LLMs and
structured output

### Mentor(s)

*(to be filled)*

### Complexity

Medium (rules-based engine plus prototype integration). High with the AI engine

### Category

Feature

### Sub Category

Frontend, AI / NLP, Research

### TO BE PROVIDED
- Provide real order texts. 
- The catalogue in a form code can read. The catalogue is a markdown table in a PRD. The prototype keeps its own copy (order-templates.ts, order-config-templates.ts), and part of it still uses an older model of the catalogue. Contributors need to know which copy to build against, and whether it matches the PRD.
- A short domain primer. How a §138 case moves, what each hearing purpose means, who the parties are, and the courtroom abbreviations (NBW, R/P, PW-1, "Ld. counsel").
- The production plan. Contributors should still know where this would eventually live (frontend or a backend service), so the interface they design can carry over.
