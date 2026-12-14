from django import template

register = template.Library()


@register.filter
def decision_text(line):
    """The decision rule of a frozen requirement line in words, or "" for a line without one."""
    from catalog.services import decision_text as words

    if not isinstance(line, dict) or not line.get("decision_rule"):
        return ""
    return words(line)


@register.filter
def count_plan(line):
    """The selected size and both thresholds matter on a double plan."""
    from core import stage_tests

    stages = line.get("stages")
    if not isinstance(stages, dict) or stages.get("schema") != stage_tests.SCHEMA_V4:
        return ""
    try:
        table = stage_tests.parse(stages)
    except stage_tests.StageTableError as exc:
        return f"Cannot read the inspection plan. {exc}"
    return f"{table.counted.capitalize()} · {table.summary()}"
