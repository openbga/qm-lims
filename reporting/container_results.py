"""Count containers once from the disposition, preserving each signed review.

The internal record retains the individual readings. A certificate groups them only
after judging each result and selecting the scope, so an alternative specification
cannot inherit the lot's conformity or see a test it does not state.
"""

from collections import defaultdict

from core.decision_rules import ORDER

from . import conformity


def blockers(analytical):
    """A reported count needs matching reviewed results, distinct sources and a valid total."""
    lines = analytical.get("container_checks") or []
    marked = {r["test_code"] for r in analytical.get("results", []) if r.get("container")}
    problems = []
    if len(lines) != len(marked) or marked != {line.get("test_code") for line in lines}:
        problems.append("The individual container results do not match their coverage record.")
    for line in lines:
        code = line["test_code"]
        containers = line.get("containers") or []
        total, count, required = (line.get(k) for k in ("total", "count", "required"))
        expected = [
            (test, item.get("container")) for item in containers for test in item.get("tests", [])
        ]
        recorded = [
            (result["test"], result.get("container"))
            for result in analytical.get("results", [])
            if result["test_code"] == code
        ]
        if not (
            all(type(n) is int for n in (total, count, required))
            and 0 < required <= count <= total
            and (count == total or line.get("validated_procedure"))
            and count == len(containers) == len({c.get("container") for c in containers})
            and count == len({c.get("sample") for c in containers})
            and all(c.get("container") and c.get("sample") and c.get("tests") for c in containers)
            and len(recorded) == len(set(recorded)) == len(expected)
            and set(expected) == set(recorded)
        ):
            problems.append(f"{code} has incomplete individual container evidence.")
    return problems


def _non_binary(rows):
    """Keep the least favourable individual statement, including a conditional pass."""
    found = {r.get("statement") for r in rows}
    return next((s for s in reversed(ORDER) if s in found), None)


def _statement(rows, coverage=""):
    # One failure blocks conformity. A test we cannot judge must never be shown as passing.
    order = (conformity.FAILS, conformity.NOT_JUDGED, conformity.INFORMATION, conformity.CONFORMS)
    worst = min(rows, key=lambda row: order.index(row["outcome"]))
    label = ""
    if coverage and worst["outcome"] == conformity.CONFORMS:
        label = f"Conforms, {coverage}"
    elif worst["outcome"] == conformity.INFORMATION:
        label = coverage
    result = {**worst, "result": label}
    if statement := _non_binary(rows):
        result["statement"] = statement
    return result


def _aggregate(rows, line):
    # The same frozen requirement/method was checked against every test at disposition.
    # No individual result, sample or replicate stands for the group.
    results = [row["result"] for row in rows]
    first = results[0]
    grouped = {
        key: first[key]
        for key in (
            "test_code",
            "name",
            "method",
            "unit",
            "lower_limit",
            "upper_limit",
            "lower_inclusive",
            "upper_inclusive",
            "acceptance",
        )
        if key in first
    }
    count, total = line["count"], line["total"]
    coverage = f"{count} of {total} container{'s' if total != 1 else ''}"
    grouped["reportable"] = f"Conforms, {coverage}"
    grouped["container_summary"] = {
        k: line[k] for k in ("count", "total", "required", "validated_procedure") if k in line
    }
    grouped["reviews"] = [
        {"container": r["container"], **r["review"]} for r in results if r.get("review")
    ]
    grouped["contract_reports"] = [
        r["contract_laboratory"] for r in results if r.get("contract_laboratory")
    ]
    if first.get("decision_rule"):
        grouped["decision_rule"] = dict(first["decision_rule"])
        if statement := _non_binary(r["decision_rule"] for r in results):
            grouped["decision_rule"]["statement"] = statement
    row = {"result": grouped}
    if "statement" in rows[0]:
        row["statement"] = _statement([r["statement"] for r in rows], coverage)
    return row


def rows(snapshot, view):
    """The same projection for the frozen PDF, preview and machine-readable certificate."""
    native = snapshot.get("native") or {}
    analytical = native.get("analytical") or {}
    lines = {row["test_code"]: row for row in analytical.get("container_checks") or []}
    groups = defaultdict(list)
    selected = view["results"] if view else [{"result": r} for r in analytical.get("results") or []]
    if not lines or blockers(analytical):
        return {"results": selected, "conformity": native.get("conformity") or []}
    for row in selected:
        code = row["result"]["test_code"]
        if code in lines:
            groups[code].append(row)
    results = []
    for row in selected:
        code = row["result"]["test_code"]
        if code not in lines:
            results.append(row)
        elif row is groups[code][0]:
            results.append(_aggregate(groups[code], lines[code]))

    statements = []
    by_scope = defaultdict(lambda: defaultdict(list))
    for row in native.get("conformity") or []:
        code = row["test_code"]
        if row["origin"] != "laboratory" or code not in lines:
            statements.append(row)
            continue
        if code not in by_scope:
            statements.append({"test_code": code, "origin": "laboratory", "statements": []})
        for st in row["statements"]:
            by_scope[code][st["revision_id"]].append(st)
    for row in statements:
        if row["test_code"] in by_scope and row["origin"] == "laboratory":
            row["statements"] = [_statement(group) for group in by_scope[row["test_code"]].values()]
    return {"results": results, "conformity": statements}


def review_meaning(result):
    if result.get("container"):
        return f"Test {result['test_code']} reviewed for container {result['container']}"
    return f"Test {result.get('sample')} {result.get('test_code')} reviewed"
