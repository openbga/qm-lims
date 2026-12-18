"""Counts of colonies on agar plates: the plates of each replicate from the incubator to their
reading, the count calculated from their colonies, and the pages that record them.

A test whose frozen method counts plates (``spec.plate_count``, see ``core.plate_counts``) takes
no typed result. For each replicate an analyst records the plates as they go into the incubator:
the dilutions plated, the incubator and its temperature, with the other equipment and the lots
used (such as the medium), checked at the bench like any result. The plates are read within the
method's incubation window, counted from the server's time: each plate's colonies and the
incubator's temperature. The replicate is then calculated from the colonies, as an observation
linked to the plates. Plates whose colonies give no count are kept as not countable; plates that
cannot be read (dropped or contaminated, an incubator failure, the window missed) are set aside
with the reason. Either way that replicate gives no result, and quality records that the test
cannot be completed (plates not countable that show more than the upper limit open an
investigation). A count is corrected by correcting the colonies: the plates, as first read, and
the original count stay. Submission and review calculate every count again from its plates.

A method whose plate count is a most probable number incubates tubes instead: the dilutions are
inoculated into tubes, each dilution is read as the number of its tubes that are positive, and
the replicate is the most probable number of that outcome. Every step above is the same, worded
for tubes; tubes that are all positive give no count and are kept as not countable.
"""

import json
import math
from datetime import timedelta
from decimal import Decimal
from fractions import Fraction

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.views.decorators.http import require_http_methods

from core import plate_counts
from core.audit import record_event
from core.services import require_role

from . import isolates as lot_isolates
from .contracts import LESS_THAN, Reading
from .forms import BenchForm, _raw_reference, _reason, bench_fields
from .models import AnalyticalTest, Observation, PlateSet
from .services import (
    ANALYST,
    REPORTED,
    _authorize,
    _bump,
    _check_revision,
    _lock_subjects,
    _raise,
    _require_reason,
    _resource_ids,
    _touch,
    _with_bench,
    subject_refusal,
    supplier_refusal,
)

CONTEXT = "analytical.analyticaltest"
NOT_ACCEPTING = "This test is not accepting observations."
NOT_PLATES = "This test is not counted on plates."
ALL_PLATED = "Plates are recorded for every replicate of this test."
ALL_TUBES = "Tubes are recorded for every replicate of this test."
ENDED = "These plates were already read, found not countable or set aside."
TUBES_ENDED = "These tubes were already read, found not countable or set aside."
IN_BATCH = "Add this test to a QC batch before recording results."
RECHECK = "A count no longer agrees with its plates; "


def _when(moment):
    return date_format(timezone.localtime(moment), "Y-m-d H:i T")


def _temperature(value, label):
    try:
        return plate_counts.number(value, label, places=1)
    except plate_counts.PlateCountError as exc:
        raise ValidationError(str(exc)) from exc


def _vessels(procedure):
    """("plates", "Plates") or, for a most probable number, ("tubes", "Tubes")."""
    return procedure.vessels, procedure.vessels.capitalize()


def _ended(procedure):
    return TUBES_ENDED if procedure.mpn else ENDED


def _plates(call):
    """Run a core.plate_counts step; its refusal becomes a ValidationError."""
    try:
        return call()
    except plate_counts.PlateCountError as exc:
        raise ValidationError(str(exc)) from exc


# Refusals: shared by the pages and the locked services --------------------------------------


def test_refusal(test):
    """Why no plates of this test can be recorded or read now, or None."""
    if test.state != AnalyticalTest.State.OPEN or subject_refusal(test):
        return NOT_ACCEPTING
    if refusal := supplier_refusal(test):
        return refusal
    if test.spec.plate_count is None:
        return NOT_PLATES
    if test.contract_source() is not None:
        return REPORTED
    return None


def start_refusal(test):
    """Why no plates can go into the incubator for this test now, or None."""
    if refusal := test_refusal(test):
        return refusal
    if test.spec.method.requires_batch and test.batch_id is None:
        return IN_BATCH
    if test.plate_sets.count() >= test.spec.replicates:
        return ALL_TUBES if test.spec.plate_count.mpn else ALL_PLATED
    return None


def window(plate_set, procedure):
    """(first, last) moment the plates may be read: the method's earliest and latest hour after
    they went in."""
    start = plate_set.started_at
    return (
        start + timedelta(hours=procedure.min_hours),
        start + timedelta(hours=procedure.max_hours),
    )


def window_refusal(plate_set, procedure, now=None):
    """Why the plates cannot be read at ``now`` (the server's time by default), or None."""
    now = now or timezone.now()
    opens, closes = window(plate_set, procedure)
    vessels = procedure.vessels
    if now < opens:
        return (
            f"These {vessels} are read from {_when(opens)}, after {procedure.min_hours} hours of "
            "incubation."
        )
    if now > closes:
        return (
            f"The reading window of these {vessels} closed at {_when(closes)}, "
            f"{procedure.max_hours} hours after they went in. Set them aside, giving the reason."
        )
    return None


def read_refusal(plate_set, test=None, now=None):
    """Why these plates cannot be read now, or None."""
    test = test or plate_set.test
    if refusal := test_refusal(test):
        return refusal
    if not plate_set.is_open:
        return _ended(test.spec.plate_count)
    return window_refusal(plate_set, test.spec.plate_count, now)


def set_aside_refusal(plate_set, test=None):
    """Why these plates cannot be set aside now, or None. Plates may be set aside at any time
    before they are read, inside or outside the reading window."""
    test = test or plate_set.test
    if refusal := test_refusal(test):
        return refusal
    if not plate_set.is_open:
        return _ended(test.spec.plate_count)
    return None


def correction_refusal(observation, test=None):
    """Why the colonies of this replicate cannot be corrected now, or None."""
    test = test or observation.test
    if not observation.is_plate_count:
        return "This replicate was not counted on plates or in tubes."
    if refusal := test_refusal(test):
        return refusal
    if Observation.objects.filter(supersedes=observation).exists():
        return "This replicate has already been corrected."
    return None


# Services ---------------------------------------------------------------------------------


def _locked(test):
    locked = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
    return locked, _lock_subjects(locked)


def start_plates(
    *,
    actor,
    test,
    dilutions,
    incubator_id,
    temperature,
    expected_revision=None,
    equipment_ids=(),
    reagent_ids=(),
    reason="",
):
    """Record the plates of the next replicate as they go into the incubator.

    ``dilutions`` lists ``{"factor", "volume", "plates"}`` (``"tubes"`` for a most probable
    number); the incubator and any other equipment and lots used (such as the medium) are
    checked at the bench, as for any result."""
    require_role(actor, ANALYST)
    temperature = _temperature(temperature, "The incubator's temperature")
    try:
        incubator_id = int(incubator_id)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"incubator_id": "Select the incubator."}) from exc
    equipment_ids = _resource_ids(equipment_ids, "equipment")
    reagent_ids = _resource_ids(reagent_ids, "reagent or standard lot")

    def work(desk, attempt):
        locked, subjects = _locked(test)
        if locked.spec.unit_plan:
            _check_revision(
                locked, test.revision if expected_revision is None else expected_revision
            )
        _raise(start_refusal(locked))
        spec = locked.spec
        procedure = spec.plate_count
        vessels, title = _vessels(procedure)
        plated = _plates(lambda: plate_counts.plated(procedure, dilutions))
        _plates(lambda: procedure.check_temperature(temperature, f"as the {vessels} went in"))
        replicate = locked.plate_sets.count() + 1
        eligibility = _authorize(
            desk,
            attempt,
            actor=actor,
            method=spec.method,
            test_code=locked.test_code,
            context=(CONTEXT, locked.pk),
            equipment_ids=sorted({incubator_id, *equipment_ids}),
            reagent_ids=reagent_ids,
            reason=reason or f"{title} of replicate {replicate} of {locked.label}",
        )
        incubator = next(
            (
                item
                for item in eligibility.get("equipment", [])
                if isinstance(item, dict) and item.get("id") == incubator_id
            ),
            None,
        )
        if incubator is None:
            raise ValidationError("The bench evidence does not name the incubator.")
        plate_set = PlateSet(
            test=locked,
            replicate=replicate,
            dilutions=[d.as_data() for d in plated],
            incubator={"id": incubator_id, "asset_id": str(incubator.get("asset_id", ""))},
            temperature_in=temperature,
            eligibility=eligibility,
            started_by=actor,
            started_at=timezone.now(),
        )
        plate_set.full_clean()
        plate_set.save()
        _touch(locked)
        _bump(*subjects)
        record_event(
            actor=actor,
            action="plates.started",
            obj=locked,
            after={
                "plate_set": plate_set.pk,
                "replicate": replicate,
                "dilutions": plate_set.dilutions,
                "incubator": plate_set.incubator,
                "temperature_in": plate_counts.plain(temperature),
                "started_at": plate_set.started_at.isoformat(),
                "eligibility": eligibility,
            },
            reason=reason or f"{title} went into the incubator.",
        )
        return plate_set

    return _with_bench(actor, work)


def _calculation_record(spec, count):
    return {
        "method": spec.method.code,
        "revision": spec.method.revision,
        "plate_count": spec.plate_count.as_data(),
        **count.record(),
    }


def _count_fields(spec, count, read):
    """Observation fields of a replicate calculated from read dilutions."""
    reading = Reading(value=count.value, qualifier=LESS_THAN if count.less_than else "")
    spec.check_reading(reading)
    return {
        "value": count.value,
        "qualifier": reading.qualifier,
        "outcome": "",
        "value_text": count.text,
        "observed_text": "",
        "inputs": [d.as_data() for d in read],
        "calculation": _calculation_record(spec, count),
    }


def _qualification(desk, attempt, *, actor, spec, test, reason):
    """The analyst's qualification for the method, checked at the bench: work on plates that
    uses no instrument or lot of its own (reading, finding them not countable, setting them
    aside). A refusal rolls the entry back and is audited by the bench."""
    return _authorize(
        desk,
        attempt,
        actor=actor,
        method=spec.method,
        test_code=test.test_code,
        context=(CONTEXT, test.pk),
        equipment_ids=[],
        reagent_ids=[],
        reason=reason,
        resources=False,
    )


def _count_evidence(evidence, plate_set):
    """The evidence of a replicate calculated from plates: the reader's qualification with the
    incubator and lots relied on when the plates went in."""
    started = plate_set.eligibility
    return {
        **evidence,
        "equipment": list(started.get("equipment", [])),
        "reagents": list(started.get("reagents", [])),
        "plates_started": {
            "user": started.get("user"),
            "qualification": started.get("qualification"),
        },
    }


def _end(
    plate_set,
    *,
    actor,
    now,
    outcome,
    evidence,
    counts=(),
    temperature=None,
    note="",
    raw_reference="",
):
    plate_set.outcome = outcome
    plate_set.counts = list(counts)
    plate_set.temperature_out = temperature
    plate_set.ended_by = actor
    plate_set.ended_at = now
    plate_set.note = note
    plate_set.raw_reference = raw_reference
    plate_set.end_evidence = evidence
    plate_set.full_clean()
    plate_set.save()


def read_plates(
    *,
    actor,
    plate_set,
    counts,
    temperature,
    raw_reference,
    not_countable=False,
    reason="",
):
    """Read the plates: each plate's colonies (a whole number, or TNTC when too crowded to
    count) by dilution, and the incubator's temperature.

    When the colonies give a count, the replicate is calculated and recorded; ``not_countable``
    must then be false. When they give none, nothing is recorded unless ``not_countable`` is set,
    which keeps the plates as not countable with their colonies, the original record and the
    reason. Either way the reader's qualification is checked at the bench."""
    require_role(actor, ANALYST)
    if not (raw_reference or "").strip():
        raise ValidationError("Record where the original observation is kept.")
    temperature = _temperature(temperature, "The incubator's temperature")
    if not_countable:
        _require_reason(reason)

    def work(desk, attempt):
        test, subjects = _locked(plate_set.test)
        locked = PlateSet.objects.select_for_update().get(pk=plate_set.pk, test=test)
        now = timezone.now()
        _raise(read_refusal(locked, test, now))
        spec = test.spec
        procedure = spec.plate_count
        vessels, title = _vessels(procedure)
        _plates(lambda: procedure.check_temperature(temperature, f"when the {vessels} were read"))
        read = _plates(lambda: plate_counts.read(plate_counts.from_data(locked.dilutions), counts))
        colonies = plate_counts.readings(read)
        try:
            count = plate_counts.calculate(procedure, read)
        except plate_counts.NotCountable as exc:
            if not not_countable:
                what = "positive tubes" if procedure.mpn else "colonies"
                raise ValidationError(
                    {
                        "not_countable": f"{exc} Check the {what}. If they are right, keep "
                        f"the {vessels} as not countable, giving the reason."
                    }
                ) from exc
            count = None
        except plate_counts.PlateCountError as exc:
            raise ValidationError(str(exc)) from exc
        if count is not None and not_countable:
            raise ValidationError(
                {
                    "not_countable": f"These {vessels} give a count; they are not kept as not "
                    "countable."
                }
            )
        fields = _count_fields(spec, count, read) if count is not None else None
        evidence = _qualification(
            desk,
            attempt,
            actor=actor,
            spec=spec,
            test=test,
            reason=reason or f"{title} of replicate {locked.replicate} of {test.label} read",
        )
        _end(
            locked,
            actor=actor,
            now=now,
            outcome=PlateSet.Outcome.READ if count is not None else PlateSet.Outcome.NOT_COUNTABLE,
            evidence=evidence,
            counts=colonies,
            temperature=temperature,
            note=reason if count is None else "",
            raw_reference=raw_reference,
        )
        _touch(test)
        _bump(*subjects)
        ended = {
            "plate_set": locked.pk,
            "replicate": locked.replicate,
            "counts": colonies,
            "temperature_out": plate_counts.plain(temperature),
            "raw_reference": raw_reference,
            "eligibility": evidence,
        }
        if count is None:
            record_event(
                actor=actor, action="plates.not_countable", obj=test, after=ended, reason=reason
            )
            return locked
        eligibility = _count_evidence(evidence, locked)
        observation = Observation(
            test=test,
            replicate=locked.replicate,
            unit=spec.unit,
            raw_reference=raw_reference,
            reason=reason,
            eligibility=eligibility,
            plate_set=locked,
            recorded_by=actor,
            **fields,
        )
        observation.full_clean()
        observation.save()
        record_event(
            actor=actor,
            action="plates.read",
            obj=test,
            after={
                **ended,
                "observation": observation.pk,
                "value": observation.value_text,
                "unit": spec.unit,
                "calculation": observation.calculation,
                "eligibility": eligibility,
            },
            reason=reason or f"{title} read.",
        )
        return observation

    return _with_bench(actor, work)


def set_aside(*, actor, plate_set, reason):
    """Set plates aside unread, with the reason: dropped or contaminated plates, an incubator
    failure, a reading window missed. That replicate then gives no result. The analyst's
    qualification is checked at the bench, which locks the account first."""
    require_role(actor, ANALYST)
    _require_reason(reason)

    def work(desk, attempt):
        test, subjects = _locked(plate_set.test)
        locked = PlateSet.objects.select_for_update().get(pk=plate_set.pk, test=test)
        _raise(set_aside_refusal(locked, test))
        evidence = _qualification(
            desk, attempt, actor=actor, spec=test.spec, test=test, reason=reason
        )
        _end(
            locked,
            actor=actor,
            now=timezone.now(),
            outcome=PlateSet.Outcome.SET_ASIDE,
            evidence=evidence,
            note=reason,
        )
        _touch(test)
        _bump(*subjects)
        record_event(
            actor=actor,
            action="plates.set_aside",
            obj=test,
            after={
                "plate_set": locked.pk,
                "replicate": locked.replicate,
                "readable": locked.ended_at >= window(locked, test.spec.plate_count)[0],
                "eligibility": evidence,
            },
            reason=reason,
        )
        return locked

    return _with_bench(actor, work)


def correct_counts(*, actor, observation, counts, raw_reference, reason):
    """Correct the colonies of a replicate counted on plates: a linked correction calculated
    from the corrected colonies. The plates, as first read, and the original replicate stay."""
    require_role(actor, ANALYST)
    _require_reason(reason)
    if not (raw_reference or "").strip():
        raise ValidationError("Record where the original observation is kept.")

    def work(desk, attempt):
        test, subjects = _locked(observation.test)
        original = Observation.objects.select_related("plate_set").get(pk=observation.pk)
        _raise(correction_refusal(original, test))
        spec = test.spec
        plate_set = original.plate_set
        read = _plates(
            lambda: plate_counts.read(plate_counts.from_data(plate_set.dilutions), counts)
        )
        try:
            count = plate_counts.calculate(spec.plate_count, read)
        except plate_counts.PlateCountError as exc:
            raise ValidationError(
                f"{exc} A replicate that was counted keeps a count; if the "
                f"{spec.plate_count.vessels} cannot be counted, quality records that the test "
                "cannot be completed."
            ) from exc
        fields = _count_fields(spec, count, read)
        eligibility = _count_evidence(
            _qualification(desk, attempt, actor=actor, spec=spec, test=test, reason=reason),
            plate_set,
        )
        correction = Observation(
            test=test,
            replicate=original.replicate,
            unit=original.unit,
            raw_reference=raw_reference,
            supersedes=original,
            reason=reason,
            eligibility=eligibility,
            plate_set=plate_set,
            recorded_by=actor,
            **fields,
        )
        correction.full_clean()
        correction.save()
        # A count an isolate was picked from keeps a replicate that shows colonies.
        _raise(lot_isolates.correction_refusal(test))
        _touch(test)
        _bump(*subjects)
        record_event(
            actor=actor,
            action="observation.corrected",
            obj=test,
            before={
                "observation": original.pk,
                "value": original.value_text,
                "inputs": original.inputs,
                "raw_reference": original.raw_reference,
            },
            after={
                "observation": correction.pk,
                "value": correction.value_text,
                "inputs": correction.inputs,
                "calculation": correction.calculation,
                "raw_reference": raw_reference,
                "eligibility": eligibility,
            },
            reason=reason,
        )
        return correction

    return _with_bench(actor, work)


def recheck(test, observations, refusal):
    """Calculate every count of the test again from its plates with the frozen plate count;
    a test counted on plates holds no replicate made otherwise at this bench. ``observations``
    are those made at this bench (not reported by a contract laboratory)."""
    spec = test.spec
    for observation in observations:
        if spec.plate_count is None:
            if observation.is_plate_count:
                raise ValidationError(refusal)
            continue
        try:
            if not observation.is_plate_count or observation.plate_set.test_id != test.pk:
                raise ValidationError("Not counted on plates.")
            read = plate_counts.from_data(observation.inputs)
            count = plate_counts.calculate(spec.plate_count, read)
            expected = _count_fields(spec, count, read)
        except (ValidationError, plate_counts.PlateCountError, KeyError, TypeError) as exc:
            raise ValidationError(refusal) from exc
        if (
            expected["value"] != observation.value
            or expected["value_text"] != observation.value_text
            or expected["qualifier"] != observation.qualifier
            or expected["calculation"] != observation.calculation
        ):
            raise ValidationError(refusal)


# Pages ------------------------------------------------------------------------------------


def count_field(label):
    return forms.CharField(
        label=label,
        max_length=8,
        help_text=f"Colonies counted, or {plate_counts.TOO_MANY} when too crowded to count.",
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "off"}),
    )


def temperature_field(label):
    return forms.DecimalField(
        label=label,
        max_digits=5,
        decimal_places=1,
        help_text="As the incubator shows it, in °C.",
    )


class PlatesForm(forms.Form):
    """Plates (or the tubes of a most probable number) going into the incubator: the dilutions
    (rows left blank are not plated), the incubator and its temperature, and the other equipment
    and lots used."""

    ROWS = plate_counts.MAX_DILUTIONS
    bench_field = BenchForm.bench_field

    temperature = temperature_field("Incubator temperature")
    reason = forms.CharField(
        label="Note",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Optional, for example the preparation of the first dilution.",
    )

    def __init__(self, *args, procedure, choices, method, expected_revision=None, **kwargs):
        super().__init__(*args, **kwargs)
        if expected_revision is not None:
            self.fields["expected_revision"] = forms.IntegerField(
                widget=forms.HiddenInput, initial=expected_revision
            )
        self.procedure = procedure
        equipment = list(choices.get("equipment", []))
        self.fields["incubator_id"] = forms.TypedChoiceField(
            label="Incubator",
            choices=[("", "Select the incubator")] + [(str(pk), text) for pk, text in equipment],
            coerce=int,
            help_text=f"Incubation at {procedure.temperature_text}.",
        )
        extra = bench_fields(choices, method)
        if "equipment_ids" in extra:
            extra["equipment_ids"].label = "Other equipment used"
            extra["equipment_ids"].required = False
            extra[
                "equipment_ids"
            ].help_text = "The incubator is recorded already; select any other instrument used."
        self.fields.update(extra)
        vessels, title = _vessels(procedure)
        for row in range(1, self.ROWS + 1):
            first = row == 1
            self.fields[f"factor_{row}"] = forms.DecimalField(
                label="Dilution factor",
                required=first,
                min_value=1,
                max_digits=19,
                decimal_places=6,
                help_text="10 for 1 in 10; 1 for the product itself." if first else "",
            )
            self.fields[f"volume_{row}"] = forms.DecimalField(
                label="Volume in each tube (mL)" if procedure.mpn else "Volume on each plate (mL)",
                required=first,
                min_value=Decimal("0.0001"),
                max_digits=8,
                decimal_places=4,
            )
            self.fields[f"plates_{row}"] = forms.IntegerField(
                label=title,
                required=first,
                min_value=procedure.plates,
                max_value=plate_counts.MAX_PLATES,
                help_text=f"At least {procedure.plates}." if first else "",
            )
        if not self.is_bound:
            rows = 3 if procedure.mpn else 2  # a most probable number reads three dilutions
            for row in range(1, rows + 1):
                self.initial.update(
                    {
                        f"factor_{row}": 10**row,
                        f"volume_{row}": 1,
                        f"plates_{row}": procedure.plates,
                    }
                )

    def grouped(self):
        bench = [self[name] for name in ("equipment_ids", "reagent_ids") if name in self.fields]
        groups = [
            (
                f"Incubation: {self.procedure.medium}",
                [self["incubator_id"], self["temperature"], *bench],
            )
        ]
        for row in range(1, self.ROWS + 1):
            label = "Dilution 1 (least diluted)" if row == 1 else f"Dilution {row} (optional)"
            groups.append(
                (label, [self[f"factor_{row}"], self[f"volume_{row}"], self[f"plates_{row}"]])
            )
        groups.append(("Note", [self["reason"]]))
        return groups

    def clean(self):
        data = super().clean()
        dilutions = []
        for row in range(1, self.ROWS + 1):
            values = [data.get(f"{key}_{row}") for key in ("factor", "volume", "plates")]
            if all(v is None for v in values):
                continue
            if any(v is None for v in values):
                self.add_error(
                    f"factor_{row}"
                    if values[0] is None
                    else f"plates_{row}"
                    if values[2] is None
                    else f"volume_{row}",
                    f"Give the factor, the volume and the {self.procedure.vessels} of this "
                    "dilution, or none.",
                )
                continue
            dilutions.append(
                {
                    "factor": str(values[0]),
                    "volume": str(values[1]),
                    self.procedure.vessels: values[2],
                }
            )
        data["dilutions"] = dilutions
        return data

    def service_kwargs(self):
        data = self.cleaned_data
        return {
            "expected_revision": data.get("expected_revision"),
            "dilutions": data["dilutions"],
            "incubator_id": data["incubator_id"],
            "temperature": data["temperature"],
            "equipment_ids": data.get("equipment_ids", []),
            "reagent_ids": data.get("reagent_ids", []),
            "reason": data.get("reason", ""),
        }


class CountsForm(forms.Form):
    """Colonies of each plate, by dilution as plated; or, for tubes, the positive tubes of each
    dilution."""

    raw_reference = _raw_reference()

    def __init__(self, *args, dilutions, **kwargs):
        super().__init__(*args, **kwargs)
        self.dilutions = dilutions
        self.tubes = bool(dilutions) and dilutions[0].tubes
        self.vessels = "tubes" if self.tubes else "plates"
        self.fields["raw_reference"].help_text = (
            "Worksheet or tube photographs holding the original reading."
            if self.tubes
            else "Worksheet or plate photographs holding the original count."
        )
        for index, dilution in enumerate(dilutions, start=1):
            if self.tubes:
                self.fields[f"positive_{index}"] = forms.IntegerField(
                    label="Positive tubes",
                    min_value=0,
                    max_value=dilution.plates,
                    help_text=f"0 to {dilution.plates}: the tubes showing what the method "
                    "looks for.",
                )
                continue
            for plate in range(1, dilution.plates + 1):
                self.fields[f"count_{index}_{plate}"] = count_field(f"Plate {plate}")

    def dilution_groups(self):
        if self.tubes:
            return [
                (
                    f"Dilution {d.label} · {plate_counts.plain(d.volume)} mL in each of "
                    f"{d.plates} tubes",
                    [self[f"positive_{index}"]],
                )
                for index, d in enumerate(self.dilutions, start=1)
            ]
        return [
            (
                f"Dilution {d.label} · {plate_counts.plain(d.volume)} mL on each plate",
                [self[f"count_{index}_{plate}"] for plate in range(1, d.plates + 1)],
            )
            for index, d in enumerate(self.dilutions, start=1)
        ]

    def counts(self):
        if self.tubes:
            return [
                self.cleaned_data.get(f"positive_{index}")
                for index in range(1, len(self.dilutions) + 1)
            ]
        return [
            [
                self.cleaned_data.get(f"count_{index}_{plate}", "")
                for plate in range(1, d.plates + 1)
            ]
            for index, d in enumerate(self.dilutions, start=1)
        ]


class ReadPlatesForm(CountsForm):
    temperature = temperature_field("Incubator temperature")
    not_countable = forms.BooleanField(
        label="Keep the plates as not countable",
        required=False,
        help_text="Only when the colonies give no count. The replicate then gives no result.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.tubes:
            self.fields["not_countable"].label = "Keep the tubes as not countable"
            self.fields["not_countable"].help_text = (
                "Only when every tube is positive, which gives no count. The replicate then "
                "gives no result."
            )
            self.fields["reason"].help_text = "Required when the tubes are kept as not countable."

    reason = forms.CharField(
        label="Reason or note",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required when the plates are kept as not countable.",
    )

    def grouped(self):
        return [
            *self.dilution_groups(),
            ("Reading", [self["temperature"], self["raw_reference"]]),
            ("When no count can be calculated", [self["not_countable"], self["reason"]]),
        ]

    def clean(self):
        data = super().clean()
        if data.get("not_countable") and not (data.get("reason") or "").strip():
            self.add_error(
                "reason", f"Give the reason the {self.vessels} are kept as not countable."
            )
        return data


class CorrectCountsForm(CountsForm):
    reason = _reason("Reason for correction", "The original count stays visible in the record.")

    def grouped(self):
        return [*self.dilution_groups(), ("Correction", [self["raw_reference"], self["reason"]])]


class SetAsideForm(forms.Form):
    reason = _reason(
        "Reason",
        "For example plates dropped or contaminated, an incubator failure, the reading window "
        "missed.",
    )

    def __init__(self, *args, vessels="plates", **kwargs):
        super().__init__(*args, **kwargs)
        if vessels != "plates":
            self.fields["reason"].help_text = (
                f"For example {vessels} dropped or contaminated, an incubator failure, the "
                "reading window missed."
            )


def plate_summary(plate_set, procedure):
    """Facts of a plate set for the action pages."""
    opens, closes = window(plate_set, procedure)
    return [
        (plate_set.test.reading_label.capitalize(), plate_set.replicate),
        ("Medium", procedure.medium),
        (
            "Dilutions inoculated" if procedure.mpn else "Dilutions plated",
            dilutions_text(plate_set.dilutions),
        ),
        (
            "Incubator",
            f"{plate_set.incubator_label} at {plate_counts.plain(plate_set.temperature_in)} °C "
            f"as the {procedure.vessels} went in, {_when(plate_set.started_at)}",
        ),
        ("Read between", f"{_when(opens)} and {_when(closes)}"),
    ]


def dilutions_text(rows):
    """ "1 in 10, 1 mL × 2 plates; 1 in 100, 1 mL × 2 plates"; for tubes "1 in 10, 1 mL × 3
    tubes: 2 positive"."""
    parts = []
    for d in plate_counts.from_data(rows):
        if d.tubes:
            text = f"{d.label}, {plate_counts.plain(d.volume)} mL × {d.plates} tubes"
            if d.counts:
                text += f": {d.positive} positive"
            parts.append(text)
            continue
        text = f"{d.label}, {plate_counts.plain(d.volume)} mL × {d.plates} plate"
        text += "s" if d.plates != 1 else ""
        if d.counts:
            text += ": " + ", ".join(
                plate_counts.TOO_MANY if c is None else str(c) for c in d.counts
            )
        parts.append(text)
    return "; ".join(parts)


def procedure_text(procedure):
    vessel = procedure.vessels[:-1]
    return (
        f"{procedure.medium}; at least {procedure.plates} {vessel}"
        f"{'s' if procedure.plates != 1 else ''} at each dilution; {procedure.counted_text} "
        f"({procedure.rule_text.lower()}); incubated at {procedure.temperature_text}, read "
        f"{procedure.hours_text} after the {procedure.vessels} go in"
    )


def procedure_label(procedure):
    """What a method's plate count is called on the action pages."""
    return "Most probable number" if procedure.mpn else "Plate count"


def _views():
    """The test page helpers, imported late: views imports this module."""
    from . import views

    return views


def _bench_choices(method):
    return _views().bench_choices(method)


@login_required
@require_http_methods(["GET", "POST"])
def plates_new(request, pk):
    require_role(request.user, ANALYST)
    views = _views()
    test = views.get_test(pk)
    back = reverse("analytical:test_detail", args=[test.pk])
    if refusal := start_refusal(test):
        return views.unavailable(request, refusal, back)
    choices, hold = _bench_choices(test.spec.method)
    if hold:
        return views.unavailable(request, hold, back)
    procedure = test.spec.plate_count
    vessels, title = _vessels(procedure)
    form = PlatesForm(
        request.POST or None,
        procedure=procedure,
        choices=choices,
        method=test.spec.method,
        expected_revision=test.revision if test.spec.unit_plan else None,
    )
    if request.method == "POST" and form.is_valid():
        plate_set = views.perform(
            form,
            lambda: start_plates(actor=request.user, test=test, **form.service_kwargs()),
        )
        if plate_set:
            opens, closes = window(plate_set, procedure)
            messages.success(
                request,
                f"{title} of {test.reading_label} {plate_set.replicate} recorded. "
                f"Read them between {_when(opens)} and {_when(closes)}.",
            )
            return redirect(back)
    replicate = test.plate_sets.count() + 1
    return views.action_page(
        request,
        form,
        title=f"{title} of {test.reading_label} {replicate} into the incubator · {test.label}",
        submit=f"Record {vessels} in the incubator",
        crumbs=views.test_crumbs(test, f"{title} into the incubator"),
        cancel_url=back,
        summary=[
            *views.test_summary(test),
            (procedure_label(procedure), procedure_text(procedure)),
        ],
    )


def _plate_set(pk):
    return get_object_or_404(PlateSet.objects.select_related("test", "started_by"), pk=pk)


@login_required
@require_http_methods(["GET", "POST"])
def plates_read(request, pk):
    require_role(request.user, ANALYST)
    views = _views()
    plate_set = _plate_set(pk)
    test = views.get_test(plate_set.test_id)
    back = reverse("analytical:test_detail", args=[test.pk])
    if refusal := read_refusal(plate_set, test):
        return views.unavailable(request, refusal, back)
    procedure = test.spec.plate_count
    vessels, title = _vessels(procedure)
    form = ReadPlatesForm(
        request.POST or None, dilutions=plate_counts.from_data(plate_set.dilutions)
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        result = views.perform(
            form,
            lambda: read_plates(
                actor=request.user,
                plate_set=plate_set,
                counts=form.counts(),
                temperature=data["temperature"],
                raw_reference=data["raw_reference"],
                not_countable=data["not_countable"],
                reason=data["reason"],
            ),
        )
        if isinstance(result, Observation):
            messages.success(
                request,
                f"{title} read: {test.reading_label} {result.replicate} is "
                f"{result.value_text} {result.unit}.",
            )
            if (result.calculation or {}).get("category") == 3:
                messages.warning(
                    request,
                    f"The positive tubes of {test.reading_label} {result.replicate} are an outcome "
                    "expected extremely rarely at its MPN (rarity category 3). Check the "
                    "dilutions and the reading. The reviewer sees the rarity with the count.",
                )
            return redirect(back)
        if isinstance(result, PlateSet):
            messages.warning(
                request,
                f"{title} of {test.reading_label} {result.replicate} kept as not countable. "
                f"That {test.reading_label} gives no result. Quality records that the test "
                "cannot be completed.",
            )
            return redirect(back)
    return views.action_page(
        request,
        form,
        title=f"Read the {vessels} of {test.reading_label} {plate_set.replicate} · {test.label}",
        submit="Record the reading",
        crumbs=views.test_crumbs(test, f"Read {vessels}"),
        cancel_url=back,
        summary=[
            *views.test_summary(test),
            *plate_summary(plate_set, procedure),
            ("How it is counted", f"{procedure.method_text} In {test.spec.unit}."),
        ],
    )


@login_required
@require_http_methods(["GET", "POST"])
def plates_set_aside(request, pk):
    require_role(request.user, ANALYST)
    views = _views()
    plate_set = _plate_set(pk)
    test = views.get_test(plate_set.test_id)
    back = reverse("analytical:test_detail", args=[test.pk])
    if refusal := set_aside_refusal(plate_set, test):
        return views.unavailable(request, refusal, back)
    vessels, title = _vessels(test.spec.plate_count)
    form = SetAsideForm(request.POST or None, vessels=vessels)
    if request.method == "POST" and form.is_valid():
        if views.perform(
            form,
            lambda: set_aside(
                actor=request.user, plate_set=plate_set, reason=form.cleaned_data["reason"]
            ),
        ):
            messages.success(
                request,
                f"{title} of {test.reading_label} {plate_set.replicate} set aside. "
                f"That {test.reading_label} gives no result. Quality records that the test "
                "cannot be completed.",
            )
            return redirect(back)
    return views.action_page(
        request,
        form,
        title=(
            f"Set aside the {vessels} of {test.reading_label} {plate_set.replicate} · {test.label}"
        ),
        submit=f"Set the {vessels} aside",
        crumbs=views.test_crumbs(test, f"Set {vessels} aside"),
        cancel_url=back,
        summary=[*views.test_summary(test), *plate_summary(plate_set, test.spec.plate_count)],
    )


@login_required
@require_http_methods(["GET", "POST"])
def plates_correct(request, pk):
    require_role(request.user, ANALYST)
    views = _views()
    observation = get_object_or_404(Observation.objects.select_related("test", "plate_set"), pk=pk)
    test = views.get_test(observation.test_id)
    back = reverse("analytical:test_detail", args=[test.pk])
    if refusal := correction_refusal(observation, test):
        return views.unavailable(request, refusal, back)
    read = plate_counts.from_data(observation.inputs)
    tubes = bool(read) and read[0].tubes
    if tubes:
        initial = {f"positive_{index}": d.positive for index, d in enumerate(read, start=1)}
    else:
        initial = {
            f"count_{index}_{plate}": plate_counts.TOO_MANY if c is None else c
            for index, d in enumerate(read, start=1)
            for plate, c in enumerate(d.counts, start=1)
        }
    initial["raw_reference"] = observation.raw_reference
    what = "positive tubes" if tubes else "colonies"
    form = CorrectCountsForm(request.POST or None, dilutions=read, initial=initial)
    if request.method == "POST" and form.is_valid():
        if views.perform(
            form,
            lambda: correct_counts(
                actor=request.user,
                observation=observation,
                counts=form.counts(),
                raw_reference=form.cleaned_data["raw_reference"],
                reason=form.cleaned_data["reason"],
            ),
        ):
            messages.success(request, "Correction recorded; the original count is preserved.")
            return redirect(back)
    return views.action_page(
        request,
        form,
        title=f"Correct the {what} of {test.reading_label} {observation.replicate} · {test.label}",
        submit="Correct the count",
        crumbs=views.test_crumbs(test, f"Correct {what}"),
        cancel_url=back,
        summary=[
            *views.test_summary(test),
            ("Count being corrected", f"{observation.value_text} {observation.unit}"),
            (f"{what.capitalize()} being corrected", dilutions_text(observation.inputs)),
            ("Original record", observation.raw_reference),
        ],
    )


def plate_rows(test, observations):
    """The plate sets of a test for its page, each with its reading window, its state label and
    tone, the current replicate calculated from it and the actions offered."""
    spec = test.spec
    procedure = spec.plate_count
    current = {o.plate_set_id: o for o in observations if o.is_current and o.plate_set_id}
    rows = []
    now = timezone.now()
    for plate_set in test.plate_sets.select_related("started_by", "ended_by"):
        opens, closes = window(plate_set, procedure)
        if plate_set.outcome == PlateSet.Outcome.READ:
            state = ("Read", "success")
        elif plate_set.outcome == PlateSet.Outcome.NOT_COUNTABLE:
            state = ("Not countable", "danger")
        elif plate_set.outcome == PlateSet.Outcome.SET_ASIDE:
            state = ("Set aside", "neutral")
        elif now < opens:
            state = ("Incubating", "progress")
        elif now <= closes:
            state = ("Ready to read", "warning")
        else:
            state = ("Reading window closed", "danger")
        rows.append(
            {
                "plate_set": plate_set,
                "state": state,
                "opens": opens,
                "closes": closes,
                "dilutions": dilutions_text(plate_set.counted_dilutions),
                "observation": current.get(plate_set.pk),
                "can_read": plate_set.is_open and opens <= now <= closes,
            }
        )
    return rows


def calculation_text(observation, unit):
    """How a replicate counted on plates was calculated, for its row."""
    try:
        read = plate_counts.from_data(observation.inputs)
        record = observation.calculation
        procedure = plate_counts.parse(record["plate_count"])
        if procedure.mpn:
            # Calculated again from the positive tubes with the frozen rule: the record keeps
            # the outcome, its limits and rarity, which the explanation states.
            count = plate_counts.calculate(procedure, read)
            if any(record.get(key) != value for key, value in count.record().items()):
                raise ValueError("The calculation differs from the record.")
            return count.explanation(unit)
        if procedure.weighted:
            # The weighted mean is calculated again from the colonies with the rule frozen on
            # the replicate: its record lists the plates used, which the explanation names.
            count = plate_counts.calculate(procedure, read)
            if count.record()["plates"] != record.get("plates"):
                raise ValueError("The plates used differ from the record.")
        else:
            used = next(d for d in read if plate_counts.plain(d.factor) == record.get("dilution"))
            numerator, _, denominator = str(record.get("mean", "0/1")).partition("/")
            count = plate_counts.Count(
                observation.value.to_integral_value(),
                bool(record.get("less_than")),
                used,
                Fraction(int(numerator), int(denominator or 1)),
            )
        text = count.explanation(unit)
        # The rule keeps the count of the plates it selects; when the plates of a dilution too
        # crowded to count show more, the reviewer is told so beside it.
        bound = plate_counts.lower_bound(procedure, read)
        if bound is not None and bound > Fraction(observation.value):
            text += (
                f" Plates of another dilution, too crowded to count, show at least "
                f"{math.floor(bound)} {unit}, more than this count: check the dilutions."
            )
        return text
    except StopIteration, ValueError, TypeError, KeyError:
        return json.dumps(observation.calculation)
