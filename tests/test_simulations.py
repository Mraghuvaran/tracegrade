import pytest

from tracegrade import CallableUser, ScriptedUser, Task, run_conversation
from tracegrade.simulations import STOP_MARKER, UserSimulator


def make_task():
    return Task(id="t", input="I want a refund for order 42.")


def test_scripted_user_plays_then_falls_back():
    user = ScriptedUser(["Which order?", "Thanks!"], fallback="Anything else?")
    conversation = []
    assert user.respond(conversation) == "Which order?"
    assert user.respond(conversation) == "Thanks!"
    assert user.respond(conversation) == "Anything else?"


def test_run_conversation_multi_turn():
    replies = iter(["r1", "r2", "r3", "r4"])
    result = run_conversation(
        make_task(),
        agent=lambda conversation: next(replies),
        user=ScriptedUser(["u1", "u2", "u3", "u4"]),
        max_turns=4,
    )
    assert result.turns == 4
    assert result.stopped_by == "max_turns"
    assert result.trajectory.error is None
    assert result.trajectory.final_answer == "r4"
    roles = [step.role for step in result.trajectory.steps]
    assert roles == ["assistant", "user"] * 4
    assert result.trajectory.metadata["max_turns_exceeded"] is True


def test_run_conversation_agent_stop_marker():
    result = run_conversation(
        make_task(),
        agent=lambda conversation: f"All set. {STOP_MARKER}",
        user=ScriptedUser(["x"]),
    )
    assert result.stopped_by == "agent"
    assert result.trajectory.final_answer == "All set."
    assert "max_turns_exceeded" not in result.trajectory.metadata


def test_run_conversation_user_stop_marker():
    result = run_conversation(
        make_task(),
        agent=lambda conversation: "Anything else?",
        user=ScriptedUser([f"No, that's all. {STOP_MARKER}"]),
    )
    assert result.stopped_by == "user"
    assert result.turns == 1


def test_run_conversation_validation_and_errors():
    with pytest.raises(ValueError):
        run_conversation(make_task(), lambda conversation: "x", ScriptedUser([]), max_turns=0)

    def broken(conversation):
        raise RuntimeError("agent exploded")

    result = run_conversation(make_task(), broken, ScriptedUser(["x"]))
    assert result.stopped_by == "error"
    assert result.trajectory.error == "RuntimeError: agent exploded"

    result = run_conversation(
        make_task(),
        lambda conversation: "hi",
        CallableUser(lambda conversation: (_ for _ in ()).throw(ValueError("user exploded"))),
    )
    assert result.stopped_by == "error"
    assert "user exploded" in result.trajectory.error


def test_agent_sees_full_conversation():
    seen = []

    def agent(conversation):
        seen.append(list(conversation))
        return f"reply {len(seen)}"

    run_conversation(make_task(), agent, ScriptedUser(["more", "more"]), max_turns=2)
    assert seen[0] == [{"role": "user", "content": "I want a refund for order 42."}]
    assert seen[1][-2:] == [
        {"role": "assistant", "content": "reply 1"},
        {"role": "user", "content": "more"},
    ]


def test_conversation_result_to_dict():
    result = run_conversation(make_task(), lambda conversation: "done", ScriptedUser(["ok"]), max_turns=1)
    payload = result.to_dict()
    assert payload["turns"] == 1
    assert payload["stopped_by"] == "max_turns"
    assert "trajectory" in payload


def test_protocols():
    assert isinstance(ScriptedUser(["x"]), UserSimulator)
    assert not isinstance(object(), UserSimulator)
    with pytest.raises(TypeError):
        CallableUser("not callable")
