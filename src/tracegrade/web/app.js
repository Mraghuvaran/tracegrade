/* Tracegrade local viewer
 * Vanilla ES modules, hash routing, no build step.
 */

const state = {
  authRequired: false,
  loginError: "",
  runs: null,
  leaderboard: null,
  run: null,
  insights: null,
  tasks: [],
  task: null,
  compare: null,
  compareParams: { baseline: "", candidate: "", threshold: "0" },
  slices: null,
  sliceKey: null,
  filter: "",
  suite: "all",
  sort: { key: "when", dir: "desc" },
  palette: { open: false, query: "", index: 0 },
  error: null,
};

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// ---------------------------------------------------------------- utilities

async function api(path, { method = "GET", body } = {}) {
  const response = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try {
    data = await response.json();
  } catch {
    /* empty or non-JSON body */
  }
  if (response.status === 401) {
    state.authRequired = true;
    throw new ApiError("unauthorized", 401);
  }
  if (!response.ok) {
    throw new ApiError(data.error || response.statusText, response.status);
  }
  return data;
}

const ESCAPES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ESCAPES[char]);
}

function fmtPct(value, digits = 1) {
  return value === null || value === undefined ? "n/a" : `${(value * 100).toFixed(digits)}%`;
}

function fmtScore(value) {
  return value === null || value === undefined ? "n/a" : Number(value).toFixed(2);
}

function signed(value, digits = 2, suffix = "") {
  if (value === null || value === undefined) return "n/a";
  const number = Number(value);
  if (Math.abs(number) < 1e-12) return `0${suffix}`;
  return `${number > 0 ? "+" : ""}${number.toFixed(digits)}${suffix}`;
}

function signedPct(value) {
  return value === null || value === undefined ? "n/a" : `${signed(value * 100, 1)}pp`;
}

function compact(value) {
  return new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(
    Number(value || 0),
  );
}

function fmtDate(iso) {
  if (!iso) return "unknown time";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function relTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  if (seconds < 86400 * 7) return `${Math.floor(seconds / 86400)}d ago`;
  return date.toLocaleDateString();
}

function toneFor(rate) {
  if (rate >= 0.999) return "pass";
  if (rate <= 0) return "fail";
  return "partial";
}

function meterTone(rate) {
  if (rate >= 0.9) return "";
  if (rate >= 0.5) return "warn";
  return "bad";
}

// ---------------------------------------------------------------- icons

const ICONS = {
  runs: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 6h16M4 12h16M4 18h10"/></svg>`,
  leaderboard: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 21h8M12 17v4M7 4h10v5a5 5 0 0 1-10 0V4Z"/><path d="M7 6H4v2a3 3 0 0 0 3 3M17 6h3v2a3 3 0 0 1-3 3"/></svg>`,
  compare: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4v12m0 0-3-3m3 3 3-3M17 20V8m0 0-3 3m3-3 3 3"/></svg>`,
  refresh: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6"/></svg>`,
  arrow: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>`,
  logo: `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" aria-hidden="true"><path d="M4 7V5a1 1 0 0 1 1-1h3M4 17v2a1 1 0 0 0 1 1h3M20 7V5a1 1 0 0 0-1-1h-3M20 17v2a1 1 0 0 1-1 1h-3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M8.5 12.5l2.5 2.5 4.5-5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
};

// ---------------------------------------------------------------- routing

function parseHash() {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [pathPart, queryPart = ""] = raw.split("?");
  const segments = pathPart.split("/").filter(Boolean).map((segment) => {
    try {
      return decodeURIComponent(segment);
    } catch {
      return segment;
    }
  });
  const params = new URLSearchParams(queryPart);
  if (segments[0] === "leaderboard") return { name: "leaderboard" };
  if (segments[0] === "compare") return { name: "compare", params };
  if (segments[0] === "runs" && segments[1]) {
    return segments[2]
      ? { name: "task", runId: segments[1], taskId: segments[2] }
      : { name: "run", runId: segments[1] };
  }
  return { name: "runs" };
}

async function refreshRuns() {
  const data = await api("/api/runs");
  state.runs = data.runs;
  state.authRequired = false;
}

async function loadLeaderboard() {
  if (state.leaderboard) return;
  const data = await api("/api/leaderboard");
  state.leaderboard = data.leaderboard;
}

async function loadRun(runId) {
  if (state.run && state.run.run_id === runId) return;
  state.run = null;
  state.tasks = [];
  state.task = null;
  const data = await api(`/api/runs/${encodeURIComponent(runId)}`);
  state.run = data.run;
  state.tasks = data.tasks;
}

async function loadTask(taskId) {
  if (state.task && state.task.task_id === taskId) return;
  state.task = null;
  const data = await api(
    `/api/runs/${encodeURIComponent(state.run.run_id)}/tasks/${encodeURIComponent(taskId)}`,
  );
  state.task = data;
}

async function loadInsights(runId) {
  if (state.insights && state.insights.run_id === runId) return;
  state.insights = null;
  try {
    state.insights = await api(`/api/runs/${encodeURIComponent(runId)}/insights`);
  } catch {
    state.insights = null; // analytics are additive: never break the trace view
  }
}

function preferredSliceKey(keys) {
  if (!keys || !keys.length) return null;
  return keys.includes("split") ? "split" : keys[0];
}

async function loadSlices(runId, key) {
  if (!key) return;
  if (state.slices && state.slices.run_id === runId && state.slices.key === key) return;
  state.slices = null;
  state.sliceKey = key;
  try {
    const data = await api(
      `/api/runs/${encodeURIComponent(runId)}/slices?by=${encodeURIComponent(key)}`,
    );
    state.slices = { ...data, run_id: runId };
  } catch {
    state.slices = null;
  }
}

async function loadCompare(params) {
  if (!state.runs || state.runs.length === 0) {
    state.compare = null;
    return;
  }
  const ids = state.runs.map((run) => run.run_id);
  const pick = (value, fallback) => (value && ids.includes(value) ? value : fallback);
  const baseline = pick(params.get("baseline"), ids[1] || ids[0]);
  const candidate = pick(params.get("candidate"), ids[0]);
  const threshold = params.get("threshold") || "0";
  state.compareParams = { baseline, candidate, threshold };
  const query = new URLSearchParams({ baseline, candidate, threshold });
  state.compare = await api(`/api/compare?${query.toString()}`);
}

async function route() {
  const view = parseHash();
  state.error = null;
  try {
    if (!state.runs) await refreshRuns();
    if (view.name === "run" || view.name === "task") await loadRun(view.runId);
    if (view.name === "run" || view.name === "task") await loadInsights(view.runId);
    if (view.name === "run" || view.name === "task") {
      const keys = state.insights && state.insights.slice_keys ? state.insights.slice_keys : [];
      if (keys.length) {
        const preferred = preferredSliceKey(keys);
        const key = state.sliceKey && keys.includes(state.sliceKey) ? state.sliceKey : preferred;
        await loadSlices(view.runId, key);
      }
    }
    if (view.name === "task") await loadTask(view.taskId);
    if (view.name === "compare") await loadCompare(view.params);
    if (view.name === "leaderboard") await loadLeaderboard();
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) {
      state.error = error.message || "Something went wrong";
    }
  }
  render();
}

// ---------------------------------------------------------------- views

function loginView() {
  return `
  <div class="gate">
    <div class="gate-panel">
      <div class="brand">${ICONS.logo}<span>tracegrade</span></div>
      <p class="gate-sub">Local trace viewer</p>
      <form data-form="login" novalidate>
        ${state.loginError ? `<p class="gate-error">${esc(state.loginError)}</p>` : ""}
        <div class="field">
          <label for="password">Password</label>
          <input id="password" name="password" type="password" autocomplete="current-password" autofocus required />
        </div>
        <button class="btn btn-primary" type="submit">Unlock viewer</button>
      </form>
      <p class="gate-hint">The password is printed in the terminal running <code>tracegrade serve</code>.</p>
    </div>
  </div>`;
}

function navItem(href, icon, label, active, count) {
  return `<a class="nav-item${active ? " active" : ""}" href="${href}">${icon}<span>${label}</span>${
    count !== undefined ? `<span class="count">${count}</span>` : ""
  }</a>`;
}

function shellView() {
  const view = parseHash();
  const isCompare = view.name === "compare";
  const isLeaderboard = view.name === "leaderboard";
  const runCount = state.runs ? state.runs.length : "";
  const agentCount = state.leaderboard ? state.leaderboard.length : "";
  return `
  <div class="shell">
    <aside class="rail">
      <a class="brand" href="#/runs">${ICONS.logo}<span>tracegrade</span></a>
      <nav class="nav" aria-label="Views">
        ${navItem("#/runs", ICONS.runs, "Runs", !isCompare && !isLeaderboard, runCount)}
        ${navItem("#/leaderboard", ICONS.leaderboard, "Leaderboard", isLeaderboard, agentCount)}
        ${navItem("#/compare", ICONS.compare, "Compare", isCompare)}
      </nav>
      <div class="rail-foot">
        <span class="conn"><span class="dot"></span><span>localhost</span></span>
        <button class="logout" type="button" data-action="logout">Sign out</button>
      </div>
    </aside>
    <main class="main">
      <header class="topbar">
        <div class="crumbs">${crumbs(view)}</div>
        <div class="top-actions">
          <a class="top-link" href="https://github.com/Mraghuvaran/tracegrade" target="_blank" rel="noreferrer">Docs ${ICONS.arrow}</a>
        </div>
      </header>
      <div class="content">${contentView(view)}</div>
    </main>
  </div>`;
}

function crumbs(view) {
  if (view.name === "run") {
    return `<a href="#/runs">Runs</a><span class="sep">/</span><span class="current">${esc(view.runId)}</span>`;
  }
  if (view.name === "task") {
    return `<a href="#/runs">Runs</a><span class="sep">/</span><a href="#/runs/${encodeURIComponent(view.runId)}">${esc(view.runId)}</a><span class="sep">/</span><span class="current">${esc(view.taskId)}</span>`;
  }
  if (view.name === "compare") {
    return `<a href="#/runs">Runs</a><span class="sep">/</span><span class="current">Compare</span>`;
  }
  if (view.name === "leaderboard") {
    return `<a href="#/runs">Runs</a><span class="sep">/</span><span class="current">Leaderboard</span>`;
  }
  return `<span class="current">Runs</span>`;
}

function contentView(view) {
  if (view.name === "runs") return runsView();
  if (view.name === "leaderboard") return leaderboardView();
  if (view.name === "run" || view.name === "task") return runView();
  if (view.name === "compare") return compareView();
  return runsView();
}

// -- runs list --------------------------------------------------------- #

const SORT_KEYS = {
  run: (run) => run.run_id,
  suite: (run) => run.suite_name,
  agent: (run) => run.agent,
  pass: (run) => run.pass_rate,
  score: (run) => run.mean_score,
  trials: (run) => run.trials,
  when: (run) => run.started_at,
};

function suites() {
  return [...new Set((state.runs || []).map((run) => run.suite_name))].sort();
}

function filteredRuns() {
  const needle = state.filter.trim().toLowerCase();
  let runs = state.runs || [];
  if (state.suite !== "all") runs = runs.filter((run) => run.suite_name === state.suite);
  if (needle) {
    runs = runs.filter((run) =>
      [run.run_id, run.suite_name, run.agent, ...Object.values(run.metadata || {})]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }
  const key = SORT_KEYS[state.sort.key] || SORT_KEYS.when;
  const direction = state.sort.dir === "asc" ? 1 : -1;
  return [...runs].sort((a, b) => {
    const left = key(a);
    const right = key(b);
    if (left === right) return 0;
    return (left < right ? -1 : 1) * direction;
  });
}

function sortHeader(key, label, className = "") {
  const active = state.sort.key === key;
  const caret = active ? (state.sort.dir === "asc" ? "↑" : "↓") : "";
  return `<button class="sort-head${active ? " active" : ""} ${className}" type="button" data-sort="${key}">
    <span>${esc(label)}</span>${caret ? `<span class="caret">${caret}</span>` : ""}
  </button>`;
}

function suiteChips() {
  const all = suites();
  if (all.length < 2) return "";
  const chip = (value, label) =>
    `<button class="chip${state.suite === value ? " active" : ""}" type="button" data-suite="${esc(value)}">${esc(label)}</button>`;
  return `<div class="chips">${chip("all", "All suites")}${all.map((name) => chip(name, name)).join("")}</div>`;
}

function runRow(run) {
  return `<a class="run-row" href="#/runs/${encodeURIComponent(run.run_id)}">
    <span class="run-id"><span class="dot-status ${run.error_rate > 0 ? "partial" : "pass"}"></span><span class="run-id-text">${esc(run.run_id)}</span></span>
    <span class="col-suite suite">${esc(run.suite_name)}</span>
    <span class="col-agent agent" title="${esc(run.agent)}">${esc(run.agent)}</span>
    <span class="meter"><progress class="meter-track ${meterTone(run.pass_rate)}" max="100" value="${(run.pass_rate * 100).toFixed(1)}"></progress><span class="meter-value">${fmtPct(run.pass_rate)}</span></span>
    <span class="col-score num">${fmtScore(run.mean_score)}</span>
    <span class="col-trials num">${run.trials}</span>
    <span class="col-when when">${relTime(run.started_at)}</span>
  </a>`;
}

function runsTableHtml(runs) {
  return `<div class="run-table">
    <div class="run-row head">
      ${sortHeader("run", "Run")}${sortHeader("suite", "Suite", "col-suite")}${sortHeader("agent", "Agent", "col-agent")}
      ${sortHeader("pass", "Pass rate")}${sortHeader("score", "Score", "col-score")}${sortHeader("trials", "Trials", "col-trials")}${sortHeader("when", "When", "col-when")}
    </div>
    ${
      runs.length
        ? runs.map(runRow).join("")
        : `<div class="no-match">No runs match the current filter.</div>`
    }
  </div>`;
}

function runsView() {
  if (state.error) return errorBanner(state.error);
  if (!state.runs) return skeletonView();
  if (state.runs.length === 0) return emptyView();
  const suites = new Set(state.runs.map((run) => run.suite_name)).size;
  const latest = state.runs[0] ? state.runs[0].started_at : "";
  return `
  <div class="page-head">
    <div>
      <h1>Runs</h1>
      <p class="sub">${state.runs.length} run${state.runs.length === 1 ? "" : "s"} · ${suites} suite${suites === 1 ? "" : "s"}${latest ? ` · latest ${relTime(latest)}` : ""}</p>
    </div>
    <div class="page-actions">
      <div class="search">
        <input id="run-search" type="search" placeholder="Filter runs" value="${esc(state.filter)}" aria-label="Filter runs" autocomplete="off" />
      </div>
      <button class="btn" type="button" data-action="refresh">${ICONS.refresh}<span>Refresh</span></button>
    </div>
  </div>
  ${suiteChips()}
  ${runsTableHtml(filteredRuns())}`;
}

// -- command palette --------------------------------------------------- #

function paletteCommands() {
  const commands = [
    { label: "Go to Runs", hint: "view", run: () => { window.location.hash = "#/runs"; } },
    { label: "Go to Leaderboard", hint: "view", run: () => { window.location.hash = "#/leaderboard"; } },
    { label: "Go to Compare", hint: "view", run: () => { window.location.hash = "#/compare"; } },
    { label: "Refresh data", hint: "action", run: () => { refreshAll(); } },
    { label: "Sign out", hint: "action", run: () => { signOut(); } },
  ];
  for (const run of state.runs || []) {
    commands.push({
      label: `${run.suite_name} · ${run.agent}`,
      hint: run.run_id,
      run: () => {
        window.location.hash = `#/runs/${encodeURIComponent(run.run_id)}`;
      },
    });
  }
  return commands;
}

function paletteMatches() {
  const needle = state.palette.query.trim().toLowerCase();
  const commands = paletteCommands();
  if (!needle) return commands.slice(0, 8);
  return commands
    .filter((command) => `${command.label} ${command.hint}`.toLowerCase().includes(needle))
    .slice(0, 8);
}

function paletteListHtml() {
  const items = paletteMatches();
  return `<ul class="palette-list">
        ${
          items.length
            ? items
                .map(
                  (command, index) =>
                    `<li><button class="palette-item${index === state.palette.index ? " active" : ""}" type="button" data-palette="${index}">
                      <span>${esc(command.label)}</span><span class="palette-hint">${esc(command.hint)}</span>
                    </button></li>`,
                )
                .join("")
            : `<li class="palette-empty">No matches</li>`
        }
      </ul>`;
}

function paletteView() {
  if (!state.palette.open) return "";
  return `<div class="palette-backdrop" data-action="palette-close">
    <div class="palette" role="dialog" aria-label="Command palette">
      <input id="palette-input" type="text" placeholder="Jump to a run or view…" value="${esc(state.palette.query)}" autocomplete="off" spellcheck="false" />
      ${paletteListHtml()}
      <div class="palette-foot"><span>↑↓ navigate</span><span>↵ open</span><span>esc close</span><span class="palette-key">ctrl k</span></div>
    </div>
  </div>`;
}

async function refreshAll() {
  state.runs = null;
  state.leaderboard = null;
  state.run = null;
  state.insights = null;
  state.task = null;
  state.compare = null;
  await route();
}

async function signOut() {
  try {
    await api("/api/logout", { method: "POST" });
  } catch {
    /* already signed out */
  }
  state.runs = null;
  state.leaderboard = null;
  state.run = null;
  state.insights = null;
  state.tasks = [];
  state.task = null;
  state.compare = null;
  state.authRequired = true;
  render();
}

// -- leaderboard ------------------------------------------------------- #

function leaderboardRow(entry, index) {
  const suites = entry.suites.join(", ");
  return `<a class="run-row" href="#/runs/${encodeURIComponent(entry.latest_run_id)}">
    <span class="run-id"><span class="run-id-text">${index + 1}. ${esc(entry.agent)}</span></span>
    <span class="col-suite suite">${entry.runs}</span>
    <span class="col-agent agent" title="${esc(suites)}">${esc(suites)}</span>
    <span class="meter"><progress class="meter-track ${meterTone(entry.pass_rate_mean)}" max="100" value="${(entry.pass_rate_mean * 100).toFixed(1)}"></progress><span class="meter-value">${fmtPct(entry.pass_rate_mean)}</span></span>
    <span class="col-score num">${fmtPct(entry.pass_rate_best)}</span>
    <span class="col-trials num">${entry.trials}</span>
    <span class="col-when when">${relTime(entry.latest_started_at)}</span>
  </a>`;
}

function leaderboardView() {
  if (state.error) return errorBanner(state.error);
  if (!state.leaderboard) return skeletonView();
  if (state.leaderboard.length === 0) {
    return emptyView("No agents ranked yet", "Run an eval and every agent that produced a run appears here.");
  }
  return `
  <div class="page-head">
    <div>
      <h1>Leaderboard</h1>
      <p class="sub">${state.leaderboard.length} agent${state.leaderboard.length === 1 ? "" : "s"} ranked by mean pass rate across runs</p>
    </div>
    <div class="page-actions">
      <button class="btn" type="button" data-action="refresh">${ICONS.refresh}<span>Refresh</span></button>
    </div>
  </div>
  <div class="run-table">
    <div class="run-row head" aria-hidden="true">
      <span>Agent</span><span class="col-suite">Runs</span><span class="col-agent">Suites</span>
      <span>Pass rate</span><span class="col-score">Best</span><span class="col-trials">Trials</span><span class="col-when">Latest</span>
    </div>
    ${state.leaderboard.map(leaderboardRow).join("")}
  </div>`;
}

// -- run detail -------------------------------------------------------- #

function metric(label, value, sub = "") {
  return `<div class="metric"><div class="label">${esc(label)}</div><div class="value">${value}</div>${
    sub ? `<div class="sub">${sub}</div>` : ""
  }</div>`;
}

// -- signal (analytics) ------------------------------------------------ #

function pctPos(value, max = 1, width = 220, pad = 7) {
  const clamped = Math.max(0, Math.min(max, Number(value) || 0));
  return pad + (clamped / max) * (width - pad * 2);
}

function ciBand(low, high, value, { label = "", max = 1 } = {}) {
  const width = 220;
  const height = 30;
  const y = 11;
  const x0 = pctPos(low, max, width);
  const x1 = pctPos(high, max, width);
  const xv = pctPos(value, max, width);
  return `<svg class="ci-band" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(label)}">
    <line class="ci-track" x1="7" y1="${y}" x2="${width - 7}" y2="${y}"></line>
    <rect class="ci-range" x="${x0}" y="${y - 5}" width="${Math.max(3, x1 - x0)}" height="10" rx="5"></rect>
    <line class="ci-tick" x1="${x0}" y1="${y - 7}" x2="${x0}" y2="${y + 7}"></line>
    <line class="ci-tick" x1="${x1}" y1="${y - 7}" x2="${x1}" y2="${y + 7}"></line>
    <circle class="ci-dot" cx="${xv}" cy="${y}" r="3.6"></circle>
  </svg>`;
}

function iccGauge(icc) {
  const width = 220;
  const y = 12;
  const pct = Math.max(0, Math.min(1, Number(icc) || 0));
  const x = 7 + pct * (width - 14);
  const tone = pct >= 0.8 ? "#3ddc97" : pct >= 0.4 ? "#fbbf24" : "#fb7185";
  const ticks = [0.25, 0.5, 0.75]
    .map((t) => {
      const tx = 7 + t * (width - 14);
      return `<line class="icc-tick" x1="${tx}" y1="${y - 5}" x2="${tx}" y2="${y + 5}"></line>`;
    })
    .join("");
  return `<svg class="icc-gauge" viewBox="0 0 ${width} 28" role="img" aria-label="Single-trial reliability ${(pct * 100).toFixed(0)} percent">
    <rect class="icc-track" x="7" y="${y - 3}" width="${width - 14}" height="6" rx="3"></rect>
    <rect x="7" y="${y - 3}" width="${Math.max(2, x - 7)}" height="6" rx="3" fill="${tone}"></rect>
    ${ticks}
    <line class="icc-needle" x1="${x}" y1="${y - 9}" x2="${x}" y2="${y + 9}"></line>
  </svg>`;
}

function reliabilityLabel(icc) {
  if (icc < 0.2) return { text: "noise-dominated", tone: "bad-text" };
  if (icc < 0.4) return { text: "weak", tone: "warn-text" };
  if (icc < 0.6) return { text: "moderate", tone: "warn-text" };
  if (icc < 0.8) return { text: "substantial", tone: "ok-text" };
  return { text: "near-deterministic", tone: "ok-text" };
}

function signalCard(title, note, body, foot = "") {
  return `<article class="signal-card">
    <header><h2>${esc(title)}</h2>${note ? `<span class="signal-note">${esc(note)}</span>` : ""}</header>
    <div class="signal-body">${body}</div>
    ${foot ? `<div class="signal-foot">${foot}</div>` : ""}
  </article>`;
}

function sliceRow(name, row) {
  return `<div class="slice-row">
    <span class="slice-name">${esc(name)}</span>
    <span class="num">${row.tasks}</span>
    <span class="num">${row.trials}</span>
    <span class="meter"><progress class="meter-track ${meterTone(row.pass_rate)}" max="100" value="${(row.pass_rate * 100).toFixed(1)}"></progress><span class="meter-value">${fmtPct(row.pass_rate)}</span></span>
    <span class="slice-band">${ciBand(row.mean_score_ci[0], row.mean_score_ci[1], row.mean_score, {
      label: `score interval for ${name}`,
    })}</span>
    <span class="num">${fmtScore(row.mean_score)}</span>
  </div>`;
}

function slicePanel() {
  const insights = state.insights;
  const keys = insights && insights.slice_keys ? insights.slice_keys : [];
  if (!keys.length) return "";
  const key = state.sliceKey || keys[0];
  const data = state.slices && state.slices.key === key ? state.slices : null;
  const rows = data ? Object.entries(data.slices || {}) : [];
  const worst = rows.length
    ? rows.reduce((acc, entry) => (entry[1].pass_rate < acc[1].pass_rate ? entry : acc))
    : null;
  return `<section class="signal slice-panel">
    <div class="signal-head">
      <h2>Slices</h2>
      <div class="slice-controls">
        <label for="slice-key">Group by</label>
        <select id="slice-key" data-slice-key>
          ${keys
            .map(
              (option) =>
                `<option value="${esc(option)}"${option === key ? " selected" : ""}>${esc(option)}</option>`,
            )
            .join("")}
        </select>
        ${
          data
            ? `<span class="slice-pooled">pooled <b>${fmtScore(data.pooled_mean)}</b> · stratified 95% CI ${fmtScore(data.ci[0])} – ${fmtScore(data.ci[1])}</span>`
            : ""
        }
      </div>
    </div>
    <div class="slice-table">
      <div class="slice-row head" aria-hidden="true">
        <span>Slice</span><span class="num">Tasks</span><span class="num">Trials</span>
        <span>Pass rate</span><span>Score CI</span><span class="num">Score</span>
      </div>
      ${
        data
          ? rows
              .map(
                ([name, row]) =>
                  `${sliceRow(name, row)}${worst && name === worst[0] ? "" : ""}`,
              )
              .join("")
          : skeletonLines(3)
      }
    </div>
    ${
      worst
        ? `<p class="slice-note">Weakest slice: <b>${esc(worst[0])}</b> at ${fmtPct(worst[1].pass_rate)} — the pooled number hides this.</p>`
        : ""
    }
  </section>`;
}

function signalPanel() {
  const data = state.insights;
  if (!data) return "";
  const summary = data.summary || {};
  const passCi = summary.pass_rate_ci || [0, 0];
  const scoreCi = summary.mean_score_ci || [0, 0];
  const reliability = data.reliability || {};
  const cost = data.cost;
  const errors = data.errors || {};
  const latency = data.latency || {};

  const relCard = reliability.available
    ? signalCard(
        "Reliability",
        "ICC across trials",
        `<div class="rel-head">
           <div class="rel-value">${Number(reliability.icc).toFixed(2)}</div>
           <div class="rel-meta"><span class="${reliabilityLabel(reliability.icc).tone}">${reliabilityLabel(reliability.icc).text}</span><span>${fmtPct(reliability.task_variance_share)} of spread is task signal</span></div>
         </div>
         ${iccGauge(reliability.icc)}
         <div class="rel-scale"><span>0</span><span>chance</span><span>1</span></div>`,
        `Needs ${reliability.trials_for_0_8 ?? "n/a"} trial${reliability.trials_for_0_8 === 1 ? "" : "s"} for 0.8 reliability, ${reliability.trials_for_0_9 ?? "n/a"} for 0.9.`,
      )
    : signalCard(
        "Reliability",
        "ICC across trials",
        `<p class="signal-empty">${esc(reliability.reason || "Not enough repeated trials.")}</p>`,
        "Run with <code>--trials 3</code> or more to decompose noise.",
      );

  const costCard = cost && cost.available
    ? signalCard(
        "Unit economics",
        cost.model,
        `<div class="econ">
           <div><span class="econ-label">Total</span><span class="econ-value">$${Number(cost.total_cost_usd).toFixed(3)}</span></div>
           <div><span class="econ-label">Per trial</span><span class="econ-value">$${Number(cost.cost_per_trial_usd).toFixed(4)}</span></div>
           <div><span class="econ-label">Per pass</span><span class="econ-value strong">${
             cost.cost_per_passed_trial_usd === null ? "n/a" : `$${Number(cost.cost_per_passed_trial_usd).toFixed(4)}`
           }</span></div>
         </div>`,
        `${compact(data.summary.total_tokens)} tokens across ${data.summary.trials} trials.`,
      )
    : signalCard(
        "Unit economics",
        cost && cost.model ? cost.model : "no model tag",
        `<p class="signal-empty">${esc(cost && cost.reason ? cost.reason : "Tag the run with --tag model=gpt-4o-mini to price it.")}</p>`,
      );

  const errorCard = signalCard(
    "Failure anatomy",
    "where trials die",
    `<div class="err-split">
       <div><span class="econ-label">Agent errors</span><span class="econ-value">${errors.agent_errors ?? 0}</span></div>
       <div><span class="econ-label">Grader failures</span><span class="econ-value">${errors.failing_trials ?? 0}</span></div>
     </div>
     <div class="fail-list">${
       (errors.top_grader_failures || [])
         .map(
           (row) => `<div class="fail-row"><span>${esc(row.grader)}</span><span class="fail-count">${row.count}</span></div>`,
         )
         .join("") || `<p class="signal-empty">Every graded trial passed.</p>`
     }</div>`,
  );

  const latencyCard = signalCard(
    "Latency",
    latency.slowest_task ? `slowest ${latency.slowest_task}` : "",
    `<div class="econ">
       <div><span class="econ-label">p50</span><span class="econ-value">${Number(latency.p50 || 0).toFixed(2)}s</span></div>
       <div><span class="econ-label">p95</span><span class="econ-value">${Number(latency.p95 || 0).toFixed(2)}s</span></div>
       <div><span class="econ-label">max</span><span class="econ-value">${Number(latency.max || 0).toFixed(2)}s</span></div>
     </div>`,
    `${data.tool_hygiene ? `${data.tool_hygiene.errors} tool errors, ${data.tool_hygiene.repeated} repeats` : ""}`,
  );

  return `<section class="signal">
    <div class="signal-head">
      <h2>Signal</h2>
      <div class="signal-bands">
        <span class="band-label">Pass rate</span>
        ${ciBand(passCi[0], passCi[1], summary.pass_rate, { label: "pass rate confidence interval" })}
        <span class="band-label">Score</span>
        ${ciBand(scoreCi[0], scoreCi[1], summary.mean_score, { label: "mean score confidence interval" })}
      </div>
    </div>
    <div class="signal-grid">${relCard}${costCard}${errorCard}${latencyCard}</div>
  </section>`;
}

function taskBand(task) {
  const insights = state.insights;
  if (!insights) return "";
  const row = (insights.tasks || []).find((item) => item.task_id === task.task_id);
  if (!row) return "";
  return `<span class="task-band">${ciBand(row.score_ci[0], row.score_ci[1], row.mean_score, {
    label: `score interval for ${task.task_id}`,
  })}</span>`;
}

function taskRow(task) {
  const selected = state.task && state.task.task_id === task.task_id;
  return `<li class="task-item">
    <a class="${selected ? "selected" : ""}" href="#/runs/${encodeURIComponent(state.run.run_id)}/${encodeURIComponent(task.task_id)}">
      <span class="dot-status ${toneFor(task.pass_rate)}"></span>
      <span class="task-name" title="${esc(task.task_id)}">${esc(task.task_id)}</span>
      ${taskBand(task)}
      <span class="task-tries">${task.passes}/${task.trials}</span>
      <span class="task-score">${fmtScore(task.mean_score)}</span>
    </a>
  </li>`;
}

function runView() {
  if (state.error) return errorBanner(state.error);
  const run = state.run;
  if (!run) return skeletonView();
  const view = parseHash();
  const summary = run.summary || {};
  const passCi = summary.pass_rate_ci || [0, 0];
  const scoreCi = summary.mean_score_ci || [0, 0];
  return `
  <div class="detail-head">
    <div class="detail-title">
      <h1>${esc(run.suite_name)}</h1>
      <span class="tag">${esc(run.agent)}</span>
      ${run.metadata && run.metadata.model ? `<span class="tag">${esc(run.metadata.model)}</span>` : ""}
    </div>
    <div class="meta-line">
      <span>${esc(run.run_id)}</span>
      <span>${esc(fmtDate(run.started_at))}</span>
      <span>${Number(run.duration_s || 0).toFixed(1)}s</span>
      <span>${run.trials} trials</span>
    </div>
  </div>
  <div class="metric-grid">
    ${metric("Pass rate", fmtPct(summary.pass_rate), `95% CI ${fmtPct(passCi[0])} - ${fmtPct(passCi[1])}`)}
    ${metric("pass@k", fmtPct(summary.pass_at_k), "at least one trial")}
    ${metric("pass^k", fmtPct(summary.pass_hat_k), "all trials")}
    ${metric("Mean score", fmtScore(summary.mean_score), `95% CI ${fmtScore(scoreCi[0])} - ${fmtScore(scoreCi[1])}`)}
    ${metric("Errors", fmtPct(summary.error_rate))}
    ${metric("Latency p95", `${Number(summary.latency_p95_s || 0).toFixed(2)}s`, `p50 ${Number(summary.latency_p50_s || 0).toFixed(2)}s`)}
    ${metric("Tokens", compact(summary.total_tokens), `${summary.total_tool_calls || 0} tool calls`)}
  </div>
  ${signalPanel()}
  ${slicePanel()}
  <div class="run-body">
    <section class="pane task-pane">
      <div class="pane-head"><span>Tasks</span><span>${state.tasks.length}</span></div>
      <ul class="task-list">${state.tasks.map(taskRow).join("")}</ul>
    </section>
    <aside class="trace-pane${view.name === "task" ? " active" : ""}">${traceView()}</aside>
  </div>`;
}

// -- trace inspector --------------------------------------------------- #

function traceView() {
  const view = parseHash();
  if (view.name !== "task") {
    return `<div class="trace trace-idle"><div class="trace-idle-inner">
      <span class="idle-mark">⌁</span>
      <p>Select a task to inspect its trajectory, tool calls and grades.</p>
    </div></div>`;
  }
  const task = state.task;
  if (!task || task.task_id !== view.taskId) {
    return `<div class="trace"><div class="trace-scroll">${skeletonLines(4)}</div></div>`;
  }
  const aggregate = task.aggregate;
  return `<div class="trace">
    <div class="trace-head">
      <span class="task-name">${esc(task.task_id)}</span>
      <a class="close" href="#/runs/${encodeURIComponent(state.run.run_id)}" aria-label="Close trace">✕</a>
    </div>
    <div class="agg-row">
      <span><b>${aggregate.passes}/${aggregate.trials}</b> passed</span>
      <span>score <b>${fmtScore(aggregate.mean_score)}</b></span>
      <span>spread <b>±${Number(aggregate.std_score || 0).toFixed(2)}</b></span>
    </div>
    <div class="trace-scroll">${task.attempts.map(attemptView).join("")}</div>
  </div>`;
}

function gradeView(grade) {
  return `<div class="grade ${grade.passed ? "pass-g" : "fail-g"}">
    <span class="g-name">${esc(grade.grader)}</span>
    <span class="g-score ${grade.passed ? "ok-text" : "bad-text"}">${Number(grade.score).toFixed(2)}</span>
    ${grade.rationale ? `<p class="g-why">${esc(grade.rationale)}</p>` : ""}
  </div>`;
}

function stepView(step, index) {
  const calls = (step.tool_calls || [])
    .map(
      (call) => `<div class="tool-block">
        <div class="tool-name"><span>${esc(call.name)}</span><span class="tool-id">${esc(call.id || "")}</span></div>
        <pre>${esc(JSON.stringify(call.arguments || {}, null, 2))}</pre>
      </div>`,
    )
    .join("");
  return `<li class="step ${esc(step.role)}">
    <div class="step-head"><span>${esc(step.role)}</span><span>${String(index + 1).padStart(2, "0")}</span></div>
    ${step.content ? `<pre class="step-content">${esc(step.content)}</pre>` : ""}
    ${calls}
  </li>`;
}

function attemptView(attempt, index) {
  const trajectory = attempt.trajectory || {};
  const steps = trajectory.steps || [];
  return `<details class="attempt"${index === 0 ? " open" : ""}>
    <summary>
      <span class="dot-status ${attempt.passed ? "pass" : "fail"}"></span>
      <span>trial ${Number(attempt.trial) + 1}</span>
      <span class="attempt-score">${attempt.passed ? "passed" : "failed"} · ${fmtScore(attempt.score)}</span>
      ${attempt.error ? `<span class="bad-text">error</span>` : ""}
    </summary>
    <div class="attempt-body">
      ${attempt.error ? `<div class="error-box">${esc(attempt.error)}</div>` : ""}
      ${(attempt.grades || []).map(gradeView).join("")}
      ${
        steps.length
          ? `<ol class="timeline">${steps.map(stepView).join("")}</ol>`
          : `<p class="muted-note">No steps recorded.</p>`
      }
      ${
        trajectory.final_answer
          ? `<div class="final-answer"><div class="label">Final answer</div><pre>${esc(trajectory.final_answer)}</pre></div>`
          : ""
      }
    </div>
  </details>`;
}

// -- compare ----------------------------------------------------------- #

function selectField(id, label, runs, selected) {
  return `<div class="select-field">
    <label for="${id}">${esc(label)}</label>
    <select id="${id}" data-compare-control>
      ${runs
        .map(
          (run) =>
            `<option value="${esc(run.run_id)}"${run.run_id === selected ? " selected" : ""}>${esc(run.suite_name)} · ${esc(run.run_id)}</option>`,
        )
        .join("")}
    </select>
  </div>`;
}

function deltaRow(task) {
  const passDeltaClass =
    (task.pass_delta ?? 0) < 0 ? "bad-text" : (task.pass_delta ?? 0) > 0 ? "ok-text" : "";
  const scoreDeltaClass =
    (task.score_delta ?? 0) < 0 ? "bad-text" : (task.score_delta ?? 0) > 0 ? "ok-text" : "";
  return `<div class="delta-row">
    <span class="delta-task">${esc(task.task_id)}</span>
    <span class="num col-base">${fmtPct(task.baseline_pass_rate)}</span>
    <span class="num col-cand">${fmtPct(task.candidate_pass_rate)}</span>
    <span class="num ${passDeltaClass} col-pd">${signedPct(task.pass_delta)}</span>
    <span class="num ${scoreDeltaClass} col-sd">${signed(task.score_delta)}</span>
    <span class="status ${esc(task.status)}">${esc(task.status)}</span>
  </div>`;
}

function significanceStrip(summary) {
  const equivalence = summary.equivalence;
  const p = summary.p_value;
  const flip = summary.sign_flip_p;
  const verdict = summary.significant
    ? { text: "detectable change", tone: "ok-text" }
    : { text: "no detectable change", tone: "warn-text" };
  const equivalenceText = equivalence
    ? equivalence.equivalent
      ? `equivalent within ±${equivalence.margin.toFixed(2)}`
      : `not equivalent within ±${equivalence.margin.toFixed(2)}`
    : "needs 2+ paired tasks";
  const equivalenceTone = equivalence && equivalence.equivalent ? "ok-text" : "warn-text";
  return `<div class="decision">
    <div class="decision-item">
      <span class="econ-label">Bootstrap p</span>
      <span class="decision-value ${summary.significant ? "ok-text" : ""}">${p === null || p === undefined ? "n/a" : Number(p).toFixed(3)}</span>
      <span class="decision-sub">${verdict.text}</span>
    </div>
    <div class="decision-item">
      <span class="econ-label">Sign-flip p</span>
      <span class="decision-value">${flip === null || flip === undefined ? "n/a" : Number(flip).toFixed(3)}</span>
      <span class="decision-sub">distribution-free</span>
    </div>
    <div class="decision-item">
      <span class="econ-label">MDE</span>
      <span class="decision-value">±${Number(summary.mde || 0).toFixed(3)}</span>
      <span class="decision-sub">smallest detectable</span>
    </div>
    <div class="decision-item wide">
      <span class="econ-label">Equivalence</span>
      <span class="decision-value ${equivalenceTone}">${equivalenceText}</span>
      <span class="decision-sub">${summary.paired_tasks} paired tasks · TOST, α=0.05</span>
    </div>
  </div>`;
}

function compareView() {
  if (state.error) return errorBanner(state.error);
  if (!state.runs) return skeletonView();
  if (state.runs.length === 0) {
    return emptyView("Nothing to compare yet", "Run an eval twice, then diff the two artifacts here.");
  }
  const { baseline, candidate, threshold } = state.compareParams;
  const comparison = state.compare;
  const summary = comparison ? comparison.summary : null;
  return `
  <div class="page-head">
    <div>
      <h1>Compare</h1>
      <p class="sub">Diff two runs task by task. Regressions are the ones that matter.</p>
    </div>
  </div>
  <div class="compare-controls">
    ${selectField("compare-baseline", "Baseline", state.runs, baseline)}
    <span class="compare-arrow" aria-hidden="true">${ICONS.arrow}</span>
    ${selectField("compare-candidate", "Candidate", state.runs, candidate)}
    <div class="select-field threshold-field">
      <label for="compare-threshold">Threshold</label>
      <input id="compare-threshold" data-compare-control type="number" min="0" max="1" step="0.01" value="${esc(threshold)}" />
    </div>
  </div>
  ${
    summary
      ? `<div class="metric-grid">
          ${metric("Pass rate", signedPct(summary.pass_rate_delta), `${fmtPct(summary.baseline_pass_rate)} → ${fmtPct(summary.candidate_pass_rate)}`)}
          ${metric("Mean score", signed(summary.mean_score_delta), `${fmtScore(summary.baseline_mean_score)} → ${fmtScore(summary.candidate_mean_score)}`)}
          ${metric("Errors", signedPct(summary.candidate_error_rate - summary.baseline_error_rate), `${fmtPct(summary.baseline_error_rate)} → ${fmtPct(summary.candidate_error_rate)}`)}
          ${metric("Latency p95", `${signed(summary.candidate_latency_p95_s - summary.baseline_latency_p95_s, 2)}s`, `${Number(summary.baseline_latency_p95_s).toFixed(2)}s → ${Number(summary.candidate_latency_p95_s).toFixed(2)}s`)}
          ${metric("Tokens", signed(summary.candidate_total_tokens - summary.baseline_total_tokens, 0), `${compact(summary.baseline_total_tokens)} → ${compact(summary.candidate_total_tokens)}`)}
        </div>
        ${significanceStrip(summary)}
        <div class="compare-counts">
          <span class="count-pill regressed">${summary.regressions} regressed</span>
          <span class="count-pill improved">${summary.improvements} improved</span>
          <span class="count-pill unchanged">${summary.unchanged} unchanged</span>
          <span class="count-pill added">${summary.added} added</span>
          <span class="count-pill removed">${summary.removed} removed</span>
        </div>
        <div class="delta-table">
          <div class="delta-row head" aria-hidden="true">
            <span>Task</span><span class="num col-base">Base</span><span class="num col-cand">Cand</span>
            <span class="num col-pd">Δ pass</span><span class="num col-sd">Δ score</span><span>Status</span>
          </div>
          ${comparison.tasks.map(deltaRow).join("") || `<div class="no-match">No tasks in either run.</div>`}
        </div>`
      : skeletonLines(5)
  }`;
}

// -- shared states ----------------------------------------------------- #

function errorBanner(message) {
  return `<div class="banner bad"><span>${esc(message)}</span><button class="btn btn-small" type="button" data-action="retry">Retry</button></div>`;
}

function emptyView(
  title = "No runs yet",
  body = "Run an eval and its artifact shows up here automatically.",
) {
  return `<div class="empty">
    <div class="empty-mark" aria-hidden="true">⌁</div>
    <h2>${esc(title)}</h2>
    <p>${esc(body)}</p>
    <pre class="cmd"><b>tracegrade init</b>
<b>tracegrade run</b> tasks.jsonl --agent agent:my_agent</pre>
  </div>`;
}

function skeletonLines(count = 4) {
  return Array.from({ length: count }, () => `<div class="skeleton-row"></div>`).join("");
}

function skeletonView() {
  return `<div class="page-head"><div><h1>Loading</h1><p class="sub">reading run artifacts…</p></div></div>${skeletonLines(6)}`;
}

// ---------------------------------------------------------------- render

function render() {
  const app = document.getElementById("app");
  if (state.authRequired) {
    app.innerHTML = loginView();
    return;
  }
  app.innerHTML = shellView() + paletteView();
  if (state.palette.open) {
    const input = document.getElementById("palette-input");
    if (input && document.activeElement !== input) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
  }
}

function toast(message, bad = false) {
  document.querySelectorAll(".toast").forEach((node) => node.remove());
  const node = document.createElement("div");
  node.className = `toast${bad ? " bad" : ""}`;
  node.textContent = message;
  document.body.appendChild(node);
  window.setTimeout(() => node.remove(), 2200);
}

// ---------------------------------------------------------------- events

document.addEventListener("click", async (event) => {
  const sortTrigger = event.target.closest("[data-sort]");
  if (sortTrigger) {
    const key = sortTrigger.dataset.sort;
    if (state.sort.key === key) {
      state.sort.dir = state.sort.dir === "asc" ? "desc" : "asc";
    } else {
      state.sort = { key, dir: key === "run" || key === "suite" || key === "agent" ? "asc" : "desc" };
    }
    render();
    return;
  }

  const chipTrigger = event.target.closest("[data-suite]");
  if (chipTrigger) {
    state.suite = chipTrigger.dataset.suite;
    render();
    return;
  }

  const paletteItem = event.target.closest("[data-palette]");
  if (paletteItem) {
    const command = paletteMatches()[Number(paletteItem.dataset.palette)];
    if (command) {
      state.palette = { open: false, query: "", index: 0 };
      await command.run();
      render();
    }
    return;
  }

  const trigger = event.target.closest("[data-action]");
  if (!trigger) return;
  const action = trigger.dataset.action;
  if (action === "palette-close" && event.target === trigger) {
    state.palette = { open: false, query: "", index: 0 };
    render();
    return;
  }
  if (action === "refresh") {
    await refreshAll();
  }
  if (action === "retry") {
    await route();
  }
  if (action === "logout") {
    await signOut();
  }
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement) || form.dataset.form !== "login") return;
  event.preventDefault();
  const password = new FormData(form).get("password") || "";
  state.loginError = "";
  try {
    await api("/api/login", { method: "POST", body: { password } });
    state.authRequired = false;
    state.runs = null;
    await route();
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) {
      state.loginError = error.message || "Could not sign in";
    } else {
      state.loginError = "Wrong password. Try again.";
    }
    render();
  }
});

document.addEventListener("input", (event) => {
  if (event.target.id === "palette-input") {
    state.palette.query = event.target.value;
    state.palette.index = 0;
    const list = document.querySelector(".palette-list");
    if (list) list.outerHTML = paletteListHtml();
    return;
  }
  if (event.target.id !== "run-search") return;
  state.filter = event.target.value;
  const table = document.querySelector(".run-table");
  if (table) table.outerHTML = runsTableHtml(filteredRuns());
});

document.addEventListener("change", (event) => {
  if (event.target.matches("[data-slice-key]")) {
    const view = parseHash();
    const key = event.target.value;
    if (view.runId) {
      state.slices = null;
      loadSlices(view.runId, key).then(() => render());
    }
    return;
  }
  if (!event.target.matches("[data-compare-control]")) return;
  const baseline = document.getElementById("compare-baseline").value;
  const candidate = document.getElementById("compare-candidate").value;
  const threshold = document.getElementById("compare-threshold").value || "0";
  const query = new URLSearchParams({ baseline, candidate, threshold });
  const next = `#/compare?${query.toString()}`;
  if (window.location.hash === next) {
    route();
  } else {
    window.location.hash = next;
  }
});

document.addEventListener("keydown", (event) => {
  const paletteOpen = state.palette.open;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
    event.preventDefault();
    state.palette = { open: !paletteOpen, query: "", index: 0 };
    render();
    return;
  }
  if (paletteOpen) {
    const items = paletteMatches();
    if (event.key === "Escape") {
      event.preventDefault();
      state.palette = { open: false, query: "", index: 0 };
      render();
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!items.length) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      state.palette.index = (state.palette.index + step + items.length) % items.length;
      const list = document.querySelector(".palette-list");
      if (list) list.outerHTML = paletteListHtml();
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      const command = items[state.palette.index];
      if (command) {
        state.palette = { open: false, query: "", index: 0 };
        Promise.resolve(command.run()).then(() => render());
      }
      return;
    }
  }
  if (event.key === "Escape") {
    const view = parseHash();
    if (view.name === "task") {
      window.location.hash = `#/runs/${encodeURIComponent(view.runId)}`;
    }
  }
  if (event.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) {
    const search = document.getElementById("run-search");
    if (search) {
      event.preventDefault();
      search.focus();
    }
  }
});

window.addEventListener("hashchange", () => {
  route();
});

// ---------------------------------------------------------------- boot

render();
refreshRuns()
  .then(() => route())
  .catch(() => render());
