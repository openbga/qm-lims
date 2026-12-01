---
date: 2026-12-01
pr: 91
type: added
impact: high
title: Microbial counts calculated from plates read within their incubation window
area: Testing
link: analytical:test_list
---
A method version can now carry a **Plate count**: the medium, the plates at each dilution, the colony limit of a plate and the incubation temperature and reading window, approved with the version. On a test of such a method, analysts record **Plates into the incubator** with the dilutions, the incubator and its temperature and the medium lot, then **Read** the plates within the window and enter each plate's colonies; the count in CFU/g or CFU/mL is calculated by the harmonised pharmacopoeial plate-count rule and shown with how it was calculated. Plates that give no count are kept with the reason, plates that cannot be read are **Set aside**, and **Correct colonies** keeps the original count.

## Technical notes

- Migrations `catalog.0012_plate_count` (the method version's `plate_count`, changeable only on a draft) and `analytical.0014_plate_sets` (table `PlateSet`, `Observation.plate_set`, and database guards: a plate set is never deleted and ends once; a count names plates of its own test and replicate that were read).
- The plate count is frozen as `oq.plate-count/1` and makes the test requirement `oq.test-requirement/5`; a version with a plate count has no calculation or file import, and its specification lines are counts in CFU/g or CFU/mL.
- New pages `catalog:plate_count_set`, `catalog:plate_count_clear`, `analytical:plates_new`, `analytical:plates_read`, `analytical:plates_set_aside` and `analytical:plates_correct`. Audit actions `method_revision.plate_count_set`, `method_revision.plate_count_cleared`, `plates.started`, `plates.read`, `plates.not_countable` and `plates.set_aside`; a corrected count is `observation.corrected`.
- A test counted on plates takes no typed result, and no contract laboratory result once plates are recorded; whoever put plates in, read them or set them aside is a data author of the test.
