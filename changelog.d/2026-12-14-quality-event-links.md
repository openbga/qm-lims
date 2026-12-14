---
date: 2026-12-14
type: added
impact: high
title: Link lots and test results to events in the quality system
area: Lots
link: quality:lot_list
---
Quality staff can use **Link quality event** on a lot or a submitted test result to reference an external deviation, corrective or preventive action, change or complaint. Enter the event number in **Find lot** to see the affected lots. The lot export keeps corrections and withdrawals, and a link changes no signed decision or hold.

## Technical notes

Migration `quality.0015_quality_event_links` adds an append-only table for external references. Entries, corrections and withdrawals record the actor and reason under `quality_event.link_recorded`, `quality_event.link_corrected` and `quality_event.link_withdrawn`. The lot export includes them in the `quality_events` section. The type dictionary includes event definitions only for sections with records. The application makes no requests to the external system.
