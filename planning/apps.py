from django.apps import AppConfig


class PlanningConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "planning"
    verbose_name = "Planning and workload"

    def ready(self):
        from . import checks  # noqa: F401 (register the display format checks)
