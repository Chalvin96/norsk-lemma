import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from norsk_lexicon.clients.llm.base import TranslatorError
from norsk_lexicon.clients.llm.pi.transport import PiTranslator
from norsk_lexicon.domain.panel.roles import RoleSettings
from tests.clients.llm.fakes import build_test_event_stream


@pytest.mark.parametrize("failure", [False, True])
def test_pi_given_shared_prefix_expect_stable_key_and_fresh_removed_sessions(
    monkeypatch, tmp_path, failure
):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    seen = []

    def run(argv, **options):
        assert "--no-session" not in argv
        session = Path(argv[argv.index("--session-dir") + 1])
        assert session.is_dir() and not list(session.iterdir())
        seen.append((argv[argv.index("--session-id") + 1], session))
        (session / "history").write_text("prior conversation")
        if failure:
            raise OSError("failure")
        raw = build_test_event_stream("pi", "{}")
        raw = raw.replace(
            '"usage": {}', '"usage": {"input": 100, "cacheRead": 80, "cost": {"total": 0.001}}'
        )
        return subprocess.CompletedProcess(argv, 0, raw, "")

    monkeypatch.setattr(subprocess, "run", run)
    settings = RoleSettings("pi", "openai-codex/gpt-6.1-sol", "medium")
    for options, prompt in [
        (settings, "policy\nRows: first"),
        (settings, "policy\nRows: second"),
        (replace(settings, reasoning="high"), "policy\nRows: first"),
        (settings, "new policy\nRows: first"),
        (replace(settings, model="openai-codex/other"), "policy\nRows: first"),
    ]:
        if failure:
            with pytest.raises(TranslatorError):
                PiTranslator(options).request(prompt, {})
        else:
            reply = PiTranslator(options).request(prompt, {})
            assert reply.usage["cacheRead"] == 80
            assert reply.usage["cost"]["total"] == 0.001
    assert seen[0][0] == seen[1][0]
    assert len({key for key, _ in seen}) == 4
    assert len({path for _, path in seen}) == 5
    assert all(not path.exists() for _, path in seen)


def test_pi_given_separate_calls_expect_same_empty_working_directory(monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))
    working_directories = []

    def run(argv, **options):
        working = Path(options["cwd"])
        assert not list(working.iterdir())
        working_directories.append(working)
        return subprocess.CompletedProcess(argv, 0, build_test_event_stream("pi", "{}"), "")

    monkeypatch.setattr(subprocess, "run", run)
    adapter = PiTranslator(RoleSettings("pi", "openai-codex/test", "medium"))
    adapter.request("policy\nRows: first", {})
    adapter.request("policy\nRows: second", {})
    assert working_directories[0] == working_directories[1]


def test_pi_given_request_expect_verbatim_stdin_without_temporary_filename(monkeypatch, tmp_path):
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(tmp_path))
    monkeypatch.setenv("PI_CODING_AGENT_DIR", str(tmp_path))

    def run(argv, **options):
        assert options["input"] == "policy\nRows: data"
        assert not any(arg.startswith("@") for arg in argv)
        return subprocess.CompletedProcess(argv, 0, build_test_event_stream("pi", "{}"), "")

    monkeypatch.setattr(subprocess, "run", run)
    PiTranslator(RoleSettings("pi", "openai-codex/test", "medium")).request(
        "policy\nRows: data", {}
    )
