"""Contamination checks: is the eval set already in the model's training data?

A benchmark stops measuring capability once its answers have leaked into
training. The practical, cheap signal is literal overlap: long n-grams shared
between an eval task and a reference corpus (a training dump, a scraped crawl,
the model's own outputs). Exact overlap does not prove contamination, but large
overlap is strong evidence and is what most contamination reports use.

    from tracegrade import contamination_report
    report = contamination_report(tasks, corpus_text)
    report.flagged          # tasks whose overlap crosses the threshold
    report.max_overlap      # worst containment score

Containment is ``|task_ngrams ∩ corpus_ngrams| / |task_ngrams|``: the share of
the task's n-grams that already appear in the corpus. Tasks shorter than ``n``
tokens are reported as ``None`` rather than as a misleading 0.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import Task

DEFAULT_NGRAM = 13
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokens; punctuation and case are ignored."""
    return _TOKEN_RE.findall(text.lower())


def ngrams(text: str | Sequence[str], n: int = DEFAULT_NGRAM) -> set[tuple[str, ...]]:
    """Set of word n-grams for ``text`` (or an already-tokenized sequence)."""
    if n < 1:
        raise ValueError("n must be >= 1")
    tokens = tokenize(text) if isinstance(text, str) else list(text)
    if len(tokens) < n:
        return set()
    return {tuple(tokens[i : i + n]) for i in range(len(tokens) - n + 1)}


def containment(task_ngrams: set[tuple[str, ...]], corpus_ngrams: set[tuple[str, ...]]) -> float:
    """Share of task n-grams present in the corpus, in ``[0, 1]``."""
    if not task_ngrams:
        return 0.0
    return len(task_ngrams & corpus_ngrams) / len(task_ngrams)


@dataclass
class TaskContamination:
    """Overlap evidence for one task."""

    task_id: str
    overlap: float
    matched_ngrams: int
    total_ngrams: int
    flagged: bool
    sample_ngram: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "overlap": self.overlap,
            "matched_ngrams": self.matched_ngrams,
            "total_ngrams": self.total_ngrams,
            "flagged": self.flagged,
            "sample_ngram": self.sample_ngram,
        }


@dataclass
class ContaminationReport:
    """Per-task overlap plus a summary for the suite."""

    ngram_size: int
    threshold: float
    corpus_ngrams: int
    tasks: list[TaskContamination] = field(default_factory=list)

    @property
    def flagged(self) -> list[TaskContamination]:
        return [task for task in self.tasks if task.flagged]

    @property
    def max_overlap(self) -> float:
        return max((task.overlap for task in self.tasks), default=0.0)

    @property
    def mean_overlap(self) -> float:
        if not self.tasks:
            return 0.0
        return sum(task.overlap for task in self.tasks) / len(self.tasks)

    @property
    def checked(self) -> int:
        """Tasks long enough to have at least one n-gram."""
        return sum(1 for task in self.tasks if task.total_ngrams > 0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ngram_size": self.ngram_size,
            "threshold": self.threshold,
            "corpus_ngrams": self.corpus_ngrams,
            "tasks_checked": self.checked,
            "tasks_total": len(self.tasks),
            "flagged": [task.task_id for task in self.flagged],
            "max_overlap": self.max_overlap,
            "mean_overlap": self.mean_overlap,
            "tasks": [task.to_dict() for task in self.tasks],
        }


def _corpus_text(corpus: str | Path | Iterable[str]) -> str:
    if isinstance(corpus, Path):
        return corpus.read_text(encoding="utf-8", errors="replace")
    if isinstance(corpus, str):
        # A path that exists is treated as a file; otherwise literal text.
        candidate = Path(corpus)
        try:
            if candidate.is_file():
                return candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
        return corpus
    return "\n".join(str(part) for part in corpus)


def contamination_report(
    tasks: Sequence[Task],
    corpus: str | Path | Iterable[str],
    *,
    n: int = DEFAULT_NGRAM,
    threshold: float = 0.5,
) -> ContaminationReport:
    """Measure how much of each task already appears in ``corpus``.

    ``corpus`` may be raw text, a path to a text file, or an iterable of
    strings (e.g. a streamed dataset shard). ``threshold`` is the containment
    above which a task is flagged for review.
    """
    if not tasks:
        raise ValueError("contamination_report needs at least one task")
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be in (0, 1]")
    corpus_set = ngrams(_corpus_text(corpus), n)
    if not corpus_set:
        raise ValueError(
            f"corpus has no {n}-grams; supply at least {n} tokens or lower --ngram"
        )

    results: list[TaskContamination] = []
    for task in tasks:
        text = task.prompt
        task_ngrams = ngrams(text, n)
        matched = task_ngrams & corpus_set
        overlap = containment(task_ngrams, corpus_set)
        sample = " ".join(sorted(matched)[0]) if matched else ""
        results.append(
            TaskContamination(
                task_id=task.id,
                overlap=overlap,
                matched_ngrams=len(matched),
                total_ngrams=len(task_ngrams),
                flagged=bool(task_ngrams) and overlap >= threshold,
                sample_ngram=sample,
            )
        )
    return ContaminationReport(
        ngram_size=n,
        threshold=threshold,
        corpus_ngrams=len(corpus_set),
        tasks=results,
    )
