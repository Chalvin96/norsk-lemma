import json
from pathlib import Path


def build_pi_test_reply(root, env, argv, model):
    assert "--no-mcp" in argv and "--no-tools" in argv
    agent = Path(env["PI_CODING_AGENT_DIR"])
    assert (agent / "auth.json").stat().st_mode & 0o777 == 0o600
    assert not list(root.iterdir())

    if model.startswith("openrouter/"):
        config = json.loads((agent / "models.json").read_text())
        override = config["providers"]["openrouter"]["modelOverrides"][model.split("/", 1)[1]]
        params = override["samplingParams"]
        assert params["response_format"]["json_schema"]["strict"] is True
        assert "anyOf" in params["response_format"]["json_schema"]["schema"]
        assert override["reasoning"] is False
    return json.dumps(
        {
            "type": "agent_end",
            "messages": [
                {
                    "role": "assistant",
                    "stopReason": "stop",
                    "content": [{"type": "text", "text": "reply"}],
                    "usage": {"reasoning": 7, "cost": {"total": 0.01}},
                }
            ],
        }
    )


def build_opencode_test_reply(root, env, argv, options):
    assert "--pure" in argv and "--format" in argv
    assert options["input"] == "request"
    assert "OPENCODE_CONFIG" not in env and "OPENCODE_SERVER_PASSWORD" not in env
    assert env["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"
    assert not list(root.iterdir())
    assert env["OPENCODE_TEST_HOME"] == str(root.parent)
    assert env["XDG_CACHE_HOME"] == str(root.parent / "cache-home")
    config = json.loads(env["OPENCODE_CONFIG_CONTENT"])
    assert config["snapshot"] is False
    assert config["permission"] == {"*": "deny"}
    assert config["agent"]["dictionary"]["tools"] == {"*": False}
    assert config["mcp"] == {} and config["plugin"] == []
    return "\n".join(
        json.dumps(e)
        for e in [
            {"type": "text", "part": {"text": "reply"}},
            {
                "type": "step_finish",
                "part": {"reason": "stop", "tokens": {"reasoning": 7}, "cost": 0.01},
            },
        ]
    )


def build_claude_test_reply(content, **fields):
    return json.dumps(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": content,
            "usage": {"input_tokens": 3, "output_tokens": 2},
            "total_cost_usd": 0.01,
            **fields,
        }
    )


def build_test_event_stream(harness, content):
    if harness == "claude":
        return build_claude_test_reply(content)
    if harness == "pi":
        raw = json.dumps(
            {
                "type": "agent_end",
                "messages": [
                    {
                        "role": "assistant",
                        "stopReason": "stop",
                        "content": [{"type": "text", "text": content}],
                        "usage": {},
                    }
                ],
            }
        )
    else:
        raw = "\n".join(
            json.dumps(e)
            for e in [
                {"type": "text", "part": {"text": content}},
                {"type": "step_finish", "part": {"reason": "stop", "tokens": {}, "cost": 0}},
            ]
        )
    return raw
