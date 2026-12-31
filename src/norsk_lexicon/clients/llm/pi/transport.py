"""Isolated pi CLI transport, including OpenRouter structured output."""

import json
import math
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from norsk_lexicon.clients.llm.base import (
    K_SYSTEM_PROMPT,
    TranslatorError,
    TransportReply,
    credential_refresh,
    default_agent_dir,
    run_cli,
    select_provider_auth,
)
from norsk_lexicon.clients.llm.pi.events import parse_pi_events
from norsk_lexicon.clients.llm.pi.openrouter import fetch_openrouter_usage
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.formats.json import canonical, digest, hash_text


@dataclass(frozen=True)
class PiTranslator:
    settings: RoleSettings

    def request(self, prompt, schema):
        with tempfile.TemporaryDirectory(prefix="lexicon-pi-") as directory:
            source = default_agent_dir() / "auth.json"
            target = Path(directory) / "agent/auth.json"
            provider = self.settings.model.split("/", 1)[0]
            with credential_refresh(source, target, provider, "pi_auth") as unlock:
                root = Path(directory)
                agent = root / "agent"
                agent.mkdir(mode=0o700)
                write_pi_config(agent, self.settings, schema)
                session = root / "session"
                session.mkdir(mode=0o700)
                env = {key: value for key, value in os.environ.items() if not key.startswith("PI_")}
                env.update(PI_CODING_AGENT_DIR=str(agent), PI_OFFLINE="1", PI_TELEMETRY="0")
                unlock()
                result = run_cli(
                    build_pi_argv(self.settings, prompt, session),
                    cwd=prepare_pi_working_directory(),
                    env=env,
                    timeout=self.settings.timeout,
                    prompt=prompt,
                )
                content, usage = parse_pi_events(
                    result.stdout,
                    returncode=result.returncode,
                    provider=self.settings.model.split("/", 1)[0],
                )
        if self.settings.model.startswith("openrouter/"):
            try:
                usage = fetch_openrouter_usage(usage)
            except TranslatorError:
                usage = {**usage, "harness_cost": usage.get("cost"), "cost": None}
        return TransportReply(content, usage, result.stdout)

    def refresh_usage(self, usage):
        if self.settings.model.startswith("openrouter/") and not (
            type(usage.get("cost")) in (int, float)
            and math.isfinite(usage["cost"])
            and usage["cost"] >= 0
        ):
            return fetch_openrouter_usage(usage)
        return None


def prepare_pi_working_directory():
    root = Path(tempfile.gettempdir()) / f"lexicon-pi-cwd-{os.getuid()}"
    root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or stat.S_IMODE(info.st_mode) != 0o700
        or any(root.iterdir())
    ):
        raise TranslatorError("pi_workdir", "pi working directory must be private and empty")
    return str(root)


def build_pi_argv(settings, prompt, session_dir):
    prefix = re.split(r"\n(?:Packets|Rows|Labels): ", prompt, maxsplit=1)[0]
    identity = digest(
        [settings.model, settings.reasoning, hash_text(K_SYSTEM_PROMPT), hash_text(prefix)]
    )
    argv = [
        "pi",
        "-p",
        "--mode",
        "json",
        "--session-id",
        str(UUID(identity[:32])),
        "--session-dir",
        str(session_dir),
        "--no-tools",
        "--no-extensions",
        "--no-mcp",
        "--no-skills",
        "--no-prompt-templates",
        "--no-context-files",
        "--no-themes",
        "--offline",
        "--system-prompt",
        K_SYSTEM_PROMPT,
        "--model",
        settings.model,
    ]
    if settings.reasoning != "default":
        argv.extend(["--thinking", settings.reasoning])
    return argv


K_REASONING = {
    "openai-codex": {"low", "medium", "high", "xhigh"},
    "cliproxy": {"low", "medium", "high", "xhigh"},
    "zai": {"default", "off", "high"},
    "mistral": {"default"},
    "opencode-go": {"default"},
    "openrouter": {"default"},
}


def write_pi_config(agent, settings, schema):
    auth = default_agent_dir() / "auth.json"
    if auth.exists():
        selected = select_provider_auth(auth, settings.model.split("/", 1)[0], "pi_auth")
        target = agent / "auth.json"
        target.touch(mode=0o600)
        target.write_text(canonical(selected))
    retry = {"enabled": False, "provider": {"maxRetries": 0}}
    (agent / "settings.json").write_text(canonical({"retry": retry, "defaultThinkingLevel": "off"}))
    provider, model = settings.model.split("/", 1)
    override = {}
    if settings.reasoning == "default":
        override["reasoning"] = False
    if provider == "openrouter":
        override["samplingParams"] = {
            "response_format": build_response_format(schema),
            "provider": {"require_parameters": True},
            "max_tokens": 65536,
        }
    custom = load_custom_provider(default_agent_dir() / "models.json", provider)
    config = {"providers": {provider: {**custom, "modelOverrides": {model: override}}}}
    target = agent / "models.json"
    target.touch(mode=0o600)
    target.write_text(canonical(config))


def load_custom_provider(path, provider):
    """Read the user's own pi definition of this provider, such as a local proxy."""
    if not path.exists():
        return {}
    try:
        custom = json.loads(path.read_text()).get("providers", {}).get(provider, {})
        if not isinstance(custom, dict):
            raise ValueError
        return custom
    except (OSError, ValueError, AttributeError):
        raise TranslatorError("pi_models", "cannot read pi provider settings") from None


def build_response_format(schema):
    return {
        "type": "json_schema",
        "json_schema": {"name": "dictionary", "strict": True, "schema": rewrite_schema(schema)},
    }


def rewrite_schema(value):
    if isinstance(value, list):
        return [rewrite_schema(item) for item in value]
    if isinstance(value, dict):
        return {
            "anyOf" if key == "oneOf" else key: rewrite_schema(item) for key, item in value.items()
        }
    return value
