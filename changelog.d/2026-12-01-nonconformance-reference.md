---
date: 2026-12-01
type: added
impact: high
title: Investigations and impact assessments name their nonconformance, kept by the signed conclusion
area: Testing
link: analytical:investigation_list
pr: 92
---
An out-of-specification investigation and an impact assessment each carry the **Nonconformance** where their corrective action is followed: the quality system, its number and a link. It is offered when an investigation is escalated or concluded and when an assessment is started, and recorded or corrected from the record while it is open. A confirmed out-of-specification result, or an assessment with a record decided affected, is now concluded only with a nonconformance or the **Reason no nonconformance is needed**, and the signed conclusion keeps it.

## Technical notes

- New app `nonconformances` (table `Nonconformance`, one per investigation or assessment) with migrations `nonconformances.0001_initial` and `nonconformances.0002_nonconformance_guards`: a reference is never deleted, is written only while its investigation or assessment is open, and every correction advances its revision.
- Migration `analytical.0015_investigation_nonconformance` adds `Investigation.nonconformance` (what the conclusion keeps; it has a database default) and extends the investigation guard: a confirmed result is not closed without a nonconformance or a reason. Migration `impact.0003_assessment_nonconformance` extends the assessment guard: a conclusion with a record affected carries `nonconformance` in its evidence, which stays `oq.impact-assessment/1` and gains the key only when there is one.
- New pages `analytical:investigation_nonconformance` and `impact:nonconformance`. Audit actions `nonconformance.recorded` and `nonconformance.corrected`.
- The lot record export has a **Nonconformances** section, and the product review data's investigation and impact-assessment tables have the columns **Nonconformance**, **Nonconformance link** and **Why no nonconformance is needed**.
- Callers of `analytical.services.conclude` with a confirmed outcome, and of `impact.services.conclude` for an assessment with a record affected, pass `nonconformance` or `no_nonconformance_reason`.
- Upgrade: while the migrations run and the previous release still serves, a confirmed investigation or an assessment with a record affected that is concluded on the previous release is refused by the database; sign it again once the new release serves.
