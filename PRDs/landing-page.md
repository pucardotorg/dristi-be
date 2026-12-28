# Website and Landing Page

**Status:** v1.2 — 2026-12-28; signing in, the court's contact details, the terms of use and privacy policy, and the public dashboard as a later addition. The rest is not written yet. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the public website

The public website: the landing page people reach before signing in, and what it offers
without an account.

## 1. Case page

| ID | Requirement |
|---|---|
| `WEB-01` | [OWNER] From the landing page, a person can search for a case and open that case's page, which shows the case's details, including its next hearing date. |
| `WEB-02` | [OWNER] Each case's page has its own fixed link, which opens that page directly without searching. |

## 2. Help page

| ID | Requirement |
|---|---|
| `WEB-04` | [OWNER] The website has a help page with its own fixed link. |
| `WEB-06` | [OWNER] The help page gives the contact details of the court, for the flows that direct a person to contact the court ([`join-a-case.md`](join-a-case.md) §2c, `JOIN-60`). |

## 3. Signing in

| ID | Requirement |
|---|---|
| `WEB-05` | [OWNER] From the landing page, a person can sign in or register ([`account-creation.md`](account-creation.md)). |

## 4. Terms of use and privacy policy

| ID | Requirement |
|---|---|
| `WEB-07` | [OWNER] The website has the terms of use and the privacy policy, each with its own fixed link, which Settings links to ([`navigation.md`](navigation.md) `STG-16`). |

## 5. Enhancements

| ID | Enhancement |
|---|---|
| `WEB-08` | [OWNER] In a later version, the public dashboard ([`dashboards-proposal.md`](dashboards-proposal.md)) is on the website. |

## 6. Open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-1` | Which of a case's details does the case page show, beyond its next hearing date? | Yes |
| `Q-2` | What does the help page contain? | Yes |
| `Q-3` | What do the terms of use and the privacy policy say? | Yes |

## Change log

- v1.2 — 2026-12-28; [OWNER] `WEB-06`: the help page gives the court's contact details. New §3 Signing in (`WEB-05`) and §4 Terms of use and privacy policy (`WEB-07`); §5 Enhancements (`WEB-08`): the public dashboard, when it comes, is on the website. `Q-3` added. Open questions is now §6.
- v1.1 — 2026-12-23; [OWNER] `WEB-03` removed and `WEB-04` shortened: which processes print the case page's or the help page's link, and open it by QR code, is set in their templates on the [Process Templates](https://docs.superhuman.com/d/_dKtL_rwN6Qw/_suacCO2uUvDZ) page, not here.
- v1 — 2026-12-21; §1 Case page added (`WEB-01` to `WEB-03`): a case's page on the public website, reached by search, with a fixed link that the summons, warrants and proclamation print and open by QR code. `Q-1` added. §2 Help page added (`WEB-04`): a help page with a fixed link that the summons prints; `Q-2` added.
- v0 — 2026-10-30; placeholder.
