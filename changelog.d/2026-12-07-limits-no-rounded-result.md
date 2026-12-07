---
date: 2026-12-07
type: fixed
impact: low
title: Refuse numeric limits that no rounded result can meet
area: Specifications
link: catalog:specifications
pr: 118
---
A numeric test whose limits leave no value at the precision its results are rounded to, such as more than 95.0 and less than 95.1 at one decimal place, is now refused when it is added to a draft specification version and again at approval. Under guarded acceptance the same check applies to the limits moved inside by U.

## Technical notes
- Requirements already frozen on lots are not checked again: the `oq.test-requirement` contract is unchanged.
