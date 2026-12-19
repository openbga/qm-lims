---
title: New client
urls: quality:client_new
views: quality.clients.client_new
templates: catalog/form.html
models: workspaces.Client, core.AuditEvent
reviewed: 2026-12-19
summary: Register a client once so analysts in any laboratory can select it when receiving a lot.
---

## Common tasks
### Register a client
1. Enter the agreed [[Code]] and [[Name]] and explain the [[Reason]].
2. Check both identifiers and select [[Add client]].
### Check a possible duplicate
1. Select [[Cancel]] to return to [[Clients]].
2. Search for the name as well as the code before adding a new entry.

## Good to know
- Every laboratory can see the client code and name.
- Both are permanent. The same name may occur under different codes.
- The client does not get a sign-in.

## Purpose

Add an identity to the shared client directory.

## Who can use it

Only staff with the quality role in the current laboratory can open or submit this form.

## Layout

The form asks for the code, name and reason. Errors leave your entries available to correct.

## Actions

| Action | Result |
|---|---|
| **Add client** | Registers the client and returns to **Clients**. |
| **Cancel** | Returns without saving. |

## Fields

| Field | Required | Rule |
|---|---|---|
| **Code** | Yes | Unique across labs. Up to 48 ASCII letters, digits, underscores or hyphens. Case matters. |
| **Name** | Yes | Up to 160 characters. |
| **Reason** | Yes | Up to 2,000 characters. |

## Rules and hidden logic

Saving records the code and name, your identity and reason in the current laboratory’s audit trail as `client.registered`. No signature is requested. A duplicate code is refused. Registration creates no lot or test.

## Related pages

- Clients
- New material lot
