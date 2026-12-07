from types import SimpleNamespace

import pytest

from tracegrade.agents import ToolLoopAgent, agent, as_trajectory
from tracegrade.models import Task, Trajectory


class FakeFunction:
    def __init__(self, name: str, arguments: str):
        self.name = name
        self.arguments = arguments


class FakeToolCall:
    def __init__(self, call_id: str, name: str, arguments: str):
        self.id = call_id
        self.function = FakeFunction(name, arguments)


class FakeMessage:
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls


def response(content=None, tool_calls=None, prompt=10, completion=5):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=FakeMessage(content, tool_calls))],
        usage=SimpleNamespace(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=prompt + completion,
        ),
    )


class FakeCompletions:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return self.responses.pop(0)


class FakeClient:
    def __init__(self, responses):
        self.chat = SimpleNamespace(completions=FakeCompletions(responses))


def test_as_trajectory_conversions():
    assert as_trajectory("hello").final_answer == "hello"
    assert as_trajectory(None).final_answer == ""
    existing = Trajectory(final_answer="x")
    assert as_trajectory(existing) is existing
    from_dict = as_trajectory({"final_answer": "y", "steps": []})
    assert from_dict.final_answer == "y"
    from_content = as_trajectory({"content": "z"})
    assert from_content.final_answer == "z"
    with pytest.raises(TypeError):
        as_trajectory(42)  # type: ignore[arg-type]


def test_agent_decorator_marks_function():
    @agent
    def my_agent(task):
        return "ok"

    assert my_agent._is_tracegrade_agent
    assert my_agent(Task(id="t")) == "ok"


def test_tool_loop_agent_happy_path():
    client = FakeClient(
        [
            response(tool_calls=[FakeToolCall("call_1", "search", '{"query": "evals"}')]),
            response(content="Here is the answer."),
        ]
    )
    seen = []

    def search(query):
        seen.append(query)
        return {"hits": 2}

    agent_loop = ToolLoopAgent(client, "fake-model", handlers={"search": search})
    trajectory = agent_loop(Task(id="t", input="find evals"))

    assert trajectory.final_answer == "Here is the answer."
    assert trajectory.tool_names == ["search"]
    assert trajectory.tool_calls[0].arguments == {"query": "evals"}
    assert trajectory.tool_calls[0].result == '{"hits": 2}'
    assert seen == ["evals"]
    assert [step.role for step in trajectory.steps] == ["assistant", "tool", "assistant"]
    assert trajectory.usage == {"input_tokens": 20, "output_tokens": 10, "total_tokens": 30}

    second_request = client.chat.completions.requests[1]
    tool_message = second_request["messages"][-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_call_id"] == "call_1"
    assert second_request["messages"][-2]["tool_calls"][0]["function"]["name"] == "search"


def test_tool_loop_agent_handles_tool_errors():
    client = FakeClient(
        [
            response(tool_calls=[FakeToolCall("c1", "explode", "{}")]),
            response(content="recovered"),
        ]
    )

    def explode():
        raise ValueError("kaboom")

    trajectory = ToolLoopAgent(client, "m", handlers={"explode": explode})(
        Task(id="t", input="go")
    )
    tool_step = trajectory.steps[1]
    assert tool_step.content.startswith("Error: ValueError: kaboom")
    assert trajectory.final_answer == "recovered"


def test_tool_loop_agent_missing_handler_and_bad_args():
    client = FakeClient(
        [
            response(tool_calls=[FakeToolCall("c1", "missing", "not-json")]),
            response(content="ok"),
        ]
    )
    trajectory = ToolLoopAgent(client, "m")(Task(id="t", input="go"))
    assert trajectory.tool_calls[0].arguments == {"_raw_arguments": "not-json"}
    assert "no handler registered" in trajectory.steps[1].content


def test_tool_loop_agent_max_steps():
    client = FakeClient(
        [
            response(tool_calls=[FakeToolCall("c1", "search", "{}")]),
            response(tool_calls=[FakeToolCall("c2", "search", "{}")]),
        ]
    )
    trajectory = ToolLoopAgent(client, "m", handlers={"search": lambda: "x"}, max_steps=2)(
        Task(id="t", input="go")
    )
    assert trajectory.metadata["max_steps_exceeded"] is True
    assert len(trajectory.tool_calls) == 2


def test_tool_loop_agent_system_prompt_and_tools():
    client = FakeClient([response(content="done")])
    tools = [{"type": "function", "function": {"name": "search", "parameters": {}}}]
    ToolLoopAgent(client, "m", tools=tools, system_prompt="be brief")(Task(id="t", input="hi"))
    request = client.chat.completions.requests[0]
    assert request["messages"][0] == {"role": "system", "content": "be brief"}
    assert request["tools"] == tools
    assert request["temperature"] == 0.0
