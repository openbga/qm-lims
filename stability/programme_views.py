"""The enrolment record on a protocol, on a lot and by year and primary packaging."""

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from core.services import require_role
from laboratory import ui
from quality.models import Lot

from . import enrolment, services
from .forms import ProductionForm, ReasonForm
from .models import NoProduction, Protocol
from .programme import programme


def line_url(line, name="enrolment"):
    return reverse(f"stability:{name}", args=[line.protocol.pk, line.year, line.position])


def rule_facts(protocol):
    if not protocol.material_id:
        return []
    return [
        ("Ongoing stability material", str(protocol.material)),
        (
            "Yearly batches by primary packaging",
            ", ".join(f"{row['type']} · {row['batches']}" for row in protocol.annual_batches),
        ),
    ]


def _find_line(pk, year, position):
    protocol = get_object_or_404(Protocol, pk=pk, state__in=enrolment.APPROVED)
    for line in programme(code=protocol.code).lines:
        if (line.protocol.pk, line.year, line.position) == (pk, year, position):
            return line
    raise Http404("This protocol version has no such yearly line.")


def _crumbs(line):
    return [
        ("Stability and retention", reverse("stability:overview")),
        (line.protocol.identifier, reverse("stability:protocol_detail", args=[line.protocol.pk])),
    ]


def _lot(lot, *, show_state=False):
    return ui.cell(
        lot.number,
        reverse("quality:lot_detail", args=[lot.pk]),
        sub=lot.get_state_display() if show_state else "",
        identifier=True,
    )


def _placements(title, entries, *, note=""):
    return ui.section(
        title,
        [
            ("Study", False),
            ("Lot", False),
            ("Manufacture", False),
            ("Packaging", False),
            ("Time zero", False),
            ("Study protocol", False),
            ("Enrolment", False),
        ],
        [
            [
                ui.cell(
                    row.study.identifier,
                    reverse("stability:study_detail", args=[row.study.pk]),
                    sub=row.study.get_state_display(),
                    identifier=True,
                ),
                _lot(row.study.lot, show_state=True),
                ui.calendar_day(row.facts.manufactured) if row.facts else "",
                row.study.packaging,
                ui.cell(
                    ui.calendar_day(row.study.start_date), sub="Late start" if row.late else ""
                ),
                ui.cell(
                    row.study.protocol.identifier,
                    reverse("stability:protocol_detail", args=[row.study.protocol_id]),
                    identifier=True,
                ),
                ui.cell(row.explanation, wrap=True),
            ]
            for row in entries
        ],
        "No studies recorded.",
        note=note,
    )


def _study_sections(title, entries):
    return [
        _placements(title, [row for row in entries if not row.study.additional_reason]),
        _placements(
            "Additional studies",
            [row for row in entries if row.study.additional_reason],
            note="These studies do not count toward the yearly requirement.",
        ),
    ]


def _unplaced(lots, quality):
    return ui.section(
        "Lots to place",
        [("Lot", False), ("State", False), ("Production facts", False)],
        [
            [
                _lot(lot),
                lot.get_state_display(),
                ui.cell(
                    "Correct production facts"
                    if lot.programme_conflict
                    else "Record production facts",
                    reverse("stability:production", args=[lot.pk]),
                    sub="Material changed" if lot.programme_conflict else "",
                )
                if quality
                else "Material changed"
                if lot.programme_conflict
                else "Not recorded",
            ]
            for lot in lots
        ],
        "All eligible lots have production facts.",
        note="Only production facts establish the year and packaging. The receipt day does not.",
    )


def protocol_sections(protocol, user):
    if not protocol.material_id or protocol.state not in enrolment.APPROVED:
        return []
    result = programme(code=protocol.code, material_id=protocol.material_id)
    entries = [record for line in result.lines for record in line.studies] + result.outside
    entries.sort(
        key=lambda row: (
            -(row.facts.year if row.facts else 0),
            row.study.packaging,
            row.study.start_date,
        )
    )
    return [
        ui.section(
            "Yearly enrolment",
            [
                ("Year and packaging", False),
                ("Rule", False),
                ("Lots", True),
                ("Status", False),
                ("Details", False),
            ],
            [
                [
                    ui.cell(f"{line.year} · {line.packaging}", line_url(line)),
                    line.protocol.identifier,
                    ui.cell(f"{line.total} of {line.required}", numeric=True),
                    ui.status(line.status, line.tone),
                    ui.cell(line.note, wrap=True),
                ]
                for line in result.lines
            ],
            "No annual lines in force for this material.",
            note="Open a line to see candidates. Each lot counts once across approved versions.",
        ),
        _unplaced(result.unplaced.get(protocol.material_id, ()), "quality" in ui.roles_of(user)),
        *_study_sections("Studies by year", entries),
    ]


def _candidates(line, author):
    def start(lot):
        if not author:
            return ""
        if not line.current_packaging:
            return "No current version for this packaging"
        if line.active.specification_id and not lot.programme_assigned:
            return ui.cell("Assign requirements first", reverse("sampling:lot", args=[lot.pk]))
        params = urlencode(
            {"protocol": line.active.pk, "lot": lot.pk, "packaging": line.current_packaging}
        )
        return ui.cell("Start study", reverse("stability:study_new") + "?" + params)

    return ui.section(
        "Candidate lots",
        [
            ("Lot", False),
            ("Manufacture", False),
            ("Basis", False),
            ("State", False),
            ("Counted", False),
            ("Next", False),
        ],
        [
            [
                _lot(lot),
                ui.calendar_day(facts.manufactured),
                ui.cell(facts.basis, wrap=True),
                lot.get_state_display(),
                "Yes" if lot.pk in line.counted else "No",
                start(lot),
            ]
            for lot, facts in line.candidates
        ],
        "No eligible lots recorded for this packaging and year.",
    )


def _confirmation_history(statements, current):
    return ui.section(
        "No production confirmations",
        [
            ("Rule", False),
            ("Recorded", False),
            ("By", False),
            ("Reason", False),
            ("Status", False),
        ],
        [
            [
                entry.protocol.identifier,
                ui.when(entry.recorded_at),
                ui.person(entry.recorded_by),
                ui.cell(entry.reason, wrap=True),
                "In force" if entry == current else "Superseded",
            ]
            for entry in statements
        ],
        "No production confirmations recorded.",
    )


def _can_confirm(line):
    return not (line.has_facts or line.confirmation)


@login_required
@require_safe
def line_detail(request, pk, year, position):
    ui.access(request.user)
    line = _find_line(pk, year, position)
    roles = ui.roles_of(request.user)
    quality = "quality" in roles
    statement = line.confirmation
    # The statement that was true before a correction is still evidence. List every
    # statement for this line, including those made under an earlier version.
    statements = [
        entry
        for entry in NoProduction.objects.filter(
            protocol__code=line.protocol.code,
            protocol__material_id=line.protocol.material_id,
            year=year,
        ).select_related("protocol", "recorded_by")
        if enrolment.packaging_key(entry.packaging) == enrolment.packaging_key(line.packaging)
    ]
    facts = [
        ("Material", str(line.protocol.material)),
        ("Year of manufacture", year),
        ("Primary packaging", line.packaging),
        ("Distinct lots on study", f"{line.total} of {line.required}"),
        (
            "Rule",
            ui.cell(
                line.protocol.identifier,
                reverse("stability:protocol_detail", args=[pk]),
                identifier=True,
            ),
        ),
    ]
    if line.note:
        facts.append(("Details", line.note))
    if statement:
        facts.extend(
            [
                ("No production confirmed by", ui.person(statement.recorded_by)),
                ("Recorded", ui.when(statement.recorded_at)),
                ("Reason", statement.reason),
            ]
        )
    return ui.record_page(
        request,
        identifier=line.protocol.code,
        title=f"{line.year} · {line.packaging}",
        crumbs=[*_crumbs(line), ("Yearly enrolment", None)],
        state=ui.status(line.status, line.tone),
        facts=facts,
        actions=[
            ui.action("Confirm no production", line_url(line, "no_production"), True)
            if quality and _can_confirm(line)
            else None,
        ],
        sections=[
            _candidates(line, roles.intersection(services.AUTHORS)),
            _unplaced(line.unplaced, quality),
            *_study_sections("Studies", line.studies),
            *([_confirmation_history(statements, statement)] if statements else []),
        ],
        related=[line.protocol, *statements],
    )


@login_required
@require_http_methods(["GET", "POST"])
def no_production(request, pk, year, position):
    require_role(request.user, "quality")
    line = _find_line(pk, year, position)
    back = line_url(line)
    if not _can_confirm(line):
        messages.warning(request, "Production facts or a confirmation already exist for this line.")
        return redirect(back)
    form = ReasonForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        recorded, _ = ui.run_form(
            request,
            form,
            lambda: enrolment.confirm_none(
                actor=request.user,
                protocol=line.protocol,
                year=year,
                packaging=line.packaging,
                **form.cleaned_data,
            ),
        )
        if recorded:
            messages.success(request, "No production confirmed for this packaging and year.")
            return redirect(back)
    return ui.form_page(
        request,
        form,
        title="Confirm no production",
        crumbs=[*_crumbs(line), ("Yearly enrolment", back), ("Confirm no production", None)],
        intro=f"Confirm that no {line.protocol.material} was produced in {line.packaging} "
        f"in {year}. Lots still to place: {len(line.unplaced)}. Check the production "
        "record first. A later record of production reopens this line.",
        submit="Confirm no production",
        cancel_url=back,
    )


@login_required
@require_http_methods(["GET", "POST"])
def production(request, pk):
    require_role(request.user, "quality")
    lot = get_object_or_404(Lot, pk=pk)
    back = reverse("quality:lot_detail", args=[pk])
    data = enrolment.on_lot(lot)
    protocol, current = data["protocol"], data["current"]
    if not protocol:
        messages.warning(request, "The lot needs an unambiguous material on an approved programme.")
        return redirect(back)
    title = "Correct production facts" if current else "Record production facts"
    initial = {"expected_revision": lot.revision, "expected_id": current.pk if current else None}
    if current and not data["mismatch"]:
        initial.update(
            year=current.year,
            manufactured_on=current.manufactured_on,
            packaging=current.packaging,
            basis=current.basis,
        )
    form = ProductionForm(
        request.POST if request.method == "POST" else None,
        initial=initial,
        material_id=protocol.material_id,
    )
    if request.method == "POST" and form.is_valid():
        recorded, _ = ui.run_form(
            request,
            form,
            lambda: enrolment.record_production(
                actor=request.user, protocol=protocol, lot=lot, **form.cleaned_data
            ),
        )
        if recorded:
            messages.success(
                request, "Production facts recorded. Yearly enrolment reflects the new facts."
            )
            return redirect(back)
    return ui.form_page(
        request,
        form,
        title=title,
        crumbs=[("Lots", reverse("quality:lot_list")), (lot.number, back), (title, None)],
        intro=f"Lot {lot.number} · {protocol.material}. Use the manufacturing record. "
        "Corrections keep every earlier entry and can change which studies count."
        + (
            " The lot's material has changed. Check all the facts for this material."
            if data["mismatch"]
            else ""
        ),
        submit=title,
        cancel_url=back,
    )
