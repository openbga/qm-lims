"""Forms and record sections for instrument checks between calibrations."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from catalog.units import INPUT_UNITS
from core import device_formats
from core.services import require_role

from . import check_status
from . import instrument_checks as checks
from .forms import SigningForm, reason_field
from .models import CheckReading, Equipment, InstrumentCheck, InstrumentCheckPlan
from .ui import action, cell, person, refused, roles_of, run_form, section, sign_page, status, when
from .views import _equipment_crumbs


def _back(item):
    return reverse("laboratory:equipment_detail", args=[item.pk])


def _point_text(point):
    return f"{point['reference']} · {point['expected']} ± {point['tolerance']} {point['unit']}"


def _decimal(label, unit="", **kwargs):
    return forms.DecimalField(
        label=label,
        max_digits=checks.DIGITS,
        decimal_places=checks.PLACES,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "unit": unit}),
        **kwargs,
    )


class PlanForm(forms.Form):
    expected_version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    interval_days = forms.IntegerField(
        min_value=1,
        max_value=checks.MAX_INTERVAL,
        initial=1,
        label="Interval in days",
        help_text="Enter 1 for each day of use. The first check is due on approval.",
    )
    blocks_use = forms.BooleanField(label="Block use when the check is missing", required=False)
    reason = reason_field(max_length=2000)


class PointForm(forms.Form):
    reference = forms.CharField(label="Reference", max_length=200)
    expected = _decimal("Expected value")
    tolerance = _decimal("Tolerance", min_value=0)
    unit = forms.ChoiceField(choices=[("", "Select a unit"), *INPUT_UNITS])


PointForms = forms.formset_factory(
    PointForm,
    min_num=1,
    validate_min=True,
    extra=1,
    max_num=checks.MAX_POINTS,
    validate_max=True,
    absolute_max=checks.MAX_POINTS,
)


@login_required
@require_http_methods(["GET", "POST"])
def check_plan_new(request, pk):
    require_role(request.user, "quality")
    item = get_object_or_404(Equipment, pk=pk)
    latest = item.check_plans.first()
    form = PlanForm(
        request.POST or None, initial={"expected_version": latest.version if latest else 0}
    )
    points = PointForms(request.POST or None, prefix="points")
    if request.method == "POST" and form.is_valid() and points.is_valid():
        plan, _ = run_form(
            request,
            form,
            lambda: checks.draft_plan(
                actor=request.user,
                equipment=item,
                points=[p for p in points.cleaned_data if p],
                **form.cleaned_data,
            ),
        )
        if plan:
            messages.success(
                request, f"Check version {plan.version} drafted for independent approval."
            )
            return redirect(_back(item))
    title = "New check version"
    return render(
        request,
        "ops/check_plan.html",
        {
            "page_title": title,
            "crumbs": _equipment_crumbs(item, title),
            "equipment": item,
            "form": form,
            "formset": points,
            "cancel_url": _back(item),
        },
        status=422 if request.method == "POST" else 200,
    )


@login_required
@require_http_methods(["GET", "POST"])
def check_plan_approve(request, pk):
    require_role(request.user, "quality")
    plan = get_object_or_404(
        InstrumentCheckPlan.objects.select_related("equipment", "created_by"), pk=pk
    )
    form = SigningForm(request.POST or None, initial={"expected_revision": plan.revision})
    title = "Approve check version"
    back = _back(plan.equipment)
    return sign_page(
        request,
        form,
        title=title,
        identifier=str(plan),
        meaning="approved",
        meaning_text="You approve the points, interval and rule for use with immediate effect.",
        button="Sign and approve",
        facts=[
            ("Drafted by", person(plan.created_by)),
            ("Interval", plan.interval),
            ("Missing check blocks use", "Yes" if plan.blocks_use else "No"),
            *((f"Point {i}", _point_text(point)) for i, point in enumerate(plan.points, 1)),
        ],
        revision=plan.revision,
        cancel_url=back,
        denial=checks.approval_refusal(plan, request.user),
        run=lambda data: checks.approve_plan(
            actor=request.user,
            plan=plan,
            expected_revision=data["expected_revision"],
            reason=data["reason"],
            pin=data["pin"],
        ),
        success="Instrument check approved.",
        success_url=back,
        crumbs=_equipment_crumbs(plan.equipment, title),
    )


class EntryForm(forms.Form):
    expected_latest = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def __init__(self, data, plan, prior):
        super().__init__(data, initial={"expected_latest": prior.pk if prior else plan.last_entry})
        self.points = plan.points
        self.prior = prior
        for i, point in enumerate(self.points, 1):
            original = prior.readings[i - 1] if prior else {}
            self.fields[f"reference_{i}"] = forms.CharField(
                label="Reference used", max_length=200, initial=original.get("reference")
            )
            self.fields[f"value_{i}"] = _decimal(
                "Reading", point["unit"], initial=original.get("value")
            )
            if not prior:
                self.fields[f"reading_value_{i}"] = forms.IntegerField(
                    min_value=1, max_value=2**63 - 1, required=False, widget=forms.HiddenInput
                )
        if prior:
            self.fields["reason"] = reason_field("Reason for correction", max_length=2000)

    def grouped(self):
        for i, point in enumerate(self.points, 1):
            yield f"Point {i} · {_point_text(point)}", [self[f"reference_{i}"], self[f"value_{i}"]]
        if self.prior:
            yield "Correction", [self["reason"]]

    def readings(self):
        return [
            {
                "reference": self.cleaned_data[f"reference_{i}"],
                # A capture must match the exact string supplied by the device.
                "value": self[f"value_{i}"].value().strip(),
                "capture": self.cleaned_data.get(f"reading_value_{i}"),
            }
            for i in range(1, len(self.points) + 1)
        ]


def _summary(capture):
    from analytical.readings import summary

    return {**summary(capture), "failed": not capture.passed}


def _options(plan, form, actor):
    connection = plan.equipment.connection
    if not connection:
        return None
    fields = [
        {
            "name": f"value_{i}",
            "target": str(i),
            "unit": point["unit"],
            "label": f"Point {i}",
            "instruments": [connection.pk],
        }
        for i, point in enumerate(plan.points, 1)
        if connection.format.kind == device_formats.kind_for(point["unit"])
    ]
    if not fields:
        return None
    taken = {}
    if form.is_bound:
        for capture in CheckReading.objects.filter(
            plan=plan,
            read_by=actor,
            entry__isnull=True,
            pk__in=[
                value
                for key, value in form.cleaned_data.items()
                if key.startswith("reading_value_") and value
            ],
        ):
            name = f"value_{capture.position}"
            if form[f"reading_{name}"].value() == str(capture.pk):
                taken[name] = _summary(capture)
    return {
        "url": reverse("laboratory:check_read", args=[plan.pk]),
        "fields": fields,
        "instruments": [connection.browser()],
        "taken": taken,
    }


def _entry(request, plan, prior=None):
    title = "Correct check" if prior else "Record check"
    back = _back(plan.equipment)
    form = EntryForm(request.POST or None, plan, prior)
    if request.method == "POST" and form.is_valid():
        entry, _ = run_form(
            request,
            form,
            lambda: checks.record_check(
                actor=request.user,
                plan=plan,
                readings=form.readings(),
                expected_latest=form.cleaned_data["expected_latest"],
                corrects=prior,
                reason=form.cleaned_data.get("reason", ""),
            ),
        )
        if entry:
            if entry.passed:
                messages.success(request, "Instrument check passed.")
            else:
                messages.warning(
                    request, "Instrument check failed. The equipment is out of service."
                )
            return redirect(back)
    return render(
        request,
        "ops/check_entry.html",
        {
            "page_title": title,
            "crumbs": _equipment_crumbs(plan.equipment, title),
            "plan": plan,
            "form": form,
            "prior": prior,
            "cancel_url": back,
            "reading_options": _options(plan, form, request.user) if not prior else None,
        },
        status=422 if request.method == "POST" else 200,
    )


@login_required
@require_http_methods(["GET", "POST"])
def check_new(request, pk):
    require_role(request.user, "analyst")
    plan = get_object_or_404(InstrumentCheckPlan.objects.select_related("equipment"), pk=pk)
    current = check_status.current_plans().filter(pk=pk).select_related("equipment").first()
    if not current:
        messages.error(request, checks.STALE)
        return redirect(_back(plan.equipment))
    return _entry(request, current)


@login_required
@require_http_methods(["GET", "POST"])
def check_correct(request, pk):
    require_role(request.user, "analyst")
    prior = get_object_or_404(InstrumentCheck.objects.select_related("plan__equipment"), pk=pk)
    if hasattr(prior, "correction"):
        messages.error(request, checks.STALE_ENTRY)
        return redirect(_back(prior.plan.equipment))
    return _entry(request, prior.plan, prior)


@login_required
@require_POST
def check_read(request, pk):
    require_role(request.user, "analyst")
    plan = get_object_or_404(InstrumentCheckPlan, pk=pk)
    try:
        position = int(request.POST.get("target", ""))
        connection = int(request.POST.get("connection", ""))
    except ValueError:
        return JsonResponse({"error": "Select a point and data connection."}, status=422)
    try:
        reading = checks.take_reading(
            actor=request.user,
            plan=plan,
            position=position,
            connection_id=connection,
            response=request.POST.get("response", ""),
        )
    except ValidationError as exc:
        return JsonResponse({"error": " ".join(exc.messages)}, status=422)
    return JsonResponse(_summary(reading), status=201)


def _verdict(passed):
    return status("Pass", "success") if passed else status("Fail", "danger")


def reading_lines(entry):
    """Use the same point values and verdicts in the full checks and the equipment log."""
    for point, row in zip(entry.plan.points, entry.readings, strict=True):
        verdict = "Pass" if row["passed"] else "Fail"
        source = f" · Device reading {row['capture']}" if row.get("capture") else ""
        yield f"{row['reference']} · {row['value']} {point['unit']} · {verdict}{source}"


def check_panels(item, user):
    """Check facts and actions on the equipment record, with the original readings."""
    from django.utils.html import format_html_join

    roles = roles_of(user)
    actions, sections = [], []
    if "quality" in roles:
        actions.append(
            action(
                "New check version", reverse("laboratory:check_plan_new", args=[item.pk]), more=True
            )
        )
    plans = list(item.check_plans.select_related("equipment", "created_by"))
    if not plans:
        return None, actions, sections, []
    latest = plans[0]
    current = check_status.current_plans().filter(equipment=item).first()
    if "quality" in roles and not latest.approved_at:
        actions.append(
            refused(checks.OWN_PLAN)
            if latest.created_by_id == user.pk
            else action(
                "Approve check version", reverse("laboratory:check_plan_approve", args=[latest.pk])
            )
        )
    if "analyst" in roles and current:
        actions.append(action("Record check", reverse("laboratory:check_new", args=[current.pk])))

    versions = []
    for plan in plans:
        if plan == current:
            state = status("In force", "success")
        elif plan == latest:
            state = status("Awaiting approval", "progress")
        elif plan.approved_at:
            state = status("Replaced")
        else:
            state = status("Earlier draft")
        versions.append(
            [
                f"Version {plan.version}",
                state,
                cell(
                    format_html_join("", "<div>{}</div>", ((_point_text(p),) for p in plan.points)),
                    wrap=True,
                ),
                plan.interval,
                "Yes" if plan.blocks_use else "No",
                person(plan.created_by),
            ]
        )
    sections.append(
        section(
            "Check versions",
            [
                ("Version", False),
                ("State", False),
                ("Reference and limits", False),
                ("Interval", False),
                ("Missing blocks use", False),
                ("Drafted by", False),
            ],
            versions,
            "No check versions.",
            note="Each version needs a second quality person's approval.",
        )
    )
    entries = list(
        InstrumentCheck.objects.filter(plan__equipment=item).select_related(
            "plan", "recorded_by", "correction"
        )[:25]
    )
    rows = []
    for entry in entries:
        correction = getattr(entry, "correction", None)
        rows.append(
            [
                cell(str(entry), sub=f"Version {entry.plan.version}"),
                _verdict(entry.passed),
                cell(
                    format_html_join(
                        "", "<div>{}</div>", ((line,) for line in reading_lines(entry))
                    ),
                    wrap=True,
                ),
                cell(when(entry.checked_at), sub=person(entry.recorded_by)),
                cell(f"Corrects check {entry.corrects_id}", sub=entry.reason, wrap=True)
                if entry.corrects_id
                else "",
                f"Corrected by check {correction.pk}"
                if correction
                else (
                    cell("Correct check", reverse("laboratory:check_correct", args=[entry.pk]))
                    if "analyst" in roles
                    else ""
                ),
            ]
        )
    sections.append(
        section(
            "Instrument checks",
            [
                ("Check", False),
                ("Outcome", False),
                ("Reference and readings", False),
                ("Checked", False),
                ("Correction", False),
                ("Action", False),
            ],
            rows,
            "No instrument checks recorded.",
            note="Latest 25 entries by check time. A correction keeps the original check time.",
        )
    )
    captures = list(
        CheckReading.objects.filter(plan__equipment=item).select_related("plan", "read_by")[:25]
    )
    if captures:
        sections.append(
            section(
                "Device readings for checks",
                [
                    ("Reading", False),
                    ("Point", False),
                    ("As sent", False),
                    ("Outcome", False),
                    ("Read", False),
                    ("Check", False),
                ],
                [
                    [
                        f"Device reading {r.pk}",
                        f"Version {r.plan.version} · Point {r.position}",
                        cell(r.response_text, wrap=True),
                        _verdict(r.passed),
                        cell(when(r.read_at), sub=person(r.read_by)),
                        f"Check {r.entry_id}" if r.entry_id else "Unused",
                    ]
                    for r in captures
                ],
                "No readings.",
                note="Latest 25 readings, including those left off a check.",
            )
        )
    return current, actions, sections, [*plans, *entries, *captures]
