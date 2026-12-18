---
title: Log sample
urls: cleaning:sample_new
views: cleaning.views.sample_new
templates: ops/form.html
models: cleaning.Sample, cleaning.Location, analytical.AnalyticalTest, core.AuditEvent
reviewed: 2026-12-16
summary: Log the swab or rinse sample taken at one location of a verification. Its tests are assigned at once, one per residue. Analysts only.
---

## Common tasks

### Log a sample

1. Choose the [[Location]], when it was [[Taken]] and who it was [[Taken by]].
2. Select [[Log sample]]. Its tests are listed on the verification.

### Leave without saving

1. Select [[Cancel]]. Nothing changes.

## Good to know

- One sample per location; a sampled location is no longer offered.
- A sample is taken after the cleaning ended and not in the future.
- The tests use the method versions checked when the verification started, even if a method was revised since.

## Purpose

Logs one cleaning sample and assigns its tests.

## Who can use it

- Sign-in required. **analyst** role only; others receive 403.
- A concluded verification sends you back.

## Layout

- **Header**: title "Log sample · CV-N" and an introduction.
- **Form**: the fields below. Buttons **Cancel** and **Log sample**.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Log sample** | Open | Analyst | Logs it; message "REFERENCE logged; its tests are assigned for testing." |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Location | `Sample.location` | Location not yet sampled | Yes | Where it was taken |
| Taken | `Sample.taken_at` | Date and time, site time zone | Yes | "A sample is taken after the cleaning ended." |
| Taken by | `Sample.taken_by` | Active analyst | Yes | Defaults to you |
| Note | `Sample.note` | Text | No | Anything a reviewer needs |
| Expected revision (hidden) | `Verification.revision` | Integer | Yes | Revision shown when the page opened; a different current revision gives "Record changed. Reload before saving." |

## Rules and hidden logic

- **Reference**: the verification's identifier and the location code, printed on its label.
- **Audit**: cleaning_sample.logged and test.assigned per residue.

## Related pages

- Cleaning verification
