"""Independent raw display oracle; standard library imports only."""


class OracleError(ValueError):
    pass


def coalesce(tokens):
    result = []
    for token in tokens:
        if token[0] == "text" and not token[1]:
            continue
        if result and token[0] == result[-1][0] == "text":
            result[-1] = ("text", result[-1][1] + token[1])
        else:
            result.append(token)
    return result


def raw_tokens(value, concepts, published=None):
    if isinstance(value, str):
        return [("text", value)] if value else []
    if not isinstance(value, dict):
        raise OracleError("raw inline must be an object or string")
    content = value.get("content")
    if content in (None, "", []):
        content = value.get("text") or ""
    if not isinstance(content, str):
        raise OracleError("unreviewed raw content shape")
    items = iter(value.get("items") or [])
    result = []
    start = 0
    for index, char in enumerate(content):
        if char != "$":
            continue
        result.append(("text", content[start:index]))
        try:
            item = next(items)
        except StopIteration as exc:
            raise OracleError("missing raw placeholder item") from exc
        result.extend(raw_item_tokens(item, concepts, published))
        start = index + 1
    result.append(("text", content[start:]))
    if next(items, None) is not None:
        raise OracleError("unused raw placeholder item")
    return coalesce(result)


def reference_suffix(reference):
    lemmas = reference.get("lemmas") or []
    hgno = lemmas[0].get("hgno") if lemmas and isinstance(lemmas[0], dict) else None
    roman = {
        1: "I",
        2: "II",
        3: "III",
        4: "IV",
        5: "V",
        6: "VI",
        7: "VII",
        8: "VIII",
        9: "IX",
        10: "X",
        11: "XI",
        12: "XII",
    }
    suffix = []
    if hgno is not None and hgno > 0:
        if hgno not in roman:
            raise OracleError(f"unreviewed homograph suffix {hgno}")
        suffix.append(roman[hgno])
    order = reference.get("definition_order")
    if order is not None and order > 0:
        suffix.append(str(order))
    return " (" + ", ".join(suffix) + ")" if suffix else ""


def raw_reference_tokens(reference, concepts, published=None):
    if type(reference.get("article_id")) is not int:
        raise OracleError("missing raw reference target")
    lemmas = reference.get("lemmas") or []
    word = reference.get("word_form")
    if word:
        anchor = [("text", word)]
    elif lemmas:
        first = lemmas[0]
        anchor = (
            raw_tokens(first.get("annotated_lemma") or first.get("lemma", ""), concepts)
            if isinstance(first, dict)
            else raw_tokens(first, concepts)
        )
    else:
        raise OracleError("missing raw reference anchor")
    if published is not None and reference["article_id"] not in published:
        return anchor
    target = (
        reference["article_id"],
        reference.get("definition_id", reference.get("target_definition_id")),
    )
    return [("link_start", *target), *anchor, ("text", reference_suffix(reference)), ("link_end",)]


def raw_item_tokens(item, concepts, published=None):
    kind = item.get("type_")
    if kind == "article_ref":
        return raw_reference_tokens(item, concepts, published)
    if kind == "fraction":
        numerator, denominator = item["numerator"], item["denominator"]
        if not int(denominator):
            raise OracleError("zero raw denominator")
        return [("fraction", numerator, denominator, f"{numerator}/{denominator}")]
    wrappers = {
        "usage": "UsageNote",
        "quote_inset": "EmbeddedQuote",
        "superscript": "Superscript",
        "subscript": "Subscript",
    }
    if kind in wrappers:
        tag = wrappers[kind]
        return [("open", tag), *raw_tokens(item, concepts, published), ("close", tag)]
    if kind in {"entity", "grammar", "domain", "temporal", "rhetoric", "relation", "language"}:
        try:
            text = concepts[item["id"]]["expansion"]
        except KeyError as exc:
            raise OracleError(f"unknown raw concept {item.get('id')}") from exc
        return [("text", text)]
    raise OracleError(f"unknown raw item {kind}")


def inline_tokens(inline):
    def segments(rows):
        result = []
        for row in rows:
            kind = row["type"]
            if kind == "Reference":
                ref = inline["references"][row["reference_index"]]
                result.extend(
                    [
                        ("link_start", ref["article_id"], ref.get("definition_id")),
                        *inline_tokens(ref["anchor"]),
                        ("text", reference_suffix(ref)),
                        ("link_end",),
                    ]
                )
            elif kind == "Fraction":
                result.append(("fraction", row["numerator"], row["denominator"], row["text"]))
            elif kind in {"Text", "LanguageTag"}:
                result.append(("text", row["text"]))
            elif kind == "Qualifier":
                result.extend(segments(row["segments"]))
            elif kind in {"UsageNote", "EmbeddedQuote", "Superscript", "Subscript"}:
                result.extend([("open", kind), *segments(row["segments"]), ("close", kind)])
            else:
                raise OracleError(f"unknown exported segment {kind}")
        return result

    return coalesce(segments(inline["segments"]))


def compare_tokens(expected, actual, coordinate):
    if expected != actual:
        index = next(
            (i for i, pair in enumerate(zip(expected, actual, strict=False)) if pair[0] != pair[1]),
            min(len(expected), len(actual)),
        )
        raise OracleError(
            f"{coordinate}: token {index}: {expected[index : index + 1]!r} != {actual[index : index + 1]!r}"
        )


def verify_article(raw, exported, concepts, *, published=None):
    """Compare complete ordered source content with a public Article, including snapshots."""

    def equal(expected, actual, coordinate):
        if expected != actual:
            raise OracleError(f"{coordinate}: definition/source property mismatch")

    def inline(source, output, coordinate):
        compare_tokens(raw_tokens(source, concepts, published), inline_tokens(output), coordinate)

        def references(value):
            if not isinstance(value, dict):
                return
            for item in value.get("items") or []:
                if item.get("type_") == "article_ref":
                    yield item
                else:
                    yield from references(item)

        source_refs = [
            ref for ref in references(source) if published is None or ref["article_id"] in published
        ]
        equal(len(source_refs), len(output["references"]), coordinate + "/references")
        for raw_ref, ref in zip(source_refs, output["references"], strict=True):
            expected = {
                key: raw_ref[key]
                for key in ("article_id", "definition_id", "definition_order", "word_form")
                if key in raw_ref
            }
            if "definition_id" not in raw_ref and "target_definition_id" in raw_ref:
                expected["definition_id"] = raw_ref["target_definition_id"]
            equal(
                expected,
                {
                    key: ref[key]
                    for key in expected.keys()
                    | {"article_id", "definition_id", "definition_order", "word_form"}
                    if key in ref
                },
                coordinate + "/reference/metadata",
            )
            raw_lemmas = [
                {"lemma": value} if isinstance(value, str) else value
                for value in raw_ref.get("lemmas") or []
            ]
            equal(
                [
                    {key: value[key] for key in ("lemma", "id", "hgno", "type_") if key in value}
                    for value in raw_lemmas
                ],
                [
                    {key: value[key] for key in ("lemma", "id", "hgno", "type_") if key in value}
                    for value in ref["lemmas"]
                ],
                coordinate + "/reference/lemmas",
            )
        offset = 0

        def lexical(segments):
            nonlocal offset
            pieces = []
            for segment in segments:
                if segment["type"] == "Reference":
                    reference = output["references"][segment["reference_index"]]
                    text = reference["anchor"]["text"]
                    equal(offset, reference.get("start"), coordinate + "/reference/start")
                    equal(offset + len(text), reference.get("end"), coordinate + "/reference/end")
                elif "segments" in segment:
                    pieces.append(lexical(segment["segments"]))
                    continue
                else:
                    text = segment["text"]
                offset += len(text)
                pieces.append(text)
            return "".join(pieces)

        equal(lexical(output["segments"]), output["text"], coordinate + "/text")

    def article(source, output, coordinate):
        equal(source["article_id"], output["id"]["value"], coordinate + "/id")
        equal(len(source.get("lemmas") or []), len(output["lemmas"]), coordinate + "/lemmas")
        for index, (lemma, projected) in enumerate(
            zip(source.get("lemmas") or [], output["lemmas"], strict=True)
        ):
            here = f"{coordinate}/lemmas/{index}"
            for source_key, target_key in [
                ("lemma", "lemma"),
                ("id", "source_lemma_id"),
                ("hgno", "hgno"),
            ]:
                equal(lemma.get(source_key), projected[target_key], here + "/" + target_key)
            equal(
                lemma.get("pronunciation") or [],
                projected["pronunciation"],
                here + "/pronunciation",
            )
            paradigms = lemma.get("paradigm_info") or []
            equal(len(paradigms), len(projected["paradigms"]), here + "/paradigms")
            for pi, (paradigm, projected_paradigm) in enumerate(
                zip(paradigms, projected["paradigms"], strict=True)
            ):
                equal(
                    f"lemmas/{index}/paradigm_info/{pi}", projected_paradigm["path"], here + "/path"
                )
                for key in [
                    "paradigm_id",
                    "tags",
                    "standardisation",
                    "from",
                    "to",
                    "inflection_group",
                ]:
                    equal(paradigm.get(key), projected_paradigm.get(key), here + "/" + key)
                rows = paradigm.get("inflection") or []
                equal(len(rows), len(projected_paradigm["rows"]), here + "/rows")
                for ri, (row, projected_row) in enumerate(
                    zip(rows, projected_paradigm["rows"], strict=True)
                ):
                    equal(
                        f"lemmas/{index}/paradigm_info/{pi}/inflection/{ri}",
                        projected_row["path"],
                        here + "/row/path",
                    )
                    equal(False, "pronunciation" in projected_row, here + "/row/pronunciation")
                    for key in ["word_form", "tags"]:
                        equal(row.get(key), projected_row.get(key), here + "/row/" + key)
        etymology = source.get("body", {}).get("etymology") or []
        equal(len(etymology), len(output["etymology"]), coordinate + "/etymology")
        for index, (entry, projected) in enumerate(
            zip(etymology, output["etymology"], strict=True)
        ):
            equal(entry["type_"], projected["kind"], coordinate + "/etymology/kind")
            inline(entry, projected["content"], f"{coordinate}/etymology/{index}")

        def meanings(sources, outputs, prefix="", start=0):
            equal(len(sources), len(outputs), coordinate + "/definitions")
            for position, (meaning, projected) in enumerate(
                zip(sources, outputs, strict=True), start=start
            ):
                path = f"{prefix}/{position}" if prefix else str(position)
                equal(path, projected["path"], coordinate + "/path")
                equal(meaning.get("id"), projected["source_id"], coordinate + "/source_id")
                equal(
                    "sub_definition" in meaning,
                    "sub_definition" in projected,
                    coordinate + "/sub_definition/presence",
                )
                equal(
                    meaning.get("sub_definition"),
                    projected.get("sub_definition"),
                    coordinate + "/sub_definition",
                )
                elements = meaning.get("elements") or []
                equal(len(elements), len(projected["elements"]), coordinate + "/elements")
                for index, (element, node) in enumerate(
                    zip(elements, projected["elements"], strict=True)
                ):
                    here = f"{coordinate}/{path}/{index}"
                    kind = element["type_"]
                    equal(
                        {
                            "definition": "Meaning",
                            "explanation": "Explanation",
                            "example": "Example",
                            "compound_list": "CompoundList",
                            "sub_article": "FixedExpression",
                        }[kind],
                        node["type"],
                        here + "/type",
                    )
                    equal(f"{path}/{index}", node["path"], here + "/path")
                    if kind == "definition":
                        meanings([element], [node], path, start=index)
                    elif kind == "explanation":
                        inline(element, node["content"], here)
                    elif kind == "example":
                        inline(element.get("quote") or {}, node["quote"], here + "/quote")
                        clarification = element.get("explanation")
                        if isinstance(clarification, (dict, str)):
                            if "clarification" in node:
                                inline(
                                    clarification, node["clarification"], here + "/clarification"
                                )
                            else:
                                tokens = raw_tokens(clarification, concepts, published)
                                if any(token[0] != "text" or token[1].strip() for token in tokens):
                                    raise OracleError(f"{here}: missing clarification")
                    elif kind == "compound_list":
                        inline(element.get("intro") or {}, node["intro"], here + "/intro")
                        equal(element.get("list_type"), node.get("list_type"), here + "/list_type")
                        targets = element.get("elements") or []
                        equal(len(targets), len(node["references"]), here + "/references")
                        for target, reference in zip(targets, node["references"], strict=True):
                            if published is not None and target["article_id"] not in published:
                                compare_tokens(
                                    coalesce(raw_reference_tokens(target, concepts, published)),
                                    inline_tokens(reference),
                                    here,
                                )
                                continue
                            output_inline = {
                                "text": reference["anchor"]["text"],
                                "segments": [{"type": "Reference", "reference_index": 0}],
                                "references": [reference],
                            }
                            compare_tokens(
                                coalesce(raw_reference_tokens(target, concepts)),
                                inline_tokens(output_inline),
                                here,
                            )
                    elif kind == "sub_article":
                        equal(element["article_id"], node["article_id"], here + "/target")
                        equal(element.get("lemmas") or [], node["lemmas"], here + "/lemmas")
                        inline(element.get("intro") or {}, node["intro"], here + "/intro")
                        local = dict(element.get("article") or {})
                        if local.get("body", {}).get("type_") == "article":
                            body = dict(local["body"])
                            for key in ("lemmas", "word_class"):
                                if key in body:
                                    local[key] = body.pop(key)
                            body.pop("type_", None)
                            local["body"] = body
                        local.setdefault("article_id", element["article_id"])
                        if not local.get("lemmas"):
                            local["lemmas"] = [
                                {"lemma": word} for word in element.get("lemmas") or []
                            ]
                        article(local, node["display_article"], here + "/display_article")

        meanings(source.get("body", {}).get("definitions") or [], output["definitions"])

    article(raw, exported, str(raw["article_id"]))
