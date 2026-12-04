---
date: 2026-12-04
type: added
impact: high
title: Keep reserve samples in storage locations, examine them yearly and sign their disposal
area: Stability
link: stability:reserve_list
pr: 111
---
Reserve samples are now kept in a register of storage locations (**Stability › Storage**). From a reserve's record, analysts and quality record a **Move**, a **Withdraw** with its purpose and the yearly **Record examination**, and the record shows where the reserve is, what is left and whether it meets the minimum; evidence of deterioration places an investigation hold. Once every retention obligation and hold has cleared, a quality person who recorded none of the obligations signs **Dispose of**.

## Technical notes
- Migration `stability.0008_reserve_custody` adds the `StorageLocation`, `ReserveCustody` and `ReserveExamination` tables. It also gives `ReserveSample` a `location`, an `examination` choice with its basis, and `state`, `revision` and disposal columns. Existing reserves keep their place as text and are examined yearly, so those retained over eleven months ago show as due at once; quality changes a reserve's plan with **Change examination plan**.
- Database guards: what a reserve retained is fixed, and only a retained reserve advances its revision or is disposed of, once. Custody records and examinations are append-only and go only to a retained reserve. A withdrawal must state what is left after every withdrawal. A storage location changes only when it is retired, and not while it holds a retained reserve.
- New audit actions are `storage.recorded`, `storage.retired`, `reserve.moved`, `reserve.withdrawn`, `reserve.examined` and `reserve.examination_changed`. The disposal is signed with the meaning `disposed` and freezes `disposal_basis` (`oq.reserve-disposal/1`): the obligations and holds as they stood.
- The lot record export adds the sections `reserve_custody` and `reserve_examinations`, and lists the storage locations they name.
