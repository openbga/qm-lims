---
date: 2026-12-14
type: fixed
impact: high
title: Prevent cancellation of a lot recorded as used in manufacturing
area: Lots
link: quality:lot_list
pr: 204
---
Quality can no longer select **Cancel lot received in error** while a manufacturing batch lists the lot as used. This check also applies if the signing page was already open. Use **Trace shipments** on the lot to check the source document and withdraw a material link only if it was recorded in error.
