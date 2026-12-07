import sys

import pytest

from tracegrade import Observation, SubprocessEnvironment, Task, run_environment


class Counter:
    """Three-step environment that rewards each step."""

    def __init__(self):
        self.value = 0
        self.closed = False

    def reset(self, task):
        self.value = 0
        return Observation("count is 0")

    def step(self, action):
        self.value += 1
        return Observation(
            f"count is {self.value}", reward=1.0, done=self.value >= 3, info={"action": action}
        )

    def close(self):
        self.closed = True


def test_run_environment_records_episode():
    counter = Counter()
    actions = iter(["inc", "inc", "inc", "inc"])
    result = run_environment(
        Task(id="t", input="count to three"),
        counter,
        lambda observation, history: next(actions),
    )
    assert counter.closed
    assert result.total_reward == 3.0
    assert result.rewards == [1.0, 1.0, 1.0]
    trajectory = result.trajectory
    assert trajectory.error is None
    assert [step.role for step in trajectory.steps] == ["assistant", "tool"] * 3
    assert trajectory.tool_names == []  # environment actions are not tool calls
    assert trajectory.metadata["environment"] == "environment"
    assert "max_steps_exceeded" not in trajectory.metadata
    assert trajectory.final_answer == "count is 3"
    assert result.to_dict()["total_reward"] == 3.0


def test_run_environment_policy_sees_observation_and_history():
    seen = {}

    def policy(observation, history):
        seen["observation"] = observation.text
        seen["history"] = list(history)
        return "inc"

    run_environment(Task(id="t", input="q"), Counter(), policy, max_steps=1)
    assert seen["observation"] == "count is 0"
    assert seen["history"] == [{"role": "user", "content": "count is 0"}]


def test_run_environment_max_steps():
    result = run_environment(Task(id="t", input="q"), Counter(), lambda obs, hist: "inc", max_steps=2)
    assert result.trajectory.metadata["max_steps_exceeded"] is True
    assert result.total_reward == 2.0


def test_run_environment_records_errors_and_closes():
    counter = Counter()

    def policy(observation, history):
        raise RuntimeError("policy exploded")

    result = run_environment(Task(id="t", input="q"), counter, policy)
    assert counter.closed
    assert result.trajectory.error == "RuntimeError: policy exploded"


def test_run_environment_closes_even_if_close_raises():
    class BadClose(Counter):
        def close(self):
            raise OSError("close failed")

    result = run_environment(Task(id="t", input="q"), BadClose(), lambda obs, hist: "inc", max_steps=1)
    assert result.trajectory.error is None
    assert result.total_reward == 1.0


def test_observation_from_payload():
    assert Observation.from_payload("hello").text == "hello"
    obs = Observation.from_payload({"observation": "x", "done": True, "reward": 0.5, "info": {"a": 1}})
    assert obs == Observation("x", True, 0.5, {"a": 1})
    given = Observation("y")
    assert Observation.from_payload(given) is given
    assert Observation.from_payload(42).text == "42"


CHILD = r"""
import json, sys
for line in sys.stdin:
    req = json.loads(line)
    if req["type"] == "reset":
        print(json.dumps({"observation": "ready: " + req["task"]["id"], "done": False}))
    else:
        action = req["action"]
        done = action == "finish"
        print(json.dumps({"observation": "did " + action, "done": done, "reward": 1.0}))
        if done:
            break
sys.stdout.flush()
"""


def test_subprocess_environment_roundtrip():
    env = SubprocessEnvironment([sys.executable, "-u", "-c", CHILD], timeout_s=20)
    try:
        result = run_environment(
            Task(id="sp", input="do it"),
            env,
            lambda obs, hist: "finish" if "did" in obs.text else "work",
            max_steps=5,
        )
    finally:
        env.close()
    assert result.trajectory.error is None
    assert result.total_reward == 2.0
    assert result.trajectory.final_answer == "did finish"


def test_subprocess_environment_errors():
    env = SubprocessEnvironment([sys.executable, "-u", "-c", "import sys; sys.exit(3)"], timeout_s=20)
    try:
        with pytest.raises(RuntimeError):
            env.reset(Task(id="t", input="q"))
    finally:
        env.close()

    slow = SubprocessEnvironment(
        [sys.executable, "-u", "-c", "import time; time.sleep(30)"], timeout_s=0.5
    )
    try:
        with pytest.raises(TimeoutError):
            slow.reset(Task(id="t", input="q"))
    finally:
        slow.close()


def test_subprocess_environment_close_is_idempotent():
    env = SubprocessEnvironment([sys.executable, "-u", "-c", CHILD])
    env.reset(Task(id="t", input="q"))
    env.close()
    env.close()  # must not raise


def test_subprocess_environment_scrubs_secrets(monkeypatch):
    monkeypatch.setenv("MY_API_KEY", "top-secret")
    probe = (
        "import os, json; "
        "print(json.dumps({'observation': 'key=' + os.environ.get('MY_API_KEY', 'missing')}))"
    )
    env = SubprocessEnvironment([sys.executable, "-u", "-c", probe], timeout_s=20)
    try:
        observation = env.reset(Task(id="t", input="q"))
    finally:
        env.close()
    assert observation.text == "key=missing"


def test_subprocess_environment_invalid_json():
    env = SubprocessEnvironment([sys.executable, "-u", "-c", "print('not json')"], timeout_s=20)
    try:
        with pytest.raises(RuntimeError, match="invalid JSON"):
            env.reset(Task(id="t", input="q"))
    finally:
        env.close()


def test_environment_protocol():
    assert isinstance(Counter(), __import__("tracegrade").Environment)
    assert not isinstance(object(), __import__("tracegrade").Environment)
