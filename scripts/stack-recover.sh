#!/usr/bin/env bash
# ============================================================
# stack-recover.sh —— 栈崩溃、或机器重启之后,把两端成对拉起来
#                     (由 recover-node.sh 装成 head 上的 systemd 服务 dgx-recover@<stack>)
#
# 只靠一件事区分「崩了」和「人停的」:容器还在不在。
#   容器在、但没在跑 = 崩溃或机器重启             → 用 STACK_RECOVER_CMD 成对拉起
#   容器没了         = make stop / 内存看门狗停的  → 不插手(stop.sh 停完会删容器)
#
# ⚠️ 不看退出码。引擎被正常停掉时也常以 70 退出(两端同时收到 SIGTERM,对端先走了一步;
#    dsv411214 最近 8 次停机里有 7 次)。上游 recipe 的 systemd/supervise.sh 按「非 0 就重启」
#    来判,在这里会在 60 s 后撤销 make stop 和内存看门狗的停机 —— 撞上重建镜像就是整机 OOM。
#
# 闸门(两台都没有 BMC,拉错一次可能要人到现场):
#   · 只拉起亲眼见过能生成的容器:刚 make run 就起不来的新配置留给人看,不反复试。
#   · 任一台读不到就等,不计次数:S2 断电要人去开机,开机后自己接上。
#   · 别的栈的容器在跑就不动(gotcha #2);dsv411214 的 start.sh 还会再查两台各有 110 GiB。
#   · 有人正在启停就不插手;拉起途中有人 make stop,立刻中止并停干净。
#   · 一小时内最多 3 次,用完就挂起等人。
# 挂起与解除:make stop 写 <id>.hold,make run / restart 删掉它(stacks/_lib/adapter-docker.sh)。
#             内存看门狗触发过也算挂起,要 make memwatch-reset 才解除(它的策略就是不自动拉起)。
#
# 用法:stack-recover.sh <stack-id>          # 常驻循环(systemd 跑的就是这个)
#       stack-recover.sh <stack-id> --once   # 只读:打印现在看到什么、会怎么做
# ============================================================
set -uo pipefail
# shellcheck source=/dev/null
. "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../stacks/_lib/common.sh"

INTERVAL="${RECOVER_INTERVAL:-20}"  # 每隔几秒看一次
CONFIRM=3                           # 连续几次没在跑才动手;第 2、3 次拉起前要等 3 倍、9 倍
MAX_TRIES=3; WINDOW=3600            # 这么多秒之内最多拉起几次
LAUNCH_LIMIT=1800                   # 单次拉起最长几秒

load_stack "${1:?用法: stack-recover.sh <stack-id> [--once]}"
F="${RECOVER_DIR:-$REPO_ROOT}/$STACK_ID"      # 状态文件前缀:.hold .good .tries .cycle .log
BOOT="$HOME/$STACK_ID-start.log"              # 与 make run 同一个文件,make boot-log 照样能看
FIRED="${RECOVER_FIRED:-/tmp/.$STACK_ID-memwatch-fired}"   # mem-watch.sh 触发后留下的状态文件
N=0; LAST=""

log(){ echo "$(date '+%F %T') $*" | tee -a "$F.log"; }
say(){ [ "$1" = "$LAST" ] || log "$2"; LAST="$1"; }   # 状态没变就不重复记

# 挂起中就打印原因,rc=0
held(){
  [ -e "$F.hold" ] && { cat "$F.hold"; return 0; }
  [ -e "$FIRED" ] && { echo "内存看门狗触发过,先 make memwatch-reset"; return 0; }
  return 1
}

# --- 看:每台一次 docker 查询 ---------------------------------------------------
# 打印 running <id> | dead <id> exit=<码> | missing;docker 没回应则 rc≠0
probe(){
  local n s
  n=$(timeout 15 docker ps -a --format '{{.Names}}') || return 1
  printf '%s\n' "$n" | grep -qxF -- "$1" || { echo missing; return 0; }
  s=$(timeout 15 docker inspect -f '{{.State.Running}} {{.Id}} {{.State.ExitCode}}' "$1") || return 1
  # shellcheck disable=SC2086
  set -- $s
  if [ "$1" = true ]; then echo "running ${2:0:12}"; else echo "dead ${2:0:12} exit=$3"; fi
}
on_worker(){ timeout 45 ssh -o BatchMode=yes -o ConnectTimeout=8 "$STACK_WORKER_IP" bash -s; }
head_state(){ probe "${STACK_CONTAINERS%% *}" 2>/dev/null || echo unknown; }
worker_state(){
  [ -n "${STACK_WORKER_CONTAINER:-}" ] || { echo "running -"; return; }   # 单节点栈
  { declare -f probe; printf 'probe %q\n' "$STACK_WORKER_CONTAINER"; } | on_worker 2>/dev/null || echo unknown
}

# 有 start / stop / prepare / launch 在跑:人在操作,或者上一轮还没结束
busy(){
  local p
  for p in $(pgrep -f '(^|/)bash ([^ ]*/)?(start|stop|prepare|[a-z0-9]+-launch)\.sh'); do
    case "$(readlink "/proc/$p/cwd" 2>/dev/null) $(tr '\0' ' ' 2>/dev/null < "/proc/$p/cmdline")" in
      "$STACK_DIR"*|*"/$STACK_ID-launch.sh"*) return 0 ;;
    esac
  done
  return 1
}

# 注册表里别的栈,有容器在本栈占用的机器上跑就列出来
others_running(){
  local names more id c
  names=$(timeout 15 docker ps --format '{{.Names}}') || return 1
  if [ -n "${STACK_WORKER_CONTAINER:-}" ]; then
    more=$(echo "docker ps --format '{{.Names}}'" | on_worker) || return 1
    names="$names
$more"
  fi
  for id in $(stack_ids_active); do
    [ "$id" = "$STACK_ID" ] && continue
    for c in $(stack_field "$id" STACK_CONTAINERS) $(stack_field "$id" STACK_WORKER_CONTAINER); do
      printf '%s\n' "$names" | grep -qxF -- "$c" && echo "$id($c)"
    done
  done | sort -u
  return 0
}

# 真实生成一次并数 token:/health 和 /v1/models 在僵尸 TP 组上照样返回 200(gotcha #1)
proves(){
  python3 -I - "$STACK_PORT" "$STACK_MODEL" "${STACK_THINK_OFF:-}" >/dev/null 2>&1 <<'PY'
import json, sys, urllib.request as u
port, model, off = sys.argv[1:4]
base = f"http://127.0.0.1:{port}/v1"
assert json.load(u.urlopen(base + "/models", timeout=10))["data"][0]["id"] == model
q = {**json.loads(off or "{}"), "model": model, "max_tokens": 4,
     "messages": [{"role": "user", "content": "Reply with OK."}]}
r = u.Request(base + "/chat/completions", json.dumps(q).encode(), {"Content-Type": "application/json"})
assert json.load(u.urlopen(r, timeout=120))["usage"]["completion_tokens"] > 0
PY
}

# --- 判:纯函数,回归测试直接测它 -----------------------------------------------
# $1=rank0 $2=rank1(running/dead/missing/unknown) $3=这个 rank0 容器见过能生成 $4=正在恢复途中
decide(){
  case "$1/$2" in
    running/running) echo up ;;
    *unknown*)       echo wait ;;
    # 恢复途中容器也可能暂时不在:start.sh 先删旧容器,再过检查,检查没过就停在这里
    missing/*)       if [ "$4" = 1 ]; then echo down; else echo idle; fi ;;
    *)               if [ "$3" = 1 ] || [ "$4" = 1 ]; then echo down; else echo unproven; fi ;;
  esac
}

tries(){ awk -v t="$(( $(date +%s) - WINDOW ))" '$1 > t' "$F.tries" 2>/dev/null | wc -l | tr -d ' '; }

# --- 做 ------------------------------------------------------------------------
recover(){ # $1=rank0 状态 $2=rank1 状态 $3=这一小时里已经拉起过几次
  local other pid t0 rc why
  other=$(others_running) || { say other "查不了两台上还有什么在跑,先不拉起"; return; }
  [ -z "$other" ] || { say other "不拉起:$(echo $other) 在跑,会抢同一份 GPU 内存"; return; }
  t0=$(date +%s); echo "$t0" >> "$F.tries"; : > "$F.cycle"; N=0; LAST=""
  log "第 $(($3 + 1))/$MAX_TRIES 次拉起(rank0=$1 rank1=$2)"
  set -m; bash -c "$STACK_RECOVER_CMD" > "$BOOT" 2>&1 < /dev/null & pid=$!; set +m   # 自成进程组,好整组中止
  while kill -0 "$pid" 2>/dev/null; do
    why=$(held) || { [ $(( $(date +%s) - t0 )) -gt "$LAUNCH_LIMIT" ] && why="超过 ${LAUNCH_LIMIT}s"; }
    if [ -n "$why" ]; then
      kill -- "-$pid" 2>/dev/null; wait "$pid" 2>/dev/null
      while busy; do sleep 1; done                      # 让 make stop 自己的 stop.sh 先跑完
      case "$(head_state)/$(worker_state)" in
        missing*/missing*) ;;
        *) bash -c "$STACK_STOP_CMD" >> "$BOOT" 2>&1 ;;  # start.sh 可能刚好又建了容器:停干净
      esac
      log "拉起中止:$why"
      return
    fi
    sleep 1
  done
  wait "$pid"; rc=$?
  if [ "$rc" = 0 ]; then log "拉起完成,用时 $(( $(date +%s) - t0 ))s"
  else log "拉起失败 rc=$rc,$BOOT 的最后几行:"; tail -n 5 "$BOOT" | sed 's/^/    /' | tee -a "$F.log"; fi
}

tick(){
  local h w hid good=0 cycle=0 n why
  if why=$(held); then
    say "hold $why" "已挂起($why),make run 之后继续看护"
    rm -f "$F.cycle" "$F.tries"; N=0; return
  fi
  if busy; then say busy "有人正在启停,先不插手"; N=0; return; fi
  h=$(head_state); w=$(worker_state)
  hid=$(echo "$h" | awk '{print $2}')
  [ -n "$hid" ] && [ "$hid" = "$(cat "$F.good" 2>/dev/null)" ] && good=1
  [ -e "$F.cycle" ] && cycle=1
  case "$(decide "${h%% *}" "${w%% *}" "$good" "$cycle")" in
    up)
      N=0
      if [ "$good" = 0 ]; then
        proves || { say loading "两台都在跑,但还没生成成功(在加载,或者很忙)"; return; }
        echo "$hid" > "$F.good"; LAST=""
      fi
      rm -f "$F.cycle"; say up "看护中:两台都在跑,已确认能生成($hid)" ;;
    wait)     N=0; say wait "有一台读不到,等它回来(rank0=$h rank1=$w)" ;;
    idle)     N=0; say idle "容器不在:是人或内存看门狗停的,不拉起" ;;
    unproven) N=0; say unproven "没在跑,但这个容器从没生成成功过,留给人看(rank0=$h rank1=$w)" ;;
    down)
      N=$((N + 1)); n=$(tries)
      [ "$N" -gt 1 ] || say down "没在跑(rank0=$h rank1=$w),再确认几次"
      [ "$N" -ge "$CONFIRM" ] || return 0
      if [ "$n" -ge "$MAX_TRIES" ]; then
        echo "$(date '+%F %T') 一小时内拉起 $n 次都没站住" > "$F.hold"
        log "放弃:一小时内拉起 $n 次都没站住,等人处理(修好后 make run)"
      elif [ "$N" -ge $(( CONFIRM * 3 ** n )) ]; then recover "$h" "$w" "$n"; fi ;;
  esac
}

once(){
  local h w hid good=0 cycle=0
  h=$(head_state); w=$(worker_state); hid=$(echo "$h" | awk '{print $2}')
  [ -n "$hid" ] && [ "$hid" = "$(cat "$F.good" 2>/dev/null)" ] && good=1
  [ -e "$F.cycle" ] && cycle=1
  echo "rank0=$h  rank1=$w"
  echo "挂起=$(held || echo 否)  见过它生成=$good  恢复途中=$cycle  一小时内拉起=$(tries)/$MAX_TRIES"
  echo "判断=$(decide "${h%% *}" "${w%% *}" "$good" "$cycle")(up=正常 down=会拉起 wait=等机器 idle=人停的 unproven=留给人)"
}

[ "${RECOVER_LIB_ONLY:-}" = 1 ] && return 0
[ "${2:-}" = --once ] && { once; exit 0; }
[ -n "${STACK_RECOVER_CMD:-}" ] || { log "stacks/$STACK_ID/stack.env 没有 STACK_RECOVER_CMD,不知道怎么拉起"; exit 3; }
log "启动:看护 $STACK_ID,每 ${INTERVAL}s 一次,拉起命令:$STACK_RECOVER_CMD"
while :; do tick; sleep "$INTERVAL"; done
