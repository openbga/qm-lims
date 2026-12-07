from django.apps import AppConfig
from django.conf import settings
from django.core import checks


def reviewer_check_configured(app_configs, **kwargs):
    """A method version can ask for reviewers qualified for the method. Without the reviewer
    check that request would be ignored without a sign, so its absence is an error."""
    if getattr(settings, "ANALYTICAL_REVIEWERS", ""):
        return []
    return [
        checks.Error(
            "ANALYTICAL_REVIEWERS names no reviewer check, so method versions that ask for "
            "qualified reviewers would be reviewed by any reviewer.",
            hint="Set ANALYTICAL_REVIEWERS = 'config.integrations.LaboratoryReviewers'.",
            id="analytical.E001",
        )
    ]


def holding_times_configured(app_configs, **kwargs):
    """A method version can state a sample holding time. Without its source no test would show
    the deadline or hold the review of a late start, without a sign, so its absence is an
    error."""
    if getattr(settings, "ANALYTICAL_HOLDING_TIMES", ""):
        return []
    return [
        checks.Error(
            "ANALYTICAL_HOLDING_TIMES names no source, so the holding times method versions state "
            "would be ignored.",
            hint="Set ANALYTICAL_HOLDING_TIMES = 'config.integrations.MethodHoldingTimes'.",
            id="analytical.E002",
        )
    ]


class AnalyticalConfig(AppConfig):
    name = "analytical"
    verbose_name = "Testing, QC and OOS"

    def ready(self):
        checks.register(reviewer_check_configured)
        checks.register(holding_times_configured)
