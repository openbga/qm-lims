"""Lots at every step of the QC flow, from a lot just received to a released lot's certificate.

demo_analyst receives, samples, records and submits; demo_reviewer plans the work list and
reviews; demo_quality decides and issues. Each signature is by an account that took no part in
the records it signs. The lots are of the device and supplement profiles of the seed, whose
methods need no QC batch, instrument or reagent at result entry.
"""

from decimal import Decimal

from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from analytical import services as analytical
from analytical.models import AnalyticalTest
from laboratory import services as laboratory
from planning import services as planning
from quality import rejection
from quality import services as quality
from quality.models import Lot
from reporting import services as reporting
from sampling import services as sampling

from .context import demo_supplier

DEVICE = "syn-housing"
SUPPLEMENT = "syn-botanical"
# What demo_analyst records on the device lots: every result conforms except the one named.
CONFORMING = {"identity": "conforms", "length": "10.01", "break-force": "62.4"}
OUT_OF_SPECIFICATION = {"break-force": "41.0"}
OBSERVED = "Synthetic: part number and drawing revision match the drawing."
RECIPIENT = "Synthetic Customer Ltd"
# The methods demo_analyst is qualified to perform, and for how many more days.
QUALIFIED = {"visual-inspection": 300, "caliper-dimension": 300, "tensile-force": 25}


class Lots:
    """The seed's lots, made one step at a time."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.analyst = ctx.people["analyst"]
        self.lots = {}

    # --- Steps --------------------------------------------------------------------------------

    def receive(self, key, material_code=DEVICE, segment="device", **receipt):
        ctx = self.ctx
        material = ctx.materials[material_code]
        supplier = demo_supplier()
        lot = quality.receive_lot(
            actor=self.analyst,
            number=ctx.number(f"LOT-{key}"),
            material=material.name,
            rules=ctx.rules[segment],
            reason=ctx.reason("lot received"),
            receipt={
                "source": "supplier",
                "supplier": supplier,
                "supplier_lot": ctx.number(f"SUP-{key}"),
                "manufacturer": "",
                "manufacturer_location": "",
                "manufacturer_lot": "",
                "shipment_ref": ctx.number(f"DN-{key}"),
                "received_on": ctx.today,
                "quantity": Decimal("2000") if material_code == DEVICE else Decimal("25"),
                "quantity_unit": "units" if material_code == DEVICE else "kg",
                "containers": 10,
                "container_description": "Synthetic sealed cartons",
                "condition": "acceptable",
                "condition_notes": "",
            }
            | receipt,
        )
        self.lots[key] = lot
        return lot

    def assign(self, lot, material_code=DEVICE):
        material = self.ctx.materials[material_code]
        stage = material.specifications.get().stage
        return sampling.assign_requirements(
            actor=self.analyst,
            lot=lot,
            material=material,
            stage=stage,
            reason=self.ctx.reason("approved requirements assigned"),
        )

    def sample(self, lot, material_code=DEVICE):
        ctx = self.ctx
        device = material_code == DEVICE
        record = sampling.record_sampling(
            actor=self.analyst,
            lot=lot,
            reference=f"{lot.number}-S1",
            sampled_at=timezone.now(),
            containers_total=10,
            containers_sampled=8 if device else 3,
            container_ids=", ".join(f"C{n}" for n in range(1, 9 if device else 4)),
            quantity=Decimal("8") if device else Decimal("120"),
            quantity_unit="units" if device else "g",
            location="Synthetic sampling booth",
            reason=ctx.reason("lot sampled to the approved plan"),
        )
        tests, holds = analytical.assign_tests(
            actor=self.analyst, sample=record.sample, reason=ctx.reason("tests assigned")
        )
        if holds:
            raise ValueError(f"{lot.number}: requirements on hold ({holds}).")
        return {test.test_code: test for test in tests}

    def received_with_tests(self, key, material_code=DEVICE, segment="device", **receipt):
        lot = self.receive(key, material_code, segment, **receipt)
        self.assign(lot, material_code)
        return lot, self.sample(lot, material_code)

    def record(self, test, value):
        test.refresh_from_db()
        qualitative = test.requirement.get("result_type") == "qualitative"
        values = (
            {"outcome": value, "observed_text": OBSERVED}
            if qualitative
            else {"value": Decimal(value)}
        )
        for replicate in range(1, (test.requirement.get("replicates") or 1) + 1):
            analytical.record_observation(
                actor=self.analyst,
                test=test,
                raw_reference=f"{self.ctx.number('NB')}-{test.pk} p{replicate}",
                reason=self.ctx.reason("original observation"),
                **values,
            )

    def submit(self, test):
        test.refresh_from_db()
        test, investigation = analytical.submit_test(
            actor=self.analyst,
            test=test,
            expected_revision=test.revision,
            reason=self.ctx.reason("submitted for review"),
        )
        return test, investigation

    @sensitive_variables()
    def review(self, test):
        test.refresh_from_db()
        return analytical.review_test(
            actor=self.ctx.people["reviewer"],
            pin=self.ctx.pin("reviewer"),
            test=test,
            expected_revision=test.revision,
            reason=self.ctx.reason("independent review of the original data"),
        )

    def recorded(self, tests, values=CONFORMING, *, review=False):
        for code, test in tests.items():
            self.record(test, values.get(code, CONFORMING[code]))
            self.submit(test)
            if review:
                self.review(test)

    @sensitive_variables()
    def dispose(self, lot):
        lot = Lot.objects.get(pk=lot.pk)
        return quality.dispose_lot(
            actor=self.ctx.people["quality"],
            pin=self.ctx.pin("quality"),
            lot=lot,
            expected_revision=lot.revision,
            reason=self.ctx.reason("QC disposition"),
        )

    @sensitive_variables()
    def issue(self, lot):
        lot = Lot.objects.get(pk=lot.pk)
        _evidence, evidence_hash, blockers = reporting.preview(lot)
        if blockers:
            raise ValueError(f"{lot.number}: certificate blocked ({blockers}).")
        return reporting.issue_report(
            actor=self.ctx.people["quality"],
            pin=self.ctx.pin("quality"),
            lot=lot,
            recipient=RECIPIENT,
            evidence_hash=evidence_hash,
            reason=self.ctx.reason("certificate issued"),
        )

    @sensitive_variables()
    def reject(self, lot, grounds="receipt"):
        lot = Lot.objects.get(pk=lot.pk)
        return rejection.reject_lot(
            actor=self.ctx.people["quality"],
            pin=self.ctx.pin("quality"),
            lot=lot,
            expected_revision=lot.revision,
            grounds=grounds,
            reason=self.ctx.reason("the lot cannot be used"),
            reference=self.ctx.number("NCR-0001"),
            basis=rejection.rejection_preview(lot).basis,
        )

    def plan(self, tests, *, due_on, analyst=planning.KEEP):
        reviewer = self.ctx.people["reviewer"]
        tests = [AnalyticalTest.objects.get(pk=test.pk) for test in tests]
        planning.plan_tests(
            actor=reviewer,
            token=planning.selection_token(tests),
            due_on=due_on,
            analyst=analyst,
            reason=self.ctx.reason("work planned"),
        )

    # --- The seed -----------------------------------------------------------------------------

    @sensitive_variables()
    def qualify(self):
        """demo_analyst's qualifications for the device methods: recorded by demo_config_author,
        approved by demo_quality. One runs out within 30 days."""
        ctx = self.ctx
        qualifications = []
        for method, days in QUALIFIED.items():
            qualification = laboratory.record_qualification(
                actor=ctx.people["config_author"],
                user=self.analyst,
                activity=method,
                evidence_ref=ctx.number(f"QUAL-{method.upper()}"),
                valid_from=ctx.day(-60),
                valid_until=ctx.day(days),
                reason=ctx.reason("analyst qualification evidence"),
            )
            qualifications.append(
                laboratory.approve_qualification(
                    actor=ctx.people["quality"],
                    pin=ctx.pin("quality"),
                    qualification=qualification,
                    expected_revision=qualification.revision,
                    reason=ctx.reason("qualification reviewed"),
                )
            )
        return qualifications

    def seed(self):
        ctx = self.ctx
        self.qualify()
        # Not assigned: received, no requirements yet.
        self.receive("0001")
        # Awaiting sampling: requirements assigned, nothing sampled.
        self.assign(self.receive("0002"))
        # Open tests: two for demo_analyst (one overdue, one due today), one for nobody.
        _lot, tests = self.received_with_tests("0003")
        self.plan([tests["identity"]], due_on=ctx.day(-2), analyst=self.analyst)
        self.plan([tests["length"]], due_on=ctx.today, analyst=self.analyst)
        self.plan([tests["break-force"]], due_on=ctx.day(3), analyst=None)
        # A test returned for correction, beside two awaiting review.
        _lot, tests = self.received_with_tests("0004")
        self.recorded(tests)
        returned = tests["identity"]
        returned.refresh_from_db()
        analytical.return_test(
            actor=ctx.people["reviewer"],
            test=returned,
            expected_revision=returned.revision,
            reason=ctx.reason("returned: the raw-data reference names the wrong notebook page"),
        )
        self.plan([returned], due_on=ctx.day(1), analyst=self.analyst)
        # Microbiology whose sample holding time ends within a day of the seed.
        _lot, tests = self.received_with_tests("0005", SUPPLEMENT, "supplement")
        self.plan(list(tests.values()), due_on=ctx.day(1), analyst=self.analyst)
        # Awaiting review, one result out of specification with its investigation open.
        _lot, tests = self.received_with_tests("0006")
        self.recorded(tests, OUT_OF_SPECIFICATION)
        # Every result reviewed: ready for the QC disposition.
        _lot, tests = self.received_with_tests("0007")
        self.recorded(tests, review=True)
        # Released with a certificate, and released without one.
        certified, tests = self.received_with_tests("0008")
        self.recorded(tests, review=True)
        self.issue(self.dispose(certified))
        # Received before the stability study's time zero, a month and a half back.
        released, tests = self.received_with_tests(
            "0009",
            received_on=ctx.day(-45),
            manufacturer="Synthetic Manufacturing",
            manufacturer_location="Synthetic Plant A",
            manufacturer_lot=ctx.number("BATCH-0009"),
        )
        self.recorded(tests, review=True)
        self.dispose(released)
        # Rejected on receipt.
        self.reject(
            self.receive(
                "0010",
                condition="discrepancy",
                condition_notes="Synthetic: two cartons crushed and their seals broken.",
            )
        )
        ctx.write(f"{len(self.lots)} synthetic lots seeded at every step of the QC flow.")
        return {key: Lot.objects.get(pk=lot.pk) for key, lot in self.lots.items()}


def seed_lots(ctx):
    """Create the lots; returns {key: Lot}. Key "0009" is the released lot without a
    certificate, on which the stability study starts."""
    from reporting.issuer import seed_synthetic

    seed_synthetic(ctx.people["config_author"], ctx.people["quality"], ctx.pin("quality"))
    return Lots(ctx).seed()
