---
title: Summary review interval
urls: stability:summary_interval
views: stability.report_views.summary_interval
templates: ops/form.html
models: stability.SummarySchedule, stability.Protocol, core.AuditEvent
reviewed: 2026-12-16
summary: Set how often quality reviews a new signed summary of every study of a protocol, or stop the reviews. Reminders and the quality dashboard show summaries due. Quality only.
---

## Common tasks

### Set how often the summary is reviewed

1. On the protocol's page, open [[More]] and select [[Summary review]].
2. Enter [[Review every (months)]] and the [[Reason]].
3. Select [[Save interval]]. The protocol's details show the interval and when the next summary is due.

### Stop the reviews

1. Leave [[Review every (months)]] empty, enter the [[Reason]] and select [[Save interval]].

## Good to know

- No summary is due until an interval is set.
- With no signed summary yet, the first is due on the day reviews started. Changing the interval does not put it off. After that, it is due the interval after the latest signed summary.
- If you stop the reviews and set an interval again, the next summary is due no earlier than that day. Reviews continue after every study has closed, until you stop them.
- The interval applies to every version of the protocol code.
- Each change is kept: a new interval replaces the old one, which stays in the history.

## Purpose

Sets the periodic review of a protocol's stability summary, which Reminders and the quality dashboard then show when due.

## Who can use it

- Sign-in required. **quality** role only; others receive 403. The action is offered on approved and superseded versions, and on a withdrawn draft of a code with an approved version; not on drafts.

## Layout

- Breadcrumbs (Stability and retention, Protocols, the protocol, Summary review), title "Summary review · SYN-PROTOCOL", an introduction, the form, **Cancel** and **Save interval**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Save interval** | Always | Quality | Records the interval; message "Summary review of SYN-PROTOCOL set."; returns to the protocol |
| **Cancel** | Always | Quality | Returns to the protocol |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Review every (months) | `interval_months` | Whole months, 1 to 120 | No | Empty stops the reviews. Starts with the interval in force |
| Reason | `reason` | Text, max 2000 | Yes | Recorded with the interval and in the history |

## Rules and hidden logic

- **Append only**: each setting is a new record; the latest for the protocol code is in force. The database refuses changing or deleting one.
- **Due date**: while no summary is signed, the day reviews started (the first interval set, or the first set after the reviews were stopped); then the latest signed summary's signing day plus the interval in force, in calendar months, but never before the day reviews started.
- **Refusals**: "That is already the interval in force."; "No summary review interval is set." (when stopping with none set); "Set the summary review of an approved protocol."; "A reason is required."
- **Audit**: event `stability_summary.interval_set` with the previous interval and your reason.

## Related pages

- Stability protocol
- [Reminders](/planning/reminders/)
- [Stability reports](/stability/reports/)
