# 踩坑合集（Known Gotchas）

> Last updated: 2026-12-28
> Status: 生效事实
> 每一条都是在这套双机集群上真实付出停机或错结论代价换来的。排障前先扫目录。

## 目录

| # | 症状 / 主题 | 影响面 |
|---|---|---|
| [1](#1-单-rank-重启会制造僵尸-tp-组) | 单 rank 重启 → 僵尸 TP 组，`/health` 仍 200 | 所有 TP=2 栈 ⚠️ 最贵 |
| [2](#2-共用-gpu-节点的栈互斥抢内存) | 两栈同占一块 GPU → 整机 OOM 冻结 | 启停 / 切换模型 ⚠️ |
| [3](#3-nccl-warn--gid-table-changed-是既有噪声) | `NCCL WARN ... GID table changed` 每 ~45s 刷屏 | 读日志（无害） |
| [4](#4-s1-上的-docker-build-被静默强制走-xray-代理) | 国内镜像源「很慢」（实为代理绕道，90 倍差距） | 构建镜像 / `docker run` |
| [5](#5-上联-dhcp-不发-dns静态-dns-是承重的) | ModelScope / GitHub 不通但 Tailscale 正常 | 网络 / OS 升级 |
| [6](#6-modelscope--hf-cache-的符号链接必须是相对路径) | 容器内 `HFValidationError` | 下载权重 |
| [7](#7-ansible-220--docker---format-table-names) | `Syntax error in template` | Ansible + docker `--format` |
| [8](#8-从中国大陆拉镜像和模型) | 境外 registry 被墙或极慢 | 所有下载 |
| [9](#9-跨栈标识写死后会静默失效cot-字段kwarg-名model-名) | 跨栈标识硬编码 → 不报错，静默测错/验错（已发生 4 次） | 换栈 / 写跨栈工具 ⚠️ |
| [10](#10-sglang-与-tensorfold-接受任意-model-名) | 发错 model 名仍返回 200，不 404 | 身份闸门 / 网关路由 ⚠️ |
| [11](#11-tensorfold-读请求体有总时限慢上传回-400-incomplete-request-body) | 长会话随机 400 `incomplete request body` | 经 DERP 的远端客户端 / 网关 |

---

## 1. 单 rank 重启会制造僵尸 TP 组

**重启或删除 TP=2 栈的其中一个 rank，存活方会永久卡在 collective 里不退出**：容器保持运行、`/health` 与 `/v1/models` **照常返回 200**，但每一次真实生成都超时（2026-08-13 实测）。

任何单 rank 事件都会触发：单节点 OOM、CUDA 异常、单台重启、误手 `docker rm`。适用于当前所有跨两台节点的 TP=2 栈（`dsv41`、`glm53`、`hibrid48tp2`、`hibrid48tp2v52`）。

**正确做法：永远用 `make restart [STACK=<id>]` 成对移动两个 rank。**

⚠️ **Docker 形态下暂无自动兜底探针**：k3s 时代曾有检查「有请求在跑/排队但零迭代进展」的 liveness 探针；2026-09-20 卸载 k3s 后无等价常驻探针，僵死 TP 组需靠真实生成超时暴露。若将来重建探针，须遵守三条铁律：

1. **多节点 TP/PP 下，静态 HTTP 端点不是健康信号。**
2. **发真实请求的探针分不清「卡死」和「忙」**：v1 发 `max_tokens:1` 排在饱和队列后把健康 leader SIGKILL；健康检查必须读不排队的旁路指标且落在「进展」上。
3. **只在有正面证据时杀；数据缺失必须放行**：v2 把尚未生成的 histogram 指标当 0 导致刚 ready 误杀。误杀代价是完整重载，晚一分钟发现真卡死几乎无代价。

---

## 2. 共用 GPU 节点的栈互斥（抢内存）

GB10 统一内存 128 GB 由 CPU 与 GPU 共享，一个大模型栈即占掉 90–110+ GiB；在同一节点起两个栈会直接把整台机器 OOM 冻死（连 `sshd`/`tmux` 一起带走），而两台无 BMC/IPMI。

- **互斥判据是 `STACK_GPU_NODES` 节点集合相交**，而非全表互斥：TP=2 栈占 S1+S2 与一切栈互斥；S1 单机栈（如 `qwen38un`）与 S2 单机栈（如 `hibrid48`）互不冲突。
- **别用 `gpu_memory_utilization` 反推真实占用**：引擎预算之外还有 ~15–20 GiB 宿主常驻开销，判断余量只看 `free -h` 的 `available`（各栈实测占用见 [stacks.md](stacks.md) 与各自 `recipe.yaml`）。
- **永远通过 `make run [STACK=<id>]` 启动**：preflight 遍历全注册表做节点相交自检并打印「已检查」与「跳过（节点不相交）」。容器默认不设 `--restart` 防重启撞车。

---

## 3. `NCCL WARN ... GID table changed` 是既有噪声

每约 45 秒在 `roceP2p1s0f0` 上出现一次，可回溯至 2026-06-05，与编排器无关。读日志时过滤忽略即可。

---

## 4. S1 上的 `docker build` 被静默强制走 xray 代理

S1 的 `~/.docker/config.json` 设有 `proxies.default` → `http://172.17.0.1:10809`，docker **客户端**会向每次 `docker build` 与 `docker run` 注入 `HTTP(S)_PROXY`。国内源被迫绕道国外，实测同一清华源 **18 KB/s（经代理）vs 1.6 MB/s（直连），慢 90 倍**，症状酷似「镜像源很慢」。

- `--build-arg http_proxy=` 仅救纯 HTTP（apt），救不了 HTTPS 的 `uv`/`pip`；Dockerfile `ENV` 亦不可靠。
- **修法**：构建期间移开 `~/.docker/config.json`（纯客户端配置，不重启 daemon，不影响在跑推理容器；带 `trap ... EXIT` 恢复的脚本见 `benchmarks/aider-polyglot-deepseek-v4-flash-2026-08-01/build_noproxy.sh`）。`docker run` 需在脚本中显式清空代理变量（见 `stacks/qwen38/launch.sh`）。
- registry `pull` 走 daemon，不受 `~/.docker/config.json` 影响。

---

## 5. 上联 DHCP 不发 DNS，静态 DNS 是承重的

实验室 DHCP（`10.14.20.1`）**不下发 DNS**；`tailscale0` 的 MagicDNS 只解析 tailnet 域名。缺少静态 DNS 会表现为「**ModelScope / GitHub 全部 SERVFAIL，但 Tailscale 正常**」。

两台均通过 `nmcli con mod "Wired connection 3" ipv4.dns "223.5.5.5 119.29.29.29"` 持久化。诊断：`nslookup <域名> 223.5.5.5` 通而裸 `nslookup <域名>` 不通即命中此坑。`apt upgrade` 时必须带 `--force-confold` 并在升完 NM 后复验（[host-maintenance.md](../runbooks/host-maintenance.md)）。

---

## 6. ModelScope / HF-cache 的符号链接必须是相对路径

`snapshot_download`（及 HF cache）可能写出**绝对符号链接**。挂载进容器不同路径后链接悬空，引擎将其当作 HF repo id 并崩溃报 `HFValidationError`。

- **预防**：一律用 `--local_dir` 而非 `cache_dir` 落真实文件，下完用 `find <dir> -type l` 核对无悬空链接。
- **修复**：改为相对软链（`ln -snf Qwen3___6-35B-A3B-FP8 Qwen3.6-35B-A3B-FP8`）。

---

## 7. Ansible 2.20 + Docker `--format 'table {{.Names}}…'`

Ansible Jinja2 会吞掉 `{{.Names}}` 并报 `Syntax error in template`。透过 `ansible -a` 调用 `docker` 时去掉 `--format` 或转义为 `{{ '{{' }}.Names{{ '}}' }}`；或直接用 `ssh`（如 `Makefile` 的 `node-exporter-status`）。

---

## 8. 从中国大陆拉镜像和模型

两台节点位于中国大陆，境外 registry 多不可达或极慢；节点各自国内下行直拉即可（ModelScope / daocloud ~10 MB/s+），无需中转。

- **Docker 镜像**：热门官方组织用显式前缀 `docker.m.daocloud.io/<image>` + `docker tag`（`/etc/docker/daemon.json` mirror 常回落失败）；ghcr.io / nvcr.io 用南大源 `ghcr.nju.edu.cn` / `nvcr.nju.edu.cn` 并比对上游 config digest。
- **权重**：ModelScope `--local_dir` + HF revision manifest 校验（禁用 `hf-mirror`，大 `*.safetensors` 必 reset）。
- **节点间拷贝**：走 200G 内网 `192.168.200.x`（~390 MB/s，先 `ssh-keyscan`），勿经 Tailscale DERP 中转（~0.15 MB/s）。
- 完整通道表与排错见 [china-network-mirrors.md](china-network-mirrors.md)。

---

## 9. 跨栈标识写死后会静默失效（CoT 字段、kwarg 名、model 名）

> **这是一整类事故**，曾以四种形态发生：**工具或配置写死了当前主力栈标识，换栈后不报错、不崩溃，只是安静返回错误结论。**

| 日期 | 写死的东西 | 表现与代价 |
|---|---|---|
| 2026-08-15 | CoT 字段 `reasoning_content` vs `reasoning` | 读到 `None`，与「thinking 没生效」同形 → 误判 parser 坏了写进文档 |
| 2026-09-02 | `bench_full.py` 的 `thinking` vs `enable_thinking` | 服务端 200，CoT 一字未关 → 跨栈对照整个作废 |
| 2026-09-03 | `gb10-clock-cap.sh` 的 model 名 | 服务端 400 但 `curl` rc=0 → 拿空载采样打印「锁生效」，唯一判据静默失效 24h |
| 2026-09-19 | codex `base_url` + 手抄 `modelProviders` 名单 | 文档写「已切换」，CLI 连到已停端口或切不到新栈 |

### 9.1 CoT 字段差异

`/v1/chat/completions` 的 CoT 字段取决于引擎与 reasoning parser（如 `dsv41` / `qwen38un` / `qwen38` 在 `reasoning_content`，而 `hibrid48*` / `glm53` 在 `reasoning`；实时清单见 [clients.md](clients.md)）。同一模型换引擎构建 CoT 字段也可能变。稳妥读法：`msg.get("reasoning") or msg.get("reasoning_content") or ""`；`/v1/responses` 统一走 `type:"reasoning"` 输出项。

### 9.2 关思考 kwarg 差异

不同栈分别用 `chat_template_kwargs.enable_thinking`、`thinking` 或 `reasoning_effort`（甚至关不掉，如 `glm53` 最低 `low`）。写错名服务端通常直接 200 忽略。以 `make info STACK=<id>` 或 `STACK_THINK_OFF` 为准。

### 9.3 写跨栈工具的五条硬规则

结构性根治已落地在 `stacks/` 注册表（[stacks/README.md](../../stacks/README.md)），新写任何跨栈工具仍须遵守：

1. **绝不在工具里写栈默认值**：从 `stacks/PRIMARY` 与 `stack.env` 推导；临时切目标收参数（`STACK=` / `CAP_STACK=`）。
2. **判据必须验证真实产物**：`curl` 退出码不算（400 也是 rc=0），必须验 `completion_tokens` / 采样点数。
3. **没跑成就硬失败（非 0 退出）**：绝不打印可能被误读为「通过」的数字。
4. **分不清「通过」和「没跑」的检查器比没有更糟**：如 `mem-watch.sh` 停不掉就 `exit 3`。
5. **负向用例与正向用例同等重要**：传错模型名/栈名必须响（如 `CAP_MODEL=不存在 bash scripts/gb10-clock-cap.sh verify` 必须非 0）。

---

## 10. SGLang 与 TensorFold 接受任意 model 名

**「model 名写错会被 404 挡住」只在 vLLM 成立，在 SGLang 和 TensorFold 上不成立：**

- **SGLang（`qwen38un`）**：发任意假名字（如 `totally-bogus-model-xyz`）返回 **HTTP 200**，原样回显假名字并照常生成；未知 `chat_template_kwargs` 静默忽略。
- **TensorFold（`dsv41`）**：发任意名字（如旧主力 `qwen3.8-flash-next-tp2`）同样返回 **HTTP 200**，并在响应里把 `model` 字段改写成真名 `DeepSeek-V4.1-Flash-1017` 照常作答。

**代价**：复用端口（如 `:8000`）换栈时，下游网关路由/定时任务不会报错也不会触发 fallback，而是被静默切换成另一个模型（思考开关与 CoT 字段全不同）。

**正确做法：校验身份必须显式比对 `/v1/models`，绝不依赖生成请求报错：**

```bash
SERVED=$(curl -s "http://localhost:$PORT/v1/models" \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['data'][0]['id'])")
[ "$SERVED" = "$MODEL" ] || { echo "身份不符: $SERVED != $MODEL"; exit 3; }
```

`stacks/_lib/stackctl.sh` 的 `stack_assert_served_name` 与 `scripts/gb10-clock-cap.sh` 已内置此闸门。

---

## 11. TensorFold 读请求体有总时限，慢上传回 400 `incomplete request body`

**现象**：codex 等客户端长会话里随机报 `{"error": {"message": "incomplete request body", "type": "invalid_request_error"}}`，参数无误、短对话正常。

**根因**：TensorFold 读请求体的总时限写死为 **`30 s + Content-Length ÷ 64 KiB/s`**（`zig/src/server/http_deadline.zig` 的 `Policy`，无命令行旗标），超时即回 400 并断开。客户端经 Tailscale DERP 中继时上传常只有 8–120 KB/s，而 codex 每轮重发整段历史（几万 token ≈ 数百 KB），会话越长越容易踩线。S1 是硬 NAT（`tailscale netcheck`：`MappingVariesByDestIP: true`、无 PortMapping、无 IPv6），远端 Mac 到 S1 常年走 DERP(hkg)。

**复现（2026-12-19，S1 本机 loopback）**：600 KB 体以 `curl --limit-rate 10k` 上传，直连 `:8000` 在 **40.0 s** 回 400、只收到 410 KB（时限 30 + 600000/65536 ≈ 39.2 s）。

**修法**：远端客户端改走 S1 上的 nginx 缓冲入口 **`:8001`**（`make ingress-install`）。nginx 先收完整个请求体（只限两次读之间停顿 ≤ 300 s，不限总时长），再经 loopback 转给引擎；响应不缓冲，SSE 照常。同一 600 KB @ 10 KB/s 经 `:8001` 58.6 s 后 200 并真实生成；Mac 经 DERP 450 KB @ 8 KB/s 55 s 后 200。验收 `make ingress-test`（`DIRECT=1` 同时对照 `:8000`）。

- ⚠️ 入口必须给上游加 `X-Forwarded-For`：无 key 的 TensorFold 把「loopback 且无转发头」的调用者当本机管理员（取消他人请求、清 prompt cache、删存储状态）。`make ingress-test` 末尾断言经入口取消请求得 `403 loopback_only`。
- nginx 访问日志 `/var/log/nginx/dgx-ingress.log` 保留真实客户端 IP，`rt − urt` ≈ 上传耗时，可直接判断「慢在上传还是慢在引擎」。
