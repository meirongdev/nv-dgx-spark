# DGX Spark 文档组织规则 (R1–R8)

> Last updated: 2026-12-19
> 本页集中定义文档与 Agent 上下文的组织规则，[docs/README.md](README.md) 只做导航。
> 以下 8 条规则由 `scripts/check-docs.py` 机械校验（与本页一一对应）。

## 怎么检查

```bash
make docs-check                         # 跑 scripts/check-docs.py，有违规则 exit 1
make check                              # 一次跑齐 stack-check + docs-check + preflight-test + memwatch-test
python3 scripts/check-docs.py --list    # 查看每条规则的覆盖方式
python3 scripts/check-docs.py --health  # 定期体检：逾期 plans / 待重评 / 久未更新 / 偏大子目录 README
```

| 规则 | 内容 | 谁来查 |
|---|---|---|
| R2 | 命名（`plans/`、`records/` 带日期；常青目录不带日期、不带 `-cn`；全小写 kebab-case） | ✅ 脚本 |
| R3 | H1 在首行 + 各目录文首必填字段 + `Last updated:` 时效校验 | ✅ 脚本（ADR 正文三段由人看） |
| R4 | `plans/`、`decisions/` 状态行带枚举标记 | ✅ 脚本 |
| R5 | 5 个内容目录的 `README.md` 与目录文件双向完整 | ✅ 脚本 |
| R8 | 索引 / `ROADMAP` / `CHANGELOG` 行长上限 + 根/局部 `AGENTS.md` 字节预算 + 根软链完整 | ✅ 脚本 |
| SYNC | `scripts/*.{py,sh}` ↔ `scripts/README.md` · `benchmarks/*/` ↔ `benchmarks/README.md` | ✅ 脚本 |
| LINK | 全仓 Markdown 相对链接与 `#锚点` + 非 `docs/` 文件对 `docs/` 的路径引用 | ✅ 脚本 |
| MAKE | 现状文档与 README 中写成代码的 `make <target>` 真实存在于 `Makefile` / `stacks/*/Makefile.mk` | ✅ 脚本 |
| TREE | 非 `docs/` README 里目录树画出的第一层子目录真实存在 | ✅ 脚本 |
| R1 | 目录归属与跨栈/单栈边界（跨栈进 `docs/`，单栈留 `stacks/<id>/`） | ⚠️ 人 |
| R6 | 唯一真相源（除 `stack-table.py` 与 `SYNC` 机械对账外） | ⚠️ 人 |
| R7 | 命令带完整执行上下文（主机/目录/`STACK=`） | ⚠️ 人 |

> ⚠️ **结构合规 ≠ 内容与集群实态一致。** 脚本只查机械规则；参数、内存与吞吐仍须在线实测。
> **改规则时必须同步改 `scripts/check-docs.py`**，两边保持一一对应。

**锚点与 `make` 目标说明**：
- 锚点按 GitHub 标题 slug 规则生成（小写、保留字母/数字/下划线/连字符，空格变 `-`，重名加 `-1`）。
- `MAKE` 只查反引号/代码块内的 `make <target>`；`records/`、`decisions/`、`CHANGELOG.md` 历史文档跳过；占位符（`<target>`、`*` 等）跳过；计划中或特例命令在同行加 `<!-- make-ok: 理由 -->`。

## R1 目录归属：一篇文档只属于一类

先判边界：**只影响单个栈的文档**（`recipe.yaml`、`notes.md`、`runbook-cn.md`、`tuning-cn.md`）留在 `stacks/<id>/`；**跨栈共享**的文档再按「回答什么问题」进 `docs/`：

| 位置 | 回答的问题 | 收 | 不收 |
|---|---|---|---|
| `docs/reference/` | 现在是什么样？ | 长期有效的架构、栈表、客户端、网络、压测、调优与避坑事实 | 带日期的临时计划、单次排障过程 |
| `docs/runbooks/` | 怎么操作 / 维护？ | 可照抄执行的跨栈 SOP（换栈、宿主 OS 维护） | 单栈从零部署（放 `stacks/<id>/`） |
| `docs/decisions/` | 为什么选 A 或退役 B？ | 选型背景、取舍、被否决/已退役架构的结论 | 日常操作步骤 |
| `docs/records/` | 那次事故怎么回事？ | 已发生的硬件/系统故障复盘与取证 | 待办方案、常青手册 |
| `docs/plans/` | 打算怎么推跨栈改造？ | **还没做完**的带日期方案 | 已完成或已放弃的方案 |
| `docs/ROADMAP.md` | 还剩什么没做？为什么不做？ | 唯一开放项清单 + 已知问题 + 否决/待重评表 | 实施细节 · 已完成条目 |
| `docs/CHANGELOG.md` | 做过什么？ | 已完成重大里程碑与换栈记录，一条一行 | 开放项 · 长篇过程 |

- **非 `docs/` 子目录 `README.md` 只作局部入口**（管什么、入口命令、硬坑与真相源链接），不承载长篇参考（`--health` 对超 12 KB 的子目录 README 预警）。
- **`plans/` 扁平化、做完即删不归档**：结项或放弃按三步走：① 稳定结论回写 `reference/` / `decisions/` / `records/`；② `git grep <文件名>` 更新全仓引用；③ 删文件并更新 `plans/README.md`。

## R2 命名

| 位置 | 格式 | 示例 |
|---|---|---|
| `docs/plans/`、`docs/records/` | `YYYY-MM-DD-<topic>.md` | `2026-08-15-s2-power-loss.md` |
| `docs/reference/`、`docs/runbooks/`、`docs/decisions/` | `<topic>.md`（不带日期，不带 `-cn`） | `gb10-tuning.md` |

全部小写 kebab-case。常青文档文件名带日期或 `-cn` 视为 R2 违规。

## R3 文首必填字段与时效

所有 `docs/` 文档：H1 标题必须是文件第一行（提示横幅放 H1 之后）。

| 目录 | 必填字段（脚本强制） | 补充要求（人审） |
|---|---|---|
| `reference/` | `Last updated:` + `Status:` | — |
| `decisions/` | `日期`/`Date` + `状态`/`Status` | Context / Decision / Consequences |
| `plans/` | `日期`/`Date` + `状态`/`Status` + `目标`/`结论` | — |
| `runbooks/` | 触发条件/目标 + 验收/验证 + 回滚（恢复类注明豁免） | — |
| `records/` | 日期/时间 + 影响/现象 + 根因 | — |

**改内容即改 `Last updated:`**（脚本强制）：同时检查工作区未提交内容改动（须为当天）与 `git log` 最后一次内容提交日期。

## R4 状态标记

`plans/` 与 `decisions/` 的状态行必须包含以下五个标记之一：

`✅` 已落地 · `🚧` 进行中 · `📐` 仅设计 · `⚠️` 部分完成 / 已被取代 · `❌` 已否决 / 已取消 / 已退役

标记为 `⚠️` 或 `❌` 时须说明原因或链向取代文档。

## R5 每个内容目录的 README 是完整索引

`reference/`、`runbooks/`、`decisions/`、`records/`、`plans/` 均须有 `README.md`，**列出本目录全部 `.md` 文件**且不跨目录索引。`records/README.md` 维护「域」列便于按故障域检索。

## R6 唯一真相源

一个事实只在一处维护，别处只链接：

| 事实 | 唯一真相源 |
|---|---|
| 当前主力栈与各栈身份 | `stacks/PRIMARY` + `stacks/<id>/stack.env`（文档表格由 `make stack-table` 生成，[reference/stacks.md](reference/stacks.md) 与 [reference/clients.md](reference/clients.md) 承接） |
| 单栈参数理由与运维历史 | `stacks/<id>/recipe.yaml`、`stacks/<id>/notes.md` |
| 开放项、已知问题与待重评 | [ROADMAP.md](ROADMAP.md) |
| 已完成里程碑与换栈史 | [CHANGELOG.md](CHANGELOG.md) |
| 10 条跨栈硬坑 | [reference/gotchas.md](reference/gotchas.md) |
| 脚本索引 / 压测索引 | [scripts/README.md](../scripts/README.md) · [benchmarks/README.md](../benchmarks/README.md)（`SYNC` 对账） |
| Prometheus 告警规则与 LiteLLM 路由 | 外部仓库 `~/projects/homelab`（本仓只链不复制） |

## R7 命令必须可执行

命令写清运行机器（操作机 Mac 还是 S1/S2）、目录与 `STACK=<id>`；过期内容迁走有效结论后直接删除，不留 `Deprecated` 墓碑（否决/退役 ADR 与历史复盘除外）。

## R8 长度与上下文预算

全部由 `scripts/check-docs.py` 强制：

| 对象 | 上限 | 目的 |
|---|---|---|
| 5 个目录索引行、`ROADMAP.md` 与 `CHANGELOG.md` 表格行 | **≤ 300 字符** | 导航与清单不是正文，细节留进正文 |
| 仓库根 `AGENTS.md`（实体；`CLAUDE.md`/`QWEN.md`/`.gemini.md`/copilot 软链至此） | **≤ 8000 字节** | 全局常驻上下文精薄，只留红线、路由与纪律 |
| 子树局部 `*/AGENTS.md`（`stacks/`、`docs/`、`benchmarks/`） | **≤ 3000 字节** | 按目录作用域按需加载，不互相稀释 |
