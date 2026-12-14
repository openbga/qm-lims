---
date: 2026-12-14
type: added
impact: high
title: Check the identity of each sampled container before QC release
area: Sampling
link: sampling:lots
---
Resolve a hold on the requirements before collecting samples or assigning tests. Individual samples already recorded keep their sources. Mark a specification test **For each sampled container** and use **Record sampling** to give each individual its own label, quantity and storage. On narrow screens, long lot, sample and container identifiers wrap within the testing page. **Assign container tests** adds missing tests, and QC release waits for the required containers and all their reviewed conforming results. The certificate shows one result with the count and any validated procedure reference.

## Technical notes

- Test assignment checks the analyst role again after locking the account. If the role changed while the request waited, neither individual nor lot tests are created.
- Apply `catalog.0019_container_identity` and `sampling.0009_container_identity` with their merge migrations `catalog.0020_merge_container_identity` and `sampling.0010_merge_container_identity`. Existing approvals and assignments keep their original hashes. Plan versions allowing composites need a maximum size before they can record a blend.
- Marked test requirements use `oq.test-requirement/8` with `per_container: true` and the underlying `result_schema`. Payloads missing either field are unsupported. The signed disposition records the counted containers and any supplementary composite results separately. The lot export includes the sample sources.
- In `oq.certificate-data/1`, marked lines carry a `container_summary` and the individual `reviews`. An information-only scope shows the count without claiming conformity. A supplier statement or composite cannot replace an individual result. A single stability pull or reassessment cannot provide the required individual evidence.
