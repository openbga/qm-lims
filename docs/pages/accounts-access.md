---
title: Account access
urls: accounts:access
views: accounts.views.access
templates: accounts/access.html
models: accounts.User, assistants.AssistantConnection, workspaces.Laboratory, workspaces.Assignment
reviewed: 2026-12-19
summary: Your laboratory roles, links to your own sign-in settings, and the next step when you have no role yet. Account administrators also see how roles are managed.
---

## Common tasks
### Open your work
1. Choose a laboratory under [[Your laboratories]], or select [[Open workspace]] if the lab uses a single workspace.
### Change your sign-in settings
1. Select [[Password]] to see your login password's state and change it.
2. Select [[Two-factor sign-in]] to add a security key, passkey or authenticator app.
3. Select [[Organization sign-in]] to link your organization account. It shows only when single sign-on is set up.
### Ask for a laboratory role
1. If the page says your account has no laboratory role, give your username to your organization's account administrator.
2. Select [[Sign out]] in the top bar while access is arranged.
### End an assistant connection
1. Under [[Assistant connections]], select [[End connection]] beside the assistant.
### Manage users and roles
1. With the admin role, select [[Manage users and roles]] to open the account list.
## Good to know
- Signing in, or holding superuser status, does not grant laboratory access. Only an assigned laboratory role does.
- The admin role permits account administration and read access. It does not grant scientific approval authority.
- Each action still requires its designated role, and independent review where it applies. A menu link only means you can read that area.
- Administrators cannot grant themselves additional roles or remove the last active admin.
- This page changes nothing. The command shown to administrators is guidance for the deployment operator, not a button.

## Purpose

See your laboratory roles and the next step if access is missing. Account administrators can reach signed user management or deployment-operator guidance here.

## Who can use it

Any signed-in user, including an account with no laboratory role. A required password change takes precedence and redirects to Change password. The management guidance appears for an active superuser or an active user with the explicit **admin** role; only the latter can use web user management. Superuser status alone grants no laboratory or web account-management role.

## Layout

The heading is **No laboratory role assigned** when none is present, otherwise **Account access**. For registered labs, **Your laboratories** lists each assigned site, laboratory and role set. Before registration, the **Assigned laboratory roles** card shows your username, roles and **Open workspace**. A **No role** notice gives your username and access-request guidance when you have no assignment. The **Sign-in** card links **Password**, **Two-factor sign-in** and, when the deployment configures single sign-on, **Organization sign-in**. While the laboratory allows assistant connections, or while you have one open, the **Assistant connections** card lists your open connections (assistant, approved, last call) with **End connection**, marking one stopped by an account security change or past its 30 days; with none open it says **No assistant connected**. Administrators also see the **Account and role management** card: the read-only Django admin link (bootstrap administrators), the **Manage users and roles** button (admin role) and the command guidance.

The shared menu shows destinations your assigned roles can open. All five roles can read the laboratory areas under **Work**, **Configuration** and **Records**. **Audit trail** appears for admin, quality or auditor. **Assistant calls** requires one of those roles in the original laboratory. There, **Users and roles**, **Assistant access** and **Sign-in announcement** appear only for admin. Without a recognized role, only the **Account** section remains, with **Signature PIN** and **Account access**. No empty laboratory sections are shown.

## Actions

Under **Your laboratories**, select a site and laboratory to open its dashboard. The roles beside each link apply there. Select the lab code in the top bar or **Switch laboratory** above the page on smaller screens to return here. A tab stays in the laboratory named in its address. If no laboratories have been registered, use **Open workspace**.

| Action | Shown when | Result |
|---|---|---|
| Your laboratories | At least one available assigned lab | Opens the selected lab’s dashboard |
| Open workspace | A recognized role before lab registration | Opens the original dashboard |
| Password | Always | Opens Password, where you change your password |
| Manage users and roles | Explicit admin role | Opens Users and roles |
| View accounts in Django admin | Account administrator with staff status and user view/change permission | Opens the read-only Django account list |
| Two-factor sign-in | Always | Opens your own two-factor sign-in settings |
| Organization sign-in | The deployment configures single sign-on | Opens your link to the organization's identity provider |
| End connection | You have an open assistant connection | Opens End assistant connection for it |
| Sign out | Shared top bar | Ends this session and returns to sign-in |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Signed-in username | `User.username` | Text | — | Give this identifier to the administrator when requesting access |
| Laboratory assignments | `Assignment` | Recognized roles by lab | — | Access only to the additional labs listed |
| Original laboratory roles | `User.groups` | Sorted recognized names | — | admin, analyst, auditor, quality or reviewer; unrelated groups do not grant laboratory access |
| Account-administrator guidance | `User.is_active`, `is_superuser`, `groups` | Conditional section | — | Distinguishes operator/bootstrap capability from explicit web management authority |
| Django account link | `User.is_staff`, user permissions | Conditional link | — | Existing staff/user permissions are required; this page grants none |
| Assistant connections | `AssistantConnection` | List | — | Your open connections: assistant name, approval time and last call |
| Bootstrap command | `User.username` | Shell-quoted text | — | Displayed to a roleless account administrator for operator-assisted initial setup |

## Rules and hidden logic

Opening this GET-only page changes no roles or scientific records. Workspace entry without a recognized role redirects here; denied deep links still return 403 with access guidance.

Menu access combines only the roles you hold in the current lab. The account pages show navigation for the original lab. An unavailable or unassigned additional lab returns 404. Staff or superuser status alone adds no laboratory menu links. Menu visibility reflects read access; creating, changing and signing records still require the designated role and applicable record conditions.

Web account changes require the **admin** role, a reason, and fresh signing username/PIN. Administrators cannot grant themselves additional roles or remove/deactivate the last active admin. Scientific approval still requires its designated role and independence; admin does not grant Django staff access.

The operator's `assign_roles` command replaces the role set for the original lab only. Include every intended role. An empty set revokes all roles there, subject to self-addition and last-admin safeguards. The displayed bootstrap command is valid only for the initial roleless superuser when no active admin-role account exists. It is guidance, not a button that runs the command.

## Related pages

- [Dashboard](/)
- [Users and roles](/accounts/users/)
- [Password](/accounts/password/)
- [Two-factor sign-in](/accounts/two-factor/)
- [Organization sign-in](/accounts/single-sign-on/), when configured.
- [Read-only Django account administration](/admin/accounts/user/)
- End assistant connection, from a row of Assistant connections.
