import json
import subprocess
import sys
from pathlib import Path

import pytest

from norsk_lexicon.application.operations.schema7_raw_oracle import (
    OracleError,
    compare_tokens,
    raw_tokens,
)
from tests.schema7.assertions import CapturedHtml

ROOT = Path(__file__).parents[2]
FIXTURES = ROOT / "tests/testdata/schema7"


def test_raw_oracle_cannot_import_production_source_even_transitively():
    program = """
import importlib.abc, sys
class DenySource(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith("norsk_lexicon.domain.source"):
            raise AssertionError(fullname)
sys.meta_path.insert(0, DenySource())
import norsk_lexicon.application.operations.schema7_raw_oracle
assert not any(k.startswith("norsk_lexicon.domain.source") for k in sys.modules)
"""
    subprocess.run([sys.executable, "-c", program], check=True)


def test_raw_oracle_preserves_whitespace_typography_and_link_target():
    raw = {
        "content": " x $ $ ",
        "items": [
            {"type_": "subscript", "text": "2"},
            {
                "type_": "article_ref",
                "article_id": 31249,
                "definition_id": 2,
                "definition_order": 1,
                "lemmas": [{"lemma": "konkret", "hgno": 3}],
            },
        ],
    }
    expected = [
        ("text", " x "),
        ("open", "Subscript"),
        ("text", "2"),
        ("close", "Subscript"),
        ("text", " "),
        ("link_start", 31249, 2),
        ("text", "konkret (III, 1)"),
        ("link_end",),
        ("text", " "),
    ]
    actual = raw_tokens(raw, {})
    assert actual == expected
    for corrupt in [
        actual[1:],
        [*actual[:1], *actual[2:]],
        [tuple("bad" if v == 31249 else v for v in t) for t in actual],
    ]:
        with pytest.raises(OracleError, match="0/0: token"):
            compare_tokens(expected, corrupt, "0/0")


@pytest.mark.parametrize(
    "raw",
    [
        {"content": "$", "items": []},
        {"content": "", "items": [{"type_": "entity", "id": "x"}]},
        {"content": "$", "items": [{"type_": "unknown"}]},
        {"content": "$", "items": [{"type_": "fraction", "numerator": 1, "denominator": 0}]},
    ],
)
def test_unknown_and_malformed_raw_shapes_fail(raw):
    with pytest.raises(OracleError):
        raw_tokens(raw, {})


@pytest.mark.parametrize(
    ("article_id", "expected"),
    [
        (1, "jamfør A-dur og a-moll"),
        (49, "til forskjell fra løssalg"),
        (55, "medisinsk"),
        (98, "motsatt konkret (III, 1)"),
        (9919, "som formelt subjekt:"),
        (14254, "i språkvitenskap"),
        (42206, "i matematikk"),
        (99634, "i Norge:"),
        (100586, "Se: absolutt, flertall"),
        (100617, "Sjå: akter"),
        (123558, "Se: nerve"),
    ],
)
def test_captured_html_confirms_role_examples(article_id, expected):
    html = CapturedHtml((FIXTURES / f"live/{article_id}.html").read_text()).root
    explanations = [
        " ".join(n.visible_text.split()).rstrip("; ") for n in html.select(class_name="explanation")
    ]
    assert expected in explanations
    if article_id == 98:
        refs = list(html.select(tag="a", class_name="article_ref"))
        assert any(
            ref.attrs.get("href") == "/nob/bm/31249#def2" and ref.visible_text == "konkret (III, 1)"
            for ref in refs
        )


def test_captured_html_distinguishes_numbered_siblings_and_bullet_subdefinitions():
    for aid in [7096, 50384, 54109, 26525, 4621]:
        root = CapturedHtml((FIXTURES / f"live/{aid}.html").read_text()).root
        assert list(root.select(tag="ul", class_name="sub_definition_disc"))
    for aid in [7096, 54109, 4621]:
        root = CapturedHtml((FIXTURES / f"live/{aid}.html").read_text()).root
        assert list(root.select(tag="ol", class_name="sub_definitions"))


def test_empty_usage_content_list_falls_back_to_literal_text_in_live_57469():
    root = Path(__file__).parents[1] / "testdata/schema7"
    raw = json.loads((root / "raw/57469.json").read_bytes())
    line = raw["body"]["definitions"][0]["elements"][1]
    assert line["items"][0]["content"] == []
    assert raw_tokens(line, {}) == [
        ("text", "forkorting "),
        ("open", "UsageNote"),
        ("text", "st.meld."),
        ("close", "UsageNote"),
    ]
    doc = CapturedHtml((root / "live/57469.html").read_text())
    assert "forkorting st.meld." in [
        n.visible_text for n in doc.root.select(class_name="explanation")
    ]
