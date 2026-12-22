# Website and Landing Page

**Status:** v1 — 2026-12-21; first requirements written: each case has its own page on the public website, and there is a help page, each with a fixed link that processes print. The rest is not written yet. What changed in each version is in the [change log](#change-log) at the end.
**Audience:** developers and agents building the public website

The public website: the landing page people reach before signing in, and what it offers
without an account.

## 1. Case page

| ID | Requirement |
|---|---|
| `WEB-01` | [OWNER] From the landing page, a person can search for a case and open that case's page, which shows the case's details, including its next hearing date. |
| `WEB-02` | [OWNER] Each case's page has its own fixed link, which opens that page directly without searching. |
| `WEB-03` | [OWNER] Processes that point the reader to the next hearing date print this link, and their QR code opens it: the summons, the warrants and the proclamation (see the [Process Templates](https://docs.superhuman.com/d/_dKtL_rwN6Qw/_suacCO2uUvDZ) page). |

## 2. Help page

| ID | Requirement |
|---|---|
| `WEB-04` | [OWNER] The website has a help page with its own fixed link. The summons prints this link (see the [Process Templates](https://docs.superhuman.com/d/_dKtL_rwN6Qw/_suacCO2uUvDZ) page). |

## 3. Open questions

| ID | Question | Blocking |
|---|---|---|
| `Q-1` | Which of a case's details does the case page show, beyond its next hearing date? | Yes |
| `Q-2` | What does the help page contain? | Yes |

## Change log

- v1 — 2026-12-21; §1 Case page added (`WEB-01` to `WEB-03`): a case's page on the public website, reached by search, with a fixed link that the summons, warrants and proclamation print and open by QR code. `Q-1` added. §2 Help page added (`WEB-04`): a help page with a fixed link that the summons prints; `Q-2` added.
- v0 — 2026-10-30; placeholder.
