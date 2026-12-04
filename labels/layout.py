"""The label stock and how a label's text fits it.

``LABEL_SIZE`` names the stock the laboratory's label printer holds: width x height in
millimetres, landscape (for example ``57x32``). Every label is one page of exactly that size:
the QR code on the left as tall as the label allows, and the text beside it at the largest size
at which every line fits on the one page when long lines wrap (labels/render.py lays the label
out to find it). Nothing is cut: a label whose text does not fit even at the smallest size is
refused, and the laboratory chooses a larger stock.
"""

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

SIZE = re.compile(
    r"^\s*(\d{2,3}(?:\.\d)?)\s*[x×]\s*(\d{2,3}(?:\.\d)?)\s*(?:mm)?\s*$", re.IGNORECASE
)
WIDTH = (Decimal(30), Decimal(150))  # millimetres
HEIGHT = (Decimal(15), Decimal(100))
MARGIN = Decimal("1.5")  # inside the label's edge, where thermal printers may not print
GAP = Decimal("1.5")  # between the code and the text
CODE_SHARE = Decimal("0.42")  # the code takes at most this share of the width
FONT_PT = (Decimal("4.5"), Decimal("9"))  # smallest and largest text, in points
FONT_STEP = Decimal("0.25")
SIZE_HELP = "LABEL_SIZE is the label stock, width x height in millimetres, for example 57x32."


@dataclass(frozen=True)
class Stock:
    width: Decimal
    height: Decimal

    @property
    def text(self):
        return f"{self.width.normalize():f} × {self.height.normalize():f} mm"


def parse(text):
    """The ``Stock`` that ``text`` names; ValueError when it is not a landscape label within
    30-150 by 15-100 mm."""
    match = SIZE.match(text or "")
    if not match:
        raise ValueError(SIZE_HELP)
    width, height = (Decimal(value) for value in match.groups())
    if not (WIDTH[0] <= width <= WIDTH[1] and HEIGHT[0] <= height <= HEIGHT[1]):
        raise ValueError(
            "LABEL_SIZE must be from 30 to 150 mm wide and from 15 to 100 mm high; "
            f"{text.strip()} is not."
        )
    if height > width:
        raise ValueError("LABEL_SIZE is landscape: the width is at least the height.")
    return Stock(width, height)


def stock():
    try:
        return parse(settings.LABEL_SIZE)
    except ValueError as exc:
        raise ImproperlyConfigured(str(exc)) from exc


def _mm(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Layout:
    """Dimensions in millimetres and the text size in points, as the PDF's stylesheet uses
    them."""

    width: Decimal
    height: Decimal
    margin: Decimal
    gap: Decimal
    code: Decimal
    font: Decimal

    @property
    def text_left(self):
        return self.code + self.gap


def sizes():
    """Every text size a label may take, smallest first."""
    count = int((FONT_PT[1] - FONT_PT[0]) / FONT_STEP)
    return [FONT_PT[0] + FONT_STEP * step for step in range(count + 1)]


def layout(stock, font):
    """The label at text size ``font``: the code as tall as the label allows (at most a share
    of its width), the text beside it."""
    inner = stock.height - 2 * MARGIN
    return Layout(
        width=_mm(stock.width),
        height=_mm(stock.height),
        margin=MARGIN,
        gap=GAP,
        code=_mm(min(inner, stock.width * CODE_SHARE)),
        font=font,
    )
