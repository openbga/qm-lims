---
title: End assistant connection
urls: assistants:connection_end
views: assistants.views.connection_end
templates: assistants/connection_end.html
models: assistants.AssistantConnection, assistants.AssistantToken, core.AuditEvent
reviewed: 2026-12-17
summary: End one AI assistant connection. The person it acts for can end their own at any time; an administrator can end anyone's with a reason.
---

## Common tasks
### End your own connection
1. Select [[End connection]] beside the assistant under [[Account access]].
2. Optionally enter a [[Reason]] and select [[End connection]].
### End another person's connection
1. Select [[End connection]] under [[Open connections]] on Assistant access.
2. Enter a [[Reason]] and select [[End connection]].

## Good to know
- The assistant's next call is refused at once and its tokens stop working.
- To use the assistant again, the person approves it again from the assistant.
- An administrator must give a reason to end another person's connection.

## Purpose

End one assistant connection and revoke its tokens. The form opens in the shared dialog and is also available by address.

## Who can use it

The signed-in, active person the connection acts for, or a signed-in, active user with the explicit **admin** role. Others receive 403.

## Layout

**Connection** shows the assistant, whom it acts for, when it was approved and its status (Open or Ended). The form below asks for the reason.

## Actions

| Action | Result |
|---|---|
| End connection | Ends the connection and returns to Account access (your own) or Assistant access, with **Assistant connection ended.** |
| Cancel | Returns without changes. |
| Breadcrumb | Account access or Assistant access. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `AssistantConnection.end_reason` | Text, max 2000 | For an administrator ending another person's connection | Saved with the connection and in its audit event. Your own connection defaults to "Ended by the person it acts for." |

## Rules and hidden logic

The connection is locked and must still be open: an ended connection is refused with **This connection has already ended.** Ending sets the end time and who ended it, revokes every token of the connection and records `assistant.connection_ended`, together. The server also ends a connection by itself when a used code or refresh token is presented again; then the connection names no one as having ended it, the reason starts with "Ended automatically", and the audit event `assistant.connection_revoked` is recorded on the person's account, as an expired session is. Errors return 422.

## Related pages

- [Account access](/accounts/access/)
- [Assistant access](/assistant/access/)
