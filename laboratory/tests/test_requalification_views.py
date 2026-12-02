"""Pages of a lot's requalification: the record page's section, notice and actions, recording
the evidence, the signed approval, the withdrawal and the list filter (synthetic data only)."""

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from laboratory import services
from laboratory.models import ReagentLot, Requalification

from .helpers import PIN, make_reagent, make_solution, qualify_analyst
from .test_requalification import approve, expired_lot, record

pytestmark = pytest.mark.django_db(transaction=True)


def today():
    return timezone.localdate()


def requalify_values(lot, days=180, **overrides):
    return {
        "tested_on": today().isoformat(),
        "procedure": "SOP-RS-012 v3",
        "evidence": "Assay 99.6 % against PRS-7 (limit 98.0–102.0 %); worksheet WS-2026-118.",
        "new_last_use_on": (today() + timedelta(days=days)).isoformat(),
        "expected_revision": ReagentLot.objects.get(pk=lot.pk).revision,
        **overrides,
    }


def sign(client, requalification, user, *, pin=PIN, lot_revision=None):
    requalification = Requalification.objects.get(pk=requalification.pk)
    return client.post(
        reverse("laboratory:requalification_approve", args=[requalification.pk]),
        {
            "signature_username": user.username,
            "expected_revision": requalification.revision,
            "lot_revision": lot_revision or requalification.lot.revision,
            "pin": pin,
            "reason": "Evidence meets SOP-RS-012",
        },
    )


def test_an_expired_lot_offers_its_requalification_first_and_records_it(client, people):
    lot = expired_lot(people)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    requalify = reverse("laboratory:reagent_requalify", args=[lot.pk])
    client.force_login(people["analyst"])
    page = client.get(detail).content.decode()
    assert "Requalifications" in page and "No requalification is recorded." in page
    assert f'<a class="btn btn-primary" href="{requalify}">Record requalification</a>' in page
    form = client.get(requalify).content.decode()
    assert "New last day of use" in form and "Procedure" in form and "Evidence" in form
    assert f"its expiry date is {lot.expiry_date.isoformat()}" in form
    refused = client.post(requalify, requalify_values(lot, days=-5))
    assert refused.status_code == 422
    assert "a requalification sets a later day" in refused.content.decode()
    assert not Requalification.objects.exists()
    response = client.post(requalify, requalify_values(lot))
    assert response.status_code == 302 and response.url == detail
    requalification = Requalification.objects.get()
    page = client.get(detail).content.decode()
    assert "Awaiting approval" in page and "SOP-RS-012 v3" in page
    assert "awaits approval by a quality person who did not record it" in page
    # The recorder cannot approve; a second requalification is not offered while one waits.
    assert reverse("laboratory:requalification_approve", args=[requalification.pk]) not in page
    assert requalify not in page
    assert reverse("laboratory:requalification_withdraw", args=[requalification.pk]) in page


def test_only_analysts_and_quality_open_the_recording_page(client, people):
    lot = make_reagent(people, "RG-ROLE")
    requalify = reverse("laboratory:reagent_requalify", args=[lot.pk])
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    for who in ("reviewer", "auditor"):
        client.force_login(people[who])
        assert client.get(requalify).status_code == 403
        assert requalify not in client.get(detail).content.decode()
    client.force_login(people["quality"])
    assert client.get(requalify).status_code == 200
    # Not offered for a prepared solution, which has no Requalifications section either.
    solution = make_solution(people, "WS-PAGE", parent=lot)
    page = client.get(reverse("laboratory:reagent_detail", args=[solution.pk])).content.decode()
    assert reverse("laboratory:reagent_requalify", args=[solution.pk]) not in page
    assert "Requalifications" not in page


def test_quality_approves_on_the_signing_page_and_the_lot_shows_the_new_day(client, people):
    lot = expired_lot(people)
    old_day = lot.last_use_on
    requalification = record(people, lot)
    url = reverse("laboratory:requalification_approve", args=[requalification.pk])
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    client.force_login(people["quality"])
    page = client.get(detail).content.decode()
    assert f'<a class="btn btn-primary" href="{url}">Approve requalification</a>' in page
    signing = client.get(url).content.decode()
    assert "requalified" in signing and "SOP-RS-012" in signing
    assert "worksheet WS-2026-118" in signing and old_day.isoformat() in signing
    wrong = sign(client, requalification, people["quality"], pin="00000000")
    assert wrong.status_code == 422
    assert Requalification.objects.get().state == Requalification.State.PROPOSED
    response = sign(client, requalification, people["quality"])
    assert response.status_code == 302 and response.url == detail
    lot = ReagentLot.objects.get(pk=lot.pk)
    assert lot.last_use_on == today() + timedelta(days=180)
    page = client.get(detail).content.decode()
    assert f"requalified on {today().isoformat()}" in page
    assert "Approved" in page and f"the last day of use was {old_day.isoformat()}" in page
    assert "Expired" not in page
    assert f"Requalification of {lot.identifier} to" in page  # the signature, named


def test_the_recorder_and_non_quality_roles_are_refused_the_signing_page(client, people):
    lot = expired_lot(people)
    requalification = record(people, lot, who="quality2")
    url = reverse("laboratory:requalification_approve", args=[requalification.pk])
    client.force_login(people["quality2"])
    denied = client.get(url)
    assert denied.status_code == 403
    assert "you cannot approve it" in denied.content.decode()
    assert sign(client, requalification, people["quality2"]).status_code == 403
    for who in ("analyst", "reviewer", "auditor"):
        client.force_login(people[who])
        assert client.get(url).status_code == 403
    # A page opened before the lot changed is refused, and nothing is signed.
    client.force_login(people["quality"])
    stale = sign(client, requalification, people["quality"], lot_revision=lot.revision - 1)
    assert stale.status_code == 422 and "lot changed" in stale.content.decode()
    assert Requalification.objects.get().state == Requalification.State.PROPOSED
    # Once decided, the page says so.
    approve(people, requalification)
    after = client.get(url)
    assert after.status_code == 403 and "no longer awaits approval" in after.content.decode()


def test_a_requalification_is_withdrawn_with_a_reason(client, people):
    lot = expired_lot(people)
    requalification = record(people, lot)
    url = reverse("laboratory:requalification_withdraw", args=[requalification.pk])
    client.force_login(people["analyst2"])
    assert client.get(url).status_code == 403
    refused = client.post(
        url, {"reason": "Not mine", "expected_revision": requalification.revision}
    )
    assert refused.status_code == 403
    client.force_login(people["reviewer"])
    assert client.get(url).status_code == 403
    client.force_login(people["analyst"])
    empty = client.post(url, {"reason": "", "expected_revision": requalification.revision})
    assert empty.status_code == 422
    done = client.post(url, {"reason": "Wrong lot", "expected_revision": requalification.revision})
    assert done.status_code == 302
    assert Requalification.objects.get().state == Requalification.State.WITHDRAWN
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "Withdrawn" in page and "Wrong lot" in page
    assert reverse("laboratory:reagent_requalify", args=[lot.pk]) in page


def test_the_list_filters_lots_with_a_requalification_awaiting_approval(client, people):
    waiting = expired_lot(people, "STD-WAIT")
    record(people, waiting)
    other = make_reagent(people, "RG-OTHER")
    client.force_login(people["quality"])
    page = client.get(
        reverse("laboratory:reagent_list"), {"status": "requalification"}
    ).content.decode()
    assert "Requalification awaiting approval" in page
    assert "STD-WAIT" in page and other.identifier not in page


def test_a_withdrawal_after_the_approval_is_refused(client, people):
    lot = expired_lot(people)
    requalification = record(people, lot)
    approve(people, requalification)
    client.force_login(people["quality"])
    response = client.post(
        reverse("laboratory:requalification_withdraw", args=[requalification.pk]),
        {"reason": "Too late", "expected_revision": 2},
    )
    assert response.status_code == 422
    assert "no longer awaits approval" in response.content.decode()
    with pytest.raises(ValidationError, match="no longer awaits approval"):
        services.withdraw_requalification(
            actor=people["quality"],
            requalification=requalification,
            expected_revision=2,
            reason="Too late",
        )


def test_a_requalification_that_can_no_longer_be_approved_is_not_offered(
    client, people, monkeypatch
):
    lot = expired_lot(people)
    requalification = record(people, lot, days=0)
    url = reverse("laboratory:requalification_approve", args=[requalification.pk])
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    tomorrow = today() + timedelta(days=1)
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: tomorrow)
    client.force_login(people["quality"])
    page = client.get(detail).content.decode()
    assert url not in page and "cannot be approved" in page
    assert reverse("laboratory:requalification_withdraw", args=[requalification.pk]) in page
    denied = client.get(url)
    assert denied.status_code == 403
    assert "This requalification cannot be approved" in denied.content.decode()


def test_a_rejected_used_lot_offers_its_assessment_not_a_requalification(client, people):
    lot = make_reagent(people, "RG-USED-PAGE", kind="reference_standard")
    qualify_analyst(people, people["analyst"])
    services.authorize_use(
        actor=people["analyst"],
        context_type="quality.sample",
        context_id=3,
        activity="HPLC-ASSAY",
        reagents=[lot],
        reason="Assay run",
    )
    requalification = record(people, lot)
    lot = ReagentLot.objects.get(pk=lot.pk)
    services.reject_used_reagent(
        actor=people["quality"],
        pin=PIN,
        reagent=lot,
        expected_revision=lot.revision,
        reason="Found degraded",
    )
    client.force_login(people["quality2"])
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assessment = reverse("impact:new") + f"?reagent_lot={lot.pk}"
    assert f'<a class="btn btn-primary" href="{assessment}">Assess impact</a>' in page
    assert reverse("laboratory:requalification_approve", args=[requalification.pk]) not in page
    assert "Withdrawn" in page and "The lot was rejected." in page
