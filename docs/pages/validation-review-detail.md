---
title: Periodic review record
urls: validation:review_detail
views: validation.review_views.review_detail
templates: ops/record.html
models: validation.PeriodicReview, validation.ReviewFinding, validation.AccessDecision, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-19
summary: One periodic review: its findings and the evidence gathered for its kind. While open the evidence is live and the reviewer records decisions and findings; once concluded it is frozen with its SHA-256.
---

## Common tasks

### Record a decision on an account (access review)

1. In the [[Accounts]] table, select [[Record decision]] on the account's row.
2. Decide on that page. A row with [[Change decision]] already has a decision that you can replace.

### Record a finding

1. Select [[Record finding]]. It shows only to the reviewer while the review is open.
2. Describe what was found and the action, then save.

### Conclude the review

1. Select [[Conclude]]. It shows only to the reviewer, while the review is open and they took no part in what it covers.
2. Choose the outcome and sign with your PIN on that page.

### Close or withdraw a finding

1. In the [[Findings]] table, select [[Close]] when the action is done, or [[Withdraw]] for one recorded in error.

## Good to know

- While the review is open the evidence is live and changes as the records change. Concluding freezes it.
- A decision is out of date when the account's roles or state changed after it. Decide again before concluding.
- A finding is closed with a signature, before or after the review is concluded. It is withdrawn only while the review is open.
- A cancelled review shows only its findings; it has no evidence section.

## Purpose

Shows one periodic review: facts, findings and the evidence for its kind (accounts for an access review, exceptions and sampled events for an audit trail review, release, intended use and configuration for a system review). The reviewer works here until concluding.

## Who can use it

- Sign-in required. **quality**, **auditor** and **admin** can open it; others receive 403.
- **Record finding** shows to the reviewer while the review is open and they took no part in what it covers. **Conclude** shows to the reviewer while open when they took no part in what the review covers. **Cancel review** (in the more-actions menu) shows to the reviewer or a quality person while open and with no open findings. A shown control can still be refused when you use it.
- **Record decision** shows on an account row of an open access review to a quality person or auditor who may decide on it: the reviewer for any account but their own; another quality person or auditor for the reviewer's account. Nobody decides on their own account.
- **Close** shows on open findings to quality and auditor (unless the review is cancelled), except to the person a finding's account names. **Withdraw** shows on open findings to the person who recorded the finding while the review is open, never on a finding about their own account.

## Layout

- Breadcrumbs (Validation, Periodic reviews, PR-n), title "<Kind> review · <period>", the status, **Revision**, and the header actions above.
- **Facts**: Review of, Period, Procedure, Reviewer, Opened; for an audit trail review "Drawn at random" ("N of M events asked for"); once concluded Outcome, Summary, Quality system records considered (system review only), Concluded, Next review due, **Evidence SHA-256**; when cancelled, Cancelled.
- **Notice**: one of "You cannot perform this review" (the reviewer took part in what it covers), "Decisions needed" (N active accounts need a current decision), "Changes or re-validation needed" (concluded system review, red), or "What a periodic review does".
- **Findings** (first section): No., What was found, Action, Quality system reference, Due, Status, and the **Close** and **Withdraw** links. Empty: "No findings recorded." Statuses: "Open", "Open: overdue" (past its due date), "Closed" (with what was done), "Withdrawn".
- **Access review**: **Accounts** (Account, Roles, State, Last sign-in, Second factor, Look at, Decision, and **Record decision** or **Change decision**) and "Changes to other people's accounts in the period". Decision cell: "Inactive: no decision needed", "No decision", "Out of date", or "Access confirmed" / "Change needed" with finding number, note and who. "Look at" flags: Administrator with a laboratory role, Superuser, No role, Never signed in, No sign-in since the period began, Shared demonstration account.
- **Audit trail review**: **Exceptions** (six lists with counts, each linking to its events), **Events drawn at random** and "Activity in the period (N events)" by action.
- **System review**: Release and intended use, Rehearsals performed in the period, Configuration approved in the period, Access and audit trail reviews concluded in the period, Findings of other reviews still open.
- **History**: the signatures and audit history of the review and its findings.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record finding** | Review open | Its reviewer | Opens the finding form |
| **Conclude** | Review open, reviewer not involved | Its reviewer | Opens the signing page |
| **Cancel review** | Open, no open findings | Reviewer or quality | Opens the cancel form |
| **Record decision** / **Change decision** | Open access review, account row | As above | Opens the decision form |
| **Close** | Finding open | Quality, auditor, not the account it names | Opens the signing page |
| **Withdraw** | Finding open, review open | Its recorder, not the account it names | Opens the withdraw form |
| Exception list name | Count above zero | Any viewer | Opens that list of events |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Review of | `PeriodicReview.kind` | Choice | — | Access, Audit trail or System |
| Period | `period_start`, `period_end` | Dates | — | The days covered |
| Procedure | `PeriodicReview.procedure_ref` | Text | — | The laboratory's procedure with its revision |
| Reviewer | `PeriodicReview.reviewer` | Person | — | Who opened and performs it |
| Outcome | `PeriodicReview.outcome` | Choice | — | No findings; Findings with actions; Changes or re-validation needed (system only) |
| Due | `ReviewFinding.due_on` | Date | — | The due date in each Findings row, or a dash when no date was set |
| Next review due | `PeriodicReview.next_due` | Date | — | Feeds the Reminders page |
| Evidence SHA-256 | `PeriodicReview.evidence_sha256` | 64 hex characters | — | Checksum of the frozen evidence, bound by the signature |
| Revision | `PeriodicReview.revision` | Integer | — | Raised by every decision, finding recorded or withdrawn, conclusion or cancellation |

## Rules and hidden logic

In additional laboratories an access review covers only the accounts assigned here and the roles each holds here. Each additional lab records changes to its own assignments for the review and its independence check. The original lab reviews the entire account directory and the central record of assignment changes.

- The number of actions still open in the status uses the laboratory’s number format. Counts inside the evidence frozen at conclusion keep their original form.
- The period, next review date and due dates in Findings use the laboratory’s date format. Dates within the evidence frozen at conclusion stay as recorded.
- **Live and frozen**: an open review gathers its evidence each time the page opens. A concluded one shows the evidence its signature froze; findings still show their current state, so a later closure appears beside the frozen list.
- **Status**: "Open"; "Cancelled"; "Concluded", "Concluded: N action(s) open" or "Concluded: re-validation needed".
- **Decisions** are appended and the latest per account counts; each records the account's roles and active state at that time. One needing a change creates a finding; withdrawing that finding makes the decision out of date.
- **Exception lists** list each event once, under the first list it belongs to. Refused signatures and sign-in controls are about a person; the reviewer acted in none of the others.
- **System evidence** compares the release running with the accepted release and shows the configuration changed since the accepted intended use.

## Related pages

- [Periodic reviews](/validation/reviews/)
- Record decision, Record finding, Conclude review, Cancel review, Close finding, Withdraw finding
- Exception events
- [Intended use](/validation/)
