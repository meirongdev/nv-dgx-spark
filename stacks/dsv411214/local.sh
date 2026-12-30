# 上游 MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks (v1.6.1) 的 scripts/local.sh ——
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
# VISION_ADAPTIVE_TOKENS=1：多图请求超 40K 视觉行时自适应缩放单图 grid，避免 HTTP 400 too_many_rows。
VISION=1
VISION_ON_WORKER=1
VISION_MALLOC_TUNING=1
VISION_ADAPTIVE_TOKENS=1
# 512 MiB CPU LRU 视觉 embedding 缓存，多图多轮复用免反复经 CX7 调 S2 dsv41-vision
VISION_EMBED_CACHE_MIB=512

# 2026-12-28 修复：只开 --loop-guard（PR #356 的 close 模式）。触发时强制闭合思考块并继续出答案/工具调用。
# 不再开 --loop-guard-stop：该模式会以 content_filter + reasoning_loop 直接掐死整轮，ZeroCode 收到后整个任务报错。
LOOP_GUARD=1
LOOP_GUARD_STOP=0

# --- 2026-12-28 零重建调优（利用 v1.5.2/v1.6.1 内存回收释放的 ~3.5 GiB/台余量，不改 prepared_state）---
# 1. 多锚点前缀快照 + RAM 会话缓存扩容（直击线上 60% 未命中计算来自「续接重算 ≥16K」）：
#    在 system block 与回退点落快照，RAM 槽 256 → 768 MiB
SESSION_MARKS=1
SESSION_RAM_MIB=768

# 2. Engram 页缓存与 CUDA Graph 槽位扩容：
#    1,468,000 卡在 2M hash 表 0.7 负载因子（1,468,006）内，缓存行数 2.8x，省掉跳 4M 表的 ~750 MiB/rank；
#    48 组 split row graphs + 128 host programs 消除长短上下文切换淘汰
ENGRAM_CACHE=1468000
GRAPHS_MAX=48
PROGRAMS_MAX=128

# 3. 原生 sm_121 FP8 QMMA.16832 路由专家 Prefill + BF16 down2 + Tensor Core router（patches 0129–0130）：
#    不改 PF_4K 以保留 PREFILL_PIECES=1 并发解码插队平顺度，且免跑 20 min AOT 重检
PF_MOE_FP8=1
PF_MOE_BF16_Y=1
PF_ROUTER_TC=1

# 4. 投机拷贝草稿微调：32 行混合拷贝草稿 + 3-token 匹配起跳（100% 主模型验证无损）
HYBRID_SPARK=1
LOOKUP_MIN=3

# --- 2026-12-28 第二轮深度调优（合入 patches 0136–0151 + C=1 无损满宽草稿 & Cortex-X925 绑核）---
# 5. 会话中段修改/压缩/分叉免全量重算（patch 0138 / PR #316）：复用共享 KV 页，仅重跑变更点前 2,672 行
SESSION_REWIND=1

# 6. 0-ULP 认证 4-bit GS=64 Tensor Core 影子 lm_head 筛选（patch 0136 / PR #361，2.74→0.92 ms，失败闭式回退 BF16）
HEAD_SCREEN=4

# 7. 并行直读 /prepared 权重与码本校验（patches 0144–0145 / PR #327）：100 GiB 权重读取 91.7s → ~15s，零常驻内存
PREPARED_READERS=4
ADMIT_READERS=16

# 8. 单流 C=1 无损满宽草稿 + 小窗口延迟融合 + RoCE 钉死 Cortex-X925 超大核（CPU 18，3.9 GHz）
DSPARK_NARROW=0
DSPARK_FORCE_W=5
MHC_PROJ_MIN_ROWS=2
COEF_LATE=1
ROCE_CPU=18
ROCE_BLOCKS=8
# L2 预取速率模型 150 → 210 GB/s（PR #350 双机 RoCE 调优），不改变 prepared_state
L2PF_PACE_GBPS=210
DENSE_PDL=1

# --- 2026-12-28 第三轮（第二档）调优：合入 patches 0152–0162 + CUDA STREAM_SEARCH ---
# 9. 异步 NVMe 会话落盘（restore 优先）+ 8 GiB 磁盘防写满保护 + 消除独跑 prefill 公平性欠债（PR #341/#344）
SESSION_ASYNC=1
SESSION_DISK_FLOOR_GIB=8
PREFILL_OWE_ALONE=0

# 10. 并发解码期间延迟发射下一段 Engram NVMe 预取 + x3gm3 专家权重 L2 预取（PR #321/#324，0-bit 无损）
PREFETCH_LATE=1
GM_AHEAD=1

# 11. 严格 0-bit 无损 8-bit engram.wkv（2..16 行减半读带宽，+150 MiB/rank，启动自动逐字节校验 cuBLASLt，PR #325/#349）
ENGRAM_X8=1

# 12. 长上下文搜索 CUDA C++ 核替换 Triton _stream_rb2（8 行共享解包，prepare.sh 逐列表校验一致后替换，PR #318/#355）
STREAM_SEARCH=1

# --- 2026-12-30 按 35 h 生产日志调优（只改启动参数：不改 prepared_state，不重建镜像）---
# 13. 请求没带 max_tokens 时的默认回复上限 262144 → 65536：35 h 里有 4 条回复陷入循环，一直写到 262144 才停，
#     占全部请求时间的 11%。LOOP_GUARD 只在思考段里触发一次，管不到答案段的循环。正常回复最长 29,426 tok。
#     只是默认值，不是硬上限：客户端自己写了更大的 max_tokens 仍按客户端的来。KV 池也按这个值给每条请求预留页。
MAX_TOKENS=65536

# 14. .x 处的 L2 预取预算 16 → 9 MiB（上游 PR #364：1/2/4 路写 +0.9–1.3%，输出不变）；改它后首次启动会重测草稿成本表
L2PF_X_MB=9

# --- 2026-12-30 第四轮：重建镜像，合入上游 7 个未合并 PR（0174–0185）+ 本地补丁 0190/0191 ---
# 15. 上游 PR 的开关，都不改变输出；两台的值必须相同，不同会拒绝启动。上游全开实测（main 分支）：
#     单路 38.10 → 36.28 ms/轮（+5.0%），四路 +2.9%，96K prompt 2,858 → 3,125 tok/s（+9.4%）。
GAP=1                  # 0178 / PR #365：两轮解码之间的主机侧工作挪到 GPU 忙的时候做
L2PF_O_LATE=1          # 0184 / PR #374：搜索层的 O 预取等搜索读完 key 再发，不和它抢内存带宽
REINDEX_FIRST=1        # 0184：搜索旧 key 的层先算 query。第 8 段原有的 L2PF_O_NO_IX=1 会让 L2PF_O_LATE 失效，已删
BUS_PIECES=4           # 0185 / PR #375：L2 预取每次只排 4 块 × 32 KB，给同时进行的读留出总线
BUS_LEAD_US=18
L2PF_F_MB=10.75        # PR #381 的两个预取预算（配方默认 11 / 16）
L2PF_O_MB=6
PF_SEARCH_SPLIT=all    # 0183 / PR #376：prompt 的上下文搜索两台各算一半的行（只对 KV_SPLIT=0 有效）
PF_MHC_STORES=1        # 0175 / PR #370：prefill 的 mHC 部分和用 16 字节写
# 代码已在镜像里但不开：PF_W2_COMBINE（0174，要求 FP32 路由输出，与 PF_MOE_BF16_Y=1 冲突）、
# PF_ROUTER_SPLIT（0183，与 PF_ROUTER_TC=1 互斥）、DRAFT_TOPK（0182，只对带 top_k 1–64 的请求有用，线上没有）。

# 16. 历史轮次的思考以逐字循环结尾时，进 prompt 前折成一遍（本地补丁 0190）。带工具的对话会把历史思考全部放回
#     prompt，模型看到循环就接着循环：35 h 里循环之后的下一轮有 78.6% 又循环，正常轮次之后只有 2.3%。
FOLD_LOOPS=1

# 17. 思考模式忽略客户端的 temperature，一律用服务端默认 1.0（本地补丁 0191，与 DeepSeek 官方 API 一致）。
#     温度越低越容易循环。只管 temperature：top_p 和各种 penalty 照旧按请求；关思考的请求完全不受影响。
THINK_TEMP=1

# hf CLI 位于 ~/.local/bin，非登录 shell PATH 中默认没有
export PATH="$HOME/.local/bin:$PATH"
