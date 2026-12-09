import type { CSSProperties } from "react";

import { CopyButton } from "@/components/CopyButton";
import { RevealObserver } from "@/components/RevealObserver";
import {
  ArrowUpRight,
  GitHubIcon,
  LockIcon,
} from "@/components/icons";

const GITHUB = "https://github.com/Mraghuvaran/tracegrade";
const RELEASES = `${GITHUB}/releases`;
const VALIDATION = `${GITHUB}/tree/main/validation`;
const VALIDATION_MD = `${GITHUB}/blob/main/validation/VALIDATION.md`;
const VALIDATION_JSON = `${GITHUB}/blob/main/validation/results.json`;
const VALIDATION_ARTIFACT = `${GITHUB}/blob/main/validation/artifacts/humaneval-20261207-162531-eb0118.json`;
const VIEWER_GUIDE = `${GITHUB}#local-trace-viewer`;
const LICENSE = `${GITHUB}/blob/main/LICENSE`;
const ISSUES = `${GITHUB}/issues`;
const PYPI = "https://pypi.org/project/tracegrade/";
const README = `${GITHUB}#readme`;

const RECORD_ID = "20261207-101412-9235bd";

const DEMO_RUNS = [
  {
    rank: "01",
    suite: "support-agent",
    runId: "20261207-104559-6b468d",
    agent: "support_agent_v2",
    model: "gpt-5",
    passRate: 83.3,
    ciLow: 66.7,
    ciHigh: 100.0,
    cost: "$0.0049",
    tokens: "29.5k",
    trials: 18,
    tasks: 6,
    date: "2026-12-07",
    time: "07:45Z",
  },
  {
    rank: "02",
    suite: "research-agent",
    runId: "demo-research-0807",
    agent: "research_agent_v1",
    model: "gpt-5",
    passRate: 66.7,
    ciLow: 40.0,
    ciHigh: 86.7,
    cost: "$0.0054",
    tokens: "19.2k",
    trials: 15,
    tasks: 5,
    date: "2026-12-07",
    time: "14:55Z",
  },
  {
    rank: "03",
    suite: "support-agent",
    runId: "demo-insights-0807",
    agent: "support_agent_v3",
    model: "gpt-5-mini",
    passRate: 62.5,
    ciLow: 41.7,
    ciHigh: 83.3,
    cost: "$0.0021",
    tokens: "51.5k",
    trials: 24,
    tasks: 8,
    date: "2026-12-07",
    time: "14:40Z",
  },
  {
    rank: "04",
    suite: "support-agent",
    runId: "demo-sliced-0807",
    agent: "support_agent_v4",
    model: "gpt-5-mini",
    passRate: 51.9,
    ciLow: 33.3,
    ciHigh: 70.4,
    cost: "$0.0022",
    tokens: "53.5k",
    trials: 27,
    tasks: 9,
    date: "2026-12-07",
    time: "15:05Z",
  },
] as const;

const FAILURES = [
  {
    name: "Sampling noise",
    effect:
      "Two runs of the same agent differ. Without an interval, the higher number looks like progress.",
    counter: "bootstrap CI + minimum detectable effect",
  },
  {
    name: "Single-trial illusion",
    effect:
      "One pass per task cannot separate an agent that can solve a task from one that solves it reliably.",
    counter: "pass@k / pass^k + ICC",
  },
  {
    name: "Judge drift",
    effect:
      "A rubric or model change moves the score without moving the agent. Agreement with human labels is rarely measured.",
    counter: "judge calibration + Cohen's kappa",
  },
  {
    name: "Contamination",
    effect:
      "If task text leaked into training, the suite measures recall, not capability.",
    counter: "n-gram overlap + CI gate",
  },
];

const CAPABILITY_FIELDS = [
  {
    label: "Execution",
    body: "Stateful reset / step / close environments, code-execution graders, and scripted or LLM-simulated users.",
    surface: "run_suite",
  },
  {
    label: "Reliability",
    body: "pass@k / pass^k, variance decomposition and ICC, with trials-to-reliability for a 0.80 or 0.90 ranking.",
    surface: "variance_components",
  },
  {
    label: "Inference",
    body: "Bootstrap intervals, sign-flip permutation, TOST equivalence, stratified bootstrap, and sequential stopping.",
    surface: "tost_equivalence",
  },
  {
    label: "Slices",
    body: "Per-slice metrics with stratified intervals by any metadata tag, so a pooled average cannot hide a weak domain.",
    surface: "slice_run",
  },
  {
    label: "Contamination",
    body: "N-gram overlap against a reference corpus, with reviewable matches and a CI gate.",
    surface: "contamination_report",
  },
  {
    label: "Regression gates",
    body: "Diff a baseline against a candidate task by task; exit non-zero when a change makes the agent worse.",
    surface: "compare_runs",
  },
  {
    label: "Economics",
    body: "Price a run per model and report cost per successful trial, not just token totals.",
    surface: "run_cost",
  },
  {
    label: "Viewer",
    body: "Loopback-only traces, slices, signal panels, compare, and failure anatomy behind a password session.",
    surface: "tracegrade serve",
  },
];

const WORKFLOW = [
  {
    number: "01",
    title: "Define the suite",
    body: "Tasks are JSONL, JSON, or YAML. Import SWE-bench, tau-bench, GAIA, WebArena, or generic records when the benchmark already exists.",
    command: `tracegrade import-benchmark swebench.jsonl \\
  --format swe-bench --out tasks.jsonl`,
  },
  {
    number: "02",
    title: "Run the agent",
    body: "Any callable works: return a string for answer evals, or a full trajectory for tool-level grading. Environments and simulated users plug in the same way.",
    command: `tracegrade run tasks.jsonl \\
  --agent agent:support --trials 5`,
  },
  {
    number: "03",
    title: "Defend the decision",
    body: "Compare a candidate against a baseline, read the interval and equivalence result, and fail the build when a task regresses.",
    command: `tracegrade compare baseline.json candidate.json \\
  --fail-on-regression`,
  },
];

const INSTALL_COMMANDS = [
  {
    command: "pip install tracegrade",
    note: "Install from PyPI. Python 3.10 or newer.",
  },
  {
    command: "tracegrade init",
    note: "Scaffold a task suite and a dependency-free demo agent. No API key required.",
  },
  {
    command: "tracegrade run tasks.jsonl --agent agent:support --trials 5",
    note: "Run five trials per task; write one JSON artifact.",
  },
  {
    command:
      "tracegrade compare baseline.json candidate.json --fail-on-regression",
    note: "Exit 1 on a regression. Drop it into CI.",
  },
  {
    command: "tracegrade serve",
    note: "Inspect the local viewer on loopback.",
  },
];

const EVIDENCE_LINKS = [
  {
    title: "Repository",
    path: "github.com/Mraghuvaran/tracegrade",
    body: "Source, README, implementation notes, and the issue tracker.",
    href: GITHUB,
  },
  {
    title: "Releases",
    path: "/releases",
    body: "Versioned changes and the packaged history of the project.",
    href: RELEASES,
  },
  {
    title: "Validation",
    path: "/validation",
    body: "A public HumanEval subset, a local model, execution grading, and explicit caveats. Reproduce it yourself.",
    href: VALIDATION,
  },
  {
    title: "License",
    path: "/LICENSE",
    body: "MIT. Fork it, vendor it, inspect it, or run it entirely offline.",
    href: LICENSE,
  },
];

function Logo() {
  return (
    <a className="logo" href="#top" aria-label="Tracegrade, back to top">
      <svg
        width="22"
        height="22"
        viewBox="0 0 24 24"
        fill="none"
        aria-hidden="true"
        focusable="false"
      >
        <path
          d="M8 4H5v16h3M16 4h3v16h-3"
          stroke="currentColor"
          strokeWidth="1.4"
          strokeLinecap="square"
        />
        <path
          d="M9 12h6"
          stroke="currentColor"
          strokeWidth="1.4"
          strokeLinecap="square"
        />
        <rect x="11.2" y="11.2" width="1.6" height="1.6" fill="currentColor" />
      </svg>
      <span>tracegrade</span>
    </a>
  );
}

function Nav() {
  return (
    <header className="site-header" id="top">
      <div className="wrap nav-inner">
        <div className="nav-brand">
          <Logo />
          <a
            className="version-tag"
            href={RELEASES}
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Tracegrade 0.10.2 releases"
          >
            v0.10.2
          </a>
        </div>
        <nav className="nav-links" aria-label="Main">
          <a className="nav-link" href="#validation">
            Validation
          </a>
          <a className="nav-link" href="#problem">
            The problem
          </a>
          <a className="nav-link" href="#capabilities">
            Capabilities
          </a>
          <a className="nav-link" href="#record">
            The record
          </a>
          <a className="nav-link" href="#workflow">
            Workflow
          </a>
          <a className="nav-link" href="#install">
            Install
          </a>
          <a
            className="nav-github"
            href={GITHUB}
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Tracegrade on GitHub"
          >
            <GitHubIcon />
            <span>GitHub</span>
          </a>
        </nav>
      </div>
    </header>
  );
}

function Hero() {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="wrap">
        <div className="hero-sheet">
          <div className="hero-topline">
            <span>Tracegrade / evidence record</span>
            <span>Evaluation infrastructure for AI agents</span>
          </div>

          <div className="hero-copy">
            <h1 id="hero-title">
              A number is not <span className="accent">evidence.</span>
            </h1>
            <p className="hero-deck">
              Tracegrade turns an agent run into a self-describing artifact:
              execution-graded tasks, repeated trials, confidence intervals, and
              a decision a reviewer can defend.
            </p>
            <div className="hero-actions">
              <a
                className="button button-primary"
                href={GITHUB}
                target="_blank"
                rel="noopener noreferrer"
              >
                <GitHubIcon />
                View on GitHub
                <ArrowUpRight className="button-arrow" />
              </a>
              <a className="button button-secondary" href="#install">
                <span className="button-prompt">$</span>
                pip install tracegrade
              </a>
            </div>
            <p className="hero-footnote">
              Open source · MIT · Python 3.10+ · no hosted service required
            </p>
          </div>

          <HeroValidation />
        </div>
      </div>
    </section>
  );
}

function HeroValidation() {
  const bandLeft = ((76.7 - 70) / 30) * 100;
  const bandWidth = ((100 - 76.7) / 30) * 100;
  const pointLeft = ((90 - 70) / 30) * 100;
  const baselineLeft = ((84.1 - 70) / 30) * 100;

  return (
    <div
      className="hero-validation"
      id="validation"
      role="region"
      aria-label="Public validation"
    >
      <div className="hero-validation-head">
        <div>
          <span className="hero-validation-label">
            Public validation / HumanEval
          </span>
          <span className="hero-validation-sub">
            One real run, with its interval and caveats.
          </span>
        </div>
        <span className="validation-source">
          run 20261207-162531-eb0118
        </span>
      </div>

      <div className="validation-grid">
          <div className="validation-score">
            <span className="field-label">Trial-mean pass@1</span>
            <strong>90.0%</strong>
            <span className="validation-score-note">
              81 of 90 execution-graded programs
            </span>
          </div>

          <div className="validation-plot-block">
            <div className="validation-plot-head">
              <span>Task-cluster 95% CI</span>
              <span>76.7 – 100.0%</span>
            </div>
            <div className="validation-plot" aria-hidden="true">
              <span className="validation-track" />
              <span
                className="validation-band"
                style={{ left: `${bandLeft}%`, width: `${bandWidth}%` }}
              />
              <span
                className="validation-point"
                style={{ left: `${pointLeft}%` }}
              />
              <span
                className="validation-baseline"
                style={{ left: `${baselineLeft}%` }}
              />
            </div>
            <div className="validation-axis-labels" aria-hidden="true">
              <span>70%</span>
              <span>80%</span>
              <span>90%</span>
              <span>100%</span>
            </div>
            <div className="validation-legend">
              <span>
                <i className="legend-point" /> 90.0 measured
              </span>
              <span>
                <i className="legend-baseline" /> 84.1 published baseline
              </span>
            </div>
          </div>

          <dl className="validation-facts">
            <div>
              <dt>ICC</dt>
              <dd>1.000</dd>
            </div>
            <div>
              <dt>Baseline</dt>
              <dd>84.1% inside the interval</dd>
            </div>
            <div>
              <dt>Verdict</dt>
              <dd>Consistent, not a demonstrated win</dd>
            </div>
          </dl>
        </div>

      <div className="validation-foot">
        <p>
          30 tasks × 3 trials · 90 execution-graded programs ·
          qwen2.5-coder:3b via local Ollama CPU. The published 84.1%
          baseline falls inside the task-cluster interval; this is
          consistent with the baseline, not a demonstrated win.
        </p>
        <div className="validation-links">
          <a
            className="text-link"
            href={VALIDATION_MD}
            target="_blank"
            rel="noopener noreferrer"
          >
            Method &amp; caveats
            <ArrowUpRight />
          </a>
          <a
            className="text-link"
            href={VALIDATION_JSON}
            target="_blank"
            rel="noopener noreferrer"
          >
            Raw results.json
            <ArrowUpRight />
          </a>
        </div>
      </div>
    </div>
  );
}

function SyntheticDemo() {
  return (
    <section
      className="synthetic-demo"
      id="demo"
      aria-labelledby="demo-title"
    >
      <div className="wrap">
        <div className="synthetic-head" data-reveal>
          <div>
            <h2 id="demo-title">Product demo</h2>
            <p>60 tasks · 5 trials · support-agent</p>
          </div>
          <span className="synthetic-tag">Synthetic values</span>
        </div>

        <div className="synthetic-body" data-reveal>
          <div className="synthetic-command">
            <span className="field-label">Command</span>
            <code>
              <span className="prompt">$</span> tracegrade run evals/tasks.jsonl \
              <br />
              <span className="indent">
                {"  "}--agent agent:support --trials 5
              </span>
            </code>
            <p className="synthetic-note">
              <span>260 of 300 trials passed</span>
              <span>60 tasks × 5 trials</span>
            </p>
          </div>

          <dl className="synthetic-metrics">
            <div>
              <dt>Pass rate</dt>
              <dd>86.7%</dd>
              <span>260 / 300</span>
            </div>
            <div>
              <dt>Cost</dt>
              <dd>$12.48</dd>
              <span>total</span>
            </div>
            <div>
              <dt>Cost / successful trial</dt>
              <dd>$0.048</dd>
              <span>12.48 / 260</span>
            </div>
            <div>
              <dt>ICC</dt>
              <dd>0.71</dd>
              <span>single trial</span>
            </div>
          </dl>
        </div>

        <div className="synthetic-foot" data-reveal>
          <span>pass@5 95.0% · pass^5 78.3%</span>
          <span>gate: no task regressed &gt; 0.05</span>
          <span>Synthetic demo record · not a benchmark</span>
        </div>
      </div>
    </section>
  );
}

function Problem() {
  return (
    <section className="section" id="problem" aria-labelledby="problem-title">
      <div className="wrap">
        <div className="section-head" data-reveal>
          <h2 id="problem-title">
            A score can move without the agent improving.
          </h2>
          <p>
            Four failures account for most bad agent decisions. A trustworthy
            eval has to answer each one before it asks to be believed.
          </p>
        </div>

        <div className="failure-ledger">
          <div className="failure-head" aria-hidden="true">
            <span>Failure</span>
            <span>What it does to the number</span>
            <span>The countermeasure</span>
          </div>
          {FAILURES.map((failure, index) => (
            <div
              className="failure-row"
              key={failure.name}
              data-reveal
              style={{ "--reveal-order": index } as CSSProperties}
            >
              <h3>{failure.name}</h3>
              <p>{failure.effect}</p>
              <p className="countermeasure">{failure.counter}</p>
            </div>
          ))}
        </div>

        <p className="section-note" data-reveal>
          More tasks do not fix a noisy instrument. Error bars, repeated trials,
          and a recorded environment do.
        </p>
      </div>
    </section>
  );
}

function Capabilities() {
  return (
    <section
      className="section section-surface"
      id="capabilities"
      aria-labelledby="capabilities-title"
    >
      <div className="wrap">
        <div className="section-head" data-reveal>
          <h2 id="capabilities-title">
            The record carries the whole argument.
          </h2>
          <p>
            One decision object, with the fields that make it defensible.
            Execution, reliability, inference, and provenance all attach to
            the same artifact.
          </p>
        </div>

        <div className="capability-record">
          <aside className="decision-object" data-reveal>
            <div className="decision-object-head">
              <span>Decision object</span>
              <span>Demo</span>
            </div>
            <div className="decision-object-id">
              <b>support-agent</b>
              <span>support_agent_v2 · gpt-5</span>
            </div>

            <div className="decision-object-score">
              <strong>83.3%</strong>
              <span>pass rate</span>
            </div>
            <div className="decision-object-ci">
              <span className="decision-ci-bar" aria-hidden="true">
                <span
                  className="decision-ci-range"
                  style={{ left: "66.7%", width: "33.3%" }}
                />
                <span
                  className="decision-ci-point"
                  style={{ left: "83.3%" }}
                />
              </span>
              <span>95% CI 66.7 – 100.0%</span>
            </div>

            <dl className="decision-object-facts">
              <div>
                <dt>ICC</dt>
                <dd>1.000</dd>
              </div>
              <div>
                <dt>Cost / pass</dt>
                <dd>$0.0049</dd>
              </div>
              <div>
                <dt>Trials</dt>
                <dd>18 / 6 tasks</dd>
              </div>
              <div>
                <dt>Weakest task</dt>
                <dd>json-invoice 0/3</dd>
              </div>
            </dl>

            <p className="decision-object-foot">
              Demo artifact · not a benchmark
            </p>
          </aside>

          <div className="capability-ledger">
            <div className="capability-ledger-head" aria-hidden="true">
              <span>Field</span>
              <span>What it answers</span>
              <span>Surface</span>
            </div>
            {CAPABILITY_FIELDS.map((field, index) => (
              <div
                className="capability-row"
                key={field.label}
                data-reveal
                style={{ "--reveal-order": index } as CSSProperties}
              >
                <h3>{field.label}</h3>
                <p>{field.body}</p>
                <code>{field.surface}</code>
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

function ArtifactExplainer() {
  const stages = [
    {
      number: "01",
      title: "Executed trajectory",
      note: "The agent acts. The artifact records which task and trial produced the execution, how long it took, and which model ran it.",
      fields: [
        ["run_id", "20261207-162531-eb0118"],
        ["task_id", "HumanEval/127"],
        ["trial", "0"],
        ["latency_s", "21.45"],
        ["metadata.model", "qwen2.5-coder:3b"],
      ],
    },
    {
      number: "02",
      title: "Grade with evidence",
      note: "Execution grading returns a pass flag, a score, and a rationale. The reason is stored with the result, not reconstructed later.",
      fields: [
        ["grade.passed", "false"],
        ["score", "0.0"],
        ["grader", "humaneval-exec"],
        ["rationale", "AssertionError"],
      ],
    },
    {
      number: "03",
      title: "Repeated trials",
      note: "The same task runs three times. One failure is one trial; the aggregate keeps the count and the repeated measure visible.",
      fields: [
        ["task_id", "HumanEval/127"],
        ["trials", "3"],
        ["passes", "0 / 3"],
      ],
    },
    {
      number: "04",
      title: "Interval + verdict",
      note: "The run-level estimate carries its task-cluster interval and reliability. The verdict is the sentence the interval can support.",
      fields: [
        ["pass_rate", "0.900"],
        ["pass_rate_ci", "[0.767, 1.000]"],
        ["icc", "1.000"],
        ["verdict", "consistent, not a demonstrated win"],
      ],
    },
  ];

  return (
    <section
      className="section"
      id="artifact"
      aria-labelledby="artifact-title"
    >
      <div className="wrap">
        <div className="section-head" data-reveal>
          <h2 id="artifact-title">
            From a failing execution to a defensible interval.
          </h2>
          <p>
            One run artifact carries the whole chain. These are real fields
            from the public HumanEval run; the CLI, reports, and viewer read
            the same record.
          </p>
        </div>

        <div className="artifact-chain">
          <div className="artifact-chain-head" data-reveal>
            <span>Artifact specimen</span>
            <span>HumanEval/127 · trial 0 · public run</span>
          </div>

          {stages.map((stage, index) => (
            <div
              className="artifact-stage"
              key={stage.number}
              data-reveal
              style={{ "--reveal-order": index } as CSSProperties}
            >
              <div className="artifact-stage-heading">
                <span className="artifact-stage-number">{stage.number}</span>
                <h3>{stage.title}</h3>
              </div>
              <p className="artifact-stage-note">{stage.note}</p>
              <dl className="artifact-fields">
                {stage.fields.map(([field, value]) => (
                  <div className="artifact-field" key={field}>
                    <dt>{field}</dt>
                    <dd>
                      <code>{value}</code>
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          ))}
        </div>

        <div className="artifact-foot" data-reveal>
          <p>
            The failed task is real; the 90.0% estimate still includes it.
            That is the difference between a record and a highlight.
          </p>
          <a
            className="text-link"
            href={VALIDATION_ARTIFACT}
            target="_blank"
            rel="noopener noreferrer"
          >
            Open the full run artifact
            <ArrowUpRight />
          </a>
        </div>
      </div>
    </section>
  );
}

function ViewerMock() {
  return (
    <figure className="viewer-figure" data-reveal>
      <div className="viewer" aria-hidden="true">
        <div className="viewer-chrome">
          <span className="viewer-brand">
            <span className="signal-dot" />
            tracegrade serve
          </span>
          <span className="viewer-address">127.0.0.1:8321</span>
          <span className="viewer-local">
            <LockIcon />
            loopback · password session
          </span>
        </div>

        <div className="viewer-layout">
          <aside className="viewer-side">
            <p className="viewer-label">Runs</p>
            <div className="viewer-run is-active">
              <span>support-agent</span>
              <span>86.7%</span>
            </div>
            <div className="viewer-run">
              <span>research-agent</span>
              <span>72.1%</span>
            </div>
            <div className="viewer-run">
              <span>sliced-suite</span>
              <span>68.4%</span>
            </div>

            <p className="viewer-label viewer-label-secondary">Views</p>
            <div className="viewer-view">Signal</div>
            <div className="viewer-view is-active">Slices</div>
            <div className="viewer-view">Trace</div>
            <div className="viewer-view">Compare</div>

            <p className="viewer-side-note">sample data</p>
          </aside>

          <div className="viewer-main">
            <div className="viewer-head">
              <div>
                <p className="viewer-run-title">support-agent</p>
                <p className="viewer-run-meta">
                  <span>{RECORD_ID}</span>
                  <span className="viewer-run-facts">
                    60 tasks · 5 trials
                  </span>
                </p>
              </div>
              <span className="viewer-tag">sample data</span>
            </div>

            <div className="viewer-panels">
              <section className="viewer-panel">
                <div className="viewer-panel-head">
                  <span>Slices / difficulty</span>
                  <span>stratified 95% CI</span>
                </div>
                <div className="slice-row">
                  <span>easy</span>
                  <span className="slice-bar">
                    <span style={{ width: "94.1%" }} />
                  </span>
                  <span className="slice-value">94.1%</span>
                  <span className="slice-ci">88.2 – 98.0</span>
                </div>
                <div className="slice-row">
                  <span>medium</span>
                  <span className="slice-bar">
                    <span style={{ width: "83.0%" }} />
                  </span>
                  <span className="slice-value">83.0%</span>
                  <span className="slice-ci">75.4 – 89.6</span>
                </div>
                <div className="slice-row">
                  <span>hard</span>
                  <span className="slice-bar">
                    <span style={{ width: "61.2%" }} />
                  </span>
                  <span className="slice-value">61.2%</span>
                  <span className="slice-ci">48.4 – 73.1</span>
                </div>
                <div className="slice-row slice-all">
                  <span>all</span>
                  <span className="slice-bar">
                    <span style={{ width: "86.7%" }} />
                  </span>
                  <span className="slice-value">86.7%</span>
                  <span className="slice-ci">74.2 – 94.4</span>
                </div>
              </section>

              <section className="viewer-panel">
                <div className="viewer-panel-head">
                  <span>Failure anatomy</span>
                  <span>failing trials</span>
                </div>
                <div className="anatomy-row">
                  <span>tool_sequence</span>
                  <span className="anatomy-bar">
                    <span style={{ width: "100%" }} />
                  </span>
                  <span>11</span>
                </div>
                <div className="anatomy-row">
                  <span>max_steps</span>
                  <span className="anatomy-bar">
                    <span style={{ width: "64%" }} />
                  </span>
                  <span>7</span>
                </div>
                <div className="anatomy-row">
                  <span>llm_judge</span>
                  <span className="anatomy-bar">
                    <span style={{ width: "36%" }} />
                  </span>
                  <span>4</span>
                </div>
                <p className="viewer-caption">
                  Failures ranked by grader, not hidden inside one pass rate.
                </p>
              </section>
            </div>

            <section className="trace-panel">
              <div className="viewer-panel-head">
                <span>Trace / support-agent-03</span>
                <span>trial 4 · task below 0.5</span>
              </div>
              <div className="trace-row">
                <span className="trace-index">01</span>
                <span className="trace-role">assistant</span>
                <span className="trace-content">
                  get_order({"{"}customer_id: "C-1042"{"}"})
                </span>
                <span className="trace-status">ok</span>
              </div>
              <div className="trace-row">
                <span className="trace-index">02</span>
                <span className="trace-role">tool</span>
                <span className="trace-content">
                  {"{"}status: "cancelled", item: "starter plan"{"}"}
                </span>
                <span className="trace-status">ok</span>
              </div>
              <div className="trace-row">
                <span className="trace-index">03</span>
                <span className="trace-role">assistant</span>
                <span className="trace-content">
                  refund_order({"{"}order_id: "O-8821"{"}"})
                </span>
                <span className="trace-status">ok</span>
              </div>
              <div className="trace-grade">
                <span className="trace-role">grade</span>
                <span className="trace-content">
                  tool_sequence 0.00 — expected get_order → refund_order
                </span>
                <span className="trace-score">0.00</span>
              </div>
            </section>
          </div>
        </div>
      </div>
      <figcaption>
        The local viewer reads the same JSON artifact. Loopback only,
        password-protected, no external assets. Sample data shown.
      </figcaption>
    </figure>
  );
}

function Record() {
  return (
    <section className="section" id="record" aria-labelledby="record-title">
      <div className="wrap">
        <div className="record-intro">
          <div className="section-head" data-reveal>
            <h2 id="record-title">One artifact. Every claim traceable.</h2>
            <p>
              Tasks, trials, trajectories, grades, usage, latency, metadata, and
              the environment fingerprint live in one JSON file. The CLI, reports,
              and viewer read it directly.
            </p>
          </div>
          <p className="record-claim" data-reveal>
            The number is the output.
            <br />
            The artifact is the argument.
          </p>
        </div>

        <ViewerMock />

        <div className="provenance" data-reveal>
          <div className="provenance-item">
            <span>Artifact</span>
            <code>.tracegrade/runs/{RECORD_ID}.json</code>
          </div>
          <div className="provenance-item">
            <span>Task file</span>
            <code>sha256: recorded per run</code>
          </div>
          <div className="provenance-item">
            <span>Code state</span>
            <code>git commit · branch · dirty</code>
          </div>
          <div className="provenance-item">
            <span>Runtime</span>
            <code>tracegrade 0.10.2 · python · platform</code>
          </div>
        </div>
      </div>
    </section>
  );
}

function Leaderboard() {
  return (
    <section
      className="leaderboard-strip"
      id="leaderboard"
      aria-labelledby="leaderboard-title"
    >
      <div className="wrap">
        <div className="leaderboard-head" data-reveal>
          <div>
            <h2 id="leaderboard-title">Demo leaderboard</h2>
            <p>
              Four artifacts from the local viewer. Ordered by point estimate;
              the intervals overlap.
            </p>
          </div>
          <div className="leaderboard-head-links">
            <span className="leaderboard-tag">Demo data</span>
            <a
              className="text-link"
              href={VIEWER_GUIDE}
              target="_blank"
              rel="noopener noreferrer"
            >
              Viewer guide
              <ArrowUpRight />
            </a>
          </div>
        </div>

        <div
          className="leaderboard-table"
          role="table"
          aria-label="Demo runs from the local viewer"
        >
          <div
            className="leaderboard-row leaderboard-head-row"
            role="row"
          >
            <span role="columnheader">#</span>
            <span role="columnheader">Suite / run</span>
            <span role="columnheader">Agent / model</span>
            <span role="columnheader">Pass rate · 95% CI</span>
            <span role="columnheader">Cost / pass</span>
            <span role="columnheader">Trials</span>
            <span role="columnheader">Date</span>
          </div>

          {DEMO_RUNS.map((run, index) => (
            <div
              className="leaderboard-row"
              role="row"
              key={run.runId}
              data-reveal
              style={{ "--reveal-order": index } as CSSProperties}
            >
              <span className="leaderboard-rank" role="cell">
                {run.rank}
              </span>
              <span className="leaderboard-suite" role="cell">
                <b>{run.suite}</b>
                <small>{run.runId}</small>
              </span>
              <span className="leaderboard-agent" role="cell">
                <b>{run.agent}</b>
                <small>{run.model}</small>
              </span>
              <span
                className="leaderboard-pass"
                role="cell"
                data-label="Pass rate"
              >
                <span className="leaderboard-pass-value">
                  {run.passRate.toFixed(1)}%
                </span>
                <span className="leaderboard-bar" aria-hidden="true">
                  <span
                    className="leaderboard-range"
                    style={{
                      left: `${run.ciLow}%`,
                      width: `${run.ciHigh - run.ciLow}%`,
                    }}
                  />
                  <span
                    className="leaderboard-point"
                    style={{ left: `${run.passRate}%` }}
                  />
                </span>
                <small className="leaderboard-ci">
                  95% CI {run.ciLow.toFixed(1)} – {run.ciHigh.toFixed(1)}%
                </small>
              </span>
              <span
                className="leaderboard-cost"
                role="cell"
                data-label="Cost / pass"
              >
                <b>{run.cost}</b>
                <small>{run.tokens} tok total</small>
              </span>
              <span
                className="leaderboard-trials"
                role="cell"
                data-label="Trials"
              >
                <b>{run.trials}</b>
                <small>{run.tasks} tasks</small>
              </span>
              <span
                className="leaderboard-date"
                role="cell"
                data-label="Date"
              >
                <b>{run.date}</b>
                <small>{run.time}</small>
              </span>
            </div>
          ))}
        </div>

        <div className="leaderboard-foot" data-reveal>
          <p>
            Demo artifacts, not a benchmark ranking. Suites and models differ,
            and the intervals overlap. Cost per pass uses each run&apos;s model
            tag.
          </p>
          <p>
            Inspect the same records with <code>tracegrade serve</code>.{" "}
            <a
              href={VIEWER_GUIDE}
              target="_blank"
              rel="noopener noreferrer"
            >
              Open the viewer guide
              <ArrowUpRight />
            </a>
          </p>
        </div>
      </div>
    </section>
  );
}

function Workflow() {
  return (
    <section
      className="section section-surface"
      id="workflow"
      aria-labelledby="workflow-title"
    >
      <div className="wrap">
        <div className="section-head" data-reveal>
          <h2 id="workflow-title">From suite to decision.</h2>
          <p>
            The agent stays yours. Tracegrade supplies the tasks, the trials, the
            environment record, and the evidence that survives a rerun.
          </p>
        </div>

        <div className="workflow">
          {WORKFLOW.map((step, index) => (
            <article
              className="workflow-step"
              key={step.number}
              data-reveal
              style={{ "--reveal-order": index } as CSSProperties}
            >
              <div className="workflow-top">
                <span className="workflow-number">{step.number}</span>
                <span className="workflow-line" aria-hidden="true" />
              </div>
              <h3>{step.title}</h3>
              <p>{step.body}</p>
              <pre>
                <code>{step.command}</code>
              </pre>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

function Evidence() {
  return (
    <section
      className="section"
      id="evidence"
      aria-labelledby="evidence-title"
    >
      <div className="wrap">
        <div className="section-head" data-reveal>
          <h2 id="evidence-title">Read the method. Rerun the result.</h2>
          <p>
            No customer logos. No borrowed leaderboard. The repository, releases,
            validation harness, and license are the evidence.
          </p>
        </div>

        <div className="evidence-list">
          {EVIDENCE_LINKS.map((link, index) => (
            <a
              className="evidence-row"
              href={link.href}
              key={link.title}
              target="_blank"
              rel="noopener noreferrer"
              data-reveal
              style={{ "--reveal-order": index } as CSSProperties}
            >
              <span className="evidence-title">{link.title}</span>
              <span className="evidence-body">{link.body}</span>
              <span className="evidence-path">{link.path}</span>
              <ArrowUpRight className="evidence-arrow" />
            </a>
          ))}
        </div>

        <p className="section-note" data-reveal>
          The validation harness is code, not a claim. Point it at your own model
          and compare the interval you get.
        </p>
      </div>
    </section>
  );
}

function Install() {
  return (
    <section
      className="section section-install"
      id="install"
      aria-labelledby="install-title"
    >
      <div className="wrap">
        <div className="install-intro">
          <div className="section-head" data-reveal>
            <h2 id="install-title">Start with a command, not a demo.</h2>
            <p>
              Python 3.10 or newer. The bundled demo agent needs no API key. Every
              line below is copyable.
            </p>
          </div>
          <div className="install-links" data-reveal>
            <a
              className="text-link"
              href={GITHUB}
              target="_blank"
              rel="noopener noreferrer"
            >
              View the repository
              <ArrowUpRight />
            </a>
            <a
              className="text-link"
              href={PYPI}
              target="_blank"
              rel="noopener noreferrer"
            >
              Package on PyPI
              <ArrowUpRight />
            </a>
          </div>
        </div>

        <div className="command-ledger" data-reveal>
          {INSTALL_COMMANDS.map((item) => (
            <div className="command-row" key={item.command}>
              <div className="command-main">
                <code>{item.command}</code>
                <CopyButton
                  text={item.command}
                  label={`Copy command: ${item.command}`}
                />
              </div>
              <p>{item.note}</p>
            </div>
          ))}
        </div>

        <div className="install-foot" data-reveal>
          <p>
            Optional extras: <code>tracegrade[yaml]</code> for YAML suites,{" "}
            <code>tracegrade[judge]</code> for the OpenAI judge helper.
          </p>
          <p>
            Already have traces? Import OpenTelemetry GenAI spans or LangSmith
            runs instead of re-running the agent.{" "}
            <a href={README} target="_blank" rel="noopener noreferrer">
              Read the docs
              <ArrowUpRight />
            </a>
          </p>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="site-footer">
      <div className="wrap">
        <div className="footer-main">
          <div className="footer-brand">
            <Logo />
            <p>
              Evaluation infrastructure for AI agents. Execution-graded,
              statistically honest, and reproducible down to the artifact.
            </p>
            <span className="footer-version">v0.10.2 · MIT</span>
          </div>

          <nav className="footer-col" aria-label="Product">
            <h2>Product</h2>
            <a href="#problem">The problem</a>
            <a href="#capabilities">Capabilities</a>
            <a href="#record">The record</a>
            <a href="#workflow">Workflow</a>
            <a href="#install">Install</a>
          </nav>

          <nav className="footer-col" aria-label="Source">
            <h2>Source</h2>
            <a href={GITHUB} target="_blank" rel="noopener noreferrer">
              GitHub
            </a>
            <a href={RELEASES} target="_blank" rel="noopener noreferrer">
              Releases
            </a>
            <a href={ISSUES} target="_blank" rel="noopener noreferrer">
              Issues
            </a>
            <a href={PYPI} target="_blank" rel="noopener noreferrer">
              PyPI
            </a>
          </nav>

          <nav className="footer-col" aria-label="Project">
            <h2>Project</h2>
            <a href={VALIDATION} target="_blank" rel="noopener noreferrer">
              Validation
            </a>
            <a href={LICENSE} target="_blank" rel="noopener noreferrer">
              License
            </a>
            <a href={README} target="_blank" rel="noopener noreferrer">
              README
            </a>
          </nav>
        </div>

        <div className="footer-bottom">
          <span>© 2026 Tracegrade contributors</span>
          <span>MIT licensed · local-first · no telemetry</span>
        </div>
      </div>
    </footer>
  );
}

export default function Home() {
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <Nav />
      <main id="main">
        <Hero />
        <SyntheticDemo />
        <Problem />
        <Capabilities />
        <ArtifactExplainer />
        <Record />
        <Leaderboard />
        <Workflow />
        <Evidence />
        <Install />
      </main>
      <Footer />
      <RevealObserver />
    </>
  );
}
