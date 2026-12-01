---
date: 2026-12-01
pr: 82
type: added
impact: high
title: Environmental and utility monitoring with excursion investigations
area: Monitoring
link: monitoring:point_list
---
Under **Monitoring**, quality keeps a point for each place your monitoring programme samples (room air, surfaces, personnel, water, compressed gases or clean steam), with an alert level and an action limit for each parameter that another quality person approves. Analysts log each sample when it is taken and record its readings when they are available, a reviewer who did none of the work reviews it, and every reading beyond a level or limit shows as an excursion and stays in **Reminders** until quality investigates it. Another quality person concludes the investigation with a signature: what was checked, the microorganisms identified, the cause, the products and lots affected, the actions, and the impact assessment that holds lots.

## Technical notes

- New app `monitoring` with migrations `0001_initial` and `0002_monitoring_guards` (database triggers that refuse deleting monitoring records and changing approved limits, readings, reviewed samples and concluded investigations). Run `migrate`; no setting.
- New pages under `/monitoring/`: points, limits versions and their parameters, samples, readings and corrections, excursions and investigations. Signatures: `approved` on a limits version (quality), `reviewed` on a sample (reviewer) and `concluded` on an investigation (quality). Frozen content uses the schemas `oq.monitoring-limits/1`, `oq.monitoring-sample/1` and `oq.excursion-investigation/1`.
- The reminders gain the kind `monitoring` (excursions no investigation covers); the remote lookup `monitoring-points` offers the points that take new samples.
