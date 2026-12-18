---
date: 2026-12-14
type: fixed
impact: medium
title: Show the recorded mass unit on both sides of a worksheet correction
area: Worksheets
link: worksheets:list
pr: 211
---
On a worksheet linked to a mass variation test, the earlier and corrected readings now show their mass unit. **Current result** keeps the percentage unit. You can compare the readings on the worksheet and each signing page.

## Technical notes

New signatures retain `linked_exceptions.reading_unit` when a reading and its reported result have different units. Earlier signatures stay unchanged. The worksheet can display an earlier reading unit from the original test when the signed test identifier and requirement hash match.
