# External validation: HumanEval

Run `20261209-065815-d747b9` - 2026-12-09 06:58 UTC

## Setup

- **Benchmark**: OpenAI HumanEval, 164 of 164 problems, deterministic subset (seed 13)
- **Model**: `subq-savant-1.4-free` served by OpenCode Go endpoint (hosted API)
- **Agent**: single chat completion, temperature 0.2, no tools, no retries
- **Trials**: 3 per task (492 graded programs)
- **Grader**: `SubprocessGrader` executes each candidate in an isolated Python process with a 10 s timeout and a denied-import guard
- **Excluded**: `subprocess`, `socket`, `shutil`, `pathlib`, `ctypes`, `importlib`, `multiprocessing`, `signal` imports in generated code (`os` and `sys` are allowed so legitimate solutions are not rejected)
- **Contamination**: not assessed for this model; n-gram overlap with HumanEval was not checked

## Results

| Metric | Value | 95% CI |
| --- | --- | --- |
| Pass@1 (trial mean) | 88.4% | 84.1% - 92.3% (task-cluster) |
| Row bootstrap (reference) | - | 85.6% - 91.3% |
| Mean score | 0.884 | 0.841 - 0.923 (task-cluster) |
| pass@k (k=3) | 95.7% | - |
| pass^k (all 3 trials) | 80.5% | - |
| Agent errors | 0.0% | - |

Trials within a task are correlated; the headline interval resamples whole tasks, so three trials of one task count as one task, not three independent samples.

- **ICC (single trial)**: 0.506 - 50.6% of score spread is real task signal
- **Trials needed** for 0.8 / 0.9 reliability: 4 / 9
- **Tokens**: 436,897 across 492 trials
- **Wall clock**: 10.7 min (1.5 s per passing trial)
- **API spend**: $0.0000 list cost (OpenCode Go allowance-metered; see usage metadata)

## Failure anatomy

- `empty completion`: 29
- `NameError`: 27
- `IndentationError`: 1

## What the study caught

The first pass exposed two harness defects, both fixed before this run:

- `SubprocessGrader` passed non-ASCII trajectories through a locale pipe on Windows and crashed; it now serializes an ASCII-safe payload and uses UTF-8 pipes.
- The execution grader's import guard rejected legitimate `os` imports; `os` and `sys` are now allowed, while process/network/filesystem modules stay blocked.

The pre-fix run is retained under `artifacts/pre-fix/` for audit; the numbers above come from the fixed run.

## Artifacts

- Run JSON: `validation/full-subq-savant-1.4-free/artifacts/humaneval-20261209-065815-d747b9.json`
- HTML report: `validation/full-subq-savant-1.4-free/artifacts/humaneval-20261209-065815-d747b9.html`
- Markdown report: `validation/full-subq-savant-1.4-free/artifacts/humaneval-20261209-065815-d747b9.md`

Reproduce:

```bash
python validation/run_humaneval.py --limit 30 --trials 3 --concurrency 3
```
