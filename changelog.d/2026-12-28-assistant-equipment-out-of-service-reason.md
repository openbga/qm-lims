---
date: 2026-12-28
type: added
impact: medium
title: A connected AI assistant can read why an instrument is out of service
area: Account access
link: assistants:access
---
While **Text that people wrote** is allowed under **Assistant access**, the **Equipment** look-up also returns the reason an instrument was taken out of service, as **History** on the equipment page shows it. A person wrote it, or the application did after a failed calibration, check or device reading. An instrument in service has none. Who took it out and when, the reasons of earlier times and the assessment signed with a return to service are not returned. The class is off until an administrator signs it on; if it is already on in your laboratory, the reason is returned from the next call without a new signature. It can name people, lots and suppliers and quote results, also while the classes for those are off, and whoever runs the assistant then holds it, so check first that your laboratory may share it.

## Technical notes

- With the class `written_text` on, `find_equipment` adds `out_of_service_reason` to the structured result. It is null unless the fitness is Out of service. The output schema in `tools/list` always declares it as an optional property. No migration.
