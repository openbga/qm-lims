"""Administrator oversight uses the same predicates as the lists it opens."""

from dataclasses import replace
from datetime import timedelta

import pytest
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, connection
from django.test.utils import CaptureQueriesContext
from django.urls import resolve, reverse
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.models import InactivityThreshold, LoginThrottle, SecurityKey
from accounts.two_factor import CODE_FAILURE_LIMIT
from core.models import ElectronicSignature, PINCredential
from planning.reminders import next_periodic_reviews
from quality import oversight_dashboard, role_dashboards
from validation import reviews, services
from validation.models import Rehearsal

pytestmark = pytest.mark.django_db

ADMIN = "/dashboard/admin/"
USERS = reverse("accounts:user_list")
THRESHOLD = reverse("accounts:inactivity_threshold")
CHANGE = reverse("accounts:inactivity_threshold_change")
PIN = "82416359"


def account(model, name, *roles, **fields):
    user = model.objects.create_user(username=name, **fields)
    user.groups.set([Group.objects.get_or_create(name=role)[0] for role in roles])
    return user


def test_admin_home_and_dashboard(client, django_user_model):
    user = account(django_user_model, "dashboard-admin", "admin")
    client.force_login(user)
    assert client.get("/").url == ADMIN
    page = client.get(ADMIN)
    assert page.status_code == 200
    assert [tab["label"] for tab in page.context["tabs"]] == ["Admin", "QC flow"]


def test_inactive_administrator_has_no_tab_or_oversight_access(rf, django_user_model):
    inactive = account(django_user_model, "inactive-admin", "admin", is_active=False)
    assert role_dashboards.tabs(inactive, "admin") == []
    for url in (ADMIN, USERS, THRESHOLD, CHANGE):
        request = rf.get(url)
        request.user = inactive
        with pytest.raises(PermissionDenied):
            resolve(url).func(request)


def test_administrator_with_other_roles_can_open_each_tab_in_order(client, django_user_model):
    user = account(
        django_user_model, "all-roles", "admin", "analyst", "quality", "auditor", "reviewer"
    )
    client.force_login(user)
    assert client.get("/").url == reverse("quality:quality_dashboard")
    labels = ["Quality", "Reviewer", "Analyst", "Auditor", "Admin", "QC flow"]
    admin_tabs = client.get(ADMIN).context["tabs"]
    assert [tab["label"] for tab in admin_tabs] == labels
    for tab in admin_tabs:
        page = client.get(tab["url"], follow=True)
        assert page.status_code == 200
        tabs = page.context["tabs"]
        assert [item["label"] for item in tabs] == labels
        assert [item["label"] for item in tabs if item["current"]] == [tab["label"]]
    assert client.get(USERS).status_code == 200
    assert client.get(THRESHOLD).status_code == 200


def test_locked_filter_excludes_accounts_without_a_current_lock(client, django_user_model):
    user = account(django_user_model, "locked-filter-admin", "admin")
    account(django_user_model, "shared-demo", "analyst", credentials_locked=True)
    client.force_login(user)
    page = client.get(USERS, {"attention": "locked"})
    assert page.status_code == 200
    assert page.context["page"].paginator.count == 0


def shown_queues(response):
    assert response.status_code == 200
    sections = response.context["sections"]
    assert all(not section.failed for section in sections)
    return {queue.label: queue for section in sections for queue in section.body.queues}


def assert_members(client, queue, expected, page_key="page"):
    result = client.get(queue.url)
    assert result.status_code == 200
    page = result.context[page_key]
    assert queue.count == page.paginator.count == len(expected)
    assert {row.pk for row in page} == {row.pk for row in expected}
    return result


@pytest.mark.parametrize("role", ["analyst", "auditor", "quality", "reviewer", "none", "superuser"])
def test_admin_pages_refuse_every_other_role(client, django_user_model, role):
    roles = () if role in ("none", "superuser") else (role,)
    user = account(django_user_model, f"reader-{role}", *roles, is_superuser=role == "superuser")
    client.force_login(user)
    for url in (ADMIN, USERS, THRESHOLD, CHANGE):
        assert client.get(url).status_code == 403
    assert client.post(CHANGE, {"days": 30}).status_code == 403
    home = client.get("/?tab=admin", follow=True)
    assert home.status_code == 200
    assert all(tab["label"] != "Admin" for tab in (home.context.get("tabs") or []))


def test_account_counts_use_current_lock_and_onboarding_rules(
    client, django_user_model, monkeypatch
):
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    model = django_user_model
    admin = account(model, "admin", "admin")
    sign_in = account(model, "sign-in", "reviewer", password_change_required=True)
    pin = account(model, "pin", "analyst")
    both = account(model, "both", "analyst", "reviewer")
    expired = account(model, "expired", "analyst")
    inactive = account(model, "inactive", "analyst", is_active=False, password_change_required=True)
    demo = account(model, "synthetic-shared", "analyst", credentials_locked=True)
    account(model, "no-role")
    account(model, "other-group", "unrelated")
    model.objects.filter(pk=both.pk).update(password="!synthetic-hidden-password-marker")
    for user in (sign_in, both, inactive, expired):
        LoginThrottle.objects.create(
            user=user, locked_until=now if user == expired else now + timedelta(minutes=10)
        )
    for user in (admin, pin, both, expired, demo):
        PINCredential.objects.create(
            user=user,
            encoded="synthetic-hash-never-rendered",
            locked_until=(
                now + timedelta(minutes=10)
                if user in (pin, both)
                else now - timedelta(minutes=1)
                if user == expired
                else None
            ),
        )
    client.force_login(admin)

    queues = shown_queues(client.get(ADMIN))
    locked = assert_members(client, queues["Locked accounts"], [sign_in, pin, both])
    assert b"Sign-in locked" in locked.content and b"Signature PIN locked" in locked.content
    assert b"synthetic-hash-never-rendered" not in locked.content
    assert b"synthetic-hidden-password-marker" not in locked.content
    assert_members(client, queues["Password change required"], [sign_in])
    assert_members(client, queues["No signature PIN"], [sign_in])
    assert_members(client, queues["Unused accounts"], [sign_in, pin, both, expired, demo])


def test_stopped_second_factor_matches_the_displayed_status_independent_of_timed_locks(
    client, django_user_model
):
    model = django_user_model
    admin = account(model, "admin", "admin")
    app = account(model, "app", "analyst", "reviewer")
    key = account(model, "key-no-role")
    inactive = account(model, "inactive", "reviewer", is_active=False)
    below = account(model, "below", "reviewer")
    unconfirmed = account(model, "unconfirmed", "analyst")
    for user in (app, below, inactive, unconfirmed):
        TOTPDevice.objects.create(user=user, name="Synthetic app", confirmed=user != unconfirmed)
    SecurityKey.objects.create(
        user=key,
        name="Synthetic key",
        credential_id=b"synthetic-hidden-key-marker",
        user_handle=b"synthetic-hidden-user-marker",
        public_key=b"fixture-public-key",
        rp_id="localhost",
        created_at=timezone.now(),
    )
    for user in (app, key, inactive, below, unconfirmed):
        LoginThrottle.objects.create(
            user=user,
            code_failures=CODE_FAILURE_LIMIT - 1 if user == below else CODE_FAILURE_LIMIT,
            locked_until=timezone.now() + timedelta(minutes=10) if user in (key, below) else None,
        )
    client.force_login(admin)
    dashboard = client.get(ADMIN)
    queues = shown_queues(dashboard)
    locked = assert_members(client, queues["Locked accounts"], [key, below])
    stopped = assert_members(client, queues["Two-factor sign-in stopped"], [app, key])
    assert stopped.context["filters"].cleaned_data["attention"] == "factor_stopped"
    assert all(user.factor_stopped for user in stopped.context["page"])
    for response in (dashboard, locked, stopped):
        assert b"synthetic-hidden-key-marker" not in response.content
        assert b"synthetic-hidden-user-marker" not in response.content
    combined = client.get(USERS, {"attention": "factor_stopped", "role": "analyst"})
    assert list(combined.context["page"]) == [app]


@pytest.mark.parametrize("required_roles", [[], ["analyst"], ["all"]])
def test_required_two_factor_counts_the_same_accounts_as_the_filter(
    client, django_user_model, settings, required_roles
):
    model = django_user_model
    admin = account(model, "admin", "admin")
    missing = account(model, "missing", "analyst", "reviewer")
    reviewer = account(model, "reviewer", "reviewer")
    roleless = account(model, "roleless")
    app = account(model, "app", "analyst")
    key = account(model, "key", "analyst")
    account(model, "inactive", "analyst", is_active=False)
    account(model, "shared-demo", "analyst", credentials_locked=True)
    TOTPDevice.objects.create(user=missing, confirmed=False, name="Unconfirmed app")
    TOTPDevice.objects.create(user=app, confirmed=True, name="Confirmed app")
    TOTPDevice.objects.create(user=admin, confirmed=True, name="Admin app")
    SecurityKey.objects.create(
        user=key,
        name="Synthetic key",
        credential_id=b"fixture-key",
        user_handle=b"fixture-handle",
        public_key=b"fixture-public-key",
        rp_id="localhost",
        created_at=timezone.now(),
    )
    settings.MFA_REQUIRED_ROLES = frozenset(required_roles)
    client.force_login(admin)
    queue = shown_queues(client.get(ADMIN))["Required two-factor sign-in is off"]
    expected = {
        (): [],
        ("analyst",): [missing],
        ("all",): [missing, reviewer, roleless],
    }[tuple(required_roles)]
    assert_members(client, queue, expected)
    ordinary = client.get(USERS, {"two_factor": "on"}).context["page"]
    assert {user.pk for user in ordinary} == {admin.pk, app.pk, key.pk}


@pytest.mark.django_db(transaction=True)
def test_unused_cutoff_and_signed_history(client, django_user_model, monkeypatch):
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    model = django_user_model
    admin = account(model, "admin", "admin")
    PINCredential.objects.create(user=admin, encoded=make_password(PIN))
    never = account(model, "never", "analyst")
    older = account(model, "older", "reviewer", last_login=now - timedelta(days=31))
    boundary = account(model, "boundary", "reviewer", last_login=now - timedelta(days=30))
    account(model, "no-role", last_login=now - timedelta(days=90))
    client.force_login(admin)

    def account_state():
        return (
            list(model.objects.order_by("pk").values()),
            list(model.groups.through.objects.order_by("pk").values()),
        )

    original = account_state()

    def unused(*expected):
        assert_members(client, shown_queues(client.get(ADMIN))["Unused accounts"], expected)

    def post(days, revision, reason="Synthetic access policy", **changes):
        return client.post(
            CHANGE,
            {
                "days": days,
                "revision": revision,
                "reason": reason,
                "signature_username": admin.username,
                "pin": PIN,
                **changes,
            },
        )

    assert b"Not set" in client.get(THRESHOLD).content
    unused(never)
    assert post(0, 1).status_code == 422
    assert post(30, 1, reason="").status_code == 422
    assert post(30, 1, pin="12345678").status_code == 422
    assert PINCredential.objects.get(user=admin).failures == 1
    assert not InactivityThreshold.objects.exists()
    assert post(30, 1).url == THRESHOLD
    assert account_state() == original
    unused(never, older)
    assert post(40, 1).status_code == 422
    assert post(30, 2).status_code == 422
    monkeypatch.setattr(timezone, "now", lambda: now + timedelta(seconds=1))
    assert post(20, 2, reason="Synthetic revised policy").url == THRESHOLD
    assert account_state() == original
    unused(never, older, boundary)
    monkeypatch.setattr(timezone, "now", lambda: now + timedelta(seconds=2))
    assert post("", 3, reason="Synthetic threshold withdrawal").url == THRESHOLD
    assert account_state() == original
    unused(never)

    history = client.get(THRESHOLD)
    events = list(history.context["history"])
    assert [(event.before["days"], event.after["days"]) for event in events] == [
        (20, None),
        (30, 20),
        (None, 30),
    ]
    assert all(event.actor_id == admin.pk for event in events)
    assert b"Synthetic revised policy" in history.content
    assert b"30 days" in history.content
    signatures = ElectronicSignature.objects.filter(
        meaning="inactivity_threshold_changed"
    ).order_by("revision")
    assert [(sig.revision, sig.audit_event_id) for sig in signatures] == [
        (number, event.pk) for number, event in zip((2, 3, 4), reversed(events), strict=True)
    ]


def recorded_rehearsal(admin, *, performed_on=None, kind="recovery"):
    return services.record_rehearsal(
        actor=admin,
        kind=kind,
        title="Synthetic rehearsal",
        performed_on=performed_on or timezone.localdate(),
        release="synthetic-test-release",
        environment="Isolated synthetic instance",
        procedure_ref="SOP-SYN-01",
        acceptance_criteria="Record counts reconcile",
        outcome=Rehearsal.Outcome.MET,
        observations="Synthetic observations",
        reason="Test the oversight dashboard",
    )


@pytest.mark.django_db(transaction=True)
def test_rehearsal_queue_tracks_acceptance_and_withdrawal(client, django_user_model):
    admin = account(django_user_model, "admin", "admin")
    quality = account(django_user_model, "quality", "quality")
    PINCredential.objects.create(user=quality, encoded=make_password(PIN))
    recovery = recorded_rehearsal(admin, performed_on=timezone.localdate() - timedelta(days=3))
    withdrawn = recorded_rehearsal(admin)
    downtime = recorded_rehearsal(admin, kind="downtime")
    client.force_login(admin)
    assert client.get(reverse("validation:rehearsal_accept", args=[recovery.pk])).status_code == 403
    page = client.get(ADMIN)
    assert_members(
        client,
        shown_queues(page)["Awaiting quality acceptance"],
        [recovery, withdrawn, downtime],
        "page_obj",
    )
    assert b"No accepted backup-recovery rehearsal." in page.content

    services.withdraw_rehearsal(
        actor=admin, rehearsal=withdrawn, expected_revision=withdrawn.revision, reason="Synthetic"
    )
    for record in (recovery, downtime):
        services.attach_rehearsal_file(
            actor=admin,
            rehearsal=record,
            upload=SimpleUploadedFile("synthetic.txt", b"Synthetic recovery evidence"),
            description="Synthetic evidence",
        )
        record.refresh_from_db()
        services.accept_rehearsal(
            actor=quality,
            pin=PIN,
            rehearsal=record,
            expected_revision=record.revision,
            reason="Synthetic acceptance",
        )
    page = client.get(ADMIN)
    assert_members(client, shown_queues(page)["Awaiting quality acceptance"], [], "page_obj")
    rehearsal_section = next(s for s in page.context["sections"] if s.section.key == "rehearsals")
    [item] = rehearsal_section.body.items
    assert item.when == recovery.performed_on
    assert item.url == reverse("validation:rehearsal_detail", args=[recovery.pk])


@pytest.mark.django_db(transaction=True)
def test_periodic_reviews_use_reminders_schedule_and_show_first_open(
    client, django_user_model, monkeypatch
):
    model = django_user_model
    admin = account(model, "admin", "admin")
    auditor = account(model, "auditor", "auditor")
    today = timezone.localdate()
    now = timezone.now()
    PINCredential.objects.create(user=auditor, encoded=make_password(PIN))

    def concluded(kind, due_days, concluded_days):
        monkeypatch.setattr(timezone, "now", lambda: now + timedelta(days=concluded_days))
        review = services.open_review(
            actor=auditor,
            kind=kind,
            period_start=today - timedelta(days=60),
            period_end=today - timedelta(days=30),
            procedure_ref="Synthetic SOP",
        )
        return services.conclude_review(
            actor=auditor,
            pin=PIN,
            review=review,
            expected_revision=review.revision,
            reason="Synthetic conclusion",
            outcome="no_findings",
            summary="Synthetic summary",
            next_due=today + timedelta(days=due_days),
            token=reviews.token(reviews.gather(review)),
            quality_records="No incidents in the period" if kind == "system" else "",
        )

    concluded("audit_trail", -5, -10)
    latest = concluded("audit_trail", -2, -7)
    future = concluded("system", 85, -5)
    monkeypatch.setattr(timezone, "now", lambda: now)
    first = services.open_review(
        actor=auditor,
        kind="access",
        period_start=today - timedelta(days=6),
        period_end=today - timedelta(days=1),
        procedure_ref="Synthetic SOP",
    )
    client.force_login(admin)

    def items():
        dashboard = client.get(ADMIN)
        shown_queues(dashboard)
        return {item.label: item for item in dashboard.context["sections"][-1].body.items}

    by_kind = items()
    assert by_kind["Access review"].when is None
    assert by_kind["Access review"].status == f"In progress: {first.label}"
    assert by_kind["Audit trail review"].status == "Overdue by 2 days"
    assert by_kind["Audit trail review"].when == latest.next_due
    assert by_kind["System review"].when == future.next_due
    reminders = list(next_periodic_reviews(today, today + timedelta(days=30)))
    assert [reminder.label for reminder in reminders] == ["Audit trail review"]
    assert reminders[0].href == by_kind["Audit trail review"].url

    ongoing = services.open_review(
        actor=auditor,
        kind="audit_trail",
        period_start=today - timedelta(days=6),
        period_end=today - timedelta(days=1),
        procedure_ref="Synthetic SOP",
        sample_size=1,
    )
    by_kind = items()
    assert by_kind["Audit trail review"].status == f"In progress: {ongoing.label}"
    assert by_kind["Audit trail review"].when == latest.next_due
    assert by_kind["Audit trail review"].url == reverse(
        "validation:review_detail", args=[ongoing.pk]
    )


def test_section_failure_is_local_and_uninstalled_sections_are_hidden(
    client, django_user_model, monkeypatch
):
    admin = account(django_user_model, "admin", "admin")
    client.force_login(admin)

    def fail(*args, **kwargs):
        raise DatabaseError("Synthetic read failure")

    monkeypatch.setattr(
        oversight_dashboard,
        "ADMIN_SECTIONS",
        (
            replace(oversight_dashboard.ADMIN_SECTIONS[0], build=fail),
            *oversight_dashboard.ADMIN_SECTIONS[1:],
        ),
    )
    installed = role_dashboards.apps.is_installed
    monkeypatch.setattr(
        role_dashboards.apps, "is_installed", lambda name: name != "validation" and installed(name)
    )
    response = client.get(ADMIN)
    sections = response.context["sections"]
    assert [section.section.key for section in sections] == [
        "locked-accounts",
        "accounts-to-finish",
        "unused-accounts",
    ]
    assert sections[0].failed and all(not section.failed for section in sections[1:])
    assert response.content.count(b"Not calculated") == 1


def test_query_count_does_not_grow_with_accounts(client, django_user_model, settings):
    model = django_user_model
    admin = account(model, "admin", "admin")
    settings.MFA_REQUIRED_ROLES = frozenset({"analyst"})
    client.force_login(admin)
    client.get(ADMIN)  # The first visit records the current What's new entry.
    with CaptureQueriesContext(connection) as small:
        shown_queues(client.get(ADMIN))
    group = Group.objects.create(name="analyst")
    people = model.objects.bulk_create([model(username=f"synthetic-{i}") for i in range(75)])
    model.groups.through.objects.bulk_create(
        [model.groups.through(user_id=user.pk, group_id=group.pk) for user in people]
    )
    TOTPDevice.objects.bulk_create(
        [TOTPDevice(user=user, name="Synthetic app", confirmed=True) for user in people]
    )
    LoginThrottle.objects.bulk_create(
        [LoginThrottle(user=user, code_failures=CODE_FAILURE_LIMIT) for user in people]
    )
    with CaptureQueriesContext(connection) as large:
        queues = shown_queues(client.get(ADMIN))
    assert len(large) == len(small)
    assert queues["Unused accounts"].count == 75
    assert client.get(queues["Unused accounts"].url).context["page"].paginator.count == 75
    stopped = queues["Two-factor sign-in stopped"]
    third = client.get(stopped.url + "&page=3").context["page"]
    assert len(third) == 15
    assert third.paginator.count == stopped.count == 75


def test_query_count_does_not_grow_with_rehearsals_and_periodic_reviews(client, django_user_model):
    admin = account(django_user_model, "admin", "admin")
    auditor = account(django_user_model, "auditor", "auditor")
    client.force_login(admin)
    client.get(ADMIN)  # Warm the What's new preference.
    with CaptureQueriesContext(connection) as empty:
        page = client.get(ADMIN)
        assert shown_queues(page)["Awaiting quality acceptance"].count == 0
        assert not page.context["sections"][-1].body.items

    today = timezone.localdate()
    for kind in ("access", "audit_trail", "system"):
        services.open_review(
            actor=auditor,
            kind=kind,
            period_start=today - timedelta(days=30),
            period_end=today - timedelta(days=1),
            procedure_ref="Synthetic SOP",
        )
    rehearsals = [recorded_rehearsal(admin) for _ in range(8)]
    with CaptureQueriesContext(connection) as full:
        page = client.get(ADMIN)
        queue = shown_queues(page)["Awaiting quality acceptance"]
        assert len(page.context["sections"][-1].body.items) == 3
    assert len(full) == len(empty)
    assert_members(client, queue, rehearsals, "page_obj")


def check_newly_seeded_admin_dashboard(client, people):
    assert all(user.last_login is None for user in people.values())
    client.force_login(people["admin"])
    unused = shown_queues(client.get(ADMIN))["Unused accounts"]
    expected = [person for role, person in people.items() if role != "admin"]
    page = assert_members(client, unused, expected)
    assert page.content.count(b"Never signed in") == len(expected)


def check_seeded_admin_dashboard(client, people, review, rehearsal):
    client.force_login(people["admin"])
    assert client.get("/").url == ADMIN
    page = client.get(ADMIN)
    queues = shown_queues(page)
    for label, queue in queues.items():
        if label == "Awaiting quality acceptance":
            assert_members(client, queue, [rehearsal], "page_obj")
        else:
            assert_members(client, queue, [])
            assert queue.empty.encode() in page.content
    [item] = page.context["sections"][-1].body.items
    assert item.status == f"In progress: {review.label}"
    assert item.when is None
    assert b"No accepted backup-recovery rehearsal." in page.content
