/* Tracegrade local viewer
 * Vanilla ES modules, hash routing, no build step.
 *
 * The interface is a measuring instrument: graphite ground, hairline rules,
 * one signal accent for interaction, semantic colour only for status.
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
  compareSelection: [],
  runFacts: {},
  taskDetails: {},
  matrixRunId: null,
  slices: null,
  sliceKey: null,
  filter: "",
  suite: "all",
  leaderboardSuite: "all",
  sort: { key: "when", dir: "desc" },
  palette: { open: false, query: "", index: 0 },
  error: null,
  lastHash: "",
  lastView: null,
};

const SESSION_FLAG = "tracegrade.viewer.session";

function hasSessionFlag() {
  try {
    return window.localStorage.getItem(SESSION_FLAG) === "1";
  } catch {
    return false;
  }
}

function rememberSession() {
  try {
    window.localStorage.setItem(SESSION_FLAG, "1");
  } catch {
    /* storage can be unavailable; the HttpOnly session cookie still works */
  }
}

function forgetSession() {
  try {
    window.localStorage.removeItem(SESSION_FLAG);
  } catch {
    /* no-op */
  }
}

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// ---------------------------------------------------------------- utilities

async function mapLimit(items, limit, worker) {
  const results = new Array(items.length);
  let cursor = 0;
  async function run() {
    while (cursor < items.length) {
      const index = cursor;
      cursor += 1;
      results[index] = await worker(items[index], index);
    }
  }
  const lanes = Math.min(Math.max(1, limit), items.length || 1);
  await Promise.all(Array.from({ length: lanes }, () => run()));
  return results;
}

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
    forgetSession();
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

function fmtP(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "n/a";
  const number = Number(value);
  if (number < 0.001) return "≤0.001";
  return number.toFixed(3);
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
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return "just now";
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  if (seconds < 86400 * 7) return `${Math.floor(seconds / 86400)}d ago`;
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function fmtSeconds(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "n/a";
  if (number > 0 && number < 0.01) return "<0.01s";
  return `${number.toFixed(2)}s`;
}

function toneFor(rate) {
  if (rate >= 0.999) return "pass";
  if (rate <= 0) return "fail";
  return "partial";
}

function logTone(rate) {
  if (rate < 0.000001) return "fail";
  if (rate < 0.5) return "partial";
  return "pass";
}

function shortAgent(agent) {
  return String(agent || "unknown agent").replace(/^agents?:/, "");
}

function shortRunId(runId) {
  const id = String(runId || "");
  const match = /^\d{8}-(\d{6})-(.+)$/.exec(id);
  return match ? `${match[1]}-${match[2]}` : id;
}

function metadataModel(run) {
  return run && run.metadata && run.metadata.model ? String(run.metadata.model) : "";
}

function passedTrials(run, facts) {
  if (facts && facts.cost && Number.isFinite(Number(facts.cost.passed_trials))) {
    return Number(facts.cost.passed_trials);
  }
  return Math.round((Number(run.pass_rate) || 0) * (Number(run.trials) || 0));
}

function tokensPerPass(run, facts) {
  const passed = passedTrials(run, facts);
  if (!passed) return null;
  return Number(run.total_tokens || 0) / passed;
}

function costPerPass(facts) {
  const value = facts && facts.cost ? facts.cost.cost_per_passed_trial_usd : null;
  return value === null || value === undefined ? null : Number(value);
}

function fmtCost(value) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) return "n/a";
  const number = Number(value);
  if (number === 0) return "$0.00";
  if (number < 0.0001) return `$${number.toExponential(1)}`;
  return `$${number.toFixed(4)}`;
}

// Wilson score interval for a binomial proportion. Used only as a fallback.
function wilsonInterval(rate, trials, z = 1.96) {
  const n = Number(trials) || 0;
  if (!n) return null;
  const p = Math.max(0, Math.min(1, Number(rate) || 0));
  const denominator = 1 + (z * z) / n;
  const centre = (p + (z * z) / (2 * n)) / denominator;
  const margin = (z / denominator) * Math.sqrt((p * (1 - p)) / n + (z * z) / (4 * n * n));
  return [Math.max(0, centre - margin), Math.min(1, centre + margin)];
}

// Newcombe's hybrid score interval for the difference of two proportions.
// This is a derived interval over the artifact's trial counts, not a bootstrap.
function newcombeDifference(baselineRate, baselineTrials, candidateRate, candidateTrials, z = 1.96) {
  const n1 = Number(baselineTrials) || 0;
  const n2 = Number(candidateTrials) || 0;
  const p1 = Math.max(0, Math.min(1, Number(baselineRate) || 0));
  const p2 = Math.max(0, Math.min(1, Number(candidateRate) || 0));
  if (!n1 || !n2) return null;
  const ci1 = wilsonInterval(p1, n1, z);
  const ci2 = wilsonInterval(p2, n2, z);
  if (!ci1 || !ci2) return null;
  const delta = p2 - p1;
  const lower = delta - Math.sqrt((p1 - ci1[0]) ** 2 + (ci2[1] - p2) ** 2);
  const upper = delta + Math.sqrt((ci1[1] - p1) ** 2 + (p2 - ci2[0]) ** 2);
  return [Math.max(-1, lower), Math.min(1, upper)];
}

// ---------------------------------------------------------------- icons
// One authored set: 16px canvas, 1.5px stroke, square caps. No icon font.

const ICONS = {
  logo: `<svg class="brand-mark" viewBox="0 0 24 24" width="26" height="26" fill="none" aria-hidden="true" focusable="false">
    <path d="M8 4H5v16h3M16 4h3v16h-3" stroke="currentColor" stroke-width="1.4" stroke-linecap="square"/>
    <path d="M9 12h6" stroke="currentColor" stroke-width="1.4" stroke-linecap="square"/>
    <rect x="11.2" y="11.2" width="1.6" height="1.6" fill="currentColor"/>
  </svg>`,
  refresh: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M13.2 6.6A5.5 5.5 0 1 0 13 9.7"/><path d="M13.2 2.8v3.8H9.4"/></svg>`,
  search: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><circle cx="7" cy="7" r="4.4"/><path d="m10.4 10.4 3 3"/></svg>`,
  close: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="m3.5 3.5 9 9m0-9-9 9"/></svg>`,
  external: `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M6.2 3.2h6.6v6.6M12.4 3.6 4.2 11.8"/></svg>`,
  chevron: `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="m4 6 4 4 4-4"/></svg>`,
  arrow: `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M2.8 8h10.4M9.4 4.2 13.2 8l-3.8 3.8"/></svg>`,
  check: `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="m3.2 8.2 3.1 3.1 6.4-6.4"/></svg>`,
  x: `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="m4 4 8 8m0-8-8 8"/></svg>`,
  sort: `<svg viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M4 6h8M6 9.2h4M7.4 12.4h1.2"/></svg>`,
  terminal: `<svg viewBox="0 0 32 32" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="square" aria-hidden="true" focusable="false"><rect x="4" y="6" width="24" height="20" rx="2"/><path d="m10 13 3.2 3.2L10 19.4M16.6 20h5.4"/></svg>`,
  trace: `<svg viewBox="0 0 32 32" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M5 16h6l2.4-6 3.6 12 3.2-8H27"/><path d="M5 7h22M5 25h22"/></svg>`,
  logout: `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M6.5 2.8H3.2v10.4h3.3M9.5 5.2 12.3 8l-2.8 2.8M12 8H6.4"/></svg>`,
  checkCircle: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><circle cx="8" cy="8" r="5.8"/><path d="m5.2 8.2 1.9 1.9 3.7-4"/></svg>`,
  alert: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M8 2.6 14 13H2L8 2.6Z"/><path d="M8 6.3v3.1M8 11.2v.4"/></svg>`,
  minus: `<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M3.5 8h9"/></svg>`,
  tool: `<svg viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="square" aria-hidden="true" focusable="false"><path d="M9.8 3.2a3 3 0 0 0-3.6 3.9L2.8 10.5l2.7 2.7 3.3-3.4a3 3 0 0 0 3.9-3.6L10.3 8 8 5.6l1.8-2.4Z"/></svg>`,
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
  state.runFacts = {};
  state.authRequired = false;
  const entries = await mapLimit(data.runs || [], 2, async (run) => {
    try {
      const facts = await api(`/api/runs/${encodeURIComponent(run.run_id)}/insights`);
      return [run.run_id, facts];
    } catch {
      return [run.run_id, null];
    }
  });
  state.runFacts = Object.fromEntries(entries);
}

async function loadRunFacts(runId) {
  try {
    state.insights = await api(`/api/runs/${encodeURIComponent(runId)}/insights`);
    state.runFacts[runId] = state.insights;
  } catch {
    state.insights = null;
  }
}

async function loadTaskDetails(runId, tasks) {
  if (state.matrixRunId === runId && Object.keys(state.taskDetails).length >= tasks.length) return;
  state.matrixRunId = runId;
  state.taskDetails = {};
  const entries = await mapLimit(tasks, 3, async (task) => {
    try {
      const detail = await api(
        `/api/runs/${encodeURIComponent(runId)}/tasks/${encodeURIComponent(task.task_id)}`,
      );
      return [task.task_id, detail];
    } catch {
      return [task.task_id, null];
    }
  });
  if (!state.run || state.run.run_id !== runId) return;
  state.taskDetails = Object.fromEntries(entries);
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
  if (
    Object.prototype.hasOwnProperty.call(state.taskDetails, taskId) &&
    state.taskDetails[taskId]
  ) {
    state.task = state.taskDetails[taskId];
    return;
  }
  state.task = null;
  const data = await api(
    `/api/runs/${encodeURIComponent(state.run.run_id)}/tasks/${encodeURIComponent(taskId)}`,
  );
  state.task = data;
  state.taskDetails[taskId] = data;
}

async function loadInsights(runId) {
  if (state.insights && state.insights.run_id === runId) return;
  if (Object.prototype.hasOwnProperty.call(state.runFacts, runId)) {
    state.insights = state.runFacts[runId];
    return;
  }
  state.insights = null;
  await loadRunFacts(runId);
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

function compareTaskSet(runId) {
  const facts = state.runFacts[runId];
  return new Set((facts && facts.tasks ? facts.tasks : []).map((task) => task.task_id));
}

function sharedTaskCount(left, right) {
  const a = compareTaskSet(left.run_id);
  const b = compareTaskSet(right.run_id);
  let count = 0;
  for (const taskId of a) if (b.has(taskId)) count += 1;
  return count;
}

function startedAt(run) {
  const value = Date.parse(run.started_at || "");
  return Number.isFinite(value) ? value : 0;
}

// Largest shared task set wins; same suite breaks ties, then recency.
function bestComparePair() {
  const runs = state.runs || [];
  let best = null;
  for (let i = 0; i < runs.length; i += 1) {
    for (let j = i + 1; j < runs.length; j += 1) {
      const shared = sharedTaskCount(runs[i], runs[j]);
      if (!shared) continue;
      const sameSuite = runs[i].suite_name === runs[j].suite_name ? 1 : 0;
      const newest = Math.max(startedAt(runs[i]), startedAt(runs[j]));
      const score = [shared, sameSuite, newest];
      if (!best || score[0] > best.score[0] || (score[0] === best.score[0] && score[1] > best.score[1]) || (score[0] === best.score[0] && score[1] === best.score[1] && score[2] > best.score[2])) {
        best = { score, left: runs[i], right: runs[j] };
      }
    }
  }
  if (!best) return null;
  const leftNewer = startedAt(best.left) >= startedAt(best.right);
  return {
    baseline: leftNewer ? best.right.run_id : best.left.run_id,
    candidate: leftNewer ? best.left.run_id : best.right.run_id,
  };
}

function bestPartner(runId) {
  const run = (state.runs || []).find((item) => item.run_id === runId);
  if (!run) return null;
  let best = null;
  for (const other of state.runs || []) {
    if (other.run_id === runId) continue;
    const shared = sharedTaskCount(run, other);
    if (!shared) continue;
    const sameSuite = run.suite_name === other.suite_name ? 1 : 0;
    const score = [shared, sameSuite, startedAt(other)];
    if (!best || score[0] > best.score[0] || (score[0] === best.score[0] && score[1] > best.score[1]) || (score[0] === best.score[0] && score[1] === best.score[1] && score[2] > best.score[2])) {
      best = { score, runId: other.run_id };
    }
  }
  return best ? best.runId : null;
}

async function loadCompare(params) {
  if (!state.runs || state.runs.length === 0) {
    state.compare = null;
    return;
  }
  const ids = state.runs.map((run) => run.run_id);
  const pick = (value, fallback) => (value && ids.includes(value) ? value : fallback);
  const requestedCandidate = pick(params.get("candidate"), "");
  const requestedBaseline = pick(params.get("baseline"), "");
  let baseline;
  let candidate;
  if (!requestedBaseline && !requestedCandidate) {
    const best = bestComparePair();
    if (best) {
      baseline = best.baseline;
      candidate = best.candidate;
    } else {
      baseline = ids[1] || ids[0];
      candidate = ids[0];
    }
  } else if (requestedCandidate && !requestedBaseline) {
    candidate = requestedCandidate;
    baseline =
      bestPartner(candidate) ||
      (state.runs.find((run) => run.run_id !== candidate && run.suite_name === state.runs.find((item) => item.run_id === candidate)?.suite_name)?.run_id) ||
      ids.find((id) => id !== candidate) ||
      candidate;
  } else if (requestedBaseline && !requestedCandidate) {
    baseline = requestedBaseline;
    candidate =
      bestPartner(baseline) ||
      (state.runs.find((run) => run.run_id !== baseline && run.suite_name === state.runs.find((item) => item.run_id === baseline)?.suite_name)?.run_id) ||
      ids.find((id) => id !== baseline) ||
      baseline;
  } else {
    baseline = requestedBaseline;
    candidate = requestedCandidate;
  }
  const threshold = params.get("threshold") || "0";
  state.compareParams = { baseline, candidate, threshold };
  const query = new URLSearchParams({ baseline, candidate, threshold });
  state.compare = null;
  state.compare = await api(`/api/compare?${query.toString()}`);
}

async function route() {
  const view = parseHash();
  state.error = null;
  try {
    if (!state.runs) await refreshRuns();
    if (view.name === "run" || view.name === "task") await loadRun(view.runId);
    if (view.name === "run" || view.name === "task") await loadTaskDetails(view.runId, state.tasks);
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
  const hash = window.location.hash || "#/runs";
  const returningFromTask =
    state.lastView &&
    state.lastView.name === "task" &&
    view.name === "run" &&
    state.lastView.runId === view.runId;
  render();
  if (state.lastHash && state.lastHash !== hash && view.name !== "task" && !returningFromTask) {
    window.scrollTo({ top: 0, left: 0, behavior: "auto" });
  }
  state.lastHash = hash;
  state.lastView = view;
}

// ---------------------------------------------------------------- common views

function pageHead(title, description, actions = "", titleExtra = "") {
  return `<header class="page-head">
    <div class="page-heading">
      <div class="title-row"><h1>${title}</h1>${titleExtra}</div>
      ${description ? `<p class="lede">${description}</p>` : ""}
    </div>
    ${actions ? `<div class="page-actions">${actions}</div>` : ""}
  </header>`;
}

function sortHeader(key, label, className = "") {
  const active = state.sort.key === key;
  const direction = active ? (state.sort.dir === "asc" ? "ascending" : "descending") : "";
  const aria = active
    ? `Sort by ${label}, currently ${direction}. Activate to reverse.`
    : `Sort by ${label}.`;
  return `<button class="sort-head ${className}${active ? " active" : ""}" type="button" data-sort="${key}" aria-label="${esc(aria)}">
    <span>${esc(label)}</span>${active ? `<span class="sort-caret ${state.sort.dir}" aria-hidden="true"></span>` : ""}
  </button>`;
}

function suiteChips(runs) {
  const all = suites();
  if (all.length < 2) return "";
  const count = (name) => runs.filter((run) => run.suite_name === name).length;
  const chip = (value, label, n) =>
    `<button class="chip${state.suite === value ? " active" : ""}" type="button" data-suite="${esc(value)}" aria-pressed="${state.suite === value}">${esc(label)}<span class="chip-count">${n}</span></button>`;
  return `<div class="chips" role="group" aria-label="Filter by suite">
    ${chip("all", "All suites", runs.length)}
    ${all.map((name) => chip(name, name, count(name))).join("")}
  </div>`;
}

function mobileSortBar() {
  const entries = [
    ["when", "When"],
    ["run", "Run"],
    ["suite", "Suite"],
    ["agent", "Agent"],
    ["model", "Model"],
    ["pass", "Pass rate"],
    ["cost", "Cost / pass"],
    ["trials", "Trials"],
  ];
  return `<div class="mobile-sort">
    <label for="mobile-sort">Sort</label>
    <select id="mobile-sort" data-mobile-sort>
      ${entries.map(([key, label]) => `<option value="${key}"${state.sort.key === key ? " selected" : ""}>${esc(label)}</option>`).join("")}
    </select>
    <button class="icon-btn sort-dir" type="button" data-action="toggle-sort-dir" aria-label="Sort ${state.sort.dir === "asc" ? "ascending" : "descending"}; activate to reverse">
      ${ICONS.sort}<span class="dir-glyph ${state.sort.dir}" aria-hidden="true"></span>
    </button>
  </div>`;
}

// ---------------------------------------------------------------- runs list

const SORT_KEYS = {
  run: (run) => run.run_id,
  suite: (run) => run.suite_name,
  agent: (run) => run.agent,
  model: (run) => metadataModel(run),
  pass: (run) => run.pass_rate,
  cost: (run) => costPerPass(state.runFacts[run.run_id] || null),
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
      [run.run_id, run.suite_name, run.agent, metadataModel(run), ...Object.values(run.metadata || {})]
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
    const leftMissing = left === null || left === undefined || (typeof left === "number" && !Number.isFinite(left));
    const rightMissing = right === null || right === undefined || (typeof right === "number" && !Number.isFinite(right));
    if (leftMissing && rightMissing) return 0;
    if (leftMissing) return 1;
    if (rightMissing) return -1;
    if (typeof left === "number" && typeof right === "number") return (left - right) * direction;
    return String(left).localeCompare(String(right)) * direction;
  });
}

function clusterBlock(runId) {
  const facts = state.runFacts[runId];
  const cluster = facts && facts.cluster ? facts.cluster : null;
  if (!cluster || !cluster.available || Number(cluster.tasks) < 2) return null;
  return cluster;
}

function clusterInterval(runId, key) {
  const cluster = clusterBlock(runId);
  const ci = cluster ? cluster[key] : null;
  return Array.isArray(ci) && ci.length === 2 && ci[0] !== ci[1] ? ci : null;
}

function intervalLabel(source) {
  if (source === "cluster") return "task-cluster 95% CI";
  if (source === "bootstrap") return "trial-bootstrap 95% CI";
  return "binomial 95% CI (fallback)";
}

function passInterval(run) {
  const facts = state.runFacts[run.run_id] || null;
  const cluster = clusterInterval(run.run_id, "pass_rate_ci");
  if (cluster) return { ci: cluster, source: "cluster" };
  const artifact = facts && facts.summary ? facts.summary.pass_rate_ci : null;
  if (artifact && artifact.length === 2 && artifact[0] !== artifact[1]) {
    return { ci: artifact, source: "bootstrap" };
  }
  const fallback = wilsonInterval(run.pass_rate, run.trials);
  return fallback ? { ci: fallback, source: "binomial" } : null;
}

function runCost(run) {
  const facts = state.runFacts[run.run_id] || null;
  const cost = costPerPass(facts);
  if (cost !== null) {
    return { main: fmtCost(cost), sub: "per pass", sort: cost, kind: "cost" };
  }
  const tokens = tokensPerPass(run, facts);
  if (tokens !== null) {
    return { main: compact(tokens), sub: "tokens / pass", sort: null, kind: "tokens" };
  }
  return { main: "—", sub: "no passed trials", sort: null, kind: "none" };
}

function compareBar() {
  const selected = state.compareSelection.filter((id) =>
    (state.runs || []).some((run) => run.run_id === id),
  );
  if (!selected.length) return "";
  const runs = selected
    .map((id) => (state.runs || []).find((run) => run.run_id === id))
    .filter(Boolean);
  const ready = runs.length === 2;
  const copy = ready
    ? `<b>${esc(shortRunId(runs[0].run_id))}</b><span class="sep">→</span><b>${esc(shortRunId(runs[1].run_id))}</b>`
    : `<b>1 selected</b><span>Pick one more run to compare.</span>`;
  const href = ready
    ? `#/compare?baseline=${encodeURIComponent(runs[0].run_id)}&candidate=${encodeURIComponent(runs[1].run_id)}&threshold=0`
    : "";
  return `<div class="compare-bar" role="region" aria-label="Comparison selection">
    <div class="compare-bar-copy"><span class="compare-bar-label">Compare</span>${copy}</div>
    ${
      ready
        ? `<a class="btn btn-primary btn-small" href="${href}">${ICONS.arrow}<span>Compare selected</span></a>`
        : `<button class="btn btn-secondary btn-small" type="button" disabled>Select another run</button>`
    }
    <button class="text-btn" type="button" data-action="compare-clear">Clear</button>
  </div>`;
}

function runRow(run, index) {
  const model = metadataModel(run);
  const interval = passInterval(run);
  const cost = runCost(run);
  const selected = state.compareSelection.includes(run.run_id);
  const ciLabel = interval
    ? `${intervalLabel(interval.source)} ${fmtPct(interval.ci[0])} to ${fmtPct(interval.ci[1])}`
    : "Confidence interval unavailable";
  return `<div class="run-row${selected ? " is-selected" : ""}">
    <span class="cell compare-cell">
      <label class="compare-check" title="Select for comparison">
        <input type="checkbox" data-compare-select="${esc(run.run_id)}"${selected ? " checked" : ""} aria-label="Select ${esc(run.run_id)} for comparison" />
        <span class="check-ui" aria-hidden="true">${ICONS.check}</span>
      </label>
    </span>
    <span class="cell cell-run">
      <span class="rank">${String(index + 1).padStart(2, "0")}</span>
      <span class="run-main">
        <a class="run-link" href="#/runs/${encodeURIComponent(run.run_id)}" aria-label="Open run ${esc(run.run_id)}">${esc(run.run_id)}</a>
        <span class="run-sub">${run.tasks} task${run.tasks === 1 ? "" : "s"} · ${run.trials} trials</span>
      </span>
    </span>
    <span class="cell cell-suite"><span class="suite-chip">${esc(run.suite_name)}</span></span>
    <span class="cell cell-agent"><span class="agent-name" title="${esc(run.agent)}">${esc(shortAgent(run.agent))}</span></span>
    <span class="cell cell-model"><span class="model-name">${model ? esc(model) : "—"}</span></span>
    <span class="cell cell-pass" title="${esc(ciLabel)}">
      <span class="pass-line">
        <span class="meter-value">${fmtPct(run.pass_rate)}</span>
        <span class="pass-ci-text">${interval ? `${fmtPct(interval.ci[0])}–${fmtPct(interval.ci[1])}` : "CI n/a"}</span>
      </span>
      <span class="pass-ci">${interval ? ciBand(interval.ci[0], interval.ci[1], run.pass_rate, { label: ciLabel }) : ""}</span>
    </span>
    <span class="cell cell-cost">
      <span class="cost-main">${cost.main}</span>
      <span class="cost-sub">${cost.sub}</span>
    </span>
    <span class="cell cell-trials num"><span class="mobile-label">Trials</span>${run.trials}</span>
    <span class="cell cell-when" title="${esc(fmtDate(run.started_at))}">
      <span class="when-main">${esc(fmtDate(run.started_at))}</span>
      <span class="when-sub">${relTime(run.started_at)}</span>
    </span>
  </div>`;
}

function runsTableHtml(runs) {
  const hasRows = runs.length > 0;
  return `<div class="run-table runs-table" aria-label="Runs">
    <div class="run-row head">
      <span class="cell compare-cell" aria-hidden="true"></span>
      <span class="cell">${sortHeader("run", "Run")}</span>
      <span class="cell">${sortHeader("suite", "Suite")}</span>
      <span class="cell">${sortHeader("agent", "Agent")}</span>
      <span class="cell">${sortHeader("model", "Model")}</span>
      <span class="cell">${sortHeader("pass", "Pass rate / 95% CI")}</span>
      <span class="cell head-num">${sortHeader("cost", "Cost / pass")}</span>
      <span class="cell head-num">${sortHeader("trials", "Trials")}</span>
      <span class="cell head-num">${sortHeader("when", "Date")}</span>
    </div>
    ${
      hasRows
        ? runs.map((run, index) => runRow(run, index)).join("")
        : `<div class="no-match">
            <div class="no-match-icon">${ICONS.search}</div>
            <p>No runs match this filter${state.filter ? `: <span class="mono">${esc(state.filter)}</span>` : ""}.</p>
            <button class="btn btn-secondary btn-small" type="button" data-action="clear-filters">Clear filters</button>
          </div>`
    }
  </div>`;
}

function runsView() {
  if (state.error) {
    return `${pageHead("Runs", "Every evaluation artifact in this workspace.")}${errorBanner(state.error)}`;
  }
  if (!state.runs) return runsSkeleton();
  if (state.runs.length === 0) {
    return `${pageHead("Runs", "Every evaluation artifact in this workspace.")}${emptyView()}`;
  }
  if (state.suite !== "all" && !suites().includes(state.suite)) state.suite = "all";
  state.compareSelection = state.compareSelection.filter((id) =>
    state.runs.some((run) => run.run_id === id),
  );
  const suiteCount = new Set(state.runs.map((run) => run.suite_name)).size;
  const latest = state.runs[0] ? state.runs[0].started_at : "";
  const description = `<span>${state.runs.length} run${state.runs.length === 1 ? "" : "s"}</span><span class="sep">·</span><span>${suiteCount} suite${suiteCount === 1 ? "" : "s"}</span>${latest ? `<span class="sep">·</span><span>latest ${relTime(latest)}</span>` : ""}<span class="sep">·</span><span>select two to compare</span>`;
  return `${pageHead(
    "Runs",
    description,
    `<label class="search-field">
      ${ICONS.search}
      <input id="run-search" type="search" placeholder="Filter runs" value="${esc(state.filter)}" aria-label="Filter runs" autocomplete="off" spellcheck="false" />
      <kbd class="slash-key" aria-hidden="true">/</kbd>
    </label>
    <button class="btn btn-secondary" type="button" data-action="refresh">${ICONS.refresh}<span>Refresh</span></button>`,
  )}
  ${suiteChips(state.runs)}
  ${compareBar()}
  ${mobileSortBar()}
  ${runsTableHtml(filteredRuns())}`;
}

// ---------------------------------------------------------------- leaderboard

function leaderboardGroups() {
  const groups = new Map();
  for (const run of state.runs || []) {
    if (!groups.has(run.suite_name)) groups.set(run.suite_name, new Map());
    const agents = groups.get(run.suite_name);
    if (!agents.has(run.agent)) {
      agents.set(run.agent, {
        agent: run.agent,
        runs: 0,
        runIds: [],
        trials: 0,
        passed: 0,
        tasks: 0,
        models: new Set(),
        latest_run_id: run.run_id,
        latest_started_at: run.started_at,
      });
    }
    const entry = agents.get(run.agent);
    const facts = state.runFacts[run.run_id] || null;
    entry.runs += 1;
    entry.runIds.push(run.run_id);
    entry.trials += Number(run.trials) || 0;
    entry.passed += passedTrials(run, facts);
    entry.tasks = Math.max(entry.tasks, Number(run.tasks) || 0);
    const model = metadataModel(run);
    if (model) entry.models.add(model);
    if ((run.started_at || "") >= (entry.latest_started_at || "")) {
      entry.latest_started_at = run.started_at;
      entry.latest_run_id = run.run_id;
    }
  }
  return [...groups.entries()]
    .map(([suite, agents]) => ({
      suite,
      agents: [...agents.values()]
        .map((entry) => {
          const pooled = entry.trials ? entry.passed / entry.trials : 0;
          const ci = wilsonInterval(pooled, entry.trials) || [0, 0];
          return {
            ...entry,
            pooled,
            ci,
            models: [...entry.models].sort(),
          };
        })
        .sort((a, b) => b.pooled - a.pooled || b.trials - a.trials)
        .map((entry, index) => ({ ...entry, rank: index + 1 })),
    }))
    .sort((a, b) => a.suite.localeCompare(b.suite));
}

function leaderboardChips(groups) {
  if (groups.length < 2) return "";
  const agentCount = groups.reduce((total, group) => total + group.agents.length, 0);
  const chip = (value, label, count) =>
    `<button class="chip${state.leaderboardSuite === value ? " active" : ""}" type="button" data-leaderboard-suite="${esc(value)}" aria-pressed="${state.leaderboardSuite === value}">${esc(label)}<span class="chip-count">${count}</span></button>`;
  return `<div class="chips" role="group" aria-label="Filter suites">
    ${chip("all", "All suites", agentCount)}
    ${groups.map((group) => chip(group.suite, group.suite, group.agents.length)).join("")}
  </div>`;
}

function leaderboardRow(entry) {
  const modelText = entry.models.length ? entry.models.join(" · ") : "—";
  return `<a class="run-row leaderboard-row" href="#/runs/${encodeURIComponent(entry.latest_run_id)}">
    <span class="cell cell-run">
      <span class="rank">${String(entry.rank).padStart(2, "0")}</span>
      <span class="run-main">
        <span class="run-id" title="${esc(entry.agent)}">${esc(shortAgent(entry.agent))}</span>
        <span class="run-sub" title="Latest artifact">${esc(shortRunId(entry.latest_run_id))}</span>
      </span>
    </span>
    <span class="cell cell-agent"><span class="mobile-label">Model</span><span class="model-name" title="${esc(modelText)}">${esc(modelText)}</span></span>
    <span class="cell cell-runs num"><span class="mobile-label">Runs</span>${entry.runs}</span>
    <span class="cell leaderboard-pass">
      <span class="pass-line">
        <span class="meter-value">${fmtPct(entry.pooled)}</span>
        <span class="pass-ci-text">${fmtPct(entry.ci[0])}–${fmtPct(entry.ci[1])}</span>
      </span>
      <span class="pass-ci">${ciBand(entry.ci[0], entry.ci[1], entry.pooled, {
        label: `Pooled pass rate ${fmtPct(entry.pooled)}, binomial 95% confidence interval ${fmtPct(entry.ci[0])} to ${fmtPct(entry.ci[1])}`,
      })}</span>
    </span>
    <span class="cell cell-trials num"><span class="mobile-label">Trials (n)</span>${entry.trials}</span>
    <span class="cell cell-when" title="${esc(fmtDate(entry.latest_started_at))}">
      <span class="when-main">${esc(fmtDate(entry.latest_started_at))}</span>
      <span class="when-sub">${relTime(entry.latest_started_at)}</span>
    </span>
  </a>`;
}

function leaderboardView() {
  const heading = "Agents grouped by suite. Ranked only within a suite; not a cross-suite benchmark.";
  if (state.error) {
    return `${pageHead("Leaderboard", heading)}${errorBanner(state.error)}`;
  }
  if (!state.leaderboard || !state.runs) return leaderboardSkeleton();
  const allGroups = leaderboardGroups();
  if (allGroups.length === 0) {
    return `${pageHead("Leaderboard", heading)}${emptyView(
      "No agents ranked yet",
      "Run an eval and every agent that produced an artifact appears here.",
      false,
    )}`;
  }
  if (state.leaderboardSuite !== "all" && !allGroups.some((group) => group.suite === state.leaderboardSuite)) {
    state.leaderboardSuite = "all";
  }
  const groups =
    state.leaderboardSuite === "all"
      ? allGroups
      : allGroups.filter((group) => group.suite === state.leaderboardSuite);
  const agentCount = groups.reduce((total, group) => total + group.agents.length, 0);
  const latest = state.runs[0] ? state.runs[0].started_at : "";
  return `${pageHead(
    "Leaderboard",
    `<span>${agentCount} agent${agentCount === 1 ? "" : "s"}</span><span class="sep">·</span><span>${groups.length} suite${groups.length === 1 ? "" : "s"}</span><span class="sep">·</span><span>ranked within suite only</span>${latest ? `<span class="sep">·</span><span>latest artifact ${relTime(latest)}</span>` : ""}`,
    `<button class="btn btn-secondary" type="button" data-action="refresh">${ICONS.refresh}<span>Refresh</span></button>`,
  )}
  <p class="provenance-note">Local artifacts, not a benchmark ranking. Suites have different task sets; CIs are binomial over each agent's pooled trials within its suite.</p>
  ${leaderboardChips(allGroups)}
  <div class="leaderboard-groups">
    ${groups
      .map(
        (group) => {
          const runCount = group.agents.reduce((total, agent) => total + agent.runs, 0);
          return `<section class="leaderboard-group" aria-labelledby="suite-${esc(group.suite)}">
          <header class="group-head">
            <div>
              <h2 id="suite-${esc(group.suite)}">${esc(group.suite)}</h2>
              <p>${group.agents.length} agent${group.agents.length === 1 ? "" : "s"} · ranked within this suite only</p>
            </div>
            <span class="group-meta">${runCount} run${runCount === 1 ? "" : "s"}</span>
          </header>
          <div class="run-table leaderboard-table" aria-label="${esc(group.suite)} agents">
            <div class="run-row head">
              <span class="cell">Agent</span><span class="cell">Model</span><span class="cell head-num">Runs</span>
              <span class="cell">Pooled pass rate / 95% CI</span><span class="cell head-num">N</span><span class="cell head-num">Latest artifact</span>
            </div>
            ${group.agents.map(leaderboardRow).join("")}
          </div>
        </section>`;
        },
      )
      .join("")}
  </div>`;
}

// ---------------------------------------------------------------- run detail

function heroFact(label, value, sub = "") {
  return `<div class="hero-fact">
    <span class="fact-label">${esc(label)}</span>
    <span class="fact-value">${value}</span>
    ${sub ? `<span class="fact-sub">${sub}</span>` : ""}
  </div>`;
}

function ciRail(low, high, value, label) {
  const width = 360;
  const height = 30;
  const x0 = 6 + Math.max(0, Math.min(1, Number(low) || 0)) * (width - 12);
  const x1 = 6 + Math.max(0, Math.min(1, Number(high) || 0)) * (width - 12);
  const xv = 6 + Math.max(0, Math.min(1, Number(value) || 0)) * (width - 12);
  const ticks = [0, 0.25, 0.5, 0.75, 1]
    .map((t) => {
      const x = 6 + t * (width - 12);
      return `<line class="ci-rail-tick" x1="${x}" y1="22" x2="${x}" y2="27"></line>`;
    })
    .join("");
  return `<svg class="ci-rail" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(label)}">
    <line class="ci-rail-track" x1="6" y1="17" x2="${width - 6}" y2="17"></line>
    ${ticks}
    <rect class="ci-rail-range" x="${Math.min(x0, x1)}" y="11" width="${Math.max(3, Math.abs(x1 - x0))}" height="12" rx="1"></rect>
    <line class="ci-rail-end" x1="${x0}" y1="8" x2="${x0}" y2="26"></line>
    <line class="ci-rail-end" x1="${x1}" y1="8" x2="${x1}" y2="26"></line>
    <line class="ci-rail-point" x1="${xv}" y1="5" x2="${xv}" y2="29"></line>
  </svg>`;
}

function evidenceVerdict(reliability, tasks) {
  const counts = [...new Set((tasks || []).map((task) => task.trials).filter((n) => n > 0))].sort(
    (a, b) => a - b,
  );
  const trialText = counts.length
    ? counts.length === 1
      ? `${counts[0]} trial${counts[0] === 1 ? "" : "s"} per task`
      : `${counts[0]}–${counts[counts.length - 1]} trials per task`
    : "no repeated trials";
  if (!reliability || !reliability.available) {
    return {
      headline: "Evidence quality not established",
      detail: `This run has ${trialText}; ICC cannot separate task signal from trial noise. Do not read small deltas as stable.`,
      meta: null,
    };
  }
  const icc = Number(reliability.icc) || 0;
  const share = fmtPct(reliability.task_variance_share);
  const label = reliabilityLabel(icc);
  const meta = {
    icc,
    label: label.text.toLowerCase(),
    tone: label.tone,
    trialText,
    share,
  };
  if (icc < 0.4) {
    return {
      headline: "Weak evidence: trial noise dominates",
      detail: "Do not trust small deltas from this sample. Add trials before comparing runs or slices.",
      meta,
    };
  }
  if (icc < 0.8) {
    return {
      headline: "Moderate evidence: trial noise remains",
      detail: "Task signal is present, but small deltas remain difficult to separate. Treat the ordering as provisional.",
      meta,
    };
  }
  return {
    headline: "Strong evidence: task signal dominates",
    detail: "Task differences dominate trial noise. This ordering is stable enough to compare tasks.",
    meta,
  };
}

function heroCost(run) {
  const cost = runCost(run);
  return `<div class="hero-direct-item">
    <span class="direct-label">Cost / pass</span>
    <span class="direct-value">${cost.main}</span>
    <span class="direct-sub">${cost.sub}</span>
  </div>`;
}

function runHero(run) {
  const summary = run.summary || {};
  const data = state.insights;
  const cluster =
    data && data.cluster && data.cluster.available && Number(data.cluster.tasks) >= 2
      ? data.cluster
      : null;
  const passCi =
    cluster && Array.isArray(cluster.pass_rate_ci) ? cluster.pass_rate_ci : summary.pass_rate_ci || [0, 0];
  const scoreCi =
    cluster && Array.isArray(cluster.mean_score_ci) ? cluster.mean_score_ci : summary.mean_score_ci || [0, 0];
  const ciLabel = cluster ? "Task-cluster 95% CI" : "Trial-bootstrap 95% CI";
  const scoreCiLabel = cluster ? "task-cluster 95% CI" : "trial-bootstrap 95% CI";
  const passed = (state.tasks || []).reduce((total, task) => total + (task.passes || 0), 0);
  const totalTrials = (state.tasks || []).reduce((total, task) => total + (task.trials || 0), 0) || summary.trials || 0;
  const passRate = Number(summary.pass_rate) || 0;
  const toolCalls = summary.total_tool_calls || 0;
  const reliability = data ? data.reliability : null;
  const verdict = evidenceVerdict(reliability, state.tasks);
  const taskCount = (state.tasks || []).length;
  return `<section class="run-hero" aria-label="Run verdict">
    <div class="hero-verdict-block">
      <h2 class="hero-verdict-title">${esc(verdict.headline)}</h2>
      <p class="hero-verdict-detail">${esc(verdict.detail)}</p>
      ${
        verdict.meta
          ? `<div class="hero-verdict-meta">
              <span class="verdict-icc">ICC <b>${verdict.meta.icc.toFixed(2)}</b> <em class="${verdict.meta.tone}">${esc(verdict.meta.label)}</em></span>
              <span>${esc(verdict.meta.trialText)}</span>
              <span>${esc(verdict.meta.share)} of spread is task signal</span>
            </div>`
          : ""
      }
    </div>
    <div class="hero-reading-row">
      <div class="hero-reading">
        <div class="reading-label">Pass rate</div>
        <div class="hero-value">${(passRate * 100).toFixed(1)}<span class="hero-unit">%</span></div>
        <div class="hero-passed"><strong>${passed}</strong> of <strong>${totalTrials}</strong> trials passed</div>
        <div class="hero-ci-inline">${esc(ciLabel)} <b>${fmtPct(passCi[0])} – ${fmtPct(passCi[1])}</b></div>
      </div>
      <div class="hero-evidence">
        <div class="ci-readout">
          <div class="ci-readout-head">
            <span class="ci-readout-label">${esc(ciLabel)}</span>
            <span class="ci-readout-value">${fmtPct(passCi[0])} – ${fmtPct(passCi[1])}</span>
          </div>
          ${ciRail(passCi[0], passCi[1], passRate, `Pass rate ${fmtPct(passRate)}, ${ciLabel} ${fmtPct(passCi[0])} to ${fmtPct(passCi[1])}`)}
          <div class="ci-scale" aria-hidden="true"><span>0%</span><span>50%</span><span>100%</span></div>
        </div>
        <div class="hero-direct">
          <div class="hero-direct-item">
            <span class="direct-label">Tasks</span>
            <span class="direct-value">${taskCount}</span>
            <span class="direct-sub">${totalTrials} trials recorded</span>
          </div>
          ${heroCost(run)}
        </div>
      </div>
    </div>
    <div class="hero-facts">
      ${heroFact("pass@k", fmtPct(summary.pass_at_k), "at least one trial")}
      ${heroFact("pass^k", fmtPct(summary.pass_hat_k), "all trials")}
      ${heroFact("Mean score", fmtScore(summary.mean_score), `${scoreCiLabel} ${fmtScore(scoreCi[0])} – ${fmtScore(scoreCi[1])}`)}
      ${heroFact("Errors", fmtPct(summary.error_rate), "agent or runtime")}
      ${heroFact("Latency p95", fmtSeconds(summary.latency_p95_s), `p50 ${fmtSeconds(summary.latency_p50_s)}`)}
      ${heroFact("Tokens", compact(summary.total_tokens), `${toolCalls} tool call${toolCalls === 1 ? "" : "s"}`)}
    </div>
  </section>`;
}

function runView() {
  if (state.error) return `${pageHead("Run detail", "Run artifacts could not be read.")}${errorBanner(state.error)}`;
  const run = state.run;
  if (!run) return runSkeleton();
  const view = parseHash();
  const model = metadataModel(run);
  const titleExtra = `<span class="tag title-tag" title="${esc(run.agent)}">${esc(shortAgent(run.agent))}</span>${model ? `<span class="tag tag-model title-tag">${esc(model)}</span>` : ""}`;
  const description = `<span class="mono">${esc(run.run_id)}</span><span class="sep">·</span><span>${esc(fmtDate(run.started_at))}</span><span class="sep">·</span><span>${Number(run.duration_s || 0).toFixed(1)}s</span><span class="sep">·</span><span>${run.trials} trials · ${run.tasks} tasks</span>`;
  const compareHref = `#/compare?candidate=${encodeURIComponent(run.run_id)}`;
  return `${pageHead(
    esc(run.suite_name),
    description,
    `<a class="btn btn-secondary" href="${compareHref}">${ICONS.arrow}<span>Compare</span></a>
     <button class="btn btn-secondary" type="button" data-action="refresh">${ICONS.refresh}<span>Refresh</span></button>`,
    titleExtra,
  )}
  ${runHero(run)}
  ${diagnosticsPanel()}
  ${signalPanel()}
  ${slicePanel()}
  <div class="run-workbench">
    ${taskPanel()}
    <aside class="trace-panel${view.name === "task" ? " active" : ""}" aria-label="Task trace">${traceView()}</aside>
  </div>`;
}

// ---------------------------------------------------------------- diagnostics

function matrixTip(attempt) {
  const trial = Number(attempt.trial) + 1;
  const verdict = attempt.error ? "error" : attempt.passed ? "passed" : "failed";
  const grades = (attempt.grades || [])
    .map((grade) => {
      const rationale = grade.rationale ? `: ${grade.rationale}` : "";
      return `${grade.grader} ${Number(grade.score).toFixed(2)}${rationale}`;
    })
    .join("; ");
  return `Trial ${trial} · ${verdict} · score ${fmtScore(attempt.score)}${grades ? ` · ${grades}` : ""}${attempt.error ? ` · ${attempt.error}` : ""}`;
}

function matrixCell(attempt, fallbackTrial) {
  if (!attempt) {
    return `<span class="matrix-cell unavailable" role="img" title="Trial ${fallbackTrial + 1} · trial data unavailable" aria-label="Trial ${fallbackTrial + 1}, data unavailable">${ICONS.minus}</span>`;
  }
  const tone = attempt.error ? "error" : attempt.passed ? "pass" : "fail";
  const icon = attempt.error ? ICONS.alert : attempt.passed ? ICONS.check : ICONS.x;
  const label = attempt.error ? "error" : attempt.passed ? "passed" : "failed";
  const tip = matrixTip(attempt);
  return `<span class="matrix-cell ${tone}" role="img" title="${esc(tip)}" aria-label="${esc(`Trial ${Number(attempt.trial) + 1}, ${label}`)}">${icon}</span>`;
}

function matrixPanel() {
  const tasks = state.tasks || [];
  const maxTrials = tasks.reduce((max, task) => Math.max(max, task.trials || 0), 0);
  const isFlaky = (task) => task.passes > 0 && task.passes < task.trials;
  const unstable = tasks.filter(isFlaky).length;
  const sortedTasks = [...tasks].sort((a, b) => {
    const aFlaky = isFlaky(a) ? 0 : 1;
    const bFlaky = isFlaky(b) ? 0 : 1;
    if (aFlaky !== bFlaky) return aFlaky - bFlaky;
    if (a.pass_rate !== b.pass_rate) return a.pass_rate - b.pass_rate;
    return a.task_id.localeCompare(b.task_id);
  });
  const rows = sortedTasks
    .map((task) => {
      const detail = state.taskDetails[task.task_id];
      const attempts = (detail && detail.attempts ? detail.attempts : [])
        .slice()
        .sort((a, b) => Number(a.trial) - Number(b.trial));
      const byTrial = new Map(attempts.map((attempt) => [Number(attempt.trial), attempt]));
      const cells = Array.from({ length: Math.max(task.trials, attempts.length) }, (_, index) =>
        matrixCell(byTrial.get(index) || attempts[index], index),
      ).join("");
      const flaky = isFlaky(task);
      return `<div class="matrix-row${flaky ? " is-flaky" : ""}">
        <a class="matrix-task" href="#/runs/${encodeURIComponent(state.run.run_id)}/${encodeURIComponent(task.task_id)}" title="Inspect ${esc(task.task_id)}"><span class="matrix-task-name">${esc(task.task_id)}</span>${flaky ? `<span class="matrix-flag">unstable</span>` : ""}</a>
        <div class="matrix-cells">${cells}</div>
        <span class="matrix-count"><b>${task.passes}</b>/${task.trials}</span>
      </div>`;
    })
    .join("");
  return `<section class="matrix-panel" aria-labelledby="matrix-title">
    <header class="panel-head">
      <div class="panel-title">
        <h2 id="matrix-title">Trial matrix</h2>
        <p>${tasks.length} task${tasks.length === 1 ? "" : "s"} × up to ${maxTrials} trial${maxTrials === 1 ? "" : "s"} · <span class="matrix-unstable">${unstable} unstable</span> · mixed outcomes first</p>
      </div>
      <div class="matrix-legend" aria-label="Trial matrix legend">
        <span><i class="matrix-cell pass" aria-hidden="true">${ICONS.check}</i>Pass</span>
        <span><i class="matrix-cell fail" aria-hidden="true">${ICONS.x}</i>Fail</span>
        <span><i class="matrix-cell error" aria-hidden="true">${ICONS.alert}</i>Error</span>
      </div>
    </header>
    <div class="matrix-scroll" tabindex="0" role="region" aria-label="Scrollable trial matrix">
      <div class="matrix-head">
        <span class="matrix-task">Task</span><span class="matrix-cells-head">Trial cells</span><span class="matrix-count">Passed</span>
      </div>
      ${rows || `<p class="matrix-empty">No task results recorded in this run.</p>`}
    </div>
  </section>`;
}

function failurePanel() {
  const data = state.insights;
  if (!data) {
    return `<section class="failure-panel" aria-labelledby="failure-title">
      <header class="failure-head"><h2 id="failure-title">Failure anatomy</h2><span>unavailable</span></header>
      <p class="signal-empty">Insights were not available for this run.</p>
    </section>`;
  }
  const errors = data.errors || {};
  const summary = data.summary || {};
  return `<section class="failure-panel" aria-labelledby="failure-title">
    <header class="failure-head"><h2 id="failure-title">Failure anatomy</h2><span>where trials die</span></header>
    <div class="signal-stats two">
      <div><span class="signal-label">Agent errors</span><span class="signal-stat">${errors.agent_errors ?? 0}</span></div>
      <div><span class="signal-label">Failing trials</span><span class="signal-stat">${errors.failing_trials ?? 0}</span></div>
    </div>
    <ul class="failure-list">
      ${
        (errors.top_grader_failures || [])
          .map(
            (row) =>
              `<li><span>${esc(row.grader)}</span><span class="mono fail-count">${row.count}</span></li>`,
          )
          .join("") || `<li class="failure-empty"><span>Every graded trial passed.</span></li>`
      }
    </ul>
    <p class="failure-foot">Grader failures can overlap when one trial has several graders. ${errors.failing_trials ?? 0} of ${summary.trials ?? 0} trials failed.</p>
  </section>`;
}

function diagnosticsPanel() {
  return `<div class="diagnostics">
    ${matrixPanel()}
    ${failurePanel()}
  </div>`;
}

function reliabilityHistogram(tasks) {
  const bins = [
    { label: "0", count: 0 },
    { label: "1–49%", count: 0 },
    { label: "50–99%", count: 0 },
    { label: "100%", count: 0 },
  ];
  for (const task of tasks || []) {
    const rate = Number(task.pass_rate) || 0;
    if (rate <= 0) bins[0].count += 1;
    else if (rate < 0.5) bins[1].count += 1;
    else if (rate < 1) bins[2].count += 1;
    else bins[3].count += 1;
  }
  const max = Math.max(1, ...bins.map((bin) => bin.count));
  const bars = bins
    .map((bin, index) => {
      const height = bin.count === 0 ? 2 : Math.max(3, (bin.count / max) * 44);
      const x = 10 + index * 49;
      return `<rect class="hist-bar" x="${x}" y="${50 - height}" width="32" height="${height}" rx="1"></rect>`;
    })
    .join("");
  const accessible = bins.map((bin) => `${bin.label}: ${bin.count}`).join(", ");
  return `<div class="histogram">
    <div class="hist-scale" aria-hidden="true"><span>0</span><span>${max} task${max === 1 ? "" : "s"}</span></div>
    <div class="hist-counts" aria-hidden="true">
      ${bins.map((bin) => `<span>${bin.count}</span>`).join("")}
    </div>
    <svg viewBox="0 0 200 54" preserveAspectRatio="none" role="img" aria-label="Tasks by pass rate. ${esc(accessible)}">
      <line class="hist-grid" x1="6" y1="6" x2="194" y2="6"></line>
      <line class="hist-grid" x1="6" y1="28" x2="194" y2="28"></line>
      <line class="hist-baseline" x1="6" y1="51" x2="194" y2="51"></line>
      ${bars}
    </svg>
    <div class="hist-labels" aria-hidden="true">
      ${bins.map((bin) => `<span>${esc(bin.label)}</span>`).join("")}
    </div>
  </div>`;
}

// ---------------------------------------------------------------- signal board

function reliabilityLabel(icc) {
  if (icc < 0.2) return { text: "Noise-dominated", tone: "tone-fail" };
  if (icc < 0.4) return { text: "Weak", tone: "tone-warn" };
  if (icc < 0.6) return { text: "Moderate", tone: "tone-warn" };
  if (icc < 0.8) return { text: "Substantial", tone: "tone-pass" };
  return { text: "Near-deterministic", tone: "tone-pass" };
}

function iccGauge(icc) {
  const width = 320;
  const y = 16;
  const pct = Math.max(0, Math.min(1, Number(icc) || 0));
  const x = 8 + pct * (width - 16);
  const target = 8 + 0.8 * (width - 16);
  const ticks = [0.25, 0.5, 0.75]
    .map((t) => {
      const tx = 8 + t * (width - 16);
      return `<line class="icc-tick" x1="${tx}" y1="10" x2="${tx}" y2="22"></line>`;
    })
    .join("");
  return `<svg class="icc-gauge" viewBox="0 0 ${width} 32" role="img" aria-label="Single-trial reliability ${(pct * 100).toFixed(0)} percent; target 80 percent">
    <line class="icc-track" x1="8" y1="${y}" x2="${width - 8}" y2="${y}"></line>
    <line class="icc-fill" x1="8" y1="${y}" x2="${Math.max(8, x)}" y2="${y}"></line>
    ${ticks}
    <line class="icc-target" x1="${target}" y1="6" x2="${target}" y2="26"></line>
    <line class="icc-needle" x1="${x}" y1="7" x2="${x}" y2="25"></line>
  </svg>`;
}

function signalCard(title, note, body, foot = "") {
  return `<article class="signal-card">
    <header class="signal-card-head">
      <h3>${esc(title)}</h3>
      ${note ? `<span class="signal-note">${esc(note)}</span>` : ""}
    </header>
    <div class="signal-body">${body}</div>
    ${foot ? `<footer class="signal-foot">${foot}</footer>` : ""}
  </article>`;
}

function signalPanel() {
  const data = state.insights;
  if (!data) return "";
  const summary = data.summary || {};
  const reliability = data.reliability || {};
  const cost = data.cost;
  const latency = data.latency || {};
  const relLabel = reliability.available ? reliabilityLabel(reliability.icc) : null;
  const cluster =
    data.cluster && data.cluster.available && Number(data.cluster.tasks) >= 2 ? data.cluster : null;
  const scoreCi =
    cluster && Array.isArray(cluster.mean_score_ci) ? cluster.mean_score_ci : summary.mean_score_ci || [0, 0];
  const scoreCiLabel = cluster ? "task-cluster 95% CI" : "trial-bootstrap 95% CI";
  const passed = passedTrials({ ...summary, total_tokens: summary.total_tokens }, data);
  const tokensPerPassValue = passed ? Number(summary.total_tokens || 0) / passed : null;
  const projection = `<div class="rel-projection">
    <div><span class="signal-label">Trials for ICC 0.80</span><span class="signal-stat">${reliability.trials_for_0_8 ?? "n/a"}</span></div>
    <div><span class="signal-label">For ICC 0.90</span><span class="signal-stat">${reliability.trials_for_0_9 ?? "n/a"}</span></div>
  </div>`;

  const relCard = reliability.available
    ? signalCard(
        "Reliability",
        "ICC across trials",
        `<div class="signal-primary">
           <span class="signal-number">${Number(reliability.icc).toFixed(2)}</span>
           <span class="signal-state ${relLabel.tone}">${relLabel.text}</span>
         </div>
         <p class="signal-copy">${fmtPct(reliability.task_variance_share)} of score spread is task signal.</p>
         ${iccGauge(reliability.icc)}
         <div class="gauge-scale"><span>0</span><span>0.8 target</span><span>1</span></div>`,
        "Higher ICC means task differences survive trial noise.",
      )
    : signalCard(
        "Reliability",
        "ICC across trials",
        `<p class="signal-empty">${esc(reliability.reason || "Not enough repeated trials to separate task signal from noise.")}</p>`,
        "Run with <code>--trials 3</code> or more.",
      );

  const costCard =
    cost && cost.available
      ? signalCard(
          "Unit economics",
          cost.model,
          `<div class="signal-stats">
             <div><span class="signal-label">Total</span><span class="signal-stat">$${Number(cost.total_cost_usd).toFixed(3)}</span></div>
             <div><span class="signal-label">Per trial</span><span class="signal-stat">$${Number(cost.cost_per_trial_usd).toFixed(4)}</span></div>
             <div><span class="signal-label">Per pass</span><span class="signal-stat accent">${cost.cost_per_passed_trial_usd === null ? "n/a" : `$${Number(cost.cost_per_passed_trial_usd).toFixed(4)}`}</span></div>
           </div>
           <div class="signal-stats two secondary">
             <div><span class="signal-label">Passed trials</span><span class="signal-stat">${passed}</span></div>
             <div><span class="signal-label">Tokens / pass</span><span class="signal-stat">${tokensPerPassValue === null ? "n/a" : compact(tokensPerPassValue)}</span></div>
           </div>`,
          `${compact(summary.total_tokens)} tokens across ${summary.trials} trials.`,
        )
      : signalCard(
          "Unit economics",
          cost && cost.model ? cost.model : "No model tag",
          `<p class="signal-empty">${esc(cost && cost.reason ? cost.reason : "Tag the run with --tag model=gpt-4o-mini to price it.")}</p>`,
        );

  const latencyCard = signalCard(
    "Latency",
    latency.slowest_task ? `slowest ${latency.slowest_task}` : "seconds",
    `<div class="signal-stats three">
       <div><span class="signal-label">p50</span><span class="signal-stat">${Number(latency.p50 || 0).toFixed(2)}s</span></div>
       <div><span class="signal-label">p95</span><span class="signal-stat">${Number(latency.p95 || 0).toFixed(2)}s</span></div>
       <div><span class="signal-label">max</span><span class="signal-stat">${Number(latency.max || 0).toFixed(2)}s</span></div>
     </div>
     <div class="signal-stats two secondary">
       <div><span class="signal-label">p90</span><span class="signal-stat">${Number(latency.p90 || 0).toFixed(2)}s</span></div>
       <div><span class="signal-label">Mean</span><span class="signal-stat">${Number(latency.mean || 0).toFixed(2)}s</span></div>
     </div>`,
    data.tool_hygiene
      ? data.tool_hygiene.calls
        ? `${data.tool_hygiene.errors} tool errors · ${data.tool_hygiene.repeated} repeats`
        : "No tool calls recorded."
      : "",
  );

  return `<section class="signal-panel" aria-labelledby="signal-title">
    <header class="panel-head">
      <div class="panel-title">
        <h2 id="signal-title">Signal</h2>
        <p>What the aggregate hides.</p>
      </div>
      <div class="signal-meta">
        <span class="panel-meta">${summary.tasks} tasks · ${summary.trials} trials</span>
        <span class="signal-score-ci">Mean score <b>${esc(scoreCiLabel)}</b> ${fmtScore(scoreCi[0])} – ${fmtScore(scoreCi[1])}</span>
      </div>
    </header>
    <div class="signal-grid">${relCard}${costCard}${latencyCard}</div>
    <div class="reliability-band">
      <div class="reliability-band-copy">
        <span class="signal-label">Per-task pass rate</span>
        <p>Task counts by pass rate, with the trial projection needed for a stable run.</p>
        ${projection}
      </div>
      ${reliabilityHistogram(data.tasks || [])}
    </div>
  </section>`;
}

// ---------------------------------------------------------------- slices

function ciBand(low, high, value, { label = "", max = 1 } = {}) {
  const width = 220;
  const height = 30;
  const y = 11;
  const clamp = (n) => Math.max(0, Math.min(max, Number(n) || 0));
  const pos = (n) => 7 + (clamp(n) / max) * (width - 14);
  const x0 = pos(low);
  const x1 = pos(high);
  const xv = pos(value);
  return `<svg class="ci-band" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(label)}">
    <line class="ci-track" x1="7" y1="${y}" x2="${width - 7}" y2="${y}"></line>
    <rect class="ci-range" x="${x0}" y="${y - 5}" width="${Math.max(3, x1 - x0)}" height="10" rx="1"></rect>
    <line class="ci-tick" x1="${x0}" y1="${y - 7}" x2="${x0}" y2="${y + 7}"></line>
    <line class="ci-tick" x1="${x1}" y1="${y - 7}" x2="${x1}" y2="${y + 7}"></line>
    <line class="ci-point" x1="${xv}" y1="${y - 8}" x2="${xv}" y2="${y + 8}"></line>
  </svg>`;
}

function sliceRow(name, row) {
  return `<div class="slice-row">
    <span class="slice-name" title="${esc(name)}">${esc(name)}</span>
    <span class="num slice-tasks" data-label="Tasks">${row.tasks}</span>
    <span class="num slice-trials" data-label="Trials">${row.trials}</span>
    <span class="cell cell-pass">
      <progress class="meter" max="100" value="${(row.pass_rate * 100).toFixed(1)}" aria-label="Pass rate ${fmtPct(row.pass_rate)}"></progress>
      <span class="meter-value">${fmtPct(row.pass_rate)}</span>
    </span>
    <span class="interval-cell">
      ${ciBand(row.mean_score_ci[0], row.mean_score_ci[1], row.mean_score, {
        label: `Score interval for ${name}: ${fmtScore(row.mean_score_ci[0])} to ${fmtScore(row.mean_score_ci[1])}`,
      })}
      <span class="interval-text">${fmtScore(row.mean_score_ci[0])} – ${fmtScore(row.mean_score_ci[1])}</span>
    </span>
    <span class="num slice-score" data-label="Score">${fmtScore(row.mean_score)}</span>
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
  return `<section class="slice-panel" aria-labelledby="slices-title">
    <header class="panel-head">
      <div class="panel-title">
        <h2 id="slices-title">Slices</h2>
        <p>${data ? `Pooled ${fmtScore(data.pooled_mean)} · stratified 95% CI ${fmtScore(data.ci[0])} – ${fmtScore(data.ci[1])}` : "Pass rate and score by task metadata."}</p>
      </div>
      <div class="slice-controls">
        <label for="slice-key">Group by</label>
        <select id="slice-key" data-slice-key>
          ${keys.map((option) => `<option value="${esc(option)}"${option === key ? " selected" : ""}>${esc(option)}</option>`).join("")}
        </select>
      </div>
    </header>
    <div class="slice-table">
      <div class="slice-row head">
        <span>Slice</span><span class="num">Tasks</span><span class="num">Trials</span>
        <span>Pass rate</span><span>Score interval</span><span class="num">Score</span>
      </div>
      ${data ? rows.map(([name, row]) => sliceRow(name, row)).join("") : skeletonLines(3)}
    </div>
    ${
      worst
        ? `<p class="slice-note">${ICONS.alert}<span>Weakest slice <b>${esc(worst[0])}</b> at ${fmtPct(worst[1].pass_rate)} pass — the pooled number hides this.</span></p>`
        : ""
    }
  </section>`;
}

// ---------------------------------------------------------------- tasks and trace

function taskBand(task) {
  const data = state.insights;
  if (!data) return `<span class="task-band"></span>`;
  const row = (data.tasks || []).find((item) => item.task_id === task.task_id);
  if (!row) return `<span class="task-band"></span>`;
  return `<span class="task-band">${ciBand(row.score_ci[0], row.score_ci[1], row.mean_score, {
    label: `Score interval for ${task.task_id}: ${fmtScore(row.score_ci[0])} to ${fmtScore(row.score_ci[1])}`,
  })}</span>`;
}

function taskRow(task) {
  const selected = state.task && state.task.task_id === task.task_id;
  const tone = toneFor(task.pass_rate);
  return `<li class="task-item">
    <a class="${selected ? "selected" : ""}" href="#/runs/${encodeURIComponent(state.run.run_id)}/${encodeURIComponent(task.task_id)}"${selected ? ' aria-current="true"' : ""}>
      <span class="status-dot ${tone}" aria-hidden="true"></span>
      <span class="task-name" title="${esc(task.task_id)}">${esc(task.task_id)}</span>
      ${taskBand(task)}
      <span class="task-tries">${task.passes}/${task.trials}</span>
      <span class="task-score">${fmtScore(task.mean_score)}</span>
    </a>
  </li>`;
}

function taskPanel() {
  const uniform = state.tasks.length
    ? state.tasks.every((task) => task.trials === state.tasks[0].trials)
    : false;
  const trials = state.tasks.length ? state.tasks[0].trials : 0;
  return `<section class="task-panel" aria-labelledby="tasks-title">
    <header class="panel-head task-panel-head">
      <div class="panel-title">
        <h2 id="tasks-title">Tasks</h2>
        <p>${state.tasks.length} task${state.tasks.length === 1 ? "" : "s"}${uniform ? ` · ${trials} trial${trials === 1 ? "" : "s"} each` : ""} · select one to inspect</p>
      </div>
    </header>
    <div class="task-columns">
      <span>Task</span><span>95% CI</span><span>Passed</span><span>Score</span>
    </div>
    <ul class="task-list">${state.tasks.map(taskRow).join("")}</ul>
  </section>`;
}

function traceIdle() {
  return `<div class="trace trace-idle">
    <div class="trace-idle-mark">${ICONS.trace}</div>
    <h2>Inspect a task</h2>
    <p>Choose a task to read its grades, steps, tool calls, and final answer.</p>
  </div>`;
}

function traceView() {
  const view = parseHash();
  if (view.name !== "task") return traceIdle();
  const task = state.task;
  if (!task || task.task_id !== view.taskId) {
    return `<div class="trace"><div class="trace-scroll">${skeletonLines(4)}</div></div>`;
  }
  const aggregate = task.aggregate;
  return `<div class="trace">
    <header class="trace-head">
      <div class="trace-title">
        <h2>${esc(task.task_id)}</h2>
        <span class="trace-sub">${aggregate.passes}/${aggregate.trials} passed · score ${fmtScore(aggregate.mean_score)} · spread ±${Number(aggregate.std_score || 0).toFixed(2)}</span>
      </div>
      <a class="icon-btn" href="#/runs/${encodeURIComponent(state.run.run_id)}" aria-label="Close trace">${ICONS.close}</a>
    </header>
    <div class="trace-scroll">${task.attempts.map(attemptView).join("")}</div>
  </div>`;
}

function gradeView(grade) {
  const passed = Boolean(grade.passed);
  return `<div class="grade ${passed ? "is-pass" : "is-fail"}">
    <span class="grade-badge">${passed ? ICONS.check : ICONS.x}${passed ? "Pass" : "Fail"}</span>
    <span class="grade-name">${esc(grade.grader)}</span>
    <span class="grade-score">${Number(grade.score).toFixed(2)}</span>
    ${grade.rationale ? `<p class="grade-why">${esc(grade.rationale)}</p>` : ""}
  </div>`;
}

function stepView(step, index) {
  const calls = (step.tool_calls || [])
    .map(
      (call) => `<div class="tool-call">
        <div class="tool-call-head">
          <span class="tool-call-chip">${ICONS.tool}${esc(call.name)}</span>
          ${call.id ? `<span class="tool-id">${esc(call.id)}</span>` : ""}
        </div>
        <pre class="tool-args">${esc(JSON.stringify(call.arguments || {}, null, 2))}</pre>
      </div>`,
    )
    .join("");
  return `<li class="step step-${esc(step.role)}">
    <div class="step-head">
      <span class="step-index">${String(index + 1).padStart(2, "0")}</span>
      <span class="step-role">${esc(step.role)}</span>
    </div>
    ${step.content ? `<pre class="step-content">${esc(step.content)}</pre>` : ""}
    ${calls}
  </li>`;
}

function attemptView(attempt, index) {
  const trajectory = attempt.trajectory || {};
  const steps = trajectory.steps || [];
  const passed = Boolean(attempt.passed);
  return `<details class="attempt"${index === 0 ? " open" : ""}>
    <summary>
      <span class="attempt-status ${passed ? "is-pass" : "is-fail"}">${passed ? ICONS.check : ICONS.x}${passed ? "Passed" : "Failed"}</span>
      <span class="attempt-name">Trial ${Number(attempt.trial) + 1}</span>
      ${attempt.error ? `<span class="attempt-error-flag">error</span>` : ""}
      <span class="attempt-meta">${fmtSeconds(attempt.latency_s)}<span class="sep">·</span><span class="mono">${fmtScore(attempt.score)}</span></span>
      <span class="attempt-chevron">${ICONS.chevron}</span>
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
          ? `<div class="final-answer"><span class="final-label">Final answer</span><pre>${esc(trajectory.final_answer)}</pre></div>`
          : ""
      }
    </div>
  </details>`;
}

// ---------------------------------------------------------------- compare

function selectField(id, label, runs, selected) {
  const selectedRun = runs.find((run) => run.run_id === selected);
  return `<div class="select-field">
    <label for="${id}">${esc(label)}</label>
    <select id="${id}" data-compare-control>
      ${runs
        .map((run) => {
          const model = metadataModel(run);
          const option = `${run.suite_name} · ${shortAgent(run.agent)}${model ? ` · ${model}` : ""}`;
          return `<option value="${esc(run.run_id)}"${run.run_id === selected ? " selected" : ""}>${esc(option)}</option>`;
        })
        .join("")}
    </select>
    ${
      selectedRun
        ? `<span class="select-artifact" title="${esc(selectedRun.run_id)}">artifact ${esc(shortRunId(selectedRun.run_id))}</span>`
        : ""
    }
  </div>`;
}

function pairedMetricDelta(comparison, baselineKey, candidateKey) {
  let sum = 0;
  let count = 0;
  for (const task of comparison.tasks || []) {
    if (!(task.baseline_trials > 0) || !(task.candidate_trials > 0)) continue;
    const baseline = Number(task[baselineKey]);
    const candidate = Number(task[candidateKey]);
    if (!Number.isFinite(baseline) || !Number.isFinite(candidate)) continue;
    sum += candidate - baseline;
    count += 1;
  }
  return count ? sum / count : null;
}

function pairedDeltas(comparison) {
  return {
    pass: pairedMetricDelta(comparison, "baseline_pass_rate", "candidate_pass_rate"),
    score: pairedMetricDelta(comparison, "baseline_score", "candidate_score"),
  };
}

function equivalenceLabel(equivalence) {
  if (!equivalence) return "n/a";
  const margin = Number(equivalence.margin).toFixed(2);
  return equivalence.equivalent ? `Equivalent ±${margin}` : `Not equivalent ±${margin}`;
}

function verdictFor(summary, deltas) {
  const paired = summary.paired_tasks || 0;
  if (paired === 0) {
    return {
      tone: "neutral",
      headline: "No comparable tasks",
      detail: "These runs share no tasks; there is no paired evidence to compare.",
    };
  }
  const passDelta = deltas.pass;
  const scoreDelta = deltas.score;
  const passSig = Boolean(summary.pass_rate_significant);
  const scoreSig = Boolean(summary.significant);
  const passP = fmtP(summary.pass_rate_p_value);
  const scoreP = fmtP(summary.p_value);
  const passEq = summary.pass_rate_equivalence;
  const scoreEq = summary.equivalence;
  const bothEq = Boolean(passEq && passEq.equivalent && scoreEq && scoreEq.equivalent);
  const passEqOnly = Boolean(passEq && passEq.equivalent && !(scoreEq && scoreEq.equivalent));
  const scoreEqOnly = Boolean(scoreEq && scoreEq.equivalent && !(passEq && passEq.equivalent));

  if (passSig && scoreSig && passDelta * scoreDelta < 0) {
    return {
      tone: "warn",
      headline: "Conflicting evidence",
      detail: `Pass rate moved ${signedPct(passDelta)} (bootstrap p ${passP}) while mean score moved ${signed(scoreDelta)} (bootstrap p ${scoreP}). Both tests are reliable and point in opposite directions.`,
    };
  }
  if (passSig && scoreSig) {
    return {
      tone: passDelta >= 0 ? "pass" : "fail",
      headline: passDelta >= 0 ? "Pass-rate improvement" : "Pass-rate regression",
      detail: `Pass rate moved ${signedPct(passDelta)} (bootstrap p ${passP}); mean score moved ${signed(scoreDelta)} (bootstrap p ${scoreP}). Both metrics are reliable at α 0.05.`,
    };
  }
  if (passSig) {
    return {
      tone: passDelta >= 0 ? "pass" : "fail",
      headline: passDelta >= 0 ? "Pass-rate improvement" : "Pass-rate regression",
      detail: `Pass rate moved ${signedPct(passDelta)} (bootstrap p ${passP}). Mean score moved ${signed(scoreDelta)} but is not statistically resolved (p ${scoreP}).`,
    };
  }
  if (scoreSig) {
    return {
      tone: scoreDelta >= 0 ? "pass" : "fail",
      headline: scoreDelta >= 0 ? "Score improvement" : "Score regression",
      detail: `Mean score moved ${signed(scoreDelta)} (bootstrap p ${scoreP}). Pass rate moved ${signedPct(passDelta)} but is not statistically resolved (p ${passP}).`,
    };
  }
  if (bothEq) {
    const margin = Number(passEq.margin).toFixed(2);
    return {
      tone: "neutral",
      headline: `Equivalent within ±${margin}`,
      detail: `Both pass rate and mean score sit inside the ±${margin} TOST margin; neither resampling test detects a reliable change.`,
    };
  }
  if (passEqOnly) {
    const margin = Number(passEq.margin).toFixed(2);
    return {
      tone: "neutral",
      headline: `Pass rate equivalent within ±${margin}`,
      detail: `Pass rate is within the ±${margin} TOST margin. Mean score moved ${signed(scoreDelta)} but is not resolved (p ${scoreP}).`,
    };
  }
  if (scoreEqOnly) {
    const margin = Number(scoreEq.margin).toFixed(2);
    return {
      tone: "neutral",
      headline: `Score equivalent within ±${margin}`,
      detail: `Mean score is within the ±${margin} TOST margin. Pass rate moved ${signedPct(passDelta)} but is not resolved (p ${passP}).`,
    };
  }
  return {
    tone: "neutral",
    headline: "Inconclusive",
    detail: `Neither pass rate (${signedPct(passDelta)}, p ${passP}) nor mean score (${signed(scoreDelta)}, p ${scoreP}) clears the resampling tests at this sample size; equivalence is not established.`,
  };
}

function artifactLine(run) {
  if (!run) return "";
  const model = metadataModel(run);
  return `${run.suite_name} · ${shortAgent(run.agent)}${model ? ` · ${model}` : ""}`;
}

function verdictView(summary, deltas, baselineRun, candidateRun) {
  const verdict = verdictFor(summary, deltas);
  const mark =
    verdict.tone === "pass"
      ? ICONS.checkCircle
      : verdict.tone === "fail"
        ? ICONS.x
        : verdict.tone === "warn"
          ? ICONS.alert
          : ICONS.minus;
  return `<section class="verdict verdict-${verdict.tone}" aria-labelledby="verdict-title">
    <div class="verdict-main">
      <span class="verdict-mark" aria-hidden="true">${mark}</span>
      <div class="verdict-copy">
        <h2 id="verdict-title">${esc(verdict.headline)}</h2>
        <p>${esc(verdict.detail)}</p>
      </div>
    </div>
    <div class="verdict-provenance">
      <p><span class="prov-label">Baseline</span><span class="prov-main">${esc(artifactLine(baselineRun))}</span><span class="prov-id">${baselineRun ? esc(shortRunId(baselineRun.run_id)) : ""}</span></p>
      <p><span class="prov-label">Candidate</span><span class="prov-main">${esc(artifactLine(candidateRun))}</span><span class="prov-id">${candidateRun ? esc(shortRunId(candidateRun.run_id)) : ""}</span></p>
    </div>
    <div class="verdict-deltas">
      <div class="verdict-delta">
        <span class="verdict-delta-label">Paired pass rate</span>
        <span class="verdict-delta-value">${signedPct(deltas.pass)}</span>
        <span class="verdict-delta-sub">${summary.paired_tasks} paired task${summary.paired_tasks === 1 ? "" : "s"}</span>
      </div>
      <div class="verdict-delta">
        <span class="verdict-delta-label">Paired mean score</span>
        <span class="verdict-delta-value">${signed(deltas.score)}</span>
        <span class="verdict-delta-sub">${summary.paired_tasks} paired task${summary.paired_tasks === 1 ? "" : "s"}</span>
      </div>
    </div>
  </section>`;
}

function evidenceView(summary, deltas) {
  const rows = [
    {
      name: "Pass rate",
      delta: signedPct(deltas.pass),
      ci: summary.pass_rate_delta_ci
        ? `${signedPct(summary.pass_rate_delta_ci[0])} – ${signedPct(summary.pass_rate_delta_ci[1])}`
        : "n/a",
      p: fmtP(summary.pass_rate_p_value),
      reliable: Boolean(summary.pass_rate_significant),
      flip: fmtP(summary.pass_rate_sign_flip_p),
      mde: `±${(Number(summary.pass_rate_mde || 0) * 100).toFixed(1)}pp`,
      tost: equivalenceLabel(summary.pass_rate_equivalence),
    },
    {
      name: "Mean score",
      delta: signed(deltas.score),
      ci: summary.score_delta_ci
        ? `${signed(summary.score_delta_ci[0])} – ${signed(summary.score_delta_ci[1])}`
        : "n/a",
      p: fmtP(summary.p_value),
      reliable: Boolean(summary.significant),
      flip: fmtP(summary.sign_flip_p),
      mde: `±${Number(summary.mde || 0).toFixed(3)}`,
      tost: equivalenceLabel(summary.equivalence),
    },
  ];
  return `<div class="metric-table" aria-label="Paired metric evidence">
    <div class="metric-head" aria-hidden="true">
      <span>Metric</span><span>Δ</span><span>95% CI</span><span>Bootstrap p</span>
      <span>Sign-flip p</span><span>MDE</span><span>TOST</span>
    </div>
    ${rows
      .map(
        (row) => `<div class="metric-row">
          <span class="metric-name">${esc(row.name)}</span>
          <span class="metric-cell" data-label="Δ"><span class="metric-value">${row.delta}</span></span>
          <span class="metric-cell" data-label="95% CI"><span class="metric-value">${row.ci}</span></span>
          <span class="metric-cell" data-label="Bootstrap p">
            <span class="metric-value">${row.p}</span>
            <span class="metric-flag ${row.reliable ? "is-reliable" : "is-unresolved"}">${row.reliable ? "reliable" : "not reliable"}</span>
          </span>
          <span class="metric-cell" data-label="Sign-flip p"><span class="metric-value">${row.flip}</span></span>
          <span class="metric-cell" data-label="MDE"><span class="metric-value">${row.mde}</span></span>
          <span class="metric-cell" data-label="TOST"><span class="metric-value">${row.tost}</span></span>
        </div>`,
      )
      .join("")}
  </div>`;
}

function deltaRow(task) {
  const passClass = (task.pass_delta ?? 0) < 0 ? "negative" : (task.pass_delta ?? 0) > 0 ? "positive" : "";
  const scoreClass = (task.score_delta ?? 0) < 0 ? "negative" : (task.score_delta ?? 0) > 0 ? "positive" : "";
  const statusLabel = task.status === "unchanged" ? "Unchanged" : task.status.charAt(0).toUpperCase() + task.status.slice(1);
  return `<div class="delta-row">
    <span class="delta-task-cell">
      <span class="delta-task">${esc(task.task_id)}</span>
      <span class="delta-context">${fmtPct(task.baseline_pass_rate)} → ${fmtPct(task.candidate_pass_rate)}</span>
    </span>
    <span class="num col-base">${fmtPct(task.baseline_pass_rate)}</span>
    <span class="num col-cand">${fmtPct(task.candidate_pass_rate)}</span>
    <span class="num delta-pass ${passClass}">${task.pass_delta === null || task.pass_delta === undefined ? "—" : signedPct(task.pass_delta)}</span>
    <span class="num delta-score ${scoreClass}">${task.score_delta === null || task.score_delta === undefined ? "—" : signed(task.score_delta)}</span>
    <span class="status status-${esc(task.status)}">${esc(statusLabel)}</span>
  </div>`;
}

function countItems(summary) {
  const entries = [
    ["regressed", summary.regressions],
    ["improved", summary.improvements],
    ["unchanged", summary.unchanged],
    ["added", summary.added],
    ["removed", summary.removed],
  ];
  return `<div class="count-row" aria-label="Task status counts">
    ${entries.map(([status, count]) => `<span class="count-item count-${status}"><b>${count}</b> ${status}</span>`).join("")}
  </div>`;
}

function forestPanel(comparison) {
  const paired = comparison.tasks
    .filter(
      (task) =>
        task.baseline_trials > 0 &&
        task.candidate_trials > 0 &&
        task.pass_delta !== null &&
        task.pass_delta !== undefined,
    )
    .map((task) => {
      const delta = Number(task.pass_delta) || 0;
      const ci =
        newcombeDifference(
          task.baseline_pass_rate,
          task.baseline_trials,
          task.candidate_pass_rate,
          task.candidate_trials,
        ) || [delta, delta];
      return { ...task, delta, low: ci[0], high: ci[1] };
    })
    .sort((a, b) => b.delta - a.delta);
  const excluded = (comparison.summary.added || 0) + (comparison.summary.removed || 0);
  const maxAbs = paired.reduce(
    (max, row) => Math.max(max, Math.abs(row.low), Math.abs(row.high), Math.abs(row.delta)),
    0.1,
  );
  const domain = Math.max(0.1, Math.ceil(maxAbs * 10) / 10);
  const pos = (value) => 50 + (Math.max(-domain, Math.min(domain, value)) / domain) * 46;
  const rows = paired
    .map((row) => {
      const status = row.status || "unchanged";
      const label = status.charAt(0).toUpperCase() + status.slice(1);
      const low = pos(row.low);
      const high = pos(row.high);
      const point = pos(row.delta);
      const estimated = row.high - row.low > 0.01;
      const ciText = estimated
        ? `Newcombe 95% CI ${signedPct(row.low)} to ${signedPct(row.high)}`
        : "Newcombe 95% CI not estimable (collapses at the boundary)";
      const aria = `${row.task_id}: pass-rate change ${signedPct(row.delta)}. ${ciText}. ${label}.`;
      return `<div class="forest-row">
        <span class="forest-task" title="${esc(row.task_id)}">${esc(row.task_id)}</span>
        <span class="forest-track">
          <span class="forest-zero-label" aria-hidden="true">0</span>
          <svg class="forest-mark ${status}" viewBox="0 0 100 24" preserveAspectRatio="none" role="img" aria-label="${esc(aria)}">
            <title>${esc(aria)}</title>
            <line class="forest-zero" x1="50" y1="2" x2="50" y2="22" vector-effect="non-scaling-stroke"></line>
            ${
              estimated
                ? `<line class="forest-whisker" x1="${low}" y1="12" x2="${high}" y2="12" vector-effect="non-scaling-stroke"></line>
                   <line class="forest-cap" x1="${low}" y1="7" x2="${low}" y2="17" vector-effect="non-scaling-stroke"></line>
                   <line class="forest-cap" x1="${high}" y1="7" x2="${high}" y2="17" vector-effect="non-scaling-stroke"></line>`
                : ""
            }
            <line class="forest-dot" x1="${point}" y1="12" x2="${point + 0.01}" y2="12" vector-effect="non-scaling-stroke"></line>
          </svg>
        </span>
        <span class="forest-delta ${status}">${signedPct(row.delta)}${
          estimated ? "" : `<span class="forest-unestimable">CI not estimable</span>`
        }</span>
        <span class="forest-ci-text">${estimated ? `95% CI ${signedPct(row.low)} – ${signedPct(row.high)}` : "95% CI not estimable"}</span>
        <span class="forest-status status-${status}">${label}</span>
      </div>`;
    })
    .join("");
  return `<section class="forest-panel" aria-labelledby="forest-title">
    <header class="panel-head">
      <div class="panel-title">
        <h2 id="forest-title">Per-task change</h2>
        <p>Pass-rate difference, candidate − baseline. Sorted by change.</p>
      </div>
      <span class="panel-meta">${paired.length} paired${excluded ? ` · ${excluded} unpaired excluded` : ""}</span>
    </header>
    <div class="forest-axis" aria-hidden="true">
      <span></span>
      <div class="forest-axis-track"><span>−${(domain * 100).toFixed(1)}pp</span><span>0</span><span>+${(domain * 100).toFixed(1)}pp</span></div>
      <span></span><span></span>
    </div>
    <div class="forest-rows" tabindex="0" role="region" aria-label="Per-task change plot rows">${
      rows ||
      `<p class="forest-empty">No tasks appear in both runs; there is no paired task evidence to plot.</p>`
    }</div>
    <div class="forest-legend">
      <span><i class="forest-key-dot" aria-hidden="true"></i>pass-rate change</span>
      <span><i class="forest-key-whisker" aria-hidden="true"></i>Newcombe 95% CI (trial counts)</span>
      <span>Zero is no change.</span>
      <span>Status = threshold crossing, not a significance test.</span>
    </div>
  </section>`;
}

function compareEmpty(summary = null) {
  const removed = summary ? summary.removed || 0 : 0;
  const added = summary ? summary.added || 0 : 0;
  const copy = summary
    ? "These two runs share no task IDs, so there is no paired evidence to compare. Choose two runs that executed the same tasks."
    : "Comparison needs two run artifacts. Run another evaluation, then return here.";
  return `<div class="compare-empty">
    <div class="compare-empty-mark" aria-hidden="true">${ICONS.compare}</div>
    <h2>${summary ? "No overlapping tasks" : "Two runs needed"}</h2>
    <p>${copy}</p>
    ${
      summary
        ? `<p class="compare-empty-meta">0 paired · ${removed} only in baseline · ${added} only in candidate</p>`
        : ""
    }
  </div>`;
}

function compareView() {
  if (state.error) {
    return `${pageHead("Compare", "Diff two runs task by task and separate change from noise.")}${errorBanner(state.error)}`;
  }
  if (!state.runs) return compareSkeleton();
  if (state.runs.length === 0) {
    return `${pageHead("Compare", "Diff two runs task by task and separate change from noise.")}${emptyView(
      "Nothing to compare yet",
      "Run an eval twice, then diff the two artifacts here.",
      false,
    )}`;
  }
  if (state.runs.length < 2) {
    return `${pageHead("Compare", "Diff two runs task by task and separate change from noise.")}${compareEmpty()}`;
  }
  const { baseline, candidate, threshold } = state.compareParams;
  const comparison = state.compare;
  const summary = comparison ? comparison.summary : null;
  const deltas = summary && summary.paired_tasks > 0 ? pairedDeltas(comparison) : null;
  const baselineRun = (state.runs || []).find((run) => run.run_id === baseline) || null;
  const candidateRun = (state.runs || []).find((run) => run.run_id === candidate) || null;
  const controls = `<div class="compare-controls">
    ${selectField("compare-baseline", "Baseline", state.runs, baseline)}
    <button class="btn btn-secondary compare-swap" type="button" data-action="compare-swap" aria-label="Swap baseline and candidate">
      ${ICONS.arrow}<span>Swap</span>
    </button>
    ${selectField("compare-candidate", "Candidate", state.runs, candidate)}
    <div class="select-field threshold-field">
      <label for="compare-threshold">Regression threshold</label>
      <input id="compare-threshold" data-compare-control type="number" min="0" max="1" step="0.01" value="${esc(threshold)}" aria-label="Regression threshold" />
    </div>
  </div>`;
  return `${pageHead(
    "Compare",
    `<span>${state.runs.length} artifacts available</span><span class="sep">·</span><span>paired task evidence, not just totals</span>`,
  )}
  ${controls}
  ${
    summary && summary.paired_tasks === 0
      ? compareEmpty(summary)
      : summary
        ? `<div class="compare-main">
             ${forestPanel(comparison)}
             ${verdictView(summary, deltas, baselineRun, candidateRun)}
           </div>
          ${evidenceView(summary, deltas)}
          ${countItems(summary)}
          <p class="threshold-note">Task status is a threshold crossing: pass rate or mean score moved beyond the configured regression threshold. It is not a significance test.</p>
          <div class="delta-table" aria-label="Per-task comparison">
            <div class="delta-row head">
              <span>Task</span><span class="num col-base">Baseline</span><span class="num col-cand">Candidate</span>
              <span class="num">Δ pass</span><span class="num">Δ score</span><span>Status</span>
            </div>
            ${comparison.tasks.map(deltaRow).join("") || `<div class="no-match"><p>No tasks in either run.</p></div>`}
          </div>`
        : skeletonLines(5)
  }`;
}

// ---------------------------------------------------------------- palette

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
      label: `${run.suite_name} · ${shortAgent(run.agent)}`,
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
  return `<ul class="palette-list" id="palette-list" aria-label="Commands">
    ${
      items.length
        ? items
            .map(
              (command, index) =>
                `<li><button class="palette-item${index === state.palette.index ? " active" : ""}" type="button" data-palette="${index}">
                  <span class="palette-label">${esc(command.label)}</span><span class="palette-hint">${esc(command.hint)}</span>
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
    <div class="palette" role="dialog" aria-modal="true" aria-labelledby="palette-title">
      <h2 id="palette-title" class="sr-only">Command palette</h2>
      <div class="palette-search">
        ${ICONS.search}
        <input id="palette-input" type="text" placeholder="Jump to a run or view…" value="${esc(state.palette.query)}" autocomplete="off" spellcheck="false" aria-label="Search commands and runs" aria-controls="palette-list" />
        <kbd>esc</kbd>
      </div>
      ${paletteListHtml()}
      <div class="palette-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>↵</kbd> open</span><span class="palette-key">Ctrl K</span></div>
    </div>
  </div>`;
}

// ---------------------------------------------------------------- shared states

function errorBanner(message) {
  return `<div class="banner" role="alert">${ICONS.alert}<span>${esc(message)}</span><button class="btn btn-secondary btn-small" type="button" data-action="retry">Retry</button></div>`;
}

function emptyView(
  title = "No run artifacts yet",
  body = "Run an evaluation and its artifact appears here automatically. Every file under .tracegrade/runs is read in place.",
  commands = true,
) {
  return `<div class="empty">
    <div class="empty-mark">${ICONS.terminal}</div>
    <h2>${esc(title)}</h2>
    <p>${esc(body)}</p>
    ${
      commands
        ? `<pre class="command"><span class="command-line"><span class="prompt">$</span> tracegrade init</span>
<span class="command-line"><span class="prompt">$</span> tracegrade run tasks.jsonl --agent agent:my_agent</span></pre>`
        : ""
    }
  </div>`;
}

function skeletonLines(count = 4) {
  return Array.from({ length: count }, () => `<div class="skeleton-row"></div>`).join("");
}

function runsSkeleton() {
  return `${pageHead("Runs", `<span class="skeleton-text">Reading run artifacts…</span>`)}
  ${mobileSortBar()}
  <div class="run-table runs-table" aria-busy="true" aria-label="Loading runs">
    <div class="run-row head">
      <span class="cell compare-cell" aria-hidden="true"></span>
      <span class="cell">Run</span><span class="cell">Suite</span><span class="cell">Agent</span>
      <span class="cell">Model</span><span class="cell">Pass rate / 95% CI</span>
      <span class="cell head-num">Cost / pass</span><span class="cell head-num">Trials</span><span class="cell head-num">Date</span>
    </div>
    ${Array.from(
      { length: 6 },
      () => `<div class="run-row skeleton-row-table">
        <span class="cell compare-cell"></span>
        <span class="cell"><span class="skeleton-dot"></span><span class="skeleton-stack"><span class="skeleton-bar w-60"></span><span class="skeleton-bar w-40"></span></span></span>
        <span class="cell"><span class="skeleton-chip"></span></span>
        <span class="cell"><span class="skeleton-bar w-60"></span></span>
        <span class="cell"><span class="skeleton-bar w-50"></span></span>
        <span class="cell"><span class="skeleton-bar w-70"></span></span>
        <span class="cell"><span class="skeleton-bar w-50 push-right"></span></span>
        <span class="cell"><span class="skeleton-bar w-30 push-right"></span></span>
        <span class="cell"><span class="skeleton-bar w-50 push-right"></span></span>
      </div>`,
    ).join("")}
  </div>`;
}

function leaderboardSkeleton() {
  return `${pageHead("Leaderboard", `<span class="skeleton-text">Aggregating agents…</span>`)}
  <div class="leaderboard-groups" aria-busy="true" aria-label="Loading leaderboard">
    <div class="run-table leaderboard-table">
      <div class="run-row head">
        <span class="cell">Agent</span><span class="cell">Model</span><span class="cell head-num">Runs</span>
        <span class="cell">Pooled pass rate / 95% CI</span><span class="cell head-num">Trials (n)</span><span class="cell head-num">Latest artifact</span>
      </div>
      ${Array.from({ length: 5 }, () => `<div class="run-row skeleton-row-table"><span class="cell"><span class="skeleton-stack"><span class="skeleton-bar w-60"></span><span class="skeleton-bar w-40"></span></span></span><span class="cell"><span class="skeleton-bar w-60"></span></span><span class="cell"><span class="skeleton-bar w-30 push-right"></span></span><span class="cell"><span class="skeleton-bar w-70"></span></span><span class="cell"><span class="skeleton-bar w-30 push-right"></span></span><span class="cell"><span class="skeleton-bar w-50 push-right"></span></span></div>`).join("")}
    </div>
  </div>`;
}

function runSkeleton() {
  return `${pageHead("Run detail", `<span class="skeleton-text">Reading run artifact…</span>`)}
  <div class="run-hero skeleton-hero" aria-busy="true" aria-label="Loading run summary">
    <div class="hero-reading"><span class="skeleton-bar w-30"></span><span class="skeleton-number"></span><span class="skeleton-bar w-50"></span></div>
    <div class="hero-evidence"><span class="skeleton-bar w-80"></span><span class="skeleton-rail"></span></div>
  </div>
  <div class="signal-panel skeleton-panel" aria-hidden="true">${skeletonLines(2)}</div>`;
}

function compareSkeleton() {
  return `${pageHead("Compare", `<span class="skeleton-text">Pairing tasks…</span>`)}
  <div class="compare-controls"><span class="skeleton-bar w-240"></span><span class="skeleton-bar w-240"></span></div>
  <div class="skeleton-verdict"></div>
  ${skeletonLines(5)}`;
}

// ---------------------------------------------------------------- login / shell

function loginView() {
  return `<main class="gate">
    <div class="gate-top">
      <a class="gate-brand" href="#/runs" aria-label="Tracegrade home">${ICONS.logo}<span>tracegrade</span></a>
      <span class="gate-topmeta">Local viewer · password protected</span>
    </div>
    <div class="gate-panel">
      <h1>Open the viewer</h1>
      <p class="gate-sub">Read local run artifacts, signals, slices, and traces.</p>
      <form data-form="login" novalidate>
        ${state.loginError ? `<p class="gate-error" role="alert">${esc(state.loginError)}</p>` : ""}
        <div class="field">
          <label for="password">Password</label>
          <input id="password" name="password" type="password" autocomplete="current-password" autofocus required />
        </div>
        <button class="btn btn-primary gate-submit" type="submit">Unlock viewer</button>
      </form>
      <p class="gate-hint">The password is printed in the terminal running <code>tracegrade serve</code>.</p>
    </div>
    <p class="gate-foot">Served locally · no data leaves this machine</p>
  </main>`;
}

function navItem(href, label, active, count) {
  return `<a class="nav-item${active ? " active" : ""}" href="${href}"${active ? ' aria-current="page"' : ""}>${label}${count !== undefined ? `<span class="nav-count">${count}</span>` : ""}</a>`;
}

function shellView() {
  const view = parseHash();
  const isCompare = view.name === "compare";
  const isLeaderboard = view.name === "leaderboard";
  const runCount = state.runs ? state.runs.length : "";
  const agentCount = state.leaderboard ? state.leaderboard.length : "";
  return `<a class="skip-link" href="#main">Skip to content</a>
  <header class="appbar">
    <div class="appbar-inner">
      <a class="brand" href="#/runs" aria-label="Tracegrade home">${ICONS.logo}<span>tracegrade</span></a>
      <nav class="appnav" aria-label="Primary">
        ${navItem("#/runs", "Runs", !isCompare && !isLeaderboard, runCount)}
        ${navItem("#/leaderboard", "Leaderboard", isLeaderboard, agentCount)}
        ${navItem("#/compare", "Compare", isCompare)}
      </nav>
      ${view.name === "run" || view.name === "task" ? `<nav class="crumbs" aria-label="Breadcrumb">${crumbs(view)}</nav>` : ""}
      <div class="appbar-tools">
        <span class="local-status" title="Served from localhost. Nothing leaves this machine." aria-label="Local viewer"><span class="status-dot pass" aria-hidden="true"></span><span class="local-label">Local viewer</span><span class="local-short">Local</span></span>
        <button class="keyhint" type="button" data-action="palette-open" aria-label="Open command palette" aria-keyshortcuts="Control+K Meta+K"><kbd>Ctrl</kbd><kbd>K</kbd></button>
        <a class="docs-link" href="https://github.com/Mraghuvaran/tracegrade" target="_blank" rel="noreferrer">Docs${ICONS.external}</a>
        <button class="signout" type="button" data-action="logout" aria-label="Sign out" title="Sign out">${ICONS.logout}<span>Sign out</span></button>
      </div>
    </div>
  </header>
  <main class="main" id="main" tabindex="-1"><div class="content">${contentView(view)}</div></main>`;
}

function crumbs(view) {
  if (view.name === "run") {
    return `<a href="#/runs">Artifacts</a><span class="sep">/</span><span class="current">${esc(view.runId)}</span>`;
  }
  if (view.name === "task") {
    return `<a href="#/runs">Artifacts</a><span class="sep">/</span><a href="#/runs/${encodeURIComponent(view.runId)}">${esc(view.runId)}</a><span class="sep">/</span><span class="current">${esc(view.taskId)}</span>`;
  }
  if (view.name === "compare") return `<a href="#/runs">Artifacts</a><span class="sep">/</span><span class="current">Compare</span>`;
  if (view.name === "leaderboard") return `<a href="#/runs">Artifacts</a><span class="sep">/</span><span class="current">Leaderboard</span>`;
  return `<span class="current">Artifacts</span>`;
}

function contentView(view) {
  if (view.name === "runs") return runsView();
  if (view.name === "leaderboard") return leaderboardView();
  if (view.name === "run" || view.name === "task") return runView();
  if (view.name === "compare") return compareView();
  return runsView();
}

async function refreshAll() {
  state.runs = null;
  state.leaderboard = null;
  state.run = null;
  state.insights = null;
  state.task = null;
  state.compare = null;
  state.runFacts = {};
  state.taskDetails = {};
  state.matrixRunId = null;
  await route();
}

async function signOut() {
  try {
    await api("/api/logout", { method: "POST" });
  } catch {
    /* already signed out */
  }
  forgetSession();
  state.runs = null;
  state.leaderboard = null;
  state.run = null;
  state.insights = null;
  state.tasks = [];
  state.task = null;
  state.compare = null;
  state.runFacts = {};
  state.taskDetails = {};
  state.matrixRunId = null;
  state.authRequired = true;
  render();
}

// ---------------------------------------------------------------- render

function renderedTitle(view) {
  if (view.name === "run" && state.run) return `${state.run.suite_name} · Tracegrade`;
  if (view.name === "task" && state.task) return `${state.task.task_id} · Tracegrade`;
  if (view.name === "compare") return "Compare · Tracegrade";
  if (view.name === "leaderboard") return "Leaderboard · Tracegrade";
  return "Runs · Tracegrade";
}

function render() {
  const app = document.getElementById("app");
  if (state.authRequired) {
    app.innerHTML = loginView();
    document.body.classList.remove("trace-open");
    document.title = "Sign in · Tracegrade";
    return;
  }
  app.innerHTML = shellView() + paletteView();
  const view = parseHash();
  document.title = renderedTitle(view);
  document.body.classList.toggle("trace-open", view.name === "task");
  if (state.palette.open) {
    const input = document.getElementById("palette-input");
    if (input && document.activeElement !== input) {
      input.focus();
      input.setSelectionRange(input.value.length, input.value.length);
    }
  }
}

function closePalette() {
  state.palette = { open: false, query: "", index: 0 };
  render();
  const trigger = document.querySelector('[data-action="palette-open"]');
  if (trigger) trigger.focus();
}

function toast(message, bad = false) {
  document.querySelectorAll(".toast").forEach((node) => node.remove());
  const node = document.createElement("div");
  node.className = `toast${bad ? " bad" : ""}`;
  node.setAttribute("role", "status");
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
      state.sort = { key, dir: ["run", "suite", "agent", "model"].includes(key) ? "asc" : "desc" };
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

  const leaderboardChip = event.target.closest("[data-leaderboard-suite]");
  if (leaderboardChip) {
    state.leaderboardSuite = leaderboardChip.dataset.leaderboardSuite;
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
  if (action === "palette-open") {
    state.palette = { open: true, query: "", index: 0 };
    render();
    return;
  }
  if (action === "palette-close" && event.target === trigger) {
    closePalette();
    return;
  }
  if (action === "refresh") {
    await refreshAll();
    return;
  }
  if (action === "retry") {
    await route();
    return;
  }
  if (action === "logout") {
    await signOut();
    return;
  }
  if (action === "clear-filters") {
    state.filter = "";
    state.suite = "all";
    render();
    const search = document.getElementById("run-search");
    if (search) search.focus();
    return;
  }
  if (action === "toggle-sort-dir") {
    state.sort.dir = state.sort.dir === "asc" ? "desc" : "asc";
    render();
    return;
  }
  if (action === "compare-swap") {
    const baseline = state.compareParams.baseline;
    const candidate = state.compareParams.candidate;
    const query = new URLSearchParams({ baseline: candidate, candidate: baseline, threshold: state.compareParams.threshold });
    window.location.hash = `#/compare?${query.toString()}`;
    return;
  }
  if (action === "compare-clear") {
    state.compareSelection = [];
    render();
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
    rememberSession();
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
  if (event.target.matches("[data-compare-select]")) {
    const runId = event.target.dataset.compareSelect;
    const next = state.compareSelection.filter((id) => id !== runId);
    if (event.target.checked) next.push(runId);
    state.compareSelection = next.slice(-2);
    render();
    const box = document.querySelector(`[data-compare-select="${CSS.escape(runId)}"]`);
    if (box) box.focus();
    return;
  }
  if (event.target.matches("[data-slice-key]")) {
    const view = parseHash();
    const key = event.target.value;
    if (view.runId) {
      state.slices = null;
      loadSlices(view.runId, key).then(() => render());
    }
    return;
  }
  if (event.target.matches("[data-mobile-sort]")) {
    const key = event.target.value;
    state.sort = { key, dir: ["run", "suite", "agent", "model"].includes(key) ? "asc" : "desc" };
    render();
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
    if (paletteOpen) {
      closePalette();
    } else {
      state.palette = { open: true, query: "", index: 0 };
      render();
    }
    return;
  }
  if (paletteOpen) {
    const items = paletteMatches();
    if (event.key === "Escape") {
      event.preventDefault();
      closePalette();
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!items.length) return;
      const step = event.key === "ArrowDown" ? 1 : -1;
      state.palette.index = (state.palette.index + step + items.length) % items.length;
      const list = document.querySelector(".palette-list");
      if (list) list.outerHTML = paletteListHtml();
      const active = document.querySelector(".palette-item.active");
      if (active) active.scrollIntoView({ block: "nearest" });
      return;
    }
    if (event.key === "Tab") {
      // The palette owns focus while open; do not leak into the obscured page.
      const focusables = document.querySelectorAll(".palette input, .palette button");
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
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

state.authRequired = !hasSessionFlag();
render();
if (!state.authRequired) {
  refreshRuns()
    .then(() => route())
    .catch((error) => {
      if (error instanceof ApiError && error.status === 401) {
        state.authRequired = true;
        forgetSession();
      } else {
        state.error = error.message || "Could not read run artifacts";
      }
      render();
    });
}


