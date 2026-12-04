"""A label as a PDF of one page the size of the label stock (labels/layout.py).

The markup is labels/templates/labels/pdf/label.html, laid out by WeasyPrint through
``reporting.render.render_document``, which loads only the vendored Archivo font and refuses
every other resource. The text takes the largest size at which the label is one page; a label
that is not one page even at the smallest size is refused (LabelTooSmall). The QR code
(ISO/IEC 18004, drawn by segno) is inline SVG in black on white: error correction level M,
raised where that costs no extra size, with the standard quiet zone of four modules around it.
"""

import segno
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

from reporting.render import render_document

from .layout import layout, sizes, stock


def qr_svg(text):
    code = segno.make(text, error="m", micro=False)
    # segno draws only the modules; no text of the record is written into the markup.
    return mark_safe(  # noqa: S308
        code.svg_inline(
            scale=1,
            dark="#000",
            light="#fff",
            border=4,
            svgclass="qr",
            lineclass=None,
            omitsize=True,
        )
    )


class LabelTooSmall(Exception):
    """The label's text does not fit the label stock even at the smallest size."""


def markup(label, fitted):
    return render_to_string(
        "labels/pdf/label.html",
        {"label": label, "layout": fitted, "qr": qr_svg(label.identifier)},
    )


def fit(label, label_stock=None):
    """(layout, laid-out document) of ``label`` at the largest text size at which it is one
    page, found by halving the range of sizes; LabelTooSmall when not even the smallest is."""
    label_stock = label_stock or stock()
    candidates = sizes()
    found, low, high = None, 0, len(candidates) - 1
    while low <= high:
        middle = (low + high) // 2
        fitted = layout(label_stock, candidates[middle])
        document = render_document(markup(label, fitted))
        if len(document.pages) == 1:
            found, low = (fitted, document), middle + 1
        else:
            high = middle - 1
    if found is None:
        raise LabelTooSmall(
            f"The {label.title.lower()} label does not fit the label stock "
            f"({label_stock.text}) even in the smallest text. Set LABEL_SIZE to a larger stock."
        )
    return found


def pdf(label):
    _fitted, document = fit(label)
    return document.write_pdf()
