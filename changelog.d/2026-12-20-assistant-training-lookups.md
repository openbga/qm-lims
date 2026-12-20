---
date: 2026-12-20
type: added
impact: medium
title: A connected AI assistant can look up a training record or a qualification by its exact identifier
area: Account access
link: assistants:access
pr: 256
---
**Assistant access** has two more look-ups, **Training records** and **Qualifications**, each off until an administrator signs it on. With them on, a connected assistant gives the exact identifier of a training record (**TRN-** and a number) and receives the identifier, the kind (such as **Read and understood** or **Assessment of competence**), the state (**Awaiting acknowledgement** or **Acknowledged**) and the link to the training page. Or it gives the exact identifier of a qualification (**QUAL-** and a number) and receives the identifier, the type (**Person** or **Equipment**), what it qualifies for (such as **Performing the work** or **Reviewing results**), the state as the qualification list shows it that day (**Approved**, **Expiring soon**, **Approved, starts later**, **Awaiting approval**, **Expired** or **Revoked**) and the link to the qualification page. Neither returns the trainee or the person or instrument qualified, the activity or method, the outcome, the trainer, the dates, the scope or the evidence. **Acknowledged** does not say that the trainee was found competent. The look-ups read only what the person's own training and qualification pages show. An unknown identifier gives the same not-found answer as a record the person may not open. **Assistant calls** records each look-up without the identifier asked for. With these, every planned look-up group is available. The settings for classes of fields are still to come.

## Technical notes

- New MCP tools `find_training_record` (argument `identifier`, 1 to 22 characters, `TRN-` and a canonical record number; structured result `identifier`, `kind`, `state`, `url`) and `find_qualification` (argument `identifier`, 1 to 23 characters, `QUAL-` and a canonical record number; structured result `identifier`, `type`, `qualified_for`, `state`, `url`). `tools/list` offers each only while its group, `training_records` or `qualifications`, is in `AssistantAccess.lookups`. Both apply `laboratory.ui.access`, the rule of the staff training and qualification pages. The qualification state is computed by `laboratory.views.qualification_status` on the staff pages' clock. An approved qualification that starts later is named **Approved, starts later**, as the list's Status filter names it, without its first day. Not-found answers, schema errors and the record of calls behave as for `find_trend_evaluation`. No migration: the groups are new allowed values of the existing setting.
