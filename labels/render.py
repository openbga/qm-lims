"""A label as a PDF of one page the size of the label stock (labels/layout.py).

The markup is labels/templates/labels/pdf/label.html, laid out by WeasyPrint through
``reporting.render.render_document``, which loads only the vendored Archivo font and refuses
every other resource. The text takes the largest size at which the label is one page; a label
whose full text is not one page even at the smallest size prints its short form where it has
one (a long list of containers as a count), and is otherwise refused (LabelTooSmall). The QR
code (ISO/IEC 18004, drawn by segno) is inline SVG in black on white: error correction level M,
raised where that costs no extra size, with the standard quiet zone of four modules around it;
a code whose modules would print smaller than ``MIN_MODULE_MM`` is refused too.
"""

import logging
from decimal import Decimal

import segno
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

from reporting.render import RenderError, render_document, resources

from .layout import layout, sizes, stock

logger = logging.getLogger(__name__)

QUIET_ZONE = 4  # modules of light margin around the code, as ISO/IEC 18004 asks
# The smallest module printed: two dots of a 203 dpi thermal printer (0.125 mm a dot).
MIN_MODULE_MM = Decimal("0.25")


class LabelTooSmall(Exception):
    """The label's text or its code does not fit the label stock."""


def qr_code(text):
    return segno.make(text, error="m", micro=False)


def qr_svg(code):
    # segno draws only the modules; no text of the record is written into the markup.
    return mark_safe(  # noqa: S308
        code.svg_inline(
            scale=1,
            dark="#000",
            light="#fff",
            border=QUIET_ZONE,
            svgclass="qr",
            lineclass=None,
            omitsize=True,
        )
    )


def markup(label, fitted, lines=None, code=None):
    code = code or qr_code(label.identifier)
    return render_to_string(
        "labels/pdf/label.html",
        {
            "label": label,
            "lines": label.lines if lines is None else lines,
            "layout": fitted,
            "qr": qr_svg(code),
        },
    )


def _largest(label, lines, label_stock, code, render):
    """(layout, document) at the largest size at which ``lines`` keep the label one page, or
    None: the largest size first (most labels on a larger stock), then halving the range."""
    candidates = sizes()

    def attempt(font):
        fitted = layout(label_stock, font)
        document = render(markup(label, fitted, lines, code))
        return (fitted, document) if len(document.pages) == 1 else None

    if found := attempt(candidates[-1]):
        return found
    found, low, high = None, 0, len(candidates) - 2
    while low <= high:
        middle = (low + high) // 2
        if result := attempt(candidates[middle]):
            found, low = result, middle + 1
        else:
            high = middle - 1
    return found


def fit(label, label_stock=None):
    """(layout, laid-out document) of ``label`` on one page, with its full lines or, failing
    that, its short form; LabelTooSmall when neither fits even in the smallest text, or when
    the code's modules would be too small to read."""
    from weasyprint.text.fonts import FontConfiguration

    label_stock = label_stock or stock()
    code = qr_code(label.identifier)
    fitted = layout(label_stock, sizes()[0])
    modules = code.symbol_size(scale=1, border=QUIET_ZONE)[0]
    if fitted.code / modules < MIN_MODULE_MM:
        raise LabelTooSmall(
            f"The code of {label.identifier} would print too small to read on the label stock "
            f"({label_stock.text}). Set LABEL_SIZE to a larger stock."
        )
    allowed, fonts = resources(), FontConfiguration()

    def render(html):
        try:
            return render_document(html, allowed=allowed, font_config=fonts)
        except Exception as exc:  # a renderer or font failure: the record page says so
            logger.exception("Label rendering failed")
            raise RenderError(str(exc) or exc.__class__.__name__) from exc

    for lines in (label.lines, label.short):
        if lines is not None and (found := _largest(label, lines, label_stock, code, render)):
            return found
    raise LabelTooSmall(
        f"The {label.title.lower()} label does not fit the label stock "
        f"({label_stock.text}) even in the smallest text. Set LABEL_SIZE to a larger stock."
    )


def pdf(label):
    _fitted, document = fit(label)
    return document.write_pdf()
