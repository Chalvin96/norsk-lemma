"""Supported CLI transports and their accepted reasoning levels."""

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from norsk_lexicon.clients.llm.base import Harness
from norsk_lexicon.clients.llm.claude.transport import K_REASONING as K_CLAUDE_REASONING
from norsk_lexicon.clients.llm.claude.transport import ClaudeTranslator
from norsk_lexicon.clients.llm.opencode.transport import K_REASONING as K_OPENCODE_REASONING
from norsk_lexicon.clients.llm.opencode.transport import OpenCodeTranslator
from norsk_lexicon.clients.llm.pi.transport import K_REASONING as K_PI_REASONING
from norsk_lexicon.clients.llm.pi.transport import PiTranslator

if TYPE_CHECKING:
    from norsk_lexicon.domain.panel.roles import RoleSettings

K_HARNESSES: dict[
    str, tuple[Mapping[str, frozenset[str] | set[str]], Callable[["RoleSettings"], Harness]]
] = {
    "pi": (K_PI_REASONING, PiTranslator),
    "opencode": (K_OPENCODE_REASONING, OpenCodeTranslator),
    "claude": (K_CLAUDE_REASONING, ClaudeTranslator),
}


def validate_harness_settings(settings: "RoleSettings") -> None:
    if settings.harness not in K_HARNESSES:
        raise ValueError(f"unknown harness: {settings.harness}")
    reasoning, _ = K_HARNESSES[settings.harness]
    prefix = settings.model.split("/", 1)[0]
    if prefix not in reasoning:
        raise ValueError(f"unsupported model prefix {prefix} for harness {settings.harness}")
    levels = reasoning[prefix]
    if settings.reasoning not in levels:
        raise ValueError(
            f"unsupported reasoning {settings.reasoning} for {settings.harness}/{settings.model}; accepted: {', '.join(sorted(levels))}"
        )


def build_translator(settings: "RoleSettings") -> Harness:
    validate_harness_settings(settings)
    return K_HARNESSES[settings.harness][1](settings)
