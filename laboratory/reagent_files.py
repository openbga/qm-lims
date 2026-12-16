"""Certificate files of a reagent, reference standard or prepared solution lot: service, form and
views.

A file is untrusted data. It is never rendered, read or executed: the bytes are stored as
received with their SHA-256 checksum, and a download re-verifies that checksum and returns the
bytes as an opaque attachment. Files are added while the lot can still be used (not rejected or
used up), never changed or removed (trigger of migration 0008), and each one advances the lot's
revision, so a release signed over an earlier set of files is refused as stale.
"""

import hashlib

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core.audit import record_event
from core.services import require_role
from core.uploads import clean_filename, max_bytes, refuse_over_ceiling, size_text

from .models import ReagentCertificate, ReagentLot
from .services import RECORDERS, _bump, lock_account
from .ui import READERS
from .views import crumbs

MAX_FILES = 10
DESCRIPTION_LENGTH = ReagentCertificate._meta.get_field("description").max_length
FILENAME_LENGTH = ReagentCertificate._meta.get_field("filename").max_length


def read_upload(upload):
    """Validate the actual bytes before either type of laboratory evidence is stored."""
    filename = clean_filename(getattr(upload, "name", ""), FILENAME_LENGTH)
    limit = max_bytes()
    if upload.size > limit:
        raise ValidationError(f"The file is larger than the limit of {size_text(limit)}.")
    upload.seek(0)
    content = upload.read(limit + 1)
    if len(content) > limit:
        raise ValidationError(f"The file is larger than the limit of {size_text(limit)}.")
    if not content:
        raise ValidationError("The file is empty.")
    digest = hashlib.sha256(content).hexdigest()
    return filename, content, digest


def attachment(stored, data):
    name = "".join(
        c if c.isascii() and (c.isalnum() or c in "._-") else "_" for c in stored.filename
    )
    response = HttpResponse(data, content_type="application/octet-stream")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    response["Cache-Control"] = "no-store, private"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def attach_certificate(*, actor, reagent, upload, description, expected_revision):
    """Store a lot's certificate file unchanged, with its checksum, and advance the lot."""
    require_role(actor, *RECORDERS)
    description = (description or "").strip()
    if not description:
        raise ValidationError("Describe what the file is.")
    if len(description) > DESCRIPTION_LENGTH:
        raise ValidationError(f"The description is longer than {DESCRIPTION_LENGTH} characters.")
    filename, content, digest = read_upload(upload)
    with transaction.atomic():
        lock_account(actor)
        lot = ReagentLot.objects.select_for_update().get(pk=reagent.pk)
        if lot.revision != expected_revision:
            raise ValidationError("This lot changed since you opened it. Review it and try again.")
        if lot.state == ReagentLot.State.REJECTED or lot.used_up_at is not None:
            raise ValidationError("A rejected or used-up lot takes no further files.")
        existing = ReagentCertificate.objects.filter(lot=lot)
        if existing.count() >= MAX_FILES:
            raise ValidationError(f"A lot holds at most {MAX_FILES} certificate files.")
        if existing.filter(sha256=digest).exists():
            raise ValidationError("This file content is already attached to this lot.")
        refuse_over_ceiling(len(content))
        stored = ReagentCertificate.objects.create(
            lot=lot,
            filename=filename,
            content_type=(getattr(upload, "content_type", "") or "")[:100],
            size=len(content),
            sha256=digest,
            content=content,
            description=description,
            uploaded_by=actor,
        )
        _bump(lot)
        record_event(
            actor=actor,
            action="reagent.certificate_attached",
            obj=lot,
            after={
                "file": stored.pk,
                "filename": filename,
                "size": stored.size,
                "sha256": digest,
                "description": description,
            },
            reason=description,
        )
        return stored


def verified_content(stored):
    """The stored bytes, or a refusal when they no longer match the recorded checksum."""
    data = bytes(stored.content)
    if hashlib.sha256(data).hexdigest() != stored.sha256 or len(data) != stored.size:
        raise ValidationError("The stored file failed its integrity check.")
    return data


class CertificateFileForm(forms.Form):
    file = forms.FileField(
        label="File",
        help_text=(
            "Kept exactly as received and never changed or removed. "
            "Large files and duplicates of a file already attached are refused."
        ),
    )
    description = forms.CharField(
        label="What the file is",
        max_length=DESCRIPTION_LENGTH,
        initial="Supplier's certificate of analysis",
        help_text="For example: supplier's certificate of analysis, or safety data sheet.",
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # static/js/app.js refuses a larger file in the browser, so it is never sent.
        self.fields["file"].widget.attrs.update(
            {"data-vr-max-bytes": max_bytes(), "data-vr-max-label": size_text(max_bytes())}
        )


@login_required
@require_http_methods(["GET", "POST"])
def certificate_new(request, pk):
    require_role(request.user, *RECORDERS)
    lot = get_object_or_404(ReagentLot, pk=pk)
    back = reverse("laboratory:reagent_detail", args=[lot.pk])
    if lot.state == ReagentLot.State.REJECTED or lot.used_up_at is not None:
        messages.warning(request, "A rejected or used-up lot takes no further files.")
        return redirect(back)
    # A request far above the size limit never reaches this view (core.uploads refuses it
    # unread). Reading request.FILES receives the upload; BoundedUploadHandler stops a file
    # that is over the limit while it arrives and marks the request.
    if (
        request.method == "POST"
        and request.FILES is not None
        and getattr(request, "upload_too_large", False)
    ):
        messages.error(
            request,
            f"The file is larger than the limit of {size_text(max_bytes())}. Nothing was stored.",
        )
        return redirect("laboratory:reagent_certificate_new", pk=lot.pk)
    form = CertificateFileForm(
        request.POST or None, request.FILES or None, initial={"expected_revision": lot.revision}
    )
    if request.method == "POST" and form.is_valid():
        try:
            attach_certificate(
                actor=request.user,
                reagent=lot,
                upload=form.cleaned_data["file"],
                description=form.cleaned_data["description"],
                expected_revision=form.cleaned_data["expected_revision"],
            )
        except ValidationError as exc:
            form.add_error(None, " ".join(exc.messages))
        else:
            messages.success(request, "Certificate file attached.")
            return redirect(back)
    return render(
        request,
        "ops/upload.html",
        {
            "page_title": f"Attach certificate · {lot.identifier}",
            "form": form,
            "submit_label": "Attach file",
            "crumbs": crumbs(
                ("Reagents and standards", reverse("laboratory:reagent_list")),
                (lot.identifier, back),
                ("Attach certificate", None),
            ),
            "cancel_url": back,
            "summary": [
                ("Lot", f"{lot.identifier} · {lot.name}"),
                ("Supplier lot", lot.lot_number),
                ("Record revision", lot.revision),
                ("Size limit", size_text(max_bytes())),
            ],
        },
        status=422 if request.method == "POST" else 200,
    )


@login_required
@require_http_methods(["GET"])
def certificate_download(request, pk):
    require_role(request.user, *READERS)  # before the lookup: refusal must not reveal existence
    stored = get_object_or_404(ReagentCertificate, pk=pk)
    try:
        data = verified_content(stored)
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("laboratory:reagent_detail", pk=stored.lot_id)
    return attachment(stored, data)
