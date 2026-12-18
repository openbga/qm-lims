"""The demonstration laboratory: synthetic work at every step, seeded by reset_demo and
seed_demo --journey after the accounts and the draft configuration.

Everything is created through the application's public services by the demo_<role> accounts,
each within its role and never signing what it authored, in this order: the configuration is
approved (and two drafts are left for demo_quality to approve), then the lots, the stability
study (on a released lot), environmental monitoring, laboratory resources, cleaning verification
and a periodic review.
Signing verifies a PIN outside any transaction, so each step commits on its own: a seed that
stops part way leaves what it made, and the reset that runs it erases everything before it
starts again.
"""

from django.views.decorators.debug import sensitive_variables

from quality.models import Lot
from validation.models import ReviewFinding

from . import containers
from .additional_testing import seed_additional_testing
from .cleaning import seed_cleaning
from .configuration import approve_configuration, draft_changes
from .context import FIRST_LOT, LAST_FINDING, Context
from .history import seed_quality_history
from .instrument_checks import seed_instrument_checks
from .lots import seed_lots
from .monitoring import seed_monitoring
from .reconfirmation import seed_reconfirmation
from .resources import seed_resources
from .reviews import seed_reviews
from .sample_units import seed_sample_units
from .stability import seed_programme, seed_stability

__all__ = ["FIRST_LOT", "Context", "seeded", "seed_laboratory"]


def seeded(analyst):
    """Whether the laboratory is already there: True when demo_analyst received its first lot
    and its last step finished. A lot of that number received by anyone else is a collision,
    and a laboratory that stopped part way is refused: only a reset starts it again."""
    lot = Lot.objects.filter(number=FIRST_LOT).first()
    if lot is None:
        return False
    if lot.created_by_id != analyst.pk:
        raise ValueError(f"Lot {FIRST_LOT} exists and was not received by demo_analyst.")
    if not ReviewFinding.objects.filter(quality_reference=LAST_FINDING).exists():
        raise ValueError(
            "The demonstration laboratory was seeded only in part. Run reset_demo on a "
            "demonstration, or seed an empty development database."
        )
    return True


@sensitive_variables()
def seed_laboratory(ctx):
    """Approve the seeded configuration and create the demonstration's work."""
    approve_configuration(ctx)
    draft_changes(ctx)
    containers.configure(ctx)
    lots = seed_lots(ctx)
    lots.update(containers.seed_lots(ctx))
    seed_stability(ctx, lots["0009"])
    seed_programme(ctx, lots)
    seed_additional_testing(ctx, lots["0008"])
    seed_quality_history(ctx)
    seed_monitoring(ctx)
    seed_resources(ctx)
    seed_instrument_checks(ctx)
    seed_cleaning(ctx)
    seed_sample_units(ctx)
    seed_reconfirmation(ctx)
    seed_reviews(ctx)
    return lots
