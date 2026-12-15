---
title: Pull record
urls: stability:pull_detail
views: stability.views.pull_detail
templates: ops/record.html
models: stability.Pull, stability.StorageExcursion, analytical.AnalyticalTest, analytical.SampleUse, core.ElectronicSignature
reviewed: 2026-12-14
summary: One stability pull: its due date and window, collection details, its tests or linked evidence, what its tests used, and acceptance. Analysts record and test it; a reviewer accepts it.
---

## Common tasks
### Record the pull
1. Select [[Record pull]]. It shows to analysts while the pull is scheduled and the study is active.
### Test the pull in the system
1. Select [[Assign tests]] once the pull is recorded. It shows to analysts when the protocol names a specification.
2. Open each test from the [[Tests]] section to record, review and sign it, and to record the quantity it used, on its own page.
### Link a sample or external evidence instead
1. Select [[Link evidence]]. It shows to analysts once the pull is recorded, while it has no tests.
### Accept the pull
1. Select [[Accept pull]] once testing is complete. It shows to reviewers who did not take, document or test the pull.
2. Sign with your PIN on that page.
### Record a missed pull
1. Select [[Mark missed]]. Analysts and quality users see it once the window has closed, or for a taken pull that cannot be tested.
## Good to know
- A pull is tested in the system or linked to other evidence, never both.
- A stability result does not change the lot's record. [[Out-of-trend alerts]] names results that broke a trend rule; a later [[Criteria not met]] replaces it.
- You cannot accept a pull you took, linked evidence for, produced test data for or recorded an isolate or its identification for, even when you hold several roles.
- [[Accept pull]] stays hidden until testing is complete, and while an excursion awaiting review affected the pull; the header then says why.
- Accepted and Missed are final. A missed pull stays on the study and is not rescheduled.

## Purpose

One scheduled pull: timing, collection details, its own tests, a linked sample or external evidence, and acceptance.

## Who can use it

- Sign-in required. Analyst, Reviewer, Quality, Admin and Auditor roles can open it; users without one of these roles receive 403.
- Action buttons are shown only to roles that can use them; the server checks again.
- Admin is read-only here: an account holding only the Admin role can read this page but sees no action buttons, and the server refuses every action (403). Admin plus a laboratory role keeps that role's actions; independence rules (no self-review) apply to everyone.

## Layout

- **Header**: breadcrumbs (Studies, the study, the pull), title (condition and timepoint label), identifier (study ID and pull number) and status label, action buttons. The primary button is the first that applies: Record pull, Assign tests while the pull has no tests, otherwise Accept pull; so a person who is both analyst and reviewer is offered Accept pull once the tests are done. The status is the filled label; the identifier is a code; a muted line under it gives "Record revision". One primary button, the next step for you; further buttons are secondary or under **More**.
- **Details**: the facts below, Due and Window first; facts of steps not reached yet (pulled on, pulled by, quantity, accepted, outcome…) are left out until they are recorded; while a scheduled pull is overdue or due now, Due shows its status label (Overdue red, Due now amber) with the date under it.
- **Notice** (only when an investigation confirmed a result outside the acceptance criteria of a test of this pull): "Criteria not met" with the text that the record of the study's lot is not changed by a stability result and that any hold or other action on that lot or other lots is for quality to decide.
- **Tests**, in three forms. (1) When the pull has tests of its own: one row for each test of its time point, including reruns and retests, with columns Test (label, name and code; links to the test), Result and status ("Not completed" for a test quality signed as not completed; it is repeated by a linked test of the kind "Repeat of a test not completed" or left to its investigation), Acceptance criterion (the one frozen on that test) and Kind; a time-point test without a test shows "No test assigned". Above the table a note says "The pull cannot be accepted yet: …" with each blocker, "Every test is reviewed: the pull meets the acceptance criteria. A reviewer can accept it." (or "does not meet"), or after acceptance "Accepted: <outcome>." (2) When the pull is Pulled with no sample or tests and tests cannot be assigned: a status giving the reason, with the note "This pull is not tested in the system." (3) When it is Pulled with nothing linked and nothing prevents assigning: "No tests assigned yet. An analyst assigns the tests of this time point to test the pull in the system, or links a sample or external evidence instead."
- **Notice** "Out-of-trend alerts" (amber), on a pull tested in the system when results of this pull have open alerts: it lists each as test, test code at time point (result and unit) on the chart, and says quality evaluates them and that a stability result changes no lot's record. "Criteria not met" replaces it when it applies.
- **Testing evidence** (only when the pull is Pulled and has a linked sample): each current blocker, or "Required tests reviewed and conforming", with a note that acceptance needs every required test reviewed, conforming and free of open investigations.
- **Used by tests** (a pull with tests of its own, after the Tests and Isolates sections): columns Test (T-n link with the code under it), Quantity, Used (time and who recorded it), Status (Used, or Withdrawn for a use recorded in error) and Note; empty state "No test recorded a quantity used of this pull." The note gives "Left after tests: <quantity>." or, for a pull recorded in a unit that is not counted, "Recorded as <quantity>: not a unit counted here, so nothing is deducted."
- **Isolates** (only when a test of the pull is a count in CFU or a presence or absence test, or an isolate was picked): columns Isolate (LI-n link), Test, Colony, Organism, State, with the note "Microorganisms picked from the counts in CFU and the presence or absence tests. The pull is accepted only once every isolate has a reviewed identification." (the second sentence only while the pull is Pulled)
- **Storage excursions** (only when an excursion that is not withdrawn affected the pull; see [[Storage excursions]]): Excursion (EXC-n, linking to the record, with what went outside under it), Location, Began, Status. While the pull is Pulled the note says "Acceptance waits for the review of an excursion awaiting it."
- **Signatures**: signer, meaning, server time, record and bound revision, content hash prefix; a short "No signatures yet." line when there are none.
- **History**: audit events in order with changes, reasons and actors; "No history recorded."
- Signature, history and **Viewed** times use the laboratory time zone. Outside UTC, the offset at each instant distinguishes repeated local times.

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record pull** | Scheduled and study active | Analyst | Opens the form |
| **Mark missed** | Study active and either Scheduled with its window closed, or Pulled with nothing of its testing in progress (no test awaiting review, no open test holding results or raw data, no open investigation, no isolate awaiting identification or its review), not ready for acceptance and with no failing result | Analyst, Quality | Opens the reason form |
| **Assign tests** | An Analyst, the pull is Pulled and its study Active, the protocol names a specification, no sample or external evidence is linked, the specification can state every test of the time point (primary button while the pull has no tests; shown again while a test of the time point is still missing) | Analyst | Opens the Assign pull tests page |
| **Link evidence** | Pulled, and the pull has no tests | Analyst | Opens the evidence form; a pull with tests never shows it |
| "EXC-n at <code> awaits review: the pull was stored in its chamber." (muted note, one per excursion, joined) | Pulled, the other conditions for Accept pull hold, and an excursion awaiting review affected the pull | Reviewer | Replaces the button; the pull cannot be accepted until the excursion is concluded or withdrawn |
| **Accept pull** | Pulled; for a pull tested in the system, only once every test has a reviewed result and no investigation is open; you are a Reviewer and are not the puller, anyone who ever linked its evidence, (for a linked sample) the sample's creator or a data or investigation author of its tests, or a data, investigation or isolate author of the pull's own tests | Reviewer | Opens the signing page |

For a pull tested in the system the button is hidden while testing is incomplete; the Tests section says what is still open, and opening the signing page directly states why it cannot be signed. The server checks each again (study active, state, role, independence).

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Study | `Pull.study` | Link | — | Parent study |
| Due / Window / Required tests | `Pull.due_date`, `ProtocolTimepoint.window_days`, `.test_codes` | Dates, codes | — | Schedule; window is due date minus/plus window days |
| Pulled on / Pulled by / Quantity / Held at / Chamber | `Pull.pulled_on`, `.pulled_by`, `.quantity` with `.quantity_unit`, `.storage_location`, `.chamber` | Date, user, decimal with unit, text, equipment | — | Collection; blank until recorded |
| Left after tests | `Pull.quantity` less `SampleUse.quantity` of the pull's tests | Decimal with unit | — | Shown for a pull with tests whose unit is counted (µg, mg, g, kg, µL, mL, L or units, however typed, such as mcg or ml): the quantity pulled less what its tests used, uses withdrawn as recorded in error not counted |
| Sample | `Pull.sample` | Sample reference | — | Linked testing-spine sample |
| External sample / External evidence | `Pull.external_sample_ref`, `.evidence_ref`, `.evidence_url` | Text, link | — | External stability system; shown as a link when a URL is given |
| Deviation / Missed reason | `Pull.deviation_reason`, `.missed_reason` | Text | — | Exceptions |
| Accepted | `Pull.accepted_at` | Time | — | Signature time of acceptance |
| Outcome | `Pull.outcome` | "Meets the acceptance criteria", "Does not meet the acceptance criteria" or blank | — | Set with the acceptance of a pull tested in the system; blank for a pull accepted on a linked sample or external evidence |
| Revision | `Pull.revision` | Integer | — | Raised by each change |

## Rules and hidden logic

- A lot-size inspection scheme needs a signed decision for a whole received lot. It cannot judge a stability pull. Choose a specification that states the time point's tests independently of lot size.

- The due date, window and day pulled use the laboratory’s date format. When recording or accepting a pull, you see dates as YYYY-MM-DD.
- Results stay in the testing module; this page only reports them and whether acceptance would be blocked. Blockers come from the pull's own tests or, for a linked sample, that sample's tests and investigations. A pull is tested in the system or linked to other evidence, never both.
- A pull's tests belong to the pull and name no lot: assigning, recording and reviewing them does not change the study's lot.
- A test code counts as conforming when a reviewed conforming result stands (an investigation of it, if any, was invalidated) and as failing when an investigation confirmed an out-of-specification result. The outcome is set only when every test of the time point is decided and nothing blocks; one failing test makes the pull "does not meet".
- History shortens a long structured value (such as the results frozen with an acceptance) to "structured record with N entries, kept in full in the audit trail".
- **Out-of-trend alerts**: worked out from the record each time the page opens, from the trend charts that follow this study (results that conform to their specification, broke a rule of the approved rules in force when their review was signed, and are covered by no evaluation).
- **State**: Scheduled (Upcoming, Due now or Overdue by window; the status label of a pulled pull reads "Awaiting acceptance") -> Pulled -> Accepted, Scheduled -> Missed, or Pulled -> Missed when its material cannot be tested. Accepted and Missed are final.
- **Independence**: the Reviewer who accepts must not be the user who recorded the pull, anyone who ever linked its evidence (from the audit history, so re-linking does not clear an earlier recorder), for a linked sample its creator or a data or investigation author of its tests, or a data, investigation or isolate author of the pull's own tests (including their investigations, and whoever recorded an isolate picked from them or an identification of one).
- **Quantity used**: each test of the pull records on its own page the quantity of the material pulled it used. Together they never take more than is left where the pull's unit is counted; a pull in another unit (tablets, for example) takes any unit and nothing is deducted. Each use and withdrawal raises the pull's revision, and whoever records or withdraws one does not accept the pull. A quantity recorded without results does not stop Mark missed.
- **Isolates**: analysts record isolates and their identifications from the tests of the pull, and reviewers review them, only while the pull is pulled in an active study; each change raises the pull's revision. Accepted, missed and closed-study pulls take none.
- **Audit**: events `pull.recorded`, `pull.evidence_linked`, `pull.missed` and the signed acceptance appear in History and Signatures. Assigning tests records `test.assigned` on each test (see the test's History), not on the pull; long structured values, such as the results frozen with the acceptance, are named in History rather than printed, and the audit trail keeps them in full.

## Related pages

- Storage excursion record (from the Storage excursions section)
- Study record
- Assign pull tests, Record pull, Link pull evidence, Mark pull missed, Accept pull (from the actions)
- Test record, where a test's quantity used is recorded (from the Tests and Used by tests sections)
- [Stability pulls](/stability/pulls/)
