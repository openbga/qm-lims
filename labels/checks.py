"""LABEL_SIZE is checked when the deployment starts (``manage.py check``, ``migrate``)."""

from django.conf import settings
from django.core.checks import Error, register

from .layout import SIZE_HELP, parse


@register()
def label_size(app_configs, **kwargs):
    try:
        parse(settings.LABEL_SIZE)
    except ValueError as exc:
        return [Error(str(exc), hint=SIZE_HELP, id="labels.E001")]
    return []
