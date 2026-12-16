"""Data for the periodic product review of one material over a period: what the laboratory's
records hold about its lots, their results, investigations, stability results, out-of-trend
alerts, shelf-life conclusions, signed stability reports, the changes to its specifications,
methods and sampling plans, certificates, impact assessments and reassessments. Read-only and
derived from the record, so it needs no table of its own and can never disagree with it.

A lot is in the review when it is of the material and was recorded in the system (received) or
decided (released, rejected or cancelled) in the period. It is of the material when its current
requirement assignment names the material; a lot never assigned is matched by the material it was
received as (the material's code or name). Every test of a lot in the review, and the supplier
results proposed in place of its tests, are listed whatever their state; the statistics by test
count the reviewed results of lot testing only. Other records count by their own dates, whatever
lot they belong to: stability results and out-of-trend alerts by the review of the result,
stability investigations by their opening or closing, shelf-life evaluations by their conclusion,
stability reports by their signature, versions of specifications, methods and sampling plans by
their approval, start or end, and reassessments (with their tests and investigations) by their
start or decision. Certificates and
impact assessments are listed when they name a lot in the review or a result listed.
Yearly stability enrolment gives the current position for each manufacture year the period
touches, including late starts. Those rows do not change the lots or test statistics above.

The review reads the record; it does not judge it. Complaints, returns, recalls, deviations and
corrective actions, changes to the manufacturing process, marketing authorisation variations and
the qualification of plant equipment and utilities are kept in the quality system, not here, and
the package says so.

The package is a ZIP file with one CSV file per table, a README, a manifest and a SHA256SUMS
list, read in one repeatable-read, read-only transaction. Exporting it writes one audit event,
after the package is built.
"""

import csv
import hashlib
import io
import json
import re
import tempfile
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext

from django.conf import settings
from django.db import transaction
from django.db.models import CharField, OuterRef, Q, Subquery
from django.db.models.functions import Cast
from django.utils import timezone

from analytical.models import AnalyticalTest, Investigation
from catalog.models import (
    Material,
    MethodRevision,
    SpecificationRevision,
    SpecificationTest,
    Stage,
)
from catalog.units import plain
from core.audit import record_event
from core.exports import csv_cell
from core.models import ElectronicSignature
from core.services import AUDIT_READ_ROLES, require_role
from quality.models import Lot, LotReceipt, LotState, Reassessment
from sampling.models import LotAssignment, SamplingPlanRevision

from .models import Chart
from .rules import figure_places
from .series import all_series, broken_text

SCHEMA = "oq.product-review-data/1"
# The package names the people who recorded and reviewed each result and is recorded in the
# audit trail, so it needs the roles that read the trail, as the export of a lot's record does.
REVIEW_ROLES = tuple(sorted(AUDIT_READ_ROLES))
EXPORT_ACTION = "material.review_data_exported"
PURPOSE_MAX = 500
MAX_PERIOD_DAYS = 1096  # three years: a review normally covers one
SPOOL_MEMORY = 8 * 1024 * 1024
TEST_TYPE = AnalyticalTest._meta.label_lower
LOT_TYPE = Lot._meta.label_lower
DECISIONS = {"approved": "Released", "rejected": "Rejected", "cancelled": "Cancelled"}
REVIEWED = "reviewed"  # the meaning of a test's review signature (analytical.services)
APPROVED = "approved"  # the meaning of a version's approval signature

NOT_HELD = (
    "Complaints, quality-related returns and recalls, and their investigations",
    "Deviations and nonconformances other than the laboratory's investigations and impact "
    "assessments, and the effectiveness of corrective and preventive actions",
    "Changes to the manufacturing process, and marketing authorisation variations and "
    "post-marketing commitments",
    "The qualification status of plant equipment and utilities, such as HVAC, water and "
    "compressed gases",
    "Contractual arrangements, and the review's own evaluation, conclusions and actions",
)


class ExportError(Exception):
    pass


def require_reader(actor):
    require_role(actor, *REVIEW_ROLES)


# --- Period -----------------------------------------------------------------------------------


def default_period(today):
    """The twelve months ending today: from the day after the same date a year earlier."""
    try:
        year_ago = today.replace(year=today.year - 1)
    except ValueError:  # 29 February
        year_ago = today.replace(year=today.year - 1, day=28)
    return year_ago + timedelta(days=1), today


def year_from(start):
    """The last day of the twelve months that begin on ``start``."""
    try:
        return start.replace(year=start.year + 1) - timedelta(days=1)
    except ValueError:  # from 29 February: to 28 February
        return start.replace(year=start.year + 1, day=28)


def period_bounds(start, end):
    """The aware datetimes of the local days ``start`` to ``end`` inclusive: [since, until)."""
    zone = timezone.get_current_timezone()
    return (
        timezone.make_aware(datetime.combine(start, time.min), zone),
        timezone.make_aware(datetime.combine(end + timedelta(days=1), time.min), zone),
    )


# --- Cells --------------------------------------------------------------------------------------


def moment(value):
    """A moment as the review shows it: the local date and time, to the minute."""
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M") if value else ""


def day(value):
    return value.isoformat() if value else ""


def number(value):
    return plain(value) if value is not None else ""


def yes_no(value):
    return "" if value is None else ("Yes" if value else "No")


def label(choices, value):
    return dict(choices).get(value, value or "")


# --- Tables -------------------------------------------------------------------------------------


@dataclass
class Table:
    key: str
    filename: str
    title: str
    description: str
    columns: list  # [(key, heading)]
    rows: list = field(default_factory=list)  # [{key: value}]

    @property
    def count(self):
        return len(self.rows)

    def csv(self):
        """The table as CSV text in UTF-8 with a byte order mark, so spreadsheets read units and
        names correctly. A number stays a number; a text cell a spreadsheet would read as a
        formula is made plain text (core.exports)."""
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\r\n")
        writer.writerow([heading for _, heading in self.columns])
        for row in self.rows:
            writer.writerow([_cell(row.get(key)) for key, _ in self.columns])
        return "\ufeff" + buffer.getvalue()


NUMERIC_TEXT = re.compile(r"^-?\d+(\.\d+)?$")


def _cell(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return yes_no(value)
    if isinstance(value, (int, Decimal)):
        return str(value)
    text = str(value)
    # A plain decimal number, negative ones included, is a value rather than a formula.
    return text if NUMERIC_TEXT.match(text) else csv_cell(text)


# --- Reading ----------------------------------------------------------------------------------


def _current(column):
    return Subquery(
        LotAssignment.objects.filter(lot=OuterRef("pk"))
        .order_by("-assigned_at", "-id")
        .values(column)[:1]
    )


def _signature(object_type, meanings):
    return ElectronicSignature.objects.filter(
        object_type=object_type,
        object_id=Cast(OuterRef("pk"), CharField()),
        meaning__in=meanings,
    ).order_by("-signed_at", "-id")


def lots_of(material):
    """Every lot of the material, annotated with its current ``stage`` and ``scopes``."""
    lots = Lot.objects.annotate(
        current_material=_current("material"),
        current_stage=_current("stage"),
        current_scopes=_current("scopes"),
    )
    received_as = Q(material__iexact=material.code) | Q(material__iexact=material.name)
    return lots.filter(
        Q(current_material=material.pk) | (Q(current_material__isnull=True) & received_as)
    )


def _signatures_of(object_type, ids, meanings):
    """{object id: the latest signature with one of ``meanings``} of the objects ``ids``."""
    found = {}
    for signature in ElectronicSignature.objects.filter(
        object_type=object_type, object_id__in=[str(pk) for pk in ids], meaning__in=meanings
    ).order_by("signed_at", "id"):
        found[int(signature.object_id)] = signature
    return found


def _reviews(test_ids):
    """{test id: its review signature}: tests are reviewed once."""
    found = {}
    for signature in ElectronicSignature.objects.filter(
        meaning=REVIEWED,
        audit_event__object_type=TEST_TYPE,
        audit_event__object_id__in=[str(pk) for pk in test_ids],
    ).order_by("signed_at", "id"):
        found.setdefault(int(signature.object_id), signature)
    return found


def _spec(test):
    try:
        return test.spec
    except Exception:  # a requirement the contract no longer reads: its stored text is kept
        return None


def _result_row(test, review, spec):
    requirement = test.requirement or {}
    method = requirement.get("method") or {}
    return {
        "test": test.label,
        "test_code": test.test_code,
        "name": spec.name if spec else requirement.get("name", ""),
        "kind": test.get_kind_display(),
        "state": test.get_state_display(),
        "result_type": requirement.get("result_type", "numeric"),
        "result": test.reportable_display,
        "unit": spec.unit if spec else requirement.get("unit", ""),
        "acceptance": spec.acceptance.strip() if spec else "",
        "lower_limit": number(spec.lower) if spec else "",
        "upper_limit": number(spec.upper) if spec else "",
        "conforms": yes_no(test.conforms),
        "specification": requirement.get("source", ""),
        "method": f"{method.get('code', '')} v{method.get('revision', '')}".strip()
        if method
        else "",
        "analyst": _person(test.submitted_by),
        "evaluated_at": moment(test.evaluated_at),
        "reviewed_by": review.signer_name if review else "",
        "reviewed_at": moment(review.signed_at) if review else "",
        "investigation": test.investigation.label if test.investigation_id else "",
    }


def _person(user):
    if user is None:
        return ""
    return user.get_full_name() or user.get_username()


@dataclass
class Review:
    material: Material
    start: date
    end: date
    tables: dict  # {key: Table}
    lot_states: dict  # {state label: count} of the lots in the review
    by_test: list  # rows of the statistics by test, for the page

    def table(self, key):
        return self.tables[key]

    @property
    def lot_count(self):
        return self.tables["lots"].count

    @property
    def empty(self):
        return not any(table.count for table in self.tables.values())


RESULT_COLUMNS = [
    ("test", "Test"),
    ("test_code", "Test code"),
    ("name", "Test name"),
    ("kind", "Kind"),
    ("state", "State"),
    ("result_type", "Result type"),
    ("result", "Result"),
    ("unit", "Unit"),
    ("acceptance", "Acceptance criterion"),
    ("lower_limit", "Lower limit"),
    ("upper_limit", "Upper limit"),
    ("conforms", "Conforms"),
    ("specification", "Specification"),
    ("method", "Method"),
    ("analyst", "Submitted by"),
    ("evaluated_at", "Submitted"),
    ("reviewed_by", "Reviewed by"),
    ("reviewed_at", "Reviewed"),
    ("investigation", "Investigation"),
]
LOT_TESTING = "Lot testing"


def _stage_of(column="lot"):
    return Subquery(
        LotAssignment.objects.filter(lot=OuterRef(column))
        .order_by("-assigned_at", "-id")
        .values("stage")[:1]
    )


def read(material, start, end):
    """Everything the review holds for ``material`` from ``start`` to ``end`` (local days)."""
    from quality.dates import annotate_in_force
    from quality.models import SupplierResultAcceptance
    from quality.rejection import RejectionGrounds
    from reporting.models import ReportVersion
    from suppliers.models import Reconfirmation

    from .series import _review_moment

    since, until = period_bounds(start, end)
    stages = dict(Stage.choices)
    tables = {}

    # Lots ------------------------------------------------------------------------------------
    decided = _signature(LOT_TYPE, list(DECISIONS))
    lots = list(
        annotate_in_force(
            lots_of(material).annotate(
                decided_at=Subquery(decided.values("signed_at")[:1]),
                decided_by=Subquery(decided.values("signer_name")[:1]),
                decided_as=Subquery(decided.values("meaning")[:1]),
                decision_reason=Subquery(decided.values("audit_event__reason")[:1]),
            )
        )
        .filter(
            Q(created_at__gte=since, created_at__lt=until)
            | Q(decided_at__gte=since, decided_at__lt=until)
        )
        .order_by("created_at", "id")
    )
    lot_ids = [lot.pk for lot in lots]
    number_of = {lot.pk: lot.number for lot in lots}
    stage_of = {lot.pk: stages.get(lot.current_stage, lot.current_stage or "") for lot in lots}
    receipts = {
        receipt.lot_id: receipt
        for receipt in LotReceipt.objects.filter(
            lot_id__in=lot_ids, corrected_by__isnull=True
        ).select_related("supplier")
    }
    tests = list(
        AnalyticalTest.objects.filter(lot_id__in=lot_ids)
        .select_related("submitted_by", "investigation")
        .order_by("lot__created_at", "lot_id", "id")
    )

    # Both kinds of testing after release count by their own dates.
    reassessment_list = list(
        Reassessment.objects.filter(lot__in=lots_of(material).values("pk"))
        .filter(
            Q(started_at__gte=since, started_at__lt=until)
            | Q(decided_at__gte=since, decided_at__lt=until)
        )
        .annotate(lot_stage=_stage_of())
        .select_related("lot", "impact_assessment")
        .order_by("started_at", "id")
    )
    reassessment_tests = list(
        AnalyticalTest.objects.filter(reassessment__in=[r.pk for r in reassessment_list])
        .select_related("reassessment__lot", "submitted_by", "investigation")
        .order_by("reassessment_id", "id")
    )
    reviews = _reviews([test.pk for test in tests + reassessment_tests])
    investigations = list(
        Investigation.objects.filter(
            Q(lot_id__in=lot_ids) | Q(test__in=[t.pk for t in reassessment_tests])
        ).select_related("lot", "test__reassessment__lot", "opened_by")
    )
    versions = list(
        ReportVersion.objects.filter(report__lot_id__in=lot_ids)
        .defer("pdf", "data", "snapshot")
        .select_related("report", "issued_by")
        .order_by("issued_at", "id")
    )
    acceptances = list(
        SupplierResultAcceptance.objects.filter(lot_id__in=lot_ids)
        .select_related("result__certificate")
        .order_by("proposed_at", "id")
    )
    per_lot = {
        pk: {"tests": 0, "reviewed": 0, "oos": 0, "investigations": 0, "supplier_results": 0}
        for pk in lot_ids
    }
    for test in tests:
        per_lot[test.lot_id]["tests"] += 1
        per_lot[test.lot_id]["reviewed"] += test.state == AnalyticalTest.State.REVIEWED
        per_lot[test.lot_id]["oos"] += test.conforms is False
    for investigation in investigations:
        if investigation.lot_id in per_lot:
            per_lot[investigation.lot_id]["investigations"] += 1
    for acceptance in acceptances:
        accepted = acceptance.state == SupplierResultAcceptance.State.ACCEPTED
        per_lot[acceptance.lot_id]["supplier_results"] += accepted
    issued = {}
    for version in versions:
        issued[version.report.lot_id] = issued.get(version.report.lot_id, 0) + 1

    lot_table = Table(
        "lots",
        "lots.csv",
        "Lots",
        "Each lot of the material received or decided in the period, with its receipt, its "
        "decision, the dates in force and the counts of its tests.",
        [
            ("lot", "Lot"),
            ("material", "Material as received"),
            ("stage", "Stage"),
            ("scopes", "Scopes"),
            ("recorded", "Recorded"),
            ("received", "Date received"),
            ("source", "Supplier or source"),
            ("supplier_lot", "Supplier lot"),
            ("manufacturer", "Manufacturer"),
            ("manufacturer_lot", "Manufacturer lot"),
            ("status", "Status"),
            ("decision", "Decision"),
            ("decided_at", "Decided"),
            ("decided_by", "Decided by"),
            ("decision_reason", "Reason for the decision"),
            ("grounds", "Rejection grounds"),
            ("reference", "Quality system reference"),
            ("expiry", "Expiry date"),
            ("retest", "Retest date in force"),
            ("use_ended", "Use ended by a reassessment"),
            ("tests", "Tests"),
            ("reviewed", "Reviewed results"),
            ("oos", "Results out of specification"),
            ("investigations", "Investigations"),
            ("supplier_results", "Supplier results accepted"),
            ("certificates", "Certificate versions issued"),
        ],
    )
    grounds = dict(RejectionGrounds.choices)
    lot_states = {}
    for lot in lots:
        receipt = receipts.get(lot.pk)
        evidence = lot.disposition_evidence or {}
        state = lot.get_state_display()
        lot_states[state] = lot_states.get(state, 0) + 1
        if receipt is None:
            source = ""
        elif receipt.supplier_id:
            source = receipt.supplier.name
        else:
            source = receipt.get_source_display()
        ground = evidence.get("grounds", "") if lot.state == LotState.REJECTED else ""
        lot_table.rows.append(
            {
                "lot": lot.number,
                "material": lot.material,
                "stage": stage_of[lot.pk],
                "scopes": ", ".join(lot.current_scopes or []),
                "recorded": moment(lot.created_at),
                "received": day(receipt.received_on) if receipt else "",
                "source": source,
                "supplier_lot": receipt.supplier_lot if receipt else "",
                "manufacturer": receipt.manufacturer if receipt else "",
                "manufacturer_lot": receipt.manufacturer_lot if receipt else "",
                "status": state,
                "decision": DECISIONS.get(lot.decided_as, ""),
                "decided_at": moment(lot.decided_at),
                "decided_by": lot.decided_by or "",
                "decision_reason": lot.decision_reason or "",
                "grounds": grounds.get(ground, ground),
                "reference": evidence.get("reference", "")
                if lot.state in (LotState.REJECTED, LotState.CANCELLED)
                else "",
                "expiry": day(lot.date_expiry),
                "retest": day(lot.date_retest),
                "use_ended": "Yes" if lot.date_use_ended else "",
                **per_lot[lot.pk],
                "certificates": issued.get(lot.pk, 0),
            }
        )
    tables["lots"] = lot_table

    # Results ---------------------------------------------------------------------------------
    results = Table(
        "results",
        "results.csv",
        "Results",
        "Tests of these lots and the work after release listed, in all states, "
        "with its result as reported, the acceptance criterion it was judged against and who "
        "submitted and reviewed it.",
        [("lot", "Lot"), ("stage", "Stage"), ("work", "Work"), *RESULT_COLUMNS],
    )
    reviewed = []  # (stage, test, spec) of the reviewed results of lot testing, for statistics
    for test in tests:
        spec = _spec(test)
        results.rows.append(
            {
                "lot": number_of[test.lot_id],
                "stage": stage_of[test.lot_id],
                "work": LOT_TESTING,
                **_result_row(test, reviews.get(test.pk), spec),
            }
        )
        if test.state == AnalyticalTest.State.REVIEWED:
            reviewed.append((stage_of[test.lot_id], test, spec))
    reassessment_stage = {
        r.pk: stages.get(r.lot_stage, r.lot_stage or "") for r in reassessment_list
    }
    for test in reassessment_tests:
        results.rows.append(
            {
                "lot": test.reassessment.lot.number,
                "stage": reassessment_stage.get(test.reassessment_id, ""),
                "work": f"{test.reassessment.subject_name} {test.reassessment.label}",
                **_result_row(test, reviews.get(test.pk), _spec(test)),
            }
        )
    tables["results"] = results

    by_test = statistics(reviewed)
    tables["by_test"] = Table(
        "by_test",
        "results-by-test.csv",
        "Results by test",
        "For each test and stage, the reviewed results of the lots in the review (lot testing, "
        "excluding later tests): how many, how many conform, and the minimum, maximum, mean and "
        "standard deviation of the numeric values.",
        BY_TEST_COLUMNS,
        by_test,
    )

    # Supplier results accepted in place of tests -------------------------------------------
    supplier = Table(
        "supplier_results",
        "supplier-results.csv",
        "Supplier results in place of tests",
        "Each result stated on a supplier's certificate that was proposed in place of a test of "
        "a lot in the review, with its acceptance or withdrawal.",
        [
            ("lot", "Lot"),
            ("test_code", "Test code"),
            ("result", "Result stated"),
            ("certificate", "Supplier certificate"),
            ("issued_by", "Certificate issued by"),
            ("conforms", "Conforms"),
            ("state", "State"),
            ("proposed_at", "Proposed"),
            ("accepted_at", "Accepted"),
            ("withdrawn_at", "Withdrawn"),
        ],
    )
    for acceptance in acceptances:
        stated = acceptance.result
        supplier.rows.append(
            {
                "lot": number_of[acceptance.lot_id],
                "test_code": acceptance.test_code,
                "result": stated.value_text,
                "certificate": stated.certificate.number,
                "issued_by": stated.certificate.issued_by,
                "conforms": yes_no(stated.conforms),
                "state": acceptance.get_state_display(),
                "proposed_at": moment(acceptance.proposed_at),
                "accepted_at": moment(acceptance.accepted_at),
                "withdrawn_at": moment(acceptance.withdrawn_at),
            }
        )
    tables["supplier_results"] = supplier

    comparisons = Table(
        "supplier_comparisons",
        "supplier-comparisons.csv",
        "Supplier comparisons",
        "One row for each test compared with a supplier certificate, by date signed.",
        [
            ("comparison", "Comparison"),
            ("lot", "Lot"),
            ("qualification", "Qualification"),
            ("supplier", "Supplier"),
            ("test", "Test code"),
            ("sample", "Sample"),
            ("certificate", "Certificate"),
            ("stated", "Supplier result"),
            ("supplier_meets", "Supplier meets"),
            ("lab", "Lab result"),
            ("lab_meets", "Lab meets"),
            ("difference", "Lab minus supplier"),
            ("unit", "Unit"),
            ("specification", "Specification"),
            ("outcome", "Outcome"),
            ("signed", "Signed"),
            ("signer", "Signed by"),
            ("reason", "Reason"),
        ],
    )
    decisions = (
        Reconfirmation.objects.filter(
            qualification__material=material,
            signed_at__gte=since,
            signed_at__lt=until,
        )
        .select_related("qualification__supplier")
        .annotate(
            signer=Subquery(
                _signature(
                    "suppliers.reconfirmation", ("supplier_confirmed", "supplier_not_confirmed")
                ).values("signer_name")[:1]
            )
        )
        .order_by("signed_at", "pk")
    )
    for item in decisions:
        for row in item.evidence["rows"]:
            comparisons.rows.append(
                {
                    "comparison": item.label,
                    "lot": item.evidence["lot_number"],
                    "qualification": item.qualification.label,
                    "supplier": item.qualification.supplier.code,
                    "test": row["code"],
                    "sample": row["sample"],
                    "certificate": row["number"],
                    "stated": row["supplier"]["result"],
                    "supplier_meets": yes_no(row["supplier"]["conforms"]),
                    "lab": row["lab"],
                    "lab_meets": yes_no(row["lab_conforms"]),
                    "difference": row["difference"] or "",
                    "unit": row["unit"],
                    "specification": row["specification"],
                    "outcome": item.get_state_display(),
                    "signed": moment(item.signed_at),
                    "signer": item.signer,
                    "reason": item.reason,
                }
            )
    tables["supplier_comparisons"] = comparisons

    # Stability results ---------------------------------------------------------------------
    stability_tests = list(
        AnalyticalTest.objects.filter(pull__study__protocol__specification__material=material)
        .annotate(review_signed_at=_review_moment())
        .filter(review_signed_at__gte=since, review_signed_at__lt=until)
        .select_related(
            "pull__study__lot",
            "pull__study__protocol",
            "pull__timepoint__condition",
            "submitted_by",
            "investigation",
        )
        .order_by("pull__study__identifier", "pull__timepoint__interval_days", "id")
    )
    stability_reviews = _reviews([test.pk for test in stability_tests])
    stability = Table(
        "stability",
        "stability-results.csv",
        "Stability results",
        "Each result of a stability study of the material whose review was signed in the "
        "period, by study, storage condition and time point.",
        [
            ("study", "Study"),
            ("protocol", "Protocol"),
            ("lot", "Lot"),
            ("container_closure", "Container closure"),
            ("condition", "Storage condition"),
            ("timepoint", "Time point"),
            ("days", "Days from time zero"),
            ("pulled_on", "Pulled"),
            *RESULT_COLUMNS,
        ],
    )
    for test in stability_tests:
        pull = test.pull
        stability.rows.append(
            {
                "study": pull.study.identifier,
                "protocol": pull.study.protocol.identifier,
                "lot": pull.study.lot.number,
                "container_closure": pull.study.container_closure,
                "condition": pull.timepoint.condition.label if pull.timepoint.condition_id else "",
                "timepoint": pull.timepoint.label,
                "days": pull.timepoint.interval_days,
                "pulled_on": day(pull.pulled_on),
                **_result_row(test, stability_reviews.get(test.pk), _spec(test)),
            }
        )
    tables["stability"] = stability
    tables["enrolment"] = _enrolment(material, start, end)

    # Investigations ------------------------------------------------------------------------
    stability_investigations = list(
        Investigation.objects.filter(test__pull__study__protocol__specification__material=material)
        .filter(
            Q(opened_at__gte=since, opened_at__lt=until)
            | Q(closed_at__gte=since, closed_at__lt=until)
        )
        .select_related("test__pull__study", "opened_by")
    )
    found_investigations = Table(
        "investigations",
        "investigations.csv",
        "Investigations",
        "The out-of-specification investigations of the lots in the review and of the "
        "listed tests after release, plus stability investigations opened or closed "
        "in the period, with their outcome.",
        [
            ("investigation", "Investigation"),
            ("subject", "Lot, reassessment, additional testing or study"),
            ("test", "Test"),
            ("test_code", "Test code"),
            ("trigger", "Trigger"),
            ("phase", "Phase"),
            ("outcome", "Outcome"),
            ("cause", "Assignable cause"),
            ("conclusion", "Conclusion"),
            ("opened_at", "Opened"),
            ("opened_by", "Opened by"),
            ("closed_at", "Closed"),
            *NONCONFORMANCE_COLUMNS,
        ],
    )
    found = investigations + stability_investigations
    recorded = _nonconformances("investigation", [i.pk for i in found])
    for investigation in sorted(found, key=lambda i: (i.opened_at, i.pk)):
        test = investigation.test
        if investigation.lot_id:
            subject = investigation.lot.number
        elif test.reassessment_id:
            subject = f"{test.reassessment.label} · {test.reassessment.lot.number}"
        elif test.pull_id:
            subject = test.pull.study.identifier
        else:
            subject = ""
        found_investigations.rows.append(
            {
                "investigation": investigation.label,
                "subject": subject,
                "test": test.label,
                "test_code": test.test_code,
                "trigger": investigation.trigger,
                "phase": investigation.get_phase_display(),
                "outcome": investigation.get_outcome_display() if investigation.outcome else "",
                "cause": investigation.assignable_cause,
                "conclusion": investigation.conclusion,
                "opened_at": moment(investigation.opened_at),
                "opened_by": _person(investigation.opened_by),
                "closed_at": moment(investigation.closed_at),
                **_nonconformance(recorded[investigation.pk], investigation.nonconformance),
            }
        )
    tables["investigations"] = found_investigations

    # Out-of-trend alerts ---------------------------------------------------------------------
    charts = list(Chart.objects.filter(material=material).select_related("material"))
    alerts = Table(
        "alerts",
        "trend-alerts.csv",
        "Out-of-trend alerts",
        "The results of the material's trend charts reviewed in the period that raised an "
        "out-of-trend alert, with the rules they broke and their evaluation.",
        [
            ("chart", "Chart"),
            ("kind", "Chart of"),
            ("test_code", "Test code"),
            ("follows", "Stage or storage condition"),
            ("record", "Lot or study"),
            ("test", "Test"),
            ("result", "Result"),
            ("unit", "Unit"),
            ("reviewed_at", "Reviewed"),
            ("version", "Limits or rules version"),
            ("rules", "Rules broken"),
            ("evaluation", "Evaluation"),
            ("evaluation_state", "Evaluation state"),
            ("evaluation_outcome", "Evaluation outcome"),
            ("concluded_at", "Concluded"),
        ],
    )
    for series in all_series(charts):
        chart = series.chart
        for point in series.points:
            if not point.raised or not since <= point.reviewed_at < until:
                continue
            evaluation = point.covered.evaluation if point.covered else None
            pull = getattr(point, "pull", None)
            alerts.rows.append(
                {
                    "chart": chart.identifier,
                    "kind": chart.get_kind_display(),
                    "test_code": chart.test_code,
                    "follows": chart.condition if chart.is_stability else chart.get_stage_display(),
                    "record": pull.study.identifier
                    if pull is not None
                    else (point.test.lot.number if point.test.lot_id else ""),
                    "test": point.test.label,
                    "result": point.text,
                    "unit": chart.unit,
                    "reviewed_at": moment(point.reviewed_at),
                    "version": point.limits.identifier if point.limits else "",
                    "rules": broken_text(point),
                    "evaluation": evaluation.identifier if evaluation else "",
                    "evaluation_state": evaluation.get_state_display() if evaluation else "",
                    "evaluation_outcome": evaluation.get_outcome_display()
                    if evaluation and evaluation.outcome
                    else "",
                    "concluded_at": moment(evaluation.concluded_at) if evaluation else "",
                }
            )
    alerts.rows.sort(key=lambda row: (row["reviewed_at"], row["chart"]))
    tables["alerts"] = alerts

    # Shelf-life conclusions ----------------------------------------------------------------
    from stability.models import ShelfLifeEvaluation

    shelf = Table(
        "shelf_life",
        "shelf-life.csv",
        "Shelf-life evaluations",
        "The shelf-life evaluations of the material's stability results concluded in the period.",
        [
            ("evaluation", "Evaluation"),
            ("protocol", "Protocol"),
            ("container_closure", "Container closure"),
            ("condition", "Storage condition"),
            ("test_code", "Test code"),
            ("name", "Test name"),
            ("outcome", "Outcome"),
            ("months", "Shelf life (months)"),
            ("conclusion", "Conclusion"),
            ("concluded_at", "Concluded"),
        ],
    )
    for evaluation in ShelfLifeEvaluation.objects.filter(
        specification__material=material,
        state=ShelfLifeEvaluation.State.CONCLUDED,
        concluded_at__gte=since,
        concluded_at__lt=until,
    ).order_by("concluded_at", "id"):
        shelf.rows.append(
            {
                "evaluation": evaluation.identifier,
                "protocol": evaluation.protocol_code,
                "container_closure": evaluation.container_closure,
                "condition": evaluation.condition,
                "test_code": evaluation.test_code,
                "name": evaluation.name,
                "outcome": evaluation.get_outcome_display(),
                "months": evaluation.shelf_life_months,
                "conclusion": evaluation.conclusion,
                "concluded_at": moment(evaluation.concluded_at),
            }
        )
    tables["shelf_life"] = shelf

    # Stability reports and protocol summaries ------------------------------------------------
    from stability.models import StabilityReport

    stability_reports = Table(
        "stability_reports",
        "stability-reports.csv",
        "Stability reports",
        "The reports of the material's stability studies and the summaries of its protocols "
        "signed in the period, with the conclusion each states.",
        [
            ("report", "Report"),
            ("kind", "Kind"),
            ("protocol", "Protocol"),
            ("version", "Protocol version"),
            ("studies", "Studies"),
            ("lots", "Lots"),
            ("conclusion", "Conclusion"),
            ("as_of", "Record as of"),
            ("written_by", "Written by"),
            ("signed_at", "Signed"),
            ("content_hash", "Content SHA-256"),
        ],
    )
    for report in (
        StabilityReport.objects.filter(
            # The report's version or the version of any study it holds names the material.
            Q(protocol__material=material)
            | Q(protocol__specification__material=material)
            | Q(study_links__study__protocol__material=material)
            | Q(study_links__study__protocol__specification__material=material),
            state=StabilityReport.State.SIGNED,
            signed_at__gte=since,
            signed_at__lt=until,
        )
        .distinct()
        .select_related("protocol", "written_by")
        .order_by("signed_at", "id")
    ):
        blocks = report.content["studies"]
        stability_reports.rows.append(
            {
                "report": report.identifier,
                "kind": report.get_kind_display(),
                "protocol": report.protocol_code,
                "version": report.content["protocol"]["version"],
                "studies": "; ".join(block["study"] for block in blocks),
                "lots": "; ".join(dict.fromkeys(block["lot"] for block in blocks)),
                "conclusion": report.conclusion,
                "as_of": report.content["as_of"],
                "written_by": _person(report.written_by),
                "signed_at": moment(report.signed_at),
                "content_hash": report.content_hash,
            }
        )
    tables["stability_reports"] = stability_reports

    # Changes to controlled documents -----------------------------------------------------
    tables["changes"] = _changes(material, since, until)

    # Certificates --------------------------------------------------------------------------
    certificates = Table(
        "certificates",
        "certificates.csv",
        "Certificates",
        "Every version issued of the certificates of the lots in the review, and their withdrawal.",
        [
            ("certificate", "Certificate"),
            ("lot", "Lot"),
            ("scope", "Certificate for"),
            ("recipient", "Recipient"),
            ("version", "Version"),
            ("kind", "Kind"),
            ("issued_at", "Issued"),
            ("issued_by", "Issued by"),
            ("reason", "Reason"),
            ("withdrawn_at", "Withdrawn"),
            ("withdrawal_reason", "Reason for withdrawal"),
        ],
    )
    for version in versions:
        report = version.report
        certificates.rows.append(
            {
                "certificate": report.number,
                "lot": number_of[report.lot_id],
                "scope": report.scope or "All requirements",
                "recipient": report.recipient,
                "version": version.number,
                "kind": "Amendment" if version.kind == "amendment" else "Issue",
                "issued_at": moment(version.issued_at),
                "issued_by": _person(version.issued_by),
                "reason": version.reason,
                "withdrawn_at": moment(report.withdrawn_at),
                "withdrawal_reason": report.withdrawal_reason,
            }
        )
    tables["certificates"] = certificates

    # Impact assessments -------------------------------------------------------------------
    tables["impact"] = _impact(
        lot_ids, [t.pk for t in tests + reassessment_tests + stability_tests]
    )

    # Reassessments -------------------------------------------------------------------------
    reassessments = Table(
        "reassessments",
        "reassessments.csv",
        "Reassessments",
        "The reassessments of the material's released lots started or concluded in the "
        "period, with their outcome; their results are in the results file.",
        [
            ("reassessment", "Reassessment"),
            ("lot", "Lot"),
            ("reason", "Reason"),
            ("started_at", "Started"),
            ("state", "State"),
            ("outcome", "Outcome"),
            ("retest", "New retest date"),
            ("decided_at", "Decided"),
        ],
    )
    additional = Table(
        "additional_testing",
        "additional-testing.csv",
        "Additional testing",
        "Additional testing opened or concluded in the period, with its comparison to release. "
        "The results file lists the tests.",
        [
            ("record", "Record"),
            ("lot", "Lot"),
            ("event", "Reason for testing"),
            ("event_number", "Event number"),
            ("sample", "Sample"),
            ("origin", "Origin"),
            ("started_at", "Opened"),
            ("state", "State"),
            ("outcome", "Conclusion"),
            ("reason", "Reason for signing"),
            ("assessment", "Impact assessment"),
            ("no_assessment", "Why no assessment is needed"),
            ("decided_at", "Concluded"),
        ],
    )
    for reassessment in reassessment_list:
        if reassessment.event:
            item = reassessment
            additional.rows.append(
                {
                    "record_id": item.pk,
                    "lot_id": item.lot_id,
                    "record": item.label,
                    "lot": item.lot.number,
                    "event": item.get_event_display(),
                    "event_number": item.event_number,
                    "sample": item.sample_reference,
                    "origin": item.get_origin_display(),
                    "started_at": moment(item.started_at),
                    "state": item.get_state_display(),
                    "outcome": item.get_outcome_display() if item.outcome else "",
                    "reason": item.decision_reason,
                    "assessment": item.impact_assessment.label if item.impact_assessment_id else "",
                    "no_assessment": item.no_assessment_reason,
                    "decided_at": moment(item.decided_at),
                }
            )
            continue
        reassessments.rows.append(
            {
                "reassessment": reassessment.label,
                "lot": reassessment.lot.number,
                "reason": reassessment.reason,
                "started_at": moment(reassessment.started_at),
                "state": reassessment.get_state_display(),
                "outcome": reassessment.get_outcome_display() if reassessment.outcome else "",
                "retest": day(reassessment.retest_on),
                "decided_at": moment(reassessment.decided_at),
            }
        )
    tables["reassessments"] = reassessments
    tables["additional_testing"] = additional

    ordered = {key: tables[key] for key in TABLE_ORDER}
    return Review(
        material=material,
        start=start,
        end=end,
        tables=ordered,
        lot_states=lot_states,
        by_test=by_test,
    )


TABLE_ORDER = (
    "lots",
    "results",
    "by_test",
    "supplier_results",
    "supplier_comparisons",
    "investigations",
    "stability",
    "enrolment",
    "alerts",
    "shelf_life",
    "stability_reports",
    "changes",
    "certificates",
    "impact",
    "reassessments",
    "additional_testing",
)


def _enrolment(material, start, end):
    """The same yearly summary as on the protocol, including starts after the year end."""
    from stability.programme import programme

    table = Table(
        "enrolment",
        "stability-enrolment.csv",
        "Ongoing stability",
        "The current position for each whole manufacture year touched by the period. "
        "Each study has a row. A line without studies has one row. Distinct lot counts "
        "apply to the whole line and exclude additional studies.",
        [
            ("year", "Manufacture year"),
            ("scenario", "Synthetic scenario year"),
            ("protocol", "Protocol code"),
            ("rule", "Yearly rule"),
            ("packaging", "Primary packaging"),
            ("counted", "Distinct lots counted"),
            ("required", "Lots required"),
            ("status", "Line status"),
            ("confirmation", "Reason for no production"),
            ("unplaced", "Lots to place for the material"),
            ("study", "Study"),
            ("version", "Study protocol"),
            ("lot", "Lot"),
            ("lot_state", "Lot state"),
            ("state", "Study state"),
            ("start", "Time zero"),
            ("late", "Late start"),
            ("additional", "Additional study reason"),
            ("explanation", "Enrolment"),
        ],
    )

    def study_fields(row):
        study = row.study
        return {
            "study": study.identifier,
            "version": study.protocol.identifier,
            "lot": study.lot.number,
            "lot_state": study.lot.get_state_display(),
            "state": study.get_state_display(),
            "start": day(study.start_date),
            "late": yes_no(row.late),
            "additional": study.get_additional_reason_display(),
            "explanation": row.explanation,
        }

    result = programme(material_id=material.pk)
    for line in result.lines:
        if start.year <= line.year <= end.year:
            header = {
                "year": line.year,
                "scenario": yes_no(line.scenario),
                "protocol": line.protocol.code,
                "rule": line.protocol.identifier,
                "packaging": line.packaging,
                "counted": line.total,
                "required": line.required,
                "status": line.status,
                "confirmation": line.confirmation.reason if line.confirmation else "",
                "unplaced": len(line.unplaced),
            }
            if not line.studies:
                table.rows.append(header)
            for row in line.studies:
                table.rows.append({**header, **study_fields(row)})
    for row in result.outside:
        if (
            row.facts
            and row.facts.material_id == material.pk
            and start.year <= row.facts.year <= end.year
        ):
            table.rows.append(
                {
                    "year": row.facts.year,
                    "protocol": row.study.protocol.code,
                    "packaging": row.study.packaging,
                    "status": "Outside a yearly rule",
                    **study_fields(row),
                }
            )
    return table


# --- Statistics by test ------------------------------------------------------------------------

BY_TEST_COLUMNS = [
    ("stage", "Stage"),
    ("test_code", "Test code"),
    ("name", "Test name"),
    ("unit", "Unit"),
    ("result_type", "Result type"),
    ("results", "Reviewed results"),
    ("conforming", "Conforming"),
    ("not_conforming", "Not conforming"),
    ("less_than", "Reported as less than"),
    ("values", "Numeric values"),
    ("minimum", "Minimum"),
    ("maximum", "Maximum"),
    ("mean", "Mean"),
    ("sd", "Standard deviation"),
    ("acceptance", "Acceptance criteria"),
    ("lots", "Lots"),
]


def _rounded(value, places):
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def summarize_values(values, decimals):
    """(minimum, maximum, mean, standard deviation) of ``values`` as text: the minimum and
    maximum exactly as reported, the mean and the sample standard deviation (n - 1) worked out
    exactly and rounded half-up to two decimals beyond the reporting precision, as for the
    figures of a trend chart (``trending.rules.figure_places``). No deviation for one value."""
    if not values:
        return "", "", "", ""
    places = figure_places(decimals)
    with localcontext() as context:
        context.prec = 50
        mean = sum(values) / len(values)
        sd = None
        if len(values) > 1:
            sd = (sum((value - mean) ** 2 for value in values) / (len(values) - 1)).sqrt()
    return (
        plain(min(values)),
        plain(max(values)),
        str(_rounded(mean, places)),
        str(_rounded(sd, places)) if sd is not None else "",
    )


def statistics(reviewed):
    """One row per stage, test code, unit and result type, from ``reviewed``: (stage, test,
    spec) of reviewed results, in the order of the record."""
    groups = {}
    for stage, test, spec in reviewed:
        requirement = test.requirement or {}
        unit = spec.unit if spec else requirement.get("unit", "")
        kind = requirement.get("result_type", "numeric")
        key = (stage, test.test_code, unit, kind)
        group = groups.setdefault(
            key,
            {
                "stage": stage,
                "test_code": test.test_code,
                "unit": unit,
                "result_type": kind,
                "results": 0,
                "conforming": 0,
                "not_conforming": 0,
                "less_than": 0,
                "numbers": [],
                "criteria": [],
                "lot_numbers": set(),
                "decimals": None,
                "name": "",
            },
        )
        group["name"] = spec.name if spec else requirement.get("name", group["name"])
        group["results"] += 1
        group["conforming"] += test.conforms is True
        group["not_conforming"] += test.conforms is False
        group["lot_numbers"].add(test.lot_id)
        if spec is not None:
            group["decimals"] = spec.reporting_decimals
            criterion = spec.acceptance.strip()
            if criterion and criterion not in group["criteria"]:
                group["criteria"].append(criterion)
        if "<" in test.reportable_display:  # one replicate or more below a stated value
            group["less_than"] += 1
        elif test.reportable_value is not None:
            group["numbers"].append((test.reportable_value, test.reportable_display))
    rows = []
    for group in groups.values():
        values = [value for value, _ in group["numbers"]]
        minimum, maximum, mean, sd = summarize_values(values, group["decimals"])
        if values:  # the extremes as they were reported
            minimum = min(group["numbers"], key=lambda pair: pair[0])[1] or minimum
            maximum = max(group["numbers"], key=lambda pair: pair[0])[1] or maximum
        rows.append(
            {
                "stage": group["stage"],
                "test_code": group["test_code"],
                "name": group["name"],
                "unit": group["unit"],
                "result_type": group["result_type"],
                "results": group["results"],
                "conforming": group["conforming"],
                "not_conforming": group["not_conforming"],
                "less_than": group["less_than"],
                "values": len(group["numbers"]),
                "minimum": minimum,
                "maximum": maximum,
                "mean": mean,
                "sd": sd,
                "acceptance": "; ".join(group["criteria"]),
                "lots": len(group["lot_numbers"]),
            }
        )
    rows.sort(key=lambda row: (row["stage"], row["test_code"], row["unit"]))
    return rows


# --- Changes and impact assessments ------------------------------------------------------------


def _changes(material, since, until):
    """The versions of the material's specifications and sampling plans, and of the methods
    their lines name, approved, taking effect or ceasing to apply in the period."""
    table = Table(
        "changes",
        "changes.csv",
        "Changes to specifications, methods and sampling plans",
        "Each approved version of the material's specifications and sampling plans, and of the "
        "methods those specifications name, that was approved, took effect or stopped applying "
        "in the period.",
        [
            ("document", "Document"),
            ("code", "Code"),
            ("title", "Title"),
            ("version", "Version"),
            ("approved_at", "Approved"),
            ("approved_by", "Approved by"),
            ("effective_from", "Effective from"),
            ("effective_until", "Effective until"),
            ("superseded_from", "Superseded from"),
            ("superseded_by", "Superseded by version"),
            ("reason", "Reason for the change"),
        ],
    )
    specifications = SpecificationRevision.objects.filter(specification__material=material)
    method_ids = SpecificationTest.objects.filter(
        specification_revision__specification__material=material
    ).values("method_id")
    kinds = (
        ("Specification", specifications.select_related("specification", "superseded_by")),
        (
            "Method",
            MethodRevision.objects.filter(method_id__in=method_ids).select_related(
                "method", "superseded_by"
            ),
        ),
        (
            "Sampling plan",
            SamplingPlanRevision.objects.filter(plan__material=material).select_related(
                "plan", "superseded_by"
            ),
        ),
    )
    rows = []
    for document, queryset in kinds:
        versions = list(queryset.filter(status="approved"))
        approvals = _signatures_of(
            queryset.model._meta.label_lower, [v.pk for v in versions], [APPROVED]
        )
        for version in versions:
            approval = approvals.get(version.pk)
            # Approved, taking effect, or ceasing to apply (superseded, or at its own end).
            moments = [version.effective_from, version.applies_until]
            if approval:
                moments.append(approval.signed_at)
            if not any(m is not None and since <= m < until for m in moments):
                continue
            parent = version.parent
            rows.append(
                {
                    "document": document,
                    "code": parent.code,
                    "title": getattr(parent, "title", ""),
                    "version": version.version,
                    "approved_at": moment(approval.signed_at) if approval else "",
                    "approved_by": approval.signer_name if approval else "",
                    "effective_from": moment(version.effective_from),
                    "effective_until": moment(version.effective_until),
                    "superseded_from": moment(version.superseded_from),
                    "superseded_by": version.superseded_by.version
                    if version.superseded_by_id
                    else "",
                    "reason": version.change_reason,
                    "_order": (approval.signed_at if approval else version.effective_from),
                }
            )
    rows.sort(key=lambda row: (row["_order"], row["document"], row["code"], row["version"]))
    for row in rows:
        row.pop("_order")
    table.rows = rows
    return table


def _impact(lot_ids, test_ids):
    from impact.models import Assessment, Item

    table = Table(
        "impact",
        "impact-assessments.csv",
        "Impact assessments",
        "The impact assessments that name a lot in the review or one of the results listed, "
        "with the decision on each record they name.",
        [
            ("assessment", "Assessment"),
            ("title", "Title"),
            ("cause", "Cause"),
            ("state", "State"),
            ("found_on", "Found"),
            ("period_from", "Period from"),
            ("period_until", "Period until"),
            ("record", "Record named"),
            ("decision", "Decision"),
            ("follow_up", "Follow-up"),
            ("decided_at", "Concluded"),
            ("reference", "Quality system reference"),
            *NONCONFORMANCE_COLUMNS,
        ],
    )
    items = list(
        Item.objects.filter(Q(lot_id__in=lot_ids) | Q(test_id__in=test_ids))
        .select_related("assessment", "lot", "test")
        .order_by("assessment__started_at", "assessment_id", "id")
    )
    recorded = _nonconformances("assessment", {item.assessment_id for item in items})
    for item in items:
        assessment = item.assessment
        record = item.lot.number if item.lot_id else (item.test.label if item.test_id else "")
        table.rows.append(
            {
                "assessment": assessment.label,
                "title": assessment.title,
                "cause": assessment.get_cause_display(),
                "state": assessment.get_state_display(),
                "found_on": day(assessment.found_on),
                "period_from": day(assessment.period_from),
                "period_until": day(assessment.period_until),
                "record": record,
                "decision": item.get_decision_display() if item.decision else "",
                "follow_up": item.follow_up,
                "decided_at": moment(assessment.decided_at)
                if assessment.state == Assessment.State.CONCLUDED
                else "",
                "reference": assessment.quality_reference,
                **_nonconformance(
                    recorded[assessment.pk], assessment.evidence.get("nonconformance", {})
                ),
            }
        )
    return table


NONCONFORMANCE_COLUMNS = (
    ("nonconformance", "Nonconformance"),
    ("nonconformance_link", "Nonconformance link"),
    ("no_nonconformance", "Why no nonconformance is needed"),
)


def _nonconformances(subject, ids):
    """{investigation or assessment id: (its nonconformance, its Lab Ops request)}, each read
    once; either is None when the record has none."""
    from nonconformances.models import LabOpsRequest, Nonconformance

    ids = sorted(ids)
    found = [
        {
            getattr(row, f"{subject}_id"): row
            for row in model.objects.filter(**{f"{subject}_id__in": ids})
        }
        for model in (Nonconformance, LabOpsRequest)
    ]
    return {pk: (found[0].get(pk), found[1].get(pk)) for pk in ids}


def _nonconformance(recorded, kept):
    """The nonconformance of a record (as the signed conclusion kept it, once concluded): the
    reference entered by hand, or the Lab Ops request with the number returned or its delivery
    state; or the reason the signed conclusion gives that none is needed."""
    from nonconformances.services import NOT_NEEDED, stated

    values = stated(*recorded, kept)
    return {
        "nonconformance": values["text"],
        "nonconformance_link": values["link"],
        "no_nonconformance": kept.get("reason", "") if kept.get("kind") == NOT_NEEDED else "",
    }


# --- The package --------------------------------------------------------------------------------


def snapshot_read():
    from reporting.lot_record import snapshot_read as read_once

    return read_once()


def summarize(actor, material, start, end):
    """The review as the page shows it, read in one snapshot."""
    require_reader(actor)
    with snapshot_read():
        return read(material, start, end)


@dataclass
class Package:
    file: object  # an open binary file, positioned at its start
    filename: str
    size: int
    sha256: str
    export_id: str
    summary: dict


def clean_purpose(purpose):
    purpose = (purpose or "").strip()
    if not purpose:
        raise ExportError("State why the data is exported.")
    if len(purpose) > PURPOSE_MAX:
        raise ExportError(f"Keep the purpose to {PURPOSE_MAX} characters.")
    return purpose


def check_period(start, end):
    if start > end:
        raise ExportError("The period ends before it starts.")
    if (end - start).days >= MAX_PERIOD_DAYS:
        raise ExportError(f"Choose a period of at most {MAX_PERIOD_DAYS:,} days.")


def _application_line(app):
    revision = f", source revision {app['revision']}" if app.get("revision") else ""
    return f"Application: {app['name']} {app['version']}{revision}"


def _readme(review, meta):
    lines = [
        "Data for a periodic product review",
        "",
        f"Material: {review.material.code} · {review.material.name}",
        f"Period: {review.start.isoformat()} to {review.end.isoformat()} (local days, "
        f"{settings.TIME_ZONE})",
        f"Exported: {meta['exported_at']} by {meta['exported_by']}",
        f"Purpose: {meta['purpose']}",
        _application_line(meta["application"]),
        "",
        "Files",
        "",
    ]
    for table in review.tables.values():
        lines.append(f"{table.filename} ({table.count} rows): {table.title}. {table.description}")
    lines += [
        "",
        "Conventions",
        "",
        "- CSV in UTF-8 with a byte order mark, comma separated, one header row.",
        f"- Dates and times are local to {settings.TIME_ZONE}; a time is to the minute.",
        "- Results, limits and values are written exactly as recorded, with every digit; a "
        "result reported as less than a value keeps its sign (for example <10).",
        "- The mean and standard deviation (n - 1) are worked out exactly from the reviewed "
        "numeric results and rounded half up to two decimals beyond the test's reporting "
        "precision (six when it reports exact values). Results reported as less than a value "
        "and qualitative results are counted, not averaged.",
        "- A lot is in the review when it is of the material and was recorded (received) or "
        "decided (released, rejected or cancelled) in the period; all its tests are listed. "
        "Stability results and alerts count by the day their review was signed, shelf-life "
        "evaluations by their conclusion, versions by their approval, start or end, and "
        "reassessments and additional testing by their start or decision. "
        "Certificates and impact assessments are listed when they name a lot or a result "
        "of the review.",
        "- Yearly stability enrolment is grouped by manufacture year, independent of lot "
        "receipt and decision dates. It includes later starts. Read the count once per "
        "protocol code, year and packaging type.",
        "",
        "Not in this export",
        "",
        "These records are kept in the quality system, not in OpenBGA QM LIMS:",
        "",
        *[f"- {item}." for item in NOT_HELD],
        "",
        "This data supports the laboratory's review; it is not the review, and it makes no "
        "statement about whether a product or process is in control.",
        "",
        "Check the copy: in this folder, run `sha256sum -c SHA256SUMS`; every line must end in OK.",
        "",
    ]
    return "\n".join(lines)


def _application():
    """The application's name and version, and the source revision the deployment states."""
    from reporting.lot_record import application
    from validation.services import running_release

    return {**application(), "revision": running_release()}


def build_package(*, actor, material_pk, start, end, purpose):
    """Read the review in one snapshot and write the package into a temporary file. Writes
    nothing to the database: ``export_review`` records the audit event."""
    require_reader(actor)
    check_period(start, end)
    spool = tempfile.SpooledTemporaryFile(max_size=SPOOL_MEMORY)
    try:
        with snapshot_read():
            material = Material.objects.filter(pk=material_pk).first()
            if material is None:
                raise ExportError("The material does not exist.")
            review = read(material, start, end)
        exported_at = timezone.now()
        export_id = str(uuid.uuid4())
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", material.code)[:60] or f"material-{material.pk}"
        folder = f"{slug}-review-{start.isoformat()}-{end.isoformat()}"
        stamp = exported_at.astimezone(UTC).timetuple()[:6]
        meta = {
            "id": export_id,
            "exported_at": exported_at.astimezone(UTC)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
            "exported_by": _person(actor),
            "purpose": purpose,
            "application": _application(),
            "material": {"id": material.pk, "code": material.code, "name": material.name},
            "period": {
                "start": start.isoformat(),
                "end": end.isoformat(),
                "time_zone": settings.TIME_ZONE,
            },
        }
        listed = []
        with zipfile.ZipFile(spool, "w", zipfile.ZIP_DEFLATED) as archive:

            def add(name, data):
                info = zipfile.ZipInfo(f"{folder}/{name}", date_time=stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(info, data)
                listed.append(
                    {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
                )

            for table in review.tables.values():
                add(table.filename, table.csv().encode())
            add("README.txt", _readme(review, meta).encode())
            summary = {table.key: table.count for table in review.tables.values()}
            manifest = {
                "schema": SCHEMA,
                "export": meta,
                "tables": [
                    {
                        "file": table.filename,
                        "title": table.title,
                        "description": table.description,
                        "rows": table.count,
                        "columns": [heading for _, heading in table.columns],
                    }
                    for table in review.tables.values()
                ],
                "not_held": list(NOT_HELD),
                "files": sorted(listed, key=lambda entry: entry["path"]),
                "verify": "In this folder, run `sha256sum -c SHA256SUMS`: every line must end "
                "in OK.",
            }
            add("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode())
            sums = "".join(
                f"{entry['sha256']}  {entry['path']}\n"
                for entry in sorted(listed, key=lambda entry: entry["path"])
            )
            info = zipfile.ZipInfo(f"{folder}/SHA256SUMS", date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, sums.encode())
        spool.seek(0)
        digest, size = hashlib.sha256(), 0
        for chunk in iter(lambda: spool.read(1024 * 1024), b""):
            digest.update(chunk)
            size += len(chunk)
        spool.seek(0)
    except BaseException:
        spool.close()
        raise
    return Package(
        file=spool,
        filename=f"{folder}.zip",
        size=size,
        sha256=digest.hexdigest(),
        export_id=export_id,
        summary=summary,
    )


def export_review(*, actor, material_pk, start, end, purpose):
    """Build the package, then record who exported it, when, why, for which material and
    period, and its checksum. The package is returned only once its audit event is committed."""
    purpose = clean_purpose(purpose)
    package = build_package(
        actor=actor, material_pk=material_pk, start=start, end=end, purpose=purpose
    )
    try:
        with transaction.atomic():
            require_reader(actor)
            material = Material.objects.get(pk=material_pk)
            record_event(
                actor=actor,
                action=EXPORT_ACTION,
                obj=material,
                after={
                    "export_id": package.export_id,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "package": package.filename,
                    "package_sha256": package.sha256,
                    "package_size": package.size,
                    "rows": package.summary,
                },
                reason=purpose,
            )
    except BaseException:
        package.file.close()
        raise
    return package
