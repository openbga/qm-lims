# UI standards

These are the OpenBGA QM LIMS house rules. The shared components (`core/templatetags/ui.py`, `templates/includes/`) and `static/css/app.css` are the implementation reference. Rules marked *enforced* are checked by tests; rules still pending in those tests switch on as pages move onto the components.

## Components and theme

The product name is **OpenBGA QM LIMS** on the sign-in page, in browser titles, documentation, the application footer and newly issued certificates. The top-left workspace brand shows the same full name, which on a phone shows only **QM LIMS** visually (the prefix stays in the accessible name). Always keep the **OpenBGA** prefix in primary brand lockups; **QM** is the product token (quality management) and the scope stays manufacturing quality control. Use spaces in the display name and the lowercase hyphenated slug `qm-lims` in repository and project URLs. The presentation wordmark reads **OpenBGA QM LIMS**. The shared mark combines a certificate sheet with a leaf-shaped folded corner, in the existing teal and green palette. Existing issued PDF bytes retain their original branding. The repository is [openbga/qm-lims](https://github.com/openbga/qm-lims).

Bootstrap is the component library. Use the inherited `--vr-*` tokens mapped to Bootstrap variables; the retained prefix is a compatibility choice, not product branding. Use the local pinned assets and retained vendor notices. New pages must not invent a second control, dialog or table framework. No template-specific colours, inline styles or utilities that bypass light/dark theme tokens. Print uses a legible light theme.

| Page type | Header and navigation | Main content |
|---|---|---|
| List | Sidebar label is page title; one `New <thing>` action | Search/filter toolbar, authorized server-side sorting/paging, table and count |
| Record | Breadcrumbs, record ID, textual status, key facts and next action | Related evidence, observations, history and signature manifestations |
| Form/action | Same action wording as opener; full-page fallback | Labelled groups, explicit units, inline errors and submit/cancel row |
| Entry grid | Wide accessible form, clear sample/test identity | Exact values, units/limits, validation by row, sticky actions when useful |
| Overview | Work queues linking to filtered lists | Actionable counts and clear empty states |
| Document | Breadcrumbs and version identity | Preview of issued content, download/version/amendment controls |

One destination has one navigation home. Mark exactly one current sidebar item on its lists, records and actions; account pages may mark none. Breadcrumbs belong on record/action/document pages, not lists. Cross-links belong beside the evidence they reference. Build pages from the shared components before writing markup of your own. Use the OpenBGA QM LIMS name and mark throughout, with manufacturing QC imagery and terms.

Show menu destinations according to the signed-in user's explicit roles and the destination's read permissions. Combine multiple roles, retain read-only destinations and hide empty sections. Accounts without a recognized role keep account guidance and credential access. Menu visibility never replaces server authorization for a page or action.

Sibling list and overview pages put section navigation above the page header, in one consistent
position independent of title length, descriptions, datelines, messages or available actions.
Keep those links on one horizontally scrollable row when space is limited, including beside
the documentation panel. The current link stays visible and its emphasis must not change link
widths. Use page links with `aria-current`, not widget tabs for full-page navigation. Align page
actions with the heading and place supporting descriptions below that row; allow long text and
controls to wrap without clipping. List filters share field widths, labelled controls and a
wrapping action group, with one field per row on phones.

Every page ends with the shared application footer (`includes/app_footer.html`): product name, licence and the **Source code** link required by AGPL-3.0 section 13. It sits outside `<main>`.

Keep sign-in's manufacturing illustration separate from the shared notebook form. Its morning and dusk variants follow the selected theme, while the form, controls and footer retain shared tokens. Hide the decorative scene on narrower screens so fields, validation and account guidance have the available width; keep essential instructions and controls outside the artwork.

## Lists and forms

Tables expose identity first, status nearby, numbers aligned with units in headings, unambiguous dates and actions last. The server filters, sorts and paginates the entire authorized queryset. Column presentation (which columns show, their order) is the user's, saved per account on the server; it never filters, sorts or hides data from the server's answer. Filters preserve input and have an explicit clear action. Show empty, filtered-empty, denied, failed and successful states with useful next actions; never show a blank table as the only explanation.

On pages that use the [staff display formats](operations.md#staff-display-formats), apply them to calendar dates and exact numbers at display time. Keep unformatted values in links, form controls and `datetime` attributes. The shared dateline uses the same laboratory day for the weekday, date and ISO week. The list footer formats visible counts and page numbers only. In list and record cells, use the `calendar_day` template filter or call `calendar_day` or `calendar_period` from `laboratory.ui` for typed calendar dates. Use `local_calendar_day` only when a list shows the local day of an aware timestamp. Keep ISO dates in signing summaries, original evidence and form controls. Never parse user text to apply a display format.

Forms use Django validation with escaped values and CSRF. Preserve nonsecret input after errors; never repopulate a PIN. Labels are visible and associated with controls. Required status, format and units are explicit. Link error summaries to fields; do not rely on colour alone. Full-page forms remain usable without JavaScript. HTMX responses preserve focus and messages, and must not hide server errors. Dedicated data-entry forms may open in the one shared form dialog; never build modal infrastructure per module.

## Signing and review

| Element | Required behavior |
|---|---|
| Context | Show record ID and exact revision, proposed transition and human-readable signing meaning |
| Identity | Show the current individual signer; changing identity requires a new authenticated session |
| Credential | Label `Signature PIN`; masked entry, numeric input hint, no stored/autofilled value in page markup |
| Consent | Explicit `Sign and review` / `Sign and approve` / `Sign approved` action; opening a dialog never signs |
| Reason | Capture the transition reason when required; distinguish review comments from credential input. Every signing form asks in one order: its own fields, the reason, then the signing username and the PIN (`core.forms.SigningFieldOrder`) |
| Failure | Preserve safe input, clear PIN, explain invalid credential, lockout or stale revision without silently retrying |
| Keyboard | Focus enters the dialog, stays within it, and returns to the opener; Escape/Cancel has no mutation |
| Manifestation | Display signer, meaning, timestamp and bound revision beside the signed record/history. Show the laboratory time zone and the UTC offset at signing for non-UTC sites. Keep the full instant in the time element. |

Before rendering an action or signing form, check the role, state, authorship and prerequisites already known on GET. Explain an unavailable action and return to its record or review page before requesting a PIN. Reuse domain predicates without mutating evidence; the submitted action must still revalidate current authority and state under its transaction locks.

The signing component is a view of a server-enforced transition. Never offer self-review or suggest that an administrator can bypass independence. A record changed since the dialog opened must require renewed review and PIN entry. Audit review shows actor, action, old/new values, reason and timestamp; distinguish inspecting history from formally recording a review. PINs and hashes never appear in history or exports.

## Language and accessibility

Use sentence case and one term per concept. `New <thing>` creates, `Record` adds an observation, `Change` changes a controlled state, `Correct` preserves a prior record with a reason, and `Cancel` exits without saving. State what a decision means: `QC disposition` does not mean manufacturer release. Describe compliance-supporting controls without claiming certification.

Use semantic headings, real buttons for actions and links for navigation. Provide visible focus, sufficient contrast in both themes, text with status colour, labelled icon-only controls and accessible modal behavior. Keep dense tables readable at normal zoom; allow horizontal table scrolling instead of clipping data. Test the real journey at desktop and narrow widths, with keyboard navigation, validation errors, denied permissions and a failed signing attempt.

In the collapsed sidebar, each link keeps its accessible name and shows its label on keyboard focus and hover. Expanding the sidebar closes that tooltip and clears its description from the link. Keep the visible and accessible labels of a control in sync when it changes state. See [Preparing staff interface messages](../CONTRIBUTING.md#preparing-staff-interface-messages).

Page documentation opens from the end of the top bar in the shared `pagedocs` panel, opposite the sidebar. In English it opens on the right. When someone opens help, focus the article heading once it loads unless they have already moved focus elsewhere. Long field and action labels in the panel must wrap within the narrowest width. A documented page opens with a summary, Common tasks and Good to know; the reference sections follow collapsed, with a filter. Inside the form dialog the panel documents the form shown there. Keep field help on forms and page-level explanations in `docs/pages/`, written with the [document-page skill](../.agents/skills/document-page/SKILL.md); avoid separate per-page help modals. The panel follows navigation and remembers open state and width. On narrow screens the open panel covers the page, and the covered page leaves the keyboard order until the panel closes.

The last group in the top bar holds the global utilities in reading order — **What's new** (with the count of changes since the user last looked), theme, the signed-in user, sign-out and page documentation. From tablet width the signed-in user shows with their laboratory roles; on phones that line opens the Account section of the menu. On phone widths, the top bar shows Menu as a labelled icon, reserves room for What's new, theme, sign-out and page-documentation controls (the What's new count sits on its icon), and truncates only the brand text if needed. Verify the shell in Linux Chromium as well as the local browser: system-font metrics must not push controls outside the viewport. Do not mask layout overflow with page-wide clipping.

## Tokens

Every colour, length, size, weight, line height, radius, shadow and layer comes from the `--vr-*` tokens defined once at the top of `static/css/app.css`, with a light, a dark and a print palette (*enforced*: `tests/test_css_tokens.py` refuses colour literals and px/rem lengths outside the Tokens section and in the other first-party stylesheets; an element's own width or height is the allowed exception). Scales:

| Scale | Tokens | Use |
|---|---|---|
| Space | `--vr-space-0-5` … `--vr-space-20` (0.125–5rem) | margins, padding, gaps, offsets |
| Font size | `--vr-font-size-1` … `-9` (0.75–2.1429rem) | 2 labels and panel titles, 4 tables and buttons, 5 body and fields, 8 dialog titles, 9 page title |
| Weight | `--vr-font-weight-regular`, `-medium`, `-semibold`, `-bold`, `-heavy` | heavy for page, dialog and panel titles |
| Line height | `--vr-line-height-tight`, `-snug`, `-base` | |
| Radius | `--vr-radius-xs`, `-sm`, `-tag`, `--vr-radius`, `-lg`, `-menu`, `-xl`, `-dialog`, `-main`, `-pill` | lg controls, xl panels, dialog dialogs, pill status |
| Lines | `--vr-border-width` (`-md`, `-lg`, `-xl`), `--vr-focus-width`, `--vr-focus-offset` | |
| Shadow | `--vr-shadow-panel`, `-raised`, `-dialog`, `-button`, `-scroll-top`, `-scroll-bottom` | none in print |
| Layer | `--vr-z-below` … `--vr-z-skip` | one ladder around Bootstrap's own layers |

Bootstrap's semantic colours (`primary`, `secondary`, `info`, `success`, `warning`, `danger`, with their `-rgb`, `-text-emphasis`, `-bg-subtle` and `-border-subtle` forms, buttons and table rows) are mapped onto the status tones, so a Bootstrap class never shows a stock colour. Muted text is `.vr-muted`, the only way. One family is used on screen, Archivo (vendored, OFL), with a data voice of tabular, slashed-zero figures for identifiers, dates, counts and results; its ascent and descent are corrected once at `@font-face` so labels centre. Separation is by surface colour, never by lines: the only lines are field outlines, checkbox edges, focus rings, the invalid outline, the file drop zone and the QC flow line. One accent, petrol, marks the action, the current place and the flow; status is a tinted pill with its icon and text. Signing keeps its own solid band.

Identifiers (test, lot, sample, investigation, certificate and register numbers, codes) are in the data voice wherever they appear, linked or not, so `0` and `O` stay distinct and `INV-1` never breaks at its hyphen. An identifier that is not a link is `.vr-id`: bold, in the strong text colour, on one line. A linked identifier keeps those figures and that weight and takes the link colour (petrol in both themes), underlined on hover like any link: in a table's first column it is the row's link, `a.vr-row-link.vr-id`, which also highlights the row; everywhere else (page text, notices, facts, lists and other table cells) it is `a.vr-id-link`, which stays on one line like `.vr-id`, keeps the punctuation after it on its line, and is regular weight inside a table, where only the row's link is bold. A label made of an identifier and words, such as a stability pull (study · time point), adds `.text-wrap` so it breaks at its spaces. A value built with `laboratory.ui.cell` whose linked text is wholly an identifier takes `identifier=True` (with `wrap=True` for such a label). Links whose text is a sentence, a name or an action, breadcrumbs, tabs, menu items and `{% code %}` chips stay as they are. Every link in a table's first column (`<th scope="row">`) is `a.vr-row-link`, with `.vr-id` when it holds the row's identifier (a number, code or version); the generic value `ops/_cell.html` renders it when included there with `first=True`; a name there (a work queue, a figure) is `a.vr-row-link` alone and regular weight.

## Components

Pages are built from the components of `{% load ui %}`: each is a tag with keyword arguments and a context of its own (no page variable leaks in). The tags and their parameters are documented at the top of each `templates/includes/<name>.html`. Use the component, never its markup: panels (`panel`, `panel_section`), notices (`notice`, `messages`), list states (`list_results`, `empty_state`), `pagination`, `grid_toolbar`, `sort_header`, `status`, `fact`, `page_meta`, `breadcrumbs`, `section_tabs`, `history_panel`/`history_item`, `form_page`, `form_actions`, `field`, `form_errors`, `required_note`, `post_button`, `confirm_dialog`, `more_actions`, `record_layout`, `signature_list` and the shell pieces. Form controls render through the shared Django widgets: no browser-default select, date or file control (*enforced*: `tests/test_controls.py`).

*Enforced* by `tests/test_ui_standards.py`: no inline style or `<style>`, no colour literal and no unthemed colour utility in templates; status labels and breadcrumbs only through their components. Also refused: hand-written cards, alerts, list states, history, `<dt>` facts, page meta, pagination, toolbars and action rows; raw `<input>`/`<select>`; `as_p`; POST forms without `novalidate`; plain includes of a component; a page's own `<h1>` or emptied page header; more than one primary action in the header; an anchor that can render with `.vr-id` but without `.vr-row-link` (`.vr-id` paints in the text colour; elsewhere a linked identifier is `a.vr-id-link`); a link in a row header (`<th scope="row">`) that can render without `.vr-row-link`, including `ops/_cell.html` included there without `first=True`. These two rules read every `{% if %}` branch of a start tag and every anchor of the cell, unquoted values and template tags holding `>` or quotes, and only the `class` and `scope` attributes themselves (`scope` in any case). Also refused: a linked `laboratory.ui.cell` whose text is plainly an identifier (`.number`, `.code`, `.identifier`, `.reference`, `.asset_id`, `f"v{…}"`, `f"T-{…}"`) without `identifier=True`. `e2e/test_identifier_links.py` checks in both themes that `a.vr-id-link` paints with a slashed zero in the link colour, that a comma or full stop after it never starts a line at 320 to 430 px, and that hovering a row-link row fills its first cell.

## Icons

Icons are Bootstrap Icons only, copied verbatim from the pinned release into the sprite `static/img/icons.svg` and drawn through `{% icon %}` or, in scripts, `window.vrUi.icon` (*enforced*: `tests/test_icons.py`). No inline SVG, invented glyph or CSS-drawn shape stands in for an icon; the brand mark and the sign-in illustration are files. An icon is decorative: the text beside it, or a visually hidden label, carries the meaning.

## Panel spacing and alignment

Spacing inside panels is defined once: every panel body insets its content by `--vr-panel-inset`, and stacked blocks inside it are `--vr-stack` apart. A table runs edge to edge only as a table panel's own body, with its first and last columns at the inset. Key facts sit on an aligned grid. `e2e/test_panel_spacing.py` fails when text or a control comes closer to a panel's edge than the inset.

Labels sit vertically centred in buttons, navigation items, status labels and table cells. A typeface whose capitals sit off-centre is corrected once, by its ascent and descent overrides at `@font-face`, never by per-component nudges (`e2e/test_alignment.py` measures the ink).

Scrollbars are thin and inset, so a thumb never touches the neighbouring panel; the navigation's scrollbar appears while the pointer or focus is in it.

## Lists, dialogs and notices

Lists fit 1280 and 1440 pixel windows without sideways scrolling, also beside the open help drawer. When a table would not fit its own panel, columns marked low priority give way first, then those marked medium; the table's width decides, not the window's. The user can show them again under Columns, and that choice is saved for their account. Rows stay within two lines; a shortened value ends in an ellipsis and keeps its full text in a tooltip and for assistive technology.

Every form opens in the shared form dialog over the page it was opened from, with the same view, permissions and validation as its full page (`core/form_surfaces.py` lists each form route with its size and roles; `tests/test_form_dialog.py` refuses a form route that is neither listed nor explained). A form inside a record or list page opens there too (`{% form_page dialog="…" %}`). Sizes follow the fields: small, one column of a few fields; medium, two columns; large, wide forms and tables of inputs. Its action row is the dialog's sticky last element; the page header's actions move into the dialog header; history never shows inside the dialog; closing with unsaved changes asks in a confirmation pop-up; Escape inside an open list or picker closes that control, not the dialog, and Escape while the form loads closes it once ready. The page under any dialog dims and softens (not where reduced transparency is asked for). Opened by its address or without JavaScript, a form is its own page, on one panel at the reading width.

Signing opens in the form dialog too: the signature card fills the dialog, and the username, PIN and reason are entered afresh for every signature with every check on the server. A signing page opened by its address keeps its own signature dialog (`static/js/signature-dialog.js`).

There are no toasts. The result of an action is a notice where messages appear on the page; a failed background request says what happened in the same place and keeps the user's input.

