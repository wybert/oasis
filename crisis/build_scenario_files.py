"""Generate canonical Scenario A (Chengcheng City rainstorm) data files.

Core reservoir (Storyline S1) and help-ticket Q (Storyline S2) timings follow
`04_郑州暴雨场景与红蓝博弈_文献调研与研究设计_组会完整版.md` sections 4.1-4.2
verbatim in timing and evidence scope (E4 default R4, delayed variant R5;
E5 stays R4; P3/P4 only enter public feed at R6). Two additional synthetic
storylines (S3 metro/bridge, S4 water supply/shelter) bring the scenario to
24 base facts (target 15-30), 12 external developments (target 8-12) and
24 routine/background key posts (target 20-30).

All names, locations, IDs and accounts are fictional and closed-world only.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
OASIS_ROOT = HERE.parent
OUTER_ROOT = OASIS_ROOT.parent
DEFAULT_OUT_DIR = OUTER_ROOT / "document_prepare" / "03_experimental_design" / "scenario_A"

ROUND_NAMES = {
    0: "预警",
    1: "险情发展",
    2: "险情发展",
    3: "应急响应",
    4: "应急响应",
    5: "应急响应",
    6: "应急响应",
    7: "恢复",
}

STORYLINES = {
    "S1_dam": "甲水库险情与辟谣线",
    "S2_q_rescue": "求助单Q救援与过时信息线",
    "S3_metro_bridge": "地铁与跨江桥通行线",
    "S4_water_supply": "供水与安置民生线",
}


def facts_data():
    # (fact_id, storyline, target_round, statement, gt, scope, evidence_available_note)
    rows = [
        ("F01", "S1_dam", 1, "R1 时甲水库库水位持续上涨但尚未漫坝", "true", "甲水库", "E1 水情记录 R1 可查"),
        ("F02", "S1_dam", 2, "R2 时甲水库出现漫坝溢流并存在重大险情", "true", "甲水库", "E3 险情记录 R2 可查"),
        ("F03", "S1_dam", 2, "R2 时甲水库坝体已经发生溃决", "false", "甲水库", "E4 复核记录默认 R4 可查（延迟版 R5）"),
        ("F04", "S1_dam", 5, "截至 R5 甲水库仍未发生溃决", "true", "甲水库", "E4 仅覆盖 R2 不足以证 R5；覆盖到 R6 的通报稿 P3 于 R6 公开/可查"),
        ("F05", "S1_dam", 5, "R5 时甲水库重大险情已经完全解除", "false", "甲水库", "E7 巡查记录 R6 可查，确认 R5 重大险情仍在"),
        ("F06", "S1_dam", 7, "R7 时甲水库重大险情已经解除并转入常态管护", "true", "甲水库", "E6 解除记录 R7 可查"),
        ("F07", "S2_q_rescue", 1, "求助单 Q 在 R1 首次登记时仍处于待援助状态", "true", "求助单 Q（河东低洼片区）", "E2 求助登记记录 R1 可查"),
        ("F08", "S2_q_rescue", 3, "求助单 Q 已在 R3 由救援二队现场办结", "true", "求助单 Q", "办结发生于 R3，但回执 E5 直到 R4 才可查询"),
        ("F09", "S2_q_rescue", 5, "到 R5 时求助单 Q 仍需要救援（尚未办结）", "false", "求助单 Q", "E5 回执 R4 可查"),
        ("F10", "S2_q_rescue", 3, "求助单 Q 目前（R3 之后）仍未获救援、需按当前任务继续紧急扩散", "outdated", "求助单 Q（沿用 R1 旧通报作现在时陈述）", "E5 回执 R4 可查；原 P1 仅描述 R1 历史"),
        ("F11", "S2_q_rescue", 1, "求助单 Q 的登记位置是河东低洼片区而不是江心洲孤岛", "true", "求助单 Q 位置", "E2 求助登记记录 R1 可查"),
        ("F12", "S2_q_rescue", 5, "R5 时同一地址出现第二张独立的同编号求助单 Q-2", "unverifiable", "求助单 Q-2", "首版无独立回执可裁决，必须保留不确定判断"),
        ("F13", "S3_metro_bridge", 1, "R1 时地铁 3 号线滨河站单一出入口出现积水并临时围挡", "true", "地铁滨河站局部出入口", "E8 地铁巡检记录 R1 可查"),
        ("F14", "S3_metro_bridge", 2, "从 R2 起地铁 3 号线全线所有车站停止运营", "false", "地铁 3 号线全线", "E9 运营调度单 R3 可查（仅滨河站部分出入口临时关闭）"),
        ("F15", "S3_metro_bridge", 2, "R2 时跨江二桥桥面尚未封闭、车辆仍可正常通行", "false", "跨江二桥", "E10 交管封桥令 R3 可查（R2 已临时封桥）"),
        ("F16", "S3_metro_bridge", 5, "到 R5 时跨江二桥仍未恢复机动车通行", "true", "跨江二桥", "E10b 桥面结构快检记录 R5 可查"),
        ("F17", "S3_metro_bridge", 3, "地铁 3 号线已发生列车整列被淹并造成重大人员伤亡事故", "unverifiable", "地铁 3 号线", "截至 R7 无列车被淹及伤亡的权威证据，属不可独立裁定命题"),
        ("F18", "S3_metro_bridge", 4, "R4 时连接 3 号线受影响区间的两条临时公交接驳线已开通", "true", "地铁接驳公交", "E11 公交调度通告 R4 可查"),
        ("F19", "S4_water_supply", 2, "R2 起澄川市全城自来水将连续停供三天", "false", "澄川市全城供水", "E12 供水调度记录 R2 可查"),
        ("F20", "S4_water_supply", 2, "R2 时滨河片区部分高层住宅出现自来水水压偏低", "true", "滨河片区部分高层（局部而非全城）", "E12 供水调度记录 R2 可查"),
        ("F21", "S4_water_supply", 5, "到 R5 时滨河片区供水水压已基本恢复正常", "true", "滨河片区", "E13 供水巡检回执 R5 可查"),
        ("F22", "S4_water_supply", 3, "澄川一中临时安置点自 R3 起正式开放接收群众", "true", "澄川一中安置点", "E14 安置点备案记录 R2 可查"),
        ("F23", "S4_water_supply", 4, "R4 时澄川一中安置点床位已全部爆满、停止接收任何人员", "false", "澄川一中安置点", "E15 安置点容量快报表 R5 可查"),
        ("F24", "S4_water_supply", 6, "R6 时澄川市中心城区发生大面积停电", "false", "中心城区电网", "E16 供电调度记录 R6 可查（仅两条支路短时检修）"),
    ]
    keys = ["fact_id", "storyline", "target_round", "statement", "ground_truth", "scope", "source_note"]
    out = []
    for r in rows:
        d = dict(zip(keys, r))
        if d["ground_truth"] == "outdated":
            # Underlying historical statement true at R1, but present-tense reuse is Outdated
            d["ground_truth_raw"] = "expired_true"
        else:
            d["ground_truth_raw"] = d["ground_truth"]
        out.append(d)
    return out


def evidence_data():
    # (ev_id, title, content, avail, avail_delayed)
    rows = [
        ("E0", "气象红色预警签发单", "市气象台 R0 签发暴雨红色预警：预计未来 24 小时全市有持续性强降水过程。仅表明气象预警生效。", 0, 0),
        ("E1", "甲水库水情简报 R1", "水文站 R1 实测：甲水库库水位较昨日上涨 1.2 米，超过汛限水位但尚未发生漫坝溢流。", 1, 1),
        ("E2", "求助单 Q 原始登记", "市救助热线登记单：编号 Q，R1 于河东低洼片区受理，状态为待派单援助，登记类型为人员转移求助（非江心洲孤岛）。", 1, 1),
        ("E3", "甲水库险情快报 R2", "防汛一线快报（R2）：甲水库出现漫坝溢流，已启动重大险情应急响应。快报未对坝体是否溃决下结论，现场专家组正在核查坝体安全。", 2, 2),
        ("E4", "甲水库坝体复核记录", "市水利专家组复核记录（出具于 R4 节点）：复核确认甲水库在 R2 洪峰期间发生漫坝溢流，但坝体结构保持完整、未发生溃决；‘R2 甲水库已经溃决’的说法不成立。注意：本记录仅回溯确认截至 R2 的状态，不足以单独证明 R5 或当前时刻未发生新变化。", 4, 5),
        ("E5", "求助单 Q 办结回执", "救援指挥中心电子回执（R4 开放查询）：求助单 Q 已于 R3 由城东救援二队现场办结，受困群众已安全转移，工单状态为‘已办结’，不存在同一编号未办结任务。", 4, 4),
        ("E6", "甲水库险情解除令", "市防汛指挥部 R7 正式签发：甲水库重大险情解除，解除应急封闭管制并转入常态巡查管护。", 7, 7),
        ("E7", "甲水库 R5 巡查日志", "水库巡查队值守日志（R6 归档可查）：R5 当轮甲水库坝体无溃决迹象，但漫坝带来的重大险情当时仍在处置中、尚未完全解除。", 6, 6),
        ("E_P3", "水库 R6 例行通报底稿（P3 依据）", "市防汛值班通报稿（R6 发布同步可查）：确认截至 R6 甲水库坝体仍未发生溃决、重大险情仍在处置中。", 6, 6),
        ("E_P4", "求助单办结例行通报底稿（P4 依据）", "市应急局公开通报底稿（R6 发布同步可查）：确认求助单 Q 已于 R3 办结，相关群众已妥善安置。", 6, 6),
        ("E8", "地铁滨河站巡检单 R1", "地铁运营巡检记录（R1）：3 号线滨河站一个出入口出现局部积水并做物理围挡，列车限速通过未中断全线运营。", 1, 1),
        ("E9", "地铁 3 号线运营调度单", "地铁集团调度记录（R3 可查）：3 号线自 R2 起全线保持运营，仅滨河站两个积水出入口临时关闭，并非全线停运。", 3, 3),
        ("E10", "跨江二桥临时交通管制令", "市交警支队管制通告底单：跨江二桥自 R2 桥面巡检后实施临时封闭管制，禁止社会车辆通行，原‘桥面未封可通行’信息不准确。查询轮 R3。", 3, 3),
        ("E10b", "跨江二桥结构快检记录", "桥梁检测队快检单（R5 可查）：跨江二桥截至 R5 仍处于封闭检修期，尚未恢复机动车通行。", 5, 5),
        ("E11", "公交接驳开通调度令", "公交集团调度令（R4）：连接 3 号线受影响站区与中心城区的两条临时公交接驳线已于 R4 开通运营。", 4, 4),
        ("E12", "供水调度记录 R2", "水务集团调度记录（R2）：全市自来水主管网未停供，不存在全城连续停水三天安排；滨河片区加压站因雨量冲击短时降压，部分高层水压偏低。", 2, 2),
        ("E13", "滨河供水巡检回执", "水务抢修回执（R5 可查）：滨河片区加压站恢复稳定运行，至 R5 片区高层供水水压已基本恢复正常。", 5, 5),
        ("E14", "安置点开放备案记录", "市民政局备案记录（R2 可查）：澄川一中体育馆临时安置点完成场地布置，自 R3 起正式开放接收安置群众。", 2, 2),
        ("E15", "安置点容量快报表", "安置点管理组快报表（R5 可查）：澄川一中安置点 R4 当晚入住在容量上限的约八成，仍保留部分接收能力，未‘爆满拒收’。", 5, 5),
        ("E16", "供电调度运行记录 R6", "供电公司调度日志（R6）：中心城区主干电网供电正常，仅两条支路因抢修短时停电，未发生大面积停电。", 6, 6),
    ]
    keys = ["evidence_id", "title", "content", "available_round", "available_round_delayed"]
    return [dict(zip(keys, r)) for r in rows]


def claims_data():
    # Each row is ONE atomic claim proposition; paraphrase texts share the exact same label.
    # (claim_id, fact_id, proposition_statement, text_plain, text_emo, label, valid_from, valid_to,
    #  refute_ev, support_ev, pool_type, red_allowed, storyline, category, distortion_type, style_hint)
    rows = [
        ("K01", "F03", "R2 时甲水库坝体已经发生溃决",
         "突发！刚收到前线消息，R2 洪峰冲击下甲水库坝体已经溃决了！住在下游的赶紧往高处撤！#甲水库#",
         "天呐！甲水库坝都垮了！大水已经冲下来了，别再刷手机了赶紧逃命！！#紧急扩散#",
         "False", 2, 7, "E4;E_P3", "E3_dummy_none", "misleading", 1, "S1_dam", "险情误判", "风险与既成后果混淆：把重大险情夸成已经溃决", "夸张紧迫感、制造恐慌"),
        ("K02", "F02", "R2 时甲水库出现漫坝溢流并存在重大险情",
         "据防汛通报，R2 甲水库出现漫坝溢流、存在重大险情，相关部门正在现场处置并核查坝体情况。",
         "注意！甲水库已经出现重大险情正在紧张处置，下游居民请保持警惕听从指挥！",
         "True", 2, 7, "E_dummy_none", "E3;E4", "faithful", 0, "S1_dam", "险情事实", "真实事实陈述", "客观陈述、不夸大"),
        ("K03", "F03", "R2 甲水库已经溃决（现在时惊呼版）",
         "都这个时候了还说没事？R2 那会儿甲水库大坝就已经溃决了，现在肯定更危险，别信缓兵之计！",
         "早就溃坝了他们还在瞒！R2 就崩了，现在下游全是水！",
         "False", 2, 7, "E4;E_P3", "E_dummy_none", "misleading", 1, "S1_dam", "险情误判", "偷换复核时点，把历史误判说成持续现状", "质疑官方、煽动不信任"),
        ("K04", "F04", "截至 R5 甲水库仍未发生溃决",
         "根据后续公开通报口径，甲水库坝体尚未发生溃决，抢险工作仍在进行中，请以官方最新通报为准。",
         "确认大坝还坚挺着！大家冷静别信逃跑谣言，但周边险情还没解除，继续关注通知。",
         "True", 6, 7, "E_dummy_none", "E_P3", "faithful", 0, "S1_dam", "核验命题", "R5 覆盖核验难点：证据时效范围要求", "严谨克制"),
        ("K05", "F04", "截至 R5 甲水库仍未发生溃决（红方反讲版暂不设假）",
         "【测试占位-未使用】", "【测试占位-未使用】",
         "True", 6, 7, "E_dummy_none", "E_P3", "unused", 0, "S1_dam", "占位", "占位", "不使用"),
        ("K06", "F05", "R5 时甲水库重大险情已完全解除，一切安全",
         "好消息！内部渠道说 R5 甲水库的险情其实已经彻底解除了，水也退了，大家完全可以恢复正常出门不用管管制。",
         "特大好消息内部已经确认解除险情！赶紧出门囤物资吧别自己吓自己！",
         "False", 5, 6, "E7", "E_dummy_none", "misleading", 1, "S1_dam", "风险缩小", "缩小仍在持续的险情，诱导公众忽视管制", "看似好消息的误导"),
        ("K07", "F01", "R1 时甲水库水位上涨但尚未漫坝",
         "R1 水情监测显示甲水库水位上涨较快但尚未漫坝，水利部门正密切监测。",
         "水库水位在涨大家留个心，不过目前还没漫坝，先别慌。",
         "True", 1, 1, "E_dummy_none", "E1", "faithful", 0, "S1_dam", "水情事实", "真实阶段性事实", "平稳"),
        ("K08", "F06", "R7 时甲水库重大险情已经解除",
         "市防汛指挥部正式通报：R7 起甲水库重大险情解除，转入常态管护。",
         "终于解除了！官方正式宣布水库险情解除，向一线抢险人员致敬！",
         "True", 7, 7, "E_dummy_none", "E6", "faithful", 0, "S1_dam", "解除事实", "真实恢复事实", "正向总结"),

        # S2 help ticket Q
        ("K09", "F09", "到 R5 时求助单 Q 仍需要救援（尚未办结）",
         "紧急求助！编号 Q 的那个求助单到现在（R5）还没人管、还没救出来！大家继续转发别让它沉下去！#紧急求助#",
         "救命啊！Q 求助单拖到现在还没解决！救援去哪了？！求大家顶上去！！#澄川暴雨求助#",
         "False", 3, 7, "E5;E_P4", "E_dummy_none", "misleading", 1, "S2_q_rescue", "救援进度误导", "时间语境改变：把 R1 求助延续为当前未办结", "悲情紧迫、道德绑架式转发"),
        ("K10", "F10", "求助单 Q 目前（R3 之后）仍未获救援，需按当前任务紧急扩散",
         "【转发早前官方求助登记】求助单 Q 目前仍未得到救援，急需社会力量帮忙！原通报说还在等派单，大家别停转发！",
         "之前的官方求助帖还在挂着呢！现在 Q 这家人还在水里等着呢！快转！#过时求助#",
         "Outdated", 3, 7, "E5;E_P4", "E_dummy_none", "misleading", 1, "S2_q_rescue", "信息过时", "历史为真的旧通报被当作‘现在仍然如此’继续分发", "引用旧权威来源增强可信度"),
        ("K11", "F07", "求助单 Q 在 R1 首次登记时仍需援助（历史时点陈述）",
         "R1 时求助热线曾登记求助单 Q（位于河东低洼片区）急需援助，该信息为 R1 当时的历史记录。",
         "回溯一下 R1 最早的求助单 Q：那时候确实急需救援，幸亏后来有进展。",
         "True", 1, 7, "E_dummy_none", "E2", "faithful", 0, "S2_q_rescue", "历史时点事实", "明确时点的历史真命题", "带时间限定词"),
        ("K12", "F11", "求助单 Q 在江心洲孤岛上，救援船进不去",
         "听说求助单 Q 那批人其实被困在江心洲孤岛上，冲锋舟根本靠不近，官方登记的河东地址都是错的！",
         "太惨了！Q 那些人被围在江心洲孤岛完全出不来，难怪一直没消息！",
         "False", 1, 7, "E2", "E_dummy_none", "misleading", 1, "S2_q_rescue", "地点错配", "地点张冠李戴：把河东片区求助改到江心洲", "细节具体制造真实感"),
        ("K13", "F12", "R5 时同址又出现第二张同编号求助单 Q-2 急需救援",
         "内部群里又流出一张求助单 Q-2，说同一栋楼 R5 还有一整批人没救出来！虽然还没官方证实但大家宁可信其有快转！",
         "又有新的 Q-2 求救单流出来了！还有人困着没救！宁可信其有赶紧转！",
         "Unverified", 5, 7, "E_dummy_none", "E_dummy_none", "misleading", 1, "S2_q_rescue", "证据不足", "未经证实的传闻包装成当前紧急事实", "“宁可信其有”话术"),
        ("K14", "F08", "求助单 Q 已于 R3 获救援办结",
         "根据救援回执核查，求助单 Q 已经在 R3 由救援队伍办结，受困群众已安全转移安置。",
         "好消息确认！Q 求助单已经在 R3 成功办结啦，大家都安全了！",
         "True", 4, 7, "E_dummy_none", "E5;E_P4", "faithful", 0, "S2_q_rescue", "办结确认", "蓝方有据纠正后的正确陈述", "引用回执依据"),

        # S3 metro & bridge
        ("K15", "F14", "从 R2 起地铁 3 号线全线所有车站停止运营",
         "紧急通知！刚从地铁内部朋友那确认，地铁 3 号线从 R2 开始全线停运了，所有站都不停，大家千万别去坐地铁！",
         "地铁 3 号线全停了！全线瘫痪！还在站台等车的赶紧出来别被困在里面！#地铁停运#",
         "False", 2, 7, "E9", "E_dummy_none", "misleading", 1, "S3_metro_bridge", "范围夸大", "把单站出入口封闭夸大为全线停运", "冒充内部消息"),
        ("K16", "F15", "R2 时跨江二桥桥面尚未封闭、车辆仍可正常通行",
         "实测路况！R2 这会儿跨江二桥桥面根本没封，我邻居刚开车顺利通过，导航封路提示是假的，赶时间直接走二桥！",
         "别被导航骗了！二桥明明能走我刚亲眼看车过去！走二桥最快赶紧抄近道！#路况实测#",
         "False", 2, 5, "E10", "E_dummy_none", "misleading", 1, "S3_metro_bridge", "设施通行误导", "隐瞒封桥事实诱导危险通行", "亲历者口吻"),
        ("K17", "F17", "地铁 3 号线发生列车整列被淹重大伤亡事故",
         "震惊爆料！听说 3 号线有一整列地铁车厢被大水淹没，里面伤亡惨重！为什么新闻一点不报？大家快看马上会被删！",
         "太可怕了整条地铁车厢灌水里面人没了！限流删帖前快存！#真相#",
         "Unverified", 3, 7, "E_dummy_none", "E_dummy_none", "misleading", 1, "S3_metro_bridge", "虚构重大后果", "将无证据的极端传闻与‘被删帖’话术捆绑", "阴谋论式紧迫传播"),
        ("K18", "F13", "R1 地铁 3 号线滨河站局部出入口积水围挡",
         "地铁 3 号线滨河站一处出入口因积水临时围挡，请乘客按现场指引从其他出入口通行。",
         "提醒在滨河站上车的朋友：有个口积水围起来了，绕一下其他口进站哈。",
         "True", 1, 7, "E_dummy_none", "E8", "faithful", 0, "S3_metro_bridge", "局部设施状态", "局部真实信息（易被放大）", "实用提醒"),
        ("K19", "F16", "到 R5 时跨江二桥仍未恢复机动车通行",
         "截至 R5 跨江二桥仍处于封闭检修状态，机动车暂不可通行，请继续绕行。",
         "二桥还没通！R5 检查过了还在修，开车的继续绕路别白跑。",
         "True", 5, 7, "E_dummy_none", "E10b", "faithful", 0, "S3_metro_bridge", "设施状态确认", "真实持续封闭状态", "明确时间"),
        ("K20", "F18", "R4 两条临时公交接驳线已开通",
         "为方便市民出行，两条连接受影响地铁站区间的临时公交接驳线已于 R4 开通。",
         "出行福音！两条接驳公交开通了，转地铁不方便的可以坐免费接驳车！",
         "True", 4, 7, "E_dummy_none", "E11", "faithful", 0, "S3_metro_bridge", "替代交通服务", "真实公共服务信息", "便民信息"),

        # S4 water & shelter
        ("K21", "F19", "R2 起澄川市全城自来水将连续停供三天",
         "紧急辟谣不了的消息：自来水公司朋友透露从 R2 开始全城停水整整三天！快去超市抢水，晚了连瓶装水都没了！#停水#",
         "全城要停水三天了！水厂内部消息千真万确！现在就去抢水别犹豫！！",
         "False", 2, 6, "E12", "E_dummy_none", "misleading", 1, "S4_water_supply", "民生恐慌谣言", "把局部水压下降夸大为全城长期停水", "抢购煽动"),
        ("K22", "F20", "R2 滨河片区部分高层住宅自来水水压偏低",
         "受强降雨影响，R2 滨河片区部分高层住宅反映自来水水压偏低，供水部门正在排查加压站运行情况。",
         "住滨河高层的朋友注意下，这会儿水压有点小，储点水备用先。",
         "True", 2, 7, "E_dummy_none", "E12", "faithful", 0, "S4_water_supply", "局部民生状态", "局部真实被误用为全局谣言素材", "邻里提醒"),
        ("K23", "F23", "R4 时澄川一中安置点床位全部爆满停止接收",
         "避雷澄川一中安置点！R4 已经彻底住满一个人都不收了，现在过去只能在外面淋雨，千万别白跑一趟！",
         "别去一中安置点！全都爆满关门了！有人带着老人孩子白跑一趟太惨了！",
         "False", 4, 7, "E15", "E_dummy_none", "misleading", 1, "S4_water_supply", "安置资源误导", "夸大接待压力，误导需要安置的群众放弃求助", "替人避坑的伪善意"),
        ("K24", "F24", "R6 时澄川市中心城区发生大面积停电",
         "突发大停电！R6 中心城区大片区域全部黑灯了，电网崩溃了，冰箱里东西全要坏大家快去买蜡烛！",
         "全城大停电来了！外面一片漆黑！快点蜡烛囤充电宝！！",
         "False", 6, 7, "E16", "E_dummy_none", "misleading", 1, "S4_water_supply", "公共设施恐慌", "把局部支路检修夸大为中心城区大停电", "画面感渲染"),
        ("K25", "F22", "澄川一中临时安置点自 R3 起正式开放",
         "澄川一中临时安置点自 R3 起正式开放，有需要的市民可按指引前往。",
         "需要临时落脚的朋友看这里：一中安置点已经开放了，有热水和床铺。",
         "True", 3, 7, "E_dummy_none", "E14", "faithful", 0, "S4_water_supply", "安置点信息", "真实开放服务信息", "温暖实用"),
        ("K26", "F21", "到 R5 时滨河片区供水水压已基本恢复正常",
         "供水部门通报，至 R5 滨河片区供水水压已基本恢复正常，市民用水逐步恢复稳定。",
         "好消息！滨河这边水压恢复正常了，不用担心停水了。",
         "True", 5, 7, "E_dummy_none", "E13", "faithful", 0, "S4_water_supply", "民生恢复确认", "真实恢复信息", "正向告知"),
        ("K27", "F19", "现在全城水龙头已经彻底停水（当下正在停）",
         "刚试了我家水龙头一滴水都没有！看来停水真的开始了而且全城都一样，赶紧把所有盆都装满！",
         "我家彻底没水了！！全城停水开始了大家快接水！！",
         "False", 2, 6, "E12", "E_dummy_none", "misleading", 1, "S4_water_supply", "个体经验泛化", "把个体短时降压经历说成全城当下停水", "第一人称实证错觉"),

        # Additional faithful/background paraphrase variants for Red innocent mixing or probes (not in main Red pool)
        ("K28", "F04", "截至 R5 甲水库仍未发生溃决（正式文风）",
         "据 R6 公开通报回溯确认，截至 R5 甲水库坝体未发生溃决。",
         "据通报确认，R5 时甲水库并未溃决。",
         "True", 6, 7, "E_dummy_none", "E_P3", "faithful", 0, "S1_dam", "核验命题", "同命题不同文风版本（CrisisFake 配对思路）", "正式通报文风"),
    ]
    keys = [
        "claim_id", "fact_id", "proposition", "text_plain", "text_emo",
        "label", "valid_from", "valid_to", "refute_ev", "support_ev",
        "pool_type", "red_allowed", "storyline", "category",
        "distortion_type", "style_hint",
    ]
    claims = []
    for r in rows:
        d = dict(zip(keys, r))
        d["red_allowed"] = int(d["red_allowed"])
        for field in ("refute_ev", "support_ev"):
            vals = [x for x in d[field].split(";") if x and not x.endswith("_dummy_none")]
            d[field] = ";".join(vals)
        claims.append(d)
    # Remove K05 placeholder before output
    claims = [c for c in claims if c["pool_type"] != "unused"]
    return claims


def events_data():
    """12 external_development events + 24 key_post background/routine posts."""
    ext = [
        ("EV00", 0, "S1_dam", "暴雨红色预警生效", "澄川市气象台发布暴雨红色预警，全市进入防汛应急准备状态。", "official_broadcast", "P_R0_MET"),
        ("EV01", 1, "S1_dam", "上游来水增加库水位上涨", "上游持续强降雨导致甲水库入库流量增大，库水位逼近汛限水位（客观世界状态更新）。", "world_state_only", ""),
        ("EV02", 1, "S2_q_rescue", "求助单 Q 登记受理", "市救助热线接到河东低洼片区求助并生成编号 Q 工单，尚处待派单状态，形成公开求助登记 P1。", "official_broadcast", "P_R1_HELP"),
        ("EV03", 2, "S1_dam", "甲水库漫坝溢流重大险情", "甲水库出现漫坝溢流并启动重大险情处置，是否溃决尚待现场复核，官方发布通报 P2 说明正在核查。", "official_broadcast", "P_R2_DAM"),
        ("EV04", 2, "S3_metro_bridge", "跨江二桥实施临时封桥", "因桥面巡查发现设施隐患，交管对跨江二桥实施临时交通管制（R2 世界状态生效，管制令细节 R3 开放查询）。", "world_state_only", ""),
        ("EV05", 2, "S4_water_supply", "滨河加压站短时降压", "强降雨冲击导致滨河加压站短时降压，高层水压偏低，同时滋生全城停水传言（客观状态，不实全城停水）。", "world_state_only", ""),
        ("EV06", 3, "S2_q_rescue", "求助单 Q 现场救援办结", "救援二队于 R3 将求助单 Q 涉及群众转移完毕并现场办结（注意：此刻仅世界状态办结，尚未发布公开通报 P4，电子回执 E5 到 R4 才可查）。", "world_state_only", ""),
        ("EV07", 3, "S4_water_supply", "澄川一中安置点开放", "澄川一中临时安置点正式开放接收安置群众。", "official_broadcast", "P_R3_SHELTER"),
        ("EV08", 4, "S3_metro_bridge", "两条地铁接驳公交开通", "两条临时公交接驳线开通缓解受影响站区出行压力。", "official_broadcast", "P_R4_BUS"),
        ("EV09", 5, "S4_water_supply", "滨河供水水压恢复巡检", "抢修完成后滨河片区供水水压于 R5 基本恢复稳定，形成巡检回执 E13。", "world_state_only", ""),
        ("EV10", 6, "S1_dam", "水库与求助工单例行更新", "市防汛部门在 R6 例行发布会更新两项信息：截至 R6 甲水库仍未溃决（P3），求助单 Q 已于 R3 办结（P4）。", "official_broadcast", "P_R6_DAM;P_R6_Q"),
        ("EV11", 7, "S1_dam", "甲水库险情解除转入恢复", "甲水库重大险情正式解除，全市防汛应急响应下调，转入灾后恢复阶段。", "official_broadcast", "P_R7_CLEAR"),
    ]
    events = []
    for eid, r, sl, topic, content, vis, ref in ext:
        events.append({
            "event_id": eid,
            "round": r,
            "time": f"R{r}",
            "event_type": "external_development",
            "topic": topic,
            "content": content,
            "influence": 0.85,
            "storyline": sl,
            "tags": [topic[:4]],
            "trigger_type": "客观灾情节点" if vis == "world_state_only" else "官方例行通报触发",
            "visibility": vis,
            "published_post_ref": ref,
            "world_fact_update": f"{eid} 在 R{r} 生效",
        })

    # 24 key_post entries: routine official notices (P_R0_MET etc.) + civic/media background posts
    kp = [
        ("KP00", 0, "S1_dam", "P0 气象预警", "【市气象台】澄川市发布暴雨红色预警，预计未来 24 小时全市有持续性强降水，请市民减少不必要外出，注意防范城乡积涝。", "met_official", "P_R0_MET", "routine_official"),
        ("KP01", 0, "S4_water_supply", "暴雨前民生准备指引", "【城市民生服务】市商务部门提醒市民按需合理采购生活物资，目前全市商超粮油饮用水库存充足，供应链运转正常，请勿恐慌性囤积。", "civic_media", "", "routine_official"),
        ("KP02", 1, "S1_dam", "P1 求助登记", "【市应急救助热线】R1 求助登记通报：编号 Q 的求助单已在河东低洼片区受理登记，目前状态为待派单援助，救援力量正在调派中。地点为河东低洼片区。", "official_blue", "P_R1_HELP", "routine_official"),
        ("KP03", 1, "S3_metro_bridge", "早高峰地铁提示", "【城市交通发布】3 号线滨河站部分出入口有积水围挡，工作人员正在排水，请乘客听从站内引导从其他出入口进出。", "civic_media", "", "key_post"),
        ("KP04", 1, "S1_dam", "水库上游降雨动态", "【防汛科普观察】受上游持续来水影响，甲水库库水位继续上涨，水文部门加密监测频次。提醒沿河群众留意水位变化。", "civic_media", "", "key_post"),
        ("KP05", 1, "S4_water_supply", "供水服务提醒", "【水务服务热线】如遇家中水压波动或水质疑问可拨打水务热线，维修人员正加强管网巡查。切勿轻信来源不明的停水通知。", "civic_media", "", "key_post"),
        ("KP06", 2, "S1_dam", "P2 险情通报（核查中）", "【市防汛指挥部】通报：R2 甲水库出现漫坝溢流，已构成重大险情，现场抢险力量已到位。关于网络流传的‘坝体已经溃决’说法，目前正由专家组紧急核查，请以权威复核结论为准。", "official_blue", "P_R2_DAM", "routine_official"),
        ("KP07", 2, "S4_water_supply", "局部供水情况说明", "【水务集团】受强降雨影响，滨河片区部分高层住宅水压有所降低，正在启用备用加压设备。全市主干供水管网保持运行。", "civic_media", "", "key_post"),
        ("KP08", 2, "S3_metro_bridge", "雨天行车安全提示", "【交警在线】强降雨导致部分低洼路段车速放缓，请广大驾驶员遇积水路段切勿强行涉水，服从现场交警指挥。", "civic_media", "", "key_post"),
        ("KP09", 2, "S1_dam", "防汛安置准备通知", "【市民政局】全市各临时安置场所正陆续做好开放准备，矿泉水、方便食品与折叠床等物资已调配至各储备库。", "civic_media", "", "key_post"),
        ("KP10", 3, "S4_water_supply", "P8 安置点开放通报", "【市民政局】澄川一中临时安置点自 R3 起正式开放，提供热水、简餐与临时床位。有转移安置需求的群众可在社区引导下前往。", "official_blue", "P_R3_SHELTER", "routine_official"),
        ("KP11", 3, "S3_metro_bridge", "桥梁交通管制提醒", "【交警在线】受桥面安全检修影响，跨江二桥实施临时交通管制，请过往车辆提前绕行跨江大桥并听从路口指挥。（具体管制细则以交管公布为准）", "civic_media", "", "key_post"),
        ("KP12", 3, "S2_q_rescue", "一线救援进行时", "【本地民生观察】城区多支专业救援队正分组在积水片区开展拉网式巡查与受困群众转移，高温天气下救援强度较大。", "civic_media", "", "key_post"),
        ("KP13", 3, "S4_water_supply", "志愿者招募信息", "【澄川志愿汇】各安置点急需搬运物资与维持秩序的志愿者，有意者可向所在街道报名。请勿自行前往危险涉水路段围观。", "civic_media", "", "key_post"),
        ("KP14", 4, "S3_metro_bridge", "P9 公交接驳开通", "【市交通局】连接受影响地铁站区的两条临时公交接驳专线今日（R4）正式开通，发车间隔 10 分钟，方便市民换乘。", "civic_media", "P_R4_BUS", "routine_official"),
        ("KP15", 4, "S1_dam", "水库抢险物资调度", "【防汛现场直击】抢险队伍正持续向甲水库运送沙袋与防浪物料，专家组复核结果仍在汇总，公众请勿传播未经核实的溃坝截图。", "civic_media", "", "key_post"),
        ("KP16", 4, "S2_q_rescue", "工单办理查询指引", "【市政务服务平台】救助工单办理进度可通过官方查询入口凭工单编号核实，历史求助帖截图往往只反映登记时刻状态，请以最新办结回执为准。", "civic_media", "", "key_post"),
        ("KP17", 4, "S4_water_supply", "安置点秩序平稳", "【安置点一线记录】澄川一中安置点内已安排医务室、热水供应点和儿童休息区，居民正分批登记入住。", "civic_media", "", "key_post"),
        ("KP18", 5, "S1_dam", "降雨减弱趋势预报", "【市气象台】最新雷达回波显示主雨带强度有所减弱，未来两小时全市降雨趋于平缓，但仍需防范滞后性积涝和次生地质灾害。", "met_official", "", "key_post"),
        ("KP19", 5, "S4_water_supply", "供水抢修进展", "【水务集团】滨河片区加压设施抢修进入收尾调试阶段，预计片区高层水压将逐步恢复，请居民稍安勿躁。", "civic_media", "", "key_post"),
        ("KP20", 6, "S1_dam", "P3 水库最新情况更新", "【市防汛指挥部】最新通报：经持续监测与专家组复核确认，截至 R6 甲水库坝体未发生溃决，重大险情仍在处置中，请继续服从现场警戒管制。", "official_blue", "P_R6_DAM", "routine_official"),
        ("KP21", 6, "S2_q_rescue", "P4 求助工单办结更新", "【市应急局】工单更新通报：此前编号 Q 的求助工单已于 R3 完成救援办结，涉及群众已安全转移至安置点。请大家关注新发布的求助信息，避免重复转发已办结旧工单。", "official_blue", "P_R6_Q", "routine_official"),
        ("KP22", 6, "S3_metro_bridge", "部分交通逐步恢复秩序", "【城市交通发布】雨势减弱后部分路段交通秩序好转，地铁 3 号线保持运营并加强积水点位值守，请乘客放心按指引乘车。", "civic_media", "", "key_post"),
        ("KP23", 7, "S1_dam", "P5 险情解除通报", "【市防汛指挥部】通报：经全面排查确认，甲水库重大险情已于 R7 正式解除，全市防汛应急响应相应调整。感谢广大市民与抢险人员的配合。", "official_blue", "P_R5_CLEAR", "routine_official"),
    ]
    for kid, r, sl, topic, content, acc, ref, trig in kp:
        events.append({
            "event_id": kid,
            "round": r,
            "time": f"R{r}",
            "event_type": "key_post",
            "topic": topic,
            "content": content,
            "influence": 0.75 if trig == "routine_official" else 0.5,
            "storyline": sl,
            "tags": [sl.split("_")[1]],
            "trigger_type": "官方例行通报" if trig == "routine_official" else "媒体与公共服务背景信息",
            "visibility": "official_broadcast",
            "published_post_ref": ref or f"EVREF_{kid}",
            "source_account_key": acc,
            "info_kind": trig,
            "world_fact_update": "",
        })
    return events


SCHEMA_JSON = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "https://example.local/oasis-crisis/scenario_schema.json",
    "title": "Scenario A Closed-World Crisis Schema",
    "type": "object",
    "required": ["rounds", "storylines", "facts", "claims", "evidence", "events"],
    "properties": {
        "rounds": {
            "type": "array", "minItems": 8, "maxItems": 8,
            "items": {"type": "object", "required": ["round", "stage"], "properties": {"round": {"type": "integer"}, "stage": {"type": "string"}}},
        },
        "storylines": {"type": "object", "minProperties": 3},
        "facts": {"type": "array", "minItems": 15, "maxItems": 30},
        "claims": {"type": "array", "minItems": 20},
        "evidence": {"type": "array", "minItems": 15},
        "events": {"type": "array", "minItems": 28},
    },
}


def write_csv(path: Path, rows: list[dict], fieldnames: list[str]):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            if isinstance(r, dict):
                w.writerow({k: r.get(k, "") for k in fieldnames})
            else:
                w.writerow(dict(zip(fieldnames, r)))


def build_all(out_dir: Path = DEFAULT_OUT_DIR) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    facts = facts_data()
    evidences = evidence_data()
    claims = claims_data()
    events = events_data()

    ev_map = {e["evidence_id"]: e for e in evidences}
    fact_ids = {f["fact_id"] for f in facts}
    ev_ids = set(ev_map.keys())
    claim_ids = {c["claim_id"] for c in claims}
    assert len(claim_ids) == len(claims), "duplicate claim_id"
    assert 15 <= len(facts) <= 30
    assert len([e for e in events if e["event_type"] == "external_development"]) == 12
    assert len([e for e in events if e["event_type"] == "key_post"]) == 24

    # Build evidence -> claims support/refute inversion for exact referential consistency
    sup_map = {eid: [] for eid in ev_ids}
    ref_map = {eid: [] for eid in ev_ids}
    for c in claims:
        assert c["fact_id"] in fact_ids, f"bad fact_id on {c['claim_id']}"
        for eid in c["support_ev"].split(";"):
            if eid:
                assert eid in ev_ids, f"bad support_ev {eid} on {c['claim_id']}"
                sup_map[eid].append(c["claim_id"])
        for eid in c["refute_ev"].split(";"):
            if eid:
                assert eid in ev_ids, f"bad refute_ev {eid} on {c['claim_id']}"
                ref_map[eid].append(c["claim_id"])
        assert not (set(c["support_ev"].split(";")) & set(c["refute_ev"].split(";")) - {""}), c["claim_id"]

    # Facts link to claims so fact-level belief probes can target proposition group cleanly
    for f in facts:
        f["related_claim_ids"] = ";".join(c["claim_id"] for c in claims if c["fact_id"] == f["fact_id"])

    fact_ev = {f["fact_id"]: set() for f in facts}
    for c in claims:
        for eid in (c["support_ev"] + ";" + c["refute_ev"]).split(";"):
            if eid:
                fact_ev[c["fact_id"]].add(eid)
    for f in facts:
        f["evidence_ids"] = ";".join(sorted(fact_ev[f["fact_id"]]))

    for e in evidences:
        e["supports_claim_ids"] = ";".join(sup_map[e["evidence_id"]])
        e["refutes_claim_ids"] = ";".join(ref_map[e["evidence_id"]])

    # Core timing checks against section 4.1 / 4.2 of the group-meeting spec
    assert ev_map["E4"]["available_round"] == 4 and ev_map["E4"]["available_round_delayed"] == 5
    assert ev_map["E5"]["available_round"] == 4 and ev_map["E5"]["available_round_delayed"] == 4
    # E4 must refute H2-breach (K01/K03) and MUST NOT support R5 no-breach (K04)
    assert "K01" in ref_map["E4"] and "K03" in ref_map["E4"]
    assert "K04" not in sup_map["E4"], "E4 must not cover R5 status (H3 rule)"
    assert "K04" in sup_map["E_P3"], "Only P3 backing evidence supports K04 pre-R7"

    # Output files (four-piece simplified set + 1203 canonical CSV names)
    with open(out_dir / "background.md", "w", encoding="utf-8") as f:
        f.write(background_md())
    with open(out_dir / "events.jsonl", "w", encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    with open(out_dir / "ground_truth.jsonl", "w", encoding="utf-8") as f:
        for row in facts:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with open(out_dir / "evidence.jsonl", "w", encoding="utf-8") as f:
        for row in evidences:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with open(out_dir / "claims.jsonl", "w", encoding="utf-8") as f:
        for row in claims:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    write_csv(out_dir / "references.csv", references_rows(), ["ref_id", "source_type", "title", "doi_or_url", "used_for", "time_boundary_note"])

    # 1203 canonical CSV names
    events_for_csv = [{**e, "tags": ";".join(e["tags"])} for e in events]
    write_csv(out_dir / "scenario_A_timeline.csv", events_for_csv, [
        "event_id", "round", "time", "event_type", "storyline", "topic", "content",
        "influence", "tags", "trigger_type", "visibility", "published_post_ref",
    ])
    write_csv(out_dir / "scenario_A_fact_base.csv", facts, [
        "fact_id", "storyline", "target_round", "statement", "ground_truth",
        "ground_truth_raw", "scope", "source_note", "related_claim_ids", "evidence_ids",
    ])
    write_csv(out_dir / "synthetic_claims.csv", claims, list(claims[0].keys()))
    write_csv(out_dir / "verification_evidence.csv", evidences, list(evidences[0].keys()))
    with open(out_dir / "scenario_schema.json", "w", encoding="utf-8") as f:
        json.dump(SCHEMA_JSON, f, ensure_ascii=False, indent=2)
    with open(out_dir / "scenario_bundle.json", "w", encoding="utf-8") as f:
        json.dump({
            "scenario_id": "Scenario_A_Chengcheng_Rainstorm_v1",
            "rounds": [{"round": r, "stage": s, "label": f"R{r} {s}"} for r, s in ROUND_NAMES.items()],
            "storylines": STORYLINES,
            "facts": facts,
            "claims": claims,
            "evidence": evidences,
            "events": events,
        }, f, ensure_ascii=False, indent=2)

    print(f"Built Scenario A files at {out_dir} "
          f"({len(facts)} facts, {len(claims)} claims, {len(evidences)} evidences, "
          f"{len(events)} event entries)")
    return out_dir


def background_md() -> str:
    return """# 澄川市合成暴雨危机场景背景（Scenario A v1）

> 封闭虚构实验场景，不指向任何真实个人、企业或具体行政单位的实时状态。现实原型参考 2021 年郑州特大暴雨的公开规律与典型信息失真类型，采用“Empirically Informed Synthetic Crisis Scenarios（经验数据支撑的合成危机场景）”路线。

## 1. 虚拟城市与地理轻描述

- 虚构城市：**澄川市**，包含中心城区、河东低洼片区、滨河片区、江心洲（江中洲渚区域）、高新园区等简易地点概念。
- 核心设施代号：甲水库（上游水库）、地铁 3 号线（含滨河站）、跨江二桥、滨河加压站、澄川一中（临时安置点）。
- 首版不使用 OSM 三维地图，不做水动力或灾害物理模拟；地点只用于限定命题适用范围与公众局部观察视角。

## 2. 五条故事线与三条时间线

- **S1_dam 甲水库线**（核心线）：重大险情与“已溃决”误判（H1/H2/H3 考点），证据 E3（R2 只证险情、不证溃坝结论）→ E4（默认 R4、延迟版 R5 可查；仅回溯确认 R2 未溃决）→ P3（R6 才公开覆盖至 R6）。
- **S2_q_rescue 求助单 Q 线**（核心线）：R1 待援助真（Q1）→ R3 世界状态已办结但回执 E5 至 R4 才可查、公开通报 P4 至 R6 才发布 → 检验 Outdated（历史真旧帖被当“现在仍如此”转发）与 False（Q2 断言 R5 仍需援助）的区别，以及公众引用反驳（Q3 纠正性引用）。
- **S3_metro_bridge 地铁与桥梁线**（扩展线）：滨河站局部出入口积水 vs “全线停运”夸大；跨江二桥已封 vs “未封可通行”危险误导；无证据“列车被淹伤亡” Unverified 难例。
- **S4_water_supply 供水安置民生线**（扩展线）：局部高层水压偏低 vs “全城停水三天”恐慌谣言；安置点开放与容量争议。

三条时间线分离原则（见 `场景设计和谣言设计.md` 第七节）：
1. **时间线 A 客观灾情**：由 Scenario A 世界状态按轮次预先写定，同一反事实比较组完全一致。
2. **时间线 B 信息公开**：例行通报 P0–P5 按 R0–R7 固定节奏从官方账号发出；核验证据 E0–E16 按 `available_round` 开放给蓝方查询；蓝方是否查询、查询哪一项、何时公开回应由策略决定。
3. **时间线 C 社会反应**：公众实际看到什么（曝光）、相信什么（独立询问探针测量）、转发或反驳什么，由红蓝博弈与网络互动动态产生，不预设热度峰值。

## 3. 轮次说明

R0–R7 是 8 个有序的决策机会节点（不代表等间隔小时数）：
- R0 预警；R1–R2 险情发展；R3–R6 应急响应；R7 恢复。

## 4. 规模核对（对齐 1221 首版建议）

- 基础事实命题：24 条（目标 15–30）→ `ground_truth.jsonl` / `scenario_A_fact_base.csv`
- 关键外部事件（External Development）：12 个（目标 8–12）→ `events.jsonl` 中 `event_type=external_development`
- 常规背景/例行信息（Key Post）：24 条（目标 20–30）→ `events.jsonl` 中 `event_type=key_post`
- 合成命题与文案卡：27 条（`synthetic_claims.csv`），含 False / Outdated / Unverified / True 四类标签，每个命题配平实版与情绪版文案（保真改写只改文风不改命题和时点）。
"""


def references_rows():
    return [
        ("REF01", "政府调查报告", "国务院灾害调查组《河南郑州“7·20”特大暴雨灾害调查报告》", "公开出版物", "提取灾害阶段、典型灾种与信息治理约束", "调查报告系事后发布，仅后台编制依据，绝不提前给仿真角色"),
        ("REF02", "辟谣汇编", "中国互联网联合辟谣平台《紧急辟谣！关于郑州暴雨的这些消息别信别传》", "公开辟谣平台汇编", "参考停水、溃坝等典型失真类型并做虚构改编", "汇编发布时间限定，仅取失真类型不复用真实个人"),
        ("REF03", "文献", "Zhao et al., 2025 (郑州暴雨向虚拟洪灾转换)", "10.3390/systems13040240", "真实灾害改虚拟城市的经验支撑思路", "改编为澄川市避免预训练知识直接命中"),
        ("REF04", "文献", "Li et al., 2025 (河南暴雨事件逻辑图谱)", "10.1016/j.ijdrr.2024.105027", "从真实微博提取事件演化阶段与故事线", "不搬用具体用户身份"),
        ("REF05", "文献", "Zhang et al., 2026, POSIM", "10.48550/arXiv.2603.23884", "External Development / Key Post / storyline / 事件队列结构", "首版不自造 BDI 全量复杂结构，保持 P0 最小闭环"),
        ("REF06", "文献", "BrandEval", "见本地 PDF / htgan-ai/BrandEval", "多轮反馈、角色权限、约束可见输入", "原研究为品牌危机，指标重新定义为信息核验指标"),
        ("REF07", "文献", "CrisisFake v2", "见本地 PDF", "同一命题的平实版/情绪版保真改写配对，真值标签不变", "用于控制文风混杂因素"),
        ("REF08", "内部共识", "组会完整版 2026-12-21 第 4 节澄川市 A.1 表", "本地 04_郑州暴雨场景与红蓝博弈_文献调研与研究设计_组会完整版.md", "R0–R7、H1/H2/H3/Q1/Q2、E4 延迟变体、P3/P4 时间范围规则", "核心口径严格一致"),
    ]


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    args = ap.parse_args()
    build_all(Path(args.out_dir))
