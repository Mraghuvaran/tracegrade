"""Local web viewer for run artifacts: ``tracegrade serve``.

A dependency-free (stdlib only) HTTP server that serves a single-page UI and a
small JSON API over the run files in ``.tracegrade/runs``.

Security model for a local tool:
  - binds to 127.0.0.1 by default;
  - password login (generated per start, or ``--password`` / ``TRACEGRADE_PASSWORD``);
  - HMAC-signed, HttpOnly, SameSite=Strict session cookie;
  - constant-time password comparison and a small lockout after failed attempts;
  - path-traversal-safe static file serving with a strict Content-Security-Policy.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__
from .compare import compare_runs
from .insights import run_insights
from .slices import metadata_keys, stratified_summary
from .storage import DEFAULT_RUNS_DIR, list_runs, load_run

SESSION_COOKIE = "tracegrade_session"
SESSION_TTL_S = 7 * 24 * 60 * 60
LOGIN_MAX_FAILURES = 5
LOGIN_LOCKOUT_S = 30
MAX_BODY_BYTES = 64 * 1024
WEB_DIR = Path(__file__).parent / "web"

STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
    ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; "
        "script-src 'self'; font-src 'self'; connect-src 'self'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
}


class Auth:
    """Password check, signed sessions, and a small login lockout."""

    def __init__(self, password: str):
        if not password:
            raise ValueError("password must not be empty")
        self._password = password
        self._secret = secrets.token_bytes(32)
        self._lock = threading.Lock()
        self._failures = 0
        self._locked_until = 0.0

    def locked_for(self) -> float:
        with self._lock:
            return max(0.0, self._locked_until - time.time())

    def check(self, password: str) -> bool:
        with self._lock:
            if time.time() < self._locked_until:
                return False
        # Compare outside the lock; hash both sides so lengths do not leak.
        expected = hashlib.sha256(self._password.encode()).digest()
        given = hashlib.sha256(str(password or "").encode()).digest()
        ok = hmac.compare_digest(expected, given)
        with self._lock:
            if ok:
                self._failures = 0
                self._locked_until = 0.0
            else:
                self._failures += 1
                if self._failures >= LOGIN_MAX_FAILURES:
                    self._locked_until = time.time() + LOGIN_LOCKOUT_S
                    self._failures = 0
        return ok

    def issue_session(self) -> str:
        expires = int(time.time()) + SESSION_TTL_S
        payload = f"v1:{expires}"
        signature = hmac.new(self._secret, payload.encode(), hashlib.sha256).hexdigest()
        return f"{payload}:{signature}"

    def verify_session(self, token: str | None) -> bool:
        if not token:
            return False
        try:
            version, expires, signature = token.split(":", 2)
            expires_at = int(expires)
        except (ValueError, AttributeError):
            return False
        if version != "v1" or expires_at < time.time():
            return False
        payload = f"{version}:{expires}"
        expected = hmac.new(self._secret, payload.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(signature, expected)


class RunStore:
    """Run artifacts on disk, cached by mtime."""

    def __init__(self, directory: str | Path):
        self.directory = Path(directory)
        self._cache: dict[Path, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def _load(self, path: Path):
        stat = path.stat()
        with self._lock:
            cached = self._cache.get(path)
            if cached and cached[0] == stat.st_mtime:
                return cached[1]
        run = load_run(path)
        with self._lock:
            self._cache[path] = (stat.st_mtime, run)
        return run

    def all(self) -> list[Any]:
        runs = []
        for path in list_runs(self.directory):
            try:
                runs.append(self._load(path))
            except (OSError, ValueError):
                continue  # a half-written or foreign JSON file should not break the viewer
        return runs

    def get(self, run_id: str):
        for run in self.all():
            if run.run_id == run_id:
                return run
        return None


def _run_summary(run: Any) -> dict[str, Any]:
    summary = run.summary()
    return {
        "run_id": run.run_id,
        "suite_name": run.suite_name,
        "agent": run.agent,
        "started_at": run.started_at,
        "duration_s": run.duration_s,
        "tasks": summary["tasks"],
        "trials": summary["trials"],
        "pass_rate": summary["pass_rate"],
        "pass_hat_k": summary["pass_hat_k"],
        "mean_score": summary["mean_score"],
        "error_rate": summary["error_rate"],
        "latency_p95_s": summary["latency_p95_s"],
        "total_tokens": summary["total_tokens"],
        "metadata": run.metadata,
    }


def _leaderboard(runs: list[Any]) -> list[dict[str, Any]]:
    """Aggregate every run by agent into a sorted leaderboard."""
    groups: dict[str, dict[str, Any]] = {}
    for run in runs:
        entry = groups.setdefault(
            run.agent,
            {
                "agent": run.agent,
                "runs": 0,
                "suites": set(),
                "pass_rates": [],
                "mean_scores": [],
                "latest_started_at": "",
                "latest_run_id": "",
                "tasks": 0,
                "trials": 0,
                "total_tokens": 0,
            },
        )
        entry["runs"] += 1
        entry["suites"].add(run.suite_name)
        entry["pass_rates"].append(run.pass_rate)
        entry["mean_scores"].append(run.mean_score)
        entry["tasks"] = max(entry["tasks"], run.task_count)
        entry["trials"] += run.trial_count
        entry["total_tokens"] += run.total_tokens
        if run.started_at >= entry["latest_started_at"]:
            entry["latest_started_at"] = run.started_at
            entry["latest_run_id"] = run.run_id

    leaderboard: list[dict[str, Any]] = []
    for entry in groups.values():
        rates = entry.pop("pass_rates")
        scores = entry.pop("mean_scores")
        entry["pass_rate_mean"] = sum(rates) / len(rates)
        entry["pass_rate_best"] = max(rates)
        entry["mean_score"] = sum(scores) / len(scores)
        entry["suites"] = sorted(entry["suites"])
        leaderboard.append(entry)
    leaderboard.sort(key=lambda item: (item["pass_rate_mean"], item["mean_score"]), reverse=True)
    return leaderboard


class ViewerHTTPServer(ThreadingHTTPServer):
    """HTTP server that ignores clients hanging up (tabs, prefetch, screenshots)."""

    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class ViewerHandler(BaseHTTPRequestHandler):
    """Request handler bound to one Auth and one RunStore via class attributes."""

    server_version = f"Tracegrade/{__version__}"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    auth: Auth
    store: RunStore

    # -- plumbing ---------------------------------------------------------- #

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Stay quiet: this is a local tool, not a production access log."""
        return

    def _send(
        self,
        status: int,
        body: bytes = b"",
        content_type: str = "application/json; charset=utf-8",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _json(self, payload: Any, status: int = 200, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        self._send(status, body, extra_headers=extra_headers)

    def _error(self, status: int, message: str, extra_headers: dict[str, str] | None = None) -> None:
        self._json({"error": message}, status, extra_headers)

    def _session_token(self) -> str | None:
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        cookie = SimpleCookie()
        try:
            cookie.load(raw)
        except Exception:  # noqa: BLE001
            return None
        morsel = cookie.get(SESSION_COOKIE)
        return morsel.value if morsel else None

    def _authenticated(self) -> bool:
        return self.auth.verify_session(self._session_token())

    def _read_json(self) -> dict[str, Any]:
        length_header = self.headers.get("Content-Length")
        try:
            length = int(length_header or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise ValueError("request body too large")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8") or "{}")
        return data if isinstance(data, dict) else {}

    # -- routing ----------------------------------------------------------- #

    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def _handle(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path.startswith("/api/"):
            self._handle_api(method, path, query)
        elif method == "GET":
            self._serve_static(path)
        else:
            self._error(HTTPStatus.METHOD_NOT_ALLOWED, "method not allowed")

    # -- API --------------------------------------------------------------- #

    def _handle_api(self, method: str, path: str, query: dict[str, list[str]]) -> None:
        if path == "/api/health" and method == "GET":
            self._json({"status": "ok", "version": __version__, "auth_required": True})
            return
        if path == "/api/login" and method == "POST":
            self._login()
            return
        if path == "/api/logout" and method == "POST":
            self._json(
                {"ok": True},
                extra_headers={
                    "Set-Cookie": f"{SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"
                },
            )
            return

        if not self._authenticated():
            self._error(HTTPStatus.UNAUTHORIZED, "unauthorized")
            return

        if path == "/api/runs" and method == "GET":
            runs = [_run_summary(run) for run in self.store.all()]
            self._json({"runs": runs})
            return
        if path == "/api/leaderboard" and method == "GET":
            self._json({"leaderboard": _leaderboard(self.store.all())})
            return
        if path.startswith("/api/runs/") and method == "GET":
            self._handle_run_api(path, query)
            return
        if path == "/api/compare" and method == "GET":
            self._compare(query)
            return
        self._error(HTTPStatus.NOT_FOUND, "not found")

    def _login(self) -> None:
        locked = self.auth.locked_for()
        if locked > 0:
            self._error(
                HTTPStatus.TOO_MANY_REQUESTS,
                f"too many attempts; try again in {int(locked) + 1}s",
                {"Retry-After": str(int(locked) + 1)},
            )
            return
        try:
            data = self._read_json()
        except (ValueError, json.JSONDecodeError):
            self._error(HTTPStatus.BAD_REQUEST, "invalid JSON body")
            return
        if not self.auth.check(str(data.get("password", ""))):
            self._error(HTTPStatus.UNAUTHORIZED, "invalid password")
            return
        token = self.auth.issue_session()
        self._json(
            {"ok": True},
            extra_headers={
                "Set-Cookie": (
                    f"{SESSION_COOKIE}={token}; Path=/; Max-Age={SESSION_TTL_S}; "
                    "HttpOnly; SameSite=Strict"
                )
            },
        )

    def _handle_run_api(self, path: str, query: dict[str, list[str]]) -> None:
        parts = [unquote(part) for part in path.split("/") if part]
        # ["api", "runs", run_id] or ["api", "runs", run_id, "tasks", task_id]
        run = self.store.get(parts[2]) if len(parts) >= 3 else None
        if run is None:
            self._error(HTTPStatus.NOT_FOUND, f"run {parts[2] if len(parts) >= 3 else '?'} not found")
            return
        if len(parts) == 3:
            self._json(
                {
                    "run": {
                        **_run_summary(run),
                        "config": run.config,
                        "metadata": run.metadata,
                        "summary": run.summary(),
                    },
                    "tasks": [agg.to_dict() for agg in run.task_aggregates().values()],
                }
            )
            return
        if len(parts) == 4 and parts[3] == "insights":
            self._json(run_insights(run))
            return
        if len(parts) == 4 and parts[3] == "slices":
            keys = metadata_keys(run)
            if not keys:
                self._error(
                    HTTPStatus.NOT_FOUND,
                    "this run has no task metadata; tag tasks to slice them",
                )
                return
            key = (query.get("by") or keys[:1])[0]
            if key not in keys:
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    f"unknown slice key {key!r}; available: {', '.join(keys)}",
                )
                return
            try:
                payload = stratified_summary(run, key)
            except ValueError as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))
                return
            payload["keys"] = keys
            self._json(payload)
            return
        if len(parts) == 5 and parts[3] == "tasks":
            task_id = parts[4]
            aggregate = run.task_aggregates().get(task_id)
            if aggregate is None:
                self._error(HTTPStatus.NOT_FOUND, f"task {task_id!r} not found in run {run.run_id}")
                return
            attempts = [result for result in run.results if result.task_id == task_id]
            self._json(
                {
                    "task_id": task_id,
                    "aggregate": aggregate.to_dict(),
                    "attempts": [attempt.to_dict() for attempt in attempts],
                }
            )
            return
        self._error(HTTPStatus.NOT_FOUND, "not found")

    def _compare(self, query: dict[str, list[str]]) -> None:
        baseline_id = (query.get("baseline") or [""])[0]
        candidate_id = (query.get("candidate") or [""])[0]
        try:
            threshold = float((query.get("threshold") or ["0"])[0])
        except ValueError:
            self._error(HTTPStatus.BAD_REQUEST, "threshold must be a number")
            return
        if not baseline_id or not candidate_id:
            self._error(HTTPStatus.BAD_REQUEST, "baseline and candidate run ids are required")
            return
        baseline = self.store.get(baseline_id)
        candidate = self.store.get(candidate_id)
        if baseline is None or candidate is None:
            missing = baseline_id if baseline is None else candidate_id
            self._error(HTTPStatus.NOT_FOUND, f"run {missing!r} not found")
            return
        try:
            comparison = compare_runs(baseline, candidate, threshold=threshold)
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, str(exc))
            return
        self._json(comparison.to_dict())

    # -- static files ------------------------------------------------------ #

    def _serve_static(self, path: str) -> None:
        relative = unquote(path).lstrip("/") or "index.html"
        if relative.endswith("/"):
            relative += "index.html"
        root = WEB_DIR.resolve()
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            self._error(HTTPStatus.NOT_FOUND, "not found")
            return
        if candidate.is_dir():
            candidate = candidate / "index.html"
        # SPA fallback: extensionless unknown paths get index.html.
        if not candidate.is_file() and not Path(relative).suffix:
            candidate = root / "index.html"
        if not candidate.is_file():
            self._error(HTTPStatus.NOT_FOUND, "not found")
            return
        content_type = STATIC_TYPES.get(
            candidate.suffix.lower(), mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        )
        if candidate.suffix.lower() == ".html":
            cache = "no-cache"
        else:
            cache = "no-cache"
        self._send(
            HTTPStatus.OK,
            candidate.read_bytes(),
            content_type=content_type,
            extra_headers={"Cache-Control": cache},
        )


def create_server(
    host: str = "127.0.0.1",
    port: int = 8321,
    runs_dir: str | Path = DEFAULT_RUNS_DIR,
    password: str | None = None,
) -> tuple[ThreadingHTTPServer, str]:
    """Create the viewer server. Returns ``(server, password)``.

    Pass ``port=0`` to let the OS choose a free port (useful in tests).
    """
    password = password or os.environ.get("TRACEGRADE_PASSWORD") or secrets.token_urlsafe(9)
    auth = Auth(password)
    store = RunStore(runs_dir)

    handler = type(
        "BoundViewerHandler",
        (ViewerHandler,),
        {"auth": auth, "store": store},
    )
    server = ViewerHTTPServer((host, int(port)), handler)
    return server, password


def serve(
    host: str = "127.0.0.1",
    port: int = 8321,
    runs_dir: str | Path = DEFAULT_RUNS_DIR,
    password: str | None = None,
    open_browser: bool = False,
) -> None:
    """Run the viewer until interrupted."""
    server, password = create_server(host, port, runs_dir, password)
    actual_host, actual_port = server.server_address[:2]
    url = f"http://{actual_host}:{actual_port}"
    print(f"Tracegrade viewer running at {url}")
    print(f"Runs directory: {Path(runs_dir).resolve()}")
    print(f"Login password: {password}")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        print("Warning: bound to a non-loopback address; only use this on a trusted network.")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping viewer.")
    finally:
        server.server_close()
