---
date: 2026-12-01
type: added
impact: high
title: Reagent and standard lots record their opening, in-use period, storage and certificate files
area: Laboratory
link: laboratory:reagent_list
---
A reagent or reference standard lot now names its supplier from the supplier register and every new lot states its storage condition. Where your procedure sets an in-use period after opening, the lot is used only once an analyst or quality person records the day it was opened with **Record opening**; its last day of use is then the earlier of the expiry date and the end of the period, the opening day counting as the first. **Record used up** ends a released lot's use for good, and **Attach certificate** keeps the supplier's certificate as a file, unchanged and checked at every download. Each lot shows one status (awaiting release, released, expired, used up or rejected), and result entry, the bench, the lists, the overview and the reminders follow the last day of use.

## Technical notes

- Migrations `laboratory.0008_reagent_in_use` (new columns on `ReagentLot`, including the generated column `last_use_on`, check constraints, and the new table `ReagentCertificate`) and `laboratory.0009_reagent_in_use_guards` (replaces the lot's guard trigger of `0002` so the opening and the used-up record are written once and every change advances the revision; certificate files are append-only). Lots recorded before keep their typed supplier and an empty storage condition; their last day of use is their expiry date.
- New pages `laboratory:reagent_open`, `laboratory:reagent_used_up` and `laboratory:reagent_certificate_new`, and the download `laboratory:reagent_certificate_download`. New audit actions `reagent.opened`, `reagent.used_up` and `reagent.certificate_attached`; the `reagent.received` and `reagent.rejected` events also carry `last_use_on`. The evidence recorded with each use of a lot adds `opened_on` (when recorded) and `last_use_on`.
- New refusals at entry: a lot recorded as used up, a lot with an in-use period whose opening is not recorded, and a lot past the end of its in-use period. A new reagent or reference standard lot without a supplier from the register, or any new lot without a storage condition, is refused.
- Certificate files share the size limit `RAW_DATA_MAX_BYTES` and the storage ceiling `RAW_DATA_TOTAL_MAX_BYTES` with raw-data and rehearsal files.
- The column **Expiry (last day of use)** of the Reagents list became **Last day of use**; saved column layouts of that list start again from the default.
