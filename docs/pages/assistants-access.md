---
title: Assistant access
urls: assistants:access
views: assistants.views.access
templates: assistants/access.html, assistants/includes/access_evidence.html
models: assistants.AssistantAccess, assistants.AssistantConnection, core.AuditEvent, core.ElectronicSignature
reviewed: 2026-12-20
summary: See whether people may connect an AI assistant, which roles, assistants and look-ups are allowed, the open connections and the signed history of the settings.
---

## Common tasks
### Check whether assistants can connect
1. Read [[Assistant connections]] under [[Current settings]].
2. Read [[Roles allowed to connect]], [[Look-ups allowed]] and the [[Assistants allowed]] table.
### Give a person what their assistant needs
1. Copy the [[Assistant server address]] and the assistant's [[Client ID]].
### End someone's connection
1. Select [[End connection]] beside it under [[Open connections]] and give a reason.
### Change the settings
1. Select [[Change assistant access]] and sign the change.

## Good to know
- Connections start [[Off]] with no role and no assistant listed. While off, every server address answers as not found.
- An assistant reads only what the person can see and can change or sign nothing. With no look-up allowed it can only ask whom it acts for.
- Each call is checked as the person stands at that moment: a removed role, a deactivation or a new password requirement stops the next call.
- [[Stopped: account security changed]] marks a connection that a later account change has stopped, and [[Expired: approve again]] one past its 30 days. The person must approve the assistant again.

## Purpose

Show the laboratory's AI assistant (MCP) settings, the assistants allowed, the connections that are open and the signed history of every settings version.

## Who can use it

Signed-in, active users with the explicit **admin** role. Other accounts receive 403. **Change assistant access** is shown when a signature PIN is enrolled.

## Layout

The header offers **Assistant calls** and **Change assistant access**. **Current settings** shows whether connections are allowed, the roles allowed, the look-ups allowed, whether a second factor is required, the revision and the assistant server address. **Assistants allowed** lists each assistant's name, client ID and redirect addresses; the empty state says **No assistant is allowed**. **Open connections** lists the person, assistant, approval time and last call of each open connection, newest approval first, 25 per page; the empty state says **No open connections**. **Settings history** shows each signed change newest first with the values signed and the signature.

## Actions

| Action | Result |
|---|---|
| Users and roles breadcrumb | Returns to the account list. |
| Assistant calls | Opens the record of calls. |
| Change assistant access | Opens the signed change form. |
| End connection | Opens the form that ends that connection with a reason. |
| Paging controls | Move through open connections and the settings history (20 changes per page). |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Assistant connections | `AssistantAccess.enabled` | Allowed / Off | — | Whether the assistant server answers at all. |
| Roles allowed to connect | `AssistantAccess.roles` | Roles | — | Laboratory roles whose members may connect an assistant; None at the start. |
| Look-ups allowed | `AssistantAccess.lookups` | Look-up groups | — | What a connected assistant may look up, one line per group; **None: an assistant can only ask whom it acts for** at the start. **Lots** returns the number, QC state and staff page of a lot named by its exact number. **Samples** returns the reference, handling state (Not received, Awaiting quality assessment, Received, Rejected on receipt or Disposed of), lot number and staff page of a lot sample named by its exact reference. **Aliquots** returns the identifier, handling state (Stored, Used up, Disposed of or Withdrawn), sample reference, lot number and staff page of a sample aliquot named by its exact identifier. **Sampling plans** returns the code, material code, stage, approval status (Has approved version or No approved version, as the sampling plan list shows it), whether a draft version is pending and staff page of a sampling plan named by its exact code. **Preparations** returns the identifier (such as PREP-12), status (Current, Superseded or Withdrawn, as the preparation page shows it), sample reference, aliquot identifier (none when the work was on the sample itself), lot number and staff page of a sample preparation named by its exact identifier. **Tests** returns the identifier (such as T-12), test code, kind (such as Original or Retest), state in testing (Open, Not tested · supplier result, Awaiting review, Reviewed, Invalidated, Superseded or Not completed; Awaiting review or Reviewed where the test page's status says Out of specification), lot number (the lot studied or reassessed for a stability pull or a reassessment, none for a test of a cleaning sample) and staff page of an analytical test named by its exact identifier, without its result or whether it conforms. **Investigations** returns the identifier (such as INV-12), status (Phase I open or Phase II open with what it holds, as the investigation list shows it, such as Phase I open · lot held; Closed where the list says Closed · OOS confirmed or Closed · original invalidated), lot number (as for a test) and staff page of an out-of-specification investigation named by its exact identifier, with the identifier and test code of the test it investigates, without its trigger or entries. Finding an investigation tells that the test had a result that did not meet its acceptance criteria or readings outside the limits, which **Tests** alone does not. The look-up does not return how a closed investigation concluded; with **Tests** also on, the state of that test (Invalidated, or still Reviewed) can show it. **Specifications** returns the code, material code, stage, approval status (Has approved version or No approved version, as the specification list shows it), whether a draft version is pending and staff page of a specification named by its exact code, without its title, scope, basis, tests or limits. **Methods** returns the code, approval status (as the method list shows it), whether a draft version is pending and staff page of a test method named by its exact code, without its title, procedure, suitability evidence, resources or proficiency testing. **Certificates** returns the number, status (Not issued, Issued, Amended or Withdrawn, as the certificate list shows it), lot number and staff page of a certificate of analysis named by its exact number, without its recipient, scope, issued versions, files or withdrawal. **Stability studies** returns the identifier, state (Active, Completed or Terminated, as the study list shows it), protocol code and version (such as STAB-1 v2), lot number and staff page of a stability study named by its exact identifier, without its pulls, due dates, results, trends, reports or closing reason. **Equipment** returns the asset ID, fitness for use (Ready, Due soon, Not calibrated, Calibration failed, Calibration overdue, Not qualified, Check required, Check after maintenance, Check after repair or Out of service, as the equipment list's Fitness column shows it that day) and staff page of an instrument named by its exact asset ID, without its description, location, calibration due date, calibrations, qualifications, checks, work or uses. **Reagents and standards** returns the identifier, kind (Reagent, Reference standard or Prepared solution), state (Awaiting release, Released, Expiring soon, Expired, Used up, Rejected or Failed in use, as the reagents and standards list shows it that day) and staff page of a reagent, reference standard or prepared solution lot named by its exact identifier, without its name, supplier or supplier lot, dates, certificates, stock or uses. **Suppliers** returns the code, qualification state (the supplier's best qualification as the supplier list's Qualification column shows it that day: Approved; Expiring soon; Approved, starts later; Awaiting approval; Expired; or Revoked; none when no qualification is recorded) and staff page of a supplier named by its exact code, without its name, location, the materials and tests its qualifications cover, their dates and evidence, or the lots received. **Impact assessments** returns the identifier, cause (Equipment, Reagent or standard lot, Supplier, Contract laboratory, Storage excursion or Other), status (Open, Concluded or Withdrawn, as the impact assessment list shows it) and staff page of an impact assessment named by its exact identifier, without its title, description, the record named as the cause, its dates, quality-system reference, records, decisions, holds or nonconformance. **Nonconformances** returns, for an exact nonconformance number, the number and each investigation and impact assessment whose page shows it (the reference recorded, as the signed conclusion kept it, or the number of a delivered Lab Ops request), with the quality system that holds it (OpenBGA Lab Ops for a delivered request), the kind of record, its identifier, its status as the investigation and impact assessment look-ups state it and its staff page, investigations first, in pages of at most 50 rows; a number corrected since or a request not yet delivered is not found, and it returns the system as it was entered but no link, person, date or other text people wrote. **Monitoring samples** returns the identifier, the code of the monitoring point, the state (Awaiting readings, Awaiting review or Reviewed) and staff page of an environmental or utility monitoring sample named by its exact identifier (MS- and a number), without its readings, whether they are beyond the limits, dates, people or note. **Excursion investigations** returns the identifier, status (Open or Concluded, without the outcome the staff pages add) and staff page of an excursion investigation named by its exact identifier (EI- and a number), without its findings, conclusion, excursions, trend alerts, isolates, dates, people or quality-system reference. **Monitoring points** returns the code, kind, status (In use or Retired, as the point list's Status filter names them), whether approved limits are in force (Approved limits in force or No approved limits), whether a draft version is pending and staff page of an environmental or utility monitoring point named by its exact code, without its name, area, description, classification, limits, excursions, trend alerts, samples, dates or people. **Trend charts** returns the identifier, kind (Release results, Stability results or Media performance), test code, whether an approved version of the limits or rules is in force (Approved version in force or No approved version, as the chart list's Status filter counts it), whether a draft version is pending and staff page of a trend chart named by its exact identifier (TC- and a number), without the material or medium it follows, its results, limits, rules, out-of-trend alerts waiting, evaluations, dates or people. **Out-of-trend evaluations** returns the identifier, status (Open or Concluded, without the outcome the staff pages add), identifier of its chart and staff page of an out-of-trend evaluation named by its exact identifier (OOT- and a number), without its alerts, findings, conclusion, impact assessment, dates, people or quality-system reference. **Training records** returns the identifier (such as TRN-12), kind (Read and understood, Instruction or demonstration, Supervised practice or Assessment of competence), state (Awaiting acknowledgement or Acknowledged, as the training list shows it) and staff page of a training record named by its exact identifier, without the trainee, activity, procedure or course, outcome, trainer, dates, evidence or the qualifications relying on it; Acknowledged does not say that the trainee was found competent. **Qualifications** returns the identifier (such as QUAL-12), type (Person or Equipment), what it qualifies for (Performing the work, Reviewing results, Release decisions, Issuing certificates, or Intended use for an instrument), state (Approved, Expiring soon, Approved, starts later, Awaiting approval, Expired or Revoked, as the qualification list shows it that day) and staff page of a qualification named by its exact identifier, without the person or instrument qualified, activity or method, dates, scope, evidence, the training it relies on or the decisions signed in reliance on it. |
| Second factor to connect | `AssistantAccess.second_factor_required` | Required / Not required | — | Required at the start. |
| Revision | `AssistantAccess.revision` | Integer | — | Current settings revision, starting at 1. |
| Assistant server address | — | Address | — | The MCP address to give to an allowed assistant. |
| Assistants allowed | `AssistantAccess.clients` | Name, client ID, redirect addresses | — | The only assistants that may ask to connect. |
| Open connections | `AssistantConnection` | List | — | Person, assistant, approved, last call; a warning when an account change stopped it. |
| Settings history | `AuditEvent`, `ElectronicSignature` | List | — | Actor, time, reason, the values signed and the signature. |

## Rules and hidden logic

Viewing writes nothing. Settings change only with a signature on the change form, and each version stays in the signed history. While connections are off, the MCP endpoint, the approval and token addresses and the OAuth metadata answer 404. The server speaks MCP revision 2026-07-28 over HTTPS POST; clients of earlier, handshake-based revisions are told which version it supports and refused. Assistants are listed by an administrator: there is no self-registration. Approving and ending a connection are audit events; calls and refusals go to the separate record of calls without their content. Each look-up applies the access rule of the staff page that shows the same record, as the person stands at that call; a record the person may not open answers exactly as one that does not exist. The settings history shows the look-ups each version allowed.

## Related pages

- [Change assistant access](/assistant/access/change/)
- [Assistant calls](/assistant/calls/)
- [Users and roles](/accounts/users/)
- [Account access](/accounts/access/)
