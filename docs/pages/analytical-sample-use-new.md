---
title: Record sample used
urls: analytical:sample_use_new
views: analytical.sample_use_views.sample_use_new
templates: catalog/form.html
models: analytical.SampleUse, analytical.AnalyticalTest, quality.Sample, sampling.SampleAliquot, core.AuditEvent
reviewed: 2026-12-07
summary: Record the quantity of sample an open test of a lot used and whether it came from the sample itself or one of its aliquots. The quantity is deducted from what is left.
---

## Common tasks
### Record the sample a test used
1. Choose [[Taken from]]: the sample or one of its aliquots. Each choice says how much is left.
2. Enter [[Quantity used]], [[Unit]] and [[Used at]]. Add a [[Note]] such as the preparation it was weighed for.
3. Select [[Record sample used]]. The test record opens with the use in its Sample used panel.
### Record another portion
1. Select [[Record sample used]] on the test record again for each preparation that took a portion.
### Back out
1. Select [[Cancel]]. Nothing is recorded.

## Good to know
- You cannot use more than is left of what you take from. The sample's left is reduced by its aliquots and by uses taken from it directly.
- Give the unit in the same kind as the source is counted in (mass, volume or items). A sample without a recorded receipt takes any unit and nothing is deducted.
- The time cannot be in the future or before the sample was received (or taken, if never received) or the aliquot was taken. Times count to the minute.
- Whoever records a use becomes an author of the test's data and cannot review the test. A use recorded in error is withdrawn, not edited.
- A test that holds a sample use can no longer have a supplier's result stand in for its requirement.

## Purpose

Keep a statement of the quantity of sample each test used, and from what, so that what is left of the sample and its aliquots stays traceable.

## Who can use it

- Sign-in required. Analysts only; others receive 403. An unknown test returns 404.
- An account holding only the Admin role is refused (403).
- Refused before the form (back to the test record with an error): a test that is not of a lot ("The quantity of sample used is recorded on the tests of a lot, not on those of a stability pull or a reassessment."), a test that is not open ("T-n is <state>: it records nothing more."), a lot that is no longer in quarantine, a supplier's result proposed or accepted in place of the test, and a sample and aliquots with nothing usable (each reason is shown, for example "Sample S-1 was disposed of.", "The receipt of sample S-1 is not accepted.", "Nothing is left of aliquot S-1-A1.").

## Layout

- Breadcrumbs (Testing, the lot, the test, Record sample used), title "Record sample used · T-n", the introduction ("Record the quantity of sample this test used and what it was taken from: the sample itself or one of its aliquots. Record a portion for each preparation that took one. The quantity is deducted from what is left."), the facts Test, Lot, Sample and "Left of <source>" for each source that can be used, then the form in groups Portion and Note, with **Cancel** and **Record sample used**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record sample used** | Always | Analyst | Saves, shows "<quantity> of <source> recorded as used by T-n." and returns to the test record; refusals appear as an error summary with your entries kept |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Taken from | `SampleUse.sample`, `SampleUse.aliquot` | Choice: the sample and each aliquot not disposed of or withdrawn that can still be used | Yes | What the portion was taken from. An aliquot recorded used up is still offered if something is left |
| Quantity used | `SampleUse.quantity` | Decimal, up to 4 decimals, more than 0 | Yes | How much was used |
| Unit | `SampleUse.quantity_unit` | Choice: units of the kind the source is counted in; any unit for a sample without a recorded receipt | Yes | Starts as the unit of the first source |
| Used at | `SampleUse.used_at` | Date and time, laboratory time zone; starts now | Yes | When the portion was used |
| Note | `SampleUse.note`, `AuditEvent.reason` | Text, max 2000 | No | For example the preparation or the balance used |
| Test, Lot, Sample, Left of ... | — | Display | — | Left is as the choice of source shows it; "Quantity received not recorded" for a sample without a receipt |

## Rules and hidden logic

- **Checked again on saving**, under locks on the account, the test, its lot, the sample and the aliquot: the test is still open, the lot in quarantine and no supplier result in place; the source is still usable; the quantity is more than zero ("Enter the quantity used, more than zero."), at most 4 decimals ("Give the quantity with at most 4 decimals."), in a unit of the source's kind ("<source> is counted in <unit>: give the quantity in ...") and not more than is left ("Only <quantity> is left of <source>.").
- **Time**: "The time used cannot be in the future." and "Nothing was used from <source> before the sample was received." (or "...the sample was taken." for a sample without a receipt, or "...the aliquot was taken."). The minute the source arrived or was taken counts.
- **No receipt**: a sample whose receipt was not recorded takes any unit and nothing is deducted from it.
- **Effect**: the use, the test's new revision, the lot's new revision and the event `sample_use.recorded` (with the quantity left) are written together. Not a signature: no PIN is asked. Uses are never changed or deleted.
- **Independence**: the recorder counts as an author of the test's data, so cannot review or return it, including with several roles.
- **Where it shows**: the test's Sample used panel and review summary, the sample's and aliquot's Used by tests panels, the lot record export and the "Left after" facts of the sample and aliquots.

## Related pages

- Test record (opened from here and returned to)
- Sample record and Aliquot record (what is left)
- Withdraw sample used
