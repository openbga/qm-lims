---
date: 2026-12-13
type: fixed
impact: low
title: Rows per page keeps every other filter, and two lists on one page keep their own labels
area: Whole application
pr: 156
---
Changing **Rows per page** under a list now keeps its filters and search, and on a page with two lists, such as **Targets and thresholds**, the other list's page and rows per page. Where one page has two lists, each **Rows per page** label now belongs to its own list.

## Technical notes

- The rows-per-page form's hidden inputs come from `QueryDict.lists()` in `core.templatetags.ui.pagination_values`, not from `request.GET.lists` in the template. A query parameter named `lists` used to shadow that method: an empty value dropped every other kept parameter, and a non-empty one could stop the page from rendering.
- The rows-per-page select of a prefixed list (`core.grids.paginate(..., prefix=...)`) has the id `per-page_<prefix>-<noun>`, where the prefix keeps `a`–`z` and `0`–`9` and writes every other character as `_<hex code point>_` (`A` becomes `_41_`), so prefixes that differ only by case keep distinct ids. An unprefixed list keeps `per-page-<noun>`. The label takes its `for` from the field.
- `{% pagination %}` takes an optional `label` for its navigation landmark, and `{% list_results %}` passes `pager_label` to it; without one the landmark is still named `<Noun> pages`.
