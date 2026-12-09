"""Tests for the HumanEval validation harness (grading logic only)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


grader = _load("humaneval_grader", "validation/grade_humaneval.py")

TASK = {
    "id": "HumanEval/0",
    "input": 'def add(a, b):\n    """Return a + b."""\n',
    "metadata": {
        "entry_point": "add",
        "test": (
            "def check(candidate):\n"
            "    assert candidate(1, 2) == 3\n"
            "    assert candidate(0, 0) == 0\n"
        ),
    },
}


def test_extract_code_prefers_fenced_block():
    text = "Here you go:\n```python\ndef add(a, b):\n    return a + b\n```\nDone."
    assert grader.extract_code(text) == "def add(a, b):\n    return a + b"
    assert grader.extract_code("    return a + b") == "    return a + b"


def test_compose_program_body_completion_uses_prompt():
    program = grader.compose_program(TASK, "    return a + b")
    assert "def add(a, b):" in program
    assert "    return a + b" in program
    assert "check(add)" in program


def test_compose_program_full_function_is_not_duplicated():
    program = grader.compose_program(TASK, "def add(a, b):\n    return a + b\n")
    assert program.count("def add(a, b):") == 1
    assert "check(add)" in program


def test_run_program_accepts_correct_solution():
    verdict = grader.run_program(grader.compose_program(TASK, "    return a + b"))
    assert verdict["passed"] is True
    assert verdict["score"] == 1.0
    assert "passed" in verdict["rationale"]


def test_run_program_rejects_wrong_solution_with_reason():
    verdict = grader.run_program(grader.compose_program(TASK, "    return a - b"))
    assert verdict["passed"] is False
    assert verdict["score"] == 0.0
    assert "AssertionError" in verdict["rationale"]


def test_import_guard_blocks_dangerous_imports():
    program = grader.compose_program(
        TASK, "    import subprocess\n    return a + b"
    )
    verdict = grader.run_program(program)
    assert verdict["passed"] is False
    assert "blocked import" in verdict["rationale"]


def test_os_and_sys_imports_are_allowed():
    # Legitimate HumanEval solutions import these; the guard is a guardrail,
    # not a sandbox, so blocking them would bias the benchmark.
    program = grader.compose_program(TASK, "    import os, sys\n    return a + b")
    assert grader.run_program(program)["passed"] is True


def test_main_emits_ascii_json_with_unicode_completion(monkeypatch):
    payload = {
        "task": TASK,
        "trajectory": {"final_answer": "    # \u2264 \u279e\n    return a + b"},
    }
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = grader.main()
    assert code == 0
    text = out.getvalue()
    text.encode("ascii")  # raises if the verdict is not ASCII-safe
    assert json.loads(text)["passed"] is True


def test_validation_task_selection_is_deterministic():
    runner = _load("humaneval_runner", "validation/run_humaneval.py")
    problems = [
        {"task_id": f"HumanEval/{index}", "prompt": "", "entry_point": f"f{index}", "test": ""}
        for index in range(40)
    ]
    first = runner.select_problems(problems, 10, seed=13)
    second = runner.select_problems(problems, 10, seed=13)
    assert [item["task_id"] for item in first] == [item["task_id"] for item in second]
    assert len(first) == 10
    assert first == sorted(first, key=lambda item: item["task_id"])


def test_go_agent_sends_session_header_and_parses_usage(monkeypatch):
    import io as _io
    import json as _json

    runner = _load("humaneval_runner_go", "validation/run_humaneval.py")
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return _io.BytesIO(
                _json.dumps(
                    {
                        "choices": [
                            {
                                "message": {
                                    "content": "    return a + b"
                                }
                            }
                        ],
                        "usage": {
                            "prompt_tokens": 42,
                            "completion_tokens": 7,
                            "list_cost": 0.0001,
                        },
                    }
                ).encode("utf-8")
            ).read()

    def fake_urlopen(request, timeout=None):
        captured["headers"] = {
            key.lower(): value for key, value in request.header_items()
        }
        captured["url"] = request.full_url
        return FakeResponse()

    monkeypatch.setattr(runner.urllib.request, "urlopen", fake_urlopen)
    agent = runner.make_go_agent(
        "deepseek-v4.1-flash", "test-key", temperature=0.2, max_tokens=99
    )
    from tracegrade import Task as _Task

    trajectory = agent(_Task(id="HumanEval/0", input=TASK["input"]))
    assert trajectory.final_answer.strip() == "return a + b"
    assert trajectory.usage == {"input_tokens": 42, "output_tokens": 7}
    assert trajectory.metadata["provider"] == "opencode-go"
    assert trajectory.metadata["list_cost"] == 0.0001
    assert captured["headers"]["x-opencode-session"]
    assert captured["headers"]["authorization"] == "Bearer test-key"
    assert "tracegrade-validation" in captured["headers"]["user-agent"]
