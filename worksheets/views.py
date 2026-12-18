"""Worksheet records, checklists and signing pages."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe

from analytical.contracts import bench_resources
from analytical.models import AnalyticalTest
from catalog.views import form_page
from catalog.web import can, run
from core.models import AuditEvent
from core.services import require_role
from core.templatetags.ui import preserve_spaces
from laboratory import ui
from laboratory.forms import SigningForm

from . import presentation, readings, services
from .forms import ChecklistForm, EntryForm, PlanFilterForm, WorksheetForm, bind_source
from .models import Entry, Worksheet

READERS = "Analysts, reviewers, quality staff, auditors and administrators can read these notes."


def _url(name, *keys):
    return reverse(f"worksheets:{name}", args=keys)


def _crumbs(*tail, checklists=False):
    root = ("Checklists", _url("checklists")) if checklists else ("Worksheets", _url("list"))
    return [root, *tail]


def _status(sheet):
    tones = {
        "open": "progress",
        "returned": "warning",
        "submitted": "info",
        "reviewed": "success",
        "cancelled": "neutral",
    }
    return ui.status(sheet.get_state_display(), tones[sheet.state])


def _checklist_status(item):
    if item.replaced:
        return ui.status("Superseded", "neutral")
    if not item.method.is_effective(timezone.now()):
        return ui.status("Method retired", "neutral")
    if item.approved_at:
        return ui.status("Approved", "success")
    return ui.status("Draft", "progress")


def _identifier(q, prefix, field="pk"):
    code = q.upper()
    if code.startswith(prefix) and ui.CANONICAL_ID.fullmatch(code[len(prefix) :]):
        return Q(**{field: int(code[len(prefix) :])})
    return Q()


@login_required
@require_safe
def worksheet_list(request):
    ui.access(request.user)
    form, data = ui.make_filter(
        request,
        Worksheet.State.choices,
        extra={"mode": ("Format", [("guided", "Guided"), ("free", "Free-form")])},
    )
    items = services.worksheets().defer(
        "submission",
        "review_evidence",
        "sample__lot__disposition_evidence",
        "checklist__method__approved_content",
    )
    if q := data.get("q"):
        items = items.filter(
            _identifier(q, "WS-")
            | _identifier(q, "T-", "test_id")
            | Q(title__icontains=q)
            | Q(sample__reference__icontains=q)
            | Q(sample__lot__number__icontains=q)
            | Q(checklist__method__method__code__icontains=q)
        )
    if state := data.get("status"):
        items = items.filter(state=state)
    if mode := data.get("mode"):
        items = items.filter(checklist__isnull=mode == "free")
    page, sort, descending = ui.paginate(
        request, items, {"opened": "created_at", "title": "title"}, "-opened"
    )
    return ui.list_page(
        request,
        title="Worksheets",
        noun="worksheets",
        intro="Keep notes or follow a checklist for an approved method. Record test "
        "results separately in Testing.",
        columns=[
            ("Worksheet", "title", False),
            ("Format", None, False),
            ("Lot sample", None, False, "medium"),
            ("Test", None, False),
            ("Analyst", None, False),
            ("Opened", "opened", False, "low"),
            ("Status", None, False),
        ],
        rows=[
            [
                ui.cell(
                    sheet.identifier, _url("detail", sheet.pk), sub=sheet.title, identifier=True
                ),
                ui.cell(sheet.mode, sub=str(sheet.checklist) if sheet.checklist_id else ""),
                _sample(sheet),
                ui.cell(f"T-{sheet.test_id}", presentation.test_url(sheet.test_id), identifier=True)
                if sheet.test_id
                else "",
                ui.person(sheet.created_by),
                ui.when(sheet.created_at),
                _status(sheet),
            ]
            for sheet in page
        ],
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "worksheet", "href": _url("new")} if can(request.user, "analyst") else None,
        empty_body="An analyst can start free-form notes or follow an approved checklist.",
    )


@login_required
@require_safe
def plans(request):
    """One row per current dated entry, even if a worksheet has several plans."""
    ui.access(request.user)
    form = PlanFilterForm(request.GET or None)
    data = form.cleaned_data if form.is_valid() else {}
    items = (
        Entry.objects.filter(
            worksheet__checklist__isnull=True,
            planned_date__isnull=False,
            replaced_by__isnull=True,
        )
        .select_related("worksheet__created_by", "worksheet__sample__lot")
        .only(
            "planned_date",
            "plan_reference",
            "number",
            "worksheet__title",
            "worksheet__state",
            "worksheet__created_by__username",
            "worksheet__created_by__first_name",
            "worksheet__created_by__last_name",
            "worksheet__sample__reference",
            "worksheet__sample__lot__number",
        )
    )
    if q := data.get("q"):
        items = items.filter(
            _identifier(q, "WS-", "worksheet_id")
            | Q(worksheet__title__icontains=q)
            | Q(plan_reference__icontains=q)
            | Q(structure_record_id__icontains=q)
            | Q(archive_record_id__icontains=q)
            | Q(source_register__icontains=q)
            | Q(worksheet__sample__reference__icontains=q)
            | Q(worksheet__sample__lot__number__icontains=q)
        )
    if start := data.get("start"):
        items = items.filter(planned_date__gte=start)
    if end := data.get("end"):
        items = items.filter(planned_date__lte=end)
    if state := data.get("status"):
        items = items.filter(worksheet__state=state)
    page, sort, descending = ui.paginate(
        request, items, {"planned": "planned_date", "reference": "plan_reference"}, "planned"
    )
    return ui.list_page(
        request,
        title="Planned entries",
        noun="planned entries",
        intro="Open an entry to see its notes and corrections. A plan does not schedule a test.",
        columns=[
            ("Entry", None, False),
            ("Planned date", "planned", False),
            ("Plan reference", "reference", False),
            ("Status", None, False),
            ("Lot sample", None, False, "medium"),
            ("Analyst", None, False, "low"),
        ],
        rows=[
            [
                ui.cell(
                    f"{row.worksheet.identifier} · entry {row.number}",
                    f"{_url('detail', row.worksheet_id)}#entry-{row.pk}",
                    sub=row.worksheet.title,
                ),
                ui.calendar_day(row.planned_date),
                preserve_spaces(row.plan_reference),
                _status(row.worksheet),
                _sample(row.worksheet),
                ui.person(row.worksheet.created_by),
            ]
            for row in page
        ],
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="An analyst can add a planned date and a plan reference to a free-form entry.",
    )


@login_required
@require_safe
def checklist_list(request):
    ui.access(request.user)
    form, data = ui.make_filter(request)
    items = services.checklists()
    if q := data.get("q"):
        items = items.filter(
            _identifier(q, "CL-")
            | Q(method__method__code__icontains=q)
            | Q(method__method__title__icontains=q)
            | Q(method__document_ref__icontains=q)
        )
    page, sort, descending = ui.paginate(
        request,
        items,
        {"created": "created_at", "method": ["method__method__code", "-version"]},
        "-created",
    )
    return ui.list_page(
        request,
        title="Checklists",
        noun="checklists",
        intro="Set the order of guided entries for a method version. Another quality "
        "person signs each version before use.",
        columns=[
            ("Checklist", None, False),
            ("Method", "method", False),
            ("Steps", None, True),
            ("Created by", None, False),
            ("Created", "created", False, "low"),
            ("Status", None, False),
        ],
        rows=[
            [
                ui.cell(
                    item.identifier,
                    _url("checklist", item.pk),
                    sub=f"Version {item.version}",
                    identifier=True,
                ),
                ui.cell(str(item.method), sub=item.method.document_ref),
                ui.cell(len(item.steps), numeric=True),
                ui.person(item.created_by),
                ui.when(item.created_at),
                _checklist_status(item),
            ]
            for item in page
        ],
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "checklist", "href": _url("checklist_new")}
        if can(request.user, *services.AUTHORS)
        else None,
        empty_body="An analyst or quality person can add a checklist for an approved "
        "method version.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def new_worksheet(request):
    require_role(request.user, "analyst")
    initial = {}
    source = item = None
    facts = []
    back = _url("list")
    if "test" in request.GET:
        key = request.GET["test"]
        if (
            not ui.CANONICAL_ID.fullmatch(key)
            or len(request.GET.getlist("test")) != 1
            or {"checklist", "sample"}.intersection(request.GET)
        ):
            messages.error(request, "Open a guided worksheet from one assigned lot test.")
            return redirect(back)
        test = get_object_or_404(AnalyticalTest, pk=key, lot__isnull=False, sample__isnull=False)
        back = presentation.test_url(test.pk)
        item, source, denial = services.for_test(request.user, test)
        if denial:
            messages.error(request, denial)
            return redirect(back)
        facts = presentation.form_facts(source) + [
            ("Lot and sample", source.test.subject_text),
            ("Checklist", str(item)),
            _reading_option(item),
        ]
    elif request.method == "GET" and (selected := request.GET.get("checklist")):
        item = (
            services.available().filter(pk=selected).first()
            if ui.CANONICAL_ID.fullmatch(selected)
            else None
        )
        if item is None:
            messages.error(request, "Choose a checklist currently in force.")
            return redirect("worksheets:checklists")
        initial["checklist"] = item
    form = WorksheetForm(
        request.POST if request.method == "POST" else None,
        initial=initial,
        source=source,
        checklist=item,
    )
    if request.method == "POST" and form.is_valid():
        sheet = run(
            form, lambda: services.create_worksheet(actor=request.user, **form.cleaned_data)
        )
        if sheet:
            messages.success(request, f"{sheet.identifier} opened.")
            return redirect("worksheets:detail", sheet.pk)
    return form_page(
        request,
        form,
        title="New worksheet",
        submit_label="Open worksheet",
        intro=f"{READERS} Naming a sample includes the notes in the lot export. "
        "Keep personal and restricted information out of this record.",
        cancel_url=back,
        facts=facts,
        crumbs=_crumbs(("New worksheet", None)),
    )


@login_required
@require_http_methods(["GET", "POST"])
def new_checklist(request):
    require_role(request.user, *services.AUTHORS)
    form = ChecklistForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        item = run(form, lambda: services.create_checklist(actor=request.user, **form.cleaned_data))
        if item:
            messages.success(request, f"{item.identifier} recorded for approval.")
            return redirect("worksheets:checklist", item.pk)
    return form_page(
        request,
        form,
        title="New checklist",
        submit_label="Record checklist",
        intro="Use the labels from your site procedure. Each guided step requires "
        "the method's resources. "
        "A saved version stays as written. Approval replaces any earlier checklist "
        "for this method version.",
        cancel_url=_url("checklists"),
        crumbs=_crumbs(("New checklist", None), checklists=True),
    )


def _reading_option(item):
    return (
        "Reading in Testing",
        "One manual number after worksheet review. Only for a linked non-biological "
        "manufacturing test with no equipment or stock used on the steps."
        if item.allow_reading
        else "No reading from this checklist.",
    )


def _checklist_facts(item):
    return [
        (
            "Method version",
            ui.cell(
                str(item.method),
                reverse("catalog:method", args=[item.method.method_id]),
                identifier=True,
            ),
        ),
        ("Document", item.method.document_ref),
        ("Checklist version", item.version),
        _reading_option(item),
        ("Created by", ui.person(item.created_by)),
        ("Created", ui.when(item.created_at)),
    ]


@login_required
@require_safe
def checklist(request, pk):
    ui.access(request.user)
    item = get_object_or_404(services.checklists(), pk=pk)
    actions = []
    if item.approved_at and can(request.user, "analyst"):
        denial = services.start_refusal(request.user, item)
        actions.append(
            ui.refused(denial)
            if denial
            else ui.action("New worksheet", f"{_url('new')}?checklist={pk}", primary=True)
        )
    elif not item.approved_at and can(request.user, "quality"):
        denial = services.checklist_refusal(item, approver=request.user)
        actions.append(
            ui.refused(denial)
            if denial
            else ui.action("Approve checklist", _url("approve", pk), primary=True)
        )
    return ui.record_page(
        request,
        identifier=item.identifier,
        title=str(item),
        crumbs=_crumbs((item.identifier, None), checklists=True),
        state=_checklist_status(item),
        facts=_checklist_facts(item),
        actions=actions,
        meta=[("Revision", item.revision)],
        related=[item],
        sections=[
            ui.section(
                "Steps in order",
                [("Step", True), ("Label", False)],
                [
                    [ui.cell(n, numeric=True), ui.cell(label, wrap=True)]
                    for n, label in enumerate(item.steps, 1)
                ],
                "No steps recorded.",
            )
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def approve(request, pk):
    require_role(request.user, "quality")
    item = get_object_or_404(services.checklists(), pk=pk)
    detail_url = _url("checklist", pk)
    form = SigningForm(
        request.POST if request.method == "POST" else None,
        initial={"expected_revision": item.revision},
    )
    return ui.sign_page(
        request,
        form,
        title="Approve checklist",
        identifier=item.identifier,
        meaning="checklist_approved",
        meaning_text=(
            "You approve the ordered steps and the manual reading option. "
            if item.allow_reading
            else "You approve these steps in this order. "
        )
        + "This replaces earlier checklists for this method version. "
        "Open worksheets using an earlier checklist will take no more entries.",
        button="Sign and approve",
        revision=item.revision,
        cancel_url=detail_url,
        facts=_checklist_facts(item)
        + [(f"Step {n}", step) for n, step in enumerate(item.steps, 1)],
        run=lambda d: services.approve_checklist(
            actor=request.user,
            checklist=item,
            expected_revision=d["expected_revision"],
            pin=d["pin"],
            reason=d["reason"],
        ),
        denial=services.checklist_refusal(item, approver=request.user),
        success=f"{item.identifier} approved.",
        success_url=detail_url,
        crumbs=_crumbs((item.identifier, detail_url), ("Approve checklist", None), checklists=True),
    )


def _sample(sheet):
    if not sheet.sample_id:
        return ""
    sample = sheet.sample
    return ui.cell(
        sample.reference,
        reverse("quality:lot_detail", args=[sample.lot_id]),
        sub=sample.lot.number,
        identifier=True,
    )


def _facts(sheet):
    facts = [
        ("Format", sheet.mode),
        ("Analyst", ui.person(sheet.created_by)),
        ("Opened", ui.when(sheet.created_at)),
    ]
    if sheet.checklist_id:
        facts += [
            (
                "Checklist",
                ui.cell(
                    str(sheet.checklist),
                    _url("checklist", sheet.checklist_id),
                    identifier=True,
                    wrap=True,
                ),
            ),
            ("Document", sheet.checklist.method.document_ref),
        ]
    if sheet.test_id:
        facts.append(_reading_option(sheet.checklist))
    if sheet.sample_id:
        facts.append(("Lot sample", _sample(sheet)))
    if qualification := sheet.review_evidence.get("qualification"):
        facts.append(
            (
                "Reviewer qualification",
                ui.cell(
                    f"QUAL-{qualification}",
                    reverse("laboratory:qualification_detail", args=[qualification]),
                    identifier=True,
                ),
            )
        )
    return facts


def _annotate_entries(sheet, *, signing=False):
    rows = list(sheet.entries.select_related("recorded_by").order_by("worksheet_revision"))
    replaced = {entry.replaces_id for entry in rows}
    for row in rows:
        row.current = row.pk not in replaced
        row.references = presentation.references(row, signing=signing)
        row.label = (
            sheet.checklist.steps[row.number - 1] if sheet.checklist_id else f"Entry {row.number}"
        )
        equipment, reagents = bench_resources(row.eligibility)
        row.equipment = ", ".join(equipment)
        row.reagents = ", ".join(reagents)
    return rows


def _entry_title(sheet):
    return "Record next step" if sheet.checklist_id else "Record entry"


def _actions(actor, sheet, rows, source):
    actions = []
    next_step = ""
    can_correct = False
    if sheet.editable and actor.pk == sheet.created_by_id and can(actor, "analyst"):
        denial = services.entry_refusal(actor, sheet, correcting=True, source=source)
        can_correct = not denial
        actions.append(
            ui.action("Cancel worksheet", _url("cancel", sheet.pk), danger=True, more=True)
        )
        number = sum(row.current for row in rows) + 1
        finished = sheet.checklist_id and number > len(sheet.checklist.steps)
        if denial:
            actions.append(ui.refused(denial))
        else:
            if not finished:
                actions.append(
                    ui.action(_entry_title(sheet), _url("entry", sheet.pk), primary=True)
                )
                if sheet.checklist_id:
                    next_step = f"{number}. {sheet.checklist.steps[number - 1]}"
            if not services.sign_refusal(actor, sheet, "submit", source=source):
                actions.append(
                    ui.action("Submit worksheet", _url("submit", sheet.pk), primary=bool(finished))
                )
    elif sheet.state == Worksheet.State.SUBMITTED and can(actor, "reviewer"):
        denial = services.sign_refusal(actor, sheet, "review", source=source)
        if not denial or (
            source and not services.sign_refusal(actor, sheet, "return", source=source)
        ):
            actions.append(ui.action("Return worksheet", _url("return", sheet.pk)))
        actions.append(
            ui.refused(denial)
            if denial
            else ui.action("Review worksheet", _url("review", sheet.pk), primary=True)
        )
    return actions, next_step, can_correct


@login_required
@require_safe
def detail(request, pk):
    ui.access(request.user)
    sheet = get_object_or_404(services.worksheets(), pk=pk)
    rows = _annotate_entries(sheet)
    source = services.linked_source(sheet)
    actions, next_step, can_correct = _actions(request.user, sheet, rows, source)
    facts = [*presentation.facts(sheet, source), *_facts(sheet)]
    origin = None
    if source and sheet.state == Worksheet.State.REVIEWED and sheet.checklist.allow_reading:
        origin = getattr(sheet, "reading_origin", None)
        if origin:
            observation = origin.observation
            note = f"Worksheet revision {origin.worksheet_revision}"
            if getattr(observation, "correction", None):
                note += " · Corrected in Testing"
            facts.append(
                (
                    "Original observation",
                    ui.cell(
                        f"Replicate {observation.replicate} · {observation.value_text} "
                        f"{observation.unit}".strip(),
                        f"{presentation.test_url(sheet.test_id)}#observation-{observation.pk}",
                        sub=note,
                    ),
                )
            )
        elif request.user.pk == sheet.created_by_id and can(request.user, "analyst"):
            denial = readings.refusal(request.user, sheet, source)
            url = reverse("analytical:observation_new", args=[sheet.test_id])
            actions.append(
                ui.refused(denial)
                if denial
                else ui.action("Record reading in Testing", f"{url}?worksheet={pk}", primary=True)
            )
    if next_step:
        facts.append(("Next step", next_step))
    notice = None
    if sheet.state in (Worksheet.State.RETURNED, Worksheet.State.CANCELLED):
        event = (
            AuditEvent.objects.filter(
                object_type=sheet._meta.label_lower,
                object_id=str(pk),
                action=f"signed.worksheet_{sheet.state}",
            )
            .order_by("-occurred_at")
            .first()
        )
        if event:
            notice = {"label": sheet.get_state_display(), "tone": "warning", "text": event.reason}
    return ui.record_page(
        request,
        identifier=sheet.identifier,
        title=sheet.title,
        crumbs=_crumbs((sheet.identifier, None)),
        state=_status(sheet),
        facts=facts,
        actions=actions,
        meta=[("Revision", sheet.revision)],
        notice=notice,
        template="worksheets/detail.html",
        related=[sheet, *rows, *([origin] if origin else [])],
        extra={
            "sheet": sheet,
            "rows": rows,
            "can_correct": can_correct,
            "exceptions": [row for row in rows if row.deviation or row.replaces_id],
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def entry(request, pk, entry_pk=None):
    require_role(request.user, "analyst")
    sheet = get_object_or_404(services.worksheets(), pk=pk)
    back = _url("detail", sheet.pk)
    prior = get_object_or_404(Entry, worksheet=sheet, pk=entry_pk) if entry_pk is not None else None
    number = prior.number if prior else services.current(sheet).count() + 1
    source = services.linked_source(sheet)
    denial = services.entry_refusal(
        request.user, sheet, correcting=prior is not None, source=source
    )
    if prior and not services.current(sheet).filter(pk=prior.pk).exists():
        denial = "That entry has already been corrected."
    if denial:
        messages.error(request, denial)
        return redirect(back)
    initial = {"expected_revision": sheet.revision, "number": number}
    if prior:
        initial.update({k: getattr(prior, k) for k in ("note", "deviation", "deviation_reason")})
    form = EntryForm(
        request.POST if request.method == "POST" else None,
        initial=initial,
        sheet=sheet,
        prior=prior,
    )
    bind_source(form, source)
    if request.method == "POST" and form.is_valid():
        result = run(
            form,
            lambda: services.record_entry(
                actor=request.user,
                worksheet=sheet,
                replaces=entry_pk,
                **form.cleaned_data,
            ),
        )
        if result:
            messages.success(request, f"Entry {number} {'corrected' if prior else 'recorded'}.")
            return redirect(back)
    title = "Correct entry" if prior else _entry_title(sheet)
    facts = [
        ("Worksheet", f"{sheet.identifier} · {sheet.title}"),
        ("Revision", sheet.revision),
        ("Entry", number),
        *presentation.form_facts(source),
    ]
    if sheet.checklist_id:
        facts.extend(
            [("Checklist", str(sheet.checklist)), ("Step", sheet.checklist.steps[number - 1])]
        )
    if sheet.sample_id:
        facts.append(("Lot sample", sheet.sample.reference))
    if not sheet.checklist_id:
        facts.append(("Who can read this", READERS))
        if sheet.sample_id:
            facts.append(("Lot export", "This lot’s export includes all notes and references."))
    return form_page(
        request,
        form,
        title=title,
        submit_label=title,
        crumbs=_crumbs((sheet.identifier, back), (title, None)),
        cancel_url=back,
        facts=facts,
        intro="Keep the original entry and its resources. Explain each correction."
        if prior
        else "Record the work as it happens. Enter any test result separately in Testing.",
        audit_note="Your name and the server time stay with this entry.",
    )


# The same signing form and shared transaction serve both worksheet formats.
SIGNING = {
    "submit": "You confirm these entries are complete and ready for independent review.",
    "review": "You have independently reviewed the entries, deviations and corrections.",
    "return": "Explain what the analyst must correct before submitting again.",
    "cancel": "You close this worksheet without completing it. All entries stay on record.",
}


@login_required
@require_http_methods(["GET", "POST"])
def sign(request, pk, action):
    require_role(request.user, "reviewer" if action in ("review", "return") else "analyst")
    sheet = get_object_or_404(services.worksheets(), pk=pk)
    detail_url = _url("detail", sheet.pk)
    form = SigningForm(
        request.POST if request.method == "POST" else None,
        initial={"expected_revision": sheet.revision},
    )
    source = services.linked_source(sheet)
    bind_source(form, source)
    verb = action.capitalize()
    title = f"{verb} worksheet"
    rows = _annotate_entries(sheet, signing=True)
    facts = [*presentation.facts(sheet, source), ("Title", sheet.title), *_facts(sheet)]
    for row in sorted(rows, key=lambda r: not (r.deviation or r.replaces_id)):
        label = f"{row.label} · revision {row.worksheet_revision}"
        if not row.current:
            label += " · earlier entry"
        facts.append(
            (
                label,
                ui.cell(row.note, sub=f"{ui.when(row.recorded_at)} · {ui.person(row.recorded_by)}"),
            )
        )
        facts.extend(row.references)
        if row.deviation:
            facts.append(("Deviation", row.deviation))
            facts.append(("Reason for deviation", row.deviation_reason))
        if row.correction_reason:
            facts.append(("Reason for correction", row.correction_reason))
        if preparation := row.eligibility.get("linked_test", {}).get("preparation"):
            facts.append(("Preparation at entry", preparation))
        if row.equipment:
            facts.append(("Equipment", row.equipment))
        if row.reagents:
            facts.append(("Reagents and standards", row.reagents))
    return ui.sign_page(
        request,
        form,
        title=title,
        identifier=sheet.identifier,
        meaning=services.MEANINGS[action],
        meaning_text=SIGNING[action],
        button=f"Sign and {verb.lower()}",
        facts=facts,
        revision=sheet.revision,
        cancel_url=detail_url,
        run=lambda d: services.sign_worksheet(
            actor=request.user,
            worksheet=sheet,
            action=action,
            source_token=d.get("source_token"),
            pin=d["pin"],
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        denial=services.sign_refusal(request.user, sheet, action, source=source),
        success=f"{sheet.identifier} signed.",
        success_url=detail_url,
        crumbs=_crumbs((sheet.identifier, detail_url), (title, None)),
    )
