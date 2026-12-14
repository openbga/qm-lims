"""Batch reference layouts are independent. The current role determines the actions."""

import pytest
from django.urls import reverse

from manufacturing import services
from tests.test_preferences import page_prefs, post

from .conftest import EVIDENCE

pytestmark = pytest.mark.django_db


def test_batch_grids_keep_separate_preferences_and_only_current_actions(client, people, batch):
    quality = people["quality"]
    client.force_login(quality)
    detail = reverse("manufacturing:detail", args=[batch.pk])
    before = client.get(detail).content.decode()
    assert 'data-vr-columns-for="manufacturing.materials"' in before
    assert 'data-vr-columns-for="manufacturing.shipments"' not in before
    services.record_link(
        actor=quality, batch=batch, shipment="SYN-OUT", expected_revision=1, **EVIDENCE
    )
    layouts = {
        "grid:manufacturing.materials:v1": {
            "order": ["lot", "status", "document", "recorded", "actions"],
            "hidden": ["recorded"],
        },
        "grid:manufacturing.shipments:v1": {
            "order": ["shipment", "recorded", "document", "actions"],
            "hidden": ["document"],
        },
    }
    for key, value in layouts.items():
        assert post(client, key, value).status_code == 204
    assert page_prefs(client) == layouts

    def check_columns(can_record):
        response = client.get(detail, {"lots-per_page": 50, "shipments-per_page": 100})
        html = response.content.decode()
        for name, identifier in (("material", "lot"), ("shipment", "shipment")):
            grid = f"manufacturing.{name}s"
            assert html.count(f'data-vr-grid="{grid}"') == 1
            assert html.count(f'data-vr-columns-for="{grid}"') == 1
            columns = response.context[f"{name}_columns"]
            assert columns[0].key == identifier and columns[0].locked
            assert [c.key for c in columns[1:] if c.locked] == (["actions"] if can_record else [])
        assert html.count('data-vr-col="actions"') == (2 if can_record else 0)
        assert ("Correct reference" in html) == can_record
        assert ("Withdraw link" in html) == can_record
        assert response.context["materials"].paginator.per_page == 50
        assert response.context["shipments"].paginator.per_page == 100
        assert response.context["history"].paginator.per_page == 25

    check_columns(True)
    # Saved layouts can still mention actions after this person changes roles.
    quality.groups.set(people["auditor"].groups.all())
    check_columns(False)
    assert page_prefs(client) == layouts
    client.force_login(people["reviewer"])
    assert page_prefs(client) == {}
    check_columns(False)
