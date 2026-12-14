---
date: 2026-12-14
type: fixed
impact: low
title: Record a sample immediately after a demonstration reset
area: Sampling
link: sampling:lots
pr: 180
---
The first time shown in **Record sampling** now falls within the new demonstration plan. Previously, using the suggested time in the first minute could produce a message that the plan was not yet effective.

## Technical notes

New synthetic profiles from `seed_qc_profiles` take effect at the start of the current minute. Existing profiles, signature times and checks on the sampling time stay unchanged.
