import json
import subprocess
from pathlib import Path

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.claude.events import parse_claude_result
from norsk_lexicon.clients.llm.registry import build_translator
from norsk_lexicon.domain.panel.roles import RoleSettings
from tests.clients.llm.fakes import build_claude_test_reply

MODEL = "anthropic/claude-haiku-5-5"


def build_claude(reasoning="default", **options):
    return build_translator(RoleSettings("claude", MODEL, reasoning, **options))


def capture_run(monkeypatch, stdout):
    seen = {}

    def run(argv, **options):
        seen.update(argv=argv, options=options)
        seen["config"] = {
            path.name: path.stat().st_mode & 0o777
            for path in Path(options["env"]["CLAUDE_CONFIG_DIR"]).iterdir()
        }
        seen["cwd_entries"] = list(Path(options["cwd"]).iterdir())
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    monkeypatch.setattr(subprocess, "run", run)
    return seen


def test_claude_given_settings_expect_isolated_argv_and_prompt_on_stdin(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    seen = capture_run(monkeypatch, build_claude_test_reply("reply"))
    schema = {"type": "object"}
    reply = build_claude(timeout=17).request("request", schema)
    argv = seen["argv"]
    assert argv[:2] == ["claude", "-p"]
    assert argv[argv.index("--model") + 1] == "claude-haiku-5-5"
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert argv[argv.index("--output-format") + 1] == "json"
    assert json.loads(argv[argv.index("--json-schema") + 1]) == schema
    for flag in ["--strict-mcp-config", "--safe-mode", "--disable-slash-commands"]:
        assert flag in argv
    assert "--no-session-persistence" in argv and "--bare" not in argv
    assert "--effort" not in argv
    assert seen["options"]["input"] == "request"
    assert seen["options"]["timeout"] == 17
    assert reply.content == "reply"
    assert reply.usage == {"usage": {"input_tokens": 3, "output_tokens": 2}, "total_cost_usd": 0.01}


def test_claude_given_effort_expect_flag(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    seen = capture_run(monkeypatch, build_claude_test_reply("reply"))
    build_claude("high").request("request", {})
    assert seen["argv"][seen["argv"].index("--effort") + 1] == "high"
    assert "--json-schema" not in seen["argv"]


def test_claude_given_user_home_expect_only_credentials_in_isolated_config(monkeypatch, tmp_path):
    source = tmp_path / "home"
    source.mkdir()
    (source / ".credentials.json").write_text('{"claudeAiOauth":{}}')
    (source / "CLAUDE.md").write_text("private memory")
    (source / "projects").mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(source))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-placeholder")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "test-placeholder")
    seen = capture_run(monkeypatch, build_claude_test_reply("reply"))
    build_claude().request("request", {})
    env = seen["options"]["env"]
    assert env["CLAUDE_CONFIG_DIR"] != str(source)
    assert seen["config"] == {".credentials.json": 0o600}
    assert seen["cwd_entries"] == []
    assert Path(seen["options"]["cwd"]) != Path.cwd()
    assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    assert "ANTHROPIC_API_KEY" not in env and "CLAUDE_CODE_OAUTH_TOKEN" not in env
    assert (source / ".credentials.json").read_text() == '{"claudeAiOauth":{}}'


@pytest.mark.parametrize(
    "credentials,expected",
    [
        (None, "settings-placeholder"),
        ({"accessToken": "", "refreshToken": ""}, "settings-placeholder"),
        ({"accessToken": "saved-placeholder"}, None),
    ],
)
def test_claude_given_settings_token_expect_used_only_without_saved_login(
    monkeypatch, tmp_path, credentials, expected
):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "ambient-placeholder")
    settings = {"env": {"CLAUDE_CODE_OAUTH_TOKEN": "settings-placeholder", "OTHER": "x"}}
    (tmp_path / "settings.json").write_text(json.dumps(settings))
    if credentials is not None:
        (tmp_path / ".credentials.json").write_text(json.dumps({"claudeAiOauth": credentials}))
    seen = capture_run(monkeypatch, build_claude_test_reply("reply"))
    build_claude().request("request", {})
    assert seen["options"]["env"].get("CLAUDE_CODE_OAUTH_TOKEN") == expected
    assert "OTHER" not in seen["options"]["env"]
    assert "settings.json" not in seen["config"]


def test_claude_given_process_failure_expect_safe_error(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))

    def run(argv, **options):
        raise OSError("private diagnostic")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(TranslatorError) as caught:
        build_claude().request("request", {})
    assert "private diagnostic" not in str(caught.value)


def test_claude_given_structured_output_expect_canonical_json_content():
    stdout = build_claude_test_reply("ignored", structured_output={"b": 1, "a": [2]})
    content, _ = parse_claude_result(stdout)
    assert content == '{"a":[2],"b":1}'


@pytest.mark.parametrize(
    "fields,code",
    [
        ({"api_error_status": 429, "result": "rate limited"}, "provider_rate_limit"),
        ({"result": "You've hit your limit - resets 9pm"}, "provider_quota"),
        ({"api_error": "extra_usage_out_of_credits", "result": "x"}, "provider_quota"),
        (
            {
                "api_error_status": 429,
                "api_error": "insufficient_quota",
                "result": "Request failed",
            },
            "provider_quota",
        ),
        (
            {
                "api_error_status": 429,
                "api_error_code": "insufficient_quota",
                "result": "Request failed",
            },
            "provider_quota",
        ),
        ({"api_error": "rate_limit_error", "result": "Request failed"}, "provider_rate_limit"),
        ({"api_error_status": 401, "result": "Invalid API key"}, "provider_auth"),
        ({"result": "Not logged in - Please run /login"}, "provider_auth"),
        ({"api_error_status": 500, "result": "overloaded"}, "claude_error"),
    ],
)
def test_claude_given_error_result_expect_classified_without_secrets(fields, code):
    stdout = json.dumps(
        {"type": "result", "subtype": "error", "is_error": True, "session_id": "s-secret", **fields}
    )
    with pytest.raises(TranslatorError) as caught:
        parse_claude_result(stdout, returncode=1)
    assert caught.value.code == code
    assert "s-secret" not in str(caught.value)


@pytest.mark.parametrize(
    "stdout,code",
    [
        ("not json", "claude_invalid_json"),
        ("[]", "claude_invalid_json"),
        (json.dumps({"type": "result", "is_error": "no"}), "claude_invalid_json"),
        (build_claude_test_reply("  "), "claude_empty_response"),
        (build_claude_test_reply("x", usage=None), "claude_invalid_json"),
        (
            build_claude_test_reply("x", permission_denials=[{"tool_name": "Bash"}]),
            "claude_tool_use",
        ),
        (
            build_claude_test_reply("x", usage={"server_tool_use": {"web_search_requests": 1}}),
            "claude_tool_use",
        ),
    ],
)
def test_claude_given_bad_result_expect_stable_code(stdout, code):
    with pytest.raises(TranslatorError) as caught:
        parse_claude_result(stdout)
    assert caught.value.code == code


def test_claude_given_nonzero_exit_with_success_envelope_expect_exit_error():
    with pytest.raises(TranslatorError, match="claude_exit"):
        parse_claude_result(build_claude_test_reply("x"), returncode=2)
