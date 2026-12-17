---
date: 2026-12-16
type: fixed
impact: low
title: Equipment work with a service report and identity changes no longer fail when server clocks differ
area: Laboratory
link: laboratory:equipment_list
---
Recording maintenance or a repair with a service report, or changing an instrument's manufacturer, model or serial number, could fail with a server error when the database server's clock ran slightly ahead of the application server's. Both now succeed whatever the difference between the two clocks.

## Technical notes

- Migration `laboratory.0021_equipment_log_clock`. A service report's upload time now comes from the database (`statement_timestamp()` as the column default), so the guard that accepts a report only in the transaction that stores its work compares one clock with itself.
- The guard on equipment identity changes no longer compares the audit entry's time with the transaction start. It still requires the reasoned `equipment.identity_changed` entry that states the identity and revision before and after the change. The guard now also refuses an equipment revision lower than the current one, so an entry of an earlier change cannot be used again.
- No data changes. Migrations run before the new version serves requests, as usual; there is no other upgrade step.
