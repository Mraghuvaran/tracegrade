# Tracegrade

**Grade the whole trajectory, not just the answer.**

Tracegrade is an open-source Python framework for evaluating AI agents. It records what your agent *did* - every tool call, every step, the final answer - grades it with composable graders, and tells you whether a change made things better or worse, with confidence intervals instead of vibes.

[![PyPI](https://img.shields.io/pypi/v/tracegrade.svg)](https://pypi.org/project/tracegrade/)
[![Python](https://img.shields.io/pypi/pyversions/tracegrade.svg)](https://pypi.org/project/tracegrade/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![CI](https://github.com/Mraghuvaran/tracegrade/actions/workflows/ci.yml/badge.svg)](https://github.com/Mraghuvaran/tracegrade/actions)

- **Trajectory-level grading** - tool calls, argument matching, step budgets, final answers, JSON fields, LLM judges.
- **Any agent** - an agent is just a callable `(Task) -> Trajectory | str`. Wrap LangGraph, smolagents, AutoGen, your own loop, or a scripted baseline in three lines.
- **Statistically honest** - multi-trial runs report `pass@k`, `pass^k`, and bootstrap 95% confidence intervals.
- **Regression gates** - diff two runs task-by-task and fail CI when an agent change makes something worse.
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

The judge prompt includes the task, rubric, final answer, tool names, and a compact trajectory excerpt. Unparseable judge output and judge exceptions become zero scores with a rationale - they never crash a run.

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

A high pass@k with a low pass^k means the agent *can* do the task but isn't dependable - exactly the distinction a leaderboard hides. This follows the reliability argument in [*Agent Evaluation Reliability: More Tasks Won't (Always) Fix An Agent Leaderboard*](https://arxiv.org/abs/2610.00651).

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

Each task is classified as `regressed`, `improved`, `unchanged`, `added`, or `removed`, using pass-rate and mean-score deltas.

## Reports

```bash
tracegrade run tasks.jsonl --agent agent:my_agent --html report.html --markdown report.md
tracegrade report .tracegrade/runs/<run>.json --html report.html
```

The HTML report is a single self-contained file (inline CSS, no JavaScript): summary cards, per-task score bars, every grader rationale, errors, and the run configuration. Safe to attach to CI artifacts, email, or a PR comment.

## Programmatic API

```python
from tracegrade import ContainsGrader, StepEfficiencyGrader, run_suite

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

from tracegrade.storage import save_run
path = save_run(run)  # .tracegrade/runs/<run_id>.json
```

Everything in a run is serializable: tasks, trajectories, tool calls and arguments, usage, grades, latency, and the run configuration.

## Run artifacts

```
.tracegrade/runs/20261207-101412-9235bd.json
```

Each artifact records the agent, suite, config (trials, concurrency, retries, Python, platform), metadata tags (`--tag model=...`), summary metrics, and every trial's trajectory and grades. Because evaluation conditions confound results, Tracegrade records them: two runs are only comparable when you know what differed.

## Design notes

Tracegrade's design is informed by recent work on agent-evaluation methodology:

- [*The Necessity of a Unified Framework for LLM-Based Agent Evaluation*](https://arxiv.org/abs/2602.03238) - evaluation outcomes are confounded by prompts, toolsets, and environment; Tracegrade records run configuration and grades the trajectory, not just the output.
- [*Agent Evaluation Reliability: More Tasks Won't (Always) Fix An Agent Leaderboard*](https://arxiv.org/abs/2610.00651) - reliability is claim-dependent; multi-trial `pass^k` and bootstrap intervals make uncertainty visible.
- [*MASEval*](https://arxiv.org/abs/2603.08835) - the whole system is the unit of analysis; since an agent is just a callable, you can swap scaffolds and compare runs directly.

## Roadmap

- Hosted dashboard (upload run artifacts, compare across a team)
- Dataset versioning and task-level slicing
- Cost budgets and per-model pricing
- Importers for OpenTelemetry / LangSmith traces
- Sandboxed code-execution graders
- Judge calibration against human labels

## Contributing

Issues and PRs welcome. Run `pip install -e ".[dev]"`, then `ruff check .` and `pytest`.

## License

MIT - see [LICENSE](LICENSE).
