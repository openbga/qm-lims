---
title: Monitoring limits record
urls: monitoring:limits_detail
views: monitoring.views.limits_detail
templates: ops/record.html
models: monitoring.Limits, monitoring.LimitLine, monitoring.Point, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: One version of a monitoring point's alert levels, action limits and trend rules: its parameters, basis, signature and history. Quality changes a draft and another quality person approves it.
---

## Common tasks

### Review a draft before approving it

1. Check the [[Basis of the limits]] and each parameter's [[Alert level]] and [[Action limit]].
2. Select [[Approve limits]] and sign with your PIN on the page that opens.

### Build the draft

1. Select [[Add parameter]] for each parameter measured at the point.
2. Select [[Remove]] in a row to take a parameter out. Select [[Change draft]] to edit the classification or the basis.
3. Select [[Set trend rules]] to choose the patterns of results that raise a trend alert.

### See what judged a sample

1. Read the state: In force, Superseded (a later version applies from the time shown) or Draft.
2. Open the point from [[Point]] to see its samples.

## Good to know

- A draft starts with the parameters and trend rules of the version in force. Edit the parameters by removing and adding, and the rules with Set trend rules.
- You cannot approve a draft you drafted or changed, or one where you added or removed a parameter or set the trend rules. The page shows the reason in place of the approve button.
- An approved version never changes. To change limits, draft a new version; approving it ends this one.
- A value on an alert level or action limit is within it. Only a reading beyond it is an excursion.

## Purpose

Shows one version of a point's limits with everything that defines it and leads to changing or approving a draft.

## Who can use it

- Sign-in required. Viewing: analyst, reviewer, quality, admin or auditor; others receive 403.
- **Add parameter**, **Change draft**, **Set trend rules**, **Approve limits** and the **Remove** links show to the quality role only, while the version is a draft. Approving also needs independence (see rules).

## Layout

- **Header**: "Limits vN · CODE", the state (Draft, In force, Superseded), the identifier "CODE vN", "Revision N" and the action buttons.
- **Notice**: a draft that cannot be approved yet shows "Draft" with what is missing; a superseded version shows "Superseded" ("A later version judges samples taken from <time>.").
- **Details**: Point (link, with the name beneath), Classification, Basis of the limits, Drafted by, Drafted, and Approved and Superseded when they exist.
- **Parameters**: Parameter (name, with the code beneath), Applies to samples, Unit, Result type, Limits are, Alert level, Action limit, and Remove (quality, drafts only). A note reads: "A reading beyond the alert level or the action limit is an excursion. A value on a level or limit is within it." Empty: "No parameter yet: add each parameter measured at this point."
- **Trend rules**: Rule (each rule chosen in words, such as "3 excursions or more within 30 days"), with a note on how rules are judged (each parameter and occupancy separately, in the order the samples were taken). Empty: "No trend rule: each reading is judged only against its alert level and action limit."
- **Signatures** and **History**: the approval signature and the audit events of the version.
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Approve limits** | Draft, you did not draft or change it, ready to approve | Quality | Opens the signed approval page; it is the primary button |
| The reason "You drafted or changed this version; another quality person approves it." or what is missing | Draft, quality, approval refused | Quality | Shown in place of the approve button |
| **Add parameter** | Draft | Quality | Opens the Add parameter form |
| **Change draft** | Draft | Quality | Opens the Change draft form |
| **Set trend rules** | Draft | Quality | Opens the Set trend rules form |
| **Remove** (in a row) | Draft | Quality | Opens the Remove parameter form |
| Point link | Always | Any viewer | Opens the point |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Point | `Limits.point` | Code with name | — | The point the version belongs to |
| Classification | `classification` | Text | — | Grade, class or zone as the laboratory's procedure names it |
| Basis of the limits | `rationale` | Text | — | Where the levels and limits come from |
| Drafted by, Drafted | `drafted_by`, `drafted_at` | Person, date and time | — | Who drafted it and when |
| Approved, Superseded | `approved_at`, `superseded_at` | Date and time | — | Shown when set |
| Revision | `revision` | Integer | — | Rises with each change to the draft |
| Parameter | `LimitLine.name`, `code` | Text | — | What is measured |
| Applies to samples | `LimitLine.occupancy` | Taken at any time, At rest, In operation | — | Which samples the line judges |
| Unit | `LimitLine.unit` | Unit | — | Unit of the readings |
| Result type | `LimitLine.result_type` | Count, Numeric | — | Whole-number count or measured value |
| Limits are | `LimitLine.direction` | Not more than, Not less than | — | Which side of a level is an excursion |
| Alert level, Action limit | `LimitLine.alert`, `action` | Decimal in the unit | — | Early warning (optional) and the limit that calls for investigation |
| Rule | `Limits.trend_rules`, `row_count`, `frequent_count`, `frequent_days`, `action_count`, `action_days`, `drift_count` | Words | — | A trend rule of the version with its numbers |

## Rules and hidden logic

- **State shown**: Draft; In force (approved, not superseded); Superseded (a later version was approved).
- **Ready to approve**: the draft has at least one parameter, and every parameter passes its checks (see Add parameter). Otherwise the notice says "Add at least one parameter." or names the problems by parameter code.
- **Who cannot approve**: whoever drafted the version, changed it, set its trend rules, or added or removed a parameter, read from the audit trail. A retired point's draft cannot be approved ("CODE is retired: its draft is not approved.").
- **Trend rules**: a new draft keeps those of the version its parameters come from. A reading is judged by the rules of its own sample's version.
- **Immutability**: once approved the parameters, basis, trend rules and frozen content never change; only the superseded time is set when a later version is approved. The database refuses deleting a version or its parameters once approved.

## Related pages

- Monitoring point record
- Change draft, Set trend rules, Add parameter, Approve limits
- [Monitoring points](/monitoring/)
