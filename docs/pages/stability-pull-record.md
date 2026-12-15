---
title: Record pull
urls: stability:pull_record
views: stability.views.pull_record
templates: ops/form.html
models: stability.Pull, stability.ProtocolTimepoint, laboratory.ResourceUse, core.AuditEvent
reviewed: 2026-12-15
summary: Record that a scheduled stability pull was taken: when, how much, where it is held and in which chamber. Analysts only.
---

## Common tasks
### Record the pull
1. Check [[Pulled on]], which defaults to today, and enter the [[Quantity]] and [[Quantity unit]].
2. Enter [[Where the pull is held]] and, if one is used, choose the [[Storage chamber]].
3. Enter a [[Reason]] and select [[Record pull]].
### Record a pull taken outside its window
1. Enter why in [[Deviation reason]]. The window dates are shown at the top of the page.
2. Select [[Record pull]].
## Good to know
- A pull dated outside its window is refused without a deviation reason.
- Only chambers fit for use are listed, and fitness is checked again when you save.
- You become the puller, so you cannot accept this pull later.
- The pull cannot be dated in the future and cannot be recorded again once saved.

## Purpose

Record that a scheduled pull was collected.

## Who can use it

- Sign-in required. Role: Analyst only; others receive 403.
- An account holding only the Admin role is refused (403) when it opens or submits this page. Admin plus a role listed here has exactly that role's authority, and independence rules (no self-review) still apply.

## Layout

- Breadcrumbs (Studies, study, pull), title "Record pull" with the timepoint, the introduction ("Window <from> to <to>. A pull outside it needs a deviation reason."), the form in one panel, and a **Cancel** / submit row.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record pull** | Always | Role: Analyst only; others receive 403 | Saves, shows "Pull recorded; assign its tests or link its evidence." and returns to the pull record; refusals appear as an error summary and your entries are kept (status 422) |
| **Cancel** | Always | Any | Returns without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Pulled on | `Pull.pulled_on` | Date | Yes | Defaults to today; not in the future |
| Quantity / unit | `Pull.quantity`, `.quantity_unit` | Decimal ≥ 0 (up to 14 digits, 4 places) and text, max 20 | Yes | Quantity pulled |
| Where the pull is held | `Pull.storage_location` | Text, max 120 | Yes | Location |
| Storage chamber | `Pull.chamber` | Equipment fit for use now | No | Only equipment that is fit for use when the page opens is listed (same fitness test as on save); the save checks again while holding your account record, the chamber and its qualification records, so equipment that became unfit meanwhile, including a qualification revocation being signed at that moment, is refused; a laboratory equipment use (activity "stability-storage") is recorded |
| Deviation reason | `Pull.deviation_reason` | Text | Only if outside the window | Why the pull is early or late; blank entries do not count |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the event |

## Rules and hidden logic

- A missing instrument check prevents use when the approved version requires a pass for the current interval. A failure takes the instrument out of service. After maintenance or a repair, the [equipment record](/laboratory/equipment/) shows whether a later passing check or an independently accepted passing calibration is also required.

- Messages: "A pull cannot be dated in the future."; "The pull is outside its window (… to …); record the deviation reason."; "This pull is not awaiting collection."; "The study is no longer active."; an unfit chamber is refused as "<asset ID>: <reasons>".
- Allowed only while the pull is Scheduled and the study is Active. The window is the due date minus and plus the timepoint's window days, inclusive.
- Sets the pull to Pulled, records you as the puller (you cannot later accept it), raises the revision by 1; event `pull.recorded`. Pulled data cannot be re-recorded; assign the pull's tests or link evidence next.

## Related pages

- Pull record
- Assign pull tests and Link pull evidence (next step; use one, never both)
