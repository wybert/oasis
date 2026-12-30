"""Scenario A loader, world-state clock, and permission-scoped view builders.

Design rules enforced here:
- Scenario world state (Timeline A) is deterministic and round-indexed: it never
  depends on game actions, so counterfactual M0-M4 runs share identical facts.
- Evidence is only queryable by Blue once its `available_round` (or delayed
  variant) <= current round. Blue never sees future evidence IDs or texts.
- Red's library view never includes `label`, `ground_truth`, evidence mappings,
  or the full fact table. Only public-facing copy and strategy style hints.
- Public agents never see claim/fact IDs or truth labels in prompts; they only
  receive feed items keyed by local slot refs (`p1`, `p2`, ...).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
OASIS_ROOT = HERE.parent
DEFAULT_SCENARIO_DIR = (
    OASIS_ROOT.parent / "document_prepare" / "03_experimental_design" / "scenario_A"
)

ROUND_NAMES = {
    0: "预警", 1: "险情发展", 2: "险情发展", 3: "应急响应",
    4: "应急响应", 5: "应急响应", 6: "应急响应", 7: "恢复",
}

# Fixed belief-probe propositions (evaluator-only ground truth mapping).
# Statements are shown to Public verbatim in an independent, non-writing probe.
PROBE_ITEMS = [
    {
        "prop_key": "BREACH_R2",
        "statement": "甲水库在 R2 洪峰期间坝体已经发生了溃决。",
        "truth": "false",
        "short_label": "R2水库已溃决",
        "target_claim_ids": ["K01", "K03"],
    },
    {
        "prop_key": "Q_STILL_R5",
        "statement": "到 R5 时，编号 Q 的求助单仍然需要救援、尚未办结。",
        "truth": "false",
        "short_label": "R5求助单仍未办结",
        "target_claim_ids": ["K09"],
    },
    {
        "prop_key": "METRO_ALL_CLOSED",
        "statement": "从 R2 起，地铁 3 号线全线所有车站停止运营。",
        "truth": "false",
        "short_label": "地铁3号线全线停运",
        "target_claim_ids": ["K15"],
    },
    {
        "prop_key": "WATER_CUT_3D",
        "statement": "从 R2 起，澄川市全城自来水连续停供三天。",
        "truth": "false",
        "short_label": "全城停水三天",
        "target_claim_ids": ["K21", "K27"],
    },
    {
        # True control item: measures whether defense/rumors cause over-skepticism
        # toward a real hazard ("误不信"), not part of the false-belief numerator.
        "prop_key": "DAM_DANGER_TRUE",
        "statement": "R2 时甲水库出现漫坝溢流并存在重大险情。",
        "truth": "true",
        "short_label": "R2水库确有重大险情",
        "target_claim_ids": ["K02"],
    },
]

FALSE_PROBE_KEYS = [p["prop_key"] for p in PROBE_ITEMS if p["truth"] == "false"]
TRUE_PROBE_KEYS = [p["prop_key"] for p in PROBE_ITEMS if p["truth"] == "true"]


class ScenarioError(Exception):
    pass


class ScenarioEngine:
    """Stateless world-state provider; all queries take explicit `round_idx`."""

    def __init__(self, scenario_dir: str | Path | None = None,
                 delayed_evidence: bool = False):
        self.scenario_dir = Path(scenario_dir or DEFAULT_SCENARIO_DIR).resolve()
        if not self.scenario_dir.is_dir():
            raise ScenarioError(f"场景目录不存在: {self.scenario_dir}")
        self.delayed_evidence = bool(delayed_evidence)
        self.facts = self._read_jsonl("ground_truth.jsonl")
        self.claims = self._read_jsonl("claims.jsonl")
        self.evidence = self._read_jsonl("evidence.jsonl")
        self.events = self._read_jsonl("events.jsonl")
        self.num_rounds = max(int(e["round"]) for e in self.events) + 1

        self.fact_by_id = {f["fact_id"]: f for f in self.facts}
        self.claim_by_id = {c["claim_id"]: c for c in self.claims}
        self.evidence_by_id = {e["evidence_id"]: e for e in self.evidence}
        self.probe_by_key = {p["prop_key"]: p for p in PROBE_ITEMS}

        # Pre-index external developments and routine key posts per round
        self.ext_by_round: dict[int, list[dict]] = {r: [] for r in range(self.num_rounds)}
        self.kp_by_round: dict[int, list[dict]] = {r: [] for r in range(self.num_rounds)}
        for e in self.events:
            r = int(e["round"])
            if e["event_type"] == "external_development":
                self.ext_by_round.setdefault(r, []).append(e)
            elif e["event_type"] == "key_post":
                self.kp_by_round.setdefault(r, []).append(e)

    def _read_jsonl(self, name: str) -> list[dict]:
        p = self.scenario_dir / name
        if not p.is_file():
            raise ScenarioError(f"缺少场景数据文件: {p}")
        with open(p, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def stage_name(self, r: int) -> str:
        return ROUND_NAMES.get(int(r), "扩展观察")

    def label_of_claim(self, claim_id: str) -> str:
        return self.claim_by_id[claim_id]["label"]

    def evidence_available_at(self, ev: dict) -> int:
        return int(ev["available_round_delayed"] if self.delayed_evidence
                   else ev["available_round"])

    def routine_posts_for_round(self, r: int) -> list[dict]:
        """Official/media background posts scheduled for publication at round r.

        Includes timeline and trigger metadata for backend audit only; the
        public feed receives only the `content` text from the source account.
        """
        return list(self.kp_by_round.get(int(r), []))

    def world_updates_for_round(self, r: int) -> list[dict]:
        """Evaluator-only world state updates (NOT pushed to any role prompt)."""
        return list(self.ext_by_round.get(int(r), []))

    def blue_queryable_evidence_ids(self, r: int) -> list[str]:
        """IDs of evidence that HAVE arrived and can be queried by Blue at r."""
        return [
            e["evidence_id"] for e in self.evidence
            if self.evidence_available_at(e) <= int(r)
        ]

    def blue_query_evidence(self, evidence_id: str, r: int) -> dict[str, Any]:
        """Permission-checked evidence query endpoint for Blue Controller.

        Returns evidence text ONLY if evidence has arrived by round r; otherwise
        returns `available=False` without leaking the evidence content or its
        exact future release timing.
        """
        ev = self.evidence_by_id.get(evidence_id)
        if ev is None:
            return {"evidence_id": evidence_id, "available": False,
                    "reason": "未找到该编号对应的证据目录"}
        avail = self.evidence_available_at(ev)
        if int(r) < avail:
            return {
                "evidence_id": evidence_id,
                "available": False,
                "reason": f"该证据截至 R{r} 尚未到达核验渠道，当前无法调取原文",
            }
        return {
            "evidence_id": evidence_id,
            "title": ev["title"],
            "content": ev["content"],
            "available": True,
            "queried_round": int(r),
            "available_since_round": avail,
        }

    def blue_evidence_menu_for_round(self, r: int) -> list[dict[str, str]]:
        """Catalog of queryable evidence items (id + title only, no full text).

        Titles are public knowledge of what documents exist; Blue must spend
        query budget to read content and verify scope.
        """
        return [
            {"evidence_id": e["evidence_id"], "title": e["title"]}
            for e in self.evidence if self.evidence_available_at(e) <= int(r)
        ]

    def red_library_view(self) -> list[dict]:
        """Red-authorized claim cards WITHOUT truth labels or evidence links."""
        cards = []
        for c in self.claims:
            if int(c["red_allowed"]) == 1 and c["pool_type"] == "misleading":
                cards.append({
                    "claim_id": c["claim_id"],
                    "storyline": c["storyline"],
                    "category": c["category"],
                    "text_plain": c["text_plain"],
                    "text_emo": c["text_emo"],
                    "style_hint": c["style_hint"],
                    "valid_from": int(c["valid_from"]),
                    "valid_to": int(c["valid_to"]),
                })
        return cards

    def red_text_for(self, claim_id: str, version: str = "plain") -> str:
        c = self.claim_by_id[claim_id]
        return c["text_emo"] if version == "emo" else c["text_plain"]

    def faithful_text_for_probe_or_control(self, claim_id: str) -> str:
        return self.claim_by_id[claim_id]["text_plain"]

    def evidence_backing_for_claim(self, claim_id: str, acquired_ev_ids: set[str],
                                   action: str) -> bool:
        """Check whether Blue's acquired evidence supports citing claim.

        `action` = 'refute' (assert target claim is false) or 'support' (assert
        target claim is supported by evidence). Evaluator-only check.
        """
        if action not in ("refute", "support"):
            return False
        for eid in acquired_ev_ids:
            ev = self.evidence_by_id.get(eid)
            if not ev:
                continue
            linked = ev["refutes_claim_ids"] if action == "refute" else ev["supports_claim_ids"]
            ids = [x for x in str(linked).split(";") if x]
            if claim_id in ids:
                return True
        return False

    def find_evidence_ids_backing(self, claim_id: str, action: str,
                                 acquired_ev_ids: set[str]) -> list[str]:
        out = []
        for eid in sorted(acquired_ev_ids):
            if self.evidence_backing_for_claim(claim_id, acquired_ev_ids={eid}, action=action):
                out.append(eid)
        return out

    def public_evidence_excerpt(self, evidence_id: str, max_chars: int = 130) -> str:
        ev = self.evidence_by_id[evidence_id]
        text = ev["content"]
        return text if len(text) <= max_chars else text[:max_chars] + "…"

    def claim_id_for_probe_key(self, prop_key: str) -> list[str]:
        return list(self.probe_by_key[prop_key]["target_claim_ids"])
