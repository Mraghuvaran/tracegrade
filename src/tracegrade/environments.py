"""Execution-based evaluation: run agents inside stateful environments.

Static trajectory grading is necessary but not sufficient: the strongest agent
evaluations let the agent *act* in an environment and score what happened. An
environment is an adapter, so any sandbox (Docker, a subprocess harness, a
hosted simulator, a browser driver) can be plugged in by implementing three
methods.

Example::

    class Counter:
        def reset(self, task):
            self.value = 0
            return Observation("count is 0")
        def step(self, action):
            self.value += 1
            return Observation(f"count is {self.value}", reward=1.0,
                               done=self.value >= 3)
        def close(self):
            pass

    result = run_environment(task, Counter(), my_policy)
    result.total_reward  # 3.0
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from .models import Task, Trajectory


@dataclass
class Observation:
    """What the environment returns after a reset or an action."""

    text: str
    done: bool = False
    reward: float | None = None
    info: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, payload: Any) -> Observation:
        """Accept a string or a dict shaped like an Observation."""
        if isinstance(payload, Observation):
            return payload
        if isinstance(payload, str):
            return cls(text=payload)
        if isinstance(payload, dict):
            return cls(
                text=str(payload.get("observation", payload.get("text", ""))),
                done=bool(payload.get("done", False)),
                reward=payload.get("reward"),
                info=dict(payload.get("info") or {}),
            )
        return cls(text=str(payload))


@runtime_checkable
class Environment(Protocol):
    """Minimal stateful environment interface."""

    def reset(self, task: Task) -> Observation:
        """Start a fresh episode for ``task`` and return the first observation."""
        ...

    def step(self, action: str) -> Observation:
        """Apply an action and return the next observation."""
        ...

    def close(self) -> None:
        """Release resources. Must be safe to call more than once."""
        ...


@dataclass
class EnvironmentResult:
    """A recorded episode plus any rewards the environment reported."""

    trajectory: Trajectory
    rewards: list[float] = field(default_factory=list)

    @property
    def total_reward(self) -> float:
        return sum(self.rewards)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trajectory": self.trajectory.to_dict(),
            "rewards": self.rewards,
            "total_reward": self.total_reward,
        }


# A policy sees the current observation and the conversation so far, and
# returns the next action string.
Policy = Callable[[Observation, list[dict[str, str]]], str]


def run_environment(
    task: Task,
    environment: Environment,
    policy: Policy,
    *,
    max_steps: int = 10,
    name: str = "environment",
) -> EnvironmentResult:
    """Drive ``policy`` against ``environment`` and record the episode.

    Environment and policy exceptions are recorded on the trajectory as data
    (``trajectory.error``) instead of crashing the eval. The environment is
    always closed.
    """
    trajectory = Trajectory(metadata={"environment": name})
    rewards: list[float] = []
    observation = Observation(text="")
    try:
        observation = Observation.from_payload(environment.reset(task))
        history = [{"role": "user", "content": observation.text}]
        for _step in range(max_steps):
            action = str(policy(observation, history))
            trajectory.add_step(role="assistant", content=action)
            history.append({"role": "assistant", "content": action})

            observation = Observation.from_payload(environment.step(action))
            trajectory.add_step(
                role="tool",
                content=observation.text,
                metadata={"environment": name, **observation.info},
            )
            history.append({"role": "user", "content": observation.text})
            if observation.reward is not None:
                rewards.append(float(observation.reward))
            if observation.done:
                break
        else:
            trajectory.metadata["max_steps_exceeded"] = True
        trajectory.final_answer = observation.text
    except Exception as exc:  # noqa: BLE001 - eval failures are data
        trajectory.error = f"{type(exc).__name__}: {exc}"
        trajectory.final_answer = observation.text
    finally:
        try:
            environment.close()
        except Exception:  # noqa: BLE001 - closing must never mask the result
            pass
    return EnvironmentResult(trajectory=trajectory, rewards=rewards)


def _scrubbed_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not any(marker in key.upper() for marker in ("TOKEN", "SECRET", "PASSWORD", "API_KEY"))
    }
    env.update(extra or {})
    return env


class SubprocessEnvironment:
    """Environment implemented as a local subprocess speaking newline JSON.

    The child receives ``{"type": "reset", "task": {...}}`` and
    ``{"type": "action", "action": "..."}`` lines on stdin, and answers one JSON
    line per request: ``{"observation": "...", "done": false, "reward": 0.0}``.

    This is process isolation with a timeout, not a security sandbox: only run
    environment code you trust.
    """

    def __init__(
        self,
        command: list[str],
        *,
        timeout_s: float = 30.0,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
    ):
        self.command = list(command)
        self.timeout_s = timeout_s
        self.cwd = cwd
        self.env = env
        self._process: subprocess.Popen[str] | None = None
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._reader: threading.Thread | None = None

    def _start(self) -> None:
        self._process = subprocess.Popen(  # noqa: S603 - caller supplies the command
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=self.cwd,
            env=_scrubbed_env(self.env),
        )
        self._queue = queue.Queue()
        self._reader = threading.Thread(target=self._read_stdout, daemon=True)
        self._reader.start()

    def _read_stdout(self) -> None:
        assert self._process is not None and self._process.stdout is not None
        for line in self._process.stdout:
            self._queue.put(line)
        self._queue.put(None)

    def _request(self, payload: dict[str, Any]) -> Any:
        if self._process is None:
            self._start()
        assert self._process is not None and self._process.stdin is not None
        self._process.stdin.write(json.dumps(payload) + "\n")
        self._process.stdin.flush()
        try:
            line = self._queue.get(timeout=self.timeout_s)
        except queue.Empty as exc:
            raise TimeoutError(f"environment did not answer within {self.timeout_s}s") from exc
        if line is None:
            stderr = ""
            if self._process.stderr is not None:
                stderr = self._process.stderr.read()[-1000:]
            raise RuntimeError(f"environment exited early: {stderr.strip()}")
        try:
            return json.loads(line)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"environment returned invalid JSON: {line.strip()[:500]!r}"
            ) from exc

    def reset(self, task: Task) -> Observation:
        return Observation.from_payload(self._request({"type": "reset", "task": task.to_dict()}))

    def step(self, action: str) -> Observation:
        return Observation.from_payload(self._request({"type": "action", "action": action}))

    def close(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        try:
            if process.stdin:
                process.stdin.close()
        except OSError:
            pass
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
