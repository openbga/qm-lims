---
title: Clear plate count of a method version
urls: catalog:plate_count_clear
views: catalog.views.plate_count_clear
templates: catalog/form.html
models: catalog.MethodRevision, core.AuditEvent
reviewed: 2026-12-01
summary: Remove the plate count from a draft method version. Analysts then enter its results, or a calculation gives them.
---

## Common tasks
### Clear the plate count
1. Check the medium shown under [[Record]].
2. Explain why in [[Reason]], then select [[Clear plate count]]. The method record opens.
### Keep the plate count
1. Select [[Cancel]].
## Good to know
- To change the temperatures, limit or window, use [[Change plate count]] on the method record instead.
- The cleared plate count stays in the history with your reason.
- Clearing makes you an editor of the draft, so you can no longer approve it.
- If someone changes the draft after you open this page, clearing is refused. Reload and try again.

## Purpose

Removes the plate count from a draft method version, so results of tests of that version are entered by the analyst or calculated.

## Who can use it

- Sign-in required. **Quality** role only; others, and an administrator without the quality role, receive 403 Forbidden.
- Only draft versions. Otherwise you are redirected to the method with "The plate count can only be changed on a draft version."

## Layout

- **Breadcrumbs**: Specifications and methods, Methods, method code, "Version N · Clear plate count". Title: "Clear plate count ·" and the version.
- **Intro**: "Analysts then enter the results of this version, or a calculation gives them. Clearing is recorded in the history with your reason."
- **Record card**: Medium ("None" when there is no plate count).
- **Form**: Reason. Buttons **Cancel** and **Clear plate count**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Clear plate count** | Draft version | Quality | Removes the plate count; shows "Plate count cleared from draft <version>." and returns to the method |
| **Cancel** | Always | Quality | Returns to the method |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Medium | `MethodRevision.plate_count` (`medium`) | Text | — | The plate count being cleared. |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Why the plate count is cleared. |
| Expected revision | — | Hidden integer | Yes | Record revision when the page opened. |

## Rules and hidden logic

- **Stale record**: "Record changed. Reload before clearing the plate count."
- **Nothing to clear**: "This version has no plate count." (server).
- **Draft only**: "Only draft revisions can be changed." if the version stopped being a draft meanwhile.
- **Effect**: the record revision rises by 1; audit event `method_revision.plate_count_cleared` keeps the removed plate count and your reason.
- An invalid or refused submission returns the form with status 422, keeps your entries and shows the refusal as a form error.

## Related pages

- Method (record page).
- Plate count of a method version.
