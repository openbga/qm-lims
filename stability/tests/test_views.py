"""HTTP behaviour for stability pages: queues, filters, role boundaries and signing."""

import re
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent
from stability import services
from stability.models import Hold, Pull, RetentionObligation

from .helpers import PIN, approved_protocol, make_lot, sample_with_result, started_study

pytestmark = pytest.mark.django_db(transaction=True)


def sign_post(client, url, user, revision, **extra):
    data = {
        "signature_username": user.username,
        "expected_revision": revision,
        "pin": PIN,
        "reason": "Checked",
    }
    data.update(extra)
    return client.post(url, data)


def test_pull_queue_filters_match_window_boundaries(client, people):
    study = started_study(people)  # pulls due at day 30 (overdue), 100 (due now), 180 (upcoming)
    client.force_login(people["analyst"])
    url = reverse("stability:pull_list")
    expected = {"overdue": "30 days", "due": "100 days", "upcoming": "180 days"}
    for key, label in expected.items():
        body = client.get(url, {"status": key}).content.decode()
        assert label in body, key
        for other_key, other in expected.items():
            if other_key != key:
                assert other not in body, (key, other)
        assert "Showing <strong>1–1</strong>" in body
    assert study.pulls.count() == 3
    assert client.get(url, {"status": "bogus"}).status_code == 200
    assert client.get(url, {"sort": "-due"}).status_code == 200


def test_a_terminated_studys_unpulled_pulls_are_not_due(client, people):
    """Closing a study ends its schedule (its pulls take no more work): its scheduled pulls are
    not Overdue, Due now or Upcoming in the pull list, the overview, the study page or the
    dashboard, and no Mark missed is offered for them."""
    from quality.dashboard import gates

    study = started_study(people)  # pulls at day 30 (overdue), 100 (due now), 180 (upcoming)
    study.refresh_from_db()
    services.close_study(
        actor=people["quality2"],
        pin=PIN,
        study=study,
        expected_revision=study.revision,
        outcome="terminated",
        reason="Synthetic early termination",
    )
    client.force_login(people["analyst"])
    url = reverse("stability:pull_list")
    for key in ("overdue", "due", "upcoming", "pulled"):
        page = client.get(url, {"status": key})
        assert page.context["page_obj"].paginator.count == 0, key
    # Row statuses only (the Status filter's options name every status).
    every = re.sub(r"<select.*?</select>", "", client.get(url).content.decode(), flags=re.S)
    assert "Overdue" not in every and "Due now" not in every and "Terminated" in every
    overview = client.get(reverse("stability:overview")).content.decode()
    assert "Pulls overdue" in overview
    counts = {queue.label: queue.count for queue in gates()}
    assert counts["Pulls overdue"] == counts["Pulls due now"] == 0
    detail = client.get(reverse("stability:study_detail", args=[study.pk])).content.decode()
    assert "Overdue" not in detail and "Mark missed" not in detail


def test_every_overview_count_equals_the_rows_it_opens(client, people):
    from tests.overview_counts import assert_counts_open_their_rows

    started_study(people)  # pulls overdue, due now and upcoming
    closed = started_study(people, identifier="STB-002", lot=make_lot(people, "SYN-STB-LOT-2"))
    closed.refresh_from_db()
    services.close_study(
        actor=people["quality2"],
        pin=PIN,
        study=closed,
        expected_revision=closed.revision,
        outcome="terminated",
        reason="Synthetic early termination",
    )
    lot = make_lot(people, "SYN-STB-RES-1")
    reserve = services.record_reserve(
        actor=people["quality"],
        lot=lot,
        reason="Reserve",
        identifier="RES-OVERVIEW",
        container_description="Package",
        storage_location="Cabinet",
        quantity="5",
        test_quantity="10",
        quantity_unit="g",
        minimum_multiple=2,
        retained_on=timezone.localdate(),
    )
    for anchor_date in (None, None, timezone.localdate()):  # two unknown anchors, one reserve
        services.add_obligation(
            actor=people["quality"],
            lot=lot,
            reserve=reserve,
            reason="Retention",
            anchor_kind="last_distribution",
            anchor_date=anchor_date,
            offset_months=12,
            basis="Synthetic basis",
        )
    for role in ("analyst", "quality", "auditor"):
        client.force_login(people[role])
        counts = assert_counts_open_their_rows(client, reverse("stability:overview"))
        assert counts["Pulls overdue"] == counts["Pulls due now"] == 1  # the active study only
        assert counts["Retention anchors not yet known"] == 1  # one reserve
        assert counts["Reserves below minimum quantity"] == 1


def test_overview_counts_and_role_boundaries(client, people):
    started_study(people)
    client.force_login(people["auditor"])
    html = client.get(reverse("stability:overview")).content.decode()
    assert "Pulls overdue" in html and "?status=overdue" in html
    for name in ("protocol_new", "study_new", "reserve_new", "hold_new"):
        assert client.get(reverse(f"stability:{name}")).status_code == 403, name
    client.force_login(people["admin"])
    assert client.get(reverse("stability:study_list")).status_code == 200
    assert client.get(reverse("stability:hold_new")).status_code == 403


def test_empty_and_filtered_empty_states(client, people):
    client.force_login(people["quality"])
    url = reverse("stability:protocol_list")
    assert "No records yet" in client.get(url).content.decode()
    approved_protocol(people)
    assert "Nothing matches these filters" in client.get(url, {"q": "zzz"}).content.decode()


def test_protocol_approval_page_flow(client, people):
    protocol = services.create_protocol(
        actor=people["analyst"],
        code="P1",
        title="T",
        product="X",
        document_ref="D",
        document_url="",
        test_profile_ref="",
        basis="B",
        reason="Draft",
    )
    condition = services.add_condition(
        actor=people["analyst"],
        protocol=protocol,
        label="C",
        setpoint="S",
        temperature_c=None,
        humidity_pct=None,
        reason="Add",
    )
    services.add_timepoint(
        actor=people["analyst"],
        protocol=protocol,
        condition=condition,
        label="1m",
        interval_days=30,
        window_days=2,
        test_codes=["assay"],
        reason="Add",
    )
    protocol.refresh_from_db()
    url = reverse("stability:protocol_approve", args=[protocol.pk])
    people["analyst"].groups.add(people["quality"].groups.get())
    client.force_login(people["analyst"])
    denied = client.get(url)
    assert denied.status_code == 403 and 'type="password"' not in denied.content.decode()
    client.force_login(people["quality"])
    page = client.get(url).content.decode()
    assert "Sign and approve" in page and "Signature PIN" in page and "Signing username" in page
    wrong = sign_post(client, url, people["quality"], protocol.revision, signature_username="other")
    assert wrong.status_code == 422
    bad_pin = sign_post(client, url, people["quality"], protocol.revision, pin="11111111")
    assert bad_pin.status_code == 422 and "11111111" not in bad_pin.content.decode()
    ok = sign_post(client, url, people["quality"], protocol.revision)
    assert ok.status_code == 302
    detail = client.get(reverse("stability:protocol_detail", args=[protocol.pk])).content.decode()
    assert "Approved" in detail and "Signatures" in detail and "approved" in detail


def test_hold_flow_and_release_denials(client, people):
    lot = make_lot(people)
    client.force_login(people["reviewer"])
    url = reverse("stability:hold_new")
    bad = client.post(url, {"lot": lot.pk, "kind": "legal", "reason": ""})
    assert bad.status_code == 422
    created = client.post(url, {"lot": lot.pk, "kind": "legal", "reason": "Matter 7"})
    hold = Hold.objects.get()
    assert created.status_code == 302 and hold.placed_by == people["reviewer"]
    detail = reverse("stability:hold_detail", args=[hold.pk])
    assert "QC disposition and disposal" in client.get(detail).content.decode()
    release = reverse("stability:hold_release", args=[hold.pk])
    assert client.get(release).status_code == 403  # reviewers hold no quality authority
    people["reviewer"].groups.add(people["quality"].groups.get())
    placed_by_self = client.get(release)
    assert placed_by_self.status_code == 403 and "cannot release" in placed_by_self.content.decode()
    client.force_login(people["quality"])
    assert sign_post(client, release, people["quality"], hold.revision).status_code == 302
    hold.refresh_from_db()
    assert hold.state == "released"


def test_pull_recording_form_enforces_window_and_preserves_input(client, people):
    study = started_study(people)
    pull = study.pulls.get(timepoint__interval_days=30)
    client.force_login(people["analyst"])
    url = reverse("stability:pull_record", args=[pull.pk])
    data = {
        "pulled_on": pull.due_date.isoformat(),
        "quantity": "5",
        "quantity_unit": "g",
        "storage_location": "Synthetic shelf",
        "reason": "Pull",
    }
    from django.utils import timezone

    late = client.post(url, {**data, "pulled_on": timezone.localdate().isoformat()})
    assert late.status_code == 422
    assert "outside its window" in late.content.decode()
    assert 'value="Synthetic shelf"' in late.content.decode()
    assert client.post(url, data).status_code == 302
    pull.refresh_from_db()
    assert pull.state == Pull.State.PULLED


def test_reserve_and_obligation_pages(client, people):
    lot = make_lot(people)
    location = services.record_location(
        actor=people["analyst"], code="CAB", name="Cabinet", condition="15-25 C", reason="New"
    )
    client.force_login(people["analyst"])
    created = client.post(
        reverse("stability:reserve_new"),
        {
            "identifier": "RES-9",
            "lot": lot.pk,
            "container_description": "Package",
            "location": location.pk,
            "examination": "yearly",
            "quantity": "25",
            "test_quantity": "10",
            "quantity_unit": "g",
            "minimum_multiple": "2",
            "retained_on": "2026-01-02",
            "reason": "Reserve",
        },
    )
    assert created.status_code == 302
    from stability.models import ReserveSample

    reserve = ReserveSample.objects.get()
    detail = reverse("stability:reserve_detail", args=[reserve.pk])
    page = client.get(detail).content.decode()
    assert "applicability is unresolved" in page and "Disposal readiness" in page
    add = client.post(
        reverse("stability:obligation_new") + f"?reserve={reserve.pk}",
        {
            "anchor_kind": "last_distribution",
            "offset_months": "24",
            "basis": "Basis",
            "reason": "Unknown anchor",
        },
    )
    assert add.status_code == 302
    assert "Set anchor" in client.get(detail).content.decode()


# --- Follow-up regressions -------------------------------------------------------------------


def test_chamber_choices_list_only_equipment_fit_now_and_the_save_still_checks(client, people):
    from laboratory.models import Equipment
    from laboratory.services import take_out_of_service
    from laboratory.tests.helpers import make_equipment

    study = started_study(people)
    pull = study.pulls.get(timepoint__interval_days=100)
    fit = make_equipment(people, "CH-FIT")
    make_equipment(people, "CH-UNCAL", ready=False)
    client.force_login(people["analyst"])
    url = reverse("stability:pull_record", args=[pull.pk])
    page = client.get(url).content.decode()
    assert "CH-FIT" in page and "CH-UNCAL" not in page
    data = {
        "pulled_on": timezone.localdate().isoformat(),
        "quantity": "5",
        "quantity_unit": "g",
        "storage_location": "Shelf",
        "chamber": fit.pk,
        "reason": "Pull",
    }
    # Fitness changes after the form was opened: the submitted choice is refused, nothing saved.
    take_out_of_service(actor=people["reviewer"], equipment=fit, reason="Drift found")
    assert Equipment.objects.get(pk=fit.pk).state == "out_of_service"
    refused = client.post(url, data)
    assert refused.status_code == 422
    pull.refresh_from_db()
    assert pull.state == Pull.State.SCHEDULED and pull.chamber_id is None


def test_condition_and_timepoint_pages_confirm_success(client, people):
    protocol = services.create_protocol(
        actor=people["analyst"],
        code="MSG",
        title="T",
        product="X",
        document_ref="D",
        document_url="",
        test_profile_ref="",
        basis="B",
        reason="Draft",
    )
    client.force_login(people["analyst"])
    added = client.post(
        reverse("stability:condition_new", args=[protocol.pk]),
        {"label": "Long-term", "setpoint": "S", "reason": "Add"},
        follow=True,
    )
    assert "Condition added to the draft protocol." in added.content.decode()
    condition = protocol.conditions.get()
    timepoint = client.post(
        reverse("stability:timepoint_new", args=[protocol.pk]),
        {
            "condition": condition.pk,
            "label": "1m",
            "interval_days": 30,
            "window_days": 2,
            "test_codes": "identity",
            "reason": "Add",
        },
        follow=True,
    )
    assert "Timepoint added to the draft protocol." in timepoint.content.decode()


def test_hold_on_a_released_lot_is_intentional_and_leaves_the_lot_row_untouched(client, people):
    from quality.models import Lot
    from stability import gates

    lot = make_lot(people)
    Lot.objects.filter(pk=lot.pk).update(state="released")
    released = Lot.objects.get(pk=lot.pk)
    client.force_login(people["quality"])
    created = client.post(
        reverse("stability:hold_new"),
        {
            "lot": lot.pk,
            "kind": "regulatory",
            "reference": "REV-1",
            "reason": "Post-release review",
        },
    )
    assert created.status_code == 302
    hold = Hold.objects.get()
    after = Lot.objects.get(pk=lot.pk)
    # The released lot (and the evidence frozen at release) is not rewritten by the hold.
    assert (after.state, after.revision) == (released.state, released.revision)
    assert gates.lot_blockers(after) and "Post-release review" in gates.lot_blockers(after)[0]
    assert gates.lot_hold_evidence(after)["holds"][0]["state"] == "active"
    page = client.get(reverse("stability:hold_detail", args=[hold.pk])).content.decode()
    assert "QC disposition and disposal" in page
    release = reverse("stability:hold_release", args=[hold.pk])
    people["quality2"].groups.add(people["quality"].groups.get())
    client.force_login(people["quality2"])
    assert sign_post(client, release, people["quality2"], hold.revision).status_code == 302
    final = Lot.objects.get(pk=lot.pk)
    assert (final.state, final.revision) == (released.state, released.revision)
    assert not gates.lot_blockers(final)


def test_time_zero_must_not_be_in_the_future_but_released_and_historical_lots_are_fine(
    client, people
):
    from django.db import DatabaseError, transaction

    from quality.models import Lot
    from stability.models import Study

    lot = make_lot(people)
    Lot.objects.filter(pk=lot.pk).update(state="released")
    released = Lot.objects.get(pk=lot.pk)
    protocol = approved_protocol(people)
    today = timezone.localdate()

    def start(identifier, start_date, lot_row=released):
        return services.start_study(
            actor=people["analyst"],
            identifier=identifier,
            protocol=protocol,
            lot=lot_row,
            container_closure=identifier,
            start_date=start_date,
            reason="Study start",
        )

    with pytest.raises(ValidationError, match="cannot be in the future"):
        start("STB-FUTURE", today + timedelta(days=1))
    assert not Study.objects.filter(identifier="STB-FUTURE").exists()
    assert not AuditEvent.objects.filter(action="study.started").exists()
    # Today and historical time zero (even before the lot reached the laboratory) are accepted,
    # on a released lot: neither lot state nor receipt date is compared.
    todays = start("STB-TODAY", today)
    historical = start("STB-HISTORY", today - timedelta(days=900))
    assert {p.due_date for p in todays.pulls.all()} == {
        today + timedelta(days=d) for d in (30, 100, 180)
    }
    assert historical.state == "active"
    for change in (
        lambda: Study.objects.filter(pk=todays.pk).update(start_date=today - timedelta(days=5)),
        lambda: todays.pulls.update(due_date=today),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
    # The page gives the same feedback and keeps the other entries.
    client.force_login(people["analyst"])
    data = {
        "identifier": "STB-FORM",
        "protocol": protocol.pk,
        "lot": lot.pk,
        "container_closure": "Form container",
        "start_date": (today + timedelta(days=2)).isoformat(),
        "reason": "Planned",
    }
    refused = client.post(reverse("stability:study_new"), data)
    assert refused.status_code == 422
    body = refused.content.decode()
    assert "cannot be in the future" in body and 'value="Form container"' in body
    ok = client.post(reverse("stability:study_new"), {**data, "start_date": today.isoformat()})
    assert ok.status_code == 302 and Study.objects.filter(identifier="STB-FORM").exists()


def test_malformed_reserve_query_is_not_found(client, people):
    client.force_login(people["quality"])
    for name in ("hold_new", "obligation_new"):
        for value in ("abc", "1.5", "-1", "٣", "9" * 30, "9" * 5000):
            response = client.get(reverse(f"stability:{name}"), {"reserve": value})
            assert response.status_code == 404, (name, value)


def test_schedule_outside_calendar_is_a_form_error(client, people):
    protocol = approved_protocol(people, intervals=(0,), window=5)
    lot = make_lot(people)
    client.force_login(people["analyst"])
    response = client.post(
        reverse("stability:study_new"),
        {
            "identifier": "STB-OLD",
            "protocol": protocol.pk,
            "lot": lot.pk,
            "container_closure": "Synthetic container",
            "start_date": "0001-01-01",
            "reason": "Synthetic",
        },
    )
    assert response.status_code == 422
    assert "supported calendar range" in response.content.decode()
    assert not Pull.objects.exists()
    assert client.get(reverse("stability:pull_list")).status_code == 200


def test_retention_date_outside_calendar_is_a_form_error(client, people):
    lot = make_lot(people)
    client.force_login(people["analyst"])
    for anchor, months in (("2026-01-01", "2000000000"), ("9999-12-01", "1")):
        response = client.post(
            reverse("stability:obligation_new"),
            {
                "lot": lot.pk,
                "anchor_kind": "expiry",
                "anchor_date": anchor,
                "offset_months": months,
                "basis": "Synthetic basis",
                "reason": "Synthetic",
            },
        )
        assert response.status_code == 422, (anchor, months)
        assert "supported calendar" in response.content.decode()
    assert not RetentionObligation.objects.exists()
    pending = services.add_obligation(
        actor=people["analyst"],
        lot=lot,
        anchor_kind="last_distribution",
        offset_months=12,
        basis="Synthetic basis",
        reason="Synthetic",
    )
    response = client.post(
        reverse("stability:anchor_set", args=[pending.pk]),
        {"anchor_date": "9999-06-01", "reason": "Synthetic"},
    )
    assert response.status_code == 422
    pending.refresh_from_db()
    assert pending.anchor_date is None


def test_accept_page_refuses_a_test_data_author_holding_reviewer_role(client, people):
    study = started_study(people)
    pull = services.record_pull(
        actor=people["analyst"],
        pull=study.pulls.get(timepoint__interval_days=100),
        pulled_on=timezone.localdate(),
        quantity="10",
        quantity_unit="g",
        storage_location="Synthetic cabinet",
        reason="Synthetic pull",
    )
    sample = sample_with_result(people, study)  # analyst2 authors the test data
    pull = services.attach_pull_evidence(
        actor=people["analyst"], pull=pull, sample_reference=sample.reference, reason="Linked"
    )
    author = people["analyst2"]
    author.groups.add(people["reviewer"].groups.get())
    client.force_login(author)
    detail = client.get(reverse("stability:pull_detail", args=[pull.pk])).content.decode()
    assert "Accept pull" not in detail
    url = reverse("stability:pull_accept", args=[pull.pk])
    page = client.get(url)
    assert page.status_code == 403 and "produced test data" in page.content.decode()
    response = sign_post(client, url, author, pull.revision)
    assert response.status_code == 403
    pull.refresh_from_db()
    assert pull.state == "pulled"


def test_accept_page_refuses_an_earlier_evidence_recorder(client, people):
    study = started_study(people)
    pull = services.record_pull(
        actor=people["analyst"],
        pull=study.pulls.get(timepoint__interval_days=100),
        pulled_on=timezone.localdate(),
        quantity="10",
        quantity_unit="g",
        storage_location="Synthetic cabinet",
        reason="Synthetic pull",
    )
    first = people["analyst2"]
    first.groups.add(people["reviewer"].groups.get())
    for actor in (first, people["analyst"]):  # identical references re-linked by another analyst
        pull = services.attach_pull_evidence(
            actor=actor, pull=pull, external_sample_ref="EXT-1", evidence_ref="EVID-1", reason="L"
        )
    client.force_login(first)
    detail = client.get(reverse("stability:pull_detail", args=[pull.pk])).content.decode()
    assert "Accept pull" not in detail
    url = reverse("stability:pull_accept", args=[pull.pk])
    assert client.get(url).status_code == 403
    assert sign_post(client, url, first, pull.revision).status_code == 403
    pull.refresh_from_db()
    assert pull.state == "pulled"


def test_oversized_protocol_preselection_is_ignored(client, people):
    client.force_login(people["analyst"])
    response = client.get(reverse("stability:study_new"), {"protocol": "9" * 5000})
    assert response.status_code == 200


def test_study_record_shows_the_pull_schedule_by_condition_and_time_point(client, people):
    study = started_study(people)  # pulls due at day 30 (overdue), 100 (due now), 180 (upcoming)
    client.force_login(people["auditor"])
    body = client.get(reverse("stability:study_detail", args=[study.pk])).content.decode()
    assert "Pull schedule" in body
    for pull in study.pulls.all():
        assert reverse("stability:pull_detail", args=[pull.pk]) in body
        assert pull.timepoint.label in body and pull.due_date.isoformat() in body
    # Every cell is the same status label in its tone; no cell is filled.
    assert "vr-due-now" not in body
    assert 'data-tone="warning"' in body and "</svg>Due now</span>" in body
    assert "</svg>Overdue</span>" in body and "</svg>Upcoming</span>" in body


def test_pull_labels_match_the_filter_and_the_study_shows_its_next_pull(client, people):
    study = started_study(people)  # pulls due at day 30 (overdue), 100 (due now), 180 (upcoming)
    client.force_login(people["auditor"])
    listed = client.get(reverse("stability:pull_list")).content.decode()
    assert "</svg>Due now</span>" in listed and "</svg>Due</span>" not in listed
    record = client.get(reverse("stability:study_detail", args=[study.pk])).content.decode()
    first = min(study.pulls.all(), key=lambda pull: pull.due_date)
    assert "Next pull" in record
    due = first.due_date.isoformat()
    # Overdue: the critical fact, the filled pill with the pull and its due date under it.
    assert f'due <time datetime="{due}">{due}</time></small>' in record
    assert "</svg>Overdue</span>" in record
    pull = study.pulls.get(timepoint__interval_days=100)
    detail = client.get(reverse("stability:pull_detail", args=[pull.pk])).content.decode()
    assert detail.index(">Due<") < detail.index(">Study<")  # Due and Window come first


def test_reserve_list_shows_retain_through_and_active_holds(client, people):
    lot = make_lot(people)
    reserve = services.record_reserve(
        actor=people["quality"],
        lot=lot,
        reason="Reserve",
        identifier="RES-RT",
        container_description="Package",
        storage_location="Cabinet",
        quantity="25",
        test_quantity="10",
        quantity_unit="g",
        minimum_multiple=2,
        retained_on=timezone.localdate(),
    )
    for months in (12, 24):
        services.add_obligation(
            actor=people["quality"],
            lot=lot,
            reserve=reserve,
            reason="Retention",
            anchor_kind="last_distribution",
            anchor_date=timezone.localdate(),
            offset_months=months,
            basis="Synthetic basis",
        )
    client.force_login(people["auditor"])
    url = reverse("stability:reserve_list")
    latest = max(o.retain_until for o in reserve.obligations.all())
    page = client.get(url).content.decode()
    assert latest.isoformat() in page and 'data-tone="hold"' not in page
    services.place_hold(
        actor=people["quality"], lot=lot, kind="quality", reason="Synthetic hold", reserve=reserve
    )
    page = client.get(url).content.decode()
    assert 'data-tone="hold"' in page and ">Active<" in page


def test_an_analyst_who_is_also_a_reviewer_is_offered_acceptance_once_the_tests_are_done(
    client, people, django_user_model
):
    from django.contrib.auth.models import Group

    from .helpers import assign, pulled, reviewed, specified_study

    study, _ = specified_study(people)
    pull = pulled(people, study)
    tests = assign(people, pull)
    both = django_user_model.objects.create_user("analyst_reviewer", password="synthetic-pass-2026")
    both.groups.add(*Group.objects.filter(name__in=["analyst", "reviewer"]))
    client.force_login(both)  # analyst and reviewer who authored nothing on this pull
    url = reverse("stability:pull_detail", args=[pull.pk])
    accept_url = reverse("stability:pull_accept", args=[pull.pk])
    assert accept_url not in client.get(url).content.decode()  # tests still open
    for test in tests:
        reviewed(people, test)
    page = client.get(url).content.decode()
    assert f'class="btn btn-primary" href="{accept_url}"' in page
    header = page[page.index('class="vr-page-actions"') :].split("</div>", 1)[0]
    assert header.count("btn-primary") == 1
