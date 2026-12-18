---
title: Approve method version
urls: catalog:method_approve
views: catalog.views.method_approve
templates: catalog/approve.html
models: catalog.MethodRevision, catalog.MethodEvidence, catalog.MethodResource, catalog.MethodCalculationInput, core.ElectronicSignature, core.PINCredential
reviewed: 2026-12-14
summary: Review a draft method version and sign its approval with your PIN. Only a quality user who did not create or change the draft can sign.
---

## Common tasks
### Approve the draft
1. Check the procedure, QC checks, suitable resources, calculation, file import and plate count under [[Content being approved]].
2. Write what you checked in [[Approval comment]] and enter your [[Signing username]].
3. Enter your [[Signature PIN]] and select [[Sign and approve]]. The method record opens.
### Check what your approval retires
1. When [[Retires earlier]] shows, read which approved versions stop applying when you sign, and from when.
### Set up a signature PIN
1. If you have no PIN yet, select [[Enroll or change your signature PIN]].
## Good to know
- If you created or changed the draft, [[Not permitted]] shows instead of the form. No role, including administrator, can bypass this.
- The page refuses before any PIN when the record relied on is unusable. Signing also needs both references, a QC check for a batch method, and a valid calculation, file import or plate count.
- If anyone changes the draft after you open this page, signing fails. Reload and review it again.
- Approval freezes the evidence record's identifier, kind, conclusion and content hash. A retired version keeps its approved content and signature.
- Five wrong PINs in a row lock your PIN for 15 minutes. Failed attempts are recorded even though nothing is signed.

## Purpose

Independent review and electronic signature that approves a draft method version. Approval freezes it so it can be used for lots.

## Who can use it

- Sign-in required. **quality** role only; others receive 403 Forbidden. The role is checked before the record is looked up, so a user without it gets 403 for existing and non-existent IDs alike; quality users get 404 for a missing ID. Reading roles other than quality cannot open this page.
- The **admin** role alone does not grant this page: opening or submitting it returns 403 Forbidden. An administrator who also holds the quality role acts with that role only, with no exception to the independence rules.
- The signer must not be the author and must not have edited the draft (any earlier audit event on this version by you other than a signature). Then the page opens with status 403 and an explanation, and no form.
- Administrators get no exception: "Independent approval cannot be bypassed by any role, including administrators."
- The signing username you type must equal your signed-in username.

## Layout

- **Breadcrumbs**: Specifications and methods, Methods, method code, "Version N · Approve".
- **Header line**: its status, the version and "Record revision N".
- **Content being approved**: Method, Technique, Controlled procedure, Suitability (with the linked evidence record, its title and "Record withdrawn" when it was withdrawn, or "External reference; no evidence record kept here"), Effective, QC batch, Instrument, Reagent or standard, Review ("By a reviewer qualified to review this method" or "By any reviewer"), Summary (when entered), Author, the batch QC checks table when the method runs in a batch, the suitable instruments, reagents and standards (Resource and Use; "None listed. ..." when there are none; the laboratory register is not shown here), and the Calculation (formula, result unit and decimals, inputs; "No calculation. Results are entered directly." when there is none) and the File import (export, format, rows read and the column of each input; "No file import. Analysts record each result by hand." when there is none) and the Plate count (medium; plates or tubes at each dilution; the colony limit, the counting range or, for a most probable number, that each tube is read as positive or negative; incubation range and reading hours; "No plate count. Results are not counted on plates." when there is none).
- **Sign approval**: the statement of what your signature means ("approved", the record revision, the resulting revision and a content hash), "Signer:" with your name and username, and a link "Enroll or change your signature PIN".
- **Retires earlier** (information alert above the signer line, when this version overlaps approved versions): "This version overlaps the effective period of N approved version(s). Your signature also retires it/them:" then each version with "never applies: this version takes over before it starts", "stops applying on <time>" (this version's start, when it is still ahead) or "stops applying at the moment of your signature, because this version's start has already passed"; when open or awaiting-review tests of lots in quarantine, or of stability pulls being tested (pulled, not accepted, study active), are frozen to a retired version, "N test(s) in progress is/are frozen to it and keep(s) it.", and for a method that runs in a QC batch "A QC batch of that version can still be created for them, and for nothing else."; then "A retired version keeps its approved content and signature. Lots keep the versions frozen when their requirements were assigned; quality decides for each lot in testing whether to replace them."
- **Cannot be approved** (warning alert in place of the form): the refusal when a later-numbered approved version overlaps this one, or when the evidence record the version relies on is no longer approved, suitable and of this method (a message starting "Suitability evidence:"), with a **Back to <version>** button. No PIN is requested and a submission is not signed.
- **Form**: Approval comment, Signing username, Signature PIN. Buttons **Cancel** and **Sign and approve**.
- **Blocked state**: an alert "Not permitted" with the reason, and a button "Back to <version>" instead of the form.
- When an earlier version retires at a specified time, its time includes the laboratory zone abbreviation in effect at that instant.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign and approve** | Version is a draft and you are an independent quality user | Quality, not author or editor | Verifies your PIN, approves and signs; shows "Method <version> approved and signed." and returns to the method record |
| **Cancel** | Form shown | Quality | Returns without signing |
| Enroll or change your signature PIN | Form shown | Signer | Opens the Signature PIN page |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Approval comment | `AuditEvent.reason` | Text, max 2000 | Yes | Help: "What you checked before approving." |
| Signing username | — | Text, max 150 | Yes | Must match your signed-in username. |
| Signature PIN | — | Password (digits) | Yes | Your signature PIN; never stored or logged, re-entered every time. |
| Expected revision | — | Hidden integer | Yes | Record revision shown when the page opened; signing fails if it changed. |

## Rules and hidden logic

- **Suitable resources**: approval freezes the version's lines in its approved content. Anyone who added or removed a line is an editor of the draft and cannot approve it.
- **Draft only**: "Only draft revisions can be approved." (shown on the page as "Not permitted", and by the server).
- **Independence**: "You authored this revision; another quality approver must sign." or "You edited this draft; another quality approver must sign." The server rechecks at signing.
- **Stale record**: "Record changed. Reload and review before signing." if the record revision differs from the one shown.
- **Content checks at approval**: "Link the controlled procedure and suitability evidence." (both references must be non-blank), for batch methods, "A method that runs in a QC batch needs at least one QC check.", and for a calculation, refusals that start with "Calculation:" and say what to fix. A version with no formula and no inputs has no calculation. Otherwise it needs a formula that parses, 1 to 12 inputs, a result unit and decimals, and the names the formula uses must be exactly the input codes ("The formula uses names that are not inputs: ..." and "These inputs are not used by the formula: ..."). A file import is refused with messages that start with "File import:": "The mapping reads fields the calculation does not have: ...", or for a version without a calculation "... map only the result column." and "Map the column that holds the result." A plate count is refused with messages that start with "Plate count:": its definition is invalid, or the version also has a calculation or a file import ("A version with a plate count has no calculation: ... Clear the calculation or the plate count.").
- **Evidence record**: a version that relies on one is refused with a message starting "Suitability evidence:", followed by "MEV-n is evidence for another method.", "MEV-n was withdrawn.", "MEV-n is not approved yet.", "MEV-n concludes that the method is not suitable." or "the kind does not match the record.". The record is locked while signing, so a withdrawal signed at the same time waits for it. The approved content then carries the record's identifier, kind, conclusion and content hash.
- **Retires overlapped versions**: approving does not refuse an overlap. Each approved version of the same method whose remaining period overlaps this one stops applying when this version takes over: at the later of this version's start and the moment of your signature, so never retroactively. A version that had not started yet never applies. Its approved content and signature are kept; only the moment it stops applying and the version that replaced it are recorded, and its effective period then shows "Superseded by version N from <time>" or "by version N before it took effect". A version already retired is only ever retired earlier. Nothing is retired when this version's own end has already passed. Lots keep the method versions frozen when their requirements were assigned; quality decides for each lot in testing whether to replace them (Replace lot requirements). Approvals are serialised by a database lock so two approvals cannot race.
- **No retiring a later version**: "Version N is already approved for these dates, and a version cannot retire a later one. Withdraw this draft and create a new version." when an approved version numbered after this draft overlaps it. The page shows it before you sign; the server refuses the signature.
- **Preview and signing**: what the page lists is worked out when it opens. Signing works it out again at the moment of the signature, so the time shown for a version whose start has passed is the page's opening time, not the final one.
- **Signature and audit**: signature meaning is "approved". Each retired version gets audit event `revision.superseded` (before and after: superseded from, superseded by) with the reason "Superseded by the approval of <version>." followed by your comment, in the same transaction. The version becomes Approved, its content snapshot and SHA-256 hash are stored, the record revision increases by 1 and the signature binds to the new revision. Audit event `signed.approved` with your comment is written in the same transaction. Approved versions, including the suitable resources, resource options, calculation, inputs, file import and plate count, are immutable at the database level.
- **PIN and session**: "Enroll a signature PIN first." without a PIN; "Signature PIN was not accepted." for a wrong PIN (5 consecutive failures lock the PIN for 15 minutes: "Signature PIN is temporarily locked."); "Enter your own signing username and PIN." for a different username; "Session expired. Sign in again before signing." and "Sign in again before signing." for session problems. Failed PIN attempts and identity mismatches are audited even though the approval is refused.
- **Failed submission** returns status 422 with the form and an error summary; entries other than the PIN are kept.

## Related pages

- The method record.
- [Signature PIN](/signature-pin/)
- [Audit trail](/audit/)
