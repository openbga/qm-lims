"""Opening and independently concluding additional testing on a released lot."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from analytical import sample_use, sample_use_views
from analytical import services as analytical
from analytical.contracts import parse_requirement
from analytical.isolate_views import subject_section
from analytical.isolates import isolates_of, named
from analytical.views import source_label
from catalog.forms import GroupedForm
from catalog.units import QUANTITY_UNITS, plain
from catalog.web import run
from core.forms import mark_required_when
from core.lookups import RemoteSelect
from core.people import person
from core.services import require_role
from impact.models import Assessment
from laboratory.forms import SigningForm
from laboratory.ui import (
    action,
    calendar_day,
    cell,
    external_link,
    record_page,
    refused,
    section,
    sign_page,
    when,
)

from . import additional_testing as extra
from . import reassessment
from .models import Lot, Reassessment
from .reassessment_views import _crumbs, _lot_url, _test_state, state_cell
from .views import access, action_page, lot_facts

SAMPLE_FIELDS = (
    "sample_reference",
    "sampled_on",
    "quantity",
    "quantity_unit",
    "containers",
    "storage",
)
EMPTY = [("", "—")]


class WithdrawalChoice(forms.ModelChoiceField):
    def label_from_instance(self, step):
        return " · ".join(
            filter(
                None,
                [
                    step.identifier,
                    step.reserve.identifier,
                    step.reference,
                    f"{plain(step.quantity)} {step.reserve.quantity_unit}",
                ],
            )
        )


class AdditionalTestingForm(GroupedForm):
    event = forms.ChoiceField(
        label="Reason for testing", choices=EMPTY + Reassessment.Event.choices
    )
    event_number = forms.CharField(label="Event number", max_length=60)
    selected_tests = forms.MultipleChoiceField(
        label="Tests",
        widget=forms.CheckboxSelectMultiple,
        help_text="Choose at least one. Only tests for a single sample are available.",
    )
    origin = forms.ChoiceField(
        label="Sample origin",
        choices=EMPTY + Reassessment.Origin.choices,
        help_text="For a reserve, choose the withdrawal and leave the other details blank. "
        "For a returned or new sample, enter all six details below.",
    )
    withdrawal = WithdrawalChoice(
        label="Reserve withdrawal",
        queryset=None,
        required=False,
        help_text="Only unused withdrawals from this lot are listed. Custody supplies the details.",
    )
    sample_reference = forms.CharField(label="Sample reference", max_length=80, required=False)
    sampled_on = forms.DateField(
        label="Date taken or returned",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        required=False,
    )
    quantity = forms.DecimalField(label="Quantity", max_digits=14, decimal_places=4, required=False)
    quantity_unit = forms.ChoiceField(
        label="Quantity unit", choices=EMPTY + QUANTITY_UNITS, required=False
    )
    containers = forms.CharField(label="Containers", max_length=200, required=False)
    storage = forms.CharField(label="Storage", max_length=240, required=False)
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    criteria = forms.CharField(max_length=64, widget=forms.HiddenInput)
    groups = [
        ("Event", ["event", "event_number"]),
        ("Tests at release", ["selected_tests"]),
        ("Sample", ["origin", "withdrawal"]),
        ("Returned or new sample", SAMPLE_FIELDS),
    ]

    def __init__(self, *args, lot, requirements, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["withdrawal"].queryset = extra.withdrawals(lot)
        choices = []
        for code, line in requirements.items():
            spec = parse_requirement(line)
            choices.append(
                (code, f"{spec.name} ({code}) · {spec.acceptance} · {source_label(spec.source)}")
            )
        self.fields["selected_tests"].choices = choices
        mark_required_when(self, "withdrawal", "origin", extra.ORIGIN.RESERVE)
        for name in SAMPLE_FIELDS:
            mark_required_when(self, name, "origin", extra.ORIGIN.RETURNED, extra.ORIGIN.STORED)

    def clean(self):
        data = super().clean()
        if origin := data.get("origin"):
            required = ("withdrawal",) if origin == extra.ORIGIN.RESERVE else SAMPLE_FIELDS
            for name in required:
                if name not in self.errors and data.get(name) in (None, ""):
                    self.add_error(name, "Required for this sample origin.")
        return data


class ConclusionForm(SigningForm):
    outcome = forms.ChoiceField(
        label="Comparison with release",
        choices=Reassessment.Comparison.choices,
        widget=forms.RadioSelect,
    )
    impact_assessment = forms.ModelChoiceField(
        label="Impact assessment",
        queryset=Assessment.objects.exclude(state="withdrawn"),
        widget=RemoteSelect("impact-assessments"),
        required=False,
        help_text="If results differ, choose an assessment or explain why none is needed.",
    )
    no_assessment_reason = forms.CharField(
        label="Why no assessment is needed",
        widget=forms.Textarea(attrs={"rows": 2}),
        max_length=2000,
        required=False,
    )

    def clean(self):
        data = super().clean()
        if (
            data.get("outcome")
            and not self.errors
            and (
                error := extra.follow_up_refusal(
                    data["outcome"], data.get("impact_assessment"), data.get("no_assessment_reason")
                )
            )
        ):
            raise ValidationError(error)
        return data


def _item(pk):
    return get_object_or_404(
        Reassessment.objects.exclude(event="").select_related(
            "lot", "started_by", "withdrawal__reserve", "impact_assessment"
        ),
        pk=pk,
    )


@login_required
@require_http_methods(["GET", "POST"])
def additional_testing_new(request, pk):
    require_role(request.user, "quality")
    lot = get_object_or_404(Lot, pk=pk)
    back = _lot_url(lot)
    try:
        requirements = extra.release_requirements(lot)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect(back)
    form = AdditionalTestingForm(
        request.POST or None,
        lot=lot,
        requirements=requirements,
        initial={
            "expected_revision": lot.revision,
            "criteria": analytical.pull_criteria_hash(requirements),
        },
    )
    if request.method == "POST" and form.is_valid():
        item = run(form, lambda: extra.start(actor=request.user, lot=lot, **form.cleaned_data))
        if item:
            messages.success(request, f"{item.label} opened. The selected tests are assigned.")
            return redirect(item.detail_name, pk=item.pk)
    title = "Open additional testing"
    return action_page(
        request,
        form,
        title=title,
        crumbs=_crumbs(lot, (title, None)),
        cancel_url=back,
        submit=title,
        facts=lot_facts(lot),
        intro="Choose tests from the specification signed at release. "
        "The results stay separate from the lot's QC disposition and certificates.",
    )


def _tests_section(found, originals):
    rows = []
    for row in found.rows:
        for test in row["lineage"]:
            rows.append(
                [
                    cell(
                        test.label,
                        reverse("analytical:test_detail", args=[test.pk]),
                        sub=f"{test.spec.name} · {test.get_kind_display()}",
                    ),
                    _test_state(test),
                    " / ".join(originals.get(test.test_code, [])),
                    test.spec.acceptance,
                ]
            )
    return section(
        "Tests",
        [
            ("Test", False),
            ("Result and status", False),
            ("At release", False),
            ("Acceptance criterion", False, "medium"),
        ],
        rows,
        "No tests assigned.",
        note="Open a test to record or review it against the specification at release.",
    )


def _facts(item):
    lot = item.lot
    yield "Lot", cell(lot.number, _lot_url(lot), sub=lot.material, identifier=True)
    yield "Reason for testing", item.get_event_display()
    yield "Event number", item.event_number
    for link in extra.linked_events(item):
        yield (
            "Quality event",
            external_link(link.link, link.reference) if link.link else link.reference,
        )
    yield "Sample origin", item.get_origin_display()
    if step := item.withdrawal:
        yield (
            "Reserve withdrawal",
            cell(
                step.identifier,
                reverse("stability:reserve_detail", args=[step.reserve_id]),
                sub=step.reserve.identifier,
                identifier=True,
            ),
        )
    else:
        yield "Sample reference", item.sample_reference
    yield "Date taken or returned", calendar_day(item.sampled_on)
    yield "Quantity", f"{item.quantity_text} {item.quantity_unit}"
    yield "Containers", item.containers
    yield "Storage", item.storage
    yield "Opened by", person(item.started_by)
    yield "Opened", when(item.started_at)
    if item.decided_at:
        yield "Conclusion", item.get_outcome_display()
        yield "Concluded", when(item.decided_at)
        yield "Reason for signing", item.decision_reason
        if assessment := item.impact_assessment:
            yield (
                "Impact assessment",
                cell(
                    assessment.label,
                    reverse("impact:detail", args=[assessment.pk]),
                    sub=f"{assessment.title} · {assessment.get_state_display()}",
                ),
            )
        if item.no_assessment_reason:
            yield "Why no assessment is needed", item.no_assessment_reason


@login_required
@require_http_methods(["GET"])
def additional_testing_detail(request, pk):
    access(request.user)
    item = _item(pk)
    found = reassessment.review(item)
    actions = []
    if item.state == extra.OPEN and request.user.groups.filter(name="quality").exists():
        if denial := extra.denial(request.user, item, found, extra.participants(item)):
            actions.append(refused(denial))
        else:
            actions.append(
                action(
                    "Conclude additional testing",
                    reverse("quality:additional_testing_conclude", args=[pk]),
                    primary=True,
                )
            )
    held = sample_use.held(reassessment=item)
    originals = extra.release_results(item.lot, item.selected_tests)
    sections = [
        _tests_section(found, originals),
        sample_use_views.subject_section(
            sample_use.of_subject(reassessment=item), held, what="this sample"
        ),
    ]
    if isolates := subject_section(
        isolates_of(test__reassessment_id=item.pk),
        item.tests.all(),
        "Review every identification before concluding the testing."
        if item.state == extra.OPEN
        else "",
    ):
        sections.append(isolates)
    notice = None
    if item.state == extra.OPEN and found.blockers:
        notice = {
            "tone": "warning"
            if found.failed or any(inv.is_open for inv in found.investigations)
            else "info",
            "label": "Testing in progress",
            "text": " ".join(found.blockers),
        }
    elif found.failed:
        notice = {
            "tone": "danger",
            "label": "Out of specification",
            "text": "The signed release stays unchanged. Assess this failure separately.",
        }
    return record_page(
        request,
        identifier=item.label,
        title=f"Additional testing of {item.lot.number}",
        crumbs=_crumbs(item.lot, (item.label, None)),
        state=state_cell(item),
        facts=list(_facts(item)),
        actions=actions,
        sections=sections,
        related=[item],
        meta=[("Revision", item.revision)],
        notice=notice,
    )


@login_required
@require_http_methods(["GET", "POST"])
def additional_testing_conclude(request, pk):
    require_role(request.user, "quality")
    item = _item(pk)
    detail = reverse(item.detail_name, args=[pk])
    found = reassessment.review(item)
    denial = extra.denial(request.user, item, found, extra.participants(item))
    form = ConclusionForm(request.POST or None, initial={"expected_revision": item.revision})
    if found.failed:
        form.fields[
            "outcome"
        ].help_text = "A confirmed failure differs from the results at release."
    facts = [
        ("Lot", f"{item.lot.number} · {item.lot.material}"),
        ("Event", item.reason),
        ("Sample", f"{item.sample_reference} · {item.get_origin_display()}"),
    ]
    originals = extra.release_results(item.lot, item.selected_tests)
    for row in found.rows:
        code = row["test_code"]
        current = " / ".join(test.reportable_with_unit for test in row["tests"]) or "No result"
        facts.append((code, f"At release {', '.join(originals.get(code, []))} · Now {current}"))
    if isolates := isolates_of(test__reassessment_id=item.pk):
        facts.append(("Isolates", named(isolates)))
    title = "Conclude additional testing"
    return sign_page(
        request,
        form,
        title=title,
        identifier=item.label,
        meaning=extra.MEANING,
        meaning_text="You compare the reviewed results with the signed release. "
        "This conclusion leaves the lot's use, dates, QC disposition and certificates unchanged.",
        button="Sign and conclude",
        facts=facts,
        revision=item.revision,
        cancel_url=detail,
        run=lambda d: extra.conclude(
            actor=request.user,
            pin=d["pin"],
            item=item,
            expected_revision=d["expected_revision"],
            outcome=d["outcome"],
            reason=d["reason"],
            impact_assessment=d["impact_assessment"],
            no_assessment_reason=d["no_assessment_reason"],
        ),
        success=f"{item.label} concluded.",
        success_url=detail,
        denial=denial,
        crumbs=_crumbs(item.lot, (item.label, detail), (title, None)),
    )
