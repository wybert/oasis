"""Tests for the Web UI Red-Blue crisis panel APIs."""

from __future__ import annotations

import asyncio
import json
import threading
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

WEB_UI_DIR = Path(__file__).resolve().parent.parent
OASIS_ROOT = WEB_UI_DIR.parent
import sys
sys.path.insert(0, str(WEB_UI_DIR))
sys.path.insert(0, str(OASIS_ROOT))

from server.app import create_server  # noqa: E402
from server import crisis_api  # noqa: E402
from crisis.game import CrisisGame  # noqa: E402


@pytest.fixture(scope="module")
def crisis_db(tmp_path_factory):
    run_dir = tmp_path_factory.mktemp("crisis_web_ui") / "M4" / "seed_42"
    cfg = {
        "condition": "M4", "seed": 42, "num_public_agents": 14,
        "llm_mode": "rule", "red_strategy": "adaptive", "blue_strategy": "adaptive",
        "probe_rounds": [1, 3, 5, 7],
    }
    g = CrisisGame(cfg, run_dir)
    metrics = asyncio.run(g.run_all())
    g.close()
    assert (run_dir / "platform.db").is_file()
    return str(run_dir / "platform.db")


def test_crisis_overview_api_direct(crisis_db):
    d = crisis_api.crisis_overview(crisis_db)
    assert d["run_meta"]["condition"] == "M4"
    assert len(d["probe_trajectories"]) == 5
    # A + B + C rates per round must sum to ~1 for each proposition (guards denominator bug)
    for p in d["probe_trajectories"]:
        for s in p["series"]:
            assert abs((s["A"] + s["B"] + s["C"]) - 1.0) < 1e-6 or s["A"] == 0
    assert len(d["game_series"]) == 8
    assert isinstance(d["metrics"]["level3_public_response"]["misbelief_burden_mean"], float)
    assert len(d["role_exposure"]) >= 2

    # Non-crisis DB should raise ValueError (mapped to HTTP 400)
    with pytest.raises(ValueError):
        crisis_api.crisis_overview(str(OASIS_ROOT / "data" / "mimo_gemma_smoke.db"))


def test_crisis_http_routes(crisis_db, tmp_path):
    httpd = create_server(host="127.0.0.1", port=0, db_roots=[tmp_path], runs_dir=tmp_path / "runs", quiet=True)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        url = base + "/api/crisis_overview?" + urllib.parse.urlencode({"db": crisis_db})
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert resp.status == 200
            assert data["run_meta"]["condition"] == "M4"

        with urllib.request.urlopen(base + "/api/crisis_groups", timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            assert resp.status == 200 and "items" in data
    finally:
        httpd.runner.shutdown()
        httpd.shutdown()
        httpd.server_close()
