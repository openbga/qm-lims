"""CoA issue, amendment, withdrawal and retrieval.

Signed transitions use the shared `sign_transition` contract: the report head is locked, the lot
is locked and the evidence recollected and compared with what the signer reviewed, the PDF is
rendered inside the same transaction, and signature, audit event, version row and head update
commit together. Any failure, including a render failure, leaves no issued version.

A withdrawal is signed on the head too (meaning ``withdrawn``) and is final: the certificate
stops being valid, every issued version and its PDF bytes stay exactly as issued and can still
be read, and it is never amended again. A later certificate for the same lot and recipient is a
new series with its own number. The withdrawal lists the recipients to notify (or why no one
needs a notice); quality can add one found later. That a listed recipient was told is recorded
afterwards as append-only `RecipientNotification` evidence, or a quality person signs that it
cannot be notified. Neither changes the head or its signed revision.
"""

import hashlib
import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from core.audit import record_event, snapshot
from core.models import ElectronicSignature
from core.services import require_role, sign_transition, verify_pin
from core.session_control import signing_context
from quality import authority
from quality.models import Lot

from . import certificate_data, issuer
from . import evidence as ev
from .models import (
    ListedRecipient,
    RecipientList,
    RecipientNotification,
    Report,
    ReportVersion,
    unsettled_recipients,
)
from .render import PDF_FORMAT, RenderError, render_certificate

logger = logging.getLogger(__name__)
READ_ROLES = ("analyst", "reviewer", "quality", "admin", "auditor")
ISSUE_ROLE = "quality"
HISTORY_ROLES = ("quality", "auditor", "admin")
WITHDRAWN = (
    "This certificate was withdrawn; it is not amended. A new certificate for the lot is issued "
    "as a new numbered certificate."
)
NOT_ISSUED = "Only an issued certificate can be withdrawn."
ALREADY_WITHDRAWN = "This certificate is already withdrawn."
NOT_WITHDRAWN = "A recipient notification is recorded only for a withdrawn certificate."
NOT_WITHDRAWN_LIST = "Recipients are listed only for a withdrawn certificate."
NOT_LISTED = (
    "A notice names a recipient listed for this certificate. Add the recipient first if it is "
    "missing."
)
NO_DATA = (
    "This version was issued before certificate data was produced. Its PDF is the issued record."
)


def require_reader(actor):
    require_role(actor, *READ_ROLES)


def scope_label(scope):
    """How a certificate's scope reads in a sentence."""
    return f"for scope {scope}" if scope else "for all of the lot's requirements"


def display_name(user):
    return user.get_full_name() or user.get_username()


def preview(lot, scope=""):
    """Current evidence, its hash and any blockers (no mutation, no authorization); with a
    scope, also what stops a certificate for that scope of the lot."""
    evidence = ev.collect_evidence(lot)
    return evidence, ev.canonical_hash(evidence), ev.blockers(evidence, scope)


def lock_account(actor):
    """The actor's account row first, FOR NO KEY UPDATE: it serializes with the same person's
    signing (which locks the account FOR UPDATE before any record) without blocking the
    foreign-key checks that rows referencing the account take at commit."""
    get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)


@transaction.atomic
def open_report(*, actor, lot, recipient, scope=""):
    """Create (or fetch) the CoA series head for a released lot and recipient, for all of the
    lot's requirements or for one scope of the lot. The scope is fixed with the head."""
    require_role(actor, ISSUE_ROLE)
    recipient = recipient.strip()
    scope = (scope or "").strip()
    lock_account(actor)
    locked = Lot.objects.select_for_update().get(pk=lot.pk)
    if locked.state != "released":
        raise ValidationError("A certificate needs a lot with a signed QC disposition.")
    # The current series for this recipient; a withdrawn one is never reused.
    existing = (
        Report.objects.select_for_update()
        .filter(lot=locked, recipient=recipient)
        .exclude(state="withdrawn")
        .first()
    )
    if existing and existing.scope != scope and existing.state == "draft":
        # Opened but never issued (signing failed after the head was opened): it is opened
        # again for this scope. Nothing was issued under it, so nothing else changes.
        before = existing.scope
        existing.scope = scope
        existing.save(update_fields=["scope"])
        record_event(
            actor=actor,
            action="report.scope_changed",
            obj=existing,
            before={"scope": before},
            after={"scope": scope},
            reason="Certificate record not yet issued, opened again for another scope.",
        )
        return existing
    if existing:
        if existing.scope != scope:
            raise ValidationError(
                f"{existing.number} is already open for this recipient, "
                f"{scope_label(existing.scope)}. Amend it, or withdraw it before issuing a "
                f"certificate {scope_label(scope)}."
            )
        return existing
    sequence = (Report.objects.filter(lot=locked).count()) + 1
    report = Report.objects.create(
        lot=locked,
        recipient=recipient,
        scope=scope,
        sequence=sequence,
        number=f"CoA-{locked.number}-{sequence}",
        created_by=actor,
    )
    record_event(
        actor=actor,
        action="report.opened",
        obj=report,
        after=snapshot(report),
        reason="Certificate record opened for signed issuance.",
    )
    return report


@sensitive_variables("pin")
def _transition(*, actor, pin, report, kind, expected_version, evidence_hash, reason, remarks):
    meaning = "issued" if kind == "issue" else "amended"
    reason = reason.strip()
    remarks = remarks.strip()
    if not reason:
        raise ValidationError("A reason is required.")

    def apply(locked):
        if locked.state == "withdrawn":
            raise ValidationError(WITHDRAWN)
        if kind == "issue" and locked.version_count:
            raise ValidationError("This certificate is already issued; amend it instead.")
        if locked.version_count != expected_version:
            raise ValidationError("The certificate changed since you reviewed it. Review again.")
        if kind == "amendment" and not locked.version_count:
            raise ValidationError("Only an issued certificate can be amended.")
        lot = Lot.objects.select_for_update().get(pk=locked.lot_id)
        evidence = ev.collect_evidence(lot)
        current_hash = ev.canonical_hash(evidence)
        if current_hash != evidence_hash:
            raise ValidationError("The evidence changed since you reviewed it. Review again.")
        problems = ev.blockers(evidence, locked.scope)
        if problems:
            raise ValidationError(["Certificate cannot be issued:", *problems])
        if ev.independence_conflict(evidence, actor):
            raise PermissionDenied("You cannot issue a certificate for records you authored.")
        # Under the head and lot locks, after the signer's: the qualifications relied on.
        try:
            relied = authority.authorize(actor, lot, authority.CERTIFICATE)
        except ValidationError as exc:
            raise PermissionDenied(" ".join(exc.messages)) from exc
        previous = locked.versions.order_by("-number").first()
        # The exact server time that sign_transition persists as the signature's signed_at.
        issued_at = locked._signing_timestamp
        number = locked.version_count + 1
        snap = {
            **evidence,
            "evidence_hash": current_hash,
            "report": {
                "number": locked.number,
                "version": number,
                "kind": kind,
                "recipient": locked.recipient,
                "scope": locked.scope,
                "remarks": remarks,
                "reason": reason,
                "amends_version": previous.number if previous else None,
                "issued_by": display_name(actor),
                "issued_by_id": actor.pk,
                "issued_at": ev.iso(issued_at),
                "lot_revision": lot.revision,
            },
        }
        # Only a certificate its lot's rule sets reserve carries it; others keep their shape.
        if relied:
            snap["report"][authority.AUTHORIZATION] = relied
        synthetic = getattr(settings, "REPORT_SYNTHETIC_DATA_NOTICE", True)
        try:
            # The certificate data states what the PDF prints; the PDF embeds these bytes.
            content = certificate_data.encode(certificate_data.build(snap, synthetic=synthetic))
            data = render_certificate(snap, data=content, synthetic_notice=synthetic)
        except RenderError as exc:
            raise ValidationError(f"The certificate could not be rendered: {exc}") from exc
        except Exception as exc:  # building the data failed: nothing is issued
            logger.exception("Certificate data could not be built")
            raise ValidationError(
                "The certificate could not be rendered: its data could not be built."
            ) from exc
        content_sha256 = hashlib.sha256(content).hexdigest()
        ReportVersion.objects.create(
            report=locked,
            number=number,
            kind=kind,
            supersedes=previous,
            reason=reason,
            remarks=remarks,
            issued_by=actor,
            issued_at=issued_at,
            lot_revision=lot.revision,
            report_revision=locked.revision + 1,
            evidence_hash=current_hash,
            snapshot=snap,
            snapshot_hash=ev.canonical_hash(snap),
            pdf=data,
            pdf_sha256=hashlib.sha256(data).hexdigest(),
            pdf_size=len(data),
            pdf_format=PDF_FORMAT,
            data=content,
            data_sha256=content_sha256,
        )
        locked.state = "issued"
        locked.version_count = number
        locked.current_snapshot_hash = ev.canonical_hash(snap)
        locked.current_pdf_sha256 = hashlib.sha256(data).hexdigest()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=report,
        expected_revision=report.revision,
        meaning=meaning,
        prepare=issuer.lock_current,
        reason=reason,
        permission=ISSUE_ROLE,
        apply=apply,
    )


@sensitive_variables("pin")
def _issue_preflight(*, actor, pin, lot, evidence_hash, reason, scope):
    """Every refusal that can be decided before a series head exists, so a refused issue does
    not leave a numbered head behind. All of it is rechecked under lock when signing; a failed
    PIN is recorded by `verify_pin` in its own transaction, as for any signing."""
    require_role(actor, ISSUE_ROLE)
    if not reason.strip():
        raise ValidationError("A reason is required.")
    signing_context(actor)
    evidence, current_hash, problems = preview(lot, scope)
    if current_hash != evidence_hash:
        raise ValidationError("The evidence changed since you reviewed it. Review again.")
    if problems:
        raise ValidationError(["Certificate cannot be issued:", *problems])
    if ev.independence_conflict(evidence, actor):
        raise PermissionDenied("You cannot issue a certificate for records you authored.")
    if refused := authority.refusal(actor, lot, authority.CERTIFICATE):
        raise PermissionDenied(refused)
    verify_pin(actor, pin)


@sensitive_variables("pin")
def issue_report(*, actor, pin, lot, recipient, evidence_hash, reason, remarks="", scope=""):
    """Sign and issue version 1 for a released lot (creating the series head if needed), for
    all of the lot's requirements or, with ``scope``, for one scope of the lot: its
    specification's tests and limits, refused unless every result meets them."""
    scope = (scope or "").strip()
    _issue_preflight(
        actor=actor, pin=pin, lot=lot, evidence_hash=evidence_hash, reason=reason, scope=scope
    )
    report = open_report(actor=actor, lot=lot, recipient=recipient, scope=scope)
    return _transition(
        actor=actor,
        pin=pin,
        report=report,
        kind="issue",
        expected_version=0,
        evidence_hash=evidence_hash,
        reason=reason,
        remarks=remarks,
    )


@sensitive_variables("pin")
def amend_report(*, actor, pin, report, expected_version, evidence_hash, reason, remarks=""):
    """Sign an amendment: a new version that supersedes, and never alters, the issued one.
    A signer without a qualification the lot's rule sets reserve certificates for is refused
    before the PIN is checked; signing checks it again under the locks."""
    require_role(actor, ISSUE_ROLE)
    if refused := authority.refusal(actor, report.lot, authority.CERTIFICATE):
        raise PermissionDenied(refused)
    return _transition(
        actor=actor,
        pin=pin,
        report=report,
        kind="amendment",
        expected_version=expected_version,
        evidence_hash=evidence_hash,
        reason=reason,
        remarks=remarks,
    )


def withdraw_refusal(report):
    """Why this certificate cannot be withdrawn now, or "" (rechecked under lock when signing)."""
    if report.state == "withdrawn":
        return ALREADY_WITHDRAWN
    if report.state != "issued":
        return NOT_ISSUED
    return ""


NAME_LENGTH = 160
NO_RECIPIENT_TOGETHER = (
    "List the recipients, or say why no one outside the laboratory needs a notice, not both."
)
NO_RECIPIENT_MISSING = (
    "List each recipient the certificate was sent to, or say why no one outside the laboratory "
    "needs a notice."
)


def recipient_names(names):
    """The distinct recipient names of a list as typed, surrounding white space trimmed, in
    order. Raises a ValidationError for a name that is too long."""
    found = []
    for name in names:
        name = (name or "").strip()
        if not name or name in found:
            continue
        if len(name) > NAME_LENGTH:
            raise ValidationError(
                {"recipients": f"A recipient name has at most {NAME_LENGTH} characters."}
            )
        found.append(name)
    return found


@sensitive_variables("pin")
def withdraw_report(
    *,
    actor,
    pin,
    report,
    expected_revision,
    reason,
    reference="",
    recipients=None,
    no_recipient_reason="",
):
    """Sign the withdrawal of an issued certificate (meaning ``withdrawn``): final, and every
    issued version stays as issued. There is no independence rule: withdrawal protects the
    recipient, so the quality person who issued the certificate may withdraw it.

    The withdrawal lists each recipient the certificate was sent to (``recipients``; by default
    its named recipient), or says why no one outside the laboratory needs a notice
    (``no_recipient_reason``). The list is written with the signature, and the certificate
    awaits notification until each listed recipient has a notice or a signed statement."""
    reason = reason.strip()
    reference = reference.strip()
    no_recipient_reason = (no_recipient_reason or "").strip()
    if recipients is None:
        recipients = [] if no_recipient_reason else [report.recipient]
    names = recipient_names(recipients)
    if names and no_recipient_reason:
        raise ValidationError(NO_RECIPIENT_TOGETHER)
    if not names and not no_recipient_reason:
        raise ValidationError({"recipients": NO_RECIPIENT_MISSING})

    def apply(locked):
        if refused := withdraw_refusal(locked):
            raise ValidationError(refused)
        moment = locked._signing_timestamp
        locked.state = "withdrawn"
        locked.withdrawn_at = moment
        locked.withdrawal_reason = reason
        locked.withdrawal_reference = reference
        # Checked at commit against the withdrawal (migrations/0008).
        RecipientList.objects.create(
            report=locked,
            created_at=moment,
            no_recipient_reason=no_recipient_reason,
            no_recipient_at=moment if no_recipient_reason else None,
        )
        for name in names:
            ListedRecipient.objects.create(
                report=locked,
                name=name,
                origin=ListedRecipient.Origin.WITHDRAWAL,
                listed_by=actor,
                listed_at=moment,
            )
        record_event(
            actor=actor,
            action="report.recipients_listed",
            obj=locked,
            after={"recipients": names, "no_recipient_reason": no_recipient_reason},
            reason=(
                "Recipients to notify of the withdrawal: " + "; ".join(names) + "."
                if names
                else f"No recipient needs a notice: {no_recipient_reason}"
            ),
        )

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=report,
        expected_revision=expected_revision,
        meaning="withdrawn",
        reason=reason,
        permission=ISSUE_ROLE,
        apply=apply,
    )


def withdrawal_signature(report):
    """The electronic signature that withdrew this certificate, or None."""
    if report.state != "withdrawn":
        return None
    return ElectronicSignature.objects.filter(
        object_type="reporting.report", object_id=str(report.pk), meaning="withdrawn"
    ).first()


@transaction.atomic
def record_notification(*, actor, report, recipient, notified_on, means, evidence_ref, note=""):
    """Record that a recipient was told that the certificate is withdrawn. Append-only
    evidence: the certificate's head and its signed revision do not change."""
    require_role(actor, ISSUE_ROLE)
    recipient = (recipient or "").strip()
    evidence_ref = (evidence_ref or "").strip()
    note = (note or "").strip()
    lock_account(actor)
    locked = Report.objects.select_for_update().get(pk=report.pk)
    if locked.state != "withdrawn":
        raise ValidationError(NOT_WITHDRAWN)
    errors = {}
    if not recipient:
        errors["recipient"] = "Choose the recipient who was notified."
    elif not locked.listed_recipients.filter(name=recipient).exists():
        errors["recipient"] = NOT_LISTED
    if means not in RecipientNotification.Means.values:
        errors["means"] = "Choose how the recipient was notified."
    elif means == RecipientNotification.Means.OTHER and not note:
        errors["note"] = "Describe how the recipient was notified."
    if not evidence_ref:
        errors["evidence_ref"] = "Say where the notice and any acknowledgement are kept."
    elif len(evidence_ref) > RecipientNotification._meta.get_field("evidence_ref").max_length:
        errors["evidence_ref"] = "Ensure this value has at most 200 characters."
    withdrawn_on = timezone.localdate(locked.withdrawn_at)
    if notified_on is None:
        errors["notified_on"] = "Give the date the recipient was notified."
    elif notified_on > timezone.localdate():
        errors["notified_on"] = "The date notified cannot be in the future."
    elif notified_on < withdrawn_on:
        errors["notified_on"] = (
            f"The certificate was withdrawn on {withdrawn_on.isoformat()}; the date notified "
            "cannot be earlier."
        )
    if errors:
        raise ValidationError(errors)
    notification = RecipientNotification.objects.create(
        report=locked,
        recipient=recipient,
        notified_on=notified_on,
        means=means,
        evidence_ref=evidence_ref,
        note=note,
        recorded_by=actor,
    )
    record_event(
        actor=actor,
        action="report.recipient_notified",
        obj=locked,
        after={"notification": notification.pk, **snapshot(notification)},
        reason=f"{recipient} notified of the withdrawal ({notification.get_means_display()}).",
    )
    return notification


def waiting_recipients(report):
    """The listed recipients of a certificate still waiting for a notice or a statement."""
    return list(unsettled_recipients().filter(report=report))


@transaction.atomic
def add_recipient(*, actor, report, name, reason):
    """List a recipient found after the withdrawal, with a reason; no signature. The
    certificate awaits notification again until that recipient has a notice or a statement."""
    require_role(actor, ISSUE_ROLE)
    reason = (reason or "").strip()
    lock_account(actor)
    locked = Report.objects.select_for_update().get(pk=report.pk)
    if locked.state != "withdrawn":
        raise ValidationError(NOT_WITHDRAWN_LIST)
    errors = {}
    names = recipient_names([name])
    if not names:
        errors["name"] = "Name the recipient."
    elif locked.listed_recipients.filter(name=names[0]).exists():
        errors["name"] = f"{names[0]} is already listed."
    if not reason:
        errors["reason"] = "Say why this recipient is added after the withdrawal."
    if errors:
        raise ValidationError(errors)
    recipient = ListedRecipient.objects.create(
        report=locked,
        name=names[0],
        origin=ListedRecipient.Origin.ADDED,
        reason=reason,
        listed_by=actor,
        listed_at=timezone.now(),
    )
    record_event(
        actor=actor,
        action="report.recipient_added",
        obj=locked,
        after={"recipient": recipient.pk, **snapshot(recipient)},
        reason=f"{recipient.name} added to the recipients to notify: {reason}",
    )
    return recipient


def unreachable_refusal(recipient):
    """Why quality cannot state that this listed recipient cannot be notified, or ""."""
    if recipient.unreachable:
        return "A statement that this recipient cannot be notified is already signed."
    if RecipientNotification.objects.filter(
        report_id=recipient.report_id, recipient=recipient.name
    ).exists():
        return f"{recipient.name} was notified."
    return ""


@sensitive_variables("pin")
def state_unreachable(*, actor, pin, recipient, reason, expected_revision=None):
    """Sign (meaning ``recipient_unreachable``) that a listed recipient cannot be notified, with
    the reason. The recipient no longer keeps the certificate waiting. One quality signature, as
    for the withdrawal; no second person."""
    reason = (reason or "").strip()

    def lock():
        Report.objects.select_for_update().get(pk=recipient.report_id)

    def apply(locked):
        if refused := unreachable_refusal(locked):
            raise ValidationError(refused)
        locked.unreachable_reason = reason
        locked.unreachable_at = locked._signing_timestamp
        # Also on the certificate's own history (the signature is on the listed recipient).
        record_event(
            actor=actor,
            action="report.recipient_unreachable",
            obj=locked.report,
            after={"recipient": locked.pk, "name": locked.name, "reason": reason},
            reason=f"{locked.name} cannot be notified of the withdrawal: {reason}",
        )

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=recipient,
        expected_revision=recipient.revision if expected_revision is None else expected_revision,
        meaning="recipient_unreachable",
        reason=reason,
        permission=ISSUE_ROLE,
        apply=apply,
        prepare=lock,
    )


def no_recipient_refusal(recipient_list):
    """Why quality cannot state that no recipient needs a notice, or ""."""
    if recipient_list.no_recipient_reason:
        return "A reason why no recipient needs a notice is already recorded."
    if ListedRecipient.objects.filter(report_id=recipient_list.report_id).exists():
        return "This certificate lists recipients: record a notice or a statement for each."
    return ""


@sensitive_variables("pin")
def state_no_recipient(*, actor, pin, recipient_list, reason, expected_revision=None):
    """Sign (meaning ``no_recipient``) why no one outside the laboratory needs a notice, for a
    certificate withdrawn before recipients were listed that names no one."""
    reason = (reason or "").strip()

    def lock():
        Report.objects.select_for_update().get(pk=recipient_list.report_id)

    def apply(locked):
        if refused := no_recipient_refusal(locked):
            raise ValidationError(refused)
        locked.no_recipient_reason = reason
        locked.no_recipient_at = locked._signing_timestamp
        record_event(
            actor=actor,
            action="report.no_recipient",
            obj=locked.report,
            after={"recipient_list": locked.pk, "reason": reason},
            reason=f"No recipient needs a notice of the withdrawal: {reason}",
        )

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=recipient_list,
        expected_revision=(
            recipient_list.revision if expected_revision is None else expected_revision
        ),
        meaning="no_recipient",
        reason=reason,
        permission=ISSUE_ROLE,
        apply=apply,
        prepare=lock,
    )


def signature_for(version):
    """The electronic signature that issued this version."""
    return ElectronicSignature.objects.filter(
        object_type="reporting.report",
        object_id=str(version.report_id),
        revision=version.report_revision,
    ).first()


def read_pdf(*, actor, version):
    """Authorized retrieval of the stored bytes, checksum-verified and audited."""
    require_reader(actor)
    data = bytes(version.pdf)
    if hashlib.sha256(data).hexdigest() != version.pdf_sha256 or len(data) != version.pdf_size:
        raise ValidationError("The stored certificate failed its integrity check.")
    with transaction.atomic():
        record_event(
            actor=actor,
            action="report.downloaded",
            obj=version.report,
            after={"version": version.number, "pdf_sha256": version.pdf_sha256},
            reason="Authorized retrieval of the issued certificate.",
        )
    return data


def read_data(*, actor, version):
    """Authorized retrieval of the certificate data issued with a version (the bytes embedded
    in its PDF), checksum-verified and audited."""
    require_reader(actor)
    if version.data is None:
        raise ValidationError(NO_DATA)
    data = bytes(version.data)
    if hashlib.sha256(data).hexdigest() != version.data_sha256:
        raise ValidationError("The stored certificate data failed its integrity check.")
    with transaction.atomic():
        record_event(
            actor=actor,
            action="report.data_downloaded",
            obj=version.report,
            after={"version": version.number, "data_sha256": version.data_sha256},
            reason="Authorized retrieval of the issued certificate data.",
        )
    return data
