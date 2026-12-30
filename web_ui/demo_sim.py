"""Live scripted simulation on OASIS's native Platform (no LLM required).

Runs inside the `oasis` conda environment and writes a standard OASIS SQLite DB
through `oasis.social_platform.platform.Platform` so every counter, cascade and
trace record matches a real simulation's schema.
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys
import time
from pathlib import Path

OASIS_ROOT = Path(__file__).resolve().parent.parent
if str(OASIS_ROOT) not in sys.path:
    sys.path.insert(0, str(OASIS_ROOT))

from oasis.clock.clock import Clock  # noqa: E402
from oasis.social_platform.channel import Channel  # noqa: E402
from oasis.social_platform.platform import Platform  # noqa: E402

OFFICIAL_NAMES = [
    ("city_emergency", "市应急管理局", "权威发布城市防汛、应急与救援信息 #防汛救灾#"),
    ("metro_official", "城市地铁官方", "运营调整与出行提示官方账号"),
]

MEDIA_NAMES = [
    ("city_daily", "城市日报", "本地主流媒体，关注城市运行与民生"),
    ("storm_watch", "气象观察哨", "实时天气与台风路径追踪"),
    ("river_news", "江岸新闻", "一线记者现场报道"),
    ("rescue_news", "救援前线", "记录救援力量与现场动态"),
]

INFLUENCER_NAMES = [
    ("storm_blogger", "暴雨观察员", "气象爱好者，关注极端天气与民间信息"),
    ("city_eye", "城市之眼", "街头现场实拍与市民爆料"),
    ("tech_review_k", "科技评论员K", "关注科技、城市治理与公共议题"),
    ("hot_topic_v", "热搜速递", "搬运全网热点，追求时效"),
    ("neighborhood_q", "街坊邻居说", "社区生活与邻里互助"),
    ("night_driver", "夜班司机老王", "城市夜归人视角"),
]

CITIZEN_POOL = [
    "阿澈", "小雨伞", "桃子汽水", "河西住户", "加班工程师", "早八人", "江边散步",
    "考研二战", "猫奴小周", "退休老张", "社区志愿者", "外卖骑手小李", "夜班护士",
    "地理老师", "新手爸妈", "摄影爱好者", "地铁通勤族", "楼下便利店", "跑步达人",
    "爬山爱好者", "程序员阿伟", "自由撰稿人", "咖啡店店主", "应届毕业生", "老球迷",
    "汉服爱好者", "露营玩家", "铲屎官一枚", "厨房小白", "公交迷",
]

TOPIC_SEEDS = [
    ("暴雨红色预警发布：未来三小时主城区累计雨量可达 100 毫米以上，请注意避险。#暴雨红色预警#", "official"),
    ("网传：城东跨江大桥已经封闭且出现桥体裂缝，视频在业主群疯传，这是真的吗？#城市内涝#", "rumor"),
    ("地铁站早高峰实况：部分低洼出入口有积水，工作人员正在堆放沙袋。#城市内涝#", "media"),
    ("谣言扩散：听说今晚全市自来水会停水三天，超市桶装水已经被抢空了！#停水传言#", "rumor"),
    ("市应急局辟谣：全市供水供电保持正常，网传“停水三天”为不实信息，请勿恐慌囤货。#官方辟谣#", "official"),
    ("洪峰将于今晚 22 点过境，沿江步道临时封闭，请勿前往围观。#暴雨红色预警#", "official"),
    ("热心网友整理：本轮强降雨易积水路段清单（附绕行建议），需要的自取。#城市内涝#", "civic"),
    ("现场直击：消防舟艇已在滨湖路转移被困群众 40 余人，现场秩序平稳。#防汛救灾#", "media"),
    ("质疑声音：有人说排水系统完全失效，但不同路段情况差异很大，别一刀切。#理性讨论#", "skeptic"),
    ("社区互助：车库进水风险提醒！地下车库业主请尽快挪车到地面高处车位。#邻里互助#", "civic"),
    ("气象科普：为什么短时强降雨容易在城市形成“列车效应”？一篇文章讲清楚。#气象科普#", "civic"),
    ("外卖平台提示：暴雨期间部分区域配送延迟，请大家体谅骑手安全。#暴雨红色预警#", "media"),
    ("辟谣核查：网传“跨江大桥裂缝”视频实为外地旧闻剪辑，桥梁结构监测数据正常。#官方辟谣#", "official"),
    ("晚自习回家路上雨太大了，大家路上都注意安全，尽量走地铁站。#城市内涝#", "civic"),
]

PRO_RUMOR_COMMENTS = [
    "宁可信其有不可信其无，我家族群都在转了，先囤点水和吃的总没错。",
    "我朋友就在现场说情况比通报严重，大家自己判断吧。",
    "每次都说没事，结果真出事的时候又来不及，还是小心为上 #城市内涝#",
    "视频都传成那样了还能有假？反正我先不信官方这套说辞。",
    "不是我说，这种事宁可多备两天粮，万一真停水就晚了。",
]

SKEPTIC_COMMENTS = [
    "查证了吗就转发？来源不明的截图和聊天记录也敢信？",
    "原视频我找到了，是三年前外地台风的旧画面，别以讹传讹。",
    "支持官方核实，信息越是不透明的时候越要冷静。#理性讨论#",
    "有个别路段积水不等于全城瘫痪，别把一个案例放大成整体。",
    "建议大家看权威渠道通报，别给谣言二次加热度。#官方辟谣#",
]

NEUTRAL_COMMENTS = [
    "住在城东目前雨确实很大，但楼下超市物资还充足，大家不用抢。",
    "刚看了气象雷达回波，这波雨带移动速度在变慢，再观察一小时看看。",
    "转发收藏了，希望今天晚上排水顶得住。",
    "大家注意人身安全最重要，别的都是小事。",
    "刚路过地铁口一切正常，没有网上说的那么夸张，但确实在下雨。",
    "有没有住在滨江的朋友说说那边水位怎么样了？#邻里互助#",
]

NEUTRAL_POSTS = [
    "这雨下得没完没了，阳台的衣服三天没干了。#暴雨红色预警#",
    "刚囤了一箱矿泉水和几袋面包，心理踏实多了，希望用不上。",
    "公司通知明天居家办公，不用早起挤地铁了。",
    "拍到一张雨后晚霞，希望明天是个好天气。",
    "楼下便利店泡面货架空了一半，补货速度还挺快。",
    "给今晚还在外面跑单的骑手小哥点赞，真的太辛苦了。",
]


def log(msg: str) -> None:
    print(msg, flush=True)


def avatar_bio(role: str) -> str:
    return {
        "official": "政府机构官方账号 · 权威信息发布",
        "media": "认证媒体机构 · 现场新闻报道",
        "influencer": "本地资讯博主 · 热点追踪与观点分享",
        "skeptic": "求真爱好者 · 信源核查与理性讨论",
        "citizen": "城市普通市民 · 记录日常生活",
    }.get(role, "城市普通市民")


async def run_demo(args) -> None:
    rng = random.Random(args.seed)
    db_path = str(Path(args.db_path).resolve())
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    if Path(db_path).exists():
        Path(db_path).unlink()

    clock = Clock(k=args.clock_factor)
    channel = Channel()
    infra = Platform(
        db_path,
        channel,
        clock,
        0,
        recsys_type=args.recsys_type,
        refresh_rec_post_count=6,
        max_rec_post_len=20,
        following_post_count=4,
    )

    num_agents = max(4, args.num_agents)
    users = []  # list of dicts: id, name, user_name, role, stance
    for i in range(min(2, num_agents)):
        uname, name, bio = OFFICIAL_NAMES[i]
        users.append({"id": i, "user_name": uname, "name": name, "bio": bio,
                      "role": "official", "stance": "skeptic"})
    idx = 0
    for i in range(2, min(6, num_agents)):
        uname, name, bio = MEDIA_NAMES[idx % len(MEDIA_NAMES)]
        idx += 1
        users.append({"id": i, "user_name": uname, "name": name, "bio": bio,
                      "role": "media", "stance": "skeptic"})
    idx = 0
    for i in range(6, min(14, num_agents)):
        uname, name, bio = INFLUENCER_NAMES[idx % len(INFLUENCER_NAMES)]
        idx += 1
        stance = rng.choices(["pro_rumor", "skeptic", "neutral"], weights=[5, 2, 3])[0]
        users.append({"id": i, "user_name": uname, "name": name, "bio": bio,
                      "role": "influencer", "stance": stance})

    for i in range(len(users), num_agents):
        base_name = CITIZEN_POOL[(i - 14) % len(CITIZEN_POOL)]
        uname = f"citizen_{i:04d}"
        name = f"{base_name}{i - 14}" if i - 14 >= len(CITIZEN_POOL) else base_name
        stance = rng.choices(["pro_rumor", "skeptic", "neutral"], weights=[3, 3, 4])[0]
        users.append({
            "id": i,
            "user_name": uname,
            "name": name,
            "bio": avatar_bio("skeptic" if stance == "skeptic" else "citizen"),
            "role": "skeptic" if stance == "skeptic" else "citizen",
            "stance": stance,
        })

    started = time.perf_counter()
    try:
        # t = 0: sign up + initial social graph + seed posts
        clock.time_step = 0
        for u in users:
            await infra.sign_up(u["id"], (u["user_name"], u["name"], u["bio"]))

        hubs = list(range(min(6, num_agents)))
        for u in users:
            targets = set(rng.sample(hubs, min(len(hubs), rng.randint(1, 4))))
            for other in users:
                if other["id"] != u["id"] and rng.random() < args.follow_density:
                    targets.add(other["id"])
            for tid in targets:
                if tid != u["id"]:
                    await infra.follow(u["id"], tid)

        # posts_index keeps original + repost post_ids so reposting a repost
        # builds genuine multi-level reposted_id chains in trace.
        posts_index: dict[int, dict] = {}
        liked_pairs: set[tuple[int, int]] = set()
        reposted_roots: dict[int, set[int]] = {u["id"]: set() for u in users}

        def register_post(pid: int, uid: int, root: int | None = None, text: str = ""):
            posts_index[pid] = {
                "author": uid,
                "root": root if root is not None else pid,
                "text": text,
            }

        for ti in range(min(4, len(TOPIC_SEEDS))):
            text, _kind = TOPIC_SEEDS[ti]
            if ti == 0:
                author = users[0]
            elif ti == 2:
                author = users[2 % len(users)]
            else:
                author = users[min(6, num_agents - 1)]
            res = await infra.create_post(author["id"], text)
            if res.get("success"):
                register_post(res["post_id"], author["id"], text=text)

        log(
            f"[demo] init done: agents={num_agents} db={db_path} "
            f"follows={len(users) * 2}+"
        )

        for t in range(1, args.num_timesteps + 1):
            clock.time_step = t
            step_start = time.perf_counter()

            # Inject a few scenario events per step (more early, tapering later)
            n_seed = rng.randint(1, 3) if t <= 3 else (1 if rng.random() < 0.65 else 0)
            for _ in range(n_seed):
                text, kind = rng.choice(TOPIC_SEEDS)
                if kind == "official":
                    pool = [u for u in users if u["role"] == "official"]
                elif kind == "media":
                    pool = [u for u in users if u["role"] == "media"]
                elif kind == "rumor":
                    pool = [u for u in users if u["stance"] == "pro_rumor"] or users
                else:
                    pool = users
                author = rng.choice(pool)
                res = await infra.create_post(author["id"], text)
                if res.get("success"):
                    register_post(res["post_id"], author["id"], text=text)

            active_users = [
                u for u in users if rng.random() < args.activate_prob
            ]
            rng.shuffle(active_users)
            recent_ids = list(posts_index.keys())[-80:]

            for u in active_users:
                uid = u["id"]
                if rng.random() < 0.35:
                    await infra.refresh(uid)

                roll = rng.random()
                if roll < 0.14 or not recent_ids:
                    content = rng.choice(NEUTRAL_POSTS)
                    res = await infra.create_post(uid, content)
                    if res.get("success"):
                        register_post(res["post_id"], uid, text=content)
                        recent_ids.append(res["post_id"])
                elif roll < 0.36:
                    cands = [
                        pid for pid in recent_ids
                        if posts_index[pid]["root"] not in reposted_roots[uid]
                    ]
                    if cands:
                        pid = rng.choice(cands)
                        root = posts_index[pid]["root"]
                        res = await infra.repost(uid, pid)
                        if res.get("success"):
                            reposted_roots[uid].add(root)
                            register_post(res["post_id"], uid, root=root)
                            recent_ids.append(res["post_id"])
                elif roll < 0.60:
                    cands = [pid for pid in recent_ids if posts_index[pid]["root"]]
                    if cands:
                        pid = rng.choice(cands)
                        if u["stance"] == "pro_rumor":
                            pool = PRO_RUMOR_COMMENTS
                        elif u["stance"] == "skeptic":
                            pool = SKEPTIC_COMMENTS
                        else:
                            pool = NEUTRAL_COMMENTS
                        comment = rng.choice(pool)
                        await infra.create_comment(uid, (pid, comment))
                elif roll < 0.86:
                    cands = [
                        pid for pid in recent_ids
                        if posts_index[pid]["author"] != uid
                        and (uid, pid) not in liked_pairs
                    ]
                    if cands:
                        pid = rng.choice(cands)
                        res = await infra.like_post(uid, pid)
                        if res.get("success"):
                            liked_pairs.add((uid, pid))
                elif roll < 0.94:
                    target = rng.choice(users)["id"]
                    if target != uid:
                        await infra.follow(uid, target)
                elif roll < 0.98:
                    cands = [
                        pid for pid in recent_ids
                        if posts_index[pid]["author"] != uid
                    ]
                    if cands:
                        await infra.dislike_post(uid, rng.choice(cands))
                else:
                    await infra.do_nothing(uid)

            infra.db.commit()

            cur = infra.db_cursor
            posts_c = cur.execute("SELECT COUNT(*) FROM post").fetchone()[0]
            cmts_c = cur.execute("SELECT COUNT(*) FROM comment").fetchone()[0]
            likes_c = cur.execute('SELECT COUNT(*) FROM "like"').fetchone()[0]
            follows_c = cur.execute("SELECT COUNT(*) FROM follow").fetchone()[0]
            trace_c = cur.execute("SELECT COUNT(*) FROM trace").fetchone()[0]
            log(
                f"[demo] step {t}/{args.num_timesteps} "
                f"active={len(active_users)} posts={posts_c} comments={cmts_c} "
                f"likes={likes_c} follows={follows_c} traces={trace_c} "
                f"step_time={time.perf_counter() - step_start:.2f}s"
            )

            if t < args.num_timesteps and args.step_interval > 0:
                await asyncio.sleep(args.step_interval)

        infra.db.commit()
        log(f"[demo] completed in {time.perf_counter() - started:.1f}s -> {db_path}")
    finally:
        try:
            infra.db.close()
        except Exception:
            pass


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="OASIS scripted demo simulation")
    p.add_argument("--db-path", required=True)
    p.add_argument("--num-agents", type=int, default=60)
    p.add_argument("--num-timesteps", type=int, default=20)
    p.add_argument("--step-interval", type=float, default=1.0)
    p.add_argument("--activate-prob", type=float, default=0.85)
    p.add_argument("--follow-density", type=float, default=0.03)
    p.add_argument("--clock-factor", type=int, default=60)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--recsys-type", default="twitter")
    return p.parse_args(argv)


if __name__ == "__main__":
    asyncio.run(run_demo(parse_args()))
