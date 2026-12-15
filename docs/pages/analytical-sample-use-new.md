---
title: Record sample used
urls: analytical:sample_use_new
views: analytical.sample_use_views.sample_use_new
templates: catalog/form.html
models: analytical.SampleUse, analytical.AnalyticalTest, quality.Sample, sampling.SampleAliquot, stability.Pull, quality.Reassessment, core.AuditEvent
reviewed: 2026-12-15
summary: Record the quantity of sample an open test used: for a lot, from the sample or an aliquot; for a stability pull or a reassessment, from what was pulled or sampled. It is deducted from what is left.
---

## Common tasks
### Record the sample a test used
1. Choose [[Taken from]]: the sample or one of its aliquots (including one taken from an aliquot), or for a pull or reassessment its one choice. Each says how much is left.
2. Enter [[Quantity used]], [[Unit]] and [[Used at]]. Add a [[Note]] such as the preparation it was weighed for.
3. Select [[Record sample used]]. The test record opens with the use in its Sample used panel.
### Record another portion
1. Select [[Record sample used]] on the test record again for each preparation that took a portion.
### Back out
1. Select [[Cancel]]. Nothing is recorded.

## Good to know
- You cannot use more than is left. A sample loses its aliquots and direct uses; an aliquot loses the aliquots taken from it and its uses; a pull or a reassessment sample loses what all its tests used.
- Give a unit of the kind the source is counted in. A sample without a receipt, or a pull recorded in another unit (tablets), takes any unit and nothing is deducted.
- The time cannot be in the future, before the sample was received (or taken) or the aliquot taken, or before the pull date or day sampled. Times count to the minute.
- Whoever records a use becomes an author of the test's data and cannot review the test. A use recorded in error is withdrawn, not edited.
- A test that holds a sample use can no longer have a supplier's result stand in for its requirement.

## Purpose

Keep a statement of the quantity of sample each test used, and from what, so that what is left of the sample and its aliquots, of a stability pull or of a reassessment's sample stays traceable.

## Who can use it

- Sign-in required. Analysts only; others receive 403. An unknown test returns 404.
- An account holding only the Admin role is refused (403).
- Refused before the form (back to the test record with an error): a test that is not open ("T-n is <state>: it records nothing more."), a lot that is no longer in quarantine, a pull that is not pulled, is accepted or missed, or whose study is closed, a reassessment concluded or withdrawn, a supplier's result proposed or accepted in place of the test, and nothing usable (each reason is shown, for example "Sample S-1 was disposed of.", "The receipt of sample S-1 is not accepted.", "Nothing is left of aliquot S-1-A1.", "Nothing is left of STB-001 · Long-term 100 days.").

## Layout

- For additional testing the facts show the AT-n record, lot and sample. **Taken from** offers that sample only.

- Breadcrumbs (Testing, the lot, pull or reassessment, the test, Record sample used), title "Record sample used · T-n", the introduction, the facts, then the form in groups Portion and Note, with **Cancel** and **Record sample used**.
- Test of a lot: the introduction "Record the quantity of sample this test used and what it was taken from: the sample itself or one of its aliquots. Record a portion for each preparation that took one. The quantity is deducted from what is left." and the facts Test, Lot, Sample and "Left of <source>" for each source that can be used.
- Test of a stability pull or a reassessment: the introduction "Record the quantity of <pull or RA-n> this test used. Record a portion for each preparation that took one. Where the quantity is counted, it is deducted from what is left.", the facts Test, Stability pull (or Reassessment and Sample) and "Left of <source>".

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record sample used** | Always | Analyst | Saves, shows "<quantity> of <source> recorded as used by T-n." and returns to the test record; refusals appear as an error summary with your entries kept |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Taken from | `SampleUse.sample`, `SampleUse.aliquot` | Choice: for a lot's test, the sample and each aliquot not disposed of or withdrawn that can still be used; for a pull's or reassessment's test, "Stability pull <pull>" or "Reassessment sample <reference>" or “Additional testing sample <reference>” | Yes | What the portion was taken from. An aliquot recorded used up is still offered if something is left. A pull's or reassessment's use names no sample |
| Quantity used | `SampleUse.quantity` | Decimal, up to 4 decimals, more than 0 | Yes | How much was used |
| Unit | `SampleUse.quantity_unit` | Choice: units of the kind the source is counted in; any unit for a sample without a recorded receipt or a pull whose unit is not µg, mg, g, kg, µL, mL, L or units | Yes | Starts as the unit the first source is counted in (g when that is µg, which is not offered) |
| Used at | `SampleUse.used_at` | Date and time, laboratory time zone; starts now | Yes | When the portion was used |
| Note | `SampleUse.note`, `AuditEvent.reason` | Text, max 2000 | No | For example the preparation or the balance used |
| Test, Lot, Sample, Stability pull, Reassessment, Additional testing, Left of ... | — | Display | — | Left is as the choice of source shows it; "Quantity received not recorded" for a sample without a receipt; "<quantity> recorded, not counted: nothing is deducted" for a pull in another unit |

## Rules and hidden logic

- For additional testing the recorded quantity covers all tests of the AT-n record, including repeats. The balance starts with the returned or stored sample amount or the portion already withdrawn from reserve. Each use advances the testing revision and excludes its recorder from the comparison.

- **Checked again on saving**, under locks on the account, the test, its lot, the sample and the aliquot (or its pull and study, or its reassessment): the test is still open, the lot in quarantine (the pull pulled in an active study, the reassessment open) and no supplier result in place; the source is still usable; the quantity is more than zero ("Enter the quantity used, more than zero."), at most 4 decimals ("Give the quantity with at most 4 decimals."), in a unit of the source's kind ("<source> is counted in <unit>: give the quantity in ...") and not more than is left ("Only <quantity> is left of <source>.").
- **Time**: "The time used cannot be in the future." and "Nothing was used from <source> before the sample was received." (or "...the sample was taken." for a sample without a receipt, "...the aliquot was taken.", "...the pull date, <date>." or "...the day it was sampled, <date>."). The minute the source arrived or was taken counts; a pull or reassessment sample counts from the start of its day.
- **No receipt**: a sample whose receipt was not recorded takes any unit and nothing is deducted from it.
- **Pulls and reassessments**: what is left is the quantity pulled or sampled less what every test of that pull or reassessment used. A pull's unit is typed when it is pulled; one that is not µg, mg, g, kg, µL, mL, L or units (however typed, such as mcg or ml) is not counted, takes any unit and nothing is deducted.
- **Effect**: the use, the test's new revision, the new revision of its lot, pull or reassessment (an acceptance or conclusion opened earlier goes stale) and the event `sample_use.recorded` (with the quantity left) are written together. Not a signature: no PIN is asked. Uses are never changed or deleted.
- **Independence**: the recorder counts as an author of the test's data, so cannot review or return it, accept its pull or conclude its reassessment, including with several roles.
- **Where it shows**: the test's Sample used panel and review summary, the Used by tests panels and "Left after" facts of the sample, aliquot, pull and reassessment, and the lot record export.

## Related pages

- Test record (opened from here and returned to)
- Sample record and Aliquot record, Stability pull and Reassessment (what is left)
- Withdraw sample used
