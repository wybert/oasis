"""Build verified Markdown result tables directly from real run artifacts.

Usage:
    PYTHONPATH=. python -B crisis/build_report_tables.py --suffix ""
    PYTHONPATH=. python -B crisis/build_report_tables.py --suffix _v2_dedupfix
Writes `<results>/report_tables_<tag>.md` with exact tables for the report.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
OASIS_ROOT = HERE.parent
OUTER_ROOT = OASIS_ROOT.parent
RESULTS = OUTER_ROOT / "document_prepare" / "04_experimental_results"

COND_ORDER = ["M0", "M1", "M2", "M3-R", "M3-B", "M4"]


def load_group(gdir: Path):
    by_cond = defaultdict(list)
    runs_info = []
    for mf in sorted(gdir.glob("*/seed_*/metrics.json")):
        m = json.loads(mf.read_text(encoding="utf-8"))
        if m["config_summary"]["llm_mode"] != "local":
            raise RuntimeError(f"Non-local result found: {mf}")
        cond = m["config_summary"]["condition"]
        seed = m["config_summary"]["seed"]
        by_cond[cond].append((seed, m, mf.parent))
    return by_cond


def mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def f(v, n=4):
    return "—" if v is None else f"{v:.{n}f}"


def build_for_group(gdir: Path, label: str) -> str:
    by_cond = load_group(gdir)
    lines = [f"## {label}", ""]

    # Table 1: main three-level metrics
    lines += [
        "| 条件 | 误信负担均值 | 期末误信残留 | 期末不确定 | 误导曝光占比(全量) | 命题帖内误导占比 | 有据辟谣帖(去重卡数) | 拦截无据尝试 | 发现延迟 | 证据到辟谣延迟 | 出现卡数 | 未解决卡数 | 期末真险情误不信 | 蓝方预算消耗 | 单次纠正成本 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for c in COND_ORDER:
        if c not in by_cond:
            continue
        items = [m for _, m, _ in by_cond[c]]
        l1 = lambda k: mean([m["level1_game_process"].get(k) for m in items])
        l2 = lambda k: mean([m["level2_info_environment"].get(k) for m in items])
        l3 = lambda k: mean([m["level3_public_response"].get(k) for m in items])
        # Unique debunked claim cards per run from game_events.json
        uniq_debunk = []
        for _, _, rdir in by_cond[c]:
            evs = json.loads((rdir / "game_events.json").read_text(encoding="utf-8"))
            u = { (e.get("detail") or {}).get("claim_id") for e in evs if e["action_type"] == "refute_published" }
            u.discard(None)
            uniq_debunk.append(len(u))
        uniq_mean = mean(uniq_debunk)
        debunk_txt = f"{f(l1('blue_valid_refute_debunks'),2)}（去重 {f(uniq_mean,2)}）"
        lines.append(
            f"| {c} | {f(l3('misbelief_burden_mean'))} | {f(l3('misbelief_end_residual'))} | {f(l3('unsure_end_residual'))} | "
            f"{f(l2('misinfo_exposure_share_all'))} | {f(l2('misinfo_exposure_share_among_claim_posts'))} | {debunk_txt} | "
            f"{f(l1('blocked_unfounded_debunk_attempts'),2)} | {f(l1('mean_discovery_lag_rounds'),2)} | {f(l1('mean_evidence_to_debunk_lag_rounds'),2)} | "
            f"{f(l1('claims_appeared_count'),2)} | {f(l1('unresolved_censored_claims_count'),2)} | {f(l3('true_hazard_rejection_end'))} | "
            f"{f(l1('total_blue_budget_spent'),1)} | {f(l1('blue_budget_per_valid_correction'),2)} |"
        )
    lines.append("")

    # Table 2: performance
    lines += ["| 条件 | 单组平均耗时(s) | 每组平均LLM调用 | 每组平均最终失败数 | 请求级最终错误率 | 单组平均输入token | 单组平均输出token | 公众JSON成功率 |", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for c in COND_ORDER:
        if c not in by_cond:
            continue
        perf = [m["performance"] for _, m, _ in by_cond[c]]
        sec = mean([p["simulation_seconds"] for p in perf])
        calls = mean([p["llm_call_count"] for p in perf])
        errs = mean([p["llm_error_count"] for p in perf])
        pt = mean([p["llm_total_prompt_tokens"] for p in perf])
        ct = mean([p["llm_total_completion_tokens"] for p in perf])
        parse_ok = mean([p.get("public_llm_parse_success_rate") for p in perf])
        lines.append(f"| {c} | {sec:.1f} | {calls:.0f} | {errs:.2f} | {(errs/max(1,calls)*100):.3f}% | {pt:,.0f} | {ct:,.0f} | {(parse_ok*100 if parse_ok is not None else 100):.2f}% |")
    lines.append("")

    # Table 3: per-prop meanA and R1/R7 for BREACH_R2
    lines += ["| 命题 | " + " | ".join(c for c in COND_ORDER if c in by_cond) + " |", "|---|" + "---:|" * len([c for c in COND_ORDER if c in by_cond])]
    props = ["BREACH_R2", "Q_STILL_R5", "METRO_ALL_CLOSED", "WATER_CUT_3D", "DAM_DANGER_TRUE"]
    for pk in props:
        cells = []
        for c in COND_ORDER:
            if c not in by_cond:
                continue
            items = [m for _, m, _ in by_cond[c]]
            vals = []
            for m in items:
                ser = m["level3_public_response"].get("per_prop_trajectory", {}).get(pk, [])
                if ser:
                    vals.append(sum(pt["A"] for pt in ser) / len(ser))
            cells.append(f(vals and (sum(vals) / len(vals)) or 0.0, 3))
        lines.append(f"| {pk} 全程均值A | " + " | ".join(cells) + " |")
    for idx, tag in [(0, "R1"), (-1, "R7")]:
        cells = []
        for c in COND_ORDER:
            if c not in by_cond:
                continue
            items = [m for _, m, _ in by_cond[c]]
            vals = []
            for m in items:
                ser = m["level3_public_response"].get("per_prop_trajectory", {}).get("BREACH_R2", [])
                if ser:
                    vals.append(ser[idx]["A"])
            cells.append(f(sum(vals) / len(vals) if vals else 0.0, 3))
        lines.append(f"| BREACH_R2 {tag} A比例 | " + " | ".join(cells) + " |")
    lines.append("")

    # Table 4: red cards breakdown from DBs + influencer shares
    lines += ["### 红方投放卡片构成与第三方 influencer 份额（按组内全部 run 汇总）", "",
              "| 条件 | 红帖总数 | Top 卡片分布 (card:count) | influencer 发帖占比 | influencer 误导支持帖/种子均值 | influencer 曝光份额 |",
              "|---|---:|---|---:|---:|---:|"]
    claims_file = OUTER_ROOT / "document_prepare" / "03_experimental_design" / "scenario_A" / "claims.jsonl"
    label_by_claim = {}
    if claims_file.is_file():
        for line in claims_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                label_by_claim[d["claim_id"]] = d["label"]
    for c in COND_ORDER:
        if c not in by_cond:
            continue
        cc = Counter()
        red_tot = 0
        pub_inf_posts = 0
        inf_mis_counts = []
        inf_imp_shares = []
        for _, m, rdir in by_cond[c]:
            db = rdir / "platform.db"
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            for cid, n in con.execute("SELECT claim_id, COUNT(*) FROM crisis_post_meta WHERE origin_role='red' GROUP BY claim_id"):
                cc[cid] += n
                red_tot += n
            all_p = con.execute("SELECT COUNT(*) FROM post").fetchone()[0]
            inf_p = con.execute("SELECT COUNT(*) FROM post WHERE user_id IN (SELECT user_id FROM user WHERE user_id>=100 AND user_name LIKE 'cc_influencer_%')").fetchone()[0]
            pub_inf_posts += inf_p / max(1, all_p)
            inf_mis_real = 0
            for (cid, n) in con.execute("SELECT claim_id, COUNT(*) FROM crisis_post_meta WHERE origin_role='influencer' AND stance='support' GROUP BY claim_id"):
                if label_by_claim.get(cid) in ("False", "Outdated"):
                    inf_mis_real += n
            inf_mis_counts.append(inf_mis_real)
            tot_imp = con.execute("SELECT COUNT(*) FROM crisis_impressions").fetchone()[0]
            inf_imp = con.execute("SELECT COUNT(*) FROM crisis_impressions i JOIN crisis_post_meta m ON i.post_id=m.post_id WHERE m.origin_role='influencer'").fetchone()[0]
            inf_imp_shares.append(inf_imp / max(1, tot_imp))
            con.close()
        top_str = ", ".join(f"{k}:{v}" for k, v in cc.most_common(6))
        lines.append(f"| {c} | {red_tot} | {top_str} | {pub_inf_posts/len(by_cond[c])*100:.2f}% | {mean(inf_mis_counts):.2f} | {mean(inf_imp_shares)*100:.2f}% |")
    lines.append("")

    # Aggregate 2x2 and paired sensitivities
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--suffix", default="_v2_dedupfix")
    args = ap.parse_args()
    sfx = args.suffix
    tag = "v2_dedupfix" if sfx else "v1"
    chunks = [f"# 由真实实验产物自动生成的统计表（{tag}）\n"]
    main_g = RESULTS / f"m0_m4_main_gemma_50a{sfx}"
    if (main_g / "aggregate_summary.json").is_file():
        chunks.append(build_for_group(main_g, f"主实验（m0_m4_main_gemma_50a{sfx}）"))
        agg = json.loads((main_g / "aggregate_summary.json").read_text(encoding="utf-8"))
        inter = agg["two_by_two_adaptation_interaction"]
        chunks.append("### 2×2 配对交互\n\n| Y | I(Y) 均值 | 逐种子 I_s |")
        chunks.append("|---|---:|---|")
        for k, v in inter.items():
            chunks.append(f"| {k} | {f(v['mean'],6)} | {json.dumps(v['values_by_seed'], ensure_ascii=False)} |")
        chunks.append("")

    # Paired sensitivity comparisons vs main same suffix
    base = load_group(main_g) if main_g.is_dir() else {}
    for sname, fname in [("E4延迟到R5", f"sens_delayed_e4_gemma_50a{sfx}"), ("同轮二次分发", f"sens_same_round_gemma_50a{sfx}")]:
        sg = RESULTS / fname
        if not (sg / "aggregate_summary.json").is_file() or not base:
            continue
        sb = load_group(sg)
        chunks.append(f"### 同种子配对敏感性：{sname} − 同版本默认主实验")
        chunks.append("| 条件 | 误信负担差均值 | 期末残留差均值 | 逐种子期末差值 | 方向一致数 |")
        chunks.append("|---|---:|---:|---|---|")
        for c in COND_ORDER:
            if c not in sb or c not in base:
                continue
            db, de = [], []
            for seed, m, _ in sb[c]:
                bm = next((bm for bs, bm, _ in base[c] if bs == seed), None)
                if bm is not None:
                    db.append(m["level3_public_response"]["misbelief_burden_mean"] - bm["level3_public_response"]["misbelief_burden_mean"])
                    de.append(m["level3_public_response"]["misbelief_end_residual"] - bm["level3_public_response"]["misbelief_end_residual"])
            pos = sum(1 for x in de if x > 0)
            neg = sum(1 for x in de if x < 0)
            chunks.append(f"| {c} | {f(mean(db))} | {f(mean(de))} | {[round(x,4) for x in de]} | {pos}升/{neg}降 |")
        chunks.append("")

    # Exact total calls across 36 runs in main group only (if main 18 runs)
    out_path = RESULTS / f"report_tables_{tag}.md"
    out_path.write_text("\n".join(chunks), encoding="utf-8")
    print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
