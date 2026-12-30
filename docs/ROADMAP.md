# DGX Spark Roadmap

> Last updated: 2026-12-30
> 本文只回答两件事：**还剩什么没做**，和**为什么不做 / 何时重评**。已完成记录见 [CHANGELOG.md](CHANGELOG.md)。
> **实施细节不写在这里**（R8 强制表格行 ≤ 300 字符）：每条只写现状、卡点与下一步，展开看链接文档。

## 开放项

> ⚠️ **编号是稳定标识，不是序号**：关闭项留空号，不重编或复用。

| # | 项目 | 说明 |
|---|---|---|
| 1 | **`dsv411214` 质量评测（aider-polyglot）** | `dsv411214` 吞吐与 128K Needle 基准已于 2026-12-19 实测补齐（[基准](../benchmarks/dsv411214-2026-12-19/README.md)）；自 V4-Flash（82.4%）后再无 aider-polyglot 编码质量跑分，待补测 |
| 2 | **`dsv411214` 长稳态观测与后续可选升级** | 12-30 重建镜像合入 7 个上游 PR，每轮只再快 0.5–0.8%，参数侧基本挖完。下次重建时评估 #368（移核的引擎内版本）、#372（DSML 工具解析），并调高 Dockerfile 的 `zig build -j4` 缩短停机；#380 与 ArcFlash v1.6.1 只作独立试验（[notes](../stacks/dsv411214/notes.md)） |
| 3 | **S2 供电故障定位与电源侧自愈** | S2 分别于 08-15、11-15（13h 内两次）带载硬断电，无 BMC/WoL；已重装双机 2,200 MHz 限频。待办：对调 S1/S2 适配器确认故障归属；评估智能插座/PDU + BIOS always-on（[复盘](records/2026-08-15-s2-power-loss.md)） |
| 5 | **客户端与 homelab LiteLLM 对齐 `dsv411214` 并改走 `:8001`** | 机器 B Qwen Code 与 homelab LiteLLM 已走 `:8001`；机器 A 待同步，homelab `llm_clients.py` 的 `DGX_DIRECT` 须确认 `:8001`，否则长会话 400（[gotchas #11](reference/gotchas.md)） |
| 6 | **重部署 `node_exporter` 补盘指标** | `playbooks/node-exporter-deploy.yml` 已含 `--path.rootfs=/host`，线上容器尚未重跑致 homelab 缺 `node_filesystem_size_bytes`。动作：停服务窗口或确认无影响后跑 `make node-exporter-deploy` |
| 7 | **清理已删旧栈残留镜像（~100 GB）** | `vllm-qwen38fn:latest` 与 `vllm-node-dsv4:*` 仍留在节点 Docker 中；磁盘紧时优先删，但注意它们是最后副本（[k3s-orchestrator-retired.md](decisions/k3s-orchestrator-retired.md)） |
| 8 | **`scripts/mem-floor.sh` 去硬编码** | 脚本仍写死已删栈名 `MODEL=qwen38-flash-next`；下次调内存旋钮前改为从 `stacks/PRIMARY` 读取或接收参数（[scripts/README.md](../scripts/README.md)） |
| 9 | **DGX OS 7.5 → 7.6（内核 7.0 / 驱动 580.196.07，约 540 个包）** | 不为性能（引擎 CUDA/NCCL 在镜像里），为安全修复。要重启而且没有 BMC，等有人在机房再做；必须带 `kho=off`，装完重新验证 spark-attic，顺便对齐宿主 `libnccl2`（[SOP](runbooks/host-maintenance.md)） |
| 10 | **Mac/homelab → S1 打通 Tailscale 直连** | S1 是硬 NAT（`MappingVariesByDestIP: true`、无 PortMapping、无 IPv6），远端常年走 DERP(hkg)，上传 8–120 KB/s。`:8001` 已兜住 400，提速需实验室网络给 S1 开 IPv6 或转发 UDP 41641 |
| 11 | **客户端改写历史导致整段重算** | 35 h 日志里 966 次前缀断点占 prefill 时间 54%；全消掉可省 11.8% 请求时间（客户端能避免的约 7–11%），TTFT p90 6.0 → 2.3 s。来自 `10.99.0.3` = cnlink 设备「1号主机」，约每 8 轮改一次旧消息（推断是裁剪工具结果）；上下文 30K–250K 每轮解码耗时不变，裁剪不提速。下一步：请该机使用者关掉裁剪或调高上下文上限（[notes](../stacks/dsv411214/notes.md)） |
| 12 | **长会话里思考段连续循环：核对服务端修复的实际效果** | 12-30 起历史里的循环只进 prompt 一次，合成对话再循环 8/24 → 0/24。下一步：攒 2–3 天生产日志跑 `loops.py`，对比基线（10.4% 请求触发，循环后 78.5% 再循环，正常轮后 2.3%）；仍高再调低触发阈值 1,024 token（[notes](../stacks/dsv411214/notes.md)） |
| 13 | **自动恢复的真崩溃演练** | `dgx-recover@dsv411214` 已装，判断规则有回归，但还没经过一次真崩溃或真重启。下一步：挑空闲时段杀掉一个 rank 演练一次（预计中断约 3 分钟）；下次重启机器时顺便看它能不能自己起来（[规则](reference/auto-mitigation.md)） |

### 已知问题（不阻塞，长期留意）

- **Docker 形态缺「零进展 liveness 探针」**：k3s 卸载后，僵死 TP 组不再自动重启，需靠真实生成超时暴露；`dgx-recover@` 只管容器退出，不管卡死（[gotchas.md](reference/gotchas.md) #1）。
- **`qwen38un` 无独立 runbook**：仅有 `recipe.yaml` + `notes.md`，从零复现成本高于 `qwen38` / `fndgx`。

---

## 不做 / 已否决

| 项目 | 结论 |
|---|---|
| k3s + Cilium 编排层 | 2026-09-20 彻底卸载回归纯 Docker：维护成本高于收益，且 Cilium tcx BPF 曾挂死 `tailscale0`（[决策](decisions/k3s-orchestrator-retired.md)） |
| Cilium ClusterMesh 对接 homelab | 2026-08-13 否决：两台 Spark 是外部 tailnet 共享节点，不携带 subnet route（详见 homelab `docs/decisions/dgx-clustermesh-not-adopted.md`） |
| 容器 cgroup 内存上限 | 2026-08-15 否决：实测 GB10 ~100 GB 统一内存绕过 pod/container cgroup，设高空转、设低误杀（[auto-mitigation.md](reference/auto-mitigation.md)） |
| 论坛 0731 DSpark 1M NVFP4-KV 配方 | 2026-08-05 否决：实测 7,606 vs 7,424 B/tok 不省内存，且锁死旧 vLLM + 15 个手工 overlay（[benchmarking.md](reference/benchmarking.md)） |
| 第二根 QSFP 线 / CX7 双轨提速 | 实测 +0.17% 零收益；TP=2 交换峰值 7.3 Gb/s（~6% x4），受延迟限制非带宽限制（[gb10-tuning.md](reference/gb10-tuning.md)） |
| `dsv41` T3 1 GiB prompt cache | 2026-11-17 撤回：常态压低 S1 余量 ~0.5 GiB，成为 11-17 误停诱因之一（[tuning-cn.md](../stacks/dsv41/tuning-cn.md)） |
| `dsv41` T5 强制禁用客户端 `effort=max` | 2026-11-16 用户否决：由客户端自行选择思考档位（[tuning-cn.md](../stacks/dsv41/tuning-cn.md)） |
| 刷 ConnectX-7 固件 / 开 swap / 开 `irqbalance` | 均已实测或有社区硬故障证据，维持基线不动（[gb10-tuning.md](reference/gb10-tuning.md)） |

### 待重评（触发条件登记）

> ☠️ **否决不是永久的，触发条件写清才不会遗忘**（`make docs-health` 汇报 `⏳` 条目）。

| 条目 | 触发条件 | 现状 |
|---|---|---|
| 4-bit sparse-MLA KV（替代方案） | 新上游方案启动日志实测 KV 占用 `< 6,000 B/tok` 且无需冻结老 runtime | ✅ 结论有效（[benchmarking.md](reference/benchmarking.md)） |
| `dsv41` T4 网关健康检查超时 30s→90s | S2 供电根治后，且网关健康表仍有显著误判超时 | ⏸ 暂缓（[tuning-cn.md](../stacks/dsv41/tuning-cn.md)） |
| 重建集群编排器（k8s/LWS） | 节点数超过 2 台或需要多服务编排调度 | ✅ 结论有效（[k3s-orchestrator-retired.md](decisions/k3s-orchestrator-retired.md)） |
