# Can an assistant read a lot on a user's behalf?

This is a feasibility study for the [public roadmap](../website/roadmap.html#assistant-access).
Since the first increment, OpenBGA QM LIMS has a Model Context Protocol (MCP) server for
connections (Assistant access, `assistants` app). Without a look-up group its only tool names
whom the assistant acts for. The first look-up of the second increment is the one this study
proposed: with the Lots group switched on, an exact lot number returns the number, the QC state
and the link to the staff page. It has since also returned the reason the lot was rejected or
cancelled, only with the class of text that people wrote. The Samples group returns the reference, handling state, lot
number and staff link of a lot sample named by its exact reference, and the reason written in its
sampling record, the deviation recorded when it was sampled, the signed decision on that deviation with its reason, the observations
written on its receipt, the reason signed with the assessment of that receipt and the reasons it was
last moved and was disposed of only with the class of text that people wrote. The Aliquots group returns
the identifier, handling state, sample reference, lot number and staff link of a sample aliquot
named by its exact identifier, and what it is for and the reasons it was last moved and was
used up, disposed of or withdrawn as recorded in error only with the class of text that people
wrote. The Sampling plans group
returns the code, material code, stage, approval status, whether a draft is pending and staff link of a sampling plan named by its exact
code, and its version in force with the instructions and rationale of that version only with the
class of text that people wrote. The Preparations group returns the identifier, status, sample reference, aliquot
identifier, lot number and staff link of a sample preparation named by its exact identifier,
and the procedure with its version, the work performed, the reason written in the record and the
record that corrects or withdraws it with its reason only with the class of text that people wrote.
The Tests group returns the identifier, test code, kind, state, lot number and staff link of an
analytical test named by its exact identifier, and its reportable result, conformity and
statement of conformity only with the results class of fields. The Investigations group
returns the identifier, status (the open phase or closed), lot number and staff link of an
out-of-specification investigation named by its exact identifier, with the identifier and code
of the test it investigates, without its trigger, and its entries and signed conclusion only with
the class of text that people wrote. The Specifications group returns the code, material code, stage,
approval status, whether a draft is pending and staff link of a specification named by its exact
code, and the Methods group the code, approval status, whether a draft is pending and staff link
of a test method named by its exact code, and its title (and a specification's scope, version in
force and the basis and tests of that version, and a method's version in force and the technique,
controlled procedure, suitability evidence and suitable resources of that version) only with the
specifications and methods class of fields, and a method's version in force with its summary only
with the class of text that people wrote. The Method evidence group returns the identifier, method
code, state (draft, approved or withdrawn) and staff link of a method evidence record named by its
exact identifier, without its kind, transfer approach or report link, and its title,
procedure studied, source of the procedure, protocol, report, intended use, conclusion, statement of
suitability, deviations, characteristics evaluated and withdrawal reason only with the class of text
that people wrote. The
Certificates group returns the number, status, lot number and staff link of a certificate of
analysis named by its exact number, without its scope or contents, its recipient only with
the suppliers and recipients class of fields and its remarks and the reasons it was last
amended and withdrawn only with the class of text that people wrote. The Stability studies group returns the
identifier, state, protocol, lot number and staff link of a stability study named by its exact
identifier, with the reviewed results of its time points and whether they conform only with the
results class of fields and the reasons it was started and was completed or terminated, its
missed pulls with their reasons and the deviations of its pulls only with the class of text that
people wrote, without its
acceptance criteria, trends or reports and without a date or person as a field of its own. The Equipment group returns the asset ID, fitness for use
and staff link of an instrument named by its exact asset ID, with the reason it was taken out of
service only with the class of text that people wrote, and the Reagents and standards group the
identifier, kind, state and staff link of a reagent, reference standard or prepared solution lot
named by its exact identifier, with the reason it was rejected only with the class of text that
people wrote. Neither
returns dates, calibrations, suppliers or certificates. The Suppliers group returns the code, best
qualification state and staff link of a supplier named by its exact code, without its
materials or lots, its name and location only with the suppliers and recipients class, and its
revoked qualifications with the reason for each only with the class of text that people wrote. The Impact
assessments group returns the identifier, cause, status and staff link of an impact assessment
named by its exact identifier, without its nonconformance, and its title, what happened, the reason
it was concluded or withdrawn and its records with the decision on each only with the class of text
that people wrote. The
Nonconformances group goes the other way: an exact nonconformance number returns the quality
system and the identifier, status and staff link of each investigation and impact assessment
whose page shows it, in pages of at most 50, without the link into the quality system or who
recorded it. The Monitoring samples group returns the identifier, point code, state and staff
link of an environmental or utility monitoring sample named by its exact identifier, with its
readings and how each stands against its limits only with the results class of fields and its note
and why there is no reading only with the class of text that people wrote, and why a reading was
corrected only with both classes, without its
limits or trend alerts and without a date or person as a field of its own, and the Excursion investigations group the identifier,
status (open or concluded) and staff link of an excursion investigation named by its exact
identifier, without its excursions or references, and its findings and signed conclusion only with
the class of text that people wrote. The Monitoring points group
returns the code, kind, status (in use or retired), whether approved limits are in force, whether
a draft is pending and staff link of a monitoring point named by its exact code, without its
excursions or trend alerts; its version of limits in force with the classification, basis, trend
rules and limits of that version comes only with the specifications and methods class of fields,
and its name, area, description and the reason it was retired only with the class of text that people wrote. The Trend charts group returns
the identifier, kind, test code, whether an approved version is in force, whether a draft is
pending and staff link of a trend chart named by its exact identifier, without dates or people, its
latest results and which of them raised an out-of-trend alert only with the results class of
fields, and its version in force with the basis, limits and rules of that version only with the
specifications and methods class, and the Out-of-trend evaluations group the identifier, status
(open or concluded), chart identifier and staff link of an out-of-trend evaluation named by its
exact identifier, without its alerts or references, and its findings and signed conclusion only
with the class of text that people wrote. The Training records group returns the identifier, kind,
state (awaiting acknowledgement or acknowledged) and staff link of a training record named by its exact
identifier, and the Qualifications group the identifier, type (person or equipment), what it
qualifies for, state and staff link of a qualification named by its exact identifier. The trainee,
outcome and day of completion of a training record, and the person or instrument and the days of
validity of a qualification, come only with the personnel records class of fields. The activity,
procedure and trainer of a training record, and the activity and scope of a qualification and the
reason it was revoked, come only with the class of text that people wrote. Neither group returns the evidence.
The study leaves every change, review and signature in the staff application.

## What a first lookup could show

Consider an auditor checking whether the laboratory has decided a particular lot. Given one
exact lot number, the assistant could return the number, the recorded QC state and a link to
the staff page. Following the link would require the usual sign-in. A state of *Released*
would describe the signed laboratory decision. The staff page remains the place to check
current holds and dates before acting.

This example needs no search results, bulk export, names, free text, observations, attachments,
signatures or decision evidence. An unknown number and one outside the caller's access should
give the same response. Never offer an action that changes a record or takes a signing PIN.

## What the application already checks

[The staff read tests](../tests/test_lot_read_access.py) use a synthetic quarantined lot.
They read the actual staff page in PostgreSQL-backed tests. They make no assistant calls.

| Check | Consequence for a future connection |
|---|---|
| Each laboratory role can see the lot number and state without signing or writing lot evidence. | Keep the lookup within that page's current permissions. A role change must apply on the next request. |
| Removing the only role ends the session and a new login still cannot open the lot. An inactive account cannot read it either. | A previously approved connection cannot preserve removed access. |
| An account can pass the lot role check while the application first requires a new password or second factor. | Enforce the account and sign-in requirements together with the record permission. Calling the role check alone would miss these cases. |

An existing browser sign-in establishes who is using this application. It does not establish
which assistant the person has authorized or which information may leave the laboratory.

## Decisions before an implementation

The [roadmap card](../website/roadmap.html#assistant-access) records the default the project
applies to each decision and the points still open. A default can change before its increment
is built.

1. **Who authorizes the connection?** Choose an issuer and clients the laboratory will trust.
   Specify how a named person approves a limited lookup and disconnects it. Keep shared
   demonstration accounts out. A disconnected or expired grant must stop working immediately.
2. **What data may leave the installation?** Approve the exact fields, recipients and retention
   rules. Decide who may review use. An attributed record of the client, person, time, operation
   and outcome can support review without storing credentials, requests or answers.
3. **What must a pilot prove?** With synthetic data, compare staff and assistant access for
   each role, change of role, sign-in requirement, deactivation and withdrawal of permission.
   Check the response fields and the absence of writes and signatures. Test an incompatible
   client and an unavailable issuer. Keep access disabled unless all checks pass.

## Protocol basis

Reviewed 14 December 2026 against the international MCP specification of 28 July 2026.
These are software design considerations. A laboratory decides which uses and recipients
it can approve.

- The [authorization specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
  allows a protected server and its authorization server to be hosted together or separately.
  The existing browser single sign-on integration is a client. It does not issue grants
  authorizing assistants to read laboratory records.
- [Tool discovery and calls](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
  give a way to offer a bounded lookup. The server still needs to check access for each call.
  [Protocol versioning](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning)
  is a separate compatibility decision for the proposed client and server.
