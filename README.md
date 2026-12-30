# nv-dgx-spark

Deployment tooling for LLM inference (TensorFold, vLLM, SGLang) on a two-node **NVIDIA DGX Spark (GB10 Blackwell)** cluster — 128 GB unified memory per node, joined by a 200G ConnectX-7 link, reachable over Tailscale (`admin@100.97.87.120` S1 / `admin@100.67.164.92` S2, key `~/.ssh/vgio`).

All lifecycle operations run through `Makefile` + the `stacks/` registry (plain Docker, no orchestrator).

---

## What runs here

> 下表由 `make stack-table` 从 `stacks/*/stack.env` 自动生成，勿手改。详细身份与回滚陷阱见 [docs/reference/stacks.md](docs/reference/stacks.md)。

<!-- BEGIN generated:stacks -->
| 栈 | 节点 | 端点 | 引擎 / 运行时 | 状态 |
|---|---|---|---|---|
| **DeepSeek-V4.1-Flash-1214 EXL3 2.92bpw 双机 TP=2 (MiaAI-Lab v1.6.1+ 精选 0136–0191, TensorFold Zig, DSpark 草稿)**<br>`STACK=dsv411214` | 2 | `:8000` `DeepSeek-V4.1-Flash-1214` | tensorfold-zig / docker | **primary (2026-12-19 起) —— 占两台 TP=2** |
| DeepSeek-V4.1-Flash-1017 EXL3 2.9bpw 双机 TP=2 (MiaAI-Lab recipe, TensorFold Zig, DSpark 草稿)<br>`STACK=dsv41` | 2 | `:8000` `DeepSeek-V4.1-Flash-1017` | tensorfold-zig / docker | rollback (1017, 2026-12-19 让位给 dsv411214) |
| GLM-5.3-Flash EXL3 4bpw<br>`STACK=glm53` | 2 | `:8888` `GLM-5.3-Flash-EXL3` | vllm-exl3 / docker | rollback (TP=2, GLM) —— 850K ctx |
| Qwen3.8-Flash-Next NVFP4 单机 (bilikaz hibrid48, K=5 MTP)<br>`STACK=hibrid48` | 1 | `:18300` `qwen3.8-flash-next` | vllm-hibrid48 / docker | rollback (S2 单机) —— 2026-09-30 让位给 hibrid48tp2 |
| Qwen3.8-Flash-Next NVFP4 双机 TP=2 (myllmbox cluster hibrid48, K=5 MTP)<br>`STACK=hibrid48tp2` | 2 | `:8000` `qwen3.8-flash-next-tp2-v41` | vllm-hibrid48-cluster / docker | rollback (kit v4.1) —— 2026-10-22 让位给 hibrid48tp2v52 |
| Qwen3.8-Flash-Next hibrid48 双机 TP=2 (myllmbox cluster kit v5.2, K≤7 动态 MTP)<br>`STACK=hibrid48tp2v52` | 2 | `:8000` `qwen3.8-flash-next-tp2` | vllm-hibrid48-cluster-v52 / docker | rollback (kit v5.2) —— 2026-11-14 让位给 dsv41 |
| Qwen3.8-27B-NVFP4 (censored, no speculator)<br>`STACK=qwen38` | 1 | `:8888` `qwen38-27b` | vllm / docker | retired-ish —— 24.9 tok/s |
| Qwen3.8-27B-Uncensored NVFP4 + SGLang + DFlash2<br>`STACK=qwen38un` | 1 | `:8888` `qwen3.8-27b-sglang` | sglang / docker | rollback (S1 单机) —— 2026-09-30 让位给 hibrid48tp2 |
<!-- END generated:stacks -->

## Quick start

`STACK=` 默认取 `stacks/PRIMARY`；所有栈共用同一组 `make` 动词：

```bash
make stacks                    # 查看注册表：主力栈、端口、served name
make info                      # 查看当前主力栈完整身份（kwarg / CoT 字段等）
make preflight                 # 节点互斥 + 权重 + 镜像自检
make run                       # 自检并启动主力栈
make status                    # 容器状态 + /v1/models + free -h
make test                      # 冒烟测试 + /v1/models 身份闸门
make logs   WORKER=1           # 查看 TP=2 栈 rank1 日志
make switch TO=<id>            # 切换主力栈（含失败回滚与表格重生成）

# 本地全量检查（不连集群）
make check                     # stack-check + docs-check + preflight-test + memwatch-test
make docs-health               # 文档定期体检

# 主机监控 exporter（数据汇总至 meirongdev/homelab Grafana）
make node-exporter-deploy      # docker, :9100, 两台
make smartctl-exporter-deploy  # systemd, :9633, 两台（NVMe SMART）
```

> 动手前三条铁律：① TP=2 栈绝不单 rank 重启，一律 `make restart`（[gotchas.md](docs/reference/gotchas.md) #1）；② 绝不报单个 tok/s 数字（[benchmarking.md](docs/reference/benchmarking.md)）；③ 绝不硬编码栈身份，一切从注册表推导（[gotchas.md](docs/reference/gotchas.md) #9/#10）。

## Documentation Index

- **[Docs Portal](docs/README.md)**：分层索引、阅读顺序与写文档入口（规则见 [docs/RULES.md](docs/RULES.md)）。
- **[Architecture](docs/ARCHITECTURE.md)**：双机 GB10 硬件拓扑、CX7 200G 直连、注册表模型与 `homelab` 跨仓边界。
- **[Stacks Reference](docs/reference/stacks.md)**：模型栈清单与各回滚栈陷阱。
- **[Known Gotchas](docs/reference/gotchas.md)**：11 条真金白银踩出来的跨栈硬坑。
- **[Roadmap](docs/ROADMAP.md)** · **[Changelog](docs/CHANGELOG.md)**：还剩什么没做 / 否决重评表 · 重大里程碑与换栈史。
- **[Runbooks](docs/runbooks/README.md)**：换主力栈（[stack-switch.md](docs/runbooks/stack-switch.md)）与宿主 OS 维护（[host-maintenance.md](docs/runbooks/host-maintenance.md)）。

## Repository Layout

| 目录 | 管什么 |
|---|---|
| [stacks/](stacks/README.md) | **模型栈注册表**：`PRIMARY` + `_lib/` 通用驱动 + `<id>/` 单栈身份、参数理由与运维笔记 |
| [docs/](docs/README.md) | 跨栈共享文档：`reference/` · `runbooks/` · `decisions/` · `records/` · `plans/` |
| [scripts/](scripts/README.md) | 跨栈工具、内存看门狗、时钟上限、文档/注册表检查器与本地回归测试 |
| [benchmarks/](benchmarks/README.md) | 带日期的吞吐/并发/质量压测脚本与实测报告 |
| [playbooks/](playbooks/README.md) | Ansible 剧本：`node_exporter` 与 `smartctl_exporter` 部署 |

---

## AI Context Layout

本仓库采用**薄全局 + 子树局部 `AGENTS.md`** 分层上下文（R8 预算由 `scripts/check-docs.py` 强制）：

| 文件 | 软链来源 | 角色 |
|---|---|---|
| [AGENTS.md](AGENTS.md) | `CLAUDE.md`, `QWEN.md`, `.gemini.md`, `.github/copilot-instructions.md` | 全局常驻入口：1 行主力摘要 + 触发路由表 + 跨仓硬约束 + 验收纪律（≤ 8000 B） |
| [stacks/AGENTS.md](stacks/AGENTS.md) | — | 模型栈注册表契约、必填字段坑与回滚栈陷阱（≤ 3000 B） |
| [docs/AGENTS.md](docs/AGENTS.md) | — | 文档编写 R1–R8 规则与跨仓边界（≤ 3000 B） |
| [benchmarks/AGENTS.md](benchmarks/AGENTS.md) | — | 压测五大陷阱、4.6% 噪声地板与脚本规范（≤ 3000 B） |
