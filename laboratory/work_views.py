"""Identity and work forms, service report downloads and the paged equipment log."""

from collections import defaultdict

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html
from django.views.decorators.http import require_http_methods

from core import grids
from core.lookups import RemoteSelect
from core.models import AuditEvent
from core.services import require_role
from core.templatetags.ui import when
from core.uploads import max_bytes, size_text

from . import equipment_log, equipment_work, reagent_files, services
from .eligibility import users_with_roles
from .forms import reason_field
from .models import (
    Calibration,
    Equipment,
    EquipmentWork,
    InstrumentCheck,
    ResourceUse,
    ServiceReport,
)
from .ui import (
    READERS,
    action,
    cell,
    form_page,
    grid_columns,
    person,
    record_page,
    run_form,
    status,
    work_cell,
    work_labels,
    wrap,
)
from .views import _equipment_crumbs, can


class IdentityForm(forms.ModelForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = reason_field(max_length=2000)

    class Meta:
        model = Equipment
        fields = ["manufacturer", "model", "serial_number"]
        help_texts = {
            "serial_number": "Use the instrument label. The connection keeps its own serial number."
        }


class WorkForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    kind = forms.ChoiceField(label="Entry type", choices=EquipmentWork.Kind.choices)
    performed_at = forms.DateTimeField(
        label="Work performed",
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local", "step": "1"}, format="%Y-%m-%dT%H:%M:%S"
        ),
        help_text="Enter the completion time to the second in the laboratory time zone.",
    )
    description = reason_field("Work done", max_length=2000)
    performed_by = forms.ModelChoiceField(
        label="Staff member",
        queryset=users_with_roles(),
        required=False,
        widget=RemoteSelect("active-users"),
        help_text="Who did the work. For an outside service, leave this empty.",
    )
    provider = forms.CharField(label="Outside service", max_length=160, required=False)
    requires_check = forms.BooleanField(
        label="Require a check or calibration before use",
        required=False,
        help_text="A later check must pass or a later passing calibration must be accepted.",
    )
    report = forms.FileField(label="Service report", required=False)
    correction_reason = reason_field("Reason for correction", max_length=2000)

    def clean_performed_at(self):
        value = self.cleaned_data["performed_at"]
        previous = self.initial.get("performed_at")
        # Preserve the exact timestamp when only another field is corrected.
        if previous and previous.replace(microsecond=0) == value:
            return previous
        return value

    def __init__(self, *args, prior=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["report"].widget.attrs.update(
            {"data-vr-max-bytes": max_bytes(), "data-vr-max-label": size_text(max_bytes())}
        )
        if not prior:
            del self.fields["correction_reason"]
            return
        if prior.performed_by_id:
            # Keep historical attribution available even after the person has left.
            field = self.fields["performed_by"]
            field.queryset = field.queryset.model.objects.filter(
                Q(is_active=True) | Q(pk=prior.performed_by_id)
            ).order_by("username")
        if prior.report_id:
            self.fields[
                "report"
            ].help_text = (
                "Leave empty to keep the current report. A replacement preserves the original file."
            )
        if prior.requires_check:
            self.fields["requires_check"].disabled = True
            self.fields["requires_check"].help_text = equipment_work.KEEP_CHECK


def _detail(entry):
    return reverse("laboratory:equipment_work_detail", args=[entry.pk])


def _back(item):
    return reverse("laboratory:equipment_detail", args=[item.pk])


def _work_records():
    return EquipmentWork.objects.select_related(
        "equipment", "corrects", "correction", "recorded_by", "performed_by", "report"
    ).defer("report__content")


@login_required
@require_http_methods(["GET", "POST"])
def equipment_identity(request, pk):
    require_role(request.user, "quality")
    item = get_object_or_404(Equipment, pk=pk)
    form = IdentityForm(
        request.POST or None, instance=item, initial={"expected_revision": item.revision}
    )
    if request.method == "POST" and form.is_valid():
        changed, _ = run_form(
            request,
            form,
            lambda: equipment_work.change_identity(
                actor=request.user, equipment=item, **form.cleaned_data
            ),
        )
        if changed:
            messages.success(request, "Equipment identity updated.")
            return redirect(_back(item))
    title = "Edit identity"
    return form_page(
        request,
        form,
        title=title,
        crumbs=_equipment_crumbs(item, title),
        submit="Save identity",
        cancel_url=_back(item),
        intro=f"Record details for {item.asset_id}. The history keeps the change and your reason.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def equipment_work_new(request, pk):
    require_role(request.user, *services.RECORDERS)
    return _work_form(request, get_object_or_404(Equipment, pk=pk))


@login_required
@require_http_methods(["GET", "POST"])
def equipment_work_correct(request, pk):
    require_role(request.user, *services.RECORDERS)
    prior = get_object_or_404(_work_records(), pk=pk)
    if hasattr(prior, "correction"):
        messages.warning(request, "This entry already has a correction. Review the newer entry.")
        return redirect(_detail(prior.correction))
    return _work_form(request, prior.equipment, prior)


def _work_form(request, item, prior=None):
    title = "Correct work" if prior else "Record maintenance or repair"
    initial = {"expected_revision": item.revision}
    summary = [("Equipment", item.asset_id), ("Size limit", size_text(max_bytes()))]
    if prior:
        summary.extend([("Corrects", prior.label), ("Service report", prior.report or "None")])
        initial.update(
            kind=prior.kind,
            performed_at=prior.performed_at,
            description=prior.description,
            performed_by=prior.performed_by_id,
            provider=prior.provider,
            requires_check=prior.requires_check,
        )
    form = WorkForm(
        request.POST if request.method == "POST" else None,
        request.FILES or None,
        initial=initial,
        prior=prior,
    )
    if request.method == "POST":
        if getattr(request, "upload_too_large", False):
            form.add_error(
                "report", f"The file is larger than the limit of {size_text(max_bytes())}."
            )
        if form.is_valid():
            entry, _ = run_form(
                request,
                form,
                lambda: equipment_work.record_work(
                    actor=request.user, equipment=item, corrects=prior, **form.cleaned_data
                ),
            )
            if entry:
                messages.success(request, "Work corrected." if prior else "Work recorded.")
                return redirect(_back(item))
    return render(
        request,
        "ops/upload.html",
        {
            "page_title": title,
            "form": form,
            "submit_label": "Save correction" if prior else "Record work",
            "crumbs": _equipment_crumbs(item, title),
            "cancel_url": _detail(prior) if prior else _back(item),
            "summary": summary,
        },
        status=422 if request.method == "POST" else 200,
    )


@login_required
@require_http_methods(["GET"])
def service_report_download(request, pk):
    require_role(request.user, *READERS)
    stored = get_object_or_404(ServiceReport, pk=pk)
    try:
        return reagent_files.attachment(stored, reagent_files.verified_content(stored))
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("laboratory:equipment_list")


def _file(report):
    return (
        cell(
            report.filename,
            reverse("laboratory:service_report_download", args=[report.pk]),
            sub=size_text(report.size),
            wrap=True,
        )
        if report
        else ""
    )


@login_required
@require_http_methods(["GET"])
def equipment_work_detail(request, pk):
    require_role(request.user, *READERS)
    entry = get_object_or_404(_work_records(), pk=pk)
    next_entry = getattr(entry, "correction", None)
    item = entry.equipment
    actions = []
    if not next_entry and can(request.user, *services.RECORDERS):
        actions.append(
            action("Correct work", reverse("laboratory:equipment_work_correct", args=[pk]), True)
        )
    facts = [
        ("Equipment", cell(item.asset_id, _back(item), identifier=True)),
        ("Work performed", when(entry.performed_at, "seconds")),
        ("Work done", entry.description),
        ("Performed by", person(entry.performed_by) if entry.performed_by else entry.provider),
        ("Check or calibration required", "Yes" if entry.requires_check else "No"),
        ("Recorded by", person(entry.recorded_by)),
        ("Recorded", when(entry.recorded_at, "seconds")),
    ]
    if entry.report_id:
        facts.extend(
            [
                ("Service report", _file(entry.report)),
                ("SHA-256", cell(entry.report.sha256, code=True, wrap=True)),
            ]
        )
    if entry.corrects_id:
        facts.extend(
            [
                ("Corrects", cell(entry.corrects.label, _detail(entry.corrects), identifier=True)),
                ("Reason for correction", entry.correction_reason),
            ]
        )
    if next_entry:
        facts.append(("Corrected by", cell(next_entry.label, _detail(next_entry), identifier=True)))
    return record_page(
        request,
        identifier=item.asset_id,
        title=entry.label,
        crumbs=_equipment_crumbs(item, entry.label),
        state=status("Corrected" if next_entry else "Recorded"),
        facts=facts,
        actions=actions,
        related=[item],
    )


class LogFilter(forms.Form):
    kind = forms.ChoiceField(
        label="Entry type", required=False, choices=[("", "All"), *equipment_log.KINDS]
    )


def _log_row(kind, obj, uses):
    """Record, detail, performer, supporting file and correction links for a single row."""
    if kind == "calibration":
        return [
            f"Calibration {obj.pk}",
            cell(
                f"{obj.get_outcome_display()} · {obj.get_state_display()}",
                sub=obj.standard_ref,
                wrap=True,
            ),
            person(obj.recorded_by),
            obj.certificate_ref,
            "",
        ]
    if kind == "service":
        return [
            "Returned to service" if obj.action == "signed.approved" else "Out of service",
            cell(obj.reason, wrap=True) | {"recorded": True},
            person(obj.actor),
            "",
            "",
        ]
    if kind == "use":
        return [
            "Use",
            work_cell(obj, uses) | {"wrap": True},
            person(obj.used_by),
            "",
            cell(obj.activity, sub=obj.test_code),
        ]
    next_entry = getattr(obj, "correction", None)
    if kind == "check":
        from .check_views import reading_lines

        link = []
        if obj.corrects_id:
            link.append(f"Corrects check {obj.corrects_id}")
        if next_entry:
            link.append(f"Corrected by check {next_entry.pk}")
        return [
            cell(
                str(obj),
                sub=("Pass" if obj.passed else "Fail") + (" · Corrected" if next_entry else ""),
            ),
            cell("\n".join(reading_lines(obj)), wrap=True) | {"recorded": True},
            person(obj.recorded_by),
            "",
            cell(" · ".join(link), sub=obj.reason, wrap=True),
        ]
    # Keep correction links with the entry even when optional columns are hidden.
    link = ""
    related = next_entry or obj.corrects
    if related:
        label = f"{'Corrected by' if next_entry else 'Corrects'} {related.label}"
        link = format_html('<a href="{}" title="{}">{}</a>', _detail(related), label, label)
    return [
        cell(obj.label, _detail(obj), identifier=True, sub=link),
        cell(
            obj.description,
            sub="Required a pass" if obj.requires_check else "",
            wrap=True,
        ),
        person(obj.performed_by) if obj.performed_by else obj.provider,
        _file(obj.report),
        cell(obj.correction_reason, wrap=True) if obj.correction_reason else "",
    ]


def log_context(request, item):
    """Page the combined index first and only load evidence for rows on that page."""
    form = LogFilter(request.GET)
    kind = form.cleaned_data["kind"] if form.is_valid() else ""
    page = grids.paginate(request, equipment_log.entries(item.pk, kind))
    by_model = defaultdict(list)
    for row in page:
        source = "work" if row["kind"] in EquipmentWork.Kind.values else row["kind"]
        row["source"] = source
        by_model[source].append(row["record_id"])
    sources = {
        "calibration": Calibration.objects.select_related("recorded_by"),
        "check": InstrumentCheck.objects.select_related("plan", "recorded_by", "correction"),
        "work": _work_records(),
        "service": AuditEvent.objects.select_related("actor"),
        "use": ResourceUse.objects.select_related("used_by"),
    }
    found = {
        (source, str(obj.pk)): obj
        for source, ids in by_model.items()
        for obj in sources[source].filter(pk__in=ids)
    }
    uses = work_labels(
        [
            (obj.context_type, obj.context_id)
            for (source, _), obj in found.items()
            if source == "use"
        ]
    )
    rows = []
    for row in page:
        entry = found[(row["source"], row["record_id"])]
        label, detail, actor, report, notes = _log_row(row["kind"], entry, uses)
        moment = when(row["at"], "seconds")
        rows.append([wrap(v) for v in (label, moment, detail, actor, report, notes)])
    return {
        "log_page": page,
        "log_columns": grid_columns(
            [
                ("Entry", None, False),
                ("When", None, False),
                ("Details", None, False),
                ("Who", None, False, "medium"),
                ("Report", None, False, "medium"),
                ("Notes", None, False, "low"),
            ]
        ),
        "log_rows": rows,
        "log_filter": form,
        "log_fields": [form["kind"]],
        "log_filtered": bool(kind),
    }
