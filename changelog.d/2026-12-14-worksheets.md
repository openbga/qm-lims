---
date: 2026-12-14
type: added
impact: high
title: Keep guided worksheets and free-form notes
area: Worksheets
link: worksheets:list
---
Analysts can open **Worksheets** to record free-form notes or follow an independently approved checklist for a method version. From an assigned lot test, **Open guided worksheet** links its sample, result and batch checks so reviewers can see exceptions before the full signed record. Naming a sample adds the supporting notes to the lot record and its export without changing any result, certificate or decision.

## Technical notes

Apply the new worksheets migrations. They add versioned checklists, worksheets and append-only entries. Guided steps use the existing bench qualification and resource checks. A linked worksheet stores the test reference and freezes its evidence at each signature. Required batch checks must pass for submission and review. Worksheet records and their history are additional evidence in the lot export under `worksheets` and `worksheet_entries`.

If a test submission, return or batch assignment finishes while the same person is signing a linked worksheet, the worksheet asks for a fresh review of the changed evidence. The test action rechecks the current role after waiting. Every submitter of the linked test remains excluded from reviewing or returning the worksheet.
