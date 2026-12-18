"""Cleaning verification: swab and rinse samples taken from production equipment after it was
cleaned, tested against the limits of an approved plan.

Quality writes a plan for one piece or train of production equipment, named by its identifier
in the site's own systems (it is not added to the laboratory's equipment register). Each version
of the plan lists the sampling locations, swab or rinse, and for each location the residues
tested, each with the method version and the acceptance limit as the site approved it (never
calculated here), the visual inspection and any clean hold time. A second quality person who did
not draft the version approves it with a signature that freezes ``content``.

After a cleaning, an analyst starts a verification under the version in force, naming the
cleaning record, the product and batch removed and when the cleaning ended, logs one sample per
location (each sample's tests are assigned at once, one per residue, under the frozen limits)
and records the visual inspection. The tests are ordinary tests of the testing module: results,
the checks at entry, independent review and the investigation of a result above its limit all
work as for any other test. Cleaning again after a failure starts a new verification linked to
the failed one, which stays failed. A quality person who did none of the work concludes whether
the verification met the plan with a signature that freezes it; the conclusion does not release
the equipment.

The database refuses deleting any of these rows, changing an approved version, a line of one, a
sample, or a concluded verification (migration 0002).
"""

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q

DECIMAL = {"max_digits": 20, "decimal_places": 8}

# Units of cleaning residue limits. Adding one is a code change reviewed with its consumers (as
# catalog.units): a free-text unit would let two spellings of one unit defeat comparison.
UNITS = [
    ("µg/swab", "µg/swab"),
    ("µg/cm²", "µg/cm²"),
    ("µg/mL", "µg/mL"),
    ("mg/L", "mg/L"),
    ("ppm", "ppm"),
    ("ppb", "ppb"),
    ("µS/cm", "µS/cm"),
    ("CFU/swab", "CFU/swab"),
    ("CFU/25 cm²", "CFU/25 cm²"),
    ("CFU/mL", "CFU/mL"),
    ("CFU/100 mL", "CFU/100 mL"),
    ("EU/mL", "EU/mL"),
]

CODE = RegexValidator(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    "Use letters, digits, dots, hyphens and underscores, starting with a letter or digit.",
)


class Plan(models.Model):
    """A cleaning verification plan for one piece or train of production equipment. Its
    content is in its versions; the plan itself never changes."""

    code = models.CharField(
        "Plan code",
        max_length=60,
        unique=True,
        validators=[CODE],
        help_text="Short code of the plan, for example CV-GRAN-01.",
    )
    equipment = models.CharField(
        "Production equipment",
        max_length=120,
        help_text="The identifier of the piece or train of production equipment in the site's "
        "own systems. It is not added to the laboratory's equipment register.",
    )
    title = models.CharField(max_length=200)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "cleaning verification plan"
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(equipment__regex=r"^\s*$"), name="cleaning_plan_equipment"
            ),
            models.CheckConstraint(condition=~Q(title__regex=r"^\s*$"), name="cleaning_plan_title"),
        ]

    def __str__(self):
        return f"{self.code} · {self.equipment}"


class Version(models.Model):
    """One version of a plan: a draft that quality changes, then approved by another quality
    person with a signature that freezes ``content``. Approving a later version ends this one
    (``superseded_at``); nothing else changes once approved."""

    class State(models.TextChoices):
        DRAFT = "draft", "Draft"
        APPROVED = "approved", "Approved"

    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField()
    state = models.CharField(max_length=12, choices=State.choices, default=State.DRAFT)
    basis = models.TextField(
        "Basis of the limits",
        help_text="The cleaning validation or procedure the locations and limits come from, as "
        "the site approved them, for example CVP-GRAN-01 rev 2.",
    )
    visual_inspection = models.TextField(
        "Visual inspection",
        help_text="What the visual inspection after cleaning checks and what passes, for example "
        "No visible residue on product-contact surfaces under the inspection lamp.",
    )
    clean_hold_hours = models.PositiveIntegerField(
        "Clean hold time (hours)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
        help_text="The longest time from the end of the cleaning to sampling, in hours. Leave "
        "empty where the plan states none.",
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
        verbose_name = "cleaning plan version"
        ordering = ["plan", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["plan", "version"], name="cleaning_version_number"),
            models.UniqueConstraint(
                fields=["plan"], condition=Q(state="draft"), name="cleaning_version_one_draft"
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
                name="cleaning_version_states",
            ),
            models.CheckConstraint(
                condition=Q(superseded_at__isnull=True) | Q(superseded_at__gte=F("approved_at")),
                name="cleaning_version_superseded_after_approval",
            ),
            models.CheckConstraint(
                condition=~Q(basis__regex=r"^\s*$") & ~Q(visual_inspection__regex=r"^\s*$"),
                name="cleaning_version_stated",
            ),
            models.CheckConstraint(
                condition=Q(clean_hold_hours__isnull=True) | Q(clean_hold_hours__gte=1),
                name="cleaning_version_hold",
            ),
        ]

    def __str__(self):
        return self.identifier

    @property
    def identifier(self):
        return f"{self.plan.code} v{self.version}"


class Location(models.Model):
    """One sampling location of a plan version, sampled by swab or by rinse. Added and removed
    only while its version is a draft."""

    class Technique(models.TextChoices):
        SWAB = "swab", "Swab"
        RINSE = "rinse", "Rinse"

    version = models.ForeignKey(Version, on_delete=models.PROTECT, related_name="locations")
    code = models.SlugField(
        "Location code",
        max_length=60,
        help_text="Short code of the location, for example bowl-wall or final-rinse.",
    )
    name = models.CharField("Location", max_length=200)
    technique = models.CharField(max_length=8, choices=Technique.choices)

    class Meta:
        verbose_name = "sampling location"
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["version", "code"], name="cleaning_location_code"),
            models.CheckConstraint(
                condition=~Q(name__regex=r"^\s*$"), name="cleaning_location_name"
            ),
        ]

    def __str__(self):
        return f"{self.code} · {self.name}"


class Residue(models.Model):
    """One residue tested at a location: the method version that tests it and the acceptance
    limit, a result above which fails. The limit is entered as the site approved it, never
    calculated here. Added and removed only while its version is a draft."""

    class Kind(models.TextChoices):
        PRODUCT = "product", "Product"
        AGENT = "agent", "Cleaning agent"
        TOC = "toc", "Total organic carbon"
        MICROBIAL = "microbial", "Microbial count"
        OTHER = "other", "Other"

    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="residues")
    code = models.SlugField(
        "Test code",
        max_length=60,
        help_text="The code of the test at this location, for example api-residue or toc.",
    )
    name = models.CharField("Residue", max_length=200)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    method = models.ForeignKey(
        "catalog.MethodRevision",
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Method version",
    )
    unit = models.CharField(max_length=24, choices=UNITS)
    limit = models.DecimalField(
        "Acceptance limit",
        help_text="The highest result that passes, as the site approved it.",
        **DECIMAL,
    )
    reporting_decimals = models.PositiveSmallIntegerField(
        "Reporting decimals",
        null=True,
        blank=True,
        help_text="Decimals the result is rounded to, half up, before it is compared with the "
        "limit. Leave empty to compare the result exactly as recorded.",
    )

    class Meta:
        verbose_name = "residue limit"
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["location", "code"], name="cleaning_residue_code"),
            models.CheckConstraint(condition=Q(limit__gte=0), name="cleaning_residue_limit"),
            models.CheckConstraint(
                condition=Q(reporting_decimals__isnull=True) | Q(reporting_decimals__lte=6),
                name="cleaning_residue_decimals",
            ),
            models.CheckConstraint(
                condition=~Q(name__regex=r"^\s*$"), name="cleaning_residue_name"
            ),
        ]

    def __str__(self):
        return f"{self.code} ≤ {self.limit} {self.unit}"


class Verification(models.Model):
    """The verification of one cleaning of the plan's equipment, under the plan version in force
    when it was started. Concluded with a signature by a quality person who did none of its work;
    once concluded it never changes. A verification after cleaning again names the failed one it
    follows."""

    class State(models.TextChoices):
        OPEN = "open", "Open"
        CONCLUDED = "concluded", "Concluded"

    class Visual(models.TextChoices):
        NOT_RECORDED = "", "Not recorded"
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"

    class Outcome(models.TextChoices):
        MET = "met", "Met the plan"
        NOT_MET = "not_met", "Did not meet the plan"

    version = models.ForeignKey(
        Version, on_delete=models.PROTECT, related_name="verifications", verbose_name="Plan version"
    )
    follows = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="followed_by",
        verbose_name="Cleaning again after",
    )
    cleaning_reference = models.CharField(
        "Cleaning record",
        max_length=120,
        help_text="The reference of the cleaning record in the site's systems.",
    )
    product = models.CharField(
        "Product removed", max_length=200, help_text="The product the equipment was cleaned of."
    )
    batch = models.CharField(
        "Batch removed", max_length=120, help_text="The batch of that product made before cleaning."
    )
    cleaned_at = models.DateTimeField(
        "Cleaning ended", help_text="When the cleaning ended, as the cleaning record states."
    )
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    started_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=12, choices=State.choices, default=State.OPEN)
    visual = models.CharField(
        "Visual inspection", max_length=8, choices=Visual.choices, blank=True, default=""
    )
    visual_note = models.TextField("What was seen", blank=True)
    visual_reference = models.CharField(
        "Investigation reference",
        max_length=200,
        blank=True,
        help_text="The investigation of the failed visual inspection in the site's quality system.",
    )
    visual_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    visual_at = models.DateTimeField(null=True, blank=True)
    outcome = models.CharField(max_length=8, choices=Outcome.choices, blank=True)
    conclusion = models.TextField(blank=True)
    concluded_at = models.DateTimeField(null=True, blank=True)
    content = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        verbose_name = "cleaning verification"
        ordering = ["-cleaned_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=~Q(cleaning_reference__regex=r"^\s*$")
                & ~Q(product__regex=r"^\s*$")
                & ~Q(batch__regex=r"^\s*$"),
                name="cleaning_verification_stated",
            ),
            models.CheckConstraint(
                condition=Q(visual="", visual_by__isnull=True, visual_at__isnull=True)
                | Q(~Q(visual=""), visual_by__isnull=False, visual_at__isnull=False),
                name="cleaning_verification_visual",
            ),
            # A failed visual inspection names its investigation; a passed one names none.
            models.CheckConstraint(
                condition=Q(visual="failed", visual_reference__regex=r"\S")
                | (~Q(visual="failed") & Q(visual_reference="")),
                name="cleaning_verification_visual_reference",
            ),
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
                name="cleaning_verification_states",
            ),
            models.CheckConstraint(
                condition=~Q(follows=F("id")), name="cleaning_verification_follows_another"
            ),
        ]

    def __str__(self):
        return self.identifier

    @property
    def identifier(self):
        return f"CV-{self.pk}"

    @property
    def plan(self):
        return self.version.plan


class Sample(models.Model):
    """The sample taken at one location of the verification's plan version: where, how, when
    and by whom. Its tests, one per residue of the location, are assigned when it is logged.
    Never changed or deleted."""

    verification = models.ForeignKey(Verification, on_delete=models.PROTECT, related_name="samples")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="samples")
    # The verification's identifier and the location's code, printed on its label.
    reference = models.CharField(max_length=140, unique=True)
    taken_at = models.DateTimeField("Taken")
    taken_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Taken by",
    )
    note = models.TextField(blank=True)
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    logged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "cleaning sample"
        ordering = ["verification", "location__code", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["verification", "location"], name="cleaning_sample_one_per_location"
            ),
        ]

    def __str__(self):
        return self.reference
