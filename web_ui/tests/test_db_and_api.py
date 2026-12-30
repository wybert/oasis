"""Integration tests for OASIS Web UI backend APIs and live demo runs."""

from __future__ import annotations

import json
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

WEB_UI_DIR = Path(__file__).resolve().parent.parent
OASIS_ROOT = WEB_UI_DIR.parent
sys.path.insert(0, str(WEB_UI_DIR))

from server.app import create_server  # noqa: E402

REAL_DB = OASIS_ROOT / "data" / "group_polarization_196_mimo_gemma.db"


@pytest.fixture(scope="module")
def http_server(tmp_path_factory):
    base_tmp = tmp_path_factory.mktemp("oasis_web_test")
    httpd = create_server(
        host="127.0.0.1",
        port=0,
        db_roots=[OASIS_ROOT / "data", base_tmp / "runs"],
        runs_dir=base_tmp / "runs",
        quiet=True,
    )
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    port = httpd.server_address[1]
    yield f"http://127.0.0.1:{port}"
    httpd.runner.shutdown()
    httpd.shutdown()
    httpd.server_close()


def get_json(base_url: str, path: str, params: dict | None = None, expect: int = 200):
    url = base_url + path
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            body = resp.read().decode("utf-8")
            assert resp.status == expect
            return json.loads(body)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        assert e.code == expect, f"expected {expect}, got {e.code}: {body}"
        return json.loads(body) if body else {}


def post_json(base_url: str, path: str, payload: dict, expect: int = 200):
    req = urllib.request.Request(
        base_url + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = resp.read().decode("utf-8")
            assert resp.status == expect
            return json.loads(body)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        assert e.code == expect, f"expected {expect}, got {e.code}: {body}"
        return json.loads(body) if body else {}


@pytest.mark.skipif(not REAL_DB.is_file(), reason="real sample DB not present")
def test_databases_and_overview_on_real_db(http_server):
    dbs = get_json(http_server, "/api/databases")["items"]
    assert any(d["path"] == str(REAL_DB) for d in dbs)

    ov = get_json(http_server, "/api/overview", {"db": str(REAL_DB)})
    k = ov["kpis"]
    assert k["users"] == 196
    assert k["posts_original"] == 1
    assert k["reposts"] == 139
    assert k["comments"] == 1298
    assert len(ov["timeseries"]) > 5
    assert any(a["action"] == "refresh" for a in ov["actions"])
    assert len(ov["top_posts"]) >= 1


@pytest.mark.skipif(not REAL_DB.is_file(), reason="real sample DB not present")
def test_posts_filters_and_detail(http_server):
    res = get_json(http_server, "/api/posts", {"db": str(REAL_DB), "page": 1, "page_size": 10})
    assert res["total"] == 140
    assert len(res["items"]) == 10
    assert "comment_count" in res["items"][0]

    reposts = get_json(http_server, "/api/posts", {
        "db": str(REAL_DB), "page_size": 20, "type": "repost",
    })
    assert reposts["total"] == 139
    assert all(r["original_post_id"] is not None for r in reposts["items"])
    assert reposts["items"][0]["root_post"] is not None

    searched = get_json(http_server, "/api/posts", {
        "db": str(REAL_DB), "q": "Helen",
    })
    assert searched["total"] >= 1

    detail = get_json(http_server, "/api/post_detail", {"db": str(REAL_DB), "post_id": 1})
    assert detail["post"]["post_id"] == 1
    assert len(detail["comments"]) > 50
    assert len(detail["likers"]) > 10
    assert len(detail["reposts"]) > 10

    get_json(http_server, "/api/post_detail", {"db": str(REAL_DB), "post_id": 999999}, expect=404)


@pytest.mark.skipif(not REAL_DB.is_file(), reason="real sample DB not present")
def test_users_network_and_propagation(http_server):
    users = get_json(http_server, "/api/users", {"db": str(REAL_DB), "limit": 20})
    assert users["total"] == 196
    assert len(users["items"]) == 20
    for u in users["items"]:
        assert isinstance(u["num_followers"], int)
        assert isinstance(u["num_followings"], int)
    followers_sorted = [u["num_followers"] for u in users["items"]]
    assert followers_sorted == sorted(followers_sorted, reverse=True)

    # Users with BLOB-encoded zero followers must decode to int 0 in detail too
    blob_user = get_json(http_server, "/api/users", {"db": str(REAL_DB), "q": "12News"})
    if blob_user["items"]:
        bud = get_json(http_server, "/api/user_detail", {"db": str(REAL_DB), "user_id": blob_user["items"][0]["user_id"]})
        assert isinstance(bud["user"]["num_followers"], int)

    uid = users["items"][0]["user_id"]
    ud = get_json(http_server, "/api/user_detail", {"db": str(REAL_DB), "user_id": uid})
    assert ud["user"]["user_id"] == uid
    assert len(ud["traces"]) > 0
    refresh_items = [t for t in ud["traces"] if t["action"] == "refresh"]
    if refresh_items:
        assert "posts_count" in refresh_items[0]["info"]

    net = get_json(http_server, "/api/network", {"db": str(REAL_DB), "type": "follow", "max_nodes": 100})
    assert net["stats"]["shown_nodes"] == 100
    assert len(net["edges"]) > 0
    net_i = get_json(http_server, "/api/network", {"db": str(REAL_DB), "type": "interaction"})
    assert net_i["stats"]["total_edges"] > 0

    prop = get_json(http_server, "/api/propagation", {"db": str(REAL_DB)})
    assert len(prop["top_posts"]) >= 1
    assert prop["cascade"] is not None
    assert prop["cascade"]["stats"]["reposts"] == 139
    assert len(prop["top_tags"]) >= 1


def test_static_files_and_security(http_server):
    with urllib.request.urlopen(http_server + "/", timeout=10) as r:
        html = r.read().decode("utf-8")
        assert "OASIS" in html
    with urllib.request.urlopen(http_server + "/js/app.js", timeout=10) as r:
        assert "javascript" in (r.headers.get("Content-Type") or "")

    # Path traversal must be blocked (403 or 404)
    for bad in ["/server/db.py", "/%2e%2e/pyproject.toml"]:
        try:
            with urllib.request.urlopen(http_server + bad, timeout=10) as r:
                assert r.status not in (200,) or b"OASIS" in r.read()[:200]
        except urllib.error.HTTPError as e:
            assert e.code in (403, 404)

    # Script runner must reject scripts outside allowed directories
    post_json(http_server, "/api/runs/script", {"script": "/bin/../etc/hostname", "args": ""}, expect=400)
    post_json(http_server, "/api/runs/script", {"script": "oasis/__init__.py", "args": ""}, expect=400)

    get_json(http_server, "/api/overview", {"db": "/nonexistent.db"}, expect=404)
    get_json(http_server, "/api/unknown_endpoint", expect=404)


def test_scripts_listing(http_server):
    d = get_json(http_server, "/api/scripts")
    assert isinstance(d["items"], list)
    assert any("group_polarization" in s["path"] for s in d["items"])


def test_demo_run_live_progress_and_completion(http_server):
    run = post_json(http_server, "/api/runs/demo", {
        "num_agents": 22,
        "num_timesteps": 6,
        "step_interval": 0.35,
        "activate_prob": 0.9,
        "seed": 7,
    }, expect=201)
    run_id = run["id"]
    db_path = run["db_path"]
    assert run["status"] == "running"
    assert Path(db_path).name.startswith("demo_")

    # While simulation is still running, DB must be readable live
    # (allow brief startup window before subprocess creates the SQLite file)
    deadline = time.time() + 15
    live_seen_users = False
    while time.time() < deadline:
        try:
            ov = get_json(http_server, "/api/overview", {"db": db_path})
            if ov["kpis"]["users"] == 22:
                live_seen_users = True
                break
        except AssertionError:
            pass
        time.sleep(0.25)
    assert live_seen_users, "simulation did not populate users in time"

    # Poll until finished
    deadline = time.time() + 45
    status = None
    while time.time() < deadline:
        rec = get_json(http_server, f"/api/runs/{run_id}")
        status = rec["status"]
        if status in ("finished", "failed", "stopped"):
            break
        time.sleep(0.5)
    assert status == "finished", f"run ended with {status}, log: {rec['log_tail']}"
    assert "[demo] completed" in rec["log_tail"]

    ov = get_json(http_server, "/api/overview", {"db": db_path})
    assert ov["kpis"]["users"] == 22
    assert ov["kpis"]["posts_original"] > 5
    assert ov["kpis"]["trace_count"] > 20

    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    n_posts = con.execute("SELECT COUNT(*) FROM post").fetchone()[0]
    n_users = con.execute("SELECT COUNT(*) FROM user").fetchone()[0]
    con.close()
    assert n_users == 22
    assert n_posts > 10

    # Feeds & cascades work on freshly generated DB
    posts = get_json(http_server, "/api/posts", {"db": db_path, "page_size": 15})
    assert posts["total"] == n_posts
    prop = get_json(http_server, "/api/propagation", {"db": db_path})
    assert prop["cascade"] is not None


def test_demo_run_stop_kills_process_group(http_server):
    run = post_json(http_server, "/api/runs/demo", {
        "num_agents": 20,
        "num_timesteps": 80,
        "step_interval": 1.0,
        "seed": 11,
    }, expect=201)
    run_id = run["id"]
    db_path = run["db_path"]
    assert run["status"] == "running"

    # Wait until initialization finished (user count == 20)
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            ov = get_json(http_server, "/api/overview", {"db": db_path})
            if ov["kpis"]["users"] == 20:
                break
        except Exception:
            pass
        time.sleep(0.25)

    stopped = post_json(http_server, f"/api/runs/{run_id}/stop", {})
    assert stopped["id"] == run_id

    deadline = time.time() + 10
    final = None
    while time.time() < deadline:
        final = get_json(http_server, f"/api/runs/{run_id}")
        if final["status"] in ("stopped", "failed", "finished"):
            break
        time.sleep(0.25)

    assert final["status"] == "stopped", f"expected stopped, got {final['status']}"
    assert final["ended_at"] is not None
    assert final["returncode"] is not None
