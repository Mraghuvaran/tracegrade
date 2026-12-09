# SOTA eval-product UI research

Captured 2026-12-07 with an REA browser scenario (Braintrust) and Playwright/Chrome
(the rest). Screenshots live in
`C:\Users\raghu\AppData\Local\Temp\opencode\shots\research-*.png`; extracted page
text is in `research-eval-sites.json`.

## What the category actually does

### Braintrust - braintrust.dev
- One category claim ("The observability agent"), then a two-sentence workflow:
  find issues in traces, turn patterns into evals, test before shipping.
- Light canvas, oversized grotesk headline, one electric-indigo accent, sparse nav.
- Hero visual is a data/trace motif (vertical bars and dots), not a 3D illustration.
- Primary CTA is a filled pill; secondary is a pale-gray pill.

### W&B Weave - wandb.ai/site/weave
- Black canvas, a serif display headline, yellow primary CTA, product screenshot
  as proof. The eyebrow is just "WEAVE".
- Copy is problem-first: teams perfect agents offline, reliability collapses in
  production; then the mechanism (signals, evals, guardrails).

### Arize Phoenix - phoenix.arize.com
- Near-black field with a faint grid; an ecosystem constellation of capability
  chips around the product mark.
- Developer proof appears immediately: two copyable commands for local self-host.
- Social proof is counters ("3M+ downloads", "10k+ stars"), then a white section.

### Artificial Analysis - artificialanalysis.ai
- Editorial serif headline at very large scale; black/white base with one accent
  per metric (purple intelligence, yellow time, orange cost).
- Three analytical cards with direct-labeled bar charts and rotated model names.
- Segmented controls ("Highest / API Default"), right rail of new reports.
- Dense, but every mark has a label and a defined direction ("higher is better").

### SWE-bench - swebench.com
- Utilitarian leaderboard: left benchmark-family nav, filters, compare selection.
- Table columns: rank, model, agent, % resolved with an inline bar, avg $,
  trajectories, org, date, release. Footnote defines the metric.
- This is the density and scanability a serious eval table needs.

### METR - metr.org
- Deep green field, white type, research-lab tone rather than product marketing.
- Featured work cards each carry a real diagram, chart or report cover.
- Topic chips (risk assessment, capabilities, monitoring, evaluation
  infrastructure), named partnerships, press.

### Inspect (UK AISI) - inspect.aisi.org.uk
- Docs-first credibility: institution mark, left nav, right "On this page",
  prose with specifics, one red accent. No marketing furniture.

## What eval labs teach

- **METR** leads with independent reports, task-horizon curves and named
  partnerships; the unit of publication is a defensible finding, not a feature.
- **Inspect (UK AISI)** sells composability and coverage (datasets, agents,
  tools, scorers; 200+ evals; sandboxing) and keeps the tone institutional.
- **SWE-bench** publishes the harness, cost, trajectory count and date next to
  every score; the leaderboard is only trusted because those fields exist.
- **Artificial Analysis** separates intelligence, time and cost into three
  labeled views with explicit "higher/lower is better" directions, and never
  collapses them into one composite without saying so.

For Tracegrade this means: publish the run artifact, the interval, the method,
the cost and the failure anatomy together. A single score is the least
interesting number on the page.

## Methodology cues from the field

The strongest eval products make these fields visible at the point of decision:

| Cue | What good looks like |
| --- | --- |
| Unit | per-task result, per-trial result, and the cluster (task) the trials belong to |
| Uncertainty | interval, ICC/reliability, MDE, and an equivalence claim when relevant |
| Cost | dollars per trial and per passing trial, or tokens when compute is local |
| Failures | agent errors vs grader failures, ranked by cause, with a reviewable sample |
| Harness | model tag, scaffold, trials, temperature, subset/seed, date, environment |
| Limits | contamination note, quantization, subset size, and what the number does not prove |

Tracegrade already computes these; the UI should not hide them behind a tooltip.

## A/B comparison presentation

The compare surface is where eval tools most often mislead. The pattern that
holds up:

- Lead with the **decision**, not the p-value: regression, improvement,
  inconclusive, or equivalent within a stated margin.
- Show **both** the primary pass-rate delta and the score delta; one must not
  hide the other.
- Put the **paired count** and the **MDE** next to the p-values. "Not
  significant" with an MDE larger than the observed effect means the test was
  underpowered, not that nothing happened.
- Separate **"not significant"** from **"equivalent"**. Only TOST supports the
  latter.
- Use a per-task forest plot for the shape of the change, and an aggregate table
  for the summary. Sort by delta; draw the zero line; keep status as text as
  well as color.

## What to borrow

1. **One claim and one workflow sentence.** Say what the product makes possible,
   then the three-step mechanism. No feature salad above the fold.
2. **Editorial display type against mono data.** A serif headline (Instrument
   Serif is already bundled with Oil UI) plus a sans UI and mono numerals reads
   like a research lab, not a dashboard template.
3. **Real artifacts as hero proof.** Copyable commands, a run artifact, a
   confidence interval, a trial matrix. Not abstract 3D or chat bubbles.
4. **Dense leaderboard with inline distributions.** Rank, agent/model, pass rate
   with interval, cost per pass, trials, date, org. Filters and compare selection.
5. **Methodology next to every number.** Sample size, interval, equivalence
   margin, and the limitation that matters.
6. **A restrained field + one accent.** Deep green or graphite, off-white type,
   signal green for "measured"; semantic red/amber only for status.

## What to reject

Generic SaaS hero plus feature grid, gradients, glass, floating 3D blobs, chat
bubbles, rainbow charts, invented customer logos, "trusted by" without names,
and any claim that a point estimate proves an improvement.

## Blended direction: "the eval lab instrument"

**Landing (Persuade).** Deep ink-green hero with an Instrument Serif headline and
mono evidence strip. The hero proves the product with the actual HumanEval run:
90.0% trial-mean pass@1, task-cluster 95% CI 76.7-100, ICC 1.000, and the note
that the 84.1 published baseline sits inside the interval. A copyable
`pip install tracegrade` and `tracegrade run` sit beside it. Below: a light
section explaining the artifact (task -> trial -> grade -> trace -> interval),
then a dark leaderboard-style section showing runs, then install/footer.

**Viewer (Operate).** Graphite instrument panel, no marketing. The run header is
the verdict, not a hero: pass rate, interval, ICC, cost per pass, trials. The
runs page is a SWE-bench-grade table. Compare is a forest plot. Run detail pairs
a trial matrix with reliability and failure anatomy.

## Concrete v2 changes

### Landing page
- Replace the current hero with: eyebrow `TRACEGRADE`, serif two-line claim,
  one workflow sentence, copyable install command, and a compact evidence card
  built from the real validation result.
- Add a three-card "artifact" section: executed trajectory, grade with evidence,
  interval with method. Each card shows a real field, not an icon.
- Add a leaderboard-style strip with 3-4 demo runs: suite, agent, pass rate with
  a thin CI bar, cost per pass, trials. Link to the viewer.
- Use one deep field (ink green or graphite) for hero + leaderboard, one light
  field for the artifact explanation. No gradients.

### Viewer
- Runs table: rank/index, suite, agent, model, pass rate with inline CI bar,
  cost/pass, trials, date; suite chips and a compare checkbox.
- Run header: verdict sentence, then four direct-labeled metrics.
- Signal panel: keep ICC/economics/failures/latency, but add a small reliability
  histogram (per-task pass rates: 0, 1/3, 2/3, 1) and a trials-needed projection.
- Compare: a **forest plot** of per-task deltas with CI whiskers, zero line,
  sorted by delta, plus the two-row evidence table. This replaces a plain delta
  table as the primary visual.
- Run detail: a **trial matrix** (tasks x trials grid of pass/fail cells with
  hover rationale) beside the failure anatomy. It makes flakiness visible at a
  glance.
- Preserve every existing route, API contract, keyboard behavior and CSP rule.

## Guardrails

- The 90.0% result is consistent with the 84.1 baseline, not proof of a win.
  Never write "beats" or "outperforms" without the interval.
- No invented benchmark numbers, logos, testimonials, or customer names.
- Self-host fonts (Instrument Serif) or use system fonts; no external CDNs.
- Color is never the only carrier of pass/fail or regression status.
- Keep the viewer dependency-free and CSP-safe; inline SVG only.
