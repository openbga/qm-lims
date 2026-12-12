---
date: 2026-12-02
type: added
impact: high
title: Requalify a reagent or reference standard lot with a signed new last day of use
area: Laboratory
link: laboratory:reagent_list
pr: 96
---
Where the laboratory's procedure allows it, an analyst or quality person records with **Record requalification** on a released reagent or reference standard the day it was tested, the procedure, the evidence and a later **New last day of use**. A quality person who did not record it approves it with a signature (**Approve requalification**); from that moment the lot is used until the new day, while work done before keeps the dates in force then and solutions already prepared from the lot keep their own last day. A requalification can be withdrawn with a reason, and the reagents list filters **Requalification awaiting approval**.

## Technical notes

- Migration `laboratory.0010` adds `Requalification` and the lot's `requalified_until` and `requalified_at`, and recomputes the generated `last_use_on` with them (the column is dropped and added again in one transaction; existing lots keep their day). Database guards keep a requalification's record unchanged, let it move once from awaiting approval to approved or withdrawn, and let a lot's requalified day only move later, on a released reagent or reference standard that is not used up.
- Migration `laboratory.0011` drops the single source-lot column (`parent_id`) and its trigger, kept by `laboratory.0009` for the release before it. Upgrade from the release with `laboratory.0009`, or stop every instance of an earlier release before migrating; see `docs/operations.md`.
- New pages `laboratory:reagent_requalify`, `laboratory:requalification_approve` and `laboratory:requalification_withdraw`. New audit actions `reagent.requalification_recorded`, `reagent.requalified` and `reagent.requalification_withdrawn` (also written when rejecting a lot or recording it used up withdraws its requalification awaiting approval); the approval is signed with the meaning `requalified`.
- The evidence recorded with a use of a requalified lot adds `requalification` (its id). Checks for a past moment (review and approval, a preparation dated earlier) use the last day of use in force at that moment.
