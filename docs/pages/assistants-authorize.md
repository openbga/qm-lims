---
title: Connect an assistant
urls: assistants:authorize
views: assistants.views.authorize
templates: assistants/authorize.html, assistants/authorize_refused.html, assistants/authorize_error.html
models: assistants.AssistantAccess, assistants.AssistantConnection, assistants.AssistantGrantCode, assistants.AssistantCall, core.AuditEvent
reviewed: 2026-12-31
summary: Approve or decline an AI assistant that asks to act as you. It reads only what you can see and cannot change or sign anything.
---

## Common tasks
### Approve an assistant
1. Check the [[Assistant]] and where it [[Returns to]].
2. Select [[Approve]]. You return to the assistant.
### Decline
1. Select [[Decline]]. The assistant is told you declined.
### Fix a refusal
1. Follow the advice under [[Not allowed]], then start again from the assistant.

## Good to know
- The assistant never receives your password or signature PIN, and nothing is signed or changed through it.
- Each call is checked against your account at that moment; you can end the connection under Account access.
- When the laboratory requires a second factor, you must have signed in with it, or with a passkey, before approving.
- A connection lasts at most 30 days; then the assistant asks you to approve it again.
- What it may look up follows the laboratory's current settings: a look-up or a class of fields switched on later applies to your connection too, even if this page did not list it.

## Purpose

The OAuth authorization page: the signed-in person approves or declines an assistant that their laboratory listed.

## Who can use it

Any signed-in, active account; a visitor is sent to sign in first and returns here. The approval itself is allowed only when connections are on, the assistant is listed, the person holds a role allowed to connect, is not a shared demonstration account, needs no new password and meets the second-factor setting. Otherwise **Assistant connection not allowed** explains why (403).

## Layout

**Requested access** names the assistant, its client ID and the address it returns to, what it will be able to read (your username, name and roles, and each look-up the laboratory allows, such as **Lots: the number, QC state and staff page of a lot named by its exact number, and the reason it was rejected or cancelled only with the class of text that people wrote, as your own pages show it.**, **Samples: the reference, handling state, lot number and staff page of a lot sample named by its exact reference, and the observations written on its receipt, the reason signed with the assessment of that receipt and the reasons it was last moved and was disposed of only with the class of text that people wrote, as your own pages show it.**, **Aliquots: the identifier, handling state, sample reference, lot number and staff page of a sample aliquot named by its exact identifier, and what it is for and the reasons it was last moved and was used up, disposed of or withdrawn as recorded in error only with the class of text that people wrote, as your own pages show it.**, **Sampling plans: the code, material code, stage, approval status, whether a draft is pending and staff page of a sampling plan named by its exact code, as your own pages show it.**, **Preparations: the identifier, status, sample reference, aliquot identifier, lot number and staff page of a sample preparation named by its exact identifier, and the procedure with its version, the work performed, the reason written in the record and the record that corrects or withdraws it with its reason only with the class of text that people wrote, as your own pages show it.**, **Tests: the identifier, test code, kind, state, lot number and staff page of an analytical test named by its exact identifier, and its reportable result, conformity and statement of conformity only with the results class, as your own pages show it.**, **Investigations: the identifier, status (the open phase or closed), lot number and staff page of an out-of-specification investigation named by its exact identifier, with the identifier and code of the test it investigates, without its trigger, and its entries and signed conclusion only with the class of text that people wrote, as your own pages show it.**, **Specifications: the code, material code, stage, approval status, whether a draft is pending and staff page of a specification named by its exact code, and its title, scope, version in force and the basis and tests of that version only with the specifications and methods class, as your own pages show it.**, **Methods: the code, approval status, whether a draft is pending and staff page of a test method named by its exact code, and its title, version in force and the technique, controlled procedure, suitability evidence and suitable resources of that version only with the specifications and methods class, as your own pages show it.**, **Certificates: the number, status, lot number and staff page of a certificate of analysis named by its exact number, without its scope or contents, its recipient only with the suppliers and recipients class and the reasons it was last amended and withdrawn only with the class of text that people wrote, as your own pages show it.**, **Stability studies: the identifier, state, protocol, lot number and staff page of a stability study named by its exact identifier, the reviewed results of its time points, whether they conform and why a time point has none only with the results class, and the reason it was completed or terminated only with the class of text that people wrote, as your own pages show it.**, **Equipment: the asset ID, fitness for use and staff page of an instrument named by its exact asset ID, without its calibrations, checks or uses, and the reason it was taken out of service only with the class of text that people wrote, as your own pages show it.**, **Reagents and standards: the identifier, kind, state and staff page of a reagent, reference standard or prepared solution lot named by its exact identifier, without its supplier, dates or certificates, and the reason it was rejected only with the class of text that people wrote, as your own pages show it.**, **Suppliers: the code, qualification state and staff page of a supplier named by its exact code, without its materials or lots, its name and location only with the suppliers and recipients class, and its revoked qualifications with the reason for each only with the class of text that people wrote, as your own pages show it.**, **Impact assessments: the identifier, cause, status and staff page of an impact assessment named by its exact identifier, and its title, what happened, the reason it was concluded or withdrawn and its records with the decision on each only with the class of text that people wrote, as your own pages show it.** or **Nonconformances: the investigations and impact assessments that show a nonconformance named by its exact number, with its system and the identifier, status and staff page of each, without its link or who recorded it, as your own pages show it.**, **Monitoring samples: the identifier, point code, state and staff page of an environmental or utility monitoring sample named by its exact identifier, its readings and how each stands against its limits only with the results class, and its note and why there is no reading only with the class of text that people wrote, and why a reading was corrected only with both classes, as your own pages show it.**, **Excursion investigations: the identifier, status (open or concluded) and staff page of an excursion investigation named by its exact identifier, without its excursions, and its findings and signed conclusion only with the class of text that people wrote, as your own pages show it.**, **Monitoring points: the code, kind, status, whether limits are in force, whether a draft is pending and staff page of an environmental or utility monitoring point named by its exact code, without its excursions or trend alerts; its version of limits in force with the classification, basis, trend rules and limits of that version comes only with the specifications and methods class, and its name, area, description and the reason it was retired only with the class of text that people wrote, as your own pages show it.**, **Trend charts: the identifier, kind, test code, whether an approved version is in force, whether a draft is pending and staff page of a trend chart named by its exact identifier, its latest results and which of them raised an out-of-trend alert only with the results class, and its version in force with the basis, limits and rules of that version only with the specifications and methods class, as your own pages show it.**, **Out-of-trend evaluations: the identifier, status (open or concluded), chart identifier and staff page of an out-of-trend evaluation named by its exact identifier, without its alerts, and its findings and signed conclusion only with the class of text that people wrote, as your own pages show it.**, **Training records: the identifier, kind, state (awaiting acknowledgement or acknowledged) and staff page of a training record named by its exact identifier, without the evidence; its trainee, outcome and day of completion come only with the personnel records class, and its activity, procedure and trainer only with the class of text that people wrote, as your own pages show it.**, **Qualifications: the identifier, type (person or equipment), what it qualifies for, state and staff page of a qualification named by its exact identifier, without the evidence; the person or instrument qualified and the days it is valid come only with the personnel records class, and its activity and scope and the reason it was revoked only with the class of text that people wrote, as your own pages show it.**; each class of fields the laboratory allows that one of those look-ups returns, such as **Suppliers and recipients: with the Suppliers look-up, the name and location of the supplier, and with the Certificates look-up, the recipient a certificate is issued to, as your own pages show them.**), that the laboratory may change what assistants can look up and that a change applies to this connection, and what it cannot do. **Approve** and **Decline** follow. A request from an unlisted assistant or to an unlisted address shows **Assistant connection not possible** (400) and does not return to the assistant.

## Actions

| Action | Result |
|---|---|
| Approve | Opens the connection (audit event `assistant.connection_approved`) and returns to the assistant with a one-time code. |
| Decline | Returns to the assistant with `access_denied`; nothing is recorded. |
| Set up two-factor sign-in / Change your password | Shown with the matching refusal. |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Assistant | `AssistantAccess.clients` | Text | — | The name the administrator listed. |
| Client ID | — | Text | — | The assistant's listed identifier. |
| Returns to | `AssistantGrantCode.redirect_uri` | Address | — | One of the assistant's listed redirect addresses, matched exactly, except that a listed http address on 127.0.0.1, [::1] or localhost accepts any port. |

## Rules and hidden logic

While connections are off this address answers 404. The request must be an OAuth authorization code request with a PKCE S256 challenge and this server's MCP address as its resource; otherwise the assistant receives an error. Every refusal of a person is recorded in Assistant calls with its reason. The approval's audit event records the look-ups and the classes of fields allowed when the person approved. The one-time code expires after 2 minutes and is bound to the assistant, the address, the challenge and the resource. Tokens last 15 minutes; a refresh token lasts 8 hours and is used once, and no refresh reaches beyond 30 days after the approval, when the person must approve again. Approving again replaces the person's open connection to the same assistant (one open connection per person and assistant); two approvals at the same moment keep the first and answer the second with 409. A code or refresh token presented twice ends the connection automatically (audit event `assistant.connection_revoked`).

## Related pages

- [Account access](/accounts/access/)
- [Two-factor sign-in](/accounts/two-factor/)
