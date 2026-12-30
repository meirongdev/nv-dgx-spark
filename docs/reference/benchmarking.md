# 吞吐测量方法学（报 tok/s 之前先读）

> Last updated: 2026-12-30
> Status: 生效事实
> 压测脚本索引见 [`benchmarks/README.md`](../../benchmarks/README.md)；局部约束见 [`benchmarks/AGENTS.md`](../../benchmarks/AGENTS.md)。
> **本页前三个陷阱都曾在本仓库文档里产出过错误数字**——"~56 tok/s" 和 "6 路聚合 ~50" 都是测法 artifact，不是真实性能。

## 核心：单个 tok/s 数字没有意义

投机解码（DSpark / MTP / DFlash2）的解码速度 = `steps/s × 每步接受的 token 数`，而**接受率是内容驱动的**。单个 prompt 的 tok/s 描述的是那个 prompt，和描述集群一样多。

同一套配置、同一台服务器（2026-08-05 实测）：**31 tok/s（散文）→ 84 tok/s（数到 300）**，均值 67。

**报数字时必须给区间，说明 prompt 类型，并标注冷（cold）还是热（warm）。**

## 当前基线

- **当前主力 `dsv411214` 实测基线（2026-12-19，warm / 2,200 MHz / S1 localhost）**：[`benchmarks/dsv411214-2026-12-19/`](../../benchmarks/dsv411214-2026-12-19/README.md) —— `tools/bench.py`（`T=0`, 256 tok, thinking off）单流 `48.5–56.5`（中位 `54.9`，`multi x1` `55.7`）、C=2 `84.3`、C=4 聚合 `123.6–129.6`（中位 `125.3`）；800-tok `stream:false` 内容谱：散文 `53.2–55.6` / 代码 `75.5–84.6` / 结构化 `125.9–126.2` tok/s；冷 prefill 2K `2,394` / 8K `2,825` / 32K `2,997`（峰 `3,018`）tok/s；Needle 8K/32K/128K `3/3 PASS`（122.6K `2,688 tok/s`，45.6s）；全程双机 `MemAvailable` 最低 S1 `4.28` / S2 `3.80 GiB`；KV 实测 `1,790 B/tok`（2.62 GiB / 1.5M pool）。
- **回滚栈基线**：[`benchmarks/hibrid48tp2v52-2026-10-22/`](../../benchmarks/hibrid48tp2v52-2026-10-22/README.md) — `run-ab.sh` 在 head 上打 localhost，同权重同晚对比 kit v4.1 与 v5.2（thinking off / on + prefill）。
- 更早基线全部索引于 [`benchmarks/README.md`](../../benchmarks/README.md)。
- ⚠️ **`bench_full.py` 不能直接用于新栈 / GLM**：它写死了已删栈 V4-Flash 的 model 名和 `thinking` kwarg；GLM 是 `chat_template_kwargs.reasoning_effort`（`low`/`high`/`max`，`medium` 拒收、关不掉、CoT 在 `reasoning`），应使用对应栈 harness（如 `benchmarks/glm53-2026-09-19/`）。

**历史参考：V4-Flash 基线**（[`benchmarks/bench-full-2026-08-05/`](../../benchmarks/bench-full-2026-08-05/README.md)，warm / temp 0 / `stream:false` / thinking off；栈已于 2026-09-20 删除，数字不可复现）：

| 轴 | 实测 |
|---|---|
| decode 峰值 / 均值 | 84.3 / 67.2 tok/s |
| 聚合 c1 / c2 / c4 / c6 | 67 / 113 / 143 / 186 tok/s（c6 时每流 33.5） |
| prefill 8K / 32K / 100K | 1760 / 2203 / 2084 tok/s（3 次中位数，±2%） |
| DSpark 接受率 | 75.8%，4.79 tok/step（p0..p4 = .90/.81/.74/.68/.65） |

降级栈 Qwen3.8-27B 对照见 [`stacks/qwen38/runbook-cn.md`](../../stacks/qwen38/runbook-cn.md) §2.2（均值 24.9 tok/s，MTP 2.75 tok/step）—— **稠密 27B 比 MoE A13B 慢 2.7 倍**。

## 五个测量陷阱

### 1. 流式计数会按接受长度低报

投机解码下 vLLM **每个 decode step 最多发一个 SSE chunk**，携带该步接受的全部 token。数 stream delta 测到的是 **steps/s**——同一请求上 ~14 vs ~60，差 4 倍多。

**正确做法**：用 `stream:false`，读 `usage.completion_tokens` 除以墙钟时间（各栈 `test.sh` 同此）；或用服务端 `vllm:generation_tokens_total` 差值除以墙钟时间。

### 2. 冷启动和空闲衰减约 30%

重启后头几个请求——或**空闲约 30 分钟后**——会慢约 30%，且日志无提示（叠加在一次性 Triton JIT 尖峰之上）。短请求清不掉该状态，需**几个 500+ token 的生成**暖机回稳态。**绝不在闲置后立刻压测。**

### 3. 短回复被固定开销压顶

每请求约 0.5 秒固定开销：130 token 的回复无论多可预测都跑不出高 tok/s。用 **500–1400 token** 的生成测量。

### 4. 新 prompt 形状的第一个请求慢约 43%

同时会付一次性主机内存（2026-09-19 GLM 实测：22K prefill 首次 1141 tok/s，warm 1630）。**报数字永远说明冷还是热**；上游性能表均是 warm，拿冷数字对比会得出错误结论（`fndgx` 曾中招，见 [`stacks/fndgx/notes.md`](../../stacks/fndgx/notes.md)）。

### 5. prefill 的主机内存是超线性的

吞吐平坦但主机内存不平坦（GLM：89K ≈ 0.2 GiB，178K ≈ 1.4 GiB）。prefill 阶梯测试必须**在请求进行中**监控 `MemAvailable`，不能只在两档之间看。

## 噪声地板与重启旋钮测法

- **GB10 单次 decode 噪声地板 = 4.6%**（[gb10-tuning.md](gb10-tuning.md) §2）：任何 `n ≤ 3` 的 decode 对比都无法区分噪声，不重启引擎的 A/B 用交错配对。
- **需要重启引擎的旋钮**：范本见 [`benchmarks/mtp-k-sweep-2026-09-03/`](../../benchmarks/mtp-k-sweep-2026-09-03/README.md)（`mtp_arm.py`），无法物理交错时以实测 `tok/step` 为承重判据。
- **在线观察接受率**：`curl -s localhost:8000/metrics | grep spec_decode`，请求前后快照做差（`benchmarks/bench-full-2026-08-05/accept_diff.py`）。
- **要分辨 1% 级的差别**：不比 tok/s，比每轮毫秒数（引擎日志的 `decode / rounds`），并用回归校正每轮草稿数和接受数。`dsv411214` 上单条 128 tok 回复的残差约 0.15 ms（0.5%），几十条就能分辨 0.5%，而且可以不停服交错跑（[`benchmarks/dsv411214-2026-12-30/`](../../benchmarks/dsv411214-2026-12-30/README.md) 的 `ab.py`）。
- **`dsv411214` 的同种子回复不能跨重启配对**：草稿决策一变，同种子的回复就变（开、关草稿 0/8 一致），而改旋钮后重启可能重测草稿成本表。文本不同不代表输出被改坏。
- **`dsv411214` 思考开着时 `temperature=0` 不是贪心**（2026-12-30 起服务端忽略它，按 1.0 采样）。要可复现就关思考，或者固定 `seed` 并在请求里加 `"draft": false`。
- **重启后先等几分钟再测**：`dsv411214` 刚启动两分钟时每轮比稳定后慢约 3–4%。

---

## 已否决：论坛 0731 DSpark 1M NVFP4-KV 配方（2026-08-05）

用该配方自带 harness 做正面对比：**除 100K prefill 外，我们在每个轴上持平或更好，不基于它重建**（逐条数据见 [`benchmarks/bench-full-2026-08-05/README.md`](../../benchmarks/bench-full-2026-08-05/README.md)）：

- **所谓 "NVFP4 KV" 不省内存**：Stage C 的 `nvfp4_ds_mla` 仍保留 DeepSeek 584 字节信封——实测 **7,606 B/tok vs 我们 fp8 的 7,424 B/tok**。
- 宣称的 "B12X ≈ 2×" 是拿其 base image fallback 作分母。
- 采用它意味着锁死在 vLLM 0.21.1 + ~15 个手工维护 overlay 文件。

**留给未来的判据（重评条件见 [ROADMAP.md](../ROADMAP.md)）**：
- **NVFP4 KV 本身仍是观察项**：判断未来新方案只看启动日志里的 **B/tok**——低于 ~6,000 是真的，7,4xx–7,6xx 是填充假货。
- **100K prefill 差距（2639 vs 2084，+27%）**：`--async-scheduling` 在我们侧已默认开启（加 flag 是空操作）；差距可能来自绑定在冻结 runtime 里的 B12X MXFP4 MoE kernel，暂无免费手段追平。
