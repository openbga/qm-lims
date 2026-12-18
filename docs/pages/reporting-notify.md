---
title: Record notification
urls: reporting:notify
views: reporting.views.notify
templates: reporting/notify.html
models: reporting.RecipientNotification, reporting.ListedRecipient, reporting.Report, core.AuditEvent
reviewed: 2026-12-17
summary: Record that a listed recipient was told a certificate of analysis is withdrawn: who, when, how, and where the evidence is kept. Quality only, for a withdrawn certificate.
---

## Common tasks

### Record that the recipient was told

1. Check [[Recipient notified]]. It starts as the recipient you chose on the certificate record, or the first one still waiting.
2. Enter the [[Date notified]] and choose the [[Means]].
3. Enter the [[Evidence reference]] for the notice and any acknowledgement. If you chose Other, describe how you notified the recipient in [[Note]], which shows a required asterisk.
4. Select [[Record notification]]. You return to the certificate record.

### Record a further notification

1. On the certificate record, select [[Record notification]] in [[Recipient notifications]], choose the recipient, then fill in the form again.

### Notify someone who is not in the list

1. Cancel, then select [[Add recipient]] on the certificate record and give the reason.
2. Select [[Record notification]] on the new recipient's row.

## Good to know

- A notification cannot be changed or removed once recorded. Record a further one if something was missed.
- The date cannot be in the future or before the day the certificate was withdrawn.
- You can only choose a recipient listed for the certificate. Recipients still waiting come first.
- Recording a notification does not sign or change the certificate; it is kept in the certificate's history.

## Purpose

Keep the evidence that a listed recipient of a withdrawn certificate of analysis was told that it is withdrawn. Each notification is an append-only record on the certificate; several can be recorded, also for the same recipient.

## Who can use it

- Sign-in required. **quality** role only; others, and an account holding only Admin, receive 403.
- Only for a withdrawn certificate: opening the page for any other certificate returns to the certificate record with "A recipient notification is recorded only for a withdrawn certificate."; a direct submission is refused with the same message.
- The **Record notification** buttons show on the certificate record only to quality users while it is withdrawn: in the page header and on each waiting row of **Recipients to notify** while a listed recipient waits, and in the **Recipient notifications** panel once recipients are listed and none waits. A certificate that lists no one has no button; opened directly, its recipient list is empty and the form cannot be submitted.

## Layout

- Breadcrumbs (Certificates, the certificate number, Record notification), the line "Record that a recipient was told the certificate is withdrawn, and where the notice and any acknowledgement are kept. A notification cannot be changed or removed once recorded."
- **Certificate** panel: Certificate, Status (Withdrawn), Issued to ("General certificate (no named recipient)" when blank), Withdrawn (time and signer).
- The form, with "The notification is recorded in the certificate's audit trail with your name." in the required-fields note, **Cancel** and **Record notification**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record notification** | Always | Quality | Records the notification; returns to the certificate record with "Notification of … recorded." |
| **Cancel** | Always | Any | Returns to the certificate record; nothing is recorded |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Recipient notified | `RecipientNotification.recipient` | Choice of listed recipients ("Select the recipient" when none is chosen) | Yes | Who was told. Recipients still waiting come first, then those already notified or stated as not reachable. Starts as the recipient named in the link (`?recipient=`, from a row of Recipients to notify) when it is listed, otherwise the first waiting recipient, otherwise none |
| Date notified | `RecipientNotification.notified_on` | Date (local) | Yes | When they were told |
| Means | `RecipientNotification.means` | Email, Letter, Telephone, In person, Other | Yes | How they were told |
| Evidence reference | `RecipientNotification.evidence_ref` | Text, max 200 | Yes | Where the notice and any acknowledgement are kept, for example a document number or the location in your controlled records |
| Note | `RecipientNotification.note` | Text, max 2000 | With Other | Anything else; required when the means is Other |
| Recorded by, Recorded (shown on the record) | `RecipientNotification.recorded_by`, `recorded_at` | User, server time | — | Set by the server |

## Rules and hidden logic

- **Checked under lock**: your account, then the certificate, are locked; the certificate must be withdrawn. Errors show at their fields and your entries are kept: a blank recipient, means or evidence reference shows "This field is required."; a recipient that is not one of the choices shows "Select a valid choice. … is not one of the available choices."; a name no longer listed when the certificate is locked is refused with "A notice names a recipient listed for this certificate. Add the recipient first if it is missing."; "Describe how the recipient was notified." (Other without a note); "The date notified cannot be in the future." and "The certificate was withdrawn on YYYY-MM-DD; the date notified cannot be earlier." Dates are compared with the local date.
- **Effect**: one notification row and the audit event `report.recipient_notified` on the certificate, with the notification's content, in one transaction. The certificate's state, its revision and its signatures do not change. The recipient shows as Notified. Once no listed recipient is waiting, the certificate stops showing "Notification not recorded" and leaves Awaiting notification (the list filter, the QC flow board and the quality dashboard).
- **Database guard**: notifications cannot be changed or deleted, are accepted only for a withdrawn certificate (the insert waits for a withdrawal being signed), must name the recipient and the evidence reference, and must name a recipient listed for that certificate exactly.
- **Exported record**: the lot's exported record includes the notifications of its certificates.

## Related pages

- Certificate record (Cancel returns here), Withdraw certificate, Add recipient
- [Certificates of analysis](/reports/)
