# External validation: HumanEval

Run `20261209-064732-75b5da` - 2026-12-09 06:47 UTC

## Setup

- **Benchmark**: OpenAI HumanEval, 164 of 164 problems, deterministic subset (seed 13)
- **Model**: `deepseek-v4.1-flash` served by OpenCode Go endpoint (hosted API)
- **Agent**: single chat completion, temperature 0.2, no tools, no retries
- **Trials**: 3 per task (492 graded programs)
- **Grader**: `SubprocessGrader` executes each candidate in an isolated Python process with a 10 s timeout and a denied-import guard
- **Excluded**: `subprocess`, `socket`, `shutil`, `pathlib`, `ctypes`, `importlib`, `multiprocessing`, `signal` imports in generated code (`os` and `sys` are allowed so legitimate solutions are not rejected)
- **Contamination**: not assessed for this model; n-gram overlap with HumanEval was not checked

## Results

| Metric | Value | 95% CI |
| --- | --- | --- |
| Pass@1 (trial mean) | 87.2% | 82.5% - 91.1% (task-cluster) |
| Row bootstrap (reference) | - | 84.1% - 90.2% |
| Mean score | 0.872 | 0.825 - 0.911 (task-cluster) |
| pass@k (k=3) | 95.1% | - |
| pass^k (all 3 trials) | 80.5% | - |
| Agent errors | 0.0% | - |

Trials within a task are correlated; the headline interval resamples whole tasks, so three trials of one task count as one task, not three independent samples.

- **ICC (single trial)**: 0.565 - 56.5% of score spread is real task signal
- **Trials needed** for 0.8 / 0.9 reliability: 4 / 7
- **Tokens**: 371,993 across 492 trials
- **Wall clock**: 5.1 min (0.7 s per passing trial)
- **API spend**: $0.3530 list cost (OpenCode Go allowance-metered; see usage metadata)

## Failure anatomy

- `NameError`: 40
- `empty completion`: 21
- `AssertionError`: 2

## What the study caught

The first pass exposed two harness defects, both fixed before this run:

- `SubprocessGrader` passed non-ASCII trajectories through a locale pipe on Windows and crashed; it now serializes an ASCII-safe payload and uses UTF-8 pipes.
- The execution grader's import guard rejected legitimate `os` imports; `os` and `sys` are now allowed, while process/network/filesystem modules stay blocked.

The pre-fix run is retained under `artifacts/pre-fix/` for audit; the numbers above come from the fixed run.

## Artifacts

- Run JSON: `validation/full-deepseek-v4.1-flash/artifacts/humaneval-20261209-064732-75b5da.json`
- HTML report: `validation/full-deepseek-v4.1-flash/artifacts/humaneval-20261209-064732-75b5da.html`
- Markdown report: `validation/full-deepseek-v4.1-flash/artifacts/humaneval-20261209-064732-75b5da.md`

Reproduce:

```bash
python validation/run_humaneval.py --limit 30 --trials 3 --concurrency 3
```
