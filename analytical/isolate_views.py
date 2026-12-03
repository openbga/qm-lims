"""Pages of the isolates of a lot's tests: the list, an isolate's record, recording an isolate
and its identification, and signing the review of an identification (HTTP only; the rules are
in ``analytical.isolates`` and ``laboratory.organisms``)."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import OuterRef, Q, Subquery
from django.db.models.functions import Lower
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from catalog.views import form_page
from catalog.web import can, run
from core.people import person
from core.services import require_role
from laboratory.organism_forms import IdentificationForm, IdentificationReviewForm
from laboratory.organism_ui import (
    FORMS,
    IDENTIFICATION_COLUMNS,
    STATES,
    current_map,
    identification_facts,
    identification_initial,
    identification_rows,
    isolate_state,
    organism_cell,
)
from laboratory.ui import (
    action,
    cell,
    list_page,
    make_filter,
    paginate,
    record_page,
    refused,
    section,
)
from laboratory.ui import sign_page as signing_page
from laboratory.ui import when as stamp
from quality.models import LotState
from trending.flora import LOTS, same_organism_fact

from . import isolates
from .forms import IsolateForm
from .models import AnalyticalTest, Isolate, IsolateIdentification

READ_ROLES = ("analyst", "reviewer", "quality", "admin", "auditor")
ANALYST = isolates.ANALYST
REVIEWER = isolates.REVIEWER
SECTION = "Testing"
ENTRY_NOTE = "What you record is kept in the audit trail under your name."
LOT_STATES = [(value, label) for value, label in LotState.choices]


def isolate_url(isolate):
    return reverse("analytical:isolate_detail", args=[isolate.pk])


def test_url(test):
    return reverse("analytical:test_detail", args=[test.pk])


def lot_url(lot_id):
    return reverse("analytical:lot_testing", args=[lot_id])


def _crumbs(*trail):
    return [
        (SECTION, reverse("analytical:test_list")),
        ("Isolates", reverse("analytical:isolate_list")),
        *trail,
    ]


def picked_from(test):
    """The test an isolate was picked from, in words: its name and code."""
    return f"{test.spec.name} ({test.test_code})"


def result_text(test):
    """The test's current replicates as recorded, or its reportable result once evaluated."""
    if test.reportable_display:
        return f"Result {test.reportable_with_unit}"
    values = "; ".join(o.value_text for o in test.current_observations())
    if not values:
        return "No result yet"
    unit = test.spec.unit
    return f"Replicates {values} {unit}".rstrip()


# The section of a test's page and of a lot's testing page ----------------------------------


ISOLATE_COLUMNS = [
    ("Isolate", False),
    ("Colony", False, "low"),
    ("Organism", False),
    ("State", False),
]
LOT_ISOLATE_COLUMNS = [
    ("Isolate", False),
    ("Test", False),
    ("Colony", False, "low"),
    ("Organism", False),
    ("State", False),
]


TEST_EMPTY = (
    "An analyst records each colony picked for identification: from a count once a replicate "
    "shows colonies, or from a presence or absence test's suspect colonies before its result is "
    "decided."
)


def test_isolate_rows(test):
    """The isolates of ``test``, oldest first, as the rows of ISOLATE_COLUMNS."""
    found = list(Isolate.objects.filter(test=test).order_by("pk"))
    current = current_map(IsolateIdentification, [i.pk for i in found])
    return [
        [
            cell(isolate.identifier, isolate_url(isolate)),
            cell(isolate.colony, wrap=True),
            organism_cell(current.get(isolate.pk)),
            isolate_state(current.get(isolate.pk)),
        ]
        for isolate in found
    ]


def lot_isolate_rows(lot):
    """The isolates of ``lot``'s tests, oldest first, as the rows of LOT_ISOLATE_COLUMNS."""
    return [
        [
            cell(isolate.identifier, isolate_url(isolate)),
            cell(
                f"{isolate.test.label} {isolate.test.test_code}",
                test_url(isolate.test),
                sub=f"Sample {isolate.test.sample.reference}",
            ),
            cell(isolate.colony, wrap=True),
            organism_cell(isolate.current),
            isolate_state(isolate.current),
        ]
        for isolate in isolates.isolates_of_lot(lot)
    ]


def isolate_offer(user, test):
    """Whether a test's page offers Record isolate: to an analyst, when recording would be
    accepted. A count with no colonies yet offers nothing; its Isolates panel says when it
    will."""
    if not can(user, ANALYST) or not isolates.takes_isolates(test):
        return False
    return not isolates.isolate_refusal(test)


# The list -------------------------------------------------------------------------------------


@login_required
def isolate_list(request):
    require_role(request.user, *READ_ROLES)
    form, data = make_filter(
        request,
        STATES,
        extra={
            "level": ("Identified to", IsolateIdentification.Level.choices),
            "form": ("Cell form", FORMS),
            "lot_state": ("Lot state", LOT_STATES),
        },
    )
    current = IsolateIdentification.objects.filter(isolate=OuterRef("pk"), replaced_by__isnull=True)
    queryset = (
        Isolate.objects.select_related("test__lot", "test__sample")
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
        number = q.upper().removeprefix("LI-")
        query = (
            Q(genus__icontains=q)
            | Q(species__icontains=q)
            | Q(test__lot__number__icontains=q)
            | Q(test__lot__material__icontains=q)
            | Q(test__test_code__icontains=q)
            | Q(colony__icontains=q)
        )
        words = q.split()
        if len(words) == 2:
            query |= Q(genus__iexact=words[0], species__iexact=words[1])
        if number.isdigit():
            query |= Q(pk=int(number))
        queryset = queryset.filter(query)
    for name, lookup in (("lot", "test__lot_id"), ("test", "test_id")):
        if (value := request.GET.get(name, "")).isdigit():
            queryset = queryset.filter(**{lookup: int(value)})
    match data.get("status"):
        case "awaiting_identification":
            queryset = queryset.filter(current_state__isnull=True)
        case "awaiting_review":
            queryset = queryset.filter(current_state=IsolateIdentification.State.AWAITING_REVIEW)
        case "identified":
            queryset = queryset.filter(current_state=IsolateIdentification.State.REVIEWED)
    if data.get("level"):
        queryset = queryset.filter(current_level=data["level"])
    if data.get("form"):
        queryset = queryset.filter(current_form=data["form"])
    if data.get("lot_state"):
        queryset = queryset.filter(test__lot__state=data["lot_state"])
    page, sort, descending = paginate(
        request,
        queryset,
        {
            "isolate": ["id"],
            "organism": ["genus_key", "species_key", "id"],
            "lot": ["test__lot__number", "id"],
            "recorded": ["recorded_at", "id"],
        },
        "-isolate",
    )
    current_ids = current_map(IsolateIdentification, [i.pk for i in page])
    rows = []
    for isolate in page:
        identification = current_ids.get(isolate.pk)
        test = isolate.test
        rows.append(
            [
                cell(isolate.identifier, isolate_url(isolate)),
                organism_cell(identification),
                cell(test.lot.number, lot_url(test.lot_id), sub=test.lot.material),
                cell(
                    f"{test.label} {test.test_code}",
                    test_url(test),
                    sub=f"Sample {test.sample.reference}",
                ),
                stamp(isolate.recorded_at),
                identification.get_method_display() if identification else "",
                isolate_state(identification),
            ]
        )
    return list_page(
        request,
        title="Isolates",
        intro="Microorganisms picked from the counts and the presence or absence tests of lots "
        "and what each was identified as. A lot is released only once every isolate of its "
        "tests has a reviewed identification.",
        noun="isolates",
        columns=[
            ("Isolate", "isolate", False),
            ("Organism", "organism", False),
            ("Lot", "lot", False),
            ("Test", None, False, "low"),
            ("Recorded", "recorded", False),
            ("Method", None, False, "low"),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="An analyst records an isolate from a lot's count in CFU that shows colonies, "
        "or from a test for the presence or absence of a microorganism, on the test's page.",
    )


# An isolate -----------------------------------------------------------------------------------


def _isolate(pk):
    return get_object_or_404(
        Isolate.objects.select_related("test__lot", "test__sample", "recorded_by"), pk=pk
    )


def _actions(user, isolate, current):
    if refusal := isolates.lot_refusal(isolate.test.lot):
        return [refused(refusal)] if can(user, ANALYST, REVIEWER) else []
    actions = []
    record = reverse("analytical:identification_record", args=[isolate.pk])
    if can(user, ANALYST):
        if current is None:
            actions.append(action("Record identification", record, True))
        else:
            actions.append(
                action(
                    "Replace identification",
                    record,
                    more=current.state == IsolateIdentification.State.REVIEWED,
                )
            )
    if current is not None and current.state == IsolateIdentification.State.AWAITING_REVIEW:
        if can(user, REVIEWER):
            if denial := isolates.review_denial(user, isolate, current):
                actions.insert(0, refused(denial))
            else:
                actions.append(
                    action(
                        "Review identification",
                        reverse("analytical:identification_review", args=[isolate.pk]),
                        True,
                    )
                )
    return actions


def _notice(isolate, current):
    lot = isolate.test.lot
    if lot.state == LotState.RELEASED:
        return {
            "tone": "info",
            "label": "Lot released",
            "text": f"Lot {lot.number} was released with this isolate as identified here. Its "
            "isolates and their identifications no longer change.",
        }
    waits = " The lot is not released until then." if lot.state == LotState.QUARANTINE else ""
    if current is None:
        return {
            "tone": "warning",
            "label": "Awaiting identification",
            "text": "Record what the isolate was identified as once the result is in, then a "
            f"reviewer reviews it.{waits}",
        }
    if current.state == IsolateIdentification.State.AWAITING_REVIEW:
        return {
            "tone": "warning",
            "label": "Awaiting review",
            "text": "A reviewer who recorded neither the isolate nor this identification reviews "
            f"it.{waits}",
        }
    return None


@login_required
def isolate_detail(request, pk):
    require_role(request.user, *READ_ROLES)
    isolate = _isolate(pk)
    test = isolate.test
    found = list(
        IsolateIdentification.objects.filter(isolate=isolate)
        .select_related("contract_laboratory", "recorded_by")
        .order_by("pk")
    )
    replaced = {i.replaces_id for i in found if i.replaces_id}
    current = next((i for i in found if i.pk not in replaced), None)
    facts = [
        ("Organism", organism_cell(current)),
        *filter(None, [same_organism_fact(LOTS, isolate, current)]),
        ("Lot", cell(test.lot.number, lot_url(test.lot_id), sub=test.lot.material)),
        ("Sample", cell(test.sample.reference, sub=stamp(test.sample.collected_at))),
        (
            "Picked from",
            cell(
                f"{test.label} {picked_from(test)}",
                test_url(test),
                sub=result_text(test),
            ),
        ),
        ("Acceptance", test.spec.acceptance),
        ("Colony", cell(isolate.colony, wrap=True)),
        ("Recorded by", person(isolate.recorded_by)),
        ("Recorded", stamp(isolate.recorded_at)),
    ]
    return record_page(
        request,
        identifier=isolate.identifier,
        title=f"Isolate {isolate.identifier} · {test.lot.number}",
        crumbs=_crumbs((isolate.identifier, None)),
        state=isolate_state(current),
        facts=facts,
        meta=[("Revision", isolate.revision)],
        actions=_actions(request.user, isolate, current),
        notice=_notice(isolate, current),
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
    test = get_object_or_404(AnalyticalTest.objects.select_related("lot", "sample"), pk=pk)
    detail = test_url(test)
    if refusal := isolates.isolate_refusal(test):
        messages.error(request, refusal)
        return redirect(detail)
    form = IsolateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        isolate = run(
            form,
            lambda: isolates.record_isolate(
                actor=request.user, test=test, colony=form.cleaned_data["colony"]
            ),
        )
        if isolate:
            messages.success(
                request, f"{isolate.identifier} recorded from {test.label} {test.test_code}."
            )
            return redirect(isolate_url(isolate))
    return form_page(
        request,
        form,
        title=f"Record isolate · {test.label}",
        crumbs=[
            (SECTION, reverse("analytical:test_list")),
            (test.lot.number, lot_url(test.lot_id)),
            (test.label, detail),
            ("Record isolate", None),
        ],
        cancel_url=detail,
        submit_label="Record isolate",
        audit_note=ENTRY_NOTE,
        intro="Record each colony picked for identification, one isolate at a time. Record what "
        "it was identified as from the isolate's page once the result is in."
        + (
            " The lot is not released until every isolate of its tests has a reviewed "
            "identification."
            if test.lot.state == LotState.QUARANTINE
            else ""
        ),
        facts=[
            ("Lot", f"{test.lot.number} · {test.lot.material}"),
            ("Sample", test.sample.reference),
            ("Test", f"{test.label} {picked_from(test)}"),
            ("Acceptance", test.spec.acceptance),
            ("Result", result_text(test)),
        ],
    )


def _isolate_facts(isolate):
    test = isolate.test
    return [
        ("Isolate", isolate.identifier),
        ("Lot", f"{test.lot.number} · sample {test.sample.reference}"),
        ("Picked from", f"{test.label} {picked_from(test)}"),
        ("Colony", cell(isolate.colony, wrap=True)),
    ]


@login_required
@require_http_methods(["GET", "POST"])
def identification_record(request, pk):
    require_role(request.user, ANALYST)
    isolate = _isolate(pk)
    detail = isolate_url(isolate)
    if refusal := isolates.lot_refusal(isolate.test.lot):
        messages.error(request, refusal)
        return redirect(detail)
    current = isolates.current_identification(isolate)
    form = IdentificationForm(
        request.POST or None,
        replacing=current is not None,
        initial={**identification_initial(current), "expected_revision": isolate.revision},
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
    facts = _isolate_facts(isolate)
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
        shown = IsolateIdentification.objects.filter(
            pk=data["identification"], isolate=isolate
        ).first()
        if shown is None:
            raise ValidationError("Reload the page: it showed no identification of this isolate.")
        return isolates.review_identification(
            actor=request.user,
            pin=data["pin"],
            identification=shown,
            expected_revision=data["expected_revision"],
            reason=data["reason"],
        )

    facts = _isolate_facts(isolate) + identification_facts(current)
    facts = [(label, value) for label, value in facts if value not in ("", None)]
    return signing_page(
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
