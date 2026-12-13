---
title: Change inactivity threshold
urls: accounts:inactivity_threshold_change
views: accounts.inactivity_views.threshold_change
templates: accounts/inactivity_threshold_change.html
models: accounts.InactivityThreshold, core.AuditEvent, core.ElectronicSignature
reviewed: 2026-12-13
summary: Set or clear the inactivity threshold with a reason and a fresh signature. The change applies to the Unused filter and the Admin dashboard.
---

## Common tasks
### Set the threshold
1. Enter a whole number of days in [[Inactivity threshold]].
2. Enter a [[Reason]], your [[Signing username]] and [[Signature PIN]], then select [[Sign and save threshold]].
### Clear the threshold
1. Leave [[Inactivity threshold]] blank and sign with a reason.
### Leave without saving
1. Select [[Cancel]].

## Good to know
- When cleared, the threshold stops flagging older sign-ins. Active accounts with a laboratory role that have never signed in still count.
- If another administrator saved first, reload and review the new value before signing again.
- A wrong PIN still counts toward lockout.

## Purpose

Sign a new inactivity threshold or clear it. The form opens in the shared dialog and is also available by address.

## Who can use it

Signed-in, active users with the explicit **admin** role. Other accounts receive 403. A user without a PIN sees **Enroll your signature PIN before changing the inactivity threshold.**

## Layout

The signature card shows the meaning **inactivity threshold changed**, your name, the revision reviewed and the revision to be signed. The form shows the threshold, reason and signing fields.

## Actions

| Action | Result |
|---|---|
| Sign and save threshold | Saves and returns to Inactivity threshold with **Inactivity threshold saved.** |
| Cancel / Return without changes | Returns to Inactivity threshold. |
| Enroll or change your signature PIN | Opens the PIN page. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Inactivity threshold | `InactivityThreshold.days` | Whole days, 1 to 32767 | No | How old the last sign-in must be before the account is flagged. Blank clears it. |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Saved in the threshold history. |
| Signing username | — | Text | Yes | Your own sign-in username, typed again. |
| Signature PIN | — | Masked digits | Yes | Entered afresh to sign. |
| Revision | `InactivityThreshold.revision` | Hidden integer | Yes | Must match the current revision. |

## Rules and hidden logic

The server checks your active admin role and verifies your PIN and the revision you reviewed. The changed value, next revision, `signed.inactivity_threshold_changed` audit event and bound signature commit together. Validation errors return 422. A stale revision or an unchanged value cannot be signed. Failed PIN attempts count even when the edit is refused.

## Related pages

- [Inactivity threshold](/accounts/users/inactivity/)
- [Users and roles](/accounts/users/)
- [Administrator dashboard](/dashboard/admin/)
