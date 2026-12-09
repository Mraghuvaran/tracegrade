import sys

import pytest

from tracegrade import SubprocessGrader, Task, Trajectory, build_grader
from tracegrade.models import GradeResult

VERDICT_GRADER = r"""
import json, sys
payload = json.load(sys.stdin)
answer = payload["trajectory"]["final_answer"]
ok = "refund" in answer.lower()
print(json.dumps({"score": 1.0 if ok else 0.0, "passed": ok, "rationale": "checked answer"}))
"""

EXIT_GRADER = r"""
import json, sys
payload = json.load(sys.stdin)
sys.exit(0 if payload["task"]["id"] == "t1" else 1)
"""


def _task():
    return Task(id="t1", input="refund please")


def _trajectory(answer):
    return Trajectory(final_answer=answer)


def test_subprocess_grader_json_verdict():
    grader = SubprocessGrader([sys.executable, "-c", VERDICT_GRADER])
    result = grader.grade(_task(), _trajectory("I refunded order 42."))
    assert isinstance(result, GradeResult)
    assert result.score == 1.0
    assert result.passed
    assert result.rationale == "checked answer"
    assert result.details["exit_code"] == 0

    failed = grader.grade(_task(), _trajectory("Nothing happened."))
    assert failed.score == 0.0
    assert not failed.passed


def test_subprocess_grader_exit_code_fallback():
    grader = SubprocessGrader([sys.executable, "-c", EXIT_GRADER])
    assert grader.grade(_task(), _trajectory("x")).passed
    assert not grader.grade(Task(id="other", input="q"), _trajectory("x")).passed


def test_subprocess_grader_timeout():
    grader = SubprocessGrader([sys.executable, "-c", "import time; time.sleep(10)"], timeout_s=0.5)
    result = grader.grade(_task(), _trajectory("x"))
    assert not result.passed
    assert result.details["timed_out"]
    assert "timed out" in result.rationale


def test_subprocess_grader_start_failure():
    grader = SubprocessGrader(["definitely-not-a-real-command-xyz"])
    result = grader.grade(_task(), _trajectory("x"))
    assert not result.passed
    assert "failed to start" in result.rationale


def test_subprocess_grader_validation_and_scrubbing(monkeypatch):
    with pytest.raises(ValueError):
        SubprocessGrader([])

    monkeypatch.setenv("MY_API_KEY", "top-secret")
    probe = (
        "import os, json, sys; json.load(sys.stdin); "
        "print(json.dumps({'score': 0, 'passed': False, "
        "'rationale': os.environ.get('MY_API_KEY', 'missing')}))"
    )
    result = SubprocessGrader([sys.executable, "-c", probe]).grade(_task(), _trajectory("x"))
    assert result.rationale == "missing"


def test_subprocess_grader_handles_unicode_payload():
    # Windows consoles default to cp1252; a non-ASCII trajectory must not crash
    # the grader before the subprocess starts.
    grader = SubprocessGrader([sys.executable, "-c", VERDICT_GRADER])
    result = grader.grade(_task(), _trajectory("refund ≤ 5 ➞ done"))
    assert result.passed
    assert result.rationale == "checked answer"


def test_subprocess_grader_registry():
    grader = build_grader({"type": "subprocess", "command": [sys.executable, "-c", VERDICT_GRADER]})
    assert isinstance(grader, SubprocessGrader)
    assert grader.grade(_task(), _trajectory("refund")).passed


def test_subprocess_grader_shell_mode():
    grader = SubprocessGrader(f'{sys.executable} -c "import sys; sys.exit(0)"', shell=True)
    assert grader.grade(_task(), _trajectory("x")).passed
