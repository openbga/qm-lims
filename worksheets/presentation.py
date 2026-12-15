"""Present linked test evidence consistently on the worksheet and every signing page."""

from django.urls import reverse
from django.utils.html import format_html

from analytical.contracts import canonical_hash
from analytical.models import AnalyticalTest, Investigation
from core.templatetags.ui import preserve_spaces
from laboratory import ui


def test_url(pk):
    return reverse("analytical:test_detail", args=[pk])


def _result(record):
    if record["conforms"] is None:
        return "Not evaluated"
    text = record["reportable"]
    if record["unit"] and not record.get("unit_plan"):
        text = f"{text} {record['unit']}".strip()
    verdict = "Conforms" if record["conforms"] else "Out of specification"
    if record["statement"]:
        text += " · " + record["statement"]
    if record["state"] not in (AnalyticalTest.State.SUBMITTED, AnalyticalTest.State.REVIEWED):
        verdict = f"Previous result · {verdict}"
    return ui.cell(verdict, tone="neutral" if record["conforms"] else "danger", sub=text)


def _correction(row, earlier, unit):
    """Move a short pair of values to the next line together on narrow screens."""
    before = f"{row['recorded']} {unit}".strip()
    after = f"{row['corrected_to']} {unit}".strip()
    text = format_html(
        '{} · <span class="d-inline-block mw-100">{} → {}</span>', earlier, before, after
    )
    return ui.cell(text, sub=preserve_spaces(row["reason"]), wrap=True)


def _exception_facts(record, evidence, label):
    unit = evidence.get("reading_unit", record["unit"])
    kind = "Sample unit" if record.get("unit_plan") else "Replicate"
    for row in evidence.get("outside", []):
        reading = f"{kind} {row['replicate']} · {row['value']} {unit}".strip()
        yield label("reading"), ui.cell("Outside limits", tone="danger", sub=reading)
    for row in evidence.get("corrections", []):
        earlier = "Earlier reading outside limits" if row["outside_limits"] else "Earlier reading"
        yield (
            f"{label('correction')} · {kind} {row['replicate']}",
            _correction(row, earlier, unit),
        )
    for row in evidence.get("qc_corrections", []):
        earlier = "Earlier QC check failed" if row["outside_limits"] else "Earlier QC check passed"
        yield (
            f"{label('QC correction')} · {row['name']}",
            _correction(row, earlier, row["unit"]),
        )


def _facts(record, exceptions, when=""):
    def label(name):
        return f"{name[0].upper()}{name[1:]} at {when}" if when else f"Current {name}"

    batch = record["batch"]
    test_id = record["id"]
    state = AnalyticalTest.State(record["state"]).label
    facts = [
        (
            label("test"),
            ui.cell(
                f"T-{test_id}",
                test_url(test_id),
                sub=f"{record['code']} · {state} · revision {record['revision']}",
                identifier=True,
            ),
        ),
        (label("result"), _result(record)),
        *_exception_facts(record, exceptions, label),
    ]
    if inv := record.get("investigation"):
        status = (
            Investigation.Outcome(inv["outcome"]).label
            if inv["outcome"]
            else f"Unresolved · {Investigation.Phase(inv['phase']).label}"
        )
        facts.append(
            (
                label("investigation"),
                ui.cell(
                    f"INV-{inv['id']}",
                    reverse("analytical:investigation_detail", args=[inv["id"]]),
                    sub=status,
                    identifier=True,
                ),
            )
        )
    if record["blocked"]:
        facts.append(
            (label("restriction"), ui.cell("Blocked", tone="danger", sub=record["blocked"]))
        )
    elif record["preparation"]:
        facts.append(("Preparation only", record["preparation"]))
    if batch.get("id"):
        facts.append(
            (
                label("QC batch"),
                ui.cell(
                    batch["number"],
                    reverse("analytical:batch_detail", args=[batch["id"]]),
                    sub=(
                        f"{batch['state'].capitalize()} · QC {batch['status']}"
                        f" · revision {batch['revision']}"
                    ),
                    identifier=True,
                ),
            )
        )
        for item in sorted(batch.get("checks", []), key=lambda row: row["conforms"] is True):
            status, tone = {
                None: ("Missing", "warning"),
                False: ("Failed", "danger"),
                True: ("Passed", "success"),
            }[item["conforms"]]
            value = f"{item['value']} {item['unit']}".strip() if item["result"] else ""
            facts.append((f"{label('QC')} · {item['name']}", ui.cell(status, tone=tone, sub=value)))
    else:
        facts.append((label("batch QC"), batch["status"].capitalize()))
    return facts


def _changes(frozen, current, exceptions_changed):
    """Explain a changed citation even if the test's own result stayed the same."""
    changed = ["Reading or QC history"] if exceptions_changed else []
    if current["assignment"] != frozen["assignment"]:
        changed.append("Lot requirements reassigned")
    for key, name in (("revision", "Test"), ("lot_revision", "Lot")):
        if current[key] != frozen[key]:
            changed.append(f"{name} revision {frozen[key]} → {current[key]}")
    for key, label in (
        ("batch", "Batch QC"),
        ("investigation", "Investigation"),
        ("blocked", "Testing restriction"),
    ):
        if current.get(key) != frozen.get(key):
            changed.append(label)
    return " · ".join(changed) or "The linked evidence changed after signing."


def _signed_reference(snapshot, test):
    """Display older corrections using only the requirement cited by that signature."""
    record = snapshot.get("linked_test")
    evidence = snapshot.get("linked_exceptions", {})
    if (
        not record
        or "reading_unit" in evidence
        or not ("corrections" in evidence or "outside" in evidence)
    ):
        return record, evidence
    matches = record["id"] == test.pk and record["requirement_hash"] == canonical_hash(
        test.requirement
    )
    unit = test.spec.reading_unit if matches else "(unit unavailable)"
    if unit != record["unit"]:
        # Never add a field to a signed snapshot in place.
        evidence = {**evidence, "reading_unit": unit}
    return record, evidence


def facts(sheet, source):
    if not source:
        return []
    current = source.record, source.exceptions
    rows = _facts(*current)
    frozen = _signed_reference(sheet.submission, source.test)
    if frozen[0]:
        if current != frozen:
            changes = _changes(frozen[0], source.record, frozen[1] != source.exceptions)
            rows.append(("Changed evidence", changes))
            rows.extend(
                _facts(*frozen, "cancellation" if sheet.state == "cancelled" else "submission")
            )
        else:
            rows.append(("Signed test reference", "Matches the current test evidence."))
    decision = _signed_reference(sheet.review_evidence, source.test)
    if decision[0] and decision != current and decision != frozen:
        rows.extend(_facts(*decision, "return" if sheet.state == "returned" else "review"))
    rows.append(
        (
            "Supporting notes",
            "Record and review results in Testing. Signing a worksheet leaves investigations open.",
        )
    )
    return rows


def form_facts(source):
    if not source:
        return []
    record = source.record
    batch = record["batch"]
    name = f"{batch['number']} · " if batch.get("id") else ""
    facts = [
        (
            "Linked test",
            f"{source.test.label} · {source.test.test_code} · revision {source.test.revision}",
        ),
        ("Batch QC", name + batch["status"].capitalize()),
    ]
    if record["preparation"]:
        facts.append(("Preparation only", record["preparation"]))
    return facts


def references(row, *, signing=False):
    """Read an opaque site reference as text, never as an address or document."""
    facts = []
    if row.planned_date:
        day = ui.day if signing else ui.calendar_day
        facts.extend(
            [("Planned date", day(row.planned_date)), ("Plan reference", row.plan_reference)]
        )
    if row.structure_record_id:
        facts.append(("Structure record ID", row.structure_record_id))
    if row.archive_record_id:
        facts.append(("Archive record ID", row.archive_record_id))
    if row.source_register:
        facts.extend(
            [("Record revision", row.record_revision), ("Source register", row.source_register)]
        )
    if row.structure_text:
        facts.extend(
            [("Structure format", row.structure_format), ("Structure notation", row.structure_text)]
        )
    if row.record_sha256:
        facts.append(("Site SHA-256", row.record_sha256))
    return [(label, preserve_spaces(value)) for label, value in facts]
