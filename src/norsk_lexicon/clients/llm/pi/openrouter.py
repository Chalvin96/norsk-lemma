"""Read provider-reported billing for a pi OpenRouter response."""

import os
import time
from pathlib import Path

import requests

from norsk_lexicon.clients.llm.base import TranslatorError, default_agent_dir, select_provider_auth

K_BILLING_WAIT_SECONDS = 180
K_BILLING_POLL_MAX_SECONDS = 15


def fetch_openrouter_usage(usage, agent=None):
    agent = agent or default_agent_dir()
    reported = {**usage, "harness_cost": usage.get("harness_cost", usage.get("cost")), "cost": None}
    credential = load_openrouter_credential(agent)
    response_id = usage.get("response_id")
    if not credential or not response_id:
        return reported
    waited = 0
    attempt = 0
    while True:
        try:
            response = requests.get(
                "https://openrouter.ai/api/v1/generation",
                params={"id": response_id},
                headers={"Authorization": "Bearer " + credential},
                timeout=30,
            )
            data = response.json().get("data", {}) if response.status_code == 200 else {}
            if isinstance(data, dict) and data.get("total_cost") is not None:
                return {
                    **reported,
                    "cost": data["total_cost"],
                    "cost_source": "openrouter",
                    "reasoning": data.get("native_tokens_reasoning", usage.get("reasoning")),
                }
        except (requests.RequestException, ValueError, AttributeError):
            pass
        if waited >= K_BILLING_WAIT_SECONDS:
            return reported
        delay = min(2**attempt, K_BILLING_POLL_MAX_SECONDS, K_BILLING_WAIT_SECONDS - waited)
        time.sleep(delay)
        waited += delay
        attempt += 1


def load_openrouter_credential(agent):
    path = Path(agent) / "auth.json"
    try:
        auth = select_provider_auth(path, "openrouter", "pi_auth") if path.exists() else {}
    except TranslatorError:
        raise TranslatorError("pi_auth", "cannot read OpenRouter credentials") from None
    selected = auth.get("openrouter", {})
    credentials = [selected.get("key"), selected.get("access")]
    if any(value is not None and not isinstance(value, str) for value in credentials):
        raise TranslatorError("pi_auth", "cannot read OpenRouter credentials")
    return selected.get("key") or selected.get("access") or os.environ.get("OPENROUTER_API_KEY")
