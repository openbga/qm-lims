"""Frozen evidence for a certificate: collection, canonical hashing and release gates.

`collect_evidence` reads the foundation's signed QC disposition, reviewed results and review
signatures. Sibling packages publish further frozen sections (approved specification and method
snapshots, hold snapshots, corrections) through `register_collector`; until they are registered
those sections are absent and the certificate says so. Gates run on the collected payload, so a
fixture payload and a live one are judged identically.
"""

import hashlib
import json
from datetime import UTC

from django.apps import apps
from django.utils import timezone

from core.models import ElectronicSignature
from quality.models import Lot

from . import conformity, container_results, issuer

SCHEMA = "oq.coa/1"
# Hold states that do not block. Any other state, including an unknown one, blocks.
CLEARED_HOLD_STATES = frozenset({"closed", "resolved", "cleared", "released"})
SECTION_KEYS = frozenset({"specification", "methods", "holds", "corrections"})

_collectors = {}


def register_collector(key, collector):
    """Publish a frozen section: `collector(lot)` returns JSON-serialisable data."""
    if key not in SECTION_KEYS:
        raise ValueError(f"Unknown evidence section {key!r}.")
    _collectors[key] = collector


def unregister_collector(key):
    _collectors.pop(key, None)


def iso(moment):
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def plain(value):
    """Exact Decimal text without trailing padding or exponent."""
    return format(value.normalize(), "f")


def canonical_hash(payload):
    data = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(data.encode()).hexdigest()


def _person(user):
    return user.get_full_name() or user.get_username()


def _signature(signature):
    if signature is None:
        return None
    return {
        "signer_id": signature.signer_id,
        "signer_name": signature.signer_name,
        "signed_at": iso(signature.signed_at),
        "meaning": signature.meaning,
        "revision": signature.revision,
        "content_hash": signature.content_hash,
    }


def _latest_signatures(object_type, ids, meaning):
    found = {}
    rows = ElectronicSignature.objects.filter(
        object_type=object_type, object_id__in=[str(i) for i in ids], meaning=meaning
    ).order_by("signed_at", "id")
    for row in rows:
        found[row.object_id] = row
    return found


def frozen_assignment_payload(lot):
    """The exact requirement assignment the QC disposition was signed against, or None.

    Resolves the stored assignment id for this lot and stored payload hash, and verifies that the
    payload really digests to that hash. Anything missing, belonging to another lot, not ready,
    or altered returns None. A later assignment that supersedes the signed one does NOT invalidate
    it: the signed assignment stays the disposition's decision basis. Callers must treat None as
    "not verifiable", never fall back to the latest live requirements.
    """
    record = _frozen_assignment(lot)
    if record is None or not isinstance(record.payload, dict):
        return None
    if canonical_hash(record.payload) != record.payload_hash:
        return None
    return record.payload


def _frozen_assignment(lot):
    """The assignment row the QC disposition names, by its id, lot and payload hash, or None.
    Append-only, looked up by label so reporting imports no sibling code."""
    stored = lot.disposition_evidence or {}
    assignment_id, expected = stored.get("assignment_id"), stored.get("assignment_hash")
    if not assignment_id or not expected:
        return None
    return (
        apps.get_model("sampling", "LotAssignment")
        .objects.filter(pk=assignment_id, lot_id=lot.pk, payload_hash=expected, status="ready")
        .select_related("assigned_by")
        .first()
    )


def _native(lot):
    """Frozen native-testing evidence stored with the QC disposition (None for foundation lots).

    The disposition stores the assignment id/hash and analytical evidence it was signed against;
    those, never today's requirements, are what the certificate asserts. A native disposition whose
    assignment cannot be resolved and verified is reported with `assignment_verified` false so the
    certificate holds with a clear reason instead of failing or falling back.
    """
    stored = lot.disposition_evidence or {}
    # A rejected or cancelled lot carries the evidence of that decision, never of a release.
    if not stored or lot.decision is not None:
        return None
    payload = frozen_assignment_payload(lot)
    spec = (payload or {}).get("specification") or {}
    methods = (
        [test["method"] for test in payload["tests"] if test.get("required")] if payload else None
    )
    analytical = stored.get("analytical") or {}
    native = {
        "assignment_id": stored.get("assignment_id"),
        "assignment_hash": stored.get("assignment_hash"),
        "assignment_verified": payload is not None and bool(analytical),
        "specification": {
            k: spec[k] for k in ("code", "version", "revision_id", "approved_hash") if k in spec
        }
        or None,
        **_applicability(lot, payload),
        "methods": methods,
        "analytical": analytical,
    }
    if payload and payload.get("inspections"):
        # The released snapshot carries the applicable inspection and the basis for
        # each scope. Internal supporting record references stay in the lot record.
        lines = {line["code"]: line for line in payload["tests"]}
        native["inspections"] = [
            {
                **{
                    key: item[key]
                    for key in (
                        "code",
                        "scope",
                        "population",
                        "minimum",
                        "maximum",
                        "level",
                        "severity",
                    )
                },
                "applied": item["scope"] in lines[item["code"]].get("sources", [payload["scope"]]),
            }
            for item in payload["inspections"]
        ]
    # A lot under several specifications: each result judged against every one of them (only
    # then, so the evidence of a lot under one specification keeps its shape).
    if native["assignment_verified"] and len(payload.get("specifications") or []) > 1:
        native["conformity"] = conformity.judge(payload, analytical)
    return native


def _applicability(lot, payload):
    """What a lot assigned under several scopes or rule sets was judged against, from its
    frozen assignment: every specification and additional rule set that applied and each
    decision between specifications that stated a test differently, with who decided it,
    when and why, and the replacement that carried it since. Empty for a lot under one
    specification and its own rule set, whose evidence keeps the keys it always had."""
    if not payload or "specifications" not in payload:
        return {}
    decisions, carried = list(payload.get("decisions") or []), None
    if decisions:
        # The verified payload came from this row. It keeps, beside the payload, who made
        # each choice: the signer of the decision, or of the replacement that made it.
        record = _frozen_assignment(lot)
        kept = (record.decision or {}).get("choices") or (record.replacement or {}).get("decisions")
        decisions = kept or decisions
        if record.origin == "replaced":
            carried = {
                "by": _person(record.assigned_by),
                "at": iso(record.assigned_at),
                "signed_at": record.replacement.get("signed_at"),
            }
    return {
        "scopes": list(payload.get("scopes") or []),
        "specifications": [
            {k: spec[k] for k in ("scope", "code", "version", "revision_id", "approved_hash")}
            for spec in payload["specifications"]
        ],
        "additional_rules": [
            {k: rule[k] for k in ("id", "code", "version", "segment", "required_tests")}
            for rule in payload.get("additional_rules") or []
        ],
        "decisions": [
            {
                "code": item["code"],
                "differs": list(item.get("differs") or []),
                "applies": _statement(item),
                "not_applied": [_statement(alt) for alt in item["alternatives"]],
                "decided": _decided(item.get("decided"), carried),
            }
            for item in decisions
        ],
    }


def _decided(made, carried):
    """Who decided a choice, when and why; and, when a later replacement of the lot's
    requirements carried it unchanged, who signed that and when."""
    if not made:
        return None
    from datetime import datetime

    decided = {
        "by": made["by"],
        "at": iso(datetime.fromisoformat(made["at"])),
        "reason": made["reason"],
        "with": made["with"],
    }
    if carried and made["at"] != carried["signed_at"]:
        decided["carried"] = {"by": carried["by"], "at": carried["at"]}
    return decided


def _statement(item):
    return {
        "specification": f"{item['specification']['code']} version "
        f"{item['specification']['version']}",
        "scopes": list(item["scopes"]),
        "requirement": item["text"],
    }


def _dates(lot):
    """The lot's expiry and retest dates in force, for a lot that has any (None otherwise, so
    the evidence of a lot without dates keeps its shape), and whether the record they come from
    is the one its release froze. A reassessment that gave the lot a later retest date is named
    with it (``reassessment``), and one that ended its use is stated (``use_ended``): both keys
    appear only when there is one."""
    from quality import dates

    found = dates.in_force(lot)
    record = found.record
    if not found.stated and found.use_ended is None:
        return None
    stored = lot.disposition_evidence or {}
    # Only a native release freezes evidence; the development-only manual path keeps none, so
    # there is nothing to compare with (None).
    frozen = None
    if "assignment_id" in stored:
        frozen = (stored.get("dates") or {}).get("id") == (record.pk if record else None)
    result = {
        "id": record.pk if record else None,
        "expiry_on": found.expiry_on.isoformat() if found.expiry_on else None,
        "retest_on": found.retest_on.isoformat() if found.retest_on else None,
        "basis": record.basis if record else "",
        "frozen_at_release": frozen,
    }
    for key, item in (("reassessment", found.reassessment), ("use_ended", found.use_ended)):
        if item is not None:
            result[key] = {
                "id": item.pk,
                "label": item.label,
                "concluded_on": timezone.localdate(item.decided_at).isoformat(),
            }
    return result


def _dates_author_ids(lot):
    """Everyone who recorded or corrected the lot's dates, replaced records included, and
    everyone who started, tested or investigated the reassessment that set the retest date in
    force."""
    from quality import dates, reassessment
    from quality.models import LotDates

    ids = set(LotDates.objects.filter(lot_id=lot.pk).values_list("recorded_by_id", flat=True))
    if (item := dates.in_force(lot).reassessment) is not None:
        ids |= reassessment.author_ids(item)
    return ids


def date_blockers(dates, on):
    """Why the lot's dates stop a certificate on the local date ``on``: after the expiry date
    and from the retest date on. The rules are those of quality.dates.status."""
    from datetime import date

    if not dates:
        return []
    problems = []
    if ended := dates.get("use_ended"):
        problems.append(
            f"The lot's use ended with reassessment {ended['label']}; no certificate is issued "
            "for it."
        )
    if dates.get("frozen_at_release") is False:
        problems.append("The lot's expiry and retest dates are not those its release froze.")
    expiry, retest = dates.get("expiry_on"), dates.get("retest_on")
    if expiry and on > date.fromisoformat(expiry):
        problems.append(f"The lot expired after {expiry}; no certificate is issued for it.")
    elif retest and on >= date.fromisoformat(retest):
        problems.append(
            f"The lot's retest date, {retest}, has been reached; no certificate is issued for a "
            "lot due for retest."
        )
    return problems


def collect_release_evidence(lot):
    """The signed lot decision and current use restrictions shared with the ERP export."""
    lot = Lot.objects.select_related("rules", "created_by").get(pk=lot.pk)
    samples = list(lot.samples.select_related("created_by").order_by("reference", "id"))
    results = []
    for sample in samples:
        results.extend(sample.results.select_related("analyst").order_by("test_code", "id"))
    review = _latest_signatures("quality.result", [r.pk for r in results], "reviewed")
    disposition = _latest_signatures("quality.lot", [lot.pk], "approved").get(str(lot.pk))
    rules = lot.rules
    native = _native(lot)
    authors = {lot.created_by_id}
    if native:
        authors.update(native["analytical"].get("author_ids", []))
    sample_blocks = []
    for sample in samples:
        authors.add(sample.created_by_id)
        rows = []
        for result in (r for r in results if r.sample_id == sample.pk):
            authors.add(result.analyst_id)
            rows.append(
                {
                    "id": result.pk,
                    "test_code": result.test_code,
                    "value": plain(result.value),
                    "unit": result.unit,
                    "lower_limit": plain(result.lower_limit),
                    "upper_limit": plain(result.upper_limit),
                    "conforms": result.conforms,
                    "state": result.state,
                    "revision": result.revision,
                    "analyst_id": result.analyst_id,
                    "analyst": _person(result.analyst),
                    "recorded_at": iso(result.recorded_at),
                    "review": _signature(review.get(str(result.pk))),
                }
            )
        sample_blocks.append(
            {
                "id": sample.pk,
                "reference": sample.reference,
                "collected_at": iso(sample.collected_at),
                "results": rows,
            }
        )
    evidence = {
        "schema": SCHEMA,
        "lot": {
            "id": lot.pk,
            "number": lot.number,
            "material": lot.material,
            "state": lot.state,
            "revision": lot.revision,
            "received_by": _person(lot.created_by),
            "received_at": iso(lot.created_at),
        },
        "rules": {
            "id": rules.pk,
            "code": rules.code,
            "version": rules.version,
            "revision": rules.revision,
            "segment": rules.segment,
            "status": rules.status,
            "effective_from": iso(rules.effective_from),
            "effective_until": iso(rules.effective_until) if rules.effective_until else None,
            "required_tests": list(rules.policy.get("required_tests", [])),
        },
        "samples": sample_blocks,
        "disposition": _signature(disposition),
        "authors": sorted(authors),
        "native": native,
        "specification": native["specification"] if native else None,
        "methods": None,
        "holds": [],
        "corrections": [],
    }
    for key, collector in _collectors.items():
        if native and key in {"methods", "specification"}:
            continue  # native lots assert only the frozen assignment, never live requirements
        evidence[key] = collector(lot)
    if native:
        evidence["methods"] = native.pop("methods") if native["assignment_verified"] else None
    # States which frozen sections a sibling package actually supplied (absence is not "none").
    supplied = set(_collectors)
    if native and native["assignment_verified"]:
        supplied.add("methods")
    evidence["sections_supplied"] = sorted(supplied)
    if (dates := _dates(lot)) is not None:
        evidence["dates"] = dates
        # The certificate asserts the dates: whoever recorded them is one of its authors.
        evidence["authors"] = sorted(set(evidence["authors"]) | _dates_author_ids(lot))
    return evidence


def collect_evidence(lot):
    """Snapshot of everything a certificate asserts, for a lot as currently committed."""
    evidence = collect_release_evidence(lot)
    laboratory = issuer.current()
    evidence["issuing_laboratory"] = laboratory
    evidence["provenance"] = issuer.provenance(lot, laboratory)
    evidence["authors"] = sorted(
        set(evidence["authors"]) | issuer.provenance_authors(lot, evidence["provenance"])
    )
    return evidence


def release_blockers(evidence):
    """Reasons a signed release cannot be used, independently of certificate issuance."""
    problems = []
    lot = evidence["lot"]
    disposition = evidence.get("disposition")
    if lot["state"] != "released":
        problems.append("The lot has no signed QC disposition.")
    if disposition is None:
        problems.append("The signed QC disposition record is missing.")
    elif disposition["revision"] != lot["revision"] or disposition["meaning"] != "approved":
        problems.append("The QC disposition signature does not bind the current lot revision.")
    samples = evidence["samples"]
    analysts = set()
    native = evidence.get("native")
    if native:
        analytical = native["analytical"]
        if not native.get("assignment_verified"):
            problems.append(
                "The requirement assignment signed with the QC disposition could not be "
                "resolved and verified."
            )
        if not analytical.get("complete") or analytical.get("blockers"):
            problems.append("The analytical evidence at disposition was not complete.")
        problems.extend(container_results.blockers(analytical))
        relied = analytical.get("supplier_results") or []
        if not analytical.get("results") and not relied:
            problems.append("No reportable native results are recorded for this lot.")
        for stated in relied:
            if not stated.get("signature"):
                problems.append(
                    f"The supplier result accepted for {stated['test_code']} has no signed "
                    "acceptance."
                )
        for result in analytical.get("results", []):
            label = f"{result['sample']} {result['test_code']}"
            if not result.get("review"):
                problems.append(f"{label} has no independent signed review.")
            if not result.get("replicates"):
                problems.append(f"{label} has no recorded replicates.")
        if disposition and disposition["signer_id"] in set(analytical.get("author_ids", [])):
            problems.append("The QC disposition was signed by an author of these results.")
    else:
        if not samples or not any(s["results"] for s in samples):
            problems.append("No sample results are recorded for this lot.")
        required = set(evidence["rules"]["required_tests"])
        for sample in samples:
            present = {r["test_code"] for r in sample["results"]}
            for missing in sorted(required - present):
                problems.append(f"Sample {sample['reference']} is missing required test {missing}.")
            for result in sample["results"]:
                label = f"{sample['reference']} {result['test_code']}"
                analysts.add(result["analyst_id"])
                review = result["review"]
                if result["state"] != "reviewed" or review is None:
                    problems.append(f"{label} has no independent signed review.")
                elif review["revision"] != result["revision"]:
                    problems.append(f"{label} review does not bind the current result revision.")
                elif review["signer_id"] == result["analyst_id"]:
                    problems.append(f"{label} was reviewed by its own analyst.")
                if not result["conforms"]:
                    problems.append(f"{label} is outside its limits.")
    if disposition and disposition["signer_id"] in analysts:
        problems.append("The QC disposition was signed by an analyst of these results.")
    for hold in evidence.get("holds") or []:
        if hold.get("status") not in CLEARED_HOLD_STATES:
            problems.append(f"Open hold: {hold.get('description') or hold.get('id')}.")
    problems += date_blockers(evidence.get("dates"), timezone.localdate())
    return problems


def blockers(evidence, scope=""):
    """Check the release, issuing laboratory and any requested certificate scope."""
    problems = release_blockers(evidence)
    if not evidence.get("issuing_laboratory"):
        problems.append(issuer.MISSING)
    problems += conformity.scope_blockers(evidence, scope)
    return problems


def independence_conflict(evidence, actor):
    """True when the actor authored any record the certificate asserts."""
    return actor.pk in set(evidence["authors"])


def changed_sections(old, new):
    """Top-level evidence sections that differ between two evidence payloads."""
    return sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))
