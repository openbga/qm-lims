---
title: Set aside the plates or tubes
urls: analytical:plates_set_aside
views: analytical.plates.plates_set_aside
templates: analytical/form.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.PlateSet, core.AuditEvent
reviewed: 2026-12-15
summary: Set the plates or tubes of one replicate aside unread, with the reason, when they were dropped or contaminated, the incubator failed or the reading window was missed. That replicate then gives no result.
---

## Common tasks
### Set plates or tubes aside
1. On the test record select [[Set aside]] in the row of the plates or tubes.
2. Check the facts under [[Record]], explain what happened in [[Reason]] and select [[Set the plates aside]] or [[Set the tubes aside]].
### Keep the plates
1. Select [[Cancel]].
## Good to know
- For sample units the action identifies the numbered unit. A set without a result cannot count as a completed unit.
- Plates or tubes can be set aside at any time before they are read, inside or outside the reading window. After the window closes this is the only action left.
- Setting plates or tubes aside cannot be undone, and the replicate keeps its number. It gives no result.
- Quality then records that the test cannot be completed. If the window had opened, this opens an investigation; if not, the test is repeated.
- You become an author of the test's data and cannot review it.

## Purpose

Ends incubating plates, or the tubes of a most probable number, without a reading, recording why: dropped or contaminated plates or tubes, an incubator failure or a reading window that was missed.

## Who can use it

- Sign-in required. **Analyst** role only; others receive 403 Forbidden.
- Before saving, the system checks again that your account is active and you still have the analyst role.
- The **Set aside** link shows in the Plates (or Tubes) panel to analysts while the plates or tubes are incubating and the test is open for work. The server repeats the checks.
- A page that cannot be used redirects to the test record with a warning (see Rules).

## Layout

- **Breadcrumbs**: Testing, the subject, the test number, "Set plates aside" ("Set tubes aside"). Title: "Set aside the plates of replicate N ·" ("Set aside the tubes of replicate N ·") and the test number.
- **Record card**: the test facts and Replicate, Medium, Dilutions plated (Dilutions inoculated for tubes), Incubator and Read between.
- **Form**: Reason. Buttons **Cancel** and **Set the plates aside** (**Set the tubes aside**).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Set the plates aside** / **Set the tubes aside** | The page opens | Analyst | Ends the plates or tubes as Set aside; shows "Plates of replicate N set aside. That replicate gives no result; quality records that the test cannot be completed." ("Tubes of replicate N set aside. ...") and returns to the test record |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `PlateSet.note`, `AuditEvent.reason` | Text, max 2000 | Yes | "For example plates dropped or contaminated, an incubator failure, the reading window missed." For tubes: "For example tubes dropped or contaminated, ..." |

## Rules and hidden logic

- **Redirects with a warning**: "This test is not accepting observations."; the supplier-result or contract laboratory refusals; "This test is not counted on plates."; "These plates were already read, found not countable or set aside." ("These tubes were already read, ...").
- **Validation**: a blank reason is refused (status 422, nothing saved).
- **Bench check**: your qualification for the method is checked at the bench. A refusal shows as "Refused: ...", rolls the action back and is audited by the bench; the evidence of an accepted check is kept on the plates or tubes.
- **Effect**: in one transaction the plates or tubes end as Set aside with you, the server's time and the bench evidence, the test revision and the lot or pull revision rise by 1, and `plates.set_aside` is audited with your reason, `readable` (whether the reading window had opened when you set them aside) and the evidence. The database allows a set to end once and never deletes it.
- **After the window opened**: plates or tubes set aside unread once they could be read are listed as outside the limits ("plates of replicate N: set aside unread once they could be read, not shown to meet the limits", or "tubes of replicate N: ..."). Recording the test as not completed then opens an investigation instead of a repeat, and the lot cannot be rejected until it is concluded. Plates or tubes set aside before the window opened still lead to a repeat.
- **Authorship**: whoever started or set aside plates or tubes counts as generating the test's data and is excluded from reviewing it and from signing it as not completed.

## Related pages

- Test record (return target).
- Plates or tubes into the incubator, Read the plates or tubes.
- Record that a test cannot be completed.
