---
date: 2026-12-11
type: fixed
impact: low
title: Date and date-time pickers keep their calendar, arrows and typed time
area: Whole application
pr: 149
---
Opening a date or date-time picker a second time now shows the full calendar grid with the current date selected. Clicking **Done** or pressing Enter in the **Time** box without choosing a day keeps the picker open with the typed time and asks to pick a day in the calendar, and changing the year or month keeps the previous and next arrows visible.
