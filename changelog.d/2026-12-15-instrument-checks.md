---
date: 2026-12-15
pr: 220
type: added
impact: high
title: Check instruments between calibrations
area: Laboratory
link: laboratory:equipment_list
---
On an equipment record, quality can set check points, an interval and whether a missing check prevents use. A second quality person approves each version, and analysts see checks due in **Reminders** and on their dashboard. **Record check** accepts typed and connected readings, takes the instrument out of service on failure and keeps the original when a reading is corrected.

## Technical notes

Migration `laboratory.0019_instrument_checks` adds check versions, checks and original device readings. The bench records the approved version, entry and due date with equipment use. Instruments without an approved check keep their existing rules.
