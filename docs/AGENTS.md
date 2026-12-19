# docs/ — 文档编写局部 Agent 上下文

> 适用于新增、修改或清理 `docs/` 及各目录 `README.md`。
> 完整规则见 [RULES.md](RULES.md)，门户见 [README.md](README.md)，全局红线见 [../AGENTS.md](../AGENTS.md)。

## 1. 必守规则（R1–R8，`scripts/check-docs.py` 强制）

- **R1 归属与边界**：`docs/` 只收**跨栈共享**内容；单栈运维、参数理由、调优与部署手册留在 `stacks/<id>/`。跨栈文档按类落位：现状事实 → `reference/` · 操作 SOP → `runbooks/` · 选型/退役 ADR → `decisions/` · 故障复盘 → `records/` · **未结项**方案 → `plans/`（做完回写常青文档并改完引用后即删）。
- **R2 命名**：全小写 kebab-case；仅 `plans/` 与 `records/` 带 `YYYY-MM-DD-` 前缀；常青目录不带日期、不带 `-cn` 后缀。
- **R3 文首与时效**：H1 必须在首行；按目录补齐必填字段（[RULES.md §R3](RULES.md#r3-文首必填字段与时效)）。**改了带 `Last updated:` 正文，必须顺手把日期改成当天**（`check-docs.py` 同时检查工作区未提交改动与提交历史）。
- **R4 状态标记**：`plans/` 与 `decisions/` 状态行须含 `✅` / `🚧` / `📐` / `⚠️` / `❌`。
- **R5 完整索引**：5 个内容目录的 `README.md` 与目录文件双向一致，只列本目录。
- **R6 / R7 唯一真相源**：不手改 `<!-- BEGIN generated:* -->` 区间（跑 `make stack-table` 生成）；homelab 告警规则与 LiteLLM 路由真相源在 `~/projects/homelab`，本仓只链不复制；过期内容迁走有效结论后直接删。
- **R8 预算**：目录索引行 / `ROADMAP.md` / `CHANGELOG.md` 表格行 **≤ 300 字符**；根 `AGENTS.md` **≤ 8000 B**；子树 `*/AGENTS.md` **≤ 3000 B**。

## 2. 非 `docs/` README 与验收

- 非 `docs/` 目录的 `README.md` 只作局部入口（管什么、命令、硬坑与真相源指针），不写长篇参考。
- 改完文档必跑 `make check`（含 `make docs-check` + `make stack-check`）；定期清理跑 `make docs-health`。
