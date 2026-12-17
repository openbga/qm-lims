from functools import cached_property

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q

from core.decision_rules import NON_BINARY, STATEMENT_TONES, STATEMENTS
from core.device_formats import visible
from laboratory.organisms import IdentificationRecord, identification_constraints
from laboratory.stock import STOCK_UNITS, quantity_text

from .contracts import (
    LESS_THAN,
    OUTCOMES,
    Reading,
    bench_resources,
    contract_source,
    parse_method,
    parse_requirement,
    reported_source,
)

DECIMAL = {"max_digits": 20, "decimal_places": 8}


class QCBatch(models.Model):
    class State(models.TextChoices):
        OPEN = "open", "Open"
        REJECTED = "rejected", "Rejected"

    number = models.CharField(max_length=80, unique=True)
    method_code = models.CharField(max_length=80)
    method = models.JSONField()
    method_hash = models.CharField(max_length=64)
    state = models.CharField(max_length=16, choices=State.choices, default=State.OPEN)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "QC batch"
        verbose_name_plural = "QC batches"

    def __str__(self):
        return self.number

    @cached_property
    def method_spec(self):
        return parse_method(self.method)

    def current_qc(self):
        return self.qc_results.filter(correction__isnull=True).select_related("recorded_by")

    def qc_status(self):
        """Return (status, checks) where status is incomplete, failed or passed."""
        current = {r.check_code: r for r in self.current_qc()}
        checks, status = [], "passed"
        for check in self.method_spec.qc_checks:
            result = current.get(check.code)
            conforms = None if result is None else check.conforms(result.value)
            checks.append({"check": check, "result": result, "conforms": conforms})
            if conforms is False:
                status = "failed"
            elif conforms is None and status != "failed":
                status = "incomplete"
        return status, checks


class QCResult(models.Model):
    batch = models.ForeignKey(QCBatch, on_delete=models.PROTECT, related_name="qc_results")
    check_code = models.CharField(max_length=40)
    value = models.DecimalField(**DECIMAL)
    value_text = models.CharField(max_length=40, help_text="Value exactly as entered")
    unit = models.CharField(max_length=40)
    raw_reference = models.CharField(max_length=200)
    supersedes = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="correction"
    )
    reason = models.TextField(blank=True)
    eligibility = models.JSONField(
        default=dict,
        blank=True,
        help_text="Analyst qualification and equipment and reagent evidence at acceptance",
    )
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["check_code", "recorded_at", "pk"]

    @property
    def equipment_used(self):
        return bench_resources(self.eligibility)[0]

    @property
    def reagents_used(self):
        return bench_resources(self.eligibility)[1]


# What a test names instead of a lot, when it names none (``AnalyticalTest.subject_field``).
DETACHED = ("pull", "reassessment", "cleaning_sample")


class AnalyticalTest(models.Model):
    class Kind(models.TextChoices):
        ORIGINAL = "original", "Original"
        RETEST = "retest", "Retest"
        RESAMPLE = "resample", "Resample"
        RERUN = "rerun", "Rerun after QC failure"
        REVISED = "revised", "Repeat under replaced requirements"
        # Follows a test that a signed record says cannot be completed, on the same sample or
        # on a new sample of the lot (``record_not_completed``); needs no investigation.
        REPEAT = "repeat", "Repeat of a test not completed"

    class State(models.TextChoices):
        OPEN = "open", "Open"
        SUBMITTED = "submitted", "Awaiting review"
        REVIEWED = "reviewed", "Reviewed"
        INVALIDATED = "invalidated", "Invalidated"
        # The lot's requirements were replaced and this test's requirement is no longer one of
        # them. The test and everything recorded on it are kept; it takes no more work and
        # never answers a requirement.
        SUPERSEDED = "superseded", "Superseded"
        # A quality person signed that the test cannot be completed (its sample was lost, an
        # instrument failed...). Everything recorded on it is kept, with what the signature
        # froze in ``not_completed_record``; it takes no more work and answers nothing.
        NOT_COMPLETED = "not_completed", "Not completed"

    class NotCompletedCause(models.TextChoices):
        SAMPLE = "sample", "The sample was lost, damaged or used up"
        HANDLING = "handling", "An error in preparing or running the test"
        EQUIPMENT = "equipment", "Equipment, reagent or standard failure"
        OTHER = "other", "Another cause, stated in the reason"

    # A test belongs to the testing of a lot (``lot`` and ``sample``), to a stability pull
    # (``pull``) or to a reassessment (below), never to two. A stability test names no lot:
    # nothing that reads a lot's tests can count it, so the record of a released lot is not
    # changed by its stability studies.
    lot = models.ForeignKey(
        "quality.Lot", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    sample = models.ForeignKey(
        "quality.Sample", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    pull = models.ForeignKey(
        "stability.Pull", null=True, blank=True, on_delete=models.PROTECT, related_name="tests"
    )
    # Or to the reassessment of a released lot (``reassessment``): like a pull's test it names
    # no lot, so the record of the lot it examines again is not changed.
    reassessment = models.ForeignKey(
        "quality.Reassessment",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tests",
    )
    # Or to a sample taken from production equipment after cleaning (``cleaning_sample``): like
    # the others it names no lot.
    cleaning_sample = models.ForeignKey(
        "cleaning.Sample",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tests",
    )
    test_code = models.CharField(max_length=80)
    requirement = models.JSONField()
    requirement_hash = models.CharField(max_length=64)
    kind = models.CharField(max_length=16, choices=Kind.choices, default=Kind.ORIGINAL)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="children"
    )
    investigation = models.ForeignKey(
        "Investigation", null=True, blank=True, on_delete=models.PROTECT, related_name="tests"
    )
    batch = models.ForeignKey(
        QCBatch, null=True, blank=True, on_delete=models.PROTECT, related_name="tests"
    )
    state = models.CharField(max_length=16, choices=State.choices, default=State.OPEN)
    mean_value = models.DecimalField(null=True, blank=True, **DECIMAL)
    reportable_value = models.DecimalField(null=True, blank=True, **DECIMAL)
    reportable_text = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="Reportable result as frozen at submission, e.g. 99.8, <10 or Absent",
    )
    conforms = models.BooleanField(null=True, blank=True)
    evaluated_at = models.DateTimeField(null=True, blank=True)
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    not_completed_record = models.JSONField(
        default=dict,
        blank=True,
        help_text="What the signed record that the test cannot be completed froze; empty "
        "for every other test",
    )
    review_evidence = models.JSONField(
        default=dict,
        blank=True,
        help_text="The reviewer's qualification relied on at review, where the method version "
        "asks for qualified reviewers; empty otherwise",
    )
    # Mass variation: the assay result A the units were judged with, frozen at submission with
    # the result and cleared when the test is returned (``analytical.mass_variation.frozen``).
    assay_result = models.JSONField(
        default=dict,
        blank=True,
        help_text="Mass variation: the assay result A the units were judged with, frozen at "
        "submission; empty otherwise",
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["lot_id", "sample_id", "test_code", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["sample", "test_code"],
                condition=Q(kind="original"),
                name="analytical_one_original_test",
            ),
            models.CheckConstraint(
                condition=(Q(kind="original") & Q(parent__isnull=True))
                | (~Q(kind="original") & Q(parent__isnull=False)),
                name="analytical_test_lineage",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["original", "rerun", "revised", "repeat"])
                | Q(investigation__isnull=False),
                name="analytical_retest_has_investigation",
            ),
            models.CheckConstraint(
                condition=Q(
                    lot__isnull=False,
                    sample__isnull=False,
                    pull__isnull=True,
                    reassessment__isnull=True,
                    cleaning_sample__isnull=True,
                )
                | Q(
                    lot__isnull=True,
                    sample__isnull=True,
                    pull__isnull=False,
                    reassessment__isnull=True,
                    cleaning_sample__isnull=True,
                )
                | Q(
                    lot__isnull=True,
                    sample__isnull=True,
                    pull__isnull=True,
                    reassessment__isnull=False,
                    cleaning_sample__isnull=True,
                )
                | Q(
                    lot__isnull=True,
                    sample__isnull=True,
                    pull__isnull=True,
                    reassessment__isnull=True,
                    cleaning_sample__isnull=False,
                ),
                name="analytical_test_subject_of_four",
            ),
            models.UniqueConstraint(
                fields=["pull", "test_code"],
                condition=Q(kind="original"),
                name="analytical_one_original_pull_test",
            ),
            models.UniqueConstraint(
                fields=["reassessment", "test_code"],
                condition=Q(kind="original"),
                name="analytical_one_original_reassessment_test",
            ),
            models.UniqueConstraint(
                fields=["cleaning_sample", "test_code"],
                condition=Q(kind="original"),
                name="analytical_one_original_cleaning_test",
            ),
            # A pull is retested on the material that was pulled: it has no other sample, and
            # its requirements are not replaced.
            models.CheckConstraint(
                condition=Q(pull__isnull=True)
                | Q(kind__in=["original", "retest", "rerun", "repeat"]),
                name="analytical_pull_test_kind",
            ),
            # So is a reassessment, on the sample taken for it.
            models.CheckConstraint(
                condition=Q(reassessment__isnull=True)
                | Q(kind__in=["original", "retest", "rerun", "repeat"]),
                name="analytical_reassessment_test_kind",
            ),
            # And a cleaning sample on the same sample: cleaning again is a new verification.
            models.CheckConstraint(
                condition=Q(cleaning_sample__isnull=True)
                | Q(kind__in=["original", "retest", "rerun", "repeat"]),
                name="analytical_cleaning_test_kind",
            ),
            # The record exists exactly when the test was recorded as not completed.
            models.CheckConstraint(
                condition=(Q(state="not_completed") & ~Q(not_completed_record={}))
                | (~Q(state="not_completed") & Q(not_completed_record={})),
                name="analytical_test_not_completed_record",
            ),
            # The reviewer's qualification is recorded only by the review, and kept after it.
            models.CheckConstraint(
                condition=Q(review_evidence={}) | Q(state__in=["reviewed", "invalidated"]),
                name="analytical_test_review_evidence",
            ),
            # The assay result is frozen by the submission only, with the result.
            models.CheckConstraint(
                condition=Q(assay_result={}) | Q(evaluated_at__isnull=False),
                name="analytical_test_assay_result",
            ),
        ]

    def __str__(self):
        return f"T-{self.pk} {self.test_code}"

    @property
    def label(self):
        return f"T-{self.pk}"

    @property
    def is_stability(self):
        return self.pull_id is not None

    @property
    def is_reassessment(self):
        return self.reassessment_id is not None

    @property
    def is_cleaning(self):
        return self.cleaning_sample_id is not None

    @property
    def subject_field(self):
        """The column naming what the test belongs to: "lot", or one of ``DETACHED``."""
        for field in DETACHED:
            if getattr(self, f"{field}_id") is not None:
                return field
        return "lot"

    @property
    def detached(self):
        """A test of a stability pull, a reassessment or a cleaning sample: it names no lot."""
        return self.lot_id is None

    @property
    def source_lot(self):
        """The lot the tested material comes from, for display: the lot under test or, for a
        stability test or a reassessment, the lot of the pull's study or the lot reassessed.
        Neither is part of that lot's record. None for a cleaning sample, which comes from
        production equipment."""
        if self.pull_id is not None:
            return self.pull.study.lot
        if self.reassessment_id is not None:
            return self.reassessment.lot
        if self.cleaning_sample_id is not None:
            return None
        return self.lot

    @property
    def subject_number(self):
        """The lot number shown with the test or, for a cleaning sample, the identifier of the
        production equipment it was taken from."""
        if self.cleaning_sample_id is not None:
            return self.cleaning_sample.verification.version.plan.equipment
        return self.source_lot.number

    @property
    def sample_text(self):
        """What was tested: the sample's reference, the stability pull, the reassessment or the
        cleaning sample."""
        if self.pull_id is not None:
            return self.pull.label
        if self.reassessment_id is not None:
            return self.reassessment.label
        if self.cleaning_sample_id is not None:
            return self.cleaning_sample.reference
        return self.sample.reference

    @property
    def material_text(self):
        """What was tested, named: "sample S-1", "stability pull ...", "reassessment RA-1" or
        "cleaning sample CV-1-bowl"."""
        if self.pull_id is not None:
            return f"stability pull {self.pull.label}"
        if self.reassessment_id is not None:
            return f"{self.holder_word} {self.reassessment.label}"
        if self.cleaning_sample_id is not None:
            return f"cleaning sample {self.cleaning_sample.reference}"
        return f"sample {self.sample.reference}"

    @property
    def subject_heading(self):
        """The label of ``subject_text``."""
        if self.pull_id is not None:
            return "Lot and stability pull"
        if self.reassessment_id is not None:
            return f"Lot and {self.holder_word}"
        if self.cleaning_sample_id is not None:
            return "Equipment and cleaning sample"
        return "Lot and sample"

    @property
    def subject_text(self):
        """Lot and sample, lot and stability pull, lot and reassessment, or equipment and
        cleaning sample, on one line."""
        if self.lot_id is None:
            return f"{self.subject_number} / {self.material_text}"
        return f"{self.lot.number} / {self.sample.reference}"

    @property
    def material_taken(self):
        """The material a test of a stability pull, a reassessment or a cleaning sample is
        retested or repeated on, in words."""
        if self.reassessment_id is not None:
            return f"the sample taken for the {self.holder_word}"
        if self.cleaning_sample_id is not None:
            return "the cleaning sample"
        return "the material that was pulled"

    @property
    def holder_word(self):
        """What an open investigation of this test holds: "lot", "pull", "reassessment" or
        "cleaning verification"."""
        if self.pull_id is not None:
            return "pull"
        if self.reassessment_id is not None:
            return self.reassessment.subject_name.lower()
        if self.cleaning_sample_id is not None:
            return "cleaning verification"
        return "lot"

    @property
    def subject_url(self):
        from django.urls import reverse

        _, name, args = self.subject_page
        return reverse(name, args=args)

    @property
    def subject_page(self):
        """(label, URL name, args) of the page the test is reached from: its lot's testing
        page, its stability pull, its reassessment or its cleaning verification."""
        if self.pull_id is not None:
            return self.pull.label, "stability:pull_detail", [self.pull_id]
        if self.reassessment_id is not None:
            return self.reassessment.label, self.reassessment.detail_name, [self.reassessment_id]
        if self.cleaning_sample_id is not None:
            verification = self.cleaning_sample.verification
            return verification.identifier, "cleaning:verification_detail", [verification.pk]
        return self.lot.number, "analytical:lot_testing", [self.lot_id]

    @cached_property
    def spec(self):
        return parse_requirement(self.requirement)

    @cached_property
    def judged_spec(self):
        """The requirement the units are judged by: for mass variation with the assay result A
        bound, the one frozen at submission or, before it, the one that counts now (none while
        none does, so the units are not judged). ``spec`` for any other test."""
        spec = self.spec
        if not spec.is_mass_variation:
            return spec
        from .mass_variation import assay_value

        return spec.with_assay(assay_value(self))

    @property
    def reportable_display(self):
        """Reportable result as frozen at submission, e.g. 99.8, <10 or Absent ("" if none).

        Tests submitted before the text was frozen fall back to formatting the numeric value at
        the approved reporting precision.
        """
        if self.reportable_text:
            return self.reportable_text
        if self.reportable_value is None:
            return ""
        return self.spec.format_value(self.reportable_value)

    @property
    def reportable_with_unit(self):
        text = self.reportable_display
        unit = self.spec.unit
        return f"{text} {unit}" if text and unit and not self.spec.unit_plan else text

    @property
    def reading_label(self):
        return "sample unit" if self.spec.unit_plan else "replicate"

    def current_observations(self):
        return self.observations.filter(correction__isnull=True).select_related("recorded_by")

    @cached_property
    def statement(self):
        """Under a non-binary decision rule, the statement of the evaluated result
        (``core.decision_rules.PASS`` ... ``FAIL``), from the current replicates; None for a
        test of any other line, a result not evaluated or one no longer standing. Read only
        where the line states such a rule, so lists of other tests run no query for it."""
        rule = (self.requirement or {}).get("decision_rule")
        if (
            not isinstance(rule, dict)
            or rule.get("rule") != NON_BINARY
            or self.conforms is None
            or self.state not in (self.State.SUBMITTED, self.State.REVIEWED)
            or not self.spec.is_non_binary
        ):
            return None
        try:
            return self.spec.statement([o.reading for o in self.current_observations()])
        except ValidationError:
            return None

    @property
    def statement_label(self):
        return STATEMENTS.get(self.statement, "")

    @property
    def statement_tone(self):
        return STATEMENT_TONES.get(self.statement, "neutral")

    def units_due(self, current=None):
        """How many replicates the test needs before it can be submitted: the approved
        replicates or, for a test judged in stages, the units of the stage reached."""
        spec = self.judged_spec
        if not spec.is_staged:
            return spec.replicates
        current = self.current_observations() if current is None else current
        from core.stage_tests import StageTableError

        try:
            return spec.units_due([o.reading for o in current])
        except StageTableError:
            # Units the table cannot judge: the test cannot be submitted, and the most units it
            # can hold are asked for, so the page still opens for a correction.
            return spec.most_units

    def stage_record(self, current=None):
        """For a test judged in stages, the stage its units reached, as frozen evidence:
        {"reached", "of", "units"}, and "quantity": "acceptance_value" when the result is the
        acceptance value, "quantity": "outcome" with the units that conform ("conforming")
        when it is a qualitative outcome, or "quantity": "nonconforming" with what is counted
        ("counts") and the units inspected ("inspected") when it is the count of a plan of
        sampling by attributes, whose "units" are the samples. Mass variation adds the assay
        result A it was judged with ("assay"). None for any other test, or units the table
        cannot judge."""
        from core import stage_tests
        from core.stage_tests import StageTableError

        spec = self.judged_spec
        if not spec.is_staged:
            return None
        current = self.current_observations() if current is None else current
        readings = [o.reading for o in current]
        try:
            progress = spec.progress(readings)
        except StageTableError:
            return None
        quantity = {}
        # Present only when the result is the acceptance value or an outcome rather than the
        # mean, so the evidence of a dissolution result keeps its shape.
        if spec.stages.by_acceptance_value:
            quantity = {"quantity": stage_tests.AV}
            if self.assay_result:
                quantity["assay"] = self.assay_result
                quantity["mass_unit"] = spec.reading_unit
        elif spec.stages.by_outcome:
            conforming = sum(1 for r in readings if r.outcome == spec.expected_result)
            quantity = {"quantity": stage_tests.OUTCOME, "conforming": conforming}
        elif spec.stages.by_count:
            quantity = {
                "quantity": stage_tests.NONCONFORMING,
                "counts": spec.stages.counts,
                "inspected": spec.stages.inspected[progress.recorded - 1]
                if progress.recorded
                else 0,
            }
        return {
            "reached": progress.reached,
            "of": len(spec.stages.stages),
            "units": progress.recorded,
            **quantity,
        }

    def contract_source(self):
        """The contract laboratory evidence when every current observation was reported by a
        contract laboratory, otherwise None. A test never mixes the two origins."""
        return reported_source(self.current_observations())

    def raw_file_list(self):
        """Raw-data files for display, oldest first, without loading their stored bytes."""
        return self.raw_files.defer("content").select_related("uploaded_by")


class Observation(models.Model):
    """One replicate observation. Rows are append-only; a correction is a new linked row.

    ``eligibility`` is the evidence relied on when the row was accepted: the analyst's
    qualification and the resources used at this bench, or, under ``contract``, the approval and
    the report of the contract laboratory that reported the replicate.
    """

    test = models.ForeignKey(AnalyticalTest, on_delete=models.PROTECT, related_name="observations")

    class Qualifier(models.TextChoices):
        NONE = "", "As recorded"
        LESS_THAN = LESS_THAN, "Less than"

    replicate = models.PositiveSmallIntegerField()
    value = models.DecimalField(
        null=True, blank=True, help_text="Numeric value; empty for a qualitative result", **DECIMAL
    )
    qualifier = models.CharField(
        max_length=1, choices=Qualifier.choices, blank=True, default=Qualifier.NONE
    )
    outcome = models.CharField(
        max_length=20,
        choices=list(OUTCOMES.items()),
        blank=True,
        default="",
        help_text="Qualitative outcome; blank for a numeric or count result",
    )
    value_text = models.CharField(max_length=40, help_text="Result exactly as recorded")
    observed_text = models.CharField(
        max_length=200,
        blank=True,
        default="",
        help_text="What was observed; required for a qualitative result",
    )
    unit = models.CharField(max_length=40, blank=True, help_text="Blank for a qualitative result")
    raw_reference = models.CharField(max_length=200)
    supersedes = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="correction"
    )
    reason = models.TextField(blank=True)
    eligibility = models.JSONField(
        default=dict, blank=True, help_text="Analyst qualification evidence at acceptance"
    )
    inputs = models.JSONField(
        default=list,
        blank=True,
        help_text="Calculation inputs as entered, in input order; empty for an entered result",
    )
    calculation = models.JSONField(
        default=dict,
        blank=True,
        help_text="Calculation applied (method, revision, formula, unit, decimals); empty for an "
        "entered result",
    )
    # An imported replicate: the raw-data file of the test it was read from, with the row and
    # the cells as read (``imports.import_observations``). Empty for a replicate entered by hand.
    source_file = models.ForeignKey(
        "RawDataFile",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="imported_observations",
    )
    source = models.JSONField(
        default=dict,
        blank=True,
        help_text="Row of the instrument export and the cells read from it; empty when entered "
        "by hand",
    )
    # A replicate counted on plates: the plates it was calculated from (``PlateSet``), read for
    # the same replicate. ``inputs`` then holds the dilutions with each plate's colonies and
    # ``calculation`` the plate count applied and the dilution used (``analytical.plates``).
    plate_set = models.ForeignKey(
        "PlateSet",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="observations",
    )
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["replicate", "recorded_at", "pk"]
        constraints = [
            # An imported replicate names its file and the row it was read from; one entered by
            # hand names neither. A correction is always entered by hand.
            models.CheckConstraint(
                condition=(Q(source_file__isnull=True) & Q(source={}))
                | (Q(source_file__isnull=False) & ~Q(source={}) & Q(supersedes__isnull=True)),
                name="analytical_observation_source",
            ),
            # A calculated value always keeps its inputs and the calculation applied, and is a
            # number as calculated: never reported as less than a value, except a count of
            # plates on which no colony grew. A count of plates is never imported.
            models.CheckConstraint(
                condition=(Q(inputs=[]) & Q(calculation={}) & Q(plate_set__isnull=True))
                | (
                    ~Q(inputs=[])
                    & ~Q(calculation={})
                    & Q(value__isnull=False)
                    & Q(qualifier="")
                    & Q(outcome="")
                    & Q(plate_set__isnull=True)
                )
                | (
                    ~Q(inputs=[])
                    & ~Q(calculation={})
                    & Q(value__isnull=False)
                    & Q(qualifier__in=["", LESS_THAN])
                    & Q(outcome="")
                    & Q(plate_set__isnull=False)
                    & Q(source_file__isnull=True)
                ),
                name="analytical_observation_calculated",
            ),
            models.CheckConstraint(
                condition=(
                    ~Q(outcome="")
                    & Q(value__isnull=True)
                    & Q(qualifier="")
                    & ~Q(observed_text__regex=r"^\s*$")
                )
                | (Q(outcome="") & Q(value__isnull=False) & Q(qualifier__in=["", LESS_THAN])),
                name="analytical_observation_shape",
            ),
        ]

    @property
    def reading(self):
        return Reading(
            value=self.value,
            qualifier=self.qualifier,
            outcome=self.outcome,
            text=self.value_text,
            estimated=self.is_plate_count and bool((self.calculation or {}).get("estimated")),
        )

    @property
    def is_calculated(self):
        return bool(self.calculation)

    @property
    def is_imported(self):
        return self.source_file_id is not None

    @property
    def is_plate_count(self):
        return self.plate_set_id is not None

    @property
    def contract(self):
        """Evidence that a contract laboratory reported this replicate, or None."""
        return contract_source(self.eligibility)

    @property
    def equipment_used(self):
        return bench_resources(self.eligibility)[0]

    @property
    def reagents_used(self):
        return bench_resources(self.eligibility)[1]


class Investigation(models.Model):
    class Phase(models.TextChoices):
        LABORATORY = "laboratory", "Phase I laboratory investigation"
        FULL = "full", "Phase II full investigation"
        CLOSED = "closed", "Closed"

    class Outcome(models.TextChoices):
        INVALIDATED = "invalidated", "Original result invalidated: assignable cause"
        CONFIRMED = "confirmed", "Out-of-specification result confirmed"

    # The lot whose record the investigation belongs to; none for a stability test, whose
    # investigation holds the pull and never the lot.
    lot = models.ForeignKey(
        "quality.Lot", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    test = models.OneToOneField(
        AnalyticalTest, on_delete=models.PROTECT, related_name="triggered_investigation"
    )
    trigger = models.CharField(max_length=200)
    phase = models.CharField(max_length=16, choices=Phase.choices, default=Phase.LABORATORY)
    outcome = models.CharField(max_length=16, choices=Outcome.choices, blank=True)
    assignable_cause = models.TextField(blank=True)
    conclusion = models.TextField(blank=True)
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    opened_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    # The nonconformance as the signed conclusion keeps it (nonconformances.services.settle):
    # the reference recorded, or the reason none is needed; empty until then, and when none was
    # given for a result that was not confirmed.
    nonconformance = models.JSONField(default=dict, db_default={}, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["-opened_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(phase="closed") & ~Q(outcome="") & Q(closed_at__isnull=False))
                | (~Q(phase="closed") & Q(outcome="") & Q(closed_at__isnull=True)),
                name="analytical_investigation_closure",
            ),
            models.CheckConstraint(
                condition=Q(phase="closed") | Q(nonconformance={}),
                name="analytical_investigation_nonconformance_kept",
            ),
        ]

    def __str__(self):
        return self.label

    @property
    def label(self):
        return f"INV-{self.pk}"

    @property
    def is_open(self):
        return self.phase != self.Phase.CLOSED

    @property
    def is_stability(self):
        return self.test.pull_id is not None


class InvestigationEntry(models.Model):
    class Kind(models.TextChoices):
        ASSESSMENT = "assessment", "Laboratory assessment"
        HYPOTHESIS = "hypothesis", "Hypothesis or test plan"
        EVIDENCE = "evidence", "Evidence"
        ESCALATION = "escalation", "Escalation"
        PLAN = "plan", "Authorized retest or resample"
        IMPACT = "impact", "Impact on other lots or products"

    investigation = models.ForeignKey(
        Investigation, on_delete=models.PROTECT, related_name="entries"
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    text = models.TextField()
    external_reference = models.CharField(max_length=200, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name_plural = "investigation entries"


class RawDataFile(models.Model):
    """A file of raw data attached to a test, kept exactly as received. Rows are append-only."""

    test = models.ForeignKey(AnalyticalTest, on_delete=models.PROTECT, related_name="raw_files")
    filename = models.CharField(max_length=200, help_text="Base name of the uploaded file")
    content_type = models.CharField(
        max_length=100, blank=True, help_text="Type declared by the browser; informational only"
    )
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    content = models.BinaryField()
    description = models.CharField(max_length=200, help_text="What the file is")
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["uploaded_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["test", "sha256"], name="analytical_rawfile_unique"),
            models.CheckConstraint(condition=Q(size__gt=0), name="analytical_rawfile_not_empty"),
        ]

    def __str__(self):
        return self.filename


class InstrumentReading(models.Model):
    """One reading taken for a test from a balance or meter connected to the analyst's computer,
    kept exactly as the device sent it.

    Every reading is kept, whether or not a replicate records it. ``connection`` is the data
    connection the reading was taken through, as it stood (laboratory ``DeviceConnection``
    evidence). ``target`` is what the reading was taken for: ``value`` for a result entered
    directly, otherwise the code of a calculation input. Rows are append-only; only
    ``observation`` is set, once, by the replicate that records the reading (migration 0012).
    """

    test = models.ForeignKey(
        AnalyticalTest, on_delete=models.PROTECT, related_name="instrument_readings"
    )
    target = models.CharField(max_length=40)
    label = models.CharField(max_length=160, help_text="What was read, as the form named it")
    connection = models.JSONField(help_text="Data connection relied on, as it stood")
    request = models.CharField(max_length=200, help_text="What the browser sent to the device")
    response = models.TextField(help_text="What the device sent, exactly as received")
    value = models.DecimalField(**DECIMAL)
    value_text = models.CharField(max_length=40, help_text="The number as the device wrote it")
    unit = models.CharField(max_length=40)
    serial_number = models.CharField(
        max_length=40, blank=True, help_text="Serial number the device reported, if its format does"
    )
    read_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    read_at = models.DateTimeField(auto_now_add=True)
    observation = models.ForeignKey(
        Observation,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="instrument_readings",
    )

    class Meta:
        ordering = ["read_at", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(response="") & ~Q(request="") & ~Q(unit="") & ~Q(target=""),
                name="analytical_reading_stated",
            ),
            # A replicate records a reading once, for one of its values.
            models.UniqueConstraint(
                fields=["observation", "target"],
                condition=Q(observation__isnull=False),
                name="analytical_reading_once_per_value",
            ),
        ]

    @property
    def asset_id(self):
        return self.connection.get("asset_id", "")

    @property
    def response_text(self):
        """What the device sent, with its line endings shown."""
        return visible(self.response)

    def __str__(self):
        return f"{self.label} {self.value_text} {self.unit} from {self.asset_id}"


class PlateSet(models.Model):
    """The agar plates of one replicate of a test counted on plates, from the moment they go
    into the incubator until they are read (``analytical.plates``); for a most probable number,
    the tubes of the replicate.

    ``dilutions`` are the dilutions as plated (factor, volume on each plate in mL, number of
    plates), from the least to the most diluted; tubes keep ``tubes`` in place of ``plates``,
    with the volume in each tube, and ``counts`` then holds the positive tubes of each dilution.
    ``incubator`` and ``eligibility`` are the bench evidence relied on when the plates went in:
    the incubator, the other equipment and the lots (such as the medium) used, and the analyst's
    qualification. Times are the server's.

    A plate set ends once (migration 0014 guards it): it is read (an observation of the same
    replicate is calculated from its colonies), found not countable (the colonies are kept, no
    result is calculated) or set aside with the reason (dropped or contaminated plates, an
    incubator failure, a reading missed). Nothing else ever changes and it is never deleted.
    """

    class Outcome(models.TextChoices):
        INCUBATING = "", "Incubating"
        READ = "read", "Read"
        NOT_COUNTABLE = "not_countable", "Not countable"
        SET_ASIDE = "set_aside", "Set aside"

    test = models.ForeignKey(AnalyticalTest, on_delete=models.PROTECT, related_name="plate_sets")
    replicate = models.PositiveSmallIntegerField()
    dilutions = models.JSONField(help_text="Dilutions as plated, least diluted first")
    incubator = models.JSONField(help_text="The incubator, as the bench evidence names it")
    temperature_in = models.DecimalField(
        max_digits=5, decimal_places=1, help_text="Incubator temperature (°C) as the plates went in"
    )
    eligibility = models.JSONField(help_text="Bench evidence relied on when the plates went in")
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    started_at = models.DateTimeField()
    outcome = models.CharField(
        max_length=16, choices=Outcome.choices, blank=True, default=Outcome.INCUBATING
    )
    counts = models.JSONField(
        default=list,
        blank=True,
        help_text="Colonies of each plate as first read, by dilution; empty unless read",
    )
    temperature_out = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        null=True,
        blank=True,
        help_text="Incubator temperature (°C) when the plates were read",
    )
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    ended_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True, help_text="Why the plates were set aside or not counted")
    raw_reference = models.CharField(
        max_length=200,
        blank=True,
        help_text="Where the original reading is kept; blank unless read or not countable",
    )
    end_evidence = models.JSONField(
        default=dict,
        blank=True,
        help_text="Bench evidence relied on when the plates were read, found not countable or "
        "set aside: the analyst's qualification",
    )

    class Meta:
        ordering = ["test_id", "replicate"]
        constraints = [
            models.UniqueConstraint(
                fields=["test", "replicate"], name="analytical_plateset_one_per_replicate"
            ),
            models.CheckConstraint(
                condition=Q(replicate__gte=1, replicate__lte=32767),
                name="analytical_plateset_replicate",
            ),
            models.CheckConstraint(
                condition=(
                    Q(outcome="")
                    & Q(counts=[])
                    & Q(temperature_out__isnull=True)
                    & Q(ended_by__isnull=True)
                    & Q(ended_at__isnull=True)
                    & Q(note="")
                    & Q(raw_reference="")
                    & Q(end_evidence={})
                )
                | (
                    Q(outcome="read")
                    & ~Q(counts=[])
                    & Q(temperature_out__isnull=False)
                    & Q(ended_by__isnull=False)
                    & Q(ended_at__isnull=False)
                    & ~Q(raw_reference__regex=r"^\s*$")
                    & ~Q(end_evidence={})
                )
                | (
                    Q(outcome="not_countable")
                    & ~Q(counts=[])
                    & Q(temperature_out__isnull=False)
                    & Q(ended_by__isnull=False)
                    & Q(ended_at__isnull=False)
                    & ~Q(raw_reference__regex=r"^\s*$")
                    & ~Q(note__regex=r"^\s*$")
                    & ~Q(end_evidence={})
                )
                | (
                    Q(outcome="set_aside")
                    & Q(counts=[])
                    & Q(raw_reference="")
                    & Q(ended_by__isnull=False)
                    & Q(ended_at__isnull=False)
                    & ~Q(note__regex=r"^\s*$")
                    & ~Q(end_evidence={})
                ),
                name="analytical_plateset_outcome",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=models.F("started_at")),
                name="analytical_plateset_ordered",
            ),
        ]

    @property
    def is_open(self):
        return self.outcome == self.Outcome.INCUBATING

    @property
    def counted_dilutions(self):
        """The dilutions as plated with each plate's colonies as first read (``counts`` holds
        them by dilution, in the same order); without counts before the plates are read. Tubes
        take their positive tubes as ``positive``."""
        rows = [dict(row) for row in self.dilutions]
        for row, counts in zip(rows, self.counts or [], strict=False):
            row["positive" if "tubes" in row else "counts"] = counts
        return rows

    @property
    def incubator_label(self):
        return self.incubator.get("asset_id", "") if isinstance(self.incubator, dict) else ""

    @property
    def lots(self):
        return bench_resources(self.eligibility)[1]

    @property
    def other_equipment(self):
        incubator = self.incubator_label
        return [label for label in bench_resources(self.eligibility)[0] if label != incubator]

    def __str__(self):
        return f"Plates of replicate {self.replicate} of test {self.test_id}"


class Isolate(models.Model):
    """A microorganism picked from the plates or cultures of a microbiological test of a lot to
    be identified: a count in CFU with a replicate that shows colonies, or a test for the
    presence or absence of a microorganism (its suspect colonies are picked before the result
    is decided). Its identifications follow (``IsolateIdentification``). Never changed, except
    its revision, or deleted (migration 0017)."""

    test = models.ForeignKey(AnalyticalTest, on_delete=models.PROTECT, related_name="isolates")
    colony = models.TextField(
        "Colony",
        help_text="What the colony looks like and where it was picked (medium, plate or "
        "dilution, size, colour, shape, surface), so that the isolate can be told apart from "
        "the others picked.",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "isolate of a lot's test"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(colony__regex=r"^\s*$"), name="analytical_isolate_colony_stated"
            ),
        ]

    def __str__(self):
        return self.identifier

    @property
    def identifier(self):
        return f"LI-{self.pk}"


class IsolateIdentification(IdentificationRecord):
    """What an isolate of a lot's test was identified as (``laboratory.organisms``). Never
    deleted; changed only once, by its review (migration 0017)."""

    isolate = models.ForeignKey(Isolate, on_delete=models.PROTECT, related_name="identifications")

    class Meta:
        verbose_name = "identification of an isolate of a lot's test"
        ordering = ["isolate", "id"]
        constraints = identification_constraints("analytical")


class StartOfTesting(models.Model):
    """That testing started on a test whose method version states a sample holding time
    (``analytical.holding``): recorded by an analyst at the bench, at the server's time, once.
    Without it, testing starts when the first replicate or plate set of the test is recorded.
    Never changed or deleted (migration 0020)."""

    test = models.OneToOneField(AnalyticalTest, on_delete=models.PROTECT, related_name="start")
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    started_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "start of testing"
        verbose_name_plural = "starts of testing"

    def __str__(self):
        return f"Testing of {self.test.label} started"


class LateStartAcceptance(models.Model):
    """Quality's signed acceptance of a test whose testing started after its sample's holding
    time ended (``analytical.holding``), so that its result can be reviewed. ``record`` freezes
    the holding time and the times it was judged by. The signature (meaning
    ``late_start_accepted``) is on the test. Never changed or deleted (migration 0020)."""

    SCHEMA = "oq.late-start/1"

    test = models.OneToOneField(
        AnalyticalTest, on_delete=models.PROTECT, related_name="late_start_acceptance"
    )
    record = models.JSONField()
    reason = models.TextField()
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    accepted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "acceptance of a late start"
        constraints = [
            models.CheckConstraint(
                condition=~Q(reason__regex=r"^\s*$"), name="analytical_late_start_reason"
            ),
        ]

    def __str__(self):
        return f"Late start of {self.test.label} accepted"


class SampleUse(models.Model):
    """The quantity of sample a test used (``analytical.sample_use``), when, and how much. A
    test of a lot takes it from its own sample or from one of its aliquots, in a unit of the
    kind the sample was received in; a test of a stability pull from the material pulled, and a
    test of a reassessment from the sample taken for it. Recorded by an analyst while the test
    is open; never changed or deleted (migrations 0021 and 0022). A use recorded in error is
    withdrawn (``SampleUseWithdrawal``) and its quantity counts as left again. What is left of a
    lot sample or an aliquot is worked out by ``sampling.aliquots`` from the receipt, the
    aliquots and these uses; what is left of a pull or a reassessment's sample by
    ``analytical.sample_use``."""

    test = models.ForeignKey(AnalyticalTest, on_delete=models.PROTECT, related_name="sample_uses")
    # The test's own sample, for a test of a lot; kept on the row so the sample's uses are read
    # without its tests. Empty for a test of a stability pull or a reassessment, whose portion
    # is taken from what the test belongs to.
    sample = models.ForeignKey(
        "quality.Sample", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    # Empty when the portion was taken from the sample itself.
    aliquot = models.ForeignKey(
        "sampling.SampleAliquot",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    quantity_unit = models.CharField(max_length=8, choices=STOCK_UNITS)
    used_at = models.DateTimeField()
    note = models.TextField(blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "quantity of sample used"
        verbose_name_plural = "quantities of samples used"
        ordering = ["test_id", "used_at", "pk"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="analytical_sample_use_qty"),
            # An aliquot is one of a lot sample's: a use that names one names its sample.
            models.CheckConstraint(
                condition=Q(aliquot__isnull=True) | Q(sample__isnull=False),
                name="analytical_sample_use_aliquot_sample",
            ),
        ]

    @property
    def amount(self):
        return quantity_text(self.quantity, self.quantity_unit)

    @property
    def taken_from(self):
        """The identifier of what the portion was taken from: the aliquot or the sample of a
        test of a lot, the stability pull, or the sample taken for the reassessment."""
        if self.aliquot_id:
            return self.aliquot.identifier
        if self.sample_id:
            return self.sample.reference
        if self.test.pull_id is not None:
            return self.test.pull.label
        if self.test.cleaning_sample_id is not None:
            return self.test.cleaning_sample.reference
        return self.test.reassessment.sample_reference

    def __str__(self):
        return f"{self.amount} of {self.taken_from} used by T-{self.test_id}"


class SampleUseWithdrawal(models.Model):
    """That a quantity of sample used was recorded in error, with the reason: its quantity
    counts as left again and the use stays in the record, marked withdrawn. Recorded while the
    test is open; once per use; never changed or deleted (migrations 0021 and 0022)."""

    use = models.OneToOneField(SampleUse, on_delete=models.PROTECT, related_name="withdrawal")
    reason = models.TextField()
    withdrawn_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    withdrawn_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "withdrawal of a quantity of sample used"
        verbose_name_plural = "withdrawals of quantities of samples used"
        constraints = [
            models.CheckConstraint(
                condition=~Q(reason__regex=r"^\s*$"), name="analytical_sample_use_withdrawal_reason"
            ),
        ]

    def __str__(self):
        return f"Withdrawal of {self.use}"
