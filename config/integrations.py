"""Explicit adapters between approved catalog evidence and laboratory execution contracts."""

from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef, Q

from analytical.contracts import RequirementHold, parse_method, parse_requirement
from catalog.services import ApplicabilityHold, batch_method_requirements
from sampling.services import (
    assignment_test_requirements,
    current_assignment,
    current_assignments,
    require_additional_rules,
)


class CatalogRequirementProvider:
    """Validate the public catalog/sampling translation; never supply execution defaults."""

    def requirements(self, lot):
        return self._requirements(current_assignment(lot))

    def requirements_by_lot(self, lots):
        assignments = current_assignments([lot.pk for lot in lots])
        requirements = {}
        for lot in lots:
            try:
                requirements[lot.pk] = self._requirements(assignments.get(lot.pk))
            except RequirementHold:
                requirements[lot.pk] = {}
        return requirements

    def _requirements(self, assignment):
        try:
            payloads = assignment_test_requirements(assignment)
        except ApplicabilityHold as exc:
            raise RequirementHold(exc.reasons) from exc
        except (KeyError, TypeError) as exc:
            raise RequirementHold(
                ["Approved requirements lack supported execution policy."]
            ) from exc
        errors = []
        for code, payload in payloads.items():
            try:
                parse_requirement(payload)
            except ValidationError as exc:
                errors.extend(f"{code}: {message}" for message in exc.messages)
        if not payloads:
            errors.append("No required tests in the approved assignment.")
        if errors:
            raise RequirementHold(errors)
        return payloads

    def require_additional_rules(self, lot):
        """Refuse while a rule set version that applies to the lot in addition to its own is
        no longer in force (testing checks the lot's own rule set itself)."""
        require_additional_rules(lot)

    def inspection_refusal(self, lot_id):
        """A changed receipt can leave an existing inspection without an approved basis."""
        from sampling.inspections import correction
        from sampling.models import LotAssignment

        assignment = LotAssignment.objects.filter(
            lot_id=lot_id, superseded_by__isnull=True, payload__has_key="inspections"
        ).first()
        return (correction(assignment) or None) if assignment else None

    def sample_refusal(self, sample, tested):
        """Why this lot sample takes no tests now, or None: its receipt awaits quality
        assessment or was rejected, or its lot's rule set requires a receipt it does not have
        yet (``tested``: whether it already has tests)."""
        from sampling.receipts import testing_refusal

        return testing_refusal(sample, tested)

    @staticmethod
    def _individual_assignments():
        """Only lots whose current assignment calls for individual container evidence."""
        from sampling.models import LotAssignment

        return LotAssignment.objects.filter(
            superseded_by__isnull=True,
            status="ready",
            payload__tests__contains=[{"per_container": True}],
        ).only("lot_id", "payload")

    def marked_assignment(self):
        return Exists(self._individual_assignments().filter(lot_id=OuterRef("pk")))

    def container_records(self, lot_ids):
        from sampling.containers import by_assignment

        assignments = self._individual_assignments().filter(lot_id__in=lot_ids)
        return by_assignment({row.lot_id: row for row in assignments})

    def sample_refusals(self, lot, samples, tested):
        from sampling.receipts import testing_refusals

        return testing_refusals(lot, samples, tested)

    def samples_out_of_testing(self, lot):
        """Ids of the lot's samples rejected on receipt: they answer for nothing."""
        from sampling.receipts import rejected_samples

        return rejected_samples(lot)

    def methods(self):
        result = []
        for payload in batch_method_requirements():
            try:
                parse_method(payload)
            except ValidationError:
                continue
            result.append(payload)
        return result


def method_resources(method_code, method_revision):
    """The suitable resources the approved method version lists (catalog), as plain lines for
    the laboratory checks; ``[]`` when it lists none or no version is named. The approved content
    never changes, so the answer is the same for the whole life of a test frozen to it. A
    version the catalog does not hold approved, of a method it knows, holds the entry rather
    than accept any resource; a method from another requirement source lists nothing here."""
    from catalog.models import Method, MethodRevision

    if method_revision is None:
        return []
    content = (
        MethodRevision.objects.filter(
            method__code=method_code,
            version=method_revision,
            approved_content__isnull=False,
        )
        .values_list("approved_content", flat=True)
        .first()
    )
    if content is None:
        if not Method.objects.filter(code=method_code).exists():
            return []
        raise ValidationError(
            f"Method {method_code} version {method_revision} is not approved here; results "
            "are held."
        )
    return list(content.get("resources") or [])


class MethodHoldingTimes:
    """The sample holding times of approved method versions (settings.ANALYTICAL_HOLDING_TIMES).

    A method version approved with a holding time (catalog, ``core.holding``) asks that testing
    starts within it after sampling. The version is the one a test froze; its approved content
    never changes, so the answer is the same for the test's whole life."""

    def holding_times(self, versions):
        """{(method code, version): frozen ``holding_time``} for the approved versions among
        ``versions`` that state one."""
        from catalog.models import MethodRevision

        versions = {(code, version) for code, version in versions if version is not None}
        if not versions:
            return {}
        query = Q()
        for code, version in versions:
            query |= Q(method__code=code, version=version)
        rows = MethodRevision.objects.filter(query, approved_content__isnull=False).values_list(
            "method__code", "version", "approved_content"
        )
        return {
            (code, version): content["holding_time"]
            for code, version, content in rows
            if content.get("holding_time")
        }


class LaboratoryBench:
    """Bench checks for result entry, evaluated by the laboratory module.

    Testing calls this inside the transaction that records an observation or a batch QC result:
    the analyst needs a current approved qualification for the method, and every instrument and
    reagent or standard lot selected must be fit for use. Where the method version the work is
    recorded under lists the instruments, reagents and standards suitable for it, each one
    selected must be one it lists and every required line must be answered. Success records the
    resource uses and returns the evidence relied on; a refusal is audited after the entry has
    rolled back.

    A result reported by a contract laboratory takes the other door: the laboratory needs a signed
    approval for the method that covers the date of its report.

    When a result is reviewed and when it counts toward a decision, testing asks again about the
    lots it was recorded with (``recheck_lots``).
    """

    def recheck_lots(self, uses, lock=False):
        """The lots each piece of work used, checked again for the day each was used, judged
        on the lots' records now. ``uses`` is ``{test id: [(reagent id, moment), ...]}``;
        returns ``{test id: [finding, ...]}`` for the tests with something to say. A finding is
        a dict: ``kind`` ``unfit`` (the lot was not fit for use that day: ``reasons``), or, for
        a lot or source lot rejected since (``rejected``), ``pending`` (no concluded impact
        assessment of that lot has decided the test), ``affected`` or ``cleared`` (the latest
        concluded one found it affected, or not affected); with ``lot`` (the lot used) and
        ``day``, and ``assessment`` (its ``id``, ``label`` and ``state``) where one names the
        test. ``lock`` holds the lots until the caller's transaction ends."""
        from impact.services import reagent_decisions
        from laboratory.services import recheck_uses

        found = recheck_uses(uses, lock=lock)
        rejected_ids = {
            source.pk
            for entries in found.values()
            for *_, rejected in entries
            for source in rejected
        }
        decisions = reagent_decisions(set(found), rejected_ids)
        result = {}
        for test_id, entries in found.items():
            findings, said = [], set()
            for lot, day, reasons, rejected in entries:
                base = {"lot": lot.identifier, "lot_id": lot.pk, "day": day.isoformat()}
                if reasons:
                    findings.append({**base, "kind": "unfit", "reasons": list(reasons)})
                for source in rejected:
                    if (lot.pk, source.pk) in said:
                        continue
                    said.add((lot.pk, source.pk))
                    item = decisions.get((test_id, source.pk))
                    concluded = item is not None and item.assessment.state == "concluded"
                    kind = (
                        "pending"
                        if not concluded
                        else ("affected" if item.decision == "affected" else "cleared")
                    )
                    findings.append(
                        {
                            **base,
                            "kind": kind,
                            "rejected": source.identifier,
                            "rejected_id": source.pk,
                            "assessment": {
                                "id": item.assessment_id,
                                "label": item.assessment.label,
                                "state": item.assessment.state,
                            }
                            if item is not None
                            else None,
                        }
                    )
            if findings:
                result[test_id] = findings
        return result

    def choices(self, method_code=None, method_revision=None):
        """What the analyst can select; only what the method version lists, when it lists any."""
        from laboratory.services import bench_choices

        return bench_choices(
            method_resources(method_code, method_revision), activity=method_code or ""
        )

    def lock_actor(self, actor):
        from django.db import connection

        from laboratory.services import lock_account

        if not connection.in_atomic_block:
            raise RuntimeError("Bench checks must run inside the result-entry transaction.")
        # The same first lock as signing and every laboratory write, so one person's result
        # entry and signature serialize before either holds a record.
        lock_account(actor)

    def authorize(
        self,
        *,
        actor,
        method_code,
        test_code,
        context_type,
        context_id,
        equipment_ids,
        reagent_ids,
        reason,
        method_revision=None,
    ):
        from analytical.contracts import WorkRefused
        from laboratory.services import UseBlocked, use_in_work

        try:
            return use_in_work(
                actor=actor,
                activity=method_code,
                context_type=context_type,
                context_id=context_id,
                test_code=test_code,
                equipment_ids=equipment_ids,
                reagent_ids=reagent_ids,
                reason=reason,
                suitable=method_resources(method_code, method_revision),
            )
        except UseBlocked as exc:
            raise WorkRefused(
                [
                    {"subject": finding.subject, "reasons": list(finding.reasons)}
                    for finding in exc.findings
                    if not finding.ok
                ]
            ) from exc

    # Readings from balances and meters are taken through the equipment's data connection.

    def connections(self):
        """What the analyst's browser needs to read each connected instrument, by equipment."""
        from laboratory.services import current_connections

        return {pk: c.browser() for pk, c in current_connections().items()}

    def connection(self, connection_id):
        """The evidence of the data connection ``connection_id`` while it is current, else None.
        Locks it, so ending it waits for the reading being taken."""
        from laboratory.models import DeviceConnection

        connection = (
            DeviceConnection.objects.select_for_update(of=("self",))
            .select_related("equipment")
            .filter(pk=connection_id, ended_at__isnull=True)
            .first()
        )
        return connection.evidence() if connection else None

    def current_connections(self, equipment_ids):
        """{equipment id: id of its current data connection}. Called once the result entry
        holds the equipment locks, so no connection changes before the entry commits."""
        from laboratory.services import current_connections

        return {pk: c.pk for pk, c in current_connections(equipment_ids).items()}

    def record_refusal(
        self, *, actor, method_code, test_code, context_type, context_id, refusals, reason
    ):
        from laboratory.services import record_blocked_use

        record_blocked_use(
            actor=actor,
            activity=method_code,
            context_type=context_type,
            context_id=context_id,
            refusals=refusals,
            reason=reason,
        )

    # A result reported by a contract laboratory is checked against that laboratory's approval
    # for the method instead of the analyst and the selected resources.

    def contract_choices(self, method_code):
        from laboratory.contract import contract_choices

        return contract_choices(method_code)

    def authorize_contract(
        self,
        *,
        actor,
        laboratory_id,
        method_code,
        test_code,
        context_type,
        context_id,
        report_number,
        report_date,
    ):
        from analytical.contracts import WorkRefused
        from laboratory.contract import ContractBlocked, use_contract_report

        try:
            return use_contract_report(
                actor=actor,
                laboratory_id=laboratory_id,
                method_code=method_code,
                context_type=context_type,
                context_id=context_id,
                report_number=report_number,
                report_date=report_date,
                test_code=test_code,
            )
        except ContractBlocked as exc:
            raise WorkRefused(
                [{"subject": exc.finding.subject, "reasons": list(exc.finding.reasons)}]
            ) from exc

    def record_contract_refusal(
        self,
        *,
        actor,
        laboratory_id,
        method_code,
        test_code,
        context_type,
        context_id,
        report_number,
        report_date,
        refusals,
        reason,
    ):
        from laboratory.contract import record_blocked_contract

        record_blocked_contract(
            actor=actor,
            laboratory_id=laboratory_id,
            method_code=method_code,
            context_type=context_type,
            context_id=context_id,
            report_number=report_number,
            report_date=report_date,
            refusals=refusals,
            reason=reason,
        )

    def contract_notice(self, evidence):
        from laboratory.contract import reliance_notice

        return reliance_notice(evidence)


class AcceptedSupplierResults:
    """Supplier certificate results accepted in place of a test, read from the lot record.

    Testing never imports the lot's supplier records: the gate asks here which requirements a
    signed acceptance answers, and result entry asks which requirements a proposal or an
    acceptance currently stands for.
    """

    def lot(self, lot):
        from quality.reliance import lot_reliance

        return lot_reliance(lot)

    def standing(self, lot):
        from quality.reliance import standing_codes

        return standing_codes(lot)

    def standing_by_lot(self, lot_ids):
        from quality.reliance import standing_by_lot

        return standing_by_lot(lot_ids)

    def lot_answers_by_lot(self, lots, current):
        from quality.reliance import lot_answers_by_lot

        return lot_answers_by_lot(lots, current)


class TestingUnderReplacement:
    """What replacing a lot's requirements during testing does to the lot's tests.

    The sampling module owns the lot's requirements and never imports testing: it asks here
    which tests carry over and which are superseded, why testing refuses the replacement, and
    has the tests locked and superseded inside the signed transaction. ``requirements`` is
    ``{test_code: payload}`` as testing would receive it for the new requirements.
    """

    def effects(self, lot, requirements):
        """``{"refusals": [...], "tests": [...], "supplier_results": [...]}``, read-only."""
        from analytical import replacement
        from analytical.contracts import supplier_standing

        reasons = replacement.held(requirements)
        rows = replacement.effects(lot, requirements)
        standing = supplier_standing(lot)
        return {
            "refusals": reasons + replacement.refusals(lot, rows),
            "tests": rows,
            "supplier_results": [
                {"test_code": code, "label": standing[code]} for code in sorted(standing)
            ],
        }

    def lock(self, lot):
        from analytical import replacement

        return replacement.lock(lot)

    def apply(self, *, actor, lot, requirements, reason, locked):
        from analytical import replacement

        if reasons := replacement.held(requirements):
            raise ValidationError(reasons)
        return replacement.apply(
            actor=actor, lot=lot, requirements=requirements, reason=reason, locked=locked
        )


class SampleTesting:
    """The testing of lot samples as the sampling module sees it (settings.SAMPLING_TESTING):
    a receipt is recorded before a sample's first tests, and a sample that may still be retested
    is not disposed of while an investigation is open on its lot."""

    def tested(self, sample):
        from analytical.models import AnalyticalTest

        return AnalyticalTest.objects.filter(sample_id=sample.pk).exists()

    def uses(self, sample):
        """What the sample's tests used from it and from its aliquots, withdrawn uses included."""
        from analytical.sample_use import of_sample

        return of_sample(sample)

    def open_investigations(self, lot):
        from analytical.models import Investigation

        return [
            investigation.label
            for investigation in Investigation.objects.filter(lot_id=lot.pk).order_by("pk")
            if investigation.is_open
        ]


class SampleMaterial:
    """What a test of a lot sample takes its portion from, as the testing module sees it
    (settings.ANALYTICAL_SAMPLE_MATERIAL): the sample itself or one of its aliquots, with what
    is left of each (``sampling.aliquots.Source``). ``lock`` locks the sample and the aliquot
    after the lot, the order aliquots are taken and withdrawn in."""

    def sources(self, sample):
        from sampling.aliquots import sources

        return sources(sample)

    def lock(self, sample, aliquot_id=None):
        from sampling.aliquots import lock_source

        return lock_source(sample, aliquot_id)


class StabilityPulls:
    """Stability pulls as the testing module sees them (settings.ANALYTICAL_STABILITY_PULLS).

    A test belongs to the testing of a lot or to a stability pull. For a pull's test the pull
    stands where the lot stands: ``requirements`` are the acceptance criteria of its protocol,
    ``refusal`` says why it takes no more testing, and ``lock`` locks the pulls a transition
    changes, refusing one that takes none (or, with ``refuse`` false, marking it ``closed``),
    so that the transition can advance their revision. ``material`` describes the material
    pulled, which the pull's tests take their portions from.
    """

    def requirements(self, pull):
        from stability import testing

        return testing.requirements(pull)

    def refusal(self, pull):
        from stability import testing

        return testing.refusal(pull)

    def lock(self, pull_ids, refuse=True):
        from stability import testing

        return testing.lock(pull_ids, refuse=refuse)

    def material(self, pull):
        from stability import testing

        return testing.material(pull)


class Reassessments:
    """Reassessments of released lots as the testing module sees them
    (settings.ANALYTICAL_REASSESSMENTS). For a reassessment's test the reassessment stands where
    the lot stands, as a pull does: ``requirements`` are the required tests of the
    specifications in force for the lot, ``refusal`` says why it takes no more testing, and
    ``lock`` locks the reassessments a transition changes (with ``refuse`` false, marking each
    ``closed`` instead of refusing it). ``material`` describes the sample taken for it, which
    its tests take their portions from."""

    def requirements(self, reassessment):
        from quality import reassessment as module

        return module.requirements(reassessment)

    def refusal(self, reassessment):
        from quality import reassessment as module

        return module.refusal(reassessment)

    def lock(self, reassessment_ids, refuse=True):
        from quality import reassessment as module

        return module.lock(reassessment_ids, refuse=refuse)

    def material(self, reassessment):
        from quality import reassessment as module

        return module.material(reassessment)


class CleaningSamples:
    """Samples taken from production equipment after cleaning, as the testing module sees them
    (settings.ANALYTICAL_CLEANING_SAMPLES). For a cleaning sample's test the verification stands
    where the lot stands: ``requirements`` are the residues of the sample's location in the
    approved plan version, ``refusal`` says why it takes no more testing, and ``lock`` locks the
    verifications of the samples (with ``refuse`` false, marking each ``closed`` instead of
    refusing it). It describes no material: no quantity used is recorded on a cleaning sample."""

    def requirements(self, sample):
        from cleaning import testing

        return testing.requirements(sample)

    def refusal(self, sample):
        from cleaning import testing

        return testing.refusal(sample)

    def lock(self, sample_ids, refuse=True):
        from cleaning import testing

        return testing.lock(sample_ids, refuse=refuse)


class LaboratoryReviewers:
    """Who may review a test's results beyond the reviewer role (settings.ANALYTICAL_REVIEWERS).

    A method version approved with ``requires_review_qualification`` (catalog) asks that whoever
    reviews or returns a result of it holds an approved, current qualification to review that
    method (laboratory). The version is the one the test froze; its approved content never
    changes, so the answer is the same for the test's whole life. ``check`` returns the evidence
    to freeze on the test, ``{}`` where the version asks for nothing, or the reason for refusal.
    """

    def asks(self, *, method_code, method_revision):
        """Whether the approved method version asks for qualified reviewers."""
        from catalog.models import MethodRevision

        content = (
            MethodRevision.objects.filter(
                method__code=method_code,
                version=method_revision,
                approved_content__isnull=False,
            )
            .values_list("approved_content", flat=True)
            .first()
        )
        return bool((content or {}).get("requires_review_qualification"))

    def check(self, *, actor, method_code, method_revision, lock=False):
        from laboratory.services import review_finding

        if not self.asks(method_code=method_code, method_revision=method_revision):
            return {}, None
        finding = review_finding(actor=actor, activity=method_code, lock=lock)
        if not finding.ok:
            return None, " ".join(finding.reasons)
        return {
            "activity": method_code,
            "method_revision": method_revision,
            "qualification": finding.evidence["qualification"],
        }, None

    def describe(self, evidence):
        """The qualification frozen on a reviewed test, as a label and its page, or None."""
        from django.urls import reverse

        pk = (evidence or {}).get("qualification")
        if not isinstance(pk, int):
            return None
        return {
            "label": f"QUAL-{pk}",
            "href": reverse("laboratory:qualification_detail", args=[pk]),
        }


def report_holds(lot):
    from stability.gates import lot_hold_evidence

    return [
        {"id": item["hold"], "status": item["state"], "description": item["reason"]}
        for item in lot_hold_evidence(lot)["holds"]
    ]


def report_methods(lot):
    if not lot.disposition_evidence:
        return None
    from reporting.evidence import frozen_assignment_payload

    source = frozen_assignment_payload(lot)
    if source is None:
        return None  # Reporting holds native evidence with a missing/mismatched signed assignment.
    return [test["method"] for test in source["tests"] if test["required"]]
