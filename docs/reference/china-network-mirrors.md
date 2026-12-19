# 中国大陆网络：镜像、权重下载与代理避坑

> Last updated: 2026-12-19
> Status: 生效事实
> 两台 DGX Spark 位于中国大陆，绝大多数境外镜像仓库与 Hugging Face 不可达或极慢。本文汇总已验证通道与实测失效路径。

## TL;DR（直接照做）

| 要拉的东西 | 推荐通道 | 命令 |
|---|---|---|
| **Docker 官方/热门镜像** | **daocloud 显式前缀** | `docker pull docker.m.daocloud.io/<org>/<img>:<tag>` 后 `docker tag` 回原名 |
| **ghcr.io 个人/小组织镜像** | **南大源 `ghcr.nju.edu.cn`** | `docker pull ghcr.nju.edu.cn/<org>/<img>:<tag>`（需核 digest） |
| **NGC `nvcr.io` 镜像** | **南大源 `nvcr.nju.edu.cn`** | `docker pull nvcr.nju.edu.cn/nvidia/pytorch:<tag>`（需核 digest） |
| **模型权重** | **ModelScope** | `/home/admin/modelscope-venv/bin/modelscope download --model <id> --local_dir <dir>` |
| **Python 包** | **清华 PyPI** | `pip install <pkg> -i https://pypi.tuna.tsinghua.edu.cn/simple` |
| **GitHub 大仓库 / 构建依赖** | **控制机 Mac 拉取 + 本地转发** | 如 `stacks/dsv41/build-image-local-git.sh`（节点连 GitHub 仅 ~13–47 KB/s） |

每台 DGX 用**各自国内下行**直拉（实测 ModelScope / daocloud ~10 MB/s+，S2 拉 ModelScope 可达 ~220 MB/s），无需代理/VPN/中转。长任务一律套 `tmux` 防 SSH 掉线。

## Docker 镜像：daocloud 与南大源

```bash
# 例：官方热门组织镜像走 daocloud
docker pull docker.m.daocloud.io/lmsysorg/sglang:v0.5.12
docker tag  docker.m.daocloud.io/lmsysorg/sglang:v0.5.12  lmsysorg/sglang:v0.5.12
```

- `docker.m.daocloud.io` 放行热门官方组织（如 `lmsysorg/*`），对冷门个人/小组织仓库（如 `scitrera/*`、`miaai-lab/*`）按白名单拒绝（`this image is not in the allowlist`）。
- **两台并行各拉一份**最快；若只需分发已拉好的镜像，走 200G 内网：
  ```bash
  docker save lmsysorg/sglang:v0.5.12 | ssh 192.168.200.<对端> 'docker load'
  ```
- 在非 DGX 机器（如 x86 笔记本）代拉时必须加 `--platform linux/arm64`（GB10 为 aarch64）。

### ghcr.io / nvcr.io：南大源与真实性核验

`ghcr.m.daocloud.io` 对个人/小组织仓库一律白名单拒绝，`nvcr.io` 直连间歇 reset；可用 **南京大学镜像站**（`ghcr.nju.edu.cn`、`nvcr.nju.edu.cn`，无白名单）：

| 源 | 实测结果（2026-09-19 / 11-14） |
|---|---|
| `ghcr.m.daocloud.io` | ❌ 白名单拒绝 |
| **`ghcr.nju.edu.cn`** | ✅ 可用（实测 20.9 GB `miaai-lab/glm-5.3-flash-...` 两台并行拉通） |
| **`nvcr.nju.edu.cn`** | ✅ 可用（实测拉 `nvcr.io/nvidia/pytorch:26.07-py3`） |
| `ghcr.dockerproxy.net` / `ghcr.chenby.cn` / `ghcr.geekery.cn` | ❌ curl 000 |
| `ghcr.io` 直连 | ❌ 节点侧 401/不可用（**控制机 Mac 可直连**） |

⚠️ **换非官方镜像源必须核验字节一致性**：从控制机直连官方 registry 读取 manifest 的 config blob 摘要，与节点上 `docker image inspect --format '{{.Id}}'` 比对（例如 `glm53` 核得 `ef9f5013…`、`pytorch:26.07-py3` 核得 `15b8de8b…` 均逐字节一致）。`docker save | … import` 会重打包改变摘要，不适用于此比对。

## 模型权重：ModelScope + HF manifest 校验

```bash
/home/admin/modelscope-venv/bin/modelscope download \
  --model <org>/<repo> --local_dir /home/admin/.cache/huggingface/hub/<dir>
```

- 必须用 `--local_dir` 而非 `cache_dir`（规避容器内绝对符号链接 `HFValidationError`，见 [gotchas.md](gotchas.md) #6）。
- **必须核对 HF pinned revision 摘要**（参考模式：`stacks/dsv41/fetch-weights.sh` + `weights-manifest.json`，逐文件校验 LFS sha256 与小文件 git oid）。
- **禁止用 hf-mirror 下大权重**：实测 20 GiB 量级 `*.safetensors` 必遇 `connection reset`。

## 节点间传输与 S1 代理

- **节点间拷贝走 200G CX7 内网（`192.168.200.101/102`，实测 ~390 MB/s）**：
  ```bash
  ssh-keyscan -H 192.168.200.102 >> ~/.ssh/known_hosts   # 先做，防止 rsync 卡 host-key 确认
  rsync -a --partial /src/ 192.168.200.102:/dst/
  ```
  ⚠️ **服务运行中切勿向 S1 拷大文件**（上游实测 5.8 GB 拷贝即可击穿 memguard 地板；先停栈）。
- **S1 xray 代理**：`scripts/v2rayn-launch.sh` 提供 socks5 `127.0.0.1:10808` → privoxy `172.17.0.1:10809`。仅在确实需要访问外网时使用；注意 GitHub 大量下载走代理仍只有 ~13–47 KB/s，大 git fetch 改由 Mac 拉取并通过本地 `git daemon` 喂给构建（见 `stacks/dsv41/build-image-local-git.sh`）。

## 实测失败的坑（勿重踩）

- **☠️ S1 上 `docker build` / `docker run` 被 `~/.docker/config.json` 静默注入代理**：`proxies.default` 注入 `HTTP(S)_PROXY=172.17.0.1:10809`，导致国内清华源绕道国外（**18 KB/s vs 直连 1.6 MB/s，差 90 倍**）。`--build-arg http_proxy=` 救不了 HTTPS 的 `uv`/`pip`。修法：构建前暂移 `~/.docker/config.json`（纯客户端配置，不重启 daemon；带 `trap` 恢复的脚本见 `benchmarks/aider-polyglot-deepseek-v4-flash-2026-08-01/build_noproxy.sh`）。详见 [gotchas.md](gotchas.md) #4。
- **`/etc/docker/daemon.json` 的 `registry-mirrors` 经常不生效**：docker 仍回落到被墙的 `registry-1.docker.io`，一律改用显式前缀。
- **Cloudflare 前置代拉站**（`docker.agsv.top` / `hub.rat.dev` / `1ms.run` 等）：blob 落 Cloudflare 104.x，国内 `connection reset`。
- **经 Tailscale 从 Mac 中转大文件**：Mac ↔ DGX 多走 DERP 中继（~0.15 MB/s，12 GB 需 8 小时），除非 `tailscale ping` 确认 direct 直连，否则不可用。

## 排错速查

```bash
# 测镜像源是否可达（返回 401/200 = 活）
curl -sS -o /dev/null -w '%{http_code}\n' --max-time 8 https://<mirror>/v2/

# 检查 Tailscale 是否直连（出现 via DERP = 中继慢）
tailscale ping 100.97.87.120
```
