# Suggest order items from what the judge's order says

## Ticket Contents

### Description

**DRISTI**, built by **PUCAR**, is a platform that Indian district courts use to run cheque-dishonour cases under Section 138 of the Negotiable Instruments Act. It is being rolled out in Gujarat and Punjab & Haryana. Kerala already runs an earlier version.

After a hearing, the court issues an **order**. In DRISTI, an order has two parts:

- **The order text.** The order in words, as the magistrate dictates it and court staff type it. This is the legal record, and it is what the magistrate signs.
- **The order data.** The same decisions in structured form: a list of **order items** chosen from a catalogue (*Issue of summons*, *Issue of warrants*, *Cost*, *Dispose case*, *Judgement* and so on), each with its own fields (who the summons goes to, the bond amount, who pays the cost). This is what the system acts on. Once the order is signed, each order item starts its own workflow: a summons goes out, a payment task is created, the case is closed.

**The problem -** The two parts are filled in separately, and the order data is filled in by hand. Someone reads the finished order text, finds each order item in the catalogue and fills in its fields. Suppose the text says *"Issue bailable warrant against the accused for ₹10,000 with one surety"*. Someone still has to find *Issue of warrants*, choose *Bailable*, type 10000 and choose 1. A busy court issues 50 to 100 orders a day, so this is slow, repetitive, and easy to get wrong: an item can be missed, or the text and the data can end up saying different things.

**Your task -** Build a **reading layer** that reads the order text and suggests the order items the text calls for, with their fields filled in where the text states them. A person reviews and confirms every suggestion.

**The solution devised must be light.** Courts may not have the hardware to run AI models. The required solution has to run on an ordinary court computer, with little strain on the system: rules, patterns and lightweight NLP, with no GPU, and no paid service. You are welcome to *propose* how an AI approach could improve on it, but that proposal is optional.

### Where it happens

The **Order data** view of the order screen, in the **Items** card (refer to prototype in Wireframes/Mockups section).
On the left, the order text is shown read-only. On the right, the **Items** card has:

- a search across the catalogue,
- a *Likely at this hearing* list (in the prototype), which today
  only shows the items usually ordered for this hearing's purpose (for example,
  *Arguments* suggests *Referral of case to ADR* and *Dispose case*).

Your suggestions replace this with a **Suggested** list of items found in the order text along with a clear notice that its items and their details were filled in automatically from the order text, and must be reviewed. The user may either 'Accept' or 'Dismiss' the suggested item. Accepting opens the item's existing fields dialog with the values read from the text already filled in. Saving that dialog is the person's confirmation. Dismissing removes the suggestion, and it does not come back when the same text is read again.

### Rules your feature must follow

These come from [`order-generation.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/order-generation.md) and are not up for change in this ticket.

1. **A person confirms everything** (`ITM-12`). Nothing you suggest becomes part of the
   order data until a person accepts it. A field you fill in is a proposal that the
   person can see and change.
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

The order text is finished before the order data is filled in, so suggestions do not need to update live as someone types but they do need to update again if the text has changed.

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
- [ ] **Show the auto-fill notice** The **Suggested** section says that its items and their details were filled in automatically and need review.
- [ ] **Accept or dismiss.** Accepting opens the item's existing fields dialog
  with the values read from the text already filled in. Saving that dialog is the
  person's confirmation. Dismissing removes the suggestion, and it does not come back when the same text is read again.
- [ ] **Keep it light and the engine pluggable.** Build the reader as a module with a clear interface (input: order text, case context and catalogue configuration; output: suggestions). The required engine runs on an ordinary court computer, with no GPU, no network and no paid service. Any other engine could be swapped in later without touching the screen.
- [ ] **Build an evaluation set and report.** Create a labelled set of at least 50
  sample order texts, each with the order items and field values it should produce, and
  report precision and recall for item detection and field filling.

### Expected Outcome

The person filling the order data opens **Order data** and finds the order items that the
order text calls for already waiting in **Suggested**, under a notice that they were filled in automatically, with their fields filled in from the text and the source words shown. They check each suggestion, accept or dismiss it, and add anything that was missed through the existing search.

What we expect to receive:

1. The reading module with its lightweight engine, covering suggestions and auto-filled data.
2. The feature built into the prototype's Items card, as a pull request to
   `pucardotorg/dristi-fe-design`.
3. The evaluation set and a short report: precision and recall, the cases where the engine fails, and how long it takes to read an order and how much memory it uses.
4. A short design note explaining how a new order item gets its matching configuration.
5. *(Optional)* A proposal for an AI approach, with its hardware needs.

### Acceptance Criteria

- [ ] On the prototype's order screen, an order such as *"Accused absent.
  Issue bailable warrant against the accused for ₹10,000 with one surety. Complainant to
  pay cost of ₹500 to the accused within two weeks."* shows *Issue of warrants*
  (Bailable, ₹10,000, 1 surety) and *Cost* (₹500, Complainant to Accused, with a date)
  in Suggested.
- [ ] The **Suggested** section opens with a notice that its items and their details were filled in automatically and need review.
- [ ] No suggestion is added to the order data without a person's action. The order text
  is never changed by the feature.
- [ ] A suggestion for an item the case cannot take, or one that would break a
  combination restriction, is either not offered or is shown with its reason, exactly as
  the screen already does for a person's choice.
- [ ] A party field is filled only where the case has exactly one candidate matching the
  text.
- [ ] Adding a new order item to the catalogue configuration with its phrases makes it
  detectable with no code change.
- [ ] The engine runs in the browser or on an ordinary computer with no GPU, and no paid service, and reads a typical order in under a few seconds.
- [ ] Results on the evaluation set are reported. Target: precision of at least 90% for
  order items, so that wrong suggestions stay rare. Recall is reported as it comes.
- [ ] Code follows the prototype repo's conventions (read its `CLAUDE.md` and existing
  tests), with unit tests for the reading module.

### Implementation Details

- **Start simple.** A phrase and pattern list per order item, with simple negation
  handling and extraction of amounts (₹10,000, Rs. 500, "ten thousand"), dates ("within
  two weeks", "on or before 15.01.2027") and party references ("the complainant", "the
  accused", "accused no. 2"), will likely cover most orders. Lightweight NLP libraries are fine where they stay within the limits above.
- **Context the reader can use:** the hearing's purpose, the case's parties (complainants,
  accused, witnesses), the order items already in the order, and the catalogue
  configuration with each item's fields and allowed values.
- **Out of scope:** the production app and the backend services, and checking for mismatch between order text and order data as any additional or modified data would be entered intentionally.
- **Language and legal terms.** Orders use Indian court English with many abbreviations
  ("NBW" for non-bailable warrant, "R/P" for registered post, "adjd." for adjourned,
  "Ld. counsel" for learned counsel). The mentors can help you build up this vocabulary.

### Mockups / Wireframes

- Live prototype: https://dristi-fe-design.vercel.app/employee/hearings/h-254/order . Click on the settings icon at the bottom of the expanded sidebar and ensure that the court is set to **PUNJAB AND HARYANA**  and that the user is working as **STENO/TYPIST**. Then switch to **ORDER DATA** tab at the top.
- How a suggestion and the auto-fill notice look is up to you. Keep to the prototype's existing components and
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

TypeScript, React / Next.js, rule-based text extraction and lightweight NLP. Optionally, knowledge of LLMs for the AI proposal.

### Mentor(s)

*(to be filled)*

### Complexity

Medium

### Category

Feature

### Sub Category

Frontend, NLP, Research

### TO BE PROVIDED

- Provide real order texts.
- A short domain primer. How a §138 case moves, what each hearing purpose means, who the parties are, and the courtroom abbreviations (NBW, R/P, PW-1, "Ld. counsel").
- The production plan. Contributors should still know where this would eventually live (frontend or a backend service), so the interface they design can carry over.
