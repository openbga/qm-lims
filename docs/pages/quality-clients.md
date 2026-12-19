---
title: Clients
urls: quality:clients
views: quality.clients.clients
templates: quality/clients.html
models: workspaces.Client
reviewed: 2026-12-19
summary: Find a client in the shared directory and open its lots in your current laboratory.
---

## Common tasks
### Find a client
1. Enter part of a code or name in [[Find client]] and select [[Apply]].
2. Select the code to see that client’s lots in this laboratory.
### Add a client
1. Check the shared directory first. The client may already work with another lab.
2. With the quality role, select [[New client]].

## Good to know
- A client can have lots at several sites.
- The directory shows no other lab’s work.
- A client entry gives nobody an account or access to records.

## Purpose

Find an organization-wide client without creating a second identity at another lab.

## Who can use it

Any signed-in laboratory role can read the list in its assigned lab. Quality can add clients.

## Layout

**Clients** lists **Client code** and **Name** in code order. The search and page controls apply to the directory.

## Actions

| Action | Result |
|---|---|
| **New client** | Opens the form for quality. |
| **Apply** and **Clear all** | Search the directory or show every client. |
| Client code | Opens **Material lots** with that client selected in **More filters**. |
| **Columns** and **Rows per page** | Adjust the list layout and page size. |

## Fields

| Field | Use |
|---|---|
| **Find client** | Optional. Matches text anywhere in a code or name, ignoring case. |

## Rules and hidden logic

The default is 25 rows. Choose 25, 50 or 100. No match leaves the results empty. Looking up a client changes no scientific record and needs no signature.

## Related pages

- Material lots
- New client
