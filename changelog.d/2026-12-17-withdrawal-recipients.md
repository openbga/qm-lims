---
date: 2026-12-17
type: changed
impact: high
title: A withdrawn certificate waits until every recipient it was sent to has been told
area: Certificates
link: reporting:list
---
When you sign the withdrawal of a certificate of analysis, **Recipients to notify** now lists each person or company it was sent to, starting with its named recipient. If it was sent to no one outside the laboratory, leave the list empty and say why. The certificate shows **Awaiting notification** until each listed recipient has a recorded notice or a signed statement that it cannot be notified. Each notice names one listed recipient, and a notice naming anyone else is refused. Use **Add recipient** on the certificate record for a recipient found later, with a reason; the certificate then waits again. The certificate record has a **Recipients to notify** panel showing who is waiting, and the record and the certificate list show how many recipients wait. The **Awaiting notification** filter, the QC flow and the quality dashboard follow the same rule.

A certificate withdrawn before this change lists its named recipient and everyone already notified, by exact name. One whose named recipient was never notified shows **Awaiting notification** again. One that names no one and has no notice waits until quality adds its recipients or signs why no one needs a notice.

## Technical notes

- Migration `reporting.0008_withdrawal_recipients` adds `RecipientList` (one per withdrawn certificate) and `ListedRecipient`, and lists the recipients of certificates already withdrawn (origin `upgrade`, no person, so no audit event). PostgreSQL triggers: lists and listed recipients cannot be deleted or changed, except one signed statement each. A withdrawal must write its list, and a statement must carry its signature (both checked at commit). A recipient notification must name a listed recipient exactly. Reversing the migration is refused once anyone has listed, added or signed anything.
- New signature meanings `recipient_unreachable` (on `reporting.listedrecipient`) and `no_recipient` (on `reporting.recipientlist`). New audit actions on the certificate: `report.recipients_listed`, `report.recipient_added`, `report.recipient_unreachable` and `report.no_recipient`.
- New pages `reporting:recipient_add`, `reporting:recipient_unreachable` and `reporting:no_recipient`. **Recipient notified** on **Record notification** is now a choice of the listed recipients.
- The lot record export, and so the archive of lot records, gains the sections `report_recipient_lists` and `report_recipients`.
- `reporting.services.withdraw_report` takes `recipients` (default: the named recipient) and `no_recipient_reason`. Exactly one of the two must be given.
- The QC flow queue is now **Withdrawn, recipients waiting for a notice**, and the quality dashboard queue is **Withdrawn certificates, recipients waiting for a notice**.
