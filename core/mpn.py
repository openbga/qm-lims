"""The most probable number (MPN) of a serial dilution test: tubes inoculated with the product at
several dilutions, incubated and each read as positive (the growth or change the method looks
for) or negative.

The source is the FDA Bacteriological Analytical Manual, Appendix 2, "Most Probable Number from
Serial Dilutions" (R. Blodgett, August 2023 edition). The MPN is the concentration that makes the
outcome most probable: the solution λ of

    Σ g·m / (1 − exp(−λ·m)) = Σ t·m

over the dilutions, each with t tubes holding m g or mL of the product, g of them positive. It is
solved here by bisection in decimal arithmetic of 40 significant digits, which gives the same
digits on every machine, and rounded half up to two significant figures, as the manual's tables
are. The manual reports the outcome with no positive tube as less than the lowest MPN of an
outcome with a positive tube, and the outcome with every tube positive as more than the highest
MPN of an outcome with a negative tube; both bounds are calculated from the tubes inoculated.

Approximate 95 % confidence limits use the normal approximation to the logarithm of the MPN that
the manual describes (after Haldane, 1939): B = Σ g·m²·T / (T − 1)², T = exp(−MPN·m), and the
standard error of ln MPN is 1 / (MPN·√B). The manual's tables use another method (a modification
of de Man, 1983), so their limits differ.

The rarity index (Blodgett, 2002; Jarvis, Wilrich and Wilrich, J. Appl. Microbiol. 109:1660,
2010) is the probability of the outcome at its own MPN divided by that of the most likely outcome
at the same MPN, which has floor((t + 1)·(1 − T)) positive tubes at each dilution. Category 1 is
an index from 0.05, an outcome expected often; 2 from 0.01, expected only rarely; 3 below 0.01,
expected extremely rarely, which suggests a laboratory error or interference. An outcome with no
positive tube or with every tube positive has an index of 1.
"""

import math
from dataclasses import dataclass
from decimal import MAX_EMAX, MIN_EMIN, ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction

DIGITS = 40
ITERATIONS = 400
Z95 = Decimal("1.96")
RARE = Decimal("0.05")  # below this, category 2
EXTREMELY_RARE = Decimal("0.01")  # below this, category 3


class MpnError(ValueError):
    """The outcome has no finite most probable number."""


@dataclass(frozen=True)
class Tubes:
    """The tubes of one dilution: the product in each (g or mL, exact), how many were
    inoculated and how many are positive."""

    amount: Fraction
    tubes: int
    positive: int


def _context(ctx):
    ctx.prec = DIGITS
    ctx.rounding = ROUND_HALF_UP
    # A dilution holding much product at a high concentration gives exp(−λ·m) far below the
    # default exponent range; it must stay a tiny number, not become 0.
    ctx.Emin = MIN_EMIN
    ctx.Emax = MAX_EMAX


def _decimal(value):
    return Decimal(value.numerator) / Decimal(value.denominator)


def _levels(levels):
    return [(_decimal(level.amount), level.tubes, level.positive) for level in levels]


def estimate(levels):
    """The MPN of an outcome with at least one positive and one negative tube, unrounded (a
    Decimal of 40 significant digits), per g or mL of product."""
    with localcontext() as ctx:
        _context(ctx)
        rows = _levels(levels)
        positive = sum(g for _, _, g in rows)
        total = sum((m * t for m, t, _ in rows), Decimal(0))
        negative = sum((m * (t - g) for m, t, g in rows), Decimal(0))
        if positive == 0 or negative == 0:
            raise MpnError("An MPN needs a positive tube and a negative tube.")

        def excess(lam):
            """Decreasing in λ: positive below the MPN, negative above it."""
            return sum((g * m / (1 - (-lam * m).exp()) for m, _, g in rows if g), -total)

        # m / (1 − exp(−λm)) lies between 1/λ and 1/λ + m, so the MPN lies between these.
        low, high = positive / total, positive / negative
        tolerance = Decimal(1).scaleb(-(DIGITS - 5))
        for _ in range(ITERATIONS):
            if high - low <= low * tolerance:
                break
            middle = (low * high).sqrt()
            if excess(middle) > 0:
                low = middle
            else:
                high = middle
        return (low + high) / 2


def two_figures(value):
    """A positive Decimal rounded half up to two significant figures, written plainly: 3.0,
    0.94, 43, 1100."""
    with localcontext() as ctx:
        _context(ctx)
        # Writing a large value out in full needs as many digits as it has.
        ctx.prec = max(DIGITS, value.adjusted() + 3)
        exponent = value.adjusted() - 1
        rounded = value.quantize(Decimal(1).scaleb(exponent))
        if rounded.adjusted() > value.adjusted():  # 9.96 → 10.0 → 10
            rounded = rounded.quantize(Decimal(1).scaleb(exponent + 1))
        if rounded.as_tuple().exponent > 0:
            rounded = rounded.quantize(Decimal(1))  # 1.1E+3 → 1100
        return rounded


def figures(value, digits=6):
    """A Decimal to ``digits`` significant figures, half up, with "…" when that shortens it."""
    with localcontext() as ctx:
        _context(ctx)
        ctx.prec = max(DIGITS, value.adjusted() + 3)
        shown = value.quantize(Decimal(1).scaleb(value.adjusted() - digits + 1))
        text = format(shown, "f")
        return text if shown == value else f"{text}…"


def _outcomes_with_one_changed(levels, positive):
    """Each outcome with every tube negative (or positive) but one."""
    for index, level in enumerate(levels):
        changed = []
        for other, row in enumerate(levels):
            if positive:
                g = 1 if other == index else 0
            else:
                g = row.tubes - 1 if other == index else row.tubes
            changed.append(Tubes(row.amount, row.tubes, g))
        if level.tubes >= 1:
            yield changed


def less_than(levels):
    """What an outcome with no positive tube is less than: the lowest MPN of an outcome with
    one positive tube, rounded to two significant figures."""
    if sum(level.tubes for level in levels) < 2:
        raise MpnError("An MPN needs at least two tubes.")
    return two_figures(min(estimate(o) for o in _outcomes_with_one_changed(levels, True)))


def highest(levels):
    """The highest MPN of an outcome with one negative tube, unrounded: what an outcome with every
    tube positive is more than."""
    if sum(level.tubes for level in levels) < 2:
        raise MpnError("An MPN needs at least two tubes.")
    return max(estimate(o) for o in _outcomes_with_one_changed(levels, False))


def more_than(levels):
    """What an outcome with every tube positive is reported as more than: ``highest`` rounded to
    two significant figures."""
    return two_figures(highest(levels))


def limits(levels, mpn):
    """Approximate 95 % confidence limits (lower, upper) of an unrounded MPN, each rounded to two
    significant figures."""
    with localcontext() as ctx:
        _context(ctx)
        information = Decimal(0)
        for m, _, g in _levels(levels):
            if g:
                t = (-mpn * m).exp()
                information += g * m * m * t / ((t - 1) ** 2)
        spread = (Z95 / (mpn * information.sqrt())).exp()
        return two_figures(mpn / spread), two_figures(mpn * spread)


def _power(base, exponent):
    """``base`` to a whole ``exponent``; anything to the power 0 is 1, even 0 (an underflowed
    probability whose outcome count is the most likely one)."""
    return Decimal(1) if exponent == 0 else base**exponent


def rarity(levels, mpn):
    """The rarity index of the outcome at its unrounded MPN, unrounded."""
    with localcontext() as ctx:
        _context(ctx)
        index = Decimal(1)
        for m, t, g in _levels(levels):
            negative = (-mpn * m).exp()
            positive = 1 - negative
            likely = min(math.floor((t + 1) * positive), t)
            index *= (
                Decimal(math.comb(t, g))
                / Decimal(math.comb(t, likely))
                * _power(positive, g - likely)
                * _power(negative, likely - g)
            )
        return index


def category(index):
    """The rarity category of an index: 1, 2 or 3."""
    if index >= RARE:
        return 1
    if index >= EXTREMELY_RARE:
        return 2
    return 3
