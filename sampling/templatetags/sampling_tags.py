from django import template

register = template.Library()


@register.filter
def decision_text(line):
    """The decision rule of a frozen requirement line in words, or "" for a line without one."""
    from catalog.services import decision_text as words

    if not isinstance(line, dict) or not line.get("decision_rule"):
        return ""
    return words(line)
