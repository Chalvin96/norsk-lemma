"""Official opencode run transport with isolated configuration and no tools."""

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

from norsk_lexicon.clients.llm.base import (
    K_SYSTEM_PROMPT,
    TranslatorError,
    TransportReply,
    credential_refresh,
    run_cli,
    select_provider_auth,
)
from norsk_lexicon.clients.llm.opencode.events import parse_opencode_events
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.formats.json import canonical


@dataclass(frozen=True)
class OpenCodeTranslator:
    settings: RoleSettings

    def request(self, prompt, schema):
        with tempfile.TemporaryDirectory(prefix="lexicon-opencode-") as directory:
            source = (
                Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
                / "opencode/auth.json"
            )
            target = Path(directory) / "data-home/opencode/auth.json"
            provider = self.settings.model.split("/", 1)[0]
            with credential_refresh(source, target, provider, "opencode_auth") as unlock:
                work = Path(directory) / "work"
                work.mkdir()
                env = build_opencode_env(directory, self.settings)
                unlock()
                result = run_cli(
                    build_opencode_argv(self.settings),
                    cwd=work,
                    env=env,
                    timeout=self.settings.timeout,
                    prompt=prompt,
                )
        content, usage = parse_opencode_events(
            result.stdout,
            returncode=result.returncode,
            provider=self.settings.model.split("/", 1)[0],
        )
        return TransportReply(content, usage, result.stdout)


def build_opencode_argv(settings):
    argv = [
        "opencode",
        "run",
        "--pure",
        "--format",
        "json",
        "--model",
        settings.model,
        "--agent",
        "dictionary",
        "--title",
        "Dictionary task",
    ]
    if settings.reasoning != "default":
        argv.extend(["--variant", settings.reasoning])
    return argv


K_REASONING = {
    "openai": {"low", "medium", "high", "xhigh"},
    "zai": {"default"},
    "opencode-go": {"default"},
    "openrouter": {"default"},
}


def build_opencode_env(directory, settings):
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("OPENCODE_") or key == "OPENCODE_API_KEY"
    }
    config = {
        "plugin": [],
        "mcp": {},
        "instructions": [],
        "permission": {"*": "deny"},
        "share": "disabled",
        "snapshot": False,
        "autoupdate": False,
        "agent": {
            "dictionary": {
                "mode": "primary",
                "prompt": K_SYSTEM_PROMPT,
                "tools": {"*": False},
                "permission": {"*": "deny"},
                "steps": 1,
            }
        },
    }
    write_opencode_auth(directory, settings)
    scratch = Path(directory) / "tmp"
    scratch.mkdir(exist_ok=True)
    env.update(
        TMPDIR=str(scratch),
        XDG_CONFIG_HOME=str(Path(directory) / "config-home"),
        XDG_DATA_HOME=str(Path(directory) / "data-home"),
        XDG_STATE_HOME=str(Path(directory) / "state-home"),
        XDG_CACHE_HOME=str(Path(directory) / "cache-home"),
        OPENCODE_TEST_HOME=directory,
        OPENCODE_CONFIG_DIR=str(Path(directory) / "config"),
        OPENCODE_CONFIG_CONTENT=canonical(config),
        OPENCODE_DISABLE_PROJECT_CONFIG="1",
        OPENCODE_DISABLE_CLAUDE_CODE="1",
        OPENCODE_DISABLE_EXTERNAL_SKILLS="1",
        OPENCODE_DISABLE_DEFAULT_PLUGINS="1",
        OPENCODE_PURE="1",
    )
    return env


def write_opencode_auth(directory, settings):
    data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
    source = data / "opencode/auth.json"
    if not source.exists():
        return
    provider = settings.model.split("/", 1)[0]
    selected = select_provider_auth(source, provider, "opencode_auth")
    if selected and selected[provider].get("type") == "wellknown":
        raise TranslatorError("opencode_auth", "remote configuration credentials are unsupported")
    target = Path(directory) / "data-home/opencode/auth.json"
    target.parent.mkdir(parents=True, mode=0o700)
    target.touch(mode=0o600)
    target.write_text(canonical(selected))
