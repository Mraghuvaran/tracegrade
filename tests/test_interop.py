import pytest

from tracegrade.interop import steps_summary, trajectory_from_langsmith, trajectory_from_otel

OTLP = {
    "resourceSpans": [
        {
            "scopeSpans": [
                {
                    "spans": [
                        {
                            "traceId": "abc123",
                            "spanId": "1",
                            "name": "chat gpt-4o",
                            "startTimeUnixNano": "100",
                            "attributes": [
                                {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
                                {"key": "gen_ai.request.model", "value": {"stringValue": "gpt-4o"}},
                                {"key": "gen_ai.usage.input_tokens", "value": {"intValue": "10"}},
                                {"key": "gen_ai.usage.output_tokens", "value": {"intValue": "5"}},
                                {
                                    "key": "gen_ai.output.messages",
                                    "value": {"stringValue": "I will check the weather."},
                                },
                            ],
                        },
                        {
                            "traceId": "abc123",
                            "spanId": "2",
                            "name": "execute_tool get_weather",
                            "startTimeUnixNano": "200",
                            "attributes": [
                                {
                                    "key": "gen_ai.operation.name",
                                    "value": {"stringValue": "execute_tool"},
                                },
                                {"key": "gen_ai.tool.name", "value": {"stringValue": "get_weather"}},
                                {"key": "gen_ai.tool.call.id", "value": {"stringValue": "call_1"}},
                                {
                                    "key": "gen_ai.tool.call.result",
                                    "value": {"stringValue": "Sunny, 21C"},
                                },
                            ],
                        },
                        {
                            "traceId": "abc123",
                            "spanId": "3",
                            "name": "chat gpt-4o",
                            "startTimeUnixNano": "300",
                            "attributes": [
                                {"key": "gen_ai.operation.name", "value": {"stringValue": "chat"}},
                                {
                                    "key": "gen_ai.output.messages",
                                    "value": {"stringValue": "It is sunny and 21C in Paris."},
                                },
                            ],
                        },
                    ]
                }
            ]
        }
    ]
}


def test_otel_otlp_payload():
    trajectory = trajectory_from_otel(OTLP)
    assert [step.role for step in trajectory.steps] == ["assistant", "tool", "assistant"]
    assert trajectory.steps[0].metadata["model"] == "gpt-4o"
    assert trajectory.steps[1].metadata["tool_name"] == "get_weather"
    assert trajectory.steps[1].metadata["tool_call_id"] == "call_1"
    assert trajectory.steps[1].content == "Sunny, 21C"
    assert trajectory.final_answer == "It is sunny and 21C in Paris."
    assert trajectory.usage == {"input_tokens": 10, "output_tokens": 5}
    assert trajectory.metadata == {"source": "otel", "spans": 3, "trace_id": "abc123"}
    assert trajectory.error is None


def test_otel_flat_spans_with_tool_calls():
    spans = [
        {
            "name": "chat",
            "attributes": {
                "gen_ai.operation.name": "chat",
                "gen_ai.output.messages": [
                    {
                        "role": "assistant",
                        "content": "Checking.",
                        "tool_calls": [
                            {
                                "id": "c1",
                                "function": {
                                    "name": "get_weather",
                                    "arguments": '{"city": "Paris"}',
                                },
                            }
                        ],
                    }
                ],
            },
        }
    ]
    trajectory = trajectory_from_otel(spans)
    assert trajectory.tool_names == ["get_weather"]
    assert trajectory.tool_calls[0].arguments == {"city": "Paris"}
    assert trajectory.tool_calls[0].id == "c1"
    assert trajectory.steps[0].content == "Checking."


def test_otel_error_status_and_sorting():
    payload = {
        "spans": [
            {
                "name": "late",
                "startTimeUnixNano": "50",
                "attributes": {"gen_ai.output.messages": "second"},
            },
            {
                "name": "early",
                "startTimeUnixNano": "10",
                "attributes": {"gen_ai.output.messages": "first"},
                "status": {"code": "ERROR", "message": "boom"},
            },
        ]
    }
    trajectory = trajectory_from_otel(payload)
    assert [step.content for step in trajectory.steps] == ["first", "second"]
    assert trajectory.error == "boom"


def test_otel_rejects_unknown_payload():
    with pytest.raises(ValueError):
        trajectory_from_otel({"foo": 1})
    with pytest.raises(ValueError):
        trajectory_from_otel(42)


LANGSMITH = {
    "id": "run-1",
    "name": "agent",
    "run_type": "chain",
    "inputs": {"question": "weather in Paris?"},
    "outputs": {},
    "child_runs": [
        {
            "name": "ChatOpenAI",
            "run_type": "llm",
            "outputs": {
                "content": "Checking the weather.",
                "tool_calls": [{"name": "get_weather", "args": {"city": "Paris"}, "id": "c1"}],
            },
            "extra": {"metadata": {"input_tokens": 12, "output_tokens": 7}},
        },
        {
            "name": "get_weather",
            "run_type": "tool",
            "inputs": {"city": "Paris"},
            "outputs": {"output": "Sunny, 21C"},
        },
        {
            "name": "ChatOpenAI",
            "run_type": "llm",
            "outputs": {"output": "It is sunny and 21C in Paris."},
        },
    ],
}


def test_langsmith_run_tree():
    trajectory = trajectory_from_langsmith(LANGSMITH)
    assert [step.role for step in trajectory.steps] == ["assistant", "tool", "assistant"]
    assert trajectory.tool_names == ["get_weather"]
    assert trajectory.tool_calls[0].arguments == {"city": "Paris"}
    assert trajectory.steps[1].metadata == {"tool_name": "get_weather", "arguments": {"city": "Paris"}}
    assert trajectory.final_answer == "It is sunny and 21C in Paris."
    assert trajectory.usage == {"input_tokens": 12, "output_tokens": 7}
    assert trajectory.metadata["run_id"] == "run-1"


def test_langsmith_error_and_invalid():
    run = {
        "id": "r2",
        "name": "agent",
        "run_type": "chain",
        "child_runs": [
            {"name": "tool", "run_type": "tool", "outputs": "x", "error": "tool failed"}
        ],
    }
    trajectory = trajectory_from_langsmith(run)
    assert trajectory.error == "tool failed"

    with pytest.raises(ValueError):
        trajectory_from_langsmith({"foo": 1})
    with pytest.raises(ValueError):
        trajectory_from_langsmith([])


def test_steps_summary():
    trajectory = trajectory_from_otel(OTLP)
    assert "assistant:" in steps_summary(trajectory)
    assert "tool:" in steps_summary(trajectory)
