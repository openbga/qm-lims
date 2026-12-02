---
date: 2026-12-02
type: added
impact: high
title: Results are held when a reagent or standard lot they used is rejected
area: Laboratory
link: laboratory:reagent_list
pr: 94
---
Every lot a result rests on is now checked again for the day it was used when the test is reviewed and when the result counts toward the disposition of a lot, the acceptance of a stability pull or the conclusion of a reassessment. A result recorded with a lot rejected since, or with a solution prepared from one, is not reviewed and does not count until a concluded impact assessment of that lot finds it not affected; the test page says why under **Lots checked again**. A lot that has been used is rejected only by a quality person with a signature (**Reject lot**, then **Sign and reject**), and the impact assessment is then offered from the lot's first use.

## Technical notes

- No migration. Results recorded with a lot rejected before this release are held in the same way until an impact assessment of that lot decides them, so lots in quarantine and pulls or reassessments in testing whose results used such a lot show a new blocker.
- The unsigned rejection (`laboratory:reagent_reject` with a reason) is refused for a lot that has been used, directly, through a solution prepared from it or by a preparation; quality signs instead (meaning `rejected`, audit action `signed.rejected`). A review refused for its lots is audited as `test.review_refused`, with the lots that held it.
- A conforming result that the latest concluded assessment of the lot found affected is not reviewed (it is returned for correction) and, once reviewed, does not count; a failing result found affected is reviewed so that its investigation decides it. An open or withdrawn assessment decides nothing.
- The bench contract gains `recheck_lots(uses, lock=False)` (`config.integrations.LaboratoryBench`); a bench without it checks nothing again.
- Opened with `?reagent_lot=<id>`, **New impact assessment** starts its period of concern on the lot's first use and, for a rejected lot, names the problem with the rejection's reason; **Cancel** returns to the lot.
