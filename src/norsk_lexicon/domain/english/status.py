"""Export translation status, kept import-free so any module can use it."""

from __future__ import annotations

K_STALE_REASON = "stale: dependencies or packet"


def translation_status(value) -> str:
    """Export status: pending without text, stale for kept text that no longer matches."""
    if value.text is None:
        return "pending"
    if value.reason == K_STALE_REASON:
        return "stale"
    return value.provenance
