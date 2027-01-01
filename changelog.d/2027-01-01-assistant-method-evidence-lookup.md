---
date: 2027-01-01
type: added
impact: medium
title: A connected AI assistant can look up a method evidence record by its exact identifier
area: Account access
link: assistants:access
---
**Assistant access** has one more look-up, **Method evidence**, off until an administrator signs it on. With it on, a connected assistant gives the exact identifier of a method evidence record (**MEV-** and a number) and receives the identifier, the code of the method, the state (**Draft**, **Approved** or **Withdrawn**) and the link to the page of the record. While **Text that people wrote** is allowed too, it also receives the **Conclusion** and the **Statement of suitability**. **Approved** does not say that the method is suitable: a record can conclude **Not suitable**. The statement can name people, suppliers and lots and quote results, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- New MCP tool `find_method_evidence` (argument `identifier`, 1 to 22 characters, `MEV-` and a canonical record number; structured result `identifier`, `method_code`, `state`, `url`, and with the class `written_text` also `conclusion` and `statement`). `tools/list` offers it only while the group `method_evidence` is in `AssistantAccess.lookups`, and its output schema always declares the last two as optional properties. It applies the rule of the staff method evidence pages. An unknown identifier gives the same not-found answer as a record the person may not open. No migration: the group is a new allowed value of the existing setting.
