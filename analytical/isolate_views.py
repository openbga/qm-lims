"""Pages of the isolates of the tests of lots, stability pulls and reassessments: the list, an
isolate's record, recording an isolate and its identification, and signing the review of an
identification (HTTP only; the rules are in ``analytical.isolates`` and
``laboratory.organisms``)."""

import re
from dataclasses import dataclass

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce, Lower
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
    day,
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
# The isolate states, with the signed-in reviewer's own queue right after "Awaiting review".
ISOLATE_STATUS = [
    choice
    for value, label in STATES
    for choice in (
        [(value, label), ("mine", "Awaiting my review")]
        if value == "awaiting_review"
        else [(value, label)]
    )
]
LOT_TEST, STABILITY, REASSESSMENT = "lot", "stability", "reassessment"
TESTED_FOR = [
    (LOT_TEST, "Lot testing"),
    (STABILITY, "Stability pulls"),
    (REASSESSMENT, "Reassessments"),
    ("additional", "Additional testing"),
]
LOT_NUMBER = Coalesce(
    "test__lot__number", "test__pull__study__lot__number", "test__reassessment__lot__number"
)
LOT_MATERIAL = Coalesce(
    "test__lot__material", "test__pull__study__lot__material", "test__reassessment__lot__material"
)
LOT_STATE = Coalesce(
    "test__lot__state", "test__pull__study__lot__state", "test__reassessment__lot__state"
)
PULL_LABEL = re.compile(r"-P(\d+)$", re.IGNORECASE)
REASSESSMENT_LABEL = re.compile(r"^(RA|AT)-(\d+)$", re.IGNORECASE)
SUBJECT_RELATED = (
    "test__lot",
    "test__sample",
    "test__pull__study__lot",
    "test__pull__timepoint__condition",
    "test__reassessment__lot",
)


def isolate_url(isolate):
    return reverse("analytical:isolate_detail", args=[isolate.pk])


def test_url(test):
    return reverse("analytical:test_detail", args=[test.pk])


def lot_url(lot_id):
    return reverse("analytical:lot_testing", args=[lot_id])


@dataclass(frozen=True)
class TestedFor:
    """What the test an isolate is picked from belongs to, as the pages name it: the testing of
    a lot, a stability pull of one of its studies, or a reassessment of it."""

    key: str  # LOT_TEST, STABILITY or REASSESSMENT
    kind: str  # in words: Lot test, Stability pull, Reassessment
    label: str  # the lot's number, the pull's identifier, the reassessment's label
    url: str
    lot: object  # the lot whose material the test examines
    lot_url: str
    sample: str  # the sample the test examines, in words
    sampled: str  # when it was taken, in words
    source: str  # the sample with what it was taken for, as a list's second line
    waits: str  # what waits for every isolate's reviewed identification, as a sentence
    is_open: bool  # whether that decision is still to take


def tested_for(test):
    """The TestedFor of ``test`` (with its lot, sample, pull or reassessment loaded)."""
    if test.lot_id is not None:
        lot = test.lot
        url = lot_url(lot.pk)
        return TestedFor(
            LOT_TEST,
            "Lot test",
            lot.number,
            url,
            lot,
            url,
            f"Sample {test.sample.reference}",
            stamp(test.sample.collected_at),
            f"Sample {test.sample.reference}",
            "The lot is not released until every isolate of its tests has a reviewed "
            "identification.",
            lot.state == LotState.QUARANTINE,
        )
    if test.pull_id is not None:
        pull = test.pull
        study = pull.study
        label = f"{study.identifier}-P{pull.pk}"
        return TestedFor(
            STABILITY,
            "Stability pull",
            label,
            reverse("stability:pull_detail", args=[pull.pk]),
            study.lot,
            reverse("quality:lot_detail", args=[study.lot_id]),
            f"Time point {pull.timepoint}",
            f"Pulled {day(pull.pulled_on)}",
            f"Stability pull {label}",
            "The pull is not accepted until every isolate of its tests has a reviewed "
            "identification.",
            pull.state == "pulled" and study.state == "active",
        )
    item = test.reassessment
    return TestedFor(
        REASSESSMENT,
        item.subject_name,
        item.label,
        reverse(item.detail_name, args=[item.pk]),
        item.lot,
        reverse("quality:lot_detail", args=[item.lot_id]),
        f"Sample {item.sample_reference}",
        f"Sampled {day(item.sampled_on)}",
        f"{item.subject_name} {item.label}, sample {item.sample_reference}",
        f"The {item.subject_name.lower()} is not concluded until every isolate of its "
        "tests has a reviewed identification.",
        item.state == "open",
    )


def subject_fact(subject):
    """The fact that names what the test belongs to, linked to it."""
    if subject.key == LOT_TEST:
        return ("Lot", cell(subject.label, subject.url, sub=subject.lot.material, identifier=True))
    return (
        subject.kind,
        cell(
            subject.label,
            subject.url,
            sub=f"Lot {subject.lot.number} · {subject.lot.material}",
            identifier=True,
            wrap=True,  # a stability pull: study · time point
        ),
    )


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
# The Isolates section of a stability pull's or a reassessment's record page.
SUBJECT_ISOLATE_COLUMNS = LOT_ISOLATE_COLUMNS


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
            cell(isolate.identifier, isolate_url(isolate), identifier=True),
            cell(isolate.colony, wrap=True),
            organism_cell(current.get(isolate.pk)),
            isolate_state(current.get(isolate.pk)),
        ]
        for isolate in found
    ]


def lot_isolate_rows(lot):
    """The isolates of ``lot``'s tests, oldest first, as the rows of LOT_ISOLATE_COLUMNS."""
    return isolate_rows(isolates.isolates_of_lot(lot))


def isolate_rows(found):
    """The isolates ``found`` (``isolates.isolates_of``) as the rows of LOT_ISOLATE_COLUMNS."""
    return [
        [
            cell(isolate.identifier, isolate_url(isolate), identifier=True),
            cell(
                f"{isolate.test.label} {isolate.test.test_code}",
                test_url(isolate.test),
                identifier=True,
                wrap=True,
                sub=f"Sample {isolate.test.sample.reference}"
                if isolate.test.sample_id
                else isolate.test.spec.name,
            ),
            cell(isolate.colony, wrap=True),
            organism_cell(isolate.current),
            isolate_state(isolate.current),
        ]
        for isolate in found
    ]


def subject_section(found, tests, waits):
    """The Isolates section of a stability pull's or a reassessment's record page, or None when
    none of ``tests`` takes isolates and none was picked. ``waits`` says what waits for them,
    "" once it was decided."""
    if not found and not any(isolates.takes_isolates(test) for test in tests):
        return None
    return section(
        "Isolates",
        SUBJECT_ISOLATE_COLUMNS,
        isolate_rows(found),
        "No isolate recorded. An analyst records each colony picked for identification on the "
        "test's page.",
        note=f"Microorganisms picked from the counts in CFU and the presence or absence tests. "
        f"{waits}".rstrip(),
    )


def isolate_offer(user, test):
    """Whether a test's page offers Record isolate: to an analyst, when recording would be
    accepted. A count with no colonies yet offers nothing; its Isolates panel says when it
    will. Supplier results never stand in for a test of a pull or a reassessment."""
    if not can(user, ANALYST) or not isolates.takes_isolates(test):
        return False
    return not isolates.isolate_refusal(test)


# The list -------------------------------------------------------------------------------------


def isolates_to_review(user, queryset=None):
    """The isolates of ``queryset`` (all isolates by default) whose current identification
    awaits review and ``user`` may review, annotated with ``waiting_since`` (a datetime: when
    that identification was recorded, ``IsolateIdentification.recorded_at``).

    The rule of ``isolates.review_identification`` (permission ``reviewer``) and
    ``laboratory.organisms.review_refusal``: the current identification (none replaces it)
    awaits review, and ``user`` recorded neither it nor its isolate ("actor.pk in
    (identification.isolate.recorded_by_id, identification.recorded_by_id)" is refused).
    Whoever recorded an identification it replaced is not excluded. A test whose isolates are
    closed (``isolates.isolates_closed``) refuses everyone and still counts. None for an inactive
    account or one without the reviewer role."""
    queryset = Isolate.objects.all() if queryset is None else queryset
    if not can(user, REVIEWER):
        return queryset.none()
    current = IsolateIdentification.objects.filter(
        isolate=OuterRef("pk"),
        replaced_by__isnull=True,
        state=IsolateIdentification.State.AWAITING_REVIEW,
    )
    return (
        queryset.filter(Exists(current.exclude(recorded_by=user.pk)))
        .exclude(recorded_by=user.pk)
        .annotate(waiting_since=Subquery(current.values("recorded_at")[:1]))
    )


@login_required
def isolate_list(request):
    require_role(request.user, *READ_ROLES)
    form, data = make_filter(
        request,
        ISOLATE_STATUS,
        extra={
            "level": ("Identified to", IsolateIdentification.Level.choices),
            "form": ("Cell form", FORMS),
            "tested_for": ("Tested for", TESTED_FOR),
            "lot_state": ("Lot state", LOT_STATES),
        },
    )
    current = IsolateIdentification.objects.filter(isolate=OuterRef("pk"), replaced_by__isnull=True)
    queryset = (
        Isolate.objects.select_related(*SUBJECT_RELATED)
        .annotate(lot_number=LOT_NUMBER, lot_material=LOT_MATERIAL, lot_state=LOT_STATE)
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
            | Q(lot_number__icontains=q)
            | Q(lot_material__icontains=q)
            | Q(test__pull__study__identifier__icontains=q)
            | Q(test__reassessment__sample_reference__icontains=q)
            | Q(test__test_code__icontains=q)
            | Q(colony__icontains=q)
        )
        if found := PULL_LABEL.search(q.strip()):
            query |= Q(test__pull_id=int(found[1]))
        if found := REASSESSMENT_LABEL.match(q.strip()):
            reference = Q(test__reassessment_id=int(found[2]))
            classic = Q(test__reassessment__event="")
            query |= reference & (classic if found[1].upper() == "RA" else ~classic)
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
        case "mine":
            queryset = isolates_to_review(request.user, queryset)
    if data.get("level"):
        queryset = queryset.filter(current_level=data["level"])
    if data.get("form"):
        queryset = queryset.filter(current_form=data["form"])
    match data.get("tested_for"):
        case "lot":
            queryset = queryset.filter(test__lot__isnull=False)
        case "stability":
            queryset = queryset.filter(test__pull__isnull=False)
        case "reassessment":
            queryset = queryset.filter(test__reassessment__event="")
        case "additional":
            queryset = queryset.filter(test__reassessment__isnull=False).exclude(
                test__reassessment__event=""
            )
    if data.get("lot_state"):
        queryset = queryset.filter(lot_state=data["lot_state"])
    page, sort, descending = paginate(
        request,
        queryset,
        {
            "isolate": ["id"],
            "organism": ["genus_key", "species_key", "id"],
            "lot": ["lot_number", "id"],
            "recorded": ["recorded_at", "id"],
        },
        "-isolate",
    )
    current_ids = current_map(IsolateIdentification, [i.pk for i in page])
    rows = []
    for isolate in page:
        identification = current_ids.get(isolate.pk)
        test = isolate.test
        subject = tested_for(test)
        rows.append(
            [
                cell(isolate.identifier, isolate_url(isolate), identifier=True),
                organism_cell(identification),
                cell(
                    subject.lot.number, subject.lot_url, sub=subject.lot.material, identifier=True
                ),
                cell(
                    f"{test.label} {test.test_code}",
                    test_url(test),
                    identifier=True,
                    wrap=True,
                    sub=subject.source,
                ),
                stamp(isolate.recorded_at),
                identification.get_method_display() if identification else "",
                isolate_state(identification),
            ]
        )
    return list_page(
        request,
        title="Isolates",
        intro="Microorganisms picked from the counts and the presence or absence tests of lots, "
        "stability pulls, reassessments and additional testing, and what each was identified as. "
        "Each isolate needs a reviewed identification before release, acceptance of a pull "
        "or a conclusion after release.",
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
        empty_body="An analyst records an isolate from a count in CFU that shows colonies, or "
        "from a test for the presence or absence of a microorganism, on the test's page.",
    )


# An isolate -----------------------------------------------------------------------------------


def _isolate(pk):
    return get_object_or_404(Isolate.objects.select_related(*SUBJECT_RELATED, "recorded_by"), pk=pk)


def _actions(user, isolate, current):
    if refusal := isolates.isolates_closed(isolate.test):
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


DECIDED = {
    LOT_TEST: ("Lot released", "Lot {} was released"),
    STABILITY: ("Pull accepted", "Pull {} was accepted"),
    REASSESSMENT: ("Reassessment concluded", "{} was concluded"),
}
WAITS = {
    LOT_TEST: " The lot is not released until then.",
    STABILITY: " The pull is not accepted until then.",
    REASSESSMENT: " The reassessment is not concluded until then.",
}


def _notice(isolate, current):
    test = isolate.test
    subject = tested_for(test)
    if refusal := isolates.isolates_closed(test):
        decided = {
            LOT_TEST: test.lot_id and test.lot.state == LotState.RELEASED,
            STABILITY: test.pull_id and test.pull.state == "accepted",
            REASSESSMENT: test.reassessment_id and test.reassessment.state == "concluded",
        }[subject.key]
        if not decided:
            return {"tone": "info", "label": "No longer changes", "text": refusal}
        label, text = DECIDED[subject.key]
        if subject.key == REASSESSMENT and test.reassessment.event:
            label = "Additional testing concluded"
        return {
            "tone": "info",
            "label": label,
            "text": f"{text.format(subject.label)} with this isolate as identified here. Its "
            "isolates and their identifications no longer change.",
        }
    waits = WAITS[subject.key] if subject.is_open else ""
    if waits and subject.key == REASSESSMENT and test.reassessment.event:
        waits = " The additional testing cannot be concluded until then."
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
    subject = tested_for(test)
    facts = [
        ("Organism", organism_cell(current)),
        *filter(None, [same_organism_fact(LOTS, isolate, current)]),
        subject_fact(subject),
        ("Sample", cell(subject.sample, sub=subject.sampled)),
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
        title=f"Isolate {isolate.identifier} · {subject.label}",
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
    test = get_object_or_404(
        AnalyticalTest.objects.select_related(
            "lot", "sample", "pull__study__lot", "pull__timepoint__condition", "reassessment__lot"
        ),
        pk=pk,
    )
    detail = test_url(test)
    if refusal := isolates.isolate_refusal(test):
        messages.error(request, refusal)
        return redirect(detail)
    subject = tested_for(test)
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
            (subject.label, subject.url),
            (test.label, detail),
            ("Record isolate", None),
        ],
        cancel_url=detail,
        submit_label="Record isolate",
        audit_note=ENTRY_NOTE,
        intro="Record each colony picked for identification, one isolate at a time. Record what "
        "it was identified as from the isolate's page once the result is in."
        + (f" {subject.waits}" if subject.is_open else ""),
        facts=[
            subject_fact(subject),
            ("Sample", f"{subject.sample} · {subject.sampled}"),
            ("Test", f"{test.label} {picked_from(test)}"),
            ("Acceptance", test.spec.acceptance),
            ("Result", result_text(test)),
        ],
    )


def _isolate_facts(isolate):
    test = isolate.test
    subject = tested_for(test)
    return [
        ("Isolate", isolate.identifier),
        ("Lot" if subject.key == LOT_TEST else subject.kind, f"{subject.label} · {subject.sample}"),
        ("Picked from", f"{test.label} {picked_from(test)}"),
        ("Colony", cell(isolate.colony, wrap=True)),
    ]


@login_required
@require_http_methods(["GET", "POST"])
def identification_record(request, pk):
    require_role(request.user, ANALYST)
    isolate = _isolate(pk)
    detail = isolate_url(isolate)
    if refusal := isolates.isolates_closed(isolate.test):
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
