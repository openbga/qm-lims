"""The recipients a withdrawn certificate must be withdrawn from (issue #147): the list signed with
the withdrawal, recipients added later, notices that name a listed recipient, signed statements
that a recipient cannot be notified or that no one needs a notice, the one rule shared by the
certificate page, the list filter, the QC flow and the quality dashboard, the database guards,
the lot record export and the upgrade of certificates withdrawn before lists (synthetic data
only)."""

import html
import json
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from core.models import AuditEvent, ElectronicSignature, PINCredential
from quality import dashboard
from quality.quality_dashboard import decisions
from reporting import lot_record
from reporting import services as reporting
from reporting.models import (
    AWAITING_NOTIFICATION,
    ListedRecipient,
    RecipientList,
    RecipientNotification,
    Report,
    with_waiting,
)
from tests.test_certificate_withdrawal import RECIPIENT, fresh, issue, notify, withdraw
from tests.test_certificate_withdrawal import world as world  # noqa: F401
from tests.test_integrated_journey import PIN
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_lot_record_export import unpack

pytestmark = pytest.mark.django_db(transaction=True)

DISTRIBUTOR = "Synthetic Distributor"
THIRD = "Synthetic Wholesaler"
QC_FLOW = "Withdrawn, recipients waiting for a notice"
QUALITY = "Withdrawn certificates, recipients waiting for a notice"


def text(response):
    return " ".join(html.unescape(strip_tags(response.content.decode())).split())


def add(world, report, name=THIRD, who="approver", reason="Synthetic: distribution record"):
    return reporting.add_recipient(
        actor=world["people"][who], report=report, name=name, reason=reason
    )


def unreachable(world, report, name, who="approver", pin=PIN, reason="Synthetic: closed"):
    recipient = ListedRecipient.objects.get(report=report, name=name)
    return reporting.state_unreachable(
        actor=world["people"][who], pin=pin, recipient=recipient, reason=reason
    )


def surfaces(client, world, report):
    """Where the certificate shows as awaiting notification: its page, the list filter, the QC
    flow and the quality dashboard, with the waiting count its page and list row show."""
    client.force_login(world["people"]["approver"])
    page = text(client.get(reverse("reporting:detail", args=[report.pk])))
    listing = client.get(reverse("reporting:list") + "?status=awaiting_notification")
    rows = listing.context["page_obj"].object_list
    flow = next(q for lane in dashboard.lanes() for q in lane.queues if q.label == QC_FLOW).count
    now = timezone.now()
    body = decisions(world["people"]["approver"], timezone.localdate(now), now)
    quality = next(q for q in body.queues if q.label == QUALITY)
    found = {
        "page": "waiting for a notice" in page or "No recipient is listed" in page,
        "list": any(r.pk == report.pk for r in rows),
        "flow": flow == 1,
        "quality": quality.count == 1,
    }
    waiting = [r.waiting for r in rows if r.pk == report.pk]
    return found, waiting


def test_the_acceptance_journey_on_one_rule(client, world):
    report = world["report"]
    withdraw(world, recipients=[RECIPIENT, DISTRIBUTOR])
    everywhere = dict.fromkeys(("page", "list", "flow", "quality"), True)
    nowhere = dict.fromkeys(everywhere, False)
    assert surfaces(client, world, report) == (everywhere, [2])

    notify(world)  # the customer
    assert surfaces(client, world, report) == (everywhere, [1])
    page = text(client.get(reverse("reporting:detail", args=[report.pk])))
    assert "1 recipient waiting" in page and f"{DISTRIBUTOR} Waiting" in page
    with pytest.raises(ValidationError) as refused:
        notify(world, recipient="Synthetic Stranger")
    assert refused.value.message_dict["recipient"] == [reporting.NOT_LISTED]

    notify(world, recipient=DISTRIBUTOR)
    assert surfaces(client, world, report) == (nowhere, [])

    added = add(world, report)
    assert surfaces(client, world, report) == (everywhere, [1])
    assert (added.origin, added.listed_by, added.reason) == (
        "added",
        world["people"]["approver"],
        "Synthetic: distribution record",
    )
    unreachable(world, report, THIRD)
    assert surfaces(client, world, report) == (nowhere, [])
    page = text(client.get(reverse("reporting:detail", args=[report.pk])))
    assert f"{THIRD} Cannot be notified" in page
    assert "Signed as cannot be notified by Synthetic Approver on" in page
    assert f"{THIRD} cannot be notified of the withdrawal: Synthetic: closed" in page


def test_the_withdrawal_lists_its_recipients_with_its_signature(world):
    approver = world["people"]["approver"]
    with pytest.raises(ValidationError, match="not both"):
        withdraw(world, recipients=[RECIPIENT], no_recipient_reason="Synthetic: never sent")
    with pytest.raises(ValidationError) as refused:
        withdraw(world, recipients=["  ", ""])
    assert refused.value.message_dict["recipients"] == [reporting.NO_RECIPIENT_MISSING]
    with pytest.raises(ValidationError, match="at most 160"):
        withdraw(world, recipients=["x" * 161])
    assert not ElectronicSignature.objects.filter(meaning="withdrawn").exists()

    report = withdraw(world, recipients=[f" {RECIPIENT} ", DISTRIBUTOR, RECIPIENT])
    listed = list(report.listed_recipients.values_list("name", "origin", "listed_by", "listed_at"))
    assert listed == [
        (RECIPIENT, "withdrawal", approver.pk, report.withdrawn_at),
        (DISTRIBUTOR, "withdrawal", approver.pk, report.withdrawn_at),
    ]
    assert RecipientList.objects.get(report=report).created_at == report.withdrawn_at
    event = AuditEvent.objects.get(action="report.recipients_listed")
    assert (event.object_id, event.actor) == (str(report.pk), approver)
    assert event.after["recipients"] == [RECIPIENT, DISTRIBUTOR]

    # By default the withdrawal lists the certificate's named recipient.
    other = issue(world, recipient="Synthetic Customer B")
    withdraw(world, report=other)
    assert list(other.listed_recipients.values_list("name", flat=True)) == ["Synthetic Customer B"]


def test_a_certificate_sent_to_no_one_needs_a_reason_not_a_recipient(world):
    general = issue(world, recipient="")
    with pytest.raises(ValidationError):
        withdraw(world, report=general)  # no named recipient and no reason
    general = withdraw(world, report=general, no_recipient_reason="Synthetic: never sent")
    assert not general.listed_recipients.exists()
    stated = RecipientList.objects.get(report=general)
    assert (stated.no_recipient_reason, stated.no_recipient_at) == (
        "Synthetic: never sent",
        general.withdrawn_at,
    )
    assert not with_waiting(Report.objects.filter(pk=general.pk)).get().awaiting
    # A recipient found later brings it back until that recipient is told.
    add(world, general)
    assert fresh(general).awaiting_notification
    notify(world, report=general, recipient=THIRD)
    assert not fresh(general).awaiting_notification
    # The later statement is only for a certificate that lists no one and gives no reason.
    assert reporting.no_recipient_refusal(stated)


def test_adding_a_recipient_is_quality_work_with_a_reason(world):
    report = world["report"]
    with pytest.raises(ValidationError, match="only for a withdrawn"):
        add(world, report)
    withdraw(world)
    for who in ("reviewer", "admin", "auditor"):
        with pytest.raises(PermissionDenied):
            add(world, report, who=who)
    cases = {
        "name": {"name": "  "},
        "reason": {"reason": " "},
    }
    for field, values in cases.items():
        with pytest.raises(ValidationError) as refused:
            add(world, report, **values)
        assert list(refused.value.message_dict) == [field], field
    with pytest.raises(ValidationError, match="already listed"):
        add(world, report, name=f" {RECIPIENT}")
    head = fresh(report)
    added = add(world, report, name=f" {THIRD} ")
    assert added.name == THIRD
    assert fresh(report).revision == head.revision  # no signature, the head unchanged
    event = AuditEvent.objects.get(action="report.recipient_added")
    assert (event.actor, event.after["name"]) == (world["people"]["approver"], THIRD)
    assert event.reason.startswith(f"{THIRD} added to the recipients to notify")


def test_a_signed_statement_that_a_recipient_cannot_be_notified(world):
    report = world["report"]
    approver = world["people"]["approver"]
    withdraw(world, recipients=[RECIPIENT, DISTRIBUTOR])
    for who in ("reviewer", "admin"):
        with pytest.raises(PermissionDenied):
            unreachable(world, report, DISTRIBUTOR, who=who)
    with pytest.raises(ValidationError):
        unreachable(world, report, DISTRIBUTOR, pin="00000000")
    # The failed attempt survives the refusal.
    assert PINCredential.objects.get(user=approver).failures == 1
    assert AuditEvent.objects.filter(action="signature.denied", actor=approver).exists()
    with pytest.raises(ValidationError, match="required"):
        unreachable(world, report, DISTRIBUTOR, reason=" ")
    notify(world)
    with pytest.raises(ValidationError, match="was notified"):
        unreachable(world, report, RECIPIENT)

    stated = unreachable(world, report, DISTRIBUTOR)
    assert (stated.revision, stated.unreachable_reason) == (2, "Synthetic: closed")
    signature = ElectronicSignature.objects.get(meaning="recipient_unreachable")
    assert (signature.object_type, signature.object_id) == (
        "reporting.listedrecipient",
        str(stated.pk),
    )
    assert (signature.signer, signature.signed_at) == (approver, stated.unreachable_at)
    assert signature.content["name"] == DISTRIBUTOR
    mirrored = AuditEvent.objects.get(action="report.recipient_unreachable")
    assert (mirrored.object_type, mirrored.object_id) == ("reporting.report", str(report.pk))
    assert (
        mirrored.reason == f"{DISTRIBUTOR} cannot be notified of the withdrawal: Synthetic: closed"
    )
    assert not fresh(report).awaiting_notification
    with pytest.raises(ValidationError, match="already signed"):
        unreachable(world, report, DISTRIBUTOR)


def test_recipients_and_statements_are_guarded_by_the_database(world):
    report, approver = world["report"], world["people"]["approver"]
    now = timezone.now()

    def listed(**values):
        return ListedRecipient.objects.create(
            report=report,
            name=values.get("name", THIRD),
            origin=values.get("origin", "added"),
            reason=values.get("reason", "Synthetic: found later"),
            listed_by=values.get("listed_by", approver),
            listed_at=values.get("listed_at", now),
        )

    # Only for a withdrawn certificate (checked at commit).
    with pytest.raises(DatabaseError, match="only for a withdrawn"), transaction.atomic():
        listed()
    with pytest.raises(DatabaseError, match="lists its recipients"), transaction.atomic():
        RecipientList.objects.create(report=report, created_at=now)
    # A withdrawal that writes no list is refused at commit.
    head = fresh(report)
    with pytest.raises(DatabaseError, match="lists its recipients"), transaction.atomic():
        Report.objects.filter(pk=report.pk).update(
            state="withdrawn",
            withdrawn_at=now,
            withdrawal_reason="Synthetic",
            revision=head.revision + 1,
        )
    # So is one whose reason why no one needs a notice is not dated at the withdrawal.
    with pytest.raises(DatabaseError, match="lists its recipients"), transaction.atomic():
        Report.objects.filter(pk=report.pk).update(
            state="withdrawn",
            withdrawn_at=now,
            withdrawal_reason="Synthetic",
            revision=head.revision + 1,
        )
        RecipientList.objects.create(
            report=report,
            created_at=now,
            no_recipient_reason="Synthetic: never sent",
            no_recipient_at=now + timedelta(seconds=1),
        )
    assert fresh(report).state == "issued"
    withdraw(world, recipients=[RECIPIENT, DISTRIBUTOR])

    with pytest.raises(DatabaseError, match="by name"), transaction.atomic():
        listed(origin="upgrade", listed_by=None, reason="")
    with pytest.raises(DatabaseError, match="by name"), transaction.atomic():
        listed(name=f" {THIRD}")
    with pytest.raises(IntegrityError), transaction.atomic():
        listed(reason="")  # one added later gives a reason
    with pytest.raises(IntegrityError), transaction.atomic():
        listed(name=RECIPIENT)  # listed once
    with pytest.raises(DatabaseError, match="only for a withdrawn"), transaction.atomic():
        listed(origin="withdrawal", reason="")  # not at the time of the withdrawal

    customer = ListedRecipient.objects.filter(report=report, name=RECIPIENT)
    for change in ({"name": "Someone else"}, {"reason": "Rewritten"}, {"listed_by": None}):
        with pytest.raises(DatabaseError, match="one signed statement"), transaction.atomic():
            customer.update(**change)
    with pytest.raises(DatabaseError, match="cannot be deleted"), transaction.atomic():
        customer.delete()
    # A statement without its signature is refused at commit.
    with pytest.raises(DatabaseError, match="is signed"), transaction.atomic():
        customer.update(revision=2, unreachable_reason="Synthetic", unreachable_at=now)
    the_list = RecipientList.objects.filter(report=report)
    with pytest.raises(DatabaseError, match="lists recipients"), transaction.atomic():
        the_list.update(revision=2, no_recipient_reason="Synthetic", no_recipient_at=now)
    with pytest.raises(DatabaseError, match="cannot be deleted"), transaction.atomic():
        the_list.delete()

    # A notice names a listed recipient exactly, and a notified recipient is not unreachable.
    with pytest.raises(DatabaseError, match="names a listed recipient"), transaction.atomic():
        RecipientNotification.objects.create(
            report=report,
            recipient="Synthetic Stranger",
            notified_on=timezone.localdate(),
            means="email",
            evidence_ref="SYN-MAIL-9",
            recorded_by=approver,
        )
    notify(world)
    with pytest.raises(DatabaseError, match="was notified"), transaction.atomic():
        customer.update(revision=2, unreachable_reason="Synthetic", unreachable_at=now)
    stated = unreachable(world, report, DISTRIBUTOR)
    with pytest.raises(DatabaseError, match="one signed statement"), transaction.atomic():
        ListedRecipient.objects.filter(pk=stated.pk).update(unreachable_reason="Rewritten")


def test_the_exported_lot_record_holds_the_recipients_and_statements(world):
    withdraw(world, recipients=[RECIPIENT, DISTRIBUTOR])
    stated = unreachable(world, world["report"], DISTRIBUTOR)
    package = lot_record.export_lot_record(
        actor=world["people"]["auditor"],
        lot_pk=world["lot"].pk,
        purpose="Synthetic inspection request INS-SYN-147",
    )
    _, _, members = unpack(package)
    record = json.loads(members["record.json"])
    sections = {s["key"]: s for s in record["sections"]}
    names = [r["fields"]["name"] for r in sections["report_recipients"]["records"]]
    assert names == [RECIPIENT, DISTRIBUTOR]
    assert len(sections["report_recipient_lists"]["records"]) == 1
    signed = {(s["fields"]["object_type"], s["fields"]["object_id"]) for s in record["signatures"]}
    assert ("reporting.listedrecipient", str(stated.pk)) in signed


def _withdraw_before_lists(report, actor, notices=()):
    """A withdrawal and its notices as they were stored before migration 0008."""
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(
            "UPDATE reporting_report SET state = 'withdrawn', withdrawn_at = now(), "
            "withdrawal_reason = 'Synthetic legacy withdrawal', revision = revision + 1 "
            "WHERE id = %s",
            [report.pk],
        )
        for name in notices:
            cursor.execute(
                "INSERT INTO reporting_recipientnotification (report_id, recipient, notified_on, "
                "means, evidence_ref, note, recorded_by_id, recorded_at) "
                "VALUES (%s, %s, CURRENT_DATE, 'email', 'SYN-MAIL-LEGACY', '', %s, now())",
                [report.pk, name, actor.pk],
            )


def test_certificates_withdrawn_before_lists_are_listed_by_the_upgrade(client, world):
    from django.db.migrations.executor import MigrationExecutor

    people = world["people"]
    approver = people["approver"]
    named = world["report"]  # named recipient never notified, someone else was
    told = issue(world, recipient=" Synthetic Customer B ")  # notified under the trimmed name
    general = issue(world, recipient="")  # no named recipient, no notice
    executor = MigrationExecutor(connection)
    executor.migrate([("reporting", "0007_issuing_laboratory")])
    _withdraw_before_lists(named, approver, notices=["Synthetic Consignee"])
    _withdraw_before_lists(told, approver, notices=["Synthetic Customer B"])
    _withdraw_before_lists(general, approver)
    executor = MigrationExecutor(connection)
    executor.loader.build_graph()
    executor.migrate(executor.loader.graph.leaf_nodes())

    def listed(report):
        return list(
            ListedRecipient.objects.filter(report=report).values_list("name", "origin", "listed_by")
        )

    assert sorted(listed(named)) == [
        ("Synthetic Consignee", "upgrade", None),
        (RECIPIENT, "upgrade", None),
    ]
    assert listed(told) == [("Synthetic Customer B", "upgrade", None)]
    assert listed(general) == []
    assert RecipientList.objects.filter(report__in=[named, told, general]).count() == 3
    awaiting = set(
        with_waiting(Report.objects.all())
        .filter(AWAITING_NOTIFICATION)
        .values_list("pk", flat=True)
    )
    assert awaiting == {named.pk, general.pk}

    client.force_login(approver)
    page = text(client.get(reverse("reporting:detail", args=[general.pk])))
    assert "No recipient is listed." in page and "No recipient listed" in page
    upgraded = text(client.get(reverse("reporting:detail", args=[named.pk])))
    assert "The upgrade Listed by the upgrade" in upgraded

    # Quality signs why no one needs a notice; a recipient found later brings it back.
    the_list = RecipientList.objects.get(report=general)
    assert reporting.no_recipient_refusal(the_list) == ""
    for who in ("reviewer", "admin"):
        with pytest.raises(PermissionDenied):
            reporting.state_no_recipient(
                actor=people[who], pin=PIN, recipient_list=the_list, reason="Synthetic"
            )
    stated = reporting.state_no_recipient(
        actor=approver, pin=PIN, recipient_list=the_list, reason="Synthetic: kept on file"
    )
    assert (stated.revision, stated.no_recipient_reason) == (2, "Synthetic: kept on file")
    signature = ElectronicSignature.objects.get(meaning="no_recipient")
    assert signature.object_type == "reporting.recipientlist" and signature.signer == approver
    mirrored = AuditEvent.objects.get(action="report.no_recipient")
    assert (mirrored.object_id, mirrored.actor) == (str(general.pk), approver)
    assert not fresh(general).awaiting_notification
    with pytest.raises(ValidationError, match="already recorded"):
        reporting.state_no_recipient(
            actor=approver,
            pin=PIN,
            recipient_list=RecipientList.objects.get(report=general),
            reason="Again",
        )
    page = text(client.get(reverse("reporting:detail", args=[general.pk])))
    assert "No recipient needs a noticeSynthetic: kept on file" in page
    add(world, general)
    assert fresh(general).awaiting_notification


def test_the_add_recipient_page(client, world):
    people, report = world["people"], world["report"]
    page_url = reverse("reporting:recipient_add", args=[report.pk])
    detail = reverse("reporting:detail", args=[report.pk])
    client.force_login(people["approver"])
    early = client.get(page_url)
    assert early.status_code == 302 and early["Location"] == detail
    withdraw(world)
    for who in ("reviewer", "auditor", "admin"):
        client.force_login(people[who])
        assert client.get(page_url).status_code == 403, who
        assert client.post(page_url, {"name": THIRD, "reason": "x"}).status_code == 403, who
    client.force_login(people["approver"])
    form = client.get(page_url)
    assert form.status_code == 200 and f"Already listed{RECIPIENT}" in text(form)
    refused = client.post(page_url, {"name": RECIPIENT, "reason": "Synthetic"})
    assert refused.status_code == 422 and f"{RECIPIENT} is already listed." in text(refused)
    missing = client.post(page_url, {"name": THIRD, "reason": ""})
    assert missing.status_code == 422 and not report.listed_recipients.filter(name=THIRD).exists()
    done = client.post(page_url, {"name": THIRD, "reason": "Synthetic: distribution record"})
    assert done.status_code == 302 and done["Location"] == detail
    body = text(client.get(detail))
    assert f"{THIRD} Waiting" in body and "2 recipients waiting" in body
    assert "Added later: Synthetic: distribution record" in body


def test_the_signed_statement_pages(client, world):
    people, report = world["people"], world["report"]
    approver = people["approver"]
    withdraw(world, recipients=[RECIPIENT, DISTRIBUTOR])
    distributor = report.listed_recipients.get(name=DISTRIBUTOR)
    page_url = reverse("reporting:recipient_unreachable", args=[report.pk, distributor.pk])
    detail = reverse("reporting:detail", args=[report.pk])

    def signed(**values):
        return {
            "signature_username": approver.username,
            "reason": "Synthetic: closed",
            "pin": PIN,
            "expected_revision": 1,
            **values,
        }

    for who in ("reviewer", "admin"):
        client.force_login(people[who])
        assert client.get(page_url).status_code == 403, who
        assert client.post(page_url, signed()).status_code == 403, who
    client.force_login(approver)
    opened = client.get(page_url)
    body = text(opened)
    assert opened.status_code == 200 and "Sign statement" in body
    assert f"You sign that {DISTRIBUTOR} cannot be told" in body
    assert "recipient unreachable" in body
    assert not ElectronicSignature.objects.filter(meaning="recipient_unreachable").exists()
    wrong = client.post(page_url, signed(pin="00000000"))
    assert wrong.status_code == 422 and PINCredential.objects.get(user=approver).failures == 1
    done = client.post(page_url, signed())
    assert done.status_code == 302 and done["Location"] == detail
    again = client.get(page_url)
    assert again.status_code == 403 and "already signed" in text(again)
    assert 'name="pin"' not in again.content.decode()
    # Another certificate's recipient is not found under this one.
    other = issue(world, recipient="Synthetic Customer B")
    assert (
        client.get(
            reverse("reporting:recipient_unreachable", args=[other.pk, distributor.pk])
        ).status_code
        == 404
    )
    # A notified recipient cannot be stated unreachable.
    notify(world)
    customer = report.listed_recipients.get(name=RECIPIENT)
    refused = client.get(reverse("reporting:recipient_unreachable", args=[report.pk, customer.pk]))
    assert refused.status_code == 403 and f"{RECIPIENT} was notified." in text(refused)
    # The statement that no recipient needs a notice is refused while recipients are listed.
    none = client.get(reverse("reporting:no_recipient", args=[report.pk]))
    assert none.status_code == 403 and "lists recipients" in text(none)
    assert (
        "No recipient needs a notice"
        not in client.get(detail)
        .content.decode()
        .split("vr-page-actions", 1)[-1]
        .split("</div>", 1)[0]
    )


def test_the_no_recipient_statement_page_and_a_stale_statement(client, world):
    people, approver = world["people"], world["people"]["approver"]
    general = issue(world, recipient="")
    general = withdraw(world, report=general, no_recipient_reason="Synthetic: never sent")
    the_list = RecipientList.objects.get(report=general)
    page_url = reverse("reporting:no_recipient", args=[general.pk])
    # Refused while a reason is recorded; the database row stands in for an older certificate.
    client.force_login(approver)
    assert client.get(page_url).status_code == 403
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("ALTER TABLE reporting_recipientlist DISABLE TRIGGER USER")
        cursor.execute(
            "UPDATE reporting_recipientlist SET no_recipient_reason = '', "
            "no_recipient_at = NULL WHERE id = %s",
            [the_list.pk],
        )
        cursor.execute("ALTER TABLE reporting_recipientlist ENABLE TRIGGER USER")

    def signed(**values):
        return {
            "signature_username": approver.username,
            "reason": "Synthetic: kept on file",
            "pin": PIN,
            "expected_revision": 1,
            **values,
        }

    for who in ("reviewer", "admin"):
        client.force_login(people[who])
        assert client.get(page_url).status_code == 403, who
        assert client.post(page_url, signed()).status_code == 403, who
    client.force_login(approver)
    opened = client.get(page_url)
    assert opened.status_code == 200 and opened.context["form"]["expected_revision"].value() == 1
    assert 'name="expected_revision" value="1"' in opened.content.decode()
    assert "You sign that no one outside the laboratory needs a notice" in text(opened)
    wrong = client.post(page_url, signed(pin="00000000"))
    assert wrong.status_code == 422 and PINCredential.objects.get(user=approver).failures == 1
    stale = client.post(page_url, signed(expected_revision=0))
    assert stale.status_code == 422 and "Record changed" in text(stale)
    assert not ElectronicSignature.objects.filter(meaning="no_recipient").exists()
    done = client.post(page_url, signed())
    assert done.status_code == 302
    assert (
        RecipientList.objects.get(pk=the_list.pk).no_recipient_reason == "Synthetic: kept on file"
    )
    # A statement on a recipient that changed since the page opened is refused as stale.
    add(world, general)
    third = general.listed_recipients.get(name=THIRD)
    with pytest.raises(ValidationError, match="Record changed"):
        reporting.state_unreachable(
            actor=approver, pin=PIN, recipient=third, reason="Synthetic", expected_revision=0
        )


def test_the_upgrade_cannot_be_reversed_once_recipients_were_listed(world):
    from django.db.migrations.executor import MigrationExecutor

    withdraw(world)
    executor = MigrationExecutor(connection)
    try:
        with pytest.raises(DatabaseError, match="cannot be unapplied"):
            executor.migrate([("reporting", "0007_issuing_laboratory")])
    finally:
        # A later migration that depends on 0008 is unapplied before the refusal: apply it again.
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
    assert ListedRecipient.objects.filter(report=world["report"]).exists()
