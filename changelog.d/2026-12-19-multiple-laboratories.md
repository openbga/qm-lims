---
date: 2026-12-19
type: added
impact: high
title: Work in several laboratories with different roles at each
area: Account access
link: accounts:access
pr: 248
---
Choose an assigned laboratory under **Account access**. Administrators can sign separate role assignments for each lab, even at the same site. Quality can register a **Client** once and analysts can select it when receiving lots in any lab.

## Technical notes

Apply the workspaces migrations and quality.0018 with `python manage.py migrate_labs`. The Compose evaluation profile runs it on startup. The Render Blueprint specifies it before deployment. The original laboratory retains its data, roles and URLs. Register it first with `provision_lab --primary`, then provision each additional lab separately as described in the operations guide. Registering a lab prevents `reset_demo` and `seed_demo`.

The shared directory stores immutable site, laboratory and client identities. Additional laboratories have their own PostgreSQL schemas and migration histories. Account changes record `account.lab_roles`. Registration records `laboratory.registered` or `client.registered`. A lot may carry a client in its receipt history and record export. Existing certificate files stay unchanged.
