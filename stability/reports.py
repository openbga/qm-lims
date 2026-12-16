"""What a stability report holds, read from the record when it is written. Nothing here writes;
``stability.services`` writes, signs and withdraws reports and sets summary review intervals.

A report of a study holds its protocol version, lot and container closure, how it was closed,
each pull with its state, every reviewed result by condition and time point with the acceptance
criterion it was judged against, the time points not yet tested or reviewed, the missed pulls
with their reasons, the investigations of its tests, the out-of-trend alerts raised by its
results with the evaluations that cover them, and the concluded shelf-life evaluations that use
it. A protocol summary holds the same for every study of the protocol code, whatever version.

The content is frozen with the report: it is never worked out again, so a result reviewed after
the report was written appears only in a later report. ``digest`` names the content exactly.
"""

import hashlib
import json
from datetime import date

from django.utils import timezone

from analytical.models import Investigation

from .evidence import CONFORMS, FAILS, study_results
from .models import Protocol, Pull, ShelfLifeEvaluation, StabilityReport, Study, SummarySchedule

SCHEMA = "oq.stability-report/1"
MAX_STUDIES = 60  # the most studies one summary holds


def digest(content):
    """SHA-256 of the content's canonical JSON."""
    text = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def _iso(value):
    return value.isoformat() if value else ""


def _closing(study):
    """(reason, signer) of the signature that closed the study, or ("", "")."""
    from core.models import ElectronicSignature

    if study.state == Study.State.ACTIVE:
        return "", ""
    signature = (
        ElectronicSignature.objects.filter(
            object_type=study._meta.label_lower, object_id=str(study.pk), meaning="approved"
        )
        .select_related("audit_event")
        .order_by("-signed_at", "-pk")
        .first()
    )
    if signature is None:
        return "", ""
    return signature.audit_event.reason, signature.signer_name


def _evidence(pull):
    """How a pull without tests of its own was tested, in words."""
    if pull.sample_id:
        return f"Sample {pull.sample.reference}, tested with the lot"
    if pull.external_sample_ref or pull.evidence_ref:
        return "External evidence: " + (pull.external_sample_ref or pull.evidence_ref)
    return ""


def _values(tests):
    return [
        {
            "test": test.pk,
            "reported": test.reportable_with_unit,
            "conforms": test.conforms is not False,
        }
        for test in tests
    ]


def _result(pull, row, open_investigations=()):
    """One test of a time point: its frozen result, or None when no result of it is reviewed.

    A reviewed result not decided yet (out of specification under an open investigation) is
    reported with its value, no outcome and the investigation named."""
    lineage = row["lineage"]
    spec = lineage[0].spec if lineage else None
    base = {
        "condition": pull.timepoint.condition.label,
        "timepoint": pull.timepoint.label,
        "interval_days": pull.timepoint.interval_days,
        "pull": pull.pk,
        "test_code": row["test_code"],
        "name": spec.name if spec else row["test_code"],
    }
    if row["outcome"] in (CONFORMS, FAILS) and row["tests"]:
        return {
            **base,
            "criterion": row["tests"][0].spec.acceptance,
            "outcome": row["outcome"],
            "values": _values(row["tests"]),
            "note": "",
        }
    if row["outcome"] == FAILS:
        # Decided without a reviewed result: a confirmed failure stands even so.
        not_completed = any(t.state == "not_completed" for t in lineage)
        return {
            **base,
            "criterion": spec.acceptance if spec else "",
            "outcome": FAILS,
            "values": [],
            "note": "Test not completed; readings outside the criterion confirmed"
            if not_completed
            else "Out of specification confirmed by its investigation; no reviewed result",
        }
    if row["outcome"] == "" and row["tests"]:
        ids = {test.pk for test in lineage}
        parents = {test.investigation_id for test in lineage}
        found = [
            inv.label for inv in open_investigations if inv.test_id in ids or inv.pk in parents
        ]
        return {
            **base,
            "criterion": row["tests"][0].spec.acceptance,
            "outcome": "",
            "values": _values(row["tests"]),
            "note": f"Under investigation: {', '.join(found)}" if found else "Not decided yet",
        }
    if row.get("not_judged"):
        return {
            **base,
            "criterion": spec.acceptance if spec else "",
            "outcome": "",
            "values": [],
            "note": "Not judged: its assay failed",
        }
    return None


def _pending_reason(pull, row=None):
    if pull.state == Pull.State.MISSED:
        return ""  # listed with the missed pulls
    if pull.state == Pull.State.SCHEDULED:
        return "Not pulled yet"
    if row is None:
        return "No test assigned" if pull.state == Pull.State.PULLED else ""
    if not row["lineage"]:
        return "No test assigned"
    return "Not yet reviewed"


def _trend_alerts(study, series_cache=None):
    """The out-of-trend alerts the study's results raised, with the evaluation covering each.

    ``series_cache`` keeps the charts' series by protocol code and container closure, so a
    summary reads each set of charts once rather than once per study."""
    from trending.models import Chart
    from trending.series import all_series

    key = (study.protocol.code, study.container_closure)
    cache = series_cache if series_cache is not None else {}
    if key not in cache:
        cache[key] = all_series(
            Chart.objects.filter(
                kind=Chart.Kind.STABILITY,
                protocol_code=study.protocol.code,
                container_closure=study.container_closure,
            )
        )
    found = []
    for series in cache[key]:
        for point in series.alerts:
            if point.test.pull_id is None or point.test.pull.study_id != study.pk:
                continue
            evaluation = point.covered.evaluation if point.covered else None
            found.append(
                {
                    "chart": series.chart.identifier,
                    "condition": series.chart.condition,
                    "test": point.test.pk,
                    "test_code": point.test.test_code,
                    "timepoint": point.test.pull.timepoint.label,
                    "reported": point.text,
                    "rules": [str(rule) for rule in point.rules],
                    "evaluation": evaluation.identifier if evaluation else "",
                    "evaluation_state": evaluation.get_state_display() if evaluation else "",
                    "evaluation_outcome": evaluation.get_outcome_display() if evaluation else "",
                }
            )
    return sorted(found, key=lambda item: (item["chart"], item["test"]))


def study_block(study, series_cache=None):
    """The frozen record of one study."""
    protocol = study.protocol
    pulls = list(
        study.pulls.select_related("timepoint__condition", "sample").order_by(
            "timepoint__condition_id", "timepoint__interval_days", "pk"
        )
    )
    tested = study_results(pulls)
    investigations = list(
        Investigation.objects.filter(test__pull__study=study).select_related("test").order_by("pk")
    )
    still_open = [inv for inv in investigations if inv.is_open]
    results, pending, missed, pull_rows = [], [], [], []
    for pull in pulls:
        timepoint = pull.timepoint
        pull_rows.append(
            {
                "pull": pull.pk,
                "condition": timepoint.condition.label,
                "timepoint": timepoint.label,
                "interval_days": timepoint.interval_days,
                "due": _iso(pull.due_date),
                "state": pull.get_state_display(),
                "pulled_on": _iso(pull.pulled_on),
                "outcome": pull.outcome,
                "evidence": "" if pull.pk in tested else _evidence(pull),
            }
        )
        if pull.state == Pull.State.MISSED:
            missed.append(
                {
                    "condition": timepoint.condition.label,
                    "timepoint": timepoint.label,
                    "due": _iso(pull.due_date),
                    "reason": pull.missed_reason,
                }
            )
        blockers, rows, _ = tested.get(pull.pk, ([], [], ""))
        where = {"condition": timepoint.condition.label, "timepoint": timepoint.label}
        if pull.pk not in tested:
            evidence = _evidence(pull)
            if pull.state == Pull.State.ACCEPTED:
                # Accepted on a sample tested with the lot or on external evidence: the time
                # point is reported as accepted on it, judged where the evidence is.
                results.append(
                    {
                        **where,
                        "interval_days": timepoint.interval_days,
                        "pull": pull.pk,
                        "test_code": "",
                        "name": "Every test of the time point",
                        "criterion": "In the linked evidence",
                        "outcome": pull.outcome,
                        "values": [],
                        "note": f"Accepted on {evidence[0].lower() + evidence[1:]}"
                        if evidence
                        else "Accepted",
                    }
                )
            elif pull.state == Pull.State.PULLED and evidence:
                # Linked to a sample or external evidence: pending until the pull is accepted.
                pending.append(
                    {**where, "test_code": "", "reason": f"Awaiting acceptance: {evidence}"}
                )
            elif reason := _pending_reason(pull):
                pending.append({**where, "test_code": "", "reason": reason})
            continue
        before = len(pending)
        for row in rows:
            frozen = _result(pull, row, still_open)
            if frozen is not None:
                results.append(frozen)
            undecided = frozen is not None and not frozen["outcome"] and frozen["values"]
            if (frozen is None or undecided) and pull.state != Pull.State.MISSED:
                reason = _pending_reason(pull, row)
                if frozen is not None and frozen["note"]:
                    reason = frozen["note"]
                pending.append({**where, "test_code": row["test_code"], "reason": reason})
        if pull.state == Pull.State.PULLED and len(pending) == before:
            # Every result decided, but the pull is not accepted: say what still holds it.
            reason = "Awaiting acceptance"
            if blockers:
                reason += ": " + " ".join(blockers)
            pending.append({**where, "test_code": "", "reason": reason[:500]})
    evaluations = (
        ShelfLifeEvaluation.objects.filter(
            study_links__study=study, state=ShelfLifeEvaluation.State.CONCLUDED
        )
        .order_by("concluded_at", "pk")
        .distinct()
    )
    reason, closed_by = _closing(study)
    conditions = []
    for condition in protocol.conditions.order_by("pk"):
        conditions.append({"label": condition.label, "setpoint": condition.setpoint})
    return {
        "study": study.identifier,
        "id": study.pk,
        "lot": study.lot.number,
        "lot_id": study.lot_id,
        "container_closure": study.container_closure,
        "packaging": study.packaging,
        "start_date": _iso(study.start_date),
        "state": study.state,
        "state_label": study.get_state_display(),
        "closed_at": _iso(study.closed_at),
        "closing_reason": reason,
        "closed_by": closed_by,
        "protocol": {
            "id": protocol.pk,
            "code": protocol.code,
            "version": protocol.version,
            "title": protocol.title,
            "product": protocol.product,
            "specification": protocol.specification.code if protocol.specification_id else "",
        },
        "conditions": conditions,
        "pulls": pull_rows,
        "results": results,
        "pending": pending,
        "missed": missed,
        "investigations": [
            {
                "id": inv.pk,
                "label": inv.label,
                "test": inv.test.pk,
                "test_code": inv.test.test_code,
                "trigger": inv.trigger,
                "phase": inv.get_phase_display(),
                "outcome": inv.get_outcome_display() if inv.outcome else "",
                "conclusion": inv.conclusion,
            }
            for inv in investigations
        ],
        "trend_alerts": _trend_alerts(study, series_cache),
        "shelf_life": [
            {
                "id": evaluation.pk,
                "identifier": evaluation.identifier,
                "title": evaluation.title,
                "outcome": evaluation.get_outcome_display(),
                "months": evaluation.shelf_life_months,
                "concluded_at": _iso(evaluation.concluded_at),
            }
            for evaluation in evaluations
        ],
    }


def summary_studies(protocol_code):
    return (
        Study.objects.filter(protocol__code=protocol_code)
        .select_related("protocol__specification", "lot")
        .order_by("start_date", "pk")
    )


def content_of(kind, *, study=None, protocol=None, studies=None):
    """The content a report of ``kind`` would hold now. Writing passes the summary's ``studies``
    it locked, so a study started meanwhile is not read without its lock."""
    if kind == StabilityReport.Kind.SUMMARY:
        if studies is None:
            studies = list(summary_studies(protocol.code)[: MAX_STUDIES + 1])
    else:
        studies = [study]
        protocol = study.protocol
    series_cache = {}
    return {
        "schema": SCHEMA,
        "kind": kind,
        "as_of": timezone.now().isoformat(),
        "protocol": {
            "id": protocol.pk,
            "code": protocol.code,
            "version": protocol.version,
            "title": protocol.title,
            "product": protocol.product,
        },
        "studies": [study_block(item, series_cache) for item in studies],
    }


def summary_protocol(protocol_code):
    """The approved version of the protocol code a summary is of: the one in force, else the
    latest superseded one. None when no version was ever approved (drafts and withdrawn drafts)."""
    versions = Protocol.objects.filter(
        code=protocol_code, state__in=(Protocol.State.APPROVED, Protocol.State.SUPERSEDED)
    )
    return (
        versions.filter(state=Protocol.State.APPROVED).order_by("-version").first()
        or versions.order_by("-version").first()
    )


# --- Periodic review of summaries ----------------------------------------------------------------


def schedule_of(protocol_code):
    """The summary review interval in force for the protocol code, or None."""
    return (
        SummarySchedule.objects.filter(protocol_code=protocol_code)
        .order_by("-set_at", "-pk")
        .first()
    )


def latest_summary(protocol_code):
    return (
        StabilityReport.objects.filter(
            protocol_code=protocol_code,
            kind=StabilityReport.Kind.SUMMARY,
            state=StabilityReport.State.SIGNED,
        )
        .order_by("-signed_at", "-pk")
        .first()
    )


def summary_due(protocol_code, schedule=None, latest=None):
    """The day the protocol's next summary review is due, or None when no interval is set.

    The first review is due on the day reviews were started (an interval set after none, or after
    one was cleared) when no summary has been signed; after that, the interval after the latest
    signed summary, but never before reviews started: a summary signed before reviews were
    stopped and started again does not make the restarted review overdue."""
    from .models import add_months

    schedule = schedule if schedule is not None else schedule_of(protocol_code)
    if schedule is None or schedule.interval_months is None:
        return None
    # Reviews started when the current run of intervals began: changing the interval does not
    # put the first review off, and clearing it ends the run.
    started = schedule.set_at
    for earlier in SummarySchedule.objects.filter(
        protocol_code=protocol_code, set_at__lt=schedule.set_at
    ).order_by("-set_at", "-pk"):
        if earlier.interval_months is None:
            break
        started = earlier.set_at
    started = timezone.localdate(started)
    latest = latest if latest is not None else latest_summary(protocol_code)
    if latest is None:
        return started
    return max(add_months(timezone.localdate(latest.signed_at), schedule.interval_months), started)


def summaries_due(until: date | None = None):
    """[(protocol, due day, latest signed summary or None, awaiting summary or None)] for every
    protocol code with a review interval, due by ``until`` when given, earliest first."""
    codes = SummarySchedule.objects.values_list("protocol_code", flat=True).distinct()
    found = []
    for code in sorted(set(codes)):
        schedule = schedule_of(code)
        latest = latest_summary(code)
        due = summary_due(code, schedule, latest)
        if due is None or (until is not None and due > until):
            continue
        protocol = summary_protocol(code)
        if protocol is None:
            continue
        awaiting = StabilityReport.objects.filter(
            protocol_code=code,
            kind=StabilityReport.Kind.SUMMARY,
            state=StabilityReport.State.AWAITING,
        ).first()
        found.append((protocol, due, latest, awaiting))
    return sorted(found, key=lambda item: (item[1], item[0].code))
