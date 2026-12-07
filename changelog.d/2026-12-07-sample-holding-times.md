---
date: 2026-12-07
type: added
impact: high
title: Start each test within the sample holding time its method states
area: Testing
link: planning:reminders
pr: 118
---
A method version can state the sample's **Holding time**, in hours or days, and how the sample is **Held at**. Each test of that method shows by when testing must start, on the test, the **Work list** and the **Reminders**. An analyst selects **Record testing started**, or the first replicate or plate set starts it. Once its results are submitted, a test started after its holding time is reviewed only after a quality person who did none of its work signs **Accept late start** with the justification; otherwise it is returned and recorded as not completed.

## Technical notes
- Migration `catalog.0017_method_holding_time` adds `holding_hours` and `holding_condition` to method versions; an approved version that states them carries `holding_time` (`hours`, `condition`) in its content. Other versions keep their content and hash.
- Migration `analytical.0020_holding_times` adds the append-only `StartOfTesting` and `LateStartAcceptance` records. Audit actions `test.started` and `test.late_start_accepted`; signature meaning `late_start_accepted`.
- New setting `ANALYTICAL_HOLDING_TIMES` (default `config.integrations.MethodHoldingTimes`); the system check `analytical.E002` refuses a deployment without it.
- A result reported by a contract laboratory is not held for the holding time.
- The lot's record export adds the sections "Starts of testing" and "Late starts accepted".
