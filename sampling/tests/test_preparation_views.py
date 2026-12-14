"""Source-specific preparation forms and immutable corrections in the sampling pages."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from sampling import aliquots
from sampling.models import SamplePreparation

from .test_aliquots import received, reject, take  # noqa: F401
from .test_preparations import record
from .test_sample_receipt import lot_revision
from .test_services import ready  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def data(received):  # noqa: F811
    return received


def url(name, item):
    return reverse(f"sampling:{name}", args=[item.pk])


def fields(data, **overrides):
    return {
        "expected_revision": lot_revision(data["lot"]),
        "prepared_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
        "procedure": "SYN-PREP-23",
        "procedure_version": "2.1",
        "work": "Marked the reference face.",
        "reason": "Synthetic inspection",
        **overrides,
    }


def test_source_is_set_by_the_record_and_errors_keep_the_entry(client, people, data):
    source = data["sample"]
    first, other = take(people, data), take(people, data)
    client.force_login(people["analyst"])
    new = url("aliquot_prepare", first)
    assert new in client.get(url("aliquot_detail", first)).content.decode()
    entry = client.get(new)
    assert entry.status_code == 200
    assert entry.context["form"].initial["expected_revision"] == lot_revision(data["lot"])
    assert first.identifier in entry.content.decode()
    assert other.identifier not in entry.content.decode()
    early = timezone.localtime() - timedelta(minutes=10)
    wrong = client.post(new, fields(data, prepared_at=early.strftime("%Y-%m-%dT%H:%M")))
    assert wrong.status_code == 422 and "precedes" in wrong.content.decode()
    assert "SYN-PREP-23" in wrong.content.decode() and not SamplePreparation.objects.exists()
    payload = fields(
        data,
        aliquot_id=other.pk,
        prepared_by=people["dual"].pk,
        sample=source.pk + 1,
        work="Marked <left> face.",
    )
    response = client.post(new, payload)
    item = SamplePreparation.objects.get()
    assert response.status_code == 302 and response.url == url("preparation_detail", item)
    assert item.sample == source and item.aliquot == first and item.prepared_by == people["analyst"]
    html = client.get(response.url).content.decode()
    assert "Marked &lt;left&gt; face." in html and "Marked <left> face." not in html
    assert "Sample preparation recorded" in html
    assert url("sample_detail", source) in html and url("aliquot_detail", first) in html
    for record_url in (url("sample_detail", source), url("aliquot_detail", first)):
        body = client.get(record_url).content.decode()
        assert "Preparations" in body and response.url in body and "SYN-PREP-23" in body
    assert response.url not in client.get(url("aliquot_detail", other)).content.decode()
    assert (
        url("aliquot_withdraw", first)
        not in client.get(url("aliquot_detail", first)).content.decode()
    )
    replay = client.post(new, payload)
    assert replay.status_code == 422 and "The lot changed." in replay.content.decode()
    assert SamplePreparation.objects.count() == 1


def test_change_links_and_stale_forms(client, people, data):
    source = data["sample"]
    client.force_login(people["analyst"])
    new = url("sample_prepare", source)
    assert new in client.get(url("sample_detail", source)).content.decode()
    done = client.post(new, fields(data))
    original = SamplePreparation.objects.get()
    assert done.url == url("preparation_detail", original)
    assert original.aliquot is None
    correct, withdraw = url("preparation_correct", original), url("preparation_withdraw", original)
    body = client.get(done.url).content.decode()
    assert correct in body and withdraw in body
    change = client.get(correct)
    assert change.context["form"].initial["work"] == original.work
    assert not change.context["form"]["reason"].value()
    unchanged = client.post(correct, fields(data, prepared_at=original.prepared_at.isoformat()))
    assert (
        unchanged.status_code == 422 and "Change a preparation detail" in unchanged.content.decode()
    )
    done = client.post(
        correct,
        fields(
            data,
            prepared_at=original.prepared_at.isoformat(),
            procedure_version="2.2",
            reason="Wrong version",
        ),
    )
    current = SamplePreparation.objects.get(corrects=original)
    assert done.url == url("preparation_detail", current)
    assert current.procedure_version == "2.2"
    assert url("preparation_detail", original) in client.get(done.url).content.decode()
    earlier = client.get(url("preparation_detail", original)).content.decode()
    assert "Superseded" in earlier and done.url in earlier and correct not in earlier
    stale = client.post(withdraw, fields(data), follow=True)
    assert "already corrected" in stale.content.decode()
    assert SamplePreparation.objects.count() == 2
    wrong = client.post(url("preparation_withdraw", current), fields(data, reason=""))
    assert wrong.status_code == 422
    ends = client.post(
        url("preparation_withdraw", current),
        fields(data, reason="Entered twice", procedure_version="forged"),
        follow=True,
    )
    latest = SamplePreparation.objects.get(corrects=current)
    assert latest.withdrawn and latest.procedure_version == current.procedure_version
    html = ends.content.decode()
    assert "Withdrawn" in html and "Entered twice" in html
    assert url("preparation_correct", latest) not in html
    assert url("preparation_withdraw", latest) not in html
    assert url("preparation_detail", current) in html


def test_access_to_the_record_does_not_grant_mutation_rights(
    client, people, data, django_user_model
):
    item = record(people["analyst"], data)
    aliquot = take(people, data)
    detail = url("preparation_detail", item)
    pages = [
        url("sample_prepare", data["sample"]),
        url("aliquot_prepare", aliquot),
        url("preparation_correct", item),
        url("preparation_withdraw", item),
    ]
    for path in [detail, *pages]:
        assert client.get(path).status_code == 302
    client.force_login(
        django_user_model.objects.create_user("synthetic_unassigned", is_superuser=True)
    )
    assert client.get(detail).status_code == 403
    for role in ("auditor", "reviewer", "admin", "approver"):
        client.force_login(people[role])
        response = client.get(detail)
        assert response.status_code == 200
        assert item.work in response.content.decode()
        for path in pages:
            assert path not in response.content.decode()
            assert client.get(path).status_code == 403
            assert client.post(path, fields(data)).status_code == 403
    assert SamplePreparation.objects.count() == 1


def test_ended_material_and_decided_lots_do_not_offer_new_preparations(client, people, data):
    item = record(people["analyst"], data)
    aliquot = take(people, data)
    aliquots.use_up_aliquot(actor=people["analyst"], aliquot=aliquot, reason="Synthetic use")
    client.force_login(people["analyst"])
    ended = url("aliquot_prepare", aliquot)
    assert ended not in client.get(url("aliquot_detail", aliquot)).content.decode()
    assert "used up" in client.post(ended, fields(data), follow=True).content.decode()
    reject(people, data["lot"])
    for path in (
        url("sample_prepare", data["sample"]),
        url("preparation_correct", item),
        url("preparation_withdraw", item),
    ):
        assert client.get(path).status_code == 302
        assert client.post(path, fields(data)).status_code == 302
    detail = client.get(url("preparation_detail", item)).content.decode()
    assert item.work in detail and url("preparation_correct", item) not in detail
    assert SamplePreparation.objects.count() == 1


def test_the_minute_control_preserves_original_seconds_on_other_changes(client, people, data):
    client.force_login(people["analyst"])
    item = record(people["analyst"], data)
    original = {
        "prepared_at": timezone.localtime(item.prepared_at).strftime("%Y-%m-%dT%H:%M"),
        "procedure": item.procedure,
        "procedure_version": item.procedure_version,
        "work": item.work,
        "reason": "Synthetic verification",
        "expected_revision": lot_revision(data["lot"]),
    }
    path = url("preparation_correct", item)
    assert client.post(path, {}).status_code == 422
    response = client.post(path, original)
    assert (
        response.status_code == 422 and "Change a preparation detail" in response.content.decode()
    )
    assert SamplePreparation.objects.count() == 1
    response = client.post(path, {**original, "procedure_version": "5"})
    assert response.status_code == 302
    corrected = SamplePreparation.objects.get(corrects=item)
    assert corrected.prepared_at == item.prepared_at and corrected.procedure_version == "5"
