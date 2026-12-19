"""One account working in two laboratories with independently signed assignments."""

import pytest
from django.urls import reverse
from helpers import browser_page, login, sign
from playwright.sync_api import expect

from accounts.tests.test_administration import PASSWORD, PIN
from accounts.tests.test_administration import users as users  # noqa: F401
from tests.test_workspaces import additional as additional  # noqa: F401
from workspaces.models import Assignment


@pytest.mark.django_db(transaction=True)
def test_assign_open_two_labs_and_revoke(users, additional, live_server, artifacts):
    manager, member = users["manager"], users["member"]
    origin = live_server.url
    account = origin + reverse("accounts:user_detail", args=[member.pk])
    laboratory = str(additional)
    with browser_page() as admin:
        login(admin, live_server, manager, PASSWORD)

        def assign(allow):
            admin.goto(account)
            admin.get_by_role("link", name="Assign laboratory roles", exact=True).click()
            expect(
                admin.get_by_text("South · Physical (physical)", exact=True).first
            ).to_be_visible()
            reviewer = admin.get_by_role("checkbox", name="Reviewer")
            if allow:
                reviewer.check()
            else:
                expect(reviewer).to_be_checked()
                reviewer.uncheck()
            assert (
                sign(
                    admin,
                    manager.username,
                    "Sign and assign laboratory roles",
                    "Coverage at South",
                    PIN,
                )
                == 302
            )
            expect(admin).to_have_url(account)
            expect(admin.get_by_text("Account updated.", exact=False).first).to_be_visible()

        assign(True)
        context = admin.context.browser.new_context()
        try:
            north = context.new_page()
            login(north, live_server, member, PASSWORD)
            north.goto(origin + "/lots/")
            expect(north.get_by_role("link", name="New material lot").first).to_be_visible()
            south = context.new_page()
            south.set_viewport_size({"width": 390, "height": 844})
            south.goto(origin + "/accounts/access/")
            south.get_by_role("link", name=laboratory, exact=True).click()
            expect(south).to_have_url(origin + "/labs/physical/dashboard/reviewer/")
            south.goto(origin + "/labs/physical/lots/")
            expect(south.get_by_role("link", name="New material lot")).to_have_count(0)
            expect(south.get_by_role("link", name="Switch laboratory")).to_be_visible()
            assert south.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            south.screenshot(path=str(artifacts / "south-laboratory.png"))
            south.get_by_role("link", name="Clients", exact=True).click()
            expect(south).to_have_url(origin + "/labs/physical/clients/")
            expect(south.get_by_role("link", name="New client")).to_have_count(0)
            north.reload()
            expect(north).to_have_url(origin + "/lots/")
            expect(north.get_by_role("link", name="New material lot").first).to_be_visible()
            assign(False)
            south.reload()
            expect(south.get_by_role("button", name="Sign in", exact=True)).to_be_visible()
            login(south, live_server, member, PASSWORD)
            assert south.goto(origin + "/labs/physical/lots/").status == 404
        finally:
            context.close()
    assert not Assignment.objects.filter(user=member).exists()
    assert member.groups.get().name == "analyst"
