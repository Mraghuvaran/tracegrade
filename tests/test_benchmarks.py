import pytest

from tracegrade import benchmark_to_tasks, detect_benchmark_format, normalize_benchmark_record
from tracegrade.benchmarks import benchmark_records_from_payload, dumps_tasks


def test_detect_formats():
    assert detect_benchmark_format({"instance_id": "x", "problem_statement": "..."}) == "swe-bench"
    assert detect_benchmark_format({"user_goal": "book a flight"}) == "tau-bench"
    assert detect_benchmark_format({"Question": "q", "Final answer": "a"}) == "gaia"
    assert detect_benchmark_format({"intent": "do it", "start_url": "http://x"}) == "webarena"
    assert detect_benchmark_format({"input": "hi"}) == "generic"
    with pytest.raises(ValueError):
        detect_benchmark_format("not a record")


def test_generic_adapter():
    tasks = benchmark_to_tasks(
        [
            {
                "id": "g1",
                "prompt": "What is 2+2?",
                "target": "4",
                "tools": ["calculator"],
                "metadata": {"split": "test"},
            }
        ]
    )
    task = tasks[0]
    assert task.id == "g1"
    assert task.input == "What is 2+2?"
    assert task.expected == {"answer": "4"}
    assert task.tools == ["calculator"]
    assert task.metadata == {"split": "test"}


def test_swe_bench_adapter():
    tasks = benchmark_to_tasks(
        [
            {
                "instance_id": "django__django-11099",
                "problem_statement": "fix the bug",
                "patch": "diff --git ...",
                "test_patch": "tests",
                "repo": "django/django",
                "base_commit": "abc",
                "FAIL_TO_PASS": ["test_x"],
            }
        ],
        "swe-bench",
    )
    task = tasks[0]
    assert task.id == "django__django-11099"
    assert task.input == "fix the bug"
    assert task.expected["patch"].startswith("diff")
    assert task.expected["FAIL_TO_PASS"] == ["test_x"]
    assert task.metadata["repo"] == "django/django"
    assert task.metadata["base_commit"] == "abc"


def test_tau_bench_adapter():
    tasks = benchmark_to_tasks(
        [
            {
                "task_id": "t1",
                "user_goal": "Get a refund for order 42",
                "domain": "retail",
                "actions": [
                    {"name": "get_order", "arguments": {"id": 42}},
                    {"name": "refund"},
                ],
            }
        ]
    )
    task = tasks[0]
    assert task.id == "t1"
    assert task.input == "Get a refund for order 42"
    assert task.graders == [{"type": "tool_sequence", "expected": ["get_order", "refund"], "mode": "subset"}]
    assert task.expected["actions"][1] == {"name": "refund"}
    assert task.metadata["domain"] == "retail"


def test_gaia_adapter():
    tasks = benchmark_to_tasks(
        [{"task_id": "g1", "Question": "Who?", "Final answer": "Someone", "Level": 2}]
    )
    task = tasks[0]
    assert task.id == "g1"
    assert task.expected == {"answer": "Someone"}
    assert task.metadata["Level"] == 2


def test_webarena_adapter():
    tasks = benchmark_to_tasks(
        [
            {
                "task_id": 5,
                "intent": "Find the cheapest x",
                "start_url": "http://shop",
                "eval": {"type": "string_match"},
            }
        ]
    )
    task = tasks[0]
    assert task.id == "5"
    assert task.expected["webarena_eval"] == {"type": "string_match"}
    assert task.metadata["start_url"] == "http://shop"


def test_auto_detection_end_to_end():
    tasks = benchmark_to_tasks([{"Question": "q", "Final answer": "a"}, {"id": "x", "input": "hello"}])
    assert [task.id for task in tasks] == ["task-001", "x"]


def test_errors():
    with pytest.raises(ValueError):
        benchmark_to_tasks([])
    with pytest.raises(ValueError):
        benchmark_to_tasks([{"instance_id": "x"}], "swe-bench")
    with pytest.raises(ValueError):
        benchmark_to_tasks([{"input": "x"}], "nope")
    with pytest.raises(ValueError):
        benchmark_to_tasks([{"id": "dup", "input": "a"}, {"id": "dup", "input": "b"}])
    with pytest.raises(ValueError):
        normalize_benchmark_record("not a record")


def test_payload_shapes_and_serialization():
    records = [{"id": "a", "input": "x"}]
    assert benchmark_records_from_payload(records) == records
    assert benchmark_records_from_payload({"tasks": records}) == records
    assert benchmark_records_from_payload({"id": "a"}) == [{"id": "a"}]
    with pytest.raises(ValueError):
        benchmark_records_from_payload("nope")
    tasks = benchmark_to_tasks(records)
    assert dumps_tasks(tasks).strip().startswith('{"id": "a"')
