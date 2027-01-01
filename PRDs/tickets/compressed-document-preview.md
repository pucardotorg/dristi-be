# Open case documents quickly, even on a slow network

## Ticket Contents

### Description

**The problem**

DRISTI is a platform for filing and running cheque-dishonour cases under §138 of the
Negotiable Instruments Act in Indian courts. Everyone on a case reads its documents: the
cheque, the bank's return memo, the legal notice, an affidavit.

- **In court,** the judge and court staff pull up documents as the hearing moves.
  Hearings move fast, often a few minutes a case, and a document that takes a long time
  to open holds up the court.
- **Advocates and litigants** check the same documents to prepare for a hearing, follow
  what has been filed, or look something up during the hearing itself. Many do this on a
  phone, away from a good connection. If documents are slow to open, they put off
  checking them, or can't check them at all.

Many of these documents are large. DRISTI deliberately sets no limit on upload size,
because a limit makes filing harder for people who can't easily shrink a file. So the
case file fills with scanned PDFs and phone photos that can run to tens of megabytes.
Court networks are often slow or unreliable, and so are the mobile connections of the
advocates and litigants who read the same documents.

**What we want**

When someone opens a document, they see it quickly, even on a slow connection. To do
this, the platform shows a **lighter version of the document** by default. When the
lighter version isn't good enough, because a signature, a stamp or a small figure on a
cheque isn't clear, the reader can switch to the **original** with one click.

**Who reads documents, and where**

Every case is seen from two sides, with slightly different screens
([`view-case.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/view-case.md) §1, §2.1):

| Side | Who | Where documents are opened |
|---|---|---|
| Court side | Judges and court staff | The case's **Case File** and **Documents** sections, and the case file panel beside the order during a hearing |
| Citizen side | Advocates, litigants, clerks and others on the case | The case's **Case File** and **Documents** sections |

**What we know about the documents**

- Most are scanned PDFs, or photos of paper documents taken on a phone. Some are PDFs
  made directly from a computer.
- Documents can be in English or regional languages.
- Many documents are digitally signed and modifying them in any way, even if the changes are not visible, renders the signature invalid.
- What a court looks at closely: the amount and date on a cheque, signatures, bank stamps
  and seals, the return reason on the memo, dates on postal receipts.
- ID cards are filed with the complaint and can show an Aadhaar number.

**The front end already exists.** The new version's front end is
[`pucardotorg/dristi-fe-develop`](https://github.com/pucardotorg/dristi-fe-develop). It
already has a shared document viewer, used in the case file on both sides. On the front
end, this ticket adds a label and a "View original" control to that viewer, using the
[DRISTI design system](https://github.com/pucardotorg/dristi-design-system).

### Goals

- [ ] Documents open quickly, even on a slow network: for the court during a hearing, and
      for advocates and litigants checking their case, including on a phone
- [ ] Readers can always get to the original document, in one click
- [ ] Nothing a court relies on is lost, changed or exposed to people who shouldn't see it
- [ ] Documents already on the platform benefit too, not only new uploads

### Expected Outcome

A judge opens a large scanned document during a hearing and can read it within a few
seconds, instead of waiting for the whole file. An advocate on a phone, or a litigant
checking what the other side has filed, can do the same on a weak mobile connection.

The viewer makes clear that this is a lighter version for
example *"Compressed preview · View original (38 MB)"*. Anyone who needs to look closer
can press "View original" to see the original in the same place. Documents that are
already quick to open show as they are, with no label.

### Acceptance Criteria

**Speed**

- [ ] On a slow network, a large document opens noticeably faster than it does today. The
      target is agreed with the mentors at the start, and the contributor shows before
      and after timings on a slow connection, on a computer and on a phone, using a test
      set of anonymised documents that the mentors provide
- [ ] Uploading is no slower than today, and an upload never fails because of this
      feature. If a lighter version can't be made, the original is shown
- [ ] Lighter versions work for every file the platform stores, not only the documents
      uploaded at filing. Today the back end serves only those, but orders, applications
      and later submissions will be served as they are built, and they must get a
      lighter version without more work

**What the reader sees**

- [ ] The lighter version is shown by default wherever a document is opened from the case
      file or the Documents section, on the court side and the citizen side
- [ ] The viewer shows clearly that this is a lighter version, and offers "View original"
      with the original's file size
- [ ] "View original" opens the original in the same viewer, and the reader can switch
      back
- [ ] A lighter version is only shown when it makes a real difference to how fast the
      document opens. Every lighter version adds a label and a step between the reader
      and the original, so it has to be worth it
- [ ] The label and the control are added to the existing shared viewer, so every place
      that uses it gets them. They use design system components only; if the design
      system lacks something, raise it with the mentors rather than building around it
- [ ] Works on desktop and mobile browsers, and with a keyboard and a screen reader

**Nothing the court relies on is lost**

- [ ] In the lighter version, everything a court looks at stays readable: amounts, dates,
      signatures, stamps, handwriting, in every language above. Mentors check this side by
      side on the test set
- [ ] Nothing reads differently from the original: no character, figure or word may change
- [ ] Colour is kept. A blue signature or a red stamp is how a reader tells an original
      from a photocopy
- [ ] Text that can be selected, searched or copied in the original still can in the
      lighter version
- [ ] Every page of the original is in the lighter version, in the same order

**The original stays the document of record**

- [ ] The original is never changed or replaced. It is kept exactly as uploaded
- [ ] Every download uses the original: one document, several, or the whole case file,
      whether as separate files or as one PDF (`case-file.md` `CFL-26`, `CFL-14`,
      `CFL-15`). Downloaded files must keep their digital signatures valid (`CFL-14`)
- [ ] The complaint PDF, which includes the documents uploaded with it, is built from the
      originals ([`efiling.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/efiling.md) §16.7)
- [ ] For a digitally signed document, the reader is told that the signature can only be
      checked on the original, and any signature check uses the original
- [ ] The document number the user sees stays the original's (`view-case.md` `DOC-15`)

**Access and privacy**

- [ ] Whoever can't see the original can't see its lighter version. In particular:
  - ID cards are visible only to the court, never to the accused side (`efiling.md` §14)
  - a document the court has hidden is withheld from everyone except holders of the
    Document hider role (`case-file.md` `CFL-35`, `view-case.md` `DOC-23`)
- [ ] No ID card number is read, extracted, stored separately or displayed outside the
      document itself (`efiling.md` §14)
- [ ] No extra copies of documents are left anywhere else, such as temporary files or logs

**Existing documents**

- [ ] Documents uploaded before this feature also get a lighter version, where it is
      worth having

**After launch**

- [ ] The platform records how often readers press "View original", by type of document,
      so the team can see where the lighter version isn't good enough

**Out of scope:** limiting upload size; changing or deleting original documents.

### Background reading

The PRDs are the source of truth for how the product behaves:
https://github.com/pucardotorg/dristi-be/tree/prds/PRDs. For this ticket:

- [`case-file.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/case-file.md): §3.2 viewing a document,
  §5 downloading, `CFL-35` hidden documents
- [`view-case.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/view-case.md): §2.1 court side and
  citizen side, §6 Case File, §10 Documents
- [`efiling.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/efiling.md): §14 documents uploaded at
  filing (ID cards, Aadhaar), §16.7 documents appended to the complaint PDF
- [`document-submission.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/document-submission.md):
  `DSB-27`, formats and size limit for uploads

### Implementation Details

The approach is yours to propose. Before building, write up how you plan to make the
lighter version, how you'll decide when it's worth making, and how you'll check that
nothing a court relies on is lost, and agree it with the mentors. 

### Mockups / Wireframes

The prototype shows the viewer this feature will work on. On the court side: open
[a hearing's order page](https://dristi-fe-design.vercel.app/employee/hearings/h-254/order)
and open any document under **Case file**. For the litigant and advocate side, see
[a case's case file](https://dristi-fe-design.vercel.app/cases/c-1001?section=case-file).

---

## Product Name

DRISTI

## Organisation Name

PUCAR

## Domain

Justice / Courts

## Tech Skills Needed

- **Back end:** file processing, PDF and image handling, background jobs *(language and
  framework to be confirmed against the back-end repository)*
- **Front end:** React and TypeScript (Next.js), working within an existing design system

## Mentor(s)

*(to be filled in)*

## Complexity

Medium–High

## Category

Backend, Frontend, Performance

## Sub Category

File handling, Document viewer
