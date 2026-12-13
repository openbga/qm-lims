"""Administrator account queues and the shared rehearsal and periodic-review sections."""

from urllib.parse import urlencode

from django.urls import reverse

from .role_dashboards import Body, Item, Queue, Section

ADMIN = ("admin",)


def _account_queue(label, users, empty, **params):
    return Queue(
        label,
        users.count(),
        url=f"{reverse('accounts:user_list')}?{urlencode(params)}",
        empty=empty,
    )


def locked_accounts(user, today, now):
    from accounts.account_lists import account_states, needing_attention

    return Body(
        [
            _account_queue(
                "Locked accounts",
                needing_attention(account_states(now), "locked", now),
                "No active accounts have a current sign-in or signature PIN lock.",
                attention="locked",
            )
        ]
    )


def accounts_to_finish(user, today, now):
    from accounts.account_lists import account_states, needing_attention, with_two_factor

    users = account_states(now)
    return Body(
        [
            _account_queue(
                "Password change required",
                needing_attention(users, "password", now),
                "No active accounts must replace their password.",
                attention="password",
            ),
            _account_queue(
                "Required two-factor sign-in is off",
                with_two_factor(users, "required"),
                "No active accounts are missing required two-factor sign-in.",
                two_factor="required",
            ),
            _account_queue(
                "No signature PIN",
                needing_attention(users, "pin", now),
                "No active accounts with a laboratory role are missing a signature PIN.",
                attention="pin",
            ),
        ]
    )


def unused_accounts(user, today, now):
    from accounts.account_lists import account_states, needing_attention
    from accounts.inactivity import current_threshold

    days = current_threshold().days
    if days is None:
        note = (
            "No inactivity threshold is set. Only accounts that have never signed in are counted."
        )
    else:
        note = f"Inactivity threshold: {days} {'day' if days == 1 else 'days'}."
    return Body(
        [
            _account_queue(
                "Unused accounts",
                needing_attention(account_states(now), "unused", now, days=days),
                "No active accounts with a laboratory role meet the unused criteria.",
                attention="unused",
            )
        ],
        note=note,
    )


def rehearsals(user, today, now):
    from core.services import require_role
    from validation.models import Rehearsal
    from validation.services import READ_ROLES, rehearsal_status
    from validation.views import rehearsal_url, rehearsals_awaiting_acceptance

    require_role(user, *READ_ROLES)
    queue = Queue(
        "Awaiting quality acceptance",
        rehearsals_awaiting_acceptance().count(),
        url=f"{reverse('validation:rehearsal_list')}?status={Rehearsal.State.RECORDED}",
        empty="No rehearsals await quality acceptance.",
    )
    latest = (
        Rehearsal.objects.filter(state=Rehearsal.State.ACCEPTED, kind=Rehearsal.Kind.RECOVERY)
        .order_by("-performed_on", "-accepted_at", "-pk")
        .first()
    )
    if latest is None:
        return Body([queue], note="No accepted backup-recovery rehearsal.")
    label, tone = rehearsal_status(latest)
    item = Item(latest.label, rehearsal_url(latest), latest.performed_on, label, tone, dated=True)
    return Body(
        [queue],
        [item],
        items_title="Last accepted backup-recovery rehearsal",
        items_when="Performed",
    )


def periodic_reviews(user, today, now):
    from core.services import require_role
    from planning.reminders import next_periodic_reviews
    from validation.services import REVIEW_READERS

    require_role(user, *REVIEW_READERS)
    items = [
        Item(review.label, review.href, review.on, review.status, review.tone, dated=True)
        for review in next_periodic_reviews(today, include_first_open=True)
    ]
    return Body(
        [],
        items,
        items_title="Review",
        items_when="Due date",
        note="" if items else "No periodic reviews are scheduled or in progress.",
    )


ADMIN_SECTIONS = (
    Section("locked-accounts", "Locked accounts", "work", ADMIN, ("accounts",), locked_accounts),
    Section(
        "accounts-to-finish", "Accounts to finish", "work", ADMIN, ("accounts",), accounts_to_finish
    ),
    Section("unused-accounts", "Unused accounts", "work", ADMIN, ("accounts",), unused_accounts),
    Section("rehearsals", "Rehearsals", "work", ADMIN, ("validation",), rehearsals),
    Section(
        "periodic-reviews",
        "Periodic reviews",
        "work",
        ADMIN,
        ("planning", "validation"),
        periodic_reviews,
    ),
)
