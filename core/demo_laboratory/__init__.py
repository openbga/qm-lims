"""The demonstration laboratory: synthetic work at every step, seeded by reset_demo and
seed_demo --journey after the accounts and the draft configuration.

Everything is created through the application's public services by the demo_<role> accounts,
each within its role and never signing what it authored, in this order: the configuration is
approved, then the lots, the stability study (on a released lot), environmental monitoring,
laboratory resources and a periodic review. Signing verifies a PIN outside any transaction, so
each step commits on its own: a seed that stops part way leaves what it made, and the reset that
runs it erases everything before it starts again.
"""

from django.views.decorators.debug import sensitive_variables

from quality.models import Lot

from .configuration import approve_configuration
from .context import PREFIX, Context
from .lots import seed_lots
from .monitoring import seed_monitoring
from .resources import seed_resources
from .reviews import seed_reviews
from .stability import seed_stability

__all__ = ["Context", "seeded", "seed_laboratory"]

# The first lot the seed makes: its presence says the laboratory was seeded.
FIRST_LOT = f"{PREFIX}LOT-0001"


def seeded(analyst):
    """Whether the laboratory is already there: True when demo_analyst received its first lot;
    a lot of that number received by anyone else is refused as a collision."""
    lot = Lot.objects.filter(number=FIRST_LOT).first()
    if lot is None:
        return False
    if lot.created_by_id != analyst.pk:
        raise ValueError(f"Lot {FIRST_LOT} exists and was not received by demo_analyst.")
    return True


@sensitive_variables()
def seed_laboratory(ctx):
    """Approve the seeded configuration and create the demonstration's work."""
    approve_configuration(ctx)
    lots = seed_lots(ctx)
    seed_stability(ctx, lots["0009"])
    seed_monitoring(ctx)
    seed_resources(ctx)
    seed_reviews(ctx)
    return lots
