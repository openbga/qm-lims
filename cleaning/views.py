"""Pages of cleaning verification: plans and their versions, verifications with their samples,
visual inspection and conclusion. Policy lives in ``cleaning.services``; the samples' tests are
ordinary tests of the Testing pages."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Max, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_safe

from catalog.units import plain
from catalog.web import can, run
from core.people import person
from core.services import require_role
from laboratory.forms import SigningForm
from laboratory.ui import (
    action,
    cell,
    form_page,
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

from . import services
from .forms import (
    ConcludeForm,
    LocationForm,
    PlanForm,
    ResidueForm,
    RevisionForm,
    SampleForm,
    VerificationForm,
    VersionForm,
    VisualForm,
)
from .models import Location, Plan, Residue, Sample, Verification, Version

SECTION = "Cleaning"
QUALITY, ANALYST = services.QUALITY, services.ANALYST
WHAT_IT_IS = (
    "A cleaning verification plan lists, for one piece or train of production equipment, the "
    "places sampled by swab or rinse after cleaning and the residues tested there, each with "
    "its method version and acceptance limit as the site approved them."
)


def _read(request):
    require_role(request.user, *services.READ_ROLES)


def _crumbs(*trail):
    return [(SECTION, reverse("cleaning:plan_list")), *trail]


def plan_url(plan):
    return reverse("cleaning:plan_detail", args=[plan.pk])


def version_url(version):
    return reverse("cleaning:version_detail", args=[version.pk])


def verification_url(verification):
    return reverse("cleaning:verification_detail", args=[verification.pk])


def version_state(version):
    if version.state == Version.State.DRAFT:
        return status("Draft", "progress")
    if version.superseded_at:
        return status("Superseded", "neutral")
    return status("In force", "success")


def verification_state(verification):
    if verification.state == Verification.State.OPEN:
        return status("Open", "progress")
    if verification.outcome == Verification.Outcome.MET:
        return status("Met the plan", "success")
    return status("Did not meet the plan", "danger")


def limit_text(residue):
    return f"≤ {plain(residue.limit)} {residue.unit}"


def method_text(revision):
    return f"{revision.method.code} v{revision.version}"


# Plans -----------------------------------------------------------------------------------------


@login_required
@require_safe
def plan_list(request):
    _read(request)
    form, data = make_filter(request)
    queryset = Plan.objects.annotate(last_cleaned=Max("versions__verifications__cleaned_at"))
    if q := data.get("q"):
        queryset = queryset.filter(
            Q(code__icontains=q) | Q(equipment__icontains=q) | Q(title__icontains=q)
        )
    page, sort, descending = paginate(
        request,
        queryset,
        {"plan": ["code"], "equipment": ["equipment", "code"], "cleaned": ["last_cleaned"]},
        "plan",
    )
    rows = []
    for plan in page:
        current = services.in_force(plan)
        draft = services.draft_of(plan)
        rows.append(
            [
                cell(plan.code, plan_url(plan), sub=plan.title, identifier=True),
                plan.equipment,
                cell(f"v{current.version}", version_url(current), identifier=True)
                if current
                else status("No approved version", "neutral"),
                cell(f"v{draft.version}", version_url(draft), identifier=True) if draft else "",
                stamp(plan.last_cleaned),
            ]
        )
    return list_page(
        request,
        title="Cleaning verification plans",
        intro=WHAT_IT_IS + " After a cleaning, analysts test the samples against the version "
        "in force and a quality person who did none of the work concludes whether the "
        "verification met the plan. The conclusion does not release the equipment.",
        noun="cleaning verification plans",
        columns=[
            ("Plan", "plan", False),
            ("Equipment", "equipment", False),
            ("In force", None, False),
            ("Draft", None, False, "low"),
            ("Last cleaning", "cleaned", False, "low"),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "cleaning plan", "href": reverse("cleaning:plan_new")}
        if can(request.user, QUALITY)
        else None,
        empty_body="No cleaning verification plan yet.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def plan_new(request):
    require_role(request.user, QUALITY)
    form = PlanForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        plan = run(form, lambda: services.create_plan(actor=request.user, **data))
        if plan:
            messages.success(request, f"{plan.code} created with draft version 1.")
            return redirect(version_url(services.draft_of(plan)))
    return form_page(
        request,
        form,
        title="New cleaning verification plan",
        crumbs=_crumbs(("New plan", None)),
        submit="Create plan",
        cancel_url=reverse("cleaning:plan_list"),
        intro="The plan starts with a draft first version. Add its sampling locations and "
        "residues; another quality person approves it.",
    )


def _plan(pk):
    return get_object_or_404(Plan.objects.select_related("created_by"), pk=pk)


def residue_rows(version, removable=False):
    rows = []
    for location in version.locations.prefetch_related("residues__method__method"):
        residues = list(location.residues.all())
        for index, residue in enumerate(residues or [None]):
            first = index == 0
            row = [
                cell(location.code, sub=location.name, code=True) if first else "",
                location.get_technique_display() if first else "",
                cell(residue.code, sub=residue.name, code=True) if residue else "No residue yet",
                residue.get_kind_display() if residue else "",
                method_text(residue.method) if residue else "",
                limit_text(residue) if residue else "",
            ]
            if removable:
                links = []
                if residue:
                    links.append(
                        cell(
                            "Remove residue",
                            reverse("cleaning:line_remove", args=["residue", residue.pk]),
                        )
                    )
                rows.append(row + [links[0] if links else ""])
            else:
                rows.append(row)
    return rows


RESIDUE_COLUMNS = [
    ("Location", False),
    ("Technique", False, "low"),
    ("Residue", False),
    ("Kind", False, "low"),
    ("Method version", False),
    ("Limit", False),
]


@login_required
@require_safe
def plan_detail(request, pk):
    _read(request)
    plan = _plan(pk)
    current = services.in_force(plan)
    draft = services.draft_of(plan)
    actions = []
    if can(request.user, QUALITY):
        if draft:
            actions.append(action("Open draft", version_url(draft)))
        elif current:
            actions.append(
                action("Draft new version", reverse("cleaning:version_draft", args=[plan.pk]))
            )
    if current and can(request.user, ANALYST):
        actions.append(
            action(
                "Start verification",
                reverse("cleaning:verification_new", args=[plan.pk]),
                primary=True,
            )
        )
    elif not current:
        actions.append(refused("No approved version is in force: verifications cannot start."))
    facts = [
        ("Production equipment", plan.equipment),
        ("Title", plan.title),
        (
            "Version in force",
            cell(f"v{current.version}", version_url(current), identifier=True)
            if current
            else "None",
        ),
        (
            "Clean hold time",
            f"{current.clean_hold_hours} hours" if current and current.clean_hold_hours else "",
        ),
        ("Visual inspection", cell(current.visual_inspection, wrap=True) if current else ""),
        ("Created by", person(plan.created_by)),
        ("Created", stamp(plan.created_at)),
    ]
    sections = []
    if current:
        sections.append(
            section(
                f"Locations and limits · v{current.version}",
                RESIDUE_COLUMNS,
                residue_rows(current),
                "No location.",
            )
        )
    verifications = list(
        Verification.objects.filter(version__plan=plan)
        .select_related("version", "follows")
        .order_by("-cleaned_at", "-pk")
    )
    sections.append(
        section(
            "Verifications",
            [
                ("Verification", False),
                ("Cleaning ended", False),
                ("Product and batch", False, "low"),
                ("Version", False, "low"),
                ("State", False),
            ],
            [
                [
                    cell(
                        v.identifier,
                        verification_url(v),
                        identifier=True,
                        sub=f"Cleaning again after {v.follows.identifier}" if v.follows_id else "",
                    ),
                    stamp(v.cleaned_at),
                    f"{v.product} · {v.batch}",
                    f"v{v.version.version}",
                    verification_state(v),
                ]
                for v in verifications
            ],
            "No verification yet.",
            note="In order of the time the cleaning ended, newest first.",
        )
    )
    versions = list(plan.versions.select_related("drafted_by"))
    sections.append(
        section(
            "Versions",
            [
                ("Version", False),
                ("State", False),
                ("Approved", False, "low"),
                ("Drafted by", False, "low"),
            ],
            [
                [
                    cell(f"v{v.version}", version_url(v), identifier=True),
                    version_state(v),
                    stamp(v.approved_at),
                    person(v.drafted_by),
                ]
                for v in versions
            ],
            "No version.",
        )
    )
    return record_page(
        request,
        identifier=plan.code,
        title=f"Cleaning plan · {plan.code}",
        crumbs=_crumbs((plan.code, None)),
        state=version_state(current) if current else status("No approved version", "neutral"),
        facts=facts,
        actions=actions,
        sections=sections,
        related=[plan, *versions],
    )


# Versions --------------------------------------------------------------------------------------


def _version(pk):
    return get_object_or_404(Version.objects.select_related("plan", "drafted_by"), pk=pk)


def version_facts(version):
    return [
        ("Plan", cell(version.plan.code, plan_url(version.plan), identifier=True)),
        ("Production equipment", version.plan.equipment),
        ("Basis of the limits", cell(version.basis, wrap=True)),
        ("Visual inspection", cell(version.visual_inspection, wrap=True)),
        (
            "Clean hold time",
            f"{version.clean_hold_hours} hours" if version.clean_hold_hours else "None stated",
        ),
    ]


@login_required
@require_safe
def version_detail(request, pk):
    _read(request)
    version = _version(pk)
    draft = version.state == Version.State.DRAFT
    editable = draft and can(request.user, QUALITY)
    actions = []
    if editable:
        actions += [
            action("Add location", reverse("cleaning:location_add", args=[version.pk])),
            action("Change draft", reverse("cleaning:version_change", args=[version.pk])),
        ]
        if denial := services.approval_denial(request.user, version):
            actions.append(refused(denial))
        else:
            actions.append(
                action(
                    "Approve version",
                    reverse("cleaning:version_approve", args=[version.pk]),
                    primary=True,
                )
            )
    facts = version_facts(version) + [
        ("Drafted by", person(version.drafted_by)),
        ("Approved", stamp(version.approved_at)),
        ("Superseded", stamp(version.superseded_at)),
        (
            "Content hash",
            cell(version.content_hash[:12], code=True) if version.content_hash else "",
        ),
    ]
    sections = [
        section(
            "Locations and limits",
            RESIDUE_COLUMNS + ([("Remove", False)] if editable else []),
            residue_rows(version, removable=editable),
            "No location yet." + (" Add a location, then its residues." if editable else ""),
        )
    ]
    if editable:
        sections.append(
            section(
                "Change locations",
                [("Location", False), ("Add", False), ("Remove", False)],
                [
                    [
                        cell(location.code, sub=location.name, code=True),
                        cell("Add residue", reverse("cleaning:residue_add", args=[location.pk])),
                        cell(
                            "Remove location",
                            reverse("cleaning:line_remove", args=["location", location.pk]),
                        ),
                    ]
                    for location in version.locations.all()
                ],
                "No location yet.",
            )
        )
    return record_page(
        request,
        identifier=version.identifier,
        title=f"Cleaning plan version · {version.identifier}",
        crumbs=_crumbs((version.plan.code, plan_url(version.plan)), (f"v{version.version}", None)),
        state=version_state(version),
        facts=facts,
        actions=actions,
        sections=sections,
        related=[version],
        meta=[("Revision", version.revision)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def version_draft(request, pk):
    require_role(request.user, QUALITY)
    plan = _plan(pk)
    detail = plan_url(plan)
    if draft := services.draft_of(plan):
        messages.error(request, f"{plan.code} has a draft version: change that draft instead.")
        return redirect(version_url(draft))
    form = RevisionForm(request.POST or None, initial={"expected_revision": 0})
    form.fields["expected_revision"].required = False
    if request.method == "POST" and form.is_valid():
        version = run(
            form,
            lambda: services.draft_version(
                actor=request.user, plan=plan, reason=form.cleaned_data["reason"]
            ),
        )
        if version:
            messages.success(request, f"{version.identifier} drafted.")
            return redirect(version_url(version))
    return form_page(
        request,
        form,
        title=f"Draft new version · {plan.code}",
        crumbs=_crumbs((plan.code, detail), ("Draft new version", None)),
        submit="Draft version",
        cancel_url=detail,
        intro="The draft starts as a copy of the version in force: its basis, visual "
        "inspection, clean hold time, locations and residues. The version in force applies "
        "until another quality person approves the draft.",
    )


def _draft_or_redirect(request, version):
    if version.state != Version.State.DRAFT:
        messages.error(request, f"{version.identifier} is approved: draft a new version instead.")
        return redirect(version_url(version))
    return None


@login_required
@require_http_methods(["GET", "POST"])
def version_change(request, pk):
    require_role(request.user, QUALITY)
    version = _version(pk)
    if refusal := _draft_or_redirect(request, version):
        return refusal
    detail = version_url(version)
    form = VersionForm(
        request.POST or None,
        initial={
            "expected_revision": version.revision,
            "basis": version.basis,
            "visual_inspection": version.visual_inspection,
            "clean_hold_hours": version.clean_hold_hours,
        },
    )
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        done = run(
            form,
            lambda: services.change_version(
                actor=request.user,
                version=version,
                expected_revision=data.pop("expected_revision"),
                reason=data.pop("reason"),
                **data,
            ),
        )
        if done:
            messages.success(request, f"{version.identifier} changed.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Change draft · {version.identifier}",
        crumbs=_crumbs(
            (version.plan.code, plan_url(version.plan)),
            (f"v{version.version}", detail),
            ("Change draft", None),
        ),
        submit="Save draft",
        cancel_url=detail,
        intro="Whoever changes a draft cannot approve it.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def location_add(request, pk):
    require_role(request.user, QUALITY)
    version = _version(pk)
    if refusal := _draft_or_redirect(request, version):
        return refusal
    detail = version_url(version)
    form = LocationForm(request.POST or None, initial={"expected_revision": version.revision})
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        location = run(
            form,
            lambda: services.add_location(
                actor=request.user,
                version=version,
                expected_revision=data.pop("expected_revision"),
                reason=data.pop("reason"),
                **data,
            ),
        )
        if location:
            messages.success(request, f"Location {location.code} added.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add location · {version.identifier}",
        crumbs=_crumbs(
            (version.plan.code, plan_url(version.plan)),
            (f"v{version.version}", detail),
            ("Add location", None),
        ),
        submit="Add location",
        cancel_url=detail,
        intro="A place on the equipment sampled by swab, or a rinse. Add the residues tested "
        "there next.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def residue_add(request, pk):
    require_role(request.user, QUALITY)
    location = get_object_or_404(Location.objects.select_related("version__plan"), pk=pk)
    version = location.version
    if refusal := _draft_or_redirect(request, version):
        return refusal
    detail = version_url(version)
    form = ResidueForm(request.POST or None, initial={"expected_revision": version.revision})
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        residue = run(
            form,
            lambda: services.add_residue(
                actor=request.user,
                location=location,
                expected_revision=data.pop("expected_revision"),
                reason=data.pop("reason"),
                **data,
            ),
        )
        if residue:
            messages.success(request, f"Residue {residue.code} added to {location.code}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Add residue · {location.code}",
        crumbs=_crumbs(
            (version.plan.code, plan_url(version.plan)),
            (f"v{version.version}", detail),
            ("Add residue", None),
        ),
        submit="Add residue",
        cancel_url=detail,
        intro="Enter the limit as the site approved it: the system never calculates it. A "
        "result above the limit fails; the limit itself passes.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def line_remove(request, kind, pk):
    require_role(request.user, QUALITY)
    if kind == "location":
        line = get_object_or_404(Location.objects.select_related("version__plan"), pk=pk)
        version, what = line.version, f"location {line.code} and its residues"
    elif kind == "residue":
        line = get_object_or_404(Residue.objects.select_related("location__version__plan"), pk=pk)
        version, what = line.location.version, f"residue {line.code} of {line.location.code}"
    else:
        raise Http404
    if refusal := _draft_or_redirect(request, version):
        return refusal
    detail = version_url(version)
    form = RevisionForm(request.POST or None, initial={"expected_revision": version.revision})
    if request.method == "POST" and form.is_valid():
        remove = services.remove_location if kind == "location" else services.remove_residue
        done = run(
            form,
            lambda: (
                remove(
                    actor=request.user,
                    **{kind: line},
                    expected_revision=form.cleaned_data["expected_revision"],
                    reason=form.cleaned_data["reason"],
                )
                or True
            ),
        )
        if done:
            messages.success(request, f"Removed {what}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Remove {what}",
        crumbs=_crumbs(
            (version.plan.code, plan_url(version.plan)),
            (f"v{version.version}", detail),
            ("Remove", None),
        ),
        submit="Remove",
        cancel_url=detail,
        intro="Only a draft changes. The approved versions keep their locations and residues.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def version_approve(request, pk):
    require_role(request.user, QUALITY)
    version = _version(pk)
    detail = version_url(version)
    form = SigningForm(request.POST or None, initial={"expected_revision": version.revision})
    return sign_page(
        request,
        form,
        title=f"Approve cleaning plan · {version.identifier}",
        identifier=version.identifier,
        meaning="approved",
        meaning_text="You approve these sampling locations, residues, methods and limits. From "
        "the moment you sign, verifications start under this version, and the version in force "
        "before stops applying.",
        button="Sign and approve",
        facts=version_facts(version)
        + [
            (
                f"{residue.location.code} · {residue.code}",
                f"{method_text(residue.method)} · {limit_text(residue)}",
            )
            for residue in Residue.objects.filter(location__version=version)
            .select_related("location", "method__method")
            .order_by("location__code", "code")
        ],
        revision=version.revision,
        cancel_url=detail,
        run=lambda d: services.approve_version(
            actor=request.user,
            pin=d["pin"],
            version=version,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success=f"{version.identifier} approved.",
        success_url=detail,
        denial=services.approval_denial(request.user, version),
        crumbs=_crumbs(
            (version.plan.code, plan_url(version.plan)),
            (f"v{version.version}", detail),
            ("Approve", None),
        ),
    )


# Verifications ---------------------------------------------------------------------------------

VERIFICATION_FILTER = [
    ("open", "Open"),
    ("met", "Met the plan"),
    ("not_met", "Did not meet the plan"),
]


@login_required
@require_safe
def verification_list(request):
    _read(request)
    form, data = make_filter(request, VERIFICATION_FILTER)
    queryset = Verification.objects.select_related("version__plan", "follows")
    if q := data.get("q"):
        queryset = queryset.filter(
            Q(version__plan__code__icontains=q)
            | Q(version__plan__equipment__icontains=q)
            | Q(cleaning_reference__icontains=q)
            | Q(product__icontains=q)
            | Q(batch__icontains=q)
        )
    match data.get("status"):
        case "open":
            queryset = queryset.filter(state=Verification.State.OPEN)
        case "met":
            queryset = queryset.filter(outcome=Verification.Outcome.MET)
        case "not_met":
            queryset = queryset.filter(outcome=Verification.Outcome.NOT_MET)
    page, sort, descending = paginate(
        request,
        queryset,
        {"cleaned": ["cleaned_at"], "equipment": ["version__plan__equipment", "cleaned_at"]},
        "-cleaned",
    )
    rows = [
        [
            cell(
                v.identifier,
                verification_url(v),
                identifier=True,
                sub=f"Cleaning again after {v.follows.identifier}" if v.follows_id else "",
            ),
            cell(v.version.plan.equipment, sub=v.version.plan.code),
            stamp(v.cleaned_at),
            cell(v.product, sub=f"Batch {v.batch}"),
            v.cleaning_reference,
            verification_state(v),
        ]
        for v in page
    ]
    return list_page(
        request,
        title="Cleaning verifications",
        intro="Each verification tests the samples taken after one cleaning against the plan "
        "version in force when it started. Cleaning again after a failure starts a new "
        "verification; the failed one stays on the record.",
        noun="cleaning verifications",
        columns=[
            ("Verification", None, False),
            ("Equipment", "equipment", False),
            ("Cleaning ended", "cleaned", False),
            ("Product removed", None, False, "low"),
            ("Cleaning record", None, False, "low"),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="No cleaning verification yet. Start one from a plan.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def verification_new(request, pk):
    require_role(request.user, ANALYST)
    plan = _plan(pk)
    detail = plan_url(plan)
    current = services.in_force(plan)
    if current is None:
        messages.error(request, f"{plan.code} has no approved version in force.")
        return redirect(detail)
    follows = request.GET.get("follows", "")
    form = VerificationForm(
        request.POST or None,
        plan=plan,
        initial={"follows": int(follows)} if follows.isdigit() else None,
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        verification = run(
            form,
            lambda: services.start_verification(actor=request.user, plan=plan, **data),
        )
        if verification:
            messages.success(request, f"{verification.identifier} started.")
            return redirect(verification_url(verification))
    return form_page(
        request,
        form,
        title=f"Start verification · {plan.code}",
        crumbs=_crumbs((plan.code, detail), ("Start verification", None)),
        submit="Start verification",
        cancel_url=detail,
        intro=f"Record one cleaning of {plan.equipment}. The verification is tested against "
        f"version {current.version}, in force now.",
    )


def _verification(pk):
    return get_object_or_404(
        Verification.objects.select_related("version__plan", "follows", "started_by", "visual_by"),
        pk=pk,
    )


def _test_rows(entry):
    return [
        [
            cell(test.label, reverse("analytical:test_detail", args=[test.pk]), identifier=True),
            cell(test.test_code, code=True, sub=f"{test.spec.name} · {entry['sample'].reference}"),
            test.spec.acceptance,
            test.reportable_with_unit,
            status(test.get_state_display(), _test_tone(test)),
        ]
        for row in entry["rows"]
        for test in row["lineage"]
    ]


def _test_tone(test):
    if test.state == "reviewed":
        return "success" if test.conforms else "danger"
    if test.state in ("invalidated", "superseded", "not_completed"):
        return "neutral"
    if test.conforms is False:
        return "danger"
    return "progress"


@login_required
@require_safe
def verification_detail(request, pk):
    _read(request)
    verification = _verification(pk)
    version = verification.version
    review = services.Review(verification)
    is_open = verification.state == Verification.State.OPEN
    actions = []
    if is_open and can(request.user, ANALYST):
        if services.unsampled(verification):
            actions.append(
                action("Log sample", reverse("cleaning:sample_new", args=[verification.pk]))
            )
        if not verification.visual:
            actions.append(
                action(
                    "Record visual inspection",
                    reverse("cleaning:visual_record", args=[verification.pk]),
                )
            )
    if is_open and can(request.user, QUALITY):
        if denial := services.conclusion_denial(request.user, verification):
            actions.append(refused(denial))
        elif review.in_progress:
            actions.append(refused("Conclude once no work is in progress."))
        else:
            actions.append(
                action(
                    "Conclude",
                    reverse("cleaning:verification_conclude", args=[verification.pk]),
                    primary=True,
                )
            )
    followed = Verification.objects.filter(follows=verification).first()
    if (
        not is_open
        and verification.outcome == Verification.Outcome.NOT_MET
        and followed is None
        and can(request.user, ANALYST)
        and services.in_force(version.plan)
    ):
        actions.append(
            action(
                "Clean again",
                reverse("cleaning:verification_new", args=[version.plan.pk])
                + f"?follows={verification.pk}",
            )
        )
    facts = [
        (
            "Plan",
            cell(f"{version.plan.code} v{version.version}", version_url(version), identifier=True),
        ),
        ("Production equipment", version.plan.equipment),
        ("Cleaning record", verification.cleaning_reference),
        ("Product removed", verification.product),
        ("Batch removed", verification.batch),
        ("Cleaning ended", stamp(verification.cleaned_at)),
        (
            "Clean hold time",
            f"{version.clean_hold_hours} hours" if version.clean_hold_hours else "None stated",
        ),
        (
            "Cleaning again after",
            cell(
                verification.follows.identifier,
                verification_url(verification.follows),
                identifier=True,
            )
            if verification.follows_id
            else "",
        ),
        (
            "Followed by",
            cell(followed.identifier, verification_url(followed), identifier=True)
            if followed
            else "",
        ),
        (
            "Visual inspection",
            status(
                verification.get_visual_display(),
                "success" if verification.visual == "passed" else "danger",
            )
            if verification.visual
            else status("Not recorded", "progress"),
        ),
        ("What was seen", cell(verification.visual_note, wrap=True)),
        ("Investigation reference", verification.visual_reference),
        ("Started by", person(verification.started_by)),
        ("Conclusion", cell(verification.conclusion, wrap=True)),
        ("Concluded", stamp(verification.concluded_at)),
    ]
    sample_rows = []
    for entry in review.locations:
        location, sample = entry["location"], entry["sample"]
        sample_rows.append(
            [
                cell(location.code, sub=location.name, code=True),
                location.get_technique_display(),
                cell(
                    sample.reference,
                    reverse("labels:label", args=["cleaning_sample", sample.pk]),
                    identifier=True,
                    sub="Print label",
                )
                if sample
                else status("Not sampled", "progress"),
                stamp(sample.taken_at) if sample else "",
                person(sample.taken_by) if sample else "",
                {"conforms": status("Conforms", "success"), "fails": status("Fails", "danger")}.get(
                    entry["outcome"], status("Pending", "progress") if sample else ""
                ),
            ]
        )
    test_rows = [row for entry in review.locations for row in _test_rows(entry)]
    sections = [
        section(
            "Samples",
            [
                ("Location", False),
                ("Technique", False, "low"),
                ("Sample", False),
                ("Taken", False, "low"),
                ("Taken by", False, "low"),
                ("Outcome", False),
            ],
            sample_rows,
            "No location.",
        ),
        section(
            "Tests",
            [
                ("Test", False),
                ("Residue", False),
                ("Limit", False, "low"),
                ("Result", False),
                ("State", False),
            ],
            test_rows,
            "No sample is logged yet: each sample's tests are assigned when it is logged.",
            note="Results are recorded, reviewed and investigated on each test's page.",
        ),
    ]
    if review.investigations:
        sections.append(
            section(
                "Investigations",
                [("Investigation", False), ("Trigger", False, "low"), ("State", False)],
                [
                    [
                        cell(
                            inv.label,
                            reverse("analytical:investigation_detail", args=[inv.pk]),
                            identifier=True,
                        ),
                        cell(inv.trigger, wrap=True),
                        status("Open", "warning")
                        if inv.is_open
                        else status(inv.get_outcome_display(), "neutral"),
                    ]
                    for inv in review.investigations
                ],
                "None.",
            )
        )
    notice = None
    if is_open and (review.not_met or review.blockers or review.in_progress):
        notice = {
            "tone": "danger" if review.not_met else "info",
            "label": "Does not meet the plan" if review.not_met else "Not yet decided",
            "text": " ".join(review.not_met + review.in_progress + review.blockers),
        }
    return record_page(
        request,
        identifier=verification.identifier,
        title=f"Cleaning verification · {verification.identifier}",
        crumbs=[
            (SECTION, reverse("cleaning:verification_list")),
            (verification.identifier, None),
        ],
        state=verification_state(verification),
        facts=facts,
        actions=actions,
        sections=sections,
        related=[verification, *verification.samples.all()],
        notice=notice,
        meta=[("Revision", verification.revision)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def sample_new(request, pk):
    require_role(request.user, ANALYST)
    verification = _verification(pk)
    detail = verification_url(verification)
    if verification.state != Verification.State.OPEN:
        messages.error(request, f"{verification.identifier} is concluded: it takes no more work.")
        return redirect(detail)
    form = SampleForm(
        request.POST or None,
        verification=verification,
        initial={"expected_revision": verification.revision, "taken_by": request.user.pk},
    )
    if request.method == "POST" and form.is_valid():
        data = dict(form.cleaned_data)
        sample = run(
            form,
            lambda: services.log_sample(
                actor=request.user,
                verification=verification,
                expected_revision=data.pop("expected_revision"),
                **data,
            ),
        )
        if sample:
            messages.success(
                request, f"{sample.reference} logged; its tests are assigned for testing."
            )
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Log sample · {verification.identifier}",
        crumbs=[
            (SECTION, reverse("cleaning:verification_list")),
            (verification.identifier, detail),
            ("Log sample", None),
        ],
        submit="Log sample",
        cancel_url=detail,
        intro="One sample per location. Logging it assigns one test for each residue of the "
        "location, under the method version and limit of the plan.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def visual_record(request, pk):
    require_role(request.user, ANALYST)
    verification = _verification(pk)
    detail = verification_url(verification)
    if verification.state != Verification.State.OPEN or verification.visual:
        messages.error(
            request, "The visual inspection is already recorded or the verification is concluded."
        )
        return redirect(detail)
    form = VisualForm(request.POST or None, initial={"expected_revision": verification.revision})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        done = run(
            form,
            lambda: services.record_visual(
                actor=request.user,
                verification=verification,
                expected_revision=data["expected_revision"],
                visual=data["visual"],
                note=data["visual_note"],
                reference=data["visual_reference"],
                reason=data["reason"],
            ),
        )
        if done:
            messages.success(request, "Visual inspection recorded.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record visual inspection · {verification.identifier}",
        crumbs=[
            (SECTION, reverse("cleaning:verification_list")),
            (verification.identifier, detail),
            ("Visual inspection", None),
        ],
        submit="Record visual inspection",
        cancel_url=detail,
        intro=f"The plan states: {verification.version.visual_inspection} A failed "
        "inspection names its investigation in the site's quality system, and the verification "
        "cannot meet the plan. It is recorded once.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def verification_conclude(request, pk):
    require_role(request.user, QUALITY)
    verification = _verification(pk)
    detail = verification_url(verification)
    review = services.Review(verification)
    initial = {
        "expected_revision": verification.revision,
        "outcome": Verification.Outcome.MET if review.meets else Verification.Outcome.NOT_MET,
    }
    form = ConcludeForm(request.POST or None, initial=initial)
    facts = [
        ("Production equipment", verification.version.plan.equipment),
        ("Plan", verification.version.identifier),
        ("Cleaning record", verification.cleaning_reference),
        ("Product and batch removed", f"{verification.product} · {verification.batch}"),
        (
            "Met the plan",
            status("Yes", "success")
            if review.meets
            else cell(" ".join(review.not_met + review.blockers) or "No", wrap=True),
        ),
    ]
    return sign_page(
        request,
        form,
        title=f"Conclude verification · {verification.identifier}",
        identifier=verification.identifier,
        meaning="concluded",
        meaning_text="You conclude whether this verification met the plan. Your signature "
        "freezes its samples, results, investigations and visual inspection. It does not "
        "release the equipment.",
        button="Sign conclusion",
        facts=facts,
        revision=verification.revision,
        cancel_url=detail,
        run=lambda d: services.conclude(
            actor=request.user,
            pin=d["pin"],
            verification=verification,
            expected_revision=d["expected_revision"],
            outcome=d["outcome"],
            conclusion=d["conclusion"],
            reason=d["reason"],
        ),
        success=f"{verification.identifier} concluded.",
        success_url=detail,
        denial=services.conclusion_denial(request.user, verification),
        crumbs=[
            (SECTION, reverse("cleaning:verification_list")),
            (verification.identifier, detail),
            ("Conclude", None),
        ],
    )


@login_required
@require_safe
def sample_detail(request, pk):
    """A sample is shown on its verification's page (the record a scanned label opens)."""
    _read(request)
    sample = get_object_or_404(Sample, pk=pk)
    return redirect(verification_url(sample.verification))
