---
title: Withdraw stability report
urls: stability:report_withdraw
views: stability.report_views.report_withdraw
templates: ops/form.html
models: stability.StabilityReport, core.AuditEvent
reviewed: 2026-12-16
summary: Withdraw a stability report awaiting signature that will not be signed, so a new report of the same study or protocol can be written. Quality only.
---

## Common tasks

### Withdraw a report

1. Enter the [[Reason]] it will not be signed.
2. Select [[Withdraw report]]. You return to the report, now Withdrawn.

### Write the replacement

1. On the study's or protocol's page, write a new report. It holds the record as it is then.

## Good to know

- Withdrawing is not signed, but your reason is recorded in the history.
- A withdrawn report stays in the record and is never signed.
- Only a report awaiting signature can be withdrawn. Any quality person can withdraw it.
- If the report changed after you opened this page, the withdrawal is refused. Reload and try again.

## Purpose

Closes a report that will not be signed and frees its study or protocol for a new report.

## Who can use it

- Sign-in required. **quality** role only; others receive 403.

## Layout

- Breadcrumbs (Stability and retention, Reports, SR-n, Withdraw), title "Withdraw SR-n", an introduction, the form, **Cancel** and **Withdraw report**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Withdraw report** | Awaiting signature | Quality | Withdraws; message "SR-n withdrawn."; returns to the report |
| **Cancel** | Always | Quality | Returns to the report |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | audit reason | Text, max 2000 | Yes | Recorded in the history |
| Expected revision (hidden) | `revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **State**: Awaiting signature becomes Withdrawn, the time is stored and the revision rises. A withdrawn report never changes again.
- **Audit**: event `stability_report.withdrawn` with before and after and your reason.
- **Refusals**: "The report changed since you opened it. Reload and try again."; for a report that no longer awaits signature, you are sent back to it with "SR-n is <state>: it no longer changes."

## Related pages

- Stability report
- [Stability reports](/stability/reports/)
