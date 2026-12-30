# OASIS 实验规范

- 运行本地Gemma推理、Agent压力测试或llama.cpp参数对照前，先阅读[本地Gemma / llama.cpp优化配置](docs/llama_cpp_optimized_inference.md)。
- 同类固定提示单步压测默认从文档中的优化配置开始；更换模型、硬件或运行完整多步实验时，先重新进行小规模A/B验证。
- 报告时区分固定提示单步与完整多步实验，并记录推理时间、总时间、吞吐、错误率、token和内存，不得把单步成功表述为多步论文实验成功。
- 不得把API key写入仓库。MiMo凭证从仓库外的`/home/agent1/.config/oasis/mimo.env`加载，具体方式见上述文档。
