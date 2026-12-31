"""Presentation tables from current source paradigms; source analyses remain separate."""

from datetime import date

from norsk_lexicon.domain.source.segments import plain_inline, project_display

K_NOUN_SLOTS = [("Sing", "Ind"), ("Sing", "Def"), ("Plur", "Ind"), ("Plur", "Def")]
K_ADJECTIVE_SLOTS = [
    ("Pos", "Masc/Fem", "Ind", "Sing"),
    ("Pos", "Neuter", "Ind", "Sing"),
    ("Pos", "Def", "Sing"),
    ("Pos", "Plur"),
]
K_VERB_SLOTS = [("Inf",), ("Pres",), ("Past",), ("<PerfPart>",), ("Imp",)]
K_PARTICIPLE_SLOTS = [
    ("Adj", "<PerfPart>", "Masc/Fem", "Ind", "Sing"),
    ("Adj", "<PerfPart>", "Neuter", "Ind", "Sing"),
    ("Adj", "<PerfPart>", "Def", "Sing"),
    ("Adj", "<PerfPart>", "Plur"),
    ("Adj", "<PresPart>"),
]
K_GENDERS = {
    "Masc": ("hankjønn", "en\u00a0"),
    "Fem": ("hunkjønn", "ei/en\u00a0"),
    "Neuter": ("intetkjønn", "et\u00a0"),
}


def build_presentation(raw, *, as_of=None):
    today = (as_of or date.today()).isoformat()
    groups = []
    for index, lemma in enumerate(raw.get("lemmas") or []):
        paradigms = [
            p
            for p in lemma.get("paradigm_info") or []
            if p.get("standardisation") == "STANDARD"
            and (not p.get("from") or p["from"] <= today)
            and (not p.get("to") or p["to"] >= today)
        ]
        tables = []
        for pos in ("NOUN", "ADJ", "VERB"):
            selected = [p for p in paradigms if pos in p.get("tags", [])]
            if selected:
                tables.extend(_build_tables(pos, selected))
        if tables:
            groups.append({"lemma_index": index, "tables": tables})
    return {"inflection_tables": groups}


def _build_tables(pos, paradigms):
    if pos == "NOUN":
        genders = [gender for gender in K_GENDERS if any(gender in p["tags"] for p in paradigms)]
        rows = []
        for gender in genders or [None]:
            selected = [p for p in paradigms if gender is None or gender in p["tags"]]
            cells = [
                _collect_alternatives(
                    selected, slot, prefix=K_GENDERS[gender][1] if gender and i == 0 else ""
                )
                for i, slot in enumerate(K_NOUN_SLOTS)
            ]
            if len(genders) > 1:
                cells.insert(0, [_build_literal(K_GENDERS[gender][0])])
            rows.append(cells)
        active = [i for i in range(4) if any(row[i + (len(genders) > 1)] for row in rows)]
        headers = []
        if len(genders) > 1:
            headers.append(_build_cell([_build_literal("kjønn")], rowspan=2))
        for number, slots in [("entall", [0, 1]), ("flertall", [2, 3])]:
            if any(i in active for i in slots):
                headers.append(_build_cell([_build_literal(number)], colspan=2))
        subheaders = [
            _build_cell([_build_literal("ubestemt form" if i % 2 == 0 else "bestemt form")])
            for i in active
        ]
        columns = ([0] if len(genders) > 1 else []) + [i + (len(genders) > 1) for i in active]
        return [
            _build_table("noun", [headers, subheaders], [[row[i] for i in columns] for row in rows])
        ]
    if pos == "ADJ":
        result = []
        rows = [[_collect_alternatives([p], slot) for slot in K_ADJECTIVE_SLOTS] for p in paradigms]
        table = _build_inflected_table("adjective", rows, participle=False)
        if table:
            result.append(table)
        rows = [
            [
                _collect_alternatives([p], slot)
                for slot in [("Cmp",), ("Sup", "Ind"), ("Sup", "Def")]
            ]
            for p in paradigms
        ]
        if any(any(row) for row in rows):
            result.append(
                _build_table(
                    "comparison",
                    [
                        [_build_cell([_build_literal("gradbøying")], colspan=3)],
                        [
                            _build_cell([_build_literal(text)])
                            for text in [
                                "komparativ",
                                "superlativubestemt form",
                                "superlativbestemt form",
                            ]
                        ],
                    ],
                    rows,
                )
            )
        return result
    rows = []
    participles = []
    for p in paradigms:
        rows.append(
            [
                _collect_alternatives(
                    [p],
                    slot,
                    prefix="å\u00a0" if i == 0 else "har\u00a0" if i == 3 else "",
                    suffix="!" if i == 4 else "",
                )
                for i, slot in enumerate(K_VERB_SLOTS)
            ]
        )
        participles.append(
            [
                _collect_alternatives(
                    [p],
                    slot,
                    prefix="den/det\u00a0" if i == 2 else "",
                    suffix=" + substantiv" if i < 4 else "",
                )
                for i, slot in enumerate(K_PARTICIPLE_SLOTS)
            ]
        )
    rows = _merge_imperatives(rows, participles)
    result = [
        _build_table(
            "verb",
            [
                [
                    _build_cell([_build_literal(text)])
                    for text in [
                        "infinitiv",
                        "presens",
                        "preteritum",
                        "presens perfektum",
                        "imperativ",
                    ]
                ]
            ],
            rows,
            deduplicate=False,
        )
    ]
    table = _build_inflected_table("participle", participles, participle=True)
    if table:
        result.append(table)
    return result


def _build_inflected_table(kind, rows, *, participle):
    active = [i for i in range(len(rows[0])) if any(row[i] for row in rows)]
    if not active:
        return None
    labels = [
        "hankjønn\u00a0/hunkjønn",
        "intetkjønn",
        "bestemt form",
        "flertall",
        "presens partisipp",
    ]
    first = [i for i in active if i < (4 if participle else 3)]
    headers = []
    if first:
        headers.append(
            _build_cell(
                [_build_literal("perfektum partisipp" if participle else "entall")],
                colspan=len(first),
            )
        )
    last = 4 if participle else 3
    if last in active:
        headers.append(_build_cell([_build_literal(labels[last])], rowspan=2))
    subheaders = [_build_cell([_build_literal(labels[i])]) for i in first]
    return _build_table(kind, [headers, subheaders], [[row[i] for i in active] for row in rows])


def _collect_alternatives(paradigms, tags, *, prefix="", suffix=""):
    alternatives = []
    for paradigm in paradigms:
        for row in paradigm.get("inflection") or []:
            if not row.get("word_form") or set(row.get("tags") or []) != set(tags):
                continue
            inline = project_display(row, "word_form") or plain_inline(row["word_form"])
            segments = []
            if prefix:
                segments.append({"type": "Text", "text": prefix, "origin": "render_rule"})
            segments.extend(inline["segments"])
            if suffix:
                segments.append({"type": "Text", "text": suffix, "origin": "render_rule"})
            value = {
                "text": prefix + inline["text"] + suffix,
                "segments": segments,
                "references": [],
            }
            if value not in alternatives:
                alternatives.append(value)
    return sorted(alternatives, key=lambda value: value["text"])


def _build_literal(text):
    return {
        "text": text,
        "segments": [{"type": "Text", "text": text, "origin": "render_rule"}],
        "references": [],
    }


def _build_cell(alternatives, *, rowspan=1, colspan=1):
    return {"rowspan": rowspan, "colspan": colspan, "alternatives": alternatives}


def _build_table(kind, headers, rows, *, deduplicate=True):
    unique = []
    for row in rows:
        if not deduplicate or row not in unique:
            unique.append(row)
    unique.sort(key=lambda row: tuple("".join(a["text"] for a in cell) for cell in row))
    body = [{"kind": "body", "cells": []} for row in unique]
    for column in range(len(unique[0]) if unique else 0):
        position = 0
        while position < len(unique):
            end = position + 1
            while end < len(unique) and unique[end][column] == unique[position][column]:
                end += 1
            body[position]["cells"].append(
                _build_cell(unique[position][column], rowspan=end - position)
            )
            position = end
    return {"kind": kind, "rows": [{"kind": "header", "cells": cells} for cells in headers] + body}


def _merge_imperatives(rows, participles):
    merged = []
    keys = []
    for row, participle in zip(rows, participles, strict=True):
        key = [row[:4], participle]
        match = merged[keys.index(key)] if key in keys else None
        if match is None:
            merged.append(row)
            keys.append(key)
        else:
            match[4] = sorted(
                [*match[4], *[alt for alt in row[4] if alt not in match[4]]],
                key=lambda alt: alt["text"],
            )
    return merged
