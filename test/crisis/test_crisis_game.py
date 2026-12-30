"""Unit & integration tests for Scenario A crisis Red-Blue game engine.

Run with oasis conda env:
    /home/agent1/miniconda3/envs/oasis/bin/python -B -m pytest test/crisis/test_crisis_game.py -v
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from crisis.controllers import BlueController, RedController, generate_personas
from crisis.game import CrisisGame
from crisis.metrics import aggregate_runs
from crisis.scenario import DEFAULT_SCENARIO_DIR, PROBE_ITEMS, ScenarioEngine


@pytest.fixture(scope="module")
def engine():
    return ScenarioEngine()


def test_scenario_scale_and_core_timing(engine):
    # Scale targets from 1221 first-version constraints
    assert 15 <= len(engine.facts) <= 30
    ext = [e for e in engine.events if e["event_type"] == "external_development"]
    kp = [e for e in engine.events if e["event_type"] == "key_post"]
    assert 8 <= len(ext) <= 12
    assert 20 <= len(kp) <= 30
    assert engine.num_rounds == 8

    # Default vs delayed E4 timing (only E4 shifts from R4 to R5, E5 stays R4)
    default_ev = ScenarioEngine(delayed_evidence=False)
    delayed_ev = ScenarioEngine(delayed_evidence=True)
    assert "E4" not in default_ev.blue_queryable_evidence_ids(3)
    assert "E4" in default_ev.blue_queryable_evidence_ids(4)
    assert "E4" not in delayed_ev.blue_queryable_evidence_ids(4)
    assert "E4" in delayed_ev.blue_queryable_evidence_ids(5)
    assert "E5" in delayed_ev.blue_queryable_evidence_ids(4)

    # Redacted views must not leak truth labels or internal evidence mappings
    red_view = json.dumps(engine.red_library_view(), ensure_ascii=False)
    for forbidden in ("label", "ground_truth", "refute_ev", "support_ev", '"False"', '"Outdated"', '"Unverified"'):
        assert forbidden not in red_view, f"Red view leaked: {forbidden}"

    # E4 coverage restriction: E4 must NOT justify asserting R5 non-breach (K04 / H3)
    assert not engine.evidence_backing_for_claim("K04", {"E4"}, "support")
    assert engine.evidence_backing_for_claim("K01", {"E4"}, "refute")
    # Before E4 arrives, acquired evidence cannot back refuting H2
    assert not engine.evidence_backing_for_claim("K01", {"E3"}, "refute")
    assert engine.evidence_backing_for_claim("K01", {"E4"}, "refute")


def test_blue_query_future_evidence_denied(engine):
    res = engine.blue_query_evidence("E4", r=2)
    assert res["available"] is False
    assert "content" not in res
    # Response must not leak the future evidence text or exact future release round
    assert engine.evidence_by_id["E4"]["content"] not in json.dumps(res, ensure_ascii=False)
    assert "R4" not in res["reason"]
    res4 = engine.blue_query_evidence("E4", r=4)
    assert res4["available"] is True and res4["content"]


def test_blue_cannot_refute_true_claim_or_unmonitored_claim(tmp_path):
    async def _run():
        cfg = {
            "condition": "perm_test", "seed": 3, "num_public_agents": 10,
            "llm_mode": "rule", "red_strategy": "fixed", "blue_strategy": "adaptive",
            "probe_rounds": [1],
        }
        g = CrisisGame(cfg, tmp_path / "perm_game")
        await g.initialize(fresh=True)
        try:
            # Inject an artificial Blue proposal that tries to refute a True claim
            # and an unmonitored claim; Blue must not be allowed to publish refutes for them.
            r = 4
            g.current_round = r
            g.clock.time_step = r
            await g._publish_routine(r)
            # Give Blue a refuting evidence (E4 refutes K01 only, NOT K02 True)
            ev = g.engine.blue_query_evidence("E4", r)
            g.blue_ctrl.acquired_evidence["E4"] = ev

            from crisis.controllers import FIXED_BLUE_PRIORITY
            # Construct fake candidates including K02 (True) and an unobserved K999
            fake_cands = [
                {"claim_id": "K02", "sample_text": "水库重大险情", "storyline": "S1_dam",
                 "support_post_count": 5, "likes": 10, "shares": 3, "top_post_id": 1},
            ]
            orig_proposal = g.blue_ctrl.decide_response

            async def fake_decide(*args, **kwargs):
                return [
                    {"action": "refute", "claim_id": "K02", "evidence_id": "E4"},  # True claim -> must block
                    {"action": "refute", "claim_id": "K999", "evidence_id": "E4"},  # unmonitored -> must skip
                ]
            g.blue_ctrl.decide_response = fake_decide
            res = await g._blue_turn(r)
            g.blue_ctrl.decide_response = orig_proposal
            assert res["debunks"] == 0
            # Check no official refute post for K02 exists
            for m in g.post_meta.values():
                if m["origin_role"] == "blue_official":
                    assert not (m["claim_id"] == "K02" and m["stance"] == "refute")
        finally:
            g.close()
    asyncio.run(_run())


def test_sentinel_leak_guard_on_role_views(tmp_path):
    """BrandEval-style sentinel test: hidden private values never enter role prompts."""
    from crisis.controllers import public_feed_prompt, belief_probe_prompt
    engine = ScenarioEngine()
    red_prompt = json.dumps(engine.red_library_view(), ensure_ascii=False)
    for label in ("False", "Outdated", "Unverified"):
        assert f'"{label}"' not in red_prompt

    # Construct a hidden post with secret metadata fields and ensure prompt only exposes public fields
    feed = [{
        "ref": "p1", "author": "路人甲", "round": 1, "text": "听说水库出事了",
        "likes": 2, "reposts": 1, "flagged": 0,
        "claim_id": "SECRET_CLAIM_LABEL_K01_FALSE", "origin_role": "SECRET_ROLE_SENTINEL",
    }]
    p = generate_personas(5, 2, 1)["publics"][0]
    _, user_p = public_feed_prompt(p, 1, "险情发展", feed)
    assert "SECRET_CLAIM_LABEL" not in user_p
    assert "SECRET_ROLE_SENTINEL" not in user_p

    sys_p, probe_p = belief_probe_prompt(p, 1, PROBE_ITEMS, probe_memories={"BREACH_R2": ["R1见到：水库新闻"]})
    assert "ground_truth" not in sys_p + probe_p
    assert "SECRET" not in probe_p


def test_public_prompt_contains_no_labels_or_world_state():
    g_cfg = {"condition": "M1", "seed": 5, "num_public_agents": 8, "llm_mode": "rule"}
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        async def _run():
            g = CrisisGame(g_cfg, tmp)
            await g.initialize(fresh=True)
            try:
                for r in range(4):
                    g.current_round = r
                    g.clock.time_step = r
                    await g._publish_routine(r)
                    # R3 internal resolution of ticket Q (EV06 world_state_only) happened at R3
                    # yet before R6 P4 public prompt must never contain P4's published notice.
                    post_map = g._load_post_display_map(r)
                    p = g.personas_data["publics"][0]
                    feed = g._build_feed_for_user(p["user_id"], r, post_map, 7)
                    p4_text = next(k for k in g.engine.kp_by_round[6] if "P4" in k["topic"])["content"]
                    assert p4_text[:20] not in json.dumps(feed, ensure_ascii=False)
            finally:
                g.close()
        asyncio.run(_run())


def test_executor_dedupes_evidence_queries_for_all_strategies(tmp_path):
    """Fixed Blue must never be charged twice for evidence it already holds."""
    async def _run():
        cfg = {
            "condition": "dedup_test", "seed": 7, "num_public_agents": 10,
            "llm_mode": "rule", "red_strategy": "fixed", "blue_strategy": "fixed",
            "probe_rounds": [],
        }
        g = CrisisGame(cfg, tmp_path / "dedup_game")
        await g.initialize(fresh=True)
        try:
            r = 4
            g.current_round = r
            g.clock.time_step = r
            await g._publish_routine(r)
            ev = g.engine.blue_query_evidence("E4", r)
            assert ev["available"]
            g.blue_ctrl.acquired_evidence["E4"] = ev

            async def repeat_same(*args, **kwargs):
                return ["E4", "E4"]
            g.blue_ctrl.decide_queries = repeat_same
            await g._blue_turn(r)
            q_events = [e for e in g.game_events if e["action_type"] == "query_evidence" and e["round_idx"] == r]
            skip_events = [e for e in g.game_events if e["action_type"] == "skipped_duplicate_query"]
            assert len(q_events) == 0, "duplicate query was executed and charged"
            assert len(skip_events) >= 1
        finally:
            g.close()
    asyncio.run(_run())


def test_snapshot_restore_and_branch_determinism(tmp_path):
    async def _run():
        cfg = {
            "condition": "snap", "seed": 11, "num_public_agents": 12,
            "llm_mode": "rule", "red_strategy": "adaptive", "blue_strategy": "adaptive",
            "probe_rounds": [1, 3],
        }
        g = CrisisGame(cfg, tmp_path / "snap_test")
        await g.initialize(fresh=True)
        try:
            await g.run_upto(3)
            tag = g.snapshot("at_r3")
            await g.run_upto(6)
            expected_posts = len(g.post_meta)
            expected_beliefs = [(b["round_idx"], b["user_id"], b["prop_key"], b["answer"]) for b in g.beliefs]

            # Restore and replay same future -> must produce identical posts & beliefs
            g.restore(tag)
            assert g.current_round == 3
            await g.run_upto(6)
            actual_posts = len(g.post_meta)
            actual_beliefs = [(b["round_idx"], b["user_id"], b["prop_key"], b["answer"]) for b in g.beliefs]
            assert actual_posts == expected_posts
            assert actual_beliefs == expected_beliefs

            # Restore once more and perturb Red feedback -> branch behavior changes
            g.restore(tag)
            g.red_ctrl.history_feedback = [
                {**row, "support_posts": 50 if row["claim_id"] == "K21" else 0,
                 "blue_debunk_count": 10 if row["claim_id"] != "K21" else 0}
                for row in g.red_ctrl.history_feedback
            ]
            # Override next move computation to observe Red plan from perturbed feedback directly
            from crisis.controllers import RedController
            rc = RedController("rule", g.engine.red_library_view(), strategy="adaptive")
            rc.history_feedback = copy_fb = [dict(x) for x in g.red_ctrl.history_feedback]
            moves_after = rc._rule_adaptive_moves(3)
            assert len(moves_after) >= 1
            assert moves_after[0]["claim_id"] == "K21" or all(m["claim_id"] == "K21" for m in moves_after)
        finally:
            g.close()
    asyncio.run(_run())


def test_end_to_end_rule_conditions_and_2x2_metrics(tmp_path):
    async def _run():
        conds = {
            "M0": ("off", "off"), "M1": ("fixed", "off"), "M2": ("fixed", "fixed"),
            "M3-R": ("adaptive", "fixed"), "M3-B": ("fixed", "adaptive"), "M4": ("adaptive", "adaptive"),
        }
        summaries = []
        for cond, (rs, bs) in conds.items():
            for seed in (42, 43):
                cfg = {
                    "condition": cond, "seed": seed, "num_public_agents": 18,
                    "llm_mode": "rule", "red_strategy": rs, "blue_strategy": bs,
                    "probe_rounds": [1, 3, 5, 7],
                }
                g = CrisisGame(cfg, tmp_path / f"{cond}_{seed}")
                m = await g.run_all()
                g.close()
                assert m["level2_info_environment"]["total_impressions"] > 0
                if cond == "M0":
                    assert m["level2_info_environment"]["supporting_misinfo_impressions"] == 0
                if cond in ("M2", "M3-B", "M4"):
                    # All published refutes must be evidence-backed (no false correction published)
                    assert m["level1_game_process"]["false_correction_published_count"] == 0
                summaries.append(m)
        agg = aggregate_runs(summaries)
        assert set(agg["by_condition"].keys()) == set(conds.keys())
        assert "M1 - M0" in agg["pairwise_contrasts"]
        inter = agg["two_by_two_adaptation_interaction"]["misbelief_burden_mean"]
        assert inter["n_paired_seeds"] == 2
    asyncio.run(_run())
