import pytest

from tracegrade import Task, containment, contamination_report, ngrams, tokenize


def filler(words: int, prefix: str = "word") -> str:
    return " ".join(f"{prefix}{i}" for i in range(words))


def test_tokenize_and_ngrams():
    assert tokenize("Hello, World! 42") == ["hello", "world", "42"]
    grams = ngrams("a b c d", n=2)
    assert grams == {("a", "b"), ("b", "c"), ("c", "d")}
    assert ngrams("a b", n=5) == set()
    with pytest.raises(ValueError):
        ngrams("a b", n=0)


def test_containment():
    task = ngrams("one two three four", n=2)
    corpus = ngrams("zero one two three four five", n=2)
    assert containment(task, corpus) == 1.0
    assert containment(task, ngrams("nothing here", n=2)) == 0.0
    assert containment(set(), corpus) == 0.0


def test_contamination_flags_verbatim_tasks():
    leaked = "the quick brown fox jumps over the lazy dog and keeps running"
    clean = "compute the marginal cost of a widget given a demand curve shift"
    tasks = [Task(id="leaked", input=leaked), Task(id="clean", input=clean)]
    corpus = f"prefix text here {leaked} suffix text here"
    report = contamination_report(tasks, corpus, n=5, threshold=0.5)

    assert report.corpus_ngrams > 0
    by_id = {task.task_id: task for task in report.tasks}
    assert by_id["leaked"].overlap == 1.0
    assert by_id["leaked"].flagged is True
    assert by_id["leaked"].sample_ngram.split()[0] in leaked.split()
    assert by_id["clean"].flagged is False
    assert report.flagged and report.flagged[0].task_id == "leaked"
    payload = report.to_dict()
    assert payload["flagged"] == ["leaked"]
    assert payload["max_overlap"] == 1.0


def test_short_tasks_are_not_misleading():
    report = contamination_report([Task(id="tiny", input="hi there")], filler(50), n=13)
    tiny = report.tasks[0]
    assert tiny.total_ngrams == 0
    assert tiny.flagged is False
    assert report.checked == 0


def test_corpus_from_path_and_threshold(monkeypatch, tmp_path):
    corpus_file = tmp_path / "corpus.txt"
    body = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu"
    corpus_file.write_text(body, encoding="utf-8")
    tasks = [Task(id="t", input=body)]

    report = contamination_report(tasks, corpus_file, n=4, threshold=0.9)
    assert report.tasks[0].flagged is True

    lenient = contamination_report(tasks, str(corpus_file), n=4, threshold=1.0)
    assert lenient.tasks[0].flagged is True

    # A plain string is treated as literal text when no such file exists.
    literal = contamination_report(tasks, body, n=4)
    assert literal.tasks[0].overlap == 1.0


def test_partial_overlap_below_threshold():
    corpus = "a b c d e f g h"
    # Bigrams: (a,b)(b,c)(c,X)(X,Y)(Y,Z)(Z,W) -> 2 of 6 are in the corpus.
    report = contamination_report(
        [Task(id="t", input="a b c X Y Z W")], corpus, n=2, threshold=0.5
    )
    overlap = report.tasks[0].overlap
    assert overlap == pytest.approx(2 / 6)
    assert report.tasks[0].flagged is False


def test_validation():
    with pytest.raises(ValueError):
        contamination_report([], "some corpus")
    with pytest.raises(ValueError):
        contamination_report([Task(id="t", input="x")], "short", n=13)
    with pytest.raises(ValueError):
        contamination_report([Task(id="t", input="x")], filler(30), threshold=0.0)
