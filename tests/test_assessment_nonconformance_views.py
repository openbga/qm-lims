"""Pages of an impact assessment's nonconformance: offered at the start, shown and recorded or
corrected from the record, and asked for at the conclusion of an assessment that found a record
affected (synthetic data only)."""

import pytest
from django.urls import reverse

from impact.models import Assessment
from nonconformances import services as nonconformances
from tests.test_impact_assessment import DECISION, begin, decide_all, fresh
from tests.test_impact_assessment_views import signed, text, today
from tests.test_impact_assessment_views import world as world  # noqa: F401  (fixture)

pytestmark = pytest.mark.django_db(transaction=True)

FIELDS = {
    "nonconformance_system": "Synthetic QMS",
    "nonconformance_number": "NC-SYN-0400",
    "nonconformance_link": "https://qms.example.invalid/nc/400",
}


def test_the_start_offers_the_nonconformance(client, world):
    people = world["people"]
    client.force_login(people["author"])
    page = client.get(reverse("impact:new")).content.decode()
    assert "<legend>Nonconformance</legend>" in page and "nonconformance_number" in page
    response = client.post(
        reverse("impact:new"),
        {
            "cause": "equipment",
            "equipment": world["balance"].pk,
            "title": "Synthetic balance drift",
            "description": "Synthetic: found at the weekly check.",
            "found_on": today().isoformat(),
            "period_from": today().isoformat(),
            "period_until": today().isoformat(),
            **FIELDS,
        },
    )
    assert response.status_code == 302
    assessment = Assessment.objects.get()
    row = nonconformances.current(assessment)
    assert (row.step, row.number, row.recorded_by) == ("start", "NC-SYN-0400", people["author"])
    detail = text(client.get(reverse("impact:detail", args=[assessment.pk])))
    assert "Synthetic QMS · NC-SYN-0400" in detail
    assert "Correct nonconformance" in detail


def test_quality_records_it_from_the_record_and_the_conclusion_asks_for_it(client, world):
    people = world["people"]
    assessment = begin(world)
    detail = reverse("impact:detail", args=[assessment.pk])
    record = reverse("impact:nonconformance", args=[assessment.pk])
    conclude = reverse("impact:conclude", args=[assessment.pk])
    client.force_login(people["reviewer"])
    page = client.get(detail).content.decode()
    assert "None recorded" in text(client.get(detail)) and record not in page
    assert client.get(record).status_code == 403
    client.force_login(people["author"])
    assert record in client.get(detail).content.decode()

    decide_all(world, assessment, decision=DECISION.AFFECTED, follow_up="Retest")
    client.force_login(people["approver"])
    form = client.get(conclude).content.decode()
    assert "nonconformance_number" in form and "no_nonconformance_reason" in form
    revision = fresh(assessment).revision
    refused = client.post(conclude, signed(people["approver"], expected_revision=revision))
    assert refused.status_code == 422 and "found a record affected" in refused.content.decode()
    assert fresh(assessment).state == "open"

    # Recorded from the record, it is shown on the conclusion instead of its fields.
    client.force_login(people["author"])
    done = client.post(record, {**FIELDS, "expected_revision": revision})
    assert done.status_code == 302
    client.force_login(people["approver"])
    form = client.get(conclude).content.decode()
    assert "NC-SYN-0400" in form and "nonconformance_number" not in form
    stale = client.post(conclude, signed(people["approver"], expected_revision=revision))
    assert stale.status_code == 422 and fresh(assessment).state == "open"
    assert "Record changed" in stale.content.decode()  # opened before the reference
    signed_now = client.post(
        conclude, signed(people["approver"], expected_revision=fresh(assessment).revision)
    )
    assert signed_now.status_code == 302
    concluded = fresh(assessment)
    assert concluded.state == "concluded"
    assert concluded.evidence["nonconformance"]["number"] == "NC-SYN-0400"
    body = text(client.get(detail))
    assert "kept by the signed conclusion" in body
    client.force_login(people["author"])
    assert "Correct nonconformance" not in client.get(detail).content.decode()
    assert client.get(record).status_code == 302  # back to the record: no longer open


def test_the_reason_none_is_needed_is_shown_once_concluded(client, world):
    people = world["people"]
    assessment = begin(world)
    decide_all(world, assessment, decision=DECISION.AFFECTED, follow_up="Retest")
    client.force_login(people["approver"])
    response = client.post(
        reverse("impact:conclude", args=[assessment.pk]),
        signed(
            people["approver"],
            expected_revision=fresh(assessment).revision,
            no_nonconformance_reason="Synthetic: covered by the site's NC-SYN-0000",
        ),
    )
    assert response.status_code == 302
    body = text(client.get(reverse("impact:detail", args=[assessment.pk])))
    assert "None needed, as signed with the conclusion" in body
    assert "Synthetic: covered by the site's NC-SYN-0000" in body


def test_only_quality_records_an_assessment_s_nonconformance(client, world, django_user_model):
    from django.contrib.auth.models import Group

    assessment = begin(world)
    record = reverse("impact:nonconformance", args=[assessment.pk])
    data = {**FIELDS, "expected_revision": fresh(assessment).revision}
    refused = [world["people"]["reviewer"]]
    for name, roles in {"nc_auditor": ["auditor"], "nc_admin": ["admin"]}.items():
        user = django_user_model.objects.create_user(username=name, password="synthetic-pass-2026")
        user.groups.add(*[Group.objects.get_or_create(name=role)[0] for role in roles])
        refused.append(user)
    for user in refused:
        client.force_login(user)
        assert client.get(record).status_code == 403, user.username
        assert client.post(record, data).status_code == 403, user.username
    assert nonconformances.current(assessment) is None
