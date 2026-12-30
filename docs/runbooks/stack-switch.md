# 换主力栈：机器做什么，人做什么

> Last updated: 2026-12-30
> **触发条件 / 目标**：将 `stacks/PRIMARY` 从当前主力栈切换到注册表中的另一个已就绪栈，确保服务端、判据工具、看门狗、客户端与文档全部对齐，不留静默错配。
> 新增模型栈见 [`stacks/README.md`](../../stacks/README.md)；各栈参数理由在各自 `stacks/<id>/recipe.yaml`。

## 0. 为什么必须走这份清单

本仓库曾连续发生四起同型**静默失效**事故（CoT 字段、压测 kwarg、`clock-cap-verify` model 名、codex `base_url`）：标识写死后不报错，照常返回看似正常的错结果（详情见 [gotchas.md](../reference/gotchas.md) #9）。

现在服务端身份、跨栈工具与文档表格已由 `stacks/` 注册表机械推导；本文聚焦 **机器管不到的部分** 与 **验收/回滚动作**。

---

## 1. 执行换栈（操作机 Mac，仓库根）

```bash
make preflight STACK=<new-id>   # 先验权重、镜像与节点互斥
make switch TO=<new-id>
```

`make switch`（[`scripts/stack-switch.sh`](../../scripts/stack-switch.sh)）按顺序完成：
1. 停旧主力栈（释放 GPU 内存）；
2. 改写 `stacks/PRIMARY`；
3. 启动新栈（**失败则自动把 `stacks/PRIMARY` 回滚到旧栈**）；
4. 跑 `make stack-table` 同步更新 `AGENTS.md`（主力摘要）、`README.md`、`docs/reference/stacks.md`、`docs/reference/clients.md`；
5. 跑 `scripts/qwen-model-switch.sh` 切换 Qwen Code 启动默认，并打印人工清单。

> **机器已接管的触点（无需手工改）**：`mem-watch.sh`、`gb10-clock-cap.sh`、`qwen-model-switch.sh` 列表、`preflight.sh` 全表互斥、各栈 `test.sh` 身份注入、文档生成区表格。

---

## 2. 人工收尾清单（机器够不着）

### 2.1 迁移节点驻留内存看门狗与自动恢复

`make switch` 不会自动迁移 systemd 看门狗（某些低余量栈如 `hibrid48` 需人工决策阈值）：

```bash
make memwatch-uninstall STACK=<old-id>
make memwatch-install   STACK=<new-id>    # 停不掉新栈会 exit 3 拒装
make memwatch-status    STACK=<new-id>    # 读回启动横幅与节点视角 available%
```

⚠️ **`make memwatch-check` 不能代替验收**——`--once` 在绑定自检前就 `exit 0`。

自动恢复也不会自动迁移。旧栈已被 `make stop` 挂起，忘了卸也不会撞车；新栈的 `stack.env` 写了 `STACK_RECOVER_CMD` 才装得上（[auto-mitigation.md](../reference/auto-mitigation.md) §4）：

```bash
make recover-uninstall STACK=<old-id>
make recover-install   STACK=<new-id>
```

缓冲入口 `:8001`（[gotchas.md](../reference/gotchas.md) #11）的上游端口与 head 取自注册表，换栈后要对一下：

```bash
make ingress-status                     # 报「落后」= 新栈端口/head 变了
make ingress-install                    # 重新渲染并 reload，读回 /v1/models 身份
```

### 2.2 更新客户端配置（两台 Mac 各自家目录）

细节与 A/B 机布局差异见 [clients.md](../reference/clients.md)：

1. **codex**（`~/.codex/<profile>.config.toml` + `model_catalog_json` 指向的 catalog）：
   - 同步更新 `model`、`base_url`（端口常变）、`model_reasoning_effort`（逐栈实测）；
   - 更新 catalog 里的 `slug` 与 `context_window`（**不是** `model_context_window`），确认 `model_catalog_json` 存在；
   - 若切到 TensorFold（`dsv41`），确认关闭 `multi_agent_version` / `supports_search_tool` / `web_search` / `apps`。
2. **Qwen Code `modelProviders`**：
   - `qwen-model-switch.sh` 只改启动默认，不改 `~/.qwen/settings.json` 的 `modelProviders.openai`；新栈需手工补齐 `id` / `baseUrl` / `envKey` / `generationConfig.contextWindowSize`（= `STACK_CTXWIN`）。
3. **端到端实发请求**（不要只看文件）：
   ```bash
   qwen -p "Reply with exactly one line: PONG"
   codex exec --profile dgx --skip-git-repo-check "Reply with exactly one line: PONG"
   ```
   并在 S1 跑 `make logs` 确认请求真实落到新栈（TensorFold / SGLang 接受任意模型名，[gotchas.md](../reference/gotchas.md) #10）。

### 2.3 更新文档与跨仓下游

- 在 `stacks/<old-id>/notes.md` 收尾旧主力经过，在 `stacks/<new-id>/notes.md` 记录新主力运维现状；
- 更新 [`docs/CHANGELOG.md`](../CHANGELOG.md)（加一行换栈记录）与 [`docs/ROADMAP.md`](../ROADMAP.md)（清掉已关闭项、登记新待办）；
- 勿将旧栈 tok/s 挂在新栈文档上（报任何吞吐前先读 [benchmarking.md](../reference/benchmarking.md)）；
- **homelab 下游跟进**：若 served name、端口或指标族改变，按 `~/projects/homelab/docs/runbooks/dgx-model-swap-homelab-followup.md` 更新 LiteLLM 路由、虚拟 key 与 Prometheus 采集/告警。

---

## 3. 验收判据（全部通过才算切换完成）

```bash
make status                            # 容器在线，且 /v1/models 报出新 STACK_MODEL
make test                              # 冒烟 + 真实生成 + 身份闸门通过
make clock-cap-verify                  # ← 哨兵：必须打印「负载:生成 300 token」
make memwatch-status                   # 节点驻留看门狗 active，副本 sha256 一致
make ingress-status                    # :8001 缓冲入口配置与注册表一致，经入口身份正确
make check                             # 注册表 + 文档表格 + 链接 + preflight/memwatch 全绿
./scripts/qwen-model-switch.sh status  # Qwen Code 三处启动字段与 modelProviders 一致
```

---

## 4. 回滚路径

- **起栈阶段失败**：`make switch` 自动将 `stacks/PRIMARY` 写回 `<old-id>`；确认旧栈已停后直接 `make run STACK=<old-id>` 恢复服务。
- **上线后发现质量/稳定性回退**：
  1. 跑 `make switch TO=<old-id>` 切回旧主力栈；
  2. 执行 `make memwatch-uninstall STACK=<new-id>` + `make memwatch-install STACK=<old-id>`；
  3. 还原 Mac 端 codex / Qwen Code 配置（建议切前备份 `~/dgx-client-config-backup-<date>.tar.gz`）并实测 `codex exec` + `qwen -p`；
  4. 若 homelab 已同步切换，按 `dgx-model-swap-homelab-followup.md` 一并回退。
