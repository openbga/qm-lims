---
date: 2026-12-28
type: added
impact: medium
title: A connected AI assistant can read why a supplier's qualification was revoked
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Suppliers** look-up also returns each revoked qualification of the supplier with its identifier, its staff page and the reason quality signed, as **History** on the qualification page shows it. That includes a qualification revoked by a comparison that was not confirmed. A supplier with a revoked qualification can hold another one in force, and the state in the answer is still the best one. Whatever the state, supplier results can be on hold under every qualification until a comparison is confirmed: the answer does not say so, the supplier page does. The material and tests it covered, who signed and when are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the revoked qualifications are returned from the next call without a new signature. The reasons can name people, suppliers and lots and quote results, also while the classes for those are off, and whoever runs the assistant then holds them, so check first that your laboratory may share them.

## Technical notes

- With the class `written_text` on, `find_supplier` adds `revoked_qualifications` (rows of `identifier`, `reason` and `url`, first revoked first, at most 50 to a page), `page` and `next_page` to the structured result, and takes an optional `page` argument. Without the class it has one page. The output schema in `tools/list` always declares them as optional properties. With or without the class, the description of the tool now says that supplier results can be on hold. No migration.
