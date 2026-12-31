"""Packaged runtime schemas, policy tables, and default panel roles."""

from __future__ import annotations

import json
from importlib.resources import files
from importlib.resources.abc import Traversable
from typing import Any

K_RESOURCES: Traversable = files(__name__)


def resource(relative: str) -> Traversable:
    """Return a Traversable handle for a packaged resource path."""
    return K_RESOURCES.joinpath(*relative.split("/"))


def read_resource_bytes(relative: str) -> bytes:
    """Read a packaged resource as raw bytes."""
    return resource(relative).read_bytes()


def read_resource_text(relative: str) -> str:
    """Read a packaged resource as UTF-8 text."""
    return resource(relative).read_text(encoding="utf-8")


def load_resource_json(relative: str) -> Any:
    """Parse a packaged JSON resource."""
    return json.loads(read_resource_bytes(relative))
