"""Check Norwegian source fidelity independently of English metadata."""

from functools import cache

from norsk_lexicon.resources import load_resource_json


@cache
def _load_concepts() -> dict:
    return load_resource_json("policy/ordbokene_concepts_bm_enriched.json")


def verify_norwegian(raw: dict, exported: dict, *, published=None) -> None:
    from norsk_lexicon.application.operations.schema7_raw_oracle import verify_article

    verify_article(raw, exported, _load_concepts(), published=published)
