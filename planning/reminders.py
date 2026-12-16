"""Reminders: the calibrations, stability pulls, stability summary reviews, reagent or standard
lots, qualifications, proficiency testing results and scheduled monitoring samples that fall due
within a window of days, and the out-of-trend alerts no evaluation covers yet, the monitoring
excursions and monitoring trend alerts no investigation covers yet, the scheduled monitoring
samples missed with no reason recorded, the open tests that must start before their sample's
holding time ends (or whose holding time has ended), the reagent, standard and solution lots low
in stock, the stock items to reorder, the consumable lots reaching their expiry date, and the
periodic reviews and their findings falling due (shown only to the people who read periodic
reviews), read from the same queries as their lists.
Nothing is stored or sent: the page lists what is due, and each row opens the record that
resolves it."""

from dataclasses import dataclass
from datetime import date, timedelta

from django.db.models import Count, DateField, Exists, ExpressionWrapper, OuterRef, Q, Subquery
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import npgettext, pgettext, pgettext_lazy

from catalog.models import ProficiencyParticipation
from catalog.units import plain
from core.display import display_day, display_number
from laboratory.check_status import current_plans
from laboratory.eligibility import equipment_queryset
from laboratory.models import Calibration, Equipment, Qualification, ReagentLot
from stability.models import Pull, Study
from stability.views import _with_windows

KINDS = {
    "instrument_check": pgettext_lazy("Planning reminder kind", "Instrument check"),
    "calibration": pgettext_lazy("Planning reminder kind", "Calibration"),
    "pull": pgettext_lazy("Planning reminder kind", "Stability pull"),
    "enrolment": pgettext_lazy("Planning reminder kind", "Yearly stability enrolment"),
    "stability_summary": pgettext_lazy("Planning reminder kind", "Stability summary review"),
    "reagent": pgettext_lazy("Planning reminder kind", "Reagent or standard"),
    "qualification": pgettext_lazy("Planning reminder kind", "Qualification"),
    "supplier_reconfirmation": pgettext_lazy("Planning reminder kind", "Supplier reconfirmation"),
    "proficiency": pgettext_lazy("Planning reminder kind", "Proficiency testing"),
    "trend": pgettext_lazy("Planning reminder kind", "Out-of-trend alert"),
    "monitoring": pgettext_lazy("Planning reminder kind", "Monitoring excursion"),
    "monitoring_trend": pgettext_lazy("Planning reminder kind", "Monitoring trend alert"),
    "sampling": pgettext_lazy("Planning reminder kind", "Monitoring sample"),
    "periodic_review": pgettext_lazy("Planning reminder kind", "Periodic review"),
    "holding": pgettext_lazy("Planning reminder kind", "Sample holding time"),
    "stock": pgettext_lazy("Planning reminder kind", "Low stock"),
    "reorder": pgettext_lazy("Planning reminder kind", "Stock to reorder"),
    "consumable": pgettext_lazy("Planning reminder kind", "Consumable"),
}
# Kinds shown only to people who may read the records they open (planning's readers are wider).
RESTRICTED = {"periodic_review": ("quality", "auditor", "admin")}


@dataclass(frozen=True)
class Reminder:
    kind: str
    on: date | None  # due date (unset only for a first review on an oversight dashboard)
    label: str
    detail: str
    href: str
    status: str
    tone: str

    @property
    def kind_label(self):
        return KINDS[self.kind]


def _status(due, today):
    """Choose the plural using the count, then substitute the display value."""
    days = (due - today).days
    if days < 0:
        text = npgettext(
            "Planning reminder", "Overdue by %(days)s day", "Overdue by %(days)s days", -days
        )
        return text % {"days": display_number(-days)}, "danger"
    if days == 0:
        return pgettext("Planning reminder", "Due today"), "warning"
    text = npgettext("Planning reminder", "Due in %(days)s day", "Due in %(days)s days", days)
    return text % {"days": display_number(days)}, "warning" if days <= 7 else "neutral"


def _expires_in(days):
    return npgettext(
        "Planning reminder", "Expires in %(days)s day", "Expires in %(days)s days", days
    ) % {"days": display_number(days)}


def _until(last):
    return pgettext("Planning reminder", "Due now, until %(date)s") % {"date": display_day(last)}


def _period(period):
    if period.start == period.last:
        return display_day(period.start)
    return pgettext("Reminder period", "%(start)s to %(end)s") % {
        "start": display_day(period.start),
        "end": display_day(period.last),
    }


def _instrument_checks(today, until):
    plans = current_plans().filter(equipment__state=Equipment.State.IN_SERVICE, due_on__lte=today)
    for plan in plans.select_related("equipment"):
        item = plan.equipment
        status, tone = _status(plan.due_on, today)
        yield Reminder(
            "instrument_check",
            plan.due_on,
            f"{item.asset_id} · {item.description}",
            pgettext("Planning reminder", "Check required before use")
            if plan.blocks_use
            else pgettext("Planning reminder", "Check due, use allowed by the check plan"),
            reverse("laboratory:equipment_detail", args=[item.pk]),
            status,
            tone,
        )


def _calibrations(today, until):
    """In-service equipment whose latest counting calibration passed and runs out by
    ``until``, overdue ones included. Unlike the Equipment list's Due soon, equipment that is not
    qualified is included: its calibration still falls due. Equipment never calibrated or whose
    latest calibration failed has no due date and no reminder (Equipment list: Not calibrated or
    qualified)."""
    in_service = equipment_queryset(today).filter(
        state=Equipment.State.IN_SERVICE, last_outcome=Calibration.Outcome.PASS
    )
    for item in in_service.filter(last_due__lte=until).order_by("last_due", "asset_id"):
        status, tone = _status(item.last_due, today)
        yield Reminder(
            "calibration",
            item.last_due,
            f"{item.asset_id} · {item.description}",
            pgettext("Planning reminder", "Calibration valid until %(date)s")
            % {"date": display_day(item.last_due)},
            reverse("laboratory:equipment_detail", args=[item.pk]),
            status,
            tone,
        )


def _pulls(today, until):
    """Scheduled pulls of active studies whose window opens by ``until``: upcoming, due now and
    overdue (the Stability pulls list's filters)."""
    pulls = _with_windows(
        Pull.objects.filter(state=Pull.State.SCHEDULED, study__state=Study.State.ACTIVE)
    ).select_related("study", "timepoint__condition")
    for pull in pulls.filter(opens__lte=until).order_by("due_date", "pk"):
        opens, closes = pull.window
        if today > closes:
            status, tone = (
                pgettext("Planning reminder", "Overdue: window closed %(date)s")
                % {"date": display_day(closes)},
                "danger",
            )
        elif today >= opens:
            status, tone = _until(closes), "warning"
        else:
            days = (opens - today).days
            status = npgettext(
                "Planning reminder",
                "Window opens in %(days)s day",
                "Window opens in %(days)s days",
                days,
            ) % {"days": display_number(days)}
            tone = "neutral"
        yield Reminder(
            "pull",
            pull.due_date,
            pull.label,
            pgettext("Planning reminder", "Due %(due)s, window %(start)s to %(end)s")
            % {
                "due": display_day(pull.due_date),
                "start": display_day(opens),
                "end": display_day(closes),
            },
            reverse("stability:pull_detail", args=[pull.pk]),
            status,
            tone,
        )


def _reagents(today, until):
    """Released lots whose last day of use falls from today to ``until``."""
    lots = ReagentLot.objects.filter(
        state=ReagentLot.State.RELEASED,
        used_up_at__isnull=True,
        last_use_on__gte=today,
        last_use_on__lte=until,
    )
    for lot in lots.order_by("last_use_on", "identifier"):
        days = (lot.last_use_on - today).days
        status = pgettext("Planning reminder", "Expires today") if days == 0 else _expires_in(days)
        yield Reminder(
            "reagent",
            lot.last_use_on,
            f"{lot.identifier} · {lot.name}",
            pgettext("Planning reminder", "%(kind)s, lot %(lot)s, last day of use %(date)s")
            % {
                "kind": lot.get_kind_display(),
                "lot": lot.lot_number,
                "date": display_day(lot.last_use_on),
            },
            reverse("laboratory:reagent_detail", args=[lot.pk]),
            status,
            "warning" if days <= 7 else "neutral",
        )


def renewed(subject):
    """An approved, unrevoked qualification of the same person or instrument (``subject``:
    "user" or "equipment"), for the same activity (any case) and work, that takes over by the
    day after this one's last valid day and runs past it: once it exists, this one needs no
    reminder."""
    day_after = ExpressionWrapper(
        OuterRef("valid_until") + timedelta(days=1), output_field=DateField()
    )
    return Qualification.objects.filter(
        **{subject: OuterRef(subject)},
        state=Qualification.State.APPROVED,
        activity__iexact=OuterRef("activity"),
        work=OuterRef("work"),
        valid_until__gt=OuterRef("valid_until"),
        valid_from__lte=day_after,
    ).exclude(pk=OuterRef("pk"))


def expiring_qualifications(today, until):
    """Approved qualifications in effect today whose last valid day falls from today to
    ``until`` and that no approved renewal follows. A revoked one is not reminded of, nor one of
    an inactive account or of equipment out of service (as calibrations are reminded of only
    for equipment in service)."""
    return (
        Qualification.objects.filter(
            Q(user__is_active=True) | Q(equipment__state=Equipment.State.IN_SERVICE),
            state=Qualification.State.APPROVED,
            valid_from__lte=today,
            valid_until__gte=today,
            valid_until__lte=until,
        )
        .alias(renewed=Exists(renewed("user")) | Exists(renewed("equipment")))
        .filter(renewed=False)
        .select_related("user", "equipment")
    )


def _qualifications(today, until):
    for item in expiring_qualifications(today, until).order_by("valid_until", "activity", "pk"):
        days = (item.valid_until - today).days
        status = (
            pgettext("Planning reminder", "Last valid day today")
            if days == 0
            else _expires_in(days)
        )
        subject = (
            (item.user.get_full_name() or item.user.get_username())
            if item.user_id
            else item.equipment.asset_id
        )
        purpose = item.get_work_display().lower() if item.user_id else "intended use"
        yield Reminder(
            "qualification",
            item.valid_until,
            f"QUAL-{item.pk} · {item.activity}",
            pgettext("Planning reminder", "%(subject)s, %(purpose)s, valid until %(date)s")
            % {"subject": subject, "purpose": purpose, "date": display_day(item.valid_until)},
            reverse("laboratory:qualification_detail", args=[item.pk]),
            status,
            "warning" if days <= 7 else "neutral",
        )


def _supplier_reconfirmations(today, until):
    """Only elapsed month intervals. Do not load lots or per-qualification histories here."""
    from suppliers.intervals import months_after
    from suppliers.models import Reconfirmation, SupplierQualification

    confirmed = Reconfirmation.objects.filter(qualification_id=OuterRef("pk"), state="confirmed")
    qualifications = (
        SupplierQualification.objects.filter(state="approved", every_months__isnull=False)
        .select_related("material", "supplier")
        .annotate(
            last_comparison=Subquery(confirmed.order_by("-signed_at").values("signed_at")[:1]),
            confirmations=Count("reconfirmations", filter=Q(reconfirmations__state="confirmed")),
        )
    )
    for item in qualifications:
        if item.confirmations < (item.initial_lots or 0):
            continue
        anchor = (
            timezone.localdate(item.last_comparison) if item.last_comparison else item.valid_from
        )
        due = months_after(anchor, item.every_months)
        if due and due <= min(today, item.valid_until):
            yield Reminder(
                "supplier_reconfirmation",
                due,
                f"{item.label} · {item.supplier.code}",
                pgettext(
                    "Planning reminder", "%(material)s · compare %(tests)s with the certificate"
                )
                % {"material": item.material.code, "tests": ", ".join(item.test_codes)},
                reverse("suppliers:qualification_detail", args=[item.pk]),
                *_status(due, today),
            )


def _proficiency(today, until):
    """Open participations whose results are due by ``until`` and are not reported yet, overdue
    ones included: they stay listed until the report is recorded or the participation is
    cancelled."""
    planned = ProficiencyParticipation.objects.filter(
        state=ProficiencyParticipation.State.OPEN,
        reported_on__isnull=True,
        results_due__lte=until,
    ).select_related("method")
    for item in planned.order_by("results_due", "pk"):
        status, tone = _status(item.results_due, today)
        yield Reminder(
            "proficiency",
            item.results_due,
            f"{item.identifier} · {item.method.code}",
            pgettext("Planning reminder", "%(provider)s, %(round)s: results due %(date)s")
            % {
                "provider": item.provider,
                "round": item.round_ref,
                "date": display_day(item.results_due),
            },
            reverse("catalog:proficiency_detail", args=[item.pk]),
            status,
            tone,
        )


def _trend_alerts(today, until):
    """Results that raised an out-of-trend alert no evaluation covers yet, whatever the window:
    like an overdue item, an alert stays listed until quality evaluates it. Dated by the day its
    review was signed (a result of media performance: the day its check was recorded)."""
    from trending.series import all_series, broken_text

    for series in all_series():
        chart = series.chart
        for point in series.open_alerts:
            if chart.is_stability:
                where = (
                    f"{chart.name} at {chart.condition} of {chart.protocol_code}, study "
                    f"{point.study.identifier} at {point.pull.timepoint.label}"
                )
            elif chart.is_media:
                where = (
                    f"{chart.name} of {chart.strain_text} on {chart.medium}, lot "
                    f"{point.lot.identifier} read {display_day(point.read_on)}"
                )
            else:
                where = f"{chart.name} of {chart.material.code}, lot {point.test.lot.number}"
            value = f"{point.text} {chart.unit}".strip()
            result = point.lot.identifier if chart.is_media else point.test.label
            yield Reminder(
                "trend",
                timezone.localtime(point.reviewed_at).date(),
                f"{chart.identifier} · {result}",
                f"{where}: {value}. {broken_text(point)}",
                reverse("trending:chart_detail", args=[chart.pk]),
                pgettext("Planning reminder", "Not evaluated"),
                "danger",
            )


def _excursions(today, until):
    """Monitoring readings beyond an alert level or an action limit that no investigation covers
    yet, whatever the window: like an overdue item, an excursion stays listed until quality
    opens an investigation of it. Dated by the day its sample was taken."""
    from monitoring.services import open_excursions

    for reading in open_excursions().order_by("sample__taken_at", "pk"):
        sample = reading.sample
        line = reading.line
        action = reading.level == "action"
        yield Reminder(
            "monitoring",
            timezone.localtime(sample.taken_at).date(),
            f"{sample.point.code} · {sample.identifier}",
            f"{line.name} at {sample.point.area}: {reading.qualifier}{plain(reading.value)} "
            f"{line.unit}, beyond the {'action limit' if action else 'alert level'}.",
            reverse("monitoring:sample_detail", args=[sample.pk]),
            pgettext("Planning reminder", "Not investigated"),
            "danger" if action else "warning",
        )


def _monitoring_trends(today, until):
    """Monitoring readings that broke a trend rule of their limits version and that no
    investigation covers yet, whatever the window: like an excursion, a trend alert stays listed
    until quality opens an investigation of it. Dated by the day its sample was taken."""
    from monitoring.models import Reading
    from monitoring.trends import open_alerts

    found = open_alerts()
    readings = (
        Reading.objects.filter(pk__in=list(found))
        .select_related("sample__point", "line")
        .order_by("sample__taken_at", "pk")
    )
    for reading in readings:
        sample = reading.sample
        yield Reminder(
            "monitoring_trend",
            timezone.localtime(sample.taken_at).date(),
            f"{sample.point.code} · {sample.identifier}",
            f"{reading.line.name} at {sample.point.area}: {reading.qualifier}"
            f"{plain(reading.value)} {reading.line.unit}. {found[reading.pk].text}.",
            reverse("monitoring:sample_detail", args=[sample.pk]),
            pgettext("Planning reminder", "Not investigated"),
            "warning",
        )


def _scheduled_samples(today, until):
    """Scheduled monitoring samples: the sample of each schedule in use due now, or its next
    one when that period starts by ``until``; and, whatever the window, each period that ended
    with no sample and no reason recorded, even of a schedule since ended: like an overdue item,
    a missed sample stays listed until someone records why. Dated by the period's first day."""
    from monitoring.models import Schedule
    from monitoring.schedules import frequency_text, standings

    schedules = Schedule.objects.select_related("point")
    for found in standings(schedules, today).values():
        schedule = found.schedule
        point = schedule.point
        label = f"{point.code} · {schedule.identifier}"
        what = (
            f"{frequency_text(schedule)}, {schedule.get_occupancy_display().lower()}, at "
            f"{point.area}"
        )
        href = reverse("monitoring:schedule_detail", args=[schedule.pk])
        for period in found.unexplained:
            yield Reminder(
                "sampling",
                period.start,
                label,
                pgettext("Planning reminder", "%(schedule)s: no sample in %(period)s.")
                % {"schedule": what, "period": _period(period)},
                href,
                pgettext("Planning reminder", "Missed, no reason recorded"),
                "danger",
            )
        period = found.next_due
        if period is None or period.start > until:
            continue
        if found.due:
            last = period.last
            status = pgettext("Planning reminder", "Due today") if last == today else _until(last)
            tone = "warning"
        else:
            status = pgettext("Planning reminder", "Due from %(date)s") % {
                "date": display_day(period.start)
            }
            tone = "neutral"
        yield Reminder(
            "sampling",
            period.start,
            label,
            pgettext("Planning reminder", "%(schedule)s: one sample in %(period)s.")
            % {"schedule": what, "period": _period(period)},
            href,
            status,
            tone,
        )


def _holding_times(today, until):
    """Open tests whose method version states a sample holding time and on which testing has
    not started, when the holding time ends by the end of ``until`` or has ended: dated by the
    day it ends. A test whose requirement a supplier's result stands in for takes no work and is
    left out."""
    from analytical import holding

    now = timezone.now()
    for test, held in holding.awaiting_start():
        ends = timezone.localdate(held.start_by)
        if ends > until:
            continue
        status, tone = held.status(test.state, now)
        material = test.material_text
        yield Reminder(
            "holding",
            ends,
            f"{test.label} · {test.test_code}",
            f"{material[:1].upper()}{material[1:]}: start testing within {held.time.text} of "
            f"sampling ({held.held_from_text}), by {holding.when(held.start_by)}",
            reverse("analytical:test_detail", args=[test.pk]),
            status,
            tone,
        )


def _low_stock(today, until):
    """Lots neither rejected nor used up whose stock is at or below their reminder level, dated
    today: what is left now is what is low."""
    from laboratory.eligibility import low_in_stock
    from laboratory.stock import quantity_text

    for lot in low_in_stock(ReagentLot.objects.all()).order_by("identifier", "pk"):
        yield Reminder(
            "stock",
            today,
            f"{lot.identifier} · {lot.name}",
            f"{lot.get_kind_display()}, lot {lot.lot_number}: "
            f"{quantity_text(lot.stock_left, lot.stock_unit)} left, reminder at "
            f"{quantity_text(lot.stock_reminder, lot.stock_unit)}",
            reverse("laboratory:reagent_detail", args=[lot.pk]),
            pgettext("Planning reminder", "Low in stock"),
            "warning",
        )


def _reorder(today, until):
    """Stock items with a reorder level at or below it across their lots, dated today: what is
    in stock now is what is low."""
    from laboratory.stock_items import items_to_reorder, left_out_text, level_text, stock_text

    for item, held in items_to_reorder(today):
        left_out = left_out_text(held)
        yield Reminder(
            "reorder",
            today,
            f"{item.code} · {item.name}",
            f"{item.get_kind_display()}: {stock_text(item, held)} in stock, reorder at "
            f"{level_text(item)}" + (f"; lots not added: {left_out}" if left_out else ""),
            reverse("laboratory:stock_item_detail", args=[item.pk]),
            pgettext("Planning reminder", "Reorder"),
            "warning",
        )


def _consumables(today, until):
    """Consumable lots not used up whose expiry date falls from today to ``until``: once it has
    passed they are not used, and the Consumables list's expiry filter shows them."""
    from laboratory.consumables import expiring_lots

    for lot in expiring_lots(today, until).order_by("expiry_date", "identifier"):
        days = (lot.expiry_date - today).days
        yield Reminder(
            "consumable",
            lot.expiry_date,
            f"{lot.identifier} · {lot.item.name}",
            (
                pgettext(
                    "Planning reminder", "Consumable, supplier lot %(lot)s, expiry date %(date)s"
                )
                % {"lot": lot.lot_number, "date": display_day(lot.expiry_date)}
                if lot.lot_number
                else pgettext("Planning reminder", "Consumable, expiry date %(date)s")
                % {"date": display_day(lot.expiry_date)}
            ),
            reverse("laboratory:consumable_detail", args=[lot.pk]),
            pgettext("Planning reminder", "Expires today") if days == 0 else _expires_in(days),
            "warning" if days <= 7 else "neutral",
        )


def next_periodic_reviews(today, until=None, *, include_first_open=False):
    """The next due review of each kind, linked to its open successor when there is one.

    Reminders supplies its window. Oversight can show every due date and first reviews already
    in progress, where no prior conclusion has supplied a due date.
    """
    from validation.models import PeriodicReview

    for kind, label in PeriodicReview.Kind.choices:
        latest = (
            PeriodicReview.objects.filter(kind=kind, state=PeriodicReview.State.CONCLUDED)
            .order_by("-concluded_at", "-pk")
            .first()
        )
        if latest is None and not include_first_open:
            continue
        if latest is not None and until is not None and latest.next_due > until:
            continue
        open_reviews = PeriodicReview.objects.filter(kind=kind, state=PeriodicReview.State.OPEN)
        if latest is not None:
            open_reviews = open_reviews.filter(opened_at__gt=latest.concluded_at)
        ongoing = open_reviews.order_by("pk").first()
        if latest is None and ongoing is None:
            continue

        due = latest.next_due if latest is not None else None
        detail = (
            pgettext(
                "Planning reminder",
                "Next %(kind)s review after %(review)s (%(start)s to %(end)s), due %(due)s",
            )
            % {
                "kind": label.lower(),
                "review": latest.label,
                "start": display_day(latest.period_start),
                "end": display_day(latest.period_end),
                "due": display_day(due),
            }
            if latest is not None
            else ""
        )
        if ongoing is not None:
            status = pgettext("Planning reminder", "In progress: %(review)s") % {
                "review": ongoing.label
            }
            tone, target = "neutral", ongoing
        else:
            (status, tone), target = _status(due, today), latest
        yield Reminder(
            "periodic_review",
            due,
            f"{label} review",
            detail,
            reverse("validation:review_detail", args=[target.pk]),
            status,
            tone,
        )


def _periodic_reviews(today, until):
    """Scheduled reviews and open findings of reviews whose action falls due by ``until``."""
    from validation.models import ReviewFinding

    yield from next_periodic_reviews(today, until)
    findings = (
        ReviewFinding.objects.filter(state="open", due_on__lte=until)
        .exclude(review__state="cancelled")
        .select_related("review")
        .order_by("due_on", "review_id", "number")
    )
    for finding in findings:
        status, tone = _status(finding.due_on, today)
        description = finding.description
        if len(description) > 120:
            description = description[:119] + "…"
        yield Reminder(
            "periodic_review",
            finding.due_on,
            f"Finding {finding.label}",
            f"{finding.review.get_kind_display()} review: {description}",
            reverse("validation:review_detail", args=[finding.review_id]),
            status,
            tone,
        )


def _enrolment(today, until):
    """Short lines are actionable throughout their year, then overdue until covered."""
    from stability.programme import programme

    for line in programme(today).lines:
        if line.outstanding:
            yield Reminder(
                "enrolment",
                date(line.year, 12, 31) if line.year < today.year else today,
                f"{line.protocol.code} · {line.year} · {line.packaging}",
                (
                    pgettext(
                        "Planning reminder",
                        "%(material)s · %(total)s of %(required)s lots. %(note)s",
                    )
                    % {
                        "material": line.protocol.material,
                        "total": display_number(line.total),
                        "required": display_number(line.required),
                        "note": line.note,
                    }
                ).strip(),
                reverse("stability:enrolment", args=[line.protocol.pk, line.year, line.position]),
                line.status,
                line.tone,
            )


def _stability_summaries(today, until):
    """Protocols whose summary review is due by ``until``: the day reviews started while no
    summary is signed, then the interval after the latest signed summary, never before the day
    reviews started (stability.reports.summary_due)."""
    from stability.reports import summaries_due

    for protocol, due, latest, awaiting in summaries_due(until):
        (status, tone) = _status(due, today)
        if awaiting is not None:
            # Still due until the summary is signed: keep how due it is, name what awaits.
            status = pgettext("Planning reminder", "%(status)s · %(report)s awaits signature") % {
                "status": status,
                "report": awaiting.identifier,
            }
            href = reverse("stability:report_detail", args=[awaiting.pk])
        else:
            href = reverse("stability:protocol_detail", args=[protocol.pk])
        detail = (
            pgettext("Planning reminder", "%(product)s · after %(report)s signed %(date)s")
            % {
                "product": protocol.product,
                "report": latest.identifier,
                "date": display_day(timezone.localdate(latest.signed_at)),
            }
            if latest is not None
            else pgettext("Planning reminder", "%(product)s · no summary signed yet")
            % {"product": protocol.product}
        )
        yield Reminder(
            "stability_summary",
            due,
            pgettext("Planning reminder", "Summary of %(protocol)s") % {"protocol": protocol.code},
            detail,
            href,
            status,
            tone,
        )


SOURCES = {
    "instrument_check": _instrument_checks,
    "calibration": _calibrations,
    "pull": _pulls,
    "enrolment": _enrolment,
    "stability_summary": _stability_summaries,
    "reagent": _reagents,
    "qualification": _qualifications,
    "supplier_reconfirmation": _supplier_reconfirmations,
    "proficiency": _proficiency,
    "trend": _trend_alerts,
    "monitoring": _excursions,
    "monitoring_trend": _monitoring_trends,
    "sampling": _scheduled_samples,
    "periodic_review": _periodic_reviews,
    "holding": _holding_times,
    "stock": _low_stock,
    "reorder": _reorder,
    "consumable": _consumables,
}


def shown_kinds(user):
    """The kinds this person sees: a restricted kind only with one of its roles."""
    held = set(user.groups.values_list("name", flat=True))
    return [key for key in SOURCES if key not in RESTRICTED or held & set(RESTRICTED[key])]


def reminders(today, within, kind="", user=None):
    """Every reminder due by ``today + within`` days, earliest first, of the kinds ``user`` sees;
    without a user, only the kinds anyone who reads planning sees."""
    until = today + timedelta(days=within)
    # A dashboard queue asks for a single kind. Only a restricted kind needs
    # the reader's roles. A request for all kinds still checks every restriction.
    if kind and kind not in RESTRICTED:
        allowed = [kind]
    elif user is not None:
        allowed = shown_kinds(user)
    else:
        allowed = [k for k in SOURCES if k not in RESTRICTED]
    found = []
    for key, source in SOURCES.items():
        if key in allowed and (not kind or kind == key):
            found.extend(source(today, until))
    return sorted(found, key=lambda r: (r.on, list(SOURCES).index(r.kind), r.label))


def expired_reagents(today):
    """Released lots not used up and past their last day of use (they need no reminder: the Reagents
    list's Released but expired filter shows them)."""
    return ReagentLot.objects.filter(
        state=ReagentLot.State.RELEASED, used_up_at__isnull=True, last_use_on__lt=today
    )
