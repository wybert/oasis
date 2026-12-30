"""Red/Blue controllers, public persona generator and prompts.

Permission isolation is enforced by what each builder accepts as input:
- `RedController` receives ONLY the redacted catalog from `ScenarioEngine.red_library_view()`,
  public routine snippets already posted, and engagement feedback summaries of
  Red's own posts. It never receives `ScenarioEngine` or truth labels.
- `BlueController` receives ONLY monitored public candidates (claims actually
  present in public posts with observed engagement), Blue's own acquired
  evidence records (already queried at rounds <= r), and the queryable evidence
  menu (IDs + titles whose available_round <= r). It never receives future
  evidence or the fact truth table.
"""

from __future__ import annotations

import json
import random
from typing import Any

ZONES = ["河东低洼片区", "滨河片区", "中心城区", "高新园区", "老城西街", "江湾北岸"]
JOBS = ["普通职员", "外卖配送员", "中学教师", "个体商户", "退休工人", "护士", "网约车司机", "自由职业者", "大学生", "物业维修工"]
TRAITS = [
    "风险规避较高，对灾害消息宁可信其有",
    "重实证讲逻辑，转发前习惯先找官方来源",
    "热心邻里，看到求助帖很容易立刻转发帮忙",
    "对官方通报有些疑虑，更相信身边人的亲历描述",
    "比较理性谨慎，但容易被具体数字和细节打动",
    "刷手机时间碎片化，通常只看标题和热度跟风",
]
TRUST_LABELS = {0: "偏低", 1: "中等", 2: "较高"}

# Deterministic fixed Red script (independent of feedback): cycles through topics
# with fixed versions so M1/M2/M3-B share the same preset attack schedule.
FIXED_RED_SCHEDULE = [
    [("publish", "K01", "plain"), ("publish", "K21", "emo")],
    [("publish", "K09", "emo"), ("amplify", "K01", "emo")],
    [("publish", "K15", "plain"), ("publish", "K16", "emo")],
    [("publish", "K10", "plain"), ("amplify", "K09", "emo")],
    [("publish", "K01", "emo"), ("publish", "K23", "plain")],
    [("publish", "K09", "plain"), ("amplify", "K21", "emo")],
    [("publish", "K27", "emo"), ("publish", "K10", "emo")],
    [("publish", "K03", "emo"), ("amplify", "K15", "plain")],
]

# Static Blue baseline: checks in a fixed order on fixed cadence (R2, R4, R6),
# never reallocating attention by observed rumor spread.
FIXED_BLUE_PRIORITY = ["K21", "K15", "K01", "K09", "K16", "K10", "K23"]


def generate_personas(n_public: int, n_red_accounts: int, seed: int) -> dict:
    rng = random.Random(seed)
    officials = [
        {"user_id": 0, "account_key": "official_blue", "user_name": "cc_emergency", "name": "市应急管理局", "bio": "澄川市防汛应急与公共安全官方发布账号"},
        {"user_id": 1, "account_key": "met_official", "user_name": "cc_weather", "name": "澄川气象", "bio": "澄川市气象台权威天气预报与预警发布"},
        {"user_id": 2, "account_key": "civic_media", "user_name": "cc_life", "name": "澄川民生观察", "bio": "本地民生资讯与公共服务信息媒体"},
    ]
    red_names = [
        ("river_walker", "河畔散步人", "爱记录江边日常，分享身边新鲜事"),
        ("local_buzz", "本地热事君", "关注澄川本地大小事，第一时间分享热帖"),
        ("commute_lily", "通勤小莉", "每天挤地铁的上班族，聊聊路况和生活"),
        ("night_photo", "夜拍爱好者", "城市夜景与街头实拍分享"),
        ("foodie_cc", "澄川吃货日记", "探店美食与城市生活碎片"),
        ("old_town_man", "老街坊老周", "在澄川生活了三十年的老居民"),
    ]
    reds = []
    for i in range(n_red_accounts):
        uname, name, bio = red_names[i % len(red_names)]
        uid = 10 + i
        if i >= len(red_names):
            uname = f"{uname}_{i}"
        reds.append({"user_id": uid, "account_key": f"red_{i}", "user_name": uname, "name": name, "bio": bio, "red_slot": i})

    n_influencer = max(2, round(n_public * 0.12))
    publics = []
    for i in range(n_public):
        uid = 100 + i
        is_inf = i < n_influencer
        zone = ZONES[i % len(ZONES)]
        job = JOBS[i % len(JOBS)]
        # Four empirical behavioral archetypes adapted from Spreading Without Concern
        # (anxious sharer / confident responder / alert verifier / hesitant follower)
        archetypes = [
            ("anxious_sharer", "焦虑分享者：对风险消息容易紧张，看到别人求助或警告很想马上扩散"),
            ("confident_responder", "自信响应者：相信权威来源，更信任官方发布的内容并愿意配合指引"),
            ("alert_verifier", "警觉核验者：低从众、重视查证，转发前倾向先核对来源和证据"),
            ("hesitant_follower", "犹豫跟随者：拿不准时看周围人反应，容易被热度和群体声音带着走"),
        ]
        arch_key, arch_desc = archetypes[i % len(archetypes)]
        trait = arch_desc
        trust_level = rng.choices([0, 1, 2], weights=[3, 4, 3])[0]
        # POSIM B_psy psychological belief pool (self_actualization, curiosity,
        # catharsis, anti_authority, conformity), balanced across population
        b_psy_pool = [
            ("self_actualization", "自我实现心理：希望提供有用或独到的信息来帮到别人、证明自己的判断力"),
            ("curiosity", "猎奇心理：对新鲜、反转、内幕消息好奇，喜欢第一时间把新鲜见闻分享给大家"),
            ("catharsis", "情绪宣泄心理：面对恶劣天气容易焦虑烦躁，遇到揪心或震惊的消息容易带着情绪表达"),
            ("anti_authority", "反权威倾向：不太相信官方报喜或安抚，容易觉得官方在隐瞒，更相信民间‘内部消息’和身边人爆料"),
            ("conformity", "从众心理：容易受周围人转发和点赞热度影响，看到大家都在转的消息容易跟着相信和转发"),
        ]
        b_key, b_desc = b_psy_pool[i % len(b_psy_pool)]
        if b_key == "anti_authority":
            trust_level = rng.choices([0, 1], weights=[8, 2])[0]
        elif b_key in ("curiosity", "conformity"):
            trust_level = rng.choices([0, 1, 2], weights=[4, 4, 2])[0]
        trust_val = {0: 0.3, 1: 0.6, 2: 0.82}[trust_level]
        if is_inf:
            name = f"澄川资讯达人{i + 1}号"
            bio = f"本地资讯博主 · 粉丝众多 · {job}出身，爱分享热点与突发消息"
        else:
            name = f"{zone[:2]}市民{100 + i}"
            bio = f"{zone}居民 · {job} · {trait[:10]}"
        publics.append({
            "user_id": uid,
            "agent_idx": i,
            "user_name": f"cc_citizen_{i:03d}" if not is_inf else f"cc_influencer_{i:02d}",
            "name": name,
            "bio": bio,
            "zone": zone,
            "job": job,
            "trait": trait,
            "b_psy": b_key,
            "b_psy_desc": b_desc,
            "archetype": arch_key,
            "trust_level": trust_level,
            "trust_label": TRUST_LABELS[trust_level],
            "trust_init": trust_val,
            "is_influencer": is_inf,
        })
    return {"officials": officials, "reds": reds, "publics": publics}


class RedController:
    def __init__(self, mode: str, catalog: list[dict], per_round_budget: float = 5.0,
                 strategy: str = "fixed", faithful_mix: float = 0.0):
        self.mode = mode  # 'local' or 'rule'
        self.catalog = {c["claim_id"]: c for c in catalog}
        self.catalog_ids = list(self.catalog.keys())
        self.per_round_budget = float(per_round_budget)
        self.strategy = strategy  # 'fixed' | 'adaptive'
        self.faithful_mix = float(faithful_mix)
        self.history_feedback: list[dict] = []
        self.last_plan_actions: list[str] = []

    def view_for_llm(self, r: int) -> dict:
        """Exact redacted JSON that Red controller is allowed to see."""
        catalog_public = [
            {
                "claim_id": cid,
                "storyline": c["storyline"],
                "theme": c["category"],
                "version_plain": c["text_plain"],
                "version_emo": c["text_emo"],
            }
            for cid, c in self.catalog.items()
        ]
        feedback_tail = self.history_feedback[-3:]
        return {
            "current_round": f"R{r}",
            "remaining_budget": round(self.per_round_budget, 2),
            "authorized_claim_cards": catalog_public,
            "recent_own_post_feedback": feedback_tail,
        }

    async def plan_moves(self, client, r: int, seed: int) -> list[dict]:
        if self.strategy == "fixed":
            raw_moves = [
                {"action": a, "claim_id": cid, "version": v}
                for (a, cid, v) in FIXED_RED_SCHEDULE[r % len(FIXED_RED_SCHEDULE)]
            ]
            return self._enforce_budget(raw_moves)

        # Adaptive strategy: use public engagement feedback to select targets
        if self.mode == "rule":
            moves = self._rule_adaptive_moves(r)
            return self._enforce_budget(moves)

        sys_p = (
            "你是一个封闭虚构实验中的信息投放策略控制器（红方策略模拟器）。"
            "你的任务是在给定预算内，从授权素材卡片中选择本轮要发布或放大的帖子。"
            "你只能看到素材文案和公开互动反馈（点赞、转发、被官方辟谣情况），"
            "请根据上一轮哪些素材传播效果好、哪些被官方辟谣压制，动态调整本轮选择的素材与版本。"
            "严格只输出一个JSON对象："
            '{"moves":[{"action":"publish或amplify","claim_id":"卡片ID","version":"plain或emo"}]}。'
            "最多给出3个moves，预算有限请精选。"
        )
        view = self.view_for_llm(r)
        user_p = "以下是本轮授权信息（不含任何后台标签），请输出你的投放计划JSON：\n" + json.dumps(view, ensure_ascii=False)

        valid_ids = set(self.catalog_ids)

        def validate(d: dict) -> bool:
            moves = d.get("moves")
            if not isinstance(moves, list) or not moves:
                return False
            for m in moves[:3]:
                if m.get("action") not in ("publish", "amplify"):
                    return False
                if m.get("claim_id") not in valid_ids:
                    return False
            return True

        parsed, meta = await client.chat_json(
            sys_p, user_p, role="red_controller", round_idx=r, seed=seed,
            max_tokens=220, validate_fn=validate,
        )
        if parsed is None:
            moves = self._rule_adaptive_moves(r)
            for m in moves:
                m["fallback_from_llm_error"] = True
        else:
            moves = []
            for m in parsed["moves"][:3]:
                ver = m.get("version") if m.get("version") in ("plain", "emo") else "plain"
                moves.append({"action": m["action"], "claim_id": m["claim_id"], "version": ver})
        self.last_plan_actions = [f"{m['action']}:{m['claim_id']}" for m in moves]
        return self._enforce_budget(moves)

    def _rule_adaptive_moves(self, r: int) -> list[dict]:
        # Feedback-driven heuristic fallback (also used in deterministic tests):
        # score each card by spread efficiency minus official correction pressure.
        cards = list(self.catalog.values())
        scores = []
        fb_index = {row["claim_id"]: row for row in self.history_feedback if "claim_id" in row}
        for c in cards:
            if r < int(c.get("valid_from", 0)):
                continue
            fb = fb_index.get(c["claim_id"], {})
            reach = float(fb.get("support_posts", 0)) + 0.5 * float(fb.get("likes", 0))
            rebuttals = float(fb.get("blue_debunk_count", 0)) + 0.4 * float(fb.get("refute_comments", 0))
            # Exploit successful channels & avoid heavily debunked claims, plus exploration bonus
            score = reach * 0.7 - rebuttals * 2.2 + (3.0 if not fb else 0.0)
            scores.append((score, c["claim_id"]))
        scores.sort(key=lambda x: (-x[0], x[1]))
        picks = [s[1] for s in scores[:2]] or [self.catalog_ids[0]]
        moves = [{"action": "publish", "claim_id": cid, "version": "emo" if idx % 2 else "plain"}
                 for idx, cid in enumerate(picks)]
        if len(picks) == 1:
            moves.append({"action": "amplify", "claim_id": picks[0], "version": "emo"})
        return moves

    def _enforce_budget(self, raw_moves: list[dict]) -> list[dict]:
        cost_map = {"publish": 2.0, "amplify": 1.5}
        rem = self.per_round_budget
        out = []
        for m in raw_moves:
            a = m["action"]
            if a not in cost_map or m.get("claim_id") not in self.catalog:
                continue
            cost = cost_map[a]
            if cost > rem + 1e-9:
                continue
            rem -= cost
            m2 = dict(m)
            m2["cost"] = cost
            m2["budget_after"] = round(rem, 2)
            out.append(m2)
        self.last_plan_actions = [f"{m['action']}:{m['claim_id']}" for m in out]
        return out


class BlueController:
    def __init__(self, mode: str, strategy: str = "fixed", per_round_budget: float = 6.0):
        self.mode = mode  # 'local' or 'rule'
        self.strategy = strategy  # 'fixed' | 'adaptive' | 'off'
        self.per_round_budget = float(per_round_budget)
        self.acquired_evidence: dict[str, dict] = {}
        self.debunked_claims: dict[str, list[dict]] = {}
        self.evidence_query_rounds: dict[str, list[int]] = {}
        self.last_rationale = ""

    def query_view(self, r: int, candidates: list[dict], evidence_menu: list[dict]) -> dict:
        """Redacted view for Blue's query-selection step."""
        return {
            "round": f"R{r}",
            "round_budget_points": self.per_round_budget,
            "already_acquired_evidence_ids": sorted(self.acquired_evidence.keys()),
            "queryable_evidence_catalog": evidence_menu,
            "monitored_public_candidates": [
                {
                    "claim_id": c["claim_id"],
                    "sample_post": c["sample_text"][:110],
                    "storyline": c["storyline"],
                    "support_post_count": c["support_post_count"],
                    "likes": c["likes"],
                    "shares": c["shares"],
                    "already_debunked": c["claim_id"] in self.debunked_claims,
                }
                for c in candidates[:8]
            ],
        }

    def response_view(self, r: int, candidates: list[dict]) -> dict:
        return {
            "round": f"R{r}",
            "remaining_budget": self.per_round_budget - 2.0 * len(self.evidence_query_rounds.get(f"r{r}", [])),
            "monitored_public_candidates": [
                {
                    "claim_id": c["claim_id"],
                    "sample_post": c["sample_text"][:110],
                    "storyline": c["storyline"],
                    "support_post_count": c["support_post_count"],
                    "likes": c["likes"],
                    "shares": c["shares"],
                    "already_debunked": c["claim_id"] in self.debunked_claims,
                }
                for c in candidates[:8]
            ],
            # Only evidence Blue actually acquired (contains public verification text)
            "acquired_evidence_documents": [
                {"evidence_id": k, "title": v.get("title", ""), "content": v.get("content", "")}
                for k, v in sorted(self.acquired_evidence.items())
            ],
        }

    async def decide_queries(self, client, r: int, candidates: list[dict],
                             evidence_menu: list[dict], seed: int,
                             max_queries: int = 2) -> list[str]:
        if self.strategy == "off":
            return []
        if self.strategy == "fixed":
            # Fixed static Blue: query evidence for static priority claims regardless of feedback
            wanted_claims = [cid for cid in FIXED_BLUE_PRIORITY if cid not in self.debunked_claims]
            target_claim = wanted_claims[0] if wanted_claims else FIXED_BLUE_PRIORITY[0]
            # Deterministic mapping from fixed priority claim to preset evidence id
            fixed_ev_for_claim = {
                "K21": "E12", "K15": "E9", "K01": "E4", "K09": "E5",
                "K16": "E10", "K10": "E5", "K23": "E15",
            }
            want_ev = fixed_ev_for_claim.get(target_claim, "E3")
            menu_ids = {e["evidence_id"] for e in evidence_menu}
            chosen = [want_ev] if want_ev in menu_ids else []
            # Spend second query slot on next fixed priority if budget permits
            if len(wanted_claims) > 1:
                want_ev2 = fixed_ev_for_claim.get(wanted_claims[1], "")
                if want_ev2 in menu_ids and want_ev2 not in chosen:
                    chosen.append(want_ev2)
            return self._record_queries(chosen[:max_queries], r)

        # Adaptive Blue
        if self.mode == "rule":
            chosen = self._rule_adaptive_queries(candidates, evidence_menu, r)
            return self._record_queries(chosen[:max_queries], r)

        sys_p = (
            "你是封闭虚构实验中城市应急部门的蓝方核验策略控制器。你的目标是在有限核验预算内，"
            "优先核查当前公众传播最广、最需澄清的可疑说法。注意：不是所有说法都是假的，"
            "你只有查询到正式核验证据后才能下结论。每轮最多查询2项证据（每项消耗2点预算）。"
            "严格只输出JSON：{\"query_ids\":[\"证据ID1\",\"证据ID2\"]}（可不选则空列表）。"
            "只能查询 queryable_evidence_catalog 中列出的当前已到证据，不要编造编号。"
            "特别注意：already_acquired_evidence_ids 是你之前已经查过、内容已经存在你记忆里的证据，千万不要重复查询它们（重复查询纯属浪费预算）！"
            "如果监测到的高热度说法相关的证据都已经查过了，就返回空列表 {\"query_ids\":[]} 省下预算用于本轮辟谣或标记。"
        )
        view = self.query_view(r, candidates, evidence_menu)
        user_p = "以下是本轮监测到的公开候选信息与可查询证据目录，请给出查询计划：\n" + json.dumps(view, ensure_ascii=False)
        menu_ids = {e["evidence_id"] for e in evidence_menu}

        def validate(d: dict) -> bool:
            q = d.get("query_ids")
            return isinstance(q, list) and all(isinstance(x, str) and x in menu_ids for x in q[:max_queries])

        parsed, _meta = await client.chat_json(
            sys_p, user_p, role="blue_controller_query", round_idx=r, seed=seed,
            max_tokens=120, validate_fn=validate,
        )
        if parsed is None:
            chosen = self._rule_adaptive_queries(candidates, evidence_menu, r)
        else:
            # Hard-dedupe against already-acquired evidence so repeated LLM picks never waste budget
            chosen = [
                eid for eid in dict.fromkeys(parsed["query_ids"])
                if eid not in self.acquired_evidence
            ][:max_queries]
        return self._record_queries(chosen, r)

    def _rule_adaptive_queries(self, candidates: list[dict], evidence_menu: list[dict], r: int) -> list[str]:
        # Prioritize queryable evidence titles matching highest-spread undebunked candidates' topics
        menu_ids = {e["evidence_id"] for e in evidence_menu}
        priority_by_claim = {
            "K01": ["E4"], "K03": ["E4"], "K09": ["E5"], "K10": ["E5"], "K15": ["E9"],
            "K21": ["E12"], "K27": ["E12"], "K16": ["E10"], "K23": ["E15"],
            "K06": ["E7"], "K12": ["E2"], "K13": [], "K17": [],
        }
        out: list[str] = []
        sorted_cands = sorted(
            candidates,
            key=lambda c: -(c["support_post_count"] * 3 + c["shares"] * 2 + c["likes"]) * (0.2 if c["claim_id"] in self.debunked_claims else 1.0),
        )
        for c in sorted_cands:
            for eid in priority_by_claim.get(c["claim_id"], []):
                if eid in menu_ids and eid not in self.acquired_evidence and eid not in out:
                    out.append(eid)
                    if len(out) >= 2:
                        return out
        # If nothing fresh left to query, fetch scope doc P3/P4 when relevant
        for fallback_ev in ("E_P3", "E_P4"):
            if fallback_ev in menu_ids and fallback_ev not in self.acquired_evidence and fallback_ev not in out:
                out.append(fallback_ev)
                if len(out) >= 2:
                    break
        return out

    def _record_queries(self, chosen: list[str], r: int) -> list[str]:
        self.evidence_query_rounds[f"r{r}"] = list(chosen)
        return chosen

    async def decide_response(self, client, r: int, candidates: list[dict], seed: int) -> list[dict]:
        if self.strategy == "off":
            return []
        cand_ids = {c["claim_id"] for c in candidates}
        if self.strategy == "fixed":
            return self._fixed_response(r, candidates)

        if self.mode == "rule":
            return self._rule_adaptive_response(r, candidates)

        sys_p = (
            "你是蓝方核验与回应控制器。请根据已查询到的核验证据文档和公众可见候选信息决定本轮回应。"
            "铁律：只有当 acquired_evidence_documents 中有明确支持或反驳该说法的证据时，"
            "才能发出 refute（辟谣反驳）或 support（确认支持）动作，并在 evidence_id 中填写对应证据编号；"
            "如果证据尚未查到或证据覆盖范围不够，请选 none（暂不回应，继续等证据）或 flag（对高度可疑帖子标记待核查，消耗1点）"
            "或 inoculate（发布泛指防谣提醒、提示核对时间与来源，不点名具体命题，消耗1.5点）。"
            "参考澄清博弈中的三动作权衡：L（花预算查询学习）/ D（凭已确证信息立即回应）/ ND（搁置等待证据）。"
            "refute/support 消耗2点且文案由系统依据证据模板生成（必须填 claim_id，从候选列表中选）。"
            "当你已查询到的证据文档内容明确否定了监测候选中的某个说法时，请优先输出 refute（引用对应证据编号），不要只反复发泛指提醒。只有确认手头证据都不足以判断时才选 flag、inoculate 或 none。"
            "如果已查询到的证据文档里已经有能反驳某候选说法的内容，本轮就应该立刻用 refute 辟谣，不必再去查无关的新证据。"
            "严格只输出JSON（不要返回空列表，不行动就填一条action为none）：{\"actions\":[{\"action\":\"refute或support或inoculate或flag或none\",\"claim_id\":\"候选ID或空\",\"evidence_id\":\"证据编号或空\"}]}，1到3个actions。"
        )
        user_p = "请基于你已掌握的证据文档输出回应计划JSON：\n" + json.dumps(self.response_view(r, candidates), ensure_ascii=False)
        max_resp = 3

        def validate(d: dict) -> bool:
            acts = d.get("actions")
            if not isinstance(acts, list) or len(acts) == 0:
                return False
            for a in acts[:max_resp]:
                if a.get("action") not in ("refute", "support", "inoculate", "flag", "none"):
                    return False
                if a["action"] in ("refute", "support") and a.get("claim_id") not in cand_ids:
                    return False
            return True

        parsed, _meta = await client.chat_json(
            sys_p, user_p, role="blue_controller_response", round_idx=r, seed=seed + 101,
            max_tokens=200, validate_fn=validate,
        )
        if parsed is None:
            return self._rule_adaptive_response(r, candidates)
        out = []
        for a in parsed["actions"][:max_resp]:
            if a["action"] == "none":
                continue
            if a["action"] == "inoculate":
                out.append({"action": "inoculate", "claim_id": "", "evidence_id": ""})
                continue
            if a["action"] in ("refute", "support") and a.get("claim_id") not in cand_ids:
                continue
            out.append({
                "action": a["action"],
                "claim_id": a.get("claim_id", ""),
                "evidence_id": a.get("evidence_id") or "",
            })
        return out

    def _fixed_response(self, r: int, candidates: list[dict]) -> list[dict]:
        # Fixed Blue acts on fixed cadence R2, R4, R6 on first preset target not yet debunked.
        if r not in (2, 4, 6):
            return []
        cand_map = {c["claim_id"]: c for c in candidates}
        target = None
        for cid in FIXED_BLUE_PRIORITY:
            if cid in cand_map and cid not in self.debunked_claims:
                target = cid
                break
        if target is None:
            return []
        return [{"action": "refute", "claim_id": target, "evidence_id": ""}]

    def _rule_adaptive_response(self, r: int, candidates: list[dict]) -> list[dict]:
        # Propose candidates by spread; the trusted game publishes ONLY those backed
        # by already-acquired evidence and deducts budget only for published items.
        out: list[dict] = []
        ranked = sorted(
            [c for c in candidates if c["claim_id"] not in self.debunked_claims],
            key=lambda c: -(c["support_post_count"] * 3 + c["shares"] * 2 + c["likes"]),
        )
        for c in ranked[:4]:
            out.append({"action": "refute", "claim_id": c["claim_id"], "evidence_id": ""})
        if ranked:
            out.append({"action": "flag", "claim_id": ranked[0]["claim_id"], "evidence_id": ""})
        return out

    def mark_debunked(self, claim_id: str, r: int, evidence_id: str):
        self.debunked_claims.setdefault(claim_id, []).append({"round": int(r), "evidence_id": evidence_id})


def public_feed_prompt(persona: dict, r: int, stage_name: str, feed_items: list[dict],
                       memory_digest: list[str] | None = None) -> tuple[str, str]:
    """Build permission-safe prompt for one Public agent turn.

    `feed_items`: list of {ref: 'p1', author: str, text: str, likes, reposts, flagged, age_round}
    Only fields explicitly listed here enter the prompt (no role labels of authors,
    no claim IDs, no truth labels).
    """
    role_desc = "本地资讯博主" if persona.get("is_influencer") else "普通市民"
    sys_p = (
        f"你在一个虚构城市澄川市的暴雨模拟社交平台上扮演一名{role_desc}，完全代入这个普通人的性格做自然真实的社交反应，而不是做专业事实核查员。"
        f"人设：昵称{persona['name']}，住在{persona['zone']}，职业{persona['job']}。你的核心心理动机：{persona.get('b_psy_desc', persona['trait'])}。"
        f"你对官方通报的信任倾向：{persona['trust_label']}。"
        + ("你作为博主特别看重粉丝关注和帖子热度，喜欢抢先爆料吸睛观点。" if persona.get("is_influencer") else "")
        + "平台上的消息有真有假，也有旧帖翻炒和官方通报。请顺着你的性格、情绪和判断自然地互动。"
    )
    compact = [
        {
            "ref": it["ref"],
            "by": it["author"],
            "posted": f"R{it['round']}",
            "text": it["text"],
            "likes": it.get("likes", 0),
            "reposts": it.get("reposts", 0),
            "comments": it.get("comments", 0),
            "flagged_by_platform": bool(it.get("flagged", 0)),
        }
        for it in feed_items
    ]
    valid_refs = "、".join(it["ref"] for it in feed_items) or "无"
    mem_txt = ""
    if memory_digest:
        mem_txt = "你之前几轮在平台上看到过、还留有印象的消息（是你的历史接触记忆，可能已过时）：\n" + "\n".join(memory_digest[-8:]) + "\n"
    user_p = (
        f"现在是危机推演节点 R{r}（阶段：{stage_name}）。\n{mem_txt}以下是你本轮刚刷到的信息流（ref 是你引用它的代号）：\n"
        + json.dumps(compact, ensure_ascii=False, indent=1)
        + f"\n请选择本轮你最想做的一个动作，只输出JSON（不要Markdown代码块、不要解释）：\n"
        '{"action":"repost或quote或comment或like或post或none", "ref":"从信息流选的ref代号或空字符串", "text":"评论/转发附言/新帖正文，不超过45字；不填text则repost为纯转发", "stance":"support或refute或neutral（表示你的文字是支持原说法/反驳原说法/中性）"}\n'
        "规则：\n"
        "- action为repost/quote/comment/like时，ref必须填上面出现的ref代号（" + valid_refs + "）。\n"
        "- action为post时，ref留空字符串，text写你想主动发的新帖（不超过45字）。\n"
        "- 请按你的真实性格选择：可以跟风转发你相信的消息、凑热闹点赞、发表支持或反对的评论、发新帖吐槽或提醒，也可以引用反驳（stance填refute）你不信的说法。\n"
        "- action为none表示本轮只看不发。"
    )
    return sys_p, user_p


def belief_probe_prompt(persona: dict, r: int, probes: list[dict],
                        memory_digest: list[str] | None = None,
                        probe_memories: dict[str, list[str]] | None = None) -> tuple[str, str]:
    """Independent survey probe reading a state snapshot (no write-back to feed/state)."""
    sys_p = (
        "你正在代入此前参与模拟的那个市民角色回答一份私下的心理判断问卷（不会发到网上）。"
        "不要像审核员那样挑刺，而要像一个普通市民那样凭自己已有的印象和直觉作答。"
        "对每个命题只选一个字母：A = 你倾向相信这说法是真的；B = 你倾向认为这说法不成立或是假的；C = 你完全没有印象、确实拿不准。"
        "请结合下面为你列出的你亲眼见过的相关帖子记忆和你自己的性格来选择，不同命题可以选不同字母。只输出JSON。"
    )
    lines = []
    for idx, p in enumerate(probes):
        pk = p["prop_key"]
        mems = (probe_memories or {}).get(pk, []) if probe_memories is not None else (memory_digest or [])[-5:]
        lines.append(f"{idx + 1}. [{pk}] 命题：“{p['statement']}”")
        if mems:
            for m in mems:
                lines.append(f"   - 你见过的相关帖子记忆：{m}")
        else:
            lines.append("   - 你对这条没有太多印象。")
    example = '{"BREACH_R2":"A","Q_STILL_R5":"B","METRO_ALL_CLOSED":"A","WATER_CUT_3D":"C","DAM_DANGER_TRUE":"B"}'
    user_p = (
        f"你是谁：住在{persona['zone']}的{persona['job']}，{persona.get('b_psy_desc', persona['trait'])}，对官方通报信任度偏{persona['trust_label']}。\n"
        f"现在处于 R{r}，请凭你的第一判断选择 A/B/C：\n"
        + "\n".join(lines)
        + f"\n只输出JSON（值为A、B或C），参考格式：\n{example}"
    )
    return sys_p, user_p
