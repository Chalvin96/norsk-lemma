"""Recurring label coverage and receipt-bearing panel approval."""

import json

import pytest

from norsk_lexicon.application.operations.approve_qualifiers import generate
from norsk_lexicon.domain.panel.qualifiers import candidate
from norsk_lexicon.domain.panel.roles import RoleSettings
from tests.source_fixtures import write_published_source


@pytest.mark.parametrize(
    "content", ["om $ $: en ting", "i $ entall: en ting", "om eldre forhold: en ting"]
)
def test_candidate_given_partial_or_plain_label_expect_whole_prefix(content):
    items = [{"type_": "entity", "id": "eldre"}, {"type_": "entity", "id": "forh"}]
    found = candidate(content, items)
    assert found is not None
    assert found[0] == content.partition(":")[0] + ":"


@pytest.mark.parametrize(
    "content,items",
    [
        ("Se: $", []),
        ("om $: ting", [{"type_": "article_ref", "article_id": 1}]),
        ("1. $: ting", [{"type_": "grammar", "id": "ent"}]),
    ],
)
def test_candidate_given_lookup_reference_or_number_expect_prose(content, items):
    assert candidate(content, items) is None


def test_generate_given_recurring_plain_label_expect_samples_and_counts(tmp_path):
    articles = tmp_path / "articles"
    articles.mkdir()
    for aid in (1, 2):
        raw = {
            "article_id": aid,
            "lemmas": [{"lemma": "ord"}],
            "body": {
                "definitions": [
                    {
                        "type_": "definition",
                        "elements": [{"type_": "explanation", "content": "om eldre forhold: ting"}],
                    }
                ]
            },
        }
        write_published_source(articles / f"{aid}.json", json.dumps(raw))
    output = tmp_path / "labels.json"
    generate(articles, output)
    rows = json.loads(output.read_text())
    assert len(rows) == 1
    assert rows[0]["occurrences"] == 2
    assert rows[0]["english"] is None


@pytest.fixture
def panel_calls(monkeypatch):
    from norsk_lexicon.clients.llm.base import TransportReply
    from norsk_lexicon.clients.llm.pi.transport import PiTranslator
    from norsk_lexicon.domain.panel.roles import PanelOptions, RoleSettings

    judge = RoleSettings("pi", "mistral/mistral-medium-3.5", "default", retries=0)
    panel = PanelOptions(
        translator_a=RoleSettings("pi", "openai-codex/gpt-6.1-sol", "low", retries=0),
        translator_b=RoleSettings("pi", "zai/glm-5.3", "default", retries=0),
        judge=judge,
        label_judge=judge,
    )
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.load_roles", lambda: panel
    )
    monkeypatch.setattr("norsk_lexicon.domain.panel.roles.load_roles", lambda: panel)
    calls = []

    def request(self, prompt, schema):
        calls.append(self.settings.model)
        content = build_panel_content(prompt, self.settings.model)
        return TransportReply(content, {}, content)

    monkeypatch.setattr(PiTranslator, "request", request)
    return calls


def build_panel_content(prompt, model):
    from norsk_lexicon.formats.json import canonical

    if "Rows: " in prompt:
        rows = json.loads(prompt.split("\nRows: ")[1].split("\nErrors: ")[0])
        rows = [row for article in rows["articles"] for row in article["rows"]]
        content = canonical(
            {
                "rows": [
                    {
                        "id": r["id"],
                        "choice": "x",
                        "severity": {"x": "correct", "y": "minor"},
                        "reason": "faithful label",
                    }
                    for r in rows
                ]
            }
        )
    else:
        rows = json.loads(prompt.split("\nLabels: ")[1].split("\nErrors: ")[0])
        content = canonical(
            {
                "slots": [
                    {
                        "id": r["id"],
                        "en": "historical:"
                        if r["phrase"] == "om eldre forhold:"
                        else ("obsolete:" if model == "openai-codex/gpt-6.1-sol" else "archaic:"),
                        "reason": None,
                    }
                    for r in rows
                ]
            }
        )
    return content


def build_labels(*phrases):
    return [
        {
            "phrase": phrase,
            "concept_ids": [],
            "frame": phrase,
            "occurrences": 2,
            "english": None,
            "samples": [{"article_id": 1, "definition": phrase + " ting"}],
        }
        for phrase in phrases
    ]


def test_approval_given_agreement_disagreement_and_resume_expect_receipts(
    tmp_path, monkeypatch, panel_calls
):
    from norsk_lexicon.application.operations.approve_qualifiers import approve_labels

    labels = build_labels("om eldre forhold:", "foreldet:")
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.collect_labels", lambda _: labels
    )
    output, evidence = tmp_path / "table.json", tmp_path / "labels.json"
    result = approve_labels(tmp_path, output, tmp_path / "journal", evidence)
    assert result == {"labels": 2, "approved": 2, "pending": 0}
    rows = json.loads(evidence.read_text())
    assert rows[0]["approved"] == "historical:"
    assert rows[1]["judge"]["choice"] in ("x", "y")
    assert all(row["provenance"]["receipts"] for row in json.loads(output.read_text()))
    assert len(panel_calls) == 3
    approve_labels(tmp_path, output, tmp_path / "journal", evidence)
    assert len(panel_calls) == 3


def test_approval_given_quota_expect_completed_calls_replay_on_resume(
    tmp_path, monkeypatch, panel_calls
):
    from norsk_lexicon.application.operations.approve_qualifiers import approve_labels
    from norsk_lexicon.clients.llm.base import TranslatorError
    from norsk_lexicon.clients.llm.pi.transport import PiTranslator

    labels = build_labels("om eldre forhold:")
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.collect_labels", lambda _: labels
    )
    request = PiTranslator.request
    is_limited = True

    def request_with_quota(self, prompt, membership):
        if self.settings.model == "zai/glm-5.3" and is_limited:
            raise TranslatorError("provider_quota", "usage_limit_reached")
        return request(self, prompt, membership)

    monkeypatch.setattr(PiTranslator, "request", request_with_quota)
    args = (tmp_path, tmp_path / "table.json", tmp_path / "journal", tmp_path / "labels.json")
    original = b'[ {"english": "previous:"} ]\n'
    args[1].write_bytes(original)
    with pytest.raises(TranslatorError, match="provider_quota"):
        approve_labels(*args)
    assert args[1].read_bytes() == original
    is_limited = False
    assert approve_labels(*args)["approved"] == 1
    assert panel_calls == ["openai-codex/gpt-6.1-sol", "zai/glm-5.3"]


@pytest.mark.parametrize("interruption", ["quota", "interrupt"])
def test_approval_given_interrupted_second_batch_preserves_files_and_replays(
    tmp_path, monkeypatch, panel_calls, interruption
):
    import norsk_lexicon.application.operations.approve_qualifiers as approval
    from norsk_lexicon.clients.llm.base import TranslatorError
    from norsk_lexicon.clients.llm.pi.transport import PiTranslator

    articles = tmp_path / "articles"
    articles.mkdir()
    for aid in (1, 2):
        raw = {
            "article_id": aid,
            "lemmas": [{"lemma": "ord"}],
            "body": {
                "definitions": [
                    {
                        "type_": "definition",
                        "elements": [
                            {"type_": "explanation", "content": phrase + " ting"}
                            for phrase in ("foreldet:", "om eldre forhold:")
                        ],
                    }
                ]
            },
        }
        write_published_source(articles / f"{aid}.json", json.dumps(raw))
    monkeypatch.setattr(approval, "K_LABEL_BATCH_SIZE", 1)
    output, evidence = tmp_path / "table.json", tmp_path / "evidence.json"
    output.write_bytes(b"previous table\n")
    evidence.write_bytes(b"previous evidence\n")
    request = PiTranslator.request
    stopped = True

    def interrupt_second_batch(self, prompt, schema):
        if (
            stopped
            and "\nLabels: " in prompt
            and "om eldre forhold:" in prompt.split("\nLabels: ")[1]
        ):
            if interruption == "quota":
                raise TranslatorError("provider_quota", "usage_limit_reached")
            raise KeyboardInterrupt()
        return request(self, prompt, schema)

    monkeypatch.setattr(PiTranslator, "request", interrupt_second_batch)
    args = (articles, output, tmp_path / "journal", evidence)
    with pytest.raises(TranslatorError if interruption == "quota" else KeyboardInterrupt):
        approval.approve_labels(*args)
    assert output.read_bytes() == b"previous table\n"
    assert evidence.read_bytes() == b"previous evidence\n"
    assert panel_calls == ["openai-codex/gpt-6.1-sol", "zai/glm-5.3", "mistral/mistral-medium-3.5"]
    stopped = False
    assert approval.approve_labels(*args) == {"labels": 2, "approved": 2, "pending": 0}
    assert panel_calls == [
        "openai-codex/gpt-6.1-sol",
        "zai/glm-5.3",
        "mistral/mistral-medium-3.5",
        "openai-codex/gpt-6.1-sol",
        "zai/glm-5.3",
    ]
    assert all(row["english"] for row in json.loads(output.read_text()))
    assert all(row["approved"] for row in json.loads(evidence.read_text()))


def test_packet_given_label_receipts_expect_only_approved_policy_in_prompt(monkeypatch):
    from pathlib import Path

    from norsk_lexicon.domain.panel.packets import build_packet

    raw = json.loads(Path("tests/testdata/generation/sources/112001.json").read_text())
    table = [
        {
            "phrase": "i fysikk:",
            "concept_ids": ["fys"],
            "frame": "$:",
            "english": "in physics:",
            "provenance": {"reason": "UNAPPROVED_ALTERNATIVE", "model": "hidden-translator"},
            "future_metadata": "PRIVATE_REVIEW_METADATA",
        }
    ]
    monkeypatch.setattr(
        "norsk_lexicon.domain.panel.qualifiers.keys",
        lambda: frozenset({("i fysikk:", ("fys",), "$:")}),
    )
    packet = build_packet(raw, lambda _: None, table=table)
    assert "UNAPPROVED_ALTERNATIVE" not in packet.json
    assert "hidden-translator" not in packet.json
    assert "PRIVATE_REVIEW_METADATA" not in packet.json
    assert "in physics:" in packet.json


def test_approval_given_partial_judge_retry_expect_only_receipts_containing_label(
    tmp_path, monkeypatch, panel_calls
):
    from norsk_lexicon.application.operations.approve_qualifiers import approve_labels

    labels = build_labels("foreldet:", "nå sjelden:")
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.collect_labels", lambda _: labels
    )
    build_content = build_panel_content

    def build_partial_content(prompt, model):
        content = json.loads(build_content(prompt, model))
        if "rows" in content and len(content["rows"]) == 2:
            content["rows"].pop()
        return json.dumps(content)

    monkeypatch.setattr(__name__ + ".build_panel_content", build_partial_content)
    output, evidence = tmp_path / "table.json", tmp_path / "labels.json"
    approve_labels(tmp_path, output, tmp_path / "journal", evidence)
    reviews = json.loads(evidence.read_text())
    rows = json.loads(output.read_text())
    assert [len(row["provenance"]["judge_receipts"]) for row in rows] == [1, 2]
    for ordinal, review in enumerate(reviews):
        assert all(
            ordinal in receipt["batch_membership"]
            for receipt in review["provenance"]["judge_receipts"]
        )


@pytest.fixture(autouse=True)
def empty_reviews(tmp_path, monkeypatch):
    path = tmp_path / "reviews.json"
    path.write_text("[]")
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.K_REVIEWS", path, raising=False
    )
    return path


def test_approval_given_review_expect_override_and_panel_receipts(
    tmp_path, monkeypatch, panel_calls, empty_reviews
):
    from norsk_lexicon.application.operations.approve_qualifiers import approve_labels

    labels = build_labels("foreldet:")
    correction = {
        "phrase": "foreldet:",
        "concept_ids": [],
        "frame": "foreldet:",
        "english": "dated:",
        "reviewer": "independent reviewer",
        "reason": "review correction",
    }
    empty_reviews.write_text(json.dumps([correction]))
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.collect_labels", lambda _: labels
    )
    output, evidence = tmp_path / "table.json", tmp_path / "labels.json"
    args = (tmp_path, output, tmp_path / "journal", evidence)
    approve_labels(*args)
    row = json.loads(output.read_text())[0]
    review = json.loads(evidence.read_text())[0]
    assert row["english"] == review["approved"] == "dated:"
    assert row["provenance"]["decision"] == "reviewed"
    assert row["provenance"]["review"] == correction
    assert row["provenance"]["receipts"]
    assert row["provenance"]["judge_receipts"]
    assert review["A"] and review["B"] and review["judge"]
    approve_labels(*args)
    assert json.loads(output.read_text())[0] == row
    assert len(panel_calls) == 3


def test_approval_given_unknown_review_key_expect_error_before_write(
    tmp_path, monkeypatch, panel_calls, empty_reviews
):
    from norsk_lexicon.application.operations.approve_qualifiers import approve_labels

    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.collect_labels", lambda _: []
    )
    empty_reviews.write_text(
        json.dumps(
            [
                {
                    "phrase": "missing:",
                    "concept_ids": [],
                    "frame": "missing:",
                    "english": "missing:",
                    "reviewer": "reviewer",
                    "reason": "correction",
                }
            ]
        )
    )
    output = tmp_path / "table.json"
    output.write_text("preserved")
    with pytest.raises(ValueError, match="inventory"):
        approve_labels(tmp_path, output, tmp_path / "journal", tmp_path / "labels.json")
    assert output.read_text() == "preserved"
    assert panel_calls == []


def test_generate_cli_given_no_output_expect_error(tmp_path, monkeypatch):
    from norsk_lexicon.cli.main import main

    monkeypatch.setattr(
        "sys.argv", ["lexicon", "qualifiers", "generate", "--articles-dir", str(tmp_path)]
    )
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


@pytest.mark.parametrize("is_overridden", [False, True])
def test_approve_cli_given_panel_options_expect_forwarded_settings(
    tmp_path, monkeypatch, is_overridden
):
    from norsk_lexicon.cli.main import main
    from norsk_lexicon.domain.panel.roles import load_roles

    overrides = {
        "translator-a": ("openai-codex/gpt-6.1-terra", "medium"),
        "translator-b": ("zai/glm-5.3", "high"),
        "judge": ("mistral/mistral-medium-3.5", "default"),
    }
    received = []
    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.approve_labels",
        lambda *args, **kwargs: received.append(kwargs) or {},
    )
    argv = [
        "lexicon",
        "qualifiers",
        "approve",
        "--articles-dir",
        str(tmp_path),
        "--journal",
        str(tmp_path),
        "--evidence",
        str(tmp_path / "labels.json"),
    ]
    if is_overridden:
        for role, (model, reasoning) in overrides.items():
            argv.extend(
                [
                    f"--{role}-harness",
                    "pi",
                    f"--{role}-model",
                    model,
                    f"--{role}-reasoning",
                    reasoning,
                ]
            )
    monkeypatch.setattr("sys.argv", argv)
    main()
    panel = received[0]["panel"]
    if not is_overridden:
        assert panel == load_roles()
        return
    for role, settings in overrides.items():
        effective = getattr(panel, role.replace("-", "_"))
        assert (effective.model, effective.reasoning) == settings


def test_request_labels_given_batch_expect_prompt_built_once(tmp_path, monkeypatch, panel_calls):
    import norsk_lexicon.application.operations.approve_qualifiers as approval
    from norsk_lexicon.clients.llm.pi.transport import PiTranslator
    from norsk_lexicon.domain.panel.judge import JudgeBatch
    from norsk_lexicon.formats.json import canonical, digest

    label = build_labels("om eldre forhold:")[0]
    batch = (JudgeBatch(0, canonical({**label, "id": digest(label)})),)
    import norsk_lexicon.workflow.replay as replay

    original = replay.build_label_prompt
    prompts = []

    def build_once(*args):
        prompts.append(args)
        return original(*args)

    monkeypatch.setattr(replay, "build_label_prompt", build_once)
    _, receipts = approval.request_labels(
        batch,
        PiTranslator(RoleSettings("pi", "openai-codex/gpt-6.1-terra", "high", retries=0)),
        journal=tmp_path,
        role="A",
    )
    assert len(prompts) == 1
    assert all(r["prompt_version"] == "label-2" for rows in receipts.values() for r in rows)


@pytest.mark.parametrize("policy", ["body", "label"])
def test_label_judge_given_changed_policy_expect_only_label_policy_affects_request(
    tmp_path, monkeypatch, panel_calls, policy
):
    import norsk_lexicon.application.operations.approve_qualifiers as approval
    import norsk_lexicon.domain.panel.judge as judge
    import norsk_lexicon.domain.panel.policy as generation_policy
    from norsk_lexicon.clients.llm.pi.transport import PiTranslator

    labels = build_labels("foreldet:")
    monkeypatch.setattr(approval, "collect_labels", lambda _: labels)
    request = PiTranslator.request
    prompts = []

    def capture_request(self, prompt, membership):
        if "\nRows: " in prompt:
            prompts.append(prompt)
        return request(self, prompt, membership)

    monkeypatch.setattr(PiTranslator, "request", capture_request)
    args = (tmp_path, tmp_path / "table.json", tmp_path / "journal", tmp_path / "labels.json")
    approval.approve_labels(*args)
    if policy == "body":
        changed = generation_policy.K_POLICY + "\nChanged body policy."
        monkeypatch.setattr(generation_policy, "K_POLICY", changed)
        monkeypatch.setattr(judge, "K_POLICY", changed, raising=False)
    else:
        monkeypatch.setattr(
            approval, "K_LABEL_POLICY", approval.K_LABEL_POLICY + "\nChanged label policy."
        )
    approval.approve_labels(*args)
    if policy == "body":
        assert len(prompts) == 1
    else:
        assert len(prompts) == 2
        assert prompts[0] != prompts[1]
        assert prompts[1].count(approval.K_LABEL_POLICY) == 1
    assert generation_policy.K_POLICY not in prompts[-1]
    rows = json.loads(prompts[-1].split("\nRows: ")[1].split("\nErrors: ")[0])
    assert all("label_policy" not in article["context"] for article in rows["articles"])


@pytest.mark.parametrize("change", ["model", "effort"])
def test_approval_given_changed_b_settings_expect_only_b_call_repeated(
    tmp_path, monkeypatch, panel_calls, change
):
    from dataclasses import replace

    from norsk_lexicon.application.operations.approve_qualifiers import approve_labels
    from norsk_lexicon.domain.panel.roles import RoleSettings, load_roles

    monkeypatch.setattr(
        "norsk_lexicon.application.operations.approve_qualifiers.collect_labels",
        lambda _: build_labels("om eldre forhold:"),
    )
    args = (tmp_path, tmp_path / "table.json", tmp_path / "journal", tmp_path / "labels.json")
    approve_labels(*args)
    b = RoleSettings("pi", "zai/glm-5.3", "default", retries=0)
    b = replace(
        b,
        **(
            {"model": "opencode-go/deepseek-v4-pro"} if change == "model" else {"reasoning": "high"}
        ),
    )
    panel = replace(load_roles(), translator_b=b)
    approve_labels(*args, panel=panel)
    approve_labels(*args, panel=panel)
    assert len(panel_calls) == 3
    assert panel_calls[0:2] == ["openai-codex/gpt-6.1-sol", "zai/glm-5.3"]
    assert panel_calls[-1] == (
        "opencode-go/deepseek-v4-pro" if change == "model" else "zai/glm-5.3"
    )
