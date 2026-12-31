from copy import deepcopy

from norsk_lexicon.application.operations.export.build import project_paradigms
from tests.source_fixtures import admit_all


def test_every_source_analysis_and_null_row_retains_its_coordinate_and_ipa():
    pronunciation = [{"ipa": "ɑ", "source": "nb_uttale", "sampa": None, "tone": 0}]
    lemma = {
        "paradigm_info": [
            {
                "paradigm_id": 1,
                "tags": ["NOUN"],
                "standardisation": "NON_STANDARD",
                "from": None,
                "to": "2012-01-01",
                "inflection_group": "x",
                "inflection": [
                    {"word_form": "a", "tags": ["Sing"], "pronunciation": pronunciation},
                    {"word_form": None, "tags": []},
                ],
            },
            {
                "paradigm_id": 2,
                "tags": ["NOUN"],
                "standardisation": "REGISTERED",
                "inflection": [{"word_form": "a", "tags": ["Plur"]}],
            },
        ]
    }
    before = deepcopy(lemma)
    result = project_paradigms(lemma, 3)
    assert [p["paradigm_id"] for p in result] == [1, 2]
    assert result[0]["path"] == "lemmas/3/paradigm_info/0"
    assert result[0]["rows"][1] == {
        "path": "lemmas/3/paradigm_info/0/inflection/1",
        "word_form": None,
        "tags": [],
    }
    assert result[0]["rows"][0]["pronunciation"] == pronunciation
    assert result[0]["standardisation"] == "NON_STANDARD"
    assert result[1]["standardisation"] == "REGISTERED"
    assert result[0]["rows"][0]["tags"] != result[1]["rows"][0]["tags"]
    assert "from" not in result[1] and result[0]["from"] is None
    assert lemma == before
    result[0]["rows"][0]["pronunciation"][0]["ipa"] = "changed"
    assert lemma == before


def test_form_typography_is_kept_separate_from_spelling():
    lemma = {
        "paradigm_info": [
            {
                "paradigm_id": None,
                "tags": [],
                "inflection": [
                    {"word_form": "CO2-en", "tags": [], "markdown_word_form": "CO_2_-en"}
                ],
            }
        ]
    }
    result = project_paradigms(lemma, 0)[0]["rows"][0]
    assert result["word_form"] == result["display"]["text"] == "CO2-en"
    assert result["display"]["segments"][1]["type"] == "Subscript"


def test_lemma_ipa_is_copied_without_body_respelling_notes():
    from norsk_lexicon.application.operations.export.build import project_pronunciation

    source = {
        "pronunciation": [
            {
                "ipa": "ˈhɑʂkə",
                "source": "nb_uttale",
                "tone": 2,
                "sampa": None,
                "needs_review": False,
            }
        ]
    }
    assert project_pronunciation(source) == source["pronunciation"]
    assert project_pronunciation({}) == []


def test_captured_table_oracle_preserves_headers_cells_spans_and_literal_whitespace():
    from pathlib import Path

    from tests.schema7.assertions import CapturedHtml, html_tables

    root = Path(__file__).parents[2] / "tests/testdata/schema7/live"
    tables = html_tables(CapturedHtml((root / "98.html").read_text()).root)
    assert len(tables) == 1
    assert tables[0][0] == [
        {"tag": "th", "rowspan": 1, "colspan": 3, "text": "entall"},
        {"tag": "th", "rowspan": 2, "colspan": 1, "text": "flertall"},
    ]
    assert tables[0][1][0]["text"] == "hankjønn\u00a0/hunkjønn"
    assert [c["text"] for c in tables[0][2]] == ["abstrakt", "abstrakt", "abstrakte", "abstrakte"]
    verb = html_tables(CapturedHtml((root / "22482.html").read_text()).root)
    assert len(verb) == 2
    assert any(cell["text"].startswith("å\u00a0") for row in verb[0] for cell in row)
    assert any(cell["text"].startswith("har\u00a0") for row in verb[0] for cell in row)
    assert any(cell["rowspan"] > 1 for row in verb[0] for cell in row)
    compound = html_tables(CapturedHtml((root / "126189.html").read_text()).root)
    assert any("forsørger\u00adtap" in cell["text"] for row in compound[0] for cell in row)


def test_populated_registered_expression_is_not_assumed_to_have_a_table():
    import json
    from pathlib import Path

    from tests.schema7.assertions import CapturedHtml, html_tables

    root = Path(__file__).parents[2] / "tests/testdata/schema7"
    raw = json.loads((root / "raw/100583.json").read_bytes())
    paradigm = project_paradigms(raw["lemmas"][0], 0)[0]
    assert paradigm["standardisation"] == "REGISTERED"
    assert paradigm["rows"][0]["word_form"] == "fra A til Å"
    assert html_tables(CapturedHtml((root / "live/100583.html").read_text()).root) == []


def test_public_tables_given_live_captures_expect_exact_cells_and_spans():
    import json
    from pathlib import Path

    from norsk_lexicon.application.operations.export.build import build_lemma
    from norsk_lexicon.domain.english.store import EnglishStore
    from tests.schema7.assertions import CapturedHtml, html_tables

    root = Path(__file__).parents[2] / "tests/testdata/schema7"
    for aid in [
        38,
        4621,
        57469,
        49,
        55,
        98,
        22482,
        50384,
        54109,
        66161,
        69211,
        69685,
        100583,
        107165,
        126189,
        99634,
        7096,
        9919,
    ]:
        raw = json.loads((root / f"raw/{aid}.json").read_bytes())
        result = build_lemma(raw, EnglishStore({}), aid, lookup=admit_all(lambda aid: None))
        actual = [
            [
                [
                    {
                        "rowspan": cell["rowspan"],
                        "colspan": cell["colspan"],
                        "text": "".join(a["text"] for a in cell["alternatives"]),
                    }
                    for cell in row["cells"]
                ]
                for row in table["rows"]
            ]
            for group in result["presentation"]["inflection_tables"]
            for table in group["tables"]
        ]
        expected = html_tables(CapturedHtml((root / f"live/{aid}.html").read_text()).root)
        for table in expected:
            for row in table:
                for cell in row:
                    cell.pop("tag")
                    cell["text"] = cell["text"].replace("\u00ad", "")
        assert actual == expected, aid


def test_all_thirty_captured_pages_have_the_same_expanded_table_rows():
    """Schema groups by lemma; live HTML may merge several lemmas into one table."""
    import json
    from collections import Counter
    from pathlib import Path

    from norsk_lexicon.application.operations.export.build import build_lemma
    from norsk_lexicon.domain.english.store import EnglishStore
    from tests.schema7.assertions import CapturedHtml, html_tables

    def expand(table):
        grid = {}
        for r, row in enumerate(table):
            c = 0
            for cell in row:
                while (r, c) in grid:
                    c += 1
                for dr in range(cell["rowspan"]):
                    for dc in range(cell["colspan"]):
                        grid[r + dr, c + dc] = cell["text"].replace("\u00ad", "")
                c += cell["colspan"]
        return [
            tuple(grid[r, c] for c in sorted(col for row, col in grid if row == r))
            for r in range(len(table))
        ]

    root = Path(__file__).parents[2] / "tests/testdata/schema7"
    captures = json.loads((root / "live/manifest.json").read_bytes())
    assert len(captures) == 30
    for aid in captures:
        raw = json.loads((root / f"raw/{aid}.json").read_bytes())
        result = build_lemma(raw, EnglishStore({}), int(aid), lookup=admit_all(lambda aid: None))
        expected = html_tables(CapturedHtml((root / f"live/{aid}.html").read_text()).root)
        headers, bodies = set(), Counter()
        for group in result["presentation"]["inflection_tables"]:
            for table in group["tables"]:
                rows = [
                    [
                        dict(
                            rowspan=c["rowspan"],
                            colspan=c["colspan"],
                            text="".join(a["text"] for a in c["alternatives"]),
                        )
                        for c in row["cells"]
                    ]
                    for row in table["rows"]
                ]
                for row, expanded in zip(table["rows"], expand(rows), strict=True):
                    if row["kind"] == "header":
                        headers.add(expanded)
                    else:
                        bodies[expanded] += 1
        expected_headers, expected_bodies = set(), Counter()
        for table in expected:
            expanded = expand(table)
            # Captured noun gender labels can be th inside body rows.
            header_count = 1 if table and table[0][0]["text"] == "infinitiv" else 2
            expected_headers.update(expanded[:header_count])
            expected_bodies.update(expanded[header_count:])
        assert headers == expected_headers, aid
        assert bodies == expected_bodies, aid
