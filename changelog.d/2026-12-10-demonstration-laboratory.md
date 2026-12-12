---
date: 2026-12-10
type: added
impact: medium
title: The demonstration reset seeds synthetic work at every step
area: Deployment
pr: 136
---
A reset of a demonstration now leaves work in every queue. Synthetic lots run from just received to released with a certificate, and one is rejected. Tests are open, overdue, returned for correction and awaiting review, with one out of specification. There are stability pulls, a monitoring sample beyond its alert level, calibrations and reagent lots falling due, a training record to acknowledge and a periodic review with an open finding. Each step is made by the demonstration account whose role allows it, and dates are set for the day of the reset.

## Technical notes

- `reset_demo` runs `seed_demo --journey` after the accounts and drafts. `--accounts-only` leaves the laboratory out, and the reset's `--journey` option is removed.
- `seed_demo --journey` has `demo_quality` approve every rule set, method, specification and sampling plan drafted by `demo_config_author`, then seeds the records (`core/demo_laboratory`). It also runs without `DEBUG` where `ALLOW_DEMO_RESET=true` is set. It no longer creates the development-only lot `SYNTHETIC-DEMO-001`. It leaves a complete laboratory unchanged and refuses one that stopped part way. With `--publish-accounts`, the accounts are locked and announced before the laboratory starts.
- `seed_qc_profiles` drafts the microbiology methods `micro-tamc` and `micro-salmonella` with a 24-hour sample holding time at 2–8 °C.
- A reset takes about a minute longer, mostly checking PINs. See [Demonstration laboratory](https://github.com/openbga/qm-lims/blob/develop/docs/operations.md#demonstration-laboratory).
