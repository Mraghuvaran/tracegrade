"""Agent adapters.

An "agent" is just a callable ``(Task) -> Trajectory | str``. Wrap any framework
(LangGraph, smolagents, AutoGen, your own loop) in a function and Tracegrade can
evaluate it. A minimal OpenAI-compatible tool loop is included for convenience.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .models import Step, Task, ToolCall, Trajectory

AgentOutput = Trajectory | str | dict[str, Any] | None
Agent = Callable[[Task], AgentOutput]


def as_trajectory(output: AgentOutput) -> Trajectory:
    """Normalize whatever an agent returned into a Trajectory."""
    if isinstance(output, Trajectory):
        return output
    if output is None:
        return Trajectory(final_answer="")
    if isinstance(output, str):
        return Trajectory(
            final_answer=output,
            steps=[Step(role="assistant", content=output)],
        )
    if isinstance(output, dict):
        if "steps" in output or "final_answer" in output:
            return Trajectory.from_dict(output)
        if "content" in output:
            content = str(output["content"])
            return Trajectory(final_answer=content, steps=[Step(role="assistant", content=content)])
    raise TypeError(
        f"agent returned unsupported type {type(output).__name__}; "
        "expected Trajectory, str, dict or None"
    )


def agent(fn: Callable[[Task], AgentOutput]) -> Callable[[Task], AgentOutput]:
    """Mark a function as an agent (a light documentation decorator)."""

    fn._is_tracegrade_agent = True  # type: ignore[attr-defined]
    return fn


def _accumulate_usage(usage: dict[str, int], raw: Any) -> None:
    if raw is None:
        return
    mapping = {
        "prompt_tokens": "input_tokens",
        "completion_tokens": "output_tokens",
        "total_tokens": "total_tokens",
    }
    for source, target in mapping.items():
        value = raw.get(source) if isinstance(raw, dict) else getattr(raw, source, None)
        if isinstance(value, int):
            usage[target] = usage.get(target, 0) + value


class ToolLoopAgent:
    """A minimal OpenAI-compatible chat + tool-calling loop.

    ``client`` is an ``openai.OpenAI``-style client (anything exposing
    ``client.chat.completions.create``). ``tools`` are OpenAI tool schemas and
    ``handlers`` maps tool names to callables taking keyword arguments.
    """

    def __init__(
        self,
        client: Any,
        model: str,
        tools: list[dict[str, Any]] | None = None,
        handlers: dict[str, Callable[..., Any]] | None = None,
        system_prompt: str | None = None,
        max_steps: int = 12,
        temperature: float = 0.0,
    ):
        self.client = client
        self.model = model
        self.tools = list(tools or [])
        self.handlers = dict(handlers or {})
        self.system_prompt = system_prompt
        self.max_steps = max_steps
        self.temperature = temperature

    def _create(self, messages: list[dict[str, Any]]) -> Any:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
        }
        if self.tools:
            kwargs["tools"] = self.tools
        return self.client.chat.completions.create(**kwargs)

    def __call__(self, task: Task) -> Trajectory:
        messages: list[dict[str, Any]] = []
        if self.system_prompt:
            messages.append({"role": "system", "content": self.system_prompt})
        messages.extend(task.messages())

        trajectory = Trajectory()
        for _ in range(self.max_steps):
            response = self._create(messages)
            _accumulate_usage(trajectory.usage, getattr(response, "usage", None))
            message = response.choices[0].message
            content = getattr(message, "content", None) or ""
            raw_calls = list(getattr(message, "tool_calls", None) or [])

            calls: list[ToolCall] = []
            for raw in raw_calls:
                function = raw.function
                try:
                    arguments = json.loads(function.arguments or "{}")
                except json.JSONDecodeError:
                    arguments = {"_raw_arguments": function.arguments}
                if not isinstance(arguments, dict):
                    arguments = {"value": arguments}
                calls.append(
                    ToolCall(
                        name=function.name,
                        arguments=arguments,
                        id=str(getattr(raw, "id", "") or ""),
                    )
                )
            trajectory.steps.append(Step(role="assistant", content=content, tool_calls=calls))

            if not calls:
                trajectory.final_answer = content
                return trajectory

            messages.append(
                {
                    "role": "assistant",
                    "content": content,
                    "tool_calls": [
                        {
                            "id": call.id or f"call_{index}",
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": json.dumps(call.arguments),
                            },
                        }
                        for index, call in enumerate(calls)
                    ],
                }
            )
            for index, call in enumerate(calls):
                handler = self.handlers.get(call.name)
                try:
                    if handler is None:
                        raise KeyError(f"no handler registered for tool {call.name!r}")
                    result = handler(**call.arguments)
                except Exception as exc:  # noqa: BLE001 - tool errors go back to the model
                    result = f"Error: {type(exc).__name__}: {exc}"
                text = result if isinstance(result, str) else json.dumps(result, default=str)
                call.result = text
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id or f"call_{index}",
                        "content": text,
                    }
                )
                trajectory.steps.append(
                    Step(
                        role="tool",
                        content=text,
                        metadata={"tool": call.name, "tool_call_id": call.id},
                    )
                )

        trajectory.metadata["max_steps_exceeded"] = True
        trajectory.final_answer = trajectory.steps[-1].content if trajectory.steps else ""
        return trajectory
