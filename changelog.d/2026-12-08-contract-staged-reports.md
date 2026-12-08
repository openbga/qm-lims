---
date: 2026-12-08
type: added
impact: medium
title: Record a contract laboratory's report of a test judged in stages
area: Testing
link: analytical:test_list
pr: 127
---
**Record contract laboratory result** now takes a report of dissolution, content uniformity, disintegration or a sampling plan: every unit of each stage the report reached (or the count of each sample it inspected) is entered at once, stage by stage, and the same acceptance table judges them. A report that stops before a stage decides the test, or states units past a stage that decided it, is refused. A correction keeps every unit recorded and may add those of a later stage. Mass variation is still not recorded from a report, because its contents are estimated here with the lot's reviewed assay result.

## Technical notes
- No migration. `contract_result.recorded` and `contract_result.corrected` list every unit in `replicates`, as for any replicate; a correction that adds units adds observations that supersede nothing.
- The time points of a dissolution test tested on the same units go on to a stage together at submission, also when a contract laboratory reported them; the refusal then asks for a correction of the contract laboratory result.
- The test record shows a report's evidence (Reported by, Approval relied on) once for each report, under the first replicate that names it, instead of under each one.
- A correction that adds units is checked against an approval again (a new acceptance on the approval's list), as a correction naming another report is.
