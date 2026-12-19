#!/usr/bin/env bash
# dsv411214 专属闸门（通用 preflight 之后运行，非 0 退出即拦住起栈）。
# 钩子契约：被 preflight_run 在子 shell 中 source，STACK_* 已加载，sshx 可用。
set -uo pipefail
R="$STACK_DIR"
W="$STACK_WORKER_IP"

# --- 1. scripts/local.sh 在 head 上且与本仓库副本一致
local_sum=$(shasum -a 256 "$STACK_SELF_DIR/local.sh" | cut -d' ' -f1)
remote_sum=$(sshx "$STACK_HEAD" "sha256sum $R/scripts/local.sh 2>/dev/null | cut -d' ' -f1")
[ -n "$remote_sum" ] || { echo "ABORT: $STACK_HEAD:$R/scripts/local.sh 不存在 —— 先同步 stacks/$STACK_ID/local.sh"; exit 1; }
[ "$local_sum" = "$remote_sum" ] \
  || { echo "ABORT: $STACK_HEAD:$R/scripts/local.sh 与 stacks/$STACK_ID/local.sh 不一致 —— 先同步"; exit 1; }

# --- 2. head → worker 免密 ssh（start.sh 用它起 rank1、vision sidecar 与 worker memguard）
sshx "$STACK_HEAD" "ssh -o BatchMode=yes -o ConnectTimeout=8 $W true" \
  || { echo "ABORT: $STACK_HEAD 免密 ssh 不到 worker $W —— rank1 起不来"; exit 1; }

# --- 3. 两台均有 /dev/infiniband（RoCEv2 双轨）
for h in $STACK_GPU_NODES; do
  sshx "$h" "test -d /dev/infiniband" \
    || { echo "ABORT: $h 没有 /dev/infiniband"; exit 1; }
done

# --- 4. 检查 qwen38-watchdog 未处于启用状态（否则 cron 会自动拉起旧栈撞车）
if sshx "$STACK_HEAD" "test -f /home/admin/.qwen38-watchdog.enabled"; then
  echo "ABORT: $STACK_HEAD 上 /home/admin/.qwen38-watchdog.enabled 仍存在 —— 先关闭旧栈守护防止 OOM 撞车"
  exit 1
fi

# --- 5. 两台 GPU 时钟上限一致（仅警告）
c1=$(sshx 100.97.87.120 "nvidia-smi --query-gpu=clocks.max.sm --format=csv,noheader,nounits 2>/dev/null; systemctl is-enabled gb10-clock-cap 2>/dev/null" | tr '\n' ' ')
c2=$(sshx 100.67.164.92 "nvidia-smi --query-gpu=clocks.max.sm --format=csv,noheader,nounits 2>/dev/null; systemctl is-enabled gb10-clock-cap 2>/dev/null" | tr '\n' ' ')
[ "$c1" = "$c2" ] || echo "  ⚠️ 两台时钟状态不同:S1[$c1] S2[$c2] —— TP=2 被慢的那台拖住(make clock-cap-status)"

echo "  dsv411214 闸门 OK(local.sh 一致 / head→worker ssh / 两台 RDMA / 无旧栈 watchdog)"
exit 0
