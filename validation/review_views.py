"""Pages for periodic reviews of access, the audit trail and the system (HTTP only; the rules are
in ``services`` and the evidence in ``reviews``).

While a review is open its page shows the evidence as it stands; once concluded, the evidence its
signature froze."""

from datetime import datetime
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods

from catalog.web import form_status
from core.display import display_day, display_number
from core.models import AuditEvent
from core.services import require_role
from laboratory.ui import (
    action,
    calendar_day,
    calendar_period,
    cell,
    day,
    list_page,
    make_filter,
    paginate,
    person,
    record_page,
    section,
    sign_page,
    status,
)
from laboratory.ui import when as stamp

from . import reviews, services
from .forms import (
    CloseFindingForm,
    ConcludeReviewForm,
    DecisionForm,
    FindingForm,
    ReviewOpenForm,
    WithdrawForm,
)
from .models import AccessDecision, PeriodicReview, Rehearsal, ReviewFinding

SECTION = "Validation"
KIND = PeriodicReview.Kind
WHAT_A_REVIEW_DOES = (
    "A periodic review records that the laboratory looked at its system as its procedure "
    "requires: the evidence below is gathered from the records, the reviewer records decisions "
    "and findings, and the conclusion freezes them with a signature. Findings are followed up "
    "in the quality system and closed here."
)
REVIEW_STATUS = [(value, label) for value, label in PeriodicReview.State.choices]
FINDING_STATUS = [*ReviewFinding.State.choices, ("overdue", "Overdue")]


def read_access(user):
    require_role(user, *services.REVIEW_READERS)


def _crumbs(*pairs):
    return [
        (SECTION, reverse("validation:use_list")),
        ("Periodic reviews", reverse("validation:review_list")),
        *pairs,
    ]


def review_url(review):
    return reverse("validation:review_detail", args=[review.pk])


def _review(pk):
    return get_object_or_404(PeriodicReview.objects.select_related("reviewer"), pk=pk)


def _period(review, *, date_text=day):
    return f"{date_text(review.period_start)} to {date_text(review.period_end)}"


def _moment(text):
    return stamp(datetime.fromisoformat(text)) if text else ""


def _who(entry):
    if not entry:
        return ""
    return f"{entry['name']} ({entry['username']})" if entry["name"] else entry["username"]


def _evidence(review):
    """The frozen evidence of a concluded review, or the evidence as it stands."""
    if review.state == PeriodicReview.State.CONCLUDED:
        return review.evidence
    if review.state == PeriodicReview.State.CANCELLED:
        return None
    return reviews.gather(review)


# --- List ------------------------------------------------------------------------------------


@login_required
def review_list(request):
    read_access(request.user)
    form, data = make_filter(request, REVIEW_STATUS, extra={"kind": ("Review of", KIND.choices)})
    queryset = PeriodicReview.objects.select_related("reviewer").annotate(
        open_findings=Count("findings", filter=Q(findings__state="open"))
    )
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(Q(procedure_ref__icontains=q) | Q(summary__icontains=q))
    if data.get("status"):
        queryset = queryset.filter(state=data["status"])
    if data.get("kind"):
        queryset = queryset.filter(kind=data["kind"])
    page, sort, descending = paginate(
        request,
        queryset,
        {
            "opened": ["opened_at"],
            "period": ["period_end", "period_start"],
            "due": ["next_due"],
        },
        "-opened",
    )
    rows = []
    for item in page:
        label, tone = services.review_status(item, item.open_findings, count_text=display_number)
        rows.append(
            [
                cell(item.label, review_url(item), sub=item.procedure_ref, identifier=True),
                item.get_kind_display(),
                calendar_period(item.period_start, item.period_end),
                person(item.reviewer),
                status(label, tone),
                calendar_day(item.next_due),
                cell(display_number(item.open_findings), numeric=True),
            ]
        )
    return list_page(
        request,
        title="Periodic reviews",
        intro="Reviews of the people's access, of the audit trail and of the system, each "
        "for a period, with its findings followed up in the quality system.",
        noun="periodic reviews",
        columns=[
            ("Review", None, False),
            ("Review of", None, False),
            ("Period", "period", False),
            ("Reviewer", None, False, "medium"),
            ("Status", None, False),
            ("Next due", "due", False, "low"),
            ("Open actions", None, True, "low"),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "periodic review", "href": reverse("validation:review_new")}
        if services.can_review(request.user)
        else None,
        empty_body="Open a review once its period has ended. A quality person or an auditor "
        "who took no part in what it covers performs it.",
    )


def finding_list_queryset(state, today):
    """The findings list's Status filters, also used by the auditor's queues."""
    findings = ReviewFinding.objects.all()
    if state == "overdue":
        return findings.filter(state=ReviewFinding.State.OPEN, due_on__lt=today)
    return findings.filter(state=state) if state else findings


@login_required
@require_GET
def finding_list(request):
    read_access(request.user)
    today = timezone.localdate()
    form, data = make_filter(request, FINDING_STATUS)
    queryset = finding_list_queryset(data.get("status"), today)
    if q := data.get("q"):
        queryset = queryset.filter(
            Q(description__icontains=q) | Q(action__icontains=q) | Q(quality_reference__icontains=q)
        )
    page, sort, descending = paginate(
        request, queryset, {"recorded": ["recorded_at"], "due": ["due_on"]}, "recorded"
    )
    rows = [
        [
            cell(
                finding.label,
                reverse("validation:review_detail", args=[finding.review_id]) + "#findings-heading",
                identifier=True,
            ),
            status(*services.finding_status(finding, today=today)),
            cell(finding.description, wrap=True),
            cell(finding.action, wrap=True),
            calendar_day(finding.due_on),
            stamp(finding.recorded_at),
            finding.quality_reference,
        ]
        for finding in page
    ]
    return list_page(
        request,
        title="Findings",
        intro="Findings from periodic reviews. Open a finding to follow it up in its review.",
        noun="findings",
        columns=[
            ("Finding", None, False),
            ("Status", None, False),
            ("What was found", None, False, "medium"),
            ("Action", None, False, "low"),
            ("Due", "due", False),
            # The default sort, and the dashboard's "Oldest recorded": never hidden by default.
            ("Recorded", "recorded", False),
            ("Quality system reference", None, False, "low"),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="Findings appear here once they are recorded in a periodic review.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def review_new(request):
    require_role(request.user, *services.REVIEWERS)
    form = ReviewOpenForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            review = services.open_review(actor=request.user, **form.cleaned_data)
        except ValidationError as exc:
            if hasattr(exc, "error_dict"):
                for field, errors in exc.message_dict.items():
                    form.add_error(field if field in form.fields else None, errors)
            else:
                form.add_error(None, " ".join(exc.messages))
        except PermissionDenied as exc:
            form.add_error(None, str(exc))
        else:
            messages.success(request, f"{review.label} opened. You are its reviewer.")
            return redirect(review_url(review))
    return render(
        request,
        "catalog/form.html",
        {
            "page_title": "New periodic review",
            "form": form,
            "crumbs": _crumbs(("New periodic review", None)),
            "cancel_url": reverse("validation:review_list"),
            "submit_label": "Open review",
            "intro": "Open a review of a period that has ended. You become its reviewer: you "
            "record its decisions and findings and conclude it. You cannot review what you took "
            "part in.",
            "audit_note": "Opening the review is recorded in the audit trail.",
        },
        status=form_status(request, form),
    )


# --- Record ----------------------------------------------------------------------------------


def _event_rows(entries, usernames=None):
    rows = []
    for entry in entries:
        record = f"{entry['object_type']} {entry['object_id']}"
        if usernames and entry["object_type"] == "accounts.user":
            record = usernames.get(entry["object_id"], record)
        rows.append(
            [
                _moment(entry["at"]),
                _who(entry["actor"]),
                entry["action"],
                cell(
                    record,
                    reverse("core:audit")
                    + "?"
                    + urlencode(
                        {"object_type": entry["object_type"], "object_id": entry["object_id"]}
                    ),
                ),
                cell(entry["reason"], wrap=True),
            ]
        )
    return rows


EVENT_COLUMNS = [
    ("When", False),
    ("By", False),
    ("Action", False),
    ("Record", False, "medium"),
    ("Reason", False, "low"),
]


def _decision_cell(entry):
    decision = entry["decision"]
    if not entry["active"] and decision is None:
        return cell("Inactive: no decision needed", muted=True)
    if decision is None:
        return status("No decision", "warning")
    label = dict(AccessDecision.Decision.choices)[decision["decision"]]
    if not decision["current"]:
        return cell(
            "Out of date",
            tone="warning",
            sub=f"{label} before the account changed; decide again.",
        )
    tone = "success" if decision["decision"] == "confirmed" else "warning"
    by = decision["by"]["name"] or decision["by"]["username"]
    parts = [f"Finding {decision['finding']}" if decision["finding"] else "", decision["note"], by]
    return cell(label, tone=tone, sub=" · ".join(part for part in parts if part))


def _access_sections(review, evidence, user, live):
    users = {str(a["id"]): a["username"] for a in evidence["accounts"]}
    rows = []
    for entry in evidence["accounts"]:
        decide = ""
        if live:
            account = get_user_model()(pk=entry["id"])
            if not services.decision_denial(user, review, account):
                decide = cell(
                    "Change decision" if entry["decision"] else "Record decision",
                    reverse("validation:review_decide", args=[review.pk, entry["id"]]),
                )
        rows.append(
            [
                cell(entry["username"], sub=entry["name"]),
                ", ".join(entry["roles"]) or "None",
                "Active" if entry["active"] else "Inactive",
                _moment(entry["last_login"]) or "Never",
                "Yes" if entry["second_factor"] else "No",
                cell("; ".join(entry["flags"]), wrap=True),
                _decision_cell(entry),
                decide,
            ]
        )
    return [
        section(
            "Accounts",
            [
                ("Account", False),
                ("Roles", False),
                ("State", False, "medium"),
                ("Last sign-in", False, "low"),
                ("Second factor", False, "low"),
                ("Look at", False),
                ("Decision", False),
                ("", False),
            ],
            rows,
            "No accounts.",
            note="Every active account needs a current decision before the review is "
            "concluded. A decision is out of date when the account's roles or state changed "
            "after it. No one decides on their own account.",
        ),
        section(
            "Changes to other people's accounts in the period",
            EVENT_COLUMNS,
            _event_rows(evidence["changes"], users),
            "No administrator changed another person's account in the period.",
        ),
    ]


def _audit_sections(review, evidence):
    category_rows = []
    for found in evidence["categories"]:
        category = reviews.CATEGORY_BY_KEY[found["key"]]
        category_rows.append(
            [
                cell(
                    found["label"],
                    reverse("validation:review_events", args=[review.pk, found["key"]])
                    if found["count"]
                    else None,
                ),
                cell(str(found["count"]), numeric=True),
                cell(category.look_for, wrap=True),
            ]
        )
    action_rows = [[name, cell(str(count), numeric=True)] for name, count in evidence["actions"]]
    return [
        section(
            "Exceptions",
            [("List", False), ("Events", True), ("What to look for", False, "low")],
            category_rows,
            "No exceptions.",
            note="Each event is listed once, under the first list it belongs to. Refused "
            "signatures and sign-in controls are reported about a person; the other lists are "
            "things people did, and the reviewer acted in none of them.",
        ),
        section(
            "Events drawn at random",
            EVENT_COLUMNS,
            _event_rows(evidence["sample"]),
            "No events were drawn when the review was opened.",
            note="Drawn when the review was opened, from the period's events that are not the "
            "reviewer's, and kept with it.",
        ),
        section(
            f"Activity in the period ({evidence['total']} events)",
            [("Action", False), ("Events", True)],
            action_rows,
            "No events in the period.",
        ),
    ]


def _system_sections(evidence):
    release = evidence["release"] or "Not stated by the deployment (SOURCE_REVISION)"
    accepted = evidence["acceptance"]
    if accepted is None:
        use_rows = [
            ["Intended use", cell("No acceptance of the intended use in force", tone="warning")]
        ]
    else:
        changed = accepted["release_changed"]
        use_rows = [
            [
                "Intended use",
                cell(
                    f"{accepted['label']} · {accepted['title']}",
                    reverse("validation:use_detail", args=[accepted["id"]]),
                    sub=f"Accepted {_moment(accepted['accepted_at'])}",
                ),
            ],
            ["Accepted release", accepted["accepted_release"] or "Not stated"],
            [
                "Release since",
                "Cannot be compared"
                if changed is None
                else cell("Changed", tone="warning")
                if changed
                else cell("Unchanged", tone="success"),
            ],
            [
                "Configuration since",
                cell(f"{accepted['configuration_changes']} changed", tone="warning")
                if accepted["configuration_changes"]
                else cell("Unchanged", tone="success"),
            ],
        ]
    kinds = dict(Rehearsal.Kind.choices)
    states = dict(Rehearsal.State.choices)
    outcomes = dict(Rehearsal.Outcome.choices)
    review_kinds = dict(KIND.choices)
    review_outcomes = dict(PeriodicReview.Outcome.choices)
    return [
        section(
            "Release and intended use",
            [("What", False), ("Found", False)],
            [["Release running", cell(release, code=bool(evidence["release"]))], *use_rows],
            "",
        ),
        section(
            "Rehearsals performed in the period",
            [("Rehearsal", False), ("Of", False), ("Performed", False), ("Status", False)],
            [
                [
                    cell(
                        item["label"],
                        reverse("validation:rehearsal_detail", args=[item["id"]]),
                        sub=item["title"],
                        identifier=True,
                    ),
                    kinds[item["kind"]],
                    item["performed_on"],
                    f"{states[item['state']]}: {outcomes[item['outcome']].lower()}",
                ]
                for item in evidence["rehearsals"]
            ],
            "No rehearsal of recovery, downtime or an upgrade was performed in the period.",
        ),
        section(
            "Configuration approved in the period",
            [("Record", False), ("Approvals", True)],
            [
                [item["label"], cell(str(item["count"]), numeric=True)]
                for item in evidence["approvals"]
            ],
            "No configuration was approved in the period.",
        ),
        section(
            "Access and audit trail reviews concluded in the period",
            [
                ("Review", False),
                ("Of", False),
                ("Period", False),
                ("Outcome", False),
                ("Open actions", True),
            ],
            [
                [
                    cell(
                        item["label"],
                        reverse("validation:review_detail", args=[item["id"]]),
                        identifier=True,
                    ),
                    review_kinds[item["kind"]],
                    f"{item['period'][0]} to {item['period'][1]}",
                    review_outcomes[item["outcome"]],
                    cell(str(item["open_findings"]), numeric=True),
                ]
                for item in evidence["reviews"]
            ],
            "No other periodic review was concluded in the period.",
        ),
        section(
            "Findings of other reviews still open",
            [
                ("Finding", False),
                ("What was found", False),
                ("Action", False, "low"),
                ("Due", False),
                ("Reference", False, "low"),
            ],
            [
                [
                    cell(
                        item["label"],
                        reverse("validation:review_detail", args=[item["review"]]),
                        identifier=True,
                    ),
                    cell(item["description"], wrap=True),
                    cell(item["action"], wrap=True),
                    item["due_on"] or "",
                    item["quality_reference"],
                ]
                for item in evidence["open_findings"]
            ],
            "No finding of another review is open.",
        ),
    ]


def _findings_section(review, user, findings):
    rows = []
    for finding in findings:
        label, tone = services.finding_status(finding)
        links = []
        if not services.close_denial(user, finding):
            links.append(("Close", reverse("validation:finding_close", args=[finding.pk])))
        if not services.withdraw_finding_denial(user, finding):
            links.append(("Withdraw", reverse("validation:finding_withdraw", args=[finding.pk])))
        sub = finding.closure if finding.state == ReviewFinding.State.CLOSED else ""
        rows.append(
            [
                cell(str(finding.number), numeric=True),
                cell(finding.description, wrap=True),
                cell(finding.action, wrap=True),
                finding.quality_reference,
                calendar_day(finding.due_on),
                cell(label, tone=tone, sub=sub),
                cell(links[0][0], links[0][1]) if links else "",
                cell(links[1][0], links[1][1]) if len(links) > 1 else "",
            ]
        )
    return section(
        "Findings",
        [
            ("No.", True),
            ("What was found", False),
            ("Action", False),
            ("Quality system reference", False, "low"),
            ("Due", False, "medium"),
            ("Status", False),
            ("", False),
            ("", False),
        ],
        rows,
        "No findings recorded.",
        note="A finding is closed with a signature once its action is done, before or after "
        "the review is concluded. One recorded in error is withdrawn while the review is open.",
    )


def _facts(review):
    concluded = review.state == PeriodicReview.State.CONCLUDED
    facts = [
        ("Review of", review.get_kind_display()),
        ("Period", calendar_period(review.period_start, review.period_end)),
        ("Procedure", review.procedure_ref),
        ("Reviewer", person(review.reviewer)),
        ("Opened", stamp(review.opened_at)),
    ]
    if review.kind == KIND.AUDIT_TRAIL:
        facts.append(
            ("Drawn at random", f"{len(review.sample)} of {review.sample_size} events asked for")
        )
    if concluded:
        facts += [
            ("Outcome", review.get_outcome_display()),
            ("Summary", cell(review.summary, wrap=True)),
        ]
        if review.kind == KIND.SYSTEM:
            facts.append(
                ("Quality system records considered", cell(review.quality_records, wrap=True))
            )
        facts += [
            ("Concluded", stamp(review.concluded_at)),
            ("Next review due", calendar_day(review.next_due)),
            ("Evidence SHA-256", cell(review.evidence_sha256, code=True)),
        ]
    if review.state == PeriodicReview.State.CANCELLED:
        facts.append(("Cancelled", stamp(review.cancelled_at)))
    return facts


def _notice(review, user, evidence):
    if review.state == PeriodicReview.State.OPEN:
        if review.reviewer_id == user.pk and (refusal := reviews.involvement_refusal(review, user)):
            return {"tone": "warning", "label": "You cannot perform this review", "text": refusal}
        if review.kind == KIND.ACCESS and (missing := reviews.undecided(evidence["access"])):
            return {
                "tone": "warning",
                "label": "Decisions needed",
                "text": f"{len(missing)} active account{'s' if len(missing) != 1 else ''} "
                "need a current decision before the review is concluded.",
            }
    if review.state == PeriodicReview.State.CONCLUDED:
        if review.outcome == PeriodicReview.Outcome.REVALIDATION:
            return {
                "tone": "danger",
                "label": "Changes or re-validation needed",
                "text": "The review concluded that the system needs changes or re-validation. "
                "Follow its findings under the laboratory's change control.",
            }
    return {"tone": "info", "label": "What a periodic review does", "text": WHAT_A_REVIEW_DOES}


@login_required
def review_detail(request, pk):
    read_access(request.user)
    review = _review(pk)
    user = request.user
    findings = list(review.findings.select_related("review", "account").order_by("number"))
    evidence = _evidence(review)
    live = review.state == PeriodicReview.State.OPEN
    open_count = sum(1 for f in findings if f.state == ReviewFinding.State.OPEN)
    label, tone = services.review_status(review, open_count, count_text=display_number)
    sections = []
    if evidence is not None:
        content = evidence[review.kind]
        if review.kind == KIND.ACCESS:
            sections += _access_sections(review, content, user, live)
        elif review.kind == KIND.AUDIT_TRAIL:
            sections += _audit_sections(review, content)
        else:
            sections += _system_sections(content)
    sections.insert(0, _findings_section(review, user, findings))
    can_work = not services.entry_denial(user, review)
    return record_page(
        request,
        identifier=review.label,
        title=f"{review.get_kind_display()} review · {_period(review, date_text=display_day)}",
        crumbs=_crumbs((review.label, None)),
        state=status(label, tone),
        facts=_facts(review),
        meta=[("Revision", review.revision)],
        actions=[
            action("Record finding", reverse("validation:review_finding_new", args=[review.pk]))
            if can_work
            else None,
            action("Conclude", reverse("validation:review_conclude", args=[review.pk]), True)
            if not services.conclusion_denial(user, review)
            else None,
            action(
                "Cancel review",
                reverse("validation:review_cancel", args=[review.pk]),
                danger=True,
                more=True,
            )
            if not services.cancel_denial(user, review)
            else None,
        ],
        sections=sections,
        related=[review, *findings],
        notice=_notice(review, user, evidence),
    )


@login_required
def review_events(request, pk, category):
    read_access(request.user)
    review = _review(pk)
    if (
        category not in reviews.CATEGORY_BY_KEY
        or review.kind != KIND.AUDIT_TRAIL
        or review.state == PeriodicReview.State.CANCELLED
    ):
        raise Http404
    found = reviews.CATEGORY_BY_KEY[category]
    if review.state == PeriodicReview.State.CONCLUDED:
        listed = next(
            item for item in review.evidence["audit_trail"]["categories"] if item["key"] == category
        )
        queryset = AuditEvent.objects.filter(pk__in=listed["events"])
    else:
        queryset = reviews.category_events(review, category)
    form, data = make_filter(request)
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(Q(action__icontains=q) | Q(reason__icontains=q))
    page, sort, descending = paginate(
        request, queryset.select_related("actor"), {"when": ["occurred_at"]}, "when"
    )
    rows = _event_rows([reviews.event_entry(event) for event in page])
    detail = review_url(review)
    return list_page(
        request,
        title=f"{found.label} · {review.label}",
        intro=f"{found.look_for} The events of {_period(review, date_text=display_day)}, "
        "oldest first"
        + (", as the conclusion froze them." if review.state == "concluded" else "."),
        noun="events",
        columns=[
            ("When", "when", False),
            ("By", None, False),
            ("Action", None, False),
            ("Record", None, False, "medium"),
            ("Reason", None, False, "low"),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="No events in this list.",
        template="validation/review_events.html",
        extra={"crumbs": _crumbs((review.label, detail), (found.label, None))},
    )


# --- Decisions and findings ------------------------------------------------------------------


def _form_errors(form, exc):
    if hasattr(exc, "error_dict"):
        for field, errors in exc.message_dict.items():
            form.add_error(field if field in form.fields else None, errors)
    else:
        form.add_error(None, " ".join(exc.messages))


@login_required
@require_http_methods(["GET", "POST"])
def review_decide(request, pk, account):
    require_role(request.user, *services.REVIEWERS)
    review = _review(pk)
    from workspaces.access import review_users

    target = get_object_or_404(review_users(), pk=account)
    detail = review_url(review)
    if refusal := services.decision_denial(request.user, review, target):
        messages.warning(request, refusal)
        return redirect(detail)
    form = DecisionForm(request.POST or None, initial={"expected_revision": review.revision})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            services.record_decision(
                actor=request.user,
                review=review,
                account=target,
                decision=data["decision"],
                note=data["note"],
                action=data["action"],
                quality_reference=data["quality_reference"],
                due_on=data["due_on"],
                expected_revision=data["expected_revision"],
            )
        except ValidationError as exc:
            _form_errors(form, exc)
        except PermissionDenied as exc:
            messages.warning(request, str(exc))
            return redirect(detail)
        else:
            messages.success(request, f"Decision on {target.get_username()} recorded.")
            return redirect(detail)
    from accounts.administration import role_names

    name = target.get_full_name()
    return render(
        request,
        "catalog/form.html",
        {
            "page_title": f"Record decision · {target.get_username()}",
            "form": form,
            "crumbs": _crumbs((review.label, detail), ("Record decision", None)),
            "cancel_url": detail,
            "submit_label": "Record decision",
            "intro": "Decide whether this account and its roles are still needed. A change "
            "needed becomes a finding of the review; make the change under Users and roles.",
            "facts": [
                ("Account", f"{name} ({target.get_username()})" if name else target.get_username()),
                ("Roles", ", ".join(sorted(role_names(target))) or "None"),
                ("State", "Active" if target.is_active else "Inactive"),
                ("Last sign-in", stamp(target.last_login) or "Never"),
                ("Review", f"{review.label} · {_period(review)}"),
            ],
            "audit_note": "The decision is recorded in the audit trail with the account's roles "
            "now.",
        },
        status=form_status(request, form),
    )


@login_required
@require_http_methods(["GET", "POST"])
def review_finding_new(request, pk):
    require_role(request.user, *services.REVIEWERS)
    review = _review(pk)
    detail = review_url(review)
    if refusal := services.entry_denial(request.user, review):
        messages.warning(request, refusal)
        return redirect(detail)
    form = FindingForm(request.POST or None, initial={"expected_revision": review.revision})
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            finding = services.record_finding(
                actor=request.user,
                review=review,
                description=data["description"],
                action=data["action"],
                quality_reference=data["quality_reference"],
                due_on=data["due_on"],
                expected_revision=data["expected_revision"],
            )
        except ValidationError as exc:
            _form_errors(form, exc)
        except PermissionDenied as exc:
            messages.warning(request, str(exc))
            return redirect(detail)
        else:
            messages.success(request, f"Finding {finding.label} recorded.")
            return redirect(detail)
    return render(
        request,
        "catalog/form.html",
        {
            "page_title": f"Record finding · {review.label}",
            "form": form,
            "crumbs": _crumbs((review.label, detail), ("Record finding", None)),
            "cancel_url": detail,
            "submit_label": "Record finding",
            "intro": "Record what the review found and the action to take. Name the record of "
            "the quality system that follows it up, if there is one.",
            "audit_note": "The finding is recorded in the audit trail.",
        },
        status=form_status(request, form),
    )


def _finding(pk):
    return get_object_or_404(
        ReviewFinding.objects.select_related("review", "review__reviewer", "account"), pk=pk
    )


def _finding_facts(finding):
    return [
        ("Finding", finding.label),
        ("What was found", cell(finding.description, wrap=True)),
        ("Action", cell(finding.action, wrap=True)),
        ("Quality system reference", finding.quality_reference),
        ("Due", day(finding.due_on)),
        ("Recorded", stamp(finding.recorded_at)),
    ]


@login_required
@require_http_methods(["GET", "POST"])
def finding_close(request, pk):
    require_role(request.user, *services.REVIEWERS)
    finding = _finding(pk)
    review = finding.review
    detail = review_url(review)
    form = CloseFindingForm(request.POST or None, initial={"expected_revision": finding.revision})
    return sign_page(
        request,
        form,
        title=f"Close finding {finding.label}",
        identifier=finding.label,
        meaning="closed",
        meaning_text="You sign that the action of this finding is done, as you describe.",
        button="Sign and close",
        facts=_finding_facts(finding),
        revision=finding.revision,
        cancel_url=detail,
        run=lambda d: services.close_finding(
            actor=request.user,
            pin=d["pin"],
            finding=finding,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
            closure=d["closure"],
        ),
        success=f"Finding {finding.label} closed.",
        success_url=detail,
        denial=services.close_denial(request.user, finding),
        crumbs=_crumbs((review.label, detail), (f"Close finding {finding.number}", None)),
    )


@login_required
@require_http_methods(["GET", "POST"])
def finding_withdraw(request, pk):
    require_role(request.user, *services.REVIEWERS)
    finding = _finding(pk)
    review = finding.review
    detail = review_url(review)
    if refusal := services.withdraw_finding_denial(request.user, finding):
        messages.warning(request, refusal)
        return redirect(detail)
    form = WithdrawForm(request.POST or None, initial={"expected_revision": finding.revision})
    if request.method == "POST" and form.is_valid():
        try:
            services.withdraw_finding(
                actor=request.user,
                finding=finding,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as exc:
            _form_errors(form, exc)
        except PermissionDenied as exc:
            messages.warning(request, str(exc))
            return redirect(detail)
        else:
            messages.success(request, f"Finding {finding.label} withdrawn.")
            return redirect(detail)
    return render(
        request,
        "catalog/form.html",
        {
            "page_title": f"Withdraw finding {finding.label}",
            "form": form,
            "crumbs": _crumbs((review.label, detail), (f"Withdraw finding {finding.number}", None)),
            "cancel_url": detail,
            "submit_label": "Withdraw finding",
            "submit_tone": "danger",
            "intro": "Withdraw a finding recorded in error. It stays in the record and no "
            "longer counts as a finding of the review.",
            "facts": _finding_facts(finding),
        },
        status=form_status(request, form),
    )


# --- Conclusion and cancellation ---------------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def review_conclude(request, pk):
    require_role(request.user, *services.REVIEWERS)
    review = _review(pk)
    detail = review_url(review)
    denial = services.conclusion_denial(request.user, review)
    evidence = reviews.gather(review) if not denial else None
    token = reviews.token(evidence) if evidence else ""
    form = ConcludeReviewForm(
        request.POST or None,
        review=review,
        initial={"expected_revision": review.revision, "token": token},
    )
    findings = reviews.active_findings(review)
    facts = [
        ("Review", f"{review.label} · {review.get_kind_display()} review"),
        ("Period", _period(review)),
        ("Procedure", review.procedure_ref),
        ("Findings", str(findings.count())),
        ("Open actions", str(findings.filter(state="open").count())),
    ]
    if evidence is not None:
        if refusals := services.conclusion_refusals(review, evidence):
            denial = " ".join(refusals)
        facts.append(("Evidence checksum", cell(reviews.checksum(evidence)[:16], code=True)))
    return sign_page(
        request,
        form,
        title=f"Conclude {review.label}",
        identifier=review.label,
        meaning="concluded",
        meaning_text="You conclude this review with the outcome you choose. Your signature "
        "freezes the evidence gathered now, with its SHA-256, the decisions and the findings.",
        button="Sign and conclude",
        facts=facts,
        revision=review.revision,
        cancel_url=detail,
        run=lambda d: services.conclude_review(
            actor=request.user,
            pin=d["pin"],
            review=review,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
            outcome=d["outcome"],
            summary=d["summary"],
            quality_records=d.get("quality_records", ""),
            next_due=d["next_due"],
            token=d["token"],
        ),
        success=f"{review.label} concluded.",
        success_url=detail,
        denial=denial,
        crumbs=_crumbs((review.label, detail), ("Conclude", None)),
    )


@login_required
@require_http_methods(["GET", "POST"])
def review_cancel(request, pk):
    require_role(request.user, *services.REVIEWERS)
    review = _review(pk)
    detail = review_url(review)
    if refusal := services.cancel_denial(request.user, review):
        messages.warning(request, refusal)
        return redirect(detail)
    form = WithdrawForm(request.POST or None, initial={"expected_revision": review.revision})
    form.fields["reason"].label = "Reason for cancelling"
    if request.method == "POST" and form.is_valid():
        try:
            services.cancel_review(
                actor=request.user,
                review=review,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as exc:
            _form_errors(form, exc)
        except PermissionDenied as exc:
            messages.warning(request, str(exc))
            return redirect(detail)
        else:
            messages.success(request, f"{review.label} cancelled.")
            return redirect(detail)
    return render(
        request,
        "catalog/form.html",
        {
            "page_title": f"Cancel review {review.label}",
            "form": form,
            "crumbs": _crumbs((review.label, detail), ("Cancel review", None)),
            "cancel_url": detail,
            "submit_label": "Cancel review",
            "submit_tone": "danger",
            "intro": "Cancel a review that will not be concluded, for example one opened for "
            "the wrong period. It stays in the record; open a new review to do it again.",
        },
        status=form_status(request, form),
    )
