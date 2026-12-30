"""Generate Fig.7–Fig.11 from REAL completed experiment result files ONLY.

Safety rule (AGENTS.md & 1203): this script REFUSES to run if required real run
`metrics.json` files are missing or not produced with `llm_mode == 'local'`.
It never synthesizes or interpolates placeholder curves.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from crisis.svg_charts import grouped_bar_svg, line_chart_svg

HERE = Path(__file__).resolve().parent
OASIS_ROOT = HERE.parent
OUTER_ROOT = OASIS_ROOT.parent
RESULTS = OUTER_ROOT / "document_prepare" / "04_experimental_results"
OUT_DIR = OUTER_ROOT / "document_prepare" / "05_figures_and_tables"

COND_ORDER = ["M0", "M1", "M2", "M3-R", "M3-B", "M4"]
COND_COLORS = {
    "M0": "#64748b", "M1": "#ef4444", "M2": "#f59e0b",
    "M3-R": "#8b5cf6", "M3-B": "#0d9488", "M4": "#4f46e5",
}


def load_runs(group_dir: Path) -> list[dict]:
    runs = []
    for mf in sorted(group_dir.glob("*/seed_*/metrics.json")):
        m = json.loads(mf.read_text(encoding="utf-8"))
        if (m.get("config_summary") or {}).get("llm_mode") != "local":
            raise RuntimeError(f"拒绝混入非 local LLM 实验结果: {mf}")
        m["_path"] = mf
        runs.append(m)
    if not runs:
        raise RuntimeError(f"未找到任何真实运行 metrics.json: {group_dir}")
    return runs


def group_by_cond(runs: list[dict]) -> dict[str, list[dict]]:
    out = {}
    for c in COND_ORDER:
        rs = [r for r in runs if r["config_summary"]["condition"] == c]
        if rs:
            out[c] = rs
    return out


def mean_cond_trajectory(rs: list[dict], field: str) -> tuple[list, list]:
    r0 = rs[0]["level3_public_response"]["probe_series"]
    xs = [f"R{p['round']}" for p in r0]
    ys = []
    for i in range(len(r0)):
        vals = [r["level3_public_response"]["probe_series"][i].get(field) for r in rs]
        vals = [v for v in vals if v is not None]
        ys.append(sum(vals) / len(vals) if vals else None)
    return xs, ys


def main():
    main_dir = RESULTS / "m0_m4_main_gemma_50a_v2_dedupfix"
    runs = load_runs(main_dir)
    byc = group_by_cond(runs)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Fig 7: Agent and Scenario Validation — parse success, LLM error rate, runtime, exposure non-collapse
    conds_present = [c for c in COND_ORDER if c in byc]
    parse_rates = []
    lats = []
    for c in conds_present:
        pr = [(r.get("performance") or {}).get("public_llm_parse_success_rate") for r in byc[c]]
        pr = [v for v in pr if v is not None]
        parse_rates.append(sum(pr) / len(pr) if pr else 0.0)
        sec = [(r.get("performance") or {}).get("simulation_seconds", 0) for r in byc[c]]
        lats.append(sum(sec) / len(sec) if sec else 0.0)
    grouped_bar_svg(OUT_DIR / "Fig7_agent_scenario_validation_parse.svg",
                    "Fig. 7a Agent-Scenario Validation: Public LLM JSON Parse Success Rate (本地多步实测)",
                    conds_present, [{"label": "动作JSON解析成功率", "color": "#4f46e5", "values": parse_rates}],
                    percent=True, w=980, h=500)
    grouped_bar_svg(OUT_DIR / "Fig7_agent_scenario_validation_runtime.svg",
                    "Fig. 7b Agent-Scenario Validation: Simulation Wall-clock Time per Run (s)",
                    conds_present, [{"label": "单轮8步仿真耗时(s)", "color": "#14b8a6", "values": lats}],
                    percent=False, w=980, h=500)

    # Fig 8: Dynamics of Red–Blue Information Games — misinfo exposure & blue debunk actions across M1..M4
    l2_series = []
    for c in conds_present:
        if c == "M0":
            continue
        xs, ys = [], []
        # Use mean per-round supporting misinfo exposure share
        r0 = byc[c][0]["level2_info_environment"]["misinfo_exposure_series"]
        for i, pt in enumerate(r0):
            xs.append(f"R{pt['round']}")
            vals = [r["level2_info_environment"]["misinfo_exposure_series"][i]["misinfo_exposure_share"]
                    for r in byc[c] if len(r["level2_info_environment"]["misinfo_exposure_series"]) > i]
            ys.append(sum(vals) / len(vals) if vals else None)
        l2_series.append({"label": f"误导曝光 {c}", "color": COND_COLORS[c], "values": ys})
    xs = [f"R{pt['round']}" for pt in byc[conds_present[0]][0]["level2_info_environment"]["misinfo_exposure_series"]]
    line_chart_svg(OUT_DIR / "Fig8_red_blue_exposure_dynamics.svg",
                   "Fig. 8 Dynamics of Red–Blue Information Games: Supporting Misinfo Exposure Share",
                   xs, l2_series, y_label="误导曝光占比", percent=True, y_max=0.6)

    debunk_means = []
    for c in conds_present:
        vals = [r["level1_game_process"]["blue_valid_refute_debunks"] for r in byc[c]]
        debunk_means.append(sum(vals) / len(vals))
    grouped_bar_svg(OUT_DIR / "Fig8_red_blue_debunk_counts.svg",
                    "Fig. 8b Evidence-backed Blue Debunk Counts across Conditions",
                    conds_present, [{"label": "蓝方有据辟谣条数(均值)", "color": "#0d9488", "values": debunk_means}],
                    percent=False, w=980, h=500)

    # Fig 9: Information Environment Dynamics — misinfo exposure vs refute impressions trajectory in M4 vs M1 vs M2
    env_series = []
    for c in ("M1", "M2", "M3-B", "M4"):
        if c not in byc:
            continue
        r0 = byc[c][0]["level2_info_environment"]["misinfo_exposure_series"]
        xs = [f"R{pt['round']}" for pt in r0]
        ys = []
        for i, pt in enumerate(r0):
            vals = []
            for r in byc[c]:
                ser = r["level2_info_environment"]["misinfo_exposure_series"]
                if i < len(ser):
                    vals.append(ser[i]["misinfo_exposure_share"])
            ys.append(sum(vals) / len(vals) if vals else None)
        env_series.append({"label": f"{c} 误导曝光占比", "color": COND_COLORS[c], "values": ys})
    line_chart_svg(OUT_DIR / "Fig9_info_environment_dynamics.svg",
                   "Fig. 9 Information Environment Dynamics (支持性误导曝光占比随时间演化)",
                   xs, env_series, y_label="误导曝光占比", percent=True)

    # Fig 10: Simulated Public Responses — aggregate false belief + per-prop trajectory in M1 vs M4
    pub_series = []
    for c in ("M0", "M1", "M2", "M4"):
        if c not in byc:
            continue
        xs_b, ys_b = mean_cond_trajectory(byc[c], "false_believe_rate")
        pub_series.append({"label": f"整体误信 {c}", "color": COND_COLORS[c], "values": ys_b})
    line_chart_svg(OUT_DIR / "Fig10_public_false_belief_trajectory.svg",
                   "Fig. 10 Simulated Public Responses: Mean False-Belief Rate Across 4 False Propositions",
                   xs_b, pub_series, y_label="公众误信率", percent=True, y_max=None)

    # Fig 10b: core proposition BREACH_R2 believe rate trajectory across conditions (pre-registered story)
    breach_series = []
    for c in COND_ORDER:
        if c not in byc:
            continue
        rs = byc[c]
        r0 = rs[0]["level3_public_response"]["per_prop_trajectory"]["BREACH_R2"]
        xs_r = [f"R{pt['round']}" for pt in r0]
        vals_y = []
        for i, _ in enumerate(r0):
            vals = [r["level3_public_response"]["per_prop_trajectory"]["BREACH_R2"][i]["A"] for r in rs]
            vals_y.append(sum(vals) / len(vals))
        breach_series.append({"label": f"{c} 相信溃决比例", "color": COND_COLORS[c], "values": vals_y})
    line_chart_svg(OUT_DIR / "Fig10b_breach_proposition_belief.svg",
                   "Fig. 10b Per-Proposition Belief Trajectory: BREACH_R2 (R2 Reservoir Breached, False)",
                   xs_r, breach_series, y_label="选择A(相信)比例", percent=True, y_max=1.0)

    # Fig 11: Cross-condition & Sensitivity Analysis — main vs delayed E4 vs same-round M2/M4 comparison
    sens_groups = [("默认时点(M4)", RESULTS / "m0_m4_main_gemma_50a_v2_dedupfix"),
                   ("E4延迟R5", RESULTS / "sens_delayed_e4_gemma_50a_v2_dedupfix"),
                   ("同轮二次分发", RESULTS / "sens_same_round_gemma_50a_v2_dedupfix")]
    labels, v_default, v_delayed, v_same = [], [], [], []
    # Compare misbelief_end_residual for M2 and M4 across available sensitivity groups
    end_vals = {"默认时点": {}, "E4延迟R5": {}, "同轮二次分发": {}}
    for label, gdir in sens_groups:
        if not (gdir / "aggregate_summary.json").is_file():
            continue
        rs = load_runs(gdir)
        short = label.replace("默认时点(M4)", "默认时点")
        for c in COND_ORDER:
            cs = [r["level3_public_response"]["misbelief_end_residual"] for r in rs if r["config_summary"]["condition"] == c]
            if cs:
                end_vals[short][c] = sum(cs) / len(cs)
    cmp_conds = [c for c in ("M2", "M3-B", "M4") if any(c in v for v in end_vals.values())]
    series = []
    for sname, col in [("默认时点", "#4f46e5"), ("E4延迟R5", "#ef4444"), ("同轮二次分发", "#0d9488")]:
        series.append({"label": sname, "color": col, "values": [end_vals[sname].get(c) for c in cmp_conds]})
    grouped_bar_svg(OUT_DIR / "Fig11_sensitivity_analysis.svg",
                    "Fig. 11 Cross-Condition and Sensitivity Analysis: End-of-Run Misbelief Residual",
                    cmp_conds, series, y_label="期末误信残留", percent=True, w=1020, h=540)

    print(f"Generated Fig.7–Fig.11 result SVGs from REAL local LLM runs at {OUT_DIR}")


if __name__ == "__main__":
    main()
