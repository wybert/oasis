# OASIS Web 可视化与模拟控制台 — 设计方案

## 1. 背景与目标

OASIS 本身只提供模拟引擎与命令行实验脚本，运行过程和结果都写入 SQLite 数据库（`data/**/*.db`），缺少直观的观察界面。

本方案在独立新目录 `oasis/web_ui/` 下实现一个 **Web 可视化与模拟控制台**，目标：

1. 能看清一次社交模拟的 **整体态势**：有多少人参与、产出了多少帖子/评论/点赞/转发、随时间如何演化。
2. 能像刷社交平台一样 **浏览模拟中的信息流**：看帖子、看转发原帖、看评论、看点赞用户。
3. 能分析 **关系网络与信息传播**：关注网络/互动网络图谱、单个热帖的转发级联树与扩散曲线、话题标签榜。
4. 能观察 **单个 Agent 的“内心世界与行为”**：个人资料、发的帖/评论，以及 `trace` 表里每一步做了什么、刷新时看到了哪些推荐帖。
5. 能在网页上 **启动、观察、停止模拟任务**：既支持一键运行无需大模型的“实时演示模拟”（直接调用 OASIS 原生 `Platform`），也支持运行现有实验脚本并实时看日志。

## 2. 技术选型与约束

- **零新增第三方依赖**：
  - 后端只用 Python 标准库（`http.server.ThreadingHTTPServer` + `sqlite3` + `subprocess`），运行在已有的 conda 环境 `oasis`（Python 3.11）中。
  - 前端用原生 HTML/CSS/JavaScript（ES Modules）+ 内联 SVG 图表 + Canvas 力导向图，不依赖 npm 构建、不加载任何外部 CDN（离线可用）。
- **只读访问模拟数据库**：所有分析查询使用 `sqlite3.connect("file:...?mode=ro", uri=True, timeout=5)`，绝不修改已有模拟库；遇到写锁短暂冲突时返回友好提示，前端自动重试。
- **安全边界**：
  - 默认只监听 `127.0.0.1`；可用 `--host 0.0.0.0` 显式开放局域网访问。
  - 静态文件限制在 `static/` 目录内，防目录穿越。
  - 脚本运行模式仅允许启动 `examples/` 与 `web_ui/` 目录内的 `.py` 文件，参数以列表形式传给 `subprocess`（不走 shell 拼接）。
  - 子进程使用独立进程组（`start_new_session=True`），停止任务时杀整个进程组，避免残留孤儿进程。
  - 不在网页展示或写入任何 API Key（自定义脚本所需的密钥由脚本按原方式自行加载）。

## 3. 数据来源与关键结构

SQLite 核心表（OASIS 原生 schema）：

| 表 | 关键字段 | 用途 |
|---|---|---|
| `user` | `user_id, agent_id, user_name, name, bio, num_followings, num_followers` | 用户画像、节点信息 |
| `post` | `post_id, user_id, original_post_id, content, quote_content, created_at, num_likes, num_dislikes, num_shares, num_reports` | 帖子、转发关系、计数 |
| `comment` | `comment_id, post_id, user_id, content, created_at, num_likes, num_dislikes` | 评论列表与统计 |
| `like` / `dislike` / `comment_like` | `user_id, post_id, created_at` 等 | 互动统计、点赞用户列表 |
| `follow` | `follower_id, followee_id, created_at` | 关注网络边（注意 `trace` 的 `follow` 只记 `follow_id`，边关系从 `follow` 表取） |
| `trace` | `user_id, created_at, action, info` | 个体行为轨迹、浏览推荐流记录、真实转发链（`repost` 的 `info` 含 `reposted_id` 与 `new_post_id`） |

时间字段 `created_at`：Twitter 类实验通常是整数时间步（`0, 3, 9...`），Reddit 类实验可能是 datetime 字符串，后端统一兼容并按数值/时间正确排序。

## 4. 功能模块设计（左侧导航 6 个页面）

### 4.1 总览看板（Dashboard）
- 数据库选择器：自动扫描 `oasis/data/**/*.db` 与 `oasis/web_ui/runs/*.db`，展示路径、大小、最后修改时间；支持手动输入任意 `.db` 路径加载。
- 顶部 KPI 卡片：Agent 数、原创帖数、转发数、评论数、点赞数、点踩数、关注关系数、参与互动 Agent 数。
- 互动趋势多折线图（按时间步/时间聚合新增原创、转发、评论、点赞、关注）。
- 行为类型分布横向条形图（来自 `trace.action`）。
- 热门帖子 Top 8（按点赞+评论+转发综合排序）与最近活跃 Agent Top 8。
- “自动刷新”开关：开启后每 2.5 秒重新拉取数据，适合观察正在运行的模拟。

### 4.2 社交广场（Feed）
- 仿社交平台信息流：头像缩写色块、昵称、`@user_name`、时间步、正文；转发帖展示“转发了 @xxx 的帖子”及原帖内容卡片。
- 筛选与排序：关键词搜索、作者 ID 筛选、时间步范围、全部/仅原创/仅转发、按最新时间/最多点赞/最多评论/最多转发排序、分页。
- 帖子详情抽屉：原帖全文 + 评论列表（含评论作者与点赞数）+ 点赞用户列表 + 转发链路列表。

### 4.3 网络图谱（Graph）
- Canvas 力导向有向图（纯 JS 物理模拟：库仑斥力 + 弹簧引力 + 中心重力 + 阻尼）。
- 两种网络模式：
  - **关注网络**：`follow` 表的 `follower_id → followee_id`。
  - **互动网络**：转发（`user → 原帖作者`）与评论（`评论者 → 帖子作者`）构成的互动关系。
- 交互：滚轮缩放、拖动画布平移、拖拽节点、悬停高亮一度邻居、点击节点弹出该用户简卡（可直接跳到 Agent 画像）。
- 大图保护：默认只保留度数最高的前 300 个节点（可调上限），节点大小映射连接度，颜色用标签传播做社区划分。

### 4.4 传播分析（Propagation）
- 左侧/上方：传播力最强原帖榜单（按转发人数）、话题标签 Top 20（`#tag` / `#话题#`）。
- 选中某个原帖后展示：
  - 扩散指标：累计转发数、参与转发人数、最大扩散深度、覆盖时间步跨度。
  - 扩散曲线：该原帖在每个时间步的新增转发/评论/点赞数。
  - 真实级联树：优先用 `trace` 中 `repost` 的 `reposted_id → new_post_id` 还原“谁转发了谁的哪一条”（OASIS 的 `post.original_post_id` 往往都指向根帖，单看它无法还原中间转发层级），缺失时回退到 `original_post_id` 构建两层树。树节点可折叠。

### 4.5 Agent 画像（Agents）
- 左侧用户列表（可搜索昵称/用户名/简介，按粉丝数/发帖数/互动轨迹数排序）。
- 右侧详情：
  - 基本资料卡与发帖、评论、获赞、被转发统计。
  - Tab 1「行为轨迹」：按时间倒序列出 `trace` 记录；`refresh` 显示为“刷新了信息流（浏览 N 条）”并支持展开查看当时看到的帖子摘要；`like_post`/`repost`/`create_comment` 等自动关联出对应帖子内容片段，便于看懂 Agent 在对哪条内容做出反应。
  - Tab 2「TA 的帖子」与 Tab 3「TA 的评论」。

### 4.6 运行控制（Runner）
- **模式 A：实时演示模拟（内置，无需 LLM / GPU）**
  - 参数：Agent 数（默认 60）、模拟时间步数（默认 20）、每步现实间隔秒数（默认 1.0s，方便肉眼观察增长）、每步 Agent 激活概率、随机种子、初始关注边密度。
  - 引擎：子进程运行 `demo_sim.py`，直接调用 OASIS 原生 `Platform` 的 `sign_up / create_post / create_comment / like_post / dislike_post / repost / follow / do_nothing / refresh`，所有数据与 `trace` 均由 OASIS 原生写入 SQLite，因此行为、计数器、级联结构与真实实验一致。
  - 剧情设定：内置若干模拟议题种子帖与观点倾向，Agent 分属不同兴趣群体，随时间步推进围绕议题发帖、站队评论、点赞同倾向内容、跨群关注，使总览/信息流/图谱/传播各页面都有可观察的现象。
- **模式 B：自定义实验脚本**
  - 选择 `examples/experiment/` 下的 `.py` 脚本，填写命令行参数（键值对形式生成 `--key value` 参数列表），点击启动。
  - 自动把进程工作目录设为 `oasis/` 根目录（实验脚本普遍用相对路径读写 `data/...`），使用 `oasis` 环境 Python 解释器。
- **任务列表与日志**：卡片展示任务 ID、模式、PID、运行状态（`running / finished / failed / stopped`）、起止时间、目标数据库路径；实时滚动日志尾部；一键「停止」终止进程组；一键「查看数据库」跳转到该任务产出库的总览页并开启自动刷新。

## 5. 目录结构

```
oasis/web_ui/
├── DESIGN.md               # 本设计文档
├── README.md               # 启动与使用说明
├── start.sh                # 一键启动脚本（自动选用 conda oasis 环境）
├── demo_sim.py             # 基于 OASIS Platform 的无 LLM 实时演示模拟
├── server/
│   ├── __init__.py
│   ├── app.py              # HTTP 服务、路由、静态文件与 JSON API
│   ├── db.py               # SQLite 只读查询与分析函数
│   └── runner.py           # 模拟任务生命周期管理（启动/停止/日志/状态）
├── static/
│   ├── index.html
│   ├── css/style.css
│   └── js/
│       ├── api.js          # fetch 封装
│       ├── charts.js       # SVG 折线图 / 横向条形图
│       ├── graph.js        # Canvas 力导向网络图
│       └── app.js          # SPA 路由与 6 个视图
└── tests/
    ├── test_db_and_api.py  # pytest：查询函数 + HTTP API + 演示模拟启停全流程
    └── browser_check.py    # 无头 Chrome (CDP) 多页面渲染检查与截图
```

## 6. 检验与测试方案

1. **后端单元/集成测试（pytest）**：用真实已有库（只读）与临时构造库测试各查询接口字段、分页、过滤、空表边界；启动临时端口 HTTP 服务测试状态码与 JSON 契约。
2. **演示模拟端到端测试**：通过 API 启动一个小规模演示模拟（如 16 个 Agent、5 步、0.1s 间隔），轮询至完成，断言数据库记录数增长、`overview`/`posts`/`propagation`/`network`/`users` 接口均返回非空有效数据；另测长任务「停止」接口能正确终止子进程。
3. **真实浏览器检验**：用机器上的 `google-chrome --headless` + CDP 协议（`websockets` 已在 oasis 环境中）依次打开 6 个页面，收集浏览器 console/pageerror 错误，验证关键 DOM 渲染结果，并保存截图供人工检查。
