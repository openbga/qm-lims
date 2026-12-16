---
date: 2026-12-14
type: added
impact: high
title: Record preparations on received samples and aliquots
area: Sampling
link: sampling:sample_list
---
While a lot is in quarantine, analysts can open a received sample or aliquot and choose **More** then **Record preparation** to describe their work and the procedure version they used. **Preparations** keeps the original entry, corrections and withdrawals, including who recorded each one. A preparation leaves the quantity unchanged, and a current preparation prevents withdrawing its aliquot.

## Technical notes

- Apply the `sampling.0009_sample_preparation` migration. Preparation entries are append-only. Each entry increments the lot revision and excludes the recorder from the lot decision.
- The new audit actions are `sample.preparation_recorded`, `sample.preparation_corrected` and `sample.preparation_withdrawn`.
- Lot record exports include the `sample_preparations` section and its audit history.
