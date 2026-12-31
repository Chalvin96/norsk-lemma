"""Compare numeric values in Norwegian source and English renderings."""

import re
from collections import Counter
from fractions import Fraction

K_NUMBER = r"\d+(?:[ \u00a0\u202f]\d{3})*(?:[.,]\d+)*"
K_QUANTITY = re.compile(
    rf"(?P<number>[+−-]?{K_NUMBER})(?:\s*/\s*(?P<denominator>\d+)|"
    rf"\s*(?:[×x]\s*10\s*\^|[eE])\s*(?P<exponent>[+−-]?\d+)|"
    rf"\s*\^\s*(?P<power>[+−-]?\d+))?"
)
K_REFERENCE = re.compile(
    r"\b\d+\s*:\s*\d+|(?<=[(])[^()\d]*[^\W\d_][^()\d]*\d+\s*[,;]\s*\d+(?=\s*[)])"
)
K_NORWEGIAN_REFERENCE = re.compile(r"(?:\b\d\.\s*)?\b[A-ZÆØÅ][a-zæøå]{1,7}\.?\s+(\d+),(\d+)\b")
K_WORD_HYPHEN = re.compile(r"(?<=[^\W\d_])-(?=\d)")
K_SCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉", "01234567890123456789")


def validate_quantities(source, english):
    required = collect_quantities(source, locale="no")
    observed = collect_quantities(english, locale="en")
    if required - observed:
        raise ValueError("digits, fractions or quantities lost")


def collect_quantities(text, *, locale):
    text = re.sub(r"(?<=\d)([⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+)", r"^\1", text)
    text = text.translate(K_SCRIPT).replace("⁻", "-").replace("⁺", "+")
    text = K_WORD_HYPHEN.sub(" ", text)
    text = re.sub(r"(?<=\d)\s*[-–—]\s*(?=\d)", " to ", text)
    values = Counter()
    if locale == "no":
        for match in K_NORWEGIAN_REFERENCE.finditer(text):
            values["reference", int(match[1]), int(match[2])] += 1
        text = K_NORWEGIAN_REFERENCE.sub("", text)
    for match in K_REFERENCE.finditer(text):
        numbers = tuple(int(n) for n in re.findall(r"\d+", match[0]))
        key = (
            ("quantity", Fraction(numbers[0]))
            if len(numbers) == 2 and numbers[1] == 0 and numbers[0] < 24
            else ("reference", *numbers)
        )
        values[key] += 1
    text = K_REFERENCE.sub("", text)
    for match in K_QUANTITY.finditer(text):
        values[_parse_quantity(match, locale)] += 1
    return values


def _parse_quantity(match, locale):
    try:
        value = _parse_number(match["number"], locale)
    except ValueError:
        return ("notation", match[0])
    if match["denominator"] is not None:
        denominator = int(match["denominator"])
        if denominator == 0:
            return ("undefined_fraction", value)
        value /= denominator
    if match["exponent"] is not None:
        exponent = int(match["exponent"].replace("−", "-"))
        if abs(exponent) > 1000:
            return ("exponent", value, exponent)
        value *= Fraction(10) ** exponent
    if match["power"] is not None:
        exponent = int(match["power"].replace("−", "-"))
        if abs(exponent) > 1000 or (value == 0 and exponent < 0):
            return ("power", value, exponent)
        value **= exponent
    return ("quantity", value)


def _parse_number(text, locale):
    text = re.sub(r"[ \u00a0\u202f]", "", text)
    decimal, grouping = (",", ".") if locale == "no" else (".", ",")
    if decimal in text and grouping in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        grouping = "." if decimal == "," else ","
    elif grouping in text and not re.fullmatch(
        r"[+−-]?\d{1,3}(?:" + re.escape(grouping) + r"\d{3})+", text
    ):
        decimal, grouping = grouping, decimal
    return Fraction(text.replace("−", "-").replace(grouping, "").replace(decimal, "."))
