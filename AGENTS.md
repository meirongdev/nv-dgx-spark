# DGX Spark — 全局 Agent 上下文

> 双机 NVIDIA DGX Spark（GB10 Blackwell，每台 128 GB 统一内存，中国大陆）纯 Docker 推理部署仓，由 `Makefile` + `stacks/` 注册表驱动（无编排器）。
> 本文件是**全局常驻入口**（`CLAUDE.md`、`QWEN.md`、`.gemini.md`、`.github/copilot-instructions.md` 软链至此，R8 预算 **≤ 8000 B**）。
> **只留三类内容**：① 局部上下文与文档路由 ② 跨全仓硬约束 ③ 操作/验收/提交纪律。
> 全景见 [docs/README.md](docs/README.md) · 拓扑见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · 开放项与否决结论见 [docs/ROADMAP.md](docs/ROADMAP.md)。

<!-- BEGIN generated:primary -->
> **当前主力栈**：`STACK=dsv411214`（DeepSeek-V4.1-Flash-1214 EXL3 2.92bpw 双机 TP=2 (MiaAI-Lab v1.6.1+ 精选 0136–0191, TensorFold Zig, DSpark 草稿)）· `100.97.87.120:8000` · served name `DeepSeek-V4.1-Flash-1214` · `tensorfold-zig / docker` · GPU 节点 `100.97.87.120 100.67.164.92`（由 `make stack-table` 生成，全表见 [docs/reference/stacks.md](docs/reference/stacks.md)）
<!-- END generated:primary -->

- **两台主机**：`S1 / spark-ccf3`（`100.97.87.120`，head + API + NFS server，CX7 `192.168.200.101`）与 `S2 / spark-2435`（`100.67.164.92`，TP=2 rank1，CX7 `192.168.200.102`）。SSH 用 `admin@<host>` + `~/.ssh/vgio`（经 Tailscale DERP）。**无 BMC/IPMI 且 WoL 失效**，整机死机/断电必须人到现场。

## 1. 按目录 / 任务先读什么（触发路由）

修改以下子树或执行对应任务前，**先读对应局部上下文或真相源**：

| 当你在做 / 修改 | 先读 |
|---|---|
| 改 `stacks/`、新增/启停/回滚/调优模型栈 | [stacks/AGENTS.md](stacks/AGENTS.md) · [docs/reference/stacks.md](docs/reference/stacks.md) |
| 切换主力栈（`make switch`） | [docs/runbooks/stack-switch.md](docs/runbooks/stack-switch.md) |
| 改 `docs/` 或任意 `README.md` | [docs/AGENTS.md](docs/AGENTS.md) · [docs/RULES.md](docs/RULES.md) |
| 跑吞吐/并发基准、引用 tok/s 或改 `benchmarks/` | [benchmarks/AGENTS.md](benchmarks/AGENTS.md) · [docs/reference/benchmarking.md](docs/reference/benchmarking.md) |
| 改内存看门狗 / 自动恢复 / OOM 阈值 / 监控告警 | [docs/reference/auto-mitigation.md](docs/reference/auto-mitigation.md) |
| 改 GPU 限频 / GB10 宿主旋钮 / S2 供电排查 | [docs/reference/gb10-tuning.md](docs/reference/gb10-tuning.md) |
| 宿主机 `apt upgrade` / 驱动 / 内核 / DKMS | [docs/runbooks/host-maintenance.md](docs/runbooks/host-maintenance.md) |
| 配 codex / Qwen Code 客户端或换机重建 | [docs/reference/clients.md](docs/reference/clients.md) |
| 中国大陆拉镜像 / 下权重 / 代理冲突 / 200G 拷贝 | [docs/reference/china-network-mirrors.md](docs/reference/china-network-mirrors.md) |
| 排障或查同类历史事故 | [docs/reference/gotchas.md](docs/reference/gotchas.md) · [docs/records/README.md](docs/records/README.md) |
| 改运维脚本或主机 exporter（Ansible） | [scripts/README.md](scripts/README.md) · [playbooks/README.md](playbooks/README.md) |

## 2. 跨全仓硬约束（违背会宕机、变砖或静默错结论）

- **主力即生产**：homelab 服务与编码 agent 依赖当前主力栈，停/重启即生产中断。
- **☠️ TP=2 栈成对起停，绝不单 rank 重启**：单 rank 重启致存活方永久卡死 collective，但 `/health` 与 `/v1/models` 仍返回 200；一律用 `make restart`（gotcha #1）。
- **停栈只用 `make stop`**：S1 的 `dgx-recover@` 把「容器还在但没在跑」当崩溃，约 1 分钟后成对拉起，会撤销手工的 `docker stop` / `docker kill`（[auto-mitigation.md](docs/reference/auto-mitigation.md) §4）。
- **☠️ 同 GPU 节点绝不并跑两栈**：一律走 `make run`（preflight 按 `STACK_GPU_NODES` 全表判相交；TP=2 占两台，撞车即整机 OOM 冻结）（gotcha #2）。
- **☠️ 服务运行中不在 S1 构建镜像或拷大文件**：会触发 OOM 或击穿 memguard 地板；先 `make stop`。
- **内存基线与旋钮**：调整 `gpu-memory-utilization` / KV pool / 并发路数前，用 `scripts/mem-floor.sh` 测**稳态** `MemAvailable`（启动余量会衰减；看 `free -h`，`nvidia-smi` 每进程报 `[N/A]`）。Swap 保持关闭、两机对称；`polkitd` 每周漏 ~0.3–0.4 GiB，余量紧时 `sudo systemctl restart polkit`。
- **GPU 限频双机对称**：两台一起锁或一起解（`make clock-cap-*`），单边限频会静默拖慢 TP=2；验收唯一判据是 `make clock-cap-verify`。
- **宿主机 `apt upgrade` 严守 SOP**：先停栈 → `apt-get -s upgrade` 逐行看 `Inst`（驱动 pin 不拦 `libnccl*` 与 `nvidia-container-toolkit`）→ tmux + `--force-confold`（保静态 DNS）→ 手敲 `dkms` 显式 `-a arm64` → 重启前核对 `/boot/initrd.img-*`。
- **☠️ 工具绝不写死栈身份**：served name / thinking kwarg / CoT 字段 / 端口全部从注册表读（`make info`）。SGLang 与 TensorFold 对**任意**模型名返回 200，校验身份必须显式比对 `/v1/models`（gotcha #9/#10）。
- **长远端命令套 tmux**：Tailscale DERP 易断，统一用 `make tmux-cmd`。

## 3. 操作、验收与提交纪律

- **统一入口**：栈生命周期走 `Makefile` 动词（`make stacks/info/preflight/run/stop/restart/status/logs/test/load/switch`），省略 `STACK=` 即读 `stacks/PRIMARY`；Ansible 走 `uv run ansible …`（`make inventory` 生成清单）。
- **用真实产物证明**：验收必须跑真实生成并数 token（不信 `/v1/models` 或 `curl` 退出码）；改 `scripts/mem-watch.sh` 或 `stack.env` 后必须重跑 `make memwatch-install` 并读回启动横幅（`stack.env` 还要重跑 `make recover-install`）；改客户端配置标明机器（A `Matthews-MacBook-Pro` / B `mbpm5.local`）并贴实测输出。
- **变更必跑本地全检**：改 `stacks/`、`scripts/` 或 `docs/` 后跑 `make check`（涵盖 `stack-check`、`docs-check`、`preflight-test`、`memwatch-test`、`recover-test`）；换主力栈走 `make switch TO=<id>` 并完成 [stack-switch.md](docs/runbooks/stack-switch.md) 清单。
- **提交规范**：Conventional Commits（`feat:` / `fix:` / `docs:` / `perf:` / `refactor:`），正文写明原因。
