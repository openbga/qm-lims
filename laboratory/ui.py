"""Shared view helpers for the laboratory and stability apps (HTTP only; policy lives in services).

Pages are described as plain data (facts, sections, rows of cells) and rendered by the generic
`ops/*.html` templates, which compose the shared design-system includes.
"""

import re

from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import FieldDoesNotExist, PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html
from django.utils.text import slugify

from core import grids
from core.display import calendar_day
from core.models import AuditEvent, ElectronicSignature
from core.people import person  # noqa: F401 (re-exported: one person display app-wide)
from core.services import require_role
from core.templatetags.ui import when as shown_when

READERS = ("analyst", "reviewer", "quality", "admin", "auditor")

# Sibling lists under one sidebar item, shown as tabs on the overview and every list.
SECTION_TABS = {
    "worksheets": [
        ("Worksheets", "list"),
        ("Planned entries", "plans"),
        ("Checklists", "checklists"),
    ],
    "laboratory": [
        ("Overview", "overview"),
        ("Equipment", "equipment_list"),
        ("Calibrations", "calibration_list"),
        ("Qualifications", "qualification_list"),
        ("Training", "training_list"),
        ("Reagents and standards", "reagent_list"),
        ("Stock items", "stock_item_list"),
        ("Consumables", "consumable_list"),
        ("Contract laboratories", "contract_laboratory_list"),
        ("Resource use", "use_list"),
    ],
    "stability": [
        ("Overview", "overview"),
        ("Protocols", "protocol_list"),
        ("Studies", "study_list"),
        ("Pulls", "pull_list"),
        ("Reserves", "reserve_list"),
        ("Storage", "location_list"),
        ("Excursions", "excursion_list"),
        ("Holds", "hold_list"),
        ("Shelf life", "shelf_life_list"),
        ("Reports", "report_list"),
    ],
    # Sampling's own template pages draw them too (sampling.views.tabs).
    "sampling": [
        ("Lots", "lots"),
        ("Samples", "sample_list"),
        ("Sampling plans", "plans"),
    ],
    "trending": [
        ("Charts", "chart_list"),
        ("Evaluations", "evaluation_list"),
        ("Flora", "flora"),
        ("Product review", "product_review"),
    ],
    # Testing's own pages draw them too (analytical.views.tabs).
    "analytical": [
        ("Tests", "test_list"),
        ("QC batches", "batch_list"),
        ("Investigations", "investigation_list"),
        ("Isolates", "isolate_list"),
    ],
    "monitoring": [
        ("Points", "point_list"),
        ("Routes", "route_list"),
        ("Schedules", "schedule_list"),
        ("Samples", "sample_list"),
        ("Isolates", "isolate_list"),
        ("Excursions", "excursion_list"),
        ("Trend alerts", "trend_list"),
        ("Investigations", "investigation_list"),
    ],
    "cleaning": [
        ("Plans", "plan_list"),
        ("Verifications", "verification_list"),
    ],
    "planning": [
        ("Work list", "work_list"),
        ("Workload", "workload"),
        ("Reminders", "reminders"),
        ("Figures", "figures"),
        ("Reviewed tests", "reviewed"),
        ("Lots and investigations", "quality_figures", ("reviewer", "quality", "auditor", "admin")),
        ("Targets and thresholds", "targets"),
    ],
    "validation": [
        ("Intended use", "use_list"),
        ("Rehearsals", "rehearsal_list"),
        # Periodic reviews hold the audit trail and the account list: the audit trail's readers.
        ("Periodic reviews", "review_list", ("quality", "auditor", "admin")),
        ("Findings", "finding_list", ("quality", "auditor", "admin")),
    ],
}


def section_tabs(request):
    """The section's tabs; a tab with roles is shown only to someone holding one of them."""
    match = request.resolver_match
    held = None
    tabs = []
    for label, name, *roles in SECTION_TABS.get(match.namespace, []):
        if roles:
            if held is None:
                held = roles_of(request.user)
            if not held & set(roles[0]):
                continue
        tabs.append(
            {
                "label": label,
                "url": reverse(f"{match.namespace}:{name}"),
                "current": match.url_name == name,
            }
        )
    return tabs


def access(user):
    require_role(user, *READERS)


def roles_of(user):
    return set(user.groups.values_list("name", flat=True))


class FilterForm(forms.Form):
    """Search plus an optional status choice and further choices (`extra`: {name: (label,
    choices)}); GET-bound so the URL is the whole state."""

    q = forms.CharField(required=False, label="Search", max_length=100)

    def __init__(self, *args, choices=None, extra=None, **kwargs):
        super().__init__(*args, **kwargs)
        if choices:
            self.fields["status"] = forms.ChoiceField(
                required=False, label="Status", choices=[("", "All"), *choices]
            )
        for name, (label, options) in (extra or {}).items():
            self.fields[name] = forms.ChoiceField(
                required=False, label=label, choices=[("", "All"), *options]
            )


def make_filter(request, choices=None, extra=None):
    keys = {"q", "status", *(extra or {})}
    bound = any(key in request.GET for key in keys)
    form = FilterForm(request.GET if bound else None, choices=choices, extra=extra)
    cleaned = form.cleaned_data if bound and form.is_valid() else {}
    return form, cleaned


# --- Cells -----------------------------------------------------------------------------------


def cell(
    text="",
    href=None,
    tone=None,
    numeric=False,
    link_rel=None,
    pill=None,
    sub="",
    code=False,
    critical=False,
    muted=False,
    wrap=False,
    identifier=False,
):
    """One table/fact value. `tone` renders `text` as a status label (text plus glyph; filled for
    the states that must not hide: danger, hold, warning); `pill` (label, tone) adds a status
    label after plain `text` (a clock fact: date, then its state); `code` renders `text` as a code
    chip; `sub` is a muted second line (an attribute of the value, e.g. a name under a code).
    `critical` (a record fact only): the fact that must not hide in its region, shown as a filled
    status label in its tone with `sub` as the detail line; at most one per region.
    `identifier`: the linked text is wholly an identifier (a record number, code, version or
    revision such as `T-12`, `LOT-0001`, `v2`, `SPEC-1 v3`), shown as `a.vr-id-link` in the data
    voice and link colour, on one line unless `wrap` (a label of an identifier and words, such as a
    stability pull); in a row header it is the row's link (`a.vr-row-link.vr-id`) anyway.
    Leave it off for actions, names and sentences."""
    return {
        "text": text,
        "href": href,
        "tone": tone,
        "numeric": numeric,
        "rel": link_rel,
        "pill": pill,
        "sub": sub,
        "code": code,
        "critical": critical,
        "muted": muted,
        "wrap": wrap,
        "identifier": identifier,
    }


def wrap(value):
    return value if isinstance(value, dict) else cell(value)


# Only canonical record numbers are resolved (ASCII digits, no leading zero, fits a bigint); any
# other recorded identifier, such as "007" or a non-ASCII digit, keeps its raw fallback label.
CANONICAL_ID = re.compile(r"[1-9][0-9]{0,17}")


def _result_text(test):
    try:
        return test.reportable_with_unit
    except Exception:  # an unreadable frozen requirement must not break a laboratory page
        return test.reportable_display


def work_labels(pairs):
    """Readable labels for recorded work contexts, keyed by (context_type, context_id).

    Known contexts resolve to the sample reference, the test label with its lot number and sample
    reference (or its stability pull), the QC batch number or the worksheet number and title.
    Unresolvable records keep their raw identifiers. Returns (labels, links, details):
    `details` holds, per resolved test or QC batch, the facts the impact lists show."""
    from django.apps import apps
    from django.db.models import Count

    # Only these recognized context types are resolved, each against one fixed model; any other
    # type keeps its raw identifier. There is no dynamic lookup of arbitrary models.
    pairs = [(kind, str(ident)) for kind, ident in pairs]
    wanted = {}
    for kind, ident in set(pairs):
        wanted.setdefault(kind, set()).add(ident)
    labels = {(kind, ident): f"{kind} {ident}" for kind, ident in set(pairs)}
    links, details = {}, {}

    def canonical(kind):
        return {int(i) for i in wanted.get(kind, ()) if CANONICAL_ID.fullmatch(i)}

    sample_ids = canonical("quality.sample")
    test_ids = canonical("analytical.analyticaltest")
    batch_ids = canonical("analytical.qcbatch")
    worksheet_ids = canonical("worksheets.worksheet")
    if worksheet_ids and apps.is_installed("worksheets"):
        worksheets = apps.get_model("worksheets", "Worksheet").objects.filter(pk__in=worksheet_ids)
        for sheet in worksheets.only("title"):
            key = ("worksheets.worksheet", str(sheet.pk))
            labels[key] = f"{sheet.identifier} · {sheet.title}"
            links[key] = reverse("worksheets:detail", args=[sheet.pk])
    if test_ids and apps.is_installed("analytical"):
        tests = apps.get_model("analytical", "AnalyticalTest").objects.filter(pk__in=test_ids)
        related = (
            "sample",
            "lot",
            "pull__study__lot",
            "pull__timepoint__condition",
            "reassessment__lot",
            "cleaning_sample__verification__version__plan",
        )
        for test in tests.select_related(*related):
            key = ("analytical.analyticaltest", str(test.pk))
            # A test of a stability pull or a reassessment names it where a lot's test names
            # its sample; a cleaning sample's test names the production equipment instead.
            lot = test.subject_number
            where = "equipment" if test.cleaning_sample_id else "lot"
            labels[key] = f"{test.label} · {where} {lot} · {test.material_text}"
            links[key] = reverse("analytical:test_detail", args=[test.pk])
            details[key] = {
                "kind": "test",
                "lot": lot,
                "test_code": test.test_code,
                "state": test.get_state_display(),
                "result": _result_text(test),
            }
    if batch_ids and apps.is_installed("analytical"):
        batches = apps.get_model("analytical", "QCBatch").objects.filter(pk__in=batch_ids)
        for batch in batches.annotate(test_count=Count("tests")):
            key = ("analytical.qcbatch", str(batch.pk))
            labels[key] = f"QC batch {batch.number}"
            links[key] = reverse("analytical:batch_detail", args=[batch.pk])
            details[key] = {"kind": "batch", "tests": batch.test_count}
    if sample_ids:
        sample_model = apps.get_model("quality", "Sample")
        for sample in sample_model.objects.filter(pk__in=sample_ids):
            key = ("quality.sample", str(sample.pk))
            labels[key] = sample.reference
            links[key] = reverse("quality:lot_detail", args=[sample.lot_id])
    return labels, links, details


def work_cell(use, resolved):
    labels, links = resolved[:2]
    key = (use.context_type, str(use.context_id))
    return cell(
        labels.get(key, f"{use.context_type} {use.context_id}"),
        links.get(key),
        identifier=use.context_type == "quality.sample",
    )


def when(moment):
    """Unambiguous timestamp with zone, from the deployment's local time."""
    return timezone.localtime(moment).strftime("%Y-%m-%d %H:%M %Z") if moment else ""


def day(value):
    """Keep ISO for signing, entry and other places that need the original representation."""
    return value.isoformat() if value else ""


def calendar_period(start, end):
    """The two distinct machine-readable dates of a displayed period."""
    return format_html("{} to {}", calendar_day(start), calendar_day(end))


def status(label, tone="neutral"):
    return cell(label, tone=tone)


def critical(label, tone, detail=""):
    """A critical fact's value: the filled status label, with the identifier or detail under it."""
    return cell(label, tone=tone, sub=detail, critical=True)


def external_link(url, label=None):
    """Untrusted external link: validated http(s) at input; never trusted for navigation."""
    if not url:
        return cell("")
    return cell(label or url, href=url, link_rel="noopener noreferrer")


# --- Lists -----------------------------------------------------------------------------------


def paginate(request, queryset, sorts, default):
    """Server-side sort and paging over the whole authorized queryset.

    `sorts` maps a public key to ORDER BY expressions; unknown keys fall back to `default`.
    """
    key = request.GET.get("sort", default)
    descending = key.startswith("-")
    base = key.lstrip("-")
    if base not in sorts:
        base, descending = default.lstrip("-"), default.startswith("-")
    expressions = sorts[base]
    expressions = [expressions] if isinstance(expressions, str) else list(expressions)
    ordering = (
        [e[1:] if e.startswith("-") else "-" + e for e in expressions]
        if descending
        else expressions
    )
    page = grids.paginate(request, queryset.order_by(*ordering, "pk"))
    return page, base, descending


def grid_columns(columns):
    """core.grids.Column for each (label, sort key or None, numeric[, priority]): keys are the
    labels as slugs (saved in users' column layouts, so a label change bumps the grid version);
    the first column is the row identifier and stays shown."""
    return [
        grids.Column(
            slugify(label),
            label,
            asc=key or "",
            desc=f"-{key}" if key else "",
            locked=index == 0,
            css="text-end" if numeric else "",
            priority=rest[0] if rest else "",
        )
        for index, (label, key, numeric, *rest) in enumerate(columns)
    ]


def list_page(
    request,
    *,
    template="ops/list.html",
    title,
    intro,
    noun,
    columns,
    rows,
    page,
    sort,
    descending,
    filter_form,
    new=None,
    empty_body,
    extra=None,
    more=(),
):
    """`columns`: list of (label, sort_key|None, numeric). `rows`: list of lists of cells.
    `more`: names of the filters shown behind More filters (the toolbar keeps at most three
    beside the search)."""
    filtered = any(v for k, v in request.GET.items() if k not in ("page", "per_page", "sort"))
    context = {
        "page_title": title,
        "intro": intro,
        "noun": noun,
        "columns": grid_columns(columns),
        "grid": f"{request.resolver_match.namespace}.{request.resolver_match.url_name}",
        "rows": [[wrap(c) for c in row] for row in rows],
        "page_obj": page,
        "sort": f"-{sort}" if descending else sort,
        "filter_form": filter_form,
        # The toolbar's search box is the q field; the other fields sit beside it.
        "query": (filter_form["q"].value() or "") if "q" in filter_form.fields else "",
        "filter_fields": [field for field in filter_form if field.name not in ("q", *more)],
        "more_fields": [filter_form[name] for name in more],
        "more_open": any(filter_form[name].value() for name in more),
        "filtered": filtered,
        "new": new,
        "empty_body": empty_body,
        "tabs": section_tabs(request),
        **(extra or {}),
    }
    return render(request, template, context)


# --- Records ---------------------------------------------------------------------------------


def history_for(*objs):
    query = Q()
    models = {}
    for obj in objs:
        query |= Q(object_type=obj._meta.label_lower, object_id=str(obj.pk))
        models[obj._meta.label_lower] = type(obj)
    events = list(
        AuditEvent.objects.filter(query).select_related("actor").order_by("occurred_at", "id")
    )
    users = _users_named(events, models)
    for event in events:
        # Show old/new only for changes to an existing record, never whole creation payloads,
        # in the page's words: the field's label, a choice's label and the app's date format.
        # The record revision is the counter shown with the signatures, not a change.
        model = models.get(event.object_type)
        event.changes = (
            [
                (
                    _field_label(model, key),
                    _shown(model, key, event.before.get(key), users),
                    _shown(model, key, event.after.get(key), users),
                )
                for key in sorted(set(event.before) | set(event.after))
                if key != "revision" and event.before.get(key) != event.after.get(key)
            ]
            if event.before
            else []
        )
    return events


def _field(model, key):
    try:
        return model._meta.get_field(key) if model else None
    except FieldDoesNotExist:
        return None


def _field_label(model, key):
    field = _field(model, key)
    label = getattr(field, "verbose_name", None) or key.replace("_", " ")
    return str(label)[:1].upper() + str(label)[1:]


ISO_MOMENT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}")


def _is_account(field):
    return field is not None and field.is_relation and field.related_model is get_user_model()


def _users_named(events, models):
    """{pk: display name} of every account a change of these events names, in one query."""
    ids = {
        value
        for event in events
        if event.before
        for key in set(event.before) | set(event.after)
        if _is_account(_field(models.get(event.object_type), key))
        for value in (event.before.get(key), event.after.get(key))
        if isinstance(value, int)
    }
    if not ids:
        return {}
    return {user.pk: person(user) for user in get_user_model().objects.filter(pk__in=ids)}


def _shown(model, key, value, users=None):
    """A recorded value as the page shows it; the audit trail keeps the raw value."""
    field = _field(model, key)
    if field is not None and field.choices and value is not None:
        return dict(field.flatchoices).get(value, value)
    if _is_account(field) and isinstance(value, int):
        return (users or {}).get(value, value)
    if isinstance(value, str) and ISO_MOMENT.match(value):
        return shown_when(value)
    return _brief(value)


BRIEF_LIMIT = 240


def _brief(value):
    """A long structured value, such as the results frozen with a pull's acceptance, is named
    in the history instead of printed: the page shows it in its own section, the signature
    binds it and the audit trail keeps it in full."""
    if isinstance(value, (dict, list)) and len(str(value)) > BRIEF_LIMIT:
        return f"structured record with {len(value)} entries, kept in full in the audit trail"
    return value


def signatures_for(*objs):
    """The objects' signatures, oldest first, each with `record`: the signed record named as the
    page names it ("Protocol SYN-QA-STAB v1"), not its stored type and number."""
    query = Q()
    names = {}
    for obj in objs:
        query |= Q(object_type=obj._meta.label_lower, object_id=str(obj.pk))
        names[(obj._meta.label_lower, str(obj.pk))] = record_name(obj)
    signatures = list(ElectronicSignature.objects.filter(query).order_by("signed_at", "id"))
    for signature in signatures:
        signature.record = names.get(
            (signature.object_type, signature.object_id),
            f"{signature.object_type} {signature.object_id}",
        )
    return signatures


def record_name(obj):
    """A record as people name it: its kind (the model's verbose name) and its identifier."""
    kind = getattr(obj, "subject_name", None) or str(obj._meta.verbose_name)
    identifier = getattr(obj, "identifier", None) or getattr(obj, "label", None) or str(obj)
    return f"{kind[:1].upper()}{kind[1:]} {identifier}"


def record_page(
    request,
    *,
    identifier,
    title,
    crumbs,
    state,
    facts,
    actions=(),
    sections=(),
    related=(),
    notice=None,
    schedule=None,
    meta=(),
    status_code=200,
    template="ops/record.html",
    extra=None,
):
    """`related` are objects whose signatures and audit history appear on the page. `schedule`
    (a stability study's pulls as a condition by time point grid) is shown before `sections`.
    `meta` is the muted line under the title: (label, value) pairs such as the record revision.
    `template` extends ops/record.html to fill its `record_lead` block (a panel after the
    details) with the page's own context from `extra`.

    The header shows at most one primary action (last) and three others; the rest go under
    More (docs/ui-standards.md)."""
    actions = [a for a in actions if a]
    primary = next((a for a in actions if a["primary"]), None)
    visible = [a for a in actions if a is not primary and not a["more"]]
    rare = [a for a in actions if a is not primary and a["more"]]
    return render(
        request,
        template,
        {
            **(extra or {}),
            "page_title": title,
            "identifier": identifier,
            "crumbs": crumbs,
            "state": state,
            "facts": [(label, wrap(value)) for label, value in facts],
            "primary_action": primary,
            "actions": visible[:3],
            "more_actions": visible[3:] + rare,
            "sections": sections,
            "signatures": signatures_for(*related),
            "history": history_for(*related),
            "notice": notice,
            "schedule": schedule,
            "meta": [(label, value) for label, value in meta if value not in (None, "")],
        },
        status=status_code,
    )


def section(title, columns, rows, empty, note=""):
    """`columns`: list of (label, numeric) or (label, numeric, priority): "low", then "medium",
    give way first when the table does not fit its panel (static/js/app.js), so the record's
    status column stays in view."""
    return {
        "title": title,
        "columns": columns,
        "rows": [[wrap(c) for c in row] for row in rows],
        "empty": empty,
        "note": note,
    }


def action(label, href, primary=False, *, danger=False, more=False):
    """A header action. The header rule (includes/more_actions.html): one primary, the role's
    next step, last; the actions that resolve the record's current state stay visible
    (`danger` for a destructive one: outlined red); `more` puts a rare, corrective or
    administrative action under More."""
    return {"label": label, "href": href, "primary": primary, "danger": danger, "more": more}


def label_action(kind, pk):
    """Print label: the record's label as a PDF the size of the label stock (labels/views.py),
    for whoever may read the record."""
    return action("Print label", reverse("labels:label", args=[kind, pk]))


def refused(note):
    """In place of a header action the server would refuse now: the reason, muted, before the
    other actions (never a button that only leads to the refusal)."""
    return {"note": note, "label": "", "href": "", "primary": False, "danger": False, "more": False}


# --- Forms and signing -----------------------------------------------------------------------


def form_page(request, form, *, title, crumbs, submit, cancel_url, intro="", record=None):
    return render(
        request,
        "ops/form.html",
        {
            "page_title": title,
            "form": form,
            "crumbs": crumbs,
            "submit": submit,
            "cancel_url": cancel_url,
            "intro": intro,
            "record": record,
        },
        status=422 if request.method == "POST" and form.errors else 200,
    )


def run_form(request, form, action_fn):
    """Run a service call for a valid form; domain refusals become form errors, not 500s."""
    try:
        return action_fn(), None
    except ValidationError as exc:
        form.add_error(None, "; ".join(exc.messages))
    return None, form


def sign_page(
    request,
    form,
    *,
    title,
    identifier,
    meaning,
    meaning_text,
    button,
    facts,
    revision,
    cancel_url,
    run,
    success,
    success_url,
    denial="",
    crumbs=(),
):
    """Native signing page. `run(cleaned_data)` calls the signed service transition. A denied
    actor sees the reason and no PIN control; opening the page never signs."""
    context = {
        "page_title": title,
        "identifier": identifier,
        "meaning": meaning,
        "meaning_text": meaning_text,
        "button": button,
        "facts": [(label, wrap(value)) for label, value in facts],
        "revision": revision,
        "form": form,
        "cancel_url": cancel_url,
        "crumbs": crumbs,
        "denial": denial,
    }
    if denial:
        return render(request, "ops/sign.html", context, status=403)
    if request.method == "POST" and form.is_valid():
        try:
            run(form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, "; ".join(exc.messages))
        except PermissionDenied as exc:
            context["denial"] = str(exc) or "This action is not permitted for you."
            return render(request, "ops/sign.html", context, status=403)
        else:
            messages.success(request, success)
            return redirect(success_url)
    return render(
        request, "ops/sign.html", context, status=422 if request.method == "POST" else 200
    )


def impact_columns():
    return [
        ("Used", False),
        ("Work", False),
        ("Lot", False),
        ("Test", False),
        ("State", False),
        ("Reportable result", False),
        ("Tests in batch", True),
        ("By", False),
    ]


def impact_row(use, resolved):
    """One affected use: the work with its lot, test code, state and result, or batch size."""
    detail = resolved[2].get((use.context_type, str(use.context_id)), {})
    batch = detail.get("kind") == "batch"
    return [
        when(use.used_at),
        work_cell(use, resolved),
        detail.get("lot", ""),
        use.test_code if batch else detail.get("test_code", use.test_code),
        detail.get("state", ""),
        detail.get("result", ""),
        cell(str(detail["tests"]), numeric=True) if batch else "",
        person(use.used_by),
    ]


def impact_summary(use, resolved):
    """The same facts as one line of text with the work's link, for the signing page."""
    key = (use.context_type, str(use.context_id))
    detail = resolved[2].get(key, {})
    parts = [resolved[0].get(key, f"{use.context_type} {use.context_id}")]
    if detail.get("kind") == "test":
        parts += [detail["test_code"], detail["state"]]
        if detail["result"]:
            parts.append(f"result {detail['result']}")
    elif detail.get("kind") == "batch":
        parts.append(f"{detail['tests']} test(s)")
    elif use.test_code:
        parts.append(use.test_code)
    return cell(" · ".join(parts), resolved[1].get(key))
