---
date: 2026-12-14
type: added
impact: high
title: Request a nonconformance in OpenBGA Lab Ops
area: Investigations
link: analytical:investigation_list
pr: 179
---
On a connected deployment, request a Lab Ops nonconformance when escalating or concluding an investigation, starting or concluding an impact assessment, or from either record. The record shows when delivery is waiting and links to the nonconformance once Lab Ops returns its number. Quality can cancel an undelivered request on an open record and enter a reference by hand. The record then shows who cancelled it and why. A request that is waiting or delivered counts at the conclusion. If Lab Ops permanently refuses delivery, cancel the request and enter a reference by hand first. Cancel any undelivered request before withdrawing an assessment. The lot record export and the product review data list the request with its number or its delivery state.

The delivery account is read-only in **Users and roles**. A lot export keeps the receipt for a shared assessment without its message, which can name other lots.

## Technical notes

Run migrations before enabling the connection. Set `LAB_OPS_BASE_URL`, `LAB_OPS_TOKEN` and `LAB_OPS_QM_BASE_URL` and schedule `python manage.py deliver_lab_ops_requests` every minute. A failed delivery is retried after one minute, then at doubling intervals up to one hour. The command exits with an error when an attempt could not be recorded, after attempting the other requests. A conclusion signed while delivery is waiting keeps the saved request in its signed evidence. The lot record export has a new section, `lab_ops_requests`. The operations guide says what to do when delivery of a request stops, and not to migrate `nonconformances` back past `0003` once requests exist.
