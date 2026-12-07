import json

import pytest

from tracegrade.dataset import load_tasks


def test_load_jsonl(tmp_path):
    path = tmp_path / "tasks.jsonl"
    path.write_text(
        "\n".join(
            [
                '{"id": "a", "input": "hello"}',
                "",
                '# a comment line',
                '{"id": "b", "prompt": "world", "expected": {"answer": "x"}}',
            ]
        ),
        encoding="utf-8",
    )
    tasks = load_tasks(path)
    assert [task.id for task in tasks] == ["a", "b"]
    assert tasks[1].input == "world"
    assert tasks[1].expected == {"answer": "x"}


def test_load_json_list_and_wrapper(tmp_path):
    records = [{"input": "one"}, {"input": "two"}]
    list_path = tmp_path / "list.json"
    list_path.write_text(json.dumps(records), encoding="utf-8")
    tasks = load_tasks(list_path)
    assert [task.id for task in tasks] == ["task-001", "task-002"]

    wrapper_path = tmp_path / "wrapper.json"
    wrapper_path.write_text(json.dumps({"tasks": records}), encoding="utf-8")
    assert len(load_tasks(wrapper_path)) == 2


def test_load_yaml(tmp_path):
    pytest.importorskip("yaml")
    path = tmp_path / "tasks.yaml"
    path.write_text("- id: y1\n  input: hello\n", encoding="utf-8")
    assert load_tasks(path)[0].id == "y1"


def test_load_messages_input(tmp_path):
    path = tmp_path / "chat.jsonl"
    path.write_text(
        json.dumps(
            {
                "id": "chat",
                "messages": [
                    {"role": "system", "content": "be brief"},
                    {"role": "user", "content": "hi"},
                ],
            }
        ),
        encoding="utf-8",
    )
    task = load_tasks(path)[0]
    assert isinstance(task.input, list)
    assert task.prompt == "hi"


def test_load_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_tasks(tmp_path / "missing.jsonl")

    bad_json = tmp_path / "bad.jsonl"
    bad_json.write_text("{not json}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_tasks(bad_json)

    duplicate = tmp_path / "dup.jsonl"
    duplicate.write_text('{"id": "same", "input": "a"}\n{"id": "same", "input": "b"}\n', encoding="utf-8")
    with pytest.raises(ValueError):
        load_tasks(duplicate)

    empty = tmp_path / "empty.jsonl"
    empty.write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_tasks(empty)

    unsupported = tmp_path / "tasks.txt"
    unsupported.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError):
        load_tasks(unsupported)
