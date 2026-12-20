---
date: 2026-12-20
type: added
impact: medium
pr: 258
title: A connected AI assistant can read who a certificate is issued to, with the suppliers and recipients class
area: Account access
link: assistants:access
---
With the **Suppliers and recipients** class of fields switched on in **Change assistant access**, the **Certificates** look-up also returns the recipient a certificate of analysis is issued to, as **Issued to** on the certificate page shows it, and none for a general certificate. The recipients listed to be told of a withdrawal are still not returned. Switching the class off removes the recipient from the next answer of every open connection. The class's label now names both look-ups.

## Technical notes

- With `suppliers_recipients` on, `find_certificate` adds `recipient` (a string, or null for a general certificate) to its structured result. Its output schema in `tools/list` always declares `recipient` as an optional property, so an answer fits a schema listed before the setting changed; only the description says whether it is returned. No migration.
