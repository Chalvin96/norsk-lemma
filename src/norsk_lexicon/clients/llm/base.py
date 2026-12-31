"""Harness replies and bounded, credential-safe CLI execution."""

import fcntl
import json
import logging
import os
import re
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from norsk_lexicon.workspace.atomic import write_text_atomically

if TYPE_CHECKING:
    from norsk_lexicon.domain.panel.roles import RoleSettings


@dataclass(frozen=True)
class TransportReply:
    content: str
    usage: dict
    raw_response: str


class Harness(Protocol):
    """Return text and usage, or raise TranslatorError without private diagnostics.

    Transient limits use provider_rate_limit and bounded backoff. Quota failures
    use provider_quota and are never retried. Reasoning
    is validated by the registered harness before construction; default omits an
    override. Dictionary JSON validation belongs to the panel, after transport.
    """

    @property
    def settings(self) -> "RoleSettings": ...

    def request(self, prompt: str, schema: dict) -> TransportReply: ...


K_USAGE_LIMIT_ERRORS = (
    "usage_limit_reached",
    "usage limit",
    "insufficient_quota",
    "quota exceeded",
    "quota exhausted",
    "insufficient credits",
)


def parse_json_fence(content):
    match = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n```", content.strip(), re.S)
    return match.group(1).strip() if match else content


def run_cli(argv, *, cwd, env, timeout, prompt=None):
    try:
        return subprocess.run(
            argv,
            cwd=cwd,
            env=env,
            input=prompt,
            stdin=subprocess.DEVNULL if prompt is None else None,
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise TranslatorError("cli_timeout", "harness timed out") from None
    except OSError:
        raise TranslatorError("cli_transport", "cannot execute harness") from None


class TranslatorError(Exception):
    """Transport-level failure. ``code`` is the stable machine-readable token."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


K_GENERATION_STOP_ERRORS = frozenset({"provider_quota", "provider_auth", "spend_cap"})


K_SYSTEM_PROMPT = "Follow the supplied dictionary task. Return JSON only."


def default_agent_dir():
    return Path(os.environ.get("PI_CODING_AGENT_DIR", Path.home() / ".pi/agent"))


def select_provider_auth(path, provider, code):
    try:
        saved = json.loads(path.read_text())
        if not isinstance(saved, dict):
            raise ValueError
        selected = saved.get(provider)
        if provider in saved and not isinstance(selected, dict):
            raise ValueError
        return {provider: selected} if selected is not None else {}
    except (OSError, ValueError, TypeError):
        raise TranslatorError(code, "cannot read harness credentials") from None


def load_jsonl_events(stdout, code):
    try:
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        if any(not isinstance(event, dict) for event in events):
            raise ValueError
        return events
    except ValueError:
        raise TranslatorError(code, "malformed event stream") from None


@contextmanager
def credential_refresh(source, target, provider, code):
    if not source.exists():
        yield lambda: None
        return
    lock = source.with_name(source.name + ".lexicon.lock")
    handle = None
    try:
        handle = lock.open("a")
        fcntl.flock(handle, fcntl.LOCK_EX)
        before = json.loads(source.read_text())
        selected = _select_entry(before, provider)
    except (OSError, ValueError, TypeError):
        if handle is not None:
            handle.close()
        raise TranslatorError(code, "cannot read harness credentials") from None
    try:
        yield lambda: fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)
            if target.exists():
                refreshed = json.loads(target.read_text())
                original = json.loads(source.read_text())
                current = _select_entry(original, provider)
                if refreshed != selected and current == selected:
                    updated = (
                        refreshed
                        if provider is None
                        else {
                            **original,
                            **({provider: refreshed[provider]} if provider in refreshed else {}),
                        }
                    )
                    write_text_atomically(source, json.dumps(updated), sync=False)
        except (OSError, ValueError, TypeError):
            logging.getLogger(__name__).warning("Cannot update harness credentials: %s", source)
        finally:
            handle.close()


def _select_entry(data, provider):
    return data if provider is None else {provider: data[provider]} if provider in data else {}
