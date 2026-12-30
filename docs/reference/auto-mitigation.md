# 防宕机自动化：内存看门狗、崩溃自动恢复与告警

> Last updated: 2026-12-30
> Status: 生效事实
> **适用边界**：软件减载只防「统一内存 OOM 冻死整机、僵尸 TP 组、排队饱和」等软件故障，**防不了供电断电**（2026-08-15 / 11-15 S2 断电属电源侧问题，见 [2026-08-15 复盘](../records/2026-08-15-s2-power-loss.md)）。

## 0. 防线总览

| 防线 | 作用 | 归属与形态 | 当前状态 |
|---|---|---|---|
| **节点驻留内存看门狗**（`dgx-memwatch@<stack>`） | 在整机 OOM 前成对停掉推理栈，保住 `sshd`/监控 | **本仓库** `scripts/mem-watch.sh` + `memwatch-node.sh`（head 上 systemd，对端走 200G） | ✅ **现役主力防线**（2026-10-27 起） |
| **上游 `memguard.sh`**（`dsv41` 专属） | 双机本机监控，`< 2.5 GiB` 持续 4s 或 `< 1 GiB` 立即 kill 本 rank | S1 `/home/admin/dsv41-recipe/scripts/memguard.sh`（随 `dsv41` 启停） | ✅ 与 `dgx-memwatch@dsv41` 双重运行 |
| **崩溃 / 重启自动恢复**（`dgx-recover@<stack>`） | 容器崩溃或机器重启后成对拉起两端，不用等人 | **本仓库** `scripts/stack-recover.sh` + `recover-node.sh`（head 上 systemd） | ✅ `dsv411214` 已装（2026-12-30），规则见 §4 |
| **Prometheus 告警规则** | 节点掉线、PSI 内存压力、OOMKill、SMART、引擎排队/宕机 | **`homelab` 仓库** `prometheus-rules.yaml` | ✅ 宿主机规则生效；三条引擎告警已改为 `tensorfold:*` / `vllm:*` 并集（`dgx-vllm-dashboard` 仍按 `tensorfold:*` 画） |
| ~~容器 / k8s cgroup 内存上限~~ | ~~容器层拦 OOM~~ | — | ❌ **已否决**（GB10 统一内存绕过 cgroup，见 §1） |

---

## 1. 为什么不能靠容器 cgroup：GB10 统一内存实测

GB10 的 128 GB LPDDR5X 是 CPU 与 GPU 共享的相干统一内存；`nvidia-smi` 每进程显存报 `[N/A]`，只能看节点 `free -h` / `/proc/meminfo`。一旦打满，OOM 优先杀宿主机进程（`sshd` / `tmux` / 监控），造成无 BMC 机器彻底失联。

2026-08-15 在线只读采集证实 **~100 GB 权重与 KV 分配完全绕过容器 cgroup**（该结论属于 GB10 / CUDA 驱动特性，与 Docker 还是 k8s 无关，将来不要重试）：

| 采集位置 | 实测值（节点总计 121 GiB） |
|---|---|
| 节点 `free -h`（S1） | 107 GiB used / **13 GiB available** |
| 容器视角的内存统计 | leader ~6 GiB / worker ~5 GiB |
| pod cgroup `memory.current` | **18.5 GiB**（peak 38 GiB） |
| `kubepods.slice` `memory.current` | **19.4 GiB** |

设 `memory.max` 104 GiB → 峰值仅 38 GiB 纯空转；设 < 40 GiB → 正常负载误杀。因此只有读取节点级 `/proc/meminfo` `MemAvailable` 的宿主机看门狗有效。

---

## 2. 宿主机内存看门狗（`scripts/mem-watch.sh`）

### 2.1 节点驻留形态（2026-10-27 起首选）

旧版看门狗跑在操作机 Mac 的 tmux 中经 Tailscale 轮询；2026-10-27 实测 Mac → S2 的 DERP 路径断连 40+ 分钟（200G 直连完好），期间对 S2 一直 `unreachable (skip)` 等于无防护。

现改由 `make memwatch-install [STACK=<id>]`（[`scripts/memwatch-node.sh`](../../scripts/memwatch-node.sh)）装为栈 head 上的 systemd 模板服务 **`dgx-memwatch@<stack>`**：

1. 将 `scripts/mem-watch.sh`、`stacks/_lib/common.sh`、`stacks/<id>/stack.env` 按仓库相对路径拷到 head 的 `~/dgx-memwatch/`；
2. 写入 `~/dgx-memwatch/<id>.env`（设 `WATCH_ON_NODE=<head>` 开启驻留模式，含命令行覆写的 `WATCH_*`）；
3. **安装前先用节点视角预读**：任一节点不可达或已 `≤ crit` 直接拒装（需人工决定阈值或 `FORCE=1`）；
4. 安装 `/etc/systemd/system/dgx-memwatch@.service`（`User=admin`、`Restart=on-failure`、`RestartPreventExitStatus=3`），`enable` + `restart` 并读回启动横幅。

**驻留运行特点**：本机直接读 `/proc/meminfo`、本机执行停机动作、对端经 `STACK_NODE_IC_MAP`（200G 内网 `192.168.200.x`）SSH——**完全脱离 Tailscale 与 Mac**。启动自检失败分两类退出码：`exit 3`（配置/停机命令不可执行，systemd 不重试）与 `exit 4`（对端暂时不可达，30s 后重试）。

> ⚠️ **节点跑的是副本**：修改 `scripts/mem-watch.sh` 或 `stacks/<id>/stack.env` 后必须重跑 `make memwatch-install` 并读回启动横幅；`make memwatch-status` 比对 sha256，落后会明示。`make switch` **不会**自动迁移看门狗，换栈须手动 `memwatch-uninstall STACK=<旧>` + `memwatch-install`。

### 2.2 行为模型、阈值与精度

- **默认阈值**：`WARN_PCT=8`、`CRIT_PCT=5`、`CRIT_CONSEC=2`、`INTERVAL=10s`（连续 2 次 ≈ 20s 低于临界触发）。各栈可在 `stack.env` 覆写 `STACK_MEMWATCH_{WARN_PCT,CRIT_PCT,CRIT_CONSEC}`（`WATCH_*` 环境变量优先）。
- **每节点独立去抖**：按节点独立计数，防止健康节点清零危险节点计数（纯本地回归见 `make memwatch-test`）。
- **两位小数精度（2026-11-17 修复）**：读数按两位小数比较。此前整数向下取整导致 `CRIT_PCT=2` 在 `< 3%` 即触发，曾在 3.30 GiB（2.71%）误停健康的 `dsv41`（复盘见 [`stacks/dsv41/tuning-cn.md`](../../stacks/dsv41/tuning-cn.md)）。
- **fail-open + 不自动拉起**：探不到节点不计数；触发时执行 `STACK_MEMWATCH_STOP` 成对停掉全部 rank（不制造僵尸 TP 组，[gotchas.md](gotchas.md) #1），落状态文件 `/tmp/.<stack>-memwatch-fired` 并保持，仅在人工 `make memwatch-reset` + `make run` 后恢复。

### 2.3 常用命令

```bash
make memwatch-install [STACK=<id>]     # 部署/更新驻留 systemd 并读回启动横幅
make memwatch-status  [STACK=<id>]     # 检查服务状态、副本 sha256 是否落后、节点视角 available%
make memwatch-reset   [STACK=<id>]     # 清除已触发状态（操作机与节点驻留均清）
make memwatch-uninstall [STACK=<id>]   # 停用并卸载（换栈时对旧栈跑）
make memwatch-test                     # 纯本地回归（每节点去抖 + 两位小数边界 + 全栈停机自检）
make memwatch-check   [STACK=<id>]     # 仅打印 available%（⚠️ 不跑绑定自检，不能用于验收）
```

> 宿主机日常内存卫生：两台都已无桌面（S1 于 2026-12-19 改为 `multi-user.target`，停 gdm/Xorg、xrdp、gnome-remote-desktop、snap cups 及 admin 的 pipewire 系用户服务，实测 +0.23 GiB；两台还停用了 `multipathd` 和 `fwupd` 的自动刷新；经过与回滚见 [dsv411214 notes](../../stacks/dsv411214/notes.md)）；`polkitd` 每周泄漏 ~0.3–0.4 GiB，曾堵死过启动（S2 最高 6.27 GiB），余量紧时执行 `sudo systemctl restart polkit`。

---

## 3. Prometheus 监控与告警（归属 `homelab` 仓库）

两台节点通过本仓库部署 `node_exporter`（`:9100`，`make node-exporter-deploy`）与 `smartctl_exporter`（`:9633`，`make smartctl-exporter-deploy`），由 `homelab` 的 Prometheus 经 Tailscale 抓取并汇总到 Grafana 面板 *"DGX Spark / Node Exporter"*。

告警规则真相源在 `~/projects/homelab/k8s/helm/manifests/monitoring/alerts/prometheus-rules.yaml`（以下为 2026-08-25 实测回校后的现状摘要）：

| 类别 | 规则与现状 | 说明 |
|---|---|---|
| 节点存活 | ✅ `DgxSparkNodeDown`（`for: 3m`）、`NodeRebooted`、`NodeRebootLoop` | 3m 防 Tailscale DERP 短抖误报 |
| 内存压力 | ✅ `DgxSparkMemoryPressure`（PSI stall > 10%）+ `DgxSparkOOMKill`（0 容忍） | 原 `MemAvailable%` 告警（A1/A2）因常驻模型致长期低水位无预测力已否决 |
| 磁盘 SMART | ✅ 由 homelab `storage-alerts.yaml` 自动覆盖 `smartctl-dgx-spark` | 覆盖健康状态、介质错误与 NVMe 磨损 |
| 引擎层（vLLM / TensorFold） | ✅ `DgxSparkRequestsQueued`、`DgxSparkInferenceDown/Stuck/Restarted` 已改 `tensorfold:*` / `vllm:*` 并集；A3 KV>90% 已删 | 详见 `homelab` `docs/reference/litellm-upstreams.md`；`dgx-vllm-dashboard` 仍按 `tensorfold:*` 画 |

---

## 4. 崩溃与重启后自动恢复（`scripts/stack-recover.sh`）

栈 head 上的 systemd 服务 **`dgx-recover@<stack>`** 每 20 s 看一次两台的容器。只有 `stack.env` 写了 `STACK_RECOVER_CMD` 的栈装得上（目前只有 `dsv411214`）。

| 看到什么 | 怎么做 |
|---|---|
| 容器还在但没在跑，连续 3 次（约 1 分钟） | 成对拉起两端；一小时内最多 3 次，动手前分别等约 1、3、9 分钟，用完就挂起等人 |
| 容器已经不在 | 是 `make stop` 或内存看门狗停的（停完会删容器），不插手 |
| 有一台读不到（S2 断电、200G 断） | 等它回来，不消耗次数 |
| 容器从没生成成功过 | 刚换的配置起不来，留给人看，不反复试 |
| 别的栈在跑，或有人正在启停 | 不插手 |

- **停栈只用 `make stop`**。直接 `docker stop` / `docker kill` 会留下容器，约 1 分钟后就被当成崩溃拉起来。`make stop` 先在 head 写挂起标记 `~/dgx-recover/<id>.hold` 再停；正在拉起时执行也会立刻中止。`make run` / `make restart` 解除挂起。
- **和内存看门狗的关系**：`dgx-memwatch` 触发过（`/tmp/.<stack>-memwatch-fired` 还在）就一律不拉，要先 `make memwatch-reset`；上游 `memguard.sh` 杀掉的（退出码 137）会拉起。
- **不看退出码**：引擎被正常停掉时也常以 70 退出（`dsv411214` 最近 8 次停机里有 7 次）。上游 recipe 自带的 systemd 单元按「非 0 就重启」判断，会撤销人的停机，所以没有用它。
- **管不到的**：进程还在但不出 token（僵尸 TP 组，[gotchas.md](gotchas.md) #1）不会触发；S2 断电仍要人去开机，开机后会自己接上。
- 启动日志与 `make run` 是同一个文件（`make boot-log`）；它的判断记录在 head 的 `~/dgx-recover/<id>.log`。

```bash
make recover-install   [STACK=<id>]   # 部署/更新，不停服；改了 stack-recover.sh 或任何一个 stack.env 后重跑
make recover-status    [STACK=<id>]   # 服务状态、副本是否落后、现在会怎么做、最近日志
make recover-uninstall [STACK=<id>]   # 停用（换栈时对旧栈跑）
make recover-test                     # 纯本地回归
```
