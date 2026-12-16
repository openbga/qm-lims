---
title: Administrator dashboard
urls: quality:admin_dashboard
views: quality.dashboard.administrator
templates: quality/role_dashboard.html, quality/includes/queue.html
models: accounts.User, accounts.LoginThrottle, accounts.InactivityThreshold, core.PINCredential, validation.Rehearsal, validation.PeriodicReview
reviewed: 2026-12-14
summary: Use the Admin tab to find accounts needing attention, rehearsals awaiting quality acceptance and periodic reviews that are scheduled or in progress.
---

## Common tasks
### Find accounts that need attention
1. Open [[Admin]] from the home tabs.
2. Select [[Locked accounts]] for timed locks or [[Two-factor sign-in stopped]] for accounts with a stopped second factor.
3. Use [[Accounts to finish]] to check setup or [[Unused accounts]] to check sign-in history.
### Check validation work
1. Select [[Awaiting quality acceptance]] to open the rehearsals still waiting for quality.
2. Under [[Periodic reviews]], select a review kind to open the record behind its due date or the review in progress.
### Set the inactivity threshold
1. Open [[Unused accounts]] and select [[Inactivity threshold]] in [[Users and roles]].
2. Select [[Change inactivity threshold]] to sign a change.

## Good to know
- A timed lock drops out as soon as it expires. The same account can also appear in [[Two-factor sign-in stopped]] until an administrator resets its second factor.
- With the inactivity threshold unset, [[Unused accounts]] counts active accounts with a laboratory role that have never signed in.
- In a fresh demonstration, each account starts with [[Never signed in]] and leaves [[Unused accounts]] after its first sign-in.
- A first periodic review can be in progress with its due date [[Not set]]. Its conclusion sets the next due date.
- Rehearsal acceptance requires the quality role and someone other than the recorder.

## Purpose

See the account-maintenance queues and the state of rehearsals and periodic reviews at the laboratory.

## Who can use it

Signed-in users with the active **admin** role. Other accounts receive 403 at the address and are offered no Admin tab. Each destination enforces its own permissions.

## Layout

The header has the current date and week. The home tabs show held roles in the order Quality, Reviewer, Analyst, Auditor, Admin, then QC flow. Each section shows **Calculated** with its local timestamp. When a section fails it says **Not calculated** and you can reload to retry. Sections for unavailable modules are hidden.

| Section | What it shows |
|---|---|
| Locked accounts | Separate counts for timed locks and stopped two-factor sign-in. |
| Accounts to finish | Password change required, Required two-factor sign-in is off, and No signature PIN. |
| Unused accounts | A count and the current inactivity threshold or the explanation when it is unset. |
| Rehearsals | Rehearsals awaiting quality acceptance and the last accepted backup-recovery rehearsal with its performed date and outcome. Each has an empty state when there is no matching record. |
| Periodic reviews | Up to one row per review kind with the due date and status, or an empty state. |

**Calculated** shows when the card was read. The calculation time and queue times include the laboratory zone abbreviation in effect at each instant, even in a repeated hour.

## Actions

| Action | Result |
|---|---|
| Select a home tab | Opens that tab and saves the choice for the account, except on shared demonstration accounts. |
| Select any account queue label | Opens Users and roles with the corresponding attention or two-factor filter. |
| Awaiting quality acceptance | Opens Rehearsals with Status set to Awaiting acceptance. |
| Last accepted backup-recovery rehearsal record number | Opens that rehearsal. |
| Select a review kind | Opens the in-progress review or the conclusion that set the due date. |
| New material lot | Shown to people who also hold the analyst role and opens that form. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Locked accounts | Sign-in throttle and signature PIN lock dates | Count | — | Active accounts with either lock expiring after the current time, counted once even if both apply. |
| Two-factor sign-in stopped | `LoginThrottle.code_failures`, registered sign-in factors | Count | — | Active accounts with a confirmed app or security key whose second factor has stopped. No role or timed lock is required. |
| Password change required | `User.password_change_required` | Count | — | Active accounts that must replace their password. |
| Required two-factor sign-in is off | Account roles and registered sign-in factors | Count | — | Active accounts subject to the deployment's two-factor requirement that have neither a confirmed app nor a security key. Shared demo accounts are exempt. |
| No signature PIN | Account roles and PIN enrollment | Count | — | Active accounts holding a laboratory role that have no enrolled PIN. |
| Unused accounts | `User.last_login`, `InactivityThreshold.days` | Count | — | Active accounts with a laboratory role that have never signed in or last signed in more than the configured number of days ago. |
| Awaiting quality acceptance | `Rehearsal.state` | Count | — | All recorded rehearsals awaiting quality acceptance, including the administrator's own. |
| Performed | `Rehearsal.performed_on` | Date | — | The day the latest accepted backup-recovery rehearsal took place. |
| Due date | `PeriodicReview.next_due` | Date | — | Date set by the latest conclusion of that kind, or Not set for a first open review. |

## Rules and hidden logic

- Rehearsal and review dates, account counts and the inactivity threshold use the laboratory's display formats. A change in format leaves the signed threshold in force.

Every count uses the matching list filter and covers all pages of that list. The last accepted recovery rehearsal is chosen by performed date, with acceptance time and record number breaking ties. Its status shows whether its criteria were met.

Periodic reviews use the latest conclusion of each kind and an open successor if one exists. Such a successor shows In progress with the due date from that conclusion. Otherwise, the row shows how far away the due date is or how long it is overdue. The dashboard also shows a first open review with no prior conclusion and has no date window. The page reads the current records and does not write a signature or audit event.

## Related pages

- [Users and roles](/accounts/users/)
- [Inactivity threshold](/accounts/users/inactivity/)
- [QC flow](/flow/)
- Rehearsals and Periodic reviews in Validation.
