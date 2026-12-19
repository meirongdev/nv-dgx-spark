# `dsv411214` 实测基准报告（2026-12-19）

> 遵循 [`benchmarks/AGENTS.md`](../AGENTS.md) 与 [`docs/reference/benchmarking.md`](../../docs/reference/benchmarking.md)：全部在 S1 本地打 `http://127.0.0.1:8000`（无 Tailscale 污染），先校验 `/v1/models = DeepSeek-V4.1-Flash-1214`，先跑 2 × 512 tok 暖机再测，报区间与 prompt 类型，全程每 2s 同步采集 S1+S2 `MemAvailable`。

## 测试环境

- **栈**：`STACK=dsv411214`（MiaAI-Lab v1.4.5 `e3571c7a` · `ashhart/TensorFold @ 83b5b7f1` + patches `0001–0110` · `EXL3 1.7.1 mul1 2.92bpw` + 1214 Engram）
- **配置**：`CONTEXT=1048576`、`POOL_TOKENS=1572864`（`1,790 B/tok`，`2.62 GiB/rank`）、`PARALLEL=4`、`EXPERT_TOPP=0.85`、`DRAFTS=1`（DSpark + CopyDrafter）、`VISION_ON_WORKER=1`（S2 `dsv41-vision`）、`LOOP_GUARD=1`
- **硬件与频率**：S1 + S2 双机 GB10（驱动 `580.173.02`，双轨 200G CX7 RoCEv2 MTU 9000），双机对称 2,200 MHz 限频（实测负载 `S1 max=2177 / S2 max=2190 MHz`）
- **原始产物**：[`bench-mia.json`](bench-mia.json) · [`bench-spectrum.json`](bench-spectrum.json) · [`bench-t1.json`](bench-t1.json) · [`bench-mem.log`](bench-mem.log)

## 核心结果与 MiaAI-Lab README 逐项对照

| 测试项 | 测法 / 状态 | MiaAI-Lab README（2,200 MHz） | **本集群实测（S1+S2，warm，localhost）** | 结论 |
|---|---|---:|---:|---|
| **`tools/bench.py` Decode C=1** | `T=0`, 256 tok, thinking off, 3 reps | `55.9 tok/s` | **`48.5–56.5`**（中位 **`54.91`**，`accepted/drafted=0.53`）；`multi x1` **`55.1–57.2`**（中位 **`55.72`**） | 吻合（-0.3% ~ -1.8%，噪声地板内） |
| **`tools/bench.py` Multi C=2** | `T=0`, 256 tok, thinking off, 3 reps | — | 聚合 **`73.0–89.3`**（中位 **`84.28`**），单流 **`42.76 tok/s`** | — |
| **`tools/bench.py` Multi C=4** | `T=0`, 256 tok, thinking off, 3 reps | `119.3 tok/s`（峰 `124.7`） | 聚合 **`123.6–129.6`**（中位 **`125.30`**），单流 **`33.48 tok/s`** | **+5.0% 反超 README 中位及峰值** |
| **Prefill 2K / 8K / 32K** | `tools/bench.py`, 随机 salt 冷 prefill, 3 reps | SparkDash `3,010 / 2,920 / 3,016` | **`2,394 / 2,825 / 2,997 tok/s`**（32K 峰 **`3,017.6`**，TTFT `0.83s / 2.78s / 10.48s`） | 8K/32K 齐平 ~3K tok/s |
| **Needle 8K / 32K / 128K** | `tools/bench.py`, depth `0.6`, 冷 prefill | `3/3 PASS`（`2,621–2,745 tok/s`） | **`3/3 PASS`**：`7,712 tok → 2,772`（`2.78s`）、`30,700 tok → 2,991`（`10.26s`）、`122,617 tok → 2,688 tok/s`（`45.62s`） | 100% 通过，prefill 区间吻合 |
| **800-tok 内容谱（`stream:false`）** | warm, `T=0`, thinking off, 3 reps | Code `86–93` · Structured `131.6` | 散文 **`53.2–55.6`**（中位 `55.5`）· 代码 **`75.5–84.6`**（中位 `83.6`）· 结构化 **`125.9–126.2`**（中位 `126.1`）tok/s | 吻合（`stream:false` 含固定请求开销） |
| **Prose `T=1.0` `top_k=20` thinking ON — C=1** | warm, 512 tok, 3 reps | SparkDash `63.7 tok/s`（TTFT `265 ms`） | **`54.9–59.4`**（中位 **`58.65`**，TTFT **`253 ms`**） | -7.9%（prompt 不同致草稿接受率差异；TTFT 更快） |
| **Prose `T=1.0` `top_k=20` thinking ON — C=4** | warm, 512 tok, 3 reps | SparkDash `130.5 tok/s`（单流 `34.7`） | 聚合 **`115.4–126.8`**（中位 **`118.60`**，单流 `31.3–32.9`） | 峰值逼近 README，差异同上 |

## 复测：spark-attic + 2M KV 池 + docker 29.6.2（同日 10:2x）

当天上午之后做了三项改动：两台装 spark-attic，KV 池 1.97 GiB 放进显示保留区；`POOL_TOKENS` 1.5M → 2M；docker、containerd、toolkit 升级。
复测命令与上午**完全相同**（`tools/bench.py --suite decode,multi --decode-tokens 256 --streams 1,2,4 --reps 3`，S1 localhost，warm：先跑 2 × 512 tok 暖机，`T=0`，thinking off，双机 2,200 MHz）。
注意 256 tok 低于 [`benchmarks/AGENTS.md`](../AGENTS.md) 建议的 500–1400，这里只是为了和上午的数据可比。原始数据：[`bench-mia-pool2m.json`](bench-mia-pool2m.json) · [`bench-mem-pool2m.log`](bench-mem-pool2m.log)

| 测试项 | 上午（1.5M 池） | **复测（spark-attic + 2M 池）** |
|---|---:|---:|
| Decode C=1 | `48.5–56.5`（中位 `54.91`） | `49.8–57.7`（中位 **`56.49`**，`accepted/drafted=0.58`） |
| Multi C=1 | `55.1–57.2`（中位 `55.72`） | `55.3–59.5`（中位 **`59.02`**） |
| Multi C=2 聚合 | `73.0–89.3`（中位 `84.28`） | `81.8–91.6`（中位 **`85.33`**，单流 `43.82`） |
| **Multi C=4 聚合** | `123.6–129.6`（中位 `125.30`，单流 `33.48`） | `116.3–130.9`（中位 **`126.24`**，单流 **`32.52`**） |
| C=4 期间最低可用内存 | S1 `4.28` / S2 `3.80` GiB（含 128K prefill） | S1 **`7.75`** / S2 **`6.50`** GiB（只跑 decode） |

**结论**：每一项的差别都在噪声地板 4.6% 以内（n=3），**没有回退**。KV 池放在显示保留区不影响 decode，和 spark-attic 上游报告的「decode 差别 0.5% 以内」一致。

## 4 并发 thinking 开：`reasoning_effort` high vs max（同日 10:57–11:01）

- **档位实际含义**（`chat_template.jinja` 的 `effort_map`）：`low`/`minimal` = 50，`medium`/`high`/`xhigh` = 75，`max` = 100。
  模板在第一条消息里写一行 `Reasoning Effort: N`，默认是 `high`（75），**只有 `max` 比默认高**。
- **测法**：[`effort_c4.py`](effort_c4.py) 在 S1 本地同时发 4 道不同的推理题（概率、区间合并代码、排座、火车与鸟），用顶层 `reasoning_effort`、`stream:false`、引擎默认采样 T=1.0，`max_tokens=16384`，按 high、max、high、max 交错各跑 2 轮。
  原始数据：[`effort-c4-high-vs-max.json`](effort-c4-high-vs-max.json)。

| 指标（每档 2 轮） | `high`（75） | `max`（100） | 变化 |
|---|---:|---:|---|
| 4 题思考 token 合计 | 3,515 / 3,205 | 6,789 / 4,630 | **平均 +70%** |
| 4 题输出 token 合计（含答案） | 5,190 / 5,101 | 7,903 / 5,813 | 平均 +33%（`max` 思考更长，答案正文反而偏短） |
| 4 题全部答完 | 47 s / 46 s | 67 s / 53 s | **+14% ~ +44%** |
| 聚合吞吐 | 111.3 / 109.9 tok/s | 117.3 / 110.0 tok/s | 不变 |
| 单流 tok/s | 33.6–54.0 | 34.0–50.8 | 不变 |

- 全部 `finish=stop`，0 错误；期间最低可用内存 S1 7.07 / S2 5.76 GiB。
- **结论**：`max` 不影响每 token 的速度，只是想得更多，所以每次回答更慢。这批题慢 14–44%；题越难、本来思考越长，差距越大。
  n=2 且 T=1.0，只能看方向。聚合吞吐比 `tools/bench.py` 的 C=4（约 126）低，因为 4 个请求先后结束，尾段实际并发不到 4。
- **用法提醒**：档位写在第一条消息里，同一个会话中途换档会让整段历史的 prompt cache 失效，下一轮要重新 prefill。所以每个客户端固定一个档位，不要在会话中途切换。

## Computer use：官方分数与本地点击定位冒烟测试（同日 11:2x）

- **官方分数**（[`deepseek-ai/DeepSeek-V4.1-Flash-1214` 模型卡](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1214)）：OSWorld V2.1 离线子集（82 题、不联网）上，1214 = **83.3**、1017 = 74.9、Claude Opus 5.5 = 87.2、GPT 6.2 Sol = 75.5，均由 DeepSeek 自测。
  同表的 MiniMax M4 80.0 和 Kimi K3.1 Pro 79.6 引自各家自己的报告，不是同一子集，不能直接比。
  82 题中每题约占 1.2 分，与 Opus 5.5 的 3.9 分差距约等于 3 题。目前没找到第三方复现。
- **本部署与官方版本的差别**：主干是 2.92 bpw 量化（相对原版 KL `0.01014`，Top-1 一致率 `97.13%`），另有 `EXPERT_TOPP=0.85` 有损专家剪枝；视觉塔是未量化的 BF16。
  单步误差在长任务里会累积，所以本部署的 OSWorld 分数预计低于 83.3，降幅未测。
  每个请求最多 50 张图、40K 视觉 token，长任务需要由 harness 丢弃旧截图。
- **冒烟测试**：[`cua_ground.py`](cua_ground.py) 在 S1 本地生成一张 1280×800 的合成应用截图（[`cua-ground.png`](cua-ground.png)），给 12 个点击任务。模型通过普通 function tool `click(x, y)` 回答，thinking 开（默认 `high`），每次 2 个请求并发。
  原始数据：[`cua-ground.json`](cua-ground.json)。

| 结果 | 数值 |
|---|---|
| 返回合规 tool call | **12/12**，均为像素坐标 |
| 点中目标（容差 4 px） | **10/12**；不加容差为 9/12（Email 点在输入框下方 4 px） |
| 点错的 2 题 | 都点到了**相邻元素**：Undo 点成 Print；「Save Changes」点成 Cancel |
| 每步耗时 | 3.3–5.1 s（思考 80–161 token） |

- **结论**：本部署可以看截图、用 tool call 返回像素坐标，大而孤立的目标基本都能点中。
  主要风险是**同一行里相邻的按钮会点错**，Save Changes 点成 Cancel 这类错误在真实任务中会造成后果。
  这只是 12 题、单次、单张合成截图，没有在同一题目上跑其他模型，**不能**用来和 Opus 5.5 等模型排位。

## 双机内存水位（全程 155 次 2s 采样，含 122.6K prefill + C=4）

- **S1（rank 0 + API）**：`min 4.28 GiB` / `max 5.80 GiB`（约 `3.5%–4.8%`）
- **S2（rank 1 + `dsv41-vision`）**：`min 3.80 GiB` / `max 4.59 GiB`（约 `3.1%–3.8%`）
- 全程 `errors: 0`，双机远高于上游 `memguard` 硬线 `2.0 GiB` 与本仓 `dgx-memwatch` `crit=2%`（`~2.42 GiB`）。
