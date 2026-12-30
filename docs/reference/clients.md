# 客户端接入（codex / Qwen Code）

> Last updated: 2026-12-30
> Status: 生效事实
> **客户端配置都在各台 Mac 的家目录中，不进本仓库**——改配置或换机需按本页核对，且记录改动时必须标明机器（**A** = `Matthews-MacBook-Pro`、**B** = `mbpm5.local`）并贴实测输出。

所有自建栈均**无鉴权**，接受任意非空 API key（统一 `LOCAL_LLM_API_KEY=dummy`），同时提供 `/v1/chat/completions` 与 `/v1/responses`（`dsv411214` 另提供 Anthropic `/v1/messages`）。⚠️ `dsv411214`/`dsv41`（TensorFold）与 `qwen38un`（SGLang）均**接受任意 model 名返回 200**（[gotchas.md](gotchas.md) #10），改完配置必须发真实请求并核对引擎日志或响应 `model` 字段。

## 栈身份与思考语义表

<!-- BEGIN generated:clients -->
| 栈 | 端点 | served name | 关思考的 kwarg | CoT 字段 | ctxWindow |
|---|---|---|---|---|---|
| **dsv411214(主)** | `100.97.87.120:8000` | `DeepSeek-V4.1-Flash-1214` | `{"chat_template_kwargs": {"enable_thinking": false}}` | `reasoning_content` | 1048576 |
| dsv41 | `100.97.87.120:8000` | `DeepSeek-V4.1-Flash-1017` | `{"chat_template_kwargs": {"enable_thinking": false}}` | `reasoning_content` | 262144 |
| gemma | `127.0.0.1:8000` | `mlx-community__gemma-4-26B-A4B-it-qat-nvfp4` | `{"enable_thinking": false}` | `reasoning_content` | 262144 |
| glm53 | `100.97.87.120:8888` | `GLM-5.3-Flash-EXL3` | `{"reasoning_effort":"low"}` ⚠️ **关不掉**,这是最低档 | `reasoning` | 850000 |
| hibrid48 | `100.67.164.92:18300` | `qwen3.8-flash-next` | `{"chat_template_kwargs": {"enable_thinking": false}}` | `reasoning` | 262144 |
| hibrid48tp2 | `100.97.87.120:8000` | `qwen3.8-flash-next-tp2-v41` | `{"chat_template_kwargs": {"enable_thinking": false}}` | `reasoning` | 262144 |
| hibrid48tp2v52 | `100.97.87.120:8000` | `qwen3.8-flash-next-tp2` | `{"chat_template_kwargs": {"enable_thinking": false}}` | `reasoning` | 262144 |
| omlx | `127.0.0.1:8000` | `mlx-community__Qwen3.6-35B-A3B-nvfp4` | `{"enable_thinking": false}` | `reasoning_content` | 262144 |
| qwen38 | `100.97.87.120:8888` | `qwen38-27b` | `{"enable_thinking": false}` | `reasoning_content` | 262144 |
| qwen38un | `100.97.87.120:8888` | `qwen3.8-27b-sglang` | `{"enable_thinking": false}` | `reasoning_content` | 262144 |

> ⚠️ **关思考的 kwarg 和 CoT 字段逐栈都不同,而且写错都是静默的**(gotcha #9)。
> 上表由 `make stack-table` 从 `stacks/*/stack.env` 生成 —— 不要手改这里,改注册表。
<!-- END generated:clients -->

- **端口不区分后端，主机名也要看清**：`:8000` 同时用于 DGX（`100.97.87.120:8000`）与 Mac 本地 omlx（`127.0.0.1:8000`）；`:8888` 被 3 个栈复用。永远以 `/v1/models` 返回的 served name 为准。
- **`dsv411214` 思考开着时 `temperature` 不生效**（2026-12-30 起）：写了不报错，一律按 1.0 采样，和 DeepSeek 官方 API 一致。要确定性输出就关思考；`top_p` 和各种 penalty 仍按请求的来（[notes](../../stacks/dsv411214/notes.md)）。
- **内置 `reasoning:false` 无效**：codex / Qwen Code 自带的 `reasoning:false` 不对自建引擎生效，必须按上表发送 `STACK_THINK_OFF`；CoT 字段逐栈不同，不能按模型名猜测（[gotchas.md](gotchas.md) #9）。

## 经 DERP 的远端客户端走 `:8001` 缓冲入口

S1 上 nginx `:8001` 先收完整个请求体，再经 loopback 转给 `127.0.0.1:<STACK_PORT>`；`:8000` 原样保留。**凡是经 Tailscale 访问 DGX 的客户端（各台 Mac、homelab LiteLLM）都应把 base_url 指向 `http://100.97.87.120:8001/v1`**，否则长会话会随机报 400 `incomplete request body`（TensorFold 读体时限 30 s + size/64 KiB/s，[gotchas.md](gotchas.md) #11）。

- 只改端口，served name、思考 kwarg 与 `/v1/responses`、`/v1/messages`、SSE 流式行为都不变；经入口取消请求、清 cache 这类本机管理操作会被引擎拒绝（`403 loopback_only`），要做就在 S1 上直连 `:8000`。
- codex 默认 provider `dgx` 与 Qwen Code 网关路由由 homelab 仓库托管（`macbook/ansible/files/llm-clients/llm_clients.py` 的 `DGX_DIRECT`、`k8s/helm/manifests/litellm/litellm.yaml` 的 `api_base`），本仓只记端点，改法在那边做（R6）。
- 入口运维：`make ingress-status`（配置是否落后于注册表 + 身份 + 最近访问日志，`rt − urt` ≈ 上传耗时）· `make ingress-test`（慢上传真实生成 + 权限闸）· 换主力栈后端口变了就重跑 `make ingress-install`。

---

## codex CLI

```bash
codex --profile dgx          # → 100.97.87.120:8000 DeepSeek-V4.1-Flash-1017（仅机器 B 已切 dsv41）
codex --profile mac          # → LiteLLM 网关，点名 Mac 兜底模型 mac/ornith
codex --profile local        # → 127.0.0.1:8000 Mac 本地 omlx
codex --profile m2           # → 100.89.15.120:8000 M2 omlx（不经 DGX）
codex                        # 默认：ChatGPT 云端额度
```

### 两台客户端 Mac 的布局差异（A vs B）

两台机器的 `~/.codex` 结构不同，排查前先确认自己在 A 还是 B：

| 维度 | 机器 A（`Matthews-MacBook-Pro`） | 机器 B（`mbpm5.local`） |
|---|---|---|
| `dgx` 当前指向 | ⏳ 尚未切至 `dsv411214`（见 [ROADMAP #5](../ROADMAP.md)） | Qwen Code 已切 `dsv411214`（`DeepSeek-V4.1-Flash-1214`, 1048576, 2026-12-28 对齐 `:8001` 缓冲入口）；codex `dgx` profile 仍待按需建/切 |
| catalog 组织 | 共用一份 `~/.codex/models.json`（`/model` 会列出全部条目，易在同 provider 下串台） | **每 profile 独立** `~/.codex/<name>-models.json`（推荐，选单隔离） |
| 常用 profile | `dgx` / `fndgx` / `local` / `m2` | `dgx` / `local` / `m2` / `mac`（2026-09-30 已清理停机 profile，备份 `~/dgx-client-config-backup-20260930.tar.gz`；11-14 切栈备份 `~/dgx-client-config-backup-20261114.tar.gz`） |

### 主力 `dsv41`（TensorFold）必配项（不仅是改 model 名）

TensorFold 的 `/v1/responses` **硬编码只接受 `function` 工具**，而 codex 0.167+ 默认还会发送 `namespace`（sub-agent / MCP apps）、`tool_search`、`web_search` → **HTTP 400**。

在 `dgx` profile 与对应 catalog 中必须同时关闭这三项（已在机器 B 实测 exec 工具往返通过）：
- **catalog**（`dgx-models.json`）：`"multi_agent_version": "disabled"`（仅在 profile 写 `features.multi_agent = false` **不够**）+ `"supports_search_tool": false` + `"context_window": 262144`
- **profile**（`dgx.config.toml`）：`web_search = "disabled"` + `[features]` 下 `apps = false`
- ⚠️ 之后只要接入任何 MCP server，就会把 `namespace` 工具带回来，再次触发 400。

### codex 配置硬规则（均经实测）

1. **建文件即建 profile**：`-p/--profile <name>` 叠加 `$CODEX_HOME/<name>.config.toml`，无需在 `config.toml` 写 `[profiles.*]`；`/model` 不能跨 provider，换后端必须重启带 `--profile`。
2. **☠️ 删掉的 profile 会静默回退到云端 ChatGPT**：codex 对不存在的 profile 名不报错，直接落回默认 `openai` provider。若要防止手误发去云端，宁可保留指向 `http://127.0.0.1:9/v1` 的墓碑 profile。
3. **窗口靠 catalog 的 `context_window`，必须显式写 `model_catalog_json`**：
   - `model_context_window` 对压缩阈值无效；`model_max_output_tokens` 是无效键（`--strict-config` 报错）。
   - codex **不会自动加载** `~/.codex/models.json`，必须在 `<name>.config.toml` 写 `model_catalog_json = "/Users/matthew/.codex/<file>.json"`。
   - 它是**整体替换**而非合并，绝不能写进基础 `config.toml`（否则默认 `codex` 丢失官方元数据）。
4. **catalog `supported_reasoning_levels` 必须是对象数组**（裸字符串数组会导致整份 catalog 静默加载失败，快捷键 `ctrl-up`/`ctrl-down` 失效且回落 fallback 窗口）：
   ```json
   "default_reasoning_level": "medium",
   "supported_reasoning_levels": [
     { "effort": "none", "description": "关思考" },
     { "effort": "medium", "description": "默认平衡" }
   ]
   ```
5. **provider 必填三键**：`base_url`、`env_key = "LOCAL_LLM_API_KEY"`、`wire_api = "responses"`（codex 0.142 已删 `"chat"`；接入前先 `curl` 确认 `/v1/responses` 可用）。
6. **验证用 `codex exec`，别只重放 `curl`**：`codex exec --profile dgx --skip-git-repo-check "Reply with exactly: PONG"` 能同时证明 profile、catalog 命中（无 `Model metadata not found` 警告）、工具格式与端点全部打通。

### 各栈 `reasoning_effort` 实测语义

**档位枚举逐栈不同，且服务端报错文案可能遗漏可用档位——一律以实测为准：**

| 栈 | 接受档位（200） | 拒绝（400） | 实测结论与推荐值 |
|---|---|---|---|
| **`dsv41`**（TensorFold） | `none` / `low` / `medium` / `high` / `xhigh` / `max` | 无 | temp=0 下 `low`/`medium`/`high`/`xhigh` token 级完全一致，仅 `none` 与 `max` 有差异；`T2` 服务端已封顶思考 16,384 tok |
| `qwen38un`（SGLang） | `none` / `low` / `medium` / `xhigh` | `minimal` / `high` / `max` | `xhigh` 思考占 67–72% 反而缩短正文，推荐 `medium`；抓包确认 TUI 切档走请求级 `reasoning.effort`（非 SGLang 拒收的 `configuration_update`） |
| `hibrid48*` / `fndgx`（vLLM + `EFFORT_ALIAS=1`） | 全部 7 档 | 无 | `high`/`max`→`xhigh`、`minimal`→`low` 静默改写；仅 `none` 思考为 0，编码题按 `reasoning_tokens` 可分三组，推荐 `medium` |
| `qwen38`（vLLM） | `none` / `low` / `medium` / `high` / `xhigh` | `minimal` / `max` | `xhigh` 耗时 4.6× 而答案近乎不变，推荐 `medium` |
| `omlx`（Mac 本地） | 全部 7 档（均无效） | 无 | `reasoning_tokens` 恒为 0，只能用 `chat_template_kwargs.enable_thinking` |

> ⚠️ `-c model_reasoning_effort=<档>` 绕过 catalog 校验直接发给服务端，选单与 `ctrl-up`/`ctrl-down` 仅在 catalog 定义的档位中切换。

---

## Qwen Code CLI

```bash
qwen                                     # 使用当前启动默认
./scripts/qwen-model-switch.sh --help    # 实时读取 stacks/ 注册表列出全部目标
./scripts/qwen-model-switch.sh <target>  # 切换启动默认（alias = STACK_CLIENT_ALIAS）
./scripts/qwen-model-switch.sh status    # 检查三处启动字段 + modelProviders 现状
```

### 为什么切换必须走脚本 + 手补 `modelProviders`

Qwen Code 有两条互不读取的路径：
1. **启动默认**（`scripts/qwen-model-switch.sh` 负责同步）：`~/.qwen/settings.json` 的 `security.auth.baseUrl`（**真正连接端点**，漏改会回落 DashScope 401）、`model.name`、`model.generationConfig.contextWindowSize`，以及仓库内 `.qwen/settings.json` 与 `.qwen/.env`（gitignored）。
2. **会话内 `/model`**（可实时跨 provider 切换，但脚本不改它）：读取 `~/.qwen/settings.json` 的 `modelProviders.openai`。新增栈须手工补齐四键：`id` / `baseUrl` / `envKey` / `generationConfig.contextWindowSize`（= `STACK_CTXWIN`）。缺条目时 `qwen-model-switch.sh` 会告警。

### `contextWindowSize` 的 `hard-limit-0` 陷阱

旧版 Qwen Code 会按模型名预留输出 token（`contextLimit = max(0, contextWindowSize - reserve)`）：历史 `deepseek-v4*` 命中 384K 预留，窗口低于 384K 会把硬阈值夹到 0 致全部请求失败。

- **在 Qwen Code 0.27.0 实测**：`DeepSeek-V4.1-Flash-1017`、`qwen3.8-flash-next`、`qwen3.8-27b-sglang` 在 `contextWindowSize = 262144` 下均正常跑通，无 `hard limit: 0`；但较老版本 CLI 仍可能踩坑，换新模型名必须实跑 `qwen -p "Reply with exactly one line: PONG"` 并核对引擎日志。
- ⚠️ **不要只靠导 `OPENAI_BASE_URL`/`OPENAI_MODEL` 验证**：在无 `.qwen/` 的目录下，Qwen Code 会忽略环境变量改走全局默认，看起来回答正确实际打错了端点。

---

## 多模态发图（`dsv41` 与 `qwen38un`）

- **`dsv41`（主力）**：已通过上游 `tools/validate.py` 的图像输入用例。
- **`qwen38un`（S1 回滚栈，唯一无审查）**：权重内置 27 层 ViT，SGLang 自动开启多模态。实测规则：
  - 使用 **base64 data URI**（勿用 http(s) URL，节点无外网直连且 `allowed_media_domains=[]`，单文件上限 64 MB）。
  - **判据看 `usage.prompt_tokens_details.image_tokens > 0`**（不要看回答像不像——图被静默丢弃时模型照样会编描述；`make test STACK=qwen38un` 已回归）。
  - 视频输入未验证且大概率不通（镜像缺 `torchcodec`）。
- 其余纯文本栈发图会被静默忽略。

---

## 换机器时最小重建骨架

1. **环境变量**（`~/.zshrc`）：`export LOCAL_LLM_API_KEY=dummy`
2. **codex**：新建 `~/.codex/dgx.config.toml` + `~/.codex/dgx-models.json`（推荐按机器 B 的独立 catalog 模式）：
   ```toml
   # ~/.codex/dgx.config.toml（以 dsv41 为例）
   model = "DeepSeek-V4.1-Flash-1017"
   model_provider = "dgx"
   model_catalog_json = "/Users/matthew/.codex/dgx-models.json"
   model_reasoning_effort = "medium"
   web_search = "disabled"

   [features]
   apps = false

   [model_providers.dgx]
   name = "DGX Spark"
   base_url = "http://100.97.87.120:8000/v1"
   env_key = "LOCAL_LLM_API_KEY"
   wire_api = "responses"
   ```
   `dgx-models.json` 需含 `slug`、`context_window`（262144）、`supported_reasoning_levels` 对象数组、`supports_reasoning_summaries: false`，对 `dsv41` 额外加 `"multi_agent_version": "disabled"` 与 `"supports_search_tool": false`。
3. **Qwen Code**：配置 `~/.qwen/settings.json`（含 `security.auth.baseUrl` 与 `modelProviders.openai`），然后跑 `./scripts/qwen-model-switch.sh dsv41` 与 `./scripts/qwen-model-switch.sh status`。
4. **验证**：跑 `codex exec --profile dgx` 与 `qwen -p` 并在 S1 `make logs` 确认请求落盘。

> ⚠️ **排错提示（codex 二进制卡死）**：曾于机器 A 遇 Homebrew 升级 codex 0.157.1 后在 macOS `_dyld_start` 挂死（`codex --version` 不返回）。若升级后挂起，先测 `codex --version` 排查二进制兼容性，勿先查配置。
