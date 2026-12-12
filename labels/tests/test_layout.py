"""The label stock: LABEL_SIZE, its check at start-up, and the text sizes a label may take."""

from decimal import Decimal

import pytest
from django.core.exceptions import ImproperlyConfigured

from labels.checks import label_size
from labels.layout import FONT_PT, Stock, layout, parse, sizes, stock


@pytest.mark.parametrize(
    "text, width, height",
    [
        ("57x32", "57", "32"),
        ("57X32", "57", "32"),
        (" 102 x 51 mm ", "102", "51"),
        ("50.8×25.4", "50.8", "25.4"),
        ("150x100", "150", "100"),
        ("30x15", "30", "15"),
        ("40x40", "40", "40"),
    ],
)
def test_a_label_stock_is_width_by_height_in_millimetres(text, width, height):
    assert parse(text) == Stock(Decimal(width), Decimal(height))


@pytest.mark.parametrize(
    "text",
    ["", "57", "57x", "57x32x10", "2x1in", "57,5x32", "57.25x32", "29x15", "57x14", "151x32"],
)
def test_a_label_stock_that_is_not_a_size_is_refused(text):
    with pytest.raises(ValueError, match="LABEL_SIZE"):
        parse(text)


def test_a_label_stock_is_landscape():
    with pytest.raises(ValueError, match="landscape"):
        parse("32x57")


def test_the_deployment_check_names_a_wrong_label_size(settings):
    settings.LABEL_SIZE = "57x32"
    assert label_size(None) == []
    settings.LABEL_SIZE = "A4"
    errors = label_size(None)
    assert [error.id for error in errors] == ["labels.E001"]
    assert "57x32" in errors[0].hint
    with pytest.raises(ImproperlyConfigured, match="LABEL_SIZE"):
        stock()


def test_the_code_is_as_tall_as_the_label_allows_and_the_text_sits_beside_it():
    long = layout(parse("76x25"), Decimal("6"))
    assert long.code == Decimal("22.00")  # 25 mm less two margins of 1.5 mm
    assert long.text_left == Decimal("23.50")
    short = layout(parse("57x32"), Decimal("6"))
    assert short.code == Decimal("23.94")  # at most 42 % of the width
    assert (short.width, short.height, short.font) == (Decimal("57.00"), Decimal("32.00"), 6)


def test_the_text_sizes_run_from_the_smallest_to_the_largest():
    steps = sizes()
    assert steps[0] == FONT_PT[0] and steps[-1] == FONT_PT[1]
    assert steps == sorted(steps) and len(set(steps)) == len(steps)
