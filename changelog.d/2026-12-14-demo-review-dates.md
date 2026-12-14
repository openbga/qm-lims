---
date: 2026-12-14
type: changed
impact: medium
title: Compare on-time reviews across six months of demonstration work
area: Planning
link: planning:figures
pr: 180
---
The demonstration now includes tests reviewed on time and late in both 90-day periods. **Figures** and the **Quality** dashboard label periods with synthetic dates and **Reviewed tests** marks each **Scenario day**. The CSV keeps the actual signature time under **Reviewed at**.

## Technical notes

The next demonstration seed records separate assignment, due and review dates in a `demo.review_days` audit event for each historical review. Existing records and signing times stay unchanged. In the CSV, `Due from` identifies a synthetic scenario.
