"""Read-only APIs for Scenario A Red-Blue crisis runs and condition aggregates."""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

WEB_UI_DIR = Path(__file__).resolve().parent.parent
OASIS_ROOT = WEB_UI_DIR.parent
OUTER_ROOT = OASIS_ROOT.parent
RESULTS_ROOT = OUTER_ROOT / "document_prepare" / "04_experimental_results"
SCENARIO_DIR = OUTER_ROOT / "document_prepare" / "03_experimental_design" / "scenario_A"

import sys
if str(OASIS_ROOT) not in sys.path:
    sys.path.insert(0, str(OASIS_ROOT))

from crisis.scenario import PROBE_ITEMS  # noqa: E402

PROBE_LABELS = {p["prop_key"]: p["short_label"] for p in PROBE_ITEMS}
PROBE_TRUTH = {p["prop_key"]: p["truth"] for p in PROBE_ITEMS}


def is_crisis_db(con: sqlite3.Connection) -> bool:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'crisis_%'"
    ).fetchall()
    names = {r[0] for r in rows}
    return "crisis_post_meta" in names and "crisis_round_metrics" in names


def list_crisis_dbs(limit: int = 80) -> list[dict]:
    items = []
    roots = [RESULTS_ROOT, WEB_UI_DIR / "runs"]
    for root in roots:
        if not root.is_dir():
            continue
        for db in root.rglob("platform.db"):
            try:
                rel = str(db.resolve().relative_to(root.resolve()))
            except ValueError:
                rel = db.name
            # Tag group / condition / seed from path parts
            parts = db.resolve().parts
            seed_tag = next((p for p in reversed(parts) if p.startswith("seed_")), "")
            cond_tag = parts[-3] if len(parts) >= 3 else ""
            group_tag = parts[-4] if len(parts) >= 4 else root.name
            items.append({
                "path": str(db.resolve()),
                "group": group_tag,
                "condition": cond_tag,
                "seed": seed_tag,
                "label": f"{group_tag} · {cond_tag} · {seed_tag}",
                "mtime": db.stat().st_mtime,
            })
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return items[:limit]


def crisis_overview(db_path: str) -> dict[str, Any]:
    p = Path(db_path).expanduser().resolve()
    if not p.is_file():
        raise ValueError(f"数据库不存在: {p}")
    uri = p.as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=5.0)
    con.row_factory = sqlite3.Row
    try:
        if not is_crisis_db(con):
            raise ValueError("所选数据库不是红蓝危机场景运行库（缺少 crisis_post_meta / crisis_round_metrics 表）")

        # Round metrics from stored JSON
        round_rows = con.execute(
            "SELECT round_idx, metrics_json FROM crisis_round_metrics ORDER BY round_idx"
        ).fetchall()
        latest_metrics = None
        round_series = []
        per_prop_series: dict[str, dict] = defaultdict(list)
        for rr in round_rows:
            m = json.loads(rr["metrics_json"])
            latest_metrics = m
            r = int(rr["round_idx"])
            l2 = m.get("level2_info_environment", {})
            l1 = m.get("level1_game_process", {})
            l3 = m.get("level3_public_response", {})
            ps = (l3.get("probe_series") or [])
            last_p = ps[-1] if ps else {}
            round_series.append({
                "round": r,
                "misinfo_exposure_share": l2.get("misinfo_exposure_share_all", 0),
                "false_believe_rate": last_p.get("false_believe_rate"),
                "false_unsure_rate": last_p.get("false_unsure_rate"),
                "false_disbelieve_rate": last_p.get("false_disbelieve_rate"),
                "blue_valid_refute_debunks": l1.get("blue_valid_refute_debunks", 0),
            })
            # Build per-prop believe trajectory directly from beliefs table below (more exact)

        # Per-proposition believe trajectory directly from crisis_beliefs
        bel_rows = con.execute(
            "SELECT round_idx, prop_key, answer FROM crisis_beliefs"
        ).fetchall()
        by_rp = defaultdict(Counter)
        panel_by_round = Counter()
        for br in bel_rows:
            by_rp[(int(br["round_idx"]), br["prop_key"])][br["answer"] or "missing"] += 1
        belief_rounds = sorted({int(br["round_idx"]) for br in bel_rows})
        probe_trajectories = []
        for pk in PROBE_LABELS:
            series = []
            for r in belief_rounds:
                cnt = by_rp[(r, pk)]
                n = sum(cnt.values()) or 1
                series.append({
                    "round": r,
                    "A": cnt.get("A", 0) / n,
                    "B": cnt.get("B", 0) / n,
                    "C": cnt.get("C", 0) / n,
                })
            probe_trajectories.append({
                "prop_key": pk, "label": PROBE_LABELS[pk],
                "truth": PROBE_TRUTH.get(pk, "false"), "series": series,
            })

        # Origin role impressions breakdown
        origin_rows = con.execute(
            "SELECT COALESCE(m.origin_role, 'unknown') AS role, COUNT(*) AS c "
            "FROM crisis_impressions i LEFT JOIN crisis_post_meta m ON i.post_id = m.post_id "
            "GROUP BY role ORDER BY c DESC"
        ).fetchall()
        role_exposure = [{"role": r["role"], "count": int(r["c"])} for r in origin_rows]

        # Per-round action counts from game events
        ev_rows = con.execute(
            "SELECT round_idx, actor_role, action_type, target_id, detail_json FROM crisis_game_events"
        ).fetchall()
        actions_by_round: dict[int, Counter] = defaultdict(Counter)
        blue_refutes_detail = []
        red_posts_detail = []
        blocked_details = []
        for er in ev_rows:
            r = int(er["round_idx"])
            act = er["action_type"]
            role = er["actor_role"]
            det = json.loads(er["detail_json"] or "{}")
            if role == "red" and act in ("publish", "amplify"):
                actions_by_round[r]["red"] += 1
            if role == "blue":
                if act == "query_evidence":
                    actions_by_round[r]["blue_query"] += 1
                elif act == "refute_published":
                    actions_by_round[r]["blue_debunk"] += 1
                    blue_refutes_detail.append({
                        "round": r, "post_id": int(er["target_id"]), "claim_id": det.get("claim_id"),
                        "evidence_id": det.get("evidence_id"), "cost": det.get("cost", 0),
                    })
                elif act == "flag_published":
                    actions_by_round[r]["blue_flag"] += 1
                elif act == "inoculate_published":
                    actions_by_round[r]["blue_inoculate"] += 1
                elif act in ("blocked_unfounded_debunk", "blocked_refute_on_true_claim"):
                    blocked_details.append({"round": r, "type": act, "claim_id": det.get("claim_id") if det else None, "target": er["target_id"]})

        max_r = max([int(x["round"]) for x in round_series] or [0])
        game_series = []
        for r in range(max_r + 1):
            c = actions_by_round[r]
            game_series.append({
                "round": r,
                "red": c.get("red", 0),
                "blue_query": c.get("blue_query", 0),
                "blue_debunk": c.get("blue_debunk", 0),
                "blue_flag": c.get("blue_flag", 0),
            })

        # Fetch sample content of Blue debunks and Red posts for audit display
        def attach_text(rows_in, key="post_id"):
            ids = [x[key] for x in rows_in if x.get(key)]
            if not ids:
                return rows_in
            marks = ",".join("?" for _ in ids)
            tmap = {}
            for tr in con.execute(f"SELECT post_id, content, original_post_id FROM post WHERE post_id IN ({marks})", tuple(ids)):
                tmap[tr["post_id"]] = tr["content"] or ""
            out = []
            for x in rows_in:
                y = dict(x)
                y["text"] = (tmap.get(x[key], "") or "")[:160]
                out.append(y)
            return out

        blue_refutes_detail = attach_text(blue_refutes_detail[-60:])
        red_posts_db = con.execute(
            "SELECT post_id, round_idx, claim_id, author_user_id FROM crisis_post_meta "
            "WHERE origin_role='red' ORDER BY post_id DESC LIMIT 40"
        ).fetchall()
        red_posts_detail = [
            {"post_id": r["post_id"], "round": r["round_idx"], "claim_id": r["claim_id"], "author": r["author_user_id"]}
            for r in red_posts_db
        ]
        red_posts_detail = attach_text(red_posts_detail)

        # Run metadata & performance if run_meta/metrics.json exist alongside DB
        run_meta = {}
        perf = {}
        meta_file = p.parent / "run_meta.json"
        metrics_file = p.parent / "metrics.json"
        if meta_file.is_file():
            try:
                run_meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except ValueError:
                pass
        if metrics_file.is_file():
            try:
                full_m = json.loads(metrics_file.read_text(encoding="utf-8"))
                perf = full_m.get("performance", {})
                latest_metrics = full_m  # finalized metrics are most complete
            except ValueError:
                pass

        return {
            "db_path": str(p),
            "run_meta": {
                "condition": run_meta.get("condition") or p.parent.parent.name,
                "seed": run_meta.get("seed"),
                "llm_mode": run_meta.get("llm_mode"),
                "delayed_evidence": run_meta.get("delayed_evidence"),
                "same_round_redistribution": run_meta.get("same_round_redistribution"),
                "num_public_agents": run_meta.get("num_public_agents"),
                "rounds_completed": run_meta.get("rounds_completed", len(round_rows)),
            },
            "metrics": latest_metrics,
            "performance": perf,
            "probe_meta": PROBE_LABELS,
            "probe_trajectories": probe_trajectories,
            "round_series": round_series,
            "game_series": game_series,
            "role_exposure": role_exposure,
            "blue_refutes": blue_refutes_detail,
            "red_posts": red_posts_detail,
            "blocked_attempts_sample": blocked_details[-20:],
        }
    finally:
        con.close()


def list_experiment_groups() -> list[dict]:
    groups = []
    if not RESULTS_ROOT.is_dir():
        return groups
    for d in sorted(RESULTS_ROOT.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not d.is_dir():
            continue
        agg_file = d / "aggregate_summary.json"
        status_file = d / "status.json"
        has_runs = agg_file.is_file() or list(d.glob("*/seed_*/metrics.json"))
        if not has_runs:
            continue
        status = {}
        if status_file.is_file():
            try:
                status = json.loads(status_file.read_text(encoding="utf-8"))
            except ValueError:
                pass

        # Read per-run finalized metrics.json directly so partial/in-progress groups show fresh results
        runs = []
        for mf in sorted(d.glob("*/seed_*/metrics.json")):
            try:
                m = json.loads(mf.read_text(encoding="utf-8"))
                c = m.get("config_summary", {}).get("condition") or mf.parent.parent.name
                s = m.get("config_summary", {}).get("seed")
                db_file = mf.parent / "platform.db"
                l1 = m.get("level1_game_process", {})
                l2 = m.get("level2_info_environment", {})
                l3 = m.get("level3_public_response", {})
                l3_series = l3.get("probe_series", [])
                runs.append({
                    "condition": c, "seed": s,
                    "db_path": str(db_file),
                    "misbelief_burden_mean": l3.get("misbelief_burden_mean"),
                    "misbelief_end_residual": l3.get("misbelief_end_residual"),
                    "misinfo_exposure_share": l2.get("misinfo_exposure_share_all"),
                    "blue_valid_refute_debunks": l1.get("blue_valid_refute_debunks"),
                    "blue_evidence_queries": l1.get("blue_evidence_queries"),
                    "discovery_lag": l1.get("mean_discovery_lag_rounds"),
                    "unresolved_claims": l1.get("unresolved_censored_claims_count"),
                    "true_hazard_rejection_end": l3.get("true_hazard_rejection_end"),
                    "simulation_seconds": (m.get("performance") or {}).get("simulation_seconds"),
                    "llm_calls": (m.get("performance") or {}).get("llm_call_count"),
                    "llm_errors": (m.get("performance") or {}).get("llm_error_count"),
                    "parse_ok": (m.get("performance") or {}).get("public_llm_parse_success_rate"),
                    "probe_series": l3_series,
                    "per_prop_trajectory": l3.get("per_prop_trajectory"),
                })
            except (ValueError, OSError):
                continue

        # Aggregate across available runs per condition (works for partial groups too)
        by_cond = {}
        cond_names = sorted({r["condition"] for r in runs})
        for c in cond_names:
            rs = [r for r in runs if r["condition"] == c]
            def meanf(field):
                vals = [r[field] for r in rs if r.get(field) is not None]
                return sum(vals) / len(vals) if vals else None
            # Belief trajectory mean across runs
            traj = []
            if rs and rs[0].get("probe_series"):
                for idx, pt in enumerate(rs[0]["probe_series"]):
                    vals = [r["probe_series"][idx]["false_believe_rate"] for r in rs if len(r.get("probe_series", [])) > idx]
                    us = [r["probe_series"][idx]["false_unsure_rate"] for r in rs if len(r.get("probe_series", [])) > idx]
                    traj.append({
                        "round": pt["round"],
                        "false_believe_rate": sum(vals) / len(vals) if vals else None,
                        "false_unsure_rate": sum(us) / len(us) if us else None,
                    })
            per_prop_mean = {}
            for pk in PROBE_LABELS:
                p_rounds = []
                if rs and rs[0].get("per_prop_trajectory") and rs[0]["per_prop_trajectory"].get(pk):
                    for idx, pt in enumerate(rs[0]["per_prop_trajectory"][pk]):
                        vals = [
                            r["per_prop_trajectory"][pk][idx]["A"]
                            for r in rs
                            if r.get("per_prop_trajectory") and len(r["per_prop_trajectory"].get(pk, [])) > idx
                        ]
                        p_rounds.append({"round": pt["round"], "A": sum(vals) / len(vals) if vals else None})
                per_prop_mean[pk] = p_rounds
            by_cond[c] = {
                "n_runs": len(rs),
                "misbelief_burden_mean": meanf("misbelief_burden_mean"),
                "misbelief_end_residual": meanf("misbelief_end_residual"),
                "misinfo_exposure_share": meanf("misinfo_exposure_share"),
                "blue_valid_refute_debunks": meanf("blue_valid_refute_debunks"),
                "blue_evidence_queries": meanf("blue_evidence_queries"),
                "discovery_lag": meanf("discovery_lag"),
                "unresolved_claims": meanf("unresolved_claims"),
                "true_hazard_rejection_end": meanf("true_hazard_rejection_end"),
                "simulation_seconds": meanf("simulation_seconds"),
                "belief_trajectory": traj,
                "per_prop_trajectory_mean": per_prop_mean,
            }

        # Pairwise contrasts + 2x2 interaction from computed means (paired by seed when possible)
        def cdiff(a, b, field):
            va, vb = by_cond.get(a, {}).get(field), by_cond.get(b, {}).get(field)
            return (va - vb) if va is not None and vb is not None else None

        contrasts = {}
        for a, b in [("M1", "M0"), ("M2", "M1"), ("M3-R", "M2"), ("M3-B", "M2"), ("M4", "M2")]:
            contrasts[f"{a}-{b}"] = {
                "misbelief_burden_mean": cdiff(a, b, "misbelief_burden_mean"),
                "misbelief_end_residual": cdiff(a, b, "misbelief_end_residual"),
                "misinfo_exposure_share": cdiff(a, b, "misinfo_exposure_share"),
            }
        interaction = {}
        for field in ("misbelief_burden_mean", "misbelief_end_residual", "misinfo_exposure_share"):
            vals = {}
            for c in ("M4", "M3-R", "M3-B", "M2"):
                v = by_cond.get(c, {}).get(field)
                if v is not None:
                    vals[c] = v
            interaction[field] = (vals["M4"] - vals["M3-R"] - vals["M3-B"] + vals["M2"]) if len(vals) == 4 else None

        groups.append({
            "name": d.name,
            "dir": str(d),
            "llm_mode": (runs[0]["condition"] and ("rule" if "rule" in d.name else "local")) or "local",
            "done": bool(status.get("done", False)) or (status == {} and len(runs) > 0 and not status),
            "completed_runs": status.get("completed_runs", len(runs)),
            "total_runs": status.get("total_runs"),
            "current_task": status.get("current_task"),
            "elapsed_seconds": status.get("elapsed_seconds"),
            "run_count_finished": len(runs),
            "by_condition": by_cond,
            "contrasts": contrasts,
            "interaction": interaction,
            "runs": runs,
        })
    return groups
