"""Validate the two independent Planning display settings at deployment checks."""

from django.core.checks import Error, register
from django.core.exceptions import ImproperlyConfigured

from .display import DATE_FORMATS, NUMBER_FORMATS, choice


@register()
def display_formats(app_configs, **kwargs):
    errors = []
    for name, formats, code in [
        ("DISPLAY_DATE_FORMAT", DATE_FORMATS, "planning.E001"),
        ("DISPLAY_NUMBER_FORMAT", NUMBER_FORMATS, "planning.E002"),
    ]:
        try:
            choice(name, formats)
        except ImproperlyConfigured as exc:
            errors.append(Error(str(exc), id=code))
    return errors
