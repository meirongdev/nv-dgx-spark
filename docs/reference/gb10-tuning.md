# GB10 主机级调优：实测结论与不要动的东西

> Last updated: 2026-12-30
> Status: 生效事实
> 当前状态：**GPU 时钟上限 2,200 MHz 在两台机器上均已启用并持久化**（2026-11-15 重装，`make clock-cap-install`，带 `dsv41` 真实生成验证：rank0 均值 2175 / rank1 2186 MHz）。
> 第二根 QSFP 线与 CX7 双轨提速已实测否决（零效应，见 §6）。

## 0. 一句话

GB10 几乎没有主机级调优空间：功耗上限、ECC、风扇、Jetson 式电源模式**全部不存在**；CPU governor、MTU、RoCE MTU、NUMA、swap 出厂即最优。**唯一有效的旋钮是 GPU 时钟上限**（`nvidia-smi -lgc`）：decode 受限于 LPDDR5X 内存带宽而非 SM 频率，砍频率几乎不掉 decode，却能显著降功耗与供电压力。

## 1. 实测：时钟上限扫描（双机对称加锁）

方法（2026-08-25）：两节点同时 `nvidia-smi -i 0 -lgc 0,<MHZ>`；prefill 用 **8655 token 唯一前缀**（每次换 run-id 击穿 prefix cache，`max_tokens=1` 使 wall≈prefill）；两台各自 `nvidia-smi -lms 500` 采样。

| 上限 | prefill tok/s | Δprefill | S1 clk mean | S2 clk mean | 双机 GPU rail 功耗 | ΔPower | S1/S2 温度 |
|---|---|---|---|---|---|---|---|
| uncap | 1794 | — | 2474 | 2499 | 84.1 W | — | 70/68 °C |
| 2400 | 1774 | −1.3% | 2382 | 2386 | 69.7 W | −19% | 70/70 |
| **2200** | **1731** | **−3.7%** | **2172** | **2183** | **55.2 W** | **−36%** | **68/68** |
| 1900 | 1632 | −9.2% | 1891 | 1866 | 42.9 W | −50% | 65/65 |
| 1700 | 1552 | −13.7% | 1690 | 1664 | 36.5 W | −58% | 63/64 |
| 1400 | 1383 | −23.0% | 1369 | 1366 | 31.0 W | −64% | 61/62 |
| uncap（复测） | 1800 | — | 2467 | 2479 | 88.2 W | — | 73/76 |

GB10 按离散档位吸附：设 2200 实测落在 2172–2190 MHz。

## 2. 实测：decode 专项与噪声地板

顺序扫描的 decode 列存在 5.2% 升温排序伪影，不可用。重测改为 `uncap / 2200 / 1700` **交错轮转 12 轮** + `min_tokens=300`（剔除第 12 轮外部请求污染，n=11）：

| 档位 | mean tok/s | SEM | 配对差 vs uncap | 95% CI | 结论 |
|---|---|---|---|---|---|
| uncap | 41.46 | ±0.58 | — | — | 基线 |
| **2200** | **41.83** | ±0.68 | **+0.9%** | [−1.9%, +3.7%] | **无法与 0 区分** |
| 1700 | 40.74 | ±0.64 | −1.7% | [−5.2%, +1.7%] | 无法与 0 区分 |

**单次测量噪声地板（uncap 组内 σ）= 4.6%。** 任何 `n ≤ 3` 的 decode 对比都无法在 GB10 上得出结论。

## 3. 结论、命令与时间线

**采用 2,200 MHz**：decode 无显著变化、prefill −3.7%、双机 GPU rail −36%（按同行墙插口实测对应整机功耗约 −17%）。不选 1,700 MHz（prefill −13.7% 代价过大，且 100K prefill 本就是关键长上下文指标，见 [benchmarking.md](benchmarking.md)）。

```bash
make clock-cap-apply      # 两节点加锁 2200（运行时，重启失效）
make clock-cap-verify     # ← 唯一可靠判据（发真实生成采样负载期频率）
make clock-cap-install    # 装 gb10-clock-cap.service 持久化
make clock-cap-reset      # 解锁（单元若仍 enabled，下次重启会加回）
make clock-cap-uninstall  # 移除单元并解锁（两台一起）
```

### 三条硬约束

1. **两台必须对称**：TP=2 锁步运行，只压一台会静默拖慢整个推理对。所有 `make clock-cap-*` 默认打两台；临时单台用 `CAP_HOSTS=<ip>`。
2. **`-lgc` 重启即失效**：持久化靠 `gb10-clock-cap.service`（`After=nvidia-persistenced`）。
3. **`nvidia-smi` 没有任何字段报告锁是否生效**：`Applications Clocks Setting` 恒为 `Not Active`，`clocks.max.sm` 恒为 `3003`，空载读数不能作判据。**唯一判据 = `make clock-cap-verify`**（带真实负载读 `clocks.current.sm`）。

### 3.1 判据加固记录（2026-09-03）

2026-09-02 换主力栈后，旧版 `clock-cap-verify` 因硬编码 `deepseek-v4-flash` 收到 400 但 `curl` 返回 rc=0，拿空载采样（`n=2`）打印了看似正常的判据行，静默失效 ~24h（[gotchas.md](gotchas.md) #9.3）。现已从注册表读取 `STACK_MODEL`/`PORT`/思考 kwarg，先核 `/v1/models` 身份，再强制 `completion_tokens ≥ 50`，失败直接 `exit 3` 并打印「本次 verify 没有结论」。

### 3.2 限频时间线（装 → 卸 → 再装）

| 时段 | 状态 | 依据 |
|---|---|---|
| 2026-08-25 起 | **双机启用 2200 MHz** | §1–§2 A/B 实测，重启路径验证通过（0 影响在跑引擎） |
| 2026-09-20 → 11-15 | **双机卸载** | 应要求解锁复核：负载均值 S1 2471 / S2 2490 MHz（约 +14%） |
| **2026-11-15 起** | **双机重装 2200 MHz** | S2 在 `dsv41` 负载下 13h 内两次硬断电（03:52 与 16:50） |

**2026-11-15 S2 断电诊断**：journal 在行中戛然而止、无 panic、S1 的 200G 载波掉线（对端网卡失电）、`MemAvailable` 10+ GiB（非 OOM）、两台均 96 °C（ACPI critical 104.8 °C，非热保护），S1 同负载无恙——与 [2026-08-15 S2 死机复盘](../records/2026-08-15-s2-power-loss.md) 同一签名，高度怀疑 **S2 持续负载下供电异常**。限频拿回 ~30 W GPU rail 功耗；待办见 [ROADMAP #3](../ROADMAP.md)（对调 S1/S2 电源适配器验证）。

## 4. GB10 上不存在的旋钮（勿再找）

| 想调的东西 | 实测结果 |
|---|---|
| 功耗上限 `-pl` / 应用时钟 `-ac` | `Current/Default/Min/Max Power Limit` 全 N/A |
| Jetson 式电源模式 | 无 `nvpmodel` / `jetson_clocks` |
| ECC 开关 | `ecc.mode.current = [N/A]`，无法关掉换内存 |
| 显存每进程用量 | `FB Memory Total/Used/Free` 全 N/A（只看 `free -h`） |
| 风扇曲线 | 无 hwmon fan input / lm-sensors，cooling device 仅 `Processor 0/3` |

## 5. 已经是最优 / 不要动

- **CPU governor = `performance`**（20 policy，2.808 GHz）：切 `powersave` 几乎不省电。
- **200G 链路 MTU 9000 / RoCE `active_mtu=4096`**（`= max_mtu`）。
- **NUMA 单节点**（10× Cortex-X925 + 10× A725），无 interleave 空间。
- **绑核要检查继承**：引擎把主线程钉到一个核之后，由它再创建的线程会继承同一个绑核，和忙等的主线程抢 CPU。`dsv411214` 实测两台的主线程每轮各白等 0.2–0.25 ms，把其他线程移开后每轮快 0.11–0.15 ms（0.3–0.45%）。
  检查：`grep Cpus_allowed_list /proc/<pid>/task/*/status` 看有没有多个线程挤在同一个核，再看主线程 `/proc/<pid>/task/<tid>/schedstat` 第 2 列（排队等 CPU 的纳秒数）是否一直涨。做法见 [dsv411214 notes](../../stacks/dsv411214/notes.md)。
- **swap 保持关闭**：开 swap 导致硬锁必须物理重启。
- **THP 保持 `madvise`**：~100 GB 由驱动管理，改 `always` 易触发 compaction 停顿。
- **不要开 `irqbalance`**（现状 inactive）：mlx5 驱动自带亲和，big.LITTLE 上开启可能把中断挪到小核。
- **不要刷 ConnectX-7 固件**：当前 `28.45.4028` 无可用更新，论坛已有升级后 NCCL all_gather 腰斩案例，且无 BMC 刷砖代价极高。
- **不关深度 CPU idle**：降抖动但多发热，净负收益。

### 5.1 显示保留区借给 CUDA（spark-attic）

GB10 固件为显示器预留约 2 GiB 内存（display carveout），这块内存不计入 `MemTotal`。没接显示器的机器可以用
[spark-attic](https://github.com/bertholomus/spark-attic) 的 `atticd` 把它借给 CUDA 程序。**2026-12-19 起两台都装了 0.1.9**
（heap 模式，每台借出 2044 MiB）。`dsv411214` 用了这块内存后，加载完的可用内存 S1 5.75 → 8.48 GiB、S2 5.4 → 7.4 GiB（经过见 [dsv411214 notes](../../stacks/dsv411214/notes.md)）。

- **前提**：机器上不能有显示（两台都已改为 `multi-user.target`，Xorg 不占 GPU）；还要有一个针对**当前驱动**、在本机验证通过的 shim。
- **我们的驱动 `580.173.02` 不在发行包里**（0.1.9 只带 580.178.04 / 580.196.07 / 595 / 615 / 620），所以在 Mac 上自己编：
  上游仓 tag `v0.1.9` + zig 0.17.0 + `scripts/attic-build.sh 580.173.02`（会拉 NVIDIA `open-gpu-kernel-modules` 同名 tag 的头文件，所有警告都当错误）。
  用同样的方法重编 580.178.04，结果和发行包里的那份逐字节相同（sha256 `5ebd22ef…`；zig 目录要叫 `zig`，否则调试信息里的路径不同）。
  把编好的 shim 放进发行目录、补上 `SHA256SUMS`，放到两台的 `/root/spark-attic`，再执行 `sudo env ATTIC_MODES=heap bash /root/spark-attic/install.sh --from /root/spark-attic`。
- **验证要在停栈后做**：安装时会建一个 CUDA 上下文，把保留区整段写一遍再读回来。栈运行时余量只有约 3 GiB，可能触发 memguard；验证还要求系统空闲内存基本不动。
- **引擎侧**：MiaAI recipe 默认 `SPARK_ATTIC=auto`，启动时探测每台的 atticd，日志里有 `spark-attic: rank N … borrowing 2044 MiB`。
  TensorFold 用 `TF_CUDA_CARVEOUT` 把 KV 池放进去（2.62 GiB 的池有 1.77 GiB 在保留区里）。vLLM / SGLang 栈要挂载上游的 Python 插件才能用，目前没有接。
- **查看状态**：`spark-attic status`，或 `cat /run/spark-attic/status.json`（应看到 `state=ready`、`validated=true`、`size_mib=2044`，栈在跑时 `lent_mib=2044`）。
- **⚠️ 换驱动后**：atticd 对没验证过的驱动不出借；`auto` 模式的引擎会静默改用普通内存，两台各少约 2 GiB，看门狗可能告警。
  DGX OS 7.6 的 580.196.07 在发行包里，升级后停栈执行 `sudo spark-attic update --from <新版 tarball>`；不在包里的驱动按上面的方法自己编。
- **和 UEFI「Dynamic Display Reserved Memory」是同一块内存**：那个选项是把保留区还给系统，开了以后 atticd 能借的就少了，二者只选一个。
- **回滚**：`stacks/dsv411214/local.sh` 加 `SPARK_ATTIC=0` 再 `make restart`；彻底卸载要先停栈，再执行 `sudo spark-attic uninstall`。

## 6. ❌ 已否决：第二根 QSFP 线与双轨提速

**结论：维持现有布线，不要指望双线/双轨提升本集群 TP=2 吞吐。**

- **2026-08-25 实测关闭第二口**（`ip link set enP2p1s0f0np0 down`，8655 tok prefill）：UP 1731 vs DOWN 均值 1734 tok/s（**+0.17%，零效应**）；decode 落在 4.6% 噪声内。社区帖 350077 的 2.2× 现象在本机不复现。
- **2026-11-15 物理拓扑订正与双轨实测**：`lspci` 看到的两条独立 PCIe Gen5 x4（域 `0000` 与 `0002`，单条 ~15.75 GB/s）其实是**同一物理口的两个孪生 function**（`enp1s0f0np0` / `enP2p1s0f0np0`）；第二个物理口 `…f1np1` 共享同样两条链路，故第二根线不可能加带宽。11-15 已给孪生口配双轨（`/etc/netplan/60-cx7-twin.yaml`，`192.168.201.0/24`，MTU 9000），`dsv41` 启用 `rail 0` + `rail 1` 且流量均分，但**实测无吞吐收益**：真实负载下每轨峰值仅 7.3 Gb/s（~6% x4），TP=2 交换受延迟而非带宽限制（详见 [`stacks/dsv41/notes.md`](../../stacks/dsv41/notes.md)）。

> 核心教训：**GB10 上任何来自他人机器的性能结论，在本机复现前都只是假设。**

## 7. 同行交叉验证与参考

对照论坛帖 379389（同构双机 V4-Flash）：2200 档 decode 持平、GPU rail −36%（对应墙插口约 −17%，因 `nvidia-smi power.draw` 仅覆盖整机 12–27%）、能效最优档同为 1700、温度在 2200 档仅降 0–2 °C（Grace SoC 恒 90–96 °C）。

- 复现脚本：[`scripts/gb10-clock-cap.sh`](../../scripts/gb10-clock-cap.sh)
- NVIDIA 论坛参考帖：379389（clock cap A/B）、350077 & 373628（QSFP/PCIe）、368025（CX7 固件回退）、348562（空载功耗）、364886（128 GB 内存分布）、352339（swap 导致硬锁）
