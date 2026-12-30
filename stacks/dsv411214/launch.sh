#!/usr/bin/env bash
# dsv411214 启动包装 —— adapter-docker.sh 会 scp 到 S1:/home/admin/dsv411214-launch.sh，
# 并在 tmux 'dsv411214-start' 里执行（参数定制全部收在 scripts/local.sh）。
#
# 用法：launch.sh           启动，完成后把引擎主线程以外的线程移出它的核
#       launch.sh unpin     只做移核（不重启；对在跑的栈随时可执行）
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export HF_HUB_OFFLINE=1
cd /home/admin/dsv41-1214-recipe

# TF_TP_PLAN_PIN=auto 把引擎主线程绑到一个大核后，Engram 读线程、NVMe keepalive 以及 S1 的
# HTTP 线程都继承同一个绑核，和它抢同一个核（notes.md 2026-12-30）。这里把它们移到其余大核，
# 主线程和 RoCE 线程不动。等价于上游 PR #368（0177）的手工版，另外多覆盖 HTTP 线程。
# 只改亲和性，不改计算结果；任何一步失败都只告警，不影响服务。
NODE_PY='
import os, sys, time
roce, names = int(sys.argv[1]), ("tensorfold-dsv4", "tf-dsv41")
def comm(p):
    try: return open(f"/proc/{p}/comm").read().strip()
    except OSError: return ""
pid = next((p for p in os.listdir("/proc") if p.isdigit() and comm(p) in names), None) or sys.exit("engine process not found")
def snap():
    r = {}
    for t in os.listdir(f"/proc/{pid}/task"):
        try: r[int(t)] = (os.sched_getaffinity(int(t)), sum(map(int, open(f"/proc/{pid}/task/{t}/stat").read().rsplit(")", 1)[1].split()[11:13])))
        except OSError: pass
    return r
a = snap(); time.sleep(1.5); b = snap()   # 生成进行中采样：主线程忙等，CPU 时间增量远大于其他线程
d = sorted(((b[t][1] - a[t][1], t) for t in b if t in a and len(b[t][0]) == 1 and b[t][0] != {roce}), reverse=True)
if not d or d[0][0] < 50 or (len(d) > 1 and d[1][0] * 4 > d[0][0]): sys.exit(f"cannot tell the engine thread apart: {d[:3]}")
engine = d[0][1]; plan = min(b[engine][0])
cap = {int(c[3:]): int(open(f"/sys/devices/system/cpu/{c}/cpu_capacity").read()) for c in os.listdir("/sys/devices/system/cpu") if c[3:].isdigit()}
fast = {c for c, v in cap.items() if v * 10 >= max(cap.values()) * 9} - {plan, roce}
n = 0
for t in snap():
    if t != engine and os.sched_getaffinity(t) == {plan}: os.sched_setaffinity(t, fast); n += 1
print(f"{os.uname().nodename}: engine thread {engine} keeps CPU {plan}; moved {n} threads to CPUs {sorted(fast)}")
'

unpin() (
  set +e
  source scripts/local.sh
  local url="http://127.0.0.1:$PORT/v1/chat/completions" body
  body=$(printf '{"model":"%s","max_tokens":400,"temperature":0,"chat_template_kwargs":{"enable_thinking":false},"messages":[{"role":"user","content":"Write a 400 word story about a lighthouse."}]}' "$SERVED_NAME")
  curl -s -m 60 -o /dev/null -H 'Content-Type: application/json' -d "$body" "$url" & sleep 1.5
  sudo -n python3 -I -c "$NODE_PY" "$ROCE_CPU" & local head_pid=$!
  ssh -o BatchMode=yes -o ConnectTimeout=8 "$WORKER" "sudo -n python3 -I - $ROCE_CPU" <<<"$NODE_PY"
  local worker_rc=$?
  wait "$head_pid"; local head_rc=$?
  wait
  (( head_rc == 0 && worker_rc == 0 )) || echo "⚠️ 移核没有在两台都完成（head=$head_rc worker=$worker_rc）：服务不受影响，可稍后重跑 'launch.sh unpin'"
)

if [[ "${1:-}" == unpin ]]; then unpin; exit 0; fi
./start.sh
echo "[launch] 把引擎主线程以外的线程移出它的核"
unpin
