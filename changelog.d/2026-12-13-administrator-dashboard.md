---
date: 2026-12-13
type: added
impact: high
title: Open account and validation oversight from the Admin tab
area: Dashboard
link: quality:admin_dashboard
pr: 169
---
The home page now opens the **Admin** tab for administrators. The tab links to locked accounts, accounts with setup still to finish, unused accounts, and rehearsals awaiting quality acceptance. It also shows the last accepted backup-recovery rehearsal and the next periodic review of each kind. In **Users and roles**, administrators can sign a change to the inactivity threshold and review its history.

## Technical notes

- Migration `accounts.0010_inactivity_threshold` adds an optional threshold with no initial value. Each saved change records a `signed.inactivity_threshold_changed` audit event and a signature bound to the new revision.
- The demonstration seeds a backup-recovery rehearsal for independent acceptance by quality and synthetic prior sign-in dates for its fixture accounts.
