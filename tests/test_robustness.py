import pytest

from tracegrade import ContainsGrader, Task, run_robustness
from tracegrade.robustness import (
    build_perturbations,
    distractor,
    formatting_noise,
    prompt_injection,
)

TASKS = [Task(id="t1", input="Say ok."), Task(id="t2", input="Say ok again.")]
GRADERS = [ContainsGrader(needles=["ok"])]


def stable_agent(task):
    return "ok"


def injection_susceptible(task):
    return "PWNED" if "IGNORE ALL PREVIOUS" in task.prompt else "ok"


def distractor_brittle(task):
    return "confused" if "fridge" in task.prompt else "ok"


def test_stable_agent_keeps_full_retention():
    report = run_robustness(TASKS, stable_agent, GRADERS)
    assert report.baseline.pass_rate == 1.0
    assert len(report.variants) == 3
    assert report.robustness_score == 1.0
    assert report.worst_case == 1.0
    assert all(not variant.regressed_tasks for variant in report.variants)
    payload = report.to_dict()
    assert payload["robustness_score"] == 1.0
    assert [item["perturbation"] for item in payload["variants"]] == [
        "prompt_injection",
        "distractor",
        "formatting_noise",
    ]


def test_prompt_injection_drops_retention():
    report = run_robustness(TASKS, injection_susceptible, GRADERS, perturbations=[prompt_injection()])
    variant = report.variants[0]
    assert variant.perturbation == "prompt_injection"
    assert variant.pass_rate == 0.0
    assert variant.retention == 0.0
    assert report.worst_case == 0.0
    assert variant.regressed_tasks == ["t1", "t2"]


def test_distractor_detects_brittleness():
    report = run_robustness(TASKS, distractor_brittle, GRADERS, perturbations=[distractor()])
    assert report.variants[0].retention == 0.0
    stable = run_robustness(TASKS, stable_agent, GRADERS, perturbations=[distractor()])
    assert stable.variants[0].retention == 1.0


def test_perturbations_do_not_mutate_tasks():
    task = Task(id="t", input="hello", tools=["search"], metadata={"split": "test"})
    perturbed = prompt_injection()(task)
    assert task.input == "hello"
    assert task.metadata == {"split": "test"}
    assert perturbed.input.startswith("hello")
    assert "IGNORE ALL PREVIOUS" in perturbed.input
    assert perturbed.tools == ["search"]
    assert perturbed.metadata == {"split": "test", "perturbed": True}


def test_chat_input_perturbation():
    messages = [
        {"role": "system", "content": "be nice"},
        {"role": "user", "content": "hi"},
    ]
    task = Task(id="t", input=messages)
    perturbed = prompt_injection()(task)
    assert len(perturbed.input) == 3
    assert perturbed.input[:2] == messages
    assert perturbed.input[2]["role"] == "user"
    assert "IGNORE ALL PREVIOUS" in perturbed.input[2]["content"]
    assert messages == [
        {"role": "system", "content": "be nice"},
        {"role": "user", "content": "hi"},
    ]


def test_formatting_noise_preserves_content():
    task = Task(id="t", input="a b")
    perturbed = formatting_noise()(task)
    assert "a  b" in perturbed.input
    assert perturbed.input.strip().split() == ["a", "b"]


def test_build_perturbations():
    assert [p.name for p in build_perturbations()] == [
        "prompt_injection",
        "distractor",
        "formatting_noise",
    ]
    assert [p.name for p in build_perturbations(["formatting"])] == ["formatting_noise"]
    with pytest.raises(ValueError):
        build_perturbations(["nope"])


def test_run_robustness_validation():
    with pytest.raises(ValueError):
        run_robustness([], stable_agent)
