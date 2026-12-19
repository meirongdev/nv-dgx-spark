# Decisions

> 架构选型与重大退役决策（轻量 ADR，R1）。每篇须在文首写明日期、状态标记（`✅`/`🚧`/`📐`/`⚠️`/`❌`，R4）与结论；否决/退役的 ADR 不删除，留作历史防重走弯路。

| 文档 | 状态 | 摘要 |
|---|---|---|
| [k3s-orchestrator-retired.md](k3s-orchestrator-retired.md) | ❌ 已退役 | 2026-08-13 迁入 k3s+Cilium、同日否决 ClusterMesh、2026-09-20 彻底卸载回归纯 Docker（含 `tailscale0` tcx BPF 清理与 V4-Flash 硬事实） |

## 跨仓与子主题决策指针

- **Cilium ClusterMesh 未采纳（2026-08-13）**：唯一真相源在 `~/projects/homelab/docs/decisions/dgx-clustermesh-not-adopted.md`。
- **GB10 时钟上限采纳 / 第二根 QSFP 线否决**：实测记录在 [reference/gb10-tuning.md](../reference/gb10-tuning.md)。
- **容器 cgroup 内存上限否决**：实测记录在 [reference/auto-mitigation.md](../reference/auto-mitigation.md)。
- **论坛 NVFP4-KV 配方否决**：实测记录在 [reference/benchmarking.md](../reference/benchmarking.md)。
