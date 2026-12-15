---
title: Withdraw sample used
urls: analytical:sample_use_withdraw
views: analytical.sample_use_views.sample_use_withdraw
templates: catalog/form.html
models: analytical.SampleUseWithdrawal, analytical.SampleUse, analytical.AnalyticalTest, core.AuditEvent
reviewed: 2026-12-15
summary: Withdraw a quantity of sample recorded as used in error, while the test is open. It stays in the test's record marked withdrawn, and its quantity counts as left again.
---

## Common tasks
### Withdraw a quantity recorded in error
1. Check the facts: the test, what it was taken from, the quantity and who used it and when.
2. Write in [[Reason]] why the quantity was recorded in error.
3. Select [[Withdraw]]. The test record opens with the use marked Withdrawn.
### Back out
1. Select [[Cancel]]. Nothing is recorded.

## Good to know
- Withdraw only a quantity recorded in error. Record the right quantity afterwards if the test used one.
- The use stays in the test's record, struck through and marked Withdrawn with your reason. It is never deleted.
- Its quantity counts as left again (of the sample, aliquot, pull or reassessment sample), and an aliquot it kept from being withdrawn may be withdrawn again.
- You can withdraw only while the test is open and its lot, pull or reassessment takes testing. After that what it used is kept as recorded.

## Purpose

Correct a quantity of sample recorded as used without erasing it.

## Who can use it

- Sign-in required. Analysts only; others receive 403. An unknown use returns 404.
- An account holding only the Admin role is refused (403).
- A use that was already withdrawn, a test that is not open, a lot that left quarantine, a pull that is accepted or missed (or its study closed) or a reassessment concluded or withdrawn returns you to the test record with an error.

## Layout

- Breadcrumbs (Testing, the lot, pull or reassessment, the test, Withdraw sample used), title "Withdraw sample used · T-n", the introduction ("Withdraw a quantity recorded in error. It stays in the test's record, marked withdrawn, and counts as left again. Record the right quantity afterwards if the test used one."), the facts Test, Taken from, Quantity used and Used (time and who), then the form with **Cancel** and **Withdraw**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Withdraw** | Always | Analyst | Saves, shows "<quantity> of <source> withdrawn from T-n; it counts as left again." and returns to the test record; a missing reason is an error summary |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `SampleUseWithdrawal.reason`, `AuditEvent.reason` | Text, max 2000 | Yes | Why the quantity was recorded in error ("A reason is required.") |
| Test, Taken from, Quantity used, Used | — | Display | — | The use being withdrawn |

## Rules and hidden logic

- For an AT-n test the quantity returns to the available balance of the additional testing sample. It leaves the original reserve withdrawal unchanged. The action needs an open test and open AT-n record, advances both revisions and excludes you from signing the comparison.

- **Refusals**: "This use was already withdrawn."; "T-n is <state>: what it used is kept as recorded."; the lot's reason when it is no longer in quarantine, or the pull's or reassessment's when it takes no more testing (for example "This pull is accepted; its tests take no more work.").
- **Checked again on saving**, under locks on the account, the test, its lot, the sample and the aliquot (or its pull and study, or its reassessment).
- **Effect**: the withdrawal, the new revisions of the test and of its lot, pull or reassessment, and the event `sample_use.withdrawn` (with the quantity left) are written together. Not a signature: no PIN is asked. The use itself is not changed.
- **Independence**: whoever withdraws a use counts as an author of the test's data and cannot review the test, accept its pull or conclude its reassessment.

## Related pages

- Test record (opened from here and returned to)
- Record sample used
