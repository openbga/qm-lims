---
date: 2026-12-18
type: added
impact: medium
title: A connected AI assistant can look up a lot's QC state by its exact number, once an administrator allows it
area: Account access
link: assistants:access
pr: 237
---
An administrator can now allow look-ups in the signed **Assistant access** settings; none is allowed at the start. With **Lots** allowed, a connected assistant gives an exact lot number and receives the number, the QC state and the link to the lot's page, and nothing else. It reads only what the person's own lot pages show, an unknown lot and one the person may not open give the same not-found answer, and **Assistant calls** records each look-up without the number asked for.

## Technical notes

- Migration `assistants.0003_access_lookups` adds `AssistantAccess.lookups` (the look-up groups switched on, empty by default). The signed values of `signed.assistant_access_authorized` now include `lookups`.
- New MCP tool `find_lot` (argument `number`, 1 to 80 characters, matched exactly; structured result `number`, `qc_state`, `url`), listed by `tools/list` only while the **Lots** group is on. A lot that is not found, and argument values that do not match the input schema, are tool results with `isError: true`; the latter are recorded as refused (`invalid_request`). Arguments that are not an object and unknown tools are JSON-RPC -32602 errors. The record of calls names it `tools/call find_lot`. A call that fails on the server answers -32603, is recorded as refused (`server_error`) and is logged by the `assistants` logger.
- The audit event `assistant.connection_approved` now records the look-up groups allowed when the person approved (`lookups`).
