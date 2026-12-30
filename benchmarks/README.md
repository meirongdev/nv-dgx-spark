# Benchmarks

> 带日期的压测脚本与实测报告。**引用任何 tok/s 数字或新增压测前，必先读 [AGENTS.md](AGENTS.md) 与 [docs/reference/benchmarking.md](../docs/reference/benchmarking.md)。**
> 本表由 `scripts/check-docs.py` `SYNC` 自动对账，新增压测目录须同步登记。

> ✅ 当前主力栈 `dsv411214` 已有本集群完整实测基准报告（[`dsv411214-2026-12-19`](dsv411214-2026-12-19/README.md)）；旧 1017 栈 `dsv41` 线上流量调优基线见 [`stacks/dsv41/tuning-cn.md`](../stacks/dsv41/tuning-cn.md)。

| 目录 | 日期 | 目标栈 | 主题与核心结论 |
|---|---|---|---|
| [dsv411214-rebuild-2026-12-30](dsv411214-rebuild-2026-12-30/README.md) | 2026-12-30 | `dsv411214` | 重建镜像前后：折叠历史循环后下一轮再循环 8/24 → 0/24；每轮解码 −0.5% ~ −0.8%、冷 prompt −0.3% ~ +1.2%；贪心回复 8/8 相同；含生产日志循环统计 `loops.py` |
| [dsv411214-2026-12-30](dsv411214-2026-12-30/README.md) | 2026-12-30 | `dsv411214` | 不停服 A/B：移核每轮 −0.15 ms（−0.45%，p=0.0004）；重启前后 `L2PF_X_MB` 16 → 9 每轮约 −0.5 ms，净 tok/s 测不出；同种子回复随草稿决策变化 |
| [dsv411214-2026-12-19](dsv411214-2026-12-19/README.md) | 2026-12-19 | `dsv411214` | **当前主力实测基线**：`tools/bench.py` C=1 54.9 / C=4 125.3 tok/s、32K prefill 2,997 tok/s、Needle 8K/32K/128K 3/3 全过 |
| [hibrid48tp2v52-2026-10-22](hibrid48tp2v52-2026-10-22/README.md) | 2026-10-22 | `hibrid48tp2` vs `hibrid48tp2v52` | kit v4.1 vs v5.2 同权重 A/B，开 thinking 单流 +14–15%、c64 601→753 tok/s |
| [hibrid48tp2-2026-09-30](hibrid48tp2-2026-09-30/README.md) | 2026-09-30 | `hibrid48tp2` / `hibrid48` / `qwen38un` | 同测法三栈对照：TP=2 单流快 1.37×/2.35×，c64 达 562 tok/s（含 Tailscale prefill 污染反例） |
| [ab-radixark-vs-hibrid48-2026-09-28](ab-radixark-vs-hibrid48-2026-09-28/README.md) | 2026-09-28 | `fndgx` vs `hibrid48` | S2 单机同模型 A/B：hibrid48 快 1.27–1.41×、四件套质量无回退（±1 题/200） |
| [hibrid48-2026-09-28-concurrency](hibrid48-2026-09-28-concurrency/) | 2026-09-28 | `hibrid48` | S2 单机并发梯子原始脚本与日志（c16 189.7、峰值 c24 200.1 tok/s） |
| [fndgx-2026-09-20](fndgx-2026-09-20/README.md) | 2026-09-20 | `fndgx`（已退役） | S2 单机 PLE-mmap 基准（含 2,200 MHz 限频 vs 解锁双列对照） |
| [fndgx-seqs-2026-09-20](fndgx-seqs-2026-09-20/README.md) | 2026-09-20 | `fndgx`（已退役） | `SEQS=32` 实验：c8 及以下无收益，否决退回 8 |
| [qwen38un-2026-09-19](qwen38un-2026-09-19/README.md) | 2026-09-19 | `qwen38un` | S1 单机 SGLang + DFlash2 基线：c12 聚合 472.7 tok/s，单流代码 45.4 tok/s |
| [glm53-2026-09-19](glm53-2026-09-19/README.md) | 2026-09-19 | `glm53` | GLM-5.3-Flash EXL3 双机基线：吞吐达标，瓶颈在主机内存（实测冷 prompt 上限 180–220K） |
| [bench-full-qwen38fn-2026-09-03](bench-full-qwen38fn-2026-09-03/README.md) | 2026-09-03 | `qwen38fn`（已删） | 换栈速度闸门：对比 V4-Flash 均值 -12.8%，代码任务打平、并发与 prefill 更强 |
| [mtp-k-sweep-2026-09-03](mtp-k-sweep-2026-09-03/README.md) | 2026-09-03 | `qwen38fn`（已删） | MTP k 扫描范本（重启旋钮用 `tok/step` 判据）：k=4 快 +12.2%，k≥5 启动崩 |
| [bench-full-2026-08-05](bench-full-2026-08-05/README.md) | 2026-08-05 | `v4flash`（已删） | V4-Flash 全轴基线 + 否决论坛 0731 NVFP4-KV 配方（`bench_full.py` 勿直接复用于新栈） |
| [aider-polyglot-deepseek-v4-flash-2026-08-01](aider-polyglot-deepseek-v4-flash-2026-08-01/README.md) | 2026-08-01 | `v4flash`（已删） | aider-polyglot Python 34 题：diff 格式行号错，改 whole 达 82–88%；含 `build_noproxy.sh` |
