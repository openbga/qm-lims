"""Admin role boundary for stability pages: read everything, mutate nothing without a role."""

from datetime import date, timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from laboratory.tests.access import check_boundary, make_user, route_names
from stability import services, urls
from stability.models import (
    Hold,
    NoProduction,
    ProductionFacts,
    Protocol,
    ProtocolCondition,
    ProtocolTimepoint,
    Pull,
    ReserveCustody,
    ReserveExamination,
    ReserveSample,
    RetentionObligation,
    ShelfLifeEvaluation,
    ShelfLifeStudy,
    StabilityReport,
    StorageExcursion,
    StorageLocation,
    Study,
    SummarySchedule,
)

from .helpers import (
    FALLING,
    PIN,
    approved_protocol,
    make_lot,
    specified_study,
    started_study,
    studies_with_results,
)
from .helpers import pulled as record_pulled

pytestmark = pytest.mark.django_db(transaction=True)

READ_ROUTES = {
    "stability:overview",
    "stability:enrolment",
    "stability:protocol_list",
    "stability:protocol_detail",
    "stability:study_list",
    "stability:study_detail",
    "stability:pull_list",
    "stability:pull_detail",
    "stability:reserve_list",
    "stability:reserve_detail",
    "stability:location_list",
    "stability:location_detail",
    "stability:excursion_list",
    "stability:excursion_detail",
    "stability:hold_list",
    "stability:hold_detail",
    "stability:shelf_life_list",
    "stability:shelf_life_detail",
    "stability:report_list",
    "stability:report_detail",
}
MUTATION_ROUTES = {
    "stability:production",
    "stability:no_production",
    "stability:protocol_new",
    "stability:condition_new",
    "stability:timepoint_new",
    "stability:protocol_approve",
    "stability:protocol_withdraw",
    "stability:study_new",
    "stability:study_close",
    "stability:pull_record",
    "stability:pull_evidence",
    "stability:pull_tests",
    "stability:pull_missed",
    "stability:pull_accept",
    "stability:reserve_new",
    "stability:reserve_move",
    "stability:reserve_withdraw",
    "stability:reserve_examine",
    "stability:reserve_dispose",
    "stability:reserve_plan",
    "stability:location_new",
    "stability:location_retire",
    "stability:excursion_new",
    "stability:excursion_end",
    "stability:excursion_conclude",
    "stability:excursion_withdraw",
    "stability:obligation_new",
    "stability:anchor_set",
    "stability:hold_new",
    "stability:hold_release",
    "stability:shelf_life_new",
    "stability:shelf_life_change",
    "stability:shelf_life_withdraw",
    "stability:shelf_life_conclude",
    "stability:summary_interval",
    "stability:report_sign",
    "stability:report_withdraw",
}
# Checked on their own: writing a report needs the study or protocol in the address, and the
# report's PDF is not a page.
OWN_ROUTES = {"stability:report_new", "stability:report_pdf"}
TRACKED = [
    ProductionFacts,
    NoProduction,
    Protocol,
    ProtocolCondition,
    ProtocolTimepoint,
    Study,
    Pull,
    ReserveSample,
    ReserveCustody,
    ReserveExamination,
    StorageLocation,
    StorageExcursion,
    RetentionObligation,
    Hold,
    ShelfLifeEvaluation,
    ShelfLifeStudy,
    StabilityReport,
    SummarySchedule,
]


def test_every_stability_route_is_classified_exactly_once():
    names = route_names(urls)
    assert READ_ROUTES | MUTATION_ROUTES | OWN_ROUTES == names
    assert not READ_ROUTES & MUTATION_ROUTES
    assert not (READ_ROUTES | MUTATION_ROUTES) & OWN_ROUTES


@pytest.fixture
def world(people, django_user_model):
    """Real records so every parameterised route resolves for an authorized user."""
    author = people["analyst"]
    draft = services.create_protocol(
        actor=author,
        code="DRAFT-P",
        title="Draft",
        product="X",
        document_ref="D",
        document_url="",
        test_profile_ref="",
        basis="B",
        reason="Draft",
    )
    condition = services.add_condition(
        actor=author,
        protocol=draft,
        label="Long-term",
        setpoint="S",
        temperature_c=None,
        humidity_pct=None,
        reason="Add",
    )
    services.add_timepoint(
        actor=author,
        protocol=draft,
        condition=condition,
        label="1m",
        interval_days=30,
        window_days=2,
        test_codes=["identity"],
        reason="Add",
    )
    draft.refresh_from_db()
    study = started_study(people, protocol=approved_protocol(people, code="LIVE-P"))
    pulls = {p.timepoint.interval_days: p for p in study.pulls.select_related("timepoint")}
    pulled = services.record_pull(
        actor=author,
        pull=pulls[100],
        pulled_on=pulls[100].due_date,
        quantity="5",
        quantity_unit="g",
        storage_location="Shelf",
        reason="Pull",
    )
    reserve = services.record_reserve(
        actor=author,
        lot=study.lot,
        identifier="RES-1",
        container_description="Package",
        storage_location="Cabinet",
        quantity="25",
        test_quantity="10",
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=pulled.pulled_on,
        reason="Reserve",
    )
    obligation = services.add_obligation(
        actor=author,
        lot=study.lot,
        reserve=reserve,
        anchor_kind="last_distribution",
        anchor_date=None,
        offset_months=24,
        basis="Basis",
        reason="Unknown anchor",
    )
    # A reserve in a registered location whose only obligation has run through: disposable.
    location = services.record_location(
        actor=author, code="CAB-1", name="Cabinet 1", condition="15-25 C", reason="Register"
    )
    other = services.record_location(
        actor=author, code="CAB-2", name="Cabinet 2", condition="15-25 C", reason="Register"
    )
    # An excursion still going on (its end can be recorded) and one that ended (reviewable).
    going, ended = (
        services.record_excursion(
            actor=author,
            location=where,
            started_at=timezone.now() - timedelta(hours=3),
            ended_at=end,
            parameter="temperature",
            extreme="27.5",
            description="Synthetic excursion",
            monitoring_system="Synthetic logger",
            monitoring_reference="LOG-1",
        )
        for where, end in ((location, None), (other, timezone.now() - timedelta(hours=1)))
    )
    disposable = services.record_reserve(
        actor=author,
        lot=study.lot,
        identifier="RES-2",
        container_description="Package",
        location=location,
        quantity="25",
        test_quantity="10",
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=pulled.pulled_on,
        reason="Reserve",
    )
    services.add_obligation(
        actor=author,
        lot=study.lot,
        reserve=disposable,
        anchor_kind="expiry",
        anchor_date=date(2020, 1, 1),
        offset_months=1,
        basis="Basis",
        reason="Run through",
    )
    hold = services.place_hold(
        actor=author, lot=make_lot(people, "HOLD-LOT"), kind="quality", reason="Review"
    )
    # A pull of a protocol that names a specification: its tests can be assigned.
    tested, config = specified_study(people)
    annual = approved_protocol(
        people,
        code="SYN-ANNUAL",
        material=config["material"],
        annual_batches=[{"type": "Bottle", "batches": 1}],
    )
    testable = record_pulled(people, tested)
    # A draft shelf-life evaluation of a study with accepted results: ready to conclude.
    (evaluated,), _ = studies_with_results(people, [FALLING[0]], config=config)
    evaluation = services.draft_shelf_life(
        actor=people["quality"],
        study=evaluated,
        condition="Long-term",
        test_code="assay",
        direction="decreases",
        purpose="Synthetic",
        reason="Draft",
    )
    # A report of the live study awaiting signature, written by quality.
    report = services.write_report(
        actor=people["quality"],
        kind="interim",
        study=study,
        protocol=None,
        conclusion="Synthetic conclusion.",
        reason="Synthetic interim report",
    )
    users = dict(people)
    for name, roles in {
        "admin_analyst": ["admin", "analyst"],
        "admin_quality": ["admin", "quality"],
        "admin_author": ["admin", "analyst", "quality"],
    }.items():
        users[name] = make_user(django_user_model, name, roles)
    return {
        "users": users,
        "line": [annual.pk, timezone.localdate().year, 1],
        "production_lot": tested.lot_id,
        "draft": draft,
        "study": study,
        "pulls": pulls,
        "pulled": pulled,
        "testable": testable,
        "reserve": reserve,
        "disposable": disposable,
        "location": location,
        "going": going,
        "ended": ended,
        "obligation": obligation,
        "hold": hold,
        "evaluation": evaluation,
        "report": report,
    }


def routes(world):
    draft, study, pulls = world["draft"], world["study"], world["pulls"]
    reads = [
        ("stability:enrolment", world["line"], None),
        ("stability:overview", [], None),
        ("stability:protocol_list", [], None),
        ("stability:protocol_detail", [draft.pk], None),
        ("stability:study_list", [], None),
        ("stability:study_detail", [study.pk], None),
        ("stability:pull_list", [], None),
        ("stability:pull_detail", [pulls[30].pk], None),
        ("stability:pull_detail", [world["pulled"].pk], None),
        ("stability:reserve_list", [], None),
        ("stability:reserve_detail", [world["reserve"].pk], None),
        ("stability:reserve_detail", [world["disposable"].pk], None),
        ("stability:location_list", [], None),
        ("stability:location_detail", [world["location"].pk], None),
        ("stability:excursion_list", [], None),
        ("stability:excursion_detail", [world["going"].pk], None),
        ("stability:excursion_detail", [world["ended"].pk], None),
        ("stability:hold_list", [], None),
        ("stability:hold_detail", [world["hold"].pk], None),
        ("stability:shelf_life_list", [], None),
        ("stability:shelf_life_detail", [world["evaluation"].pk], None),
        ("stability:report_list", [], None),
        ("stability:report_detail", [world["report"].pk], None),
    ]
    mutations = [
        ("stability:production", [world["production_lot"]], "quality"),
        ("stability:no_production", world["line"], "quality"),
        ("stability:protocol_new", [], "analyst"),
        ("stability:condition_new", [draft.pk], "analyst"),
        ("stability:timepoint_new", [draft.pk], "analyst"),
        ("stability:protocol_approve", [draft.pk], "quality"),
        ("stability:protocol_withdraw", [draft.pk], "analyst"),
        ("stability:study_new", [], "analyst"),
        ("stability:study_close", [study.pk], "quality"),
        ("stability:pull_record", [pulls[180].pk], "analyst"),
        ("stability:pull_evidence", [world["pulled"].pk], "analyst"),
        ("stability:pull_tests", [world["testable"].pk], "analyst"),
        ("stability:pull_missed", [pulls[30].pk], "analyst"),
        ("stability:pull_accept", [world["pulled"].pk], "reviewer"),
        ("stability:reserve_new", [], "analyst"),
        ("stability:reserve_move", [world["disposable"].pk], "analyst"),
        ("stability:reserve_withdraw", [world["disposable"].pk], "analyst"),
        ("stability:reserve_examine", [world["disposable"].pk], "analyst"),
        ("stability:reserve_dispose", [world["disposable"].pk], "quality"),
        ("stability:reserve_plan", [world["disposable"].pk], "quality"),
        ("stability:location_new", [], "analyst"),
        ("stability:location_retire", [world["location"].pk], "quality"),
        ("stability:excursion_new", [], "analyst"),
        ("stability:excursion_end", [world["going"].pk], "reviewer"),
        ("stability:excursion_conclude", [world["ended"].pk], "quality"),
        ("stability:excursion_withdraw", [world["ended"].pk], "quality"),
        ("stability:obligation_new", [], "analyst"),
        ("stability:anchor_set", [world["obligation"].pk], "analyst"),
        ("stability:hold_new", [], "reviewer"),
        ("stability:hold_release", [world["hold"].pk], "quality"),
        ("stability:shelf_life_new", [], "quality"),
        ("stability:shelf_life_change", [world["evaluation"].pk], "quality"),
        ("stability:shelf_life_withdraw", [world["evaluation"].pk], "quality"),
        ("stability:shelf_life_conclude", [world["evaluation"].pk], "quality2"),
        ("stability:summary_interval", [study.protocol_id], "quality"),
        ("stability:report_sign", [world["report"].pk], "quality2"),
        ("stability:report_withdraw", [world["report"].pk], "quality"),
    ]
    assert {n for n, _, _ in reads} == READ_ROUTES
    assert {n for n, _, _ in mutations} == MUTATION_ROUTES
    return reads, mutations


def test_admin_reads_every_page_and_cannot_reach_any_mutation(client, world):
    reads, mutations = routes(world)
    check_boundary(
        client,
        reads=reads,
        mutations=mutations,
        users=world["users"],
        admin_only=world["users"]["admin"],
        tracked=TRACKED,
    )


def test_admin_cannot_write_a_report_and_can_print_one(client, world):
    users, report = world["users"], world["report"]
    write = f"{reverse('stability:report_new')}?study={world['study'].pk}"
    client.force_login(users["quality"])
    assert client.get(write).status_code == 200
    client.force_login(users["admin"])
    assert client.get(write).status_code == 403
    probe = {"kind": "interim", "conclusion": "Admin attempt", "reason": "Admin attempt"}
    assert client.post(write, probe).status_code == 403
    assert StabilityReport.objects.count() == 1
    assert (
        f'href="{write}'
        not in client.get(
            reverse("stability:study_detail", args=[world["study"].pk])
        ).content.decode()
    )
    response = client.get(reverse("stability:report_pdf", args=[report.pk]))
    assert response.status_code == 200 and response.content.startswith(b"%PDF-")


def test_admin_with_a_role_keeps_exactly_that_roles_actions(client, world):
    users = world["users"]
    draft = world["draft"]
    detail = reverse("stability:protocol_detail", args=[draft.pk])
    approve = reverse("stability:protocol_approve", args=[draft.pk])
    release = reverse("stability:hold_release", args=[world["hold"].pk])
    hold_detail = reverse("stability:hold_detail", args=[world["hold"].pk])
    new_hold = reverse("stability:hold_new")

    client.force_login(users["admin"])
    assert f'href="{approve}' not in client.get(detail).content.decode()
    assert f'href="{release}' not in client.get(hold_detail).content.decode()
    assert f'href="{new_hold}' not in client.get(reverse("stability:hold_list")).content.decode()

    client.force_login(users["admin_quality"])
    assert f'href="{approve}' in client.get(detail).content.decode()
    assert client.get(approve).status_code == 200
    assert f'href="{release}' in client.get(hold_detail).content.decode()
    assert client.get(release).status_code == 200
    assert client.get(reverse("stability:protocol_new")).status_code == 200  # quality may author
    pull = reverse("stability:pull_record", args=[world["pulls"][180].pk])
    assert client.get(pull).status_code == 403  # recording a pull is analyst-only

    client.force_login(users["admin_analyst"])
    assert client.get(reverse("stability:protocol_new")).status_code == 200
    assert client.get(approve).status_code == 403  # analyst role cannot approve


def test_multi_role_admin_is_not_an_independence_bypass(client, world):
    author = world["users"]["admin_author"]  # admin + analyst + quality
    protocol = services.create_protocol(
        actor=author,
        code="OWN-P",
        title="Own",
        product="X",
        document_ref="D",
        document_url="",
        test_profile_ref="",
        basis="B",
        reason="Own draft",
    )
    condition = services.add_condition(
        actor=author,
        protocol=protocol,
        label="C",
        setpoint="S",
        temperature_c=None,
        humidity_pct=None,
        reason="Add",
    )
    services.add_timepoint(
        actor=author,
        protocol=protocol,
        condition=condition,
        label="1m",
        interval_days=30,
        window_days=2,
        test_codes=["identity"],
        reason="Add",
    )
    protocol.refresh_from_db()
    client.force_login(author)
    url = reverse("stability:protocol_approve", args=[protocol.pk])
    denied = client.get(url)
    assert denied.status_code == 403 and "authored" in denied.content.decode()
    posted = client.post(
        url,
        {
            "signature_username": author.username,
            "expected_revision": protocol.revision,
            "pin": PIN,
            "reason": "Self approval",
        },
    )
    assert posted.status_code == 403
    protocol.refresh_from_db()
    assert protocol.state == Protocol.State.DRAFT
    # Someone else's draft remains approvable by the same multi-role account.
    other = reverse("stability:protocol_approve", args=[world["draft"].pk])
    assert client.get(other).status_code == 200
