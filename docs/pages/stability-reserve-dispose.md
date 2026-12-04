---
title: Dispose of reserve sample
urls: stability:reserve_dispose
views: stability.storage_views.reserve_dispose
templates: ops/sign.html
models: stability.ReserveSample, stability.RetentionObligation, stability.Hold, core.ElectronicSignature
reviewed: 2026-12-04
summary: Sign that a reserve sample was disposed of, once every retention obligation that applies has run through and no hold on it or its lot is active. Quality users only.
---

## Common tasks
### Sign the disposal
1. Check the [[Lot]], [[Location]], [[Left]] and [[Retained on]] facts.
2. Enter [[How it was disposed of]], a [[Reference]] if any, and a [[Reason for signing]].
3. Enter your [[Signing username]] and [[Signature PIN]], then select [[Sign disposal]].
### Set up your signature PIN
1. Select [[Enroll or change your signature PIN]] if you have no PIN yet.
### Leave without signing
1. Select [[Cancel]]. Nothing is signed.
## Good to know
- The page records that the reserve was disposed of. It does not destroy anything; do that first, under your own procedure.
- If a retention obligation is still running, has no anchor date, or a hold is active, the page shows the reasons and no PIN field.
- The obligations and holds as they stand are frozen with your signature. A disposed reserve takes no new custody, examination, obligation or hold.
- If the reserve changed after this page opened, reload it and sign again.

## Purpose

Quality's signed record that a reserve sample was disposed of, with meaning **disposed**, after the retention obligations and holds have cleared.

## Who can use it

- Sign-in required. Role: Quality; others receive 403. An unknown reserve returns 404.
- A user who may not sign sees a red "Not permitted" notice with the reason and **Back to record**, with no PIN field (403): "Reserve sample <id> was disposed of; nothing more is recorded on it." "This reserve sample cannot be disposed of yet: " followed by every blocking reason, or the independence refusal below.
- An account holding only the Admin role is refused (403). Admin plus Quality has exactly Quality's authority.

## Layout

- Title "Dispose of". A signing dialog (a plain card without JavaScript, medium): the identifier and revision, the meaning, the facts, the signer, the link **Enroll or change your signature PIN**, the form, **Cancel** and the sign button. Opening the page never signs.
- Meaning text: "You sign that this reserve sample was disposed of. Every retention obligation that applies to it has run through and no hold on it or on its lot is active; they are frozen with your signature."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign disposal** | Not denied | Quality | Signs with meaning **disposed**; returns to the reserve record with "Disposal signed." |
| **Cancel** / Escape | Always | Any | Returns to the record; nothing is signed |
| **Back to record** | Denied | Any | Returns to the record |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Lot / Location / Left / Retained on | — | Display | — | The reserve being disposed of; Left is what remains after withdrawals |
| How it was disposed of | `ReserveSample.disposal_method` | Text, max 200 | Yes | For example: destroyed by incineration under the laboratory's procedure |
| Reference | `ReserveSample.disposal_reference` | Text, max 200 | No | The destruction record or quality-system reference, if any |
| Reason for signing | `AuditEvent.reason` | Text, max 2000 | Yes | Recorded with the signature |
| Signing username | — | Text | Yes | Must equal your own username |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `ReserveSample.revision` | Integer | Yes | Revision shown when the page opened |

## Rules and hidden logic

- **Preconditions**, checked again under locks on the lot and the reserve: the reserve is retained; there is at least one retention obligation, from the reserve or its lot; every such obligation has an anchor date and is past its retain-through date; no active hold on the reserve or on its lot. Otherwise "The reserve sample cannot be disposed of yet: ..." with each reason (for example "No retention obligation is recorded; applicability is unresolved.").
- **Stale page**: if the reserve changed after the page opened (a move, withdrawal or examination raises its revision): "The reserve sample changed after this page was opened. Reload it and sign again."
- **Identity, session and PIN**: type your own username and re-enter your PIN for every signature; a wrong username, wrong PIN, expired session or locked PIN is refused inline and nothing changes. Failed PIN attempts are counted and audited though the action is rejected.
- **Effect**: state becomes Disposed of, the disposal time, method and reference are set, and the obligations and holds as they stand (with the lot's, remaining quantity and place) are frozen with the signature. The revision rises by 1; audit event `signed.disposed` and an immutable signature are written together.
- **Independence**: whoever recorded or set the anchor of a retention obligation that applies to the reserve (its own or its lot's) cannot sign: "You recorded or anchored a retention obligation this disposal relies on. Another quality person signs the disposal." The page shows this before any PIN is asked. Not enforced by this page: a rule about who recorded the reserve or placed its holds.

## Related pages

- Reserve sample record (opened from here and returned to)
- [Reserve samples](/stability/reserves/)
- [Holds](/stability/holds/)
