"""Large, live list totals use the chosen format without rewriting evidence or identifiers."""

from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.urls import reverse
from django.utils import timezone

from catalog.tests.factories import person
from core.models import ElectronicSignature
from laboratory.models import ContractApproval, ContractUse
from laboratory.tests.conftest import people as lab_people  # noqa: F401
from laboratory.tests.helpers import approve_contract_laboratory, make_contract_laboratory
from laboratory.tests.test_contract import sign
from quality.models import SupplierResultAcceptance
from reporting.models import CertificateCheck
from tests.test_certificate_checks import report, world  # noqa: F401
from tests.test_supplier_reliance import accepted_lot, build_reliance_world, revoke
from validation.models import ReviewFinding
from validation.services import MAX_FILES
from validation.tests.test_periodic_reviews import conclude, open_review
from validation.tests.test_rehearsals import attach, rehearse

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def group_counts(settings):
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"


def page(client, name, *args):
    response = client.get(reverse(name, args=args))
    assert response.status_code == 200
    return response.content.decode()


def test_open_finding_count_keeps_the_original_link_and_signed_evidence(client):
    reviewer = person("synthetic-auditor", "auditor")
    review = open_review(
        reviewer, kind="system", period_end=timezone.localdate() - timedelta(days=1)
    )
    ReviewFinding.objects.bulk_create(
        ReviewFinding(
            review=review,
            number=i,
            description=f"SYN-{i}",
            action="Synthetic review",
            recorded_by=reviewer,
        )
        for i in range(1, 1002)
    )
    client.force_login(reviewer)
    html = page(client, "validation:review_list")
    href = reverse("validation:review_detail", args=[review.pk])
    assert "1.001" in html and f'href="{href}"' in html

    concluded = conclude(review, reviewer, outcome="findings")
    signed = list(ElectronicSignature.objects.values())
    assert signed and len(concluded.evidence["findings"]) == 1001
    for html in (
        page(client, "validation:review_list"),
        page(client, "validation:review_detail", review.pk),
    ):
        assert "Concluded: 1.001 actions open" in html
    assert ElectronicSignature.objects.count() == len(signed)
    assert list(ElectronicSignature.objects.values()) == signed
    frozen = concluded.evidence
    concluded.refresh_from_db()
    assert concluded.evidence == frozen


def test_a_capped_file_count_stays_the_same_in_both_formats(
    client,
    lab_people,  # noqa: F811
    settings,
):
    admin = lab_people["admin"]
    exercise = rehearse(admin)
    for i in range(MAX_FILES):
        attach(admin, exercise, str(i).encode(), name=f"SYN-{i}.json")
    with pytest.raises(ValidationError, match=f"at most {MAX_FILES} files"):
        attach(admin, exercise, b"1234")
    client.force_login(lab_people["auditor"])
    href = reverse("validation:rehearsal_detail", args=[exercise.pk])
    for style in ("plain", "grouped-comma"):
        settings.DISPLAY_NUMBER_FORMAT = style
        html = page(client, "validation:rehearsal_list")
        assert f">{MAX_FILES}<" in html and f'href="{href}"' in html


def test_contract_list_and_latest_totals_leave_revocation_facts_alone(
    client,
    lab_people,  # noqa: F811
):
    lab = make_contract_laboratory(lab_people)
    approval = approve_contract_laboratory(lab_people, lab, method_code="SYN-1234")
    ContractApproval.objects.bulk_create(
        ContractApproval(
            laboratory=lab,
            method_code=f"SYN-{i}",
            evidence_ref=f"REF-{i}",
            valid_from=approval.valid_from,
            valid_until=approval.valid_until,
            recorded_by=lab_people["quality"],
        )
        for i in range(1001)
    )
    ContractUse.objects.bulk_create(
        ContractUse(
            approval=approval,
            context_type="analytical.analyticaltest",
            context_id=str(i),
            method_code=approval.method_code,
            report_number=f"REF-{i}",
            report_date=timezone.localdate(),
            used_by=lab_people["analyst"],
        )
        for i in range(1002)
    )
    client.force_login(lab_people["quality"])
    assert "1.001" in page(client, "laboratory:contract_laboratory_list")
    signing = page(client, "laboratory:contract_approval_revoke", approval.pk)
    assert "1002" in signing and "1.002" not in signing
    sign(lab_people, approval, approve=False, who="quality")
    for name, pk in (("laboratory", lab.pk), ("approval", approval.pk)):
        html = page(client, f"laboratory:contract_{name}_detail", pk)
        assert "of 1.002." in html and "REF-1001" in html
        if name == "approval":
            assert "1.002 accepted reports" in html and "SYN-1234" in html


def test_supplier_summary_formats_totals_only_after_counting(
    client, django_user_model, monkeypatch
):
    data = build_reliance_world(django_user_model)
    _, results = accepted_lot(data)
    result = next(iter(results.values()))
    qualification = result.qualification
    client.force_login(data["people"]["author"])

    # Exercise the large aggregate over a real signed row, without manufacturing signatures.
    count = QuerySet.count

    def many(query):
        if query.model is SupplierResultAcceptance and count(query):
            return 1234
        return count(query)

    with monkeypatch.context() as patch:
        patch.setattr(QuerySet, "count", many)
        form = page(client, "suppliers:qualification_revoke", qualification.pk)
        assert "1234" in form and "1.234" not in form
    revoke(data, qualification)
    with monkeypatch.context() as patch:
        patch.setattr(QuerySet, "count", many)
        html = page(client, "suppliers:qualification_detail", qualification.pk)
    assert "of 1.234." in html and "1.234 accepted supplier results" in html
    assert reverse("quality:acceptance_detail", args=[result.pk]) in html
    assert SupplierResultAcceptance.objects.get(pk=result.pk).evidence == result.evidence


def test_certificate_check_heading_and_newest_summary_leave_issued_bytes_unchanged(
    client,
    report,  # noqa: F811
    world,  # noqa: F811
):
    version = report.versions.get()
    reviewer = world["people"]["reviewer"]
    CertificateCheck.objects.bulk_create(
        CertificateCheck(
            version=version,
            checked_at=timezone.now(),
            checked_by=reviewer,
            matched="pdf",
            answer="current",
        )
        for _ in range(1234)
    )
    before = bytes(version.pdf), bytes(version.data), version.snapshot
    client.force_login(reviewer)
    html = page(client, "reporting:detail", report.pk)
    assert html.count("1.234") == 2 and "newest of 1.234 checks" in html
    assert reverse("reporting:version", args=[report.pk, version.number]) in html
    version.refresh_from_db()
    assert before == (bytes(version.pdf), bytes(version.data), version.snapshot)
