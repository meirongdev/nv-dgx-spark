# dsv411214 — DeepSeek-V4.1-Flash-1214 TP=2 (TensorFold Zig): operating notes and history

> **为什么**选择此 recipe 与各项参数见 `recipe.yaml`；本文件记录运维要点与实测经过。

## At a glance

- **DeepSeek-V4.1-Flash-1214 TP=2** (`dsv411214`, **primary** since 2026-12-19, S1+S2):
  MiaAI-Lab v1.6.1 (`1035d447`) + 精选上游补丁 `stacks/dsv411214/patches-extra/0136–0162` + CUDA `STREAM_SEARCH`（镜像 `08b9b16b7195`），
  `Mia-AiLab/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw` (EXL3 `mul1`, 2.92 bpw, ~199 GiB) +
  1214 专属 Engram 双表 (~189 GiB 原始 → 按 rank 打包各 ~94 GiB，`io_uring` + `O_DIRECT` + 25 ms NVMe keepalive，`ENGRAM_CACHE=1468000` + `ENGRAM_X8=1` + `PREFETCH_LATE=1`)，
  上游 `ashhart/TensorFold @ 83b5b7f1` + 155 个补丁（`0001–0135` + `0136–0162`）+ CUDA `stream_search.cu`（`3.31–3.50×` 替换 Triton `_stream_rb2`），
  `CONTEXT=1048576`（原生 1M），`POOL_TOKENS=2097152`（2M 共享 FP8 MLA KV 池，`1,790 B/tok`，`3.50 GiB/rank`，其中 1.97 GiB 放在 spark-attic 借出的显示保留区；4 路同时跑时每路最多 512K），
  `PARALLEL=4`（`SESSION_SLOTS=1` + `SESSION_MARKS=1` + `SESSION_REWIND=1` + `SESSION_ASYNC=1` + `SESSION_DISK_FLOOR_GIB=8` + `SESSION_RAM_MIB=768` + 64 GiB NVMe `/sessions`），
  `PF_MOE_FP8=1` + `PF_MOE_BF16_Y=1` + `PF_ROUTER_TC=1` + `GM_AHEAD=1` + `PREFILL_OWE_ALONE=0`，`HEAD_SCREEN=4`（0-ULP 4-bit TC 影子 `lm_head` 筛选），
  `PREPARED_READERS=4` + `ADMIT_READERS=16`（常规冷启 `38.6 s`），`GRAPHS_MAX=48` + `PROGRAMS_MAX=128`，
  `HYBRID_SPARK=1` + `LOOKUP_MIN=3` + `DSPARK_NARROW=0` + `DSPARK_FORCE_W=5` + `MHC_PROJ_MIN_ROWS=2` + `COEF_LATE=1` + `ROCE_CPU=18`（Cortex-X925 超大核）+ `ROCE_BLOCKS=8` + `L2PF_O_NO_IX=1` + `L2PF_PACE_GBPS=210` + `DENSE_PDL=1`，
  `VISION=1` 且 `VISION_ON_WORKER=1` + `VISION_ADAPTIVE_TOKENS=1` + `VISION_EMBED_CACHE_MIB=512`（GPU vision/video sidecar `dsv41-vision` 跑在 S2 `192.168.200.102:18950` 经 200G CX7 通信，空闲 60s 自动卸载），`LOOP_GUARD=1` + `LOOP_GUARD_STOP=0`（close 模式）。
- 同时暴露 OpenAI (`/v1/chat/completions`, `/v1/responses`) 与 Anthropic (`/v1/messages`, 含 `thinking.type: "adaptive"`) 路由，监听 `100.97.87.120:8000`。

## Operating notes

- 上游 recipe 目录位于 S1 `/home/admin/dsv41-1214-recipe/`，本地偏离仅放在 `stacks/dsv411214/local.sh`（同步至 `scripts/local.sh`）。
- 生命周期统一走 `make run/stop/restart/status/logs/test STACK=dsv411214`（省略 `STACK=` 即操作主力栈）。`launch.sh` 会提前注入 `PATH="$HOME/.local/bin:$PATH"` 与 `HF_HUB_OFFLINE=1`（上游 `config.sh` 会还原调用者已有 `PATH`，单靠 `local.sh` 改 `PATH` 不生效）。
- 重建镜像必须先跑 `stacks/dsv411214/build-image-local-git.sh`（经本地 `172.17.0.1:19418` 离线 SHA-256 校验 tarball + 清华 APT/PyPI + 复用既有 `0.17.0` `/opt/zig`），再以 `HF_HUB_OFFLINE=1` 跑上游 `prepare.sh`（`triton-ref-c4646171` 与 `triton-tools-c2ff5c72` 已预置在 S1 `~/.cache/dsv41-tensorfold/`）。
- 节点常驻双层内存保护：上游 `scripts/memguard.sh`（2.0 GiB / 4 s，硬线 1 GiB）+ 本仓 `dgx-memwatch@dsv411214`（warn 3% ≈ 3.63 GiB / crit 2% ≈ 2.42 GiB × 10）。
- ⚠️ 服务运行中绝不向 S1 拷大文件或构建镜像；重启或切栈前确认旧栈 `qwen38-watchdog` 保持禁用状态（`/home/admin/.qwen38-watchdog.disabled-20261219`）。
- ⚠️ **改 `CONTEXT` / `POOL_TOKENS` / `PARALLEL` / `DRAFTS` 或重编镜像会让下次启动重跑 `prepare.sh`**（`prepared_state` 指纹变了）；v1.6.0+ 已支持双 rank 并行枚举 AOT，配置不变时配合 `PREPARED_READERS=4` 常规重启仅 **`38.6 s`**。
- **回滚原版 `v1.6.1`（`84df67098562`）**：S1 原目录备份于 `/home/admin/dsv41-1214-recipe-v161-stock-backup-20261228`，镜像仍保留在双机 Docker 中。
- `local.sh` 要手动同步：先备份 S1 上的 `scripts/local.sh`，再 `scp stacks/dsv411214/local.sh` 过去。`make run` 的 preflight 会比对两边的 sha256，不一致就拒绝启动。

## History

### 2026-12-28 23:25 — 第三轮（第二档）调优：合入 11 个补丁（`0152–0162`）+ CUDA `STREAM_SEARCH` + `ENGRAM_X8`

- **补丁与构建（镜像 `tensorfold-dsv41:dsv41-mul1-tp2-08b9b16b7195`，155 补丁零冲突）**：备份 R2 脚本至 S1 `/home/admin/dsv41-1214-recipe-r2-backup-20261228`，重定基合入 PR `#341`（`0152` `/sessions` 8 GiB 防写满容错、`0153` `router_gemv`/`x3ld_epi` PTX 多 CTA 内存序修复、`0154` 解除 `VISION=1` 下纯文本 `prompt_memo` 被绕过 bug、`0155` `PREFILL_OWE_ALONE=0`）、`#321`（`0156` `PREFETCH_LATE=1`）、`#344`（`0157–0158` `SESSION_ASYNC=1` 异步 NVMe 落盘 + restore 优先）、`#324`（`0159` `GM_AHEAD=1`）、`#325/#349`（`0160–0161` `ENGRAM_X8=1` + SM121 launch 契约）、`#353`（`0162` 长上下文 DSML ASCII 漂移纠偏）与 `#318/#355`（`stacks/dsv411214/stream-search/`，CUDA C++ 替换 Triton `_stream_rb2`）。Ubuntu Bash 5.2 `test_scripts.py` + `test_stream_search.py` `222/222 OK`。
- **离线编译与 `STREAM_SEARCH` GPU 核验**：经 `HF_HUB_OFFLINE=1 ./scripts/prepare.sh` 复用 BuildKit/Zig 缓存一次编译通过并经 200G CX7 同步 S2，AOT `134/134 had, compiled: 0`；GB10 GPU 逐列表核验 `stream_search.cu`：**单 split `0/20,516` 差异（`84.1 → 25.4 ms`，`3.31×`）、多 split `0/90,516` 差异（`644.3 → 184.2 ms`，`3.50×`）**，安装 6 个核并同步至 S2。启动日志确认 `ENGRAM_X8=1` 通过 L1/L14 全部 2–16 行 15 档逐字节自检（`+150 MiB/rank`），Zig 校准 `draft 3.83 → 3.65 ms`、`verify 8 rows 43.0 → 42.6 ms`，加载后双机余量 S1 `9.1` / S2 `9.2 GiB`。
- **冒烟与同口径 A/B 实测（S1 localhost，2,200 MHz，且 homelab LiteLLM 探针已减负为 60s×1 tok 关思考，产物 `/home/admin/bench-t2-20261228/`）**：
  - **`make test` 首次全项通过**：`long prompt` 21,875 tok 降至 **`6.6 s`**（原版 `7.5 s` / R2 `6.9 s`），**`concurrent == solo` 首次达到 `8 of 8 equal`**（`0153` 修掉多 CTA 竞争）。
  - **长上下文冷 Prefill 全面创纪录**：2K `2,588` / **8K `3,068`（峰 `3,197`，`+13.3%` vs 原版）** / **32K `3,488`（峰 `3,490`，TTFT `9.00 s`，`+22.9%` vs 原版 / `+9.6%` vs R2）** / **64K `3,490`（`18.00 s`）** / **128K `3,393 tok/s`（`37.02 s`，较 12-19 基线 `2,688 tok/s` 提速 `+26.2%`）**。
  - **Decode 与并发实测**：`multi x1`（5 reps 中位）**`61.04 tok/s`（峰 `63.3`，`+9.7%` vs R2 / `+4.9%` vs T1）**、`decode` 中位 `59.41`（`59.0–60.9`）、`multi x4` 峰 `133.4`（单流 `34.13`）；并发 54K 冷读（`2,231 tok/s`）与 512 tok 写流（`39.1 tok/s`）平顺并行；`VISION=1` 下 17.9K 121 条消息多轮续接 `5.54 s → 0.26–0.27 s`（99.9% 命中）。
  - **内存水位**：128K + 54K 并发 + C=4 全程 101 次 2s 采样双机完全对称最低 **S1 `7.39` / S2 `7.39 GiB`**（最高 `8.91 GiB`）。

### 2026-12-28 22:12 — 零重建微调：`L2PF_PACE_GBPS=210` + `VISION_EMBED_CACHE_MIB=512`

- **做法**：在 `local.sh` 新增 `L2PF_PACE_GBPS=210`（默认 `150`，PR `#350`）与 `VISION_EMBED_CACHE_MIB=512`（默认 `0`），不改 `prepared_state`；S1 旧版备份于 `scripts/local.sh.bak-20261228-pre-t1`。`make restart` 约 60 s 完成（含 21.6 s 首次新速率校准，后续重启仍 38.6 s），加载后 S1 `8.12 GiB`。
- **同口径 A/B 实测（对比 `bench-r2-20261228`，产物 `/home/admin/bench-t1-20261228/`）**：
  - `tools/bench.py`（5 reps）：`decode` 中位 **`56.77 → 59.84 tok/s`（`+5.4%`，区间 `57.9–63.2`，accepted/drafted `0.53 → 0.56`）**、`multi x1` **`55.62 → 58.18 tok/s`（`+4.6%`，峰 `61.4`）**、`multi x2` 峰 **`99.1 tok/s`**（中位 `93.01`，`-1.4%`）、`multi x4` 中位 `128.78`（峰 `133.9`，压测期间每 30 s 有 LiteLLM 双并发探针撞车）。
  - 冷 prefill（3 reps）：32K 中位 **`3,182.4 → 3,288.9 tok/s`（`+3.3%`，峰 `3,300.0`，TTFT `9.87 → 9.54 s`）**；8K `2,949`（持平）；2K `2,477`（第 3 轮撞探针）。
  - `VISION_EMBED_CACHE_MIB=512`：同图换问第二次调用由 `2.342 s` 降至 **`0.403 s`（`5.8×`）**，S2 `dsv41-vision` 日志确认 `1882 ms → 0 ms (cached)`。
  - 压测全程 67 次 2s 采样最低 **S1 `7.88` / S2 `9.15 GiB`**。

### 2026-12-28 16:06 — 第二轮深度调优：合入 10 个上游核心补丁（`0136–0151`）+ `C=1` 满宽草稿 / Cortex-X925 绑核

- **补丁与脚本集成（镜像 `tensorfold-dsv41:dsv41-mul1-tp2-7e64c7472ac5`）**：在停栈后备份原 `v1.6.1` 至 S1 `/home/admin/dsv41-1214-recipe-v161-stock-backup-20261228`，将上游待合入 PR `#361`（`0136` `HEAD_SCREEN=4` 0-ULP 4-bit TC 影子 `lm_head`）、`#362`（`0137` `k2=12` 8-warp split-K）、`#316`（`0138` `SESSION_REWIND=1`）、`#327`（`0144–0145` `PREPARED_READERS=4` / `ADMIT_READERS=16`）、`#331`（`0146–0147` 长对话分段分词 memo）、`#334`（`0148` `top_k` 预跑草稿保留）、`#338`（`0150` `JsonCopy` 转义代码拷贝草稿）、`#339`（`0151` `lin2` 17–64 行扩展）重定基收存于 `stacks/dsv411214/patches-extra/`，合入 PR `#316/#327/#356/#361` 脚本转发（Ubuntu Bash 5.2 `test_scripts.py` `208/208 OK`）；经 `lscpu -e` 确认 GB10 CPU `5–9` / `15–19` 为 `3.9 GHz` Cortex-X925 超大核，在 `local.sh` 启用 `ROCE_CPU=18`、`ROCE_BLOCKS=8`、`DSPARK_NARROW=0`、`DSPARK_FORCE_W=5`、`MHC_PROJ_MIN_ROWS=2`、`COEF_LATE=1`、`L2PF_O_NO_IX=1`、`DENSE_PDL=1`；原启用的 `LOOP_GUARD_STOP=1` 因线上 ZeroCode 收到 `content_filter + reasoning_loop` 会整任务报错，已于 `21:45` 改为 `LOOP_GUARD_STOP=0`（保留 `LOOP_GUARD=1` close 模式，强制闭合思考块后继续输出）。
- **构建与冷启耗时**：全程命中 S1 本地 BuildKit 缓存构建完成并经 200G CX7 同步 S2，AOT 核验 `134/134 had, compiled: 0`；带首次 Zig 校准重启仅 `64.1 s`，21:46 命中校准缓存的常规重启实测 **100.2 GiB 读盘 `8.42 s`（vs 旧 `91.7 s`，`10.9×`），整机加载仅 `38.6 s`**。
- **验收与同口径 A/B 实测（S1 localhost，warm，2,200 MHz，原始产物 `/home/admin/bench-r2-20261228/`）**：
  - `make test` 身份、思考、`/v1/responses` 全 7 档、`/v1/messages`、RoCE（352 tok 发 253 MB）及 `validate.py`（S2 图像、21.8K 长上下文 `6.9 s`）通过（`concurrent==solo` `5/8` 属 `EXPERT_TOPP=0.85` 既有浮点漂移）；日志确认 `HEAD_SCREEN=4`、`SESSION_MARKS`、`SESSION_REWIND` 均加载。
  - **专项同探针 A/B**：`JsonCopy`（1,200 tok JSON 转义代码，3 reps）中位 **`115.8 → 141.8 tok/s`（`+22.5%`，区间 `133.7–143.4`）**；`T=1.0 top_k=20` 思考开（512 tok，3 reps）中位 **`51.9 → 58.1 tok/s`（`+11.8%`，区间 `57.7–59.2`）**。
  - **`SESSION_REWIND=1` 实测（90.6K 提示）**：冷读 `29.89 s`（`cached=0`）→ 重复 `0.23 s`（`90,592`）→ **90% 处编辑 `4.94 s`（复用 `81,664 tok`，`6.0×` 提速）** → 50% 处编辑 `16.82 s`（复用 `45,312 tok`）。
  - **`tools/bench.py` 并发与冷 Prefill**：`multi C=2`（5 reps）中位 **`85.68 → 94.37 tok/s`（`+10.1%`，峰 `96.7`）**；`multi C=4` 中位 **`132.09 tok/s`（峰 `136.7`，集群新纪录）**；冷 prefill 2K `2,586`（`+20.8%` vs 未调优）/ 8K `2,958`（`+9.3%`）/ 32K `3,182`（峰 `3,310`，`+12.1%`）tok/s。
  - **内存与 5h 生产稳态**：压测全程 112 次采样最低 S1 `7.68` / S2 `8.00 GiB`；上线后 5h 真实流量 Prometheus 统计单流解码由调优前 `67.7` 升至 **`84.7 tok/s`**、未命中 prefill `866 → 1,043 tok/s`、token 加权缓存命中 **`93%`**、排队占比 `21% → 15%`，最低 `MemAvailable` S1 `6.29` / S2 `6.11 GiB`，`fleet-doctor.py` 全绿。

### 2026-12-28 13:51 — 对齐 `v1.6.1` + 零重建缓存/FP8 MoE Prefill 调优 + 清理 200 GiB 旧 prepared 缓存

- **背景与线上诊断**：双机于 12-27 20:18 升至 `MiaAI-Lab v1.6.1`（镜像 `tensorfold-dsv41:dsv41-mul1-tp2-84df67098562`，含 `v1.5.0` RoCE `ext-verbs/TD` 924B inline、`v1.5.2` 内存回收默认项与 patches `0001–0135`）。17h 真实流量（246 个真实请求、17.4 万生成 token）Prometheus 单流解码 `67.7 tok/s`、最低 `MemAvailable` 升至 **S1 `7.09` / S2 `6.96 GiB`**（`0` 超时、`0` stale），但 **60% 未命中计算来自「已有会话续接重算 ≥16K」**。
- **元数据与磁盘清理**：对齐 `stack.env`/`recipe.yaml` 至 `v1.6.1`，重装 `dgx-memwatch@dsv411214` 并读回新横幅；删掉双机 12-19 残留的 `v1.4.5` `/prepared` 目录（S1 `677d2e47…`、S2 `b9f15847…`，共释放 **~200 GiB**）；机器 B（`mbpm5.local`）Qwen Code 直连 DGX 端点改为 `:8001` 缓冲入口并实发验证通过（`'MBPM5-8001-\nOK'`，`10 tok`）。
- **零重建调优（`local.sh`，不改 `prepared_state`）**：开启 `SESSION_MARKS=1`、`SESSION_RAM_MIB=768`、`ENGRAM_CACHE=1468000`、`GRAPHS_MAX=48`、`PROGRAMS_MAX=128`、`PF_MOE_FP8=1`、`PF_MOE_BF16_Y=1`、`PF_ROUTER_TC=1`、`VISION_ADAPTIVE_TOKENS=1`、`HYBRID_SPARK=1`、`LOOKUP_MIN=3`（旧版备份为 `scripts/local.sh.bak-20261228-pre-tune`）。
- **重启与 A/B 实测（S1 localhost，warm，2,200 MHz）**：
  - 读 `/prepared` 缓存启动仅 **`144.5 s`**（总停机约 2.4 min），加载后 **S1 `10.0` / S2 `10.3 GiB`**（最坏服务点 `8.16 GiB`）。
  - `make test` 身份、思考、`/v1/responses` 全 7 档、`/v1/messages`、RoCE（326 tok 发 218 MB）及 `validate.py`（含 S2 图像、21.8K 长上下文 `7.5 s → 6.9 s`）通过（`concurrent==solo` 仍为既有 `6/8`）。
  - **`tools/bench.py --compare` 冷 prefill 中位**：2K `2,140.7 → 2,674.8 tok/s`（**`+24.9%`**）、8K `2,706.9 → 2,939.5 tok/s`（**`+8.6%`**）、32K `2,838.8 → 3,281.1 tok/s`（**`+15.6%`**，峰 `3,286.4`，TTFT `11.07 → 9.57 s`）。
  - **`tools/bench.py --compare` decode/multi**：`multi x1` `57.0–61.2`（中位 `58.89 tok/s`，`+1.1%`）、`multi x2` `79.4–92.3`（中位 `85.68`）、`multi x4` 聚合中位 `127.18 → 131.73 tok/s`（**`+3.6%`**，峰 **`135.0`**，单流 `32.9 → 34.8`）；全程 47 次 2s 采样最低 **S1 `8.80` / S2 `8.16 GiB`**，`fleet-doctor.py` 全绿。

### 2026-12-19 19:20 — S1 加 nginx 缓冲入口 `:8001`（栈不停服）

- **起因**：机器 B（`mbpm5.local`）上 codex 默认直连 `:8000`，长会话随机 400 `incomplete request body`。查上游源码：TensorFold 读请求体总时限写死为 `30 s + size/64 KiB/s`（`http_deadline.zig`，无旗标）；Mac → S1 走 DERP(hkg)（S1 硬 NAT），上传常只有 8–120 KB/s。
- **复现**：S1 本机 600 KB 体 `--limit-rate 10k` 直连 `:8000` → 40.0 s 回 400，只收到 410 KB。
- **做法**：`make ingress-install` 装 `nginx` 1.24（apt 干跑只新装 `nginx` + `nginx-common`，零升级），配置由 `scripts/ingress-buffer.sh` 从注册表渲染；收完整个请求体再转 `127.0.0.1:8000`，响应不缓冲。nginx 3 个进程 RSS 共约 16 MiB。
- **验收**：同一 600 KB @ 10 KB/s 经 `:8001` 58.6 s 后 200、生成 `'INGRESS-OK'`（6 tok）；Mac 经 DERP 450 KB @ 8 KB/s 55.0 s 后 200、生成 `'DERP-OK'`（5 tok）；`/v1/responses` 流式经入口 74 个 delta 逐块到达（首 token 0.33 s）；经入口取消请求 → `403 loopback_only`（直连 → 404），本机管理权限没有外泄。
- **待跟进**：客户端端点在 homelab 仓库（codex `DGX_DIRECT`、LiteLLM `api_base`）改到 `:8001`，见 [ROADMAP #5](../../docs/ROADMAP.md)。

### 2026-12-19 10:10 — 两台只升 docker / containerd / nvidia-container-toolkit

- 只升 9 个包：`docker-ce`、`docker-ce-cli`、`containerd.io`、buildx、compose 插件，以及 `nvidia-container-toolkit`（含 base 和 `libnvidia-container*`）。
  `apt-get -s` 干跑确认每台恰好 9 个，不删包、不新装，也不涉及驱动、NCCL 或 NM；在栈运行时先 `--download-only` 下好（84.6 MB，几秒）。
  10:10:23 `make stop` 后两台在 tmux 里 `--force-confold` 安装，都是 `EXIT=0`。日志在 `/home/admin/docker-upgrade-20261219.log`。
- **结果**：两台都是 docker 29.6.2、containerd 2.2.5、toolkit 1.20.3（原来 S1 toolkit 1.20.0、S2 1.19.1，不一致）。S2 的 toolkit 从 1.19 升上来，旧版 `/etc/systemd/system/nvidia-cdi-refresh.*` 被当作过时 conffile 删掉，改用包自带的单元，状态是 enabled/active。
  GPU 容器测试 `nvidia-smi -L` 能看到 GB10；`spark-dashboard` 和 `node-exporter` 靠 `unless-stopped` 自动起来了。S1 的 `dockerd` RSS 349 → 101 MiB。
- 配置没变，所以启动没有重跑 `prepare.sh`（日志里是 `Ready: … and assets`）。**停机 7.8 min**（10:10:23 → 10:18:13，加载 335.8 s）。
  引擎记账：最坏服务点 5.89 → 6.28 GiB，加载完 S1 7.89 → 8.28 GiB。恢复后 S1 8.00 / S2 6.77 GiB，看门狗读数 6.56% / 5.56%；两台 spark-attic 都借出 2044 MiB，实际生成 21 tok，正常。

### 2026-12-19 09:42–10:08 — KV 池 1.5M → 2M

- `local.sh` 改为 `POOL_TOKENS=2097152`；S1 上的旧版本备份为 `scripts/local.sh.bak-20261219-pool1.5M`。
- **停机 26.6 min**（09:42:17 → 10:08:53）：配置指纹变了，启动时重跑 `prepare.sh`，两个 rank 依次重新枚举 Triton AOT 需求约 20 min（`compiled: 0`），加载 354.7 s。
- **引擎记账**：池 3.50 GiB，其中 1.97 GiB 在显示保留区，留在内存里的是 1.53 GiB（1.5M 时 0.86 GiB）。最坏服务点 5.89 GiB（1.5M 时 6.48；装 spark-attic 前 3.75）。
  加载完可用内存 S1 7.8 / S2 6.8 GiB（1.5M + spark-attic 时 8.3 / 7.4）。实际生成正常。
- **同一时段（09:41，栈不停服）的宿主清理**：删掉 S1 `/dev/shm` 里没人用的 `psm_*`（184 MiB）；两台 `disable --now` `multipathd`（含 socket，没有 multipath 设备）和 `fwupd-refresh.timer`，停 `fwupd`（`fwupdmgr` 时按需拉起）；
  S2 的 admin 用户和 S1 一样 mask pipewire 一组服务。实测 S1 +0.16、S2 +0.04 GiB。日志 `~/mem-cleanup-20261219.log`。

### 2026-12-19 09:27–09:35 — 两台装 spark-attic，KV 池借用显示保留区

- **做法**（通用部分见 [gb10-tuning.md §5.1](../../docs/reference/gb10-tuning.md#51-显示保留区借给-cudaspark-attic)）：发行版 0.1.9 没有驱动 `580.173.02` 的 shim，在 Mac 上用 zig 0.17.0 自编（`sha256 239899a3…`），先停栈再在两台 `install.sh --from /root/spark-attic`（`ATTIC_MODES=heap`）。heap 模式验证通过，`attic.service` 已 enabled；安装日志在 `/home/admin/spark-attic-install-20261219.log`。
- **停机**：09:27:54 `make stop` → 09:35:35 恢复服务，约 7.7 min（加载 336 s，首次是 567.8 s）。
- **效果**（拿引擎自己的启动记账和上次启动比）：rank 0 的 KV 池有 1.77 GiB 进了保留区，留在内存里的只剩 0.86 GiB（原来 2.62 GiB）。加载完可用内存 S1 **5.75 → 8.48 GiB**、S2 **5.4 → 7.4 GiB**，最坏服务点 3.75 → 6.48 GiB。
  恢复服务后看门狗读数 S1 6.71%、S2 6.00%（之前 3.58% / 2.60%）。两台 `lent_mib=2044`、`clients=1`；实际生成一次 52 tok，正常。
- **注意**：之前稳态比刚加载完低 1.5–2 GiB（缓存逐渐长大），过几小时要再看一次实际余量。`SPARK_ATTIC=auto` 下 atticd 不可用时会静默改用普通内存，所以换驱动、重装系统后要检查启动日志里有没有 `borrowing`。

### 2026-12-19 09:18 — S1 去桌面（与 S2 一样无头）

- **做了什么**（S1 脚本 `/home/admin/s1-headless-20261219.sh`，日志 `/home/admin/s1-headless-20261219.log`，栈不停服）：
  `systemctl set-default multi-user.target`；停 `gdm`（登录界面 + Xorg + gnome-shell + gsd-*，GPU 进程表只剩 `tensorfold-dsv41`）；
  `disable --now` `xrdp` / `xrdp-sesman` / `gnome-remote-desktop`；`snap stop --disable cups`；停 `colord`、`accounts-daemon`；
  admin 用户（linger）`systemctl --user mask --now` pipewire / pipewire-pulse（含 socket）/ wireplumber / filter-chain / snapd-desktop-integration，停 xdg 门户。
- **没动**：xray（cron `@reboot` 拉起）与 privoxy、`ac-guard`、`dgx-dashboard`（挂在 `default.target.wants`，换默认目标后开机照常起）、avahi（仅 4 MiB）、fwupd、multipathd、dockerd（358 MiB，重启要停栈）。
- **效果**：空闲时 `MemAvailable` **4.12 → 4.35 GiB（+0.23 GiB）**，远低于按 RSS 估的 ~1 GiB（桌面进程 RSS 大多是共享库页，按进程重复计数）。
  之后实发生成 59 tok 正常，`/v1/models` = `DeepSeek-V4.1-Flash-1214`，`dgx-memwatch@dsv411214` active。
- **回滚**：`sudo systemctl set-default graphical.target && sudo systemctl enable --now xrdp xrdp-sesman gnome-remote-desktop && sudo systemctl start gdm && sudo snap start --enable cups`；
  `systemctl --user unmask pipewire.socket pipewire-pulse.socket pipewire.service pipewire-pulse.service wireplumber.service filter-chain.service snap.snapd-desktop-integration.snapd-desktop-integration.service`。

### 2026-12-19 — 从线上 `qwen3.8-flash-next-tp2` (kit v5.4) 切换至 `dsv411214`

- **下载与校验**：在 S2 用 `fast-fetch.py`（`POSIX_FADV_DONTNEED`）经 ModelScope 直连下载 EXL3 2.92bpw（46/46 LFS + 20 小文件，199 GiB）与 1214 Engram 分片 47/48（190 GiB），逐片对齐 HF SHA-256（`weights-manifest.json`）；停旧栈后经 200G CX7 同步到 S1（EXL3 97s / Engram 229s，零差异校验通过）。
- **构建与准备**：先停线上 `qwen38-flash-next-cluster`（v5.4）并禁用 `qwen38-watchdog` + 重启双机 `polkit`（释放至 S1/S2 各 117 GiB 可用）；在 S1 用离线 tarball 构建 `tensorfold-dsv41:dsv41-mul1-tp2-b8fada8cbca9`（`tf.hash=b8fada8cbca9`，109 个 patch 零冲突），`prepare.sh` 完成镜像同步 S2、双 rank Engram 打包回读验零差异（`200004 rows, 0 differ`）、1M `rope.bin` 与 134 组 `sm_121` Triton AOT cubin 编译。
- **切流与内存**：`make switch TO=dsv411214` + `make run` 首次启动耗时 **567.8s**（含权重加载 333s、写盘 `prepared` 缓存 81s、Zig 校准 22.4s）。`VISION_ON_WORKER=1` 使双机加载后余量对称：**S1 `5.3–6.0 GiB` / S2 `5.4 GiB`**；后续 128K prefill + C=4 全程 155 次 2s 采样最低点 **S1 `4.28 GiB` / S2 `3.80 GiB`**。`dgx-memwatch@dsv411214` 已上线（阈值调为 `warn 3% / crit 2% × 10`）。
- **验收与实测**：
  - `make test STACK=dsv411214`：`/v1/models`、thinking 开关与 `reasoning_content` 负验证、`/v1/responses` 7 档 effort 全 200、`/v1/messages` (`disabled`+`adaptive`) 全 200、RoCE `rocep1s0f0` 360 tok 发送 `256 MB`、上游 `tools/validate.py`（text/thinking/tool call & round-trip/S2 图像/21.8K 长上下文 `7.5s`）均通过；容器内 PyAV 视频测试通过（`'Red at first, blue later.'`）；仅 `validate.py` `concurrent==solo` 逐字节比对 6/8 一致（`EXPERT_TOPP=0.85` 批量浮点舍入）。
  - `make clock-cap-verify`：300 tok 实测双机对称锁频（`head max=2177 mean=2169`，`peer max=2190 mean=2179`）。
  - 完整吞吐与 128K Needle 基准见 [`benchmarks/dsv411214-2026-12-19/README.md`](../../benchmarks/dsv411214-2026-12-19/README.md)（与 MiaAI-Lab README 高度吻合，`tools/bench.py` C=4 聚合中位 `125.3 tok/s` 反超 README `119.3`，Needle 8K/32K/128K 3/3 全过）。
  - **机器 B（`mbpm5.local`）客户端**：`qwen-model-switch.sh` 已切至 `DeepSeek-V4.1-Flash-1214`（ctx `1048576`）并已向 `~/.qwen/settings.json` 的 `modelProviders.openai` 补齐条目（切换前已备份为 `~/.qwen/settings.json.bak-20261219-pre-dsv411214`）；实发请求验证返回 `'DGX-1214-OK'`（`8 tok`）。机器 A 与 homelab LiteLLM 路由待按需跟进。
