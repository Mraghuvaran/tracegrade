"""Multi-turn evaluation with simulated users (tau-bench style).

Many agent failures only appear across turns: the agent asks the wrong
clarifying question, loses context, or declares success while the user is still
waiting. A user simulator keeps the conversation going so those failures show
up in the trajectory.

The simulator is model-agnostic: any object with ``respond(conversation)``
works, including a scripted user for deterministic tests or an LLM-backed
callable for realistic ones::

    user = CallableUser(lambda convo: my_llm(convo))
    result = run_conversation(task, my_agent, user, max_turns=8)
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from .models import Task, Trajectory

STOP_MARKER = "###STOP###"


@runtime_checkable
class UserSimulator(Protocol):
    """Produces the next user turn from the conversation so far."""

    def respond(self, conversation: list[dict[str, str]]) -> str: ...


@dataclass
class ScriptedUser:
    """Deterministic user: plays a fixed script, then a fallback line."""

    messages: list[str]
    fallback: str = "Thanks, that's all."
    _index: int = field(default=0, repr=False)

    def respond(self, conversation: list[dict[str, str]]) -> str:
        if self._index < len(self.messages):
            message = self.messages[self._index]
            self._index += 1
            return message
        return self.fallback


class CallableUser:
    """Wrap any ``callable(conversation) -> str`` as a user simulator."""

    def __init__(self, fn: Callable[[list[dict[str, str]]], str]):
        if not callable(fn):
            raise TypeError("CallableUser expects a callable")
        self.fn = fn

    def respond(self, conversation: list[dict[str, str]]) -> str:
        return str(self.fn(conversation))


AgentReply = Callable[[list[dict[str, str]]], str]


@dataclass
class ConversationResult:
    """Recorded multi-turn conversation."""

    trajectory: Trajectory
    turns: int = 0
    stopped_by: str | None = None  # agent | user | max_turns | error
    conversation: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trajectory": self.trajectory.to_dict(),
            "turns": self.turns,
            "stopped_by": self.stopped_by,
        }


def run_conversation(
    task: Task,
    agent: AgentReply,
    user: UserSimulator,
    *,
    max_turns: int = 6,
    stop_marker: str = STOP_MARKER,
) -> ConversationResult:
    """Alternate agent and simulated-user turns until someone stops.

    The agent receives the full conversation (task messages plus every turn so
    far) and returns its next message. Stop markers are stripped from the
    recorded final answer but kept in the conversation for inspection.
    """
    if max_turns < 1:
        raise ValueError("max_turns must be >= 1")
    conversation = task.messages()
    trajectory = Trajectory(metadata={"simulated_user": True})
    stopped_by: str | None = None
    turns = 0

    try:
        for _turn in range(max_turns):
            turns += 1
            reply = str(agent(list(conversation)))
            trajectory.add_step(role="assistant", content=reply)
            conversation.append({"role": "assistant", "content": reply})
            if stop_marker in reply:
                stopped_by = "agent"
                break

            user_reply = str(user.respond(list(conversation)))
            trajectory.add_step(role="user", content=user_reply)
            conversation.append({"role": "user", "content": user_reply})
            if stop_marker in user_reply:
                stopped_by = "user"
                break
        else:
            stopped_by = "max_turns"
    except Exception as exc:  # noqa: BLE001 - eval failures are data
        trajectory.error = f"{type(exc).__name__}: {exc}"
        stopped_by = "error"

    assistant_turns = [step.content for step in trajectory.steps if step.role == "assistant"]
    final = assistant_turns[-1] if assistant_turns else ""
    trajectory.final_answer = final.replace(stop_marker, "").strip()
    trajectory.metadata.update({"turns": turns, "stopped_by": stopped_by})
    if stopped_by == "max_turns":
        trajectory.metadata["max_turns_exceeded"] = True
    return ConversationResult(
        trajectory=trajectory,
        turns=turns,
        stopped_by=stopped_by,
        conversation=conversation,
    )
