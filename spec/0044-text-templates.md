# 0044 — Text Templates (`apps.text_templates`)

## Status

Proposed. This spec sets out the data model and the API; how they are built is
engineering's.

## References

- PRD: `templates.md` v3.2 (`TMP-`), on the `prds` branch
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

1. **Templates.** A system-level base template has named text in one template
   group, for one case type or every case type, and a JSON Schema declaring the
   variables its text can use. A user template is an owned, editable name and
   body linked to one base template, whose group, case type and schema it inherits.
2. **Template resolution.** Reads the variables declared by the base template's
   schema, finds each variable in a template's text, fills it from the case
   identified by `case_id`, and returns the text with a flag saying whether any
   variable could not be filled.

A screen reads the templates of its group. Whether it fills them through
resolution or uses their text as it is, is the screen's (`templates.md` §1.2).

Today templates live in `apps.orders` and serve only the order text
([0039](0039-court-order.md) #3.6): one owner per template, and a `screens` list
holding `ORDER_TEXT`. E-filing and bulk filing cannot import `apps.orders`, so
templates need a module of their own, as 0039's implementation notes already say.

## Goals

- Two tables: system-level base templates, and user-owned templates linked to them.
- Base templates for every user, set up in configuration and never changed through the API; a user can save a linked copy as their own.
- A screen lists its group's base templates and the caller's user templates, or fetches one.
- A user creates, changes and removes their own templates; only the name and body are editable.
- Each base template declares its variables as JSON Schema, and a base or user template can be resolved for one case.
- The order text's existing templates are kept, and the order screen works as it does today.

## Non-goals

- How each screen shows, searches or inserts templates — the screen's design.
- Sharing templates, a template in more than one group, variables common to every case type, more variables (`templates.md` §7).
- Resolving text that is not saved, or rows that are not cases yet (bulk filing before cases are created) — see *Open questions*.

## 1. Template groups

A template group is a key that organises templates: it exists so that a screen can
find all the templates relevant to it (`TMP-03`). Each base template is in one group;
a user template is in its base template's group.

A group is a text key, chosen by the screen that uses it. The server keeps no fixed
list of groups: a group exists as soon as a base template is seeded in it (#2.3). A
new screen needs no backend change, only its key and any default data. A key is
capital letters, digits and underscores.

The group is defined on the base template in seed data. It is not sent when a user
template is saved or changed, and a user cannot change it.

The backend does not check who may use a group. Who uses a group's templates follows
from who can open its screen: today only an order drafter has the order text.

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

### 2.1 `BaseTextTemplate`

A system-level template available to every user. It defines the defaults and the
contract inherited by all user templates linked to it.

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | |
| `code` | `CharField(64, unique=True)` | the unique configuration key used by seed data and by screens that fetch a fixed base template |
| `name` | `CharField(64)` | what the template is called up by (`TMP-01`) |
| `body` | `TextField` | formatted text, sanitised HTML (`TMP-02`); variables are written in it as `{key}` (`TMP-08`) |
| `group` | `CharField(32)` | a text key, capital letters, digits and underscores; no fixed choices (#1, `TMP-03`) |
| `case_type` | `CharField(32, blank=True)` | one case type, or empty for every case type (`TMP-09`) |
| `data_schema` | `JSONField` | a JSON Schema object whose properties declare the variables that the base and its user templates can use (#4) |

- `code` is required and unique. Base templates have no owner.
- `data_schema` must be a valid JSON Schema. Its property names are the variable keys,
  and each property's `title` is the label shown to a user writing a template. A base
  template with no variables has an empty `properties` object.
- Every change is kept in history, with the user (`BaseAuditableModel`), as today.

### 2.2 `UserTextTemplate`

A user's own template, based on exactly one base template (`TMP-13`, `TMP-29`).

| Field | Type | Notes |
| --- | --- | --- |
| `id` | UUID | |
| `owner` | `FK(User)` | the user who owns it; only they can see, use, change or remove it |
| `base_template` | `FK(BaseTextTemplate, related_name="user_templates")` | the source base template; chosen when the user template is created and not changeable afterwards |
| `name` | `CharField(64)` | the user's editable name (`TMP-01`) |
| `body` | `TextField` | the user's editable formatted text, sanitised HTML; variables use the base template's `data_schema` |

- A base template can have any number of user templates, including multiple templates
  for the same user. A user template has exactly one owner and one base template.
- A user's template name is unique per owner, ignoring case. It also cannot have the
  name of a base template in the same group, so that a typing shortcut never matches
  two templates.
- `group`, `case_type` and `data_schema` are read through `base_template`; they are not
  duplicated on or independently editable on the user template. User templates have no
  `code`.
- Every change is kept in history, with the user (`BaseAuditableModel`), as today.

### 2.3 Base template seed data and copies

Base templates are set up in configuration and loaded by `manage.py seed`, keyed by
`code`. No user can create, change or remove one through the API (`TMP-24`). Each seed
entry supplies the base template's text and `data_schema`.

A screen can let a user save a copy of a base template as their own: that is an
ordinary save (`POST /templates/`) naming the base template and supplying the copy's
name and text. The backend records the link to the base template. Since the copy cannot
keep the base template's name, the screen names it with a prefix, such as "Copy of" and
the base template's name.

Their texts are still to be written: the order-text defaults (`TMP-28`,
`templates.md` `Q-8`), one Additional details default per case type (`TMP-13a`,
`Q-2`), and the prefilled fields' templates from `efiling.md` §17 and
`payment-settlement-systems-act.md` §10 (`TMP-25`).

A screen that uses one fixed base template is linked to it by its `code`: for example,
the Affidavit field for a cheque-bounce case uses `AFFIDAVIT_CHEQUE_BOUNCE`. A code
identifies exactly one base template. Which code a screen uses for each case type is
the screen's.

Compared with today's table in `apps.orders`: `group` replaces `screens`, and the old
rows are split across the two models. Existing user-owned rows are kept as
`UserTextTemplate` rows in the `ORDER_TEXT` group, with their owner, name and body
unchanged, and are linked to an `ORDER_TEXT` base template of the same case type.

## 3. API

Under `/api/v1/`, signed in. The paths are the ones the order screen already calls.

| Method | Path | What it does |
| --- | --- | --- |
| GET | `/templates/?group=&case_type=&search=` | Returns the base templates in one group and the caller's user templates whose base template is in that group. `group` must be given. If `case_type` is given, only templates for that case type, or for every case type, are returned. `search` matches the name. Each template comes with its full text and applicable `data_schema`. |
| GET | `/templates/{id}/` | Returns one base template or one of the caller's user templates, with its text exactly as saved. |
| GET | `/templates/code/{code}/` | Returns the base template with that code and all of the caller's user templates linked to it. Screens that use one fixed base template, such as the prefilled e-filing fields, fetch it this way. |
| POST | `/templates/` | Saves a new `UserTextTemplate` for the caller. The request supplies `base_template`, `name` and `body`; group, case type and schema come from the base template. |
| PATCH | `/templates/{id}/` | Changes the `name` or `body` of one of the caller's user templates. No other field is editable. |
| DELETE | `/templates/{id}/` | Deletes one of the caller's user templates. |
| POST | `/templates/{id}/resolve/` | Takes a `case_id` and fills the variables of the identified base template or caller-owned user template with that case's details. Returns the filled text and whether any variable couldn't be filled. |

The list returns every matching base and user template in one flat response; it is not
split into pages.

**A base template:**

```json
{
  "id": "…",
  "code": "ORDER_ADJOURN",
  "name": "adjourn",
  "body": "<p>…</p>",
  "group": "ORDER_TEXT",
  "case_type": "",
  "data_schema": { "type": "object", "properties": {} },
  "for_all_users": true
}
```

**A user template:**

```json
{
  "id": "…",
  "base_template": "…",
  "name": "Copy of adjourn",
  "body": "<p>…</p>",
  "group": "ORDER_TEXT",
  "case_type": "",
  "data_schema": { "type": "object", "properties": {} },
  "for_all_users": false
}
```

`code` occurs only on a base template; `base_template` is the base template's UUID and
occurs only on a user template. `group`, `case_type` and `data_schema` on a user
template are read-only values inherited from that base. `for_all_users` is read only
and retained for compatibility: true for a base template, false for a user template.
Every template representation includes its applicable `data_schema`, so there is no
separate variables endpoint.

A template the caller is not offered — another user's template — is `404 E00105`,
never `403`. Base templates are offered to every signed-in caller; user templates only
to their owner.

**Fetch by code** returns the two representations above in this envelope. The
`user_templates` array contains only templates owned by the caller and is empty when
they have not saved one:

```json
{
  "base_template": { "id": "…", "code": "ORDER_ADJOURN" },
  "user_templates": [ { "id": "…", "base_template": "…" } ]
}
```

The ellipsis notation above abbreviates the full representations defined earlier; the
actual response includes every field, including text and `data_schema`.

**Create** takes:

```json
{ "base_template": "…", "name": "Copy of adjourn", "body": "<p>…</p>" }
```

**Resolve** takes `{"case_id": "…"}`. The `{id}` can identify either a base template
or one of the caller's user templates. The case ID is required so that values are read
from that specific case. Resolve returns:

```json
{ "text": "<p>…</p>", "errored": false }
```

## 4. Variables and resolution

**Syntax.** A variable is `{key}`, where `key` is a property name in the base
template's `data_schema`. Text in brackets that is not such a key (`{ }`, `{see below}`)
is ordinary text (`TMP-08`). A user template uses the same syntax and schema as its
base template.

**Schema.** `data_schema` describes a flat object of case values used during
resolution. Each entry in `properties` declares one variable that may be used in the
body. For example:

```json
{
  "type": "object",
  "properties": {
    "case_name": { "type": "string", "title": "Case name" },
    "next_hearing_date": {
      "type": "string",
      "format": "date",
      "title": "Next hearing date"
    }
  },
  "additionalProperties": false
}
```

Seed data must define a valid JSON Schema and use only variable keys supported for the
base template's case type. A user template cannot change its base template's schema.
Clients obtain this schema from any base or user template representation; there is no
case-type variables endpoint.

**Values available to a schema** (`TMP-06`, `TMP-22`):

| Key | Value |
| --- | --- |
| `case_name` | the case's title |
| `case_number` | the case's active number |
| `next_hearing_date` | the date of the case's next scheduled hearing |
| `complainant_name`, `accused_name` | the complainant's and the accused's name |
| `<section>.<field>` | each field of the case type's e-filing flow that holds one piece of plain text: a date, a choice or a short text. This includes the cheque and notice details, which the backend keeps apart from the case's details sections today |

Each schema property has a `title`: for an e-filing field, the field's own label; for
the others, a fixed label such as "Case name".

**Rules.**

- A base template for every case type has an empty `properties` object, and neither it
  nor its user templates can have variables (`TMP-11`).
- Resolution takes `case_id`, needs a base template or a caller-owned user template,
  and needs a case the caller can read. The base template's case type must be the
  case's or empty.
- Resolution reads values from the case identified by `case_id`. Each declared variable
  with a value is replaced by it, as text, never markup. A variable with no value is
  left as written, and `errored` is `true`.
- A variable that can have more than one value in a case, such as the accused's name or
  a cheque's details, is filled only when the case has exactly one. With more than one,
  it is left as written and `errored` is `true` (`TMP-20`).

## 5. Errors

Domain `15` ([0000](0000-api-coding-spec.md) #9.2).

| Code | Name | Status | When |
| --- | --- | --- | --- |
| `E15001` | `TEMPLATE_NAME_TAKEN` | 409 | the caller already has a user template with that name, or a base template in the same group has it; `field = name` |
| `E15002` | `TEMPLATE_FOR_ALL_USERS` | 403 | changing or removing a base template through the user-template endpoints |
| `E15003` | `TEMPLATE_VARIABLES_NEED_CASE_TYPE` | 400 | variables in a base or user template whose base template is for every case type; `field = body` |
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
├── models.py               # BaseTextTemplate, UserTextTemplate (#2)
├── serializers.py
├── views.py                # the API (#3)
├── urls.py
├── services/
│   ├── templates.py        # list, get, create, update, delete
│   └── resolution.py       # schema-declared variables; fill a template for case_id
├── migrations/
└── tests/
```

Resolution reads `apps.cases` (the case, its case type, its parties and details
sections) and `apps.hearings` (the next hearing). This module does not import the
apps whose screens use templates.

## Open questions

1. **Bulk filing.** A filer writes Additional details once for a batch before the cases exist. Resolution needs a saved template and a case. Should resolve also take unsaved text and a row's values? Suggestion: the batch's text is filled inside the backend when the batch creates the cases (`BLK-10g`), so the screen needs no call for it. Only the per-case preview before the cases exist would then need more, and `BLK-10e` allows it to be dropped.
2. **Template names.** Today a name is lower-case letters, digits and hyphens, which suits a typing shortcut. Does Additional details need freer names? A copy named "Copy of" and the default's name would not fit today's format either.
