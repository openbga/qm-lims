---
date: 2026-12-16
type: added
impact: high
title: Write and sign stability reports and protocol summaries
area: Stability
link: stability:report_list
---
Quality can write an interim or final report of a stability study, or a summary of every study of a protocol, with a conclusion. A second quality person, who neither wrote it nor produced data of its results, signs it. The report keeps the record as it stood when it was written: reviewed results with their criteria, time points still pending, missed pulls, investigations, out-of-trend alerts and shelf-life evaluations. Quality sets how often each protocol's summary is reviewed. **Reminders** and the quality dashboard show summaries due, and each report prints as a PDF.

## Technical notes

- Migrations `stability.0012_stability_reports` (tables for reports, their studies and summary review intervals) and `stability.0013_stability_report_guards` (PostgreSQL triggers: reports are never deleted and their content never changes; signed or withdrawn reports never change; intervals are append-only).
- The frozen content uses schema `oq.stability-report/1` and stores its SHA-256.
- Audit actions: `stability_report.written`, `stability_report.withdrawn`, `stability_report.printed` and `stability_summary.interval_set`. The signature meaning is `approved`.
- The lot export adds the sections "Studies held by stability reports" and "Stability reports and summaries". The product review package adds `stability-reports.csv`. Reminders adds the kind `stability_summary`.
