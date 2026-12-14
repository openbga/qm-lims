---
date: 2026-12-14
type: added
impact: high
title: Follow up on open Lab Ops nonconformances after signing a conclusion
area: Impact assessments
link: impact:list
---
Investigations and impact assessments show the last successful **Lab Ops status** check and its time. Quality and reviewers can use **Open Lab Ops nonconformances** to find concluded records that still need attention. The quality dashboard links to the same list under **Open investigations**.

## Technical notes

Run migrations and schedule `python manage.py refresh_lab_ops_statuses` alongside delivery. The connection token needs `nc.read` as well as `nc.open`. Status changes and outages are audited separately. The signed record, lot export and product review stay unchanged.
