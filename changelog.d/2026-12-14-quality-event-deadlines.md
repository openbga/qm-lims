---
date: 2026-12-14
type: added
impact: high
title: Track due dates for linked deviations and corrective actions
area: Dashboard
link: quality:quality_dashboard
---
On a lot or test, quality staff can use **Record due date** to enter the date supplied by the quality system. **Deviations and corrective actions due** on the quality dashboard lists each event due through today once, even across several lots. Use **Clear due date** when the reminder no longer applies.

## Technical notes

Migration `quality.0016_quality_event_deadlines` adds append-only dates and associations with the links they cover. The audit trail records `quality_event.deadline_recorded`, `quality_event.deadline_updated` and `quality_event.deadline_cleared`. Each lot export includes the dates that applied to its links in `quality_event_deadlines`. Existing references start without dates. No external system is contacted.
