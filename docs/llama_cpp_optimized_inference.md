# OASIS 本地 Gemma / llama.cpp 优化配置

## 适用范围

本配置基于以下环境实测：

- GPU：NVIDIA GeForce RTX 5080，16 GiB 显存
- 系统内存：约 30 GiB
- 模型：`/home/agent1/models/gemma-4-E2B-it-Q4_K_M.gguf`
- llama.cpp：commit `d521ac5`
- Conda 环境：`oasis`
- 负载：本地 Gemma、固定提示、单步、全激活 Agent 压测

该配置可作为同类固定提示压测的默认起点。不要把这些结果直接表述为完整多步论文实验或 MiMo＋Gemma 双模型总吞吐；完整多步实验和重复长前缀负载需要重新做小规模对照。

## 推荐启动命令

```bash
/home/agent1/github/llama.cpp/build/bin/llama-server \
  -m /home/agent1/models/gemma-4-E2B-it-Q4_K_M.gguf \
  --host 127.0.0.1 --port 8083 -ngl 999 \
  --ctx-size 131072 --parallel 8 \
  --batch-size 4096 --ubatch-size 1024 \
  --cache-ram 0 --ctx-checkpoints 0 \
  --flash-attn on --metrics \
  --alias gemma4-e2b-16k
```

启动后检查：

```bash
curl --fail http://127.0.0.1:8083/health
curl --fail http://127.0.0.1:8083/props
curl --fail http://127.0.0.1:8083/metrics
```

如果端口已被占用，不要终止来源不明的进程。先确认现有服务是否可复用；需要独立测试时使用其他端口，并同步修改压测命令的 `--local-url`。

## 参数含义与选择依据

- `--ctx-size 131072 --parallel 8`：8个并行槽，在非统一KV缓存模式下保持每槽16384 tokens。槽位数不是Agent总数上限，其余请求会排队。
- `--batch-size 4096 --ubatch-size 1024`：提高长提示词的批处理效率；本负载约98%是输入token。
- `--cache-ram 0`：关闭主机RAM提示词缓存。此前大量唯一Agent提示词的缓存命中为0，默认缓存却占用约8 GiB并不断淘汰旧项。
- `--ctx-checkpoints 0`：关闭上下文检查点，避免当前唯一提示词负载的额外内存和缓存管理开销。
- `--flash-attn on`：显式启用Flash Attention。
- `--metrics`：暴露Prometheus兼容指标，用于检查prompt/generation吞吐和忙碌槽位。
- KV缓存保持默认`f16`。1000 Agent筛选中Q8 KV没有稳定的原始token处理优势，因此不作为默认配置。

对于大量重复长系统提示词或同一Agent连续多轮请求，主机缓存可能有价值，但应单独测量缓存命中和RSS后再启用，不要无上限设置`--cache-ram -1`。

不建议为了同类压测直接添加`--swa-full`、投机解码或为每个Agent持久化KV状态。

## 实测结果

以下均为本地Gemma单后端结果，不包含MiMo请求。每组请求数与Agent数一致，所有Agent均返回工具调用，请求错误为0。

| Agent数 | 原配置吞吐 | 优化后吞吐 | 吞吐提升 | 原总耗时 | 优化后总耗时 | 总耗时减少 |
|---:|---:|---:|---:|---:|---:|---:|
| 1000 | 14.92/s | 20.55/s | 37.8% | 76.61秒 | 58.24秒 | 24.0% |
| 2000 | 15.61/s | 21.36/s | 36.9% | 146.86秒 | 112.46秒 | 23.4% |
| 5000 | 15.51/s | 22.09/s | 42.5% | 369.38秒 | 273.11秒 | 26.1% |

5000 Agent下，纯推理时间从322.45秒降至226.30秒，减少29.8%；95%请求延迟从9.23秒降至5.96秒。llama-server进程RSS从约11.3 GiB降至2.9 GiB。

原配置为4槽、每槽16K、`batch-size 2048`、`ubatch-size 512`、默认主机缓存和检查点。优化配置的吞吐提升不等于双模型实验会同比增长，因为MiMo限速仍可能是整体瓶颈。

## 运行同类压测

先进行小规模验证，再逐级扩大，不要并发运行多个会争抢GPU的对照组：

```bash
conda run --no-capture-output -n oasis \
  python examples/experiment/mimo_gemma_stress.py \
  --num-agents 1000 \
  --backend local \
  --local-url http://127.0.0.1:8083/v1 \
  --output-dir data/llama_bench/optimized_1000
```

建议顺序为1000、2000、5000。结果分别写入对应输出目录的`summary_*.json`、`requests_*.jsonl`和数据库。已有对照结果位于`data/llama_bench/`。

报告结果时至少区分：

- 初始化时间、纯推理时间和总时间
- Agent吞吐与请求延迟
- 请求错误、空响应和有效工具调用
- 输入、输出和缓存命中token
- llama-server RSS与GPU显存

固定提示单步成功不能替代完整动作、多步、评论累积和极化实验的验证。

## MiMo与凭证

MiMo凭证保存在仓库外的`/home/agent1/.config/oasis/mimo.env`，不得复制到本仓库、Markdown、日志或命令输出中。需要双模型实验时加载：

```bash
set -a
source /home/agent1/.config/oasis/mimo.env
set +a
```

本地参数优化不会解除MiMo Subscription的限流。双模型实验应单独统计MiMo的429、重试和token消耗。
