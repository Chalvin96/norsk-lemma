import json

import pytest

from norsk_lexicon.cli.arguments import build_parser
from norsk_lexicon.cli.panel_options import build_panel_options
from norsk_lexicon.clients.llm.registry import validate_harness_settings
from norsk_lexicon.domain.panel.roles import RoleSettings, load_roles


def test_roles_given_committed_config_expect_four_validated_roles():
    roles = load_roles()
    assert roles.translator_a == RoleSettings("claude", "anthropic/claude-haiku-5-5", "default")
    assert roles.translator_b == RoleSettings("pi", "zai/glm-5.3-flash", "default")
    assert roles.judge == RoleSettings("pi", "cliproxy/gpt-6.1-sol", "medium")
    assert roles.label_judge == roles.judge
    validate_harness_settings(roles.judge)
    validate_harness_settings(roles.translator_b)


@pytest.mark.parametrize(
    "harness,model,reasoning,message",
    [
        ("unknown", "openai-codex/gpt-6.1-sol", "low", "harness"),
        ("pi", "unknown/model", "low", "prefix"),
        ("pi", "gpt-6.1-sol", "low", "qualified"),
        ("pi", "openai-codex/gpt-6.1-sol", "typo", "reasoning"),
        ("opencode", "opencode-go/muse-spark-1.3-contributor", "high", "reasoning"),
        ("opencode", "zai/glm-5.3-flash", "high", "reasoning"),
        ("pi", "openrouter/meta/muse-spark-1.3-contributor", "low", "reasoning"),
        ("claude", "claude-haiku-5-5", "default", "qualified"),
        ("claude", "openai/gpt-6.1-sol", "default", "prefix"),
        ("claude", "anthropic/claude-haiku-5-5", "typo", "reasoning"),
    ],
)
def test_role_given_invalid_settings_expect_clear_error(harness, model, reasoning, message):
    with pytest.raises(ValueError, match=message):
        validate_harness_settings(RoleSettings(harness, model, reasoning))


def test_roles_given_overrides_expect_label_judge_inherits_effective_judge():
    args = build_parser().parse_args(
        [
            "generate",
            "--article-ids-file",
            "ids.json",
            "--judge-harness",
            "opencode",
            "--judge-model",
            "opencode-go/deepseek-v4-pro",
            "--judge-reasoning",
            "default",
            "--translator-b-reasoning",
            "default",
        ]
    )
    roles = build_panel_options(args)
    assert roles.judge == RoleSettings("opencode", "opencode-go/deepseek-v4-pro", "default")
    assert roles.label_judge == roles.judge


def test_roles_given_missing_reasoning_expect_error(tmp_path):
    path = tmp_path / "roles.json"
    path.write_text(
        json.dumps({"translator_a": {"harness": "pi", "model": "openai-codex/gpt-6.1-sol"}})
    )
    with pytest.raises(ValueError, match="reasoning"):
        load_roles(path)


@pytest.mark.parametrize("field,value", [("harness", []), ("model", None), ("reasoning", {})])
def test_role_given_nonstring_identity_expect_clear_validation(field, value):
    settings = {"harness": "pi", "model": "openai-codex/test", "reasoning": "low"}
    settings[field] = value
    with pytest.raises(ValueError, match=field):
        RoleSettings(**settings)


@pytest.mark.parametrize("reasoning", ["default", "low", "medium", "high", "xhigh", "max"])
def test_role_given_claude_reasoning_expect_accepted(reasoning):
    validate_harness_settings(RoleSettings("claude", "anthropic/claude-haiku-5-5", reasoning))


@pytest.mark.parametrize("reasons", ["typo", [], None])
def test_role_given_invalid_reason_mode_expect_clear_error(reasons):
    with pytest.raises(ValueError, match="reasons"):
        RoleSettings("pi", "openai-codex/test", "medium", reasons=reasons)


def test_roles_given_reason_config_and_cli_override_expect_effective_judge_mode(tmp_path):
    from norsk_lexicon.resources import load_resource_json

    config = load_resource_json("roles.json")
    config["judge"]["reasons"] = "rejects-only"
    path = tmp_path / "roles.json"
    path.write_text(json.dumps(config))
    assert load_roles(path).judge.reasons == "rejects-only"
    assert load_roles(path).label_judge.reasons == "rejects-only"
    args = build_parser().parse_args(
        [
            "generate",
            "--article-ids-file",
            "ids.json",
            "--roles",
            str(path),
            "--judge-reasons",
            "all",
        ]
    )
    assert build_panel_options(args).judge.reasons == "all"
    assert build_panel_options(args).label_judge.reasons == "all"


def test_roles_given_retry_and_concurrency_overrides_expect_label_inheritance():
    args = build_parser().parse_args(
        [
            "generate",
            "--article-ids-file",
            "ids.json",
            "--judge-rate-limit-retries",
            "3",
            "--judge-max-concurrency",
            "2",
        ]
    )
    roles = build_panel_options(args)
    assert roles.judge.rate_limit_retries == 3
    assert roles.judge.max_concurrency == 2
    assert roles.label_judge == roles.judge


def test_role_given_pi_mistral_glm_expect_valid():
    validate_harness_settings(RoleSettings("pi", "mistral/zai-glm-5-3", "default"))


def test_role_given_pi_mistral_with_effort_expect_reasoning_error():
    with pytest.raises(ValueError, match="reasoning"):
        validate_harness_settings(RoleSettings("pi", "mistral/zai-glm-5-3", "high"))


@pytest.mark.parametrize(
    "role,model,message",
    [
        ("translator_b", "anthropic/claude-sonnet-5-5", "three distinct model families"),
        ("judge", "zai/glm-5.3", "three distinct model families"),
        ("label_judge", "zai/glm-5.3", "three distinct model families"),
        ("judge", "openrouter/unlisted-model", "unknown model family"),
    ],
)
def test_roles_given_override_expect_shared_or_unknown_family_rejected(role, model, message):
    with pytest.raises(ValueError, match=message):
        load_roles(overrides={role: {"model": model}})
