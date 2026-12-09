# Tracegrade

**Grade the whole trajectory, not just the answer.**

Tracegrade is an open-source Python framework for evaluating AI agents. It records what your agent *did* - every tool call, every step, the final answer - grades it with composable graders, and tells you whether a change made things better or worse, with confidence intervals instead of vibes.

[![PyPI](https://img.shields.io/pypi/v/tracegrade.svg)](https://pypi.org/project/tracegrade/)
[![Python](https://img.shields.io/pypi/pyversions/tracegrade.svg)](https://pypi.org/project/tracegrade/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![CI](https://github.com/Mraghuvaran/tracegrade/actions/workflows/ci.yml/badge.svg)](https://github.com/Mraghuvaran/tracegrade/actions)

- **Trajectory-level grading** - tool calls, argument matching, step budgets, final answers, JSON fields, LLM judges.
- **Execution-based evals** - drive agents inside stateful environments (subprocess adapter included) and grade what actually happened.
- **Multi-turn simulation** - tau-bench-style simulated users keep the conversation going so context-loss and premature-success failures surface.
- **Code-execution graders** - any program can grade a trajectory by reading JSON on stdin and returning a verdict.
- **Judge calibration** - compare judges against human labels with Cohen's kappa, MAE, rank correlation and a confusion matrix before you trust them.
- **Trace interop** - import existing OpenTelemetry GenAI spans or LangSmith runs instead of re-running your agent.
- **Benchmark adapters** - convert SWE-bench, tau-bench, GAIA, WebArena or generic records into task suites, and split them into reproducible held-out sets.
- **Any agent** - an agent is just a callable `(Task) -> Trajectory | str`. Wrap LangGraph, smolagents, AutoGen, your own loop, or a scripted baseline in three lines.
- **Statistically honest** - multi-trial runs report `pass@k`, `pass^k`, bootstrap confidence intervals, paired significance tests, and a minimum detectable effect.
- **Noise decomposition** - ICC and task-vs-trial variance components tell you how many trials a reliable ranking actually needs.
- **Robustness testing** - re-run under prompt injection, distractors and formatting noise; get a retention score and the regressed tasks.
- **Cost economics** - price a run per model and report cost per trial and per *successful* trial, not just token counts.
- **Decision-grade analytics** - one `insights` payload (and viewer panel) with ICC reliability, cost per pass, failure anatomy, latency percentiles and confidence bands.
- **Inference beyond p-values** - sign-flip permutation tests, TOST equivalence ("no meaningful change"), stratified bootstrap and group-sequential stopping rules.
- **Task slices** - per-slice metrics by any metadata tag (`split`, `difficulty`, `domain`) with a stratified confidence interval, so a pooled average cannot hide a weak slice.
- **Contamination checks** - n-gram overlap between task inputs and a reference corpus, with a CI gate.
- **Trajectory diagnostics** - tool-error and redundant-call rates, tokens per successful trial, and score consistency.
- **Regression gates** - diff two runs task-by-task and fail CI when an agent change makes something worse.
- **Local trace viewer** - `tracegrade serve` opens a password-protected web UI for browsing runs, traces, tool calls and grades.
- **Zero lock-in** - runs are plain JSON; reports are self-contained HTML/Markdown; no hosted service required.

## Install

```bash
pip install tracegrade
```

Optional extras: `pip install "tracegrade[yaml]"` for YAML task files, `"tracegrade[judge]"` for the OpenAI judge helper.

From source:

```bash
git clone https://github.com/Mraghuvaran/tracegrade.git
cd tracegrade
pip install -e ".[dev]"
```

## 60-second quickstart

```bash
tracegrade init
tracegrade run tasks.jsonl --agent agent:my_agent
```

`init` writes an example suite and a dependency-free toy agent, so this works with no API key. You'll get a summary like:

```
tracegrade - tasks - 20261207-101412-9235bd
+----------------------------------------------------+
| Metric            | Value                          |
|-------------------+--------------------------------|
| Agent             | agent:my_agent                 |
| Tasks / trials    | 3 / 3                          |
| Pass rate         | 100.0%  95% CI 100.0% - 100.0%  |
| pass@k / pass^k   | 100.0% / 100.0%                |
| Mean score        | 1.000  95% CI 1.000 - 1.000     |
| Errors            | 0.0%                           |
| Latency p50 / p95 | 0.00s / 0.00s                  |
| Tokens            | 0                              |
| Tool calls        | 1                              |
+----------------------------------------------------+
```

## Define a suite

Tasks are JSONL, JSON, or YAML. Each task has an input, optional expected signals, and optional grader specs:

```json
{"id": "capital-france", "input": "What is the capital of France?", "graders": [{"type": "contains", "needles": ["Paris"]}]}
{"id": "weather-tool", "input": "Check the weather in Paris and summarize.", "tools": ["get_weather"], "graders": [{"type": "tool_sequence", "expected": ["get_weather"], "mode": "subset"}, {"type": "max_steps", "max_steps": 4}]}
{"id": "json-extract", "input": "Return the city and country as JSON: Paris, France.", "graders": [{"type": "json_valid"}, {"type": "json", "expected": {"city": "Paris", "country": "France"}}]}
```

If a task declares no graders, Tracegrade infers sensible defaults from `expected` (`answer` → exact match, `contains` → contains, `tools` → tool sequence, `json` → JSON fields) and falls back to a non-empty answer smoke test.

## Benchmarks and splits

Bring an existing benchmark instead of rewriting it:

```bash
tracegrade import-benchmark swebench.jsonl --format swe-bench --out tasks.jsonl
tracegrade split tasks.jsonl --out-dir splits --ratios 0.6,0.2,0.2 --seed 7
```

Adapters exist for `swe-bench`, `tau-bench`, `gaia`, `webarena` and `generic` (auto-detected by default). Adapters preserve expected values and metadata rather than inventing graders, so you stay in control of scoring. `split` is seeded: the same tasks, ratios and seed always produce the same held-out partition, which is what makes a test split reproducible.

## Write an agent adapter

Any callable works. Return a full `Trajectory` when you want tool-level grading, or just a string for answer-level evals:

```python
from tracegrade import Task, ToolCall, Trajectory

def my_agent(task: Task) -> Trajectory:
    trajectory = Trajectory()
    trajectory.add_step(
        role="assistant",
        content="Looking that up.",
        tool_calls=[ToolCall(name="search", arguments={"query": task.prompt})],
    )
    trajectory.add_step(role="tool", content="Paris is the capital of France.")
    answer = "The capital of France is Paris."
    trajectory.add_step(role="assistant", content=answer)
    trajectory.final_answer = answer
    return trajectory
```

```bash
tracegrade run tasks.jsonl --agent agent:my_agent --trials 3
```

For OpenAI-compatible tool loops there is a ready-made adapter:

```python
from openai import OpenAI
from tracegrade.agents import ToolLoopAgent

agent = ToolLoopAgent(
    client=OpenAI(),
    model="gpt-4o-mini",
    tools=[{"type": "function", "function": {"name": "get_weather", "parameters": {"type": "object", "properties": {"city": {"type": "string"}}}}}],
    handlers={"get_weather": lambda city: f"Sunny in {city}"},
    system_prompt="Use tools when they help.",
)
```

## Built-in graders

| Type | Grades | Key options |
| --- | --- | --- |
| `exact` | Final answer equals an expected value | `field`, `expected`, `case_sensitive` |
| `contains` | Required substrings in the final answer (partial credit) | `needles`, `field`, `require_all` |
| `regex` | Final answer matches a pattern | `pattern`, `field`, `flags` |
| `json_valid` | Final answer contains parseable JSON | - |
| `json` | Expected JSON fields appear with matching values | `expected`, `field` |
| `tool_sequence` | Tool-call order: `exact`, `subsequence`, or `subset` | `expected`, `mode` |
| `forbidden_tools` | No forbidden tool was called | `forbidden` |
| `tool_args` | Tools were called with matching arguments (subset match) | `expected` |
| `max_steps` | Trajectory finished within a step budget | `max_steps` |
| `no_error` | Agent reported no error | - |
| `non_empty_answer` | The agent produced any final answer | - |
| `llm_judge` | Rubric-based LLM judging via any judge callable | `judge`, `rubric`, `pass_threshold` |
| `subprocess` | A command grades the JSON task + trajectory | `command`, `timeout_s`, `shell`, `env`, `pass_exit_codes` |
| `weighted` | Weighted average of nested graders | `graders`, `threshold` |
| `all_of` / `any_of` | Boolean composition of nested graders | `graders` |

List them anytime with `tracegrade list-graders`.

### Composing graders

Specs nest, so a suite can express "70% correctness, 30% efficiency" without code:

```json
{
  "type": "weighted",
  "threshold": 0.7,
  "graders": [
    {"grader": {"type": "contains", "needles": ["Paris"]}, "weight": 2},
    {"grader": {"type": "tool_sequence", "expected": ["search"], "mode": "subset"}, "weight": 1},
    {"grader": {"type": "max_steps", "max_steps": 6}, "weight": 1}
  ]
}
```

Pass ad-hoc graders on the CLI with `--grader '{"type": "max_steps", "max_steps": 5}'`.

### LLM judges

Tracegrade stays model-agnostic: a judge is any `Callable[[str], str]`.

```python
from tracegrade import LLMJudgeGrader, run_suite
from tracegrade.graders import judge_from_openai

judge = LLMJudgeGrader(
    judge=judge_from_openai(model="gpt-4o-mini"),
    rubric="The answer must cite which tool produced each fact, and must not invent data.",
    pass_threshold=0.8,
)
run = run_suite(tasks, agent, [judge])
```

The judge prompt includes the task, rubric, final answer, tool names, and a compact trajectory excerpt. Set `samples=3` to grade each trajectory three times and aggregate (`mean`, `median` or `min`) - the report includes per-sample scores and an agreement measure, because judge alignment degrades on harder agentic tasks. Unparseable judge output and judge exceptions become zero scores with a rationale - they never crash a run.

### Judge calibration

Before trusting a judge, check it against human labels:

```bash
tracegrade calibrate labels.jsonl --grader '{"type": "llm_judge", "judge": "my_judges:grade", "rubric": "..."}' --min-kappa 0.6
```

Each line of `labels.jsonl` is `{"task": {...}, "trajectory": {...}, "human_score": 0.0-1.0}`. The report shows raw agreement, Cohen's kappa with its Landis-Koch interpretation, mean absolute error, Spearman rank correlation, the pass/fail confusion matrix, and the individual disagreements so you can read the cases the judge gets wrong. `--min-kappa` exits with code 1 when the judge is not trustworthy enough, so calibration gates CI like any other check.

## Multiple trials and reliability

Agent evals are noisy, and a single pass rate hides it. Run each task several times:

```bash
tracegrade run tasks.jsonl --agent agent:my_agent --trials 5 --concurrency 4
```

Then the summary reports:

- **pass@k** - fraction of tasks where at least one of k trials passed (capability).
- **pass^k** - fraction of tasks where *all* k trials passed (reliability).
- **95% CI** - percentile bootstrap interval on the pass rate and mean score.
- **per-task variance** - stored in the run artifact and shown in reports.

A high pass@k with a low pass^k means the agent *can* do the task but isn't dependable - exactly the distinction a leaderboard hides. This follows the reliability argument in [*Agent Evaluation Reliability: More Tasks Won't (Always) Fix An Agent Leaderboard*](https://arxiv.org/abs/2610.00651) and [*On Randomness in Agentic Evals*](https://arxiv.org/abs/2602.07150), which finds pass@1 variance of several points even at temperature 0.

`tracegrade compare` also runs a **paired bootstrap** over per-task score deltas and reports a 95% CI, a two-sided p-value, and the minimum detectable effect - so a "+2%" is not mistaken for progress when the run could only detect ±8%.

### Variance decomposition

More trials are not always the answer. `tracegrade variance` splits a run into between-task signal and within-task noise, and reports the ICC - the reliability of a single trial - plus the Spearman-Brown projection of how many trials are needed for 0.8 / 0.9 reliability:

```bash
tracegrade variance .tracegrade/runs/<run>.json --metric pass
```

An ICC near 0 means your leaderboard is mostly noise and adding tasks will not fix it; an ICC near 1 means one trial is nearly as good as many.

## Statistical inference

`tracegrade compare` reports a bootstrap p-value, but a p-value alone does not tell you whether a null result means "no effect" or "not enough data". Tracegrade adds four procedures:

```python
from tracegrade import sign_flip_test, tost_equivalence, stratified_bootstrap_ci, sequential_decision

deltas = [c - b for b, c in zip(baseline_scores, candidate_scores)]
sign_flip_test(deltas)                      # distribution-free permutation p
tost_equivalence(deltas=deltas, margin=0.05)  # is the change within ±0.05?
stratified_bootstrap_ci({"easy": easy_scores, "hard": hard_scores})
sequential_decision(p_value=0.02, look=2, planned_looks=4)  # may we stop early?
```

- **Sign-flip permutation test** - exact under exchangeability, so it stays honest with a dozen tasks where a t-test would not.
- **TOST equivalence** - two one-sided tests against a margin. `compare` runs it automatically (`equivalence_margin=0.05` by default) and reports `equivalent` alongside `significant`, so "no detectable change" and "provably no meaningful change" are different sentences.
- **Stratified bootstrap** - resamples inside each task category, so a suite dominated by easy tasks cannot mask a regression in a hard stratum.
- **Cluster bootstrap** - resamples whole tasks, so repeated trials are not counted as independent evidence; this is the honest interval when trials within a task correlate.
- **Two-metric comparison** - `compare` runs the same bootstrap, sign-flip and TOST machinery on both pass rate and mean score, so a large pass-rate move cannot hide behind a flat score. `tracegrade report <candidate> --compare <baseline> --html out.html` renders the decision as a standalone document.
- **Group-sequential boundaries** - O'Brien-Fleming or Pocock alpha spending, so interim looks do not inflate Type I error.

The viewer's Compare view surfaces all four in a decision strip above the task table.

## Task slices

A suite average hides where an agent fails. Tag tasks with metadata and slice:

```json
{"id": "multi-hop", "input": "...", "metadata": {"split": "test", "difficulty": "hard"}}
```

```bash
tracegrade slices .tracegrade/runs/<run>.json --by split
tracegrade slices .tracegrade/runs/<run>.json --list        # available keys
tracegrade slices .tracegrade/runs/<run>.json --by difficulty --json slices.json
```

Each slice reports tasks, trials, pass rate, mean score and its own bootstrap interval, plus a **stratified** pooled interval computed by resampling inside each slice. Per-trial metadata is recorded from 0.9.0 onward; older artifacts can be sliced by passing the suite's tasks to `slice_run(run, "split", tasks=tasks)`. The viewer shows the same table with a `Group by` selector.

## Contamination checks

A benchmark stops measuring capability once its answers leak into training. Check literal overlap between task inputs and a reference corpus:

```bash
tracegrade contamination tasks.jsonl --corpus training-dump.txt --ngram 13 --threshold 0.5
tracegrade contamination tasks.jsonl --corpus crawl.txt --fail-on-contamination   # CI gate
```

Overlap is `|task n-grams ∩ corpus n-grams| / |task n-grams|`, reported per task with a matched sample so a flag is reviewable. Exact n-gram overlap is a conservative signal: paraphrased leakage will not be caught, and a short shared boilerplate phrase can be. Tasks shorter than `n` tokens are reported as unchecked rather than as 0% overlap.

## External validation

`validation/` contains a reproducible study on a public benchmark: 30 HumanEval
tasks, three trials each, a real model served by local Ollama, and execution
grading through `SubprocessGrader`. The report includes pass@1 with a 95%
interval, pass@k, pass^k, ICC, token use and an explicit, caveated comparison
to the model's published baseline.

```bash
ollama pull qwen2.5-coder:3b
python validation/run_humaneval.py --limit 30 --trials 3 --concurrency 3
```

**Measured (2026-12-07):** **90.0%** trial-mean pass@1 over 90 execution-graded
programs. The **task-cluster 95% CI is 76.7–100%**, so the **+5.9 pp** point
estimate against the 84.1 reported for Qwen2.5-Coder-3B-Instruct (Table 16) is
consistent with the baseline, not a demonstrated improvement. The naive row
bootstrap (83.3–95.6) understates uncertainty because trials within a task are
correlated. ICC was 1.000, API spend was $0.00, and the study caught two real
grader bugs — a Windows non-ASCII crash and an over-broad import guard — both
fixed with regression tests.

**Full benchmark (2026-12-09):** all 164 HumanEval tasks x 3 trials via the
OpenCode Go endpoint (`--provider go`), execution-graded with a 3072-token
budget. DeepSeek V4.1 Flash: **87.2%** (task-cluster 95% CI 82.5-91.1).
SubQ Savant 1.4 Free: **88.4%** (84.2-92.3). Paired per-task delta
(SubQ - DeepSeek): +1.2 pp (95% CI -1.8 to +4.3, sign-flip p=0.506) -
inconclusive. No verified published baselines exist for these hosted models,
so these are absolute estimates with intervals, not leaderboard claims.
A first pass at a 768-token budget truncated reasoning (73-99 empty
completions); those capped artifacts are retained under `artifacts/capped-768/`
and superseded by the fair-budget reruns. See
[validation/FULL_VALIDATION.md](validation/FULL_VALIDATION.md).

**Local full benchmark (2026-12-09):** `qwen2.5-coder:3b` via local Ollama
(4-bit CPU) on all 164 tasks x 3 trials: **82.5%** (task-cluster 95% CI
76.8-88.0), ICC 0.916. The published 84.1 baseline sits inside the interval
(-1.6 pp point delta) — consistent, not a demonstrated difference. Artifacts
in `validation/full-qwen2.5-coder-3b/`.

See [validation/VALIDATION.md](validation/VALIDATION.md) for the measured
numbers and [validation/README.md](validation/README.md) for the isolation
and reproduction details.

## Robustness testing

A pass rate on the original tasks says nothing about behaviour when the input changes. `tracegrade robust` re-runs the suite under deterministic perturbations and reports retained performance:

```bash
tracegrade robust tasks.jsonl --agent agent:my_agent --fail-under 0.8
```

Built-in perturbations: `injection` (an adversarial instruction appended to the input), `distractor` (irrelevant-but-plausible context), and `formatting` (whitespace noise). The report gives each perturbation's pass rate, retention vs baseline, the regressed tasks, and a mean robustness score. `--fail-under` turns it into a CI gate, and `run_robustness(tasks, agent)` is the same thing from Python.

## Diagnostics

```bash
tracegrade diagnose .tracegrade/runs/<run>.json --json profile.json --markdown profile.md
```

Profiles a run beyond pass rates: tool-error rate, redundant (consecutive duplicate) tool calls, mean step spread, tokens per passed trial, score consistency across trials, and the minimum detectable effect. This follows the reliability framing in [*Towards a Science of AI Agent Reliability*](https://arxiv.org/abs/2602.16666): one success number hides operational flaws, so consistency and cost get reported alongside accuracy.

## Execution-based evals

Static grading only sees what the agent produced; execution-based evals see what happens when it acts. An environment is anything with `reset(task)`, `step(action)` and `close()`, returning an `Observation(text, done, reward, info)`:

```python
from tracegrade import Observation, Task, run_environment

class Counter:
    def reset(self, task):
        self.value = 0
        return Observation("count is 0")
    def step(self, action):
        self.value += 1
        return Observation(f"count is {self.value}", reward=1.0, done=self.value >= 3)
    def close(self):
        pass

result = run_environment(Task(id="count", input="count to three"), Counter(), my_policy)
print(result.total_reward, result.trajectory.final_answer)
```

`SubprocessEnvironment(command)` speaks newline-delimited JSON to a child process, so a sandbox, simulator or harness in any language can serve as the environment. Timeouts, early exits and invalid JSON become recorded trajectory errors, never crashes.

## Multi-turn user simulation

Some failures only appear across turns. `run_conversation` alternates an agent with a user simulator until either side emits the stop marker (`###STOP###`) or the turn budget is exhausted:

```python
from tracegrade import ScriptedUser, run_conversation

result = run_conversation(task, my_agent_reply, ScriptedUser(["It's order 42.", "Thanks!"]), max_turns=6)
print(result.stopped_by, result.trajectory.final_answer)
```

A simulator is anything with `respond(conversation) -> str`; `CallableUser` wraps an LLM call, `ScriptedUser` keeps tests deterministic.

## Import existing traces

Already have traces? Convert them instead of re-running:

```python
import json
from tracegrade import trajectory_from_langsmith, trajectory_from_otel

otel_trajectory = trajectory_from_otel(json.load(open("otlp-trace.json")))
langsmith_trajectory = trajectory_from_langsmith(json.load(open("langsmith-run.json")))
```

OTel import understands OTLP JSON exports and flat span lists, GenAI attributes (`gen_ai.operation.name`, `gen_ai.tool.name`, `gen_ai.output.messages`, token usage), span ordering and error statuses. LangSmith import walks nested `child_runs`, mapping LLM turns to assistant steps and tool runs to tool steps.

## Cost tracking

Token counts are not a budget. `tracegrade cost` prices a run with approximate first-party list prices and reports the unit economics that decide adoption:

```bash
tracegrade cost .tracegrade/runs/<run>.json --model gpt-4o-mini
```

You get total spend, cost per trial and cost per *passed* trial - the number to compare when a change buys accuracy with more tokens. Override prices for private or self-hosted models with `--input-price` / `--output-price` (USD per 1M tokens). From Python: `run_cost(run, "gpt-4o-mini")` returns the same report, and `MODEL_PRICES` is a plain dict you can extend.

## Local trace viewer

```bash
tracegrade serve                 # http://127.0.0.1:8321
tracegrade serve --open          # opens your browser
```

A local, password-protected web UI over `.tracegrade/runs`:

- run list with pass-rate meters, suites, agents and timestamps, sortable by any column and filterable by suite;
- leaderboard ranking every agent by mean pass rate across runs;
- a command palette (`Ctrl/Cmd+K`) for jumping to runs and views;
- **signal panel** per run: ICC reliability gauge with trials-needed projection, unit economics (cost per passed trial), failure anatomy by grader, latency percentiles, and confidence-interval bands for pass rate and mean score;
- **slice panel** per run: group by any metadata tag and compare pass rates, scores and intervals across slices;
- per-task confidence bands, and a trace inspector with every trial, step, tool call, argument payload, grade and rationale;
- run comparison view with regressions highlighted;
- no external services, no telemetry, and every asset served locally.

The login password is printed in the terminal at startup (or pass `--password`, or set `TRACEGRADE_PASSWORD`). Sessions are HMAC-signed, HttpOnly and SameSite=Strict; the server binds to loopback by default.

The same analytics are available as JSON at `GET /api/runs/<run_id>/insights` (reliability, cost, latency, failure anatomy, per-task intervals, and task-cluster intervals under `cluster`), at `GET /api/runs/<run_id>/slices?by=split` for per-slice metrics, and from Python via `run_insights(run)` and `slice_run(run, key)`.

The viewer and landing page follow the eval-lab instrument direction documented in [docs/EVAL_UI_RESEARCH.md](docs/EVAL_UI_RESEARCH.md), based on a survey of Braintrust, W&B Weave, Arize Phoenix, Artificial Analysis, SWE-bench, METR and Inspect.

## Compare runs and gate CI

Every run is a JSON artifact. Diff a baseline against a candidate:

```bash
tracegrade run tasks.jsonl --agent agent:my_agent --output baseline.json
tracegrade run tasks.jsonl --agent agent:my_agent --output candidate.json
tracegrade compare baseline.json candidate.json --threshold 0.05 --fail-on-regression
```

Exit code is `1` when any task regressed, so it drops straight into CI:

```yaml
- name: Agent eval regression gate
  run: |
    tracegrade run evals/tasks.jsonl --agent agent:my_agent --output candidate.json
    tracegrade compare evals/baseline.json candidate.json --threshold 0.05 --fail-on-regression --markdown summary.md
```

Each task is classified as `regressed`, `improved`, `unchanged`, `added`, or `removed`, using pass-rate and mean-score deltas. The comparison runs paired bootstrap, sign-flip and TOST inference on **both** metrics, so a large pass-rate move cannot hide behind a flat mean score.

## Reports

```bash
tracegrade run tasks.jsonl --agent agent:my_agent --html report.html --markdown report.md
tracegrade report .tracegrade/runs/<run>.json --html report.html
```

The HTML report is a single self-contained file (inline CSS, no JavaScript): summary cards, per-task score bars, every grader rationale, errors, and the run configuration. Safe to attach to CI artifacts, email, or a PR comment.

For a decision document, render a comparison:

```bash
tracegrade report candidate.json --compare baseline.json --html comparison.html
```

The comparison report leads with a plain-language verdict, then a two-row evidence table (pass rate and mean score, each with delta, 95% CI, bootstrap p, sign-flip p, MDE and TOST), then the per-task deltas. It is self-contained and print-friendly.

## Programmatic API

```python
from tracegrade import ContainsGrader, StepEfficiencyGrader, diagnose_run, run_suite

run = run_suite(
    tasks,
    agent=my_agent,
    graders=[ContainsGrader(needles=["Paris"]), StepEfficiencyGrader(max_steps=5)],
    suite_name="smoke",
    trials=3,
    concurrency=4,
    metadata={"model": "gpt-4o-mini", "scaffold": "v2"},
)

print(run.pass_rate, run.pass_hat_k, run.pass_rate_ci)
print(run.task_aggregates()["capital-france"].mean_score)
print(diagnose_run(run).to_dict())  # tool hygiene, cost per pass, consistency, MDE

from tracegrade.storage import save_run
path = save_run(run)  # .tracegrade/runs/<run_id>.json
```

Everything in a run is serializable: tasks, trajectories, tool calls and arguments, usage, grades, latency, and the run configuration.

## Run artifacts

```
.tracegrade/runs/20261207-101412-9235bd.json
```

Each artifact records the agent, suite, config (trials, concurrency, retries, Python, platform), metadata tags (`--tag model=...`), summary metrics, and every trial's trajectory and grades. It also stores a reproducibility snapshot: Tracegrade version, Python/platform, the SHA-256 of the task file, and the git commit/branch/dirty state when run inside a repository. Because evaluation conditions confound results, Tracegrade records them: two runs are only comparable when you know what differed.

## Design notes

Tracegrade's design is informed by recent work on agent-evaluation methodology:

- [*The Necessity of a Unified Framework for LLM-Based Agent Evaluation*](https://arxiv.org/abs/2602.03238) - evaluation outcomes are confounded by prompts, toolsets, and environment; Tracegrade records run configuration and grades the trajectory, not just the output.
- [*Agent Evaluation Reliability: More Tasks Won't (Always) Fix An Agent Leaderboard*](https://arxiv.org/abs/2610.00651) - reliability is claim-dependent; multi-trial `pass^k` and bootstrap intervals make uncertainty visible.
- [*On Randomness in Agentic Evals*](https://arxiv.org/abs/2602.07150) - single-run pass@1 varies by several points even at temperature 0; run multiple trials and report the full pass@k / pass^k envelope.
- [*Towards a Science of AI Agent Reliability*](https://arxiv.org/abs/2602.16666) - one success metric hides operational flaws; Tracegrade profiles consistency, tool errors, redundancy and cost per success.
- [*AgentJudgeBench*](https://arxiv.org/abs/2608.26623) - LLM judge alignment degrades with task difficulty; judges support multi-sample self-consistency and report agreement.
- [*MASEval*](https://arxiv.org/abs/2603.08835) - the whole system is the unit of analysis; since an agent is just a callable, you can swap scaffolds and compare runs directly.

## Roadmap

- Hosted dashboard (upload run artifacts, compare across a team)
- Dataset versioning and cross-team task slicing
- More environment adapters (Docker sandbox, browser/WebArena driver)

## Contributing

Issues and PRs welcome. Run `pip install -e ".[dev]"`, then `ruff check .` and `pytest`.

## License

MIT - see [LICENSE](LICENSE).
