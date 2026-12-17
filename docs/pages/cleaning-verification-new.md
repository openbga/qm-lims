---
title: Start verification
urls: cleaning:verification_new
views: cleaning.views.verification_new
templates: ops/form.html
models: cleaning.Verification, cleaning.Plan, cleaning.Version, core.AuditEvent
reviewed: 2026-12-16
summary: Record one cleaning of the plan's equipment and start its verification under the version in force. Analysts only.
---

## Common tasks

### Start a verification

1. Enter the [[Cleaning record]], [[Product removed]] and [[Batch removed]].
2. Enter when the cleaning ended and a [[Reason]].
3. Select [[Start verification]].

### Verify a cleaning again after a failure

1. Choose the failed verification in [[Cleaning again after]].

## Good to know

- The verification uses the plan version in force now, even if a later version is approved.
- Cleaning again can follow only a verification concluded as not meeting the plan, and only once.
- The cleaning cannot end in the future.

## Purpose

Starts a cleaning verification.

## Who can use it

- Sign-in required. **analyst** role only; others receive 403.
- A plan without a version in force sends you back with "CODE has no approved version in force."

## Layout

- **Header**: title "Start verification · CODE" and an introduction naming the equipment and version.
- **Form**: the fields below. Buttons **Cancel** and **Start verification**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Start verification** | Version in force | Analyst | Starts it; message "CV-N started."; opens it |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Cleaning record | `Verification.cleaning_reference` | Text, max 120 | Yes | Reference of the cleaning record in the site's systems |
| Product removed | `Verification.product` | Text, max 200 | Yes | Product the equipment was cleaned of |
| Batch removed | `Verification.batch` | Text, max 120 | Yes | Batch made before cleaning |
| Cleaning ended | `Verification.cleaned_at` | Date and time, site time zone | Yes | "The cleaning cannot end in the future." |
| Cleaning again after | `Verification.follows` | Verification | No | Only failed verifications of this plan not yet followed |
| Reason | — (audit event reason) | Text, max 2000 | Yes | Why the change is made; stored in the audit event |

## Rules and hidden logic

- **Audit**: cleaning_verification.started.
- **Refusals**: "CV-N is not concluded as not meeting the plan."; "CV-N is already followed by another verification."; a residue whose method version is no longer in force: "CODE: method M version N is not in force. Approve a plan version that names the version in force."
- **Method versions**: checked when the verification starts; a method revised in the catalog later does not stop the samples of a verification already open.

## Related pages

- Cleaning plan
- Cleaning verification
