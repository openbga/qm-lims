---
date: 2026-12-14
type: added
impact: high
title: Keep guided worksheets and free-form notes
area: Worksheets
link: worksheets:list
---
Analysts can open **Worksheets** to record free-form notes or follow an independently approved checklist for a method version. They sign the entries for independent review, including deviations and corrections. Naming a sample adds the supporting notes to the lot record and its export without changing any result, certificate or decision.

## Technical notes

Apply the new worksheets migrations. They add versioned checklists, worksheets and append-only entries. Guided steps use the existing bench qualification and resource checks. Worksheet records and their history are additional evidence in the lot export under `worksheets` and `worksheet_entries`.
