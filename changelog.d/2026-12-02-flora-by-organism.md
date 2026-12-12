---
date: 2026-12-02
type: added
impact: high
title: See the flora by organism across monitoring samples and lots' tests
area: Trends
link: trending:flora
pr: 101
---
The new **Flora** tab under **Trends** counts the isolates of monitoring samples and of lots' tests found in a period by what each one's current identification names, with the count of the period before, the day each organism was first found (marked **New in this period**), the areas and materials it was found in and how many identifications await review. Filter by source, area, classification, material, level, cell form or status, export the table as CSV, and open an organism to see every isolate of it. An isolate's page now shows **Same organism**: how many other isolates of its organism were found in the last 12 months, linked to them.

## Technical notes

- New read-only pages `trending:flora` and `trending:flora_organism` (the organism in the address, for example `/trends/flora/species:staphylococcus:epidermidis/`) for analysts, reviewers, quality, admin and auditors. They write nothing, the CSV exports included. No migration.
