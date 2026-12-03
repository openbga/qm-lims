---
title: Record growth-promotion check
urls: laboratory:reagent_growth_check
views: laboratory.growth_views.reagent_growth_check
templates: ops/growth_check_form.html, ops/_growth_result_row.html
models: laboratory.ReagentLot, laboratory.GrowthPromotionCheck, core.AuditEvent
reviewed: 2026-12-03
summary: Record the growth-promotion or performance check of a culture medium awaiting release: one result per organism and property, ratios and factors against a reference medium. The check passes when every result does.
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
### Record a productivity ratio or a selectivity factor
1. Choose the medium inoculated alongside in [[Reference medium]]: a released culture medium in use.
2. Ratio: enter [[Colonies on each plate]] and [[Colonies on each plate of the reference medium]], as many plates each.
3. Factor: choose both highest dilutions with growth; for [[No growth at any dilution]] also the [[Lowest dilution tested on this medium]].
4. Enter [[Minimum your procedure states]]. The result passes at or above it.
### Leave without recording
1. Select [[Cancel]] to return to the lot record. Nothing is saved.
## Good to know
- Each result is judged for you: the pharmacopoeial properties by the harmonised criteria, a ratio or factor at the minimum you enter, a score at 2 (growth) or at 0 or 1 (inhibition).
- The minimum of a ratio or factor comes from your procedure and the standard it follows; the system suggests none. A new check starts with the minimums of the latest one.
- Inoculum is at most 100 CFU for counted or liquid growth and reactions, at least 100 CFU for a non-target organism (inhibition, selectivity, specificity).
- Whoever records a check cannot release the lot. A failed check blocks release until a quality person who did not record it sets it aside.
- Only a culture medium that awaits release is checked. A check cannot be edited after recording, and a row left as it came from the latest check is not recorded.

## Purpose

Record the growth-promotion or performance check of a culture medium lot that awaits release. The results are evaluated by fixed rules, or at the minimum the procedure states, and the lot can be released only on a passing check.

## Who can use it

- Sign-in required. Roles: Analyst or Quality; others receive 403.
- An account holding only the Admin role is refused (403). Admin plus a role listed here has exactly that role's authority.
- A lot that is not a culture medium, or is not awaiting release, is not opened: the lot record opens with "Only a culture medium has a growth-promotion check." or "Growth-promotion checks are recorded and set aside while the lot awaits release."
- The page opens in the shared form dialog (large) over the lot record; the page itself is the fallback without JavaScript.

## Layout

- Breadcrumbs (Reagents and standards, the lot, Record growth-promotion check), title "Record growth-promotion check of LOT" and an introduction naming the lot, its name and its lot number (batch number for a prepared solution). It says the harmonised pharmacopoeial checks are judged as those texts do (counted growth within a factor of 2 of the expected count, clearly visible growth, no growth for inhibition and reactions comparable to an approved lot); that a productivity ratio or a selectivity factor is calculated against the reference medium and passes at the minimum the procedure states; that a score passes at 2 for growth and at 0 or 1 for inhibition; that the check passes when every result does; and that whoever records it does not release the lot. When another lot of the same medium has a check in force, it adds that the organisms, strains, incubation and minimums come from that check and that a row left as it is is not recorded.
- **Check** section: Read on, Procedure, Approved lot compared with, Reference medium, Note.
- One section per result ("Result 1", "Result 2", ...) with Checks, Organism, Strain, Incubation, Inoculum, Colonies on each plate, Colonies on each plate of the reference medium, Count on the approved lot, Highest dilution with growth on the reference medium, Highest dilution with comparable growth on this medium, Lowest dilution tested on this medium, Minimum your procedure states and Observed; each property uses only some of them, followed by **Add a result** (with JavaScript). Two blank rows are there to fill, or one more than the rows started from, at most 8; without JavaScript only these are available.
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
| Reference medium | `GrowthPromotionCheck.reference_medium` | Choice, searched as you type | For a ratio or a factor | "A released culture medium in use on the day read, inoculated alongside with the same organisms: a non-selective reference medium or an approved lot of this medium. Required for a productivity ratio or a selectivity factor." The list holds released culture media of any name, shown as identifier and name, with "(used up)" after a lot recorded used up (its last plates may have gone into this check); searched by identifier, name or lot number |
| Note | `GrowthPromotionCheck.note` | Text, max 4000 | No | For example the inoculum's lot or the worksheet that holds the plates. Also the reason of the audit event |
| Checks | `GrowthPromotionCheck.results` | Choice | Yes, each result | Growth on a solid medium, counted; Growth in a liquid medium; Inhibition; Indicative reactions; Productivity ratio against the reference medium; Selectivity factor against the reference medium; Growth scored 0 to 2 (2 passes); Inhibition scored 0 to 2 (0 or 1 passes); Specificity (colonies not typical of the target) |
| Organism | `GrowthPromotionCheck.results` | Text, max 120 | Yes, each result | For example Staphylococcus aureus |
| Strain | `GrowthPromotionCheck.results` | Text, max 60 | Yes, each result | Culture collection number, for example ATCC 6538 |
| Incubation | `GrowthPromotionCheck.results` | Text, max 120 | Yes, each result | Temperature and time |
| Inoculum | `GrowthPromotionCheck.results` | Decimal in CFU, at least 1, one decimal place, at most 11 digits before it | Yes, each result | The calculated value of the inoculum: at most 100 CFU for counted growth, liquid growth and reactions; at least 100 CFU for inhibition, a selectivity factor, inhibition scored and specificity; no bound but 1 CFU for a ratio or growth scored |
| Colonies on each plate | `GrowthPromotionCheck.results` | Whole numbers separated by commas, 1 to 4 plates, each 0 to 100,000 | Counted growth and a ratio only | The colonies on each plate of this medium. Counted growth compares their mean with the expected count; a ratio divides their total by the reference medium's |
| Colonies on each plate of the reference medium | `GrowthPromotionCheck.results` | Whole numbers separated by commas, as many plates as the medium's | A ratio only | The colonies on each plate of the reference medium inoculated alongside; their total is above zero |
| Count on the approved lot | `GrowthPromotionCheck.results` | Decimal in CFU, above zero, one decimal place | Counted growth, optional | The mean count on the approved lot inoculated alongside. Empty compares with the inoculum |
| Highest dilution with growth on the reference medium | `GrowthPromotionCheck.results` | Choice, 10⁰ (undiluted) to 10⁻¹⁰ | A factor only | The highest dilution of the non-target organism that grew on the reference medium, as the procedure counts it |
| Highest dilution with comparable growth on this medium | `GrowthPromotionCheck.results` | Choice, No growth at any dilution or 10⁰ to 10⁻¹⁰ | A factor only | The factor is the difference of the two powers of ten |
| Lowest dilution tested on this medium | `GrowthPromotionCheck.results` | Choice, 10⁰ to 10⁻¹⁰ | Only with No growth at any dilution | The factor is then at least the reference medium's power of ten less this one, plus one |
| Minimum your procedure states | `GrowthPromotionCheck.results` | Decimal; a ratio above 0 to 2 with at most two decimal places, a factor above 0 to 10 with at most one | A ratio or a factor | The result passes at or above it. Starts as the minimum of the same row of the latest check of another lot of the same medium, to be checked against the procedure (it stays if the row's property is changed) |
| Observed | `GrowthPromotionCheck.results` | Choice | The other properties | Clearly visible growth or No growth for liquid growth and inhibition; Comparable to an approved lot or Not comparable to an approved lot for indicative reactions; Score 0, no growth, Score 1, weak growth or Score 2, good growth for a score; Colonies typical of the target or Colonies not typical of the target for specificity |
| Expected revision (hidden) | `ReagentLot.revision` | Integer | Yes | Revision of the lot shown when the page opened |

## Rules and hidden logic

- **Result rules**: counted growth passes when the mean of the plates is at least half and at most twice the expected count, which is the count on the approved lot when given and otherwise the inoculum. Growth in a liquid medium passes on Clearly visible growth. Inhibition passes on No growth. Indicative reactions pass on Comparable to the approved lot. A productivity ratio is the total colonies on the medium over the total on the reference medium, rounded half up to two decimal places (as shown) and passing at or above the minimum. A selectivity factor is the power of ten of the reference medium less that of this medium; with no growth on this medium it is at least the reference medium's less the lowest dilution tested plus one (a tenfold series), shown as "at least", and passes when that value reaches the minimum; below it the result fails, since the factor is not shown to reach it (test lower dilutions). Growth scored passes on Score 2; inhibition scored on Score 0 or Score 1 (partly or completely inhibited); specificity on Colonies not typical of the target. The check passes when every result does.
- **Result refusals**, each prefixed "Result N: ": "choose what the organism checks.", "name the test organism.", "give the strain's culture collection number.", "state the incubation, temperature and time.", "give the inoculum in CFU, above zero.", "the inoculum is at least 1 CFU.", "a non-target organism (inhibition, selectivity or specificity) is inoculated with at least 100 CFU.", "a check of growth or of indicative reactions is inoculated with not more than 100 CFU.", "The inoculum has at most one decimal place.", "The inoculum is too large.", "The inoculum is a number.", "give the colonies on each plate, from 1 to 4 plates.", "the colonies on a plate are a whole number from 0 to 100,000.", '"PROPERTY" takes no FIELD: clear it.' for a field the property does not use (for example colonies on an inhibition), "record what was observed.", "name the reference medium inoculated alongside to give a ratio." (or "a factor."), "give the colonies on each plate of the medium, from 1 to 4 plates." (and "of the reference medium"), "count as many plates of the reference medium as of the medium.", "the reference medium shows no colonies, so no ratio can be calculated: the test is not valid. Repeat it.", "give the minimum ratio your procedure states." (or "factor"), "the minimum ratio is above zero and not more than 2." (factor: 10), "the minimum ratio has at most 2 decimal places." (factor: 1 decimal place), "give the highest dilution with growth on the reference medium.", "give the highest dilution with comparable growth on the medium, or that none grew.", "give the lowest dilution tested on the medium.", "the lowest dilution tested is given only when no dilution grew on the medium.", "the medium was not tested at the dilutions that grew on the reference medium, so no factor can be given: the test is not valid. Repeat it." (a lowest dilution tested above the reference medium's), a dilution outside 0 to 10 ("… is a power of ten from 0 to 10."), "the count on the approved lot is above zero.", "name the approved lot compared with to give its count.", and the three number messages again for "The count on the approved lot". Colonies typed otherwise: "Type the colonies on each plate as whole numbers, separated by commas."
- **Check refusals**: "Record at least one result."; "A check has at most 8 results."; "Each organism and strain is checked once for each property."; "Name the procedure the check followed, with its version."; "The check cannot be read in the future."; "The lot was received or prepared on YYYY-MM-DD: it was not read before."; "Compare with another lot: an approved lot of the same medium."; "The lot compared with is a lot of the same medium, NAME."; "The lot compared with is an approved lot in use: released and not used up."; "Lot ID was last used on YYYY-MM-DD: it was not an approved lot in use on the day read."; for the reference medium "The reference medium is another lot, inoculated alongside the medium checked.", "Lot ID is not a culture medium.", "The reference medium is a released lot.", "Lot ID was recorded used up on YYYY-MM-DD: it was not in use on the day read.", "Lot ID was received on YYYY-MM-DD: it was not inoculated alongside on the day read.", "Lot ID was last used on YYYY-MM-DD: it was not in use on the day read."; "This lot changed since you opened it. Review it and try again."
- **Starting rows**: Procedure and the properties, organisms, strains, incubation and minimums start from the latest check in force of another lot of the same medium. A hidden field names that check, so a newer check recorded meanwhile does not turn rows you left as they came into errors.
- **Effect**: in one transaction the check is stored as **Recorded** with its reference medium, its evaluated results (with each ratio or factor and its minimum) and outcome, the lot's revision rises by 1 and the audit event `reagent.growth_check_recorded` is written with the check. No signature. What a check records, its reference medium included, cannot be edited or deleted, and the database refuses a ratio or factor without a reference medium that is a culture medium; a later check does not replace it.
- A failed check in force blocks release of the lot. A lot with no passing check in force cannot be released either. A quality person who did not record a check sets it aside when the test itself was not valid (see Set aside growth-promotion check).
- Not enforced by this page: which organisms a medium is checked with, the incubation, the inoculum beyond the bounds above, the minimum of each ratio or factor (criteria of ISO 11133 or of the specific method standard, which the software does not hold), a ratio far above 1 and the lot's suitability. They follow the laboratory's procedure.

## Related pages

- Reagent lot record (Cancel returns here; **Growth-promotion checks** and **Growth-promotion results** list them)
- Set aside growth-promotion check and Release reagent lot for use
- [Reagents and standards](/laboratory/reagents/)
