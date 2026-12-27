---
title: Change assistant access
urls: assistants:access_change
views: assistants.views.access_change
templates: assistants/access_change.html
models: assistants.AssistantAccess, assistants.AssistantConnection, core.AuditEvent, core.ElectronicSignature
reviewed: 2026-12-26
summary: Allow or stop AI assistant connections, choose the roles, assistants, look-ups and classes of fields allowed and whether a second factor is required, with a reason and a signature.
---

## Common tasks
### Allow an assistant for a pilot
1. Check [[Allow assistant connections]] and the roles under [[Roles allowed to connect]].
2. Add a line to [[Assistants allowed]]: client ID, name and redirect addresses, separated by |.
3. Enter a [[Reason]], your [[Signing username]] and [[Signature PIN]], then select [[Sign and save assistant access]].
### Choose what assistants may look up
1. Under [[Look-ups allowed]], check each group assistants may use, such as **Lots**, **Tests** or **Investigations**. Each label says what its look-up returns.
2. Enter a [[Reason]], your [[Signing username]] and [[Signature PIN]], then sign.
### Let look-ups return more than record facts
1. Under [[Classes of fields allowed]], check a class, such as **Suppliers and recipients**. Its label names the look-ups and the fields it adds to each.
2. Enter a [[Reason]], your [[Signing username]] and [[Signature PIN]], then sign.
### Stop every assistant
1. Uncheck [[Allow assistant connections]] and sign with a reason.
### Leave without saving
1. Select [[Cancel]].

## Good to know
- Switching connections off ends every open connection at once. Removing an assistant from the list ends its connections.
- Redirect addresses use https, or http to 127.0.0.1, [::1] or localhost, and must match exactly; an http loopback address accepts any port.
- Removing a role or requiring a second factor does not end connections; it stops the next call of anyone it affects. Unchecking a look-up removes it from the next call.
- Unchecking a class removes its fields at the next call. **Personnel records** and **Text that people wrote** can name people. The text can also name customers and quote results. Share with care.
- If another administrator saved first, reload and review before signing again. A wrong PIN still counts toward lockout.

## Purpose

Sign a new version of the assistant access settings. The form opens in the shared dialog and is also available by address.

## Who can use it

Signed-in, active users with the explicit **admin** role. Other accounts receive 403. A user without a PIN sees **Enroll your signature PIN before changing assistant access.**

## Layout

The signature card shows the meaning **assistant access authorized**, the revision reviewed and the revision to be signed, what switching off and removing an assistant do, and the signer. The form shows the settings, the reason and the signing fields.

## Actions

| Action | Result |
|---|---|
| Sign and save assistant access | Saves and returns to Assistant access with **Assistant access saved.** |
| Cancel / Return without changes | Returns to Assistant access. |
| Enroll or change your signature PIN | Opens the PIN page. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Allow assistant connections | `AssistantAccess.enabled` | Checkbox | No | Unchecked: the server answers as not found and open connections end. |
| Roles allowed to connect | `AssistantAccess.roles` | Checkboxes | No | Admin, Analyst, Auditor, Quality, Reviewer. |
| Require a second factor to connect | `AssistantAccess.second_factor_required` | Checkbox | No | The person must have a second factor and have used it, or a passkey, to sign in before approving. |
| Look-ups allowed | `AssistantAccess.lookups` | Checkboxes | No | **Lots: the number, QC state and staff page of a lot named by its exact number, and the reason it was rejected or cancelled only with the class of text that people wrote.** **Samples: the reference, handling state, lot number and staff page of a lot sample named by its exact reference.** **Aliquots: the identifier, handling state, sample reference, lot number and staff page of a sample aliquot named by its exact identifier.** **Sampling plans: the code, material code, stage, approval status, whether a draft is pending and staff page of a sampling plan named by its exact code.** **Preparations: the identifier, status, sample reference, aliquot identifier, lot number and staff page of a sample preparation named by its exact identifier.** **Tests: the identifier, test code, kind, state, lot number and staff page of an analytical test named by its exact identifier, and its reportable result, conformity and statement of conformity only with the results class.** **Investigations: the identifier, status (the open phase or closed), lot number and staff page of an out-of-specification investigation named by its exact identifier, with the identifier and code of the test it investigates, without its trigger, and its entries and signed conclusion only with the class of text that people wrote.** **Specifications: the code, material code, stage, approval status, whether a draft is pending and staff page of a specification named by its exact code, and its title, scope, version in force and the basis and tests of that version only with the specifications and methods class.** **Methods: the code, approval status, whether a draft is pending and staff page of a test method named by its exact code, and its title, version in force and the technique, controlled procedure, suitability evidence and suitable resources of that version only with the specifications and methods class.** **Certificates: the number, status, lot number and staff page of a certificate of analysis named by its exact number, without its scope or contents, its recipient only with the suppliers and recipients class and the reasons it was last amended and withdrawn only with the class of text that people wrote.** **Stability studies: the identifier, state, protocol, lot number and staff page of a stability study named by its exact identifier, and the reviewed results of its time points, whether they conform and why a time point has none only with the results class.** **Equipment: the asset ID, fitness for use and staff page of an instrument named by its exact asset ID, without its calibrations, checks or history.** **Reagents and standards: the identifier, kind, state and staff page of a reagent, reference standard or prepared solution lot named by its exact identifier, without its supplier, dates or certificates.** **Suppliers: the code, qualification state and staff page of a supplier named by its exact code, without its materials or lots, and its name and location only with the suppliers and recipients class.** **Impact assessments: the identifier, cause, status and staff page of an impact assessment named by its exact identifier, and its title, what happened, the reason it was concluded or withdrawn and its records with the decision on each only with the class of text that people wrote.** **Nonconformances: the investigations and impact assessments that show a nonconformance named by its exact number, with its system and the identifier, status and staff page of each, without its link or who recorded it.** **Monitoring samples: the identifier, point code, state and staff page of an environmental or utility monitoring sample named by its exact identifier, its readings and how each stands against its limits only with the results class, and its note and why there is no reading only with the class of text that people wrote.** **Excursion investigations: the identifier, status (open or concluded) and staff page of an excursion investigation named by its exact identifier, without its excursions, and its findings and signed conclusion only with the class of text that people wrote.** **Monitoring points: the code, kind, status, whether limits are in force, whether a draft is pending and staff page of an environmental or utility monitoring point named by its exact code, without its excursions or trend alerts; its version of limits in force with the classification, basis, trend rules and limits of that version comes only with the specifications and methods class, and its name, area, description and the reason it was retired only with the class of text that people wrote.** **Trend charts: the identifier, kind, test code, whether an approved version is in force, whether a draft is pending and staff page of a trend chart named by its exact identifier, its latest results and which of them raised an out-of-trend alert only with the results class, and its version in force with the basis, limits and rules of that version only with the specifications and methods class.** **Out-of-trend evaluations: the identifier, status (open or concluded), chart identifier and staff page of an out-of-trend evaluation named by its exact identifier, without its alerts, and its findings and signed conclusion only with the class of text that people wrote.** **Training records: the identifier, kind, state (awaiting acknowledgement or acknowledged) and staff page of a training record named by its exact identifier, without the evidence; its trainee, outcome and day of completion come only with the personnel records class, and its activity, procedure and trainer only with the class of text that people wrote.** **Qualifications: the identifier, type (person or equipment), what it qualifies for, state and staff page of a qualification named by its exact identifier, without the evidence; the person or instrument qualified and the days it is valid come only with the personnel records class, and its activity and scope only with the class of text that people wrote.** None at the start: an assistant can then only ask whom it acts for. |
| Classes of fields allowed | `AssistantAccess.classes` | Checkboxes | No | **Personnel records: with the Training records look-up, the name of the trainee, the outcome (such as Competent or Not yet competent) and the day the training was completed, and with the Qualifications look-up, the username of the person or the asset ID of the instrument qualified and the first and last day the qualification is valid**. **Results: with the Tests look-up, the reportable result of the test, whether it conforms and its statement of conformity, with the Stability studies look-up, the reviewed results of the study at each storage condition and time point, whether they conform and their statement of conformity, or why a time point has none (such as missed, or tested on a lot sample, named by its reference), with the Monitoring samples look-up, the readings of the sample and how each stands against its limits, and with the Trend charts look-up, the latest results of the chart, each with the test and lot, study and time point or culture medium lot it comes from, which of them failed or raised an out-of-trend alert and the evaluation that covers it**. **Specifications and methods: with the Specifications and Methods look-ups, the title of the specification or test method, and with the Specifications look-up, the scope of the specification, its version in force and the basis and tests of that version with their acceptance criteria, and with the Methods look-up, the version in force of the method and the technique, controlled procedure, suitability evidence and suitable resources of that version, and with the Monitoring points look-up, the version in force of the limits of the point and the classification, basis, trend rules and alert levels and action limits of that version, and with the Trend charts look-up, the version in force of the chart and the basis, unit, center line, standard deviation, limits and rules of that version and where its limits come from**. **Suppliers and recipients: with the Suppliers look-up, the name and location of the supplier, and with the Certificates look-up, the recipient a certificate is issued to**. **Text that people wrote: with the Lots look-up, the reason signed when a lot was rejected, or cancelled as received in error, with the Training records look-up, the activity or method, the procedure or course and the trainer or assessor of the training, with the Qualifications look-up, the activity or method and the scope of the qualification, with the Investigations look-up, the entries of the investigation, each with its kind, and its signed conclusion with the outcome and assignable cause, with the Certificates look-up, the reasons a certificate was last amended and withdrawn, with the Monitoring points look-up, the name, area and description of the point and the reason it was retired, with the Monitoring samples look-up, the note of the sample and why there is no reading, with the Impact assessments look-up, the title of the assessment, what happened, the reason it was concluded or withdrawn and its records, each with the decision, the reason for it and the follow-up, with the Excursion investigations look-up, the laboratory and sampling check, microorganisms identified, cause, products and lots affected and actions of the investigation and its signed conclusion with the outcome, and with the Out-of-trend evaluations look-up, the laboratory check, cause, lots and results affected and actions of the evaluation and its signed conclusion with the outcome, each as it was written, so it can name people, suppliers and recipients and quote results whether or not the classes for them are on**. Record facts, such as identifiers and states, come with each look-up; a class adds its fields while it is checked, only as the person's pages show them. None at the start. |
| Assistants allowed | `AssistantAccess.clients` | Text, one assistant per line | No | `client ID | name | redirect addresses` separated by spaces. At most 20 assistants and 5 addresses each. |
| Reason | `AuditEvent.reason` | Text, max 2000 | Yes | Saved in the settings history and in the end reason of connections it ends. |
| Signing username | — | Text | Yes | Your own sign-in username, typed again. |
| Signature PIN | — | Masked digits | Yes | Entered afresh to sign. |
| Revision | `AssistantAccess.revision` | Hidden integer | Yes | Must match the current revision. |

## Rules and hidden logic

The server checks your active admin role, your PIN and the revision you reviewed. The new values, the next revision, the `signed.assistant_access_authorized` audit event, the bound signature and the ending of affected connections (each with an `assistant.connection_ended` event) commit together. A client ID is 1 to 255 visible characters without spaces and is listed once; a name has at most 80 characters. Unchanged values, a stale revision, an unknown role, look-up group or class of fields and an invalid line are refused with the reason shown; validation errors return 422. Failed PIN attempts count even when the change is refused.

## Related pages

- [Assistant access](/assistant/access/)
- [Assistant calls](/assistant/calls/)
