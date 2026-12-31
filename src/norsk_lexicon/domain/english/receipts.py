"""Frozen call provenance stored with English decisions."""

from dataclasses import dataclass

from norsk_lexicon.formats.panel import K_SCHEMA_VERSION


@dataclass(frozen=True)
class Receipt:
    model: str
    settings: tuple[tuple[str, str], ...]
    batch_membership: tuple[int, ...]
    request_hash: str
    response_hash: str
    usage: str
    prompt_version: str
    schema_version: str = K_SCHEMA_VERSION

    def __post_init__(self):
        strings = (
            self.model,
            self.request_hash,
            self.response_hash,
            self.usage,
            self.prompt_version,
            self.schema_version,
        )
        if not all(isinstance(v, str) for v in strings):
            raise ValueError("receipt metadata must be strings")
        if any(type(v) is not int for v in self.batch_membership):
            raise ValueError("receipt batch membership must contain integers")
        if any(len(p) != 2 or not all(isinstance(v, str) for v in p) for p in self.settings):
            raise ValueError("receipt settings must contain string pairs")


def parse_receipt(value):
    return Receipt(
        **{
            **value,
            "settings": tuple(tuple(p) for p in value["settings"]),
            "batch_membership": tuple(value["batch_membership"]),
        }
    )
