"""Pages of the flora by organism: the summary of the organisms found in a period and every isolate
of one organism (HTTP only; what they read is ``trending.flora``). Both read only: showing or
exporting them changes nothing."""

from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import StreamingHttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods

from analytical.isolate_views import tested_for
from analytical.models import Isolate as LotIsolate
from analytical.models import IsolateIdentification
from core import grids
from core.exports import csv_stream
from core.services import require_role
from laboratory.organism_ui import current_map, isolate_state
from laboratory.ui import cell, day, grid_columns, wrap
from monitoring.forms import line_title
from monitoring.models import Identification as MonitoringIdentification
from monitoring.models import Isolate as MonitoringIsolate
from monitoring.models import Limits, Point

from . import flora, review, services
from .flora import LOTS, MONITORING, Filters
from .forms import FloraForm
from .views import trend_tabs

TITLE = "Flora"
NEW = ("New in this period", "info")
SUMMARY_COLUMNS = [
    ("Organism", "organism", False),
    ("Isolates", "isolates", True),
    ("Previous period", "previous", True),
    ("First found", "first", False),
    ("Last found", "last", False, "low"),
    ("Areas", None, False, "medium"),
    ("Materials", None, False, "medium"),
    ("Monitoring", None, True, "low"),
    ("Lot tests", None, True, "low"),
    ("Gram stain and cell form", None, False, "low"),
    ("Awaiting review", None, True, "low"),
]
ORGANISM_COLUMNS = [
    ("Isolate", None, False),
    ("Found", "found", False),
    ("Found in", None, False),
    ("Where", None, False),
    ("Sample", None, False, "low"),
    ("Identification", None, False, "low"),
    ("State", None, False),
]
SUMMARY_MORE = ("area", "classification", "material", "level", "form", "status")
ORGANISM_MORE = ("area", "classification", "material", "form", "status")
NOTE = (
    "An isolate is found on the day its sample was taken or collected, or its stability pull "
    "pulled, in the deployment time zone; a period is at most "
    f"{flora.MAX_PERIOD_DAYS:,} days. Lot tests include the tests of a lot's stability pulls "
    "and reassessments. An area or classification finds isolates of monitoring samples only, a "
    "material isolates of lots only."
)


def flora_url(**params):
    query = urlencode({k: v for k, v in params.items() if v not in ("", None)})
    return reverse("trending:flora") + (f"?{query}" if query else "")


def _local_day(moment):
    return day(timezone.localtime(moment).date()) if moment else ""


def _query(request, today):
    """The page's query with the default period filled in when it names none, so the From and
    To fields show the dates the page covers."""
    data = request.GET.copy()
    if not data.get("start") and not data.get("end"):
        start, end = review.default_period(today)
        data["start"], data["end"] = start.isoformat(), end.isoformat()
    return data


def _form(request, today):
    areas = sorted(set(Point.objects.values_list("area", flat=True)) - {""}, key=str.lower)
    classifications = sorted(
        set(Limits.objects.values_list("classification", flat=True)) - {""}, key=str.lower
    )
    materials = sorted(
        set(
            LotIsolate.objects.order_by()
            .annotate(material=flora.LOT_SOURCE.material_of())
            .values_list("material", flat=True)
            .distinct()
        )
        - {"", None},
        key=str.lower,
    )
    return FloraForm(
        _query(request, today),
        areas=areas,
        classifications=classifications,
        materials=materials,
    )


def _state(request, form, today, more):
    """What the summary and organism pages share: the period, the filters, whether any differs
    from the default, the toolbar's fields and the parameters a link carries."""
    invalid = not form.is_valid()
    data = {} if invalid else form.cleaned_data
    start, end = form.period(today)
    filters = Filters.of({k: v for k, v in data.items() if k not in ("start", "end")})
    default = review.default_period(today)
    shown = ("q", "source", *more)
    filtered = any(data.get(k) for k in shown) or (start, end) != default
    carried = {
        "start": start.isoformat(),
        "end": end.isoformat(),
        **{k: data.get(k, "") for k in flora.CARRIED if k not in ("start", "end")},
    }
    return {
        "invalid": invalid,
        "start": start,
        "end": end,
        "filters": filters,
        "filtered": filtered or invalid,
        "carried": carried,
        "more_open": any(data.get(k) for k in more),
    }


def _csv(lines, filename):
    response = StreamingHttpResponse(csv_stream(lines), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _page(request, template_context, *, columns, rows, page, sort, grid):
    return render(
        request,
        "trending/flora.html",
        {
            **template_context,
            "columns": grid_columns(columns),
            "rows": [[wrap(c) for c in row] for row in rows],
            "page_obj": page,
            "sort": sort,
            "grid": grid,
            "tabs": trend_tabs(request) if template_context.get("tabbed") else [],
        },
    )


# --- The summary -----------------------------------------------------------------------------


@login_required
@require_http_methods(["GET"])
def flora_summary(request):
    require_role(request.user, *services.READ_ROLES)
    today = timezone.localdate()
    form = _form(request, today)
    state = _state(request, form, today, SUMMARY_MORE)
    start, end = state["start"], state["end"]
    summary = (
        flora.Summary(start, end, *flora.periods(start, end)[:2], [])
        if state["invalid"]
        else flora.summarize(state["filters"], start, end)
    )
    ordered, sort = flora.sorted_rows(summary.rows, request.GET.get("sort", flora.DEFAULT_SORT))
    if request.GET.get("export") == "csv" and not state["invalid"]:
        return _csv(
            _summary_lines(ordered, summary),
            f"flora-{start.isoformat()}-{end.isoformat()}.csv",
        )
    page = grids.paginate(request, ordered)
    rows = [_summary_row(row, summary, state["carried"]) for row in page]
    days = (end - start).days + 1
    intro = (
        f"The microorganisms found from {start.isoformat()} to {end.isoformat()} in monitoring "
        "samples and in the tests of lots, by what each isolate's current identification "
        f"names: {flora.count(summary.isolates, 'isolate')} of "
        f"{flora.count(summary.organisms, 'organism')}"
        f", {summary.new} first found in this period. Previous period counts the {days:,} days "
        "before From. Showing the page changes nothing, and nothing here judges an organism."
    )
    return _page(
        request,
        {
            "page_title": TITLE,
            "intro": intro,
            "tabbed": True,
            "form": form,
            "query": form["q"].value() or "",
            "searchable": True,
            "inline_fields": [form["start"], form["end"], form["source"]],
            "more_fields": [form[name] for name in SUMMARY_MORE],
            "more_open": state["more_open"],
            "filtered": state["filtered"],
            "invalid": form.errors if state["invalid"] else None,
            "noun": "organisms",
            "label": "Filter the flora",
            "note": NOTE,
            "empty_title": "No isolate was found in this period",
            "empty_body": "Isolates appear here once an analyst records them from a monitoring "
            "sample or a lot's test. Choose a longer or earlier period.",
            "no_results_body": "Search covers the genus and species of the current "
            "identifications.",
        },
        columns=SUMMARY_COLUMNS,
        rows=rows,
        page=page,
        sort=sort,
        grid="trending.flora",
    )


def _summary_row(row, summary, carried):
    organism = row.organism
    first = _local_day(row.first)
    return [
        cell(
            organism.name,
            flora.organism_url(organism, **carried),
            sub=organism.level_label,
            muted=not organism.is_organism,
        ),
        cell(f"{row.isolates:,}", numeric=True),
        cell(f"{row.previous:,}", numeric=True),
        cell(first, pill=NEW) if row.is_new(summary.since) else first,
        _local_day(row.last),
        cell("; ".join(sorted(row.areas, key=str.lower)), wrap=True),
        cell("; ".join(sorted(row.materials, key=str.lower)), wrap=True),
        cell(f"{row.monitoring:,}", numeric=True),
        cell(f"{row.lots:,}", numeric=True),
        cell(row.stain_text, wrap=True),
        cell(f"{row.awaiting_review:,}", numeric=True),
    ]


SUMMARY_HEADER = [
    "organism",
    "identified_to",
    "isolates",
    "monitoring_isolates",
    "lot_test_isolates",
    "previous_period",
    "first_found",
    "first_found_in_period",
    "last_found",
    "areas",
    "materials",
    "gram_stain_and_cell_form",
    "awaiting_review",
    "period_from",
    "period_to",
]


def _summary_lines(rows, summary):
    yield SUMMARY_HEADER
    for row in rows:
        yield [
            row.organism.name,
            row.organism.level_label,
            row.isolates,
            row.monitoring,
            row.lots,
            row.previous,
            _local_day(row.first),
            "yes" if row.is_new(summary.since) else "no",
            _local_day(row.last),
            "; ".join(sorted(row.areas, key=str.lower)),
            "; ".join(sorted(row.materials, key=str.lower)),
            row.stain_text,
            row.awaiting_review,
            summary.start.isoformat(),
            summary.end.isoformat(),
        ]


# --- One organism ----------------------------------------------------------------------------


ORGANISM_SORTS = ("-found", "found")


@login_required
@require_http_methods(["GET"])
def flora_organism(request, organism):
    require_role(request.user, *services.READ_ROLES)
    organism = flora.parse(organism)
    today = timezone.localdate()
    form = _form(request, today)
    state = _state(request, form, today, ORGANISM_MORE)
    start, end = state["start"], state["end"]
    filters = Filters(
        **{k: getattr(state["filters"], k) for k in ("source", *ORGANISM_MORE)}
    )  # the organism names what the search, level and cell form would
    found = [] if state["invalid"] else flora.found_of(organism, filters, start, end)
    sort = request.GET.get("sort", "-found")
    if sort not in ORGANISM_SORTS:
        sort = "-found"
    if sort == "found":
        found.reverse()
    if request.GET.get("export") == "csv" and not state["invalid"]:
        slug = slugify(organism.key.replace(":", " "))
        return _csv(
            _organism_lines(found, organism),
            f"flora-{slug}-{start.isoformat()}-{end.isoformat()}.csv",
        )
    page = grids.paginate(request, found)
    monitoring = sum(1 for _m, source, _pk in found if source == MONITORING)
    intro = (
        f"Every isolate {_what(organism)}, found from {start.isoformat()} to {end.isoformat()}: "
        f"{flora.count(monitoring, 'isolate')} of monitoring samples and "
        f"{flora.count(len(found) - monitoring, 'isolate')} of lots' tests, newest first. "
        "Open an isolate for its sample, colony and identifications."
    )
    back = flora_url(**state["carried"])
    return _page(
        request,
        {
            "page_title": organism.name,
            "intro": intro,
            "crumbs": [
                ("Trends", reverse("trending:chart_list")),
                (TITLE, back),
                (organism.name, None),
            ],
            "form": form,
            "query": "",
            "searchable": False,
            "inline_fields": [form["start"], form["end"], form["source"]],
            "more_fields": [form[name] for name in ORGANISM_MORE],
            "more_open": state["more_open"],
            "filtered": state["filtered"],
            "invalid": form.errors if state["invalid"] else None,
            "noun": "isolates",
            "label": f"Filter the isolates of {organism.name}",
            "note": NOTE,
            "empty_title": "No isolate of this organism was found in this period",
            "empty_body": "Choose a longer or earlier period, or go back to the flora.",
            "no_results_body": "Clear the filters to see every isolate of this organism.",
        },
        columns=ORGANISM_COLUMNS,
        rows=_organism_rows(list(page)),
        page=page,
        sort=sort,
        grid="trending.flora_organism",
    )


def _what(organism):
    match organism.level:
        case flora.PENDING:
            return "with no identification yet"
        case "none":
            return "whose current identification records it as not identified"
    return f"whose current identification names {organism.name}"


def _fetch(found):
    """The isolates of ``found`` ((moment, source, id) tuples) with their current
    identifications: ({(source, id): isolate}, {(source, id): identification})."""
    ids = {MONITORING: [], LOTS: []}
    for _moment, source, pk in found:
        ids[source].append(pk)
    isolates, current = {}, {}
    for source, model, identifications, related in (
        (
            MONITORING,
            MonitoringIsolate,
            MonitoringIdentification,
            ("sample__point", "sample__limits", "line"),
        ),
        (
            LOTS,
            LotIsolate,
            IsolateIdentification,
            (
                "test__lot",
                "test__sample",
                "test__pull__study__lot",
                "test__pull__timepoint__condition",
                "test__reassessment__lot",
            ),
        ),
    ):
        if not ids[source]:
            continue
        for pk, isolate in model.objects.select_related(*related).in_bulk(ids[source]).items():
            isolates[(source, pk)] = isolate
        for pk, identification in current_map(identifications, ids[source]).items():
            current[(source, pk)] = identification
    return isolates, current


def _place(sample):
    classification = sample.limits.classification
    return f"{sample.point.area} ({classification})" if classification else sample.point.area


def _organism_rows(found):
    isolates, current = _fetch(found)
    rows = []
    for moment, source, pk in found:
        isolate = isolates[(source, pk)]
        identification = current.get((source, pk))
        if source == MONITORING:
            sample = isolate.sample
            url = reverse("monitoring:isolate_detail", args=[pk])
            origin = "Monitoring sample"
            where = cell(
                sample.point.code,
                reverse("monitoring:point_detail", args=[sample.point_id]),
                sub=_place(sample),
                identifier=True,
            )
            taken = cell(
                sample.identifier,
                reverse("monitoring:sample_detail", args=[sample.pk]),
                sub=line_title(isolate.line),
                wrap=True,
                identifier=True,
            )
        else:
            test = isolate.test
            url = reverse("analytical:isolate_detail", args=[pk])
            subject = tested_for(test)
            origin = subject.kind
            where = cell(
                subject.lot.number, subject.lot_url, sub=subject.lot.material, identifier=True
            )
            taken = cell(
                f"{test.label} {test.test_code}",
                reverse("analytical:test_detail", args=[test.pk]),
                sub=subject.source,
                identifier=True,
                wrap=True,
            )
        rows.append(
            [
                cell(isolate.identifier, url, identifier=True),
                _local_day(moment),
                origin,
                where,
                taken,
                _identification_cell(identification),
                isolate_state(identification),
            ]
        )
    return rows


def _identification_cell(identification):
    if identification is None:
        return ""
    laboratory = identification.contract_laboratory
    where = laboratory.code if laboratory else "in house"
    return cell(
        identification.get_method_display() or identification.get_level_display(),
        sub=f"{day(identification.identified_on)}, {where}",
    )


ORGANISM_HEADER = [
    "isolate",
    "found_on",
    "found_in",
    "point_or_lot",
    "area_or_material",
    "classification",
    "sample",
    "test",
    "organism",
    "identified_to",
    "method",
    "identified_on",
    "contract_laboratory",
    "report_reference",
    "state",
]
STATE_WORDS = {None: "awaiting identification", "awaiting_review": "awaiting review"}


def _organism_lines(found, organism):
    yield ORGANISM_HEADER
    for start in range(0, len(found), 500):
        chunk = found[start : start + 500]
        isolates, current = _fetch(chunk)
        for moment, source, pk in chunk:
            isolate = isolates[(source, pk)]
            identification = current.get((source, pk))
            found_in = "monitoring sample"
            if source == MONITORING:
                sample = isolate.sample
                place = [
                    sample.point.code,
                    sample.point.area,
                    sample.limits.classification,
                    sample.identifier,
                    line_title(isolate.line),
                ]
            else:
                test = isolate.test
                subject = tested_for(test)
                found_in = subject.kind.lower()
                place = [
                    subject.lot.number,
                    subject.lot.material,
                    "",
                    subject.source,
                    f"{test.label} {test.test_code}",
                ]
            state = identification.state if identification else None
            laboratory = identification.contract_laboratory if identification else None
            yield [
                isolate.identifier,
                _local_day(moment),
                found_in,
                *place,
                identification.organism if identification else organism.name,
                identification.get_level_display() if identification else "",
                identification.get_method_display() if identification else "",
                day(identification.identified_on) if identification else "",
                laboratory.code if laboratory else "",
                identification.report_reference if identification else "",
                STATE_WORDS.get(state, "identified"),
            ]
