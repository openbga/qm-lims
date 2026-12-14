---
date: 2026-12-14
type: fixed
impact: medium
title: Tell signatures and audit events apart when the clocks go back
area: Whole application
link: core:audit
---
Signatures, record histories and the **Audit trail** show the laboratory time zone and, outside UTC, the offset that distinguishes repeated hours. On specifications, methods and sampling plans, **Effective from** and **Effective until** show the same time zone as the picker. The **Rule sets** table also shows the full approval signature on narrow screens.

## Technical notes

The display uses the existing `TIME_ZONE` setting, which defaults to UTC. Stored timestamps, the audit CSV and issued certificates are unchanged.
