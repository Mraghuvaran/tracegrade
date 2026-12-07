"""LLM-as-judge grading for open-ended agent behaviour.

Tracegrade stays model-agnostic: the judge is any ``Callable[[str], str]``. Plug
in OpenAI, Anthropic, a local model, or a mock in tests. A convenience factory
for the OpenAI SDK is included.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

from ..models import GradeResult, Task, Trajectory
from .answer import parse_json_answer
from .base import clamp01, clip

JUDGE_INSTRUCTIONS = """You are a strict, fair grader for an AI agent's work.
Evaluate the agent against the rubric using the task, the final answer, and the
tool-use trace. Do not reward confident wording; reward evidence.

Respond with ONLY a JSON object, no prose and no code fences:
{"score": <number between 0 and 1>, "reason": "<one or two sentences>"}"""


def format_trajectory(trajectory: Trajectory, max_steps: int = 8, max_chars: int = 500) -> str:
    """Compact, readable trace excerpt for a judge prompt."""
    if not trajectory.steps:
        return "(no recorded steps)"
    lines = []
    for index, step in enumerate(trajectory.steps[-max_steps:], start=1):
        content = clip(step.content, max_chars)
        calls = ", ".join(c.name for c in step.tool_calls)
        suffix = f" [tool calls: {calls}]" if calls else ""
        lines.append(f"{index}. {step.role}: {content}{suffix}")
    return "\n".join(lines)


def parse_judge_output(raw: str) -> tuple[float, str]:
    """Parse a judge response into (score, reason), tolerating messy output."""
    text = str(raw or "").strip()
    value, error = parse_json_answer(text)
    if error is None and isinstance(value, dict):
        candidate = value.get("score", value.get("rating"))
        if candidate is not None:
            try:
                score = float(candidate)
            except (TypeError, ValueError):
                score = 0.0
            if score > 1.0 and score <= 10.0:
                score /= 10.0
            reason = str(value.get("reason") or value.get("rationale") or "")
            return clamp01(score), reason
    match = re.search(r"(?:score|rating)\s*[:=]\s*([0-9]*\.?[0-9]+)", text, re.IGNORECASE)
    if not match:
        match = re.search(r"([0-9]*\.?[0-9]+)", text)
    if match:
        score = float(match.group(1))
        if score > 1.0 and score <= 10.0:
            score /= 10.0
        return clamp01(score), clip(text, 300)
    return 0.0, f"could not parse judge output: {clip(text)}"


class LLMJudgeGrader:
    """Rubric-based grading by an LLM judge callable."""

    name = "llm_judge"

    def __init__(
        self,
        judge: Callable[[str], str],
        rubric: str,
        pass_threshold: float = 0.7,
        max_steps: int = 8,
        max_chars: int = 6000,
        name: str | None = None,
    ):
        if not callable(judge):
            raise TypeError("judge must be a callable that takes a prompt string and returns text")
        self.judge = judge
        self.rubric = rubric
        self.pass_threshold = pass_threshold
        self.max_steps = max_steps
        self.max_chars = max_chars
        self.name = name or "llm_judge"

    def build_prompt(self, task: Task, trajectory: Trajectory) -> str:
        sections = [
            JUDGE_INSTRUCTIONS,
            f"## Rubric\n{self.rubric}",
            f"## Task\n{task.prompt}",
        ]
        if task.expected:
            sections.append(
                "## Expected signals\n" + json.dumps(task.expected, indent=2, default=str)
            )
        sections.append(f"## Final answer\n{trajectory.final_answer or '(empty)'}")
        sections.append(
            "## Tools used\n" + (", ".join(trajectory.tool_names) or "(none)")
        )
        sections.append("## Trajectory excerpt\n" + format_trajectory(trajectory, self.max_steps))
        prompt = "\n\n".join(sections)
        if len(prompt) > self.max_chars:
            prompt = prompt[: self.max_chars] + "\n\n[... truncated ...]"
        return prompt

    def grade(self, task: Task, trajectory: Trajectory) -> GradeResult:
        prompt = self.build_prompt(task, trajectory)
        try:
            raw = self.judge(prompt)
        except Exception as exc:  # noqa: BLE001 - judged output must never crash a run
            return GradeResult(
                self.name,
                0.0,
                False,
                f"judge error: {type(exc).__name__}: {exc}",
            )
        score, reason = parse_judge_output(str(raw))
        passed = score >= self.pass_threshold
        return GradeResult(
            self.name,
            score,
            passed,
            reason or f"judge score {score:.2f}",
            {"threshold": self.pass_threshold, "raw": clip(raw, 1000)},
        )


def judge_from_openai(
    model: str = "gpt-4o-mini",
    client: Any | None = None,
    temperature: float = 0.0,
) -> Callable[[str], str]:
    """Build a judge callable backed by the OpenAI SDK.

    Requires ``pip install 'tracegrade[judge]'`` (or your own client passed in).
    """

    def judge(prompt: str) -> str:
        if client is not None:
            openai_client = client
        else:
            try:
                import openai
            except ImportError as exc:  # pragma: no cover - depends on environment
                raise RuntimeError(
                    "openai is not installed; run `pip install \"tracegrade[judge]\"` "
                    "or pass your own judge callable"
                ) from exc
            openai_client = openai.OpenAI()
        response = openai_client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
        )
        return response.choices[0].message.content or ""

    judge.__name__ = f"openai_judge_{model}"
    return judge
