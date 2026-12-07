# Launching Tracegrade today

A practical checklist to go from local source to public product. Work top to
bottom; each section is independent.

## 0. Pre-flight (15 min)

- [ ] `pip install -e ".[dev]"` and `pytest` - all green.
- [ ] `ruff check .` - clean.
- [ ] `python examples/quickstart.py` - runs.
- [ ] `tracegrade init` in an empty dir, then `tracegrade run tasks.jsonl --agent agent:my_agent` - works.
- [ ] Decide the final name: `tracegrade` on PyPI is available as of this writing
      (checked with `pip index versions tracegrade`). Re-check before publishing.
- [ ] Create the GitHub org/user and repo (`Mraghuvaran/tracegrade` is the URL used
      in the README and site; update both if you use a different owner).

## 1. Repository (10 min)

```bash
cd tracegrade
git init
git add -A
git commit -m "Tracegrade 0.1.0: trajectory-level evals for AI agents"
gh repo create tracegrade --public --source=. --push   # or create on github.com and push
```

- [ ] Add a one-line description: "Trajectory-level evals for AI agents."
- [ ] Add topics: `evals`, `agents`, `llm`, `evaluation`, `python`, `benchmark`.
- [ ] Confirm Actions is enabled (the CI workflow runs on push).

## 2. PyPI (15 min)

Recommended: Trusted Publishing (no API token stored).

```bash
pip install build
python -m build            # dist/tracegrade-0.1.0-py3-none-any.whl + sdist
```

- [ ] Create a `tracegrade` project on https://pypi.org/manage/account/publishing/
      with a GitHub Actions trusted publisher for workflow `publish.yml`
      (or upload manually with `twine upload dist/*`).
- [ ] Verify: `pip install tracegrade` in a fresh venv, then `tracegrade version`.
- [ ] Tag the release: `git tag v0.1.0 && git push --tags`.

## 3. Landing page (10 min)

```bash
cd site
npm install
npm run build             # must succeed before deploying
npx vercel --prod         # or connect the repo to Vercel
```

- [ ] Point a domain at it (e.g. `tracegrade.dev`) and update the README badge
      links if the repo owner differs.
- [ ] Check the page on mobile width and with `prefers-reduced-motion`.

## 4. Launch posts

### Hacker News (Show HN)

Title: `Show HN: Tracegrade - open-source trajectory evals for AI agents`

Body:

> Agent evals usually grade the final answer and ignore the trajectory. That
> hides the interesting failures: wrong tools, wasted steps, silent retries.
> Tracegrade grades the whole trace (tool order, arguments, step budget, final
> answer), runs each task multiple times so you get pass@k vs pass^k and
> bootstrap confidence intervals, and diffs runs so CI fails when a change makes
> an agent worse.
>
> Any agent is just a callable `(Task) -> Trajectory | str`, so it wraps
> LangGraph/smolagents/AutoGen/your own loop without a migration. It's MIT,
> Python, and `pip install tracegrade` gets you a runnable example with no API
> key. Happy to hear what graders or integrations you'd want next.

### X / Bluesky / LinkedIn

> Launching Tracegrade today: open-source trajectory evals for AI agents.
> Grade tool calls, step budgets and answers - then gate regressions in CI with
> pass@k / pass^k and confidence intervals. MIT, Python, no lock-in.
> `pip install tracegrade` → https://github.com/Mraghuvaran/tracegrade

### Reddit / Discord

Post in r/MachineLearning (with the paper-free project framing), r/LocalLLaMA,
and the MLOps/eval Discords. Lead with the problem, share the CLI output, ask
for grader requests.

## 5. Post-launch (same day)

- [ ] Watch issues for install problems; `pip` on Windows/macOS is the usual first bug.
- [ ] Reply to every HN comment for the first few hours.
- [ ] Cut `0.1.1` quickly for any real bug (small, fast releases build trust).
- [ ] Record a 60-second screencast: init → run → compare.
- [ ] Open "good first issue" tickets for the roadmap items.

## Known gaps to be honest about

- No hosted dashboard yet (runs are JSON files; bring your own storage).
- LLM judge quality depends on the judge model; no calibration tooling yet.
- Concurrency is thread-based; per-task timeouts are not enforced by the runner.
- PyPI/GitHub org names above are placeholders until you create them.
