"""The flora by organism: the isolates of monitoring samples and of a lot's tests found in a
period, grouped by what each one's current identification (the one no later identification
replaces) names, and every isolate of one organism. A lot's tests are those of its release
testing, of its stability pulls and of its reassessments. It reads only: nothing here changes a
record or judges an organism.

An isolate is found on the day its sample was taken (a monitoring sample) or collected (the
sample of a lot its test examines), or the day its stability pull was pulled or its
reassessment's sample taken, in the deployment's local days. Its organism is the species,
the genus, or the Gram stain and cell form its current identification names, or that it was not
identified; an isolate with no identification yet is awaiting identification. Names group
without regard to case. A count in the period before is of the same number of days just before
the period; the first find of an organism is the earliest isolate under the same filters at any
time up to the end of the period.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.postgres.aggregates import ArrayAgg
from django.db.models import Case, Count, DateTimeField, F, Func, Max, Min, Q, Value, When
from django.db.models.functions import Coalesce, Concat, Lower
from django.http import Http404
from django.urls import reverse
from django.utils import timezone

from analytical.models import Isolate as LotIsolate
from analytical.models import IsolateIdentification
from laboratory.organisms import GENUS, SPECIES, Form, Gram, Level, State, characterised
from laboratory.ui import cell
from monitoring.models import Identification as MonitoringIdentification
from monitoring.models import Isolate as MonitoringIsolate

from .review import default_period, period_bounds

MONITORING = "monitoring"
LOTS = "lots"
SOURCES = [(MONITORING, "Monitoring samples"), (LOTS, "Lot tests")]
PENDING = "pending"  # an isolate with no identification yet
MAX_PERIOD_DAYS = 1096  # three years
# The filters of an organism's isolates: everything but what names the organism.
CARRIED = ("start", "end", "source", "area", "classification", "material", "form", "status")


class StartOfDay(Func):
    """The moment a local day (a date column) starts in the deployment's time zone:
    PostgreSQL's ``timezone(zone, day::timestamp)``."""

    template = "timezone(%(expressions)s)"
    output_field = DateTimeField()

    def __init__(self, day):
        midnight = Func(F(day), template="(%(expressions)s)::timestamp")
        super().__init__(Value(timezone.get_current_timezone_name()), midnight)


@dataclass(frozen=True)
class Source:
    key: str
    isolates: type
    identifications: type
    # The isolate's paths to the moment its sample was taken or collected, or to the day it was
    # sampled (``days``), the first one set.
    found: tuple
    days: tuple = ()
    area: str = ""  # monitoring only
    classification: str = ""
    material: tuple = ()  # lot tests only: the isolate's paths to the material, the first set

    def found_at(self, prefix=""):
        """The moment the isolate was found, from the isolate (``prefix`` "isolate__" from its
        identifications)."""
        parts = [F(prefix + path) for path in self.found]
        parts += [StartOfDay(prefix + path) for path in self.days]
        return parts[0] if len(parts) == 1 else Coalesce(*parts)

    def material_of(self, prefix=""):
        return Coalesce(*(F(prefix + path) for path in self.material))


MONITORING_SOURCE = Source(
    MONITORING,
    MonitoringIsolate,
    MonitoringIdentification,
    ("sample__taken_at",),
    area="sample__point__area",
    classification="sample__limits__classification",
)
# A test of a lot's release testing, of one of its stability pulls or of a reassessment of it.
LOT_SOURCE = Source(
    LOTS,
    LotIsolate,
    IsolateIdentification,
    ("test__sample__collected_at",),
    days=("test__pull__pulled_on", "test__reassessment__sampled_on"),
    material=(
        "test__lot__material",
        "test__pull__study__lot__material",
        "test__reassessment__lot__material",
    ),
)


@dataclass(frozen=True)
class Organism:
    """What a group of isolates is: ``level`` (a Level value or PENDING) with, for a species,
    the genus and species in lower case (``a``, ``b``), for a genus the genus (``a``), for a
    Gram stain and cell form the stain and the form."""

    level: str
    a: str = ""
    b: str = ""

    @property
    def key(self):
        return f"{self.level}:{self.a}:{self.b}"

    @property
    def name(self):
        genus = self.a[:1].upper() + self.a[1:]
        match self.level:
            case Level.SPECIES:
                return f"{genus} {self.b}"
            case Level.GENUS:
                return f"{genus} sp."
            case Level.CHARACTERISED:
                return characterised(self.a, self.b)
            case Level.NONE:
                return "Not identified"
        return "Not identified yet"

    @property
    def level_label(self):
        return Level(self.level).label if self.level in Level.values else "Awaiting identification"

    @property
    def is_organism(self):
        """Whether the group names an organism (not an isolate not identified, or not yet)."""
        return self.level in (Level.SPECIES, Level.GENUS, Level.CHARACTERISED)

    def matches(self):
        """The current identifications of this organism (identification side)."""
        match self.level:
            case Level.SPECIES:
                return Q(level=self.level, genus__iexact=self.a, species__iexact=self.b)
            case Level.GENUS:
                return Q(level=self.level, genus__iexact=self.a)
            case Level.CHARACTERISED:
                return Q(level=self.level, gram=self.a, form=self.b)
        return Q(level=self.level)


def parse(key):
    """The Organism a key names, or 404."""
    parts = (key or "").split(":")
    if len(parts) != 3:
        raise Http404("No such organism.")
    level, a, b = parts
    valid = False
    match level:
        case Level.SPECIES:
            named = bool(GENUS.fullmatch(a) and SPECIES.fullmatch(b))
            valid = named and a == a.lower() and b == b.lower()
        case Level.GENUS:
            valid = bool(GENUS.fullmatch(a)) and a == a.lower() and not b
        case Level.CHARACTERISED:
            valid = a in Gram.values and b in Form.values and b != ""
        case Level.NONE | "pending":
            valid = not a and not b
    if not valid:
        raise Http404("No such organism.")
    return Organism(level, a, b)


def organism_of(identification):
    """The Organism an identification (or None, not identified yet) names."""
    if identification is None:
        return Organism(PENDING)
    match identification.level:
        case Level.SPECIES:
            return Organism(
                Level.SPECIES, identification.genus.lower(), identification.species.lower()
            )
        case Level.GENUS:
            return Organism(Level.GENUS, identification.genus.lower())
        case Level.CHARACTERISED:
            return Organism(Level.CHARACTERISED, identification.gram, identification.form)
    return Organism(identification.level)


@dataclass(frozen=True)
class Filters:
    q: str = ""
    source: str = ""
    area: str = ""
    classification: str = ""
    material: str = ""
    level: str = ""
    form: str = ""
    status: str = ""

    @classmethod
    def of(cls, data):
        return cls(**{name: (data.get(name) or "").strip() for name in cls.__dataclass_fields__})

    def sources(self):
        """The sources these filters can find isolates in: an area or classification is of
        monitoring samples, a material of lots."""
        chosen = [MONITORING_SOURCE, LOT_SOURCE]
        if self.source:
            chosen = [s for s in chosen if s.key == self.source]
        if self.area or self.classification:
            chosen = [s for s in chosen if s.key == MONITORING]
        if self.material:
            chosen = [s for s in chosen if s.key == LOTS]
        return chosen

    @property
    def takes_pending(self):
        """Whether isolates awaiting identification can match (no organism is asked for)."""
        return not (self.q or self.level or self.form) and self.status in (
            "",
            "awaiting_identification",
        )

    @property
    def takes_identified(self):
        return self.status != "awaiting_identification"


def _where(source, filters, prefix=""):
    """The isolate filters of ``filters`` that ``source`` holds, from the isolate (``prefix``
    "isolate__" from its identifications)."""
    query = Q()
    if filters.area:
        query &= Q(**{prefix + source.area: filters.area})
    if filters.classification:
        query &= Q(**{prefix + source.classification: filters.classification})
    if filters.material:
        query &= Q(
            *(Q(**{prefix + path: filters.material}) for path in source.material), _connector=Q.OR
        )
    return query


def _identification_where(filters):
    query = Q(replaced_by__isnull=True)
    if filters.level:
        query &= Q(level=filters.level)
    if filters.form:
        query &= Q(form=filters.form)
    match filters.status:
        case "awaiting_review":
            query &= Q(state=State.AWAITING_REVIEW)
        case "identified":
            query &= Q(state=State.REVIEWED)
    if q := filters.q:
        search = Q(genus__icontains=q) | Q(species__icontains=q)
        words = q.split()
        if len(words) == 2:
            search |= Q(genus__iexact=words[0], species__iexact=words[1])
        query &= search
    return query


def _current(source, filters):
    """The current identifications of ``source`` under ``filters``, with the moment found."""
    return source.identifications.objects.filter(
        _identification_where(filters), _where(source, filters, "isolate__")
    ).annotate(found=source.found_at("isolate__"))


def _pending(source, filters):
    """The isolates of ``source`` with no identification yet, under ``filters``."""
    return source.isolates.objects.filter(
        _where(source, filters), identifications__isnull=True
    ).annotate(found=source.found_at())


# --- The summary -----------------------------------------------------------------------------


@dataclass
class Row:
    organism: Organism
    monitoring: int = 0
    lots: int = 0
    previous: int = 0
    awaiting_review: int = 0
    first: object = None
    last: object = None
    stains: set = field(default_factory=set)
    areas: set = field(default_factory=set)
    materials: set = field(default_factory=set)

    @property
    def isolates(self):
        return self.monitoring + self.lots

    def is_new(self, since):
        """First found in the period: an organism no isolate under the same filters showed
        before."""
        return self.organism.is_organism and self.first is not None and self.first >= since

    @property
    def stain_text(self):
        """The Gram stains and cell forms the identifications of a species or genus record."""
        if self.organism.level not in (Level.SPECIES, Level.GENUS):
            return ""
        return "; ".join(sorted(characterised(gram, form) for gram, form in self.stains))


@dataclass
class Summary:
    start: object
    end: object
    since: object
    until: object
    rows: list

    @property
    def isolates(self):
        return sum(row.isolates for row in self.rows)

    @property
    def organisms(self):
        return sum(1 for row in self.rows if row.organism.is_organism)

    @property
    def new(self):
        return sum(1 for row in self.rows if row.is_new(self.since))


def periods(start, end):
    """[since, until) of the period and the start of the period just before it, as long."""
    since, until = period_bounds(start, end)
    days = (end - start).days + 1
    before = period_bounds(start - timedelta(days=days), start)[0]
    return since, until, before


def _group_key():
    return {
        "group_a": Case(
            When(level__in=[Level.SPECIES, Level.GENUS], then=Lower("genus")),
            When(level=Level.CHARACTERISED, then=F("gram")),
            default=Value(""),
        ),
        "group_b": Case(
            When(level=Level.SPECIES, then=Lower("species")),
            When(level=Level.CHARACTERISED, then=F("form")),
            default=Value(""),
        ),
    }


def _place(source):
    """A monitoring isolate's area with its classification, for example "Filling (Grade A)"."""
    area, classification = f"isolate__{source.area}", f"isolate__{source.classification}"
    return Case(
        When(**{classification: ""}, then=F(area)),
        default=Concat(F(area), Value(" ("), F(classification), Value(")")),
    )


def summarize(filters, start, end):
    """The organisms found from ``start`` to ``end`` (local days) under ``filters``."""
    since, until, before = periods(start, end)
    in_period = Q(found__gte=since, found__lt=until)
    earlier = Q(found__gte=before, found__lt=since)
    rows = {}

    def row(organism):
        return rows.setdefault(organism.key, Row(organism))

    for source in filters.sources():
        count = "monitoring" if source.key == MONITORING else "lots"
        if filters.takes_identified:
            places = {}
            if source.key == MONITORING:
                places["places"] = ArrayAgg(_place(source), distinct=True, filter=in_period)
            else:
                places["places"] = ArrayAgg(
                    source.material_of("isolate__"), distinct=True, filter=in_period
                )
            groups = (
                _current(source, filters)
                .filter(found__lt=until)
                .annotate(**_group_key())
                .values("level", "group_a", "group_b")
                .annotate(
                    isolates=Count("pk", filter=in_period),
                    previous=Count("pk", filter=earlier),
                    awaiting=Count("pk", filter=in_period & Q(state=State.AWAITING_REVIEW)),
                    first=Min("found"),
                    last=Max("found", filter=in_period),
                    stains=ArrayAgg(
                        Concat(F("gram"), Value("/"), F("form")),
                        distinct=True,
                        filter=in_period & (~Q(gram="") | ~Q(form="")),
                    ),
                    **places,
                )
                .order_by()
            )
            for group in groups:
                organism = Organism(group["level"], group["group_a"], group["group_b"])
                _add(row(organism), count, group, source)
        if filters.takes_pending:
            group = (
                _pending(source, filters)
                .filter(found__lt=until)
                .aggregate(
                    isolates=Count("pk", filter=in_period),
                    previous=Count("pk", filter=earlier),
                    first=Min("found"),
                    last=Max("found", filter=in_period),
                )
            )
            if group["isolates"] or group["previous"]:
                _add(row(Organism(PENDING)), count, {**group, "awaiting": 0}, source)
    # An organism found only before the period is not in it.
    found = [row for row in rows.values() if row.isolates]
    return Summary(start, end, since, until, found)


def _add(row, count, group, source):
    setattr(row, count, getattr(row, count) + group["isolates"])
    row.previous += group["previous"]
    row.awaiting_review += group["awaiting"]
    row.first = _either(min, row.first, group["first"])
    row.last = _either(max, row.last, group["last"])
    row.stains |= {tuple(pair.split("/", 1)) for pair in group.get("stains") or []}
    places = set(group.get("places") or [])
    if source.key == MONITORING:
        row.areas |= places
    else:
        row.materials |= places


def _either(pick, *values):
    present = [v for v in values if v is not None]
    return pick(present) if present else None


SORTS = {
    "organism": None,
    "isolates": lambda row: row.isolates,
    "previous": lambda row: row.previous,
    "first": lambda row: row.first,
    "last": lambda row: row.last,
}
DEFAULT_SORT = "-isolates"


def sorted_rows(rows, sort):
    """``rows`` in the order ``sort`` asks for (a SORTS key, "-" first for descending), equal
    values by name; an unknown sort is the default (most isolates first). Returns (rows, sort)."""
    if sort.lstrip("-") not in SORTS:
        sort = DEFAULT_SORT
    key, descending = sort.lstrip("-"), sort.startswith("-")
    ordered = sorted(
        rows, key=lambda row: row.organism.name.lower(), reverse=key == "organism" and descending
    )
    if SORTS[key] is not None:
        ordered = sorted(ordered, key=SORTS[key], reverse=descending)  # stable: ties keep names
    return ordered, sort


# --- One organism ----------------------------------------------------------------------------


def found_of(organism, filters, start, end):
    """Every isolate of ``organism`` found from ``start`` to ``end`` under ``filters``: a list
    of (moment found, source key, isolate id), newest first."""
    since, until = period_bounds(start, end)
    found = []
    for source in filters.sources():
        if organism.level == PENDING:
            if not filters.takes_pending:
                continue
            rows = _pending(source, filters).values_list("found", "pk")
        else:
            if not filters.takes_identified:
                continue
            rows = (
                _current(source, filters)
                .filter(organism.matches())
                .values_list("found", "isolate_id")
            )
        rows = rows.filter(found__gte=since, found__lt=until)
        found.extend((moment, source.key, pk) for moment, pk in rows)
    found.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return found


def organism_url(organism, **params):
    query = urlencode({k: v for k, v in params.items() if v not in ("", None)})
    url = reverse("trending:flora_organism", args=[organism.key])
    return url + (f"?{query}" if query else "")


def same_organism(source_key, isolate, identification, today=None):
    """The other isolates of the organism ``identification`` (of ``isolate`` from the source
    ``source_key``) names, found in the twelve months ending ``today``: ({source: count}, url),
    or None when it names no organism."""
    organism = organism_of(identification)
    if not organism.is_organism:
        return None
    since, until = period_bounds(*default_period(today or timezone.localdate()))
    counts = {}
    for source in (MONITORING_SOURCE, LOT_SOURCE):
        found = _current(source, Filters()).filter(
            organism.matches(), found__gte=since, found__lt=until
        )
        if source.key == source_key:
            found = found.exclude(isolate_id=isolate.pk)
        counts[source.key] = found.count()
    return counts, organism_url(organism)


def count(number, noun):
    return f"{number:,} {noun}{'' if number == 1 else 's'}"


def same_organism_fact(source_key, isolate, identification):
    """The fact an isolate's page shows of the other isolates of its organism in the last twelve
    months, linked to them; None when its current identification names no organism."""
    found = same_organism(source_key, isolate, identification)
    if found is None:
        return None
    counts, url = found
    total = sum(counts.values())
    if not total:
        return ("Same organism", cell("No other isolate in the last 12 months", url))
    parts = []
    if counts[MONITORING]:
        parts.append(f"{counts[MONITORING]:,} of monitoring samples")
    if counts[LOTS]:
        parts.append(f"{counts[LOTS]:,} of lots' tests")
    text = f"{count(total, 'other isolate')} in the last 12 months"
    return ("Same organism", cell(text, url, sub=", ".join(parts)))
