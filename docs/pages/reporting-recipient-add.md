---
title: Add recipient
urls: reporting:recipient_add
views: reporting.views.add_recipient
templates: reporting/recipient_add.html
models: reporting.ListedRecipient, reporting.RecipientList, reporting.Report, core.AuditEvent
reviewed: 2026-12-17
summary: Add a recipient of a withdrawn certificate of analysis found after the withdrawal, with the reason. Quality only. The certificate then awaits that recipient's notification.
---

## Common tasks

### Add a recipient found after the withdrawal

1. Check [[Already listed]] so you do not add the same recipient twice.
2. Enter the person or company in [[Recipient]].
3. In [[Reason for adding]], say how you found it, for example a distribution record.
4. Select [[Add recipient]]. You return to the certificate record, where the recipient shows as Waiting.

### Notify the recipient you added

1. On the certificate record, select [[Record notification]] on the recipient's row in [[Recipients to notify]].

## Good to know

- Adding a recipient puts the certificate back into Awaiting notification until that recipient has a notice or a signed statement that it cannot be notified.
- A listed recipient cannot be changed or removed. Check the spelling before you add it.
- Names are compared exactly. A different spelling or capitalisation counts as a different recipient.
- Adding a recipient needs no signature. Your name, the time and the reason are kept with it and in the certificate's history.

## Purpose

List one more recipient of a withdrawn certificate of analysis, found after the withdrawal, so that it is notified of the withdrawal like the others.

## Who can use it

- Sign-in required. **quality** role only; others, and an account holding only Admin, receive 403.
- Only for a withdrawn certificate: opening the page for any other certificate returns to the certificate record with "Recipients are listed only for a withdrawn certificate."; a direct submission is refused with the same message.
- **Add recipient** shows on the certificate record only to quality users while it is withdrawn: under **More** and in the **Recipients to notify** panel.

## Layout

- Breadcrumbs (Certificates, the certificate number, Add recipient), then the line "Add a recipient the certificate was also sent to. The certificate awaits notification again until this recipient has a notice or a signed statement that it cannot be notified. A listed recipient cannot be changed or removed."
- **Certificate** panel: Certificate, Status, Issued to ("General certificate (no named recipient)" when blank), Already listed (the listed names separated by semicolons, or "No one").
- The form, with "The recipient is recorded in the certificate's audit trail with your name." in the required-fields note, **Cancel** and **Add recipient**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Add recipient** | Always | Quality | Lists the recipient; returns to the certificate record with "<name> added. The certificate awaits the notification of <name>." |
| **Cancel** | Always | Any | Returns to the certificate record; nothing is listed |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Certificate, Status, Issued to | `Report.number`, `Report.state`, `Report.recipient` | Display | — | The certificate the recipient is added to |
| Already listed | `ListedRecipient.name` | Display | — | Every recipient listed so far, in the order listed |
| Recipient | `ListedRecipient.name` | Text, max 160 | Yes | The person or company the certificate was also sent to. Surrounding spaces are trimmed |
| Reason for adding | `ListedRecipient.reason`, audit event reason | Text, max 2000 | Yes | How the recipient was found after the withdrawal, for example a distribution record |
| Listed (shown on the record) | `ListedRecipient.origin`, `listed_at`, `listed_by` | "Added later", server time, user | — | Set by the server |

## Rules and hidden logic

- **Checked under lock**: your account, then the certificate, are locked; the certificate must still be withdrawn. Errors show at their fields (status 422) and your entries are kept: a blank field shows "This field is required."; "<name> is already listed." when the same name is already on the list.
- **Effect**: one listed recipient ("Added later", by you, at the server time, with the reason) and the audit event `report.recipient_added` on the certificate, with the reason "<name> added to the recipients to notify: <reason>", in one transaction. No signature; the certificate's state, revision and signatures do not change.
- **Awaiting notification**: the new recipient is Waiting, so the certificate is Awaiting notification until it has a notification or a signed statement that it cannot be notified. This also applies when a reason why no recipient needs a notice was recorded before; that reason stays on the record.
- **Database guard**: a listed recipient cannot be changed or deleted, except by one signed statement that it cannot be notified. One added later must belong to a withdrawn certificate with a recipient list, be listed after the withdrawal, name the person who listed it and give a reason. A name appears once per certificate and has no leading or trailing spaces.
- **Exported record**: the lot's exported record includes the listed recipients of its certificates.

## Related pages

- Certificate record (Cancel returns here), Record notification, Recipient cannot be notified
- [Certificates of analysis](/reports/)
