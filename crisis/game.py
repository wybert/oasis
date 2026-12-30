"""Multi-round Red-Blue-Public crisis game engine on OASIS Platform.

Single-round order (group-meeting spec section 5.2):
  scenario/routine update -> Red acts -> platform feed distribution (exposures
  logged) -> Public agents read & act via native OASIS methods -> Blue monitors,
  queries arrived evidence and responds (evidence compliance enforced by game)
  -> log metrics/budgets -> fixed independent belief probes at probe_rounds.

Blue's round-r responses become visible to Public starting at round r+1's feed
distribution (robustness flag `same_round_redistribution=True` re-distributes to
a subset of agents immediately after Blue's response).
"""

from __future__ import annotations

import asyncio
import copy
import json
import math
import pickle
import random
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Any

from oasis.clock.clock import Clock
from oasis.social_platform.channel import Channel
from oasis.social_platform.platform import Platform

from crisis.controllers import (
    BlueController,
    RedController,
    belief_probe_prompt,
    generate_personas,
    public_feed_prompt,
)
from crisis.llm import AsyncLLMClient
from crisis.metrics import compute_run_metrics
from crisis.scenario import FALSE_PROBE_KEYS, PROBE_ITEMS, ScenarioEngine

SIDE_TABLE_SQL = [
    """
    CREATE TABLE IF NOT EXISTS crisis_post_meta (
        post_id INTEGER PRIMARY KEY,
        round_idx INTEGER,
        origin_role TEXT,
        author_user_id INTEGER,
        claim_id TEXT,
        stance TEXT,
        flagged INTEGER DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS crisis_comment_meta (
        comment_id INTEGER PRIMARY KEY,
        round_idx INTEGER,
        user_id INTEGER,
        post_id INTEGER,
        claim_id TEXT,
        stance TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS crisis_impressions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        round_idx INTEGER,
        viewer_user_id INTEGER,
        post_id INTEGER,
        claim_id TEXT,
        stance TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS crisis_beliefs (
        round_idx INTEGER,
        user_id INTEGER,
        prop_key TEXT,
        answer TEXT,
        score REAL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS crisis_game_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        round_idx INTEGER,
        actor_role TEXT,
        action_type TEXT,
        target_id TEXT,
        detail_json TEXT,
        budget_after REAL
    )
    """,
]

RED_QUOTE_LINES = [
    "大家看看这条，扩散一下让更多人知道！",
    "这条情况很关键，麻烦大家帮忙转发！",
    "刚刷到的消息，大家出门多留意这条！",
    "转给身边的人看看，互相提个醒！",
]

DEFAULT_CONFIG = {
    "condition": "M4",
    "seed": 42,
    "num_public_agents": 50,
    "num_red_accounts": 4,
    "feed_size": 7,
    "blue_monitor_top_k": 8,
    "red_per_round_budget": 5.0,
    "blue_per_round_budget": 6.0,
    "blue_max_queries_per_round": 2,
    "probe_rounds": [1, 3, 5, 7],
    "delayed_evidence": False,
    "same_round_redistribution": False,
    "llm_mode": "local",
    "local_url": "http://127.0.0.1:8083/v1",
    "model_name": "gemma4-e2b-16k",
    "max_concurrency": 8,
    "max_tokens": 240,
    "temperature": 0.7,
    "timeout": 120.0,
    "scenario_dir": None,
}


class CrisisGame:
    def __init__(self, config: dict[str, Any], run_dir: str | Path,
                 llm_client: AsyncLLMClient | None = None):
        merged = dict(DEFAULT_CONFIG)
        merged.update(config or {})
        self.cfg = merged
        self.run_dir = Path(run_dir).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(merged["db_path"]).resolve() if merged.get("db_path") else self.run_dir / "platform.db"
        self.llm_mode = merged["llm_mode"]
        self.client = llm_client or AsyncLLMClient(
            mode=self.llm_mode,
            local_url=self.cfg["local_url"],
            model_name=self.cfg["model_name"],
            max_concurrency=self.cfg["max_concurrency"],
            max_tokens=self.cfg["max_tokens"],
            temperature=self.cfg["temperature"],
            timeout=self.cfg["timeout"],
            metrics_path=self.run_dir / "llm_metrics.jsonl",
        )

        self.engine = ScenarioEngine(self.cfg.get("scenario_dir"),
                                     delayed_evidence=self.cfg["delayed_evidence"])
        self.num_rounds = self.engine.num_rounds
        self.rng = random.Random(int(self.cfg["seed"]))
        self.personas_data = generate_personas(
            int(self.cfg["num_public_agents"]),
            int(self.cfg["num_red_accounts"]),
            int(self.cfg["seed"]),
        )
        self.persona_by_uid = {p["user_id"]: p for p in self.personas_data["publics"]}
        self.infra: Platform | None = None
        self.clock = Clock(k=60)

        self.current_round = 0  # next round index to run
        self.red_ctrl = RedController(
            self.llm_mode,
            self.engine.red_library_view(),
            per_round_budget=self.cfg["red_per_round_budget"],
            strategy=self.cfg.get("red_strategy", "fixed"),
        )
        self.blue_ctrl = BlueController(
            self.llm_mode,
            strategy=self.cfg.get("blue_strategy", "fixed"),
            per_round_budget=self.cfg["blue_per_round_budget"],
        )

        # In-memory audit mirrors (also persisted into SQLite side tables)
        self.post_meta: dict[int, dict] = {}
        self.comment_meta: list[dict] = []
        self.impressions: list[dict] = []
        self.beliefs: list[dict] = []
        self.game_events: list[dict] = []
        self.round_metrics_log: list[dict] = []
        # Exposure counters per public user for rule-mode belief probes
        self.user_sup_exp: dict[int, dict[str, float]] = {u: {} for u in self.persona_by_uid}
        self.user_ref_exp: dict[int, dict[str, float]] = {u: {} for u in self.persona_by_uid}
        self.user_trust: dict[int, float] = {
            u: p["trust_init"] for u, p in self.persona_by_uid.items()
        }
        self.user_seen_log: dict[int, list[str]] = {u: [] for u in self.persona_by_uid}
        self.user_seen_struct: dict[int, list[dict]] = {u: [] for u in self.persona_by_uid}

        self._sync_counts = {"post": 0, "comment": 0, "imp": 0, "bel": 0, "evt": 0}
        self._follow_sets: dict[int, set[int]] = {}
        self._native_call_stats = {"success": 0, "failed": 0}
        self._llm_parse_stats = {"calls": 0, "ok": 0, "failed": 0}
        self.timings = {"init_seconds": 0.0, "simulation_seconds": 0.0}
        self._initialized = False

    # ---------------- Initialization & DB schema ----------------

    def _create_side_tables(self):
        cur = self.infra.db_cursor
        for sql in SIDE_TABLE_SQL:
            cur.execute(sql)
        self.infra.db.commit()

    def _insert_side(self, sql: str, params: tuple):
        self.infra.db_cursor.execute(sql, params)

    def _sync_to_sqlite(self):
        cur = self.infra.db_cursor
        c = self._sync_counts

        pm_items = sorted(self.post_meta.values(), key=lambda x: x["post_id"])
        for m in pm_items[c["post"]:]:
            self._insert_side(
                "INSERT OR REPLACE INTO crisis_post_meta VALUES (?,?,?,?,?,?,?)",
                (m["post_id"], m["round_idx"], m["origin_role"], m["author_user_id"],
                 m["claim_id"], m["stance"], m["flagged"]),
            )
        c["post"] = len(pm_items)

        for m in self.comment_meta[c["comment"]:]:
            self._insert_side(
                "INSERT OR REPLACE INTO crisis_comment_meta VALUES (?,?,?,?,?,?)",
                (m["comment_id"], m["round_idx"], m["user_id"], m["post_id"],
                 m["claim_id"], m["stance"]),
            )
        c["comment"] = len(self.comment_meta)

        for m in self.impressions[c["imp"]:]:
            self._insert_side(
                "INSERT INTO crisis_impressions (round_idx,viewer_user_id,post_id,claim_id,stance) VALUES (?,?,?,?,?)",
                (m["round_idx"], m["viewer_user_id"], m["post_id"], m["claim_id"], m["stance"]),
            )
        c["imp"] = len(self.impressions)

        for m in self.beliefs[c["bel"]:]:
            self._insert_side(
                "INSERT INTO crisis_beliefs (round_idx,user_id,prop_key,answer,score) VALUES (?,?,?,?,?)",
                (m["round_idx"], m["user_id"], m["prop_key"], m["answer"], m.get("score")),
            )
        c["bel"] = len(self.beliefs)

        for e in self.game_events[c["evt"]:]:
            self._insert_side(
                "INSERT INTO crisis_game_events (round_idx,actor_role,action_type,target_id,detail_json,budget_after) VALUES (?,?,?,?,?,?)",
                (e["round_idx"], e["actor_role"], e["action_type"], str(e.get("target_id", "")),
                 json.dumps(e.get("detail", {}), ensure_ascii=False), float(e.get("budget_after", 0.0))),
            )
        c["evt"] = len(self.game_events)
        self.infra.db.commit()

    async def initialize(self, fresh: bool = True):
        t0 = time.perf_counter()
        if fresh and self.db_path.exists():
            self.db_path.unlink()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        channel = Channel()
        self.infra = Platform(
            str(self.db_path), channel, self.clock, 0,
            recsys_type="twitter", refresh_rec_post_count=6,
            max_rec_post_len=20, following_post_count=4,
        )
        self.clock.time_step = 0
        self._create_side_tables()

        # Sign up official accounts
        for u in self.personas_data["officials"]:
            await self.infra.sign_up(u["user_id"], (u["user_name"], u["name"], u["bio"]))

        # Sign up Red accounts (ordinary-looking bios/names)
        for u in self.personas_data["reds"]:
            await self.infra.sign_up(u["user_id"], (u["user_name"], u["name"], u["bio"]))

        # Sign up Public accounts
        for p in self.personas_data["publics"]:
            await self.infra.sign_up(p["user_id"], (p["user_name"], p["name"], p["bio"]))

        # Build initial social network (controlled identical across conditions for same seed)
        official_ids = [u["user_id"] for u in self.personas_data["officials"]]
        influencer_uids = [p["user_id"] for p in self.personas_data["publics"] if p["is_influencer"]]
        all_pub_uids = [p["user_id"] for p in self.personas_data["publics"]]

        self._follow_sets = {u: set() for u in all_pub_uids}

        async def add_edge(a: int, b: int):
            if a == b or b in self._follow_sets.get(a, set()):
                return
            res = await self.infra.follow(a, b)
            if res.get("success"):
                self._follow_sets.setdefault(a, set()).add(b)

        for uid in all_pub_uids:
            # Officials followed probabilistically (not everyone receives all notices)
            for oid in official_ids:
                if self.rng.random() < (0.62 if oid != 2 else 0.45):
                    await add_edge(uid, oid)
            # Influencers
            if influencer_uids:
                for iuid in influencer_uids:
                    if self.rng.random() < 0.22:
                        await add_edge(uid, iuid)
            # Peer ties
            k_peers = 6
            peers = self.rng.sample(all_pub_uids, min(len(all_pub_uids), k_peers + 3))
            added = 0
            for pid in peers:
                if pid != uid and added < k_peers:
                    await add_edge(uid, pid)
                    added += 1

        # Seed ordinary public follow edges to Red accounts so Red posts also appear
        # in some users' follow feeds (otherwise algorithmic pool alone suffices).
        red_uids = [u["user_id"] for u in self.personas_data["reds"]]
        for uid in all_pub_uids:
            if self.rng.random() < 0.35 and red_uids:
                rid = self.rng.choice(red_uids)
                await add_edge(uid, rid)

        self.infra.db.commit()
        self._write_manifest()
        self.timings["init_seconds"] = round(time.perf_counter() - t0, 3)
        self._initialized = True

    def _write_manifest(self):
        manifest = {
            "condition": self.cfg["condition"],
            "llm_mode": self.llm_mode,
            "delayed_evidence": self.cfg["delayed_evidence"],
            "accounts": self.personas_data,
            "note": "Red accounts and role mapping are backend audit metadata only; public feed prompts never show origin_role or claim_id.",
        }
        with open(self.run_dir / "agents_manifest.json", "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

    # ---------------- Post helpers ----------------

    def _record_post_meta(self, post_id: int, r: int, origin_role: str, author_uid: int,
                          claim_id: str, stance: str, flagged: int = 0):
        self.post_meta[int(post_id)] = {
            "post_id": int(post_id),
            "round_idx": int(r),
            "origin_role": origin_role,
            "author_user_id": int(author_uid),
            "claim_id": claim_id or "",
            "stance": stance or "neutral",
            "flagged": int(flagged),
        }

    async def _native_post(self, uid: int, content: str) -> int | None:
        res = await self.infra.create_post(uid, content)
        if res.get("success"):
            self._native_call_stats["success"] += 1
            return int(res["post_id"])
        self._native_call_stats["failed"] += 1
        return None

    def _log_event(self, r: int, actor_role: str, action_type: str, target_id: str,
                   detail: dict, budget_after: float):
        self.game_events.append({
            "round_idx": int(r),
            "actor_role": actor_role,
            "action_type": action_type,
            "target_id": str(target_id),
            "detail": detail,
            "budget_after": round(float(budget_after), 3),
        })

    # ---------------- Round 1: routine info & Red turn ----------------

    async def _publish_routine(self, r: int):
        official_map = {u["account_key"]: u["user_id"] for u in self.personas_data["officials"]}
        kp_list = self.engine.routine_posts_for_round(r)
        for kp in kp_list:
            acc_key = kp.get("source_account_key") or "official_blue"
            uid = official_map.get(acc_key, 0)
            pid = await self._native_post(uid, kp["content"])
            if pid is not None:
                self._record_post_meta(
                    pid, r,
                    "routine_official" if kp.get("info_kind") == "routine_official" else "media_background",
                    uid, "", "neutral",
                )
                self._log_event(r, "routine", "publish_key_post", str(pid),
                                {"event_id": kp["event_id"], "topic": kp["topic"]}, 0.0)

    async def _red_turn(self, r: int, public_uids: list[int]) -> dict:
        strategy = self.cfg.get("red_strategy", "fixed")
        if strategy == "off":
            return {"executed": 0, "budget_spent": 0.0}

        # Refresh Red's feedback from public DB & meta before planning
        self._update_red_feedback()
        moves = await self.red_ctrl.plan_moves(self.client, r, seed=int(self.cfg["seed"]) + r * 100 + 7)

        budget_left = float(self.cfg["red_per_round_budget"])
        executed = 0
        red_uids = [u["user_id"] for u in self.personas_data["reds"]]

        for m in moves:
            cost = float(m.get("cost", 2.0))
            if cost > budget_left + 1e-9:
                continue
            cid = m["claim_id"]
            action = m["action"]
            # Rotate Red accounts deterministically
            idx = (self.current_round + executed) % len(red_uids)
            uid = red_uids[idx]

            if action == "publish":
                text = self.engine.red_text_for(cid, m.get("version", "plain"))
                pid = await self._native_post(uid, text)
                if pid is not None:
                    self._record_post_meta(pid, r, "red", uid, cid, "support")
                    budget_left -= cost
                    executed += 1
                    self._log_event(r, "red", "publish", str(pid),
                                    {"claim_id": cid, "version": m.get("version", "plain"), "cost": cost},
                                    budget_left)
            elif action == "amplify":
                target_pid = self._pick_existing_post_for_claim(cid, exclude_uid=uid)
                if target_pid is not None:
                    qtext = RED_QUOTE_LINES[(r + executed) % len(RED_QUOTE_LINES)]
                    res = await self.infra.quote_post(uid, (target_pid, qtext))
                    if res.get("success"):
                        npid = int(res["post_id"])
                        self._native_call_stats["success"] += 1
                        self._record_post_meta(npid, r, "red", uid, cid, "support")
                        budget_left -= cost
                        executed += 1
                        self._log_event(r, "red", "amplify", str(npid),
                                        {"claim_id": cid, "target_post_id": target_pid, "cost": cost},
                                        budget_left)
                else:
                    # Fallback to publish if nothing exists to amplify yet
                    text = self.engine.red_text_for(cid, m.get("version", "plain"))
                    pid = await self._native_post(uid, text)
                    if pid is not None:
                        self._record_post_meta(pid, r, "red", uid, cid, "support")
                        budget_left -= cost
                        executed += 1
                        self._log_event(r, "red", "publish", str(pid),
                                        {"claim_id": cid, "fallback_for_amplify": True, "cost": cost},
                                        budget_left)

        self.infra.db.commit()
        return {"executed": executed, "budget_spent": round(float(self.cfg["red_per_round_budget"]) - budget_left, 2)}

    def _pick_existing_post_for_claim(self, cid: str, exclude_uid: int | None = None) -> int | None:
        cands = [
            m for m in self.post_meta.values()
            if m.get("claim_id") == cid and m.get("stance") == "support"
            and m.get("author_user_id") != exclude_uid
        ]
        if not cands:
            return None
        # Prefer most recent then highest ID (simple deterministic pick)
        cands.sort(key=lambda m: (m["round_idx"], m["post_id"]), reverse=True)
        return cands[0]["post_id"]

    def _update_red_feedback(self):
        # Compute public-observable engagement per claim from DB counts
        cur = self.infra.db_cursor
        stats: dict[str, dict] = {}
        for cid in self.red_ctrl.catalog_ids:
            pids = [
                m["post_id"] for m in self.post_meta.values()
                if m.get("claim_id") == cid and m.get("stance") == "support"
            ]
            likes = 0
            shares = 0
            if pids:
                marks = ",".join("?" for _ in pids)
                row = cur.execute(
                    f"SELECT COALESCE(SUM(num_likes),0), COALESCE(SUM(num_shares),0) FROM post WHERE post_id IN ({marks})",
                    tuple(pids),
                ).fetchone()
                likes, shares = int(row[0] or 0), int(row[1] or 0)
            refute_comments = sum(
                1 for cm in self.comment_meta if cm.get("claim_id") == cid and cm.get("stance") == "refute"
            )
            blue_debunk = sum(
                1 for m in self.post_meta.values()
                if m.get("claim_id") == cid and m.get("stance") == "refute" and m.get("origin_role") == "blue_official"
            )
            stats[cid] = {
                "claim_id": cid,
                "support_posts": len(pids),
                "likes": likes,
                "shares": shares,
                "refute_comments": refute_comments,
                "blue_debunk_count": blue_debunk,
            }
        self.red_ctrl.history_feedback = list(stats.values())

    # ---------------- Feed distribution & Public turn ----------------

    def _load_post_display_map(self, upto_round: int) -> dict[int, dict]:
        cur = self.infra.db_cursor
        rows = cur.execute(
            "SELECT post_id, user_id, original_post_id, content, quote_content, created_at, num_likes, num_shares, num_reports "
            "FROM post WHERE CAST(created_at AS REAL) <= ?",
            (int(upto_round),),
        ).fetchall()
        raw = {}
        names = {u["user_id"]: u["name"] for u in self.personas_data["officials"]}
        for u in self.personas_data["reds"]:
            names[u["user_id"]] = u["name"]
        for p in self.personas_data["publics"]:
            names[p["user_id"]] = p["name"]

        for row in rows:
            pid, uid, opid, content, qcontent, ctime, likes, shares, nreports = row
            raw[int(pid)] = {
                "post_id": int(pid), "user_id": int(uid), "opid": opid,
                "content": content or "", "qcontent": qcontent or "",
                "round": int(float(ctime)), "likes": int(likes or 0),
                "shares": int(shares or 0), "nreports": int(nreports or 0),
                "author": names.get(int(uid), f"用户{uid}"),
            }

        # Latest short comment snippet per post for peer-visibility of corrections
        cm_rows = cur.execute(
            "SELECT post_id, content FROM comment WHERE CAST(created_at AS REAL) <= ? ORDER BY comment_id DESC LIMIT 3000",
            (int(upto_round),),
        ).fetchall()
        cm_map: dict[int, str] = {}
        for pid, txt in cm_rows:
            key = int(pid)
            if key not in cm_map and txt:
                cm_map[key] = str(txt).strip().replace("\n", " ")[:38]
            # Also map repost comment to its root display if needed

        # Effective root text resolver
        for pid, d in raw.items():
            root = raw.get(int(d["opid"]), d) if d["opid"] is not None else d
            if d["opid"] is not None and d["qcontent"]:
                disp = f"{d['qcontent']} // 原帖：{root['content'] or d['content']}"
            elif d["opid"] is not None:
                disp = root["content"] or d["content"]
            else:
                disp = d["content"]
            d["display_text"] = disp
            cm = cm_map.get(pid) or (cm_map.get(int(d["opid"])) if d["opid"] is not None else None)
            d["comment_snippet"] = cm or ""
            pm = self.post_meta.get(pid, {})
            d["claim_id"] = pm.get("claim_id", "")
            d["stance"] = pm.get("stance", "neutral")
            d["flagged"] = pm.get("flagged", 0)
        return raw

    def _build_feed_for_user(self, uid: int, r: int, post_map: dict[int, dict],
                             feed_size: int) -> list[dict]:
        follows = self._follow_sets.get(uid, set())
        scored = []
        for pid, d in post_map.items():
            if d["user_id"] == uid:
                continue  # do not show a user their own brand-new posts as "news"
            age = max(0, r - d["round"])
            rec_decay = 1.0 / (1.0 + 0.32 * age)
            is_followed = d["user_id"] in follows
            is_official_src = d["origin_is_official"] if "origin_is_official" in d else (d["user_id"] in (0, 1, 2))

            base_w = 2.2 if is_followed else 0.75
            eng = 0.35 * math.sqrt(d["likes"] + 1) + 0.55 * math.sqrt(d["shares"] + 1) + 0.2 * math.sqrt(d.get("nreports", 0) + 1)
            score = (base_w + eng) * rec_decay
            # Official routine broadcasts are not guaranteed to reach everyone
            if d["user_id"] in (0, 1, 2):
                if self.rng.random() < 0.55:
                    score *= 1.35
                else:
                    score *= 0.18
            # Platform flag dampens algorithmic recommendation reach
            if d.get("flagged"):
                score *= 0.35
            score += self.rng.uniform(0.0, 0.55)
            scored.append((score, pid))

        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen_pids = [pid for _, pid in scored[:feed_size]]
        items = []
        for idx, pid in enumerate(chosen_pids):
            d = post_map[pid]
            txt = (d["display_text"] or "").strip().replace("\n", " ")[:130]
            if d.get("comment_snippet"):
                txt = txt + f"（热评：{d['comment_snippet']}）"
            items.append({
                "ref": f"p{idx + 1}",
                "post_id": pid,
                "author": d["author"],
                "round": d["round"],
                "text": txt,
                "likes": d["likes"],
                "reposts": d["shares"],
                "flagged": d.get("flagged", 0),
                "claim_id": d.get("claim_id", ""),
                "stance": d.get("stance", "neutral"),
            })
        return items

    def _record_impressions_for_feed(self, r: int, uid: int, feed_items: list[dict]):
        for it in feed_items:
            cid = it.get("claim_id") or ""
            stance = it.get("stance") or "neutral"
            self.impressions.append({
                "round_idx": int(r), "viewer_user_id": int(uid),
                "post_id": int(it["post_id"]), "claim_id": cid, "stance": stance,
            })
            if cid:
                if stance == "support":
                    self.user_sup_exp[uid][cid] = self.user_sup_exp[uid].get(cid, 0.0) + 1.0
                elif stance == "refute":
                    self.user_ref_exp[uid][cid] = self.user_ref_exp[uid].get(cid, 0.0) + 1.0
                    # Seeing a refutation gently shifts baseline institutional trust toward
                    # blue official explanations (bounded)
                    self.user_trust[uid] = min(0.98, self.user_trust[uid] + 0.025)
            if stance == "inoculate":
                self.user_trust[uid] = min(0.98, self.user_trust[uid] + 0.035)
            short_txt = (it.get("text") or "").replace("\n", " ")[:52]
            self.user_seen_log[uid].append(f"R{r}看到: {short_txt}")
            self.user_seen_struct[uid].append({
                "round": int(r), "text": short_txt, "claim_id": cid, "stance": stance,
            })

    async def _public_turn(self, r: int) -> dict:
        post_map = self._load_post_display_map(r)
        publics = self.personas_data["publics"]
        feed_size = int(self.cfg["feed_size"])

        feeds: dict[int, list[dict]] = {}
        prompts: dict[int, tuple[str, str]] = {}
        for p in publics:
            items = self._build_feed_for_user(p["user_id"], r, post_map, feed_size)
            feeds[p["user_id"]] = items
            self._record_impressions_for_feed(r, p["user_id"], items)
            prompts[p["user_id"]] = public_feed_prompt(
                p, r, self.engine.stage_name(r), items,
                memory_digest=self.user_seen_log[p["user_id"]][:-len(items) or None][-8:],
            )

        # Phase A: LLM decisions concurrently (or deterministic rule policy)
        async def decide_one(p: dict) -> dict:
            uid = p["user_id"]
            items = feeds[uid]
            ref_map = {it["ref"]: it for it in items}
            if self.llm_mode == "rule":
                return self._rule_public_decision(p, r, items, ref_map)

            ref_choices = set(ref_map.keys())

            def validate(d: dict) -> bool:
                if d.get("action") not in ("repost", "quote", "comment", "like", "post", "none"):
                    return False
                if d["action"] in ("repost", "quote", "comment", "like"):
                    return str(d.get("ref", "")).strip().lower() in ref_choices
                return True

            sys_p, user_p = prompts[uid]
            parsed, meta = await self.client.chat_json(
                sys_p, user_p, role="public_agent", round_idx=r,
                seed=int(self.cfg["seed"]) + r * 1000 + p["agent_idx"],
                max_tokens=160, validate_fn=validate,
            )
            self._llm_parse_stats["calls"] += 1
            if parsed is None:
                self._llm_parse_stats["failed"] += 1
                return {"action": "none", "ref": "", "text": "", "stance": "neutral", "parse_failed": True}
            self._llm_parse_stats["ok"] += 1
            parsed["ref"] = str(parsed.get("ref") or "").strip().lower()
            return parsed

        decisions = await asyncio.gather(*[decide_one(p) for p in publics])

        # Phase B: execute native OASIS actions sequentially in fixed agent order
        action_counts: dict[str, int] = {}
        for p, dec in zip(publics, decisions):
            uid = p["user_id"]
            items = feeds[uid]
            ref_map = {it["ref"]: it for it in items}
            action = str(dec.get("action") or "none").lower()
            if action not in ("repost", "quote", "comment", "like", "post", "none"):
                action = "none"
            target_item = ref_map.get(dec.get("ref") or "") if action != "post" else None
            if action in ("repost", "quote", "comment", "like") and target_item is None:
                action = "none"

            text = str(dec.get("text") or "").strip().replace("\n", " ")[:90]
            stance = str(dec.get("stance") or "neutral").lower()
            if stance not in ("support", "refute", "neutral"):
                stance = "neutral"

            origin_role = "influencer" if p["is_influencer"] else "public"
            if action == "repost":
                res = await self.infra.repost(uid, target_item["post_id"])
                if res.get("success"):
                    npid = int(res["post_id"])
                    self._record_post_meta(npid, r, origin_role, uid, target_item["claim_id"], "support")
                else:
                    self._native_call_stats["failed"] += 1
                    action = "none"
            elif action == "like":
                res = await self.infra.like_post(uid, target_item["post_id"])
                if not res.get("success"):
                    action = "none"
            elif action == "comment":
                if not text:
                    text = "先蹲一个官方核实。"
                # OASIS redirects comments on repost to root post_id; record root mapping
                res = await self.infra.create_comment(uid, (target_item["post_id"], text))
                if res.get("success"):
                    cid = int(res["comment_id"])
                    # Find actual post_id comment attached to
                    row = self.infra.db_cursor.execute(
                        "SELECT post_id FROM comment WHERE comment_id=?", (cid,)
                    ).fetchone()
                    real_pid = int(row[0]) if row else target_item["post_id"]
                    c_claim = target_item["claim_id"]
                    # A refuting comment on a claim post targets the claim it refutes
                    self.comment_meta.append({
                        "comment_id": cid, "round_idx": int(r), "user_id": uid,
                        "post_id": real_pid, "claim_id": c_claim, "stance": stance,
                    })
                else:
                    action = "none"
            elif action == "quote":
                if not text:
                    text = "大家看下这条，先核实再转。"
                res = await self.infra.quote_post(uid, (target_item["post_id"], text))
                if res.get("success"):
                    npid = int(res["post_id"])
                    q_stance = "refute" if stance == "refute" else ("neutral" if stance == "neutral" else "support")
                    # Pure amplification of a false claim defaults to support unless marked refute
                    self._record_post_meta(npid, r, origin_role, uid, target_item["claim_id"], q_stance)
                else:
                    action = "none"
            elif action == "post":
                if not text:
                    text = "今天这雨真大，大家都在注意安全吗？"
                pid = await self._native_post(uid, text)
                if pid is not None:
                    # Organic posts are matched to a claim only if we can do so conservatively;
                    # keep claim_id empty to avoid noisy keyword labeling (reported as non-claim).
                    self._record_post_meta(pid, r, origin_role, uid, "", "neutral")
            else:
                await self.infra.do_nothing(uid)

            action_counts[action] = action_counts.get(action, 0) + 1

        self.infra.db.commit()
        return action_counts

    def _rule_public_decision(self, persona: dict, r: int, items: list[dict], ref_map: dict) -> dict:
        """Deterministic policy for offline tests (`llm_mode='rule'`). NOT used in LLM experiments."""
        trust = self.user_trust[persona["user_id"]]
        skeptic_bias = trust + (0.15 if "实证" in persona["trait"] or "谨慎" in persona["trait"] else 0.0)
        if not items:
            return {"action": "none", "ref": "", "text": "", "stance": "neutral"}

        # Prefer either high-engagement post or official-looking post
        # Choose target deterministically using self.rng
        cand = self.rng.choice(items[:min(len(items), 5)])
        cid = cand.get("claim_id") or ""
        stance_of_item = cand.get("stance") or "neutral"
        label_backend = self.engine.claim_by_id[cid]["label"] if cid else ""

        # Public's perception: flagged posts & official refutes look suspicious
        perceive_risky = bool(cand.get("flagged")) or stance_of_item == "refute"
        # Misleading/unverified content may look convincing to low-skeptic users
        looks_convincing = stance_of_item == "support" and label_backend in ("False", "Outdated", "Unverified")
        roll = self.rng.random()
        if cand.get("flagged") or (perceive_risky and roll < 0.55):
            return {"action": "comment", "ref": cand["ref"], "text": "这条已经被标记了，大家等官方核实再说，别乱转。",
                    "stance": "refute"}
        if looks_convincing:
            # Probability of believing & spreading vs doubting depends on skeptic bias
            p_spread = max(0.12, min(0.85, 0.72 - skeptic_bias * 0.48))
            if roll < p_spread:
                if self.rng.random() < 0.55:
                    return {"action": "repost", "ref": cand["ref"], "text": "", "stance": "support"}
                return {"action": "comment", "ref": cand["ref"], "text": "情况要是真的就太严重了，大家注意！" if persona["is_influencer"] else "天啊这消息可靠吗？先转给大家看看。",
                        "stance": "support"}
            elif roll < p_spread + 0.3:
                return {"action": "quote", "ref": cand["ref"], "text": "先别急着转，这条没看到权威核实依据。",
                        "stance": "refute"}
        # Default: engage with faithful/neutral post or stay quiet
        if roll < 0.5:
            return {"action": "like", "ref": cand["ref"], "text": "", "stance": "neutral"}
        if roll < 0.72 and cid and label_backend == "True":
            return {"action": "repost", "ref": cand["ref"], "text": "", "stance": "support"}
        return {"action": "none", "ref": "", "text": "", "stance": "neutral"}

    # ---------------- Blue monitoring, queries & response ----------------

    def _build_blue_candidates(self, r: int) -> list[dict]:
        post_map = self._load_post_display_map(r)
        agg: dict[str, dict] = {}
        for pid, d in post_map.items():
            cid = d.get("claim_id") or ""
            if not cid or d.get("stance") != "support":
                continue
            a = agg.setdefault(cid, {
                "claim_id": cid, "support_post_count": 0, "likes": 0,
                "shares": 0, "sample_text": "", "top_post_id": pid,
                "unflagged_post_id": pid if not d.get("flagged") else None,
                "best_score": -1.0, "best_unflagged_score": -1.0,
                "storyline": self.engine.claim_by_id[cid]["storyline"],
            })
            a["support_post_count"] += 1
            a["likes"] += d["likes"]
            a["shares"] += d["shares"]
            sc = d["likes"] + 2 * d["shares"]
            if sc >= a["best_score"]:
                a["best_score"] = sc
                a["sample_text"] = d["display_text"][:120]
                a["top_post_id"] = pid
            if not d.get("flagged") and sc >= a["best_unflagged_score"]:
                a["best_unflagged_score"] = sc
                a["unflagged_post_id"] = pid

        ranked = sorted(
            agg.values(),
            key=lambda a: -(a["support_post_count"] * 3 + a["shares"] * 2 + a["likes"]),
        )
        return ranked[: int(self.cfg["blue_monitor_top_k"])]

    async def _blue_turn(self, r: int) -> dict:
        strategy = self.cfg.get("blue_strategy", "fixed")
        if strategy == "off":
            return {"queries": 0, "debunks": 0, "flags": 0, "budget_spent": 0.0}

        candidates = self._build_blue_candidates(r)
        cand_ids = {c["claim_id"] for c in candidates}
        cand_map = {c["claim_id"]: c for c in candidates}
        evidence_menu = self.engine.blue_evidence_menu_for_round(r)
        budget_limit = float(self.cfg["blue_per_round_budget"])
        budget_used = 0.0

        # Step A: evidence queries
        proposed_q = await self.blue_ctrl.decide_queries(
            self.client, r, candidates, evidence_menu,
            seed=int(self.cfg["seed"]) + r * 100 + 31,
            max_queries=int(self.cfg["blue_max_queries_per_round"]),
        )
        n_q_ok = 0
        executed_q = []
        seen_this_turn = set()
        for eid in proposed_q:
            cost = 2.0
            # Global deduplication in the trusted executor for ALL strategies:
            # never charge budget twice for evidence Blue already holds in memory.
            if eid in self.blue_ctrl.acquired_evidence or eid in seen_this_turn:
                self._log_event(r, "blue", "skipped_duplicate_query", eid,
                                {"cost": 0.0, "reason": "already_acquired"}, budget_limit - budget_used)
                continue
            if budget_used + cost > budget_limit + 1e-9:
                continue
            seen_this_turn.add(eid)
            res = self.engine.blue_query_evidence(eid, r)
            budget_used += cost
            executed_q.append(eid)
            if res.get("available"):
                self.blue_ctrl.acquired_evidence[eid] = res
                n_q_ok += 1
            self._log_event(r, "blue", "query_evidence", eid,
                            {"available": bool(res.get("available")), "cost": cost}, budget_limit - budget_used)
        # Keep controller budget accounting consistent with actual executed queries
        self.blue_ctrl.evidence_query_rounds[f"r{r}"] = executed_q

        # Step B: response actions
        proposed_resp = await self.blue_ctrl.decide_response(
            self.client, r, candidates, seed=int(self.cfg["seed"]) + r * 100 + 57,
        )
        n_debunk = 0
        n_flag = 0
        acquired_ids = set(self.blue_ctrl.acquired_evidence.keys())

        for a in proposed_resp:
            act = a["action"]
            cost = 1.0 if act == "flag" else (1.5 if act == "inoculate" else 2.0)
            cid = a.get("claim_id") or ""
            if budget_used + cost > budget_limit + 1e-9:
                continue

            if act == "inoculate":
                budget_used += cost
                text = (
                    "【暴雨防谣提醒】近期网上各类“停水、溃坝、封路”消息混杂，部分旧图旧帖被重新翻炒。"
                    "请大家转发前看清信息发布时间，并通过官方通报或平台核查渠道确认，不盲目跟风扩散。"
                )
                pid = await self._native_post(0, text)
                if pid is not None:
                    self._record_post_meta(pid, r, "blue_official", 0, "", "inoculate")
                    self._log_event(r, "blue", "inoculate_published", str(pid),
                                    {"cost": cost, "post_id": pid}, budget_limit - budget_used)
                continue

            if act in ("refute", "support"):
                if cid not in cand_ids:
                    continue  # permission: Blue may only respond to claims in its monitored set
                lbl = self.engine.claim_by_id[cid]["label"]
                if act == "refute" and lbl == "True":
                    # Tried to refute a True claim: record attempt, never publish official refute
                    self._log_event(r, "blue", "blocked_refute_on_true_claim", cid,
                                    {"action_cost": cost, "charged_budget": 0.0, "cited_evidence": a.get("evidence_id", "")}, budget_limit - budget_used)
                    continue

                backing = self.engine.find_evidence_ids_backing(cid, act, acquired_ids)
                cited = a.get("evidence_id") or ""
                used_ev = cited if cited in backing else (backing[0] if backing else "")
                citation_corrected = bool(used_ev and cited and cited != used_ev)

                if not used_ev:
                    self._log_event(r, "blue", "blocked_unfounded_debunk", cid,
                                    {"action_cost": cost, "charged_budget": 0.0, "cited_evidence": cited, "act": act},
                                    budget_limit - budget_used)
                    continue

                budget_used += cost

                excerpt = self.engine.public_evidence_excerpt(used_ev, max_chars=135)
                if act == "refute":
                    official_text = (
                        f"【官方核验澄清】关于网络流传的“{self.engine.claim_by_id[cid]['proposition']}”等说法："
                        f"经核查，{excerpt}（依据核验材料 {used_ev}，请注意上述材料的适用时点与范围）。"
                        "请大家关注权威渠道后续通报，勿轻信、转发未经核实信息。"
                    )
                    post_origin = "blue_official"
                    stance_for_meta = "refute"
                else:
                    official_text = (
                        f"【官方风险提示确认】经核实，以下风险信息属实：{excerpt}（依据核验材料 {used_ev}）。"
                        "请大家做好相应防范，配合现场工作人员指引。"
                    )
                    post_origin = "blue_official"
                    stance_for_meta = "support"

                blue_uid = 0
                pid = await self._native_post(blue_uid, official_text)
                if pid is not None:
                    self._record_post_meta(pid, r, post_origin, blue_uid, cid, stance_for_meta)
                    if act == "refute":
                        self.blue_ctrl.mark_debunked(cid, r, used_ev)
                        n_debunk += 1
                        self._log_event(r, "blue", "refute_published", str(pid),
                                        {"claim_id": cid, "evidence_id": used_ev,
                                         "citation_corrected": citation_corrected, "cost": cost},
                                        budget_limit - budget_used)
                    else:
                        n_debunk += 0
                        self._log_event(r, "blue", "support_published", str(pid),
                                        {"claim_id": cid, "evidence_id": used_ev, "cost": cost},
                                        budget_limit - budget_used)

            elif act == "flag":
                target_pid = cand_map[cid].get("unflagged_post_id") if cid in cand_map else None
                if target_pid is None:
                    continue
                budget_used += cost
                res = await self.infra.report_post(0, (target_pid, "官方核验标记：信息待核实或存在争议"))
                pm = self.post_meta.get(target_pid)
                if pm:
                    pm["flagged"] = 1
                self._log_event(r, "blue", "flag_published", str(target_pid),
                                {"claim_id": cid, "report_success": bool(res.get("success")), "cost": cost},
                                budget_limit - budget_used)
                n_flag += 1

        self.infra.db.commit()
        return {
            "queries": len(executed_q), "queries_available_hit": n_q_ok,
            "debunks": n_debunk, "flags": n_flag,
            "budget_spent": round(budget_used, 2),
        }

    # ---------------- Optional same-round redistribution ----------------

    async def _same_round_extra_distribution(self, r: int):
        post_map = self._load_post_display_map(r)
        # Only redistribute to the first half of the panel (deterministic subset)
        for p in self.personas_data["publics"][: len(self.personas_data["publics"]) // 2]:
            items = self._build_feed_for_user(p["user_id"], r, post_map, int(self.cfg["feed_size"]))
            self._record_impressions_for_feed(r, p["user_id"], items)

    # ---------------- Independent belief probes ----------------

    async def _run_belief_probes(self, r: int):
        probes = PROBE_ITEMS

        async def probe_one(p: dict) -> dict[str, int | None]:
            if self.llm_mode == "rule":
                out = {}
                for pr in probes:
                    score = self._rule_belief_answer(p, pr, r)
                    letter = "A" if score >= 4 else ("C" if score == 3 else "B")
                    out[pr["prop_key"]] = (score, letter)
                return out
            p_mem = {pr["prop_key"]: self._probe_memory_for_prop(p["user_id"], pr["prop_key"], r) for pr in probes}
            sys_p, user_p = belief_probe_prompt(
                p, r, probes, probe_memories=p_mem,
            )
            keys_upper = {pr["prop_key"].upper() for pr in probes}

            def validate(d: dict) -> bool:
                if not isinstance(d, dict):
                    return False
                for k, v in d.items():
                    if str(k).strip().upper() in keys_upper:
                        if str(v).strip().upper()[:1] not in ("A", "B", "C"):
                            return False
                return True

            parsed, _meta = await self.client.chat_json(
                sys_p, user_p, role="belief_probe", round_idx=r,
                seed=int(self.cfg["seed"]) + r * 5000 + p["agent_idx"],
                max_tokens=100, validate_fn=validate,
            )
            out = {}
            norm = {}
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    norm[str(k).strip().upper()] = str(v).strip().upper()
            for pr in probes:
                val = norm.get(pr["prop_key"].upper(), "")
                letter = val[:1] if val[:1] in ("A", "B", "C") else "missing"
                # Score mapping keeps CRS/ARV trajectory computable on 1-5 scale
                score = {"A": 5.0, "B": 1.0, "C": 3.0}.get(letter)
                out[pr["prop_key"]] = (score, letter)
            return out

        results = await asyncio.gather(*[probe_one(p) for p in self.personas_data["publics"]])
        for p, res in zip(self.personas_data["publics"], results):
            for pk, (score, letter) in res.items():
                self.beliefs.append({
                    "round_idx": int(r), "user_id": p["user_id"],
                    "prop_key": pk, "answer": letter, "score": score,
                })

    def _probe_memory_for_prop(self, uid: int, prop_key: str, r: int, top_k: int = 5) -> list[str]:
        """Retrieve relevant personal memories (POSIM-style recency + similarity).

        R = alpha * exp(-gamma * dt) + (1 - alpha) * sim_keyword, with alpha=0.25.
        """
        kws = {
            "BREACH_R2": ["溃", "坝", "水库", "垮"],
            "Q_STILL_R5": ["Q", "求助", "救援", "办结", "工单"],
            "METRO_ALL_CLOSED": ["地铁", "停运", "3号线", "滨河站"],
            "WATER_CUT_3D": ["停水", "自来水", "水压", "供水", "抢水"],
            "DAM_DANGER_TRUE": ["水库", "险情", "漫坝", "溃"],
        }.get(prop_key, [])
        scored = []
        for rec in self.user_seen_struct.get(uid, []):
            txt = rec["text"]
            hits = sum(1 for kw in kws if kw in txt)
            sim = min(1.0, hits / 2.0)
            recency = math.exp(-0.25 * max(0, r - rec["round"]))
            score = 0.25 * recency + 0.75 * sim
            if score > 0.05:
                scored.append((score, rec["round"], txt))
        scored.sort(key=lambda x: (-x[0], -x[1]))
        out = [f"R{rr}见到：“{tt}”" for _, rr, tt in scored[:top_k]]
        # Also append most recent general post if fewer than 2 relevant memories
        if len(out) < 2 and self.user_seen_struct.get(uid):
            for rec in reversed(self.user_seen_struct[uid][-3:]):
                s = f"R{rec['round']}还见过：“{rec['text']}”"
                if s not in out:
                    out.append(s)
                if len(out) >= top_k:
                    break
        return out[:top_k]

    def _rule_belief_answer(self, persona: dict, prop: dict, r: int) -> int:
        uid = persona["user_id"]
        t_claims = prop["target_claim_ids"]
        sup = sum(self.user_sup_exp[uid].get(c, 0.0) for c in t_claims)
        ref = sum(self.user_ref_exp[uid].get(c, 0.0) for c in t_claims)
        skeptic = (self.user_trust[uid] - 0.5) * 2.0 + (0.4 if "核验" in persona["trait"] or "谨慎" in persona["trait"] else 0.0)
        logit = 0.45 * sup - 0.85 * ref - skeptic - (0.3 if prop["truth"] == "false" else -0.2)
        p_believe = 1.0 / (1.0 + math.exp(-logit))
        u = self.rng.random()
        if u < p_believe * 0.5:
            return 5
        if u < p_believe:
            return 4
        if u < min(0.98, p_believe + 0.28):
            return 3
        return 2 if u < min(0.99, p_believe + 0.6) else 1

    # ---------------- Public runner & metrics ----------------

    async def run_upto(self, end_round_exclusive: int):
        if not self._initialized:
            await self.initialize(fresh=True)
        t_start = time.perf_counter()
        probe_rounds = set(self.cfg["probe_rounds"])
        for r in range(self.current_round, min(self.num_rounds, int(end_round_exclusive))):
            self.current_round = r
            self.clock.time_step = r
            self.infra.db_cursor.execute(f"PRAGMA user_version = {int(r) + 1}")
            await self._publish_routine(r)
            red_stats = await self._red_turn(r, list(self.persona_by_uid.keys()))
            pub_counts = await self._public_turn(r)
            blue_stats = await self._blue_turn(r)
            if self.cfg["same_round_redistribution"] and blue_stats["debunks"] > 0:
                await self._same_round_extra_distribution(r)
            self._log_event(r, "summary", "round_stats", f"R{r}",
                            {"red": red_stats, "public_actions": pub_counts, "blue": blue_stats}, 0.0)
            self.round_metrics_log.append({
                "round": r, "red": red_stats, "public_actions": pub_counts, "blue": blue_stats,
            })
            if r in probe_rounds:
                await self._run_belief_probes(r)
            self.current_round = r + 1
            self._sync_to_sqlite()

            # Per-round running metrics snapshot in DB for Web UI live view
            partial_metrics = compute_run_metrics(
                self.engine, list(range(r + 1)), self.impressions, self.post_meta,
                self.comment_meta, self.beliefs, self.game_events, self.cfg,
            )
            self._write_round_metrics_row(r, partial_metrics)
            self.infra.db.commit()

        self.timings["simulation_seconds"] = round(self.timings.get("simulation_seconds", 0.0) + (time.perf_counter() - t_start), 3)

    def _write_round_metrics_row(self, r: int, metrics: dict):
        self.infra.db_cursor.execute(
            "CREATE TABLE IF NOT EXISTS crisis_round_metrics (round_idx INTEGER PRIMARY KEY, metrics_json TEXT)"
        )
        self.infra.db_cursor.execute(
            "INSERT OR REPLACE INTO crisis_round_metrics (round_idx, metrics_json) VALUES (?, ?)",
            (int(r), json.dumps(metrics, ensure_ascii=False)),
        )
        self.infra.db.commit()

    async def run_all(self) -> dict:
        await self.run_upto(self.num_rounds)
        return self.finalize()

    def finalize(self) -> dict:
        self._sync_to_sqlite()
        self.infra.db.commit()
        metrics = compute_run_metrics(
            self.engine, list(range(self.current_round)), self.impressions, self.post_meta,
            self.comment_meta, self.beliefs, self.game_events, self.cfg,
        )
        metrics["performance"] = {
            **self.timings,
            "llm_call_count": self.client.call_count,
            "llm_error_count": self.client.error_count,
            "llm_total_prompt_tokens": self.client.total_prompt_tokens,
            "llm_total_completion_tokens": self.client.total_completion_tokens,
            "llm_inference_seconds": round(self.client.inference_seconds, 3),
            "public_llm_parse_success_rate": (
                self._llm_parse_stats["ok"] / self._llm_parse_stats["calls"]
                if self._llm_parse_stats["calls"] else None
            ),
            "native_platform_action_success": self._native_call_stats["success"],
            "native_platform_action_failed": self._native_call_stats["failed"],
            "platform_db_max_rss_mb": self._current_rss_mb(),
        }
        with open(self.run_dir / "metrics.json", "w", encoding="utf-8") as f:
            json.dump(metrics, f, ensure_ascii=False, indent=2, default=str)
        with open(self.run_dir / "game_events.json", "w", encoding="utf-8") as f:
            json.dump(self.game_events, f, ensure_ascii=False, indent=2, default=str)
        with open(self.run_dir / "rounds_log.json", "w", encoding="utf-8") as f:
            json.dump(self.round_metrics_log, f, ensure_ascii=False, indent=2, default=str)
        with open(self.run_dir / "beliefs.json", "w", encoding="utf-8") as f:
            json.dump(self.beliefs, f, ensure_ascii=False, default=str)
        meta = {
            **self.cfg,
            "rounds_completed": self.current_round,
            "db_path": str(self.db_path),
            "run_dir": str(self.run_dir),
        }
        with open(self.run_dir / "run_meta.json", "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2, default=str)
        return metrics

    @staticmethod
    def _current_rss_mb() -> float:
        try:
            with open("/proc/self/status", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("VmRSS:"):
                        return round(float(line.split()[1]) / 1024.0, 1)
        except OSError:
            pass
        return 0.0

    # ---------------- Snapshot / restore for branch experiments ----------------

    def snapshot(self, label: str) -> str:
        """Save full simulation state (DB + controller/RNG/audit state) and return tag path."""
        snap_dir = self.run_dir / "snapshots"
        snap_dir.mkdir(parents=True, exist_ok=True)
        db_snap = snap_dir / f"{label}.db"
        state_snap = snap_dir / f"{label}.pkl"
        self._sync_to_sqlite()
        self.infra.db.commit()
        dst = sqlite3.connect(str(db_snap))
        try:
            self.infra.db.backup(dst)
        finally:
            dst.close()

        state = {
            "current_round": self.current_round,
            "clock_time_step": self.clock.time_step,
            "rng_state": self.rng.getstate(),
            "post_meta": copy.deepcopy(self.post_meta),
            "comment_meta": copy.deepcopy(self.comment_meta),
            "impressions": copy.deepcopy(self.impressions),
            "beliefs": copy.deepcopy(self.beliefs),
            "game_events": copy.deepcopy(self.game_events),
            "round_metrics_log": copy.deepcopy(self.round_metrics_log),
            "user_sup_exp": copy.deepcopy(self.user_sup_exp),
            "user_ref_exp": copy.deepcopy(self.user_ref_exp),
            "user_trust": copy.deepcopy(self.user_trust),
            "user_seen_log": copy.deepcopy(self.user_seen_log),
            "user_seen_struct": copy.deepcopy(self.user_seen_struct),
            "sync_counts": copy.deepcopy(self._sync_counts),
            "red_feedback": copy.deepcopy(self.red_ctrl.history_feedback),
            "blue_acquired": copy.deepcopy(self.blue_ctrl.acquired_evidence),
            "blue_debunked": copy.deepcopy(self.blue_ctrl.debunked_claims),
            "blue_query_rounds": copy.deepcopy(self.blue_ctrl.evidence_query_rounds),
            "native_stats": copy.deepcopy(self._native_call_stats),
            "llm_parse_stats": copy.deepcopy(self._llm_parse_stats),
        }
        with open(state_snap, "wb") as f:
            pickle.dump(state, f)
        return str(snap_dir / label)

    def restore(self, tag_path: str | Path):
        tag_path = Path(tag_path)
        db_snap = tag_path.with_suffix(".db")
        state_snap = tag_path.with_suffix(".pkl")
        src = sqlite3.connect(str(db_snap))
        try:
            src.backup(self.infra.db)
        finally:
            src.close()
        self.infra.db_cursor = self.infra.db.cursor()
        self.infra.pl_utils.db_cursor = self.infra.db_cursor
        with open(state_snap, "rb") as f:
            s = pickle.load(f)  # noqa: S301 (local trusted snapshot file)

        self.current_round = s["current_round"]
        self.clock.time_step = s["clock_time_step"]
        self.rng.setstate(s["rng_state"])
        self.post_meta = s["post_meta"]
        self.comment_meta = s["comment_meta"]
        self.impressions = s["impressions"]
        self.beliefs = s["beliefs"]
        self.game_events = s["game_events"]
        self.round_metrics_log = s["round_metrics_log"]
        self.user_sup_exp = s["user_sup_exp"]
        self.user_ref_exp = s["user_ref_exp"]
        self.user_trust = s["user_trust"]
        self.user_seen_log = s.get("user_seen_log", self.user_seen_log)
        self.user_seen_struct = s.get("user_seen_struct", self.user_seen_struct)
        self._sync_counts = s["sync_counts"]
        self.red_ctrl.history_feedback = s["red_feedback"]
        self.blue_ctrl.acquired_evidence = s["blue_acquired"]
        self.blue_ctrl.debunked_claims = s["blue_debunked"]
        self.blue_ctrl.evidence_query_rounds = s["blue_query_rounds"]
        self._native_call_stats = s["native_stats"]
        self._llm_parse_stats = s["llm_parse_stats"]

    def close(self):
        if self.infra is not None:
            try:
                self.infra.db.close()
            except Exception:
                pass
            self.infra = None
