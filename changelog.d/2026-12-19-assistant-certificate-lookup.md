---
date: 2026-12-19
type: added
impact: medium
title: A connected AI assistant can look up a certificate of analysis by its exact number, once an administrator allows it
area: Account access
link: assistants:access
pr: 245
---
**Assistant access** has one more look-up, **Certificates**, off until an administrator signs it on. With it on, a connected assistant gives an exact certificate number and receives the number, the status as the certificate list shows it (**Not issued**, **Issued**, **Amended** or **Withdrawn**), the number of the lot it certifies and the link to the certificate's page. It returns nothing else: no recipient, scope, issued versions, files, certificate data, results, withdrawal reason or reference, or whether recipients were told of a withdrawal. It reads only what the person's own certificate pages show, an unknown number and a certificate the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the number asked for.

## Technical notes

- New MCP tool `find_certificate` (structured result `number`, `status`, `lot_number`, `url`), taking one argument `number` (1 to 100 characters, matched exactly) and listed by `tools/list` only while the `certificates` group is in `AssistantAccess.lookups`. It applies the rule of the staff certificate pages (`reporting.services.require_reader`) and never reads the issued versions. Not-found answers, schema errors and the record of calls behave as for `find_specification`. No migration: the group is a new allowed value of the existing setting.
