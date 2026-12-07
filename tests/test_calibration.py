import pytest

from tracegrade import (
    CalibrationExample,
    GradeResult,
    Task,
    Trajectory,
    calibrate_judge,
    cohen_kappa,
    spearman,
)


class FixedGrader:
    """Structural grader that returns pre-set scores in order."""

    name = "fixed"

    def __init__(self, scores):
        self.scores = iter(scores)

    def grade(self, task, trajectory):
        score = next(self.scores)
        return GradeResult("fixed", score, score >= 0.5, f"score {score}")


def _examples(human_scores):
    return [
        CalibrationExample(Task(id=f"t{i}", input="q"), Trajectory(final_answer="a"), human)
        for i, human in enumerate(human_scores)
    ]


def test_cohen_kappa():
    assert cohen_kappa([1, 1, 0, 0], [1, 1, 0, 0]) == 1.0
    assert cohen_kappa([1, 1, 0, 0], [1, 0, 0, 0]) == pytest.approx(0.5)
    assert cohen_kappa([1, 0], [0, 1]) == -1.0
    # Both raters always say "pass": expected agreement is 1, guard avoids ZeroDivisionError.
    assert cohen_kappa([1, 1], [1, 1]) == 1.0
    assert cohen_kappa([1, 1], [0, 0]) == 0.0
    with pytest.raises(ValueError):
        cohen_kappa([1], [])
    with pytest.raises(ValueError):
        cohen_kappa([], [])


def test_spearman():
    assert spearman([1, 2, 3], [10, 20, 30]) == pytest.approx(1.0)
    assert spearman([1, 2, 3], [30, 20, 10]) == pytest.approx(-1.0)
    assert spearman([1, 1, 1], [1, 2, 3]) is None
    assert spearman([1], [1]) is None
    # Ties get average ranks.
    assert spearman([1, 2, 2, 3], [1, 2, 3, 4]) == pytest.approx(0.9486832980505138)
    with pytest.raises(ValueError):
        spearman([1, 2], [1])


def test_calibrate_judge_mixed():
    report = calibrate_judge(FixedGrader([1.0, 0.0, 0.0, 1.0]), _examples([1.0, 1.0, 0.0, 0.0]))
    assert report.n == 4
    assert report.agreement == 0.5
    assert report.kappa == pytest.approx(0.0)
    assert report.mae == pytest.approx(0.5)
    assert report.spearman == pytest.approx(0.0)
    assert report.confusion == {"tp": 1, "tn": 1, "fp": 1, "fn": 1}
    assert report.human_pass_rate == 0.5
    assert report.judge_pass_rate == 0.5
    assert [item["index"] for item in report.disagreements] == [1, 3]
    assert not report.is_reliable()
    payload = report.to_dict()
    assert payload["kappa_interpretation"] == "slight"
    assert payload["confusion"]["fp"] == 1


def test_calibrate_judge_perfect():
    report = calibrate_judge(FixedGrader([1.0, 1.0, 0.0, 0.0]), _examples([1.0, 1.0, 0.0, 0.0]))
    assert report.agreement == 1.0
    assert report.kappa == 1.0
    assert report.mae == 0.0
    assert report.interpretation == "almost perfect"
    assert report.disagreements == []
    assert report.is_reliable(min_n=4, min_kappa=0.6)


def test_calibrate_judge_threshold_and_limits():
    # A judge scoring 0.6 passes at the default threshold but not at 0.7.
    report = calibrate_judge(FixedGrader([0.6]), _examples([1.0]))
    assert report.confusion == {"tp": 1, "tn": 0, "fp": 0, "fn": 0}
    report = calibrate_judge(FixedGrader([0.6]), _examples([1.0]), pass_threshold=0.7)
    assert report.confusion == {"tp": 0, "tn": 0, "fp": 0, "fn": 1}

    report = calibrate_judge(
        FixedGrader([0.0, 1.0, 1.0]), _examples([0.0, 1.0, 1.0]), max_disagreements=0
    )
    assert report.disagreements == []


def test_calibrate_judge_validation():
    with pytest.raises(ValueError):
        calibrate_judge(FixedGrader([]), [])
    with pytest.raises(ValueError):
        calibrate_judge(FixedGrader([1.0]), _examples([1.0]), pass_threshold=1.5)


def test_example_validation_and_from_dict():
    with pytest.raises(ValueError):
        CalibrationExample(Task(id="t", input="q"), Trajectory(), human_score=1.5)

    payload = {
        "task": Task(id="t", input="q").to_dict(),
        "trajectory": Trajectory(final_answer="a").to_dict(),
        "human_score": 0.75,
        "notes": "borderline",
    }
    example = CalibrationExample.from_dict(payload)
    assert example.human_score == 0.75
    assert example.notes == "borderline"
    assert example.task.id == "t"

    with pytest.raises(ValueError):
        CalibrationExample.from_dict({"task": payload["task"], "human_score": 0.5})
    with pytest.raises(ValueError):
        CalibrationExample.from_dict({"task": payload["task"], "trajectory": payload["trajectory"]})
