---
title: Set aside the plates
urls: analytical:plates_set_aside
views: analytical.plates.plates_set_aside
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.PlateSet, core.AuditEvent
reviewed: 2026-12-01
summary: Set the plates of one replicate aside unread, with the reason, when they were dropped or contaminated, the incubator failed or the reading window was missed. That replicate then gives no result.
---

## Common tasks
### Set plates aside
1. On the test record select [[Set aside]] in the row of the plates.
2. Check the facts under [[Record]], explain what happened in [[Reason]] and select [[Set the plates aside]].
### Keep the plates
1. Select [[Cancel]].
## Good to know
- Plates can be set aside at any time before they are read, inside or outside the reading window. After the window closes this is the only action left.
- Setting plates aside cannot be undone, and the replicate keeps its number. It gives no result.
- Quality then records that the test cannot be completed. If the window had opened, this opens an investigation; if not, the test is repeated.
- You become an author of the test's data and cannot review it.

## Purpose

Ends incubating plates without a reading, recording why: dropped or contaminated plates, an incubator failure or a reading window that was missed.

## Who can use it

- Sign-in required. **Analyst** role only; others receive 403 Forbidden.
- The **Set aside** link shows in the Plates panel to analysts while the plates are incubating and the test is open for work. The server repeats the checks.
- A page that cannot be used redirects to the test record with a warning (see Rules).

## Layout

- **Breadcrumbs**: Testing, the subject, the test number, "Set plates aside". Title: "Set aside the plates of replicate N ·" and the test number.
- **Record card**: the test facts and Replicate, Medium, Dilutions plated, Incubator and Read between.
- **Form**: Reason. Buttons **Cancel** and **Set the plates aside**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Set the plates aside** | The page opens | Analyst | Ends the plates as Set aside; shows "Plates of replicate N set aside. That replicate gives no result; quality records that the test cannot be completed." and returns to the test record |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `PlateSet.note`, `AuditEvent.reason` | Text, max 2000 | Yes | "For example plates dropped or contaminated, an incubator failure, the reading window missed." |

## Rules and hidden logic

- **Redirects with a warning**: "This test is not accepting observations."; the supplier-result or contract laboratory refusals; "This test is not counted on plates."; "These plates were already read, found not countable or set aside."
- **Validation**: a blank reason is refused (status 422, nothing saved).
- **Bench check**: your qualification for the method is checked at the bench. A refusal shows as "Refused: ...", rolls the action back and is audited by the bench; the evidence of an accepted check is kept on the plates.
- **Effect**: in one transaction the plates end as Set aside with you, the server's time and the bench evidence, the test revision and the lot or pull revision rise by 1, and `plates.set_aside` is audited with your reason, `readable` (whether the reading window had opened when you set them aside) and the evidence. The database allows a plate set to end once and never deletes it.
- **After the window opened**: plates set aside unread once they could be read are listed as outside the limits ("plates of replicate N: set aside unread once they could be read, not shown to meet the limits"). Recording the test as not completed then opens an investigation instead of a repeat, and the lot cannot be rejected until it is concluded. Plates set aside before the window opened still lead to a repeat.
- **Authorship**: whoever started or set aside plates counts as generating the test's data and is excluded from reviewing it and from signing it as not completed.

## Related pages

- Test record (return target).
- Plates into the incubator, Read the plates.
- Record that a test cannot be completed.
