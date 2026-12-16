---
date: 2026-12-15
pr: 223
type: added
impact: high
title: Record maintenance and repairs in the equipment log
area: Laboratory
link: laboratory:equipment_list
---
Open an instrument to see its calibrations, checks, maintenance, repairs, service changes and uses in time order. Analysts and quality can record the work and performer, attach a service report and require a later passing check or an independently accepted passing calibration before use. A correction keeps the original entry. Quality can also record the manufacturer, model and serial number separately from the connected device’s serial number.

## Technical notes

Apply `laboratory.0020_equipment_log`. Service reports count toward the shared file limit. Laboratory archives include the chronological log and original service reports. Use the new checker for `oq.laboratory-archive/3` and for version 4 with `--equipment-uses`. It also reads versions 1 and 2.
