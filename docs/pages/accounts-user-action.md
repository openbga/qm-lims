---
title: Account action
urls: accounts:user_action
views: accounts.views.user_action
templates: accounts/form.html
models: accounts.User, auth.Group, workspaces.Laboratory, workspaces.Assignment, core.PINCredential, core.AuditEvent, core.ElectronicSignature
reviewed: 2026-12-19
summary: Authorize one change to an existing account: identity, roles, activation, password, PIN, two-factor sign-in or organization link. Admin role, a reason and your signature PIN are required.
---

## Common tasks
### Update a name or email
1. Change [[First name]], [[Last name]] or [[Email]], then enter a [[Reason]].
2. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign and update identity]].
### Change roles
1. Check which laboratory you are changing. Under [[Roles]], check every role the account should hold there. Clear all to remove access to that lab.
2. Enter a [[Reason]] and your signing username and PIN. Select [[Sign and assign roles]] for the original lab or [[Sign and assign laboratory roles]] for an additional lab.
### Force a password reset
1. Optionally enter a [[Temporary password]] and [[Confirm temporary password]]. Leave both blank to keep the current password for the next sign-in.
2. Enter a [[Reason]] and your signing username and PIN, then select [[Sign and force password reset]].
### Deactivate or reactivate the account
1. Enter a [[Reason]] and your signing username and PIN, then select [[Sign and deactivate account]] or [[Sign and reactivate account]].
### Leave without a change
1. Select [[Cancel]], or [[Return without changes]] when the action cannot apply. You return to the account record.
## Good to know
- You cannot grant yourself additional roles, and no one can remove the admin role from, or deactivate, the last active admin.
- You sign with your own PIN, never the account's. Without your own enrolled PIN, the form is hidden.
- Every change signs out the account's sessions. If you change your own account, you are signed out too.
- If the account changed after you opened this page, signing is refused. Reload and review before signing again.
- Clear PIN lockout keeps the PIN. Require PIN re-enrollment removes it, but earlier signatures stay.

## Purpose

Authorize one identity, role or credential-lifecycle change for an existing account. The title and fields depend on the selected action; every action requires your signature and a reason.

## Who can use it

Signed-in, active users with the explicit **admin** role can open the page. An enrolled signature PIN is required before the form is available. Superuser status alone grants no web management authority. Other users receive 403; unknown accounts or action names return 404. A required password change must be completed first.

You may make permitted changes to your own account, but cannot add any role you do not already hold. No administrator can remove the admin role from, or deactivate, the last active admin-role account. Those actions can appear as links. Deactivation of the last active admin is explained before showing a form; prohibited role selections are still refused on submission.

## Layout

The page is a signing card: the band with the action title, then the meaning **account authorized**, your signing identity, target account/name/roles/active state and current/resulting management revision. The form contains the action-specific fields, hidden expected revision, reason and your signing credentials. **Cancel** and the action's **Sign and …** button follow when the action is available. For a known blocker, the form is hidden and an explanation plus **Return without changes** appears instead. The target facts and your PIN-enrollment link remain visible.

## Actions

Submit buttons and editable fields below appear only when the form is available.

| Page action / submit label | Conditional fields | Effect and guard |
|---|---|---|
| Update identity / Sign and update identity | First name, Last name, Email | Updates name/contact; username stays unchanged |
| Assign roles / Sign and assign roles | Roles | Replaces roles in the original lab. Preserve at least one active admin |
| Assign laboratory roles / Sign and assign laboratory roles | Roles | Replaces roles in the named additional lab only. A second administrator must change your assignments |
| Deactivate account / Sign and deactivate account | None beyond reason/signing | Disables login; already-inactive accounts and the last active admin are refused. Existing roles and history remain |
| Reactivate account / Sign and reactivate account | None beyond reason/signing | Enables login; already-active accounts are refused. Does not add roles or clear a required password change |
| Force password reset / Sign and force password reset | Optional Temporary password and confirmation | Requires a new password after sign-in. Blank keeps the current password for that sign-in; an account without a usable password requires a temporary one. Ends a shared demonstration account's lock on its own password and PIN. Also removes the account's organization sign-in link, if any (whoever knew the old password could have linked their own organization account); the owner links again after signing in |
| Clear PIN lockout / Sign and clear PIN lockout | None beyond reason/signing | Clears failure count and lock deadline without changing the PIN. Requires an enrolled PIN, even if not currently locked |
| Require PIN re-enrollment / Sign and require PIN re-enrollment | None beyond reason/signing | Removes the enrolled credential; owner must enroll a new PIN. Requires an enrolled PIN; prior signatures remain. Ends a shared demonstration account's lock on its own password and PIN |
| Reset two-factor sign-in / Sign and reset two-factor sign-in | None beyond reason/signing | Removes the target's authenticator app, security keys and recovery codes, and clears its count of consecutive wrong codes, so they can set it up again. Also removes the account's organization sign-in link, if any; the owner links again. Refused for your own account and when nothing is set up |
| Remove organization sign-in link / Sign and remove organization sign-in link | None beyond reason/signing | Deletes the account's link to the organization's identity provider, so it signs in with its password again. Refused for your own account and when not linked |
| Enroll or change your signature PIN | Always shown | Opens your own PIN page, not the target account's enrollment |
| Cancel | Form available | Returns to the target's account record without a change |
| Return without changes | Action unavailable | Returns to the target's account record without a change |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Account / Identity / Roles / Active | `User.username`, `first_name`, `last_name`, `groups`, `is_active` | Display values | — | Confirm the target before signing; roles show None if empty |
| Reviewing / resulting revision | `User.management_revision` | Display integer | — | Signature binds current revision + 1 |
| First name / Last name | `User.first_name`, `last_name` | Text, max 150 each | Identity action | Prefilled current names; both required |
| Email | `User.email` | Email address | No | Prefilled contact on identity action; blank removes it |
| Laboratory / Current roles | `Laboratory`, `Assignment` | Display values | Additional lab | The site, lab and roles you are changing |
| Roles | `User.groups` or `Assignment` | Role checkboxes | No | Prefilled current roles; select every intended Admin, Analyst, Auditor, Quality or Reviewer role |
| Temporary password | `User.password` (hashed if replaced) | Masked text | Conditional | Optional initial reset credential; never displayed back or emailed |
| Confirm temporary password | — | Masked text | When temporary password supplied | Must match, otherwise Passwords do not match. |
| Revision (hidden) | `User.management_revision` | Integer | Yes | Rejects an action prepared against an outdated account |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Rationale for the selected action |
| Signing username | — | Text, max 150 | Yes | Must match your authenticated account |
| Signature PIN | `PINCredential` (verified) | Masked text | Yes | Your current signing PIN, never the target's PIN |
| Signer / meaning | `ElectronicSignature.signer_name`, `meaning` | Display text | — | Names who authorizes the change; the meaning shows as "account authorized" (stored as `account_authorized`) |

## Rules and hidden logic

**Assign laboratory roles** shows the lab code in its heading and the site and lab under **Laboratory**. The checkboxes replace the roles in just that additional lab. Choose Analyst, Reviewer, Quality or Auditor. Clear all to revoke that lab. Another administrator must manage your own additional lab assignments. **Assign roles** controls the original lab, including the organization’s Admin role. No site gives access to other labs. A signed change records the lab and role sets in account history as `account.lab_roles` and revokes existing sessions across labs.

The inactive Lab Ops delivery account is read-only. Attempting an action on it returns 403 before the signing form opens.

Known blockers are shown before requesting a signing PIN:

| Condition | Explanation shown |
|---|---|
| You have no enrolled PIN | Enroll your signature PIN before authorizing account changes. |
| Deactivate an inactive target | This account is already inactive. |
| Deactivate the last active admin | Keep at least one active account with the admin role. |
| Reactivate an active target | This account is already active. |
| Clear lockout or require re-enrollment without a target PIN | This account has no enrolled PIN. |
| Reset two-factor sign-in for your own account | Change your own two-factor sign-in on the Two-factor sign-in page. |
| Remove the organization sign-in link of your own account | Unlink your own organization account on the Organization sign-in page. |
| Remove the link of an account that is not linked | This account is not linked to an organization account. |
| Reset two-factor sign-in when nothing is set up | This account has not set up two-factor sign-in. |

If you lack your own enrolled PIN, that explanation takes precedence over a target-state blocker. These page checks do not authorize a change or replace the server's POST checks. An enrolled but locked signer PIN does not hide the form; signing still fails until that lock is resolved.

**Account changed. Reload and review before signing.** means another management change advanced the target revision. Reload and inspect the new account state before signing again. Staff and superuser flags are read-only and never changed by these forms.

Self-addition of roles returns 403: **You cannot grant yourself additional roles. Ask another administrator.** The last-active-admin guard reports **Keep at least one active account with the admin role.** Checks are serialized so concurrent changes cannot remove all active admins. Supplied temporary passwords must pass the configured password validators; blank reset requires an existing usable password.

Every successful action increments management revision and the account's session generation. Target sessions must sign in again on their next request. If you changed another account, you return to its record with **Account updated. Existing sessions must sign in again.** If you changed your own account, you are logged out with **Your account was updated. Sign in again.** A reset also redirects the target to Change password after their next login.

HTTP signing requires your typed username and PIN and a current, unrevoked session. Defaults are 15-minute idle/8-hour absolute sessions and a 15-minute signing lock after five failed PIN attempts. Denied PIN attempts remain audited. Clearing a target's PIN lock still requires a working signer PIN; this is not a way to sign through your own lockout.

An additional lab receives an audit event with the actor, reason, roles in that lab, account revision and reference to the centrally signed event. That actor cannot independently review the change.

The account mutation, safe before/after audit event and immutable **account_authorized** signature commit together, bound to the resulting management revision. Audit actions are **account.identity**, **account.roles**, **account.deactivate**, **account.reactivate**, **account.reset_password**, **account.unlock_pin**, **account.reenroll_pin** **account.reset_two_factor** and **account.remove_single_sign_on**. Secrets and hashes are excluded from the snapshots, which include `two_factor`, `recovery_codes_left` and `single_sign_on` (issuer, subject and label of the link). Removing a link carries the usual reason and signature; a POST for your own account returns 403 and for an unlinked account is refused. The signature's authentication context records the channel, the components username and PIN, when the session started, and `sign_in_factors` (the factors proven at sign-in: password, plus totp, security_key or recovery_code when two-factor sign-in was used). The reset follows the same revision and session rules as the other actions: the target's sessions end. If an operator cannot sign in at all, the `reset_two_factor` command does the same removal outside the web page, recorded with the named administrator and reason. Validation errors return status 422 with secrets blank and safe fields preserved when the form remains available; a failed action commits no requested account change. Signer PIN-failure counters and denied-attempt audit events can still change.

## Related pages

- Account record, reached by Cancel or successful change to another account.
- [Users and roles](/accounts/users/)
- [Signature PIN](/signature-pin/)
- [Password](/accounts/password/)
- [Organization sign-in](/accounts/single-sign-on/), where an owner links or unlinks their own account.
