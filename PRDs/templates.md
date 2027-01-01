# Templates

**Status:** v3.2 — 2026-12-18; Additional details has no separate reset. What changed in each version is in the [change log](#change-log) at the end.

## 1. Context

People type the same text again and again, and the system meets this in several places:

- **Text that starts filled in.** Some fields start with standard text that the user then
  edits, such as the affidavit and the reliefs in e-filing. Later, this text may also
  contain variables, and users may keep their own versions of it, which would make it much
  like the third use below.
- **Typing shortcuts.** On the order text, the order drafter calls up saved text by its name
  without leaving the keyboard.
- **Templates the user picks, filled in for the case.** In Additional details, the filer
  picks one of the texts offered (a default, or one they saved). Before it goes into the
  field, the system replaces each variable in it with this case's details, such as the
  accused's name or the cheque amount.

More will follow, such as processes defined by the court and applications (§7).

These are all the same thing: a piece of text saved once, offered on a screen, and sometimes
filled with the case's values. Instead of building each of them separately, one mechanism,
**templates** and **template resolution** (§1.1), serves all of them. Each screen uses it in
the way it needs, and how it looks and works on that screen is for the screen's design.

A **template** is a piece of text saved once and used wherever it applies. It can contain
variables, which are filled from the case.

This document owns what a template is, its variables, its scope and how a template is
filled for a case. What each screen does with a template is set by the PRD that owns the
screen.

### 1.1 How templates work

There are two parts.

1. **Templates.** Each template is a named piece of text, with the template group it is in, its
   case type and the users it belongs to (§2, §5). A template is only text. A variable is
   part of that text, written between delimiters (`TMP-08`), for example
   `{Full Name}`. Nothing records separately which variables a template uses.
2. **Template resolution.** It holds the list of variables each case type has (§3, §4).
   Given a template and a case, it reads the text, finds each variable by its delimiters,
   and replaces it with that case's value. It returns the filled text together with
   a flag that says whether any variable could not be filled (`TMP-20`).

A screen asks for the templates in its template group. It then either uses a template's text as
it is, or has template resolution fill it for the case first. §1.2 says which each screen
does.

### 1.2 Where templates are used

| ID | Screen | Used by | Owning PRD | Case type | How templates are created and edited | How the screen uses templates |
| --- | --- | --- | --- | --- | --- | --- |
| `TMP-17` | Order text | Order drafter | [`order-generation.md`](order-generation.md) §5.1 | All, or one | A set of default order-text templates for all users is set up in configuration (`TMP-28`). Each order drafter can also create, edit and delete their own templates, which only they see. | While typing, the order drafter calls up a template by its name with a typing shortcut (`TMP-15`), and its text goes in as it is, without template resolution. All the templates offered to the order drafter, with their text, are loaded when the order screen opens, so inserting one does not wait for the server. |
| `TMP-18` | Additional details, bulk filing | Filer | [`bulk-filing.md`](bulk-filing.md) §3.5 | One | A default template for all users, for each case type, is set up in configuration (`TMP-13a`). Each filer can also create, edit and delete their own templates, which only they see. | The filer picks a template once for the batch, or writes a new one. Template resolution fills it for each case. |
| `TMP-19` | Additional details, individual filing | Filer | [`efiling.md`](efiling.md) §12, `PRY-1` | One | A default template for all users, for each case type, is set up in configuration (`TMP-13a`). Each filer can also create, edit and delete their own templates, which only they see. | The filer picks a template, and template resolution fills it for the case before it goes into the field. To start again from a template, the filer picks it again. |
| `TMP-21` | The prefilled fields of e-filing (§5.1): Affidavit (`PRY-4`), PiP Affidavit (`LIT-27`), Interim Relief (`PRY-2`) and Final Relief (`PRY-3`) | Filer | [`efiling.md`](efiling.md) §17 | One | One template for each field and case type, for all users, is set up in configuration (`TMP-25`). No user can create or edit these templates. | The field starts with its template's text as it is, without template resolution. The filer can reset the field: it is cleared, the template is fetched again, and its text goes into the field (`TMP-27`). |

*In Additional details, the same text is reused across cases: once for a whole batch in bulk filing, and from one filing to the next in individual filing. It is only useful if each case's own details are filled in, so variables are the point of a template there. A template there is therefore for one case type, since only a template for one case type can have variables (`TMP-11`).*

*On the order text, the order drafter writes for one case, with that case in front of them. What saves time is calling up text quickly without leaving the keyboard. Filling in the case's details would add less there, and going through template resolution would add a step that can fail while the drafter is typing. In this version, the order text therefore uses a template's text as it is; variables there are a later enhancement (§4).*

## 2. A template

| ID | Attribute | Detail |
| --- | --- | --- |
| `TMP-33` | ID | Identifies the template uniquely. Users do not see or use it. |
| `TMP-01` | Name | The name the user calls the template up by. |
| `TMP-02` | Text | Formatted text. Any variables are part of it (§3). |
| `TMP-03` | Template group | A key that organises templates into groups. It is only a way of grouping them: it exists so that a screen can find all the templates relevant to it. Each template is in one group (§6). |
| `TMP-09` | Case type | All case types, or one case type. |
| `TMP-29` | Users | All users, or one user (§5). |

## 3. Variables

| ID | Requirement |
| --- | --- |
| `TMP-06` | **[OWNER]** A variable stands for a value of the case. In this version, a variable can refer to the case name, the case number, which is the case's active number ([`case-numbers.md`](case-numbers.md)), the next hearing date or any field of the e-filing flow of the case type. |
| `TMP-07` | A variable for an e-filing field is identified by two things: the name of the field's section in [`efiling.md`](efiling.md), and the field's own name within that section, for example the Accused Details section and Full Name (`ACC-2`). |
| `TMP-08` | **[OWNER]** A variable is written in the text between curly brackets, for example `{Full Name}`. All other text is plain text. |
| `TMP-11` | **[OWNER]** A template for all case types has no variables. Only a template for one case type can have them. |

*This holds for this version only. In a later version, a template for all case types may have variables that apply across case types (§7).*

*With two case types, a filer who wants the same text with variables in both can save one template for each case type. That is simpler than the system tracking which sections are exactly the same across case types, and keeping that up to date as case types are added.*

## 4. Template resolution

Template resolution fills a template for one case.

| ID | Requirement |
| --- | --- |
| `TMP-22` | **[OWNER]** Template resolution holds the list of variables for each case type (`TMP-06`). Wherever a user writes a template that can have variables, they are offered the variables of the template's case type from this list. |
| `TMP-23` | **[OWNER]** Template resolution fills a template only for a case of the template's case type. |
| `TMP-30` | **[OWNER]** Template resolution finds each variable in the text by its curly brackets and replaces it with the case's value. It does not change any other text. |
| `TMP-20` | **[OWNER]** Where a variable cannot be filled, because the case has no value for it or more than one (two accused, two cheques), it is left in the text as written. Template resolution returns the text together with a flag that says whether any variable could not be filled, so that the screen using it can act on that. |

## 5. Creating and editing templates

| ID | Requirement |
| --- | --- |
| `TMP-24` | **[OWNER]** A template for all users is set up in configuration, not by a user. No user can create, change or delete one. A user can save a copy of one as their own template. |
| `TMP-13` | **[OWNER]** A user can create, change and delete their own templates on the screens where §1.2 allows it. A user's own template is seen and used only by them, on any device. |
| `TMP-14` | **[OWNER]** A template a user creates is in the template group of the screen they create it on. |

### 5.1 Templates set up for all users

| ID | Requirement |
| --- | --- |
| `TMP-28` | **[OWNER]** On the order text: a set of default templates. Their texts are still to be written (`Q-8`). |
| `TMP-13a` | **[OWNER]** In Additional details: one default template for each case type. Its text is still to be written (`Q-2`). |
| `TMP-25` | **[OWNER]** On the prefilled fields of e-filing (`TMP-21`): one template for each field and case type. These are the only templates on those fields. Their texts are those in [`efiling.md`](efiling.md) §17, and for a Section 25 PSS Act case those in [`payment-settlement-systems-act.md`](payment-settlement-systems-act.md) §10. |

## 6. Using templates on a screen

What each screen does with its templates is in §1.2. These rules apply to every screen.

| ID | Requirement |
| --- | --- |
| `TMP-31` | **[OWNER]** A screen is offered only the templates in its template group. In this version, the groups are the order text, Additional details, and one for each prefilled field of e-filing (`TMP-21`). The Additional details field in bulk filing and in individual filing uses the same group, so the same templates are offered in both. |
| `TMP-12` | A template is offered only in a case of its case type, or in any case if it is for all case types. |
| `TMP-32` | **[OWNER]** A user is offered the templates for all users and their own. |
| `TMP-15` | **[OWNER]** On the order text, while typing, the user can insert a template with a **typing shortcut**: a specific key followed by the template's name fills in the template's text. A typing shortcut is only a way to insert a template, not a separate thing the user saves. |
| `TMP-27` | **[OWNER]** On the prefilled fields of e-filing (`TMP-21`), the filer can reset a field: the field is cleared and filled again from the template, in the same way as when it was first filled. What the filer has typed in the field is replaced. |

## 7. Enhancements

- **Sharing.** In a later version, the owner can share a template with others, for example
  with their office or with everyone in their courtroom.
- **Choosing screens.** In a later version, the user chooses the screens a template is
  offered on. On the court side, templates may come to other screens where text is typed,
  such as the deposition screen. On the filer's side, a template may be limited to the
  Additional details field or to one type of application.
- **Variables and typing shortcuts on every screen.** In a later version, templates on the
  order text can carry variables, and typing shortcuts work in the Additional details field.
- **Variables common to every case type.** In a later version, a template that is common
  to all case types can use fields from the sections that are exactly the same in every case type.
- **More variables.** In a later version, the list of variables (`TMP-22`) grows beyond the
  case name, the case number, the next hearing date and the e-filing fields.
- **Court-defined processes.** In a later version, court staff define their own templates
  for processes such as summons and warrants. They use the same templates and template
  resolution; where and how they are set up may look different.
- **Application templates.** In a later version, users can save templates for
  applications, and some may be given by default. They use the same templates and template
  resolution.

## 8. Open questions

| ID | Question | Blocking |
| --- | --- | --- |
| `Q-2` | To do: write the default Additional details template for each case type (`TMP-13a`). | No |
| `Q-8` | To do: write the default order-text templates (`TMP-28`). | No |

## 9. Possible endpoints

A proposal for how the backend could serve §1 to §6, kept here for now. It is not a
requirement: engineering decides the final design. dristi-be already has the order text's
templates (`templates/` in `apps/orders`): a user can list, create, change and delete
their own. The rows below say what that needs to become.

| Endpoint | What it does | Used by | Today |
|---|---|---|---|
| `GET templates/?group=…&case_type=…` | Returns, with their text, the templates in one template group that the caller is offered (`TMP-31`, `TMP-32`): those for all users and the caller's own, for the given case type or for all case types (`TMP-12`). | The order text, when the order screen opens; Additional details, to list the templates the filer can pick | Exists, but returns only the caller's own templates and filters by `screen` instead of template group |
| `GET templates/{id}/` | Returns one template, with its text, as it is. | The prefilled fields of e-filing, when the draft is first made and on reset (`TMP-21`, `TMP-27`) | New |
| `POST templates/`, `PATCH templates/{id}/`, `DELETE templates/{id}/` | Create, change and delete the caller's own templates (`TMP-13`). The group is sent by the screen (`TMP-14`). A template for all users cannot be changed or deleted (`TMP-24`). | The order text's template editing; the Additional details template creation screen | Exists for the order text only |
| `GET templates/variables/?case_type=…` | Returns the list of variables for one case type (`TMP-22`), so a user writing a template can insert them. | The Additional details template creation screen | New |
| `POST templates/{id}/resolve/` with a case | Fills the template for that case (`TMP-23`, `TMP-30`) and returns `{ text, errored }`: the filled text and a flag that is true if any variable could not be filled (`TMP-20`). | Additional details, when the filer picks a template (`TMP-18`, `TMP-19`) | New |

Points for engineering:

- **Fetching a prefilled field's template.** Each prefilled field has one template for each
  case type (`TMP-25`), so the field needs the one for its case's case type. Either each
  field and case type gets a known ID, or the field asks `GET templates/` for its group and
  case type and gets exactly one.
- **Bulk filing.** In bulk filing, the filer may write a new text for the batch instead of
  picking a saved template, and the rows are not cases until the batch is filed. Resolve
  may need to accept text instead of an ID, and a row's values instead of a case.
- **Which variable failed.** `errored` says only that something could not be filled. If a
  screen needs to tell the user which variable, resolve would also return a list of them.

## Linked records

Live views of the master tables, filtered to this document. Each master table is the
single source of truth and the place to edit its rows; anything tagged `templates` there
appears here automatically. A downloaded copy of this document is a snapshot.

### Pending tasks (Court Side)

```superhuman-view
name: Pending tasks (Court Side) — Templates
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD
filter: PRDs.Contains("templates")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-KztrhvteSD filter=templates -->

*No rows tagged `templates` in the master Pending tasks (Court Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Pending tasks (Citizen-Side)

```superhuman-view
name: Pending tasks (Citizen-Side) — Templates
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4
filter: PRDs.Contains("templates")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-PQWgeMeH-g/tables/grid-FICRZ0qIR4 filter=templates -->

*No rows tagged `templates` in the master Pending tasks (Citizen-Side) table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Notifications

```superhuman-view
name: Notifications — Templates
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv
filter: PRDs.Contains("templates")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-xnftvTkudd/tables/grid-3FTjQhdfYv filter=templates -->

*No rows tagged `templates` in the master Notifications table, 1 Jan 2027.*

<!-- master-table-copy:end -->

### Events

```superhuman-view
name: Events — Templates
tableUri: superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9
filter: PRDs.Contains("templates")
```

<!-- master-table-copy table=superhuman://docs/KtL_rwN6Qw/pages/section-2x28DoUtbn/tables/grid-GPg4dKS-s9 filter=templates -->

*No rows tagged `templates` in the master Events/Case Updates table, 1 Jan 2027.*

<!-- master-table-copy:end -->

## Change log

- v3.2 — 2026-12-18; **Additional details in individual filing has no separate reset:** picking a template again fills it for the case again (`TMP-19`). `TMP-27` now covers only the prefilled fields of e-filing; §9's resolve row matches.
- v3.1 — 2026-12-17; **a user can save a copy of a template for all users as their own** (`TMP-24`). `TMP-14` no longer says the user does not choose a template's group: how a screen sets the group is the screen's. §9's create, change and delete row says the group is sent by the screen.
- v3.0 — 2026-12-17; **rewritten around two parts, templates and template resolution.** §9 (new) sets out possible endpoints, as a proposal for engineering, not a requirement. §1 sets out the uses (text that starts filled in, typing shortcuts, templates the user picks and has filled for the case) and how one mechanism serves them (§1.1, new). §1.2 says, for each screen, how its templates are created and edited and how the screen uses them; the prefilled e-filing fields (Affidavit, PiP Affidavit, Interim Relief, Final Relief) now come from templates (`TMP-21`, `TMP-25`, new). §2 onwards is restructured: a template's attributes (§2; `TMP-33` ID, new, which users do not see; `TMP-03` is now Template group; `TMP-29` Users, new), variables (§3), template resolution (§4, new; `TMP-30`, new), creating and editing templates (§5, with the templates set up for all users in §5.1) and using templates on a screen (§6; `TMP-31`, `TMP-32`, new). **Decisions:** variables include the case name, case number and next hearing date (`TMP-06`) and are written between curly brackets (`TMP-08`); template resolution holds each case type's variables and fills a template only for a case of its case type (`TMP-22`, `TMP-23`, new); a template belongs to one user or to all users, and templates for all users are set up in configuration and locked (`TMP-13`, `TMP-24`, new); Additional details templates are for one case type, with one default for each case type (`TMP-18`, `TMP-19`, `TMP-13a`); order drafters get default templates (`TMP-28`, new); the order text takes a template as it is, without template resolution, and inserting one does not wait for the server (`TMP-17`); a screen is offered the templates in its template group, and bulk and individual Additional details use the same group (`TMP-31`); a field filled from a template can be reset (`TMP-27`, new). `TMP-10` is withdrawn, folded into `TMP-06` and `TMP-22`. The case number variable is the case's active number (`TMP-06`). `Q-8` added as a to-do. Enhancements: more variables, court-defined processes and application templates.
- v2.9 — 2026-12-12; version history moved from the Status line to this change log, word for word. No requirement changed.
- v2.8 — 2026-11-27; `Q-1` answered: the feature keeps the name **template**.
- v2.7 — 2026-11-27; `Q-3` answered: a variable that cannot be filled is left as written, and filling a template reports that one or more variables could not be filled, so the screen can act on it (`TMP-20`, new, §2.1).
- v2.6 — 2026-11-27; Additional details templates can be for all case types or one, like the order text (`TMP-18`, `TMP-19`); they have variables only when they are for one case type (`TMP-11`).
- v2.5 — 2026-11-27; **one table says what each screen gets** (§1.1, `TMP-17`–`TMP-19`, new): its case type, whether it has variables and whether it has typing shortcuts. **Additional details templates are for one case type.** §2.3 is folded into it: `TMP-08a` and `TMP-16` dropped, their reasons now after the table. `TMP-14` points to §1.1.
- v2.4 — 2026-11-27; `TMP-11` and the Enhancements bullet on common variables reworded: a template common to all case types.
- v2.3 — 2026-11-27; **a template for all case types has no variables** (`TMP-11`), with the reason; using fields common to every case type moves to Enhancements.
- v2.2 — 2026-11-27; §2.3 reframed: each screen gets the part of templates it needs most in this version, with the reason for each screen; the reason that variables need more computation is removed.
- v2.1 — 2026-11-27; a template's case type, owner and screens are one attribute, **Scope** (`TMP-03`); `TMP-04` and `TMP-05` dropped.
- v2 — 2026-11-27; **now a PRD**, owning what a template is for every screen that uses one: order generation §5.1, bulk filing §3.5 and e-filing `PRY-1` link here. §1 links the screens' PRDs; `TMP-07`, `TMP-11` and `TMP-14` link the PRDs they rest on. To discuss is now Open questions (§5): the name (`Q-1`), the default template's text (`Q-2`, moved from bulk filing `Q-18`), and a variable with no value or several values in individual filing (`Q-3`). `TMP-13`: on any device, carried over from order generation `SHC-06`. Linked records added.
- v1.7 — 2026-11-20; To discuss settled except the name: the Additional details field takes templates in individual filing as well as bulk filing (`TMP-14`); every filer is given the same default Additional details template, which then belongs to them (`TMP-13a`, new); variables for data outside e-filing, such as the case number, added to Enhancements; what happens to all-case-types templates is left until a new case type is added.
- v1.6 — 2026-11-20; new §2.3 **In this version**: variables only in the Additional details field (`TMP-08a`, moved from §3.3) and typing shortcuts only on the order text (`TMP-16`, new), with the reason for the first; the two Enhancements on variables and shortcuts become one on bringing both to every screen.
- v1.5 — 2026-11-20; Open questions is now **To discuss** (§5), a numbered list with no IDs or Blocking column.
- v1.4 — 2026-11-20; a concept note, not yet a PRD: no references to other documents. `TMP-11` names the sections common to every case type; §1, `TMP-07` and `Q-4` to `Q-7` reworded without links; Linked records removed.
- v1.3 — 2026-11-20; `TMP-08` gives examples of the variable format (curly or square brackets). `TMP-08a` moves to §3.3, with its reason directly after it, reworded: a more complex build, more that can break, and more computation each time a template is inserted.
- v1.2 — 2026-11-20; **typing shortcuts** (`TMP-15`, new, §2.2): a template can be inserted while typing with a specific key followed by its name; a shortcut is not a separate thing. Template text no longer mentions blanks (`TMP-02`).
- v1.1 — 2026-11-20; `Q-1` answered: in this version, a template used on the order text has no variables (`TMP-08a`, new, §2.1); variables on the order text added to Enhancements.
- v1 — 2026-11-20; first version. A template is predefined text, with variables, that a user saves and inserts where they type. One model covers the order drafter's shortcuts ([`order-generation.md`](order-generation.md) §5.1) and the filer's Additional details templates ([`bulk-filing.md`](bulk-filing.md) §3.5). Scope has three parts: case type, users and screens (§3). Open questions `Q-1` to `Q-7`.
