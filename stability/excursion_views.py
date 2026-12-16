"""Storage excursions: the list, recording one and its end, the record, its review and withdrawal,
and the panels that show them on the records they may have affected."""

import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core.services import require_role
from laboratory.ui import (
    access,
    action,
    cell,
    external_link,
    form_page,
    list_page,
    make_filter,
    paginate,
    person,
    record_page,
    refused,
    run_form,
    section,
    sign_page,
    status,
    when,
)

from . import excursions, services
from .forms import (
    ExcursionConclusionForm,
    ExcursionEndForm,
    ExcursionForm,
    ExcursionWithdrawalForm,
)
from .models import ReserveSample, StorageExcursion, StorageLocation, Study
from .views import can, crumbs

STATE = StorageExcursion.State
OUTCOME = StorageExcursion.Outcome
TONES = {STATE.AWAITING: "warning", STATE.CONCLUDED: "success", STATE.WITHDRAWN: "neutral"}
GATE_TEXT = (
    "While it awaits review, the QC disposition of a lot whose sample or aliquot it held and the "
    "acceptance of a stability pull it affected are refused."
)


def excursion_status(excursion):
    if excursion.state == STATE.CONCLUDED:
        return status(
            "No effect" if excursion.outcome == OUTCOME.NO_EFFECT else "Effect assessed",
            "success",
        )
    return status(excursion.get_state_display(), TONES[excursion.state])


def _ended(excursion):
    if excursion.ended_at is None:
        return status("Still going on", "danger")
    return when(excursion.ended_at)


def _what(excursion):
    what = excursion.get_parameter_display()
    return f"{what} · {excursion.reading}" if excursion.reading else what


def _crumbs(*pairs):
    return crumbs(("Storage excursions", reverse("stability:excursion_list")), *pairs)


def _excursion(pk):
    return get_object_or_404(
        StorageExcursion.objects.select_related(
            "location__equipment", "recorded_by", "end_recorded_by"
        ),
        pk=pk,
    )


def _detail(excursion):
    return reverse("stability:excursion_detail", args=[excursion.pk])


# --- List ------------------------------------------------------------------------------------


@login_required
def excursion_list(request):
    access(request.user)
    locations = [(str(pk), code) for pk, code in StorageLocation.objects.values_list("pk", "code")]
    form, data = make_filter(request, STATE.choices, extra={"location": ("Location", locations)})
    queryset = StorageExcursion.objects.select_related("location")
    if text := data.get("q"):
        match = (
            Q(location__code__icontains=text)
            | Q(location__name__icontains=text)
            | Q(description__icontains=text)
            | Q(monitoring_reference__icontains=text)
        )
        digits = text.upper().removeprefix("EXC-")
        if digits.isascii() and digits.isdigit() and len(digits) < 18:
            match |= Q(pk=int(digits))
        queryset = queryset.filter(match)
    if data.get("status"):
        queryset = queryset.filter(state=data["status"])
    if data.get("location"):
        queryset = queryset.filter(location_id=data["location"])
    page, sort, descending = paginate(
        request,
        queryset,
        {"began": ["started_at", "pk"], "location": ["location__code", "started_at"]},
        "-began",
    )
    rows = [
        [
            cell(excursion.identifier, _detail(excursion), identifier=True),
            cell(excursion.location.code, sub=excursion.location.condition),
            when(excursion.started_at),
            _ended(excursion),
            _what(excursion),
            excursion_status(excursion),
        ]
        for excursion in page
    ]
    return list_page(
        request,
        title="Storage excursions",
        intro="Times a storage location was outside the condition it keeps, with the evidence of "
        "the monitoring system. Each lists the samples, aliquots, reserve samples and stability "
        "pulls held there during it, and awaits the review of quality. " + GATE_TEXT,
        noun="storage excursions",
        columns=[
            ("Excursion", None, False),
            ("Location", "location", False),
            ("Began", "began", False),
            ("Ended", None, False, "low"),
            ("What went outside", None, False, "low"),
            ("Status", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "storage excursion", "href": reverse("stability:excursion_new")}
        if can(request.user, *services.EXCURSION_RECORDERS)
        else None,
        empty_body="Record a time a refrigerator, freezer, room or chamber was outside the "
        "condition it keeps, from the alarm or report of the monitoring system.",
    )


# --- Recording -------------------------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def excursion_new(request):
    require_role(request.user, *services.EXCURSION_RECORDERS)
    initial = {}
    location = request.GET.get("location", "")
    if location.isascii() and location.isdigit() and len(location) < 18:
        initial["location"] = int(location)
    form = ExcursionForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        excursion, _ = run_form(
            request,
            form,
            lambda: services.record_excursion(actor=request.user, **form.cleaned_data),
        )
        if excursion:
            messages.success(request, f"{excursion.identifier} recorded; it awaits review.")
            return redirect(_detail(excursion))
    return form_page(
        request,
        form,
        title="New storage excursion",
        crumbs=_crumbs(("New storage excursion", None)),
        submit="Record excursion",
        cancel_url=reverse("stability:excursion_list"),
        intro="Record what the monitoring system shows: when the location went outside the "
        "condition it keeps, what went outside and how far, and the alarm or report. It cannot "
        "be changed once recorded, apart from its end. " + GATE_TEXT,
    )


@login_required
@require_http_methods(["GET", "POST"])
def excursion_end(request, pk):
    require_role(request.user, *services.EXCURSION_RECORDERS)
    excursion = _excursion(pk)
    detail = _detail(excursion)
    form = ExcursionEndForm(request.POST or None, initial={"expected_revision": excursion.revision})
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.record_excursion_end(
                actor=request.user, excursion=excursion, **form.cleaned_data
            ),
        )
        if done:
            messages.success(request, f"End of {excursion.identifier} recorded.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title="Record end",
        crumbs=_crumbs((excursion.identifier, detail), ("Record end", None)),
        submit="Record end",
        cancel_url=detail,
        intro=f"{excursion.identifier} at {excursion.location.label} began "
        f"{when(excursion.started_at)}. Record when the location was back within its condition; "
        "the end is recorded once.",
        record=excursion,
    )


# --- The record ------------------------------------------------------------------------------


STUDIES_NOTE = (
    "Found from the pulls recorded in the location's chamber: a study with no pull recorded there "
    "yet is not listed."
)


def _stay(start, end):
    return f"{when(start)} to {when(end)}" if end else f"Since {when(start)}"


def _studies_section(rows, note=""):
    return section(
        "Stability studies stored in the chamber",
        [("Study", False), ("Pulls affected", False)],
        rows,
        "No stability study was stored here during the excursion.",
        note=" ".join(part for part in (note, STUDIES_NOTE) if part),
    )


def _aliquot_section(rows, note=""):
    return section(
        "Aliquots held",
        [("Aliquot", False), ("Lot", False), ("At the location", False, "low")],
        rows,
        "No aliquot of a lot sample was held here during the excursion.",
        note=note,
    )


def _live_sections(found, chamber):
    return [
        section(
            "Lot samples held",
            [("Sample", False), ("Lot", False), ("At the location", False, "low")],
            [
                [
                    cell(
                        sample.reference,
                        reverse("sampling:sample_detail", args=[sample.pk]),
                        identifier=True,
                    ),
                    cell(
                        sample.lot.number,
                        reverse("quality:lot_detail", args=[sample.lot_id]),
                        identifier=True,
                    ),
                    _stay(stay.start, stay.end),
                ]
                for sample, stay in found.samples
            ],
            "No lot sample was held here during the excursion.",
        ),
        _aliquot_section(
            [
                [
                    cell(
                        aliquot.identifier,
                        reverse("sampling:aliquot_detail", args=[aliquot.pk]),
                        identifier=True,
                    ),
                    cell(
                        aliquot.sample.lot.number,
                        reverse("quality:lot_detail", args=[aliquot.sample.lot_id]),
                        identifier=True,
                    ),
                    _stay(stay.start, stay.end),
                ]
                for aliquot, stay in found.aliquots
            ]
        ),
        section(
            "Reserve samples held",
            [("Reserve", False), ("Lot", False), ("At the location", False, "low")],
            [
                [
                    cell(
                        reserve.identifier,
                        reverse("stability:reserve_detail", args=[reserve.pk]),
                        identifier=True,
                    ),
                    cell(
                        reserve.lot.number,
                        reverse("quality:lot_detail", args=[reserve.lot_id]),
                        identifier=True,
                    ),
                    _stay(stay.start, stay.end),
                ]
                for reserve, stay in found.reserves
            ],
            "No reserve sample was held here during the excursion.",
        ),
        *(
            [
                _studies_section(
                    [
                        [
                            cell(
                                study.identifier,
                                reverse("stability:study_detail", args=[study.pk]),
                                identifier=True,
                            ),
                            cell(
                                ", ".join(excursions.pull_identifier(p) for p in pulls) or "None",
                                wrap=True,
                            ),
                        ]
                        for study, pulls in found.studies
                    ]
                )
            ]
            if chamber
            else []
        ),
    ]


def _frozen_sections(evidence):
    """The records as the conclusion froze them, linked where the record is found."""
    from quality.models import Sample

    samples = dict(
        Sample.objects.filter(
            reference__in=[row["sample"] for row in evidence.get("lot_samples", [])]
        ).values_list("reference", "pk")
    )
    from sampling.models import SampleAliquot

    aliquots = dict(
        SampleAliquot.objects.filter(
            identifier__in=[row["aliquot"] for row in evidence.get("aliquots", [])]
        ).values_list("identifier", "pk")
    )
    reserves = dict(
        ReserveSample.objects.filter(
            identifier__in=[row["reserve"] for row in evidence.get("reserves", [])]
        ).values_list("identifier", "pk")
    )
    studies = dict(
        Study.objects.filter(
            identifier__in=[row["study"] for row in evidence.get("studies", [])]
        ).values_list("identifier", "pk")
    )

    def link(name, value, ids):
        return cell(
            value, reverse(name, args=[ids[value]]) if value in ids else None, identifier=True
        )

    def moment(text):
        return datetime.datetime.fromisoformat(text) if text else None

    def stay(row):
        return _stay(moment(row["from"]), moment(row["until"]))

    return [
        section(
            "Lot samples held",
            [("Sample", False), ("Lot", False), ("At the location", False, "low")],
            [
                [link("sampling:sample_detail", row["sample"], samples), row["lot"], stay(row)]
                for row in evidence.get("lot_samples", [])
            ],
            "No lot sample was held here during the excursion.",
            note="As frozen with the conclusion.",
        ),
        # Evidence frozen before aliquots were recorded has no list of them.
        *(
            [
                _aliquot_section(
                    [
                        [
                            link("sampling:aliquot_detail", row["aliquot"], aliquots),
                            row["lot"],
                            stay(row),
                        ]
                        for row in evidence["aliquots"]
                    ],
                    note="As frozen with the conclusion.",
                )
            ]
            if "aliquots" in evidence
            else []
        ),
        section(
            "Reserve samples held",
            [("Reserve", False), ("Lot", False), ("At the location", False, "low")],
            [
                [link("stability:reserve_detail", row["reserve"], reserves), row["lot"], stay(row)]
                for row in evidence.get("reserves", [])
            ],
            "No reserve sample was held here during the excursion.",
            note="As frozen with the conclusion.",
        ),
        *(
            [
                _studies_section(
                    [
                        [
                            link("stability:study_detail", row["study"], studies),
                            cell(", ".join(p["pull"] for p in row["pulls"]) or "None", wrap=True),
                        ]
                        for row in evidence.get("studies", [])
                    ],
                    "As frozen with the conclusion.",
                )
            ]
            if (evidence.get("location") or {}).get("equipment")
            else []
        ),
    ]


def _assessment_section(assessments):
    from impact import services as impact

    return section(
        "Impact assessments",
        [("Assessment", False), ("Status", False), ("Decided", False, "low")],
        [
            [
                cell(
                    f"{a.label} · {a.title}",
                    reverse("impact:detail", args=[a.pk]),
                    wrap=True,
                ),
                status(*impact.status_of(a)),
                when(a.decided_at),
            ]
            for a in assessments
        ],
        "No impact assessment of this excursion.",
    )


def _actions(request, excursion, assessments):
    user = request.user
    if excursion.state != STATE.AWAITING:
        return []
    found = []
    if excursion.ended_at is None and can(user, *services.EXCURSION_RECORDERS):
        found.append(
            action(
                "Record end",
                reverse("stability:excursion_end", args=[excursion.pk]),
                primary=not can(user, services.EXCURSION_REVIEWER),
            )
        )
    if not can(user, services.EXCURSION_REVIEWER):
        return found
    if not any(a.state == a.State.OPEN for a in assessments):
        found.append(
            action(
                "Assess impact",
                reverse("impact:new") + f"?excursion={excursion.pk}",
            )
        )
    denial = services.excursion_denial(user, excursion)
    problems = services.review_problems(excursion)
    if denial:
        found.append(refused(denial))
    elif problems:
        found.append(refused(" ".join(problems)))
    else:
        found.append(
            action("Conclude", reverse("stability:excursion_conclude", args=[excursion.pk]), True)
        )
    if not denial and not services.withdrawal_problems(excursion):
        found.append(
            action(
                "Withdraw",
                reverse("stability:excursion_withdraw", args=[excursion.pk]),
                danger=True,
                more=True,
            )
        )
    return found


@login_required
def excursion_detail(request, pk):
    access(request.user)
    excursion = _excursion(pk)
    location = excursion.location
    assessments = list(services.excursion_assessments(excursion))
    notice = None
    if excursion.state == STATE.AWAITING:
        sections = _live_sections(excursions.held(excursion), location.equipment_id)
        notice = {
            "tone": "warning",
            "label": "Awaiting review",
            "text": GATE_TEXT,
        }
    elif excursion.state == STATE.CONCLUDED:
        sections = _frozen_sections(excursion.evidence)
    else:
        sections = []
    sections.append(_assessment_section(assessments))
    facts = [
        (
            "Location",
            cell(
                location.code,
                reverse("stability:location_detail", args=[location.pk]),
                sub=location.name,
                identifier=True,
            ),
        ),
        ("Storage condition", location.condition),
        ("Began", when(excursion.started_at)),
        ("Ended", _ended(excursion)),
        ("What went outside", excursion.get_parameter_display()),
        ("Most extreme reading", excursion.reading or "Not recorded"),
        ("What happened", cell(excursion.description, wrap=True)),
        ("Action taken", cell(excursion.immediate_action or "None recorded", wrap=True)),
        ("Monitoring system", excursion.monitoring_system),
        ("Evidence reference", excursion.monitoring_reference),
        ("Evidence link", external_link(excursion.monitoring_url)),
        ("Recorded by", person(excursion.recorded_by)),
        ("Recorded", when(excursion.recorded_at)),
    ]
    if excursion.end_recorded_by_id:
        facts += [
            ("End recorded by", person(excursion.end_recorded_by)),
            ("End recorded", when(excursion.end_recorded_at)),
        ]
    if excursion.state != STATE.AWAITING:
        facts += [
            (
                "Conclusion",
                excursion.get_outcome_display()
                if excursion.outcome
                else "Withdrawn: recorded in error",
            ),
            ("Reason", cell(excursion.decision_reason, wrap=True)),
            ("Decided", when(excursion.decided_at)),
        ]
    return record_page(
        request,
        identifier=excursion.identifier,
        title=f"{location.code} · {excursion.get_parameter_display().lower()} outside "
        f"{location.condition}",
        crumbs=_crumbs((excursion.identifier, None)),
        state=excursion_status(excursion),
        meta=[("Revision", excursion.revision)],
        facts=facts,
        actions=_actions(request, excursion, assessments),
        sections=sections,
        notice=notice,
        related=[excursion],
    )


# --- Review ----------------------------------------------------------------------------------


def _sign_facts(excursion, found):
    return [
        ("Location", f"{excursion.location.label} · {excursion.location.condition}"),
        ("Began", when(excursion.started_at)),
        ("Ended", _ended(excursion)),
        ("What went outside", _what(excursion)),
        (
            "Monitoring evidence",
            f"{excursion.monitoring_system} · {excursion.monitoring_reference}",
        ),
        (
            "Records held",
            f"{len(found.samples)} lot sample(s), {len(found.aliquots)} aliquot(s), "
            f"{len(found.reserves)} reserve sample(s), "
            f"{len(found.studies)} stability study(ies) with {len(found.pulls)} pull(s)",
        ),
    ]


@login_required
@require_http_methods(["GET", "POST"])
def excursion_conclude(request, pk):
    require_role(request.user, services.EXCURSION_REVIEWER)
    excursion = _excursion(pk)
    detail = _detail(excursion)
    found = excursions.held(excursion)
    denial = services.excursion_denial(request.user, excursion) or " ".join(
        services.review_problems(excursion)
    )
    form = ExcursionConclusionForm(
        request.POST or None,
        initial={"expected_revision": excursion.revision, "held": found.token()},
    )
    return sign_page(
        request,
        form,
        title="Conclude",
        identifier=excursion.identifier,
        meaning="excursion_reviewed",
        meaning_text="You sign that you reviewed the excursion, the evidence of the monitoring "
        "system and the records held at the location during it, with the conclusion chosen. "
        "The records are frozen with your signature.",
        button="Sign conclusion",
        facts=_sign_facts(excursion, found),
        revision=excursion.revision,
        cancel_url=detail,
        run=lambda d: services.conclude_excursion(
            actor=request.user,
            pin=d["pin"],
            excursion=excursion,
            expected_revision=d["expected_revision"],
            outcome=d["outcome"],
            reason=d["reason"],
            held=d["held"],
        ),
        success=f"{excursion.identifier} concluded.",
        success_url=detail,
        denial=denial,
        crumbs=_crumbs((excursion.identifier, detail), ("Conclude", None)),
    )


@login_required
@require_http_methods(["GET", "POST"])
def excursion_withdraw(request, pk):
    require_role(request.user, services.EXCURSION_REVIEWER)
    excursion = _excursion(pk)
    detail = _detail(excursion)
    denial = services.excursion_denial(request.user, excursion) or " ".join(
        services.withdrawal_problems(excursion)
    )
    form = ExcursionWithdrawalForm(
        request.POST or None, initial={"expected_revision": excursion.revision}
    )
    return sign_page(
        request,
        form,
        title="Withdraw",
        identifier=excursion.identifier,
        meaning="withdrawn",
        meaning_text="You sign that this excursion was recorded in error. It stays on record "
        "and no longer holds back a QC disposition or a pull's acceptance.",
        button="Sign withdrawal",
        facts=_sign_facts(excursion, excursions.held(excursion)),
        revision=excursion.revision,
        cancel_url=detail,
        run=lambda d: services.withdraw_excursion(
            actor=request.user,
            pin=d["pin"],
            excursion=excursion,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success=f"{excursion.identifier} withdrawn.",
        success_url=detail,
        denial=denial,
        crumbs=_crumbs((excursion.identifier, detail), ("Withdraw", None)),
    )


# --- On the records they may have affected ---------------------------------------------------


def records_section(found, note=""):
    """The excursions, not withdrawn, that touched a sample, reserve or pull; None for none."""
    if not found:
        return None
    return section(
        "Storage excursions",
        [
            ("Excursion", False),
            ("Location", False),
            ("Began", False, "low"),
            ("Status", False),
        ],
        [
            [
                cell(
                    excursion.identifier, _detail(excursion), sub=_what(excursion), identifier=True
                ),
                excursion.location.code,
                when(excursion.started_at),
                excursion_status(excursion),
            ]
            for excursion in found
        ],
        "",
        note=note,
    )


def location_section(location):
    """The latest excursions at a location."""
    found = list(StorageExcursion.objects.filter(location=location).order_by("-started_at")[:20])
    return section(
        "Storage excursions",
        [
            ("Excursion", False),
            ("Began", False),
            ("Ended", False, "low"),
            ("Status", False),
        ],
        [
            [
                cell(
                    excursion.identifier, _detail(excursion), sub=_what(excursion), identifier=True
                ),
                when(excursion.started_at),
                _ended(excursion),
                excursion_status(excursion),
            ]
            for excursion in found
        ],
        "No excursion is recorded at this location.",
        note="The latest 20; the list of storage excursions filters by location."
        if len(found) == 20
        else "",
    )


def record_action(location):
    return action(
        "Record excursion", reverse("stability:excursion_new") + f"?location={location.pk}"
    )
