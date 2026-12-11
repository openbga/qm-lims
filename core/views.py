import csv

from django import forms
from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import CharField, F, OuterRef, Subquery
from django.db.models.functions import Cast, Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.http import require_http_methods

from .exports import csv_cell
from .forms import PINForm, RuleForm, SignForm
from .grids import Column
from .models import AuditEvent, ElectronicSignature, RuleSet
from .services import (
    AUDIT_READ_ROLES,
    AUTHORIZATION,
    AUTHORIZED_DECISIONS,
    MATERIAL_DATES,
    MATERIAL_DATES_RULES,
    approve_rule,
    check_rule_approval,
    require_role,
    review_audit,
    save_rule,
    set_pin,
)


def own_credential(user):
    """The signer's PIN state as the admin account page shows it; never the encoded PIN."""
    from .models import PINCredential

    return PINCredential.objects.filter(user=user).only("failures", "locked_until").first()


@login_required
@require_http_methods(["GET"])
def pin_status(request):
    from accounts.administration import CREDENTIALS_LOCKED

    credential = own_credential(request.user)
    locked = credential and credential.locked_until and credential.locked_until > timezone.now()
    return render(
        request,
        "core/pin.html",
        {
            "page_title": "Signature PIN",
            "credential": credential,
            "locked": locked,
            "locked_label": date_format(timezone.localtime(credential.locked_until), "Y-m-d H:i T")
            if locked
            else "",
            "unavailable": CREDENTIALS_LOCKED if request.user.credentials_locked else "",
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def pin(request):
    credential = own_credential(request.user)
    title = "Change signature PIN" if credential else "Enroll signature PIN"
    if request.user.credentials_locked:
        from accounts.administration import CREDENTIALS_LOCKED

        return render(
            request,
            "core/form.html",
            {"page_title": title, "unavailable": CREDENTIALS_LOCKED},
            status=403 if request.method == "POST" else 200,
        )
    form = PINForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            set_pin(actor=request.user, **form.cleaned_data)
            messages.success(request, "Signature PIN saved.")
            return redirect("core:pin_status")
        except ValidationError as exc:
            form.add_error(None, exc)
    return render(request, "core/form.html", {"form": form, "page_title": title})


# The rule set list's columns (core.grids.Column; keys are saved in users' layouts).
RULE_COLUMNS = (
    Column("rule", "Rule", locked=True),
    Column("status", "Status"),
    Column("effective", "Effective", priority="medium"),
    Column("policy", "Policy"),
    Column("action", "Action", label_hidden=True, css="text-end"),
)


class RuleFilterForm(forms.Form):
    """The rule set page's status filter."""

    status = forms.ChoiceField(
        label="Status",
        choices=[
            ("", "All statuses"),
            ("draft", "Draft"),
            ("mine", "Awaiting my approval"),
            ("approved", "Approved"),
        ],
        required=False,
    )


def rules_to_approve(user, queryset=None):
    """The rule set versions of ``queryset`` (all by default) awaiting approval that ``user``
    may approve, annotated with ``waiting_since`` (a datetime: when the version was created,
    the ``rule.created`` audit event of ``services.save_rule``; ``effective_from`` for a
    version created without one).

    The person rule of ``services.check_rule_approval``, which ``approve_rule`` repeats under
    lock (permission ``quality``): the version is a draft and "Rule authors cannot approve
    their own revision." (``author``). Holding several roles never lifts it; refusals that
    apply to everyone (the policy, a missing end date, a later approved version) are not
    applied. None for an inactive account or one without the quality role."""
    queryset = RuleSet.objects.all() if queryset is None else queryset
    if not (
        user.is_authenticated and user.is_active and user.groups.filter(name="quality").exists()
    ):
        return queryset.none()
    created = AuditEvent.objects.filter(
        object_type=RuleSet._meta.label_lower,
        object_id=Cast(OuterRef("pk"), CharField()),
        action="rule.created",
    ).order_by("occurred_at")
    return (
        queryset.filter(status="draft")
        .exclude(author=user.pk)
        .annotate(
            waiting_since=Coalesce(Subquery(created.values("occurred_at")[:1]), F("effective_from"))
        )
    )


@login_required
@require_http_methods(["GET", "POST"])
def rules(request):
    require_role(request.user, "admin", "quality", "analyst", "reviewer", "auditor")
    if request.method == "POST":
        require_role(request.user, "quality")
    can_configure = request.user.groups.filter(name="quality").exists()
    form = RuleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            save_rule(actor=request.user, **form.cleaned_data)
            return redirect("core:rules")
        except ValidationError as exc:
            form.add_error(None, exc)
    filters = RuleFilterForm(request.GET)
    if not filters.is_valid():  # an unknown status lists every version
        filters = RuleFilterForm()
    status = filters.cleaned_data.get("status", "") if filters.is_bound else ""
    queryset = RuleSet.objects.select_related("superseded_by")
    if status == "mine":
        queryset = rules_to_approve(request.user, queryset)
    elif status:
        queryset = queryset.filter(status=status)
    revisions = list(queryset)
    signatures = ElectronicSignature.objects.filter(object_type="core.ruleset")
    by_record = {}
    for signature in signatures:
        by_record.setdefault(signature.object_id, []).append(signature)
    for revision in revisions:
        revision.signatures = by_record.get(str(revision.pk), [])
        policy = revision.policy if isinstance(revision.policy, dict) else {}
        dates_rule = policy.get(MATERIAL_DATES)
        revision.dates_required = (
            MATERIAL_DATES_RULES.get(dates_rule, "") if isinstance(dates_rule, str) else ""
        )
        reserved = policy.get(AUTHORIZATION)
        revision.reserved = [
            f"{AUTHORIZED_DECISIONS[decision].capitalize()} reserved for people qualified for "
            f"“{activity}”"
            for decision, activity in (reserved.items() if isinstance(reserved, dict) else [])
            if decision in AUTHORIZED_DECISIONS
        ]
    return render(
        request,
        "core/rules.html",
        {
            "page_title": "Rule sets",
            "revisions": revisions,
            "columns": RULE_COLUMNS,
            "filters": filters,
            "filtered": bool(status),
            "form": form,
            "can_configure": can_configure,
        },
    )


def _quarantined_lots(rule):
    """How many lots in quarantine are under this rule version: received under it, or with
    current requirements it applies to in addition to their own rule set. Read through the
    app registry: rule sets do not depend on the lot modules."""
    if not apps.is_installed("quality"):
        return 0
    own = apps.get_model("quality", "Lot").objects.filter(rules=rule, state="quarantine").count()
    if not apps.is_installed("sampling"):
        return own
    current = apps.get_model("sampling", "LotAssignment").objects.filter(
        superseded_by__isnull=True, status="ready", lot__state="quarantine"
    )
    return own + current.filter(payload__additional_rules__contains=[{"id": rule.pk}]).count()


@login_required
@require_http_methods(["GET", "POST"])
def rule_approve(request, pk):
    require_role(request.user, "quality")
    rule = get_object_or_404(RuleSet, pk=pk)
    retires = []
    try:
        plan = check_rule_approval(actor=request.user, rule=rule)
    except (PermissionDenied, ValidationError) as exc:
        if request.method == "GET":
            reason = "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
            messages.warning(request, reason)
            return redirect("core:rules")
        plan = []  # signing repeats the check and reports the refusal on the form
    for other, moment in plan:
        retires.append(
            {
                "rule": other,
                "moment": moment,
                "never": moment <= other.effective_from,
                "lots": _quarantined_lots(other),
            }
        )
    form = SignForm(request.POST or None, initial={"revision": rule.revision})
    if request.method == "POST" and form.is_valid():
        try:
            approve_rule(
                actor=request.user,
                rule=rule,
                pin=form.cleaned_data["pin"],
                expected_revision=form.cleaned_data["revision"],
                reason=form.cleaned_data["reason"],
            )
            return redirect("core:rules")
        except ValidationError as exc:
            form.add_error(None, exc)
    return render(
        request,
        "core/form.html",
        {
            "form": form,
            "page_title": f"Approve {rule}",
            "signing": True,
            "record": rule,
            "retires": retires,
        },
    )


# The audit trail's columns (core.grids.Column; keys are saved in users' layouts).
AUDIT_COLUMNS = (
    Column("select", "Select", locked=True),
    Column("time", "Time / actor", locked=True),
    Column("action", "Action / record"),
    Column("values", "Original / new values"),
    Column("reason", "Reason"),
    Column("review", "Review status"),
)


@login_required
@require_http_methods(["GET", "POST"])
def audit(request):
    import uuid

    from django import forms
    from django.contrib.auth import get_user_model
    from django.core.exceptions import PermissionDenied
    from django.core.paginator import Paginator
    from django.db.models import Prefetch
    from django.urls import reverse

    from .models import AuditReview

    require_role(request.user, *AUDIT_READ_ROLES)
    can_review = request.user.groups.filter(name__in=["quality", "auditor"]).exists()
    if request.method == "POST":
        require_role(request.user, "quality", "auditor")

    class AuditFilters(forms.Form):
        object_type = forms.CharField(required=False, label="Record type", max_length=100)
        object_id = forms.CharField(required=False, label="Record ID", max_length=64)
        actor = forms.ModelChoiceField(
            required=False,
            empty_label="All actors",
            queryset=get_user_model()
            .objects.filter(auditevent__isnull=False)
            .distinct()
            .order_by("username"),
        )
        action = forms.ChoiceField(
            required=False,
            choices=[("", "All actions")]
            + [
                (value, value)
                for value in AuditEvent.objects.order_by("action")
                .values_list("action", flat=True)
                .distinct()
            ],
        )
        date_from = forms.DateField(
            required=False, label="From date", widget=forms.DateInput(attrs={"type": "date"})
        )
        date_to = forms.DateField(
            required=False, label="Through date", widget=forms.DateInput(attrs={"type": "date"})
        )

        def clean(self):
            values = super().clean()
            if (
                values.get("date_from")
                and values.get("date_to")
                and values["date_from"] > values["date_to"]
            ):
                raise forms.ValidationError("From date must be on or before through date.")
            return values

    class AuditReviewForm(forms.Form):
        conclusion = forms.CharField(
            label="Review conclusion",
            widget=forms.Textarea(attrs={"rows": 3}),
            help_text="Record what you checked and any follow-up needed. Previous conclusions "
            "remain available. You cannot review your own events.",
        )

    filters = AuditFilters(request.GET)
    for field in filters.fields.values():
        field.widget.attrs["class"] = (
            "form-select" if isinstance(field.widget, forms.Select) else "form-control"
        )
    events = AuditEvent.objects.select_related("actor").order_by("-occurred_at", "-id")
    valid_filters = filters.is_valid()
    if valid_filters:
        values = filters.cleaned_data
        for field in ("object_type", "object_id", "actor", "action"):
            if values[field]:
                events = events.filter(**{field: values[field]})
        if values["date_from"]:
            events = events.filter(occurred_at__date__gte=values["date_from"])
        if values["date_to"]:
            events = events.filter(occurred_at__date__lte=values["date_to"])
    else:
        events = events.none()

    params = request.GET.copy()
    params.pop("export", None)
    params.pop("page", None)
    base_query = params.urlencode()
    page = Paginator(
        events.prefetch_related(
            Prefetch(
                "auditreview_set",
                queryset=AuditReview.objects.select_related("reviewer").order_by(
                    "-reviewed_at", "-pk"
                ),
                to_attr="reviews",
            )
        ),
        50,
    ).get_page(request.GET.get("page"))
    error = ""
    conclusion = request.POST.get("conclusion", "")
    selected_ids = request.POST.getlist("events")
    if request.method == "POST":
        try:
            if not valid_filters:
                raise ValidationError("Correct the filters before recording a review.")
            if not selected_ids or len(selected_ids) > 50:
                raise ValidationError("Select between 1 and 50 events on this page.")
            selected = {str(uuid.UUID(value)) for value in selected_ids}
            visible = {str(event.pk) for event in page}
            if not selected.issubset(visible) or len(selected) != len(selected_ids):
                raise ValidationError("Select only the events displayed on this page.")
            review_audit(actor=request.user, event_ids=list(selected), conclusion=conclusion)
            messages.success(request, f"Independent review recorded for {len(selected)} events.")
            params["page"] = page.number
            return redirect(f"{reverse('core:audit')}?{params.urlencode()}")
        except (ValidationError, PermissionDenied, ValueError) as exc:
            error = "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc)

    if request.method == "GET" and request.GET.get("export") == "csv" and valid_filters:
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="audit.csv"'
        writer = csv.writer(response)
        writer.writerow(["ID", "Time", "Actor", "Action", "Record", "Before", "After", "Reason"])
        for event in events.iterator():
            row = [
                str(event.pk),
                str(event.occurred_at),
                event.actor.username,
                event.action,
                f"{event.object_type}:{event.object_id}",
                str(event.before),
                str(event.after),
                event.reason,
            ]
            writer.writerow([csv_cell(value) for value in row])
        return response
    from .audit import choice_labels

    for event in page:  # stored choice codes read as their labels; the export keeps the codes
        event.labels = choice_labels(event.object_type)
    return render(
        request,
        "core/audit.html",
        {
            "page": page,
            "can_review": can_review,
            "filters": filters,
            "error": error,
            "page_title": "Audit trail",
            "columns": tuple(
                column
                for column in AUDIT_COLUMNS
                if can_review or column.key != "select"  # only reviewers select events
            ),
            "review_form": AuditReviewForm(initial={"conclusion": conclusion}),
            "selected_ids": selected_ids,
            "base_query": base_query,
            "filtered": any(request.GET.get(key) for key in filters.fields),
        },
        status=422 if error or not valid_filters else 200,
    )
