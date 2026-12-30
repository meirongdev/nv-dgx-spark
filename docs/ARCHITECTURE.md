# DGX Spark 架构总览

> Last updated: 2026-12-30
> 单页架构与边界总览：双机 NVIDIA DGX Spark（GB10 Blackwell）推理集群、网络拓扑与跨仓职责。
> 各栈实时状态与身份见 [reference/stacks.md](reference/stacks.md)（机器真源：`stacks/PRIMARY` + `stacks/*/stack.env`）。

## 硬件与网络拓扑

```
操作机 Mac (codex / Qwen Code / make / ansible)         homelab 集群 (meirongdev/homelab)
  │  SSH (admin, ~/.ssh/vgio)                            │  LiteLLM 网关 → :8001 / :8888
  │  Tailscale (常走 DERP 中继, 易断)                    │  Prometheus 抓 :9100 / :9633 / 引擎 metrics
  └──────────────────────────┬───────────────────────────┘
                             ▼ Tailscale
  ┌─────────────────────────────────────────────────────────────────────┐
  │  DGX Spark 双机集群 (中国大陆 · 无 BMC/IPMI · WoL 实测失效)         │
  │                                                                     │
  │  S1 / spark-ccf3                      S2 / spark-2435               │
  │    TS:   100.97.87.120                  TS:   100.67.164.92         │
  │    CX7:  192.168.200.101 (rail 0)       CX7:  192.168.200.102       │
  │          192.168.201.101 (rail 1)             192.168.201.102       │
  │    硬件: GB10 128 GB 统一内存           硬件: GB10 128 GB 统一内存  │
  │    角色: TP=2 rank0 + API + NFS server  角色: TP=2 rank1 / 单机备栈 │
  │          nginx :8001 → :8000 (收完体再转)                           │
  │          dgx-memwatch@<stack> systemd         (或独立单机栈)        │
  │          node_exporter :9100                  node_exporter :9100   │
  │          smartctl_exporter :9633              smartctl_exporter :9633│
  └──────────────────────────────▲──────────────────────────▲───────────┘
                                 └──── 200G CX7 直连 ───────┘
                                  RoCE / NCCL TP=2 · rsync · memwatch 对端探测
```

## 主机基线（两台对称）

| 维度 | 现状 | 说明与真相源 |
|---|---|---|
| OS / 内核 | Ubuntu 24.04 ARM64 · `6.17.0-1031-nvidia`（保留 `1029` / `1014` 回退） | 升级流程与驱动 pin 见 [runbooks/host-maintenance.md](runbooks/host-maintenance.md) |
| GPU / 驱动 | GB10 Blackwell · Driver `580.173.02` / CUDA 13.0 | 128 GB LPDDR5X CPU+GPU 共享统一内存；`nvidia-smi` 每进程内存报 `[N/A]` |
| 运行时 | 纯 Docker（无编排器，2026-09-20 卸载 k3s 与 Cilium） | 拆除原因与历史见 [decisions/k3s-orchestrator-retired.md](decisions/k3s-orchestrator-retired.md) |
| 内存与保护 | Swap 关闭；节点驻留看门狗 `dgx-memwatch@<stack>` + 上游 `memguard.sh`；崩溃或重启后由 `dgx-recover@<stack>` 成对拉起（`dsv411214`） | 原理与阈值见 [reference/auto-mitigation.md](reference/auto-mitigation.md) |
| GPU 频率 | 两台对称限频 `2,200 MHz`（`gb10-clock-cap.service`） | 实测与时间线见 [reference/gb10-tuning.md](reference/gb10-tuning.md) |
| 上联与 DNS | 实验室 DHCP 不发 DNS；静态 DNS `223.5.5.5, 119.29.29.29` | 勿覆盖配置（[reference/gotchas.md](reference/gotchas.md) #5） |
| 外部网络 | 中国大陆；镜像走 daocloud / 南大源，权重走 ModelScope，S1 有 xray 代理 | 拉取与代理冲突见 [reference/china-network-mirrors.md](reference/china-network-mirrors.md) |

## 控制平面与注册表模型

本仓库用 **数据驱动的栈注册表** 管理所有模型，无任何栈名写死在工具中（[stacks/README.md](../stacks/README.md)）：

- **`stacks/PRIMARY`**：一行栈 ID，唯一的「谁是主力」机器真相源，只由 `make switch TO=<id>` 修改。
- **`stacks/<id>/stack.env`**：栈的机器可读身份（端口、`STACK_MODEL`、GPU 节点集、thinking kwarg、CoT 字段、停机动作与看门狗阈值）。
- **`stacks/_lib/`**：通用驱动 `stackctl.sh`、全表按节点集合判互斥的 `preflight.sh` 与 `adapter-docker.sh`。
- **机械同步**：`scripts/stack-table.py` 将注册表渲染进 `AGENTS.md`（单行主力摘要）、`README.md`、`docs/reference/stacks.md`、`docs/reference/clients.md`，由 `make stack-check` 校验防漂移。

## 关键架构决策

| 决策 | 结论 | 文档 |
|---|---|---|
| 编排层 | 卸载 k3s + Cilium，回归纯 Docker + `Makefile` 驱动 | [decisions/k3s-orchestrator-retired.md](decisions/k3s-orchestrator-retired.md) |
| 跨集群互联 | 否决 Cilium ClusterMesh（共享节点不支持 subnet route），homelab 侧直连 Tailscale IP | homelab `docs/decisions/dgx-clustermesh-not-adopted.md` |
| OOM 防护 | 否决容器 cgroup 上限（统一内存绕过 cgroup），采用节点驻留 systemd 看门狗经 200G 巡检 | [reference/auto-mitigation.md](reference/auto-mitigation.md) |
| GPU 时钟上限 | 双机对称锁 2,200 MHz（decode 噪声内、prefill -3.7%、GPU rail 功耗 -36%） | [reference/gb10-tuning.md](reference/gb10-tuning.md) |
| 栈互斥判据 | 按 `STACK_GPU_NODES` 节点集合相交判，而非全表互斥（允许 S1/S2 各跑独立单机栈） | [stacks/README.md](../stacks/README.md) |

## 与 `homelab` 仓库的职责边界

| 归属 | 管什么 |
|---|---|
| **本仓库 (`nv-dgx-spark`)** | 双机 OS 维护、模型权重与镜像、Docker 推理栈生命周期、节点驻留看门狗、时钟上限、主机 exporter（`node_exporter` / `smartctl_exporter`）部署、Mac 端 Qwen Code 启动默认切换 |
| **`~/projects/homelab`** | Prometheus 抓取配置与告警规则、Grafana 面板（"DGX Spark / Node Exporter"）、LiteLLM 网关路由与虚拟 key、消费端（jobs-sg / Open Notebook）换栈跟进（见其 `docs/runbooks/dgx-model-swap-homelab-followup.md`） |

当前所有未决待办与待重评项统一维护在 [ROADMAP.md](ROADMAP.md)。
