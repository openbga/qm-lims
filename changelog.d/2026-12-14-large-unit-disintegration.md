---
date: 2026-12-14
type: added
impact: medium
title: Choose large-unit disintegration for an approved Test B method
area: Specifications
link: catalog:specifications
---
In **Add test**, quality can choose **Large-unit disintegration (Test B, PDG Q-02 Rev 2)**
under **Acceptance table in stages** when the approved method calls for it.
The first six observations appear in two groups of three and share one decision.
Existing specifications and tests keep their original table.

## Technical notes

The distinct table name stays in the frozen `oq.stage-table/3` data. Test B observation
entry checks the displayed test revision before assigning a unit number. Group labels
follow unit position and do not record apparatus or run identity. The site determines
the applicable method and edition.
