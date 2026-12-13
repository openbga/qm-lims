---
date: 2026-12-13
type: added
impact: high
title: Compare lot decisions, lot QC time and out-of-specification results
area: Planning
link: planning:quality_figures
pr: 166
---
In **Planning**, open **Lots and investigations** to compare a period with the one before it. Reviewers, quality staff, auditors and administrators can open a count to see the records behind it.

## Technical notes

The demo reset seeds six months of synthetic lot history. It records scenario days as separate `demo.figures_day` audit events on the lot or test and preserves actual signing times.
