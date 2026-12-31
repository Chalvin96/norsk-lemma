"""Tests build isolated stores unless explicitly marked for a real-store regression."""

import builtins
import gzip
import io
import os
from pathlib import Path

import pytest

from norsk_lexicon.formats.paths import K_REPO_ROOT
from norsk_lexicon.workspace import english_store as english_store_module

K_REPOSITORY_ENGLISH = (K_REPO_ROOT / "data/english").resolve()
K_GUARDED_READS = (
    (builtins, "open"),
    (io, "open"),
    (gzip, "open"),
    (os, "scandir"),
    (os, "listdir"),
)


@pytest.fixture(autouse=True)
def forbid_repository_english(monkeypatch, request):
    if request.node.get_closest_marker("real_english_store"):
        return
    for module, name in K_GUARDED_READS:
        monkeypatch.setattr(module, name, _forbid_repository_english(getattr(module, name)))


@pytest.fixture
def english_store(tmp_path_factory):
    root = tmp_path_factory.mktemp("english-store")
    english_store_module.write_store(root, {})
    return root


@pytest.fixture(autouse=True)
def isolate_source_pin(monkeypatch, tmp_path_factory):
    """Tests never see the repository's data/source.json; pin tests pass their own path."""
    from norsk_lexicon.clients.ordbokene import pin

    monkeypatch.setattr(
        pin, "K_DEFAULT_SOURCE_PIN", tmp_path_factory.mktemp("pin") / "absent-source.json"
    )


@pytest.fixture(autouse=True)
def forbid_live_translation_processes(monkeypatch):
    import shlex
    import subprocess

    popen = subprocess.Popen

    def guarded(args, *positional, **kwargs):
        command = shlex.split(args) if isinstance(args, str) else args
        if command and (
            list(command[:3]) == ["gh", "release", "create"] or list(command[:2]) == ["git", "push"]
        ):
            raise AssertionError("test attempted publishing; stub its subprocess")
        if command and Path(os.fsdecode(command[0])).name in {
            "claude",
            "codex",
            "pi",
            "opencode",
            "droid",
        }:
            raise AssertionError("test attempted a live translation harness; stub its transport")
        return popen(args, *positional, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", guarded)


def _forbid_repository_english(function):
    def guarded(path, *args, **kwargs):
        if isinstance(path, (str, bytes, os.PathLike)) and _is_repository_english(path):
            raise AssertionError("test read repository data/english; build a store in tmp_path")
        return function(path, *args, **kwargs)

    return guarded


def _is_repository_english(path):
    try:
        resolved = Path(os.fsdecode(path)).resolve()
    except (OSError, ValueError):
        return False
    return resolved.is_relative_to(K_REPOSITORY_ENGLISH)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if (
        os.environ.get("CI")
        and report.skipped
        and not getattr(report, "wasxfail", False)
        and not item.get_closest_marker("allow_ci_skip")
    ):
        report.outcome = "failed"
        report.longrepr = _describe_ci_skip(item.nodeid, report.longrepr)


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    outcome = yield
    report = outcome.get_result()
    if os.environ.get("CI") and report.skipped:
        report.outcome = "failed"
        report.longrepr = _describe_ci_skip(collector.nodeid, report.longrepr)


def _describe_ci_skip(nodeid, longrepr):
    reason = longrepr[2] if isinstance(longrepr, tuple) else str(longrepr)
    return f"Unexpected pytest.skip in CI ({nodeid}): {reason}"
