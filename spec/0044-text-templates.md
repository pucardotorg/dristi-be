# 0044 — Text Templates (`apps.text_templates`)

## Status

Proposed. This spec sets out the data model and the API; how they are built is
engineering's.

## References

- PRD: `templates.md` v3.0 (`TMP-`), on the `prds` branch
- Issue #513 — *[Feature] Templates and template resolution*
- [0039 — Court Orders](0039-court-order.md) — the order text's templates, built in `apps.orders` (#3.6)
- [0021 — Case filing](0021-case-filing-api.md) — the case, its case type and its details sections, which variables are read from
- [0023 — Hearings](0023-hearings.md) — the next hearing date
- [0000 — API Coding Spec](0000-api-coding-spec.md) — error shape and codes (#9)

## Context

Several screens offer saved text: the order text (typing shortcuts), Additional
details in individual and bulk filing (a template filled for the case), and the
prefilled fields of e-filing (Affidavit, PiP Affidavit, Interim Relief, Final
Relief). `templates.md` makes these one feature with two parts:

1. **Templates.** Named text in one template group, for one case type or every
   case type, and for one user or every user. A template is only text: a
   variable is part of that text, between curly brackets, and nothing records
   which variables a template uses.
2. **Template resolution.** Holds the variables each case type has, finds each
   variable in a template's text, fills it from one case, and returns the text
   with a flag saying whether any variable could not be filled.

A screen reads the templates of its group. Whether it fills them through
resolution or uses their text as it is, is the screen's (`templates.md` §1.2).

Today templates live in `apps.orders` and serve only the order text
([0039](0039-court-order.md) #3.6): one owner per template, and a `screens` list
holding `ORDER_TEXT`. E-filing and bulk filing cannot import `apps.orders`, so
templates need a module of their own, as 0039's implementation notes already say.

## Goals

- One table for every template, with its group, case type and users.
- Templates for every user, set up in configuration; a user can change one for themselves, as their own version.
- A screen lists its group's templates offered to the caller, or fetches one.
- A user creates, changes and removes their own templates.
- The variables of a case type, and resolution of a template for one case.
- The order text's existing templates are kept, and the order screen works as it does today.

## Non-goals

- How each screen shows, searches or inserts templates — the screen's design.
- Sharing templates, a template in more than one group, variables common to every case type, more variables (`templates.md` §7).
- Resolving text that is not saved, or rows that are not cases yet (bulk filing before cases are created) — see *Open questions*.

## 1. Template groups

A template group is a key that organises templates: it exists so that a screen can
find all the templates relevant to it (`TMP-03`). Each template is in one group.

A group is a text key, chosen by the screen that uses it. The server keeps no list
of groups: a group exists as soon as a template is saved in it, whether from default
data (#2.2) or by a user. A new screen needs no backend change, only its key and any
default data. A key is capital letters, digits and underscores.

The group is sent by the screen when a template is saved or changed; the backend
stores it as given. How a screen sets it is the screen's.

Template text is formatted text, with formatting rules and a size limit broad enough
that no screen is limited by them. When a template's text goes into a field, that
field's own rules apply, as they do to anything typed there.

**Default data.** The keys in use when this is built:

| Group | Screen | Templates for every user |
| --- | --- | --- |
| `ORDER_TEXT` | the order text | the default order-text templates (`TMP-28`) |
| `ADDITIONAL_DETAILS` | Additional details, in individual and bulk filing | one default per case type (`TMP-13a`) |
| `EFILING_AFFIDAVIT` | the Affidavit field | one per case type (`TMP-25`) |
| `EFILING_PIP_AFFIDAVIT` | the PiP Affidavit field | one per case type (`TMP-25`) |
| `EFILING_INTERIM_RELIEF` | the Interim Relief field | one per case type (`TMP-25`) |
| `EFILING_FINAL_RELIEF` | the Final Relief field | one per case type (`TMP-25`) |

The existing order-text templates are in `ORDER_TEXT`.

## 2. Data model

### 2.1 `TextTemplate`

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | |
| `owner` | `FK(User, null=True)` | the user it belongs to; empty for a template for every user (`TMP-29`) |
| `code` | `CharField(64, unique=True, null=True)` | the configuration key of a template for every user; empty for a user's own |
| `name` | `CharField(64)` | what the template is called up by (`TMP-01`) |
| `body` | `TextField` | formatted text, sanitised HTML (`TMP-02`); variables are written in it as `{key}` (`TMP-08`) |
| `group` | `CharField(32)` | a text key, capital letters, digits and underscores; no fixed choices (#1, `TMP-03`) |
| `case_type` | `CharField(32, blank=True)` | one case type, or empty for every case type (`TMP-09`) |
| `based_on` | `FK(TextTemplate, null=True)` | for a user's changed version of a template for every user: that template; empty otherwise (`TMP-34`) |

- A name is unique per owner, ignoring case.
- A template has either an `owner` or a `code`, never both.
- A user has at most one version of each template for every user (`owner`, `based_on` unique).
- Every change is kept in history, with the user (`BaseAuditableModel`), as today.

Compared with today's table in `apps.orders`: `group` replaces `screens`, `code`
and `based_on` are added, and `owner` becomes optional. The existing rows are kept, in the
`ORDER_TEXT` group.

### 2.2 Templates for every user

Set up in configuration and loaded by `manage.py seed`, keyed by `code`. No user can
create or delete one (`TMP-24`).

**Changing one for yourself** (`TMP-34`, `TMP-35`). When a user changes a template
for every user, the template itself is not changed. Instead the user's version is
saved as their own template, with `based_on` set to it. From then on, that user is
offered their version in its place; everyone else still sees the original. If the
user deletes their version, they are offered the original again. When a default is
updated in configuration, users who have not changed it see the update; users with
their own version keep theirs.

Whether a screen lets users change a default is the screen's: the order text and
Additional details do; the prefilled e-filing fields do not (`templates.md` §1.2).

Their texts are still to be written: the order-text
defaults (`TMP-28`, `templates.md` `Q-8`), one Additional details default per case
type (`TMP-13a`, `Q-2`), and the prefilled fields' templates from `efiling.md` §17
and `payment-settlement-systems-act.md` §10 (`TMP-25`).

## 3. API

Under `/api/v1/`, signed in. The paths are the ones the order screen already calls.

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/templates/?group=&case_type=&search=` | Returns the templates in one group that the user can use: their own, plus those set up for all users, except any the user has their own version of. `group` must be given. If `case_type` is given, only templates for that case type, or for every case type, are returned. `search` matches the name. Each template comes with its full text. |
| GET | `/templates/{id}/` | Returns one template with its text, exactly as saved. |
| POST | `/templates/` | Saves a new template for the user, in the group the screen sends. |
| PATCH | `/templates/{id}/` | Changes one of the user's own templates: its name, text, case type or group. If the template is one set up for all users, the changes are saved as the user's own version of it instead, and that version is returned. |
| DELETE | `/templates/{id}/` | Deletes one of the user's own templates. Deleting their version of a template for all users brings the original back for them. A template for all users cannot be deleted. |
| GET | `/templates/variables/?case_type=` | Returns the list of variables that can be used in templates for that case type. |
| POST | `/templates/{id}/resolve/` | Fills in a template's variables with one case's details, and returns the filled text. It also says whether any variable couldn't be filled. |

The list returns every matching template in one response; it is not split into pages.

**A template:**

```json
{
  "id": "…",
  "name": "adjourn",
  "body": "<p>…</p>",
  "group": "ORDER_TEXT",
  "case_type": "",
  "for_all_users": false,
  "based_on": null
}
```

`for_all_users` is read only. A template the caller is not offered — another
user's — is `404 E00105`, never `403`.

**Resolve** takes `{"case_id": "…"}` and returns:

```json
{ "text": "<p>…</p>", "errored": false }
```

**Variables** returns `{"variables": ["case_name", "case_number", …]}`.

## 4. Variables and resolution

**Syntax.** A variable is `{key}`. Text in brackets that is not a key (`{ }`,
`{see below}`) is ordinary text (`TMP-08`).

**Variables of a case type** (`TMP-06`, `TMP-22`):

| Key | Value |
| --- | --- |
| `case_name` | the case's title |
| `case_number` | the case's active number |
| `next_hearing_date` | the date of the case's next scheduled hearing |
| `complainant_name`, `accused_name` | the first complainant's and the first accused's name |
| `<section>.<field>` | each field of the case type's e-filing details that holds one piece of plain text: a date, a choice or a short text |

What a user sees for each key is the screen's.

**Rules.**

- A template for every case type cannot have variables (`TMP-11`).
- Resolution needs a template the caller is offered and a case they can read, and the template's case type must be the case's or empty.
- Each variable with a value is replaced by it, as text, never markup. A variable with no value is left as written, and `errored` is `true`.

## 5. Errors

Domain `15` ([0000](0000-api-coding-spec.md) #9.2).

| Code | Name | Status | When |
| --- | --- | --- | --- |
| `E15001` | `TEMPLATE_NAME_TAKEN` | 409 | the caller already has a template with that name; `field = name` |
| `E15002` | `TEMPLATE_FOR_ALL_USERS` | 403 | deleting a template for every user |
| `E15003` | `TEMPLATE_VARIABLES_NEED_CASE_TYPE` | 400 | variables in a template for every case type; `field = body` |
| `E15004` | `TEMPLATE_CASE_TYPE_MISMATCH` | 409 | resolving a template for another case type; `field = case_id` |
| `E15005` | `TEMPLATE_TOO_LARGE` | 400 | a body over the size limit; `field = body` |

`E15001` replaces orders' `E14018`. If `E14018` has been released to a client, it
is kept instead.

## 6. Suggested module layout

> **Note:** this section is AI-generated and has not been reviewed by hand. It is a
> starting point; engineering decides the layout.

```
apps/text_templates/
├── apps.py                 # name = "apps.text_templates", label = "text_templates"
├── errors.py               # E15xxx (#5)
├── models.py               # TextTemplate (#2)
├── serializers.py
├── views.py                # the API (#3)
├── urls.py
├── services/
│   ├── templates.py        # list, get, create, update, delete
│   └── resolution.py       # variables of a case type; fill a template for a case
├── migrations/
└── tests/
```

Resolution reads `apps.cases` (the case, its case type, its parties and details
sections) and `apps.hearings` (the next hearing). This module does not import the
apps whose screens use templates.

## Open questions

1. **Prefilled fields per case type.** There is one template per field and case type (`TMP-25`). Does a field fetch by a known id per case type, or list its group with `case_type`?
2. **Bulk filing.** A filer writes Additional details once for a batch before the cases exist. Resolution needs a saved template and a case. Should resolve also take unsaved text and a row's values?
3. **Which variable failed.** `errored` does not say which. If a screen must tell the user, resolve also returns the keys it could not fill.
4. **Cheque and notice details** (amount, dates) are not part of the case's details sections, so they are not variables yet.
5. **Template names.** Today a name is lower-case letters, digits and hyphens, which suits a typing shortcut. Does Additional details need freer names?
6. **Order text: drafter only?** Today only an order drafter can use the order text's templates. With groups as free keys, any signed-in user can save their own template in any group; only they see it. Should the order text stay drafter-only?
7. **Feature flag.** The orders URLs are behind `FF_ALPHA_RELEASE`. Should the templates URLs be too, once e-filing uses them?
