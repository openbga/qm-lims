---
date: 2026-12-14
type: changed
impact: medium
title: Follow due dates from dashboards and reminders to the same dates on records
area: Whole application
link: validation:finding_list
---
The laboratory’s chosen date format now follows you from the **Auditor** dashboard to **Findings** and **Periodic reviews**. It also applies to dates on equipment, training, stock, supplier, method evidence, proficiency, assessment and stability pages. Current quality event deadlines, worksheet plans and full dates of manufacture follow the same setting. Times, signing summaries and date entry keep their existing formats.

## Technical notes

The existing `DISPLAY_DATE_FORMAT` setting controls read-only calendar dates. The default stays ISO. Sort order, links, recorded values, signatures and exports are unchanged. No migration is needed.
