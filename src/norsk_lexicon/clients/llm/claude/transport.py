"""Official Claude Code CLI transport on subscription auth, isolated and tool-free."""

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from norsk_lexicon.clients.llm.base import (
    K_SYSTEM_PROMPT,
    TranslatorError,
    TransportReply,
    credential_refresh,
    run_cli,
)
from norsk_lexicon.clients.llm.claude.events import K_PROVIDER, parse_claude_result
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.formats.json import canonical

K_REASONING = {K_PROVIDER: {"default", "low", "medium", "high", "xhigh", "max"}}
K_CREDENTIALS = ".credentials.json"
K_TOKEN_VARIABLE = "CLAUDE_CODE_OAUTH_TOKEN"


@dataclass(frozen=True)
class ClaudeTranslator:
    settings: RoleSettings

    def request(self, prompt, schema):
        with tempfile.TemporaryDirectory(prefix="lexicon-claude-") as directory:
            source = default_config_dir() / K_CREDENTIALS
            target = Path(directory) / "config" / K_CREDENTIALS
            provider = None
            with credential_refresh(source, target, provider, "claude_auth") as unlock:
                work = Path(directory) / "work"
                work.mkdir()
                env = build_claude_env(Path(directory) / "config")
                unlock()
                result = run_cli(
                    build_claude_argv(self.settings, schema),
                    cwd=work,
                    env=env,
                    timeout=self.settings.timeout,
                    prompt=prompt,
                )
        content, usage = parse_claude_result(result.stdout, returncode=result.returncode)
        return TransportReply(content, usage, result.stdout)


def build_claude_argv(settings, schema):
    argv = [
        "claude",
        "-p",
        "--model",
        settings.model.split("/", 1)[1],
        "--tools",
        "",
        "--strict-mcp-config",
        "--setting-sources",
        "",
        "--safe-mode",
        "--disable-slash-commands",
        "--no-session-persistence",
        "--system-prompt",
        K_SYSTEM_PROMPT,
        "--output-format",
        "json",
    ]
    if settings.reasoning != "default":
        argv.extend(["--effort", settings.reasoning])
    if schema:
        argv.extend(["--json-schema", canonical(schema)])
    return argv


def build_claude_env(config):
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("CLAUDE", "ANTHROPIC_"))
    }
    config.mkdir(mode=0o700)
    copy_credentials(config)
    env.update(CLAUDE_CONFIG_DIR=str(config), CLAUDE_CODE_DISABLE_AUTO_MEMORY="1")
    if token := load_settings_token(default_config_dir()):
        env[K_TOKEN_VARIABLE] = token
    return env


def load_settings_token(source):
    """Read the subscription token from the user's Claude settings when no login is saved."""
    login = _read_section(source / K_CREDENTIALS, "claudeAiOauth")
    if login.get("accessToken") or login.get("refreshToken"):
        return None
    return _read_section(source / "settings.json", "env").get(K_TOKEN_VARIABLE)


def copy_credentials(config):
    source = default_config_dir() / K_CREDENTIALS
    if not source.exists():
        return
    target = config / K_CREDENTIALS
    target.touch(mode=0o600)
    try:
        shutil.copyfile(source, target)
    except OSError:
        raise TranslatorError("claude_auth", "cannot read harness credentials") from None


def default_config_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))


def _read_section(path, name):
    if not path.exists():
        return {}
    try:
        section = json.loads(path.read_text()).get(name, {})
        if not isinstance(section, dict):
            raise ValueError
        return section
    except (OSError, ValueError, AttributeError):
        raise TranslatorError("claude_auth", "cannot read harness credentials") from None
