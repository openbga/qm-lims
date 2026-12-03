"""The flora by organism: what the summary and an organism's page count from the isolates of
monitoring samples and of a lot's tests, their filters and periods, who reads them, the export,
and the fact an isolate's page shows of the same organism, on PostgreSQL. Data is made through
the production services only."""

import csv
import io
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone

from analytical import isolates as lot_isolates
from analytical import services as analytical
from analytical.tests.conftest import FIXTURES, PASSWORD, PIN, login
from core.models import AuditEvent, RuleSet
from core.services import set_pin
from monitoring import isolates as em_isolates
from monitoring import services as monitoring
from monitoring.models import Reading
from monitoring.tests.conftest import PIN as EM_PIN
from monitoring.tests.conftest import add_line, approve, make_people, read
from quality.services import add_sample, receive_lot
from tests.receipts import on_site_receipt
from trending import flora
from trending.flora import Filters, Organism

pytestmark = pytest.mark.django_db(transaction=True)

EPIDERMIDIS = {
    "level": "species",
    "genus": "Staphylococcus",
    "species": "epidermidis",
    "gram": "positive",
    "form": "cocci",
    "method": "maldi",
}
CEREUS = {"level": "species", "genus": "Bacillus", "species": "cereus", "form": "spore_rods"}
BACILLUS = {"level": "genus", "genus": "Bacillus", "form": "spore_rods", "method": "biochemical"}
RODS = {"level": "characterised", "gram": "negative", "form": "rods", "method": "microscopy"}
NOT_IDENTIFIED = {"level": "none", "method": "", "note": "Synthetic: no growth on subculture"}
BLANK = {
    "genus": "",
    "species": "",
    "gram": "",
    "form": "",
    "method": "maldi",
    "system": "",
    "confidence": "",
    "contract_laboratory": None,
    "report_reference": "",
    "note": "",
}


@pytest.fixture(autouse=True)
def fixture_provider(settings):
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = FIXTURES
    settings.ANALYTICAL_BENCH = "analytical.fixtures.SyntheticBench"


def lab_people(django_user_model):
    """The monitoring people (``em``) and the laboratory's (``lot``), each with their PIN."""
    lot = {}
    for name, roles in {
        "analyst": ["analyst"],
        "analyst2": ["analyst"],
        "reviewer": ["reviewer"],
        "quality": ["quality"],
    }.items():
        user = django_user_model.objects.create_user(f"syn_flora_{name}", password=PASSWORD)
        user.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=user, pin=PIN, password=PASSWORD)
        lot[name] = user
    return {"em": make_people(django_user_model), "lot": lot}


@pytest.fixture
def lab(django_user_model):
    return lab_people(django_user_model)


# Monitoring isolates ----------------------------------------------------------------------------


def em_point(em, code, area, classification):
    point = monitoring.create_point(
        actor=em["author"],
        reason="Synthetic monitoring plan",
        code=code,
        name="Synthetic settle plate position",
        area=area,
        kind="air_active",
        description="",
    )
    limits = monitoring.draft_limits(
        actor=em["author"],
        point=point,
        reason="Synthetic limits",
        classification=classification,
        rationale="Synthetic limits for tests",
    )
    add_line(limits, em["author"], alert=Decimal("1"), action=Decimal("5"))
    approve(limits, em["approver"])
    return point


def em_isolate(em, point, values=None):
    sample = monitoring.log_sample(
        actor=em["analyst"],
        point=point,
        taken_at=timezone.now(),
        taken_by=em["analyst"],
        occupancy="in_operation",
        note="Synthetic sample",
    )
    read(em, sample, {"viable-air": ("", "3")})
    line = Reading.objects.get(sample=sample, replaced_by__isnull=True).line
    isolate = em_isolates.record_isolate(
        actor=em["analyst"], sample=sample, line=line, colony="Synthetic: white convex colony"
    )
    if values:
        em_identify(em, isolate, values)
    return isolate


def em_identify(em, isolate, values, reason=""):
    isolate.refresh_from_db()
    return em_isolates.record_identification(
        actor=em["analyst2"],
        isolate=isolate,
        expected_revision=isolate.revision,
        reason=reason,
        **{**BLANK, **values, "identified_on": timezone.localdate()},
    )


def em_review(em, identification):
    identification.refresh_from_db()
    return em_isolates.review_identification(
        actor=em["reviewer"],
        pin=EM_PIN,
        identification=identification,
        expected_revision=identification.revision,
        reason="Synthetic identification review",
    )


# Isolates of a lot's tests ----------------------------------------------------------------------

LOTS = iter(range(1, 1000))


def lot_isolate(people, values=None, *, days_ago=0, material="Synthetic powder", code="tamc"):
    number = f"SYN-FLORA-{next(LOTS)}"
    rules = RuleSet.objects.create(
        code=f"syn-{number.lower()}",
        segment="chemical",
        author=people["quality"],
        status="approved",
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
        policy={
            "required_tests": [code],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
    )
    lot = receive_lot(
        actor=people["analyst"],
        number=number,
        material=material,
        rules=rules,
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    sample = add_sample(
        actor=people["analyst"],
        lot=lot,
        reference=f"{number}-S1",
        collected_at=timezone.now() - timedelta(days=days_ago),
        reason="Synthetic sample",
    )
    (test,), _ = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    if code == "tamc":
        analytical.record_observation(
            actor=people["analyst"],
            test=test,
            value=Decimal("20"),
            qualifier="",
            raw_reference="Synthetic plate record MB-1",
        )
    test.refresh_from_db()
    isolate = lot_isolates.record_isolate(
        actor=people["analyst"], test=test, colony="Synthetic: cream rough colony"
    )
    if values:
        isolate.refresh_from_db()
        identification = lot_isolates.record_identification(
            actor=people["analyst2"],
            isolate=isolate,
            expected_revision=isolate.revision,
            reason="",
            **{**BLANK, **values, "identified_on": timezone.localdate()},
        )
        return isolate, identification
    return isolate, None


def lot_review(people, identification):
    identification.refresh_from_db()
    return lot_isolates.review_identification(
        actor=people["reviewer"],
        pin=PIN,
        identification=identification,
        expected_revision=identification.revision,
        reason="Synthetic identification review",
    )


@pytest.fixture
def world(lab):
    """Two areas of monitoring and three lots, today and earlier:
    - Staphylococcus epidermidis: a reviewed isolate in Filling (Grade A), one awaiting review in
      Corridor (Grade C), a reviewed one of a lot collected 10 days ago, and one of a lot
      collected 400 days ago (the period before the twelve months ending today);
    - Bacillus cereus, first a genus only then replaced: one isolate in Filling;
    - Gram-negative rods of a presence or absence test of a lot of another material;
    - not identified (an identification that says so) and not identified yet, in Corridor."""
    em, people = lab["em"], lab["lot"]
    filling = em_point(em, "SYN-FL-A1", "Filling", "Grade A")
    corridor = em_point(em, "SYN-FL-C1", "Corridor", "Grade C")
    m1 = em_isolate(em, filling, EPIDERMIDIS)
    em_review(em, m1.identifications.get())
    # Typed in capitals and with no Gram stain or cell form recorded.
    m2 = em_isolate(
        em, corridor, {**EPIDERMIDIS, "genus": "STAPHYLOCOCCUS", "gram": "", "form": ""}
    )
    m3 = em_isolate(em, filling, BACILLUS)
    em_identify(em, m3, CEREUS | {"method": "sequencing"}, reason="Synthetic: sequenced")
    m4 = em_isolate(em, corridor)
    m5 = em_isolate(em, corridor, NOT_IDENTIFIED)
    l1, i1 = lot_isolate(people, EPIDERMIDIS, days_ago=10)
    lot_review(people, i1)
    l2, _ = lot_isolate(people, EPIDERMIDIS, days_ago=400)
    l3, _ = lot_isolate(people, RODS, material="Synthetic syrup", code="pathogen")
    return {
        "em": em,
        "people": people,
        "monitoring": {"m1": m1, "m2": m2, "m3": m3, "m4": m4, "m5": m5},
        "lots": {"l1": l1, "l2": l2, "l3": l3},
    }


def by_name(summary):
    return {row.organism.name: row for row in summary.rows}


def year():
    return flora.default_period(timezone.localdate())


# The summary ----------------------------------------------------------------------------------


def test_the_summary_groups_current_identifications_by_organism(world):
    summary = flora.summarize(Filters(), *year())
    rows = by_name(summary)
    assert set(rows) == {
        "Staphylococcus epidermidis",
        "Bacillus cereus",
        "Gram-negative rods",
        "Not identified",
        "Not identified yet",
    }
    staph = rows["Staphylococcus epidermidis"]
    # The upper-case genus groups with the others; the lot collected 400 days ago is before.
    assert (staph.monitoring, staph.lots, staph.isolates) == (2, 1, 3)
    assert staph.previous == 1
    assert staph.awaiting_review == 1
    assert staph.areas == {"Filling (Grade A)", "Corridor (Grade C)"}
    assert staph.materials == {"Synthetic powder"}
    assert staph.stain_text == "Gram-positive cocci"
    assert not staph.is_new(summary.since)  # found 400 days ago
    # The genus the sequencing replaced is not counted.
    cereus = rows["Bacillus cereus"]
    assert (cereus.monitoring, cereus.lots, cereus.previous) == (1, 0, 0)
    assert cereus.is_new(summary.since)
    assert cereus.stain_text == "Spore-forming rods"
    assert "Bacillus sp." not in rows
    rods = rows["Gram-negative rods"]
    assert (rods.lots, rods.materials, rods.stain_text) == (1, {"Synthetic syrup"}, "")
    assert rods.is_new(summary.since)
    # Neither an isolate not identified nor one awaiting identification is an organism.
    assert not rows["Not identified yet"].is_new(summary.since)
    assert rows["Not identified yet"].organism.level_label == "Awaiting identification"
    assert not rows["Not identified"].is_new(summary.since)
    assert (summary.isolates, summary.organisms, summary.new) == (7, 3, 2)
    ordered, sort = flora.sorted_rows(summary.rows, "")
    assert sort == "-isolates"
    assert ordered[0].organism.name == "Staphylococcus epidermidis"
    assert [r.organism.name for r in ordered[1:]] == sorted(
        [r.organism.name for r in ordered[1:]], key=str.lower
    )


def test_the_period_and_the_period_before_count_by_the_day_found(world):
    today = timezone.localdate()
    # The ten days ending nine days ago hold only the lot collected ten days ago.
    summary = flora.summarize(Filters(), today - timedelta(days=18), today - timedelta(days=9))
    rows = by_name(summary)
    assert set(rows) == {"Staphylococcus epidermidis"}
    staph = rows["Staphylococcus epidermidis"]
    assert (staph.monitoring, staph.lots, staph.previous) == (0, 1, 0)
    assert timezone.localtime(staph.first).date() == today - timedelta(days=400)
    # The day the lot was collected starts the period: its isolate is in it, not before.
    collected = today - timedelta(days=10)
    rows = by_name(flora.summarize(Filters(), collected, collected))
    assert rows["Staphylococcus epidermidis"].lots == 1
    rows = by_name(flora.summarize(Filters(), collected + timedelta(days=1), today))
    assert rows["Staphylococcus epidermidis"].previous == 1
    # A period with nothing found has no row, whatever came before it.
    ahead = today + timedelta(days=1), today + timedelta(days=5)
    assert flora.summarize(Filters(), *ahead).rows == []
    # The first find counts only what came up to the end of the period.
    back = today - timedelta(days=401), today - timedelta(days=399)
    rows = by_name(flora.summarize(Filters(), *back))
    assert rows["Staphylococcus epidermidis"].is_new(flora.periods(*back)[0])


def test_the_filters_narrow_the_isolates_counted(world):
    start, end = year()

    def names(**values):
        return {
            name: (row.monitoring, row.lots)
            for name, row in by_name(flora.summarize(Filters(**values), start, end)).items()
        }

    assert names(source="lots") == {
        "Staphylococcus epidermidis": (0, 1),
        "Gram-negative rods": (0, 1),
    }
    assert set(names(source="monitoring")) == {
        "Staphylococcus epidermidis",
        "Bacillus cereus",
        "Not identified",
        "Not identified yet",
    }
    # An area or a classification finds isolates of monitoring samples only.
    assert names(area="Filling") == {
        "Staphylococcus epidermidis": (1, 0),
        "Bacillus cereus": (1, 0),
    }
    assert names(classification="Grade C") == {
        "Staphylococcus epidermidis": (1, 0),
        "Not identified": (1, 0),
        "Not identified yet": (1, 0),
    }
    # A material finds isolates of lots only; with an area, nothing.
    assert names(material="Synthetic syrup") == {"Gram-negative rods": (0, 1)}
    assert names(material="Synthetic syrup", area="Filling") == {}
    assert names(source="monitoring", material="Synthetic powder") == {}
    assert names(level="genus") == {}
    assert names(level="species") == {
        "Staphylococcus epidermidis": (2, 1),
        "Bacillus cereus": (1, 0),
    }
    assert names(form="spore_rods") == {"Bacillus cereus": (1, 0)}
    assert names(status="identified") == {"Staphylococcus epidermidis": (1, 1)}
    assert names(status="awaiting_review") == {
        "Staphylococcus epidermidis": (1, 0),
        "Bacillus cereus": (1, 0),
        "Gram-negative rods": (0, 1),
        "Not identified": (1, 0),
    }
    assert names(status="awaiting_identification") == {"Not identified yet": (1, 0)}
    # The search reads the genus and species, or both words; nothing awaiting identification.
    assert names(q="staph") == {"Staphylococcus epidermidis": (2, 1)}
    assert names(q="bacillus CEREUS") == {"Bacillus cereus": (1, 0)}
    assert names(q="nothing") == {}


def test_an_organism_lists_its_isolates_newest_first(world):
    start, end = year()
    staph = Organism("species", "staphylococcus", "epidermidis")
    found = flora.found_of(staph, Filters(), start, end)
    lots, em = world["lots"], world["monitoring"]
    assert {(source, pk) for _m, source, pk in found} == {
        ("monitoring", em["m1"].pk),
        ("monitoring", em["m2"].pk),
        ("lots", lots["l1"].pk),
    }
    assert [m for m, _s, _p in found] == sorted((m for m, _s, _p in found), reverse=True)
    assert found[-1][1:] == ("lots", lots["l1"].pk)
    corridor = flora.found_of(staph, Filters(area="Corridor"), start, end)
    assert [(s, p) for _m, s, p in corridor] == [("monitoring", em["m2"].pk)]
    pending = flora.found_of(Organism(flora.PENDING), Filters(), start, end)
    assert [(s, p) for _m, s, p in pending] == [("monitoring", em["m4"].pk)]
    assert flora.found_of(Organism(flora.PENDING), Filters(status="identified"), start, end) == []
    assert [p for _m, _s, p in flora.found_of(Organism("none"), Filters(), start, end)] == [
        em["m5"].pk
    ]


@pytest.mark.parametrize(
    "key",
    [
        "",
        "species",
        "species:Staphylococcus:epidermidis",
        "species:staph1:epidermidis",
        "genus:bacillus:cereus",
        "characterised:positive:",
        "characterised:blue:cocci",
        "none:x:",
        "pending::x",
        "other::",
        "species:a:b:c",
    ],
)
def test_an_organism_key_that_names_none_is_not_found(key):
    from django.http import Http404

    with pytest.raises(Http404):
        flora.parse(key)


def test_an_organism_key_round_trips():
    for organism in (
        Organism("species", "staphylococcus", "epidermidis"),
        Organism("genus", "bacillus"),
        Organism("characterised", "", "mould"),
        Organism("characterised", "negative", "rods"),
        Organism("none"),
        Organism(flora.PENDING),
    ):
        assert flora.parse(organism.key) == organism
    assert Organism("characterised", "", "mould").name == "Mould"
    assert Organism("genus", "bacillus").name == "Bacillus sp."


# The pages ------------------------------------------------------------------------------------


READERS = ("analyst", "reviewer", "quality", "auditor", "admin")


def test_every_reader_opens_the_flora_and_nobody_else(client, world, django_user_model):
    em = world["em"]
    for name in ("analyst", "reviewer", "author", "auditor", "admin"):
        response = login(client, em[name]).get(reverse("trending:flora"))
        assert response.status_code == 200, name
        assert b"Staphylococcus epidermidis" in response.content
    nobody = django_user_model.objects.create_user("syn_flora_nobody", password=PASSWORD)
    assert login(client, nobody).get(reverse("trending:flora")).status_code == 403
    key = Organism("species", "staphylococcus", "epidermidis").key
    organism = reverse("trending:flora_organism", args=[key])
    assert login(client, nobody).get(organism).status_code == 403
    client.logout()
    assert client.get(reverse("trending:flora")).status_code == 302
    assert client.get(organism).status_code == 302
    # Reading changes nothing.
    events = AuditEvent.objects.count()
    login(client, em["auditor"]).get(reverse("trending:flora"), {"export": "csv"})
    assert AuditEvent.objects.count() == events


def test_the_summary_page_shows_the_period_counts_and_links(client, world):
    em = world["em"]
    response = login(client, em["analyst"]).get(reverse("trending:flora"))
    page = response.content.decode()
    start, end = year()
    assert f"from {start.isoformat()} to {end.isoformat()}" in page
    assert "7 isolates of 3 organisms, 2 first found in this period" in page
    assert "New in this period" in page
    assert "Filling (Grade A)" in page
    tabs = [tab["label"] for tab in response.context["tabs"]]
    assert "Flora" in tabs and "Product review" not in tabs  # an analyst does not see it
    key = Organism("species", "staphylococcus", "epidermidis").key
    link = reverse("trending:flora_organism", args=[key])
    assert f'href="{link}?start={start.isoformat()}&amp;end={end.isoformat()}"' in page
    # Filters carry to the organism's page.
    page = client.get(reverse("trending:flora"), {"area": "Filling"}).content.decode()
    assert f"{link}?start={start.isoformat()}&amp;end={end.isoformat()}&amp;area=Filling" in page
    assert "Bacillus cereus" in page and "Gram-negative rods" not in page


def test_an_invalid_period_shows_nothing_and_says_why(client, world):
    em = world["em"]
    login(client, em["analyst"])
    today = timezone.localdate()
    response = client.get(
        reverse("trending:flora"), {"start": today.isoformat(), "end": "2020-01-01"}
    )
    assert response.status_code == 200
    assert "The period ends before it starts." in response.content.decode()
    assert response.context["rows"] == []
    response = client.get(reverse("trending:flora"), {"start": "2020-01-01", "end": "2024-01-01"})
    assert "Choose a period of at most 1,096 days." in response.content.decode()
    # An invalid period exports nothing: the page says why instead.
    response = client.get(
        reverse("trending:flora"), {"start": "2020-01-01", "end": "2024-01-01", "export": "csv"}
    )
    assert response["Content-Type"].startswith("text/html")
    # From alone runs a year from it, at most to today.
    month = (today - timedelta(days=30)).isoformat()
    response = client.get(reverse("trending:flora"), {"start": month})
    assert response.context["form"].period(today) == (today - timedelta(days=30), today)


def test_the_summary_exports_what_it_shows(client, world):
    em = world["em"]
    response = login(client, em["quality_analyst"]).get(
        reverse("trending:flora"), {"export": "csv", "source": "monitoring"}
    )
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    start, end = year()
    assert f"flora-{start.isoformat()}-{end.isoformat()}.csv" in response["Content-Disposition"]
    rows = list(csv.reader(io.StringIO(b"".join(response.streaming_content).decode())))
    assert rows[0][:3] == ["organism", "identified_to", "isolates"]
    found = {row[0]: row for row in rows[1:]}
    staph = found["Staphylococcus epidermidis"]
    assert staph[1:6] == ["Species", "2", "2", "0", "0"]
    assert staph[9] == "Corridor (Grade C); Filling (Grade A)"
    assert found["Bacillus cereus"][7] == "yes"
    assert "Gram-negative rods" not in found


def test_an_organism_page_lists_its_isolates_with_links(client, world):
    em, lots, monitoring_isolates = world["em"], world["lots"], world["monitoring"]
    key = Organism("species", "staphylococcus", "epidermidis").key
    url = reverse("trending:flora_organism", args=[key])
    response = login(client, em["reviewer"]).get(url)
    page = response.content.decode()
    assert response.context["page_title"] == "Staphylococcus epidermidis"
    assert "2 isolates of monitoring samples and 1 isolate of lots&#x27; tests" in page
    for isolate in (monitoring_isolates["m1"], monitoring_isolates["m2"]):
        assert reverse("monitoring:isolate_detail", args=[isolate.pk]) in page
    assert reverse("analytical:isolate_detail", args=[lots["l1"].pk]) in page
    assert reverse("analytical:isolate_detail", args=[lots["l2"].pk]) not in page
    assert "Filling (Grade A)" in page and "Synthetic powder" in page
    # Its breadcrumb goes back to the flora with the same filters.
    assert reverse("trending:flora") + "?start=" in page
    response = client.get(url, {"source": "lots", "export": "csv"})
    rows = list(csv.reader(io.StringIO(b"".join(response.streaming_content).decode())))
    assert [row[0] for row in rows[1:]] == [lots["l1"].identifier]
    assert rows[1][2:4] == ["lot test", lots["l1"].test.lot.number]
    assert rows[1][-1] == "identified"
    assert client.get(reverse("trending:flora_organism", args=["species:x1:y"])).status_code == 404
    pending = client.get(reverse("trending:flora_organism", args=[Organism(flora.PENDING).key]))
    assert pending.context["page_title"] == "Not identified yet"
    assert reverse("monitoring:isolate_detail", args=[monitoring_isolates["m4"].pk]) in (
        pending.content.decode()
    )


def test_an_isolate_page_counts_the_other_isolates_of_its_organism(client, world):
    em, lots, monitoring_isolates = world["em"], world["lots"], world["monitoring"]
    login(client, em["analyst"])
    key = Organism("species", "staphylococcus", "epidermidis").key
    link = reverse("trending:flora_organism", args=[key])
    page = client.get(
        reverse("monitoring:isolate_detail", args=[monitoring_isolates["m1"].pk])
    ).content.decode()
    assert "Same organism" in page
    assert "2 other isolates in the last 12 months" in page
    assert "1 of monitoring samples, 1 of lots&#x27; tests" in page
    assert f'href="{link}"' in page
    page = client.get(reverse("analytical:isolate_detail", args=[lots["l3"].pk])).content.decode()
    assert "No other isolate in the last 12 months" in page
    # Not identified, or not yet: no organism to look for.
    for isolate in (monitoring_isolates["m4"], monitoring_isolates["m5"]):
        page = client.get(reverse("monitoring:isolate_detail", args=[isolate.pk])).content
        assert b"Same organism" not in page


ORGANISM_FILTERS = ("source", "area", "classification", "material", "form", "status")


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"form": "cocci"},
        {"area": "Corridor"},
        {"classification": "Grade A"},
        {"material": "Synthetic powder"},
        {"source": "lots"},
        {"status": "awaiting_review"},
        {"status": "awaiting_identification"},
        {"q": "staph"},
        {"level": "species", "form": "spore_rods"},
    ],
)
def test_an_organism_page_lists_exactly_what_its_row_counts(world, values):
    """The organism's page, under the filters its link carries, lists the isolates its row on
    the summary counts, for every row."""
    start, end = year()
    filters = Filters(**values)
    carried = Filters(**{k: getattr(filters, k) for k in ORGANISM_FILTERS})
    rows = flora.summarize(filters, start, end).rows
    assert rows
    for row in rows:
        found = flora.found_of(row.organism, carried, start, end)
        assert len(found) == row.isolates, (values, row.organism.name)
        assert sum(1 for _m, s, _p in found if s == "monitoring") == row.monitoring
    if values == {"form": "cocci"}:
        # The capitals typed without a cell form are not cocci: one of three is left out.
        assert (
            by_name(flora.summarize(filters, start, end))["Staphylococcus epidermidis"].isolates
            == 2
        )


def test_names_with_spaces_dots_and_hyphens_reach_their_page(client, lab):
    em = lab["em"]
    point = em_point(em, "SYN-FL-B1", "Filling", "Grade B")
    subspecies = em_isolate(em, point, {**EPIDERMIDIS, "species": "aureus subsp. aureus"})
    hyphenated = em_isolate(
        em, point, {"level": "genus", "genus": "pseudo-synthetica", "method": "sequencing"}
    )
    login(client, em["analyst"])
    for isolate, name in (
        (subspecies, "Staphylococcus aureus subsp. aureus"),
        (hyphenated, "Pseudo-synthetica sp."),
    ):
        organism = flora.organism_of(isolate.identifications.get())
        assert organism.name == name
        url = reverse("trending:flora_organism", args=[organism.key])
        response = client.get(url)
        assert response.status_code == 200, url
        assert response.context["page_title"] == name
        assert reverse("monitoring:isolate_detail", args=[isolate.pk]) in response.content.decode()
        exported = client.get(url, {"export": "csv"})
        assert exported["Content-Disposition"].startswith('attachment; filename="flora-')
        assert " " not in exported["Content-Disposition"].split("filename=")[1]
        assert flora.parse(organism.key) == organism
    # A key ending in a line break names no organism.
    assert client.get("/trends/flora/genus:abc%0A:/").status_code == 404
    assert client.get("/trends/flora/genus:abc%0A:/", {"export": "csv"}).status_code == 404


@pytest.mark.parametrize(
    "query",
    [
        {"start": "0001-01-02", "end": "0001-01-05"},
        {"end": "9999-12-31"},
        {"start": "9999-06-01"},
    ],
)
def test_dates_out_of_range_are_refused_as_form_errors(client, lab, query):
    login(client, lab["em"]["analyst"])
    for url in (
        reverse("trending:flora"),
        reverse("trending:flora_organism", args=[Organism("genus", "bacillus").key]),
    ):
        response = client.get(url, query)
        assert response.status_code == 200
        assert "Enter a date from 1900-01-01 to 2999-12-31." in response.content.decode()
        assert response.context["rows"] == []
        exported = client.get(url, {**query, "export": "csv"})
        assert exported["Content-Type"].startswith("text/html")


def test_the_flora_sorts_and_reads_in_few_queries(client, world, django_assert_max_num_queries):
    start, end = year()
    rows = flora.summarize(Filters(), start, end).rows
    names = [r.organism.name for r in flora.sorted_rows(rows, "-organism")[0]]
    assert names == sorted(names, key=str.lower, reverse=True)
    firsts = [r.first for r in flora.sorted_rows(rows, "first")[0]]
    assert firsts == sorted(firsts)
    assert flora.sorted_rows(rows, "nonsense")[1] == "-isolates"
    login(client, world["em"]["reviewer"])
    key = Organism("species", "staphylococcus", "epidermidis").key
    organism = reverse("trending:flora_organism", args=[key])
    oldest = client.get(organism, {"sort": "found"}).context["rows"]
    newest = client.get(organism, {"sort": "-found"}).context["rows"]
    assert [r[0]["text"] for r in oldest] == [r[0]["text"] for r in reversed(newest)]
    # No query per row or per organism: the bound holds whatever the number of isolates.
    with django_assert_max_num_queries(40):
        client.get(reverse("trending:flora"))
    with django_assert_max_num_queries(40):
        client.get(organism)
    isolate = world["monitoring"]["m1"]
    with django_assert_max_num_queries(60):
        client.get(reverse("monitoring:isolate_detail", args=[isolate.pk]))
