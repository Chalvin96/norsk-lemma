"""Validated harness, model and reasoning for every panel role."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from importlib.resources.abc import Traversable
from pathlib import Path
from types import MappingProxyType

from norsk_lexicon.resources import read_resource_text, resource

K_CLI_TIMEOUT = 600
K_RATE_LIMIT_RETRIES = 5
K_ROLE_NAMES = ("translator_a", "translator_b", "judge", "label_judge")

K_ROLES_PATH = resource("roles.json")

K_MODEL_FAMILIES = MappingProxyType(
    {
        "anthropic/claude-haiku-5-5": "anthropic",
        "anthropic/claude-sonnet-5-5": "anthropic",
        "anthropic/claude-opus-5-5": "anthropic",
        "anthropic/claude-sonnet-5-6": "anthropic",
        "anthropic/claude-opus-5-6": "anthropic",
        "opencode-go/claude-haiku-5-5": "anthropic",
        "openai-codex/gpt-5.6-luna": "openai",
        "openai-codex/gpt-5.6-sol": "openai",
        "openai-codex/gpt-5.6-terra": "openai",
        "openai-codex/gpt-6-astra": "openai",
        "openai-codex/gpt-6-luna": "openai",
        "openai-codex/gpt-6-sol": "openai",
        "openai-codex/gpt-6.1-sol": "openai",
        "openai-codex/gpt-6.1-terra": "openai",
        "openai-codex/gpt-6.2-sol": "openai",
        "cliproxy/gpt-6.1-sol": "openai",
        "cliproxy/gpt-6.2-sol": "openai",
        "openai/gpt-6.1-sol": "openai",
        "openai/gpt-6.1-terra": "openai",
        "openai/gpt-6.2-sol": "openai",
        "opencode-go/gpt-5.6-luna": "openai",
        "opencode-go/gpt-6-luna": "openai",
        "opencode-go/muse-spark-1.3-contributor": "meta",
        "openrouter/meta/muse-spark-1.3-contributor": "meta",
        "openrouter/meta/muse-spark-1.3": "meta",
        "zai/glm-4.7": "zai",
        "zai/glm-5-turbo": "zai",
        "zai/glm-5.2": "zai",
        "zai/glm-5.2-highspeed": "zai",
        "zai/glm-5.3": "zai",
        "zai/glm-5.3-flash": "zai",
        "zai/glm-5.3-highspeed": "zai",
        "mistral/zai-glm-5-3": "zai",
        "opencode-go/glm-5.3": "zai",
        "opencode-go/glm-5.3-fast": "zai",
        "opencode-go/glm-5.3-flash": "zai",
        "opencode-go/glm-5.4": "zai",
        "opencode-go/deepseek-v4-pro": "deepseek",
        "opencode-go/deepseek-v4.1-flash": "deepseek",
        "opencode-go/deepseek-v4.1-flash-fast": "deepseek",
        "opencode-go/gemini-4-argon": "google",
        "opencode-go/kimi-k3": "moonshot",
        "opencode-go/kimi-k3.1-pro": "moonshot",
        "opencode-go/kimi-k3.1-pro-fast": "moonshot",
        "opencode-go/kimi-k3.2-flash": "moonshot",
        "opencode-go/minimax-m3": "minimax",
        "opencode-go/minimax-m3.1-flash": "minimax",
        "opencode-go/minimax-m4": "minimax",
        "opencode-go/qwen3.7-plus": "qwen",
        "opencode-go/qwen3.8-flash": "qwen",
        "opencode-go/qwen3.8-max": "qwen",
        "opencode-go/qwen4-max": "qwen",
        "mistral/mistral-medium-3.5": "mistral",
    }
)


def model_family(model: str) -> str:
    family = K_MODEL_FAMILIES.get(model)
    if family is None:
        raise ValueError(f"unknown model family for {model!r}")
    return family


def validate_panel_families(
    translator_a: RoleSettings,
    translator_b: RoleSettings,
    judge: RoleSettings,
    label_judge: RoleSettings | None = None,
) -> None:
    family_a = model_family(translator_a.model)
    family_b = model_family(translator_b.model)
    family_judge = model_family(judge.model)
    if len({family_a, family_b, family_judge}) < 3:
        raise ValueError(
            "panel roles must belong to three distinct model families: "
            f"translator_a={translator_a.model} ({family_a}), "
            f"translator_b={translator_b.model} ({family_b}), "
            f"judge={judge.model} ({family_judge})"
        )
    if label_judge is not None:
        family_label_judge = model_family(label_judge.model)
        if len({family_a, family_b, family_label_judge}) < 3:
            raise ValueError(
                "panel roles must belong to three distinct model families: "
                f"translator_a={translator_a.model} ({family_a}), "
                f"translator_b={translator_b.model} ({family_b}), "
                f"label_judge={label_judge.model} ({family_label_judge})"
            )


@dataclass(frozen=True)
class RoleSettings:
    harness: str
    model: str
    reasoning: str
    timeout: float = K_CLI_TIMEOUT
    retries: int = 2
    reasons: str = "all"
    rate_limit_retries: int = K_RATE_LIMIT_RETRIES
    max_concurrency: int | None = None

    def __post_init__(self):
        if self.reasons not in ("all", "rejects-only"):
            raise ValueError("reasons must be all or rejects-only")
        for field in ("harness", "model", "reasoning"):
            if not isinstance(getattr(self, field), str):
                raise ValueError(f"{field} must be a string")
        if not self.model.partition("/")[1] or not self.model.partition("/")[2]:
            raise ValueError("model must be provider-qualified")
        if (
            type(self.timeout) not in (int, float)
            or not math.isfinite(self.timeout)
            or self.timeout <= 0
        ):
            raise ValueError("timeout must be finite and positive")
        if type(self.retries) is not int or not 0 <= self.retries <= 5:
            raise ValueError("retries must be an integer between zero and five")

        if type(self.rate_limit_retries) is not int or not 0 <= self.rate_limit_retries <= 5:
            raise ValueError("rate_limit_retries must be an integer between zero and five")
        if self.max_concurrency is not None and (
            type(self.max_concurrency) is not int or self.max_concurrency < 1
        ):
            raise ValueError("max_concurrency must be a positive integer or null")


@dataclass(frozen=True)
class PanelOptions:
    translator_a: RoleSettings
    translator_b: RoleSettings
    judge: RoleSettings
    label_judge: RoleSettings

    def __post_init__(self):
        validate_panel_families(self.translator_a, self.translator_b, self.judge, self.label_judge)


def load_roles(path=None, *, overrides=None):
    try:
        if path is None:
            raw = read_resource_text("roles.json")
        elif isinstance(path, Traversable):
            raw = path.read_text(encoding="utf-8")
        else:
            raw = Path(path).read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, ValueError):
        raise ValueError("cannot read roles config") from None
    if not isinstance(data, dict) or set(data) - set(K_ROLE_NAMES):
        raise ValueError("roles config must contain only panel roles")
    roles = {}
    for role in K_ROLE_NAMES:
        row = data.get(role, {})
        if not isinstance(row, dict):
            raise ValueError(f"{role} must be an object")
        row = {**row, **(overrides or {}).get(role, {})}
        if role == "label_judge":
            row = {**vars(roles["judge"]), **row}
        try:
            roles[role] = RoleSettings(**row)
        except (TypeError, ValueError) as exc:
            if isinstance(exc, TypeError):
                raise ValueError(
                    f"{role} requires harness, model and reasoning; unknown settings are rejected"
                ) from None
            raise ValueError(f"{role}: {exc}") from None
    return PanelOptions(**roles)


def build_role_identity(settings):
    return {key: getattr(settings, key) for key in ("harness", "model", "reasoning", "reasons")}
