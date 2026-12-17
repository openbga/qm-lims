"""Testing a cleaning sample in the system: what the testing module is told about it.

For a cleaning sample's tests the verification stands where the lot stands in release testing.
The tests belong to the sample and name no lot. Their acceptance criteria are the residues of
the sample's location in the approved plan version the verification was started under: the
method version and the limit, as the site approved them, frozen on each test when the sample is
logged. A residue whose method version is no longer in force is not tested: approve a plan
version that names the version in force.

`config.integrations.CleaningSamples` publishes `requirements`, `refusal` and `lock` to the
testing module (settings.ANALYTICAL_CLEANING_SAMPLES). It describes no material: a swab or rinse
sample is taken for its tests and no quantity used is recorded on it.
"""

from django.core.exceptions import ValidationError

from analytical.contracts import RequirementHold
from catalog.services import _method_payload, test_requirement
from catalog.units import plain

from .models import Residue, Sample, Verification

SOURCE = "cleaning"


def source(sample, residue):
    """The requirement source of a residue: the plan code and version, then the location and
    residue codes (shown as "CODE vN" on the test)."""
    version = sample.location.version
    return (
        f"{SOURCE}:{version.plan.code}@v{version.version}"
        f"#{version.content_hash[:12]}/{sample.location.code}/{residue.code}"
    )


def line(residue):
    """The residue as a frozen catalog test line (``catalog.services.test_requirement``): a
    result above the limit fails, the limit itself passes."""
    return {
        "code": residue.code,
        "name": residue.name,
        "result_type": "count" if residue.kind == Residue.Kind.MICROBIAL else "numeric",
        "unit": residue.unit,
        "lower_limit": None,
        "upper_limit": plain(residue.limit),
        "lower_inclusive": True,
        "upper_inclusive": True,
        "expected_text": "",
        "replicates": 1,
        "reporting_decimals": residue.reporting_decimals,
        "replicate_limits": True,
        # One retest of the same sample, authorized by quality in an investigation; cleaning
        # again is a new verification.
        "max_retests": 1,
        "method": _method_payload(residue.method),
    }


def method_holds(residues, at):
    """Why residues cannot be tested at ``at``: their method version is not in force then."""
    return [
        f"{residue.code}: method {residue.method.method.code} version "
        f"{residue.method.version} is not in force. Approve a plan version that names the "
        "version in force."
        for residue in residues
        if not residue.method.is_effective(at)
    ]


def line_problem(residue):
    """Why the testing module would hold the residue's tests as it stands, or "": the
    requirement its tests would freeze is read as the testing module reads it (a count needs a
    whole-number limit, a plate count takes its own units, a calculation gives its own unit)."""
    from analytical.contracts import parse_requirement

    try:
        parse_requirement(test_requirement(line(residue), f"{SOURCE}:check@v0"))
    except ValidationError as exc:
        return " ".join(exc.messages)
    return ""


def requirements(sample, at=None):
    """{test_code: oq.test-requirement payload} for the residues of the sample's location, or
    ``RequirementHold`` when a method version was not in force at ``at``: by default when the
    verification started, which checked every method version then, so a method revised in the
    catalog later does not stop a verification already open."""
    at = at or sample.verification.started_at
    residues = list(
        sample.location.residues.select_related("method__method").order_by("code", "pk")
    )
    if holds := method_holds(residues, at):
        raise RequirementHold(holds)
    return {
        residue.code: test_requirement(line(residue), source(sample, residue))
        for residue in residues
    }


def refusal(sample, verification=None):
    """Why the tests of this sample take no work now, or None. ``verification`` is the sample's
    verification when the caller holds it locked."""
    verification = verification or sample.verification
    if verification.state != Verification.State.OPEN:
        return f"{verification.identifier} is concluded; its tests take no more work."
    return None


def lock(sample_ids, refuse=True):
    """Lock the verifications of the samples in key order, and refuse one that is concluded.
    Each returned verification carries ``sample_ids`` (the ids asked for among its samples) and
    ``closed`` (why its tests take no more work, or None). The caller advances each returned
    verification's revision with the evidence change, so a conclusion opened earlier goes
    stale."""
    by_verification = {}
    for sample_id, verification_id in Sample.objects.filter(pk__in=set(sample_ids)).values_list(
        "pk", "verification_id"
    ):
        by_verification.setdefault(verification_id, set()).add(sample_id)
    found = list(
        Verification.objects.select_for_update().filter(pk__in=by_verification).order_by("pk")
    )
    for verification in found:
        verification.sample_ids = by_verification[verification.pk]
        verification.closed = (
            f"{verification.identifier} is concluded; its tests take no more work."
            if verification.state != Verification.State.OPEN
            else None
        )
        if refuse and verification.closed:
            raise ValidationError(verification.closed)
    return found
