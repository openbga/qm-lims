---
date: 2026-12-10
type: added
impact: high
title: A reviewer's dashboard of what that person may sign
area: Dashboard
link: quality:reviewer_dashboard
---
Reviewers now open the **Reviewer** tab of the home page. It counts only what you may sign: never a record whose data you recorded and, where a method version asks for qualified reviewers, only with a current qualification. It shows tests awaiting your review (out of specification, overdue, due today), monitoring samples and isolate identifications, stability pulls, supplier results, calibrations and reagent lots awaiting you, the five oldest items waiting, and the tests whose data you recorded that another reviewer must take. Each list it opens has the matching **Awaiting my review**, **Awaiting my acceptance** or **Awaiting my release** choice, and **Testing** has **Awaiting review, mine**.

## Technical notes

- New page `quality:reviewer_dashboard` (`/dashboard/reviewer/`), served only to the reviewer role; the home page opens it before the analyst's tab for a person holding both roles.
- New status values: `state=to_review` and `state=review_mine` on the test list; `status=mine` on the monitoring sample, monitoring isolate, test isolate, calibration, reagent and stability pull lists; `queue=supplier-results-mine` on the material lot list.
