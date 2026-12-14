---
date: 2026-12-14
type: fixed
impact: medium
title: Compare frozen laboratory records with their own signatures
area: Deployment
pr: 197
---
The offline archive check flags differences between signed and stored monitoring records, accepted configurations and lists of rehearsal files. A missing signature fails the check. Earlier approvals remain verifiable after newer versions take effect.

## Technical notes
- Both laboratory archive versions use the same checks. No database or archive format change is needed.
