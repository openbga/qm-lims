---
date: 2026-12-14
type: fixed
impact: high
title: Keep whole-lot inspections separate from container tests
area: Specifications
link: catalog:specifications
pr: 210
---
**Add test** and specification approval now refuse a lot-size inspection marked **For each sampled container**.
Use separate lines to avoid repeating the whole lot’s sample count for every container.
Fixed single and double sampling plans can still apply to each container.
