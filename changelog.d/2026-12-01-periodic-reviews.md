---
date: 2026-12-01
type: added
impact: high
title: Periodic reviews of access, the audit trail and the system, with findings followed up
area: Validation
link: validation:review_list
pr: 89
---
Quality and auditors can now record periodic reviews under **Validation > Periodic reviews**: an access review with a decision on every active account, an audit trail review of the period's exceptions and of events drawn at random, and a system review of the release, the intended use, rehearsals, approvals and open findings. The reviewer must have taken no part in what the review covers, records findings with the quality system's reference, and concludes with a signature that freezes the evidence. Findings are closed with a signature, and **Reminders** show the next review and the findings falling due.

## Technical notes

- Migrations `validation.0003_periodic_reviews` (reviews, findings and access decisions), `validation.0004_periodic_review_guards` (database triggers: a review is concluded or cancelled once and then kept as recorded, a finding is closed or withdrawn once, access decisions are append-only) and `core.0008_audit_occurred_index` (an index on the audit trail's time, for reading a period). Run `migrate`; no setting.
- New pages under `/validation/reviews/`. The **Periodic reviews** tab and the reminders of the kind `periodic_review` (**Periodic reviews**) are shown only to quality, auditors and administrators.
- The conclusion freezes the evidence as `oq.periodic-review/1`; the review keeps its SHA-256, which the signature (meaning `concluded`) binds. A finding's closure is signed with the meaning `closed`.
- Audit actions `periodic_review.opened`, `periodic_review.decision_recorded`, `periodic_review.finding_recorded`, `periodic_review.finding_withdrawn` and `periodic_review.cancelled`.
