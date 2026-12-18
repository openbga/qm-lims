---
date: 2026-12-10
type: added
impact: medium
title: Attention thresholds for items waiting for a signature
area: Planning
link: planning:targets
pr: 139
---
Quality can set, on the page now called **Targets and thresholds**, after how many calendar days an item waiting for review, a quality assessment, an investigation or an impact assessment counts as waiting too long (**Change thresholds**, with a reason). The reviewer's dashboard shows the part of each queue beyond the review threshold. There is no default: without a threshold only ages are shown. Each change is kept with its history.

## Technical notes

- Migration `planning.0003_attention_thresholds` adds the append-only `planning.Threshold` table (a trigger refuses updates and deletes). No threshold exists after the upgrade.
- New page `planning:thresholds_change` (quality only). Audit action `attention_threshold.set`, with the queue and days before and after.
