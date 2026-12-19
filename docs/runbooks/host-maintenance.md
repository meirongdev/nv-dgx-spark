# 宿主机维护（apt / 驱动 / 内核 / DKMS）

> Last updated: 2026-12-19
> **触发条件 / 目标**：对 S1（`100.97.87.120`）或 S2（`100.67.164.92`）执行 `apt upgrade`、NVIDIA 驱动/内核升级或 DKMS 清理前必须按本 SOP 执行。
> **当前良好基线（两台一致，2026-12-19）**：DGX OS `7.5.0`、kernel `6.17.0-1031-nvidia`（保留 `1029` / `1014` 回退）、driver `580.173.02` / CUDA 13.0、docker `29.6.2` / containerd `2.2.5` / nvidia-container-toolkit `1.20.3`、spark-attic `0.1.9`、swap `0`、`dpkg --audit` 干净、`dkms status` 每内核恰好一条记录。
> ⚠️ 宿主 `libnccl2` 两台不一致（S1 `2.31.2` / S2 `2.30.7`）。现在的 docker 栈用的是镜像自带的 NCCL（引擎日志显示 `2.30.7`），宿主这份不生效；但以后跑宿主侧的 NCCL 程序之前要先对齐。

## 铁律速览

| 铁律 | 原因 |
|---|---|
| 先 `sudo apt-get -s upgrade` 逐行看 `Inst` | CUDA sbsa 源与 Ubuntu 源同优先级 500；分支 pin **不覆盖** `libnccl*` 和 `nvidia-container-toolkit` |
| 动 apt 前先停推理栈（`make stop`；TP=2 两台一起停） | `network-manager` postinst 重启 NM，抖断 200G CX7 NCCL 链路 |
| 升级套 `tmux` + `--force-confold` | Tailscale 骑在 NM 托管上联口上，断线令 `dpkg` 吃 SIGHUP；`--force-confold` 保住静态 DNS |
| 删任何 nvidia 包前先看 `apt-mark showmanual \| grep nvidia` | 驱动链全标 `auto` 时 `autoremove` 会整套卸载 GPU 驱动 |
| 手敲 `dkms` 一律显式 `-a arm64` | 裸 `dkms` 默认 `aarch64` 会静默空转（包管理器自身注册成 `aarch64` 且单内核唯一时除外，见 §3） |
| 重启前必验 `/boot/initrd.img-<kernel>` 存在 | 2026-08-08 曾因 DKMS 冲突跳过 initramfs 险些变砖 |
| 升到 7.0 内核必须同时装 `nvidia-spark-grub-kho`，重启后 `/proc/cmdline` 要有 `kho=off` | 7.0 内核默认开 KHO，会预留一块 scratch 内存；内存紧时 `ibv_reg_mr` 这类长期 pin 会 `ENOMEM`，NCCL/RoCE 直接断（见包说明）。7.6 的 `dgx-spark-ota-update-meta` 依赖它，但只升内核的窄路径会漏掉 |
| 驱动版本一变，先让 spark-attic 重新验证再起栈 | atticd 只给已验证的驱动出借显示保留区；换驱动后静默不借，引擎回落普通内存，两台各少约 2 GiB（见 [gb10-tuning.md §5.1](../reference/gb10-tuning.md#51-显示保留区借给-cudaspark-attic)） |

---

## 1. 执行 `apt upgrade`（绝不在栈运行时跑）

200G CX7 链路 `enp1s0f0np0`（`192.168.200.x`）归 NetworkManager 托管；`tailscale0` 不归 NM 管但骑在 NM 托管的上联口 `enP7s7` 上。升 `network-manager` 会抖断 NCCL 和 SSH。

```bash
# 1) 操作机 Mac：停掉目标机器上的推理栈（TP=2 栈会停两台）
make stop

# 2) 先干跑并逐行审查 Inst，警惕跨分支 nvidia-driver / 单边 libnccl 升级
ssh -i ~/.ssh/vgio admin@<host> 'sudo apt-get update && sudo apt-get -s upgrade'

# 3) 确认无误后在节点 tmux 内升级（仅升内核时优先走窄路径：apt-get install linux-nvidia-hwe-24.04 ...）
ssh -i ~/.ssh/vgio admin@<host> 'tmux new-session -d -s aptup "sudo DEBIAN_FRONTEND=noninteractive \
  apt-get upgrade -y -o Dpkg::Options::=--force-confold \
  -o Dpkg::Options::=--force-confdef > /tmp/aptup.log 2>&1; echo EXIT=\$? >> /tmp/aptup.log"'
```

> apt 源必须为清华镜像（`ports.ubuntu.com` 实测 33 KB/s 并卡死），见 [china-network-mirrors.md](../reference/china-network-mirrors.md)。

**只升容器运行时（docker / containerd / toolkit，不重启机器）**：2026-12-19 总停机 7.8 min，其中装包加验证约 1.5 min，重新加载约 6 min；S1 的 `dockerd` 349 → 101 MiB。

```bash
P="docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin \
   nvidia-container-toolkit nvidia-container-toolkit-base libnvidia-container1 libnvidia-container-tools"
sudo apt-get -s install --only-upgrade $P            # 栈运行时干跑：只能出现这 9 个 Inst
sudo apt-get install --only-upgrade --download-only -y $P   # 栈运行时预先下载
make stop                                            # Mac：升 docker 会重启 dockerd（live-restore 是关的），容器全会退出
sudo DEBIAN_FRONTEND=noninteractive apt-get install --only-upgrade -y \
  -o Dpkg::Options::=--force-confold -o Dpkg::Options::=--force-confdef $P   # 节点 tmux 里跑
docker run --rm --gpus all --network none --entrypoint nvidia-smi <栈镜像> -L   # 验证容器能看到 GPU，再 make run
```

---

## 2. CUDA 源双驱动陷阱与 `apt-mark` 检查

CUDA sbsa 源与 Ubuntu 源同优先级 500，普通升级可能叠出第二套驱动分支。两台已装通用防护 `/etc/apt/preferences.d/99-local-nvidia-driver-branch-guard`（`Pin-Priority: -1` 匹配 `nvidia-driver-*`、`nvidia-dkms-*`、`nvidia-kernel-*`、`libnvidia-compute-*`，刻意放行 `nvidia-container-toolkit`）。**但它不拦 `libnccl*`**，仍须逐行看 `-s upgrade`。

删任何 nvidia 相关包前先钉死手动标记：

```bash
apt-mark showmanual | grep nvidia
sudo apt-mark manual nvidia-driver-580 nvidia-utils-580 nvidia-dkms-580 \
  nvidia-kernel-common-580 nvidia-kernel-source-580 libnvidia-compute-580 \
  nvidia-compute-utils-580
sudo apt-get -s autoremove          # 必须报 0 个可删才继续
```

---

## 3. DKMS 架构坑与清理流程

- **手敲命令铁律**：`dkms` 不带 `-a` 默认用 `aarch64`（`uname -m`），对注册在 `arm64` 下的记录会静默 `Skipping...`。手工删装旧记录必须显式带 `-a arm64`（或与 `dkms status` 显示一致的 arch）。
- **正常判据（2026-09-02 修订）**：`6.17.0-1031-nvidia` 在两台上由包管理器注册为 `aarch64`（单条唯一、5 个模块齐全），这是正常的。**危险信号是同一内核出现 `arm64` 和 `aarch64` 两条重复记录**，而非单条写成 `aarch64`。判据为「**每内核恰好一条**」。

清理重复记录或旧内核（停机窗口内逐台执行）：

```bash
# 1) 清旧内核（按 dkms status 实际 arch 显式指定 -a）
sudo dkms remove nvidia/<ver> -k <dead-kernel> -a arm64
sudo apt-get purge -y linux-{headers,image,modules,modules-extra}-<dead-kernel>

# 2) 若运行内核有重复记录，删多余的 aarch64 条目（DKMS 原地恢复原模块，无空窗）
sudo dkms remove nvidia/<ver> -k <running-kernel> -a aarch64
ls /lib/modules/<running-kernel>/updates/dkms/     # 必须仍是 5 个模块
dkms status                                        # 每内核恰好一条

# 3) 校验 5 个模块版本一致
for m in nvidia nvidia-uvm nvidia-modeset nvidia-drm nvidia-peermem; do
  modinfo /lib/modules/<running-kernel>/updates/dkms/$m.ko.zst | awk '/^version:/{print $2}'
done

# 4) 重启前铁律：确认 initramfs 存在
sudo update-initramfs -u -k <running-kernel>
ls -la /boot/initrd.img-*
```

> 不要试图卸载 `nvidia-dkms-580` 改用预编译模块：`nvidia-driver-580` 硬依赖它，`updates/` 与 `kernel/` 共存是 NVIDIA 的设计。

---

## 4. 易复发项（重点核查 S2）

- **S2 历来最易漏持久化配置**：静态 DNS、`/etc/fstab` 的 swap 注释、驱动 `manual` 标记三次均为 S2 独有缺口，改宿主配置时显式逐项查 S2。
- **`swapoff -a` 不持久**：确认两台 `/etc/fstab` 无启用的 swap 行（`swapon --show` 为空）。
- **snap 播种堵死 `dist-upgrade`**：`nvidia-desktop-default-snaps` postinst 下载 GNOME 运行时（5.25 KB/s）会卡住，直接 `snap abort <id>` + kill `seed-default-snaps.sh` 跳过（官方 postinst `if` 放行 `exit 0`）。
- 无自动驱动升级风险：`unattended-upgrades` 未安装，`nvidia-spark-run-apt-upgrade-once` 已有 done 标记。

---

## 5. 验收与回滚

### 验收（两台均通过再 `make run`）

```bash
# 节点内检查
uname -r                                                  # 预期内核版本
nvidia-smi --query-gpu=driver_version --format=csv,noheader
modinfo -n nvidia                                         # 指向 updates/dkms/
dkms status                                               # 每内核恰好一条
swapon --show                                             # 必须为空
nmcli -g ipv4.dns con show "Wired connection 3"           # → 223.5.5.5,119.29.29.29
getent hosts modelscope.cn                                # DNS 正常解析
dpkg --audit                                              # 必须无输出
spark-attic status                                        # ready + validated；驱动变了先按 gb10-tuning.md §5.1 重新验证

# 操作机 Mac：拉起推理栈并复验时钟锁与服务
make run && make test && make clock-cap-verify && make memwatch-status
```

### 回滚路径

- **新内核无法加载驱动或异常**：由于保留了前两版内核（`6.17.0-1029-nvidia` / `1014`）且重启前已确认 `/boot/initrd.img-*` 齐全，在 GRUB 选旧内核启动（⚠️ 无 BMC，若系统卡死需人到现场操作），开机后按 §3 清理问题内核包。
- **单边误升 `libnccl*` 或驱动分支**：立即停栈，用 `apt-cache policy <pkg>` 查两台版本差异并 `apt-get install <pkg>=<baseline-ver>` 降级对齐后再拉起 TP=2 栈。
