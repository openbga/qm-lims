---
title: Users and roles
urls: accounts:user_list
views: accounts.views.user_list
templates: accounts/users.html
models: accounts.User, accounts.SecurityKey, accounts.LoginThrottle, accounts.InactivityThreshold, core.PINCredential, auth.Group
reviewed: 2026-12-19
summary: Every named account with its roles, status and two-factor sign-in. Find an account, open its record, or create a new one. Admin role only.
---

## Common tasks
### Find an account
1. Type part of a username, name or email in [[Find account]].
2. Choose [[Attention]] or [[Two-factor sign-in]]. Open [[More filters]] to choose a [[Role]] or [[Status]].
3. Select [[Apply]], then select a username to open its record.
### Create an account
1. Select [[New account]], then sign the creation on that page.
### Check the inactivity threshold
1. Select [[Inactivity threshold]] to see the current value and signed history.
### See every account again
1. Select [[Clear all]] to remove the search and filters.
## Good to know
- Inactive accounts and accounts without a role are listed too, sorted by username.
- Under [[Attention]], choose [[Locked]] for a current sign-in or PIN lock, or [[Two-factor sign-in stopped]] for a stopped second factor. An account can match both.
- Two-factor sign-in is On when the account has a confirmed authenticator app or at least one security key.
- A newly seeded demo account shows [[Never signed in]] under [[Last sign-in]] until someone uses it to sign in.
- Viewing or filtering changes no account. Every change is signed on the account's own pages.

## Purpose

Find an individual account, inspect its access and open a signed account-management action.

## Who can use it

Signed-in, active users with the explicit **admin** role. Others receive 403, including superusers without that role. A pending required password change redirects to Change password before management can continue.

## Layout

When labs are registered, the roles column pairs each role with its laboratory code. The role filter, unused account check and PIN enrollment check include additional labs. Open the account for the site names and assignment actions.

The header has **Inactivity threshold** and **New account**. The accounts card opens with the filter toolbar (Find account, Attention, Two-factor sign-in, Role and Status under **More filters**, **Apply**, and **Clear all** when a filter is set), then a table with Account (the username, with the full name or "Not supplied" and the email below), Roles, Status (Active or Inactive, with "Password change required", "Sign-in locked", "Signature PIN locked" (a lock time still ahead) and "Two-factor sign-in stopped" (too many wrong codes, with a second factor set up) below when they apply), Two-factor sign-in and Last sign-in, then the footer "Showing X–Y of N accounts" with **Columns** (choose and order the columns, saved for your account; Two-factor sign-in and Last sign-in give way first on narrow screens) and paging. Empty states: **No accounts found** with **New account**; **No accounts match these filters** with "Clear or adjust the filters." and **Clear filters**; **These filters cannot be applied** for an invalid filter.

## Actions

| Action | Shown when | Result |
|---|---|---|
| Inactivity threshold | Always | Opens the current threshold and signed history |
| New account | Always | Opens signed account creation |
| Apply | Always | Applies all entered filters and returns to page 1 |
| Clear all / Clear filters | A filter is set | Restores the unfiltered list |
| Account username | Each row | Opens the account record |
| First / previous / next / last page | More than one page | Moves to that page while retaining filters |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Find account (`q`) | `User.username`, `first_name`, `last_name`, `email` | Text, max 150 | No | Case-insensitive substring search across these four fields |
| Role (`role`) | `User.groups` | All roles, Admin, Analyst, Auditor, Quality, Reviewer | No | Requires membership of the selected role |
| Status (`status`) | `User.is_active` | Any status, Active, Inactive | No | Filters account activation, not qualification or PIN status |
| Two-factor sign-in (`two_factor`) | authenticator device, `SecurityKey` | On or off, On, Off, Required but off | No | On: a confirmed authenticator app or at least one security key. Off: neither. Required but off: active accounts that must enroll under the deployment's policy and have neither factor. |
| Attention (`attention`) | Account states, roles, PIN enrollment, inactivity threshold | Any attention, Locked, Two-factor sign-in stopped, Password change required, No signature PIN, Unused | No | All choices except Any attention select active accounts. Locked requires a current sign-in or PIN lock. Two-factor sign-in stopped requires a stopped second factor with a confirmed app or security key. No signature PIN and Unused require a laboratory role. |
| Account | `User.username` | Text/link | — | Individual login identifier |
| Identity | `User.first_name`, `last_name`, `email` | Text | — | Full name and email; missing name shows Not supplied |
| Roles | `User.groups` | Group names | — | Displays current groups, or No role assigned |
| Status | `User.is_active`, `password_change_required`, `LoginThrottle`, `PINCredential` | Text | — | Active or Inactive, plus any required password change, current timed locks and stopped two-factor sign-in |
| Two-factor sign-in | authenticator device, `SecurityKey` | Text | — | **On: app**, **On: security key**, **On: app and security key**, or **Off** |
| Last sign-in | `User.last_login` | Date/time and zone | — | Last login, or Never signed in |
| Matching accounts | — | Count | — | Count after filtering, across all pages |
| Page (`page`) | — | Integer | No | 30 accounts per page; defaults to page 1 |

## Rules and hidden logic

All accounts are listed by username, including inactive accounts and those without roles. Search terms are trimmed; filters combine. Invalid filter values show errors, no accounts and status 422. A nonnumeric page selects page 1; an out-of-range page selects the last page. Viewing/filtering changes no account and writes no account-management signature.

The Locked filter uses the expiry time of each sign-in and PIN lock. The restriction on shared demonstration credentials is separate. The required two-factor filter follows the configured roles and exempts shared demonstration accounts. Unused means the account has never signed in or last signed in strictly more days ago than the configured threshold. With no threshold, only never-signed-in role holders qualify. These filters also supply the Admin dashboard counts.

## Related pages

- [Account access](/accounts/access/)
- [Administrator dashboard](/dashboard/admin/)
- [Inactivity threshold](/accounts/users/inactivity/)
- [New account](/accounts/users/new/)
- Account record, opened through a username.
