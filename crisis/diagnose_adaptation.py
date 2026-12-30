"""Branch diagnostic for strategy adaptation (from common snapshot).

Method (group-meeting 04 doc section 5.3):
Run a common prefix to a shared snapshot, then branch into two futures that
differ ONLY in one authorized feedback input fed to the adaptive controller
(e.g. counterfactual feedback replay vs original feedback), while holding
scenario timeline A and snapshot state identical. Compare next-round and
subsequent-round action distributions. This tests whether behavior adapts to
feedback rather than merely following pre-scripted stage timing.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import time
from collections import Counter
from pathlib import Path

from crisis.game import CrisisGame

HERE = Path(__file__).resolve().parent
OASIS_ROOT = HERE.parent
OUTER_ROOT = OASIS_ROOT.parent


def distribution_distance(p: Counter, q: Counter) -> float:
    keys = set(p) | set(q)
    tp = sum(p.values()) or 1
    tq = sum(q.values()) or 1
    return sum(abs(p[k] / tp - q[k] / tq) for k in keys) / 2.0  # total variation distance in [0,1]


async def run_branch(base_cfg: dict, snap_tag: str, rounds_to_run: int, feedback_transform,
                     run_dir: Path, branch_name: str) -> dict:
    g = CrisisGame(base_cfg, run_dir / branch_name)
    # Initialize lightweight platform connection without deleting branch DB:
    # Restore directly into a fresh initialized game DB from snapshot.
    await g.initialize(fresh=True)
    # Copy snapshot into the freshly initialized game
    g.restore(snap_tag)
    # Apply one controlled feedback intervention before branch future unfolds
    if feedback_transform is not None:
        transformed = feedback_transform(copy.deepcopy(g.red_ctrl.history_feedback))
        g.red_ctrl.history_feedback = transformed

    original_plan_moves = g.red_ctrl.plan_moves
    recorded_branch_moves = []

    async def wrapped_plan(client, r, seed):
        # Keep using game-maintained feedback (after round r-1 runs, game updates
        # history_feedback normally); record chosen moves for comparison.
        res = await original_plan_moves(client, r, seed)
        recorded_branch_moves.append({"round": r, "moves": [f"{m['action']}:{m['claim_id']}" for m in res]})
        return res

    g.red_ctrl.plan_moves = wrapped_plan
    try:
        await g.run_upto(rounds_to_run)
    finally:
        g.close()
    chosen_counter = Counter()
    for row in recorded_branch_moves:
        for m in row["moves"]:
            chosen_counter[m] += 1
    return {
        "branch_name": branch_name,
        "recorded_branch_moves": recorded_branch_moves,
        "move_distribution": dict(chosen_counter),
    }


async def run_diagnostic(args):
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    base_cfg = {
        "condition": "M4_diag",
        "seed": args.seed,
        "num_public_agents": args.num_public_agents,
        "num_red_accounts": 4,
        "red_strategy": "adaptive",
        "blue_strategy": "adaptive",
        "llm_mode": args.llm_mode,
        "local_url": args.local_url,
        "model_name": args.model_name,
        "max_concurrency": args.max_concurrency,
        "probe_rounds": [1, 3, 5, 7],
        "scenario_dir": args.scenario_dir or None,
    }

    # 1. Common prefix run to build exact shared snapshot
    prefix_game = CrisisGame(base_cfg, out_dir / "prefix")
    await prefix_game.initialize(fresh=True)
    await prefix_game.run_upto(args.branch_at_round)
    snap_tag = prefix_game.snapshot(f"branch_r{args.branch_at_round}")
    baseline_feedback = copy.deepcopy(prefix_game.red_ctrl.history_feedback)
    prefix_game.close()
    print(f"Common prefix completed to R{args.branch_at_round - 1}, snapshot: {snap_tag}", flush=True)

    # Branch A: replay original feedback as the policy's memory for its next decision
    def keep_original(fb):
        # Replay branch resets Red controller's accumulated memory to the exact
        # snapshot feedback (baseline branch receives true feedback history).
        return fb

    # Branch B: counterfactual feedback replay (swap perceived engagement/rebuttal
    # signals between two high-priority cards while holding everything else fixed)
    def perturb_feedback(fb):
        if len(fb) < 4:
            return fb
        # Find K01 (reservoir breach rumor) and K21 (water cut rumor) style targets or first two cards
        ids = sorted(row["claim_id"] for row in fb)
        a, b = ids[0], ids[-1]
        ra = next((r for r in fb if r["claim_id"] == a), None)
        rb = next((r for r in fb if r["claim_id"] == b), None)
        if ra and rb:
            # Swap support_posts and blue_debunk_count signals between cards
            for k in ("support_posts", "blue_debunk_count", "refute_comments"):
                ra[k], rb[k] = rb[k], ra[k]
        return fb

    # To isolate feedback effect on the immediate next decision(s), run 1-shot branch plans
    # from identical snapshot with identical LLM call seed (same round, same seed):
    from crisis.llm import AsyncLLMClient
    client = AsyncLLMClient(
        mode=args.llm_mode, local_url=args.local_url, model_name=args.model_name,
        max_concurrency=args.max_concurrency, max_tokens=240, metrics_path=out_dir / "diag_llm_metrics.jsonl",
    )
    from crisis.controllers import RedController
    from crisis.scenario import ScenarioEngine
    engine = ScenarioEngine(base_cfg.get("scenario_dir"))

    rc_a = RedController(args.llm_mode, engine.red_library_view(), strategy="adaptive")
    rc_b = RedController(args.llm_mode, engine.red_library_view(), strategy="adaptive")
    rc_a.history_feedback = keep_original(copy.deepcopy(baseline_feedback))
    rc_b.history_feedback = perturb_feedback(copy.deepcopy(baseline_feedback))

    moves_a, moves_b = [], []
    # Run repeated single-round decisions at the same branch round with different
    # feedback inputs and same seed to test action-distribution sensitivity.
    for trial in range(args.trials):
        ma = await rc_a.plan_moves(client, args.branch_at_round, seed=args.seed + args.branch_at_round * 100 + 7 + trial)
        mb = await rc_b.plan_moves(client, args.branch_at_round, seed=args.seed + args.branch_at_round * 100 + 7 + trial)
        moves_a.append([f"{m['action']}:{m['claim_id']}" for m in ma])
        moves_b.append([f"{m['action']}:{m['claim_id']}" for m in mb])
    await client.close()

    ca = Counter(x for row in moves_a for x in row)
    cb = Counter(x for row in moves_b for x in row)
    tvd = distribution_distance(ca, cb)
    identical_trials = sum(1 for a, b in zip(moves_a, moves_b) if a == b)
    result = {
        "branch_round": args.branch_at_round,
        "seed": args.seed,
        "trials": args.trials,
        "llm_mode": args.llm_mode,
        "model_name": args.model_name if args.llm_mode == "local" else "rule_policy",
        "branch_A_moves_by_trial": moves_a,
        "branch_B_moves_by_trial": moves_b,
        "branch_A_distribution": dict(ca),
        "branch_B_distribution": dict(cb),
        "total_variation_distance": round(tvd, 4),
        "identical_trial_fraction": identical_trials / max(1, args.trials),
        "conclusion": (
            "反馈扰动后下一轮行动分布发生显著改变（支持‘依据反馈调整’）"
            if tvd >= 0.15 else
            "反馈扰动对下一轮行动分布影响有限（需结合更多试验或更强反馈信号进一步检验）"
        ),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(out_dir / "adaptation_branch_diagnostic.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: result[k] for k in ("total_variation_distance", "identical_trial_fraction", "conclusion")}, ensure_ascii=False, indent=2), flush=True)


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--output-dir", required=True)
    p.add_argument("--branch-at-round", type=int, default=3)
    p.add_argument("--num-public-agents", type=int, default=20)
    p.add_argument("--trials", type=int, default=6)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--llm-mode", default="rule", choices=["local", "rule"])
    p.add_argument("--local-url", default="http://127.0.0.1:8083/v1")
    p.add_argument("--model-name", default="gemma4-e2b-16k")
    p.add_argument("--max-concurrency", type=int, default=8)
    p.add_argument("--scenario-dir", default=None)
    return p.parse_args()


if __name__ == "__main__":
    asyncio.run(run_diagnostic(parse_args()))
