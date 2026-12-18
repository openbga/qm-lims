---
title: Protocol record
urls: stability:protocol_detail
views: stability.views.protocol_detail
templates: ops/record.html
models: stability.Protocol, catalog.Specification, stability.ProtocolCondition, stability.ProtocolTimepoint, core.ElectronicSignature, catalog.Material, stability.ProductionFacts, stability.NoProduction, stability.Study, quality.Lot, stability.StabilityReport, stability.SummarySchedule
reviewed: 2026-12-16
summary: Read a stability protocol, add conditions and timepoints to your draft, or open a study. An ongoing programme shows yearly counts, lots to place and studies by packaging type.
---

## Common tasks
### Build a draft protocol
1. Select [[Add condition]] for each approved storage condition. It shows only to the draft's author.
2. Select [[Add timepoint]] for each pull time point and its tests. It shows once the draft has a condition.
### Approve the protocol
1. Select [[Approve]]. It shows to a quality user who is not the author, once the draft has a timepoint.
2. Sign with your PIN on that page. Earlier approved versions of the code become Superseded.
### Start a study or summarize the studies
1. On an approved protocol, select [[Start study]]. The study form opens with this protocol chosen.
2. To report every study of the protocol with a conclusion, select [[Write summary]] under More. Another quality person signs it.
3. To set how often a summary is due, select [[Summary review]] under More. [[Summary review]] in the details shows when the next is due.
### Review the yearly programme
1. Check [[Yearly enrolment]]. Open a year and packaging type to see its candidates and any shortfall.
2. Check [[Lots to place]] for missing facts or a change of material.
3. Compare [[Studies by year]] with [[Additional studies]]. A late start is marked under its actual time zero.
### Withdraw a draft that will not be approved
1. Select [[Withdraw draft]]. It shows to the draft's author and to quality users.
2. Give the reason on that page. The next version of the code can then be drafted.
## Good to know
- [[Criteria incomplete]] means the specification cannot state a test, or mass variation lacks its assay. A draft cannot be approved, nor an approved protocol's pulls get tests, until fixed.
- The criteria shown are read from the specification now. Each pull's tests freeze the version in force when assigned, so a later version applies only to later pulls.
- An approved protocol is frozen. To change it, draft a new version of the code.
- Only the author can add conditions or timepoints to a draft. Other analysts and quality users cannot.
- A summary and its review interval cover every version of the protocol code, not only this one.

## Purpose

One protocol version (code and version number) with its header facts, storage conditions and timepoints, and the actions that move it forward.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Action buttons are shown only to roles that can use them; the server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Header**: breadcrumbs, title, identifier and status label, action buttons. The status is the filled label; the identifier is a code; a muted line under it gives "Record revision". One primary button, the next step for you; further buttons are secondary or under **More**.
- **Details**: Product, Protocol document (a link when a URL is set, otherwise the reference text), Test profile revision, Acceptance criteria (the specification, as "<code> · <title> (<material>, <stage>, scope <scope>)" and a link to it, or "Not in the system: pulls link a sample or external evidence"), Basis, Author, Approved (time), Content digest, Summary review (not for a draft: "No review interval set", or "Every N months" with "Next due" or "Overdue since" and the day), Revision.
- **Storage conditions**: condition, setpoint, temperature (°C), humidity (%).
- **Timepoints**: condition, timepoint, day, window (± days), tests (codes comma separated). Ordered by condition then day. Empty states: "No conditions yet. Add the approved storage conditions." and "No timepoints yet."
- **Acceptance criteria in force** (only when the protocol names a specification): Test, Name, Acceptance criterion, Method (code and revision) for each test code of its timepoints, as the specification's approved version in force states them now; a test it cannot state shows a warning in place of the criterion. Empty: "Add timepoints to see the acceptance criterion of each test." A note names the specification version and says each pull's tests freeze the version in force when they are assigned, so a later version applies to later pulls.
- **Notice** "Criteria incomplete" (warning), when the specification cannot state a test, for a Draft or Approved protocol: it lists the reasons (among them, for a time point that tests a line judged by mass variation without its assay line: "<code> is judged by mass variation with the assay result of <assay>, which the protocol does not test at <time point>.") and adds "The protocol cannot be approved until this is resolved in the specification." (Draft) or "Tests cannot be assigned to its pulls until this is resolved in the specification." (Approved). Not shown for a Superseded protocol.
- **Summaries** (not for a draft): the protocol summaries of every version of the code: Report (SR-n link with its kind), State, Written by and Written, newest first. Empty: "No summary of this protocol's studies yet."
- Approved and superseded programmes also show **Yearly enrolment**, **Lots to place**, **Studies by year** and **Additional studies** for the same code and material.
- **Signatures**: signer, meaning, server time, record and bound revision, content hash prefix; a short "No signatures yet." line when there are none.
- **History**: audit events in order with changes, reasons and actors; "No history recorded."
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Approve** | Draft with at least one timepoint, you have the Quality role, you are not the author, and the specification states every test of its time points (otherwise the Criteria incomplete notice says why) | Quality | Opens the signing page |
| **Add condition** / **Add timepoint** | Draft; you are the author and an Analyst or Quality user (timepoint also needs at least one condition) | Analyst, Quality (author only) | Opens the add form |
| **Withdraw draft** | Draft; you are its author (Analyst or Quality) or a Quality user | Analyst, Quality | Opens the withdrawal form |
| Year and packaging | A yearly rule applies | Any reader | Opens its line and candidate lots |
| Lot, study or study protocol | A record is listed | Any reader | Opens that record |
| Record production facts or Correct production facts | An eligible lot lacks matching facts | Quality | Opens the production form |
| **Start study** | State Approved (not Draft, Superseded or Withdrawn) | Analyst, Quality | Opens the new study form with this protocol preselected |
| **Write summary** (More) | Not a draft, and a version of the code was approved; you are Quality | Quality | Opens the new report form for a summary of every study of the code |
| **Summary review** (More) | Not a draft, and a version of the code was approved; you are Quality | Quality | Opens the summary review interval form |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Ongoing stability material and Yearly batches by primary packaging | `Protocol.material`, `Protocol.annual_batches` | Material, types and distinct lot counts | When configured | Frozen with the approved version |
| Year and packaging, Rule, Lots, Status and Details | Derived from the approved versions and production facts | Local year and counts | When applicable | Governing version, distinct lots against the requirement and any exclusions |
| Lot, Manufacture, Packaging, Time zero, Study protocol and Enrolment | `Study.lot`, `Study.packaging`, `Study.start_date`, `Study.state`, `Study.protocol`, `Study.additional_reason`, `ProductionFacts.year` | Records, dates and text | When applicable | Which lots and studies count and why. Separate tables keep additional work apart |
| Product, Protocol document, Test profile revision, Acceptance criteria, Basis | `Protocol.product`, `.document_ref`, `.document_url`, `.test_profile_ref`, `.specification`, `.basis` | Text; document link | — | Header; the header is frozen after creation |
| Title / State | `Protocol.title`, `.state` | Text; Draft, Approved, Superseded or Withdrawn | — | Page title and status label |
| Storage conditions | `ProtocolCondition.*` | Label, setpoint, temperature (°C), humidity (%) | — | Blank when not set |
| Timepoints | `ProtocolTimepoint.*` | Day (interval from time zero), window (± days), test codes | — | Pulls are scheduled from these |
| Author / Approved | `Protocol.author`, `.approved_at` | User, time | — | Authorship and approval time |
| Content digest | `Protocol.content_digest` | First 12 hex characters | — | Fingerprint of any yearly rule and all conditions and timepoints, bound by the approval signature |
| Summary review | `SummarySchedule.interval_months` | Months; next due day | — | The interval in force for the code and when the next summary is due |
| Revision | `Protocol.revision` | Integer | — | Rises with every addition and the approval |

## Rules and hidden logic

- In yearly enrolment, dates of manufacture and study starts use the laboratory’s date format. A year alone gives no exact day of manufacture.
- Counts combine all approved and superseded versions of this code naming the material. Each lot counts once in each packaging type supported by its latest manufacture record. Corrections can change a count. The receipt date never places a lot in a year.
- The current version governs this year. Earlier years use the version in force on their final local day. The demonstration labels its synthetic prior year separately. The first actual approval sets the earliest ordinary year. A material change never transfers a study to a new material.
- A short line with eligible lots is Due for this year and Overdue for a prior year. No eligible lots recorded differs from No production confirmed. Only quality can confirm none for a specific line.
- Late starts can count in the manufacture year. A start before the recorded manufacture date or year appears with an explanation and cannot count. A subsequent study of the same lot and packaging, an unsupported packaging type and an additional study each have an explanation. Studies without a matching yearly line remain visible here.
- Once approved the content is frozen in the database; change it by creating a new version. Superseded versions stay readable.
- The criteria shown are read live from the specification and are not stored on the protocol; they can change when the specification gets a new approved version. Tests freeze them when assigned to a pull.
- Add buttons are visible to the draft's author only, but the server also refuses anyone else.
- **Summary due**: the day reviews started while no summary of the code is signed; afterwards the latest signed summary's signing day plus the interval, never before the day reviews started. Reminders lists it when due.
- Signatures lists the approval signature; History lists `protocol.created`, additions and approval events.

## Related pages

- [Stability protocols](/stability/protocols/)
- [Stability studies](/stability/studies/)
- Add storage condition, Add timepoint, Approve protocol and Withdraw draft protocol (opened from the actions above)
- New stability report, Summary review interval, Stability report (from the Summaries section)
