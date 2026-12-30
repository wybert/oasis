# OASIS 实验规范

## 本地推理与 API 凭据

- 运行本地Gemma推理、Agent压力测试或llama.cpp参数对照前，先阅读[本地Gemma / llama.cpp优化配置](docs/llama_cpp_optimized_inference.md)。
- 同类固定提示单步压测默认从文档中的优化配置开始；更换模型、硬件或运行完整多步实验时，先重新进行小规模A/B验证。
- 报告时区分固定提示单步与完整多步实验，并记录推理时间、总时间、吞吐、错误率、token和内存，不得把单步成功表述为多步论文实验成功。
- 不得把API key写入仓库。MiMo凭证从仓库外的`/home/agent1/.config/oasis/mimo.env`加载，具体方式见上述文档。
- 本机 `127.0.0.1:8083` 常已有运行中的 llama-server（模型别名 `gemma4-e2b-16k`）。先 `curl -s http://127.0.0.1:8083/v1/models` 检查并复用，不要重复起服务争抢显存；本地调用 JSON 接口时带 `response_format={"type":"json_object"}` 和 `chat_template_kwargs={"enable_thinking":False}`。

## 本项目新增的代码入口

- `crisis/`：澄川市（Scenario A）红蓝信息博弈仿真包（场景引擎 `scenario.py`、权限隔离红蓝控制器 `controllers.py`、多轮闭环与快照 `game.py`、三层指标 `metrics.py`、运行与图表脚本等）。正式实验目录后缀为 `_v2_dedupfix`（v2 公平基线）；`rule` 模式仅用于单测冒烟。
- `web_ui/`：7 页可视化界面与 Runner（含第 7 页「红蓝攻防」看板）。启动：`./web_ui/start.sh`（默认 `http://127.0.0.1:8765`）。`web_ui/runs/` 与 `web_ui/tests/screenshots/` 已被 `web_ui/.gitignore` 忽略。
- 更完整的场景权限、指标与汇报红线见本地外层仓库根目录的 `../AGENTS.md`（在线地址：`https://github.com/wybert/information-flow-simulation-control/blob/main/AGENTS.md`）。

## 测试命令（Python 用 conda 环境 oasis）

```bash
cd oasis && PYTHONPATH=. /home/agent1/miniconda3/envs/oasis/bin/python -B -m pytest \
  test/crisis/test_crisis_game.py test/agent/test_agent_context_limits.py \
  web_ui/tests/test_db_and_api.py web_ui/tests/test_crisis_ui_api.py -v
```

无头 Chrome 浏览器全页面检查：`/home/agent1/miniconda3/envs/oasis/bin/python -B web_ui/tests/browser_check.py`。

## 分支、远端与子模块约定

- 本仓库是 `camel-ai/oasis` 的 fork 本地克隆，同时是外层 `wybert/information-flow-simulation-control` 的 Git submodule。
- 两个 remote：`origin` = 官方上游 `https://github.com/camel-ai/oasis.git`（只用来拉上游更新，不直接 push）；`fork` = 我们的代码仓库 `https://github.com/wybert/oasis.git`。
- 本机本地分支为 `main`，跟踪 `fork/crisis-red-blue`（实验代码分支；本机已设仓库级 `push.default=upstream`）。fork 的 `main` 保持官方上游最新，不混入我们的实验改动。为避免分支名不同触发 `push.default=simple` 拒绝，推送统一用显式映射：本机执行 `git push fork HEAD:crisis-red-blue`；协作者新克隆 submodule 时 `origin` 直接是 `wybert/oasis`，执行 `git checkout -B crisis-red-blue origin/crisis-red-blue` 后推送用 `git push origin HEAD:crisis-red-blue`。
- 所有实验/代码改动在这里 commit 后先按上述命令推到 fork 的 `crisis-red-blue`，再回到外层仓库 `git add oasis` 更新子模块指针并提交外层。不要把 `context_files/`、`data/stress*`、`data/llama_bench*`、临时 CSV 或 `*.db` 提交进仓库（根目录 `.gitignore` 已配置排除）。
