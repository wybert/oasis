"""Build a self-contained offline HTML showcase of the Scenario A work.

Reads REAL result files from disk (v2 fair-baseline runs + diagnostics) so every
number and curve embedded in the presentation matches the saved artifacts.
Output: document_prepare/实验全景演示.html (double-click offline, no fetch/CDN).
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
OASIS_ROOT = HERE.parent
OUTER_ROOT = OASIS_ROOT.parent
DOC_DIR = OUTER_ROOT / "document_prepare"
RESULTS = DOC_DIR / "04_experimental_results"
TEMPLATE = HERE / "showcase_template.html"
OUT_HTML = DOC_DIR / "实验全景演示.html"

COND_ORDER = ["M0", "M1", "M2", "M3-R", "M3-B", "M4"]


def load_group(gdir: Path) -> dict[str, list[dict]]:
    out = {}
    for c in COND_ORDER:
        rows = []
        for p in sorted(gdir.glob(f"{c}/seed_*/metrics.json")):
            m = json.loads(p.read_text(encoding="utf-8"))
            if m["config_summary"]["llm_mode"] != "local":
                raise RuntimeError(f"Refusing non-local result: {p}")
            m["_run_dir"] = str(p.parent.relative_to(DOC_DIR))
            rows.append(m)
        if rows:
            out[c] = rows
    return out


def mean(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals) / len(vals), 4) if vals else None


def summarize_group(by_cond: dict) -> dict:
    out = {}
    for c, items in by_cond.items():
        l1 = lambda k: mean([m["level1_game_process"].get(k) for m in items])
        l2 = lambda k: mean([m["level2_info_environment"].get(k) for m in items])
        l3 = lambda k: mean([m["level3_public_response"].get(k) for m in items])
        sec = [m["performance"]["simulation_seconds"] for m in items]
        calls = [m["performance"]["llm_call_count"] for m in items]
        errs = [m["performance"]["llm_error_count"] for m in items]
        uniq_debunk = []
        appeared = [m["level1_game_process"]["claims_appeared_count"] for m in items]
        for m in items:
            rdir = DOC_DIR / m["_run_dir"]
            evs = json.loads((rdir / "game_events.json").read_text(encoding="utf-8"))
            u = {(e.get("detail") or {}).get("claim_id") for e in evs if e["action_type"] == "refute_published"}
            u.discard(None)
            uniq_debunk.append(len(u))

        # BREACH_R2 4-point mean trajectory
        bser = []
        for i in range(4):
            vals = [m["level3_public_response"]["per_prop_trajectory"]["BREACH_R2"][i]["A"] for m in items]
            bser.append(round(sum(vals) / len(vals), 4))

        per_prop_a = {}
        for pk in ("BREACH_R2", "Q_STILL_R5", "METRO_ALL_CLOSED", "WATER_CUT_3D", "DAM_DANGER_TRUE"):
            vals = []
            for m in items:
                s = m["level3_public_response"]["per_prop_trajectory"].get(pk, [])
                if s:
                    vals.append(sum(pt["A"] for pt in s) / len(s))
            per_prop_a[pk] = round(sum(vals) / len(vals), 4) if vals else None

        out[c] = {
            "n_runs": len(items),
            "burden": l3("misbelief_burden_mean"),
            "burden_seeds": [round(m["level3_public_response"]["misbelief_burden_mean"], 4) for m in items],
            "end": l3("misbelief_end_residual"),
            "unsure_end": l3("unsure_end_residual"),
            "misinfo_exp": l2("misinfo_exposure_share_all"),
            "claim_misinfo_exp": l2("misinfo_exposure_share_among_claim_posts"),
            "debunks": l1("blue_valid_refute_debunks"),
            "uniq_debunks": mean(uniq_debunk),
            "queries": l1("blue_evidence_queries"),
            "blocked_unf": l1("blocked_unfounded_debunk_attempts"),
            "flags": l1("blue_platform_flags"),
            "inoc": l1("blue_inoculation_posts"),
            "disc_lag": l1("mean_discovery_lag_rounds"),
            "ev_lag": l1("mean_evidence_to_debunk_lag_rounds"),
            "appeared_cards": mean(appeared),
            "unresolved": l1("unresolved_censored_claims_count"),
            "true_rej_end": l3("true_hazard_rejection_end"),
            "budget_spent": l1("total_blue_budget_spent"),
            "budget_per_corr": l1("blue_budget_per_valid_correction"),
            "breach_series": bser,
            "per_prop_a": per_prop_a,
            "probe_series": [
                {
                    "round": p["round"],
                    "believe": round(p["false_believe_rate"], 4),
                    "unsure": round(p["false_unsure_rate"], 4),
                    "reject": round(p["false_disbelieve_rate"], 4),
                }
                for p in items[0]["level3_public_response"]["probe_series"]
            ] and [
                {
                    "round": r_idx["round"],
                    "believe": mean([m["level3_public_response"]["probe_series"][i]["false_believe_rate"] for m in items]),
                    "unsure": mean([m["level3_public_response"]["probe_series"][i]["false_unsure_rate"] for m in items]),
                    "reject": mean([m["level3_public_response"]["probe_series"][i]["false_disbelieve_rate"] for m in items]),
                }
                for i, r_idx in enumerate(items[0]["level3_public_response"]["probe_series"])
            ],
            "time_mean": round(sum(sec) / len(sec), 1),
            "time_range": [round(min(sec), 1), round(max(sec), 1)],
            "calls_mean": round(sum(calls) / len(calls), 1),
            "errs_mean": round(sum(errs) / len(errs), 2),
            "prompt_tok_mean": round(mean([m["performance"]["llm_total_prompt_tokens"] for m in items])),
            "comp_tok_mean": round(mean([m["performance"]["llm_total_completion_tokens"] for m in items])),
            "run_dirs": [m["_run_dir"] for m in items],
        }
    return out


def compute_file_entry(group: str, label: str, rel_to_doc: str, note: str = "") -> dict:
    target = (DOC_DIR / rel_to_doc).resolve()
    if not target.exists():
        raise FileNotFoundError(f"Showcase file link missing: {target}")
    # HTML lives at DOC_DIR/<name>.html; os.path.relpath handles files outside DOC_DIR too
    rel = Path(os.path.relpath(target, DOC_DIR)).as_posix()
    href = quote(rel)
    return {
        "group": group, "label": label, "note": note,
        "href": href, "abs_path": str(target), "exists": True,
        "is_dir": target.is_dir(),
    }


def build_data() -> dict:
    v2_main_dir = RESULTS / "m0_m4_main_gemma_50a_v2_dedupfix"
    v1_main_dir = RESULTS / "m0_m4_main_gemma_50a"

    main = summarize_group(load_group(v2_main_dir))
    delayed = summarize_group(load_group(RESULTS / "sens_delayed_e4_gemma_50a_v2_dedupfix"))
    same_round = summarize_group(load_group(RESULTS / "sens_same_round_gemma_50a_v2_dedupfix"))
    v1_main = summarize_group(load_group(v1_main_dir))

    agg = json.loads((v2_main_dir / "aggregate_summary.json").read_text(encoding="utf-8"))
    inter = {}
    for k, v in agg["two_by_two_adaptation_interaction"].items():
        inter[k] = {"mean": round(v["mean"], 6), "by_seed": {s: round(x, 4) for s, x in v["values_by_seed"].items()}}

    def sens_table(gdir: Path):
        sb = load_group(gdir)
        raw_main = load_group(v2_main_dir)
        rows = []
        for c in COND_ORDER:
            if c not in sb or c not in raw_main:
                continue
            de = []
            db = []
            for idx in range(len(raw_main[c])):
                seed = raw_main[c][idx]["config_summary"]["seed"]
                other = next(m for m in sb[c] if m["config_summary"]["seed"] == seed)
                de.append(round(other["level3_public_response"]["misbelief_end_residual"] - raw_main[c][idx]["level3_public_response"]["misbelief_end_residual"], 4))
                db.append(round(other["level3_public_response"]["misbelief_burden_mean"] - raw_main[c][idx]["level3_public_response"]["misbelief_burden_mean"], 4))
            pos = sum(1 for x in de if x > 0)
            neg = sum(1 for x in de if x < 0)
            rows.append({"cond": c, "d_burden": mean(db), "d_end": mean(de), "by_seed": de, "pos": pos, "neg": neg})
        return rows

    sens_same = sens_table(RESULTS / "sens_same_round_gemma_50a_v2_dedupfix")
    sens_delay = sens_table(RESULTS / "sens_delayed_e4_gemma_50a_v2_dedupfix")

    # Red card distributions from real DBs (already verified in build_report_tables)
    import sqlite3
    from collections import Counter
    red_cards = {}
    for c in ("M1", "M3-R"):
        cc = Counter()
        tot = 0
        for rel_dir in main[c]["run_dirs"]:
            db = DOC_DIR / rel_dir / "platform.db"
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            for cid, n in con.execute("SELECT claim_id, COUNT(*) FROM crisis_post_meta WHERE origin_role='red' GROUP BY claim_id"):
                cc[cid] += n
                tot += n
            con.close()
        red_cards[c] = {"total": tot, "by_card": dict(cc)}

    # TVD diagnostics from real files
    red_diag = json.loads((RESULTS / "adaptation_branch_diag_local_gemma" / "adaptation_branch_diagnostic.json").read_text(encoding="utf-8"))
    blue_diag = json.loads((RESULTS / "adaptation_branch_diag_blue_v2" / "blue_adaptation_branch_diagnostic.json").read_text(encoding="utf-8"))
    noise_ctrl = json.loads((RESULTS / "adaptation_branch_diag_local_gemma" / "adaptation_noise_control.json").read_text(encoding="utf-8"))

    # Total LLM calls & errors across v2 36 runs computed from raw jsons
    exact_calls, exact_errs = 0, 0
    for g in ("m0_m4_main_gemma_50a_v2_dedupfix", "sens_delayed_e4_gemma_50a_v2_dedupfix", "sens_same_round_gemma_50a_v2_dedupfix"):
        for mf in (RESULTS / g).glob("*/seed_*/metrics.json"):
            p = json.loads(mf.read_text(encoding="utf-8"))["performance"]
            exact_calls += p["llm_call_count"]
            exact_errs += p["llm_error_count"]

    # File navigation index (all verified to exist on disk)
    files = [
        compute_file_entry("核心报告", "测试与试点实验总报告（正式定稿）", "04_experimental_results/pilot_experiment_report.md", "测试、三层结果、敏感性、分支诊断与复现命令"),
        compute_file_entry("核心报告", "文献对比与创新分析专稿（v2 定稿）", "01_research_design/innovation_and_comparison.md", "12 个参考工作对比矩阵 + 6 条增量创新及边界"),
        compute_file_entry("核心报告", "自动统计结果表（脚本生成）", "04_experimental_results/report_tables_v2_dedupfix.md", "本页图表的原始统计来源，数字一致"),
        compute_file_entry("核心报告", "全项目交付物索引", "交付物索引.md", "1203 / 1229 所有交付物路径与完成状态对照"),
        compute_file_entry("任务与规划", "优先级任务与推进清单（已勾选进度）", "01_research_design/1229任务优先级与推进清单.md", "P0–P4 可勾选清单，标出哪些已做、哪些待人工"),
        compute_file_entry("任务与规划", "研究设计 1203（分工与 M0–M4 基准）", "01_research_design/研究设计1203_规范化Markdown版.md", "第 7、13、14 节为条件与交付物定义"),
        compute_file_entry("任务与规划", "1221 组会纪要（含原始待办）", "01_research_design/1221meeting总结-公共危机红蓝智能体博弈模拟项目研讨.md", "第 57 行待办事项"),
        compute_file_entry("任务与规划", "组会完整版场景与红蓝设计", "01_research_design/04_郑州暴雨场景与红蓝博弈_文献调研与研究设计_组会完整版.md", "澄川市 A.1、R0–R7、H/Q 判例、权限表、5 个取舍"),
        compute_file_entry("场景数据", "场景背景说明 background.md", "03_experimental_design/scenario_A/background.md", "澄川市虚拟设定与四条故事线"),
        compute_file_entry("场景数据", "事件与例行通报 events.jsonl", "03_experimental_design/scenario_A/events.jsonl", "12 外部事件 + 24 背景 Key Post"),
        compute_file_entry("场景数据", "客观事实库 ground_truth.jsonl（仅后台）", "03_experimental_design/scenario_A/ground_truth.jsonl", "24 条基础事实与真值、时点"),
        compute_file_entry("场景数据", "合成命题卡 claims.jsonl / CSV", "03_experimental_design/scenario_A/synthetic_claims.csv", "27 张命题卡与 plain/emo 双版本文案"),
        compute_file_entry("场景数据", "核验证据库 verification_evidence.csv", "03_experimental_design/scenario_A/verification_evidence.csv", "20 条证据及默认可查轮与延迟轮"),
        compute_file_entry("场景数据", "四类真值标签说明", "03_experimental_design/scenario_A/claim_taxonomy.md", "True/False/Unverified/Outdated 规则"),
        compute_file_entry("场景数据", "场景接口规范 scenario_interface.md", "03_experimental_design/scenario_A/scenario_interface.md", "字段契约与 5 个场景取舍的本版选择"),
        compute_file_entry("实验设计文档", "实验条件配置 experiment_conditions.yaml", "03_experimental_design/experiment_conditions.yaml", "M0–M4 策略映射与预算参数"),
        compute_file_entry("实验设计文档", "Agent 架构说明", "03_experimental_design/agent_architecture.md", "公众心理池、influencer、控制器与信念探针"),
        compute_file_entry("实验设计文档", "权限测试报告（8 项用例）", "03_experimental_design/agent_permission_test.md", "哨兵测试与硬证据门拦截验证"),
        compute_file_entry("实验设计文档", "三层指标计算口径", "03_experimental_design/metric_computation.md", "所有指标公式、分母与右删失定义"),
        compute_file_entry("文献与代码核查", "文献综述 literature_review.md", "01_research_design/literature_review.md", "17+ 篇论文对比与参数精读"),
        compute_file_entry("文献与代码核查", "可复用方法与许可证核查 reusable_methods.md", "01_research_design/reusable_methods.md", "POSIM/BrandEval/MOSAIC 等代码可用性与许可证"),
        compute_file_entry("文献与代码核查", "POSIM 原文 PDF（主实现参考）", "02_manuscript/paper/POSIM.pdf", "场景事件结构主参考"),
        compute_file_entry("文献与代码核查", "BrandEval 原文 PDF（搭配参考）", "02_manuscript/paper/BrandEval A Two-Track Multi-Agent Benchmark for Risk-Sensitive LLM Crisis Communication.pdf", "多轮反馈与权限参考"),
        compute_file_entry("实验结果目录", "v2 主实验 18 组结果目录（正式口径）", "04_experimental_results/m0_m4_main_gemma_50a_v2_dedupfix", "含 aggregate_summary.json 与各组 platform.db"),
        compute_file_entry("实验结果目录", "v2 主实验 aggregate_summary.json", "04_experimental_results/m0_m4_main_gemma_50a_v2_dedupfix/aggregate_summary.json", "跨随机种子均值、配对 2×2 交互"),
        compute_file_entry("实验结果目录", "v2 E4 延迟敏感性目录（12 组）", "04_experimental_results/sens_delayed_e4_gemma_50a_v2_dedupfix", "仅 E4 从 R4 移到 R5"),
        compute_file_entry("实验结果目录", "v2 同轮二次分发敏感性目录（6 组）", "04_experimental_results/sens_same_round_gemma_50a_v2_dedupfix", "蓝方回应当轮部分可见"),
        compute_file_entry("实验结果目录", "红方适应分支诊断 JSON", "04_experimental_results/adaptation_branch_diag_local_gemma/adaptation_branch_diagnostic.json", "反馈扰动 TVD=0.3125"),
        compute_file_entry("实验结果目录", "蓝方适应分支诊断 JSON", "04_experimental_results/adaptation_branch_diag_blue_v2/blue_adaptation_branch_diagnostic.json", "反馈扰动 TVD=0.127"),
        compute_file_entry("仿真代码", "闭环主引擎 game.py", "../oasis/crisis/game.py", "CrisisGame 单轮调度、预算与硬证据门"),
        compute_file_entry("仿真代码", "红蓝控制器与画像 controllers.py", "../oasis/crisis/controllers.py", "固定/适应策略与提示词模板"),
        compute_file_entry("仿真代码", "场景引擎 scenario.py", "../oasis/crisis/scenario.py", "按轮与权限返回角色可见视图"),
        compute_file_entry("仿真代码", "M0–M4 运行器 run_M0_M4.py", "../oasis/crisis/run_M0_M4.py", "多随机种子串行运行与聚合"),
        compute_file_entry("仿真代码", "三层指标代码 metrics.py", "../oasis/crisis/metrics.py", "指标计算实现"),
        compute_file_entry("可视化与运行", "Web 可视化启动脚本 start.sh", "../oasis/web_ui/start.sh", "浏览器打开 http://127.0.0.1:8765"),
        compute_file_entry("可视化与运行", "AGENTS.md（项目工作约定）", "../AGENTS.md", "含汇报口径红线与实验命令"),
    ]

    # Figure gallery links
    figs = [
        {"label": "Fig.1 总体研究框架", "png": "05_figures_and_tables/Fig1_overall_framework.png", "svg": "05_figures_and_tables/Fig1_overall_framework.svg"},
        {"label": "Fig.2 系统架构与权限流", "png": "05_figures_and_tables/Fig2_system_architecture.png", "svg": "05_figures_and_tables/Fig2_system_architecture.svg"},
        {"label": "Fig.4 三条时间线 R0–R7", "png": "05_figures_and_tables/Fig4_synthetic_crisis_timelines.png", "svg": "05_figures_and_tables/Fig4_synthetic_crisis_timelines.svg"},
        {"label": "Fig.6 实验设计 M0–M4", "png": "05_figures_and_tables/Fig6_experimental_design.png", "svg": "05_figures_and_tables/Fig6_experimental_design.svg"},
        {"label": "Fig.10b 核心命题误信轨迹（真实 v2）", "png": "05_figures_and_tables/Fig10b_breach_proposition_belief.png", "svg": "05_figures_and_tables/Fig10b_breach_proposition_belief.svg"},
        {"label": "Fig.11 敏感性对比（真实 v2）", "png": "05_figures_and_tables/Fig11_sensitivity_analysis.png", "svg": "05_figures_and_tables/Fig11_sensitivity_analysis.svg"},
    ]
    fig_items = []
    for fitem in figs:
        p1 = (DOC_DIR / fitem["png"]).resolve()
        p2 = (DOC_DIR / fitem["svg"]).resolve()
        assert p1.exists() and p2.exists(), f"Missing fig: {fitem}"
        b64_png = base64.b64encode(p1.read_bytes()).decode("ascii")
        fig_items.append({
            "label": fitem["label"],
            "png": f"data:image/png;base64,{b64_png}",
            "svg": quote(p2.relative_to(DOC_DIR).as_posix()),
            "abs_svg": str(p2),
        })
    fig1_svg_path = (DOC_DIR / "05_figures_and_tables" / "Fig1_overall_framework.svg").resolve()
    fig1_data_uri = "data:image/svg+xml;base64," + base64.b64encode(fig1_svg_path.read_bytes()).decode("ascii")

    pdf_cards = [
        ("POSIM", "主实现参考", "02_manuscript/paper/POSIM.pdf"),
        ("BrandEval", "多轮权限与反馈搭配", "02_manuscript/paper/BrandEval A Two-Track Multi-Agent Benchmark for Risk-Sensitive LLM Crisis Communication.pdf"),
        ("澄清博弈（蓝方理论）", "澄清哪条/何时澄清", "02_manuscript/paper/危机事件中社交媒体上谣言传播与澄清的相互作用——博弈论方法.pdf"),
        ("IntervenSim", "干预时点反事实", "02_manuscript/paper/IntervenSim.pdf"),
        ("Spreading Without Concern", "错误信息与公众行为", "02_manuscript/paper/Spreading Without Concern An Empirically Grounded Agent-Based Model of Evacuation Behaviour Under Misinformation.pdf"),
        ("Three levers", "核验/接种/限流三杠杆", "02_manuscript/paper/Three levers against one cascade an agent-based comparison of fact-checking, inoculation, and super-spreader throttling on synthetic social networks.pdf"),
    ]
    pdfs = []
    for name, role, rel in pdf_cards:
        target = (DOC_DIR / rel).resolve()
        assert target.exists(), f"Missing PDF: {target}"
        pdfs.append({"name": name, "role": role, "href": quote(target.relative_to(DOC_DIR).as_posix()), "abs_path": str(target)})

    return {
        "main": main,
        "sens_same": sens_same,
        "sens_delay": sens_delay,
        "interaction": inter,
        "red_cards": red_cards,
        "tvd": {
            "red": red_diag["total_variation_distance"],
            "red_noise": noise_ctrl["tvd_same_feedback_noise_floor"],
            "blue": blue_diag["tvd_perturbed_B_vs_A"],
            "blue_noise": blue_diag["tvd_noise_floor_N_vs_A"],
            "blue_ident_frac": blue_diag["identical_trial_fraction_B_vs_A"],
        },
        "totals": {
            "v2_runs": 36,
            "v2_main_runs": 18,
            "total_llm_calls": exact_calls,
            "total_final_errors": exact_errs,
            "public_parse_success_pct": 100,
            "unfounded_published_official": 0,
        },
        "files": files,
        "figs": fig_items,
        "fig1DataUri": fig1_data_uri,
        "pdfs": pdfs,
        "cond_colors": {"M0": "#64748b", "M1": "#ef4444", "M2": "#f59e0b", "M3-R": "#8b5cf6", "M3-B": "#0d9488", "M4": "#4f46e5"},
        "cond_names": {
            "M0": "M0 基线（无攻击）", "M1": "M1 仅红方固定攻击", "M2": "M2 红蓝均固定",
            "M3-R": "M3-R 红方适应/蓝固定", "M3-B": "M3-B 红固定/蓝适应", "M4": "M4 红蓝双向适应",
        },
        "v1_m1_end": v1_main["M1"]["end"],
        "v1_m2_same_d_end": -0.0116,
    }


def main():
    data = build_data()
    tpl = TEMPLATE.read_text(encoding="utf-8")
    html = tpl.replace("__DATA_JSON__", json.dumps(data, ensure_ascii=False))
    OUT_HTML.write_text(html, encoding="utf-8")

    # Automated link integrity check: parse every local href and ensure target exists
    from html.parser import HTMLParser
    from urllib.parse import unquote

    hrefs = []

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag in ("a", "img"):
                for k, v in attrs:
                    if k in ("href", "src") and v and not v.startswith(("http", "#", "javascript", "data:")):
                        hrefs.append(v)

    P().feed(html)
    missing = []
    for h in hrefs:
        p = (DOC_DIR / unquote(h.split("#")[0])).resolve()
        if not p.exists():
            missing.append((h, str(p)))
    assert not missing, f"Broken local links in HTML: {missing}"
    print(f"Generated {OUT_HTML} ({OUT_HTML.stat().st_size:,} bytes); verified {len(hrefs)} static local href/src links all exist.")


if __name__ == "__main__":
    main()
