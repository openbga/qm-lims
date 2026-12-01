---
title: New monitoring point
urls: monitoring:point_new
views: monitoring.views.point_new
templates: catalog/form.html
models: monitoring.Point, core.AuditEvent
reviewed: 2026-12-01
summary: Create a monitoring point, a place where a room, surface, person, water or other utility is sampled. Quality only. Its code, kind and place are fixed; its limits are drafted and approved afterwards.
---

## Common tasks

### Create a point

1. Enter the [[Code]], the [[Name]] and the [[Area]], and choose the [[Kind]].
2. Describe where and how the point is sampled in [[Description]] if that helps whoever samples it.
3. Enter the [[Reason]] and select [[Create point]]. The point opens so you can draft its limits.

### Leave without creating

1. Select [[Cancel]]. Nothing is created.

## Good to know

- The code cannot be changed later, and two points cannot share a code, whatever the letter case.
- A new point has no limits. Samples can be logged there only after quality drafts a version and another quality person approves it.
- A point is never deleted. If it is no longer sampled, retire it from its page.
- The code allows letters, digits, dots, hyphens and underscores, starting with a letter or digit.

## Purpose

Creates a monitoring point.

## Who can use it

- Sign-in required. **quality** role only; others, including admin alone, receive 403.

## Layout

- **Header**: title "New monitoring point" and an introduction: "A point's code, kind and place are fixed once created. Its classification and its alert levels and action limits are stated in versions of its limits."
- **Form sections**: Point (Code, Name, Area, Kind, Description) and Change control (Reason). Buttons **Cancel** (to the list) and **Create point**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Create point** | Always | Quality | Creates the point; message "Point CODE created. Draft its limits next."; opens the point |
| **Cancel** | Always | Quality | Returns to the list |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Code | `Point.code` | Text, max 40 | Yes | The point's code, as on the laboratory's sampling plan and labels. Cannot be changed later |
| Name | `name` | Text, max 160 | Yes | What is sampled there, in a few words |
| Area | `area` | Text, max 120 | Yes | The room or area, or the water loop or gas system, the point belongs to |
| Kind | `kind` | Air, active sampling; Air, settle plate; Surface; Personnel; Airborne particles; Water; Compressed gas; Clean steam; Other | Yes | What kind of place it is |
| Description | `description` | Text | No | Where exactly the point is and how it is sampled, for whoever samples it |
| Reason | audit reason | Text, max 2000 | Yes | Stored in the audit event |

## Rules and hidden logic

- **Checks on saving**: the code uses letters, digits, dots, hyphens and underscores and starts with a letter or digit; "A point has this code." when another point has it (any letter case); name and area are not empty; "A reason is required."
- **Effect**: the point is created at revision 1, with you as creator, and the audit event `monitoring_point.created` records it with your reason. Nothing else is created: no limits, no sample.
- **Immutability**: apart from retirement, a point never changes, and the database refuses deleting it.

## Related pages

- [Monitoring points](/monitoring/)
- Monitoring point record (opens after saving)
