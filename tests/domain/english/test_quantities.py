"""Quantity preservation across locale and notation changes."""

import random

import pytest

from norsk_lexicon.domain.english.validation import validate_body
from norsk_lexicon.domain.panel.packets import Slot


def test_quantities_given_generated_locale_formats_expect_equal_values():
    randomizer = random.Random(73191)
    for _ in range(150):
        number = randomizer.randrange(1000, 999999999)
        for separator in (" ", "\u00a0", "\u202f", "."):
            source = f"{number:,}".replace(",", separator) + ",25 enheter"
            english = f"{number:,.2f}".replace(".00", ".25") + " units"
            assert validate_body(Slot("id", source, "example"), english, None).text == english
            with pytest.raises(ValueError, match="quantities"):
                validate_body(Slot("id", source, "example"), f"{number + 1:,.2f} units", None)


@pytest.mark.parametrize(
    "source,english",
    [
        ("ca. 7,25 liter", "about 7.25 liters"),
        ("(Bok 12,34)", "(Book 12:34)"),
        ("fra 17–29 enheter", "from 17-29 units"),
        ("3/8 enhet", "0.375 unit"),
        ("2,5 × 10^3 enheter", "2.5e3 units"),
        ("17 m²", "17 m2"),
        ("(fra 2. Kor 12,7) ha noe", "(from 2 Corinthians 12:7) have something"),
        ("(etter 2. Mos 3,8) ha i overflod", "(after Exodus 3:8) have in abundance"),
        ("(etter Luk 1,26–32)", "(according to Luke 1:26–32)"),
        ("(1. Kong 3,16–28))", "(1 Kings 3:16–28))"),
        ("særlig hos Lukas 2,1–20", "especially in Luke 2:1–20"),
        ("midt i 1970-årene", "in the mid-1970s"),
    ],
)
def test_quantities_given_equivalent_notation_expect_valid(source, english):
    assert validate_body(Slot("id", source, "example"), english, None).text == english


@pytest.mark.parametrize(
    "source,english",
    [
        ("7,25 enheter", "725 units"),
        ("(Bok 12,34)", "(Book 12:35)"),
        ("17–29 enheter", "17-30 units"),
        ("3/8 enhet", "3/4 unit"),
        ("2,5 × 10^3 enheter", "2.5e4 units"),
        ("17 m²", "17 m3"),
        ("7 og 7 enheter", "7 units"),
        ("(fra 2. Kor 12,7)", "(from 2 Corinthians 12:8)"),
        ("(etter Luk 1,26–32)", "(according to Luke 1:26–33)"),
        ("(etter Luk 1,26–32)", "(according to Luke 1.26–32)"),
        ("midt i 1970-årene", "in the mid-1980s"),
    ],
)
def test_quantities_given_changed_or_lost_value_expect_invalid(source, english):
    with pytest.raises(ValueError, match="quantities"):
        validate_body(Slot("id", source, "example"), english, None)


@pytest.mark.parametrize(
    "source,english",
    [
        ("−7,5 grader", "-7.5 degrees"),
        ("2 × 10³ enheter", "2000 units"),
        ("(7,25 liter)", "(7.25 liters)"),
        ("17–29 enheter", "17 to 29 units"),
    ],
)
def test_quantities_given_signs_exponents_and_parentheses_expect_equal(source, english):
    assert validate_body(Slot("id", source, "example"), english, None).text == english


@pytest.mark.parametrize(
    "source,english", [("−7 grader", "+7 degrees"), ("7–9 grader", "7 to -9 degrees")]
)
def test_quantities_given_changed_sign_expect_invalid(source, english):
    with pytest.raises(ValueError, match="quantities"):
        validate_body(Slot("id", source, "example"), english, None)


def test_quantities_given_generated_whole_hours_expect_clock_format_equivalence():
    for hour in range(24):
        source = f"ved {hour}"
        assert validate_body(Slot("id", source, "example"), f"at {hour}:00", None)
        with pytest.raises(ValueError, match="quantities"):
            validate_body(Slot("id", source, "example"), f"at {hour}:01", None)


def test_quantities_given_generated_multicomponent_notation_expect_preserved_parts():
    for major in range(1, 5):
        for minor in range(10, 16):
            source = f"tid {major}.{minor}.04"
            assert validate_body(Slot("id", source, "example"), f"time {major}.{minor}.04", None)
            with pytest.raises(ValueError, match="quantities"):
                validate_body(Slot("id", source, "example"), f"time {major}.{minor}.05", None)


def test_quantities_given_generated_signed_grouping_expect_locale_equivalence():
    randomizer = random.Random(48223)
    for _ in range(100):
        number = -randomizer.randrange(1000, 999999)
        source = f"{number:,}".replace(",", ".") + " enheter"
        english = f"{number:,} units"
        assert validate_body(Slot("id", source, "example"), english, None)
        assert validate_body(Slot("id", source, "example"), f"{number} units", None)
        with pytest.raises(ValueError, match="quantities"):
            validate_body(Slot("id", source, "example"), f"{-number:,} units", None)


def test_quantities_given_generated_powers_expect_equal_values_and_reject_changes():
    superscripts = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
    for base in range(2, 10):
        for exponent in range(2, 6):
            for notation in (
                f"{base}^{exponent}",
                f"{base}{str(exponent).translate(superscripts)}",
            ):
                slot = Slot("id", f"mengde {notation}", "example")
                assert validate_body(slot, f"quantity {base**exponent}", None)
                with pytest.raises(ValueError, match="quantities"):
                    validate_body(slot, f"quantity {base**exponent + 1}", None)
