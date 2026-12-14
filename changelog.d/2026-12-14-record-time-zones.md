---
date: 2026-12-14
type: fixed
impact: medium
title: Tell signatures and audit events apart when the clocks go back
area: Whole application
link: core:audit
---
Signatures, record histories and the **Audit trail** show the laboratory time zone. Outside UTC, the offset at each event distinguishes times that repeat when clocks go back. The **Rule sets** table also shows the full approval signature on narrow screens.

## Technical notes

The display uses the existing `TIME_ZONE` setting, which defaults to UTC. Stored timestamps, the audit CSV and issued certificates are unchanged.
