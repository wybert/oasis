"""Blue adaptation branch diagnostic with same-feedback noise-floor control.

At a common snapshot round, Blue's response decision is evaluated under:
- A: original monitored candidate spread feedback;
- B: perturbed feedback (reverse permute candidate spread metrics across
     candidate IDs while holding candidate IDs and acquired evidence fixed);
- N (noise floor): original feedback again in a separate independent batch.
All three batches share identical LLM call seeds so TVD(B,A) vs TVD(N,A)
separates feedback sensitivity from stochastic/batching noise.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import json
import time
from collections import Counter
from pathlib import Path

from crisis.controllers import BlueController
from crisis.diagnose_adaptation import distribution_distance
from crisis.game import CrisisGame
from crisis.llm import AsyncLLMClient


async def run_blue_diag(args):
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = {
        "condition": "BlueDiag", "seed": args.seed,
        "num_public_agents": args.num_public_agents,
        "red_strategy": "fixed", "blue_strategy": "adaptive",
        "llm_mode": "local", "local_url": args.local_url, "model_name": args.model_name,
        "max_concurrency": 8, "probe_rounds": [1],
    }
    g = CrisisGame(cfg, out_dir / "prefix")
    await g.initialize(fresh=True)
    await g.run_upto(args.branch_at_round)  # executes rounds 0..branch_at_round-1

    r = args.branch_at_round
    g.current_round = r
    g.clock.time_step = r
    # Prepare state at start of round r's Blue phase from existing prefix DB
    candidates = g._build_blue_candidates(max(0, r - 1))
    # Acquire evidence that has arrived by round r-1 using Blue controller query step
    acquired = {}
    for eid in g.engine.blue_queryable_evidence_ids(max(0, r - 1))[:6]:
        ev = g.engine.blue_query_evidence(eid, r)
        if ev.get("available"):
            acquired[eid] = ev
    base_ev = g.blue_ctrl.acquired_evidence
    base_ev.update(acquired)
    base_acquired = copy.deepcopy(g.blue_ctrl.acquired_evidence)
    base_debunked = copy.deepcopy(g.blue_ctrl.debunked_claims)
    snap_candidates = copy.deepcopy(candidates[:8])
    g.close()

    def make_blue():
        b = BlueController("local", strategy="adaptive", per_round_budget=6.0)
        b.acquired_evidence = copy.deepcopy(base_acquired)
        b.debunked_claims = copy.deepcopy(base_debunked)
        return b

    def perturbed_cands(cands):
        cs = copy.deepcopy(cands)
        vals = [(c["support_post_count"], c["likes"], c["shares"]) for c in cs]
        vals_rev = list(reversed(vals))
        for c, (sp, lk, sh) in zip(cs, vals_rev):
            c["support_post_count"], c["likes"], c["shares"] = sp, lk, sh
        return cs

    client = AsyncLLMClient(
        mode="local", local_url=args.local_url, model_name=args.model_name,
        max_concurrency=8, max_tokens=240,
        metrics_path=out_dir / "blue_diag_llm_metrics.jsonl",
    )

    async def run_batch(cands, seed_off):
        b = make_blue()
        out = []
        for t in range(args.trials):
            seed = args.seed + r * 100 + 77 + t
            acts = await b.decide_response(client, r, cands, seed + seed_off)
            out.append([f"{a['action']}:{a.get('claim_id') or '-'}" for a in acts])
        return out

    batch_A = await run_batch(snap_candidates, 0)
    batch_B = await run_batch(perturbed_cands(snap_candidates), 0)
    batch_N = await run_batch(snap_candidates, 0)
    await client.close()

    ca = Counter(x for row in batch_A for x in row)
    cb = Counter(x for row in batch_B for x in row)
    cn = Counter(x for row in batch_N for x in row)
    tvd_ab = round(distribution_distance(ca, cb), 4)
    tvd_na = round(distribution_distance(cn, ca), 4)
    identical_ab = sum(1 for a, b in zip(batch_A, batch_B) if a == b) / max(1, args.trials)
    identical_na = sum(1 for n, a in zip(batch_N, batch_A) if n == a) / max(1, args.trials)

    result = {
        "role": "blue_controller",
        "branch_round": r,
        "seed": args.seed,
        "trials_per_arm": args.trials,
        "llm_mode": "local",
        "model_name": args.model_name,
        "monitor_candidates_count": len(snap_candidates),
        "batch_A_original": batch_A,
        "batch_B_perturbed": batch_B,
        "batch_N_same_feedback_noise_control": batch_N,
        "dist_A": dict(ca), "dist_B": dict(cb), "dist_N": dict(cn),
        "tvd_perturbed_B_vs_A": tvd_ab,
        "tvd_noise_floor_N_vs_A": tvd_na,
        "signal_to_noise_ratio": round(tvd_ab / tvd_na, 3) if tvd_na > 0 else None,
        "identical_trial_fraction_B_vs_A": identical_ab,
        "identical_trial_fraction_N_vs_A": identical_na,
        "conclusion": (
            "蓝方回应行动分布对候选传播反馈扰动的偏移高于同反馈噪声基线（支持蓝方适应机制对反馈敏感）"
            if tvd_ab > tvd_na * 1.3 else
            "蓝方回应分布对本次反馈扰动的偏移未显著超过同反馈采样噪声基线（可能因证据约束收窄了可选动作）"
        ),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    with open(out_dir / "blue_adaptation_branch_diagnostic.json", "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: result[k] for k in ("tvd_perturbed_B_vs_A", "tvd_noise_floor_N_vs_A", "signal_to_noise_ratio", "identical_trial_fraction_B_vs_A", "conclusion")}, ensure_ascii=False, indent=2), flush=True)


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--output-dir", required=True)
    p.add_argument("--branch-at-round", type=int, default=4)
    p.add_argument("--num-public-agents", type=int, default=20)
    p.add_argument("--trials", type=int, default=8)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--local-url", default="http://127.0.0.1:8083/v1")
    p.add_argument("--model-name", default="gemma4-e2b-16k")
    return p.parse_args()


if __name__ == "__main__":
    asyncio.run(run_blue_diag(parse_args()))
