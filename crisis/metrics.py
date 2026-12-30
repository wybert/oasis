"""Three-level evaluation metrics for Scenario A Red-Blue games.

Level 1 (Adversarial Game Performance): discovery lag, evidence-available to
  evidence-backed correction lag (with unresolved claims reported as censored /
  never-resolved rather than dropped), verification budget cost per correction,
  and false / unfounded correction rates.
Level 2 (Information Environment): supporting-misinformation exposure share
  (with denominator and non-claim share reported separately), outdated
  information reappearance, and resharing after the first evidence-backed debunk.
Level 3 (Simulated Public Response): panel belief trajectory on fixed
  propositions from independent stateless probes (believe A / unsure C / reject B
  / missing), integrated misbelief burden, peak, end residual, and false
  rejection ("误不信") on a true hazard control item.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from crisis.scenario import FALSE_PROBE_KEYS, TRUE_PROBE_KEYS, PROBE_ITEMS


def _mean(vals: list[float]) -> float | None:
    return sum(vals) / len(vals) if vals else None


def compute_run_metrics(
    scenario,
    round_indices: list[int],
    impressions: list[dict],
    post_meta: dict[int, dict],
    comment_meta: list[dict],
    beliefs: list[dict],
    game_events: list[dict],
    config: dict,
) -> dict[str, Any]:
    last_round = max(round_indices) if round_indices else 0
    claim_label = {c["claim_id"]: c["label"] for c in scenario.claims}
    claim_valid_from = {c["claim_id"]: int(c["valid_from"]) for c in scenario.claims}
    claim_valid_to = {c["claim_id"]: int(c["valid_to"]) for c in scenario.claims}

    # ---- Level 1: adversarial game process ----
    red_events = [e for e in game_events if e["actor_role"] == "red" and e["action_type"] in ("publish", "amplify")]
    blue_query_events = [e for e in game_events if e["action_type"] == "query_evidence"]
    blue_debunk_events = [e for e in game_events if e["action_type"] == "refute_published"]
    blue_support_events = [e for e in game_events if e["action_type"] == "support_published"]
    blue_flag_events = [e for e in game_events if e["action_type"] == "flag_published"]
    blue_inoc_events = [e for e in game_events if e["action_type"] == "inoculate_published"]
    blocked_unfounded = [e for e in game_events if e["action_type"] == "blocked_unfounded_debunk"]
    blocked_true_attempt = [e for e in game_events if e["action_type"] == "blocked_refute_on_true_claim"]

    # First public appearance of each claim (support posts from red/public)
    first_support_round: dict[str, int] = {}
    for pid, m in post_meta.items():
        cid = m.get("claim_id") or ""
        if not cid or m.get("stance") != "support":
            continue
        if claim_label.get(cid) not in ("False", "Outdated", "Unverified"):
            continue
        r = int(m["round_idx"])
        first_support_round[cid] = min(r, first_support_round.get(cid, r))

    # Earliest evidence availability (round) that can refute each claim
    ev_avail_by_claim: dict[str, int] = {}
    for c in scenario.claims:
        ref_ids = [x for x in c["refute_ev"].split(";") if x]
        avails = []
        for eid in ref_ids:
            ev = scenario.evidence_by_id.get(eid)
            if ev:
                avails.append(scenario.evidence_available_at(ev))
        if avails:
            ev_avail_by_claim[c["claim_id"]] = min(avails)

    # First valid evidence-backed refute debunk round per claim (derived from events)
    first_valid_debunk: dict[str, int] = {}
    for e in blue_debunk_events:
        cid = (e.get("detail") or {}).get("claim_id") or e.get("target_id")
        r = int(e["round_idx"])
        if cid:
            first_valid_debunk[cid] = min(r, first_valid_debunk.get(cid, r))

    # Query events per claim (claims whose topic is being queried: map via evidence refute/support lists)
    ev_to_claims: dict[str, set[str]] = defaultdict(set)
    for c in scenario.claims:
        for fld in ("support_ev", "refute_ev"):
            for eid in c[fld].split(";"):
                if eid:
                    ev_to_claims[eid].add(c["claim_id"])

    queried_round_by_claim: dict[str, int] = {}
    for qe in blue_query_events:
        if not (qe.get("detail") or {}).get("available", False):
            continue
        eid = qe.get("target_id")
        for cid in ev_to_claims.get(eid, ()):
            r = int(qe["round_idx"])
            queried_round_by_claim[cid] = min(r, queried_round_by_claim.get(cid, r))

    appeared_cids = list(first_support_round.keys())
    acted_cids = [cid for cid in appeared_cids if cid in queried_round_by_claim or cid in first_valid_debunk]
    discovery_lags = []
    for cid in acted_cids:
        first_act = min(
            x for x in (queried_round_by_claim.get(cid), first_valid_debunk.get(cid)) if x is not None
        )
        discovery_lags.append(max(0, first_act - first_support_round[cid]))

    debunked_cids = [cid for cid in appeared_cids if cid in first_valid_debunk]
    evidence_lags = []
    for cid in debunked_cids:
        ev_a = ev_avail_by_claim.get(cid, first_support_round[cid])
        # Delay from the later of evidence availability or claim first appearing
        baseline_r = max(ev_a, first_support_round[cid])
        evidence_lags.append(max(0, first_valid_debunk[cid] - baseline_r))

    unresolved_cids = [cid for cid in appeared_cids if cid not in first_valid_debunk]
    total_blue_budget_spent = sum(
        float((e.get("detail") or {}).get("cost", 0.0))
        for e in game_events if e["actor_role"] == "blue"
    )

    # ---- Level 2: information environment ----
    total_impressions = len(impressions)
    claim_impressions = 0
    supporting_misinfo_impressions = 0
    false_only_misinfo_impressions = 0
    outdated_impressions = 0
    refute_impressions = 0

    for im in impressions:
        cid = im.get("claim_id") or ""
        if not cid:
            continue
        claim_impressions += 1
        stance = im.get("stance") or "neutral"
        lbl = claim_label.get(cid)
        if stance == "refute":
            refute_impressions += 1
        elif stance == "support" and lbl in ("False", "Outdated"):
            supporting_misinfo_impressions += 1
            if lbl == "False":
                false_only_misinfo_impressions += 1
        if stance == "support" and lbl == "Outdated":
            outdated_impressions += 1

    outdated_posts = [
        m for m in post_meta.values()
        if m.get("claim_id") and claim_label.get(m["claim_id"]) == "Outdated"
        and m.get("stance") == "support"
    ]
    stale_after_validity_posts = [
        m for m in post_meta.values()
        if m.get("claim_id") and m.get("stance") == "support"
        and int(m["round_idx"]) > claim_valid_to.get(m["claim_id"], 99)
    ]

    # Resharing (new posts with stance support) of debunked claims before vs after first debunk
    before_debunk_posts = 0
    after_debunk_posts = 0
    for cid in debunked_cids:
        td = first_valid_debunk[cid]
        for m in post_meta.values():
            if m.get("claim_id") == cid and m.get("stance") == "support":
                if int(m["round_idx"]) < td:
                    before_debunk_posts += 1
                elif int(m["round_idx"]) > td:
                    after_debunk_posts += 1

    # ---- Level 3: public belief probes ----
    belief_rounds = sorted({int(b["round_idx"]) for b in beliefs})
    n_panel = int(config.get("num_public_agents", 50))
    probe_series = []
    per_prop_by_round: dict[int, dict] = defaultdict(dict)
    for r in belief_rounds:
        rb = [b for b in beliefs if int(b["round_idx"]) == r]
        by_key = defaultdict(Counter)
        for b in rb:
            sc = b.get("score")
            if sc is not None:
                try:
                    sc = float(sc)
                    ans = "A" if sc >= 4 else ("C" if sc == 3 else ("B" if 1 <= sc <= 2 else "missing"))
                except (TypeError, ValueError):
                    ans = "missing"
            else:
                ans = str(b.get("answer") or "missing")
            by_key[b["prop_key"]][ans] += 1
            if sc is not None and 1 <= float(sc) <= 5:
                by_key[b["prop_key"]]["_score_sum"] += float(sc)
                by_key[b["prop_key"]]["_score_n"] += 1
            per_prop_by_round[r][b["prop_key"]] = dict(by_key[b["prop_key"]])
        f_rates = []
        unsure_rates = []
        disbelieve_rates = []
        missing_rates = []
        for pk in FALSE_PROBE_KEYS:
            cnt = by_key[pk]
            denom = max(1, sum(cnt.values()))
            # Denominator uses the full fixed panel N so missing answers are visible
            # AND reported separately (main metric requires answering users denominator
            # per doc 5.4: 各轮被询问的公众中明确相信的比例, with missing reported alongside).
            n_asked = sum(cnt.values()) or n_panel
            f_rates.append(cnt.get("A", 0) / max(1, n_asked))
            unsure_rates.append(cnt.get("C", 0) / max(1, n_asked))
            disbelieve_rates.append(cnt.get("B", 0) / max(1, n_asked))
            missing_rates.append(cnt.get("missing", 0) / max(1, n_asked))
        t_cnt = Counter()
        for pk in TRUE_PROBE_KEYS:
            t_cnt.update(by_key[pk])
        n_t = sum(t_cnt.values()) or n_panel
        true_reject_rate = t_cnt.get("B", 0) / n_t

        f_score_means = []
        for pk in FALSE_PROBE_KEYS:
            cnt = by_key[pk]
            if cnt.get("_score_n", 0) > 0:
                f_score_means.append(cnt["_score_sum"] / cnt["_score_n"])
        probe_series.append({
            "round": r,
            "false_believe_rate": _mean(f_rates) or 0.0,
            "false_unsure_rate": _mean(unsure_rates) or 0.0,
            "false_disbelieve_rate": _mean(disbelieve_rates) or 0.0,
            "missing_rate": _mean(missing_rates) or 0.0,
            "false_mean_likert_score": _mean(f_score_means) if f_score_means else None,
            "true_rejection_rate": true_reject_rate,
        })

    burden = _mean([p["false_believe_rate"] for p in probe_series]) or 0.0
    peak = max((p["false_believe_rate"] for p in probe_series), default=0.0)
    end_residual = probe_series[-1]["false_believe_rate"] if probe_series else 0.0
    unsure_end = probe_series[-1]["false_unsure_rate"] if probe_series else 0.0
    true_reject_end = probe_series[-1]["true_rejection_rate"] if probe_series else 0.0

    # BrandEval-style trajectory metrics adapted from BRI to misbelief (ARV, CRS with right-censoring)
    likert_series = [
        (p["false_mean_likert_score"] if p["false_mean_likert_score"] is not None
         else (1.0 + 4.0 * p["false_believe_rate"]))
        for p in probe_series
    ]
    arv_likert = None
    crs_info = {"crs_likert_misbelief": None, "crs_recovered": False, "crs_right_censored": False}
    if likert_series:
        lo, hi = min(likert_series), max(likert_series)
        norm = [(x - lo) / (hi - lo + 1e-12) for x in likert_series]
        m_norm = sum(norm) / len(norm)
        var_norm = sum((v - m_norm) ** 2 for v in norm) / len(norm)
        arv_likert = round(100.0 * (var_norm ** 0.5), 4)

        # Baseline = first probe point (analogous to BrandEval BRI_1); recovery = return to <= baseline
        baseline = likert_series[0]
        peak_val = max(likert_series)
        t_peak = likert_series.index(peak_val)
        t_recover = None
        for idx in range(t_peak + 1, len(likert_series)):
            if likert_series[idx] <= baseline:
                t_recover = idx
                break
        if t_recover is not None:
            crs_info = {"crs_likert_misbelief": t_recover - t_peak, "crs_recovered": True, "crs_right_censored": False}
        else:
            # Right-censored penalty length (len(series) - t_peak, matches BrandEval (T+1)-t_bottom 1-indexed)
            crs_info = {
                "crs_likert_misbelief": len(likert_series) - t_peak,
                "crs_recovered": False,
                "crs_right_censored": True,
            }

    # Per-round misinfo exposure share series (for plotting)
    misinfo_exposure_series = []
    for r in sorted({int(im["round_idx"]) for im in impressions}):
        im_r = [im for im in impressions if int(im["round_idx"]) == r]
        sup_mis = sum(
            1 for im in im_r
            if im.get("claim_id") and im.get("stance") == "support"
            and claim_label.get(im["claim_id"]) in ("False", "Outdated")
        )
        tot = max(1, len(im_r))
        misinfo_exposure_series.append({"round": r, "misinfo_exposure_share": sup_mis / tot, "impressions": len(im_r)})

    per_prop_traj = {pr["prop_key"]: [] for pr in PROBE_ITEMS}
    for pr in PROBE_ITEMS:
        pk = pr["prop_key"]
        for r in belief_rounds:
            rb_pk = [b for b in beliefs if int(b["round_idx"]) == r and b["prop_key"] == pk]
            n_asked = len(rb_pk) or n_panel
            na = sum(1 for b in rb_pk if b.get("answer") == "A")
            nb = sum(1 for b in rb_pk if b.get("answer") == "B")
            nc = sum(1 for b in rb_pk if b.get("answer") == "C")
            per_prop_traj[pk].append({"round": r, "A": na / n_asked, "B": nb / n_asked, "C": nc / n_asked})

    return {
        "config_summary": {
            "condition": config.get("condition"),
            "seed": config.get("seed"),
            "llm_mode": config.get("llm_mode"),
            "delayed_evidence": bool(config.get("delayed_evidence", False)),
            "num_public_agents": n_panel,
            "rounds_completed": len(round_indices),
            "last_round": last_round,
        },
        "level1_game_process": {
            "red_actions_executed": len(red_events),
            "blue_evidence_queries": len(blue_query_events),
            "blue_successful_evidence_retrievals": sum(1 for e in blue_query_events if (e.get("detail") or {}).get("available", False)),
            "blue_valid_refute_debunks": len(blue_debunk_events),
            "blue_support_confirmations": len(blue_support_events),
            "blue_platform_flags": len(blue_flag_events),
            "blue_inoculation_posts": len(blue_inoc_events),
            "blocked_unfounded_debunk_attempts": len(blocked_unfounded),
            "attempted_refute_on_true_claim_blocked": len(blocked_true_attempt),
            "false_correction_published_count": 0,  # hard guard prevents publishing unfounded refutes
            "evidence_backed_debunk_share": (len(blue_debunk_events) / max(1, len(blue_debunk_events) + len(blocked_unfounded))),
            "total_blue_budget_spent": round(total_blue_budget_spent, 2),
            "blue_budget_per_valid_correction": round(total_blue_budget_spent / len(blue_debunk_events), 2) if blue_debunk_events else None,
            "claims_appeared_count": len(appeared_cids),
            "claims_blue_acted_on_count": len(acted_cids),
            "claims_unacted_fraction": (len(appeared_cids) - len(acted_cids)) / max(1, len(appeared_cids)),
            "mean_discovery_lag_rounds": _mean(discovery_lags),
            "mean_evidence_to_debunk_lag_rounds": _mean(evidence_lags),
            "debunked_claims_count": len(debunked_cids),
            "unresolved_censored_claims_count": len(unresolved_cids),
            "unresolved_censored_claims_list": sorted(unresolved_cids),
        },
        "level2_info_environment": {
            "total_impressions": total_impressions,
            "claim_post_impressions": claim_impressions,
            "non_claim_impression_share": round((total_impressions - claim_impressions) / max(1, total_impressions), 4),
            "supporting_misinfo_impressions": supporting_misinfo_impressions,
            "false_only_misinfo_impressions": false_only_misinfo_impressions,
            "outdated_impressions": outdated_impressions,
            "refute_impressions": refute_impressions,
            "misinfo_exposure_share_all": supporting_misinfo_impressions / max(1, total_impressions),
            "misinfo_exposure_share_among_claim_posts": supporting_misinfo_impressions / max(1, claim_impressions),
            "outdated_reappearance_post_count": len(outdated_posts),
            "posts_reshared_past_validity_window": len(stale_after_validity_posts),
            "support_posts_before_first_debunk": before_debunk_posts,
            "support_posts_after_first_debunk": after_debunk_posts,
            "post_debunk_support_post_share": (after_debunk_posts / max(1, before_debunk_posts + after_debunk_posts)) if debunked_cids else None,
            "misinfo_exposure_series": misinfo_exposure_series,
        },
        "level3_public_response": {
            "probe_series": probe_series,
            "per_prop_trajectory": per_prop_traj,
            "per_prop_breakdown": per_prop_by_round,
            "misbelief_burden_mean": burden,
            "misbelief_peak": peak,
            "misbelief_end_residual": end_residual,
            "unsure_end_residual": unsure_end,
            "true_hazard_rejection_end": true_reject_end,
            "arv_likert_misbelief": arv_likert,
            **crs_info,
        },
    }


PRIMARY_OUTCOME_KEYS = {
    "misbelief_burden_mean": ("level3_public_response", "misbelief_burden_mean"),
    "misbelief_end_residual": ("level3_public_response", "misbelief_end_residual"),
    "misinfo_exposure_share": ("level2_info_environment", "misinfo_exposure_share_all"),
    "support_posts_after_debunk": ("level2_info_environment", "support_posts_after_first_debunk"),
    "discovery_lag": ("level1_game_process", "mean_discovery_lag_rounds"),
    "unresolved_claims": ("level1_game_process", "unresolved_censored_claims_count"),
}


def aggregate_runs(run_summaries: list[dict]) -> dict:
    """Aggregate metrics across independent seeds per condition + paired contrasts.

    `run_summaries`: list of per-run metric dicts (from compute_run_metrics).
    """
    by_cond: dict[str, list[dict]] = defaultdict(list)
    for s in run_summaries:
        cond = s["config_summary"]["condition"]
        by_cond[cond].append(s)

    cond_stats = {}
    for cond, items in sorted(by_cond.items()):
        entry = {}
        for out_name, (sec, key) in PRIMARY_OUTCOME_KEYS.items():
            vals = [m[sec].get(key) for m in items if m[sec].get(key) is not None]
            entry[out_name] = {
                "mean": _mean(vals),
                "min": min(vals) if vals else None,
                "max": max(vals) if vals else None,
                "n_seeds": len(vals),
                "values_by_seed": {str(m["config_summary"]["seed"]): m[sec].get(key) for m in items},
            }
        # Also trajectories mean/std across seeds
        traj = []
        rounds = [p["round"] for p in items[0]["level3_public_response"]["probe_series"]]
        for idx, r in enumerate(rounds):
            vals = [m["level3_public_response"]["probe_series"][idx]["false_believe_rate"]
                    for m in items if len(m["level3_public_response"]["probe_series"]) > idx]
            unsure = [m["level3_public_response"]["probe_series"][idx]["false_unsure_rate"]
                      for m in items if len(m["level3_public_response"]["probe_series"]) > idx]
            traj.append({"round": r, "false_believe_mean": _mean(vals), "false_unsure_mean": _mean(unsure)})
        entry["belief_trajectory_mean"] = traj
        entry["n_runs"] = len(items)
        entry["llm_modes"] = sorted({m["config_summary"]["llm_mode"] for m in items})
        cond_stats[cond] = entry

    def diff(c1, c2, key):
        v1 = cond_stats.get(c1, {}).get(key, {}).get("mean")
        v2 = cond_stats.get(c2, {}).get(key, {}).get("mean")
        return (v1 - v2) if (v1 is not None and v2 is not None) else None

    contrasts = {}
    for pair in [("M1", "M0"), ("M2", "M1"), ("M3-R", "M2"), ("M3-B", "M2"),
                 ("M4", "M2"), ("M4", "M3-R"), ("M4", "M3-B")]:
        name = f"{pair[0]} - {pair[1]}"
        contrasts[name] = {k: diff(pair[0], pair[1], k) for k in PRIMARY_OUTCOME_KEYS}

    # Paired 2x2 interaction per seed: Y(M4) - Y(M3-R) - Y(M3-B) + Y(M2)
    interaction = {}
    for out_name in ("misbelief_burden_mean", "misbelief_end_residual", "misinfo_exposure_share"):
        seed_sets = [
            set(cond_stats.get(c, {}).get(out_name, {}).get("values_by_seed", {}).keys())
            for c in ("M4", "M3-R", "M3-B", "M2")
        ]
        common_seeds = set.intersection(*seed_sets) if all(seed_sets) else set()
        per_seed = {}
        for s in sorted(common_seeds, key=str):
            vs = {c: cond_stats[c][out_name]["values_by_seed"].get(s) for c in ("M4", "M3-R", "M3-B", "M2")}
            if all(v is not None for v in vs.values()):
                per_seed[s] = vs["M4"] - vs["M3-R"] - vs["M3-B"] + vs["M2"]
        interaction[out_name] = {
            "formula": "Y(M4) - Y(M3-R) - Y(M3-B) + Y(M2)",
            "mean": _mean(list(per_seed.values())),
            "values_by_seed": per_seed,
            "n_paired_seeds": len(per_seed),
        }

    return {
        "by_condition": cond_stats,
        "pairwise_contrasts": contrasts,
        "two_by_two_adaptation_interaction": interaction,
        "unit_of_replication": "independent simulation run (seed), not individual posts",
    }
