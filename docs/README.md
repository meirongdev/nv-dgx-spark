# DGX Spark Docs Portal

> Last updated: 2026-12-19
> 本页是 `docs/` 的导航入口，**不复制运行态事实**。
> 写文档的强制规则（R1–R8）见 [RULES.md](RULES.md)；单栈运维与参数理由在各自 `stacks/<id>/`。

## 从哪里开始

| 想知道什么 | 读这个 |
|---|---|
| 整体硬件拓扑与跨仓边界 | [ARCHITECTURE.md](ARCHITECTURE.md)：双机 GB10 + 200G CX7 + homelab 关系单页总览 |
| 怎么在这个 repo 里干活 | [AGENTS.md](../AGENTS.md)：全局常驻入口（硬约束、路由表、验收纪律）；高频子树另有局部 `AGENTS.md` |
| 现在有哪些栈、谁是主力 | [reference/stacks.md](reference/stacks.md)：注册表与栈清单的文档真相源（`stacks/PRIMARY` 为机器真源） |
| 怎么新增一个模型栈 | [stacks/README.md](../stacks/README.md)：注册表契约（建目录 + 写 `stack.env`，不改既有文件） |
| 怎么切换主力栈 | [runbooks/stack-switch.md](runbooks/stack-switch.md)：`make switch` 与人工收尾清单 |
| 还剩什么没做 / 哪些方案被否决 | [ROADMAP.md](ROADMAP.md)：唯一开放项清单 + 已知问题 + 否决/待重评表 |
| 做过哪些重大变更与换栈 | [CHANGELOG.md](CHANGELOG.md)：按时间倒序的一行式里程碑 |
| 排障前先避哪些坑 | [reference/gotchas.md](reference/gotchas.md)：10 条真金白银换来的踩坑真相源 |

## 目录一览

| 目录 | 回答的问题 | 内容 |
|---|---|---|
| [reference/](reference/README.md) | 现在是什么样？ | 长期有效的架构、网络、客户端、调优、压测与避坑真相源 |
| [runbooks/](runbooks/README.md) | 怎么操作 / 维护？ | 可照抄执行的跨栈运维 SOP（换栈、宿主 OS 维护） |
| [decisions/](decisions/README.md) | 为什么这样选型或退役？ | 轻量 ADR 与退役平台记录 |
| [records/](records/README.md) | 那次事故怎么回事？ | 带日期的故障复盘（按故障域检索） |
| [plans/](plans/README.md) | 正在推什么跨栈方案？ | 尚未结项的带日期方案（做完回写常青文档后即删） |

> 单栈专属文档（`recipe.yaml`、`notes.md`、`runbook-cn.md`、`tuning-cn.md`）留在 `stacks/<id>/`，不进 `docs/`。

## 推荐阅读顺序

1. **建立全局**：[ARCHITECTURE.md](ARCHITECTURE.md) → [reference/stacks.md](reference/stacks.md) → [AGENTS.md](../AGENTS.md)
2. **先避坑再动手**：[reference/gotchas.md](reference/gotchas.md) → [reference/auto-mitigation.md](reference/auto-mitigation.md) → [reference/gb10-tuning.md](reference/gb10-tuning.md)
3. **日常操作**：[runbooks/stack-switch.md](runbooks/stack-switch.md) · [runbooks/host-maintenance.md](runbooks/host-maintenance.md) · [reference/clients.md](reference/clients.md)
4. **下载与压测**：[reference/china-network-mirrors.md](reference/china-network-mirrors.md) · [reference/benchmarking.md](reference/benchmarking.md)
5. **读事故与历史**：[records/](records/README.md) · [decisions/](decisions/README.md) · [CHANGELOG.md](CHANGELOG.md)

## 新增 / 修改文档

规则见 [RULES.md](RULES.md)（R1–R8）与 [docs/AGENTS.md](AGENTS.md)。改完后在仓库根跑：

```bash
make check          # 栈注册表 + 文档规则/链接 + preflight/memwatch 回归
make docs-health    # 定期体检：久未更新文档 / 逾期 plans / 待重评项 / 偏大 README
```
