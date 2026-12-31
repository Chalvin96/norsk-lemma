"""Per-role CLI overrides of the committed role configuration."""

from pathlib import Path

from norsk_lexicon.clients.llm.registry import validate_harness_settings
from norsk_lexicon.domain.panel.roles import K_ROLE_NAMES, load_roles

K_ROLE_FIELDS = (
    "harness",
    "model",
    "reasoning",
    "timeout",
    "retries",
    "reasons",
    "rate_limit_retries",
    "max_concurrency",
)


def add_panel_arguments(parser):
    parser.add_argument("--roles", type=Path, default=None)
    for role in K_ROLE_NAMES:
        for field in K_ROLE_FIELDS:
            if field == "reasons" and role not in {"judge", "label_judge"}:
                continue
            value_type = (
                float
                if field == "timeout"
                else int
                if field in {"retries", "rate_limit_retries", "max_concurrency"}
                else str
            )
            parser.add_argument("--" + (role + "_" + field).replace("_", "-"), type=value_type)


def build_panel_options(args):
    overrides = {
        role: {
            field: value
            for field in K_ROLE_FIELDS
            if (value := getattr(args, role + "_" + field, None)) is not None
        }
        for role in K_ROLE_NAMES
    }
    panel = load_roles(args.roles, overrides=overrides)
    for role in K_ROLE_NAMES:
        validate_harness_settings(getattr(panel, role))
    return panel
