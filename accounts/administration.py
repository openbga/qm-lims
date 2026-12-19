"""Signed account administration with safe snapshots and serialized administrator guards.

Never use the generic model snapshot on User or PINCredential: hashes are secrets too.
"""

import hashlib
import json
from copy import copy

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from core.audit import record_event
from core.models import ElectronicSignature, PINCredential
from core.services import require_role, verify_pin
from core.session_control import signing_context

from .models import SingleSignOnLink
from .services import ROLES, check_staff_username

ACCOUNT_LOCK = 681241
ACTIONS = {
    "identity": "Update identity",
    "roles": "Assign roles",
    "deactivate": "Deactivate account",
    "reactivate": "Reactivate account",
    "unlock_pin": "Clear PIN lockout",
    "reenroll_pin": "Require PIN re-enrollment",
    "reset_password": "Force password reset",
    "reset_two_factor": "Reset two-factor sign-in",
    "remove_single_sign_on": "Remove organization sign-in link",
}


CREDENTIALS_LOCKED = (
    "This is a shared demonstration account. Its password and signature PIN are published on "
    "the sign-in page and cannot be changed here."
)


def account_lock():
    # Serializes the last-admin predicate, including changes targeting different users.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [ACCOUNT_LOCK])


def reason_required(reason):
    if not reason.strip() or len(reason) > 2000:
        raise ValidationError("Provide a reason of at most 2000 characters.")


def role_names(user):
    return set(user.groups.values_list("name", flat=True))


def last_admin(user):
    return (
        user.is_active
        and "admin" in role_names(user)
        and not get_user_model()
        .objects.filter(is_active=True, groups__name="admin")
        .exclude(pk=user.pk)
        .exists()
    )


def check_role_change(actor, user, roles, *, bootstrap=False):
    if not roles.issubset(ROLES):
        raise ValidationError("Choose recognized laboratory roles.")
    if user.lab_ops_delivery:
        raise PermissionDenied("The Lab Ops delivery account is read-only.")
    before = role_names(user)
    initial_bootstrap = (
        bootstrap
        and actor.is_superuser
        and actor.pk == user.pk
        and not before
        and roles == {"admin"}
        and not get_user_model().objects.filter(is_active=True, groups__name="admin").exists()
    )
    if actor.pk == user.pk and roles - before and not initial_bootstrap:
        raise PermissionDenied(
            "You cannot grant yourself additional roles. Ask another administrator."
        )
    if "admin" not in roles and last_admin(user):
        raise ValidationError("Keep at least one active account with the admin role.")


def safe_snapshot(user):
    from workspaces.access import assigned_roles

    from .two_factor import snapshot as two_factor_snapshot

    credential = PINCredential.objects.filter(user=user).first()
    return {
        "id": user.pk,
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "is_active": user.is_active,
        "roles": sorted(role_names(user)),
        **({"lab_roles": labs} if (labs := assigned_roles(user)) else {}),
        "revision": user.management_revision,
        "password_change_required": user.password_change_required,
        "credentials_locked": user.credentials_locked,
        "session_epoch": user.session_epoch,
        "pin_enrolled": credential is not None,
        "pin_failures": credential.failures if credential else 0,
        "pin_locked_until": credential.locked_until.isoformat()
        if credential and credential.locked_until
        else None,
        **two_factor_snapshot(user),
        # The organization account linked for single sign-on; its subject is not personal data,
        # the label is what the owner saw when linking.
        "single_sign_on": _single_sign_on_snapshot(user),
    }


def _single_sign_on_snapshot(user):
    link = SingleSignOnLink.objects.filter(user_id=user.pk).first()
    if link is None:
        return None
    return {"issuer": link.issuer, "subject": link.subject, "label": link.label}


def _signer(actor, encoded):
    require_role(actor, "admin")
    credential = PINCredential.objects.select_for_update().filter(user=actor).first()
    if (
        credential is None
        or credential.encoded != encoded
        or (credential.locked_until and credential.locked_until > timezone.now())
    ):
        raise ValidationError("Signing credential changed. Try again.")
    signing_context(actor)
    # Actor stays row-locked through commit. Retain its authorized state for the final
    # lifetime check: an intentional change to one's own account revokes future sessions,
    # not the signature authorizing that very change.
    return copy(actor)


def _record(actor, user, action, before, reason, signer_state, lab=None):
    after = safe_snapshot(user)
    if lab is not None:
        before["laboratory"] = after["laboratory"] = lab.identity()
    event = record_event(
        actor=actor, obj=user, action=action, before=before, after=after, reason=reason
    )
    content = {"action": action, "account": after}
    ElectronicSignature.objects.create(
        signer=actor,
        signer_name=actor.get_full_name() or actor.username,
        meaning="account_authorized",
        object_type=user._meta.label_lower,
        object_id=str(user.pk),
        revision=user.management_revision,
        authentication_context=signing_context(signer_state),
        content=content,
        content_hash=hashlib.sha256(
            json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        audit_event=event,
    )
    if lab is not None:
        from workspaces.schemas import workspace

        # Keep a lab's access reviews independent of whoever changed its grants.
        # Only this lab's changes are visible here. The signed event remains central.
        with workspace(lab), transaction.atomic():
            record_event(
                actor=actor,
                obj=user,
                action=action,
                before={"roles": before.get("lab_roles", {}).get(lab.code, [])},
                after={
                    "roles": after.get("lab_roles", {}).get(lab.code, []),
                    "account_event": str(event.pk),
                    "revision": user.management_revision,
                },
                reason=reason,
            )
    return user


@sensitive_variables()
def create_account(*, actor, pin, username, first_name, last_name, email, password, roles, reason):
    require_role(actor, "admin")
    reason_required(reason)
    check_staff_username(username)
    roles = set(roles)
    if not roles.issubset(ROLES):
        raise ValidationError("Choose recognized laboratory roles.")
    signing_context(actor)
    encoded = verify_pin(actor, pin)  # Failure counters survive a rejected account transaction.
    with transaction.atomic():
        account_lock()
        actor = get_user_model().objects.select_for_update().get(pk=actor.pk)
        signer_state = _signer(actor, encoded)
        user = get_user_model()(
            username=username,
            first_name=first_name,
            last_name=last_name,
            email=email,
            password_change_required=True,
        )
        validate_password(password, user)
        user.set_password(password)
        user.full_clean()
        user.save()
        from django.contrib.auth.models import Group

        user.groups.set([Group.objects.get_or_create(name=role)[0] for role in sorted(roles)])
        return _record(actor, user, "account.created", {}, reason, signer_state)


@sensitive_variables()
def change_account(
    *,
    actor,
    user,
    expected_revision,
    action,
    pin,
    reason,
    lab=None,
    roles=None,
    first_name=None,
    last_name=None,
    email=None,
    temporary_password=None,
):
    require_role(actor, "admin")
    reason_required(reason)
    if (action not in ACTIONS or lab is not None) and action != "lab_roles":
        raise ValidationError("Choose an account action.")
    signing_context(actor)
    encoded = verify_pin(actor, pin)
    with transaction.atomic():
        account_lock()
        locked = {
            u.pk: u
            for u in get_user_model()
            .objects.select_for_update()
            .filter(pk__in=[actor.pk, user.pk])
            .order_by("pk")
        }
        actor, user = locked[actor.pk], locked[user.pk]
        signer_state = _signer(actor, encoded)
        if user.lab_ops_delivery:
            raise PermissionDenied("The Lab Ops delivery account is read-only.")
        if user.management_revision != expected_revision:
            raise ValidationError("Account changed. Reload and review before signing.")
        before = safe_snapshot(user)
        # Written columns; the stored password hash is written only when it is being replaced.
        changed = ["management_revision", "session_epoch"]
        if action == "lab_roles":
            from workspaces.access import replace_roles

            if lab is None:
                raise ValidationError("Choose a laboratory.")
            lab = replace_roles(actor, user, lab, set(roles or []))
        elif action == "roles":
            from django.contrib.auth.models import Group

            roles = set(roles or [])
            check_role_change(actor, user, roles)
            user.groups.set([Group.objects.get_or_create(name=r)[0] for r in sorted(roles)])
        elif action == "identity":
            user.first_name, user.last_name, user.email = first_name, last_name, email
            changed += ["first_name", "last_name", "email"]
        elif action == "deactivate":
            if not user.is_active:
                raise ValidationError("This account is already inactive.")
            if last_admin(user):
                raise ValidationError("Keep at least one active account with the admin role.")
            user.is_active = False
            changed.append("is_active")
        elif action == "reactivate":
            if user.is_active:
                raise ValidationError("This account is already active.")
            user.is_active = True
            changed.append("is_active")
        elif action in {"unlock_pin", "reenroll_pin"}:
            credential = PINCredential.objects.select_for_update().filter(user=user).first()
            if credential is None:
                raise ValidationError("This account has no enrolled PIN.")
            if action == "reenroll_pin":
                credential.delete()
            else:
                credential.failures, credential.locked_until = 0, None
                credential.save(update_fields=["failures", "locked_until"])
        elif action == "reset_password":
            if temporary_password:
                validate_password(temporary_password, user)
                user.set_password(temporary_password)
                changed.append("password")
            elif not user.has_usable_password():
                raise ValidationError(
                    "Set a temporary password for an account without a usable password."
                )
            user.password_change_required = True
            changed.append("password_change_required")
            # Whoever knew the old password could have linked their own organization account;
            # after a reset the owner links again.
            SingleSignOnLink.objects.filter(user_id=user.pk).delete()
        elif action == "reset_two_factor":
            from . import two_factor

            if actor.pk == user.pk:
                raise PermissionDenied(
                    "Change your own two-factor sign-in on the Two-factor sign-in page."
                )
            if not two_factor.set_up_anything(user):
                raise ValidationError("This account has not set up two-factor sign-in.")
            two_factor.reset(user)
        elif action == "remove_single_sign_on":
            from . import single_sign_on

            if actor.pk == user.pk:
                raise PermissionDenied(
                    "Unlink your own organization account on the Organization sign-in page."
                )
            if not SingleSignOnLink.objects.select_for_update().filter(user_id=user.pk).exists():
                raise ValidationError("This account is not linked to an organization account.")
            single_sign_on.remove(user)
        if action in {"reenroll_pin", "reset_password"} and user.credentials_locked:
            # The administrator replaces a published credential, so the owner must be able to
            # set the next one; the account stops being a shared demonstration account.
            user.credentials_locked = False
            changed.append("credentials_locked")
        user.management_revision += 1
        user.session_epoch += 1
        user.full_clean()
        user.save(update_fields=changed)
        return _record(actor, user, f"account.{action}", before, reason, signer_state, lab)


@sensitive_variables()
def change_own_password(*, actor, current_password, password, reason):
    from .authentication import confirm_password

    reason_required(reason)
    # Commits the failure count or the reset first, so refusing the new password cannot undo it.
    verified = confirm_password(actor, current_password)
    if verified is None:
        raise PermissionDenied("Current password was not accepted.")
    with transaction.atomic():
        account_lock()
        user = get_user_model().objects.select_for_update().get(pk=actor.pk)
        if not user.is_active or user.password != verified:  # Changed since the confirmation.
            raise PermissionDenied("Current password was not accepted.")
        if user.credentials_locked:
            raise PermissionDenied(CREDENTIALS_LOCKED)
        validate_password(password, user)
        if user.check_password(password):
            raise ValidationError("Choose a different password.")
        before = safe_snapshot(user)
        user.set_password(password)
        user.password_change_required = False
        user.management_revision += 1
        user.session_epoch += 1
        user.save(
            update_fields=[
                "password",
                "password_change_required",
                "management_revision",
                "session_epoch",
            ]
        )
        record_event(
            actor=user,
            obj=user,
            action="account.password_changed",
            before=before,
            after=safe_snapshot(user),
            reason=reason,
        )
    return user


@transaction.atomic
def lock_credentials(*, actor, users, reason):
    """Stop shared demonstration accounts changing their own password and PIN.

    For accounts whose credentials are about to be published in the sign-in announcement. An
    administrator's forced password reset or PIN re-enrollment ends the lock.
    """
    require_role(actor, "admin")
    reason_required(reason)
    account_lock()
    locked = (
        get_user_model()
        .objects.select_for_update()
        .filter(pk__in=[user.pk for user in users], credentials_locked=False)
        .order_by("pk")
    )
    for user in locked:
        before = safe_snapshot(user)
        user.credentials_locked = True
        user.management_revision += 1
        user.save(update_fields=["credentials_locked", "management_revision"])
        record_event(
            actor=actor,
            obj=user,
            action="account.credentials_locked",
            before=before,
            after=safe_snapshot(user),
            reason=reason,
        )
