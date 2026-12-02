"""Environmental and utility monitoring: the points where rooms, surfaces, personnel, water and
other utilities are sampled, the alert levels and action limits each point is judged by, the
samples taken there with their readings, and the investigation of excursions.

A point's limits are versions that quality drafts and another quality person approves with a
signature; a sample is judged by the version in force when it was taken, frozen on the sample. A
reading beyond an alert level or an action limit is an excursion, recorded with the reading and
never worked out again. An analyst logs a sample and records its readings, a reviewer who did
none of it signs the review, and quality investigates excursions in an investigation that
another quality person, independent of its findings and of the data, concludes with a
signature. The database refuses deleting any of these rows, changing an approved version, a
reading, a reviewed sample or a concluded investigation (migration 0002).

A point's limits version can also hold trend rules: a reading that completes the pattern of one
(excursions in a row, excursions within a number of days, a drift toward the limit) raises a
trend alert, worked out from the record whenever it is read (``monitoring.trends``) and kept
only once an investigation covers it (migration 0006).

A point's schedules make one sample due in each period (every so many days, weeks or months);
a period with no sample in it is missed, and someone records why. Routes list points in the
order they are sampled. Schedules, missed samples and routes are never deleted, a schedule
changes only when it ends and a missed sample never changes (migration 0004).

An isolate is a microorganism picked from a sample's plate whose count shows growth, to be
identified; each identification of it is reviewed with a signature by a reviewer who recorded
neither, and a later one replaces it with a reason, the earlier one kept. An investigation is
concluded only once the isolates of the samples it covers have a reviewed identification.
Isolates and identifications are never deleted, and an identification changes only by its review
(migration 0008).
"""

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

DECIMAL = {"max_digits": 20, "decimal_places": 8}

# The units of monitoring results. Adding one is a code change reviewed with its consumers (as
# catalog.units): a free-text unit would let two spellings of one unit defeat comparison.
UNITS = [
    ("CFU/m³", "CFU/m³ (air sampled)"),
    ("CFU/4 h", "CFU/4 h (settle plate)"),
    ("CFU/plate", "CFU/plate"),
    ("CFU/glove", "CFU/glove"),
    ("CFU/swab", "CFU/swab"),
    ("CFU/mL", "CFU/mL"),
    ("CFU/100 mL", "CFU/100 mL"),
    ("EU/mL", "EU/mL"),
    ("particles/m³", "particles/m³"),
    ("µS/cm", "µS/cm"),
    ("ppb", "ppb"),
    ("mg/L", "mg/L"),
    ("mg/m³", "mg/m³"),
    ("°C", "°C"),
    ("%", "% (percent)"),
    ("count", "count"),
]

CODE = RegexValidator(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    "Use letters, digits, dots, hyphens and underscores, starting with a letter or digit.",
)


class Point(models.Model):
    """Where a room, surface, person, water or other utility is sampled. Never changed or
    deleted, apart from its retirement, which ends new samples there."""

    class Kind(models.TextChoices):
        AIR_ACTIVE = "air_active", "Air, active sampling"
        AIR_SETTLE = "air_settle", "Air, settle plate"
        SURFACE = "surface", "Surface"
        PERSONNEL = "personnel", "Personnel"
        PARTICLES = "particles", "Airborne particles"
        WATER = "water", "Water"
        GAS = "gas", "Compressed gas"
        STEAM = "steam", "Clean steam"
        OTHER = "other", "Other"

    code = models.CharField(
        max_length=40,
        validators=[CODE],
        help_text="The point's code, as on the laboratory's sampling plan and labels.",
    )
    name = models.CharField(max_length=160, help_text="What is sampled there, in a few words.")
    area = models.CharField(
        max_length=120,
        help_text="The room or area, or the water loop or gas system, the point belongs to.",
    )
    kind = models.CharField(max_length=16, choices=Kind.choices)
    description = models.TextField(
        blank=True,
        help_text="Where exactly the point is and how it is sampled, for whoever samples it.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    retired_at = models.DateTimeField("Retired", null=True, blank=True)
    retired_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    retire_reason = models.TextField("Why it was retired", blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "monitoring point"
        ordering = ["code"]
        constraints = [
            # Codes are told apart without regard to case, as people read them.
            models.UniqueConstraint(Lower("code"), name="monitoring_point_code_unique"),
            models.CheckConstraint(
                condition=~Q(code="") & ~Q(name__regex=r"^\s*$") & ~Q(area__regex=r"^\s*$"),
                name="monitoring_point_stated",
            ),
            models.CheckConstraint(
                condition=Q(retired_at__isnull=True, retired_by__isnull=True, retire_reason="")
                | Q(retired_at__isnull=False, retired_by__isnull=False)
                & ~Q(retire_reason__regex=r"^\s*$"),
                name="monitoring_point_retired",
            ),
        ]

    def __str__(self):
        return f"{self.code} · {self.name}"

    @property
    def identifier(self):
        return self.code


class Direction(models.TextChoices):
    MAX = "max", "Not more than"
    MIN = "min", "Not less than"


class Occupancy(models.TextChoices):
    """When a sample was taken; a limit line applies to any sample or to one of these."""

    AT_REST = "at_rest", "At rest"
    IN_OPERATION = "in_operation", "In operation"
    NOT_APPLICABLE = "not_applicable", "Not applicable"


class TrendRule(models.TextChoices):
    """The trend rules a limits version can apply to the results of each parameter at its point
    (``monitoring.trends``)."""

    IN_A_ROW = "in_a_row", "Excursions in a row"
    FREQUENT = "frequent", "Excursions within a number of days"
    REPEATED_ACTION = "repeated_action", "Action-limit excursions within a number of days"
    DRIFT = "drift", "Results in a row each nearer the limit"


TREND_RULES = [rule.value for rule in TrendRule]
# The settings of each rule: (field, lowest, highest).
TREND_SETTINGS = {
    TrendRule.IN_A_ROW: (("row_count", 2, 10),),
    TrendRule.FREQUENT: (("frequent_count", 2, 20), ("frequent_days", 1, 366)),
    TrendRule.REPEATED_ACTION: (("action_count", 2, 10), ("action_days", 1, 366)),
    TrendRule.DRIFT: (("drift_count", 5, 10),),
}


def _trend_settings_stated():
    """Each rule chosen has its settings within their range; a rule not chosen has none."""
    condition = Q(trend_rules__contained_by=TREND_RULES)
    for rule, fields in TREND_SETTINGS.items():
        chosen = Q(trend_rules__contains=[rule.value])
        for name, low, high in fields:
            # Stated as not null: a comparison with null would let the check pass.
            chosen &= Q(**{f"{name}__isnull": False, f"{name}__gte": low, f"{name}__lte": high})
        not_chosen = ~Q(trend_rules__contains=[rule.value]) & Q(
            **{f"{name}__isnull": True for name, _, _ in fields}
        )
        condition &= chosen | not_chosen
    return condition


class Limits(models.Model):
    """One version of a point's alert levels and action limits, with the trend rules its
    results are judged by: a draft that quality changes, then approved by another quality
    person with a signature that freezes ``content``. Approving a later version ends this one
    (``superseded_at``); nothing else changes once approved."""

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"

    point = models.ForeignKey(Point, on_delete=models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField()
    state = models.CharField(max_length=12, choices=State.choices, default=State.DRAFT)
    classification = models.CharField(
        max_length=60,
        blank=True,
        help_text="The grade, class or zone of the point's area as the laboratory's procedure "
        "names it, for example Grade B, ISO 7 or Zone 2. Leave empty where none applies.",
    )
    rationale = models.TextField(
        "Basis of the limits",
        help_text="Where the levels and limits come from: the guideline or procedure, the "
        "qualification data or the history of results.",
    )
    trend_rules = models.JSONField(
        "Trend rules", default=list, blank=True, help_text="The codes of the trend rules applied."
    )
    row_count = models.PositiveSmallIntegerField(
        "Excursions in a row",
        null=True,
        blank=True,
        help_text="Samples in a row with an excursion of the parameter: 2 to 10.",
    )
    frequent_count = models.PositiveSmallIntegerField(
        "Excursions",
        null=True,
        blank=True,
        help_text="Excursions of the parameter, at either level, within the days below: 2 to 20.",
    )
    frequent_days = models.PositiveSmallIntegerField(
        "Within days",
        null=True,
        blank=True,
        help_text="The day of the latest sample and the days before it: 1 to 366.",
    )
    action_count = models.PositiveSmallIntegerField(
        "Action-limit excursions",
        null=True,
        blank=True,
        help_text="Excursions of the parameter beyond its action limit within the days below: "
        "2 to 10.",
    )
    action_days = models.PositiveSmallIntegerField(
        "Within days",
        null=True,
        blank=True,
        help_text="The day of the latest sample and the days before it: 1 to 366.",
    )
    drift_count = models.PositiveSmallIntegerField(
        "Results in a row",
        null=True,
        blank=True,
        help_text="Results in a row each nearer the limit than the one before: 5 to 10.",
    )
    drafted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    drafted_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    content = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    superseded_at = models.DateTimeField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "limits version"
        ordering = ["point", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["point", "version"], name="monitoring_limits_version"),
            models.CheckConstraint(
                condition=_trend_settings_stated(), name="monitoring_limits_trend_rules"
            ),
            models.UniqueConstraint(
                fields=["point"], condition=Q(state="draft"), name="monitoring_limits_one_draft"
            ),
            models.CheckConstraint(
                condition=Q(
                    state="draft",
                    approved_at__isnull=True,
                    content__isnull=True,
                    content_hash="",
                    superseded_at__isnull=True,
                )
                | Q(
                    ~Q(content_hash=""),
                    state="approved",
                    approved_at__isnull=False,
                    content__isnull=False,
                ),
                name="monitoring_limits_states",
            ),
            models.CheckConstraint(
                condition=Q(superseded_at__isnull=True) | Q(superseded_at__gte=F("approved_at")),
                name="monitoring_limits_superseded_after_approval",
            ),
            models.CheckConstraint(
                condition=~Q(rationale__regex=r"^\s*$"), name="monitoring_limits_rationale"
            ),
        ]

    def __str__(self):
        return self.identifier

    @property
    def identifier(self):
        return f"{self.point.code} v{self.version}"


class LimitLine(models.Model):
    """One parameter of a limits version: what is measured, in which unit, and its alert level
    and action limit. Added and removed only while the version is a draft."""

    class ResultType(models.TextChoices):
        COUNT = "count", "Count"
        NUMERIC = "numeric", "Numeric"

    limits = models.ForeignKey(Limits, on_delete=models.PROTECT, related_name="lines")
    code = models.SlugField(
        "Parameter code",
        max_length=60,
        help_text="Short code of the parameter, for example viable-air or toc.",
    )
    name = models.CharField("Parameter", max_length=160)
    unit = models.CharField(max_length=24, choices=UNITS)
    result_type = models.CharField(
        "Result type", max_length=8, choices=ResultType.choices, default=ResultType.COUNT
    )
    direction = models.CharField(max_length=4, choices=Direction.choices, default=Direction.MAX)
    alert = models.DecimalField(
        "Alert level",
        null=True,
        blank=True,
        help_text="An early warning: a result beyond it is an excursion to look into. Optional.",
        **DECIMAL,
    )
    action = models.DecimalField(
        "Action limit",
        help_text="A result beyond it is an excursion to investigate.",
        **DECIMAL,
    )
    occupancy = models.CharField(
        "Applies to samples",
        max_length=16,
        choices=[("any", "Taken at any time"), *Occupancy.choices[:2]],
        default="any",
        help_text="Where limits differ at rest and in operation, add the parameter once for each.",
    )

    class Meta:
        verbose_name = "limit line"
        ordering = ["code", "occupancy", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["limits", "code", "occupancy"], name="monitoring_line_unique"
            ),
            models.CheckConstraint(
                condition=Q(alert__isnull=True)
                | Q(direction="max", alert__lt=F("action"))
                | Q(direction="min", alert__gt=F("action")),
                name="monitoring_line_alert_before_action",
            ),
            models.CheckConstraint(
                condition=Q(result_type="numeric")
                | Q(result_type="count", action__gte=0) & (Q(alert__isnull=True) | Q(alert__gte=0)),
                name="monitoring_line_count_not_negative",
            ),
            models.CheckConstraint(
                condition=~Q(code="") & ~Q(name__regex=r"^\s*$"), name="monitoring_line_stated"
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.unit})"


class Sample(models.Model):
    """One sample taken at a point: logged when taken, its readings recorded once they are
    available (after incubation, for a plate), then reviewed with a signature that freezes it.
    It is judged by the point's limits version in force when it was taken. Never deleted."""

    class State(models.TextChoices):
        AWAITING_READINGS = "awaiting_readings", "Awaiting readings"
        AWAITING_REVIEW = "awaiting_review", "Awaiting review"
        REVIEWED = "reviewed", "Reviewed"

    point = models.ForeignKey(Point, on_delete=models.PROTECT, related_name="samples")
    limits = models.ForeignKey(
        Limits,
        on_delete=models.PROTECT,
        related_name="samples",
        verbose_name="limits version",
    )
    taken_at = models.DateTimeField("Taken")
    taken_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Taken by",
    )
    occupancy = models.CharField(
        max_length=16,
        choices=Occupancy.choices,
        default=Occupancy.NOT_APPLICABLE,
        help_text="Whether the area was at rest or in operation when the sample was taken; not "
        "applicable for water and other utilities.",
    )
    note = models.TextField(
        blank=True,
        help_text="Anything a reviewer needs: the media lot or instrument, the activity under "
        "way, the person sampled, or anything unusual.",
    )
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    logged_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=20, choices=State.choices, default=State.AWAITING_READINGS)
    readings_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Readings recorded by",
    )
    readings_at = models.DateTimeField("Readings recorded", null=True, blank=True)
    no_reading = models.TextField(
        "Why there is no reading",
        blank=True,
        help_text="When no reading could be made: the plate was lost, broken or overgrown, the "
        "instrument failed.",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    content = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "monitoring sample"
        ordering = ["-taken_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    state="awaiting_readings",
                    readings_by__isnull=True,
                    readings_at__isnull=True,
                    no_reading="",
                    reviewed_at__isnull=True,
                    content__isnull=True,
                    content_hash="",
                )
                | Q(
                    state="awaiting_review",
                    readings_by__isnull=False,
                    readings_at__isnull=False,
                    reviewed_at__isnull=True,
                    content__isnull=True,
                    content_hash="",
                )
                | Q(
                    ~Q(content_hash=""),
                    state="reviewed",
                    readings_by__isnull=False,
                    readings_at__isnull=False,
                    reviewed_at__isnull=False,
                    content__isnull=False,
                ),
                name="monitoring_sample_states",
            ),
        ]

    def __str__(self):
        return f"{self.identifier} · {self.point.code}"

    @property
    def identifier(self):
        return f"MS-{self.pk}"


class Level(models.TextChoices):
    """How a reading stands against the limits of its line."""

    WITHIN = "", "Within the limits"
    ALERT = "alert", "Beyond the alert level"
    ACTION = "action", "Beyond the action limit"


class Reading(models.Model):
    """One recorded value of a sample's parameter, with the excursion it is, worked out once
    when recorded. A correction is a new reading that replaces it, with a reason; the original
    stays. Never changed or deleted."""

    class Qualifier(models.TextChoices):
        EQUAL = "", "Equal to"
        LESS = "<", "Less than"
        MORE = ">", "More than"

    sample = models.ForeignKey(Sample, on_delete=models.PROTECT, related_name="readings")
    line = models.ForeignKey(LimitLine, on_delete=models.PROTECT, related_name="+")
    qualifier = models.CharField(max_length=1, choices=Qualifier.choices, blank=True)
    value = models.DecimalField(**DECIMAL)
    level = models.CharField(max_length=8, choices=Level.choices, blank=True)
    replaces = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="replaced_by",
        verbose_name="Corrects",
    )
    reason = models.TextField("Reason for the correction", blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "reading"
        ordering = ["line__code", "id"]
        constraints = [
            # One original reading of each parameter of a sample; corrections chain from it.
            models.UniqueConstraint(
                fields=["sample", "line"],
                condition=Q(replaces__isnull=True),
                name="monitoring_reading_one_original",
            ),
            models.CheckConstraint(
                condition=Q(replaces__isnull=True, reason="")
                | Q(replaces__isnull=False) & ~Q(reason__regex=r"^\s*$"),
                name="monitoring_reading_correction_reason",
            ),
        ]

    def __str__(self):
        return f"{self.qualifier}{self.value} {self.line.unit}"

    @property
    def is_excursion(self):
        return bool(self.level)


class Investigation(models.Model):
    """The investigation of excursions and trend alerts: what quality found and did about them,
    and the conclusion signed by a quality person who recorded none of the findings and none of
    the samples' data. Never deleted; once concluded it never changes."""

    class State(models.TextChoices):
        OPEN = "open", "Open"
        CONCLUDED = "concluded", "Concluded"

    class Outcome(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        NOT_CONFIRMED = "not_confirmed", "Not confirmed"

    state = models.CharField(max_length=12, choices=State.choices, default=State.OPEN)
    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    opened_at = models.DateTimeField(auto_now_add=True)
    laboratory_check = models.TextField(
        "Laboratory and sampling check",
        blank=True,
        help_text="Whether sampling, handling, incubation, media or the count explains the "
        "result: what was checked and what it showed.",
    )
    identification = models.TextField(
        "Microorganisms identified",
        blank=True,
        help_text="What the identification of the isolates shows, where the excursion is "
        "microbial. The isolates recorded on the samples are listed with the investigation.",
    )
    cause = models.TextField(
        "Cause",
        blank=True,
        help_text="The root cause found in the area, the utility, the people or the process, or "
        "that none was found.",
    )
    effect = models.TextField(
        "Products and lots affected",
        blank=True,
        help_text="Which products and lots were made or exposed from the last satisfactory "
        "result to now, and what was decided about them.",
    )
    actions = models.TextField(
        "Actions",
        blank=True,
        help_text="Corrective and preventive actions: cleaning, repairs, retraining, extra "
        "sampling, by whom and when.",
    )
    quality_reference = models.CharField(
        "Quality-system reference",
        max_length=200,
        blank=True,
        help_text="The deviation, investigation or CAPA record in the quality system.",
    )
    impact_assessment = models.ForeignKey(
        "impact.Assessment",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Impact assessment",
    )
    outcome = models.CharField(max_length=16, choices=Outcome.choices, blank=True)
    conclusion = models.TextField(blank=True)
    concluded_at = models.DateTimeField(null=True, blank=True)
    content = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "excursion investigation"
        ordering = ["-opened_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    state="open",
                    outcome="",
                    conclusion="",
                    concluded_at__isnull=True,
                    content__isnull=True,
                    content_hash="",
                )
                | Q(
                    ~Q(outcome=""),
                    ~Q(conclusion=""),
                    ~Q(content_hash=""),
                    state="concluded",
                    concluded_at__isnull=False,
                    content__isnull=False,
                ),
                name="monitoring_investigation_states",
            ),
        ]

    def __str__(self):
        return self.identifier

    @property
    def identifier(self):
        return f"EI-{self.pk}"


class Covered(models.Model):
    """One excursion an investigation covers: a reading beyond an alert level or action limit.
    Added only while the investigation is open; never changed or removed. A reading is covered
    by one investigation at most."""

    investigation = models.ForeignKey(
        Investigation, on_delete=models.PROTECT, related_name="covered"
    )
    reading = models.OneToOneField(Reading, on_delete=models.PROTECT, related_name="covered")
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "covered excursion"
        ordering = ["id"]

    def __str__(self):
        return f"{self.reading} in {self.investigation.identifier}"


class CoveredTrend(models.Model):
    """One trend alert an investigation covers: a reading that completed the pattern of a trend
    rule of its sample's limits version, with what each rule broken found, as it stood when the
    alert was added. Added only while the investigation is open; never changed or removed. A
    reading's trend alert is covered by one investigation at most."""

    investigation = models.ForeignKey(
        Investigation, on_delete=models.PROTECT, related_name="trend_alerts"
    )
    reading = models.OneToOneField(Reading, on_delete=models.PROTECT, related_name="covered_trend")
    # [{"rule": code, "text": what it found, "samples": [sample ids of the pattern, oldest first]}]
    findings = models.JSONField()
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "covered trend alert"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(findings=[]), name="monitoring_covered_trend_findings"
            ),
        ]

    def __str__(self):
        return f"Trend alert of {self.reading} in {self.investigation.identifier}"


WEEKDAYS = [
    ("1", "Monday"),
    ("2", "Tuesday"),
    ("3", "Wednesday"),
    ("4", "Thursday"),
    ("5", "Friday"),
    ("6", "Saturday"),
    ("7", "Sunday"),
]
EVERY_DAY = "1234567"


class Schedule(models.Model):
    """How often a point is sampled in one occupancy state: one sample due in each period, every
    so many days, weeks or months from its first day. Never changed or deleted, apart from its
    end; a new frequency is a new schedule."""

    class Unit(models.TextChoices):
        DAY = "day", "Days"
        WEEK = "week", "Weeks"
        MONTH = "month", "Months"

    point = models.ForeignKey(Point, on_delete=models.PROTECT, related_name="schedules")
    occupancy = models.CharField(
        max_length=16,
        choices=Occupancy.choices,
        help_text="The state of the area the samples are taken in: a sample logged in another "
        "state does not count for this schedule. Not applicable for water and other utilities.",
    )
    every = models.PositiveSmallIntegerField(
        "Every", help_text="How many days, weeks or months each period lasts."
    )
    unit = models.CharField(max_length=8, choices=Unit.choices)
    weekdays = models.CharField(
        "Days sampled",
        max_length=7,
        default=EVERY_DAY,
        help_text="For a schedule in days: the days of the week a period starts on. A period "
        "that would start on another day is not due.",
    )
    starts_on = models.DateField(
        "First day", help_text="The first day of the first period: today or a later day."
    )
    basis = models.TextField(
        "Basis of the frequency",
        help_text="Where the frequency comes from: the sampling plan, procedure or risk "
        "assessment, with its reference.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField("Ended", null=True, blank=True)
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    end_reason = models.TextField("Why it ended", blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "sampling schedule"
        ordering = ["point__code", "occupancy", "-starts_on", "-id"]
        constraints = [
            # One schedule in use for each point and occupancy, so that a sample counts once.
            models.UniqueConstraint(
                fields=["point", "occupancy"],
                condition=Q(ended_at__isnull=True),
                name="monitoring_schedule_one_in_use",
            ),
            models.CheckConstraint(
                condition=Q(every__gte=1, every__lte=366), name="monitoring_schedule_every"
            ),
            models.CheckConstraint(
                condition=Q(weekdays__regex=r"^1?2?3?4?5?6?7?$")
                & ~Q(weekdays="")
                & (Q(unit="day") | Q(weekdays=EVERY_DAY)),
                name="monitoring_schedule_weekdays",
            ),
            models.CheckConstraint(
                condition=~Q(basis__regex=r"^\s*$"), name="monitoring_schedule_basis"
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True, ended_by__isnull=True, end_reason="")
                | Q(ended_at__isnull=False, ended_by__isnull=False)
                & ~Q(end_reason__regex=r"^\s*$"),
                name="monitoring_schedule_ended",
            ),
        ]

    def __str__(self):
        return f"{self.identifier} · {self.point.code}"

    @property
    def identifier(self):
        return f"SCH-{self.pk}"


class Missed(models.Model):
    """Why the sample due in one period of a schedule was not taken, recorded once the period
    ended without one. Never changed or deleted."""

    schedule = models.ForeignKey(Schedule, on_delete=models.PROTECT, related_name="missed")
    period_start = models.DateField("Period from")
    reason = models.TextField(
        "Why it was not taken",
        help_text="For example: no production in the area that day, the room was shut down "
        "for maintenance, the sampler failed.",
    )
    quality_reference = models.CharField(
        "Quality-system reference",
        max_length=200,
        blank=True,
        help_text="The deviation recorded for the missed sample, where the laboratory's "
        "procedure asks for one.",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "missed sample"
        ordering = ["schedule", "period_start"]
        constraints = [
            models.UniqueConstraint(
                fields=["schedule", "period_start"], name="monitoring_missed_once"
            ),
            models.CheckConstraint(
                condition=~Q(reason__regex=r"^\s*$"), name="monitoring_missed_reason"
            ),
        ]

    def __str__(self):
        return f"{self.schedule.identifier} from {self.period_start.isoformat()}"

    @property
    def identifier(self):
        return f"{self.schedule.identifier} from {self.period_start.isoformat()}"


class Route(models.Model):
    """Points sampled together, in the order they are sampled: a sampling round through a room
    or along a water loop. Its points and their order change while it is in use; it is never
    deleted."""

    code = models.CharField(
        max_length=40,
        validators=[CODE],
        help_text="The route's code, as on the laboratory's sampling plan.",
    )
    name = models.CharField(max_length=160, help_text="The round, in a few words.")
    description = models.TextField(
        blank=True,
        help_text="What whoever samples the route needs to know: where it starts, the gowning "
        "or equipment, when it is sampled.",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    retired_at = models.DateTimeField("Retired", null=True, blank=True)
    retired_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    retire_reason = models.TextField("Why it was retired", blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "sampling route"
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(Lower("code"), name="monitoring_route_code_unique"),
            models.CheckConstraint(
                condition=~Q(code="") & ~Q(name__regex=r"^\s*$"), name="monitoring_route_stated"
            ),
            models.CheckConstraint(
                condition=Q(retired_at__isnull=True, retired_by__isnull=True, retire_reason="")
                | Q(retired_at__isnull=False, retired_by__isnull=False)
                & ~Q(retire_reason__regex=r"^\s*$"),
                name="monitoring_route_retired",
            ),
        ]

    def __str__(self):
        return f"{self.code} · {self.name}"

    @property
    def identifier(self):
        return self.code


class Stop(models.Model):
    """One point of a route, at its place in the order."""

    route = models.ForeignKey(Route, on_delete=models.PROTECT, related_name="stops")
    point = models.ForeignKey(Point, on_delete=models.PROTECT, related_name="stops")
    position = models.PositiveIntegerField()

    class Meta:
        verbose_name = "route stop"
        ordering = ["route", "position"]
        constraints = [
            models.UniqueConstraint(fields=["route", "point"], name="monitoring_stop_point_once"),
            # Deferred, so that a new order is written row by row in one transaction.
            models.UniqueConstraint(
                fields=["route", "position"],
                name="monitoring_stop_position_once",
                deferrable=models.Deferrable.DEFERRED,
            ),
            models.CheckConstraint(condition=Q(position__gte=1), name="monitoring_stop_position"),
        ]

    def __str__(self):
        return f"{self.route.code} {self.position}. {self.point.code}"


class Isolate(models.Model):
    """A microorganism taken from the plate of a monitoring sample to be identified: the count
    it was picked from, which shows growth, and what the colony looked like. Its identifications
    follow (``Identification``). Never changed, except its revision, or deleted (migration
    0008)."""

    sample = models.ForeignKey(Sample, on_delete=models.PROTECT, related_name="isolates")
    line = models.ForeignKey(
        LimitLine, on_delete=models.PROTECT, related_name="+", verbose_name="Parameter"
    )
    colony = models.TextField(
        "Colony",
        help_text="What the colony looks like on the plate (size, colour, shape, surface), so "
        "that the isolate can be told apart from the others picked.",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "isolate"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(colony__regex=r"^\s*$"), name="monitoring_isolate_colony_stated"
            ),
        ]

    def __str__(self):
        return self.identifier

    @property
    def identifier(self):
        return f"IS-{self.pk}"


class Identification(models.Model):
    """What an isolate was identified as, how and when, reviewed with a signature by a reviewer
    who recorded neither the isolate nor this identification. A later identification (a more
    discriminating method, a result from a contract laboratory, a correction) replaces it with a
    reason; the earlier one stays. Never deleted; changed only once, by its review."""

    class State(models.TextChoices):
        AWAITING_REVIEW = "awaiting_review", "Awaiting review"
        REVIEWED = "reviewed", "Reviewed"

    class Level(models.TextChoices):
        SPECIES = "species", "Species"
        GENUS = "genus", "Genus"
        CHARACTERISED = "characterised", "Gram stain and cell form only"
        NONE = "none", "Not identified"

    class Gram(models.TextChoices):
        NOT_STAINED = "", "Not stained"
        POSITIVE = "positive", "Gram-positive"
        NEGATIVE = "negative", "Gram-negative"
        VARIABLE = "variable", "Gram-variable"

    class Form(models.TextChoices):
        NOT_RECORDED = "", "Not recorded"
        COCCI = "cocci", "Cocci"
        RODS = "rods", "Rods"
        SPORE_RODS = "spore_rods", "Spore-forming rods"
        YEAST = "yeast", "Yeast"
        MOULD = "mould", "Mould"
        OTHER = "other", "Other"

    class Method(models.TextChoices):
        NONE = "", "None"
        MALDI = "maldi", "MALDI-TOF mass spectrometry"
        BIOCHEMICAL = "biochemical", "Biochemical or phenotypic panel"
        SEQUENCING = "sequencing", "Gene sequencing (such as 16S rRNA or ITS)"
        MICROSCOPY = "microscopy", "Gram stain and microscopy"
        OTHER = "other", "Other (described in the note)"

    isolate = models.ForeignKey(Isolate, on_delete=models.PROTECT, related_name="identifications")
    level = models.CharField("Identified to", max_length=16, choices=Level.choices)
    genus = models.CharField(
        max_length=80, blank=True, help_text="The genus, for example Staphylococcus."
    )
    species = models.CharField(
        max_length=80,
        blank=True,
        help_text="The species epithet, for example epidermidis; left empty at genus level.",
    )
    gram = models.CharField(
        "Gram stain", max_length=10, choices=Gram.choices, blank=True, default=""
    )
    form = models.CharField(
        "Cell form", max_length=12, choices=Form.choices, blank=True, default=""
    )
    method = models.CharField(max_length=12, choices=Method.choices, blank=True, default="")
    system = models.CharField(
        "System and library",
        max_length=160,
        blank=True,
        help_text="The instrument or kit and the version of the library or database it matched "
        "against, where the method uses one.",
    )
    confidence = models.CharField(
        "Score or match",
        max_length=80,
        blank=True,
        help_text="The score, probability or match the method reports, as it reports it.",
    )
    identified_on = models.DateField(
        "Identified on", help_text="The day the identification result was obtained."
    )
    contract_laboratory = models.ForeignKey(
        "laboratory.ContractLaboratory",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Contract laboratory",
    )
    report_reference = models.CharField(
        "Report reference",
        max_length=120,
        blank=True,
        help_text="The contract laboratory's report or sample number.",
    )
    note = models.TextField(
        blank=True,
        help_text="Anything the reviewer needs; why the isolate was not identified (no growth "
        "on subculture, lost) when it was not.",
    )
    replaces = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="replaced_by",
        verbose_name="Replaces",
    )
    reason = models.TextField("Why it replaces the earlier identification", blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=16, choices=State.choices, default=State.AWAITING_REVIEW)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    content = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "isolate identification"
        ordering = ["isolate", "id"]
        constraints = [
            # One first identification of an isolate; later ones chain from it.
            models.UniqueConstraint(
                fields=["isolate"],
                condition=Q(replaces__isnull=True),
                name="monitoring_identification_one_first",
            ),
            models.CheckConstraint(
                condition=Q(replaces__isnull=True, reason="")
                | Q(replaces__isnull=False) & ~Q(reason__regex=r"^\s*$"),
                name="monitoring_identification_replacement_reason",
            ),
            models.CheckConstraint(
                condition=Q(level="species") & ~Q(genus="") & ~Q(species="") & ~Q(method="")
                | Q(level="genus", species="") & ~Q(genus="") & ~Q(method="")
                | Q(level="characterised", genus="", species="") & ~Q(form="") & ~Q(method="")
                | Q(level="none", genus="", species="") & ~Q(note__regex=r"^\s*$"),
                name="monitoring_identification_level",
            ),
            models.CheckConstraint(
                condition=Q(
                    state="awaiting_review",
                    reviewed_at__isnull=True,
                    content__isnull=True,
                    content_hash="",
                )
                | Q(
                    ~Q(content_hash=""),
                    state="reviewed",
                    reviewed_at__isnull=False,
                    content__isnull=False,
                ),
                name="monitoring_identification_states",
            ),
        ]

    def __str__(self):
        return f"{self.isolate.identifier}: {self.organism}"

    @property
    def organism(self):
        """The organism in words: the species, the genus, the Gram stain and cell form, or that
        it was not identified."""
        match self.level:
            case self.Level.SPECIES:
                return f"{self.genus} {self.species}"
            case self.Level.GENUS:
                return f"{self.genus} sp."
            case self.Level.CHARACTERISED:
                return characterised(self.gram, self.form)
        return "Not identified"


def characterised(gram, form):
    """A Gram stain and cell form in words, for example "Gram-positive cocci" or "Mould"."""
    words = []
    if gram:
        words.append(Identification.Gram(gram).label)
    if form:
        label = Identification.Form(form).label
        words.append(label.lower() if words else label)
    return " ".join(words) or "Not characterised"
