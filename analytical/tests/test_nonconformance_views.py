"""Pages of an investigation's nonconformance: the panel on the investigation, the page that
records or corrects it, and the fields the escalation and the conclusion offer (synthetic
data only)."""

import pytest
from django.urls import reverse

from analytical import services
from core.models import AuditEvent, ElectronicSignature, PINCredential
from nonconformances import services as nonconformances
from nonconformances.services import Reference

from .conftest import PIN, fresh, login
from .test_nonconformance import investigate

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]

FIELDS = {
    "nonconformance_system": "Synthetic QMS",
    "nonconformance_number": "NC-SYN-0300",
    "nonconformance_link": "https://qms.example.invalid/nc/300",
}


def urls(investigation):
    return {
        name: reverse(f"analytical:{name}", args=[investigation.pk])
        for name in ("investigation_detail", "investigation_nonconformance", "escalate", "conclude")
    }


def test_the_investigation_page_shows_the_nonconformance_and_who_may_record_it(
    client, people, assigned
):
    investigation = investigate(people, assigned)
    page = urls(investigation)
    login(client, people["analyst"])
    body = client.get(page["investigation_detail"]).content.decode()
    assert "No nonconformance is recorded" in body
    assert page["investigation_nonconformance"] not in body
    assert client.get(page["investigation_nonconformance"]).status_code == 403
    login(client, people["reviewer"])
    body = client.get(page["investigation_detail"]).content.decode()
    assert page["investigation_nonconformance"] in body and "Record nonconformance" in body

    # A link that is not a web address is refused on its field and nothing is recorded.
    refused = client.post(
        page["investigation_nonconformance"],
        {
            **FIELDS,
            "nonconformance_link": "javascript:alert(1)",
            "expected_revision": investigation.revision,
        },
    )
    assert refused.status_code == 422 and nonconformances.current(investigation) is None
    assert "starts with https://" in refused.content.decode()

    done = client.post(
        page["investigation_nonconformance"],
        {**FIELDS, "expected_revision": investigation.revision},
    )
    assert done.status_code == 302
    body = client.get(page["investigation_detail"]).content.decode()
    assert "NC-SYN-0300" in body and "Correct nonconformance" in body
    assert 'href="https://qms.example.invalid/nc/300" rel="noopener noreferrer"' in body
    assert "nonconformance.recorded" in AuditEvent.objects.values_list("action", flat=True)

    # Correcting asks for a reason; a stale page is refused.
    form = client.get(page["investigation_nonconformance"]).content.decode()
    assert "Reason for the correction" in form and 'value="NC-SYN-0300"' in form
    stale = client.post(
        page["investigation_nonconformance"],
        {
            **FIELDS,
            "nonconformance_number": "NC-SYN-0301",
            "reason": "Typo",
            "expected_revision": 1,
        },
    )
    assert stale.status_code == 422 and "Record changed" in stale.content.decode()
    assert nonconformances.current(investigation).number == "NC-SYN-0300"


def test_the_escalation_offers_the_nonconformance_until_one_is_recorded(client, people, assigned):
    investigation = investigate(people, assigned)
    page = urls(investigation)
    login(client, people["reviewer"])
    assert "nonconformance_number" in client.get(page["escalate"]).content.decode()
    done = client.post(
        page["escalate"],
        {
            **FIELDS,
            "reason": "Full-scale investigation",
            "expected_revision": investigation.revision,
        },
    )
    assert done.status_code == 302
    row = nonconformances.current(investigation)
    assert (row.step, row.number) == ("escalation", "NC-SYN-0300")


def test_the_conclusion_asks_for_a_nonconformance_or_a_reason_before_the_signature(
    client, people, assigned
):
    investigation = investigate(people, assigned)
    page = urls(investigation)
    login(client, people["quality2"])
    form = client.get(page["conclude"]).content.decode()
    assert "nonconformance_number" in form and "no_nonconformance_reason" in form
    signing = {
        "outcome": "confirmed",
        "assignable_cause": "",
        "reason": "Confirmed out of specification",
        "pin": PIN,
        "signature_username": "quality2",
        "expected_revision": investigation.revision,
    }
    refused = client.post(page["conclude"], signing)
    assert refused.status_code == 422
    assert "concluded with its nonconformance" in refused.content.decode()
    both = client.post(page["conclude"], {**signing, **FIELDS, "no_nonconformance_reason": "No"})
    assert both.status_code == 422 and "not both" in both.content.decode()
    assert fresh(investigation).is_open
    assert not ElectronicSignature.objects.filter(object_type="analytical.investigation").exists()
    assert PINCredential.objects.get(user=people["quality2"]).failures == 0

    done = client.post(page["conclude"], {**signing, **FIELDS})
    assert done.status_code == 302
    closed = fresh(investigation)
    assert closed.phase == "closed" and closed.nonconformance["number"] == "NC-SYN-0300"
    body = client.get(page["investigation_detail"]).content.decode()
    assert "Kept by the signed conclusion" in body
    assert page["investigation_nonconformance"] not in body
    follow = client.get(page["investigation_nonconformance"], follow=True)
    assert "This investigation is closed." in follow.content.decode()


def test_a_recorded_nonconformance_is_shown_on_the_conclusion_instead_of_its_fields(
    client, people, assigned
):
    investigation = investigate(people, assigned)
    services.record_nonconformance(
        actor=people["reviewer"],
        investigation=investigation,
        expected_revision=investigation.revision,
        entered=Reference("Synthetic QMS", "NC-SYN-0310"),
    )
    login(client, people["quality2"])
    form = client.get(urls(investigation)["conclude"]).content.decode()
    assert "NC-SYN-0310" in form and "nonconformance_number" not in form
