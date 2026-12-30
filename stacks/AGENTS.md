# stacks/ — 模型栈注册表局部 Agent 上下文

> 适用于新增、修改、启停或删除 `stacks/<id>/` 与 `stacks/_lib/`。
> 完整注册表契约见 [README.md](README.md)，现役清单与回滚陷阱见 [../docs/reference/stacks.md](../docs/reference/stacks.md)，全局红线见 [../AGENTS.md](../AGENTS.md)。

## 1. 注册表硬契约

- **加模型不改既有文件**：新建 `stacks/<id>/` 并写好 `stack.env`（按需加 `recipe.yaml` / `notes.md` / `launch.sh` / `test.sh` / `preflight.sh` / `Makefile.mk`），不要往 `Makefile` 或跨栈脚本硬编码栈名。
- **`stacks/PRIMARY` 只能由 `make switch TO=<id>` 改**：不手改它，避免跳过停旧栈、表格同步与回滚保护。
- **必填与高危字段**（漏/错会静默失效，[gotchas.md](../docs/reference/gotchas.md) #2/#9）：
  - `STACK_GPU_NODES`：TP=2 栈**必须同时写 S1 与 S2**（写 Tailscale IP 与其他栈对齐），否则 preflight 判不出 rank1 冲突。
  - `STACK_THINK_KWARG` / `STACK_THINK_OFF` / `STACK_COT_FIELD`：逐栈对着活端点实测，绝不按模型名推断。
  - `STACK_MEMWATCH_STOP`：首词只允许 `./x.sh`、`/abs/x.sh` 或裸命令名（`bin/x.sh` 会致看门狗 `exit 3` 拒启）。
- **定制 env 写进 `launch.sh`**：不要把带空格的变量穿过 `make → ssh → tmux → bash` 四层引号。
- **`test.sh` 不写死身份**：消费 `stackctl.sh` 注入的 `MODEL` / `URL` / `THINK_OFF` / `COT_FIELD`；`make test` 已内置 `/v1/models` 身份闸门。

## 2. 现役与回滚栈操作陷阱

- **`dsv411214`（主力）**：上游 MiaAI-Lab v1.6.1 + `patches-extra/`（`0136–0191` 精选）+ `stream-search/` + `recipe-scripts.diff`（镜像 `20b187c81cd9`）在 S1 `/home/admin/dsv41-1214-recipe`，参数收于 `stacks/dsv411214/local.sh`；历次备份在 S1 `~/dsv41-1214-recipe-*-backup-*`；`dsv41`（1017）留作回滚。
- **`glm53`**：只走 `make run STACK=glm53`（裸跑上游 `start.sh` 缺 `SKIP_BUILD=1` 会在 S1 触发构建 OOM）；余量仅 1.8–2.0%，默认阈值看门狗拒装。
- **`hibrid48tp2` / `hibrid48tp2v52`**：共用容器名互斥；`run.sh` 等两机均 ≥100 GB 可用才建容器。
- **`hibrid48`**：依赖 S2 `vm.compaction_proactiveness=0`，空载余量 ~2.4%（看门狗阈值 3/1%）。

## 3. 删除栈与验收

- 删栈：`rm -rf stacks/<id>` → 全仓 grep `<id>` 与其 runtime（⚠️ `scripts/test-preflight.sh` 借 `glm53` 作双节点夹具，删 `glm53` 需同步换夹具）→ 跑 `make stack-table` 更新生成表格。
- 改完必跑：`make check`（含 `stack-check` / `docs-check` / `preflight-test` / `memwatch-test`）；动了 `stack.env` 且看门狗在跑时重跑 `make memwatch-install`。
