---
date: 2026-12-10
type: added
impact: high
title: The home page opens a dashboard for the analyst, beside the QC flow board
area: Dashboard
link: quality:analyst_dashboard
pr: 137
---
Analysts now land on the **Analyst** tab: their open tests and the tests with no analyst (with the part overdue and due today), tests **Returned to me** for correction, lots to sample, tests whose sample holding time ends within a day, stability pulls and monitoring samples due now or missed, and their training to acknowledge and qualifications expiring within 30 days. Each count opens its list showing the same rows; the lists gained the filters they open (**Returned to me**, **Holding time**, **Within Today** on Reminders and **Mine** on Training and Qualifications). The board of the whole laboratory moves to the **QC flow** tab, and the home page opens the tab you chose last.

## Technical notes

- The home address `/` now redirects to the person's tab: `/dashboard/analyst/` (analyst role only, 403 otherwise) or `/flow/` (QC flow, the former dashboard). Links and bookmarks to `/` keep working.
- The tab chosen with the tabs (`/?tab=<key>`) is kept server-side as the user preference `home.tab`, except for the shared demonstration accounts. Nothing else is stored: every figure is calculated when the page is opened, in a fixed number of queries.
