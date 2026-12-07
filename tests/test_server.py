import json
import threading
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

import pytest

from tracegrade import GradeResult, RunResult, TaskResult
from tracegrade.server import Auth, create_server
from tracegrade.storage import save_run


def make_run(run_id: str = "run-abc") -> RunResult:
    return RunResult(
        run_id=run_id,
        suite_name="demo",
        agent="agent:fn",
        started_at="2026-01-01T00:00:00+00:00",
        duration_s=0.1,
        results=[TaskResult(task_id="t1", grades=[GradeResult("g", 1.0, True, "fine")])],
    )


@pytest.fixture()
def viewer(tmp_path):
    save_run(make_run(), tmp_path / "run.json")
    server, password = create_server(port=0, runs_dir=tmp_path, password="secret")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    yield base, password
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)


def new_opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))


def call(opener, url, data=None, method=None):
    headers = {"Content-Type": "application/json"} if data else {}
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with opener.open(request, timeout=10) as response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else {}
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        return exc.code, json.loads(payload) if payload else {}


def login(opener, base, password):
    return call(opener, f"{base}/api/login", json.dumps({"password": password}).encode(), "POST")


def test_health_is_public(viewer):
    base, _password = viewer
    status, payload = call(new_opener(), f"{base}/api/health")
    assert status == 200
    assert payload["status"] == "ok"
    assert payload["auth_required"] is True


def test_api_requires_login(viewer):
    base, _password = viewer
    status, payload = call(new_opener(), f"{base}/api/runs")
    assert status == 401
    assert payload["error"] == "unauthorized"


def test_login_and_full_api_flow(viewer):
    base, password = viewer
    opener = new_opener()

    status, _ = login(opener, base, "wrong")
    assert status == 401

    status, payload = login(opener, base, password)
    assert status == 200
    assert payload["ok"] is True

    status, data = call(opener, f"{base}/api/runs")
    assert status == 200
    assert [run["run_id"] for run in data["runs"]] == ["run-abc"]

    status, detail = call(opener, f"{base}/api/runs/run-abc")
    assert status == 200
    assert detail["run"]["suite_name"] == "demo"
    assert detail["tasks"][0]["task_id"] == "t1"

    status, task = call(opener, f"{base}/api/runs/run-abc/tasks/t1")
    assert status == 200
    assert task["aggregate"]["pass_rate"] == 1.0
    assert len(task["attempts"]) == 1
    assert task["attempts"][0]["grades"][0]["rationale"] == "fine"

    status, comparison = call(
        opener, f"{base}/api/compare?baseline=run-abc&candidate=run-abc"
    )
    assert status == 200
    assert comparison["summary"]["regressions"] == 0

    status, _ = call(opener, f"{base}/api/logout", b"{}", "POST")
    assert status == 200
    status, _ = call(opener, f"{base}/api/runs")
    assert status == 401


def test_api_errors(viewer):
    base, password = viewer
    opener = new_opener()
    login(opener, base, password)
    status, _ = call(opener, f"{base}/api/runs/nope")
    assert status == 404
    status, _ = call(opener, f"{base}/api/runs/run-abc/tasks/nope")
    assert status == 404
    status, _ = call(opener, f"{base}/api/compare")
    assert status == 400
    status, _ = call(opener, f"{base}/api/nothing")
    assert status == 404


def test_leaderboard_api(tmp_path):
    save_run(make_run("run-a"), tmp_path / "a.json")
    weak = make_run("run-b")
    weak.agent = "agent:other"
    weak.results = [TaskResult(task_id="t1", grades=[GradeResult("g", 0.0, False, "bad")])]
    save_run(weak, tmp_path / "b.json")
    strong = make_run("run-c")
    strong.results = [
        TaskResult(task_id="t1", grades=[GradeResult("g", 1.0, True, "good")]),
        TaskResult(task_id="t2", grades=[GradeResult("g", 1.0, True, "good")]),
    ]
    save_run(strong, tmp_path / "c.json")

    server, password = create_server(port=0, runs_dir=tmp_path, password="secret")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        opener = new_opener()
        status, _ = call(opener, f"{base}/api/leaderboard")
        assert status == 401

        login(opener, base, password)
        status, data = call(opener, f"{base}/api/leaderboard")
        assert status == 200
        board = data["leaderboard"]
        assert [entry["agent"] for entry in board] == ["agent:fn", "agent:other"]
        assert board[0]["runs"] == 2
        assert board[0]["pass_rate_mean"] == 1.0
        assert board[0]["pass_rate_best"] == 1.0
        assert board[0]["latest_run_id"] in {"run-a", "run-c"}
        assert board[0]["suites"] == ["demo"]
        assert board[1]["pass_rate_mean"] == 0.0
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_static_index_and_traversal(viewer):
    base, _password = viewer
    with urllib.request.urlopen(f"{base}/", timeout=10) as response:
        assert response.status == 200
        assert b"<!doctype html>" in response.read()
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        urllib.request.urlopen(f"{base}/..%2fpyproject.toml", timeout=10)
    assert excinfo.value.code == 404


def test_auth_sessions_and_lockout():
    auth = Auth("pw")
    token = auth.issue_session()
    assert auth.verify_session(token)
    assert not auth.verify_session(token + "x")
    assert not auth.verify_session("garbage")
    assert not auth.verify_session(None)

    for _ in range(5):
        assert not auth.check("wrong")
    assert auth.locked_for() > 0
    assert not auth.check("pw")  # locked even for the right password
