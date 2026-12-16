---
date: 2026-12-14
type: added
impact: medium
title: Keep notation and checksums with cited worksheet records
area: Worksheets
link: worksheets:list
pr: 211
---
On a free-form entry, cite a structure record and copy its notation with the name of the format. You can add your site’s SHA-256 checksum to a structure or archive reference. Check the details against the original at your site. Each correction stays visible for review.

## Technical notes

Apply `worksheets.0006_cited_copies` and update all workers before entering these details. Empty fields stay outside the signed submission so earlier entries remain reviewable. The system saves the supplied text without parsing the notation, retrieving a file or comparing its contents.
