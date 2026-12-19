# 上游 MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks (v1.4.5) 的 scripts/local.sh ——
# 本仓库副本为事实源，stacks/dsv411214/preflight.sh 会校验其与 S1:/home/admin/dsv41-1214-recipe/scripts/local.sh 一致。
# 上游 scripts/config.sh 以 bash source 它；环境变量优先于这里。

# worker = S2，走 200G CX7 内网直连（head→worker 免密 ssh 已就绪）
WORKER=admin@192.168.200.102
FABRIC_PEER=192.168.200.102

# EXL3 mul1 2.92bpw 权重路径（两台同路径，ModelScope 下载并逐片 SHA-256 校验）
MODEL_DIR=/home/admin/models/hf/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw
WORKER_MODEL_DIR=/home/admin/models/hf/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw

# 容器名与状态目录独立于旧 1017 栈（dsv41），避免陈旧容器/prepared 标记串台
CONTAINER_NAME=dsv41-1214-exl3-tf
STATE_DIR="$HOME/.local/state/dsv41-1214-tensorfold"

# :8000 —— 沿用主力栈端口，客户端只改模型名
PORT=8000
SERVED_NAME=DeepSeek-V4.1-Flash-1214

# 原生 1M 上下文 + 2M 共享 FP8 MLA KV 池（3.50 GiB/rank，1,790 B/tok）+ 4 并发流
# （4 路同时跑时每路最多 512K；含全槽位前缀缓存 SESSION_SLOTS=1 + 64 GiB NVMe /sessions）
# 2026-12-19：上游默认 1.5M → 2M。spark-attic 把池的一部分放进显示保留区，每台多出约 2 GiB，
# 加 0.88 GiB 后比装 spark-attic 之前仍多约 1.1 GiB 余量。
CONTEXT=1048576
POOL_TOKENS=2097152
PARALLEL=4

# 多模态 GPU vision/video sidecar 放 S2（worker）经 200G CX7 通信：
# S1 还跑 API、spark-dashboard、sparkwall、node-exporter，余量本来就比 S2 紧；
# 把约 1.5–2 GiB 的 dsv41-vision 放到 S2，两台余量更平衡。
VISION=1
VISION_ON_WORKER=1
VISION_MALLOC_TUNING=1

# 开启 --loop-guard：若思考块陷入逐字重复循环则自动闭合思考转入正文，不影响正常推理
LOOP_GUARD=1

# hf CLI 位于 ~/.local/bin，非登录 shell PATH 中默认没有
export PATH="$HOME/.local/bin:$PATH"
