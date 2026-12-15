---
title: Approve check version
urls: laboratory:check_plan_approve
views: laboratory.check_views.check_plan_approve
templates: ops/sign.html
models: laboratory.Equipment, laboratory.InstrumentCheckPlan, core.ElectronicSignature
reviewed: 2026-12-15
summary: Review and sign a new set of instrument check points, the interval and the rule for missing checks. You need the quality role and another person must have drafted the version.
---

## Common tasks

### Review the proposed check

1. Confirm the instrument and version. Check [[Drafted by]] and [[Interval]].
2. Read [[Missing check blocks use]] and check each reference, expected value, tolerance and unit.

### Put the version into effect

1. Give the [[Reason for signing]] and enter your [[Signing username]] and [[Signature PIN]].
2. Select [[Sign and approve]]. The equipment record opens.

## Good to know

- You cannot approve your own version, even if you hold several roles.
- The first check under the new version is due on approval. An earlier version's pass does not count.
- A replacement keeps the earlier version and its signatures.

## Purpose

Independently approve the newest draft check for an instrument.

## Who can use it

Signed-in quality staff only. Other roles receive 403. The author and anyone opening an older or already approved version see the reason for refusal instead of PIN entry.

## Layout

The signature card shows the asset, version, record revision, draft author, interval, missing-check rule, all points in order, signer and meaning. A refusal shows **Back to record**.

## Actions

- **Sign and approve** approves the version immediately, shows "Instrument check approved." and returns to the equipment record.
- **Enroll or change your signature PIN** opens PIN management.
- **Cancel** or **Back to record** returns without approval.

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Drafted by / Interval | `created_by`, `interval_days` | Person and calendar days | — | Author and schedule |
| Missing check blocks use | `blocks_use` | Yes or No | — | Whether the instrument needs a current pass before use |
| Point | `points` | Text and decimals | — | Reference, expected value, tolerance and unit |
| Reason for signing | `AuditEvent.reason` | Text, up to 2000 characters | Yes | Why you approve |
| Signing username | — | Text | Yes | Your own account |
| Signature PIN | — | Masked digits | Yes | Enter again for each signature |
| Expected revision (hidden) | `revision` | Integer | Yes | Revision you reviewed |

## Rules and hidden logic

- The newest draft, revision and author are checked again before signing. If the version changed, reload and review it again.
- The approval time, revision increase, signature with meaning **approved** and `signed.approved` audit event are saved together. The signature covers every point and both use settings.
- A failed PIN is counted and audited even when approval fails. Five failures lock the PIN for 15 minutes.

## Related pages

- Equipment record, New check version and Record check
- [Equipment](/laboratory/equipment/)
