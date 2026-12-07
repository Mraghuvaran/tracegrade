import pytest

from tracegrade import (
    ContainsGrader,
    StepEfficiencyGrader,
    WeightedGrader,
    build_grader,
    default_graders,
    import_object,
)
from tracegrade.grader_registry import resolve_task_graders
from tracegrade.models import Task


def test_import_object():
    assert import_object("json:dumps").__name__ == "dumps"
    assert import_object("tracegrade:ContainsGrader") is ContainsGrader
    with pytest.raises(ValueError):
        import_object("no_such_module_xyz:thing")
    with pytest.raises(ValueError):
        import_object("json:nope")
    with pytest.raises(ValueError):
        import_object("json")


def test_build_grader_from_type_name():
    grader = build_grader("contains")
    assert isinstance(grader, ContainsGrader)


def test_build_grader_from_spec():
    grader = build_grader({"type": "contains", "needles": ["a"], "require_all": False})
    assert isinstance(grader, ContainsGrader)
    assert grader.needles == ["a"]
    assert grader.require_all is False


def test_build_nested_weighted():
    grader = build_grader(
        {
            "type": "weighted",
            "threshold": 0.5,
            "graders": [
                {"grader": {"type": "contains", "needles": ["a"]}, "weight": 2},
                {"grader": {"type": "max_steps", "max_steps": 3}, "weight": 1},
            ],
        }
    )
    assert isinstance(grader, WeightedGrader)
    assert [weight for _grader, weight in grader.parts] == [2.0, 1.0]
    assert grader.threshold == 0.5


def test_build_all_of_and_any_of():
    all_of = build_grader({"type": "all_of", "graders": [{"type": "no_error"}, {"type": "non_empty_answer"}]})
    assert all_of.name == "all_of"
    assert len(all_of.parts) == 2
    any_of = build_grader({"type": "any_of", "graders": [{"type": "no_error"}]})
    assert any_of.name == "any_of"


def test_build_grader_errors():
    with pytest.raises(ValueError):
        build_grader({"type": "unknown_grader"})
    with pytest.raises(ValueError):
        build_grader({})
    with pytest.raises(ValueError):
        build_grader({"type": "weighted"})
    with pytest.raises(ValueError):
        build_grader({"type": "contains", "not_an_option": True})


def test_default_graders_by_expected_signals():
    names = lambda task: [g.name for g in default_graders(task)]  # noqa: E731
    assert names(Task(id="a", input="q")) == ["non_empty_answer"]
    assert names(Task(id="b", input="q", expected={"answer": "x"})) == ["exact_match"]
    assert names(Task(id="c", input="q", expected={"contains": ["x"]})) == ["contains"]
    assert names(Task(id="d", input="q", expected={"tools": ["t"], "json": {}})) == [
        "tool_sequence",
        "json_fields",
    ]
    assert names(Task(id="e", input="q", expected={"max_steps": 3})) == ["max_steps"]


def test_resolve_task_graders_precedence():
    task = Task(id="t", input="q", graders=[{"type": "contains", "needles": ["a"]}])
    resolved = resolve_task_graders(task, [StepEfficiencyGrader(max_steps=2)])
    assert [g.name for g in resolved] == ["contains"]

    plain = Task(id="t2", input="q")
    resolved = resolve_task_graders(plain, [StepEfficiencyGrader(max_steps=2)])
    assert [g.name for g in resolved] == ["max_steps"]

    auto = resolve_task_graders(plain)
    assert [g.name for g in auto] == ["non_empty_answer"]
