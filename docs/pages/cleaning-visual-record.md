---
title: Record visual inspection
urls: cleaning:visual_record
views: cleaning.views.visual_record
templates: ops/form.html
models: cleaning.Verification, core.AuditEvent
reviewed: 2026-12-16
summary: Record once whether the visual inspection after cleaning passed. A failed one names its investigation in the site's quality system. Analysts only.
---

## Common tasks

### Record a passed inspection

1. Choose Passed in [[Visual inspection]], enter the [[Reason]] and select [[Record visual inspection]].

### Record a failed inspection

1. Choose Failed, describe [[What was seen]] and enter the [[Investigation reference]].
2. Select [[Record visual inspection]].

## Good to know

- It is recorded once and never changed.
- A failed inspection means the verification cannot meet the plan.
- The investigation of a failed inspection is kept in the site's quality system; enter its reference.

## Purpose

Records the visual inspection of a verification.

## Who can use it

- Sign-in required. **analyst** role only; others receive 403.
- Already recorded or concluded: you return to the verification.

## Layout

- **Header**: title "Record visual inspection · CV-N" and an introduction quoting the plan's visual inspection.
- **Form**: the fields below.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record visual inspection** | Open, not recorded | Analyst | Records it; message "Visual inspection recorded." |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Visual inspection | `Verification.visual` | Passed or Failed | Yes | The result |
| What was seen | `Verification.visual_note` | Text | When failed | "Describe what was seen." |
| Investigation reference | `Verification.visual_reference` | Text, max 200 | When failed | Empty when passed |
| Expected revision (hidden) | `Verification.revision` | Integer | Yes | Revision shown when the page opened; a different current revision gives "Record changed. Reload before saving." |
| Reason | — (audit event reason) | Text, max 2000 | Yes | Why the change is made; stored in the audit event |

## Rules and hidden logic

- **Audit**: cleaning_verification.visual_recorded.
- **Database**: the inspection cannot change once recorded.

## Related pages

- Cleaning verification
