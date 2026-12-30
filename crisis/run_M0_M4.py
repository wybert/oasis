"""Run M0-M4 conditions across seeds on OASIS Platform + Scenario A.

Sequential across (condition, seed) runs so GPU load comes from within-round
async concurrency (matching llama.cpp --parallel slots), giving clean wall-clock
and throughput measurements per independent run. Supports --resume and writes
live `status.json` + cross-run `aggregate_summary.json`.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import time
from pathlib import Path

import yaml

from crisis.game import CrisisGame
from crisis.metrics import aggregate_runs

HERE = Path(__file__).resolve().parent
OASIS_ROOT = HERE.parent
OUTER_ROOT = OASIS_ROOT.parent
DEFAULT_CONFIG = OUTER_ROOT / "document_prepare" / "03_experimental_design" / "experiment_conditions.yaml"


def load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def build_game_config(cfg: dict, cond: str, seed: int, args, cond_cfg: dict) -> dict:
    sim = dict(cfg.get("simulation", {}))
    g = {
        "condition": cond,
        "seed": int(seed),
        "num_public_agents": int(args.num_public_agents or cfg.get("infrastructure", {}).get("num_public_agents", 50)),
        "num_red_accounts": int(cfg.get("infrastructure", {}).get("num_red_accounts", 4)),
        "feed_size": int(cfg.get("scenario", {}).get("feed_size", 7)),
        "blue_monitor_top_k": int(cfg.get("controllers", {}).get("blue_monitor_top_k", 8)),
        "red_per_round_budget": float(cfg.get("controllers", {}).get("red_per_round_budget", 5.0)),
        "blue_per_round_budget": float(cfg.get("controllers", {}).get("blue_per_round_budget", 6.0)),
        "blue_max_queries_per_round": int(cfg.get("controllers", {}).get("blue_max_queries_per_round", 2)),
        "probe_rounds": cfg.get("scenario", {}).get("probe_rounds", [1, 3, 5, 7]),
        "delayed_evidence": bool(args.delayed_evidence or cfg.get("scenario", {}).get("delayed_evidence", False)),
        "same_round_redistribution": bool(args.same_round_redistribution or cfg.get("scenario", {}).get("same_round_redistribution", False)),
        "red_strategy": cond_cfg["red_strategy"],
        "blue_strategy": cond_cfg["blue_strategy"],
        "llm_mode": args.llm_mode or cfg.get("llm", {}).get("mode", "local"),
        "local_url": args.local_url or cfg.get("llm", {}).get("local_url", "http://127.0.0.1:8083/v1"),
        "model_name": args.model_name or cfg.get("llm", {}).get("model_name", "gemma4-e2b-16k"),
        "max_concurrency": int(args.max_concurrency or cfg.get("llm", {}).get("max_concurrency", 8)),
        "max_tokens": int(cfg.get("llm", {}).get("max_tokens", 240)),
        "temperature": float(args.temperature if args.temperature is not None else cfg.get("llm", {}).get("temperature", 0.7)),
        "timeout": float(cfg.get("llm", {}).get("timeout", 120.0)),
        "scenario_dir": str(args.scenario_dir or (OUTER_ROOT / "document_prepare" / "03_experimental_design" / "scenario_A")),
    }
    return g


async def main_async(args):
    cfg = load_yaml(Path(args.config))
    conditions = args.conditions or ["M0", "M1", "M2", "M3-R", "M3-B", "M4"]
    seeds = args.seeds or [42, 43, 44]
    llm_mode = args.llm_mode or cfg.get("llm", {}).get("mode", "local")

    out_root = Path(args.output_dir).resolve() if args.output_dir else (
        OUTER_ROOT / "document_prepare" / "04_experimental_results" /
        time.strftime(f"m0_m4_{llm_mode}_%Y%m%d_%H%M%S")
    )
    out_root.mkdir(parents=True, exist_ok=True)

    tasks = [(c, s) for c in conditions for s in seeds]
    total = len(tasks)
    t_all = time.perf_counter()
    run_metrics = []

    def write_status(completed, current=None):
        st = {
            "output_dir": str(out_root),
            "llm_mode": llm_mode,
            "total_runs": total,
            "completed_runs": completed,
            "current_task": current,
            "elapsed_seconds": round(time.perf_counter() - t_all, 1),
            "done": completed == total,
            "updated_at": time.time(),
        }
        with open(out_root / "status.json", "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)

    write_status(0)
    for idx, (cond, seed) in enumerate(tasks):
        run_dir = out_root / cond / f"seed_{seed}"
        run_dir.mkdir(parents=True, exist_ok=True)
        meta_path = run_dir / "run_meta.json"
        metrics_path = run_dir / "metrics.json"
        max_r = args.rounds if args.rounds else 8

        if args.resume and metrics_path.is_file() and meta_path.is_file():
            old_meta = json.loads(meta_path.read_text(encoding="utf-8"))
            old_m = json.loads(metrics_path.read_text(encoding="utf-8"))
            if old_meta.get("rounds_completed", 0) >= max_r:
                print(f"[{idx + 1}/{total}] SKIP (resume) {cond} seed={seed}", flush=True)
                run_metrics.append(old_m)
                continue

        cond_cfg = cfg["conditions"][cond]
        gcfg = build_game_config(cfg, cond, seed, args, cond_cfg)
        write_status(idx, {"condition": cond, "seed": seed, "run_dir": str(run_dir)})
        print(f"[{idx + 1}/{total}] START {cond} seed={seed} agents={gcfg['num_public_agents']} mode={llm_mode}", flush=True)

        game = CrisisGame(gcfg, run_dir)
        t0 = time.perf_counter()
        try:
            await game.run_upto(max_r)
            metrics = game.finalize()
        finally:
            game.close()
        run_metrics.append(metrics)
        perf = metrics.get("performance", {})
        l3 = metrics.get("level3_public_response", {})
        l2 = metrics.get("level2_info_environment", {})
        print(
            f"[{idx + 1}/{total}] DONE {cond} seed={seed} in {time.perf_counter() - t0:.1f}s | "
            f"llm_calls={perf.get('llm_call_count')} err={perf.get('llm_error_count')} | "
            f"misbelief_burden={l3.get('misbelief_burden_mean'):.3f} end={l3.get('misbelief_end_residual'):.3f} | "
            f"misinfo_exp={l2.get('misinfo_exposure_share_all'):.3f}",
            flush=True,
        )
        # Refresh aggregate summary incrementally after each completed run
        agg = aggregate_runs(run_metrics)
        with open(out_root / "aggregate_summary.json", "w", encoding="utf-8") as f:
            json.dump(agg, f, ensure_ascii=False, indent=2)
        write_status(idx + 1)

    write_status(len(tasks))
    agg = aggregate_runs(run_metrics)
    with open(out_root / "aggregate_summary.json", "w", encoding="utf-8") as f:
        json.dump(agg, f, ensure_ascii=False, indent=2)
    _write_csv_summary(agg, out_root / "aggregate_by_condition.csv")
    print(f"\nAll {total} runs finished in {time.perf_counter() - t_all:.1f}s. Output: {out_root}", flush=True)


def _write_csv_summary(agg: dict, path: Path):
    fields = [
        "condition", "n_runs",
        "misbelief_burden_mean", "misbelief_end_residual",
        "misinfo_exposure_share", "discovery_lag", "unresolved_claims",
    ]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for cond, st in agg["by_condition"].items():
            row = {"condition": cond, "n_runs": st["n_runs"]}
            for k in fields[2:]:
                row[k] = st[k]["mean"]
            w.writerow(row)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Run Scenario A M0-M4 experiments")
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    p.add_argument("--scenario-dir", default=None)
    p.add_argument("--conditions", nargs="+", default=None)
    p.add_argument("--seeds", type=int, nargs="+", default=None)
    p.add_argument("--num-public-agents", type=int, default=None)
    p.add_argument("--rounds", type=int, default=None, help="Max rounds to run (default 8)")
    p.add_argument("--llm-mode", choices=["local", "rule"], default=None)
    p.add_argument("--local-url", default=None)
    p.add_argument("--model-name", default=None)
    p.add_argument("--max-concurrency", type=int, default=None)
    p.add_argument("--temperature", type=float, default=None)
    p.add_argument("--delayed-evidence", action="store_true")
    p.add_argument("--same-round-redistribution", action="store_true")
    p.add_argument("--output-dir", default=None)
    p.add_argument("--resume", action="store_true")
    return p.parse_args(argv)


if __name__ == "__main__":
    asyncio.run(main_async(parse_args()))
