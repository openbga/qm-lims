---
title: Recipient cannot be notified / No recipient needs a notice
urls: reporting:recipient_unreachable, reporting:no_recipient
views: reporting.views.unreachable, reporting.views.no_recipient
templates: reporting/recipient_statement.html
models: reporting.ListedRecipient, reporting.RecipientList, reporting.Report, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-17
summary: Sign that a listed recipient of a withdrawn certificate cannot be notified, or why no one outside the laboratory needs a notice. Quality only. The statement settles the recipient or the certificate.
---

## Common tasks

### Sign that a recipient cannot be notified

1. On the certificate record, select [[Cannot be notified]] on the recipient's row in [[Recipients to notify]].
2. Check the certificate and the [[Recipient]] shown, then enter [[Why the recipient cannot be notified]].
3. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign statement]].

### Sign that no recipient needs a notice

1. On the certificate record, under [[More]], select [[No recipient needs a notice]].
2. Enter [[Why no recipient needs a notice]], for example that the certificate was never sent.
3. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign statement]].

### Find out why you cannot sign

1. If [[Not permitted]] shows, read the reason and select [[Back to record]].

## Good to know

- A statement cannot be changed or removed. If the recipient is told later, you can still record that notification.
- A recipient who already has a notification cannot be stated as not reachable.
- No recipient needs a notice is only for a certificate withdrawn before recipients were listed that lists no one.
- If a recipient is found after the statement, add it on the certificate record. The certificate then awaits its notification.

## Purpose

Settle a withdrawn certificate of analysis whose recipient cannot be told of the withdrawal, or which no one outside the laboratory received, with a signed statement and its reason instead of a notification.

## Who can use it

- Sign-in required. **quality** role only, checked again when signing; others, and an account holding only Admin, receive 403.
- **Cannot be notified** shows on the certificate record only to quality users, on each Waiting row of **Recipients to notify**. **No recipient needs a notice** shows under **More** only to quality users while the withdrawn certificate lists no recipient and no reason is recorded.
- Refused with the reason and no PIN control (403):
  - "Recipients are listed only for a withdrawn certificate." (the certificate is not withdrawn);
  - Recipient cannot be notified: "A statement that this recipient cannot be notified is already signed." and "<name> was notified.";
  - No recipient needs a notice: "A reason why no recipient needs a notice is already recorded." and "This certificate lists recipients: record a notice or a statement for each."
- A recipient that is not listed for this certificate, or a certificate with no recipient list, returns 404.
- Not enforced by this page: a second person. One quality signature settles the recipient, as for the withdrawal.

## Layout

- Breadcrumbs (Certificates, the certificate number, Sign statement), then a signing dialog (a plain card without JavaScript) titled "Recipient cannot be notified · CoA-…" or "No recipient needs a notice · CoA-…". Opening the page never signs.
- What you sign:
  - Recipient cannot be notified: "You sign that <name> cannot be told that certificate <number> is withdrawn. The recipient then no longer keeps the certificate awaiting notification. The statement cannot be changed or removed."
  - No recipient needs a notice: "You sign that no one outside the laboratory needs a notice that certificate <number> is withdrawn. It lists no recipient. If a recipient is found later, add it: the certificate then awaits its notification. The statement cannot be changed or removed."
- Facts: Certificate, Lot (with material), Issued to ("General certificate (no named recipient)" when blank), Withdrawn, and Recipient (Recipient cannot be notified only).
- "Signer: <you>. Your signature records recipient unreachable (or no recipient); the server records the execution time.", the **Enroll or change your signature PIN** link, the form, **Cancel** and **Sign statement**.
- **Denied**: the facts, a red "Not permitted" notice with the reason and **Back to record** (403).

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign statement** (Recipient cannot be notified) | Not denied | Quality | Signs with meaning **recipient_unreachable**; returns to the certificate record with "Signed: <name> cannot be notified." |
| **Sign statement** (No recipient needs a notice) | Not denied | Quality | Signs with meaning **no_recipient**; returns to the certificate record with "Signed: no recipient needs a notice of the withdrawal." |
| **Cancel** / Escape | Not denied | Any | Returns to the certificate record; nothing is signed |
| **Back to record** | Denied | Any | Returns to the certificate record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Certificate, Lot, Issued to, Withdrawn | `Report.number`, `Report.lot`, `Report.recipient`, `Report.withdrawn_at` | Display | — | The withdrawn certificate the statement is about |
| Recipient | `ListedRecipient.name` | Display | — | The listed recipient (Recipient cannot be notified only) |
| Why the recipient cannot be notified | `ListedRecipient.unreachable_reason`, signature reason | Text, max 2000 | Yes | For example the company has closed and no successor can be found. Kept with your signature and shown on the certificate record |
| Why no recipient needs a notice | `RecipientList.no_recipient_reason`, signature reason | Text, max 2000 | Yes | For example the certificate was kept in the laboratory and never sent. Kept with your signature and shown on the certificate record |
| Signing username | — | Text | Yes | Must equal your own username |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `ListedRecipient.revision` or `RecipientList.revision` | Integer | Yes | The revision of the record when the page opened |

## Rules and hidden logic

- **Identity, session and PIN**: you must type your own username ("Enter your own signing username and PIN.") and re-enter your signature PIN; a wrong username, wrong PIN, expired session or locked PIN is refused inline (status 422) and nothing changes. Failed PIN attempts are counted and audited even though the statement is refused (five failures lock the PIN for 15 minutes).
- **Signed by someone else first**: if another quality person signed the statement after the page opened, signing is refused with the matching message above ("A statement that this recipient cannot be notified is already signed." or "A reason why no recipient needs a notice is already recorded."). The signed revision is also rechecked: a submission bound to an older revision is refused with "Record changed. Reload and review before signing."
- **Checked again when signing**, under the certificate's lock: the same refusals as when the page opens. A refusal at this point shows at the top of the form. A blank reason shows "This field is required.".
- **Recipient cannot be notified**: one transaction records the reason and the signing time on the listed recipient, raises its revision to 2, writes an immutable signature (meaning recipient_unreachable) bound to that recipient and the audit event `signed.recipient_unreachable` on it, plus the event `report.recipient_unreachable` on the certificate. The recipient shows "Cannot be notified" with the reason and the signer, and no longer keeps the certificate Awaiting notification.
- **No recipient needs a notice**: one transaction records the reason and the signing time on the certificate's recipient list, raises its revision to 2, writes an immutable signature (meaning no_recipient) bound to the list and the audit event `signed.no_recipient` on it, plus the event `report.no_recipient` on the certificate. The certificate leaves Awaiting notification. It applies only to a certificate withdrawn before recipients were listed whose upgrade listed no one: a withdrawal signed since then lists recipients or gives this reason itself.
- **Certificate unchanged**: neither statement changes the certificate's state, revision or signatures. The statement's signature belongs to the recipient or the list, so it does not show in the certificate's Electronic signatures panel; the certificate's History shows the matching `report.` event.
- **Database guard**: each record changes only once, by a statement carrying the matching signature, checked at commit. A recipient with a notification cannot be stated as not reachable, and a list with a recipient cannot be stated as needing no notice. Neither record can be deleted.
- **Exported record**: the lot's exported record includes the recipients, the recipient lists and the signatures of these statements.

## Related pages

- Certificate record (Cancel returns here), Add recipient, Record notification, Withdraw certificate
- [Certificates of analysis](/reports/)
- [Signature PIN](/signature-pin/)
