---
title: Inactivity threshold
urls: accounts:inactivity_threshold
views: accounts.inactivity_views.threshold
templates: accounts/inactivity_threshold.html
models: accounts.InactivityThreshold, core.AuditEvent
reviewed: 2026-12-14
summary: See the laboratory's inactivity threshold and the signed history of changes. The threshold controls which accounts count as unused.
---

## Common tasks
### Check the current threshold
1. Open [[Inactivity threshold]] from [[Users and roles]].
2. Read the value under [[Current threshold]].
### Review a change
1. Read the most recent entries under [[Threshold history]] for the old value, new value and reason.
### Set or clear the threshold
1. Select [[Change inactivity threshold]] and sign the change on that form.

## Good to know
- With the threshold [[Not set]], only active accounts with a laboratory role that have never signed in count as unused.
- Accounts that have signed in are flagged only when their last sign-in is strictly older than the threshold.
- A signature PIN is required to open the change from this page.

## Purpose

Show the inactivity threshold and its signed history so an administrator can review or change the laboratory's account policy.

## Who can use it

Signed-in, active users with the explicit **admin** role. Other accounts receive 403. The change action is shown when a signature PIN is enrolled.

## Layout

The header offers **Change inactivity threshold**. **Current threshold** shows the value and revision. **Threshold history** shows changes newest first, with the actor, timestamp, reason and both values. Each entry shows the signature's signer, time, meaning and bound revision. The empty history says **No threshold changes recorded.**

History and signature times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Result |
|---|---|
| Users and roles breadcrumb | Returns to the account list. |
| Change inactivity threshold | Opens the signed change form. |
| Paging controls | Move through the history, 20 changes per page. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Inactivity threshold | `InactivityThreshold.days` | Whole days | — | A blank value appears as Not set. |
| Revision | `InactivityThreshold.revision` | Integer | — | Current revision, starting at 1. |
| Threshold history | `AuditEvent` | List | — | Actor, time, reason, before and after values, and resulting revision. |
| Page (`page`) | — | Integer | No | History page number, starting at 1. |

## Rules and hidden logic

There is one optional threshold for the laboratory. Viewing this page writes no history. Changes are signed on the change form. The threshold applies to the Unused filter and the corresponding Admin queue.

## Related pages

- [Users and roles](/accounts/users/)
- [Administrator dashboard](/dashboard/admin/)
- [Change inactivity threshold](/accounts/users/inactivity/change/)
