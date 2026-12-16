"""The lot shows the records side by side. Only the separate signing pages write."""

from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from catalog.web import can
from core.models import ElectronicSignature
from core.services import require_role
from laboratory.ui import cell, sign_page
from quality.models import Lot

from . import comparison, intervals
from .forms import ComparisonForm
from .models import Reconfirmation

STATE = Reconfirmation.State


def _holds(lot, receipt, assignment):
    if receipt is None or not receipt.supplier_id or lot.state == "cancelled":
        return []
    query = Reconfirmation.objects.filter(
        qualification__supplier_id=receipt.supplier_id, active=True, due_on__lte=receipt.received_on
    ).select_related("qualification")
    if assignment:
        query = query.filter(qualification__material_id=assignment.material_id)
    else:
        query = query.filter(
            Q(qualification__material__code__iexact=lot.material)
            | Q(qualification__material__name__iexact=lot.material)
        )
    return [item for item in query if intervals.holds_receipt(item, receipt)]


def lot_comparisons(actor, lot, receipt, assignment):
    """A live preview for work due. A signed comparison is shown exactly as it stood."""
    panels = []
    for item in _holds(lot, receipt, assignment):
        due = comparison.candidate(item, receipt)
        panel = {"item": item, "hold": intervals.hold_text(item), "due": due}
        if due:
            view = comparison.preview(item, lot)
            if view.reasons:
                panel["explanation"] = " ".join(view.reasons)
            else:
                panel["rows"] = view.evidence["rows"]
                if can(actor, "quality"):
                    panel["explanation"] = view.denial(actor)
                    panel["can_sign"] = not panel["explanation"]
        panels.append(panel)
    decisions = list(lot.reconfirmations.select_related("qualification"))
    if decisions:
        signatures = {
            s.object_id: s
            for s in ElectronicSignature.objects.filter(
                object_type="suppliers.reconfirmation", object_id__in=[str(d.pk) for d in decisions]
            )
        }
        for item in decisions:
            sig = signatures.get(str(item.pk))
            panels.append(
                {
                    "item": item,
                    "rows": item.evidence["rows"],
                    "signatures": [sig] if sig else [],
                }
            )
    return panels


def _result(value, unit, meets):
    statement = "Meets" if meets else "Does not meet"
    return f"{value} {unit} · {statement}"


def _facts(item, lot, view):
    q = item.qualification
    facts = [
        ("Lot", lot.number),
        ("Lot revision", lot.revision),
        ("Supplier", str(q.supplier)),
        ("Material", str(q.material)),
        ("Qualification", q.label),
        ("Covered tests", ", ".join(q.test_codes)),
        ("Reason for comparison", item.get_trigger_display()),
    ]
    for row in view.evidence.get("rows", []):
        line = row["supplier"]
        facts += [
            ("Test and sample", f"{row['code']} · {row['sample']}"),
            ("Specification", row["specification"]),
            ("Certificate", f"{row['number']} · {row['document']}"),
            (
                "Supplier result",
                cell(_result(line["result"], row["unit"], line["conforms"]), sub=line["stated"]),
            ),
            (
                "Laboratory result",
                cell(
                    _result(row["lab"], row["unit"], row["lab_conforms"]),
                    sub=f"{row['label']} · revision {row['revision']} · {row['reviewer']}",
                ),
            ),
            (
                "Lab minus supplier",
                f"{row['difference']} {row['unit']}"
                if row["difference"] is not None
                else "Not comparable numerically",
            ),
        ]
    return facts


@login_required
@require_http_methods(["GET", "POST"])
def decide(request, pk, lot_pk, outcome):
    require_role(request.user, "quality")
    lot = get_object_or_404(Lot, pk=lot_pk)
    item = get_object_or_404(
        Reconfirmation.objects.select_related("qualification__supplier", "qualification__material"),
        pk=pk,
    )
    view = comparison.preview(item, lot)
    form = ComparisonForm(
        request.POST if request.method == "POST" else None,
        initial={"expected_revision": item.revision, "basis": view.basis},
    )
    confirmed = outcome == STATE.CONFIRMED
    title = "Confirm certificate" if confirmed else "Do not confirm certificate"
    back = reverse("quality:lot_detail", args=[lot.pk])
    if confirmed:
        text = "You judge the results to agree."
        if item.qualification.state == "revoked":
            text += " The revoked qualification stays revoked."
        elif item.trigger == Reconfirmation.Trigger.INITIAL:
            text += " Reliance still requires confirmation of all initial lots."
        else:
            text += " This comparison ends this hold and starts a new interval."
    else:
        text = (
            "You judge the results not to agree. This signature revokes the qualification. "
            "The hold continues until a later lot tested in full is confirmed. "
            "Assess earlier accepted results on the qualification."
        )
    return sign_page(
        request,
        form,
        title=title,
        identifier=item.label,
        meaning=f"supplier_{outcome}",
        meaning_text=text,
        button="Sign and confirm" if confirmed else "Sign as not confirmed",
        facts=_facts(item, lot, view),
        revision=item.revision,
        cancel_url=back,
        run=lambda data: comparison.sign(
            actor=request.user,
            item=item,
            lot=lot,
            outcome=outcome,
            expected_revision=data["expected_revision"],
            basis=data["basis"],
            reason=data["reason"],
            pin=data["pin"],
        ),
        denial=view.denial(request.user),
        success="Certificate confirmed."
        if confirmed
        else "Certificate not confirmed. The hold continues.",
        success_url=back,
        crumbs=[("Lots", reverse("quality:lot_list")), (lot.number, back), (title, None)],
    )
