"""Persistent independent corrections keyed by complete qualifier identity."""

import json

from norsk_lexicon.formats.json import check_schema
from norsk_lexicon.formats.panel import json_object


def build_review_key(row):
    return row["phrase"], tuple(row["concept_ids"]), row["frame"]


def load_reviews(path, labels):
    inventory = {build_review_key(row) for row in labels}
    reviews = {}
    for review in json.loads(path.read_text()):
        validate_review(review)
        key = build_review_key(review)
        if key not in inventory:
            raise ValueError(f"review key is not in inventory: {key}")
        if key in reviews:
            raise ValueError(f"duplicate review key: {key}")
        reviews[key] = review
    return reviews


def apply_review(row, evidence, reviews):
    review = reviews.get(build_review_key(row))
    if review is None:
        return
    row["english"] = evidence["approved"] = review["english"]
    row.pop("pending_reason", None)
    evidence["pending_reason"] = None
    for target in (row, evidence):
        target["provenance"].update(decision="reviewed", review=review)


def validate_review(review):
    properties = {
        key: {"type": "string", "minLength": 1}
        for key in ("phrase", "frame", "english", "reviewer", "reason")
    }
    properties["concept_ids"] = {"type": "array", "items": {"type": "string"}}
    check_schema(review, json_object(properties))
    english = review["english"]
    if english != english.strip() or not english.endswith(":") or not english[0].islower():
        raise ValueError("review English must have lowercase initial and final colon")
