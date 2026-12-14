"""Check reported masses and assay A against the reviewed assay, then sign the review."""

from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone
from helpers import (
    browser_page,
    db_call,
    expect_form,
    field,
    login,
    pick,
    sign,
    submit_for_review,
    submit_signed,
)
from playwright.sync_api import expect
from test_contract_staged_journey import approved_laboratory
from test_mass_variation_journey import LABEL, MASSES, assay_reviewed, lot_under_test
from test_mass_variation_journey import world as world  # noqa: F401

from analytical.models import AnalyticalTest, Observation
from catalog import services as catalog
from catalog.models import Method
from core import stage_tests
from laboratory.models import ContractApproval, ContractUse


def reported_test(world):
    method = Method.objects.get(code="synthetic-mv-balance")
    limit = Decimal("15.0")
    catalog.add_test_line(
        actor=world["people"]["author"],
        revision=world["spec"],
        reason="Synthetic mass variation",
        code="uniformity",
        name="Uniformity of synthetic tablets",
        method=method,
        result_type="numeric",
        unit=LABEL,
        upper_limit=limit,
        reporting_decimals=1,
        replicates=10,
        replicate_limits=False,
        stages=stage_tests.preset(
            stage_tests.MASS_VARIATION, None, limit, LABEL, mass_unit="mg", assay="assay"
        ),
    )
    approved_laboratory({**world, "method": method})
    return lot_under_test(world)


@pytest.mark.django_db(transaction=True)
def test_reported_masses_require_the_reviewed_assay(live_server, world, artifacts):  # noqa: F811
    tests = reported_test(world)
    test, assay = tests["uniformity"], tests["assay"]
    people = world["people"]
    approval = ContractApproval.objects.get(method_code=test.spec.method.code)
    url = live_server.url + reverse("analytical:test_detail", args=[test.pk])
    form_url = reverse("analytical:contract_result", args=[test.pk])
    action = "Record contract laboratory result"
    correction = "Correct contract laboratory result"
    errors = []

    with browser_page() as page:
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, live_server, people["analyst"])
        page.goto(url)
        expect(page.get_by_role("link", name=action)).to_have_count(0)
        db_call(lambda: assay_reviewed(world, assay))
        page.reload()
        page.get_by_role("link", name=action).click()
        expect_form(page, form_url)
        dialog = page.locator("#vr-form-dialog.show")
        expect(dialog.get_by_text(f"{assay.label} assay 99.0 {LABEL}")).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        field(page, "Assay result A on the report").scroll_into_view_if_needed()
        expect(field(page, "Mass of unit 1")).to_be_visible()
        assert dialog.evaluate("element => element.scrollWidth <= innerWidth")
        page.screenshot(path=str(artifacts / "contract-mass-phone.png"))
        page.set_viewport_size({"width": 1280, "height": 900})
        pick(field(page, "Contract laboratory"), index=1)
        field(page, "Report number").fill("SYN-CLR-MV-003")
        field(page, "Date of the report").fill(timezone.localdate().isoformat())
        field(page, "Where the report is kept").fill("SYN-MV-DMS-003")
        field(page, "Assay result A on the report").fill("99.01")
        for index, mass in enumerate([*MASSES, "204.0"], start=1):
            field(page, f"Mass of unit {index}").fill(mass)
        assert submit_signed(page, action) == 422
        expect(
            dialog.get_by_text("The assay result on the report must match").first
        ).to_be_visible()
        assert db_call(lambda: Observation.objects.filter(test=test).count()) == 0
        expect(field(page, "Mass of unit 10")).to_have_value("204.0")
        field(page, "Assay result A on the report").fill("99.00")
        assert submit_signed(page, action) == 302
        expect(page.get_by_text("Contract laboratory result recorded.").first).to_be_visible()
        expect(page.get_by_text("Mass (mg)", exact=True)).to_be_visible()
        report_assay = page.get_by_text("Assay result A on the report:").locator("..")
        expect(report_assay).to_contain_text(f"99.00 {LABEL}")
        expect(report_assay.get_by_role("link", name=assay.label)).to_have_attribute(
            "href", reverse("analytical:test_detail", args=[assay.pk])
        )
        expect(page.get_by_text(f"Content 97.0 {LABEL}").first).to_be_visible()

        page.locator(".vr-page-actions").get_by_role("button", name="More").click()
        page.get_by_role("link", name=correction).click()
        expect_form(page, form_url)
        expect(field(page, "Assay result A on the report")).to_have_value("99.00")
        field(page, "Mass of unit 10").fill("204.00")
        field(page, "Reason for correction").fill("Preserve the precision on the report")
        assert submit_signed(page, correction) == 302
        expect(
            page.get_by_text("Contract laboratory result corrected", exact=False).first
        ).to_be_visible()
        submit_for_review(page, "Units and assay transcribed")
        expect(page.get_by_text("Awaiting review", exact=True)).to_be_visible()
        page.get_by_role("button", name="Sign out", exact=True).click()

        reviewer = people["reviewer"]
        login(page, live_server, reviewer)
        page.goto(url)
        page.get_by_role("link", name="Sign review", exact=True).click()
        expect_form(page, reverse("analytical:test_review", args=[test.pk]))
        expect(dialog.get_by_text(f"{assay.label} assay 99.0 {LABEL}")).to_be_visible()
        expect(dialog.get_by_text(f"assay result A 99.00 {LABEL} ({assay.label})")).to_be_visible()
        assert sign(page, reviewer.username, "Sign and review", "Original report checked") == 302
        expect(page.get_by_text("Reviewed · conforms", exact=True)).to_be_visible()
        page.screenshot(path=str(artifacts / "contract-mass-reviewed.png"), full_page=True)
        for view, pk in (
            ("laboratory:contract_laboratory_detail", approval.laboratory_id),
            ("laboratory:contract_approval_detail", approval.pk),
        ):
            page.goto(live_server.url + reverse(view, args=[pk]))
            expect(page.get_by_text("A correction adds a row if it adds units")).to_be_visible()
            expect(page.get_by_text("SYN-CLR-MV-003", exact=True)).to_be_visible()
    assert errors == []
    assert ContractUse.objects.get(approval=approval).report_number == "SYN-CLR-MV-003"
    result = AnalyticalTest.objects.get(pk=test.pk)
    assert result.reportable_text == "5.0" and result.assay_result["test"] == assay.pk
    assert result.contract_source()["assay"]["reported"] == "99.00"
    assert result.observations.count() == 20
