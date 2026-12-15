"""Controlled specification/method services and the published requirement contract.

Published contract for other apps (stable names):
- ``resolve_requirements(material=, stage=, scopes=, rules=, at=, decisions=)`` -> requirement
  payload dict, or raises ``ApplicabilityHold`` listing every reason the material cannot be
  assessed and the conflicts between the specifications that apply.
- ``approved_snapshot(revision)`` -> the frozen content and hash bound by the approval signature.
- ``conforms(test, value)`` -> True/False against one payload test line; exact Decimal comparison.
"""

import copy
import hashlib
import json
from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.utils import timezone

from core import (
    decision_rules,
    file_imports,
    formulas,
    holding,
    plate_counts,
    sample_units,
    stage_tests,
)
from core.audit import record_event, snapshot
from core.models import AuditEvent
from core.services import (
    APPLIES_TO,
    additional_rules,
    applies_at,
    require_role,
    sign_transition,
    supersede,
    supersession_plan,
    validate_rules,
)

from . import attribute_plans, evidence
from .models import (
    MAX_METHOD_RESOURCES,
    DecisionRule,
    ExpectedResult,
    Material,
    Method,
    MethodCalculationInput,
    MethodQCCheck,
    MethodResource,
    MethodRevision,
    RevisionStatus,
    Specification,
    SpecificationRevision,
    SpecificationTest,
)
from .units import CALCULATION_UNITS, INPUT_UNITS, plain, rounded

UNCERTAINTY_ON_PLATES = (
    "A result counted on plates or in tubes states no measurement uncertainty or decision rule "
    "here: its uncertainty is not stated in the unit of the count."
)

AUTHOR_ROLE = "quality"
READ_ROLES = ("analyst", "reviewer", "quality", "admin", "auditor")
CONFIG_LOCK = 681250  # Serializes approvals so supersession of overlapped versions cannot race.
REQUIREMENTS_SCHEMA = "oq.requirements/1"
# Several scopes, an additional rule set or a decided conflict: the same keys and more.
REQUIREMENTS_SCHEMA_V2 = "oq.requirements/2"
GENERAL = "general"


class ApplicabilityHold(ValidationError):
    """Requirements cannot be determined; the lot must stay on hold until resolved.

    ``reasons`` is everything that holds the lot. ``conflicts`` is the part of it a quality
    decision settles (specifications that apply state different requirements for one test)
    and ``blocking`` the part it cannot (something is missing or not in force).
    """

    def __init__(self, reasons, conflicts=()):
        self.blocking = list(reasons)
        self.conflicts = list(conflicts)
        self.reasons = self.blocking + [conflict["reason"] for conflict in self.conflicts]
        super().__init__(self.reasons)


def digest(content):
    canonical = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _require_reason(reason):
    if not (reason or "").strip():
        raise ValidationError("A reason is required.")


def _check_interval(effective_from, effective_until):
    if not effective_from or not effective_until or effective_until <= effective_from:
        raise ValidationError("The effective end must be after the effective start.")


def _lock_config():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [CONFIG_LOCK])


def _next_version(model, parent_field, parent):
    latest = model.objects.filter(**{parent_field: parent}).order_by("-version").first()
    return latest.version + 1 if latest else 1


def _locked_draft(revision):
    locked = type(revision).objects.select_for_update().get(pk=revision.pk)
    if locked.status != RevisionStatus.DRAFT:
        raise ValidationError("Only draft revisions can be changed.")
    return locked


# Materials -------------------------------------------------------------------------------------


@transaction.atomic
def create_material(*, actor, code, name, kind, reason):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    material = Material(code=code, name=name, kind=kind, created_by=actor)
    material.full_clean()
    material.save()
    record_event(
        actor=actor,
        action="material.created",
        obj=material,
        after=snapshot(material),
        reason=reason,
    )
    return material


# Methods ---------------------------------------------------------------------------------------


@transaction.atomic
def create_method(*, actor, code, title, reason, **revision_fields):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    method = Method(code=code, title=title, created_by=actor)
    method.full_clean()
    method.save()
    record_event(
        actor=actor, action="method.created", obj=method, after=snapshot(method), reason=reason
    )
    revision = new_method_revision(actor=actor, method=method, reason=reason, **revision_fields)
    return method, revision


@transaction.atomic
def new_method_revision(
    *,
    actor,
    method,
    technique,
    document_ref,
    suitability_kind,
    suitability_ref,
    effective_from,
    effective_until,
    reason,
    summary="",
    requires_batch=False,
    requires_equipment=None,
    requires_reagent=None,
    requires_review_qualification=None,
    holding_hours=None,
    holding_condition="",
):
    """New draft version; QC checks, the calculation, the file import, the plate count and the
    suitable resources are copied from the latest prior version.

    The two resource flags and the reviewer qualification are taken from the prior version when
    not given. The sample holding time (``core.holding``) is the one given, or none: it is fixed
    with the draft.
    """
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    _check_interval(effective_from, effective_until)
    try:
        holding.make(holding_hours, holding_condition)
    except holding.HoldingTimeError as exc:
        raise ValidationError({"holding_hours": str(exc)}) from exc
    Method.objects.select_for_update().get(pk=method.pk)
    previous = MethodRevision.objects.filter(method=method).order_by("-version").first()
    if requires_equipment is None:
        requires_equipment = previous.requires_equipment if previous else False
    if requires_reagent is None:
        requires_reagent = previous.requires_reagent if previous else False
    if requires_review_qualification is None:
        requires_review_qualification = (
            previous.requires_review_qualification if previous else False
        )
    revision = MethodRevision(
        method=method,
        version=_next_version(MethodRevision, "method", method),
        technique=technique,
        document_ref=document_ref,
        suitability_kind=suitability_kind,
        suitability_ref=suitability_ref,
        summary=summary,
        requires_batch=requires_batch,
        requires_equipment=requires_equipment,
        requires_reagent=requires_reagent,
        requires_review_qualification=requires_review_qualification,
        calculation_formula=previous.calculation_formula if previous else "",
        calculation_unit=previous.calculation_unit if previous else "",
        calculation_decimals=previous.calculation_decimals if previous else None,
        file_import=copy.deepcopy(previous.file_import) if previous else None,
        plate_count=copy.deepcopy(previous.plate_count) if previous else None,
        holding_hours=holding_hours,
        holding_condition=holding_condition or "",
        effective_from=effective_from,
        effective_until=effective_until,
        change_reason=reason,
        author=actor,
    )
    revision.full_clean()
    revision.save()
    if previous and requires_batch:
        for check in previous.qc_checks.all():
            check.pk = None
            check.method_revision = revision
            check.created_by = actor
            check.save()
    if previous:
        for item in previous.calculation_inputs.all():
            item.pk = None
            item.method_revision = revision
            item.created_by = actor
            item.save()
        for item in previous.resources.all():
            item.pk = None
            item.method_revision = revision
            item.created_by = actor
            item.save()
    record_event(
        actor=actor,
        action="method_revision.created",
        obj=revision,
        after=snapshot(revision),
        reason=reason,
    )
    return revision


@transaction.atomic
def add_qc_check(*, actor, revision, reason, code, name, unit, lower_limit=None, upper_limit=None):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    if not locked.requires_batch:
        raise ValidationError("QC checks apply only to methods that run in a QC batch.")
    if locked.qc_checks.filter(code=code).exists():
        raise ValidationError({"code": "This QC check code is already on the version."})
    if lower_limit is None and upper_limit is None:
        raise ValidationError({"lower_limit": "Enter at least one limit."})
    if lower_limit is not None and upper_limit is not None and lower_limit > upper_limit:
        raise ValidationError({"upper_limit": "The upper limit must not be below the lower limit."})
    check = MethodQCCheck(
        method_revision=locked,
        code=code,
        name=name,
        unit=unit,
        lower_limit=lower_limit,
        upper_limit=upper_limit,
        created_by=actor,
    )
    check.full_clean()
    check.save()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="method_revision.qc_check_added",
        obj=locked,
        after=check.content(),
        reason=reason,
    )
    return check


@transaction.atomic
def remove_qc_check(*, actor, check, reason):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(check.method_revision)
    check = MethodQCCheck.objects.select_for_update().get(pk=check.pk, method_revision=locked)
    before = check.content()
    check.delete()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="method_revision.qc_check_removed",
        obj=locked,
        before=before,
        reason=reason,
    )
    return locked


# Suitable resources ------------------------------------------------------------------------------


@transaction.atomic
def add_method_resource(
    *, actor, revision, reason, kind, name, required=True, method_qualified=False
):
    """List an instrument category, or a reagent, reference standard or prepared solution, as
    suitable for a draft method version. The name must be one the laboratory register records
    (any case), and is kept as the register first recorded it."""
    from laboratory.suitability import name_key, register_names

    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    if kind not in MethodResource.Kind.values:
        raise ValidationError({"kind": "Choose a kind from the list."})
    key = name_key(name)
    if not key:
        raise ValidationError({"name": "Name the instrument category or the material."})
    known = {name_key(item): item for item in register_names().get(kind, [])}
    if key not in known:
        noun = "equipment category" if kind == MethodResource.Kind.INSTRUMENT else "lot name"
        raise ValidationError(
            {"name": f"No {noun} of this kind in the laboratory register is named like this."}
        )
    if method_qualified and kind != MethodResource.Kind.INSTRUMENT:
        raise ValidationError(
            {"method_qualified": "Only an instrument can be asked to be qualified for the method."}
        )
    current = list(locked.resources.all())
    if any(item.kind == kind and name_key(item.name) == key for item in current):
        raise ValidationError({"name": "This version already lists it."})
    if len(current) >= MAX_METHOD_RESOURCES:
        raise ValidationError(
            f"A method version lists at most {MAX_METHOD_RESOURCES} suitable resources."
        )
    item = MethodResource(
        method_revision=locked,
        kind=kind,
        name=known[key],
        required=bool(required),
        method_qualified=bool(method_qualified),
        created_by=actor,
    )
    item.full_clean()
    item.save()
    _bump(locked)
    record_event(
        actor=actor,
        action="method_revision.resource_added",
        obj=locked,
        after=item.content(),
        reason=reason,
    )
    return item


@transaction.atomic
def remove_method_resource(*, actor, item, reason, expected_revision=None):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(item.method_revision)
    if expected_revision is not None and locked.revision != expected_revision:
        raise ValidationError("The version changed. Reload before removing this line.")
    item = MethodResource.objects.select_for_update().get(pk=item.pk, method_revision=locked)
    before = item.content()
    item.delete()
    _bump(locked)
    record_event(
        actor=actor,
        action="method_revision.resource_removed",
        obj=locked,
        before=before,
        reason=reason,
    )
    return locked


MAX_CALCULATION_INPUTS = 12
MAX_NAME_LENGTH = 160


def _bump(locked):
    locked.revision += 1
    locked.save(update_fields=["revision"])


@transaction.atomic
def add_calculation_input(*, actor, revision, reason, code, name, unit):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    code = (code or "").strip()
    if not formulas.is_name(code):
        raise ValidationError(
            {
                "code": "Use a lower-case letter followed by lower-case letters, digits or "
                "underscores (40 at most)."
            }
        )
    if locked.calculation_inputs.filter(code=code).exists():
        raise ValidationError({"code": "This input code is already on the version."})
    if locked.calculation_inputs.count() >= MAX_CALCULATION_INPUTS:
        raise ValidationError(f"A calculation has at most {MAX_CALCULATION_INPUTS} inputs.")
    if unit not in dict(INPUT_UNITS):
        raise ValidationError({"unit": "Choose a unit from the list."})
    item = MethodCalculationInput(
        method_revision=locked, code=code, name=(name or "").strip(), unit=unit, created_by=actor
    )
    item.full_clean()
    item.save()
    _bump(locked)
    record_event(
        actor=actor,
        action="method_revision.calculation_input_added",
        obj=locked,
        after=item.content(),
        reason=reason,
    )
    return item


@transaction.atomic
def remove_calculation_input(*, actor, item, reason):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(item.method_revision)
    item = MethodCalculationInput.objects.select_for_update().get(
        pk=item.pk, method_revision=locked
    )
    before = item.content()
    item.delete()
    _bump(locked)
    record_event(
        actor=actor,
        action="method_revision.calculation_input_removed",
        obj=locked,
        before=before,
        reason=reason,
    )
    return locked


@transaction.atomic
def set_calculation(*, actor, revision, reason, formula, unit, decimals):
    """Set or replace the formula, result unit and decimals on a draft.

    Only the formula's syntax is checked here, so inputs can be added in any order; names against
    inputs and completeness are checked when the version is approved.
    """
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    errors = {}
    try:
        parsed = formulas.parse(formula)
    except formulas.FormulaError as exc:
        errors["formula"] = str(exc)
    if unit not in dict(CALCULATION_UNITS):
        errors["unit"] = "Choose a unit from the list."
    if (
        not isinstance(decimals, int)
        or isinstance(decimals, bool)
        or not 0 <= decimals <= formulas.MAX_DECIMALS
    ):
        errors["decimals"] = f"Use a whole number from 0 to {formulas.MAX_DECIMALS}."
    if errors:
        raise ValidationError(errors)
    before = locked.calculation()
    locked.calculation_formula = parsed.expression
    locked.calculation_unit = unit
    locked.calculation_decimals = decimals
    locked.revision += 1
    locked.save(
        update_fields=[
            "calculation_formula",
            "calculation_unit",
            "calculation_decimals",
            "revision",
        ]
    )
    record_event(
        actor=actor,
        action="method_revision.calculation_set",
        obj=locked,
        before=before or {},
        after=locked.calculation(),
        reason=reason,
    )
    return locked


@transaction.atomic
def clear_calculation(*, actor, revision, reason):
    """Remove the formula, unit, decimals and every input from a draft."""
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    before = locked.calculation()
    if before is None:
        raise ValidationError("This version has no calculation.")
    locked.calculation_inputs.all().delete()
    locked.calculation_formula = ""
    locked.calculation_unit = ""
    locked.calculation_decimals = None
    locked.revision += 1
    locked.save(
        update_fields=[
            "calculation_formula",
            "calculation_unit",
            "calculation_decimals",
            "revision",
        ]
    )
    record_event(
        actor=actor,
        action="method_revision.calculation_cleared",
        obj=locked,
        before=before,
        reason=reason,
    )
    return locked


@transaction.atomic
def set_file_import(
    *,
    actor,
    revision,
    reason,
    source,
    delimiter,
    decimal,
    encoding,
    header_row,
    id_column,
    columns,
    filter_column="",
    filter_value="",
):
    """Set or replace how the instrument's export file is read, on a draft.

    ``columns`` maps each field (a calculation input code, or ``value`` for a result entered
    directly) to the name of its column; a blank column leaves that input to the analyst. The
    mapping's own shape is checked here; that its fields match the calculation is checked when
    the version is approved, so the calculation can still change.
    """
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    data = {
        "schema": file_imports.SCHEMA,
        "source": (source or "").strip(),
        "delimiter": delimiter,
        "decimal": decimal,
        "encoding": encoding,
        "header_row": header_row,
        "id_column": (id_column or "").strip(),
        "filter_column": (filter_column or "").strip(),
        "filter_value": (filter_value or "").strip(),
        "columns": [
            {"field": field, "column": column.strip()}
            for field, column in columns.items()
            if (column or "").strip()
        ],
    }
    try:
        file_imports.parse(data)
    except file_imports.FileImportError as exc:
        raise ValidationError(str(exc)) from exc
    before = locked.file_import
    locked.file_import = data
    locked.revision += 1
    locked.save(update_fields=["file_import", "revision"])
    record_event(
        actor=actor,
        action="method_revision.file_import_set",
        obj=locked,
        before=before or {},
        after=data,
        reason=reason,
    )
    return locked


@transaction.atomic
def clear_file_import(*, actor, revision, reason):
    """Remove the file import from a draft: its results are then entered by hand."""
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    before = locked.file_import
    if before is None:
        raise ValidationError("This version has no file import.")
    locked.file_import = None
    locked.revision += 1
    locked.save(update_fields=["file_import", "revision"])
    record_event(
        actor=actor,
        action="method_revision.file_import_cleared",
        obj=locked,
        before=before,
        reason=reason,
    )
    return locked


@transaction.atomic
def set_plate_count(
    *,
    actor,
    revision,
    reason,
    medium,
    plates,
    temperature_low,
    temperature_high,
    min_hours,
    max_hours,
    rule=plate_counts.HARMONISED,
    count_limit=None,
    count_low=None,
    count_high=None,
):
    """Set or replace the plate count of a draft: its results are then counted on agar plates
    after incubation and calculated from the colonies of each plate (``core.plate_counts``),
    by the harmonised rule with a colony limit or by the weighted mean with a counting range, or
    calculated as the most probable number of tubes read as positive or negative (``plates`` is
    then the fewest tubes at each dilution)."""
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    proposed = {
        "schema": plate_counts.SCHEMA,
        "medium": (medium or "").strip(),
        "plates": plates,
        "count_limit": count_limit,
        "temperature_low": plate_counts.plain(temperature_low)
        if isinstance(temperature_low, Decimal)
        else temperature_low,
        "temperature_high": plate_counts.plain(temperature_high)
        if isinstance(temperature_high, Decimal)
        else temperature_high,
        "min_hours": min_hours,
        "max_hours": max_hours,
    }
    if rule == plate_counts.WEIGHTED:
        del proposed["count_limit"]
        proposed.update(
            schema=plate_counts.SCHEMA_V2, rule=rule, count_low=count_low, count_high=count_high
        )
    elif rule == plate_counts.MPN:
        del proposed["count_limit"]
        proposed.update(schema=plate_counts.SCHEMA_V2, rule=rule)
    elif rule != plate_counts.HARMONISED:
        raise ValidationError("Choose how the count is calculated.")
    try:
        data = plate_counts.parse(proposed).as_data()
    except plate_counts.PlateCountError as exc:
        raise ValidationError(str(exc)) from exc
    before = locked.plate_count
    locked.plate_count = data
    locked.revision += 1
    locked.save(update_fields=["plate_count", "revision"])
    record_event(
        actor=actor,
        action="method_revision.plate_count_set",
        obj=locked,
        before=before or {},
        after=data,
        reason=reason,
    )
    return locked


@transaction.atomic
def clear_plate_count(*, actor, revision, reason):
    """Remove the plate count from a draft: its results are then entered or calculated."""
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    before = locked.plate_count
    if before is None:
        raise ValidationError("This version has no plate count.")
    locked.plate_count = None
    locked.revision += 1
    locked.save(update_fields=["plate_count", "revision"])
    record_event(
        actor=actor,
        action="method_revision.plate_count_cleared",
        obj=locked,
        before=before,
        reason=reason,
    )
    return locked


def plate_count_problems(revision):
    """What to fix before a version's plate count can be approved; empty when absent or valid.
    A plate count calculates the result itself, so the version has no calculation and no file
    import beside it."""
    if revision.plate_count is None:
        return []
    problems = plate_counts.problems(revision.plate_count)
    if revision.has_calculation:
        problems.append(
            "A version with a plate count has no calculation: the count is calculated from the "
            "plates. Clear the calculation or the plate count."
        )
    if revision.file_import is not None:
        problems.append(
            "A version with a plate count has no file import: the plates are counted and "
            "recorded by the analyst. Clear the file import or the plate count."
        )
    return problems


def file_import_problems(revision):
    """What to fix before a version's file import can be approved; empty when absent or valid."""
    if revision.file_import is None:
        return []
    return file_imports.problems(revision.file_import, revision.import_fields)


# Specifications --------------------------------------------------------------------------------


@transaction.atomic
def create_specification(
    *, actor, code, title, material, stage, scope, basis, effective_from, effective_until, reason
):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    spec = Specification(
        code=code, title=title, material=material, stage=stage, scope=scope, created_by=actor
    )
    spec.full_clean()
    spec.save()
    record_event(
        actor=actor, action="specification.created", obj=spec, after=snapshot(spec), reason=reason
    )
    revision = new_specification_revision(
        actor=actor,
        specification=spec,
        basis=basis,
        effective_from=effective_from,
        effective_until=effective_until,
        reason=reason,
    )
    return spec, revision


@transaction.atomic
def new_specification_revision(
    *, actor, specification, basis, effective_from, effective_until, reason
):
    """New draft version; tests are copied from the latest prior version as a starting point."""
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    _check_interval(effective_from, effective_until)
    spec = Specification.objects.select_for_update().get(pk=specification.pk)
    previous = spec.revisions.order_by("-version").first()
    revision = SpecificationRevision(
        specification=spec,
        version=_next_version(SpecificationRevision, "specification", spec),
        basis=basis,
        effective_from=effective_from,
        effective_until=effective_until,
        change_reason=reason,
        author=actor,
    )
    revision.full_clean()
    revision.save()
    if previous:
        for line in previous.tests.all():
            line.pk = None
            line.specification_revision = revision
            line.created_by = actor
            line.save()
    record_event(
        actor=actor,
        action="specification_revision.created",
        obj=revision,
        after={**snapshot(revision), "copied_from": previous.pk if previous else None},
        reason=reason,
    )
    return revision


def _whole_non_negative(value):
    return value >= 0 and value == value.to_integral_value()


def validate_test_line(line):
    """Shape rules shared by forms and services; the database repeats the basic shape.

    Rules the database cannot hold for legacy rows (expected outcome of qualitative lines, equal
    limits, whole-number count limits) are enforced here, on every add and again at approval.
    """
    errors = {}
    if line.unit_plan is not None:
        try:
            sample_units.validate(
                line.unit_plan,
                kind=line.result_type,
                expected=line.expected_result,
                unit=line.unit,
                lower=line.lower_limit,
                upper=line.upper_limit,
                inclusive=line.lower_inclusive and line.upper_inclusive,
                replicates=line.replicates,
                rounding=line.reporting_decimals,
                incompatible=line.per_container
                or line.stages is not None
                or line.uncertainty is not None
                or not line.replicate_limits,
            )
        except ValidationError as exc:
            errors["__all__"] = exc.messages
    if line.per_container and not line.required:
        errors["per_container"] = (
            "A test for each sampled container must be required for QC disposition."
        )
    low, high = line.lower_limit, line.upper_limit
    if line.result_type in ("numeric", "count"):
        kind = "count" if line.result_type == "count" else "numeric"
        if not line.unit:
            errors["unit"] = f"A {kind} test needs a unit."
        if low is None and high is None and not attribute_plans.is_scheme(line.stages):
            errors["lower_limit"] = "Enter at least one limit."
        if line.expected_text:
            errors["expected_text"] = "The criterion text applies only to qualitative tests."
        if line.expected_result:
            errors["expected_result"] = "The expected outcome applies only to qualitative tests."
        if low is not None and high is not None:
            if low > high:
                errors["upper_limit"] = "The upper limit must not be below the lower limit."
            elif low == high and not (line.lower_inclusive and line.upper_inclusive):
                errors["upper_limit"] = (
                    "Equal lower and upper limits must both be inclusive; otherwise no result "
                    "can conform."
                )
            elif problem := decision_rules.rounding_problem(
                low, high, line.lower_inclusive, line.upper_inclusive, line.reporting_decimals
            ):
                errors["reporting_decimals"] = problem
        if kind == "count":
            for field, value in (("lower_limit", low), ("upper_limit", high)):
                if value is not None and not _whole_non_negative(value):
                    errors.setdefault(field, "Count limits must be whole numbers of 0 or more.")
    elif line.result_type == "qualitative":
        if not line.expected_result:
            errors["expected_result"] = "Choose the expected outcome."
        if not line.expected_text.strip():
            errors["expected_text"] = "Enter the criterion, e.g. Absent in 25 g."
        if low is not None or high is not None:
            errors["lower_limit"] = "Qualitative tests have no numeric limits."
        if line.reporting_decimals is not None:
            errors["reporting_decimals"] = "Rounding applies only to numeric and count tests."
        # A line judged in stages leaves its replicates to the table (``_validate_stages``).
        each = line.replicate_limits or bool(line.stages)
        if not (line.lower_inclusive and line.upper_inclusive and each):
            errors["replicate_limits"] = (
                "Qualitative tests have no limits and every replicate must match the expected "
                "outcome; leave the inclusive and each-replicate options set."
            )
    if not 1 <= (line.replicates or 0) <= 10:
        errors["replicates"] = "Use 1 to 10 replicates."
    if not 0 <= (line.max_retests or 0) <= 3:
        errors["max_retests"] = "Use 0 to 3 retests."
    if line.stages and not errors:
        _validate_stages(line, errors)
    if not errors and (
        line.uncertainty is not None
        or line.coverage_factor is not None
        or line.uncertainty_basis
        or line.decision_rule != DecisionRule.SIMPLE
        or line.guard_band_multiplier is not None
    ):
        _validate_decision_rule(line, errors)
    if errors:
        raise ValidationError(errors)


# Which field a refusal of ``decision_rules.make`` belongs to, by how its message starts.
DECISION_FIELDS = (
    ("Choose", "decision_rule"),
    ("Enter the expanded", "uncertainty"),
    ("The expanded", "uncertainty"),
    ("Enter the coverage", "coverage_factor"),
    ("The coverage", "coverage_factor"),
    ("The multiplier", "guard_band_multiplier"),
    ("The guard band", "guard_band_multiplier"),
)


def _validate_decision_rule(line, errors):
    """A line stating its measurement uncertainty: numeric, not judged in stages and not counted
    on plates or in tubes, with U, k and where U was evaluated, and for a rule with a guard band
    (guarded acceptance or a non-binary statement) a multiplier r within its range and a band
    that leaves results that can pass. The same rules hold the frozen requirement
    (``analytical.contracts``)."""
    if line.result_type != "numeric":
        errors["uncertainty"] = (
            "Only a numeric test states a measurement uncertainty and a decision rule."
        )
        return
    if line.stages:
        errors["decision_rule"] = (
            "A test judged in stages is judged by its table; it states no measurement "
            "uncertainty or decision rule."
        )
        return
    try:
        rule = decision_rules.make(
            line.decision_rule,
            line.uncertainty,
            line.coverage_factor,
            line.uncertainty_basis,
            line.guard_band_multiplier,
            line.reporting_decimals,
        )
    except decision_rules.DecisionRuleError as exc:
        message = str(exc)
        field = next(
            (name for start, name in DECISION_FIELDS if message.startswith(start)),
            "uncertainty_basis",
        )
        errors[field] = message
        return
    if (
        problem := decision_rules.zone_problem(
            rule, line.lower_limit, line.upper_limit, line.lower_inclusive, line.upper_inclusive
        )
        or decision_rules.precision_problem(rule, line.reporting_decimals)
        or decision_rules.rounding_problem(
            line.lower_limit,
            line.upper_limit,
            line.lower_inclusive,
            line.upper_inclusive,
            line.reporting_decimals,
            rule,
        )
    ):
        errors["uncertainty"] = problem
        return
    method = line.method if line.method_id else None
    if method is not None and any(
        revision.plate_count for revision in method.revisions.filter(status="approved")
    ):
        errors["method"] = UNCERTAINTY_ON_PLATES


def _validate_stages(line, errors):
    """A line judged in stages: a numeric line with rounding whose limits are those of the
    table's result (the mean, or the acceptance value) at its last stage, a qualitative line
    expected to conform judged by a table of units that conform, or a count in the unit "count"
    judged by a plan of sampling by attributes, not rounded, whose upper limit is the accept
    number of its last sample; its replicates are its first stage's units (one count for a
    plan) and its method counts no plates. The same rules hold the frozen requirement
    (``analytical.contracts``)."""
    if attribute_plans.is_scheme(line.stages):
        # The line has no fixed limit. Every approved row produces a checked /4 plan
        # with its own final acceptance number when a lot is bound.
        try:
            attribute_plans.validate(line.stages)
        except ValidationError as exc:
            errors["stages"] = exc.messages
            return
        if not line.required:
            errors["required"] = "An inspection by lot size is a required test."
        if line.per_container:
            errors["per_container"] = (
                "Inspection by lot size applies to the whole lot. "
                'Clear "For each sampled container".'
            )
        if line.result_type != "count" or line.unit != stage_tests.COUNT_UNIT:
            errors["result_type"] = "An inspection by lot size judges a count in the unit count."
        if line.lower_limit is not None or line.upper_limit is not None or not line.upper_inclusive:
            errors["upper_limit"] = "Leave both limits blank. The approved band sets the limit."
        if line.reporting_decimals is not None or line.replicates != 1 or line.replicate_limits:
            errors["replicates"] = "Record one unrounded count per sample, judged by the plan."
        if (
            line.method_id
            and line.method.revisions.filter(status="approved", plate_count__isnull=False).exists()
        ):
            errors["method"] = "A test counted on plates or in tubes is not judged in stages."
        if line.specification_revision.specification.stage == "stability":
            errors["stages"] = (
                "Lot-size inspection needs a lot receipt. It cannot judge a stability pull."
            )
        return
    try:
        table = stage_tests.parse(line.stages)
    except stage_tests.StageTableError as exc:
        errors["stages"] = str(exc)
        return
    # A service-supplied draft must not give other criteria the frozen Test B identity.
    # Keep this check at authoring and approval so historical tables still parse as recorded.
    if table.name == stage_tests.TEST_B_NAME and table != stage_tests.TEST_B_TABLE:
        errors["stages"] = "The Test B name requires the large-unit disintegration table."
        return
    if table.by_outcome:
        if line.result_type != "qualitative" or line.expected_result != "conforms":
            errors["result_type"] = (
                "The disintegration table judges a qualitative test whose expected outcome is "
                "Conforms."
            )
            return
    elif table.by_count:
        if line.result_type != "count" or line.unit != stage_tests.COUNT_UNIT:
            errors["result_type"] = (
                "A plan of sampling by attributes judges a count in the unit "
                f"{stage_tests.COUNT_UNIT}."
            )
            return
    elif line.result_type != "numeric":
        errors["result_type"] = "Only a numeric test is judged in stages by this table."
        return
    if table.by_mass and table.mass.assay == line.code:
        errors["stages"] = "The assay result A of mass variation comes from another line."
        return
    _validate_table_line(line, table, errors)


def _validate_table_line(line, table, errors):
    """The replicates, rounding, limits and method of a line judged by ``table``."""
    if line.replicates != table.stages[0].units or line.replicate_limits:
        errors["replicates"] = (
            f"A test judged in stages takes the {table.stages[0].units} units of its first stage "
            "as its replicates, judged by the table only."
        )
    method = line.method if line.method_id else None
    if method is not None and any(
        revision.plate_count for revision in method.revisions.filter(status="approved")
    ):
        errors["method"] = "A test counted on plates or in tubes is not judged in stages."
    if table.by_outcome:
        return
    if table.by_count:
        if line.reporting_decimals is not None:
            errors["reporting_decimals"] = "A count judged by a sampling plan is not rounded."
        if (
            line.lower_limit is not None
            or line.upper_limit != table.final.outside
            or not line.upper_inclusive
        ):
            errors["upper_limit"] = (
                "The upper limit of a count judged by a sampling plan is the accept number of "
                "its last sample, inclusive, with no lower limit."
            )
        return
    if line.reporting_decimals is None:
        errors["reporting_decimals"] = (
            f"A test judged in stages rounds each unit and the {table.quantity} before "
            "comparison; enter the decimals."
        )
    elif line.reporting_decimals < table.least_decimals:
        errors["reporting_decimals"] = (
            f"The acceptance value is rounded to at least {table.least_decimals} decimal "
            f"place{'s' if table.least_decimals != 1 else ''}, as L1 states it."
        )
    final = table.final
    if (line.lower_limit, line.upper_limit) != (final.lower, final.upper) or not (
        line.lower_inclusive and line.upper_inclusive
    ):
        errors["lower_limit"] = (
            f"The limits of a test judged in stages are those of the {table.quantity} at its "
            "last stage, both inclusive."
        )


@transaction.atomic
def add_test_line(*, actor, revision, reason, **fields):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(revision)
    if locked.tests.filter(code=fields.get("code")).exists():
        raise ValidationError({"code": "This test code is already on the revision."})
    line = SpecificationTest(specification_revision=locked, created_by=actor, **fields)
    validate_test_line(line)
    line.full_clean()
    line.save()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="specification_revision.test_added",
        obj=locked,
        after=line.content(),
        reason=reason,
    )
    return line


@transaction.atomic
def remove_test_line(*, actor, line, reason):
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    locked = _locked_draft(line.specification_revision)
    line = SpecificationTest.objects.select_for_update().get(
        pk=line.pk, specification_revision=locked
    )
    before = line.content()
    line.delete()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="specification_revision.test_removed",
        obj=locked,
        before=before,
        reason=reason,
    )
    return locked


# Approval and withdrawal -----------------------------------------------------------------------


def ensure_independent(actor, revision):
    """No self-review: the author and anyone who edited the draft cannot approve it."""
    if revision.author_id == actor.pk:
        raise PermissionDenied("You authored this revision; another quality approver must sign.")
    edited = AuditEvent.objects.filter(
        object_type=revision._meta.label_lower, object_id=str(revision.pk), actor=actor
    ).exclude(action__startswith="signed.")
    if edited.exists():
        raise PermissionDenied("You edited this draft; another quality approver must sign.")


def calculation_problems(revision):
    """What to fix before a version's calculation can be approved; empty when absent or valid."""
    if not revision.has_calculation:
        return []
    problems = []
    inputs = list(revision.calculation_inputs.all())
    codes = {item.code for item in inputs}
    formula = revision.calculation_formula.strip()
    if not formula:
        problems.append("Set the formula, or clear the calculation to remove its inputs.")
    else:
        try:
            used = formulas.parse(formula).names
        except formulas.FormulaError as exc:
            problems.append(f"The formula is not valid: {exc}")
        else:
            if missing := sorted(used - codes):
                problems.append("The formula uses names that are not inputs: " + ", ".join(missing))
            if unused := sorted(codes - used):
                problems.append("These inputs are not used by the formula: " + ", ".join(unused))
    if not 1 <= len(inputs) <= MAX_CALCULATION_INPUTS:
        problems.append(f"A calculation needs 1 to {MAX_CALCULATION_INPUTS} inputs.")
    if not revision.calculation_unit:
        problems.append("Set the unit of the calculated result.")
    if revision.calculation_decimals is None:
        problems.append("Set the number of decimals of the calculated result.")
    return problems


def _check_method_revision(revision):
    if not revision.document_ref.strip() or not revision.suitability_ref.strip():
        raise ValidationError("Link the controlled procedure and suitability evidence.")
    evidence.check_relied_on(revision)
    if revision.requires_batch and not revision.qc_checks.exists():
        raise ValidationError("A method that runs in a QC batch needs at least one QC check.")
    if problems := calculation_problems(revision):
        raise ValidationError(["Calculation: " + problem for problem in problems])
    if problems := file_import_problems(revision):
        raise ValidationError(["File import: " + problem for problem in problems])
    if problems := plate_count_problems(revision):
        raise ValidationError(["Plate count: " + problem for problem in problems])


def assay_line_problem(line, lines):
    """Why the line of mass variation ``line`` cannot take its assay result A from ``lines`` (the
    lines of its specification version), or "": the assay line it names must be one of them,
    numeric, judged on its replicates, in the same unit, and required whenever it is."""
    table = stage_tests.parse(line.stages)
    code = table.mass.assay
    assay = next((other for other in lines if other.code == code), None)
    if assay is None:
        return f"its assay result A comes from {code}, which is not a test of this version."
    if assay.result_type != "numeric" or assay.stages or assay.unit != line.unit:
        return (
            f"its assay result A comes from {code}, which must be numeric in {line.unit} and "
            "judged on its replicates, not in stages."
        )
    if line.per_container != assay.per_container:
        return f"mark both this line and its assay {code} for each sampled container, or neither."
    if line.required and not assay.required:
        return f"it is required for QC disposition, so its assay line {code} must be required too."
    return ""


def _mass_variation(line):
    """The table of mass variation of a line, or None."""
    if not line.stages:
        return None
    try:
        table = stage_tests.parse(line.stages)
    except stage_tests.StageTableError:
        return None
    return table if table.by_mass else None


def _check_specification_revision(revision):
    lines = list(revision.tests.select_related("method"))
    if not lines:
        raise ValidationError("Add at least one test before approval.")
    missing = []
    for line in lines:
        if _mass_variation(line) and (problem := assay_line_problem(line, lines)):
            raise ValidationError(f"Test {line.code}: {problem}")
        if line.result_type == "qualitative" and not line.expected_result:
            raise ValidationError(
                f"Test {line.code} has no expected outcome (it was copied from a version approved "
                "before outcomes were recorded). Remove the test and add it again with the "
                "expected outcome, then approve."
            )
        try:
            validate_test_line(line)
        except ValidationError as exc:
            raise ValidationError([f"Test {line.code}: {m}" for m in exc.messages]) from exc
        # The method version that will apply when the specification does: at its start, or
        # now for a specification whose start has already passed.
        method_revision = effective_revision(
            MethodRevision, line.method, max(revision.effective_from, timezone.now())
        )
        if method_revision is None:
            missing.append(line.method.code)
            continue
        calculation = method_revision.approved_content.get("calculation")
        mass = _mass_variation(line)
        if mass is not None and calculation and calculation["unit"] != mass.mass.unit:
            raise ValidationError(
                f"Test {line.code}: method {line.method.code} version {method_revision.version} "
                f"calculates in {calculation['unit']}; the masses of this mass variation are "
                f"weighed in {mass.mass.unit}."
            )
        if (
            mass is None
            and calculation
            and (line.result_type != "numeric" or line.unit != calculation["unit"])
        ):
            raise ValidationError(
                f"Test {line.code}: method {line.method.code} version {method_revision.version} "
                f"calculates its result in {calculation['unit']}, so the test must be numeric "
                f"with the unit {calculation['unit']}."
            )
        if (
            line.unit_plan
            and line.result_type == "numeric"
            and not method_revision.approved_content.get("plate_count")
        ):
            raise ValidationError(
                f"Test {line.code} needs an approved most probable number method."
            )
        if plate_count := method_revision.approved_content.get("plate_count"):
            procedure = plate_counts.parse(plate_count)
            if procedure.mpn and (
                line.result_type != "numeric" or line.unit not in plate_counts.MPN_UNITS
            ):
                raise ValidationError(
                    f"Test {line.code}: method {line.method.code} version "
                    f"{method_revision.version} gives a most probable number, so the test must "
                    "be numeric in " + " or ".join(plate_counts.MPN_UNITS) + "."
                )
            if not procedure.mpn and (
                line.result_type != "count" or line.unit not in plate_counts.UNITS
            ):
                raise ValidationError(
                    f"Test {line.code}: method {line.method.code} version "
                    f"{method_revision.version} counts colonies on plates, so the test must be a "
                    "count in " + " or ".join(plate_counts.UNITS) + "."
                )
    if missing:
        raise ValidationError(
            "No approved method revision applies when this specification takes effect: "
            + ", ".join(sorted(set(missing)))
        )


CHECKS = {
    MethodRevision: _check_method_revision,
    SpecificationRevision: _check_specification_revision,
}


def register_check(model, check):
    """Sibling controlled-revision models (sampling plans) register their approval checks."""
    CHECKS[model] = check


def retirements(revision, at=None):
    """[(earlier approved version, moment it stops applying)] if ``revision`` is approved at
    ``at`` (now by default). Read-only: the approval page shows it and signing repeats it under
    the configuration lock. Raises ValidationError when a later version is already approved for
    the same dates."""
    siblings = (
        type(revision)
        .objects.filter(**{revision.PARENT_FIELD: revision.parent})
        .exclude(pk=revision.pk)
    )
    return supersession_plan(siblings, revision, at or timezone.now())


def approve_revision(*, actor, pin, revision, expected_revision, reason):
    """Sign a draft version as approved and retire the approved versions it overlaps.

    An earlier approved version of the same document whose period overlaps stops applying when
    this one takes over (see ``core.services.supersession_plan``); each retirement is audited
    in the same transaction as the signature. Lots keep the versions frozen for them.
    """
    model = type(revision)
    check = CHECKS[model]

    def apply(locked):
        _lock_config()
        if locked.status != RevisionStatus.DRAFT:
            raise ValidationError("Only draft revisions can be approved.")
        ensure_independent(actor, locked)
        check(locked)
        supersede(
            actor=actor,
            plan=retirements(locked, locked._signing_timestamp),
            revision=locked,
            action="revision.superseded",
            reason=reason,
        )
        content = locked.content()
        locked.approved_content = content
        locked.approved_hash = digest(content)
        locked.status = RevisionStatus.APPROVED

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=revision,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission=AUTHOR_ROLE,
        apply=apply,
    )


@transaction.atomic
def withdraw_revision(*, actor, revision, expected_revision, reason):
    """Withdraw a draft that will not be approved. Approved versions are never withdrawn here."""
    require_role(actor, AUTHOR_ROLE)
    _require_reason(reason)
    try:
        locked = _locked_draft(revision)
    except ValidationError as exc:
        raise ValidationError("Only draft revisions can be withdrawn.") from exc
    if locked.revision != expected_revision:
        raise ValidationError("Record changed. Reload before withdrawing.")
    before = snapshot(locked)
    locked.status = RevisionStatus.WITHDRAWN
    locked.revision += 1
    locked.save()
    record_event(
        actor=actor,
        action="revision.withdrawn",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def approved_snapshot(revision):
    if revision.status != RevisionStatus.APPROVED:
        raise ValidationError("Only approved revisions have a frozen snapshot.")
    return {"content": revision.approved_content, "hash": revision.approved_hash}


# Effective selection and requirement resolution ------------------------------------------------


def effective_revision(model, parent, at):
    """The approved revision that applies at ``at``, or None: inside its effective period and
    not superseded by then. The latest version wins where a version was approved after its own
    start, while the one it retired still applied."""
    return (
        model.objects.filter(applies_at(at), **{model.PARENT_FIELD: parent})
        .order_by("-version")
        .first()
    )


def _method_payload(revision):
    payload = {
        "revision_id": revision.pk,
        "code": revision.method.code,
        "version": revision.version,
        "document_ref": revision.document_ref,
        "suitability_kind": revision.suitability_kind,
        "suitability_ref": revision.suitability_ref,
        "requires_batch": revision.approved_content.get("requires_batch", False),
        "qc_checks": revision.approved_content.get("qc_checks", []),
        "requires_equipment": revision.approved_content.get("requires_equipment", False),
        "requires_reagent": revision.approved_content.get("requires_reagent", False),
        "calculation": revision.approved_content.get("calculation"),
        "approved_hash": revision.approved_hash,
    }
    # Only a version with a file import carries the key, so the payloads (and the hashes of
    # the lot assignments that freeze them) of every other version stay as they were.
    if file_import := revision.approved_content.get("file_import"):
        payload["file_import"] = file_import
    # Likewise only a version with a plate count carries that key.
    if plate_count := revision.approved_content.get("plate_count"):
        payload["plate_count"] = plate_count
    return payload


def effective_batch_methods(at=None):
    """Payloads of methods whose approved version effective at ``at`` runs in a QC batch."""
    at = at or timezone.now()
    revisions = (
        MethodRevision.objects.filter(applies_at(at), requires_batch=True)
        .select_related("method")
        .order_by("method__code", "version")
    )
    # One version per method: the latest of those that apply (see ``effective_revision``).
    latest = {revision.method_id: revision for revision in revisions}
    return [_method_payload(revision) for revision in latest.values()]


def normalize_scopes(scopes):
    """The scopes named for a lot, each once: ``general`` first, then the overlays by name."""
    names = sorted(set(scopes))
    return [name for name in names if name == GENERAL] + [n for n in names if n != GENERAL]


def _rules_payload(rules):
    return {
        "id": rules.pk,
        "code": rules.code,
        "version": rules.version,
        "segment": rules.segment,
        "required_tests": list(rules.policy["required_tests"]),
    }


def _specification_payload(spec, revision):
    return {
        "revision_id": revision.pk,
        "code": spec.code,
        "version": revision.version,
        "approved_hash": revision.approved_hash,
        "effective_from": revision.effective_from.isoformat(),
        "effective_until": revision.effective_until.isoformat(),
    }


def same_requirement(before, after):
    """True when testing would freeze the same requirement for both lines (see
    ``test_requirement``) and both are required alike; a line an earlier release froze
    without today's keys counts as different."""
    if before["required"] != after["required"]:
        return False
    try:
        return test_requirement(before, "") == test_requirement(after, "")
    except KeyError:
        return False


# Keys a line frozen by an earlier release may lack; they read as that release meant them.
LINE_DEFAULTS = {
    "lower_inclusive": True,
    "upper_inclusive": True,
    "expected_result": "",
    "reporting_decimals": None,
    "replicates": 1,
}


def requirement_text(line):
    """One requirement line as text: acceptance, rounding, replicates and method version."""
    line = {**LINE_DEFAULTS, **line}
    parts = [describe_limits(line)]
    if line.get("per_container"):
        parts.append("for each sampled container")
    if line["result_type"] != "qualitative" and line["reporting_decimals"] is not None:
        parts.append(f"rounded to {line['reporting_decimals']} decimals")
    if line.get("stages"):
        parts.append("in stages")
    elif line["replicates"] != 1:
        parts.append(f"{line['replicates']} replicates")
    parts.append(f"method {line['method']['code']} v{line['method']['version']}")
    return " · ".join(parts)


def statement_text(line):
    """A requirement line in full, for choosing between statements of one test:
    ``requirement_text`` and what it leaves out, where that is not the default."""
    line = {**LINE_DEFAULTS, **line}
    parts = [requirement_text(line)]
    if line["result_type"] == "count":
        parts.append("whole-number count")
    judged_by_mean = line["replicates"] != 1 and not line.get("replicate_limits", True)
    if judged_by_mean and not line.get("stages"):
        parts.append("replicates judged by their mean only")
    if retests := line.get("max_retests", 0):
        parts.append(f"up to {retests} retest{'' if retests == 1 else 's'}")
    return " · ".join(parts)


# What a difference between two statements of a test is called, by the key of the frozen
# test requirement (``test_requirement``) that differs. The schema follows from the others.
DIFFERENCES = {
    "schema": "",
    "result_schema": "",
    "unit_plan": "sample-unit plan",
    "per_container": "testing each sampled container",
    "name": "name",
    "result_type": "result type",
    "unit": "unit",
    "bounds": "limits",
    "lower_limit": "limits",
    "upper_limit": "limits",
    "lower_inclusive": "limits",
    "upper_inclusive": "limits",
    "expected_result": "expected outcome",
    "criterion": "expected outcome",
    "reporting_decimals": "rounding",
    "replicates": "replicates",
    "replicate_limits": "whether each replicate must meet the limits",
    "max_retests": "retests allowed",
    "method": "method version",
    "required": "required or information only",
    "stages": "acceptance table in stages",
    "decision_rule": "measurement uncertainty and decision rule",
}


def _differences(lines):
    """What several statements of one test differ in, in words: everything testing would
    freeze differently, and whether the test is required."""
    shapes = []
    for line in lines:
        try:
            shape = {**test_requirement(line, ""), "required": line["required"]}
        except KeyError:
            return ["how the line was approved"]
        if shape.pop("bounds", None) == "inclusive":
            # An /1 line states inclusive numeric limits in its own keys: compared in the keys
            # of the other shapes, so that it differs from them only in what it states.
            shape.update(lower_inclusive=True, upper_inclusive=True)
        shapes.append(shape)
    found = []
    for key in dict.fromkeys(key for shape in shapes for key in shape):
        # An absent key and an empty text mean the same; 0 and False do not.
        values = {
            json.dumps(None if shape.get(key) == "" else shape.get(key), sort_keys=True)
            for shape in shapes
        }
        label = DIFFERENCES.get(key, key)
        if len(values) > 1 and label and label not in found:
            found.append(label)
    return found


# Keys of an approved specification line in plain words, for a difference that has no visible
# effect on the wording of a statement.
PLAIN_KEYS = {
    "result_type": "result type",
    "unit": "unit",
    "lower_limit": "lower limit",
    "lower_inclusive": "lower limit included",
    "upper_limit": "upper limit",
    "upper_inclusive": "upper limit included",
    "reporting_decimals": "rounding decimals",
    "expected_result": "expected outcome",
    "expected_text": "criterion",
    "replicates": "replicates",
    "replicate_limits": "each replicate must meet the limits",
    "max_retests": "retests allowed",
    "decision_rule": "measurement uncertainty",
}


def _plain(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, dict) and set(value) in (decision_rules.KEYS, decision_rules.BAND_KEYS):
        # A decision rule: where U was evaluated is the one part the limits' wording leaves out.
        return f"U = {value['uncertainty']} (k = {value['coverage_factor']}), {value['basis']}"
    return "not stated" if value in (None, "") else str(value)


def _tell_apart(statements, lines):
    """Statements of one test differ, yet two can read the same when the difference has no
    visible effect (a replicate rule with one replicate, the inclusion of a limit that is
    not set, a unit on a qualitative line). Each then states the differing values as
    approved, so that no two statements a signer chooses between read alike."""
    shown = [(item["name"], item["text"], item["required"]) for item in statements]
    if len(set(shown)) == len(shown):
        return
    lines = [{**LINE_DEFAULTS, **line} for line in lines]
    for key, words in PLAIN_KEYS.items():
        values = [_plain(line.get(key)) for line in lines]
        if len(set(values)) > 1:
            for item, value in zip(statements, values, strict=True):
                item["text"] += f" · {words}: {value}"


def _statement(group):
    """One way a test is stated, with the scopes and specifications that state it so."""
    scope, spec, revision, line = group[0]
    return {
        "scope": scope,
        "scopes": [candidate[0] for candidate in group],
        "specification": {
            "revision_id": revision.pk,
            "code": spec.code,
            "version": revision.version,
        },
        "name": line["name"],
        "text": statement_text(line),
        "required": line["required"],
    }


class Applicable:
    """Everything that applies to a material at a stage under one or more scopes, read once.

    Every specification of a named scope applies in full, and so does every additional rule
    set in force that names the material, stage or one of the scopes (``rules`` is the lot's
    own rule set; additional ones are selected only when it is given). ``freeze`` turns what
    was read into the requirement payload and reads nothing more, so a page, the token of
    what it showed and the signature that follows a choice all rest on the same versions.
    """

    def __init__(self, *, material, stage, scopes, rules=None, at=None, inspections=None):
        self.inspections = inspections
        self.material, self.stage = material, stage
        self.at = at or timezone.now()
        self.scopes = normalize_scopes(scopes)
        self.reasons = []  # what is missing or not in force, whatever is chosen
        self.rules_payload = None
        self.extra = []
        at = self.at
        if rules is not None:
            try:
                validate_rules(rules, at)
                self.rules_payload = _rules_payload(rules)
            except ValidationError:
                self.reasons.append(f"Rule set {rules} is not approved and effective.")
            self.extra = additional_rules(
                material=material.code,
                stage=stage,
                scopes=self.scopes,
                at=at,
                exclude_code=rules.code,
            )
        self.combined = len(self.scopes) > 1 or bool(self.extra)
        # A scope may select rule sets only; one that selects nothing at all is incomplete.
        ruled = {name for rule in self.extra for name in rule.policy[APPLIES_TO].get("scopes", [])}
        self.specifications = []  # [(scope, specification, revision in force)]
        for name in self.scopes:
            spec = Specification.objects.filter(material=material, stage=stage, scope=name).first()
            revision = effective_revision(SpecificationRevision, spec, at) if spec else None
            if spec is None:
                if name not in ruled:
                    self.reasons.append(
                        f"No specification exists for {material.code} at stage {stage} and "
                        f"scope {name}."
                    )
            elif revision is None:
                self.reasons.append(
                    f"Specification {spec.code} has no approved version effective now."
                )
            else:
                self.specifications.append((name, spec, revision))
        if not self.specifications and not self.reasons:
            self.reasons.append(
                f"No specification applies to {material.code} at stage {stage}: "
                f"{', '.join(self.scopes)} select{'s' if len(self.scopes) == 1 else ''} rule "
                "sets only."
            )
        self.methods = {}  # method code -> payload of the version in force, or None
        stated = {}  # test code -> [(scope, specification, revision, line with its method)]
        self.required_as_stated = {}  # test code -> required by a specification at all
        for name, spec, revision in self.specifications:
            for line in revision.approved_content["tests"]:
                code = line["code"]
                self.required_as_stated[code] = (
                    self.required_as_stated.get(code, False) or line["required"]
                )
                if line["method"] not in self.methods:
                    method = Method.objects.get(code=line["method"])
                    method_revision = effective_revision(MethodRevision, method, at)
                    self.methods[line["method"]] = (
                        _method_payload(method_revision) if method_revision else None
                    )
                    if method_revision is None:
                        self.reasons.append(
                            f"Method {method.code} has no approved version effective now."
                        )
                if self.methods[line["method"]] is None:
                    continue
                if attribute_plans.is_scheme(line.get("stages")):
                    if self.inspections is None:
                        self.reasons.append(
                            f"{code} requires a signed inspection for a received lot."
                        )
                        continue
                    if digest(revision.approved_content) != revision.approved_hash:
                        self.reasons.append(f"{revision} could not be verified.")
                        continue
                    try:
                        line = self.inspections.resolve(revision, line)
                    except ValidationError as exc:
                        self.reasons.extend(exc.messages)
                        continue
                stated.setdefault(code, []).append(
                    (name, spec, revision, {**line, "method": self.methods[line["method"]]})
                )
        # test code -> the distinct ways the specifications state it, each a list of the
        # (scope, specification, revision, line) that state it so.
        self.statements = {}
        for code, candidates in stated.items():
            groups = []
            for candidate in candidates:
                for group in groups:
                    if same_requirement(group[0][3], candidate[3]):
                        group.append(candidate)
                        break
                else:
                    groups.append([candidate])
            self.statements[code] = groups

    @property
    def differing(self):
        """The tests the specifications state differently, each with its statements, what
        they differ in and the reason it holds a lot until one is chosen."""
        found = []
        for code, groups in self.statements.items():
            if len(groups) < 2:
                continue
            statements = [_statement(group) for group in groups]
            _tell_apart(statements, [group[0][3] for group in groups])
            found.append(
                {
                    "code": code,
                    "name": groups[0][0][3]["name"],
                    "differs": _differences([group[0][3] for group in groups]),
                    "candidates": statements,
                    "reason": "Specifications "
                    + " and ".join(
                        f"{item['specification']['code']} v{item['specification']['version']}"
                        f" ({', '.join(item['scopes'])})"
                        for item in statements
                    )
                    + f" state different requirements for {code}. Quality decides which "
                    "one applies to this lot.",
                }
            )
        return found

    @property
    def agreed(self):
        """The tests stated one way only, by one specification or by several alike."""
        return [
            {
                "code": code,
                "name": groups[0][0][3]["name"],
                "text": statement_text(groups[0][0][3]),
                "required": groups[0][0][3]["required"],
                "sources": [candidate[0] for candidate in groups[0]],
            }
            for code, groups in self.statements.items()
            if len(groups) == 1
        ]

    @property
    def applied(self):
        """The versions that were read, for the token of what a page showed: every
        specification, additional rule set and method version in force."""
        return {
            "rules": self.rules_payload["id"] if self.rules_payload else None,
            "additional_rules": [rule.pk for rule in self.extra],
            "specifications": [
                [name, revision.pk, revision.approved_hash]
                for name, _, revision in self.specifications
            ],
            **(
                {"inspections": self.inspections.selected}
                if self.inspections and self.inspections.selected
                else {}
            ),
            "methods": sorted(
                [code, payload["revision_id"] if payload else None]
                for code, payload in self.methods.items()
            ),
        }

    def line(self, code, scope):
        """The requirement line that ``scope`` states for the test, or None."""
        for group in self.statements.get(code, []):
            for name, _, _, line in group:
                if name == scope:
                    return line
        return None

    def freeze(self, decisions=None):
        """The requirement payload, or ``ApplicabilityHold``.

        A test that the specifications state alike is one requirement. A test they state
        differently is a conflict: nothing is merged and neither the stricter nor the wider
        statement is picked; it holds until ``decisions`` ({test code: scope whose statement
        applies}) names a scope that states the test. A missing specification, method or
        rule coverage is a hold for the quality owner. Reads nothing: the same object can be
        frozen again with other decisions.
        """
        decisions = dict(decisions or {})
        reasons = list(self.reasons)
        differing = {conflict["code"]: conflict for conflict in self.differing}
        tests, decided, conflicts = [], [], []
        required_codes = {code for code, required in self.required_as_stated.items() if required}
        for code, groups in self.statements.items():
            chosen = groups[0]
            if len(groups) > 1:
                wanted = decisions.get(code)
                index = next(
                    (i for i, g in enumerate(groups) if any(c[0] == wanted for c in g)), None
                )
                if index is None:
                    conflicts.append(differing[code])
                    continue
                chosen = groups[index]
                # The statement as it reads among the others (see ``_tell_apart``).
                stated = differing[code]["candidates"][index]
                decided.append(
                    {
                        "code": code,
                        **stated,
                        # The scope that was named; ``scopes`` lists all that state it so.
                        "scope": wanted,
                        "differs": differing[code]["differs"],
                        "alternatives": [
                            item for item in differing[code]["candidates"] if item is not stated
                        ],
                    }
                )
            line = chosen[0][3]
            if not line.get("per_container") and any(
                group[0][3].get("per_container") for group in groups
            ):
                reasons.append(
                    f"A specification requires {code} for each sampled container. "
                    "Choose a statement with that requirement."
                )
            if line["required"]:
                required_codes.add(code)
            else:
                required_codes.discard(code)
            tests.append({**line, "sources": [c[0] for c in chosen]} if self.combined else line)
        if self.specifications:
            for payload in [self.rules_payload, *(_rules_payload(rule) for rule in self.extra)]:
                if payload is None:
                    continue
                uncovered = sorted(set(payload["required_tests"]) - required_codes)
                if uncovered and not self.combined:
                    reasons.append(
                        "Rule set requires tests missing from the specification: "
                        + ", ".join(uncovered)
                    )
                elif uncovered:
                    reasons.append(
                        f"Rule set {payload['code']} v{payload['version']} requires tests that "
                        "no specification applying to the lot requires: " + ", ".join(uncovered)
                    )
        if reasons or conflicts:
            raise ApplicabilityHold(reasons, conflicts)
        name, spec, revision = self.specifications[0]
        payload = {
            "schema": REQUIREMENTS_SCHEMA_V2 if self.combined else REQUIREMENTS_SCHEMA,
            "resolved_at": self.at.isoformat(),
            "material": {
                "id": self.material.pk,
                "code": self.material.code,
                "name": self.material.name,
                "kind": self.material.kind,
            },
            "stage": self.stage,
            "scope": name,
            "rules": self.rules_payload,
            "specification": _specification_payload(spec, revision),
            "tests": tests,
        }
        if self.inspections and self.inspections.selected:
            payload["inspections"] = self.inspections.selected
        if self.combined:
            payload.update(
                scopes=self.scopes,
                additional_rules=[
                    {**_rules_payload(rule), "applies_to": rule.policy[APPLIES_TO]}
                    for rule in self.extra
                ],
                specifications=[
                    {"scope": name, **_specification_payload(spec, revision)}
                    for name, spec, revision in self.specifications
                ],
                decisions=decided,
            )
        return payload


def resolve_requirements(
    *, material, stage, scope=GENERAL, scopes=None, rules=None, at=None, decisions=None
):
    """Resolve the approved, effective requirements for a material at a stage under one or
    more scopes (``general`` and named market or customer overlays), or raise
    ``ApplicabilityHold`` (see ``Applicable``). The payload is plain JSON to be frozen by
    the caller.

    One scope without additional rule sets yields ``oq.requirements/1`` exactly as before;
    anything more yields ``oq.requirements/2``, which keeps the same keys (``specification``
    is the first one) and adds ``scopes``, ``specifications``, ``additional_rules``,
    ``decisions`` and, on each test, the ``sources`` (scopes) that state it.
    """
    read = Applicable(
        material=material,
        stage=stage,
        scopes=scopes if scopes is not None else [scope],
        rules=rules,
        at=at,
    )
    return read.freeze(decisions)


# Analytical testing contract (oq.test-requirement/1 and /2) -------------------------------------

TEST_REQUIREMENT_SCHEMA = "oq.test-requirement/1"
TEST_REQUIREMENT_SCHEMA_V2 = "oq.test-requirement/2"
TEST_REQUIREMENT_SCHEMA_V3 = "oq.test-requirement/3"
TEST_REQUIREMENT_SCHEMA_V4 = "oq.test-requirement/4"
TEST_REQUIREMENT_SCHEMA_V5 = "oq.test-requirement/5"
TEST_REQUIREMENT_SCHEMA_V6 = "oq.test-requirement/6"
TEST_REQUIREMENT_SCHEMA_V7 = "oq.test-requirement/7"
TEST_REQUIREMENT_SCHEMA_V8 = "oq.test-requirement/8"


def method_requirement(method):
    """Analytical method shape from a catalog method payload; QC check limits are inclusive.

    A method without a calculation and without resource flags keeps exactly the four keys that
    tests in progress froze. Any other method adds ``requires_equipment``, ``requires_reagent``
    and ``calculation``; payloads frozen earlier lack those keys and read as absent. A method
    with a file import adds ``file_import`` to those seven keys, and a method with a plate count
    adds ``plate_count`` (it never has a file import).
    """
    shape = {
        "code": method["code"],
        "revision": method["version"],
        "requires_batch": method["requires_batch"],
        "qc_checks": [dict(check) for check in method["qc_checks"]],
    }
    equipment = bool(method.get("requires_equipment", False))
    reagent = bool(method.get("requires_reagent", False))
    calculation = method.get("calculation")
    file_import = method.get("file_import")
    plate_count = method.get("plate_count")
    if (
        calculation is None
        and not equipment
        and not reagent
        and file_import is None
        and plate_count is None
    ):
        return shape
    shape.update(
        requires_equipment=equipment,
        requires_reagent=reagent,
        calculation=copy.deepcopy(calculation),
    )
    if file_import is not None:
        shape["file_import"] = copy.deepcopy(file_import)
    if plate_count is not None:
        shape["plate_count"] = copy.deepcopy(plate_count)
    return shape


def test_requirement(test, source):
    """A marked line keeps its exact result contract and adds the scope of sampling."""
    payload = _result_requirement(test, source)
    if test.get("unit_plan") is not None:
        if test.get("per_container") or test.get("stages"):
            raise ValidationError("Use a sample-unit plan on its own.")
        payload.update(
            schema="oq.test-requirement/9",
            result_schema=payload["schema"],
            unit_plan=copy.deepcopy(test["unit_plan"]),
        )
    if test.get("per_container"):
        payload.update(
            schema=TEST_REQUIREMENT_SCHEMA_V8, result_schema=payload["schema"], per_container=True
        )
    return payload


def _result_requirement(test, source):
    """Translate one frozen catalog test line to the analytical keys without coercion.

    A numeric line with both bounds inclusive is emitted as ``oq.test-requirement/1``, byte for
    byte as before, because tests in progress froze that payload and its hash. Every other shape
    is ``oq.test-requirement/2``, or ``/3`` (the same keys) when the method adds the resource flags
    or a calculation, or ``/4`` (the same keys again) when it also reads an instrument file, or
    ``/5`` (the same keys again) when its results are counted on plates. A line judged in stages
    is ``/6`` and a line that states its measurement uncertainty ``/7`` (the ``/2`` keys and its
    ``decision_rule``), whatever its method.
    Values pass through as frozen, so shapes the analytical parser cannot execute (for example
    a qualitative line approved without an expected outcome, which yields
    ``expected_result: None``) are held there, never repaired here.
    ``reporting_decimals: None`` passes through as exact comparison without rounding.
    """
    method = method_requirement(test["method"])
    extended = "calculation" in method
    if test.get("stages"):
        # A line judged in stages: the /2 keys and its acceptance table.
        return {
            "schema": TEST_REQUIREMENT_SCHEMA_V6,
            "source": source,
            "test_code": test["code"],
            "name": test["name"],
            "result_type": test["result_type"],
            "unit": test["unit"],
            "lower_limit": test["lower_limit"],
            "upper_limit": test["upper_limit"],
            "lower_inclusive": test["lower_inclusive"],
            "upper_inclusive": test["upper_inclusive"],
            "expected_result": test.get("expected_result") or None,
            "criterion": test["expected_text"],
            "replicates": test["replicates"],
            "reporting_decimals": test["reporting_decimals"],
            "replicate_limits": test["replicate_limits"],
            "max_retests": test["max_retests"],
            "method": method,
            "stages": copy.deepcopy(test["stages"]),
        }
    if test.get("decision_rule"):
        # A line that states its measurement uncertainty: the /2 keys and its decision rule.
        return {
            "schema": TEST_REQUIREMENT_SCHEMA_V7,
            "source": source,
            "test_code": test["code"],
            "name": test["name"],
            "result_type": test["result_type"],
            "unit": test["unit"],
            "lower_limit": test["lower_limit"],
            "upper_limit": test["upper_limit"],
            "lower_inclusive": test["lower_inclusive"],
            "upper_inclusive": test["upper_inclusive"],
            "expected_result": test.get("expected_result") or None,
            "criterion": test["expected_text"],
            "replicates": test["replicates"],
            "reporting_decimals": test["reporting_decimals"],
            "replicate_limits": test["replicate_limits"],
            "max_retests": test["max_retests"],
            "method": method,
            "decision_rule": copy.deepcopy(test["decision_rule"]),
        }
    if (
        test["result_type"] == "numeric"
        and test["lower_inclusive"]
        and test["upper_inclusive"]
        and not extended
    ):
        return {
            "schema": TEST_REQUIREMENT_SCHEMA,
            "source": source,
            "test_code": test["code"],
            "name": test["name"],
            "result_type": test["result_type"],
            "bounds": "inclusive",
            "unit": test["unit"],
            "lower_limit": test["lower_limit"],
            "upper_limit": test["upper_limit"],
            "replicates": test["replicates"],
            "reporting_decimals": test["reporting_decimals"],
            "replicate_limits": test["replicate_limits"],
            "max_retests": test["max_retests"],
            "method": method,
        }
    return {
        "schema": (
            TEST_REQUIREMENT_SCHEMA_V5
            if "plate_count" in method
            else TEST_REQUIREMENT_SCHEMA_V4
            if "file_import" in method
            else TEST_REQUIREMENT_SCHEMA_V3
            if extended
            else TEST_REQUIREMENT_SCHEMA_V2
        ),
        "source": source,
        "test_code": test["code"],
        "name": test["name"],
        "result_type": test["result_type"],
        "unit": test["unit"],
        "lower_limit": test["lower_limit"],
        "upper_limit": test["upper_limit"],
        "lower_inclusive": test["lower_inclusive"],
        "upper_inclusive": test["upper_inclusive"],
        "expected_result": test.get("expected_result") or None,
        "criterion": test["expected_text"],
        "replicates": test["replicates"],
        "reporting_decimals": test["reporting_decimals"],
        "replicate_limits": test["replicate_limits"],
        "max_retests": test["max_retests"],
        "method": method,
    }


def batch_method_requirements(at=None):
    return [method_requirement(m) for m in effective_batch_methods(at)]


# Limits ----------------------------------------------------------------------------------------


def describe_limits(test):
    """Acceptance text of one frozen test line.

    For example "98 – 102 % w/w", "> 5 and ≤ 10 mg/g", "< 10 CFU/g" or
    "Absent: Not detected in 25 g".

    Accepts lines frozen before ``expected_result`` existed: their criterion is shown alone.
    A line judged in stages adds the name of its table, e.g. "Conforms: Disintegrates within
    15 min · Disintegration: 6 units, then 12 more (acceptance table in stages)", and a count
    judged by a sampling plan its samples, e.g. "Single sampling: 80 units, accept 2, reject 3
    (sampling by attributes)".
    """
    if test.get("unit_plan") is not None:
        return sample_units.parse(test["unit_plan"]).text(
            test["unit"], test.get("expected_text", "")
        )
    if test["result_type"] == "qualitative":
        expected = test.get("expected_result") or ""
        if not expected:
            return test["expected_text"]
        text = f"{ExpectedResult(expected).label}: {test['expected_text']}"
        if isinstance(test.get("stages"), dict):
            text = f"{text} · {test['stages'].get('name', '')} (acceptance table in stages)"
        return text
    unit = f" {test['unit']}" if test["unit"] else ""
    low, high = test["lower_limit"], test["upper_limit"]
    lower = f"{'≥' if test['lower_inclusive'] else '>'} {low}"
    upper = f"{'≤' if test['upper_inclusive'] else '<'} {high}"
    if low is not None and high is not None:
        if test["lower_inclusive"] and test["upper_inclusive"]:
            text = f"{low} – {high}{unit}"
        else:
            text = f"{lower} and {upper}{unit}"
    elif low is not None:
        text = f"{lower}{unit}"
    else:
        text = f"{upper}{unit}"
    if test.get("stages"):
        stages = test["stages"] if isinstance(test["stages"], dict) else {}
        name = stages.get("name", "")
        if attribute_plans.is_scheme(stages):
            return (
                f"Inspection by lot size · {stages.get('procedure', '')} · "
                f"{stages.get('level', '')} · "
                f"{stage_tests.COUNTED.get(str(stages.get('counts')), '')}"
            )
        if stages.get("schema") == stage_tests.SCHEMA_V4:
            # A plan of sampling by attributes: each sample's accept and reject numbers, as the
            # line's upper limit alone (the last accept number) does not decide it.
            try:
                name = stage_tests.parse(stages).summary()
            except stage_tests.StageTableError:
                pass
            return f"{name} (sampling by attributes)"
        return f"{name or text} (acceptance table in stages)"
    if test.get("decision_rule"):
        text = f"{text}; {decision_text(test)}"
    return text


def decision_text(test):
    """The decision rule of a frozen numeric line in words, e.g. "guarded acceptance, U = 0.8 %
    (k = 2): accepted from 95.8 to 104.2 %"."""
    try:
        rule = decision_rules.parse(test["decision_rule"])
    except decision_rules.DecisionRuleError:
        return "a decision rule this product cannot apply"
    if problem := decision_rules.band_problem(rule, test.get("reporting_decimals")):
        return f"a decision rule this product cannot apply ({problem.rstrip('.')})"

    def limit(key):
        return None if test[key] is None else Decimal(test[key])

    return rule.text(
        limit("lower_limit"),
        limit("upper_limit"),
        test["lower_inclusive"],
        test["upper_inclusive"],
        test["unit"],
    )


def conforms(test, value):
    """Compare one observation with a payload test line. Missing values never conform.

    Qualitative lines compare with the expected outcome (its code or label); a line frozen
    before outcomes existed compares with its criterion text. Counts compare as numbers, and a
    line that states a decision rule against its acceptance limits.
    """
    if value is None or value == "":
        return False
    if test.get("unit_plan"):
        raise ApplicabilityHold(["Judge all sample units together under the approved plan."])
    if attribute_plans.is_scheme(test.get("stages")):
        raise ApplicabilityHold(["Select the approved inspection for the lot before testing."])
    if test["result_type"] == "qualitative":
        observed = str(value).strip().casefold()
        expected = test.get("expected_result") or ""
        if expected:
            return observed in {expected, ExpectedResult(expected).label.casefold()}
        return observed == test["expected_text"].strip().casefold()
    try:
        observed = rounded(Decimal(str(value)), test["reporting_decimals"])
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError("A numeric result must be an exact decimal value.") from exc
    if not observed.is_finite():
        raise ValidationError("A numeric result must be finite.")
    low = None if test["lower_limit"] is None else Decimal(test["lower_limit"])
    high = None if test["upper_limit"] is None else Decimal(test["upper_limit"])
    if test.get("decision_rule"):
        # Judged against the acceptance limits of the line's decision rule.
        low, high = decision_rules.parse(test["decision_rule"]).limits(low, high)
    if low is not None and (observed < low or (observed == low and not test["lower_inclusive"])):
        return False
    if high is not None and (observed > high or (observed == high and not test["upper_inclusive"])):
        return False
    return True


__all__ = [
    "ApplicabilityHold",
    "approved_snapshot",
    "conforms",
    "describe_limits",
    "effective_batch_methods",
    "batch_method_requirements",
    "test_requirement",
    "plain",
    "requirement_text",
    "resolve_requirements",
    "same_requirement",
    "statement_text",
    "Applicable",
]
