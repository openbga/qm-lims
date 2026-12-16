"""Display-only filters for Planning. Keep date widgets, URLs and machine values unchanged."""

from django import template

from planning.display import display_day, display_number

register = template.Library()
register.filter(display_day)
register.filter(display_number)
