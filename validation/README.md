# External validation

This directory contains the evidence that Tracegrade measures something real:
a public benchmark, a real model, execution grading, and a published report
with confidence intervals.

## Study

| | |
| --- | --- |
| Benchmark | OpenAI HumanEval (164 problems), deterministic 30-task subset |
| Model | `qwen2.5-coder:3b` via local Ollama (CPU, quantized) |
| Trials | 3 per task, temperature 0.2 |
| Grading | `SubprocessGrader` executes each candidate with a 10 s timeout and a denied-import guard |
| Report | `VALIDATION.md` plus a standalone HTML report and the run JSON |
| Interval | Task-cluster bootstrap: whole tasks are resampled, because trials within a task are correlated |

## Run it

```bash
# Prerequisite: a local Ollama server with the model pulled
ollama pull qwen2.5-coder:3b

python validation/run_humaneval.py --limit 30 --trials 3 --concurrency 3
```

Outputs:

- `VALIDATION.md` - setup, results, confidence intervals, ICC, baseline delta, caveats.
- `artifacts/humaneval-<run_id>.json` - the run artifact, loadable by `tracegrade serve`.
- `artifacts/humaneval-<run_id>.html` - standalone report.
- `data/HumanEval.jsonl` - cached benchmark release (not committed).

## Isolation

Generated code runs in a separate Python process (`python -I`) with a hard
timeout and `builtins.__import__` patched to reject `subprocess`, `socket`,
`shutil`, `pathlib`, `ctypes`, `importlib`, `multiprocessing` and `signal`.
`os` and `sys` are allowed: legitimate HumanEval solutions import them, and
blocking them would bias the benchmark rather than protect the machine.

This is **process isolation for measurement, not a security sandbox**. A
determined program can still consume CPU or memory, and the import guard is a
guardrail against accidental side effects. Use a container or VM for models
you do not trust.

## Why the comparison is stated as a neighborhood

The published pass@1 for a model is measured with full-precision weights,
greedy decoding, raw completion prompts and the reference harness. This study
uses 4-bit weights, sampled decoding, a chat prompt and a 30-task subset. The
report lists each difference; the interval covers task-sampling noise only.
