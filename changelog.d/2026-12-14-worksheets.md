---
date: 2026-12-14
type: added
impact: high
title: Keep guided worksheets and free-form notes
area: Worksheets
link: worksheets:list
---
In **Worksheets**, analysts can keep free-form notes with a planned date, a plan reference and an ID for an existing structure or archive record. From an assigned lot test, **Open guided worksheet** uses an independently approved checklist and shows the test result and batch checks before the notes. Naming a sample includes all entries and corrections in the lot record and its export without changing any result, certificate or decision.

## Technical notes

Apply the new worksheets migrations. They add versioned checklists, worksheets and append-only entries. Guided steps use the existing bench qualification and resource checks. A linked worksheet stores the test reference and freezes its evidence at each signature. Required batch checks must pass for submission and review. Worksheet records and their history are additional evidence in the lot export under `worksheets` and `worksheet_entries`. Blank plan and site reference fields are omitted from the signed entry history so older submissions can still be reviewed. Update all application workers before recording references.

If a test submission, return or batch assignment finishes while the same person is signing a linked worksheet, the worksheet asks for a fresh review of the changed evidence. The test action rechecks the current role after waiting. Every submitter of the linked test remains excluded from reviewing or returning the worksheet.
