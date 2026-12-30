# Scripts

> 跨栈运维工具、看门狗、检查器与纯本地回归测试。**原则：任何跨栈脚本不得硬编码栈默认值，统一从 `stacks/PRIMARY` 与 `stacks/*/stack.env` 读取**（见 [`stacks/README.md`](../stacks/README.md)）。
> 本表由 `scripts/check-docs.py` `SYNC` 自动对账，新增或删除脚本须同步更新本页。

## 文档与注册表治理

| 脚本 | 用途 | 入口 |
|---|---|---|
| `stack-table.py` | 校验 `stacks/` 注册表自洽，并将栈表渲染进 `AGENTS.md` / `README.md` / `docs/reference/stacks.md` / `docs/reference/clients.md` | `make stack-table` · `make stack-check` |
| `check-docs.py` | 校验 `docs/RULES.md`（R2–R8、全仓链接/锚点、`make` 目标、`SYNC` 对账、`Last updated` 时效与 `--health` 体检） | `make docs-check` · `make docs-health` |
| `stack-switch.sh` | 切换主力栈：停旧 → 改 `PRIMARY` → 起新（失败回滚）→ 重生成表格 → 切 Qwen 默认 → 打印人工清单 | `make switch TO=<id>` |

## 运行态守护与 GB10 主机控制

| 脚本 | 用途 | 入口 |
|---|---|---|
| `mem-watch.sh` | 宿主机级 `MemAvailable` 看门狗（每节点独立去抖 + 两位小数精度 + 停机自检），防 GB10 统一内存整机 OOM | `make memwatch` · `make memwatch-check` |
| `memwatch-node.sh` | 将 `mem-watch.sh` 部署为栈 head 上的 systemd `dgx-memwatch@<stack>`（对端走 200G，脱离 Mac/Tailscale） | `make memwatch-install` / `status` / `reset` / `uninstall` |
| `stack-recover.sh` | 崩溃或机器重启后把两端成对拉起的常驻循环；判断规则见 [auto-mitigation.md](../docs/reference/auto-mitigation.md) §4 | 由 `recover-node.sh` 安装 |
| `recover-node.sh` | 将 `stack-recover.sh` 部署为栈 head 上的 systemd `dgx-recover@<stack>` | `make recover-install` / `status` / `uninstall` |
| `gb10-clock-cap.sh` | 双机对称管理 2,200 MHz GPU 时钟上限；`verify` 从注册表取身份发真实生成采样负载期频率 | `make clock-cap-{apply,verify,status,install,reset,uninstall}` |
| `ingress-buffer.sh` | 栈 head 上的 nginx 请求缓冲入口 `:8001` → `127.0.0.1:STACK_PORT`：收完慢客户端的整个请求体再转给引擎（TensorFold 读体时限 30 s + size/64 KiB/s），带 `X-Forwarded-For` 保住引擎的本机权限闸 | `make ingress-{install,status,test,uninstall}` |
| `mem-floor.sh` | 在 S1 逐级加压探测真实可用内存地板（avail < 4 GiB 熔断）。⚠️ 仍硬编码历史 `MODEL=qwen38-flash-next`（[ROADMAP #8](../docs/ROADMAP.md)） | 手动在 S1 执行 |

## 客户端、下载与应急工具

| 脚本 | 用途 | 入口 |
|---|---|---|
| `qwen-model-switch.sh` | 从注册表读取目标列表，同步翻转 Qwen Code 三处启动默认配置并检查 `modelProviders` | `./scripts/qwen-model-switch.sh <alias\|status>` |
| `modelscope-download.sh` | 在节点 tmux 内从 ModelScope 下载模型权重 | `make modelscope-download MS_MODEL=<id>` |
| `v2rayn-launch.sh` | 无头拉起 S1 上 xray（socks5 `127.0.0.1:10808` → privoxy `172.17.0.1:10809`） | 手动在 S1 执行 |
| `vllm-fix-torch.sh` | 一次性应急脚本：修复旧镜像 `vllm-node-dsv4` 被覆盖的 CPU torch 为 cu130（历史留存） | 历史脚本 |

## 纯本地回归测试（不连集群）

| 脚本 | 覆盖范围 | 入口 |
|---|---|---|
| `test-preflight.sh` | 全表按 `STACK_GPU_NODES` 判互斥（含新栈自动进入互斥、双节点 worker 覆盖、开着自动恢复的栈；夹具写在注册表的临时副本里） | `make preflight-test` |
| `test-mem-watch.sh` | 每节点独立去抖、两位小数边界、停机自检与全栈注册表 `STACK_MEMWATCH_*` 校验 | `make memwatch-test` |
| `test-stack-recover.sh` | 自动恢复的判断逻辑：该拉起 / 不该拉起 / 拉起途中被叫停，以及 `make stop`、`preflight` 与它的配合 | `make recover-test` |
