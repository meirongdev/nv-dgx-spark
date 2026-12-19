#!/usr/bin/env bash
# 在 **S2** 上运行：把 fetch-weights.sh 在 S2 校验完的 1214 权重同步到 S1（200G CX7 直连）。
#   1. EXL3 checkpoint (~199 GiB): /home/admin/models/hf/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw → S1 同路径
#      （两台均保留一份，prepare.sh 同步步即零增量秒过）
#   2. Engram 原始表 (~189 GiB): ~/.cache/huggingface/hub/models--deepseek-ai--DeepSeek-V4.1-Flash-1214 → S1 同路径
#      （供 S1 上的 prepare.sh 打包 rank0/rank1 Engram）
#
# ⚠️ 必须在 S1 停了 GPU 服务后运行（避免大写入压垮在线栈内存余量）。
set -uo pipefail

HF_HUB="${HF_HUB:-/home/admin/.cache/huggingface/hub}"
MODEL_PARENT="/home/admin/models/hf"
MODEL_NAME="DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw"
ENGRAM_DIR="models--deepseek-ai--DeepSeek-V4.1-Flash-1214"
PEER="${PEER:-192.168.200.101}"
JOBS="${JOBS:-6}"
SSH="ssh -o BatchMode=yes -o StrictHostKeyChecking=no"

echo "=== dsv411214 sync-to-head @ $(hostname) $(date '+%F %T') → $PEER ==="

# --- 0. 确认 S1 没有运行中的 GPU 容器
running=$($SSH "$PEER" "docker ps --format '{{.Names}}'" | grep -vE '^(spark-dashboard|node-exporter)$' || true)
[ -z "$running" ] || { echo "ABORT: $PEER 上仍有容器在跑: $running —— 先停服务"; exit 1; }
avail=$($SSH "$PEER" "awk '/MemAvailable/ {printf \"%d\", \$2/1048576}' /proc/meminfo")
echo "S1 MemAvailable: ${avail} GiB"

# --- 1. EXL3 checkpoint → S1
$SSH "$PEER" "mkdir -p $MODEL_PARENT $HF_HUB" || exit 1
t0=$(date +%s)
cd "$MODEL_PARENT" || exit 1
find "$MODEL_NAME" -type f | sort | \
  xargs -P "$JOBS" -I{} rsync -aR --partial -e "$SSH -c aes128-gcm@openssh.com" {} "$PEER:$MODEL_PARENT/" || { echo "FAIL: rsync model"; exit 1; }
t1=$(date +%s)
here=$(find "$MODEL_NAME" -type f -printf '%p %s\n' | LC_ALL=C sort | sha256sum | cut -c1-16)
there=$($SSH "$PEER" "cd $MODEL_PARENT && find $MODEL_NAME -type f -printf '%p %s\n' | LC_ALL=C sort | sha256sum | cut -c1-16")
[ "$here" = "$there" ] || { echo "FAIL: model 清单不一致 ($here vs $there)"; exit 1; }
echo "EXL3 model → S1 OK: $(du -sh "$MODEL_NAME" | cut -f1), 用时 $((t1 - t0))s, 清单 $here 一致"

# --- 2. Engram 原始分片 → S1
t2=$(date +%s)
cd "$HF_HUB" || exit 1
find "$ENGRAM_DIR" -type f | sort | \
  xargs -P "$JOBS" -I{} rsync -aR --partial -e "$SSH -c aes128-gcm@openssh.com" {} "$PEER:$HF_HUB/" || { echo "FAIL: rsync engram"; exit 1; }
t3=$(date +%s)
here=$(find "$ENGRAM_DIR" -type f -printf '%p %s\n' | LC_ALL=C sort | sha256sum | cut -c1-16)
there=$($SSH "$PEER" "cd $HF_HUB && find $ENGRAM_DIR -type f -printf '%p %s\n' | LC_ALL=C sort | sha256sum | cut -c1-16")
[ "$here" = "$there" ] || { echo "FAIL: engram 清单不一致 ($here vs $there)"; exit 1; }
echo "Engram → S1 OK: $(du -sh "$ENGRAM_DIR" | cut -f1), 用时 $((t3 - t2))s, 清单 $here 一致"

echo "=== DONE $(date '+%F %T') ==="
