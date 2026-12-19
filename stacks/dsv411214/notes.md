# dsv411214 — DeepSeek-V4.1-Flash-1214 TP=2 (TensorFold Zig): operating notes and history

> **为什么**选择此 recipe 与各项参数见 `recipe.yaml`；本文件记录运维要点与实测经过。

## At a glance

- **DeepSeek-V4.1-Flash-1214 TP=2** (`dsv411214`, **primary** since 2026-12-19, S1+S2):
  MiaAI-Lab v1.4.5 (`e3571c7a`), `Mia-AiLab/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw` (EXL3 `mul1`, 2.92 bpw, ~199 GiB) +
  1214 专属 Engram 双表 (~189 GiB 原始 → 按 rank 打包各 ~94 GiB，`io_uring` + `O_DIRECT` + 25 ms NVMe keepalive)，
  上游 `ashhart/TensorFold @ 83b5b7f1` + patches `0001–0110`，
  `CONTEXT=1048576`（原生 1M），`POOL_TOKENS=2097152`（2M 共享 FP8 MLA KV 池，`1,790 B/tok`，`3.50 GiB/rank`，其中 1.97 GiB 放在 spark-attic 借出的显示保留区；4 路同时跑时每路最多 512K），
  `PARALLEL=4`（含全槽前缀缓存 `SESSION_SLOTS=1` + 64 GiB NVMe `/sessions`），
  `VISION=1` 且 `VISION_ON_WORKER=1`（GPU vision/video sidecar `dsv41-vision` 跑在 S2 `192.168.200.102:18950` 经 200G CX7 通信），`LOOP_GUARD=1`。
- 同时暴露 OpenAI (`/v1/chat/completions`, `/v1/responses`) 与 Anthropic (`/v1/messages`, 含 `thinking.type: "adaptive"`) 路由，监听 `100.97.87.120:8000`。

## Operating notes

- 上游 recipe 目录位于 S1 `/home/admin/dsv41-1214-recipe/`，本地偏离仅放在 `stacks/dsv411214/local.sh`（同步至 `scripts/local.sh`）。
- 生命周期统一走 `make run/stop/restart/status/logs/test STACK=dsv411214`（省略 `STACK=` 即操作主力栈）。`launch.sh` 会提前注入 `PATH="$HOME/.local/bin:$PATH"` 与 `HF_HUB_OFFLINE=1`（上游 `config.sh` 会还原调用者已有 `PATH`，单靠 `local.sh` 改 `PATH` 不生效）。
- 重建镜像必须先跑 `stacks/dsv411214/build-image-local-git.sh`（经本地 `172.17.0.1:19418` 离线 SHA-256 校验 tarball + 清华 APT/PyPI + 复用既有 `0.17.0` `/opt/zig`），再以 `HF_HUB_OFFLINE=1` 跑上游 `prepare.sh`（`triton-ref-c4646171` 与 `triton-tools-c2ff5c72` 已预置在 S1 `~/.cache/dsv41-tensorfold/`）。
- 节点常驻双层内存保护：上游 `scripts/memguard.sh`（2.0 GiB / 4 s，硬线 1 GiB）+ 本仓 `dgx-memwatch@dsv411214`（warn 3% ≈ 3.63 GiB / crit 2% ≈ 2.42 GiB × 10）。
- ⚠️ 服务运行中绝不向 S1 拷大文件或构建镜像；重启或切栈前确认旧栈 `qwen38-watchdog` 保持禁用状态（`/home/admin/.qwen38-watchdog.disabled-20261219`）。
- ⚠️ **改 `CONTEXT` / `POOL_TOKENS` / `PARALLEL` / `DRAFTS` 会让下次启动重跑 `prepare.sh`**（`prepared_state` 指纹变了），两个 rank 依次重新枚举 Triton AOT 需求，实测约 20 min，哪怕最后 `compiled: 0`。这类改动的停机按约 27 min 预算；配置不变时重启约 6 min。
- `local.sh` 要手动同步：先备份 S1 上的 `scripts/local.sh`，再 `scp stacks/dsv411214/local.sh` 过去。`make run` 的 preflight 会比对两边的 sha256，不一致就拒绝启动。

## History

### 2026-12-19 10:10 — 两台只升 docker / containerd / nvidia-container-toolkit

- 只升 9 个包：`docker-ce`、`docker-ce-cli`、`containerd.io`、buildx、compose 插件，以及 `nvidia-container-toolkit`（含 base 和 `libnvidia-container*`）。
  `apt-get -s` 干跑确认每台恰好 9 个，不删包、不新装，也不涉及驱动、NCCL 或 NM；在栈运行时先 `--download-only` 下好（84.6 MB，几秒）。
  10:10:23 `make stop` 后两台在 tmux 里 `--force-confold` 安装，都是 `EXIT=0`。日志在 `/home/admin/docker-upgrade-20261219.log`。
- **结果**：两台都是 docker 29.6.2、containerd 2.2.5、toolkit 1.20.3（原来 S1 toolkit 1.20.0、S2 1.19.1，不一致）。S2 的 toolkit 从 1.19 升上来，旧版 `/etc/systemd/system/nvidia-cdi-refresh.*` 被当作过时 conffile 删掉，改用包自带的单元，状态是 enabled/active。
  GPU 容器测试 `nvidia-smi -L` 能看到 GB10；`spark-dashboard` 和 `node-exporter` 靠 `unless-stopped` 自动起来了。S1 的 `dockerd` RSS 349 → 101 MiB。
- 配置没变，所以启动没有重跑 `prepare.sh`（日志里是 `Ready: … and assets`）。**停机 7.8 min**（10:10:23 → 10:18:13，加载 335.8 s）。
  引擎记账：最坏服务点 5.89 → 6.28 GiB，加载完 S1 7.89 → 8.28 GiB。恢复后 S1 8.00 / S2 6.77 GiB，看门狗读数 6.56% / 5.56%；两台 spark-attic 都借出 2044 MiB，实际生成 21 tok，正常。

### 2026-12-19 09:42–10:08 — KV 池 1.5M → 2M

- `local.sh` 改为 `POOL_TOKENS=2097152`；S1 上的旧版本备份为 `scripts/local.sh.bak-20261219-pool1.5M`。
- **停机 26.6 min**（09:42:17 → 10:08:53）：配置指纹变了，启动时重跑 `prepare.sh`，两个 rank 依次重新枚举 Triton AOT 需求约 20 min（`compiled: 0`），加载 354.7 s。
- **引擎记账**：池 3.50 GiB，其中 1.97 GiB 在显示保留区，留在内存里的是 1.53 GiB（1.5M 时 0.86 GiB）。最坏服务点 5.89 GiB（1.5M 时 6.48；装 spark-attic 前 3.75）。
  加载完可用内存 S1 7.8 / S2 6.8 GiB（1.5M + spark-attic 时 8.3 / 7.4）。实际生成正常。
- **同一时段（09:41，栈不停服）的宿主清理**：删掉 S1 `/dev/shm` 里没人用的 `psm_*`（184 MiB）；两台 `disable --now` `multipathd`（含 socket，没有 multipath 设备）和 `fwupd-refresh.timer`，停 `fwupd`（`fwupdmgr` 时按需拉起）；
  S2 的 admin 用户和 S1 一样 mask pipewire 一组服务。实测 S1 +0.16、S2 +0.04 GiB。日志 `~/mem-cleanup-20261219.log`。

### 2026-12-19 09:27–09:35 — 两台装 spark-attic，KV 池借用显示保留区

- **做法**（通用部分见 [gb10-tuning.md §5.1](../../docs/reference/gb10-tuning.md#51-显示保留区借给-cudaspark-attic)）：发行版 0.1.9 没有驱动 `580.173.02` 的 shim，在 Mac 上用 zig 0.17.0 自编（`sha256 239899a3…`），先停栈再在两台 `install.sh --from /root/spark-attic`（`ATTIC_MODES=heap`）。heap 模式验证通过，`attic.service` 已 enabled；安装日志在 `/home/admin/spark-attic-install-20261219.log`。
- **停机**：09:27:54 `make stop` → 09:35:35 恢复服务，约 7.7 min（加载 336 s，首次是 567.8 s）。
- **效果**（拿引擎自己的启动记账和上次启动比）：rank 0 的 KV 池有 1.77 GiB 进了保留区，留在内存里的只剩 0.86 GiB（原来 2.62 GiB）。加载完可用内存 S1 **5.75 → 8.48 GiB**、S2 **5.4 → 7.4 GiB**，最坏服务点 3.75 → 6.48 GiB。
  恢复服务后看门狗读数 S1 6.71%、S2 6.00%（之前 3.58% / 2.60%）。两台 `lent_mib=2044`、`clients=1`；实际生成一次 52 tok，正常。
- **注意**：之前稳态比刚加载完低 1.5–2 GiB（缓存逐渐长大），过几小时要再看一次实际余量。`SPARK_ATTIC=auto` 下 atticd 不可用时会静默改用普通内存，所以换驱动、重装系统后要检查启动日志里有没有 `borrowing`。

### 2026-12-19 09:18 — S1 去桌面（与 S2 一样无头）

- **做了什么**（S1 脚本 `/home/admin/s1-headless-20261219.sh`，日志 `/home/admin/s1-headless-20261219.log`，栈不停服）：
  `systemctl set-default multi-user.target`；停 `gdm`（登录界面 + Xorg + gnome-shell + gsd-*，GPU 进程表只剩 `tensorfold-dsv41`）；
  `disable --now` `xrdp` / `xrdp-sesman` / `gnome-remote-desktop`；`snap stop --disable cups`；停 `colord`、`accounts-daemon`；
  admin 用户（linger）`systemctl --user mask --now` pipewire / pipewire-pulse（含 socket）/ wireplumber / filter-chain / snapd-desktop-integration，停 xdg 门户。
- **没动**：xray（cron `@reboot` 拉起）与 privoxy、`ac-guard`、`dgx-dashboard`（挂在 `default.target.wants`，换默认目标后开机照常起）、avahi（仅 4 MiB）、fwupd、multipathd、dockerd（358 MiB，重启要停栈）。
- **效果**：空闲时 `MemAvailable` **4.12 → 4.35 GiB（+0.23 GiB）**，远低于按 RSS 估的 ~1 GiB（桌面进程 RSS 大多是共享库页，按进程重复计数）。
  之后实发生成 59 tok 正常，`/v1/models` = `DeepSeek-V4.1-Flash-1214`，`dgx-memwatch@dsv411214` active。
- **回滚**：`sudo systemctl set-default graphical.target && sudo systemctl enable --now xrdp xrdp-sesman gnome-remote-desktop && sudo systemctl start gdm && sudo snap start --enable cups`；
  `systemctl --user unmask pipewire.socket pipewire-pulse.socket pipewire.service pipewire-pulse.service wireplumber.service filter-chain.service snap.snapd-desktop-integration.snapd-desktop-integration.service`。

### 2026-12-19 — 从线上 `qwen3.8-flash-next-tp2` (kit v5.4) 切换至 `dsv411214`

- **下载与校验**：在 S2 用 `fast-fetch.py`（`POSIX_FADV_DONTNEED`）经 ModelScope 直连下载 EXL3 2.92bpw（46/46 LFS + 20 小文件，199 GiB）与 1214 Engram 分片 47/48（190 GiB），逐片对齐 HF SHA-256（`weights-manifest.json`）；停旧栈后经 200G CX7 同步到 S1（EXL3 97s / Engram 229s，零差异校验通过）。
- **构建与准备**：先停线上 `qwen38-flash-next-cluster`（v5.4）并禁用 `qwen38-watchdog` + 重启双机 `polkit`（释放至 S1/S2 各 117 GiB 可用）；在 S1 用离线 tarball 构建 `tensorfold-dsv41:dsv41-mul1-tp2-b8fada8cbca9`（`tf.hash=b8fada8cbca9`，109 个 patch 零冲突），`prepare.sh` 完成镜像同步 S2、双 rank Engram 打包回读验零差异（`200004 rows, 0 differ`）、1M `rope.bin` 与 134 组 `sm_121` Triton AOT cubin 编译。
- **切流与内存**：`make switch TO=dsv411214` + `make run` 首次启动耗时 **567.8s**（含权重加载 333s、写盘 `prepared` 缓存 81s、Zig 校准 22.4s）。`VISION_ON_WORKER=1` 使双机加载后余量对称：**S1 `5.3–6.0 GiB` / S2 `5.4 GiB`**；后续 128K prefill + C=4 全程 155 次 2s 采样最低点 **S1 `4.28 GiB` / S2 `3.80 GiB`**。`dgx-memwatch@dsv411214` 已上线（阈值调为 `warn 3% / crit 2% × 10`）。
- **验收与实测**：
  - `make test STACK=dsv411214`：`/v1/models`、thinking 开关与 `reasoning_content` 负验证、`/v1/responses` 7 档 effort 全 200、`/v1/messages` (`disabled`+`adaptive`) 全 200、RoCE `rocep1s0f0` 360 tok 发送 `256 MB`、上游 `tools/validate.py`（text/thinking/tool call & round-trip/S2 图像/21.8K 长上下文 `7.5s`）均通过；容器内 PyAV 视频测试通过（`'Red at first, blue later.'`）；仅 `validate.py` `concurrent==solo` 逐字节比对 6/8 一致（`EXPERT_TOPP=0.85` 批量浮点舍入）。
  - `make clock-cap-verify`：300 tok 实测双机对称锁频（`head max=2177 mean=2169`，`peer max=2190 mean=2179`）。
  - 完整吞吐与 128K Needle 基准见 [`benchmarks/dsv411214-2026-12-19/README.md`](../../benchmarks/dsv411214-2026-12-19/README.md)（与 MiaAI-Lab README 高度吻合，`tools/bench.py` C=4 聚合中位 `125.3 tok/s` 反超 README `119.3`，Needle 8K/32K/128K 3/3 全过）。
  - **机器 B（`mbpm5.local`）客户端**：`qwen-model-switch.sh` 已切至 `DeepSeek-V4.1-Flash-1214`（ctx `1048576`）并已向 `~/.qwen/settings.json` 的 `modelProviders.openai` 补齐条目（切换前已备份为 `~/.qwen/settings.json.bak-20261219-pre-dsv411214`）；实发请求验证返回 `'DGX-1214-OK'`（`8 tok`）。机器 A 与 homelab LiteLLM 路由待按需跟进。
