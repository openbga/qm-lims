---
date: 2026-12-14
type: added
impact: high
title: Select inspection plans by lot size and sign changes of severity
area: Sampling
link: sampling:lots
---
Quality can approve single or double inspection plans for each lot-size band on a specification. On a held lot, **Select inspection** confirms the whole item count and records a signed choice of normal, tightened or reduced inspection under the site procedure. Analysts use **Record sampling** for a signed inspection and wait for quality to check any corrected receipt.

## Technical notes

- Apply catalog migration `0019_attribute_inspections` before authoring schemes. The new `oq.attribute-scheme/1` shape resolves to the existing `oq.stage-table/4` count contract. Existing fixed plans and signed versions keep their content and hashes.
- **Add sample** cannot create an unlinked sample on a held assignment or a signed lot-size inspection. A receipt correction holds sampling and test assignment until quality resolves the inspection.
- Anyone who signs an inspection selection cannot release or reject that lot, even after the selection is replaced. Both signing pages explain the refusal before requesting credentials.
- Each `lot.inspection_selected` event links an immutable decision to a signature with meaning `inspection_selected`. The lot assignment carries `oq.lot-inspection/1` evidence for each source. The complete lot record includes the decisions.
- The optional `inspections` array in `oq.certificate-data/1` mirrors the printed bands and selections. A scoped certificate omits other scopes and the `applied` flag.
- A series follows signed decisions by source, specification version and test. The site supplies the plan values and switching rules. No automatic switching is applied. A population or source change after testing begins holds further inspection and release.
