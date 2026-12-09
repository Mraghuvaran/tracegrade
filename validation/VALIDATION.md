# External validation: HumanEval

Run `20261207-162531-eb0118` - 2026-12-07 16:31 UTC

## Setup

- **Benchmark**: OpenAI HumanEval, 30 of 164 problems, deterministic subset (seed 13)
- **Model**: `qwen2.5-coder:3b` served by local Ollama (CPU, quantized)
- **Agent**: single chat completion, temperature 0.2, no tools, no retries
- **Trials**: 3 per task (90 graded programs)
- **Grader**: `SubprocessGrader` executes each candidate in an isolated Python process with a 10 s timeout and a denied-import guard
- **Excluded**: `subprocess`, `socket`, `shutil`, `pathlib`, `ctypes`, `importlib`, `multiprocessing`, `signal` imports in generated code (`os` and `sys` are allowed so legitimate solutions are not rejected)
- **Contamination**: Qwen reports 10-gram decontamination of HumanEval (arXiv:2409.12186), so a high score is not explained by verbatim leakage

## Results

| Metric | Value | 95% CI |
| --- | --- | --- |
| Pass@1 (trial mean) | 90.0% | 76.7% - 100.0% (task-cluster) |
| Row bootstrap (reference) | - | 83.3% - 95.6% |
| Mean score | 0.900 | 0.767 - 1.000 (task-cluster) |
| pass@k (k=3) | 90.0% | - |
| pass^k (all 3 trials) | 90.0% | - |
| Agent errors | 0.0% | - |

Trials within a task are correlated; the headline interval resamples whole tasks, so three trials of one task count as one task, not three independent samples.

- **ICC (single trial)**: 1.000 - 100.0% of score spread is real task signal
- **Trials needed** for 0.8 / 0.9 reliability: 1 / 1
- **Tokens**: 23,727 across 90 trials
- **Wall clock**: 6.6 min (4.9 s per passing trial)
- **API spend**: $0.00 (local CPU inference; no hosted provider)

## Comparison to the published baseline

- Reported pass@1 for `qwen2.5-coder:3b`: **84.1%**
- Measured here: **90.0%** (**+5.9 pp**; task-cluster 95% CI 76.7% - 100.0%)
- Task-cluster interval covers the baseline: **yes**
- Source: Qwen2.5-Coder Technical Report (arXiv:2409.12186), Table 16: HumanEval 84.1 for Qwen2.5-Coder-3B-Instruct

The published baseline lies inside this run's task-cluster interval, so this study is consistent with it; it does not demonstrate a benchmark-wide improvement.

**This is not a like-for-like reproduction.** Differences that can move the number in either direction:

1. **Quantization** - Ollama's default 4-bit weights are not the full-precision checkpoint the baseline reports.
2. **Sampling** - trials use temperature 0.2 (3 samples), not greedy decoding.
3. **Subset** - 30 of 164 problems; the interval above reflects only task sampling noise, not benchmark-wide variance.
4. **Prompting** - a chat system prompt asks for code only, whereas HumanEval baselines typically use raw completion prompts.
5. **Grading** - execution grading with an import guard can reject a program the reference harness would run (or vice versa).

The honest claim is: *a 30-task, execution-graded estimate that lands in the neighborhood of the published number*, not a leaderboard entry.

## Failure anatomy

- `AssertionError`: 3
- `NameError`: 3
- `AttributeError`: 3

## What the study caught

The first pass exposed two harness defects, both fixed before this run:

- `SubprocessGrader` passed non-ASCII trajectories through a locale pipe on Windows and crashed; it now serializes an ASCII-safe payload and uses UTF-8 pipes.
- The execution grader's import guard rejected legitimate `os` imports; `os` and `sys` are now allowed, while process/network/filesystem modules stay blocked.

The pre-fix run is retained under `artifacts/pre-fix/` for audit; the numbers above come from the fixed run.

## Artifacts

- Run JSON: `validation/artifacts/humaneval-20261207-162531-eb0118.json`
- HTML report: `validation/artifacts/humaneval-20261207-162531-eb0118.html`
- Markdown report: `validation/artifacts/humaneval-20261207-162531-eb0118.md`

Reproduce:

```bash
python validation/run_humaneval.py --limit 30 --trials 3 --concurrency 3
```
