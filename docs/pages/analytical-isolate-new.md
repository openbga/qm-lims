---
title: Record isolate
urls: analytical:isolate_new
views: analytical.isolate_views.isolate_new
templates: catalog/form.html
models: analytical.Isolate, analytical.AnalyticalTest, quality.Lot, core.AuditEvent
reviewed: 2026-12-15
summary: Record a colony picked from a count in CFU or a presence or absence test of a lot, a stability pull or a reassessment for identification, describing what the colony looks like. Analyst only.
---

## Common tasks

### Record an isolate

1. On the test record, select [[Record isolate]].
2. Describe the [[Colony]] so it can be told apart from the others picked.
3. Select [[Record isolate]]. The isolate opens; record its identification from there.

### Record several isolates

1. Record one isolate, then select [[Record isolate]] again on the test record for the next colony.

## Good to know

- A count in CFU offers an isolate once a current replicate shows colonies. A presence or absence test offers one at any time, since its suspect colonies are identified before its result is decided.
- Release closes the original tests. Additional tests on AT-n remain open until their comparison is signed. A test later found invalid or not completed still takes isolates.
- Once an isolate is picked from a count, that count cannot be corrected to no growth.
- You record the isolate only. What it was identified as is recorded later and reviewed by someone else. The lot, pull or reassessment waits for it.

## Purpose

Records an isolate of a test of a lot, a stability pull or a reassessment: the appearance of the colony picked.

## Who can use it

- Sign-in required. **analyst** role only; others, including admin alone, receive 403. An unknown test gives 404.
- When recording is refused, you return to the test record with the reason as an error message.

## Layout

- A form dialog (a plain page without JavaScript), title "Record isolate · T-n". Breadcrumbs (Testing, the lot number, pull identifier or reassessment label, the test, Record isolate). Introduction: "Record each colony picked for identification, one isolate at a time. Record what it was identified as from the isolate's page once the result is in.", followed while the decision is still to take by "The lot is not released until every isolate of its tests has a reviewed identification.", "The pull is not accepted until every isolate of its tests has a reviewed identification." or "The reassessment is not concluded until every isolate of its tests has a reviewed identification."
- **Record** panel: Lot, Stability pull, Reassessment or Additional testing (linked, with the lot beneath), Sample (for a pull its time point and pulled date, for a reassessment its sample and sampled date), Test, Acceptance, Result ("Result <value>" once evaluated, "Replicates <values> <unit>" before, or "No result yet").
- **Form section** Isolate: Colony. The note "What you record is kept in the audit trail under your name." Buttons **Cancel** (to the test) and **Record isolate**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record isolate** | Always | Analyst | Records; message "LI-n recorded from T-n code."; opens the isolate |
| **Cancel** | Always | Analyst | Returns to the test record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Colony | `Isolate.colony` | Text | Yes | What the colony looks like on the plate: dilution, size, colour, shape, surface |

## Rules and hidden logic

- For an additional test, the AT-n record must still be open. Recording the isolate raises its revision, blocks the comparison until identification is reviewed and excludes the recorder from signing that comparison.

- **Which tests**: only a test of a lot, a stability pull or a reassessment whose result is a count in CFU or a presence or absence of a microorganism; any other test: "<test> is neither a count in CFU nor a test for the presence or absence of a microorganism: no isolate is taken from it."
- **When it is refused**: once the lot is released ("Lot LOT is released: the isolates of its tests and their identifications no longer change."), or when the pull or reassessment takes no more testing (for example "This pull is accepted; its tests take no more work."). A pull takes isolates only while it is pulled in an active study; a reassessment only while open.
- **Count without growth**: "<test> has no replicate that shows colonies: an isolate is taken from a count once it shows growth." A replicate shows colonies when it is equal to a value above 0; a less-than value shows none.
- **Checks on saving** (under the test and lot locks): "Describe the colony." and the refusals above, checked again.
- **Effect**: one transaction stores the isolate at revision 1, raises the revision of a lot in Quarantine, of the pull or of the reassessment (so a disposition, acceptance or conclusion page opened earlier is refused as stale) and writes audit event `lot_isolate.recorded` with the isolate, its test and, for a count, the replicates that showed colonies. The recorder cannot review its identification, sign the lot's QC disposition, accept the pull or conclude the reassessment.
- **Database guards**: an isolate is never deleted or changed (only its revision rises), and is refused for a test that takes none, a count without a replicate showing colonies, or a released lot, a pull that is not awaiting acceptance in an active study or a reassessment that is not open.

## Related pages

- Test record
- Isolate record (after saving)
- [Isolates](/testing/isolates/)
