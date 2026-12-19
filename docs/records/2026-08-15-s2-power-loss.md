# 2026-08-15 S2 硬件断电复盘

> 日期：2026-08-15（2026-11-15 同签名复发两次，见文末注记）
> 影响：S2（`spark-2435`，`100.67.164.92`）整机猝死，TP=2 主力服务中断 ~6.5 小时（08:29 → 15:03 CST），S1 临时启用单机降级栈兜底
> 根因：S2 本地电源级硬断电（非 OOM、非过热、非软件 panic）；两台 DGX Spark 无 BMC/IPMI 且 WoL 实测失效，只能人工到现场重新通电

**核心教训：这两台机器没有 BMC/IPMI，Wake-on-LAN 实测失败——任何硬断电或整机冻结都必须有人到机房按电源键。** 所有「远程就能救回来」的假设在这里都不成立。

---

## 1. 现象与断电定性

2026-08-15 08:29:40 CST，S2 彻底失联。四条互相独立的路径同时消失，排除单点网络故障：

| 路径 | 证据 |
|---|---|
| Tailscale（经 S2 上联 + 公网） | `offline, last seen ~08:30` |
| 200G CX7 直连线（不经交换机） | S1 侧两个 CX7 口同时 `Link down` → `NO-CARRIER` |
| 实验室内网 `10.14.20.0/24` 扫描 | 仅网关响应，无 S2 |
| homelab Prometheus | `up{instance="100.67.164.92:9100"}` 08:30 归零 |

**关键判据是第 2 条**：直连线载波消失 = 对端网卡失电（内核 panic 时 PHY 通常仍亮灯）。

死前监控（homelab Prometheus，60s 采样）无软件异常前兆：
- 温度 87–94 °C（日常峰值 95–98 °C，S1 同时刻 92 °C 无恙）→ **非过热**；
- `MemAvailable` 13.6 GB、load 2.8、仅跑 1 个请求 → **非 OOM、非空载**；
- S1 `dmesg` 无异常。

15:03 人工通电开机后验尸确认：`journalctl -b -1` 最后一行停在 `08:29:18` 的 `tailscaled` keepalive，**无 shutdown 序列、无 panic 栈**，日志戛然而止，证实为 S2 本地电源级事件（非全屋停电，S1 同房间正常）。

## 2. 远程抢救尝试：WoL 全部失败

```bash
# 从 Prometheus node_network_info 查得 S2 上联口 MAC：enP7s7 = 4c:bb:47:7e:24:35
# 同型号机器确认 ethtool 显示 Wake-on: g
# 从 S1 同网段广播魔术包，每 15s 一轮共 18 轮 → 全部无响应
```

WoL 失败本身亦佐证网卡连待机电都已丧失。后续电源侧改进追踪于 [ROADMAP #3](../ROADMAP.md)（对调 S1/S2 电源适配器 + 评估 Tailscale 可控智能插座/PDU + BIOS AC always-on）。

## 3. 2026-11-15 同签名复发注记

2026-11-15 S2 在 `dsv41` 负载下 **13 小时内再发两次完全相同签名的硬断电**（03:52 与 16:50）：journal 中途截断、无 panic、200G 载波消失、`MemAvailable` 10+ GiB、两台温度均为 96 °C（ACPI critical 104.8 °C）、S1 同负载无事。应急措施为双机重新安装 2,200 MHz GPU 时钟上限以降低供电负载（详见 [gb10-tuning.md](../reference/gb10-tuning.md) §3.2 与 [`stacks/dsv41/notes.md`](../../stacks/dsv41/notes.md)）。

## 4. 节点恢复后的现行流程（Docker 时代）

S2 重新通电上线后，在操作机 Mac 按以下顺序恢复 TP=2 主力栈：

```bash
# 1) 先验尸取证（确认断电还是 panic）
ssh -i ~/.ssh/vgio admin@100.67.164.92 'last -x | head -5; sudo journalctl -b -1 -e --no-pager | tail -50'

# 2) 停掉降级期间在 S1 跑的单机栈（释放 GPU 内存，防 gotcha #2）
make stop STACK=<fallback-id>

# 3) 确认两台时钟上限生效，再成对拉起主力栈并验真实生成（绝不单起一个 rank，gotcha #1）
make clock-cap-status
make run
make test
make clock-cap-verify
make memwatch-status
```

---

## 附录：2026-08-15 当次 k3s / `v4flash` 恢复记录（纯历史）

> 🗄️ k3s 与 `v4flash` 已于 2026-09-20 彻底移除（[decisions/k3s-orchestrator-retired.md](../decisions/k3s-orchestrator-retired.md)），以下仅作历史取证留档，不可执行。

2026-08-15 降级期间曾在 S1 执行 `systemctl disable --now k3s-agent` 以防 `v4flash-leader` 抢占单机降级栈内存（[`stacks/qwen38/runbook-cn.md`](../../stacks/qwen38/runbook-cn.md)）。15:03 S2 通电后因 Deployment `replicas=1`，S2 worker 自启空等 rank0 成为僵尸 TP 组温床，实跑补加「先 `scale 0` 并强制清理 `Unknown/Terminating` Pod → 停 `qwen38` → 启 `k3s-agent` 等 `nvidia.com/gpu` 注册 → 成对拉起 `v4flash` → 真实生成验证」，15:22 恢复 `:8000`（全程 ~10 分钟）。
