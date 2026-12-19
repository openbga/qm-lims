---
title: Assistant calls
urls: assistants:calls
views: assistants.views.calls
templates: assistants/calls.html
models: assistants.AssistantCall
reviewed: 2026-12-19
summary: Review every call an AI assistant made and every refusal, with the person, the assistant and the outcome, beside the audit trail. What was asked or answered is never kept.
---

## Common tasks
### Find a person's calls
1. Type a username, name or assistant in [[Person or assistant]] and select [[Apply]].
### See refusals only
1. Choose [[Refused]] in the outcome filter and select [[Apply]].
### Check why a call was refused
1. Read the reason under [[Refused]] in the [[Outcome]] column.

## Good to know
- The record is append-only: no one can change or delete a row.
- It never holds a token, the arguments of a call or what the server answered.
- Calls with a token nobody holds and requests while connections are off are not attributed to anyone and are not recorded.
- Approving and ending a connection are in the audit trail, not here.

## Purpose

Show the separate record of assistant calls so that quality, auditors and administrators can review assistant use.

## Who can use it

Signed-in, active users with the explicit **admin**, **quality** or **auditor** role. Analysts and reviewers receive 403.

## Layout

A toolbar with the person-or-assistant search and the outcome filter, then one table, newest first: **Time**, **Person**, **Assistant** (name and client ID), **Call** and **Outcome** (Answered, or Refused with the reason). 25 rows per page by default, with a choice of rows per page. The empty state says **No assistant calls recorded**.

## Actions

| Action | Result |
|---|---|
| Apply | Filters the list. |
| Clear all | Removes the filters. |
| Columns | Shows, hides and reorders columns for you. |
| Paging controls | Move through the record. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Person or assistant (`q`) | — | Text, max 150 | No | Matches username, first or last name, assistant name or client ID. |
| Outcome (`outcome`) | `AssistantCall.outcome` | Answered / Refused | No | Filters by outcome. |
| Time | `AssistantCall.occurred_at` | Date and time, seconds | — | When the server answered or refused. |
| Person | `AssistantCall.user` | Account | — | Whom the assistant acted for. |
| Assistant | `AssistantCall.client_name`, `client_id` | Text | — | The assistant as listed when it called. |
| Call | `AssistantCall.operation` | Text | — | `token`, `token.refresh`, `authorize`, `server/discover`, `tools/list`, `tools/call` followed by the tool name (such as `who_am_i`, `find_lot` or `find_certificate`) or the method refused. Never the arguments, such as the lot number asked for. |
| Outcome | `AssistantCall.outcome`, `refusal` | Status and reason | — | For example Account deactivated, Connection ended, Unsupported protocol version, Malformed request (including look-up arguments that do not fit), Server error. A look-up that finds nothing is Answered. |

## Rules and hidden logic

Assistant connections and calls belong to the original lab. The menu in additional labs omits this link.

Rows are written by the assistant server for each call and refusal it can attribute to a person: approval refusals, token issues and every refused token request that names a connection (Token request refused when the verifier, address, resource, client or scope is wrong), MCP calls, and requests from another web address. A database trigger refuses any update or delete. An invalid filter returns 422 and shows no rows. Viewing writes nothing. Assumption: how long the record is kept is a laboratory decision; nothing deletes it.

## Related pages

- [Audit trail](/audit/)
- [Assistant access](/assistant/access/)
