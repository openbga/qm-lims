"""Read-only lot gate and evidence snapshot published for QC disposition and certificates.

Call these inside the disposition/report transaction after locking the lot row: every analytical
evidence change locks and bumps the same lot revision, so the result is consistent under that lock.
"""

from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef, Q

from core.models import ElectronicSignature
from quality.models import Sample

from . import isolates as lot_isolates
from . import lots as reagent_lots
from . import mass_variation
from .contracts import (
    bench,
    canonical_hash,
    container_records,
    content_hash,
    marked_assignment,
    reported_source,
    resolve,
    resolve_by_lot,
    samples_out_of_testing,
    supplier_results,
    supplier_results_by_lot,
    supplier_standing_by_lot,
)
from .models import (
    AnalyticalTest,
    Investigation,
    InvestigationEntry,
    Isolate,
    IsolateIdentification,
    Observation,
    PlateSet,
    QCResult,
    RawDataFile,
    SampleUse,
    StartOfTesting,
)

EVIDENCE_SCHEMA = "analytical.lot-evidence/1"
STATE = AnalyticalTest.State
# Tests that answer nothing and block nothing by themselves: their lineage decides.
EXCLUDED = (STATE.INVALIDATED, STATE.SUPERSEDED, STATE.NOT_COMPLETED)


def attach_sample_units(tests):
    """Current results in unit order for the lot and its testing page, in a single query."""
    planned = {test.pk: test for test in tests if test.requirement.get("unit_plan")}
    for test in planned.values():
        test.sample_units = []
    if planned:
        for obs in Observation.objects.filter(test_id__in=planned, correction__isnull=True):
            planned[obs.test_id].sample_units.append(obs)


def _reportable(test, investigations):
    """A reviewed conforming result counts unless its own lineage is still under investigation."""
    if test.state != STATE.REVIEWED or not test.conforms:
        return False
    if test.investigation_id:
        parent = investigations[test.investigation_id]
        return parent.outcome == Investigation.Outcome.INVALIDATED
    return True


def _root(test, by_pk):
    """The original test whose sample/code a rerun, retest or resample answers for."""
    while test.kind != AnalyticalTest.Kind.ORIGINAL:
        test = by_pk[test.parent_id]
    return test


def _tests_with_work(tests):
    test = OuterRef("pk")
    return tests.filter(
        ~Q(state__in=(STATE.OPEN, STATE.SUPERSEDED, STATE.NOT_COMPLETED))
        | Q(evaluated_at__isnull=False)
        | Q(batch_id__isnull=False)
        | Exists(Observation.objects.filter(test=test))
        | Exists(RawDataFile.objects.filter(test=test))
        | Exists(PlateSet.objects.filter(test=test))
        | Exists(SampleUse.objects.filter(test=test, withdrawal__isnull=True))
    ).order_by("pk")


def _work_refusal(test):
    return (
        f"{test.label} {test.test_code} already holds laboratory work (a result, a raw-data "
        "file, a quantity of sample used, a QC batch or a decision). A supplier's result "
        "cannot stand in for a requirement the laboratory has started testing."
    )


def tested_here(lot, test_code):
    """Why a supplier's result cannot stand in for this requirement of the lot, or "": the
    laboratory has started testing it. A test that is still open, in no QC batch, without any
    observation (corrected ones included), without plates, without a raw-data file and without a
    quantity of sample used that stands (one withdrawn as recorded in error is no work) has not
    started; nor has one that was superseded in that condition when the lot's requirements were
    replaced, or recorded in that condition as not completed.
    Laboratory work on a superseded test still counts: replacing a requirement does not make
    room for a supplier's result where the laboratory already has its own."""
    tests = AnalyticalTest.objects.filter(lot_id=lot.pk, test_code=test_code)
    test = _tests_with_work(tests).first()
    return _work_refusal(test) if test is not None else ""


def tested_here_by_lot(lot_ids):
    """The same refusals as ``tested_here``, by lot ID and test code."""
    started = {}
    tests = _tests_with_work(AnalyticalTest.objects.filter(lot_id__in=lot_ids))
    for test in tests.only("id", "lot_id", "test_code"):
        started.setdefault(test.lot_id, {}).setdefault(test.test_code, _work_refusal(test))
    return started


def lot_status(lot):
    """Return (blockers, reportable tests by (sample, code), tests, investigations) for a lot.

    On an ordinary lot each eligible sample needs every required test or a standing supplier
    result. On a marked lot each sampled container needs every marked result, and a rejected
    individual still blocks release. The other lines are answered once for the lot by a lot
    sample, a permitted composite or an accepted supplier result. An authorized replacement
    always answers through the original sample's test lineage.

    A test answers a requirement by content (``content_hash``), so a test carries over when
    the lot's requirements are replaced by identical ones. A superseded test is closed: it
    blocks nothing and answers nothing, and its sample then needs a test of the kind
    ``revised`` under the current requirement. A test recorded as not completed is closed too:
    its repeat, or the investigation it belongs to or opened, answers for its sample.
    """
    return _status(lot)[:4]


def _counted(relied, current):
    """({test_code: entry} of the supplier results the gate counts, blockers for the rest):
    the source's signed acceptances that still stand, each checked again against ``current``
    ({test_code: canonical hash} of the lot's requirements) and for its signature. The source
    already withholds an acceptance whose requirement changed; the gate does not take its word
    for the hash or the signature."""
    accepted, blockers = {}, []
    for code, entry in relied["accepted"].items():
        if current.get(code) == entry["requirement_hash"] and entry["signature"]:
            accepted[code] = entry
        else:
            blockers.append(
                f"{entry['label']}: the accepted supplier result for {code} does not match "
                "the lot's current requirement or is not signed."
            )
    return accepted, blockers


def _current_results(tests, investigations, required):
    """Reviewed results in their original lineage, excluding obsolete result requirements."""
    by_pk = {test.pk: test for test in tests}
    content = {code: content_hash(payload) for code, payload in required.items()}
    reportable, roots, replaced, stale = {}, {}, set(), set()
    for test in tests:
        root = _root(test, by_pk)
        key = (root.sample_id, root.test_code)
        if test.state == STATE.SUPERSEDED:
            replaced.add(key)
            continue
        roots[key] = root
        if not _reportable(test, investigations):
            continue
        if test.test_code in content and content_hash(test.requirement) != content[test.test_code]:
            stale.add(key)
        else:
            reportable.setdefault(key, []).append(test)
    return reportable, roots, replaced, stale


def _individual_results(read, required, reportable, accepted):
    """The same test and sample checks for the locked lot and the batch of queue candidates.

    A supplementary composite is never a marked result. A repeat follows its original
    sample, with replacement material only from that container. Count roots once, including
    when several conforming results of one investigation stand.
    """
    marked = {code for code, payload in required.items() if payload.get("per_container")}
    if not read or read.codes != marked or read.ordinary != (set(required) - marked):
        return ["Individual container sampling evidence is unavailable."], {}, {}
    blockers = [*read.blockers, *dict.fromkeys(read.holds)]
    eligible = {}
    excluded = []
    for (sample_id, code), results in reportable.items():
        if code in marked:
            if sample_id in read.composites:
                excluded.extend(
                    {
                        "test": test.pk,
                        "test_code": code,
                        "sample": sample_id,
                        "reason": (
                            "A composite cannot answer a test required for each sampled container."
                        ),
                    }
                    for test in results
                )
                continue
            if sample_id not in read.individuals or sample_id in read.rejected:
                continue
            if any(
                test.sample_id in read.rejected
                or (test.sample_id != sample_id and read.resamples.get(test.sample_id) != sample_id)
                for test in results
            ):
                blockers.append(
                    f"Container {read.individuals[sample_id]} has an unlinked replacement."
                )
                continue
        elif code in read.ordinary:
            if sample_id not in read.lot_samples and sample_id not in read.composites:
                continue
            if sample_id in read.rejected or any(
                test.sample_id in read.rejected
                or test.sample_id not in read.lot_samples
                and test.sample_id not in read.composites
                for test in results
            ):
                continue
        else:
            continue
        eligible[sample_id, code] = results
    checks = []
    for code in sorted(marked):
        if code in accepted:
            blockers.append(f"A supplier result cannot answer {code} for each sampled container.")
        counted = []
        for pk, name in read.individuals.items():
            if pk in read.rejected:
                continue
            if found := eligible.get((pk, code)):
                counted.append(
                    {
                        "container": name,
                        "sample": pk,
                        "record": read.records[pk],
                        "tests": [t.pk for t in found],
                    }
                )
            else:
                blockers.append(f"Container {name} needs a reviewed conforming {code} result.")
        checks.append(
            {
                "test_code": code,
                "count": len(counted),
                "required": read.required,
                "total": read.total,
                "containers": counted,
                **(
                    {"validated_procedure": procedure}
                    if (procedure := read.plan.get("validated_procedure"))
                    else {}
                ),
            }
        )
    for code in sorted(read.ordinary):
        if code not in accepted and not any(key[1] == code for key in eligible):
            blockers.append(
                f"The lot needs a reviewed conforming {code} result on a separate lot sample "
                "or composite."
            )
    return (
        blockers,
        eligible,
        {"container_checks": checks, **({"supplementary_results": excluded} if excluded else {})},
    )


def _container_holds(candidates, lots, accepted):
    """Read all marked lots as a batch. Ordinary lots use their existing SQL filters."""
    reads = container_records(candidates)
    if not reads:
        return set()
    required = resolve_by_lot(list(lots.filter(pk__in=reads)))
    tests = {pk: [] for pk in reads}
    investigations = {pk: {} for pk in reads}
    for test in AnalyticalTest.objects.filter(lot_id__in=reads).order_by("pk"):
        tests[test.lot_id].append(test)
    for inv in Investigation.objects.filter(lot_id__in=reads):
        investigations[inv.lot_id][inv.pk] = inv
    blocked = set()
    for pk, read in reads.items():
        issues = investigations[pk]
        if any(
            inv.is_open or inv.outcome == Investigation.Outcome.CONFIRMED for inv in issues.values()
        ):
            blocked.add(pk)
            continue
        lines = required.get(pk, {})
        reportable, _, _, _ = _current_results(tests[pk], issues, lines)
        reasons, _, _ = _individual_results(read, lines, reportable, accepted.get(pk) or set())
        if reasons:
            blocked.add(pk)
    return blocked


def testing_status(lot):
    """Use one current set of requirements for both the hold notice and assignment actions."""
    resolved = resolve(lot)
    blockers, _, tests, investigations, *_ = _status(lot, resolved=resolved)
    required, _ = resolved
    return blockers, tests, investigations, bool(required)


def _status(lot, *, resolved=None):
    """Release status with accepted supplier results and individual container evidence."""
    tests = list(
        AnalyticalTest.objects.filter(lot_id=lot.pk)
        .select_related("sample", "batch")
        .order_by("test_code", "pk")
    )
    investigations = {i.pk: i for i in Investigation.objects.filter(lot_id=lot.pk)}
    by_test = {i.test_id: i for i in investigations.values()}
    required, holds = resolve(lot) if resolved is None else resolved
    current = {code: canonical_hash(payload) for code, payload in required.items()}
    blockers = []
    for inv in investigations.values():
        if inv.is_open:
            blockers.append(f"{inv.label} is open: {inv.trigger}.")
        elif inv.outcome == Investigation.Outcome.CONFIRMED:
            blockers.append(f"{inv.label} confirmed an out-of-specification result.")
    relied = supplier_results(lot)
    blockers.extend(relied["blockers"])
    accepted, refused = _counted(relied, current)
    blockers.extend(refused)
    worked = (
        set(Observation.objects.filter(test__lot_id=lot.pk).values_list("test_id", flat=True))
        | set(RawDataFile.objects.filter(test__lot_id=lot.pk).values_list("test_id", flat=True))
        | set(PlateSet.objects.filter(test__lot_id=lot.pk).values_list("test_id", flat=True))
    )
    reportable, roots, replaced, stale = _current_results(tests, investigations, required)
    for test in tests:
        if test.state == STATE.OPEN:
            # An untouched test of a requirement the supplier's result answers is not work
            # left undone; it stays open and takes no result while the acceptance stands.
            untouched = test.batch_id is None and test.pk not in worked
            if not (test.test_code in accepted and untouched):
                blockers.append(f"{test.label} {test.test_code} is incomplete.")
        elif test.state == STATE.SUBMITTED:
            blockers.append(f"{test.label} {test.test_code} awaits independent review.")
        elif test.state == STATE.REVIEWED and not test.conforms:
            # Open/confirmed investigations already block; anything else must not slip through.
            inv = by_test.get(test.pk) or investigations.get(test.investigation_id)
            if inv is None or inv.outcome == Investigation.Outcome.INVALIDATED:
                blockers.append(f"{test.label} {test.test_code} does not conform.")
    blockers.extend(holds)
    # An isolate picked from a test of the lot waits for its reviewed identification.
    blockers.extend(lot_isolates.blockers(lot_isolates.isolates_of_lot(lot)))
    extra = {}
    if any(line.get("per_container") for line in required.values()):
        read = container_records([lot.pk]).get(lot.pk)
        reasons, reportable, extra = _individual_results(read, required, reportable, accepted)
        blockers.extend(reasons)
    else:
        sampled = {t.sample_id for t in tests}
        originals = {t.sample_id for t in tests if t.kind == AnalyticalTest.Kind.ORIGINAL}
        # A sample rejected on receipt takes no tests and answers for nothing; the sampling gate
        # holds a lot whose every sample was rejected.
        rejected = samples_out_of_testing(lot)
        for sample in Sample.objects.filter(lot_id=lot.pk).exclude(pk__in=rejected).order_by("pk"):
            if sample.pk in sampled and sample.pk not in originals:
                continue  # holds only tests answering for another sample
            for code in required:
                if code in accepted:
                    continue  # answered for the whole lot by the accepted supplier result
                if (sample.pk, code) not in roots and (sample.pk, code) in replaced:
                    blockers.append(
                        f"Sample {sample.reference} has no {code} test under the lot's current "
                        "requirements: the earlier test was superseded when they were replaced. "
                        "Assign the required tests."
                    )
                elif (sample.pk, code) not in roots:
                    blockers.append(f"Sample {sample.reference} has no {code} test assigned.")
                elif (sample.pk, code) not in reportable and (sample.pk, code) in stale:
                    blockers.append(
                        f"Sample {sample.reference} {code} was tested against a superseded "
                        "requirement; the current approved requirement has no reviewed result."
                    )
                elif (sample.pk, code) not in reportable:
                    blockers.append(
                        f"Sample {sample.reference} has no reviewed conforming {code} result."
                    )
    # A reportable result counts only while every lot it rests on stands checked again.
    blockers.extend(
        reagent_lots.gate_blockers(test for found in reportable.values() for test in found)
    )
    # A result of mass variation counts only while the assay result A it was judged with does.
    counting = {}
    for (sample_id, code), found in reportable.items():
        counting.setdefault(sample_id, {})[code] = {t.pk for t in found}
    for (sample_id, _), found in sorted(reportable.items()):
        for test in found:
            if reason := mass_variation.blocker(test, counting[sample_id]):
                blockers.append(reason)
    for code in accepted:
        if any(key[1] == code for key in reportable):
            blockers.append(
                f"{code} has both a laboratory result and an accepted supplier result "
                f"({accepted[code]['label']}); withdraw the acceptance."
            )
    return blockers, reportable, tests, investigations, accepted, relied["author_ids"], extra


def _authors(tests):
    ids = set(Observation.objects.filter(test__in=tests).values_list("recorded_by_id", flat=True))
    ids.update(t.submitted_by_id for t in tests if t.submitted_by_id)
    batch_ids = {t.batch_id for t in tests if t.batch_id}
    ids.update(
        QCResult.objects.filter(batch_id__in=batch_ids).values_list("recorded_by_id", flat=True)
    )
    ids.update(RawDataFile.objects.filter(test__in=tests).values_list("uploaded_by_id", flat=True))
    # Whoever put plates in the incubator or read them, set them aside or found them not
    # countable generated the test's data too.
    for started, ended in PlateSet.objects.filter(test__in=tests).values_list(
        "started_by_id", "ended_by_id"
    ):
        ids.add(started)
        if ended:
            ids.add(ended)
    # Whoever recorded that testing started is part of the test's work, like its plates.
    ids.update(
        StartOfTesting.objects.filter(test__in=tests).values_list("started_by_id", flat=True)
    )
    # So is whoever recorded, or withdrew, the quantity of sample it used.
    for recorded, withdrawn in SampleUse.objects.filter(test__in=tests).values_list(
        "recorded_by_id", "withdrawal__withdrawn_by_id"
    ):
        ids.add(recorded)
        if withdrawn:
            ids.add(withdrawn)
    return ids


def authored_by(user_id):
    """A test filter: the tests whose data ``user_id`` generated or submitted, the SQL form of
    ``_authors`` above (keep the two in step: analytical/tests/test_review_filters.py compares
    them). For lists that must leave out, or show only, what a person may not review."""
    test = OuterRef("pk")
    return (
        Q(submitted_by_id=user_id)
        | Exists(Observation.objects.filter(test=test, recorded_by_id=user_id))
        | Exists(QCResult.objects.filter(batch_id=OuterRef("batch_id"), recorded_by_id=user_id))
        | Exists(RawDataFile.objects.filter(test=test, uploaded_by_id=user_id))
        | Exists(
            PlateSet.objects.filter(test=test).filter(
                Q(started_by_id=user_id) | Q(ended_by_id=user_id)
            )
        )
        | Exists(StartOfTesting.objects.filter(test=test, started_by_id=user_id))
        | Exists(
            SampleUse.objects.filter(test=test).filter(
                Q(recorded_by_id=user_id) | Q(withdrawal__withdrawn_by_id=user_id)
            )
        )
    )


def _supplier_answers(relied, current):
    """The requirements the gate counts as answered by a supplier's result, or None
    while the source names one it does not count: a proposal awaiting acceptance, an acceptance
    that no longer stands on what it relied on, or one not signed for the current requirement.
    Use the gate's own signature and current requirement check."""
    accepted, _ = _counted(relied, current)
    return set(accepted) if set(relied["standing"]) <= set(accepted) else None


def _supplier_answers_by_lot(lots):
    if not lots:
        return {}
    current = {
        lot_id: {code: canonical_hash(payload) for code, payload in required.items()}
        for lot_id, required in resolve_by_lot(lots).items()
    }
    return {
        lot_id: _supplier_answers(relied, current[lot_id])
        for lot_id, relied in supplier_results_by_lot(lots, current).items()
    }


def nothing_left_to_answer(lots):
    """The lots of ``lots`` whose tests, investigations and supplier results leave nothing to
    answer as the release gate (``_status``) reads them, for queues of lots that wait for a
    decision (keep the two in step: tests/test_lot_decision_queue.py compares them).

    The lot is sampled and holds at least one answer, a reviewed test or a supplier's result
    the gate counts; no test awaits review; no test is open, except an untouched one (in no QC
    batch, without observations, raw-data files or plates) of a requirement such a supplier's
    result answers; no investigation is open; and the gate counts every supplier's result
    proposed or accepted for it (signed, still standing on what it relied on, for the current
    requirement). Marked lots also need full individual container coverage and the other
    lines answered once. For ordinary lots the gate checks coverage and conformity when the
    decision is signed, along with isolates and reagent lots for all lots.

    When called, SQL applies the candidate filters before any supplier evidence is read.
    The default source batches that evidence, and sources with the three-method contract
    read it lot by lot. The result is a queryset."""
    lot, test = OuterRef("pk"), OuterRef("pk")
    tests = AnalyticalTest.objects.filter(lot_id=lot)
    worked = (
        Q(batch_id__isnull=False)
        | Exists(Observation.objects.filter(test=test))
        | Exists(RawDataFile.objects.filter(test=test))
        | Exists(PlateSet.objects.filter(test=test))
    )
    found = lots.filter(
        Exists(Sample.objects.filter(lot_id=lot)),
        ~Exists(tests.filter(state=STATE.SUBMITTED)),
        ~Exists(tests.filter(state=STATE.OPEN).filter(worked)),
        ~Exists(Investigation.objects.filter(lot_id=lot).exclude(phase="closed")),
    )
    candidates = dict(found.values_list("pk", marked_assignment()))
    if not candidates:
        return found.none()
    relying = {lot_id for lot_id, _ in supplier_standing_by_lot(list(candidates))}
    ready = set()
    answers = {}
    if relying:
        reviewed = set(
            AnalyticalTest.objects.filter(lot_id__in=relying, state=STATE.REVIEWED).values_list(
                "lot_id", flat=True
            )
        )
        still_open = {}
        for lot_id, code in AnalyticalTest.objects.filter(
            lot_id__in=relying, state=STATE.OPEN
        ).values_list("lot_id", "test_code"):
            still_open.setdefault(lot_id, set()).add(code)
        answers = _supplier_answers_by_lot(list(found.filter(pk__in=relying)))
        for lot_id, codes in answers.items():
            if (
                codes is not None
                and (codes or lot_id in reviewed)
                and still_open.get(lot_id, set()) <= codes
            ):
                ready.add(lot_id)
    answered = Exists(tests.filter(state=STATE.REVIEWED)) & ~Exists(tests.filter(state=STATE.OPEN))
    marked = [pk for pk, needed in candidates.items() if needed]
    held = _container_holds(marked, found, answers) if marked else set()
    return found.filter((answered & ~Q(pk__in=relying)) | Q(pk__in=ready)).exclude(pk__in=held)


def lot_authored_by(user_id):
    """A lot filter: the lots ``user_id`` is an author of, the SQL form of ``lot_author_ids``
    (keep the two in step: tests/test_lot_decision_queue.py compares them)."""
    lot = OuterRef("pk")
    return (
        Exists(AnalyticalTest.objects.filter(lot_id=lot).filter(authored_by(user_id)))
        | Exists(Investigation.objects.filter(lot_id=lot, opened_by_id=user_id))
        | Exists(
            InvestigationEntry.objects.filter(investigation__lot_id=lot, author_id=user_id).exclude(
                kind__in=["escalation", "plan"]
            )
        )
        | Exists(Isolate.objects.filter(test__lot_id=lot, recorded_by_id=user_id))
        | Exists(
            IsolateIdentification.objects.filter(isolate__test__lot_id=lot, recorded_by_id=user_id)
        )
    )


def data_author_ids(test):
    """Users who generated or submitted the test's data, including superseded entries and the
    QC of its batch. Assigning, reviewing or authorizing a test is not authorship."""
    return _authors([test])


def tests_author_ids(tests):
    """``data_author_ids`` of several tests together, in a fixed number of queries."""
    return _authors(list(tests))


def investigation_author_ids(investigations):
    """Openers and authors of investigative entries (not escalation or plan records)."""
    ids = set(investigations.values_list("opened_by_id", flat=True))
    ids.update(
        InvestigationEntry.objects.filter(investigation__in=investigations)
        .exclude(kind__in=["escalation", "plan"])
        .values_list("author_id", flat=True)
    )
    return ids


def lot_author_ids(lot):
    """Users who must not sign the lot's QC disposition: every analytical data author
    (observations including corrected originals, submitters, batch QC recorders), everyone who
    opened an investigation, every author of investigative entries and everyone who recorded an
    isolate of the lot's tests or an identification of one. Signers of reviews, retest
    authorizations and conclusions are not included."""
    tests = list(AnalyticalTest.objects.filter(lot_id=lot.pk))
    return (
        _authors(tests)
        | investigation_author_ids(Investigation.objects.filter(lot_id=lot.pk))
        | lot_isolates.author_ids(lot)
    )


def lot_blockers(lot):
    """Messages that must block QC disposition approval; empty means analytical evidence passes."""
    return lot_status(lot)[0]


def _signature(object_type, object_id, meaning):
    signature = (
        ElectronicSignature.objects.filter(
            object_type=object_type, object_id=str(object_id), meaning=meaning
        )
        .order_by("-signed_at", "-pk")
        .first()
    )
    if signature is None:
        return None
    return {
        "id": signature.pk,
        "signer": signature.signer_name,
        "meaning": signature.meaning,
        "signed_at": signature.signed_at.isoformat(),
        "revision": signature.revision,
        "content_hash": signature.content_hash,
    }


def _reported_by(observations):
    """{"contract_laboratory": {...}} when a contract laboratory reported every current
    replicate, else {}. A test never mixes the two origins."""
    source = reported_source(observations)
    if source is None:
        return {}
    laboratory, report, approval = source["laboratory"], source["report"], source["approval"]
    return {
        "contract_laboratory": {
            "code": laboratory.get("code"),
            "name": laboratory.get("name"),
            "location": laboratory.get("location"),
            "report_number": report.get("number"),
            "report_date": report.get("date"),
            "approval": approval.get("id"),
            "approval_evidence": approval.get("evidence_ref"),
        }
    }


def lot_notices(lot):
    """What a disposition signer should know about the lot's results; never a blocker.

    A result reported by a contract laboratory says so when the approval it relied on has been
    revoked since: the result stands as recorded and the decision is taken knowing it. The
    isolates of the lot's tests are named with what each was identified as.
    """
    notices = []
    try:
        desk = bench()
    except ValidationError:
        desk = None
    tests = AnalyticalTest.objects.filter(lot_id=lot.pk).exclude(state__in=EXCLUDED)
    for test in tests.order_by("pk") if desk is not None else ():
        source = test.contract_source()
        notice = desk.contract_notice(source) if source else ""
        if notice:
            notices.append(
                f"{test.label} {test.test_code} was reported by a contract laboratory. {notice} "
                "This does not block the disposition."
            )
    if isolates_notice := lot_isolates.notice(lot_isolates.isolates_of_lot(lot)):
        notices.append(isolates_notice)
    return notices


def _excluded(test):
    """A test that answers nothing, for the evidence. One recorded as not completed carries
    that record and its signature, so the certificate's evidence says why."""
    row = {"test": test.pk, "test_code": test.test_code, "kind": test.kind, "state": test.state}
    if test.state == STATE.NOT_COMPLETED:
        record = test.not_completed_record
        row["not_completed"] = {
            "cause": record["cause"],
            "recorded": record["recorded"],
            "outside_limits": record["outside_limits"],
            "corrections": record.get("corrections", []),
            "follow_up": record["follow_up"],
            "signature": _signature("analytical.analyticaltest", test.pk, "not_completed"),
        }
    return row


def decision_evidence(spec, readings=()):
    """The decision rule of a requirement that states its measurement uncertainty, as frozen
    evidence: the rule, U, k, where U was evaluated (with r and the guard band w where it is not
    U) and the acceptance limits (null where the line has no such limit). Under a non-binary
    rule, also the statement of the result its ``readings`` give."""
    lower, upper = spec.acceptance_limits
    evidence = {
        **spec.decision.content(),
        "acceptance_lower": None if lower is None else str(lower),
        "acceptance_upper": None if upper is None else str(upper),
    }
    if spec.is_non_binary:
        evidence["statement"] = spec.statement(readings)
    return evidence


def lot_evidence(lot):
    """Frozen-ready JSON evidence for reports. Values are strings; nothing is recomputed later.

    Replicate values are the text as recorded ("99.80", "<10", "Absent"); ``mean`` is null when
    the result has none (qualitative, or a replicate reported as less than a value). A result
    reported by a contract laboratory names it under ``contract_laboratory``. Supplier
    certificate results accepted in place of a test are listed apart, under
    ``supplier_results``: they are the supplier's results, not tests of this laboratory.
    """
    blockers, reportable, tests, investigations, accepted, supplier_authors, extra = _status(lot)
    identifiers = {
        sample["sample"]: sample["container"]
        for row in extra.get("container_checks", [])
        for sample in row["containers"]
    }
    found = lot_isolates.isolates_of_lot(lot)
    results = []
    references = {t.sample_id: t.sample.reference for t in tests}
    for sample_id, code in sorted(reportable, key=lambda k: (references[k[0]], k[1])):
        for test in reportable[(sample_id, code)]:
            spec = test.spec
            observations = list(test.current_observations())
            results.append(
                {
                    "test": test.pk,
                    "test_code": code,
                    "for_sample": references[sample_id],
                    **({"container": identifiers[sample_id]} if sample_id in identifiers else {}),
                    "name": spec.name,
                    "kind": test.kind,
                    "sample": test.sample.reference,
                    "requirement_source": spec.source,
                    "requirement_hash": test.requirement_hash,
                    "method": {"code": spec.method.code, "revision": spec.method.revision},
                    "result_type": spec.result_type,
                    "unit": spec.unit,
                    "lower_limit": None if spec.lower is None else str(spec.lower),
                    "upper_limit": None if spec.upper is None else str(spec.upper),
                    "lower_inclusive": spec.lower_inclusive,
                    "upper_inclusive": spec.upper_inclusive,
                    "expected_result": spec.expected_result or None,
                    "criterion": spec.criterion,
                    "acceptance": spec.acceptance,
                    **({"unit_plan": test.requirement["unit_plan"]} if spec.unit_plan else {}),
                    "replicates": [
                        {
                            "replicate": o.replicate,
                            "value": o.value_text,
                            "observed": o.observed_text,
                            "raw_reference": o.raw_reference,
                            "eligibility": o.eligibility,
                            "recorded_by": o.recorded_by.get_username(),
                            "recorded_at": o.recorded_at.isoformat(),
                        }
                        for o in observations
                    ],
                    "mean": None if test.mean_value is None else str(test.mean_value),
                    "reportable": test.reportable_display,
                    "reporting_decimals": spec.reporting_decimals,
                    "batch": test.batch.number if test.batch else None,
                    "review": _signature("analytical.analyticaltest", test.pk, "reviewed"),
                    # Present only for a result a contract laboratory reported, so evidence
                    # of results made at this bench keeps the shape it always had.
                    **_reported_by(observations),
                    # Present only for a result judged in stages: the stage it was decided at.
                    **({"stage": stage} if (stage := test.stage_record(observations)) else {}),
                    # Present only for a result of a line that states its measurement
                    # uncertainty: the decision rule and the limits it was accepted within.
                    **(
                        {
                            "decision_rule": decision_evidence(
                                spec, [o.reading for o in observations]
                            )
                        }
                        if spec.decision
                        else {}
                    ),
                }
            )
    return {
        "schema": EVIDENCE_SCHEMA,
        "lot": lot.number,
        "lot_revision": lot.revision,
        "complete": not blockers,
        "blockers": blockers,
        "author_ids": sorted(lot_author_ids(lot) | set(supplier_authors)),
        "results": results,
        **extra,
        # Present only when a supplier's result was accepted in place of a test, so evidence
        # of lots tested in full keeps the shape it always had.
        **({"supplier_results": [accepted[code] for code in sorted(accepted)]} if accepted else {}),
        # Present only when isolates were picked from the lot's tests, with the identification
        # each had, so evidence of other lots keeps its shape.
        **({"isolates": lot_isolates.frozen(found)} if found else {}),
        "excluded_tests": [_excluded(t) for t in tests if t.state in EXCLUDED],
        "investigations": [
            {
                "investigation": inv.label,
                "test": inv.test_id,
                "trigger": inv.trigger,
                "phase": inv.phase,
                "outcome": inv.outcome,
                "assignable_cause": inv.assignable_cause,
                "closed_at": inv.closed_at.isoformat() if inv.closed_at else None,
                "conclusion": _signature("analytical.investigation", inv.pk, "concluded"),
            }
            for inv in sorted(investigations.values(), key=lambda i: i.pk)
        ],
    }
