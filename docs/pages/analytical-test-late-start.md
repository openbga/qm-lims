---
title: Accept the late start of a test
urls: analytical:test_late_start
views: analytical.views.test_late_start
templates: analytical/sign.html, analytical/_summary.html
models: analytical.AnalyticalTest, analytical.LateStartAcceptance, analytical.StartOfTesting, core.ElectronicSignature, core.AuditEvent
reviewed: 2026-12-14
summary: Quality signs that a test started after its sample's holding time may still be reviewed as recorded. Without this signature the test cannot be reviewed.
---

## Common tasks
### Accept a late start
1. On the test record, select [[Accept late start]]. It shows when the test started after its holding time.
2. Read the holding time, when the sample was taken, when testing started and how late it was.
3. Give the reason, enter your signing username and PIN and select [[Sign: accept the late start]].
### Decide against accepting it
1. If the sample may no longer give a valid result, select [[Cancel]]. A reviewer returns a conforming test, then quality records that it cannot be completed, so that it is repeated.
2. For a result out of specification, accept the late start: the investigation then decides whether the result is valid.
## Good to know
- Only a quality person who recorded or submitted none of the test's data, and did not record that testing started, can sign this. Holding other roles never waives it.
- Accepting does not review the test: a reviewer still signs the review afterwards, and the late start stays on the test record.
- The acceptance fits the test as it is: if the test changes after you open the page, the signature is refused and you reload.
- The late start is accepted once. Five wrong PINs in a row lock your PIN for 15 minutes.

## Purpose

A quality person signs that a test whose testing started after the sample's holding time ended is accepted as started late, so that its result can be reviewed. The test and its data are unchanged.

## Who can use it

- Sign-in required. **Quality** only; others receive 403. Requires an enrolled signature PIN.
- Never a user who recorded or submitted data on the test (see Rules) or who recorded that its testing started, even with the quality role.
- **Admin** alone, or a superuser without the quality role, receives 403: admin is not a scientific role.
- The test record shows **Accept late start** to a quality user only while accepting would be accepted; otherwise a note beside it gives the reason.

## Layout

- Breadcrumbs (Testing, the lot, stability pull or reassessment, the test, "Late start").
- Card "Accept the late start of T-n": "Your signature records late start accepted for T-n at record revision N", then a summary, the signer, a link "Enroll or change your signature PIN", the form, **Cancel** and **Sign: accept the late start**.
- **Summary rows**: the test summary as on the other signing pages, then:
  - **Holding time**: "T from sampling" and, when stated, ", held at CONDITION".
  - **Sample taken**: when the sample was taken, or the day when only the day is recorded ("from the start of that day").
  - **Start by**: the deadline, sampling time plus the holding time.
  - **Testing started**: the time and how it was recorded: "recorded at the bench", "when its first replicate was recorded" or "when its first plates or tubes went into the incubator".
  - **Late by**: how late testing started.
  - **What follows**: for a conforming result, "The result can then be reviewed as recorded. If the sample may no longer give a valid result, do not sign: a reviewer returns the test and quality records that it cannot be completed, so that it is repeated."; for a result out of specification, "The result can then be reviewed as recorded; the investigation decides whether it is valid."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Sign: accept the late start** | The page opens | Quality | Records the acceptance; "Late start of T-n accepted."; returns to the test |
| **Cancel** | Always | Quality | Nothing signed; returns to the test |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Reason | `LateStartAcceptance.reason` | Text, max 2000 | Yes | Why the late start is accepted |
| Signing username | — | Text | Yes | Must equal your own username |
| Signature PIN | `PINCredential` (checked, never stored) | Masked digits | Yes | Re-entered for every signature |
| Expected revision (hidden) | `AnalyticalTest.revision` | Integer | Yes | Revision when the page opened |

## Rules and hidden logic

- When a corrected receipt puts a lot-size inspection on hold, accepting a late start allows review of the existing submission under the original plan. It leaves the inspection hold in place.

- **Refused when opening** (redirects to the test with the message, and again under lock when signing):
  - "A late start is accepted once the test's results are submitted, before their review."
  - "A result reported by a contract laboratory is not held for the holding time: its report states when it tested the sample."
  - "This test's method version states no sample holding time."
  - "Quality already accepted this test's late start."
  - "Testing has not started on this test."
  - "Testing started within the holding time; there is no late start to accept."
  - "You recorded or submitted data on this test, or that its testing started. Another quality person accepts its late start."
  - The refusals that apply to every test of a lot, pull or reassessment that no longer takes work.
- **Deadline and start**: the deadline is the sampling time plus the holding time stated by the method version the test froze (stability pull: the pull sample's time, else the start of the pull day; reassessment: the start of the day sampled). Testing starts when an analyst records it or at the first replicate or plate set, whichever is earliest; times are the server's.
- **Effect**: an acceptance record freezes the holding time, when the sample was taken, the deadline, the start and how late it was, with your reason. The test's review then no longer refuses for its holding time. The test stays as it was; a late start is never hidden.
- **Signature and audit**: meaning `late_start_accepted` (shown as "late start accepted"), signed by you at revision N + 1. Audit `signed.late_start_accepted` with your reason and `test.late_start_accepted` with what was accepted. State, record, signature and audit commit together. Failed credential attempts are recorded even when the signing is refused; five failures lock the PIN for 15 minutes.
- **Stale page, identity, session and PIN** messages as for other signings: "Record changed. Reload and review before signing."; "Enter your own signing username and PIN."; "Session expired. Sign in again before signing."; "Signature PIN was not accepted."
- Not enforced by this page: whether the late start affects the validity of the result; quality decides, and may instead record that the test cannot be completed.

## Related pages

- Test record (return target; shows the "Late start" notice and the holding time status).
- Sign review (refuses the test until this is signed).
- Record that a test cannot be completed.
- [Signature PIN](/signature-pin/)
