"""Select semantic fields from ordered v7 elements and frozen legacy fixtures."""

import gzip
import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from norsk_lexicon.domain.english.occurrences import (
    collect_article_occurrences,
    collect_editorial_occurrences,
)
from norsk_lexicon.domain.english.status import translation_status
from norsk_lexicon.domain.english.view import build_article_view, build_fingerprint, is_current
from norsk_lexicon.domain.panel.packets import build_packet


def get_meanings(value):
    return (
        [node for node in value["elements"] if node["type"] == "Meaning"]
        if "elements" in value
        else value["definitions"]
    )


def get_explanations(value):
    return (
        [node["content"] for node in value["elements"] if node["type"] == "Explanation"]
        if "elements" in value
        else value["explanations"]
    )


def get_examples(value):
    return (
        [node["quote"] for node in value["elements"] if node["type"] == "Example"]
        if "elements" in value
        else value["examples"]
    )


def article_baseline(raw, store, lookup):
    editorial = "editorial_id" in raw
    occurrences = (
        collect_editorial_occurrences(raw) if editorial else collect_article_occurrences(raw)
    )
    packet = None if editorial else build_packet(raw, lookup, occurrences=occurrences)
    slots = {slot.id: slot for slot in (*packet.slots, *packet.headwords)} if packet else {}
    view = build_article_view(raw, store, lookup, occurrences=occurrences)
    current = store.get_article_cells(*occurrences.identity[:2])
    rows = []
    for key, value in view.values.items():
        slot = slots.get(key.id)
        stored = current.get(key)
        rows.append(
            {
                "identity": key.id,
                "effective": asdict(value),
                "status": translation_status(value),
                "stored": asdict(stored) if stored else None,
                "current": is_current(stored, slot) if stored and slot else None,
                "slot": asdict(slot) if slot else None,
                "packet_hash": slot.hash if slot else None,
                "fingerprint": build_fingerprint(slot) if slot else None,
            }
        )
    return {
        "article_id": occurrences.identity[1],
        "revision": occurrences.identity[2],
        "packet": packet.json if packet else None,
        "headword_packet": packet.headword_json if packet else None,
        "rows": rows,
    }


def write_baseline(records, output: Path):
    counts = Counter()
    digest = hashlib.sha256()
    with output.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as handle:
        for record in records:
            data = (
                json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
            ).encode()
            handle.write(data)
            digest.update(data)
            counts.update(row["status"] for row in record["rows"])
            counts["articles"] += 1
    return {"sha256": digest.hexdigest(), "counts": dict(counts)}


@dataclass
class HtmlNode:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)

    @property
    def text(self):
        return "".join(child if isinstance(child, str) else child.text for child in self.children)

    @property
    def visible_text(self):
        if (
            self.tag in {"script", "style"}
            or "sr-only" in self.attrs.get("class", "").split()
            or "hidden" in self.attrs
        ):
            return ""
        return "".join(
            child if isinstance(child, str) else child.visible_text for child in self.children
        )

    def select(self, *, tag=None, class_name=None):
        for child in self.children:
            if isinstance(child, HtmlNode):
                if (tag is None or child.tag == tag) and (
                    class_name is None or class_name in child.attrs.get("class", "").split()
                ):
                    yield child
                yield from child.select(tag=tag, class_name=class_name)


class CapturedHtml(HTMLParser):
    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.root = HtmlNode("root")
        self.stack = [self.root]
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        node = HtmlNode(tag, dict(attrs))
        self.stack[-1].children.append(node)
        if tag not in {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def html_tables(root):
    """Capture table geometry/text independently of producer morphology rules."""
    tables = []
    for table in root.select(tag="table"):
        rows = []
        for row in table.select(tag="tr"):
            rows.append(
                [
                    {
                        "tag": cell.tag,
                        "rowspan": int(cell.attrs.get("rowspan", 1)),
                        "colspan": int(cell.attrs.get("colspan", 1)),
                        "text": cell.visible_text,
                    }
                    for cell in row.children
                    if isinstance(cell, HtmlNode) and cell.tag in {"th", "td"}
                ]
            )
        tables.append(rows)
    return tables
