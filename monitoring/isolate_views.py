"""Pages of the isolates of monitoring samples: the list, an isolate's record, recording an
isolate and its identification, and signing the review of an identification (HTTP only; the
rules are in ``monitoring.isolates``)."""

from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import OuterRef, Q, Subquery
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from catalog.views import form_page
from catalog.web import can, run
from core.people import person
from core.services import require_role
from laboratory.ui import (
    action,
    cell,
    day,
    list_page,
    make_filter,
    paginate,
    record_page,
    refused,
    section,
    sign_page,
    status,
)
from laboratory.ui import when as stamp

from . import isolates, services
from .forms import IdentificationForm, IdentificationReviewForm, IsolateForm, line_title
from .models import Identification, Investigation, Isolate, Point, Sample, characterised
from .views import SECTION, investigation_url, point_url, reading_text, sample_url

ANALYST = services.ANALYST
REVIEWER = services.REVIEWER
ENTRY_NOTE = "What you record is kept in the audit trail under your name."
STATES = [
    ("awaiting_identification", "Awaiting identification"),
    ("awaiting_review", "Awaiting review"),
    ("identified", "Identified"),
]
PERIODS = [
    ("90", "In the last 3 months"),
    ("365", "In the last 12 months"),
    ("730", "In the last 2 years"),
]
FORMS = [(value, label) for value, label in Identification.Form.choices if value]


def isolate_url(isolate):
    return reverse("monitoring:isolate_detail", args=[isolate.pk])


def isolate_state(identification):
    if identification is None:
        return status("Awaiting identification", "progress")
    if identification.state == Identification.State.AWAITING_REVIEW:
        return status("Awaiting review", "warning")
    return status("Identified", "success")


def organism_cell(identification, sub=""):
    if identification is None:
        return cell("Not identified yet", muted=True, sub=sub)
    return cell(identification.organism, sub=sub or identification.get_level_display())


def _crumbs(*trail):
    return [
        (SECTION, reverse("monitoring:point_list")),
        ("Isolates", reverse("monitoring:isolate_list")),
        *trail,
    ]


def _current_map(isolate_ids):
    return {
        i.isolate_id: i
        for i in Identification.objects.filter(
            isolate__in=isolate_ids, replaced_by__isnull=True
        ).select_related("contract_laboratory")
    }


# Sections on the sample and investigation pages ------------------------------------------------


ISOLATE_COLUMNS = [
    ("Isolate", False),
    ("Picked from", False, "low"),
    ("Colony", False, "low"),
    ("Organism", False),
    ("State", False),
]


def sample_isolate_rows(sample):
    found = list(Isolate.objects.filter(sample=sample).select_related("line").order_by("pk"))
    current = _current_map([i.pk for i in found])
    return [
        [
            cell(isolate.identifier, isolate_url(isolate)),
            cell(line_title(isolate.line), wrap=True),
            cell(isolate.colony, wrap=True),
            organism_cell(current.get(isolate.pk)),
            isolate_state(current.get(isolate.pk)),
        ]
        for isolate in found
    ]


INVESTIGATION_ISOLATE_COLUMNS = [
    ("Isolate", False),
    ("Sample", False),
    ("Point", False, "low"),
    ("Picked from", False, "low"),
    ("Organism", False),
    ("State", False),
]


def _investigation_row(isolate, organism, state):
    return [
        cell(isolate.identifier, isolate_url(isolate)),
        cell(isolate.sample.identifier, sample_url(isolate.sample)),
        cell(isolate.sample.point.code, point_url(isolate.sample.point)),
        cell(line_title(isolate.line), wrap=True),
        organism,
        state,
    ]


def investigation_isolate_rows(investigation):
    """The isolates of the samples an investigation covers. Open: each with its current
    identification. Concluded: as its signed conclusion froze them, with anything recorded or
    identified again since marked as such."""
    found = isolates.isolates_of(services.covered_samples(investigation))
    if investigation.state == Investigation.State.OPEN:
        return [
            _investigation_row(i, organism_cell(i.current), isolate_state(i.current)) for i in found
        ]
    frozen = {entry["id"]: entry for entry in (investigation.content or {}).get("isolates", [])}
    rows = []
    for isolate in found:
        entry = frozen.get(isolate.pk)
        if entry is None:
            rows.append(
                _investigation_row(
                    isolate,
                    organism_cell(isolate.current),
                    status("Recorded after the conclusion", "neutral"),
                )
            )
            continue
        signed = entry["identification"] or {}
        sub = ""
        if isolate.current is not None and isolate.current.pk != signed.get("id"):
            sub = f"Identified again since: {isolate.current.organism}"
        rows.append(
            _investigation_row(
                isolate,
                cell(signed.get("organism", ""), sub=sub, wrap=True),
                status("Reviewed when concluded", "success"),
            )
        )
    return rows


def isolates_text(investigation):
    """The isolates an investigation covers in a few words, for its conclusion page."""
    found = isolates.isolates_of(services.covered_samples(investigation))
    return "; ".join(
        f"{i.identifier} {i.current.organism if i.current else 'not identified yet'}" for i in found
    )


# The list -------------------------------------------------------------------------------------


@login_required
def isolate_list(request):
    require_role(request.user, *services.READ_ROLES)
    areas = sorted(set(Point.objects.values_list("area", flat=True)), key=str.lower)
    form, data = make_filter(
        request,
        STATES,
        extra={
            "level": ("Identified to", Identification.Level.choices),
            "form": ("Cell form", FORMS),
            "area": ("Area", [(area, area) for area in areas]),
            "taken": ("Taken", PERIODS),
        },
    )
    current = Identification.objects.filter(isolate=OuterRef("pk"), replaced_by__isnull=True)
    queryset = (
        Isolate.objects.select_related("sample__point", "line")
        .annotate(
            current_state=Subquery(current.values("state")[:1]),
            current_level=Subquery(current.values("level")[:1]),
            current_form=Subquery(current.values("form")[:1]),
            genus=Subquery(current.values("genus")[:1]),
            species=Subquery(current.values("species")[:1]),
        )
        .annotate(genus_key=Lower("genus"), species_key=Lower("species"))
    )
    if q := (data.get("q") or "").strip():
        number = q.upper().removeprefix("IS-")
        query = (
            Q(genus__icontains=q)
            | Q(species__icontains=q)
            | Q(sample__point__code__icontains=q)
            | Q(sample__point__area__icontains=q)
            | Q(colony__icontains=q)
        )
        words = q.split()
        if len(words) == 2:
            query |= Q(genus__iexact=words[0], species__iexact=words[1])
        if number.isdigit():
            query |= Q(pk=int(number))
        queryset = queryset.filter(query)
    for name, lookup in (("sample", "sample_id"), ("point", "sample__point_id")):
        if (value := request.GET.get(name, "")).isdigit():
            queryset = queryset.filter(**{lookup: int(value)})
    match data.get("status"):
        case "awaiting_identification":
            queryset = queryset.filter(current_state__isnull=True)
        case "awaiting_review":
            queryset = queryset.filter(current_state=Identification.State.AWAITING_REVIEW)
        case "identified":
            queryset = queryset.filter(current_state=Identification.State.REVIEWED)
    if data.get("level"):
        queryset = queryset.filter(current_level=data["level"])
    if data.get("form"):
        queryset = queryset.filter(current_form=data["form"])
    if data.get("area"):
        queryset = queryset.filter(sample__point__area=data["area"])
    if data.get("taken"):
        since = timezone.now() - timedelta(days=int(data["taken"]))
        queryset = queryset.filter(sample__taken_at__gte=since)
    page, sort, descending = paginate(
        request,
        queryset,
        {
            "isolate": ["id"],
            "organism": ["genus_key", "species_key", "id"],
            "point": ["sample__point__code", "sample__taken_at"],
            "taken": ["sample__taken_at"],
        },
        "-isolate",
    )
    current_ids = _current_map([i.pk for i in page])
    rows = []
    for isolate in page:
        identification = current_ids.get(isolate.pk)
        sample = isolate.sample
        rows.append(
            [
                cell(isolate.identifier, isolate_url(isolate)),
                organism_cell(identification),
                cell(sample.point.code, point_url(sample.point), sub=sample.point.area),
                cell(sample.identifier, sample_url(sample)),
                stamp(sample.taken_at),
                cell(line_title(isolate.line), wrap=True),
                identification.get_method_display() if identification else "",
                isolate_state(identification),
            ]
        )
    return list_page(
        request,
        title="Isolates",
        intro="Microorganisms picked from the plates of monitoring samples and what each was "
        "identified as. Filter by area, period, organism or cell form to see the flora found.",
        noun="isolates",
        columns=[
            ("Isolate", "isolate", False),
            ("Organism", "organism", False),
            ("Point", "point", False),
            ("Sample", None, False, "low"),
            ("Taken", "taken", False),
            ("Picked from", None, False, "low"),
            ("Method", None, False, "low"),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="An analyst records an isolate from a monitoring sample whose count shows "
        "growth.",
    )


# An isolate -----------------------------------------------------------------------------------


def _isolate(pk):
    return get_object_or_404(
        Isolate.objects.select_related("sample__point", "sample__limits", "line", "recorded_by"),
        pk=pk,
    )


def _investigations(sample):
    return list(
        Investigation.objects.filter(
            Q(covered__reading__sample=sample)
            | Q(trend_alerts__reading__sample=sample)
            | Q(trend_alerts__findings__contains=[{"samples": [sample.pk]}])
        )
        .distinct()
        .order_by("pk")
    )


IDENTIFICATION_COLUMNS = [
    ("Organism", False),
    ("Identified to", False),
    ("Method", False, "low"),
    ("Where", False, "low"),
    ("Identified on", False),
    ("Recorded by", False, "low"),
    ("Review", False),
]


def _review_cell(identification, replaced):
    if identification.state == Identification.State.REVIEWED:
        return status("Reviewed", "success")
    if replaced:
        return status("Replaced before review", "neutral")
    return status("Awaiting review", "warning")


def identification_rows(found):
    replaced = {i.replaces_id for i in found if i.replaces_id}
    rows = []
    for identification in reversed(found):
        laboratory = identification.contract_laboratory
        where = "In house"
        if laboratory:
            where = cell(laboratory.code, sub=identification.report_reference)
        sub = ""
        if identification.replaces_id:
            sub = f"Replaces the earlier identification: {identification.reason}"
        stain = ""
        if identification.level != Identification.Level.CHARACTERISED and (
            identification.gram or identification.form
        ):
            stain = characterised(identification.gram, identification.form)
        result = " · ".join(v for v in (identification.system, identification.confidence) if v)
        rows.append(
            [
                cell(identification.organism, sub=sub, wrap=True),
                cell(identification.get_level_display(), sub=stain),
                cell(identification.get_method_display(), sub=result, wrap=True),
                where,
                day(identification.identified_on),
                cell(person(identification.recorded_by), sub=stamp(identification.recorded_at)),
                _review_cell(identification, identification.pk in replaced),
            ]
        )
    return rows


def _actions(user, isolate, current):
    actions = []
    record = reverse("monitoring:identification_record", args=[isolate.pk])
    if can(user, ANALYST):
        if current is None:
            actions.append(action("Record identification", record, True))
        else:
            actions.append(
                action(
                    "Replace identification",
                    record,
                    more=current.state == Identification.State.REVIEWED,
                )
            )
    if current is not None and current.state == Identification.State.AWAITING_REVIEW:
        if can(user, REVIEWER):
            if denial := isolates.review_denial(user, isolate, current):
                actions.insert(0, refused(denial))
            else:
                actions.append(
                    action(
                        "Review identification",
                        reverse("monitoring:identification_review", args=[isolate.pk]),
                        True,
                    )
                )
    return actions


def _notice(current):
    if current is None:
        return {
            "tone": "warning",
            "label": "Awaiting identification",
            "text": "Record what the isolate was identified as once the result is in.",
        }
    if current.state == Identification.State.AWAITING_REVIEW:
        return {
            "tone": "warning",
            "label": "Awaiting review",
            "text": "A reviewer who recorded neither the isolate nor this identification reviews "
            "it.",
        }
    return None


@login_required
def isolate_detail(request, pk):
    require_role(request.user, *services.READ_ROLES)
    isolate = _isolate(pk)
    sample = isolate.sample
    found = list(
        Identification.objects.filter(isolate=isolate)
        .select_related("contract_laboratory", "recorded_by")
        .order_by("pk")
    )
    replaced = {i.replaces_id for i in found if i.replaces_id}
    current = next((i for i in found if i.pk not in replaced), None)
    reading = services.current_readings(sample).filter(line=isolate.line).first()
    facts = [
        ("Organism", organism_cell(current)),
        (
            "Sample",
            cell(sample.identifier, sample_url(sample), sub=stamp(sample.taken_at)),
        ),
        ("Point", cell(sample.point.code, point_url(sample.point), sub=sample.point.name)),
        ("Area", sample.point.area),
        ("Classification", sample.limits.classification),
        (
            "Picked from",
            cell(line_title(isolate.line), sub=reading_text(reading) if reading else "", wrap=True),
        ),
        ("Colony", cell(isolate.colony, wrap=True)),
        ("Recorded by", person(isolate.recorded_by)),
        ("Recorded", stamp(isolate.recorded_at)),
    ]
    if covering := _investigations(sample):
        facts.append(
            (
                "Investigation",
                cell(
                    ", ".join(i.identifier for i in covering),
                    investigation_url(covering[0]) if len(covering) == 1 else None,
                ),
            )
        )
    return record_page(
        request,
        identifier=isolate.identifier,
        title=f"Isolate {isolate.identifier} · {sample.identifier}",
        crumbs=_crumbs((isolate.identifier, None)),
        state=isolate_state(current),
        facts=facts,
        meta=[("Revision", isolate.revision)],
        actions=_actions(request.user, isolate, current),
        notice=_notice(current),
        sections=[
            section(
                "Identifications",
                IDENTIFICATION_COLUMNS,
                identification_rows(found),
                "No identification yet.",
                note="The latest first. A later identification replaces the one before it; "
                "the earlier one is kept.",
            )
        ],
        related=[isolate, *found],
    )


@login_required
@require_http_methods(["GET", "POST"])
def isolate_new(request, pk):
    require_role(request.user, ANALYST)
    sample = get_object_or_404(Sample.objects.select_related("point"), pk=pk)
    detail = sample_url(sample)
    readings = isolates.growth_readings(sample)
    if not readings:
        messages.error(
            request,
            f"{sample.identifier} has no count in CFU that shows growth: there is nothing to "
            "pick an isolate from.",
        )
        return redirect(detail)
    form = IsolateForm(request.POST or None, readings=readings)
    if request.method == "POST" and form.is_valid():
        isolate = run(
            form,
            lambda: isolates.record_isolate(
                actor=request.user,
                sample=sample,
                line=form.cleaned_data["line"],
                colony=form.cleaned_data["colony"],
            ),
        )
        if isolate:
            messages.success(request, f"{isolate.identifier} recorded from {sample.identifier}.")
            return redirect(isolate_url(isolate))
    return form_page(
        request,
        form,
        title=f"Record isolate · {sample.identifier}",
        crumbs=[
            (SECTION, reverse("monitoring:point_list")),
            ("Samples", reverse("monitoring:sample_list")),
            (sample.identifier, detail),
            ("Record isolate", None),
        ],
        cancel_url=detail,
        submit_label="Record isolate",
        audit_note=ENTRY_NOTE,
        intro="Record each colony picked for identification, one isolate at a time. Record what "
        "it was identified as from the isolate's page once the result is in.",
        facts=[
            ("Sample", sample.identifier),
            ("Point", f"{sample.point.code} · {sample.point.area}"),
            ("Taken", stamp(sample.taken_at)),
        ],
    )


def _initial(current):
    if current is None:
        return {"identified_on": timezone.localdate()}
    return {
        **{name: getattr(current, name) for name in isolates.IDENTIFICATION_FIELDS},
        "contract_laboratory": current.contract_laboratory_id,
        "identified_on": timezone.localdate(),
    }


@login_required
@require_http_methods(["GET", "POST"])
def identification_record(request, pk):
    require_role(request.user, ANALYST)
    isolate = _isolate(pk)
    detail = isolate_url(isolate)
    current = isolates.current_identification(isolate)
    form = IdentificationForm(
        request.POST or None,
        replacing=current is not None,
        initial={**_initial(current), "expected_revision": isolate.revision},
    )
    if request.method == "POST" and form.is_valid():
        identification = run(
            form,
            lambda: isolates.record_identification(
                actor=request.user,
                isolate=isolate,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data.get("reason", ""),
                **form.values(),
            ),
        )
        if identification:
            messages.success(
                request,
                f"{isolate.identifier} identified as {identification.organism}: awaiting review.",
            )
            return redirect(detail)
    title = "Replace identification" if current else "Record identification"
    facts = [
        ("Isolate", isolate.identifier),
        ("Sample", f"{isolate.sample.identifier} · {isolate.sample.point.code}"),
        ("Picked from", line_title(isolate.line)),
        ("Colony", cell(isolate.colony, wrap=True)),
    ]
    if current:
        facts.append(
            ("Current identification", f"{current.organism} · {current.get_state_display()}")
        )
    return form_page(
        request,
        form,
        title=f"{title} · {isolate.identifier}",
        crumbs=_crumbs((isolate.identifier, detail), (title, None)),
        cancel_url=detail,
        submit_label=title,
        audit_note=ENTRY_NOTE,
        intro="The new identification replaces the current one, which is kept; a reviewer "
        "reviews it in its turn."
        if current
        else "Record what the isolate was identified as, by which method and when. A reviewer "
        "who recorded neither the isolate nor this identification reviews it.",
        facts=facts,
    )


@login_required
@require_http_methods(["GET", "POST"])
def identification_review(request, pk):
    require_role(request.user, REVIEWER)
    isolate = _isolate(pk)
    detail = isolate_url(isolate)
    current = isolates.current_identification(isolate)
    denial = isolates.review_denial(request.user, isolate, current)
    form = IdentificationReviewForm(
        request.POST or None,
        initial={
            "expected_revision": current.revision if current else 0,
            "identification": current.pk if current else 0,
        },
    )

    def review(data):
        # The identification the page showed, never whichever is current at submission: one
        # replaced meanwhile is refused by the service.
        shown = Identification.objects.filter(pk=data["identification"], isolate=isolate).first()
        if shown is None:
            raise ValidationError("Reload the page: it showed no identification of this isolate.")
        return isolates.review_identification(
            actor=request.user,
            pin=data["pin"],
            identification=shown,
            expected_revision=data["expected_revision"],
            reason=data["reason"],
        )

    facts = [
        ("Isolate", isolate.identifier),
        ("Sample", f"{isolate.sample.identifier} · {isolate.sample.point.code}"),
        ("Picked from", line_title(isolate.line)),
        ("Colony", cell(isolate.colony, wrap=True)),
    ]
    if current is not None:
        laboratory = current.contract_laboratory
        facts += [
            ("Organism", current.organism),
            ("Identified to", current.get_level_display()),
            ("Gram stain and cell form", characterised(current.gram, current.form)),
            ("Method", current.get_method_display()),
            ("System and library", current.system),
            ("Score or match", current.confidence),
            ("Identified on", day(current.identified_on)),
            (
                "Where",
                f"{laboratory.code} · {laboratory.name}" if laboratory else "In house",
            ),
            ("Report reference", current.report_reference),
            ("Note", cell(current.note, wrap=True)),
            ("Recorded by", person(current.recorded_by)),
        ]
        if current.replaces_id:
            facts.append(("Why it replaces the earlier one", cell(current.reason, wrap=True)))
    facts = [(label, value) for label, value in facts if value not in ("", None)]
    return sign_page(
        request,
        form,
        title=f"Review identification · {isolate.identifier}",
        identifier=isolate.identifier,
        meaning="reviewed",
        meaning_text="You have checked this identification against its source records: the "
        "isolate, the method's result and, from a contract laboratory, its report. Your "
        "signature freezes it; a later identification can replace it, and this one is kept.",
        button="Sign and review",
        facts=facts,
        revision=current.revision if current else 0,
        cancel_url=detail,
        run=review,
        success=f"The identification of {isolate.identifier} is reviewed.",
        success_url=detail,
        denial=denial,
        crumbs=_crumbs((isolate.identifier, detail), ("Review identification", None)),
    )


def growth_offer(user, sample):
    """The Record isolate action of a sample page, for an analyst, when a count shows growth."""
    if not can(user, ANALYST) or not isolates.growth_readings(sample):
        return None
    return action("Record isolate", reverse("monitoring:isolate_new", args=[sample.pk]))
