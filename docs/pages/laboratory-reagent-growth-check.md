---
title: Record growth-promotion check
urls: laboratory:reagent_growth_check
views: laboratory.growth_views.reagent_growth_check
templates: ops/growth_check_form.html, ops/_growth_result_row.html
models: laboratory.ReagentLot, laboratory.GrowthPromotionCheck, core.AuditEvent
reviewed: 2026-12-02
summary: Record the growth-promotion check of a culture medium awaiting release: the day it was read and one result per test organism and property. Each result is judged on entry; the check passes when every result does.
---

## Common tasks
### Record a check
1. Enter [[Read on]] and the laboratory's [[Procedure]]. Choose [[Approved lot compared with]] if the results are compared with an approved lot.
2. In each result choose what it checks in [[Checks]], then enter [[Organism]], [[Strain]], [[Incubation]] and [[Inoculum]].
3. For counted growth enter [[Colonies on each plate]]; otherwise choose what was [[Observed]]. Select [[Add a result]] for another organism.
4. Select [[Record check]]. The lot record opens and says whether the check passed or failed.
### Compare with an approved lot
1. Choose an approved lot of the same medium in [[Approved lot compared with]]. The list holds released lots in use; [[None]] is the default.
2. For a counted result enter [[Count on the approved lot]], the mean count on that lot inoculated alongside. Leave it empty to compare with the inoculum.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing is saved.
## Good to know
- Each result is judged for you. Counted growth passes within a factor of 2 of the expected count; liquid growth and indicative reactions need a pass observation; inhibition needs no growth.
- Inoculum is at most 100 CFU for growth, counted growth and reactions, and at least 100 CFU for inhibition. It takes at least 1 CFU and one decimal place.
- Whoever records a check cannot release the lot. A failed check blocks release until a quality person who did not record it sets it aside.
- A new check starts with the organisms, strains and incubation of the latest check of another lot with the same name. A row you leave as it is is not recorded.
- Only a culture medium that awaits release is checked. A check cannot be edited after recording.

## Purpose

Record the growth-promotion check of a culture medium lot that awaits release. The results are evaluated by fixed rules and the lot can be released only on a passing check.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403). Admin plus a role listed here has exactly that role's authority.
- A lot that is not a culture medium, or is not awaiting release, is not opened: the lot record opens with "Only a culture medium has a growth-promotion check." or "Growth-promotion checks are recorded and set aside while the lot awaits release."
- The page opens in the shared form dialog (large) over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Record growth-promotion check), title "Record growth-promotion check of LOT" and an introduction naming the lot, its name and its lot number (batch number for a prepared solution). It says each result is judged as the harmonised pharmacopoeial tests do: counted growth within a factor of 2 of the expected count, clearly visible growth, no growth for inhibition and reactions comparable to an approved lot; that the check passes when every result does; and that whoever records it does not release the lot. When another lot of the same medium has a check in force, it adds that the organisms, strains and incubation come from that check and that a row left as it is is not recorded.
- **Check** section: Read on, Procedure, Approved lot compared with, Note.
- One section per result ("Result 1", "Result 2", ...) with Checks, Organism, Strain, Incubation, Inoculum, Colonies on each plate, Count on the approved lot and Observed, followed by **Add a result** (with JavaScript). Two blank rows are there to fill, or one more than the rows started from, at most 8; without JavaScript only these are available.
- **Cancel** and **Record check**, and the note "The server records the time and your identity."

## Actions

| Action | Shown when | Who | Result |
|---|---|---|---|
| **Record check** | Always | Analyst or Quality; others receive 403 | Saves the check and opens the lot record with "Growth-promotion check recorded: it passed. A reviewer who did not record it may release the lot." or "Growth-promotion check recorded: it failed. The lot cannot be released while this check is in force."; refusals appear as an error summary and your entries are kept (status 422) |
| **Add a result** | With JavaScript | Same | Adds another result section (at most 8) |
| **Cancel** | Always | Any | Returns to the lot record without saving |

## Fields

| Field | Model field | Type / units | Required | Meaning and use |
|---|---|---|---|---|
| Read on | `GrowthPromotionCheck.read_on` | Date, starts as today | Yes | "The day the inoculated media were read, after incubation." |
| Procedure | `GrowthPromotionCheck.procedure` | Text, max 200 | Yes | "The laboratory's procedure for the check, with its version." Starts as the procedure of the latest check of another lot of the same medium |
| Approved lot compared with | `GrowthPromotionCheck.compared_with` | Choice (empty option "None") | No | "A released lot of the same medium, in use, inoculated alongside when the results are compared with it. Required for a count on the approved lot." The list holds the other lots of the same medium (same name, without regard to case) that are released and not used up, most recently released first, shown as identifier, name and lot number |
| Note | `GrowthPromotionCheck.note` | Text, max 4000 | No | For example the inoculum's lot or the worksheet that holds the plates. Also the reason of the audit event |
| Checks | `GrowthPromotionCheck.results` | Choice | Yes, each result | Growth on a solid medium, counted; Growth in a liquid medium; Inhibition; Indicative reactions |
| Organism | `GrowthPromotionCheck.results` | Text, max 120 | Yes, each result | For example Staphylococcus aureus |
| Strain | `GrowthPromotionCheck.results` | Text, max 60 | Yes, each result | Culture collection number, for example ATCC 6538 |
| Incubation | `GrowthPromotionCheck.results` | Text, max 120 | Yes, each result | Temperature and time |
| Inoculum | `GrowthPromotionCheck.results` | Decimal in CFU, at least 1, one decimal place, at most 11 digits before it | Yes, each result | The calculated value of the inoculum |
| Colonies on each plate | `GrowthPromotionCheck.results` | Whole numbers separated by commas, 1 to 4 plates, each 0 to 100,000 | Counted growth only | The colonies on each plate. Their mean is compared with the expected count |
| Count on the approved lot | `GrowthPromotionCheck.results` | Decimal in CFU, above zero, one decimal place | Counted growth, optional | The mean count on the approved lot inoculated alongside. Empty compares with the inoculum |
| Observed | `GrowthPromotionCheck.results` | Choice | Not for counted growth | Clearly visible growth or No growth for liquid growth and inhibition; Comparable to an approved lot or Not comparable to an approved lot for indicative reactions |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision of the lot shown when the page opened |

## Rules and hidden logic

- **Result rules**: counted growth passes when the mean of the plates is at least half and at most twice the expected count, which is the count on the approved lot when given and otherwise the inoculum. Growth in a liquid medium passes on Clearly visible growth. Inhibition passes on No growth. Indicative reactions pass on Comparable to the approved lot. The check passes when every result does.
- **Result refusals**, each prefixed "Result N: ": "choose what the organism checks.", "name the test organism.", "give the strain's culture collection number.", "state the incubation, temperature and time.", "give the inoculum in CFU, above zero.", "the inoculum is at least 1 CFU.", "a check of inhibition is inoculated with at least 100 CFU.", "a check of growth or of indicative reactions is inoculated with not more than 100 CFU.", "The inoculum has at most one decimal place.", "The inoculum is too large.", "The inoculum is a number.", "give the colonies on each plate, from 1 to 4 plates.", "the colonies on a plate are a whole number from 0 to 100,000.", "a counted result has colonies, not an observation.", "only a counted result has colonies and a count on the approved lot.", "record what was observed.", "the count on the approved lot is above zero.", "name the approved lot compared with to give its count.", and the three number messages again for "The count on the approved lot". Colonies typed otherwise: "Type the colonies on each plate as whole numbers, separated by commas."
- **Check refusals**: "Record at least one result."; "A check has at most 8 results."; "Each organism and strain is checked once for each property."; "Name the procedure the check followed, with its version."; "The check cannot be read in the future."; "The lot was received or prepared on YYYY-MM-DD: it was not read before."; "Compare with another lot: an approved lot of the same medium."; "The lot compared with is a lot of the same medium, NAME."; "The lot compared with is an approved lot in use: released and not used up."; "Lot ID was last used on YYYY-MM-DD: it was not an approved lot in use on the day read."; "This lot changed since you opened it. Review it and try again."
- **Starting rows**: Procedure and the organisms, strains and incubation start from the latest check in force of another lot of the same medium. A hidden field names that check, so a newer check recorded meanwhile does not turn rows you left as they came into errors.
- **Effect**: in one transaction the check is stored as **Recorded** with its evaluated results and outcome, the lot's revision rises by 1 and the audit event `reagent.growth_check_recorded` is written with the check. No signature. What a check records cannot be edited or deleted; a later check does not replace it.
- A failed check in force blocks release of the lot. A lot with no passing check in force cannot be released either. A quality person who did not record a check sets it aside when the test itself was not valid (see Set aside growth-promotion check).
- Not enforced by this page: which organisms a medium is checked with, the incubation and the lot's suitability. They follow the laboratory's procedure. Productivity ratios against a reference medium and selectivity factors are not evaluated.

## Related pages

- Reagent lot record (Cancel returns here; **Growth-promotion checks** and **Growth-promotion results** list them)
- Set aside growth-promotion check and Release reagent lot for use
- [Reagents and standards](/laboratory/reagents/)
