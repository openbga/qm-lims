---
date: 2026-12-19
type: added
impact: medium
title: A connected AI assistant can look up equipment and reagent or standard lots, once an administrator allows it
area: Account access
link: assistants:access
pr: 247
---
**Assistant access** has two more look-ups, **Equipment** and **Reagents and standards**, each off until an administrator signs it on. With **Equipment** on, a connected assistant gives an exact asset ID and receives the asset ID, the fitness for use as the equipment list shows it that day (such as **Ready**, **Calibration overdue**, **Not qualified** or **Out of service**) and the link to the equipment page. With **Reagents and standards** on, it gives the exact identifier of a reagent, reference standard or prepared solution lot and receives the identifier, the kind, the state as the reagents and standards list shows it that day (such as **Released**, **Expiring soon**, **Expired** or **Rejected**) and the link to the lot page. Neither returns anything else: no description or name, dates, calibrations, qualifications, checks, suppliers, certificates, stock or uses. Each reads only what the person's own laboratory pages show, an unknown value and a record the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the value asked for.

## Technical notes

- New MCP tools `find_equipment` (argument `asset_id`, 1 to 60 characters; structured result `asset_id`, `fitness`, `url`) and `find_reagent_lot` (argument `identifier`, 1 to 60 characters; structured result `identifier`, `kind`, `state`, `url`), matched exactly and listed by `tools/list` only while the `equipment` or `reagents` group is in `AssistantAccess.lookups`. Both apply the rule of the staff laboratory pages (`laboratory.views.access`) and compute the status as the staff lists do (`laboratory.eligibility.equipment_status`, `reagent_status`). Not-found answers, schema errors and the record of calls behave as for `find_stability_study`. No migration: the groups are new allowed values of the existing setting.
