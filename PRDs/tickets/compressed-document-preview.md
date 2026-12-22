# [C4GT] Compressed previews of large case documents, with the original one click away

## Ticket Contents

### Description

DRISTI is a platform for filing and running cheque-dishonour cases under §138 of the
Negotiable Instruments Act in Indian courts. Advocates and litigants upload documents
when they file a case and as it goes on: the dishonoured cheque, the bank return memo,
the legal notice, postal receipts, ID cards, affidavits, evidence. Court staff and judges
read the same documents on the case.

DRISTI sets no limit on the size of an uploaded file. That is deliberate: a size limit
makes filing harder, and many uploads are phone photos or scanned PDFs that users can't
easily shrink. But a scanned 40-page PDF at full resolution can run to tens of megabytes,
and every time someone opens it, the whole file is fetched and rendered. On a court's
network, or an advocate's phone, documents become slow to open, and the load on storage
and bandwidth grows with every large upload.

This ticket adds a **compressed copy** of each large document, made after upload and
shown by default when the document is opened, so it opens quickly. The **original is
never changed or replaced**. The viewer can switch to it with one click whenever the
compressed copy has lost detail that matters.

**Where documents are opened.** Every case is seen from two sides, with different
screens ([`view-case.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/view-case.md) §1, §2.1):

| Side | Who | Where documents are opened |
|---|---|---|
| Court side | Court staff and judges, by role | The case's **Case File** section and **Documents** section |
| Citizen side | Advocates, litigants, clerks and others on the case | The same two sections, with the citizen-side screens |

The Case File holds every document on the case, numbered in the state's order
([`case-file.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/case-file.md)). Every document in it can
be viewed as a PDF (`CFL-21`). The Documents section lists the documents that have no
section of their own and lets the user open any one of them (`view-case.md` `DOC-06`).
Both sections, on both sides, must get the compressed preview and the "View original"
option. The behaviour must be the same everywhere; only the look may differ.

**The viewer already exists.** The front end of the new version is built in
[`pucardotorg/dristi-fe-develop`](https://github.com/pucardotorg/dristi-fe-develop),
which already has a shared document viewer used across the app, including in the case
file. On the front end, this ticket only adds the "Compressed preview" label and the
"View original" control to that viewer, using components from the
[DRISTI design system](https://github.com/pucardotorg/dristi-design-system). It does not
build a new viewer.

### Goals

- [ ] Make a compressed copy of each uploaded document that can be made meaningfully
      smaller, without blocking or slowing the upload, and without losing detail a court
      relies on
- [ ] Show the compressed copy by default when a document is opened from the Case File or
      Documents section, on the court side and the citizen side
- [ ] Let any viewer switch to the original with one click, and back
- [ ] Keep the original as the document of record: downloads, the generated complaint PDF
      and any signature check always use the original
- [ ] Make compressed copies for documents already on the platform (a one-off backfill job)

### Expected Outcome

A user opening a large scanned document sees it in a few seconds instead of waiting for
the full file. It is labelled as a compressed preview with the original's size, for
example *"Compressed preview · View original (38 MB)"*. Clicking "View original" loads
the original in the same viewer. Small documents, and documents that don't compress
usefully, open as they are, with no label.

### Acceptance Criteria

**Two steps, not a file-size threshold**

A file's size says little on its own: a 2 MB, 60-page born-digital PDF may already be
light, while a 2 MB photo of one cheque is heavy. So there is no size threshold. Every
document goes through two steps, and the result is kept only if it is meaningfully
smaller (see *Checking the result*).

- [ ] Compression runs in the background after upload. The upload succeeds, and the
      document can be opened (as the original), before the compressed copy exists
- [ ] Supported types: PDF (including scanned, image-only PDFs) and common images (JPEG,
      PNG). 

**Step 1: lossless clean-up of every PDF**

Born-digital PDFs often carry bloat that can be removed without changing anything shown
on screen. This step runs on every PDF, on every page.

- [ ] The clean-up removes or shrinks only what doesn't change what is shown:
  - fonts embedded in full where only some characters are used (subset them), and the
    same font embedded more than once (keep one)
  - the same image or resource stored more than once, such as a bank's letterhead or
    logo repeated on every page (keep one)
  - old versions of content left behind by earlier saves, and objects nothing uses
  - content and file structure stored uncompressed or poorly compressed (recompress
    losslessly)
  - page thumbnails, data private to the program that made the file, document metadata
    (the original keeps it) and embedded JavaScript
- [ ] The clean-up never removes annotations, form field values, visible layers or files
      attached inside the PDF. They can be part of what the document says, or evidence
- [ ] Each page shows the same text, in the same place, before and after. Text that can
      be selected, searched or copied in the original still can, and gives the same
      characters

**Step 2: lossy compression of heavy images**

The decision is made for each image, not for each page or file. An image can be a whole
scanned page, a photo of a cheque, or a high-resolution logo on an otherwise text page.

- [ ] Each image inside a PDF, and each uploaded image file, is compressed only if it is
      **heavy**: its effective resolution is above 150 dpi, or it
      weighs more than a set amount (starting point: 250 KB for an image in a PDF; for an
      uploaded image file, over 2,000 px on the long side or over 500 KB)
- [ ] Images that are not heavy, and text and vector content, are left exactly as Step 1
      left them

**How much to compress images**

- [ ] The minimum resolution of a compressed image is **150 dpi**, for every document
      type. An image is never downsampled below it, and an image already at or below it
      is not downsampled

**Methods that are not allowed**

- [ ] **No lossy JBIG2**, or any other method that matches and reuses character shapes.
      It can swap similar-looking characters, turning a 6 into an 8, which is dangerous
      in a cheque amount or a date. Black-and-white content may only be compressed
      losslessly
- [ ] **No converting to grey or black-and-white.** Ink colour matters: a blue signature
      or a red stamp is how a reader tells an original from a photocopy
- [ ] **No upscaling**
- [ ] For PDFs, the page count, page order and page size of the compressed copy match the
      original, and any text layer is kept

**Checking the result before keeping it**

These checks apply to the result of both steps together.

- [ ] **Page by page:** each page of the compressed copy is compared with the original
      page at the size it is viewed, using a standard similarity score (SSIM; starting
      point: at least 0.95), and its text is compared with the original's (Step 1). A
      page that fails either check uses the original page in its place; the rest of the
      document is still compressed
- [ ] **Whole document:** the compressed copy is kept only if it is both at least **20%**
      smaller than the original **and** at least **200 KB** smaller (starting point). Otherwise it is thrown away and the original is shown. A clean export
      from a word processor will often save less than this and open as the original, as
      will small files, where even a large share saves too little to notice. *Every
      compressed copy breaks any digital signature in the viewer, adds a label, carries
      a small risk of lost detail and adds storage, so it must save enough to be worth
      it.*
- [ ] If compression fails, the failure is logged and the original is shown. A failure
      never blocks filing or viewing

**The original is untouched and stays the document of record**

- [ ] The original file is stored exactly as uploaded, byte for byte; its checksum before
      and after compression is the same
- [ ] The compressed copy is stored separately and linked to the original's file record.
      It never replaces the original's identifier anywhere: the document number the user
      sees (`view-case.md` `DOC-15`) stays the original's
- [ ] **Downloads use the original.** A single document, several documents, or the whole
      case file, whether as individual files in a zip or as a single PDF (`case-file.md`
      `CFL-26`, `CFL-14`, `CFL-15`). `CFL-14` requires each file to be downloaded *as it
      is held, so the digital signatures on it stay valid*
- [ ] **The complaint PDF uses the original.** E-filing appends each uploaded document to
      the complaint PDF as uploaded, without re-rendering it
      ([`efiling.md`](https://github.com/pucardotorg/dristi-be/blob/prds/PRDs/efiling.md) §16.7). The compressed copy
      must never be what gets appended
- [ ] **Signed PDFs.** Compressing a signed PDF breaks its signature. The preview of a
      signed document says the signature can only be checked on the original, and any
      signature check runs on the original
- [ ] Viewing a document **as data** (`CFL-21`, for documents generated from form data
      such as the complaint) is unchanged

**Viewing**

- [ ] On the court side and the citizen side, opening a document from the Case File or the
      Documents section shows the compressed copy by default, where one exists
- [ ] The viewer shows that it is a compressed preview, and a "View original" control with
      the original's file size
- [ ] "View original" loads the original in the same viewer, at the same page where
      possible, and the user can switch back
- [ ] The choice lasts for that document while the user stays on the case; it is not
      saved as a setting
- [ ] Works on desktop and mobile browsers; the control can be reached by keyboard and is
      labelled for screen readers
- [ ] The label and the control are added to the existing shared viewer
      (`DocumentPreview` in `apps/dristi-app/src/components/cases/document-preview.tsx`, so every place that
      uses it gets them. It is to be built only from design system components. No one-off styles or new components; if
      the design system lacks something needed, raise it with the mentors rather than
      building around it

**Access and privacy**

- [ ] The compressed copy has exactly the same access rules as its original. Two existing
      rules in particular:
  - **ID cards** filed with the complaint are visible only to the court, never to the
    accused side (`efiling.md` §14). Their compressed copies must be too
  - **Hidden documents.** A document hidden by the court keeps its place in the case file
    but its file is withheld from everyone except holders of the Document hider role
    (`case-file.md` `CFL-35`, `view-case.md` `DOC-23`). Its compressed copy must be
    withheld in the same way
- [ ] No other copies are kept (no temporary files left on disk, no file contents in
      logs). ID cards can carry Aadhaar numbers: nothing may extract, index or display the
      number (`efiling.md` §14)

**Existing documents**

- [ ] A backfill job makes compressed copies for documents already uploaded. It can run
      in batches, can be stopped and restarted, and skips documents that already have one

**Tuning the settings**

The numbers above are starting points. They are settled by testing, not fixed in this
ticket.

- [ ] A **test harness** runs candidate settings over a test set of anonymised documents
      (provided by mentors, with no real case data). For each document and page it
      reports the size saved by each step, the similarity score and the text check, and
      shows the original and the compressed copy side by side
- [ ] The test set includes scanned documents, phone photos of cheques, born-digital
      letters from banks with letterheads, and documents in Gujarati, Punjabi and
      Malayalam
- [ ] Mentors check side by side that signatures, stamps, handwriting and cheque details
      stay readable at the chosen settings
- [ ] On the same test set, report the time to first page shown, before and after, on a
      throttled network (e.g. "Fast 3G" in browser dev tools)
- [ ] After launch, the platform counts how often users press "View original", by
      document type. A type where it is pressed often may need a higher minimum
      resolution


**Out of scope:** limiting upload size; OCR; page-by-page loading; deleting or replacing
originals; compressing video or audio (the oath video recorded in e-filing is not a
document upload).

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

### Mockups / Wireframes

The prototype shows the viewer this feature will work on. For example, on the court side:
open [a hearing's order page](https://dristi-fe-design.vercel.app/employee/hearings/h-254/order),
and open any document under **Case file**. For the litigant/advocate side, [click here](https://dristi-fe-design.vercel.app/cases/c-1001?section=case-file)

---

## Product Name

DRISTI

## Organisation Name

PUCAR

## Domain

Justice / Courts

## Tech Skills Needed

- **Back end:** Java (Spring Boot), PDF internals and image processing (qpdf / PDFBox /
  Ghostscript / ImageMagick or similar), background job processing *(to be confirmed
  against the repository chosen)*
- **Front end:** React and TypeScript (Next.js), Tailwind CSS, working within an existing
  design system

## Mentor(s)

*(to be filled in)*

## Complexity

Medium–High (the clean-up step, image-by-image decisions, the similarity and text checks
and the test harness add to a plain compress-and-store job)

## Category

Backend, Frontend, Performance

## Sub Category

File handling, Document viewer
