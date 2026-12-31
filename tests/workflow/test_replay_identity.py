"""Transport retry policy must not invalidate paid calls or generation results."""

from dataclasses import replace
from types import SimpleNamespace

from norsk_lexicon.clients.llm.base import TransportReply
from norsk_lexicon.domain.panel.roles import RoleSettings
from norsk_lexicon.workflow.replay import build_call_name, call_with_replay
from tests.workflow.support import ScriptedTranslator, generate
from tests.workflow.test_generation import GOOD, packet, reply


def test_replay_given_retry_changes_expect_same_call(tmp_path):
    settings = RoleSettings("pi", "openai-codex/test", "high")
    requests = []

    def request(prompt, schema):
        requests.append(prompt)
        return TransportReply("paid reply", {}, "raw")

    adapter = SimpleNamespace(settings=settings, request=request)
    changed = SimpleNamespace(settings=replace(settings, timeout=17, retries=0), request=request)
    other = SimpleNamespace(settings=replace(settings, model="openai-codex/other"), request=request)
    names = [build_call_name(a, "A") for a in (adapter, changed, other)]
    for a, name in zip((adapter, changed, other), names, strict=True):
        reply = call_with_replay(
            a,
            [],
            "body",
            request="prompt",
            schema={},
            prompt_version="1",
            schema_version="1",
            journal=tmp_path / "generated",
            name=name,
        )
        assert reply.content == "paid reply"
    assert requests == ["prompt", "prompt"]


def test_generation_given_retry_changes_expect_same_saved_result(tmp_path):
    settings = RoleSettings("pi", "openai-codex/test", "high")
    changed = replace(settings, timeout=17, retries=0)
    other = replace(settings, model="openai-codex/other")
    for setting, expected_files, expected_calls in (
        (settings, 1, 1),
        (changed, 1, 0),
        (other, 2, 1),
    ):
        translators = tuple(ScriptedTranslator([reply(GOOD)], settings=setting) for _ in range(2))
        result = generate(
            [packet()],
            "body",
            translators=translators,
            judge=ScriptedTranslator([], settings=setting),
            journal=tmp_path / "generated",
        )
        assert result.values[packet().slots[0].id].text
        assert len(list((tmp_path / "generated" / "audit").glob("*.json"))) == expected_files
        assert all(len(adapter.calls) == expected_calls for adapter in translators)
