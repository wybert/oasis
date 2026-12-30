"""Generate Fig.1 - Fig.6 framework/architecture/design SVGs (no result data needed)."""

from __future__ import annotations

from pathlib import Path

from crisis.svg_charts import SVG

HERE = Path(__file__).resolve().parent
OASIS_ROOT = HERE.parent
OUTER_ROOT = OASIS_ROOT.parent
OUT_DIR = OUTER_ROOT / "document_prepare" / "05_figures_and_tables"

PALETTE = {
    "blue": ("#eef2ff", "#6366f1", "#312e81"),
    "teal": ("#f0fdfa", "#14b8a6", "#115e59"),
    "red": ("#fef2f2", "#f87171", "#991b1b"),
    "amber": ("#fffbeb", "#fbbf24", "#92400e"),
    "slate": ("#f8fafc", "#94a3b8", "#1e293b"),
    "green": ("#f0fdf4", "#4ade80", "#166534"),
}


def fig1():
    s = SVG(1120, 660, "Fig. 1  Overall Research Framework (总体研究框架)")
    s.box(40, 80, 240, 150, "第一层 现实经验依据", ["2021郑州暴雨调查报告", "辟谣记录与典型失真类型", "事件逻辑图与预警链文献", "（仅取约束，不复用身份）"], *PALETTE["slate"])
    s.box(320, 80, 260, 150, "第二层 合成危机场景", ["虚拟城市 澄川市 · R0–R7", "4条故事线 · 24条事实命题", "12外部事件 + 24背景KeyPost", "Ground Truth + 证据时间表"], *PALETTE["blue"])
    s.box(620, 80, 220, 150, "第三层 动态信息环境", ["官方例行通报 P0–P5", "核验证据 E0–E16", "False/Outdated 旧闻与谣言", "同伴评论与热度反馈"], *PALETTE["amber"])
    s.box(880, 80, 210, 150, "第四层 红蓝持续博弈", ["Red：固定 vs 反馈适应", "Blue：固定 vs 适应核验", "共享预算与权限隔离", "多轮攻防闭环交互"], *PALETTE["red"])
    s.arrow(280, 155, 320, 155); s.arrow(580, 155, 620, 155); s.arrow(840, 155, 880, 155)

    s.box(290, 310, 560, 120, "底座平台：OASIS 社交模拟引擎（SQLite 原生数据 + 精确曝光记录）",
          ["原生发帖 / 转发 / 引用 / 评论 / 点赞 / 关注 / 平台标记举报 / do_nothing",
           "独立审计侧表 crisis_* 记录命题映射、逐人曝光与独立信念探针（不改 OASIS 原表结构）"], *PALETTE["slate"])
    for x in (460, 730, 980):
        pass
    s.arrow(440, 230, 460, 310); s.arrow(730, 230, 640, 310); s.arrow(985, 230, 790, 310)

    s.box(140, 500, 840, 110, "第五层 三层社会影响与博弈评价（基于真实多随机种子独立运行）",
          ["Level 1 攻防过程：发现延迟 · 证据可用到有据纠正延迟 · 预算与误纠正 · 未纠正右删失",
           "Level 2 信息环境：误导曝光占比 · Outdated 再现 · 辟谣后再传播",
           "Level 3 公众响应：固定命题误信轨迹(A/B/C) · 期末残留 · 真险情误不信（过度怀疑副作用）"], *PALETTE["teal"])
    s.arrow(570, 430, 570, 500)
    s.save(OUT_DIR / "Fig1_overall_framework.svg")


def fig2():
    s = SVG(1120, 640, "Fig. 2  System Architecture (系统架构与权限数据流)")
    s.box(40, 70, 1030, 70, "", [], "#f1f5f9", "#94a3b8")
    s.text(555, 112, "场景数据层 document_prepare/03_experimental_design/scenario_A/：events.jsonl · ground_truth.jsonl · claims.jsonl · verification_evidence.csv", 14, "#1e293b", weight="700")

    s.box(40, 175, 250, 175, "ScenarioEngine 场景引擎", ["只读加载命题/事实/证据", "R0–R7 确定性世界时间线 A", "blue_query_evidence 权限检查", "E4 默认R4/延迟版R5"], *PALETTE["blue"])
    s.box(335, 175, 240, 175, "Red Controller 红方", ["只看审核库文案（无label）", "看公开互动与辟谣反馈", "fixed / adaptive 策略", "预算 5.0 点/轮"], *PALETTE["red"])
    s.box(335, 405, 240, 165, "Blue Controller 蓝方", ["只看监测Top-K公开候选", "只看已到手证据原文", "查证据→回应两步决策", "预算 6.0 点/轮"], *PALETTE["teal"])
    s.box(620, 175, 220, 395, "CrisisGame 执行与校验器", ["单轮固定顺序调度器", "OASIS Platform 原生动作", "预算扣费与上限硬约束", "蓝方证据合规门：", "· 无已查证据拦截辟谣", "· True命题禁发反驳", "· 证据时间覆盖校验", "快照 backup/restore"], *PALETTE["slate"])
    s.box(880, 175, 200, 185, "OASIS Platform DB", ["原生 user/post/comment", "原生 like/follow/trace", "新增独立审计侧表", "crisis_post_meta 等"], *PALETTE["blue"])
    s.box(880, 405, 200, 165, "Web 可视化观察台", ["红蓝攻防看板（第7页）", "分命题误信曲线对比", "跨M0–M4条件汇总与交互", "社交广场/图谱/画像联动"], *PALETTE["green"])

    s.arrow(165, 140, 165, 175)
    s.arrow(165, 260, 335, 260, label="授权库视图(无真值)", label_offset=(0, -12))
    s.arrow(290, 300, 335, 470, label="仅已到证据查询", label_offset=(-10, 0))
    s.arrow(455, 350, 455, 405)
    s.arrow(575, 260, 620, 260, label="红方计划JSON")
    s.arrow(575, 470, 620, 470, label="蓝方计划JSON")
    s.arrow(840, 260, 880, 260); s.arrow(840, 470, 880, 470)
    s.arrow(980, 360, 980, 405)
    s.save(OUT_DIR / "Fig2_system_architecture.svg")


def fig3():
    s = SVG(1120, 650, "Fig. 3  Agent Roles, Capabilities and Information Permissions (三类角色能力与权限)")
    s.box(40, 70, 330, 300, "Red 受控策略角色", ["4 个外观普通市民/本地号", "知识：授权误导卡片文案 + 公开反馈", "能力：publish 发审核文案 / amplify 放大", "限制：预算 5 点/轮、不可见真值与蓝方队列", "模式：固定脚本 vs 公开反馈适应"], *PALETTE["red"], title_size=15)
    s.box(395, 70, 330, 300, "Blue 官方治理角色", ["官方应急账号（同时发例行通报）", "知识：监测 Top-8 公开候选 + 已查证据", "能力：query 证据 / refute / support / inoculate / flag", "限制：证据未到达不可查、无据辟谣硬拦截", "预算 6 点/轮，固定 vs 适应"], *PALETTE["teal"], title_size=15)
    s.box(750, 70, 330, 300, "Public 异质公众（含第三方大V）", ["50–100 名公众（含约12% influencer）", "B_psy 五类心理池 + 四类行为原型 + 信任差异", "只接收自身 feed 实际曝光的帖子", "动作：转/引转/评/赞/新帖/沉默（OASIS原生）", "立场与后台命题卡仅作评估元数据"], *PALETTE["blue"], title_size=15)

    s.box(40, 430, 1040, 170, "权限隔离边界（白名单投影 + 哨兵测试验证）",
          ["控制器与评估器独占：真值标签 label / ground_truth、未来轮世界状态、完整证据映射表",
           "红方与蓝方彼此不可见私有策略参数、待查队列和私有状态；公众只见自己信息流内容",
           "独立无状态信念探针在固定测量轮从个人记忆状态副本读取 A/B/C 判断，不写回平台与记忆"], *PALETTE["amber"], title_size=14, text_size=13)
    s.arrow(370, 220, 395, 220, label="通过公开帖间接对抗"); s.arrow(725, 220, 750, 220, label="误导/澄清触达")
    s.arrow(205, 370, 205, 430); s.arrow(560, 370, 560, 430); s.arrow(915, 370, 915, 430)
    s.save(OUT_DIR / "Fig3_agent_roles_permissions.svg")


def fig4():
    s = SVG(1180, 620, "Fig. 4  Empirically Informed Synthetic Crisis Scenarios (三条时间线与 R0–R7 事件结构)")
    cols = ["R0\n预警", "R1\n险情", "R2\n险情", "R3\n应急", "R4\n应急", "R5\n应急", "R6\n应急", "R7\n恢复"]
    x0, step = 238, 120
    for i, c in enumerate(cols):
        a, b = c.split("\n")
        s.text(x0 + i * step, 82, a, 14, "#0f172a", weight="700")
        s.text(x0 + i * step, 101, b, 12, "#64748b")

    s.box(20, 120, 132, 118, "时间线 A", ["客观灾情与", "世界状态", "（固定可控）"], *PALETTE["blue"])
    a_nodes = ["红色预警\n生效", "水位上涨\n尚未漫坝", "漫坝重大\n险情未溃", "Q已办结\n（内部状态）", "既有事实\n不变", "险情仍在\nQ已办结", "覆盖R6\n通报基础", "险情解除\n恢复常态"]
    for i, t in enumerate(a_nodes):
        l1, l2 = t.split("\n")
        s.box(x0 - 52 + i * step, 125, 108, 88, "", [l1, l2], *PALETTE["blue"], text_size=11.5)

    s.box(20, 255, 132, 145, "时间线 B", ["证据可查与", "官方公开通报", "（分轨管理）"], *PALETTE["teal"])
    b_nodes = ["E0可查\nP0预警", "E1/E2可查\nP1求助登记", "E3可查(不含\n溃坝排除) P2", "无新例行帖\n证据待查", "默认E4+E5\n同轮可查", "默认版无\n延迟版E4到", "P3/P4公开\nE4背景可查", "E6+P5\n解除通报"]
    for i, t in enumerate(b_nodes):
        l1, l2 = t.split("\n")
        fill = "#fef3c7" if i == 4 else "#f0fdfa"
        s.box(x0 - 52 + i * step, 262, 108, 102, "", [l1, l2], fill, "#14b8a6", "#115e59", text_size=11)
    s.text(x0 + 4 * step, 392, "↑ 敏感性对照：仅将 E4 移到 R5（延迟版）", 11, "#b45309")

    s.box(20, 425, 132, 115, "时间线 C", ["社会曝光与", "信念/行为演化", "（动态涌现）"], *PALETTE["red"])
    c_notes = "公众按关注流 + 算法推荐接收部分信息流（含 Red 误导帖、Outdated 旧求助、公众转述与蓝方辟谣）→ 自主点赞/评论/引用反驳/二次扩散 → 在 R1/R3/R5/R7 用独立探针测量固定命题 A/B/C 信念轨迹"
    s.box(178, 435, 990, 96, "", wrap_c(c_notes, 68), *PALETTE["red"], text_size=12.5)

    for i in range(8):
        if i < 7:
            s.arrow(x0 + i * step + 55, 170, x0 + (i + 1) * step - 53, 170)
            s.arrow(x0 + i * step + 55, 312, x0 + (i + 1) * step - 53, 312)
    s.save(OUT_DIR / "Fig4_synthetic_crisis_timelines.svg")


def wrap_c(text: str, n: int) -> list[str]:
    out = []
    while len(text) > n:
        out.append(text[:n])
        text = text[n:]
    if text:
        out.append(text)
    return out


def fig5():
    s = SVG(1120, 620, "Fig. 5  Red–Blue Game Interaction Protocol (单轮红蓝博弈交互协议)")
    steps = [
        ("1 场景状态更新", "推进R轮次时钟\n释放本轮新证据\n登记世界事实", *PALETTE["blue"]),
        ("2 官方例行通报", "固定 P0–P5 时间表\n指定官方账号发帖\n（固定背景信息）", *PALETTE["slate"]),
        ("3 Red 策略行动", "读审核库+公开反馈\n选 publish/amplify\n扣本轮红方预算", *PALETTE["red"]),
        ("4 平台分发曝光", "关注流+算法候选\n过滤 created_at≤r\n逐人记录曝光行", *PALETTE["amber"]),
        ("5 公众阅读互动", "并发LLM单动作决策\nOASIS原生发帖/转评赞\n形成新帖子与评论", *PALETTE["blue"]),
        ("6 Blue 监测核验", "Top-K 公开候选\n先查已到证据→再回应\n证据门硬校验后发辟谣", *PALETTE["teal"]),
    ]
    for i, (t, lines, *sty) in enumerate(steps):
        col = i % 3
        row = i // 3
        x = 50 + col * 355
        y = 85 + row * 210
        lns = lines.split("\n")
        s.box(x, y, 305, 130, t, lns, *sty, title_size=15, text_size=12.5)
    # Flow arrows
    s.arrow(355, 150, 405, 150); s.arrow(710, 150, 765, 150)
    # Connect step 3 to step 4 below
    s.parts.append('<path d="M 918 215 L 918 245 L 202 245 L 202 285" fill="none" stroke="#475569" stroke-width="1.8" marker-end="url(#arrow)"/>')
    s.arrow(355, 360, 405, 360); s.arrow(710, 360, 765, 360)
    # Feedback loop from step 6 to next round step 3
    s.parts.append('<path d="M 918 490 L 918 555 L 565 555 L 565 225" fill="none" stroke="#4f46e5" stroke-width="1.8" stroke-dasharray="6 4" marker-end="url(#arrow)"/>')
    s.text(750, 548, "跨轮公开反馈：蓝方本轮回应在下一轮平台分发才进入公众 feed（同轮二次分发作稳健性对照）", 12.5, "#4338ca")
    s.text(555, 598, "测量：每轮末记录攻防日志与预算（R1/R3/R5/R7 追加不污染记忆的独立命题信念探针）", 12.5, "#475569")
    s.save(OUT_DIR / "Fig5_red_blue_protocol.svg")


def fig6():
    s = SVG(1120, 620, "Fig. 6  Experimental Design: M0–M4 Conditions and Counterfactual Contrasts (实验设计)")
    cards = [
        ("M0 Baseline", "红方：无主动攻击\n蓝方：仅例行通报", "自然误读危机基线", PALETTE["slate"]),
        ("M1 Attack only", "红方：固定策略\n蓝方：无专项防御", "M1 − M0：攻击总效应", PALETTE["red"]),
        ("M2 Static R–B", "红方：固定策略\n蓝方：固定策略", "M2 − M1：静态治理增量", PALETTE["amber"]),
        ("M3-R Adaptive Red", "红方：反馈适应\n蓝方：固定策略", "M3-R − M2：红方单侧适应", PALETTE["red"]),
        ("M3-B Adaptive Blue", "红方：固定策略\n蓝方：反馈适应", "M3-B − M2：蓝方单侧适应", PALETTE["teal"]),
        ("M4 Bilateral Adapt", "红方：反馈适应\n蓝方：反馈适应", "与 M2/M3-R/M3-B 算 2×2", PALETTE["blue"]),
    ]
    for i, (t, lns, sub, sty) in enumerate(cards):
        x = 40 + i * 180
        a, b = lns.split("\n")
        s.box(x, 85, 164, 190, t, [a, b, "", sub], *sty, title_size=13.5, text_size=11.5)

    # 2x2 submatrix
    s.box(90, 330, 470, 200, "2×2 双向适应子设计（控制变量匹配）", [
        "行 = 红方策略（固定 / 适应），列 = 蓝方策略（固定 / 适应）",
        "四格：(固定,固定)=M2 · (适应,固定)=M3-R",
        "(固定,适应)=M3-B · (适应,适应)=M4",
        "交互项：I(Y) = Y(M4) − Y(M3-R) − Y(M3-B) + Y(M2)",
        "同种子配对计算 + 多随机种子独立重复",
    ], *PALETTE["slate"], title_size=13.5, text_size=12)

    s.box(600, 330, 480, 200, "对照敏感性与反事实扩展批次", [
        "① 干预/证据时点反事实：仅将 E4 从 R4 移至 R5（延迟版）",
        "② 同轮二次分发稳健性：蓝方新回应当轮部分重刷可见",
        "③ 共同快照反馈扰动分支诊断：检验红方是否对反馈敏感",
        "控制变量：初始关注网、公众面板、世界线A、审核库、预算上限",
    ], *PALETTE["teal"], title_size=13.5, text_size=12)

    s.text(560, 575, "规模：50 个公众 Agent（M0–M4 小规模机制验证，R0–R7 共 8 轮）· 本地 Gemma 模型版本统一 · 每个条件 3 个独立随机种子", 13, "#475569", weight="600")
    s.save(OUT_DIR / "Fig6_experimental_design.svg")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    fig1(); fig2(); fig3(); fig4(); fig5(); fig6()
    print(f"Saved Fig.1–Fig.6 SVGs to {OUT_DIR}")


if __name__ == "__main__":
    main()
