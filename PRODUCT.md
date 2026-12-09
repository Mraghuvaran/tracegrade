# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

AI evaluation researchers and platform engineers at model labs and agent companies who must decide whether an agent change is real, and open-source developers reproducing those decisions locally. They work in a terminal and a browser on the same machine: run suites in CI, inspect failing trajectories, compare a candidate against a baseline, and defend the result to a reviewer.

## Product Purpose

Tracegrade evaluates AI agents with execution-graded tasks and statistically honest reporting. It turns a suite of tasks, repeated trials, grades, and full trajectories into one artifact that carries its own uncertainty, then exposes that artifact through a CLI, JSON, HTML reports, and a local password-protected viewer. Success means a reviewer can tell whether a change is an improvement, a regression, noise, or equivalent within a stated margin.

## Positioning

The unit of evidence is a self-describing run artifact: tasks, trials, execution grades, traces, token usage, latency, metadata, and environment fingerprint. Every downstream surface - pass@k, ICC reliability, bootstrap intervals, sign-flip tests, TOST equivalence, task slices, contamination, cost per pass - reads that same artifact. A neighboring eval tool can copy a metric, but not the chain from executed trajectory to decision without rebuilding the artifact model.

## Operating Context

- Python package and Typer CLI (`tracegrade init|run|compare|report|diagnose|serve|calibrate|robust|variance|slices|contamination|insights`).
- Local viewer served by a stdlib-only Python process, password login, HMAC session cookie, loopback binding, strict CSP, no external assets.
- Run artifacts live under `.tracegrade/runs/`; the viewer and reports read them directly.
- Primary surfaces: runs list, leaderboard, run detail (signal, slices, task list, trace inspector), compare, command palette, HTML/Markdown/JSON reports, and a Next.js landing page.
- Benchmark adapters already exist for SWE-bench, tau-bench, GAIA, WebArena, and generic records; HumanEval is used for the external validation study.

## Capabilities and Constraints

- 17 grader types including execution via `SubprocessGrader`; deterministic trials, concurrency, retries.
- Statistical layer: pass@k/pass^k, bootstrap CIs, MDE, sign-flip permutation, TOST equivalence, stratified bootstrap, sequential alpha spending, variance decomposition (ICC), robustness perturbations, judge calibration, contamination n-gram checks, task slicing.
- The viewer must stay dependency-free (vanilla JS/CSS, inline SVG) and CSP-safe: no CDN fonts, no external images, no inline event handlers.
- Local-first and open source; the viewer is not a hosted multi-tenant service. No fabricated customers, logos, benchmark numbers, or testimonials may appear.
- Existing visual implementation is the incumbent; this work is a deliberate redesign of its look, not a change to product truth or API behavior.

## Brand Commitments

- Name: Tracegrade.
- Voice: precise, technical, calm; instrument-panel rather than marketing hype. State uncertainty instead of hiding it.
- Open-source project at github.com/Mraghuvaran/tracegrade; PyPI package `tracegrade`.

## Evidence on Hand

- Public repository and releases v0.7.0 through v0.9.0; PyPI 0.9.0 published.
- 245+ passing tests, ruff-clean.
- Local demo artifacts for a support agent, a research agent, and a sliced suite with `split` and `difficulty` metadata.
- HumanEval validation harness (`validation/`) with a real local model, execution grading, and a report generator; artifacts are produced by running it.
- No customer logos, press, testimonials, or third-party benchmark claims are available; future work must not invent them.

## Product Principles

1. Show the uncertainty next to the number, never instead of it.
2. A result must be reproducible from the artifact, seed, and environment recorded with it.
3. Diagnose before judging: reliability, failure anatomy, and cost explain a score.
4. Precision is the aesthetic: dense data, calm surfaces, one accent.
5. The tool disappears into the decision; no decorative chartjunk.

## Accessibility & Inclusion

Keyboard-complete operation (command palette, focus-visible states), WCAG AA contrast, reduced-motion support, and a usable layout at 390 px and 1440 px. Color is never the only carrier of pass/fail status.
