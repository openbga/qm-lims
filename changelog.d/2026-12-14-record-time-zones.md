---
date: 2026-12-14
type: fixed
impact: medium
title: Tell signatures and audit events apart when the clocks go back
area: Whole application
link: core:audit
---
Signatures, record histories and the **Audit trail** show the laboratory time zone and, outside UTC, the offset that distinguishes repeated hours. Sampling, testing, batch checks, investigations and supplier certificates show the offset beside the recorded times. Account activity, dashboard cards and their queues, and notices that retire earlier versions use the abbreviation for each instant. On specifications, methods and sampling plans, **Effective from** and **Effective until** show the same time zone as the picker. The **Rule sets** table also shows the full approval signature on narrow screens.

## Technical notes

The display uses the existing `TIME_ZONE` setting, which defaults to UTC. Stored timestamps, the audit CSV and issued certificates are unchanged.
