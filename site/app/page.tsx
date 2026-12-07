const GITHUB = "https://github.com/Mraghuvaran/tracegrade";
const PYPI = "https://pypi.org/project/tracegrade/";

function Logo() {
  return (
    <a className="logo" href="#top" aria-label="Tracegrade home">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path
          d="M4 7V5a1 1 0 0 1 1-1h3M4 17v2a1 1 0 0 0 1 1h3M20 7V5a1 1 0 0 0-1-1h-3M20 17v2a1 1 0 0 1-1 1h-3"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
        />
        <path
          d="M8.5 12.5l2.5 2.5 4.5-5"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      tracegrade
    </a>
  );
}

function Nav() {
  return (
    <header className="nav">
      <div className="wrap nav-inner">
        <Logo />
        <nav className="nav-links" aria-label="Main">
          <a href="#features">Features</a>
          <a href="#quickstart">Quickstart</a>
          <a href="#graders">Graders</a>
          <a href="#research">Research</a>
          <a className="nav-cta" href={GITHUB}>
            GitHub
          </a>
        </nav>
      </div>
    </header>
  );
}

function Terminal() {
  return (
    <div className="terminal" role="img" aria-label="Tracegrade CLI output">
      <div className="terminal-bar">
        <span className="dot red" />
        <span className="dot amber" />
        <span className="dot green" />
        <span className="terminal-title">tracegrade - zsh</span>
      </div>
      <pre className="terminal-body">
        <span className="t-line">
          <span className="t-prompt">$ </span>
          tracegrade run tasks.jsonl --agent agent:my_agent --trials 5
        </span>
        <span className="t-line"> </span>
        <span className="t-line t-dim">tracegrade - tasks - 20261207-101412-9235bd</span>
        <span className="t-line">
          {"  "}Pass rate <span className="t-ok">86.7%</span>{"   "}
          <span className="t-dim">95% CI 73.3% - 96.7%</span>
        </span>
        <span className="t-line">
          {"  "}pass@k <span className="t-accent">93.3%</span>{"    "}
          <span className="t-dim">at least one of 5 trials</span>
        </span>
        <span className="t-line">
          {"  "}pass^k <span className="t-warn">80.0%</span>{"    "}
          <span className="t-dim">all 5 trials passed</span>
        </span>
        <span className="t-line"> </span>
        <span className="t-line">
          <span className="t-prompt">$ </span>
          tracegrade compare baseline.json candidate.json --fail-on-regression
        </span>
        <span className="t-line">
          {"  "}- booking-flow{"   "}pass 100% -&gt; 80%{"   "}
          <span className="t-bad">score -0.20 REGRESSED</span>
        </span>
        <span className="t-line">
          {"  "}+ refund-flow{"    "}pass 60% -&gt; 100%{"  "}
          <span className="t-ok">score +0.40 improved</span>
        </span>
        <span className="t-line t-dim">{"  1 regressed | 1 improved | 12 unchanged"}</span>
        <span className="t-line">
          <span className="t-bad">exit code 1</span>
        </span>
      </pre>
    </div>
  );
}

const FEATURES = [
  {
    glyph: "⌁",
    title: "Trajectory-native",
    body: "Every step, tool call, argument and result is recorded, so graders check how the agent got there, not only where it landed.",
  },
  {
    glyph: "◈",
    title: "Bring your own agent",
    body: "An agent is a callable (Task) -> Trajectory | str. Wrap LangGraph, smolagents, AutoGen, an OpenAI tool loop, or a scripted baseline in a few lines.",
  },
  {
    glyph: "±",
    title: "Honest statistics",
    body: "Multi-trial runs report pass@k, pass^k, bootstrap 95% confidence intervals and paired significance tests, so you can tell a real improvement from noise.",
  },
  {
    glyph: "⊟",
    title: "Regression gates",
    body: "Diff a baseline run against a candidate task-by-task. --fail-on-regression exits 1, ready to drop into any CI pipeline.",
  },
  {
    glyph: "▤",
    title: "Reports you can share",
    body: "Self-contained HTML with per-task score bars and grader rationales, plus Markdown and JSON. Or browse everything in the built-in local viewer: tracegrade serve.",
  },
  {
    glyph: "⧉",
    title: "Composable graders",
    body: "Nest weighted, all_of and any_of graders. Mix deterministic checks, an LLM judge, or your own Python. Model-agnostic by design.",
  },
];

function Features() {
  return (
    <section className="section" id="features">
      <div className="wrap">
        <div className="section-head">
          <span className="eyebrow">what it does</span>
          <h2>An eval harness built for agents, not chatbots.</h2>
          <p>
            Static QA benchmarks stop at the final string. Agents act: they call tools, take
            detours, recover from errors, and burn budget. Tracegrade grades that whole story.
          </p>
        </div>
        <div className="features">
          {FEATURES.map((feature) => (
            <article className="feature" key={feature.title}>
              <div className="feature-glyph" aria-hidden="true">
                {feature.glyph}
              </div>
              <h3>{feature.title}</h3>
              <p>{feature.body}</p>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

const STEP_TASKS = `{"id": "weather-tool", "input": "Check the weather in Paris.",
 "graders": [
   {"type": "tool_sequence", "expected": ["get_weather"], "mode": "subset"},
   {"type": "max_steps", "max_steps": 4}
 ]}`;

const STEP_AGENT = `from tracegrade import Task, Trajectory

def my_agent(task: Task) -> Trajectory:
    ...
    return trajectory   # full steps + final answer`;

function Quickstart() {
  return (
    <section className="section" id="quickstart">
      <div className="wrap">
        <div className="section-head">
          <span className="eyebrow">quickstart</span>
          <h2>Three small files to your first gate.</h2>
          <p>
            No framework migration. No API key required to start: <code>tracegrade init</code>{" "}
            scaffolds a runnable example agent.
          </p>
        </div>
        <div className="steps">
          <article className="step">
            <span className="step-num">01 / TASKS</span>
            <h3>Define what good looks like</h3>
            <pre className="code">{STEP_TASKS}</pre>
          </article>
          <article className="step">
            <span className="step-num">02 / AGENT</span>
            <h3>Wrap your agent</h3>
            <pre className="code">{STEP_AGENT}</pre>
          </article>
          <article className="step">
            <span className="step-num">03 / RUN</span>
            <h3>Run, compare, gate</h3>
            <pre className="code">{`tracegrade run tasks.jsonl \\
  --agent agent:my_agent --trials 5

tracegrade compare baseline.json \\
  candidate.json --fail-on-regression`}</pre>
          </article>
        </div>
      </div>
    </section>
  );
}

const GRADER_CHIPS = [
  "exact",
  "contains",
  "regex",
  "json",
  "json_valid",
  "tool_sequence",
  "tool_args",
  "forbidden_tools",
  "max_steps",
  "no_error",
  "non_empty_answer",
  "llm_judge",
  "weighted",
  "all_of",
  "any_of",
];

function Graders() {
  return (
    <section className="section" id="graders">
      <div className="wrap">
        <div className="section-head">
          <span className="eyebrow">graders</span>
          <h2>Deterministic checks when you can, judges when you must.</h2>
          <p>
            Fifteen built-in graders, all composable and all inspectable. Every grade carries a
            score, a pass flag, and a rationale that lands in the report.
          </p>
        </div>
        <div className="chips">
          {GRADER_CHIPS.map((chip) => (
            <span
              className={`chip${["tool_sequence", "llm_judge", "weighted"].includes(chip) ? " hot" : ""}`}
              key={chip}
            >
              {chip}
            </span>
          ))}
        </div>
        <p className="chip-note">
          List them anytime with <code>tracegrade list-graders</code>. LLM judges are any{" "}
          <code>Callable[[str], str]</code>: OpenAI, Anthropic, a local model, or a mock.
        </p>
      </div>
    </section>
  );
}

function Reliability() {
  return (
    <section className="section">
      <div className="wrap split">
        <div>
          <span className="eyebrow">reliability, not vibes</span>
          <h2>One pass rate hides the story.</h2>
          <p>
            Agent runs are stochastic. Run each task several times and Tracegrade separates
            capability from dependability:
          </p>
          <ul className="checks">
            <li>
              <b>pass@k</b> - can it ever do it?
            </li>
            <li>
              <b>pass^k</b> - does it do it every time?
            </li>
            <li>
              <b>95% CI</b> - how much of this could be noise?
            </li>
          </ul>
          <p className="small-note">
            Inspired by recent work showing agent-eval reliability depends on the claim you want
            to make, not just the number of tasks.
          </p>
        </div>
        <div className="rel-stack">
          <div className="rel-card">
            <div className="rel-top">
              <span>pass@k</span>
              <span className="rel-num">93%</span>
            </div>
            <div className="rel-bar">
              <span style={{ width: "93%" }} />
            </div>
            <p>Capability: at least one of five trials passed.</p>
          </div>
          <div className="rel-card">
            <div className="rel-top">
              <span>pass^k</span>
              <span className="rel-num">80%</span>
            </div>
            <div className="rel-bar rel-bar-alt">
              <span style={{ width: "80%" }} />
            </div>
            <p>Reliability: all five trials passed. That 13 point gap is your flakiness.</p>
          </div>
        </div>
      </div>
    </section>
  );
}

function Compare() {
  return (
    <section className="section">
      <div className="wrap split">
        <div className="diff" aria-label="Example run comparison">
          <div className="diff-head">tracegrade compare · threshold 0.05</div>
          <div className="diff-row bad">
            <span className="task">booking-flow</span>
            <span className="delta">100% → 80% · score -0.20 · regressed</span>
          </div>
          <div className="diff-row good">
            <span className="task">refund-flow</span>
            <span className="delta">60% → 100% · score +0.40 · improved</span>
          </div>
          <div className="diff-row flat">
            <span className="task">search-flow</span>
            <span className="delta">90% → 90% · score +0.00 · unchanged</span>
          </div>
          <div className="diff-row flat">
            <span className="task">new-tool-flow</span>
            <span className="delta">- · added</span>
          </div>
          <div className="diff-row bad">
            <span className="task">deprecated-flow</span>
            <span className="delta">- · removed</span>
          </div>
        </div>
        <div>
          <span className="eyebrow">regression gates</span>
          <h2>Ship only when it is actually better.</h2>
          <p>
            Every run is a JSON artifact. Compare a baseline against a candidate and Tracegrade
            classifies each task as regressed, improved, unchanged, added or removed, using both
            pass-rate and mean-score deltas.
          </p>
          <ul className="checks">
            <li>Exit code 1 on regressions, for any CI system</li>
            <li>Tunable threshold for noisy suites</li>
            <li>Markdown summary ready for a PR comment</li>
          </ul>
        </div>
      </div>
    </section>
  );
}

const PAPERS = [
  {
    tag: "arXiv 2602.03238",
    title: "The Necessity of a Unified Framework for LLM-Based Agent Evaluation",
    body: "Evaluation is confounded by prompts, toolsets and environments. Tracegrade records run configuration and grades trajectories.",
    href: "https://arxiv.org/abs/2602.03238",
  },
  {
    tag: "arXiv 2610.00651",
    title: "Agent Evaluation Reliability: More Tasks Won't (Always) Fix An Agent Leaderboard",
    body: "Reliability is claim-dependent. Multi-trial pass^k and bootstrap intervals make the uncertainty visible.",
    href: "https://arxiv.org/abs/2610.00651",
  },
  {
    tag: "arXiv 2603.08835",
    title: "MASEval: Extending Multi-Agent Evaluation from Models to Systems",
    body: "The whole system is the unit of analysis. Since an agent is just a callable, swap scaffolds and diff runs directly.",
    href: "https://arxiv.org/abs/2603.08835",
  },
];

function Research() {
  return (
    <section className="section" id="research">
      <div className="wrap">
        <div className="section-head">
          <span className="eyebrow">research-informed</span>
          <h2>Methodology borrowed from people who study this.</h2>
        </div>
        <div className="papers">
          {PAPERS.map((paper) => (
            <a className="paper" href={paper.href} key={paper.tag} target="_blank" rel="noreferrer">
              <span className="tag">{paper.tag}</span>
              <h3>{paper.title}</h3>
              <p>{paper.body}</p>
            </a>
          ))}
        </div>
      </div>
    </section>
  );
}

function FinalCta() {
  return (
    <section className="wrap">
      <div className="final">
        <span className="eyebrow">launch today</span>
        <h2>Stop eyeballing agent changes.</h2>
        <p>Install, scaffold a suite, and have a regression gate running in under ten minutes.</p>
        <div className="cta-row">
          <a className="btn btn-primary" href={GITHUB}>
            Get started on GitHub
          </a>
          <a className="btn btn-ghost" href={PYPI}>
            pip install tracegrade
          </a>
        </div>
        <code className="final-code">tracegrade init &amp;&amp; tracegrade run tasks.jsonl --agent agent:my_agent</code>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="wrap footer">
      <span>© 2026 Tracegrade · MIT licensed · Built with Python + Typer</span>
      <span>
        <a href={GITHUB}>GitHub</a>
        <a href={PYPI}>PyPI</a>
        <a href="#research">Research</a>
      </span>
    </footer>
  );
}

export default function Home() {
  return (
    <div id="top">
      <Nav />
      <main>
        <div className="wrap">
          <section className="hero">
            <div className="hero-copy">
              <span className="eyebrow">
                <span className="pulse" /> open source · MIT · Python 3.10+
              </span>
              <h1>
                Grade the whole <span className="grad">trajectory</span>, not just the answer.
              </h1>
              <p className="lede">
                Tracegrade is the open-source eval harness for AI agents. Score tool calls, step
                budgets and final answers; run multiple trials; and fail CI when a change makes
                your agent worse.
              </p>
              <div className="cta-row">
                <a className="btn btn-primary" href={GITHUB}>
                  Star on GitHub
                </a>
                <a className="btn btn-ghost" href="#quickstart">
                  Quickstart
                </a>
              </div>
              <div className="install">
                <code>pip install tracegrade</code>
                <span className="install-hint">Python 3.10+ · no API key needed to start</span>
              </div>
            </div>
            <div className="hero-visual">
              <Terminal />
            </div>
          </section>

          <div className="strip">
            <div className="strip-item">
              <div className="strip-value">15</div>
              <div className="strip-label">built-in graders</div>
            </div>
            <div className="strip-item">
              <div className="strip-value">pass@k + pass^k</div>
              <div className="strip-label">capability vs reliability</div>
            </div>
            <div className="strip-item">
              <div className="strip-value">exit 1</div>
              <div className="strip-label">on regressions</div>
            </div>
            <div className="strip-item">
              <div className="strip-value">0</div>
              <div className="strip-label">frameworks you must adopt</div>
            </div>
          </div>
        </div>

        <Features />
        <Quickstart />
        <Graders />
        <Reliability />
        <Compare />
        <Research />
        <FinalCta />
      </main>
      <Footer />
    </div>
  );
}
