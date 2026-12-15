---
title: Attach reagent certificate
urls: laboratory:reagent_certificate_new, laboratory:reagent_certificate_download
views: laboratory.reagent_files.certificate_new, laboratory.reagent_files.certificate_download
templates: ops/upload.html, 413.html
models: laboratory.ReagentCertificate, laboratory.ReagentLot, core.AuditEvent
reviewed: 2026-12-15
summary: Attach a certificate file, such as the supplier's certificate of analysis, to a reagent, standard or prepared solution lot. The file is kept unchanged with its checksum.
---

## Common tasks
### Attach a certificate file
1. Choose the file in [[File]] and say what it is in [[What the file is]].
2. Select [[Attach file]]. The file appears under [[Certificate files]] on the lot record.
### Download an attached file
1. On the lot record, select the file's name under [[Certificate files]].
## Good to know
- Files are never changed or deleted. If you attached the wrong file, attach the right one and say so in its description.
- Attaching a file raises the lot's revision. A release page opened before that is refused as stale.
- The same file content cannot be attached twice to one lot, and a lot holds at most 10 files.
- A rejected or used-up lot takes no further files.
- A download first checks the file against its checksum and is refused if they no longer match.

## Purpose

Keep the document that supports a lot (supplier's certificate of analysis, safety data sheet) with the lot, unchanged and checksummed. This file also covers the download endpoint opened from the **Certificate files** list on the lot record.

## Who can use it

- Sign-in required. Attaching is for **analyst** and **quality**; others receive 403, including admin without one of these roles.
- Downloading requires **analyst**, **reviewer**, **quality**, **admin** or **auditor**; a user without one of these roles receives 403, also for a file that does not exist.
- The attach page opens in the shared form dialog over the lot record; the page itself is the fallback without JavaScript.
- A rejected or used-up lot redirects you to the lot record with the warning "A rejected or used-up lot takes no further files."

## Layout

- Heading "Attach certificate · LOT" and breadcrumbs (Reagents and standards, the lot, Attach certificate).
- Record card: Lot (identifier and name), Supplier lot, Record revision, Size limit.
- Form: **File**, **What the file is**, with the note "The server records the time and your identity."; **Cancel**, **Attach file**.
- A refused oversized upload shows the page "Upload too large" instead, with the size limit and the link **Return to the form**.
- The download endpoint has no page of its own.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Attach file** | Always | Analyst, Quality | Stores the file; "Certificate file attached."; returns to the lot record. Does nothing while the chosen file is above the size limit |
| **Cancel** | Always | Analyst, Quality | Returns to the lot record without saving |
| **Return to the form** | On the "Upload too large" page | Anyone who sees it | Opens this page again with an empty form |
| **Download** (file name on the lot record) | A file is attached | Analyst, reviewer, quality, admin, auditor | Sends the stored bytes as a file download |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| File | `ReagentCertificate.content`, `.size`, `.sha256`, `.filename`, `.content_type` | Any file, up to the size limit shown in the record card | Yes | "Kept exactly as received and never changed or removed. Large files and duplicates of a file already attached are refused." The type the browser declares is kept for information only |
| What the file is | `ReagentCertificate.description` | Text, max 200, starts as "Supplier's certificate of analysis" | Yes | "For example: supplier's certificate of analysis, or safety data sheet." Also recorded as the audit reason |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision shown when the page opened |
| Record revision (card) | `ReagentLot.revision` | Integer | — | Attaching raises it by 1 |

## Rules and hidden logic

- The shared storage limit also counts equipment service reports, test raw data and rehearsal evidence.

- **Never changed**: the file is stored, checksummed and returned. It is not displayed, converted or run. The database refuses any update or delete of a stored file.
- **Refusals** (form error with status 422, nothing stored): "Describe what the file is."; "The file is empty."; "The file is larger than the limit of ..."; "This lot changed since you opened it. Review it and try again."; "A rejected or used-up lot takes no further files."; "A lot holds at most 10 certificate files."; "This file content is already attached to this lot." (same checksum); "This deployment has reached its storage limit for files. The file was not stored." (only where the deployment sets a ceiling for all files together). A file name that is empty after cleaning, or longer than 200 characters, is refused; only the base name is kept.
- **Size limit in the browser**: a file above the limit is refused as soon as it is chosen and not sent. This needs JavaScript; the server applies the limit in every case.
- **Size limit on the server**: an upload that declares far more than the limit is refused before it is received, with status 413 and the page "Upload too large". A file only slightly over the limit is stopped while being received: you return to this page with "The file is larger than the limit of ... Nothing was stored." and enter the description again.
- **Effect**: in one transaction the file is stored, the lot revision rises by 1 and `reagent.certificate_attached` is audited with the file number, name, size, SHA-256 and description.
- **Download**: the checksum and size are recomputed first. On a mismatch you return to the lot record with "The stored file failed its integrity check." Otherwise the bytes are sent as an attachment of type `application/octet-stream`, marked `nosniff`, no-store and private. The file name keeps only letters, digits, dot, underscore and hyphen.
- Not enforced by this page: scanning for malware, or checking that the file is the lot's own certificate. Downloads are not written to the audit trail.

## Related pages

- Reagent lot record (return target, and the list of attached files)
- Release reagent lot for use (shows how many certificate files are attached)
