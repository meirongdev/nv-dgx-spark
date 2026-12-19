# benchmarks/ — 吞吐与压测局部 Agent 上下文

> 适用于新增压测脚本、跑基准、或向文档/用户引用任何 tok/s 数字。
> 完整方法学与已否决配方见 [../docs/reference/benchmarking.md](../docs/reference/benchmarking.md)，历史基准索引见 [README.md](README.md)，全局红线见 [../AGENTS.md](../AGENTS.md)。

## 1. 报数与测法硬约束（每条都曾产出过错数字）

- **绝不报单个 tok/s 数字**：投机解码速度是内容驱动的（同配置散文 31 → 数数 84 tok/s）；必须报**区间**、写明 **prompt 类型**并标明 **warm / cold**。
- **不用流式计数算 tok/s**：每个 decode step 发一个 SSE chunk 含多 token，数 delta 测的是 steps/s（低报 4×+）。一律用 `stream:false` 读 `usage.completion_tokens / wall` 或服务端 metrics 差值。
- **先暖机再测**：冷启动或空闲 ~30 min 后慢 ~30%（无日志提示），需数条 500+ token 生成清冷态。
- **长度与形状**：单请求 ~0.5s 固定开销，生成长度取 **500–1400 token**；新 prompt 形状首发慢 ~43% 并付一次性主机内存。
- **prefill 过程全程盯内存**：长上下文 prefill 主机内存呈超线性增长，不能只在两档间隙看。
- **噪声地板 = 4.6%**：GB10 单次 decode σ 约 4.6%，`n ≤ 3` 无结论；不重启引擎的 A/B 必须交错配对，需重启引擎的旋钮以 `tok/step` 为主判据。

## 2. 脚本与索引纪律

- **不复用旧硬编码脚本**：`bench_full.py` 写死了已删栈 V4-Flash 的 model 名与 `thinking` kwarg；新脚本开头必须校验 `/v1/models` served name（gotcha #10），不写死栈默认值。
- **远离 Tailscale 压测**：在 head（S1）本地打 `localhost`；经 Tailscale DERP 测 prefill 会被网络延迟污染（标作 INVALID）。
- 新增 `benchmarks/<name>-<YYYY-MM-DD>/` 目录后，同步登记到 [README.md](README.md)（`make docs-check` `SYNC` 强制）。
