# OASIS 社交模拟 Web 可视化与控制台

独立目录 `web_ui/` 下的零新增依赖 Web 界面，用于查看 OASIS 模拟数据库（SQLite）、观察关系网络与传播级联、分析单个 Agent 的行为轨迹，以及在网页上启动和停止模拟。

详细功能与架构设计见 [`DESIGN.md`](./DESIGN.md)。

## 快速启动

在本机执行：

```bash
cd /home/agent1/github/information-flow-simulation-control/oasis
./web_ui/start.sh
```

默认监听 `http://127.0.0.1:8765`，浏览器打开即可使用。

常用参数：

```bash
# 指定端口
./web_ui/start.sh --port 9000

# 允许局域网内其他设备访问
./web_ui/start.sh --host 0.0.0.0 --port 8765
```

`start.sh` 会自动选用 `oasis` conda 环境的 Python（`~/miniconda3/envs/oasis/bin/python`），不需要安装 FastAPI 等任何额外包，前端也不依赖任何外部 CDN。

## 六大功能页面

1. **总览看板**：KPI 指标卡、互动时间序列折线图（可悬停查看数值）、Agent 行为类型分布、热门帖子 Top 8、活跃 Agent Top 8；支持 2.5 秒自动刷新，观察正在运行的模拟。
2. **社交广场**：类 Twitter 信息流，支持关键词搜索、原创/转发筛选、时间步范围、作者 ID 筛选和排序分页；点击卡片打开详情抽屉查看评论、点赞用户和相关转发。
3. **网络图谱**：Canvas 力导向有向图，支持关注网络和互动网络（转发/评论关系）切换，可拖拽节点、缩放、平移、悬停高亮邻居、点击节点看用户简卡。
4. **传播分析**：高热原帖排行、话题标签 Top 20、单个原帖的扩散曲线与真实多级转发树（基于 `trace` 表中 `repost` 的 `reposted_id` 还原中间层级）。
5. **Agent 画像**：搜索/排序用户列表，查看个人资料与统计、逐步行为轨迹（含刷新信息流时看到的帖子预览）、TA 的帖子与评论。
6. **红蓝攻防**：专为 Scenario A 红蓝危机模拟设计（代码在 `oasis/crisis/`）的攻防看板。含 M0–M4 跨条件指标总表与多曲线对比（可切换四命题综合误信率或单个具体谣言命题）、双向适应 2×2 交互项、单次运行分命题误信曲线、蓝方有据辟谣引用证据审计表、红方最近投放明细与第三方 influencer 曝光占比，并可一键“设为全局数据库”联动社交广场/图谱/画像查看该次模拟的帖子流与网络。
7. **运行控制**：
   - **实时演示模拟（无需大模型/GPU）**：以“暴雨中的谣言传播与官方辟谣”为主题，直接调用 OASIS 原生 `Platform` 写入标准 SQLite 库。启动后自动切到新数据库并开启自动刷新，能实时看到总览数字、信息流、级联树和 Agent 行为随时间步增长。
   - **自定义实验脚本**：选择 `examples/` 下任意 `.py` 脚本并传入参数（如 `--config_path ...`），在后台运行并实时查看日志。此类脚本需要自行保证模型服务（如本地 llama-server）或 API Key 已配置好。

所有对已有数据库的访问都是 **只读**（`mode=ro`），不会修改你已有的实验结果。

## 测试

后端与演示模拟全流程 pytest：

```bash
cd /home/agent1/github/information-flow-simulation-control/oasis
/home/agent1/miniconda3/envs/oasis/bin/python -B -m pytest web_ui/tests/test_db_and_api.py -v
```

真实浏览器端到端检查（使用无头 Chrome + CDP，自动测试 6 个页面渲染、筛选、抽屉、从网页启动实时模拟并验证自动刷新、停止任务，输出截图到 `tests/screenshots/`）：

```bash
cd /home/agent1/github/information-flow-simulation-control/oasis
/home/agent1/miniconda3/envs/oasis/bin/python -B web_ui/tests/browser_check.py
```

## 目录说明

- `server/`：标准库 HTTP 服务（`app.py`）、SQLite 只读查询（`db.py`）、子进程任务管理（`runner.py`）。
- `demo_sim.py`：基于 `Platform` 的无 LLM 演示模拟子进程入口。
- `static/`：原生 HTML/CSS/JS 单页应用。
- `runs/`：从网页启动的演示模拟产出的 `.db` 和运行日志（已加入本目录 `.gitignore`）。
