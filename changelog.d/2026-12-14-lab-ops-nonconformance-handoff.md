---
date: 2026-12-14
type: added
impact: high
title: Request a nonconformance in OpenBGA Lab Ops
area: Investigations
link: analytical:investigation_list
pr: 179
---
On a connected deployment, request a Lab Ops nonconformance when escalating or concluding an investigation or starting or concluding an impact assessment. The record shows when delivery is waiting and links to the nonconformance once Lab Ops returns its number. Quality can cancel an undelivered request on an open record and enter a reference by hand.

## Technical notes

Run migrations before enabling the connection. Set `LAB_OPS_BASE_URL`, `LAB_OPS_TOKEN` and `LAB_OPS_QM_BASE_URL` and schedule `python manage.py deliver_lab_ops_requests`. A conclusion signed while delivery is waiting keeps the saved request in its signed evidence.
