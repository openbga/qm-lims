from django.apps import AppConfig


class LabelsConfig(AppConfig):
    name = "labels"
    verbose_name = "Labels and scanning"

    def ready(self):
        from . import checks  # noqa: F401  (registers the check of LABEL_SIZE)
