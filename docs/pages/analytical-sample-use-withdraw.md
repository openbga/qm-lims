---
title: Withdraw sample used
urls: analytical:sample_use_withdraw
views: analytical.sample_use_views.sample_use_withdraw
templates: catalog/form.html
models: analytical.SampleUseWithdrawal, analytical.SampleUse, analytical.AnalyticalTest, core.AuditEvent
reviewed: 2026-12-07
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
- Its quantity counts as left of the sample or aliquot again, and an aliquot it kept from being withdrawn may be withdrawn again.
- You can withdraw only while the test is open. After that what it used is kept as recorded.

## Purpose

Correct a quantity of sample recorded as used without erasing it.

## Who can use it

- Sign-in required. Analysts only; others receive 403. An unknown use returns 404.
- An account holding only the Admin role is refused (403).
- A use that was already withdrawn, a test that is not open or a lot that left quarantine returns you to the test record with an error.

## Layout

- Breadcrumbs (Testing, the lot, the test, Withdraw sample used), title "Withdraw sample used · T-n", the introduction ("Withdraw a quantity recorded in error. It stays in the test's record, marked withdrawn, and counts as left again. Record the right quantity afterwards if the test used one."), the facts Test, Taken from, Quantity used and Used (time and who), then the form with **Cancel** and **Withdraw**.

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

- **Refusals**: "This use was already withdrawn."; "T-n is <state>: what it used is kept as recorded."; the lot's reason when it is no longer in quarantine.
- **Checked again on saving**, under locks on the account, the test, its lot, the sample and the aliquot.
- **Effect**: the withdrawal, the test's and the lot's new revisions and the event `sample_use.withdrawn` are written together. Not a signature: no PIN is asked. The use itself is not changed.
- **Independence**: whoever withdraws a use counts as an author of the test's data and cannot review the test.

## Related pages

- Test record (opened from here and returned to)
- Record sample used
