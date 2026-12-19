"""An organization with a shared client and differently authorized staff at two sites."""

import json
from datetime import timedelta
from zipfile import ZipFile

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from accounts.administration import change_account
from accounts.tests.test_administration import PASSWORD, PIN
from accounts.tests.test_administration import users as users  # noqa: F401
from accounts.two_factor import required
from core.models import AuditEvent, ElectronicSignature, PINCredential, RuleSet
from core.recovery import build_manifest
from core.services import approve_rule, require_role, save_rule, set_pin
from quality.clients import register_client
from quality.models import Lot
from quality.services import receive_lot
from reporting.lot_record import export_lot_record
from tests.receipts import on_site_receipt
from workspaces.middleware import lab_urls, stream_in_lab
from workspaces.models import Assignment, Laboratory
from workspaces.models import Client as Customer
from workspaces.schemas import active_lab, migrate_lab, workspace

pytestmark = pytest.mark.django_db(transaction=True)


def assignment(users, lab, roles, **overrides):
    arguments = dict(
        actor=users["manager"],
        user=users["member"],
        lab=lab,
        roles=roles,
        action="lab_roles",
        pin=PIN,
        expected_revision=1,
        reason="Synthetic laboratory assignment",
    )
    return change_account(**(arguments | overrides))


def test_assignments_are_signed_scoped_revocable_and_subject_to_mfa(users, settings, additional):
    lab = additional
    member = users["member"]
    settings.MFA_REQUIRED_ROLES = {"reviewer"}
    assert not required(member)
    with pytest.raises(ValidationError, match="PIN was not accepted"):
        assignment(users, lab, ["reviewer"], pin="00000000")
    assert PINCredential.objects.get(user=users["manager"]).failures == 1
    with pytest.raises(PermissionDenied):
        assignment(users, lab, ["reviewer"], user=users["manager"])
    with pytest.raises(PermissionDenied):
        assignment(users, lab, ["quality"], actor=users["root"])
    with pytest.raises(ValidationError):
        assignment(users, lab, ["admin"])
    assert not Assignment.objects.exists()
    assert not ElectronicSignature.objects.exists()
    stale_session = Client()
    stale_session.force_login(member)
    assignment(users, lab, ["reviewer"])
    assert required(member)
    assert stale_session.get("/lots/").url.startswith("/accounts/login/")
    assert member.groups.get().name == "analyst"
    signed = ElectronicSignature.objects.get()
    assert signed.audit_event.after["lab_roles"] == {lab.code: ["reviewer"]}
    assert signed.content["account"] == signed.audit_event.after
    assert signed.content["account"]["laboratory"] == lab.identity()
    with workspace(lab):
        scoped = AuditEvent.objects.get(action="account.lab_roles")
        assert scoped.actor == users["manager"]
        assert scoped.before == {"roles": []}
        assert scoped.after == {
            "roles": ["reviewer"],
            "revision": 2,
            "account_event": str(signed.audit_event_id),
        }
    with pytest.raises(ValidationError, match="Account changed"):
        assignment(users, lab, [])
    assignment(users, lab, [], expected_revision=2)
    assert not required(member)
    assert not Assignment.objects.exists()
    assert ElectronicSignature.objects.count() == 2

    # The person granting access may also hold Auditor here. Their central
    # account action still counts when checking independence in this lab.
    from validation.tests.test_periodic_reviews import decide, open_review

    manager, second_admin = users["manager"], users["root"]
    second_admin.groups.add(Group.objects.get(name="admin"))
    assignment(users, lab, ["auditor"], actor=second_admin, user=manager)
    assignment(users, lab, ["quality"], expected_revision=3)
    yesterday = timezone.localdate() - timedelta(days=1)
    with workspace(lab):
        with pytest.raises(PermissionDenied, match="You acted in"):
            open_review(manager, kind="access", period_end=yesterday)
        review = open_review(member, kind="access", period_end=yesterday)
        with pytest.raises(PermissionDenied, match="You acted in"):
            decide(review, manager, member)

    # A partially restored schema cannot be mistaken for a lab in setup,
    # even when an operator retries the failed migration.
    with connection.cursor() as cursor:
        cursor.execute(f"ALTER TABLE {lab.schema}.django_migrations RENAME TO missing_history")
        try:
            for _ in range(2):
                with pytest.raises(CommandError, match="Missing migration history"):
                    migrate_lab(lab)
        finally:
            cursor.execute(f"ALTER TABLE {lab.schema}.missing_history RENAME TO django_migrations")


def test_resume_an_interrupted_lab_does_not_copy_roles_at_the_same_site(
    users, additional, client, monkeypatch
):
    member = users["member"]
    assignment(users, additional, ["reviewer"])

    def interrupt(lab):
        raise CommandError("Interrupted after registration")

    with monkeypatch.context() as patch:
        patch.setattr("workspaces.management.commands.provision_lab.migrate_lab", interrupt)
        with pytest.raises(CommandError, match="Interrupted after registration"):
            provision("inspection")
    other = Laboratory.objects.get(code="inspection")
    assert other.site == additional.site and not other.ready
    with pytest.raises(ValidationError, match="ready laboratory"):
        assignment(users, other, ["auditor"], expected_revision=2)

    call_command("migrate_labs", verbosity=0)
    other.refresh_from_db()
    assert other.ready and not Assignment.objects.filter(lab=other).exists()
    client.force_login(member)
    assert client.get(additional.url).url.endswith("/dashboard/reviewer/")
    assert client.get(other.url).status_code == 404

    assignment(users, other, ["auditor"], expected_revision=2)
    call_command("migrate_labs", verbosity=0)
    client.force_login(member)
    assert client.get(other.url).url.endswith("/dashboard/auditor/")
    assert client.get(additional.url + "audit/").status_code == 403
    assert client.get(other.url + "audit/").status_code == 200
    assignment(users, other, [], expected_revision=3)
    client.force_login(member)
    assert client.get(other.url).status_code == 404
    assert client.get(additional.url).url.endswith("/dashboard/reviewer/")
    assert client.get("/").url == "/dashboard/analyst/"

    monkeypatch.setenv("ALLOW_DEMO_RESET", "true")
    with pytest.raises(CommandError, match="registered laboratories"):
        call_command("reset_demo", interactive=False)
    with pytest.raises(CommandError, match="registered labs"):
        call_command("seed_demo", actor="manager")


def test_shared_client_is_immutable_and_quality_only(users, client):
    user = users["member"]
    client.force_login(user)
    url = reverse("quality:client_new")
    values = {"code": "syn-company", "name": "Synthetic company", "reason": "New work"}
    assert client.post(url, values).status_code == 403
    with pytest.raises(PermissionDenied):
        register_client(actor=user, **values)
    user.groups.add(Group.objects.get_or_create(name="quality")[0])
    assert client.post(url, values).status_code == 302
    assert client.post(url, values).status_code == 422
    company = Customer.objects.get()
    assert AuditEvent.objects.get(action="client.registered").after == company.identity()
    assert b"Synthetic company" in client.get("/clients/?q=Company").content
    assert b"Synthetic company" not in client.get("/clients/?q=absent").content
    with pytest.raises(DatabaseError), transaction.atomic():
        Customer.objects.update(name="Replacement")
    with pytest.raises(DatabaseError), transaction.atomic():
        Customer.objects.filter(pk=company.pk).delete()


def policy(author, approver):
    rule = save_rule(
        actor=author,
        code="shared-code",
        segment="chemical",
        policy={
            "required_tests": ["assay"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Synthetic policy",
    )
    return approve_rule(
        actor=approver,
        pin=PIN,
        rule=rule,
        expected_revision=1,
        reason="Synthetic independent approval",
    )


def provision(code, primary=False):
    site = "north" if primary else "south"
    call_command(
        "provision_lab",
        code=code,
        name=code.title(),
        site=site,
        site_name=site.title(),
        actor="manager",
        reason="Synthetic rehearsal",
        primary=primary,
    )


@pytest.fixture
def additional(users):
    # The test owns these new schemas. Remove them before Django flushes public.
    with connection.cursor() as cursor:
        cursor.execute("SELECT nspname FROM pg_namespace WHERE nspname ~ '^oq_(directory|lab_)'")
        assert not cursor.fetchall()
    provision("chemistry", primary=True)
    try:
        provision("physical")
        yield Laboratory.objects.get(code="physical")
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT nspname FROM pg_namespace WHERE nspname ~ '^oq_lab_[0-9]+$'")
            for (schema,) in cursor.fetchall():
                cursor.execute(f"DROP SCHEMA {schema} CASCADE")
            cursor.execute("DROP SCHEMA IF EXISTS oq_directory CASCADE")


def check_export(actor, lot, company, laboratory):
    package = export_lot_record(actor=actor, lot_pk=lot.pk, purpose="Check lab of origin")
    with package.file, ZipFile(package.file) as archive:
        record_path = next(path for path in archive.namelist() if path.endswith("/record.json"))
        record = json.loads(archive.read(record_path))
        assert record["export"]["workspace"] == laboratory.identity()
        assert record["export"]["lot"]["material"] == lot.material
        assert record["export"]["lot"]["client"] == company.identity()
        directory = next(item for item in record["sections"] if item["type"] == "workspaces.client")
        assert directory["part"] == "referenced"
        assert [r["id"] for r in directory["records"]] == [company.pk]


def test_two_real_schemas_share_identity_and_clients_but_no_work(
    users, additional, client, settings, django_assert_num_queries
):
    lab = additional
    member, manager, colleague = users["member"], users["manager"], users["root"]
    with pytest.raises(CommandError):
        provision("another", primary=True)
    client.force_login(manager)
    action = reverse("accounts:user_action", args=[member.pk, "physical-assignment"])
    assert action.encode() in client.get(reverse("accounts:user_detail", args=[member.pk])).content
    assert b"Physical" in client.get(action).content
    assert client.get(lab.url).status_code == 404
    assert (
        client.post(
            action,
            {
                "roles": ["reviewer"],
                "signature_username": manager.username,
                "revision": 1,
                "pin": PIN,
                "reason": "Review at South",
            },
        ).status_code
        == 302
    )
    assert b"physical" in client.get("/accounts/users/?role=reviewer").content
    assert client.get("/labs/physical/lots/1/record/").status_code == 404
    client.force_login(member)
    assert b"Chemistry" in client.get("/accounts/access/").content
    assert b"Physical" in client.get("/accounts/access/").content
    assert client.get(lab.url).url == "/labs/physical/dashboard/reviewer/"
    assert client.get("/").url == "/dashboard/analyst/"
    assert client.get("/lots/new/").status_code == 200
    assert client.post(lab.url + "lots/new/", {}).status_code == 403
    assert client.get(lab.url + "audit/").status_code == 403
    assert client.get("/labs/missing/lots/").status_code == 404
    assert b"/labs/physical/lots/" in client.get(lab.url + "lots/").content
    settings.CERTIFICATE_CHECK = True
    assert b"Recipients can make" in client.get("/reports/check/").content
    assert b"Recipients can make" not in client.get(lab.url + "reports/check/").content
    for prefix in ("/", lab.url, "/"):
        help_page = client.get(
            prefix + "page-docs/", {"path": prefix + "lots/"}, HTTP_X_PAGEDOCS="fragment"
        )
        assert f'href="{prefix}suppliers/"'.encode() in help_page.content
    assignment(users, lab, ["quality", "analyst"], user=colleague)
    # A second independent quality signer at South, no role in the primary lab.
    reviewer = type(member).objects.create_user("second-quality", password=PASSWORD)
    assignment(users, lab, ["quality"], user=reviewer)
    set_pin(actor=reviewer, pin=PIN, password=PASSWORD)
    with workspace(lab):
        from laboratory.services import record_qualification
        from workspaces.access import review_users

        assert not review_users().filter(pk=manager.pk).exists()
        assert review_users().filter(pk=member.pk).exists()
        with pytest.raises(ValidationError, match="assigned to this laboratory"):
            record_qualification(actor=colleague, user=manager, reason="Wrong laboratory")
        with django_assert_num_queries(1):
            require_role(member, "reviewer")
        with pytest.raises(PermissionDenied):
            require_role(member, "analyst")
        assert AuditEvent.objects.filter(action="account.lab_roles").count() == 3
        assert not AuditEvent.objects.exclude(action="account.lab_roles").exists()
        company = register_client(
            actor=colleague, code="syn-client", name="Example", reason="Order"
        )
        rule = policy(colleague, reviewer)
        local = receive_lot(
            actor=colleague,
            number="same",
            material="South material",
            rules=rule,
            receipt=on_site_receipt(),
            client=company,
            reason="Receipt",
        )
        assert ElectronicSignature.objects.count() == 1
        assert AuditEvent.objects.get(action="lot.received").after["client"] == company.identity()
        with pytest.raises(DatabaseError), transaction.atomic():
            Lot.objects.update(client=None)
        check_export(colleague, local, company, lab)
    assert not RuleSet.objects.exists()
    assert not Lot.objects.exists()
    assert Customer.objects.get() == company
    assert not AuditEvent.objects.filter(action="lot.received").exists()
    for person in (manager, member):
        person.groups.add(Group.objects.get_or_create(name="quality")[0])
    main = receive_lot(
        actor=member,
        number="same",
        material="North material",
        rules=policy(manager, member),
        receipt=on_site_receipt(),
        client=company,
        reason="Receipt",
    )
    check_export(member, main, company, Laboratory.objects.get(primary=True))
    for prefix, lot, hidden in [("/", main, local), (lab.url, local, main)]:
        response = client.get(prefix + f"lots/?client={company.pk}")
        assert (
            lot.material.encode() in response.content
            and hidden.material.encode() not in response.content
        )
        assert company.code.encode() in client.get(prefix + f"lots/{lot.pk}/").content
        assert company.code in client.get(prefix + "lookups/clients/").json()["results"][0]["text"]
    assert client.get(lab.url + "clients/new/").status_code == 403
    assert client.get("/clients/new/").status_code == 200
    member.refresh_from_db()
    rows = stream_in_lab(
        ((Lot.objects.get().material, reverse("quality:lot_list")) for _ in range(130)),
        lab,
        lab_urls(lab.code),
        member,
    )
    assert next(rows) == (local.material, lab.url + "lots/")
    assert active_lab.get() is None
    assert reverse("quality:lot_list") == "/lots/"
    assert Lot.objects.get() == main
    rows.close()
    with pytest.raises(RuntimeError), workspace(lab):
        raise RuntimeError("Synthetic failure")
    assert Lot.objects.get() == main
    with pytest.raises(CommandError, match="--lab"):
        call_command("seed_rules", actor=colleague.username)
    with pytest.raises(CommandError, match="unavailable"):
        call_command("seed_rules", actor=colleague.username, lab="invalid")
    with pytest.raises(PermissionDenied):
        call_command("seed_rules", actor=member.username, lab=lab.code)
    call_command("seed_rules", actor=colleague.username, lab=lab.code)
    assert RuleSet.objects.count() == 1
    with workspace(lab):
        assert RuleSet.objects.filter(status="draft").count() == 5
    from core.uploads import stored_bytes
    from validation.tests.test_rehearsals import attach, rehearse

    settings.RAW_DATA_TOTAL_MAX_BYTES = 100
    attach(manager, rehearse(manager), b"x" * 80)
    with workspace(lab):
        assert stored_bytes() == 80
        report = rehearse(colleague)
        with pytest.raises(ValidationError, match="storage limit"):
            attach(colleague, report, b"y" * 21)
        attach(colleague, report, b"z" * 20)
    assert stored_bytes() == 100
    manifest = build_manifest()
    assert manifest["laboratories"][lab.schema]["tables"]["quality_lot"]["rows"] == 1
    assert manifest["result"] == "passed"
    deferred = stream_in_lab([b"row"], lab, lab_urls(lab.code), member)
    assignment(users, lab, [], expected_revision=2)
    assert list(deferred) == []
    client.force_login(member)
    assert client.get(lab.url + "lots/").status_code == 404
    assert client.get(lab.url + "lookups/clients/").status_code == 404
    assert b"Physical" not in client.get("/accounts/access/").content
    client.force_login(colleague)
    assert client.get("/lots/").url == "/accounts/access/"
    assert client.get(lab.url + "lots/").status_code == 200
    assert client.get("/clients/").status_code == 403
    directory = client.get(lab.url + "clients/")
    assert directory.status_code == 200
    assert b"/assistant/calls/" not in directory.content
    staff = client.get(lab.url + "lookups/active-users/").json()["results"]
    assert {person["value"] for person in staff} == {str(colleague.pk), str(reviewer.pk)}
