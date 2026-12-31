import json
import subprocess
from pathlib import Path

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.opencode.events import parse_opencode_events
from norsk_lexicon.clients.llm.pi.events import parse_pi_events
from norsk_lexicon.clients.llm.registry import build_translator
from norsk_lexicon.domain.panel.roles import RoleSettings
from tests.clients.llm.fakes import (
    build_opencode_test_reply,
    build_pi_test_reply,
    build_test_event_stream,
)


@pytest.mark.parametrize(
    "harness,model,reasoning",
    [
        ("pi", "openrouter/meta/muse-spark-1.3-contributor", "default"),
        ("pi", "openai-codex/gpt-6.1-sol", "high"),
        ("opencode", "opencode-go/muse-spark-1.3-contributor", "default"),
        ("opencode", "zai/glm-5.3-flash", "default"),
    ],
)
def test_harness_given_settings_expect_isolated_argv_and_usage(
    monkeypatch, tmp_path, harness, model, reasoning
):
    source = tmp_path / "source"
    source.mkdir()
    (source / "auth.json").write_text("{}")
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(source))
    monkeypatch.setenv("OPENCODE_CONFIG", "/untrusted/config.json")
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"permission":{"*":"allow"}}')
    monkeypatch.setenv("OPENCODE_SERVER_PASSWORD", "test-placeholder")
    schema = {"oneOf": [{"type": "string"}, {"type": "null"}]}

    def run(argv, **options):
        root = Path(options["cwd"])
        assert root != Path.cwd()
        assert options["timeout"] == 17
        assert "--model" in argv and model in argv
        assert "--thinking" not in argv if reasoning == "default" else True
        assert "--variant" not in argv if reasoning == "default" else True
        env = options["env"]
        if harness == "pi":
            assert options["input"] == "request"
        raw = (
            build_pi_test_reply(root, env, argv, model)
            if harness == "pi"
            else build_opencode_test_reply(root, env, argv, options)
        )
        return subprocess.CompletedProcess(argv, 0, raw, "")

    monkeypatch.setattr(subprocess, "run", run)
    reply = build_translator(RoleSettings(harness, model, reasoning, timeout=17)).request(
        "request", schema
    )
    assert reply.content == "reply"
    assert reply.usage.get("reasoning", reply.usage.get("tokens", {}).get("reasoning")) == 7
    assert (source / "auth.json").read_text() == "{}"


@pytest.mark.parametrize("parser", [parse_pi_events, parse_opencode_events])
@pytest.mark.parametrize("raw", ["malformed", "[]", "{}"])
def test_events_given_invalid_stream_expect_safe_transport_error(parser, raw):
    with pytest.raises(TranslatorError) as caught:
        parser(raw)
    assert caught.value.code.endswith(("invalid_json", "missing_agent_end", "missing_final"))


@pytest.mark.parametrize(
    "parser,raw",
    [
        (
            parse_pi_events,
            {
                "type": "agent_end",
                "messages": [
                    {
                        "role": "assistant",
                        "stopReason": "error",
                        "errorMessage": "insufficient_quota",
                    }
                ],
            },
        ),
        (
            parse_opencode_events,
            {
                "type": "error",
                "error": {"name": "APIError", "data": {"statusCode": 402, "message": "no credits"}},
            },
        ),
    ],
)
def test_events_given_structured_quota_expect_immediate_stop(parser, raw):
    with pytest.raises(TranslatorError, match="provider_quota"):
        parser(json.dumps(raw))


@pytest.mark.parametrize("harness", ["pi", "opencode"])
def test_harness_given_process_failure_expect_safe_error(monkeypatch, harness):
    def run(argv, **options):
        raise OSError("private diagnostic")

    monkeypatch.setattr(subprocess, "run", run)
    model = (
        "openai-codex/gpt-6.1-sol" if harness == "pi" else "opencode-go/muse-spark-1.3-contributor"
    )
    reasoning = "low" if harness == "pi" else "default"
    with pytest.raises(TranslatorError) as caught:
        build_translator(RoleSettings(harness, model, reasoning)).request("request", {})
    assert "private diagnostic" not in str(caught.value)


@pytest.mark.parametrize(
    "parser,event",
    [
        (parse_pi_events, {"type": "agent_end", "messages": None}),
        (parse_pi_events, {"type": "agent_end", "messages": [42]}),
        (
            parse_pi_events,
            {"type": "agent_end", "messages": [{"role": "assistant", "content": None}]},
        ),
        (parse_opencode_events, {"type": "step_finish"}),
        (parse_opencode_events, {"type": "step_finish", "part": None}),
        (parse_opencode_events, {"type": "error", "error": {"data": None}}),
    ],
)
def test_events_given_malformed_envelope_expect_safe_transport_error(parser, event):
    with pytest.raises(TranslatorError):
        parser(json.dumps(event))


@pytest.mark.parametrize("harness", ["pi", "opencode"])
def test_judge_given_either_harness_expect_valid_selection_and_receipt(
    monkeypatch, tmp_path, harness
):
    from norsk_lexicon.domain.panel.judge import JudgeBatch
    from norsk_lexicon.workflow.judgment import judge_rows

    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    row = {
        "id": "occurrence",
        "task": "body",
        "packet": {},
        "norwegian": "ord",
        "x": {"en": "word", "reason": None},
        "y": {"en": "expression", "reason": None},
    }
    verdict = json.dumps(
        {
            "rows": [
                {
                    "id": "1.1",
                    "choice": "x",
                    "severity": {"x": "correct", "y": "minor"},
                    "reason": "accurate",
                }
            ]
        }
    )

    def run(argv, **options):
        raw = build_test_event_stream(harness, verdict)
        return subprocess.CompletedProcess(argv, 0, raw, "")

    monkeypatch.setattr(subprocess, "run", run)
    model = "openai-codex/test" if harness == "pi" else "openai/test"
    adapter = build_translator(RoleSettings(harness, model, "high", retries=0))
    values, receipts, _ = judge_rows(
        [JudgeBatch(1, json.dumps(row))], adapter, policy="policy", journal=tmp_path
    )
    assert values["occurrence"]["choice"] == "x"
    assert dict(receipts[0].settings)["harness"] == harness
    assert receipts[0].prompt_version == "judge-10"


def test_opencode_given_tool_event_expect_transport_failure():
    with pytest.raises(TranslatorError, match="tool_use"):
        parse_opencode_events(json.dumps({"type": "tool_use", "part": {}}))


def test_pi_event_uses_final_assistant_usage_and_lean_flags(tmp_path):
    from norsk_lexicon.clients.llm.pi.events import parse_pi_events
    from norsk_lexicon.clients.llm.pi.transport import build_pi_argv
    from norsk_lexicon.domain.panel.roles import RoleSettings

    stream = json.dumps({"type": "message_update", "text": "ignore"}) + "\n"
    stream += json.dumps(
        {
            "type": "agent_end",
            "messages": [
                {"role": "assistant", "content": [{"type": "text", "text": "old"}]},
                {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "final"}],
                    "usage": {"input": 12, "output": 3},
                },
            ],
        }
    )
    assert parse_pi_events(stream) == ("final", {"input": 12, "output": 3})
    argv = build_pi_argv(
        RoleSettings("pi", "openai-codex/gpt-6.1-sol", "low"), "request", tmp_path / "session"
    )
    for flag in [
        "--session-id",
        "--session-dir",
        "--no-tools",
        "--no-extensions",
        "--no-skills",
        "--no-prompt-templates",
        "--no-context-files",
        "--no-themes",
    ]:
        assert flag in argv
    assert "openai-codex/gpt-6.1-sol" in argv
    assert not any(arg.startswith("@") for arg in argv)
    assert "json" in argv


@pytest.mark.parametrize("stdout", ["plain output", '{"type":"start"}\nnot JSON', "[]"])
def test_pi_given_non_json_stdout_expect_transport_error(stdout):
    with pytest.raises(TranslatorError, match="pi_invalid_json"):
        parse_pi_events(stdout)


def test_opencode_given_runtime_temp_files_expect_removed_after_call(monkeypatch, tmp_path):
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    written = []

    def run(argv, **options):
        scratch = Path(options["env"]["TMPDIR"])
        leaked = scratch / ".runtime-00000000.so"
        leaked.write_bytes(b"native library")
        written.append(leaked)
        return subprocess.CompletedProcess(
            argv,
            0,
            build_opencode_test_reply(Path(options["cwd"]), options["env"], argv, options),
            "",
        )

    monkeypatch.setattr(subprocess, "run", run)
    settings = RoleSettings("opencode", "opencode-go/muse-spark-1.3-contributor", "default")
    build_translator(settings).request("request", {})
    assert written and not written[0].exists()
    assert list(tmp_path.iterdir()) == []


def test_pi_given_zai_thinking_off_expect_off_flag_and_reasoning_model(tmp_path):
    from norsk_lexicon.clients.llm.pi.transport import build_pi_argv, write_pi_config
    from norsk_lexicon.clients.llm.registry import validate_harness_settings
    from norsk_lexicon.domain.panel.roles import RoleSettings

    settings = RoleSettings("pi", "zai/glm-5.3", "off")
    validate_harness_settings(settings)
    argv = build_pi_argv(settings, "request", tmp_path / "session")
    assert argv[argv.index("--thinking") + 1] == "off"
    agent = tmp_path / "agent"
    agent.mkdir()
    write_pi_config(agent, settings, {})
    models = json.loads((agent / "models.json").read_text())
    assert models["providers"]["zai"]["modelOverrides"]["glm-5.3"] == {}


def write_custom_provider(monkeypatch, tmp_path, text):
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    (tmp_path / "models.json").write_text(text)
    agent = tmp_path / "isolated"
    agent.mkdir()
    return agent


def test_pi_given_custom_provider_expect_only_its_definition_copied(monkeypatch, tmp_path):
    from norsk_lexicon.clients.llm.pi.transport import write_pi_config

    custom = {"baseUrl": "http://proxy.test/v1", "models": [{"id": "gpt-6.1-sol"}]}
    saved = {"providers": {"cliproxy": custom, "other": {"apiKey": "unrelated"}}}
    agent = write_custom_provider(monkeypatch, tmp_path, json.dumps(saved))
    write_pi_config(agent, RoleSettings("pi", "cliproxy/gpt-6.1-sol", "medium"), {})
    providers = json.loads((agent / "models.json").read_text())["providers"]
    assert providers == {"cliproxy": {**custom, "modelOverrides": {"gpt-6.1-sol": {}}}}
    assert (agent / "models.json").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("text", ["not JSON", "[]", '{"providers": {"cliproxy": "text"}}'])
def test_pi_given_unreadable_custom_provider_expect_error(monkeypatch, tmp_path, text):
    from norsk_lexicon.clients.llm.pi.transport import write_pi_config

    agent = write_custom_provider(monkeypatch, tmp_path, text)
    with pytest.raises(TranslatorError, match="pi_models"):
        write_pi_config(agent, RoleSettings("pi", "cliproxy/gpt-6.1-sol", "medium"), {})


@pytest.fixture(params=["claude", "pi", "opencode"])
def refresh_harness(request, monkeypatch, tmp_path):
    from tests.clients.llm.fakes import build_claude_test_reply

    harness = request.param
    provider = {"claude": "anthropic", "pi": "openai-codex", "opencode": "openai"}[harness]
    if harness == "claude":
        source = tmp_path / ".credentials.json"
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
        initial = {"token": 0}
    else:
        source = tmp_path / ("auth.json" if harness == "pi" else "opencode/auth.json")
        source.parent.mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(
            "PI_CODING_AGENT_DIR" if harness == "pi" else "XDG_DATA_HOME", str(tmp_path)
        )
        initial = {provider: {"token": 0}, "other": {"token": "keep"}}
    source.write_text(json.dumps(initial))
    adapter = build_translator(
        RoleSettings(harness, f"{provider}/test", "default" if harness == "claude" else "low")
    )

    def target(env):
        return {
            "claude": lambda: Path(env["CLAUDE_CONFIG_DIR"]) / ".credentials.json",
            "pi": lambda: Path(env["PI_CODING_AGENT_DIR"]) / "auth.json",
            "opencode": lambda: Path(env["XDG_DATA_HOME"]) / "opencode/auth.json",
        }[harness]()

    def entry(credentials):
        return credentials if harness == "claude" else credentials[provider]

    raw = (
        build_claude_test_reply("reply")
        if harness == "claude"
        else build_test_event_stream(harness, "reply")
    )
    return source, adapter, target, entry, raw


def test_harness_refresh_visible_to_next_call(monkeypatch, refresh_harness):
    source, adapter, target, entry, raw = refresh_harness
    seen = []

    def run(argv, **options):
        path = target(options["env"])
        credentials = json.loads(path.read_text())
        seen.append(entry(credentials)["token"])
        entry(credentials)["token"] += 1
        path.write_text(json.dumps(credentials))
        return subprocess.CompletedProcess(argv, 0, raw, "")

    monkeypatch.setattr(subprocess, "run", run)
    adapter.request("request", {})
    adapter.request("request", {})
    assert seen == [0, 1]
    saved = json.loads(source.read_text())
    assert entry(saved)["token"] == 2
    if "other" in saved:
        assert saved["other"] == {"token": "keep"}


def test_harness_concurrent_refresh_keeps_one_token(monkeypatch, refresh_harness):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    source, adapter, target, entry, raw = refresh_harness
    barrier = threading.Barrier(2, timeout=2)
    tokens = set()

    def run(argv, **options):
        path = target(options["env"])
        credentials = json.loads(path.read_text())
        token = threading.current_thread().name
        tokens.add(token)
        entry(credentials)["token"] = token
        path.write_text(json.dumps(credentials))
        barrier.wait()
        return subprocess.CompletedProcess(argv, 0, raw, "")

    monkeypatch.setattr(subprocess, "run", run)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda _: adapter.request("request", {}), range(2)))
    saved = json.loads(source.read_text())
    assert len(tokens) == 2
    assert entry(saved)["token"] in tokens
    if "other" in saved:
        assert saved["other"] == {"token": "keep"}


def test_harness_stale_refresh_does_not_overwrite_newer_one(monkeypatch, refresh_harness):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    source, adapter, target, entry, raw = refresh_harness
    barrier = threading.Barrier(2, timeout=2)
    first_saved = threading.Event()

    def run(argv, **options):
        path = target(options["env"])
        credentials = json.loads(path.read_text())
        token = threading.current_thread().name
        entry(credentials)["token"] = token
        path.write_text(json.dumps(credentials))
        barrier.wait()
        if token.endswith("_1"):
            assert first_saved.wait(2)
        return subprocess.CompletedProcess(argv, 0, raw, "")

    def first():
        adapter.request("request", {})
        first_saved.set()

    monkeypatch.setattr(subprocess, "run", run)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first_result = pool.submit(first)
        second_result = pool.submit(adapter.request, "request", {})
        first_result.result()
        second_result.result()
    assert entry(json.loads(source.read_text()))["token"].endswith("_0")


def test_harness_writeback_failure_returns_reply_without_retry(
    monkeypatch, refresh_harness, caplog
):
    import os

    from norsk_lexicon.workflow.replay import request_transport

    source, adapter, target, entry, raw = refresh_harness
    calls = 0

    def run(argv, **options):
        nonlocal calls
        calls += 1
        path = target(options["env"])
        credentials = json.loads(path.read_text())
        entry(credentials)["token"] = 1
        path.write_text(json.dumps(credentials))
        return subprocess.CompletedProcess(argv, 0, raw, "")

    def fail_replace(*args):
        raise OSError("write failed")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(os, "replace", fail_replace)
    reply = request_transport(adapter, "request", {}, sleep=lambda _: None)
    assert reply.content == "reply"
    assert calls == 1
    assert str(source) in caplog.text
