# DGX Spark Changelog

> Last updated: 2026-12-30
> 重大基础设施变更与主力栈演进，一条一行，按时间倒序。
> 还剩什么没做见 [ROADMAP.md](ROADMAP.md)；当前架构与栈表见 [ARCHITECTURE.md](ARCHITECTURE.md) 与 [reference/stacks.md](reference/stacks.md)。

| 日期 | 变更 |
|---|---|
| 2026-12-30 | **`dsv411214` 崩溃 / 重启后自动恢复**：S1 上的 `dgx-recover@dsv411214` 每 20 s 看两台容器，崩了约 1 分钟后成对拉起，一小时最多 3 次；`make stop` 和内存看门狗停的不拉。真崩溃演练待做（[规则](reference/auto-mitigation.md)） |
| 2026-12-30 | **删除 `glm53` 与 `gemma`**：注册表、基准与文档条目，以及两台节点上的 GLM-5.3-Flash 权重、镜像和缓存（每台 198 GB）；`test-preflight.sh` 改用合成的双节点夹具 |
| 2026-12-30 | **`dsv411214` 重建镜像（`20b187c81cd9`）**：历史思考里的逐字循环只进 prompt 一次（合成对话再循环 8/24 → 0/24）；思考模式忽略客户端 `temperature`；合入 7 个上游 PR，每轮 −0.5% ~ −0.8%；停机 17 min（[notes](../stacks/dsv411214/notes.md) · [基准](../benchmarks/dsv411214-rebuild-2026-12-30/README.md)） |
| 2026-12-30 | **`dsv411214` 按 35 h 生产日志做零重建调优**：默认回复上限 262144 → 65536（4 条循环回复曾占 11% 请求时间）；引擎其他线程移出主线程的核（每轮 −0.15 ms）；`L2PF_X_MB` 16 → 9（每轮约 −0.5 ms）；停机 90 s（[notes](../stacks/dsv411214/notes.md) · [基准](../benchmarks/dsv411214-2026-12-30/README.md)） |
| 2026-12-28 | **`dsv411214` 三轮深度调优（v1.6.1+ `0136–0162` + `STREAM_SEARCH` / `08b9b16b7195`）**：冷启 `144.5→38.6 s`、32K/128K 冷 prefill `3,488 / 3,393 tok/s`（+23–26%）、JsonCopy +22.5%、C=1 `61.0` / C=4 峰 `136.7 tok/s`、`make test` 8/8 全过，清 ~200 GiB（[notes](../stacks/dsv411214/notes.md)） |
| 2026-12-19 | **S1 加 nginx 请求缓冲入口 `:8001`**：TensorFold 读体时限 30 s + size/64 KiB/s，DERP 慢上传致长会话 400；经入口 600 KB @ 10 KB/s 实测 200，`:8000` 不动、不停服（[gotchas #11](reference/gotchas.md)） |
| 2026-12-19 | **`dsv411214` KV 池 1.5M → 2M + 双机升容器运行时**：4 并发每路 512K（1.97 GiB 放在保留区）；docker 29.6.2 / containerd 2.2.5 / toolkit 1.20.3 两台对齐；改池触发 AOT 重新枚举，停机 26.6 min（[notes](../stacks/dsv411214/notes.md)） |
| 2026-12-19 | **两台改为无头 + spark-attic 借出显示保留区**：S1 去桌面（+0.23 GiB），自编 580.173.02 驱动 shim，每台借出 2044 MiB 给 KV 池；加载完余量 S1 5.75→8.48、S2 5.4→7.4 GiB（[gb10-tuning.md](reference/gb10-tuning.md)） |
| 2026-12-19 | **主力栈升级：`dsv41` → `dsv411214`（DeepSeek-V4.1-Flash-1214 EXL3 2.92bpw, MiaAI-Lab v1.4.5）**：1M ctx / 1.5M KV（1,790 B/tok）+ S2 卸载 vision/video sidecar；C=4 125.3 tok/s、Needle 128K 3/3 全过（[notes.md](../stacks/dsv411214/notes.md) · [基准](../benchmarks/dsv411214-2026-12-19/README.md)） |
| 2026-12-18 | **文档与 `AGENTS.md` 分层重构**：根 `AGENTS.md` 瘦身至 ≤ 8 KB + 拆出 `stacks/`/`docs/`/`benchmarks/` 局部上下文；`docs/` 按 R1–R8 分层并补 `scripts/check-docs.py` |
| 2026-11-17 | **看门狗两位小数精度修复 + `dsv41` T1/T2 落地、T3 撤回**：修复 `CRIT_PCT` 向下取整导致 3.3 GiB 误停；S1 xrdp 断连 1h 自动清会话（[tuning-cn.md](../stacks/dsv41/tuning-cn.md)） |
| 2026-11-15 | **S2 带载两次断电 + 双机重装 2,200 MHz 限频 + `dsv41` 调优**：CX7 双轨 + `POOL=2M` + 8 路试运行；`CLAUDE.md` 首次精简迁为 `AGENTS.md`（[notes.md](../stacks/dsv41/notes.md)） |
| 2026-11-14 | **主力栈切换：`hibrid48tp2v52` → `dsv41`**：DeepSeek-V4.1-Flash-1017 EXL3 2.9 bpw + Engram，TensorFold Zig 引擎 TP=2，S1 启用 NFS 导出（[notes.md](../stacks/dsv41/notes.md)） |
| 2026-10-27 | **内存看门狗迁为节点驻留 systemd**：`dgx-memwatch@<stack>` 跑在 head，对端走 200G 内网，脱离 Mac 与 Tailscale（[auto-mitigation.md](reference/auto-mitigation.md)） |
| 2026-10-22 | **主力栈切换：`hibrid48tp2` → `hibrid48tp2v52`**：myllmbox kit v4.1 升 v5.2（K≤7 动态 MTP），同权重 A/B 开 thinking 单流 +14~15%、c64 601→753 tok/s |
| 2026-09-30 | **主力栈切换：`qwen38un` + `hibrid48` → `hibrid48tp2`**：回归双机 TP=2，单流快 1.37×/2.35×，c64 达 562 tok/s；B 机清理停机旧 profile |
| 2026-09-28 | **S2 单机栈切换：`fndgx` → `hibrid48`**：bilikaz v4 配方同模型 A/B 提速 1.27–1.41×、质量无回退，`fndgx` 退役 |
| 2026-09-20 | **彻底卸载 k3s 与 Cilium，回归纯 Docker**：删除 `qwen38fn`/`v4flash`；互斥改为按 `STACK_GPU_NODES` 节点相交；双机卸载时钟上限（[决策](decisions/k3s-orchestrator-retired.md)） |
| 2026-09-19 | **建立 `stacks/` 数据驱动注册表 + 两轮单日换栈**：`qwen38fn` → `glm53` → `qwen38un`（SGLang 单机）；`make switch` / `stack-table.py` 机械防漂移上线 |
| 2026-09-03 | **换栈事故复盘与 `clock-cap-verify` 加固**：连出三次跨栈硬编码静默失效，催生 [stack-switch.md](runbooks/stack-switch.md) 与负向用例回归 |
| 2026-09-02 | **主力栈切换：`v4flash` → `qwen38fn` + OS 升 `6.17.0-1031-nvidia`**：窄路径升级避开单边 NCCL 漂移（[host-maintenance.md](runbooks/host-maintenance.md)） |
| 2026-08-25 | **双机对称 2,200 MHz GPU 限频落地 + 否决第二根 QSFP 线 + Prometheus 告警回校**：GPU rail -36%、decode 噪声内；A1–A3 按实测否决/删除 |
| 2026-08-15 | **S2 首次硬件断电复盘 + 内存看门狗上线 + 拆分 `CLAUDE.md`**：确认无 BMC 且 WoL 失效，实测否决 k8s cgroup 内存上限（[复盘](records/2026-08-15-s2-power-loss.md)） |
| 2026-08-13 | **V4-Flash 迁入双机 k3s + Cilium；否决 ClusterMesh**：单 rank 重启僵尸 TP 组事故催生三条探针铁律 |
| 2026-08-05 | **V4-Flash 全轴基线 + 否决论坛 NVFP4-KV 配方**：确立五大压测陷阱与内容驱动吞吐口径（[benchmarking.md](reference/benchmarking.md)） |
| 2026-08-01 | **DeepSeek-V4-Flash aider-polyglot Python 34 题实测**：确认 diff 行号算错是格式问题，换 whole 格式达 82–88% |
