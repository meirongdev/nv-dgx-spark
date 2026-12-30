#!/usr/bin/env bash
# ============================================================
# stack-recover 判断逻辑回归(make recover-test)。纯本地:探测和启停都打桩,不碰集群、不发 SSH。
#
# 两个方向都会出事:该拉不拉 = 服务一直挂着;不该拉却拉 = 撤销了人或看门狗的停机,
# 撞上重建镜像就是整机 OOM(两台没有 BMC)。所以「不动手」的用例都跑 12 轮(误拉起在第 3 轮就会出现)。
#
# 直接 source 真脚本(RECOVER_LIB_ONLY=1),测的是线上那份逻辑,不是复制品。
# ============================================================
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir -p "$T/stacks/fake" "$T/stacks/other"
cat > "$T/stacks/fake/stack.env" <<'ENV'
STACK_ID=fake; STACK_NAME=fake; STACK_RUNTIME=docker; STACK_MODEL=fake-model; STACK_PORT=1
STACK_HEAD=100.97.87.120; STACK_NODES=2; STACK_GPU_NODES="100.97.87.120 100.67.164.92"
STACK_DIR=/nonexistent; STACK_CONTAINERS=rank0; STACK_WORKER_CONTAINER=rank1; STACK_WORKER_IP=192.0.2.1
STACK_START_CMD='echo started'; STACK_STOP_CMD='echo x >> "$REPO_ROOT/stopped"'
STACK_RECOVER_CMD='echo x >> "$REPO_ROOT/launched"; eval "$LAUNCH"'
ENV
cat > "$T/stacks/other/stack.env" <<'ENV'
STACK_ID=other; STACK_NAME=other; STACK_RUNTIME=docker; STACK_MODEL=other-model; STACK_PORT=2
STACK_HEAD=100.97.87.120; STACK_CONTAINERS=other-head; STACK_WORKER_CONTAINER=other-worker
ENV
export REPO_ROOT="$T" HOME="$T" LAUNCH=true
RECOVER_DIR="$T"; RECOVER_FIRED="$T/fired"; RECOVER_LIB_ONLY=1
# shellcheck source=/dev/null
. "$HERE/stack-recover.sh" fake
for fn in tick recover decide held probe others_running; do   # source 失败时断言会「什么都没发生」而假通过
  type "$fn" >/dev/null 2>&1 || { echo "FATAL: stack-recover.sh 没加载成功($fn 缺失)"; exit 2; }
done

# --- 打桩 ----------------------------------------------------------------------
sleep(){ command sleep 0.02; }
timeout(){ shift; "$@"; }
docker(){ case "$1" in ps) [ "$DOCKER_RC" = 0 ] && printf '%s\n' $NAMES; return "$DOCKER_RC" ;; inspect) echo "$INSPECT" ;; esac; }
on_worker(){ [ "$WORKER_RC" = 0 ] && bash -c "docker(){ printf '%s\n' $WNAMES; }; $(cat)"; return "$WORKER_RC"; }
DOCKER_RC=0 WORKER_RC=0 NAMES="" WNAMES="" INSPECT=""

pass=0; fail=0
check(){ if [ "$2" = "$3" ]; then printf '  PASS  %s\n' "$1"; pass=$((pass+1));
         else printf '  FAIL  %s  (期望 [%s] 实际 [%s])\n' "$1" "$2" "$3"; fail=$((fail+1)); fi; }

echo "=== 读容器状态 ==="
NAMES="rank0-old xrank0"; check "名字只是相似 → 不算它" "missing" "$(head_state)"
NAMES="rank0"; INSPECT="true abc 0"; check "在跑" "running abc" "$(head_state)"
INSPECT="false abc 137"; check "崩了 → 带退出码" "dead abc exit=137" "$(head_state)"
DOCKER_RC=1; check "docker 没回应 → unknown,不是 missing" "unknown" "$(head_state)"; DOCKER_RC=0
WORKER_RC=255; check "连不上对端 → unknown" "unknown" "$(worker_state)"
check "连不上对端 → 不能说没有别的栈在跑" "1" "$(others_running >/dev/null; echo $?)"; WORKER_RC=0
NAMES="rank0"; WNAMES="other-worker"; check "别的栈只剩 worker 在跑也要看见" "other(other-worker)" "$(others_running)"
NAMES="rank0"; WNAMES="rank1"; check "自己的容器不算别的栈" "" "$(others_running)"

# 从这里起,两台的状态由变量直接给
head_state(){ echo "$H"; }
worker_state(){ echo "$W"; }
busy(){ return "$BUSY"; }
others_running(){ echo "$OTHER"; }
proves(){ return "$PROVES"; }
count(){ if [ -f "$T/$1" ]; then wc -l < "$T/$1" | tr -d ' '; else echo 0; fi; }
ticks(){ local i; for i in $(seq 1 "$1"); do tick >/dev/null; done; }
fresh(){ # 一对已经确认能生成的容器在跑
  rm -f "$T"/fake.* "$T/launched" "$T/stopped" "$T/fired"; N=0; LAST=""; LAUNCH=true; LAUNCH_LIMIT=1800
  H="running aaa" W="running bbb" BUSY=1 OTHER="" PROVES=0; ticks 1
}
DEAD0="dead aaa exit=75" DEAD1="dead bbb exit=137"

echo; echo "=== 该拉起 ==="
fresh; ticks 12; check "两台都好 → 不动" "0" "$(count launched)"
fresh; W="$DEAD1"; ticks 2; check "rank1 崩了,只看到 2 次 → 先不动" "0" "$(count launched)"
ticks 1; check "★ 第 3 次还是没在跑 → 拉起" "1" "$(count launched)"
fresh; H="$DEAD0" W="$DEAD1"; ticks 3; check "★ 两台都没在跑(机器重启后)→ 拉起" "1" "$(count launched)"
fresh; W=missing; ticks 3; check "rank0 在跑、rank1 没了 → 拉起" "1" "$(count launched)"
fresh; W="$DEAD1"; ticks 2; W="running bbb"; ticks 1; W="$DEAD1"; ticks 2
check "中间好过一次 → 重新数" "0" "$(count launched)"

echo; echo "=== 不该拉起(各跑 12 轮)==="
fresh; H=missing W=missing; ticks 12; check "★ 容器被 stop.sh 删了(人或看门狗停的)" "0" "$(count launched)"
fresh; echo "make stop" > "$T/fake.hold"; W="$DEAD1"; ticks 12; check "★ 挂起中" "0" "$(count launched)"
rm "$T/fake.hold"; ticks 3; check "  make run 解除后恢复看护" "1" "$(count launched)"
fresh; : > "$T/fired"; W="$DEAD1"; ticks 12; check "★ 内存看门狗触发过" "0" "$(count launched)"
fresh; BUSY=0; W="$DEAD1"; ticks 12; check "有人正在启停" "0" "$(count launched)"
fresh; OTHER="other(x)"; W="$DEAD1"; ticks 12; check "★ 别的栈在跑" "0" "$(count launched)"
check "  且日志不刷屏" "yes" "$([ "$(count fake.log)" -le 5 ] && echo yes || echo "$(count fake.log) 行")"
fresh; H="dead zzz exit=1"; W=missing; ticks 12; check "★ 从没生成成功过的新容器" "0" "$(count launched)"
fresh; H="running zzz"; PROVES=1; ticks 5; H="dead zzz exit=1"; ticks 12
check "  在跑但没生成成功过,也不算见过" "0" "$(count launched)"
fresh; H="$DEAD0" W=unknown; ticks 12; check "★ S2 读不到(断电)→ 只等" "0" "$(count launched)"
check "  且不消耗次数" "0" "$(tries)"
W="$DEAD1"; ticks 3; check "  S2 回来后自己接上" "1" "$(count launched)"

echo; echo "=== 拉起之后 ==="
fresh; W="$DEAD1"; ticks 3; H="running ccc" W="running ddd"; ticks 1
check "拉起成功 → 记住新容器" "ccc" "$(cat "$T/fake.good")"
H=missing W=missing; ticks 12; check "★ 之后人 make stop → 不再拉" "1" "$(count launched)"
fresh; W="$DEAD1"; LAUNCH=false; ticks 3; H=missing W=missing     # start.sh 删了旧容器后才失败
ticks 8; check "失败一次,退避中 → 还不动" "1" "$(count launched)"
ticks 1; check "★ 容器已经没了也接着试(第 2 次)" "2" "$(count launched)"
ticks 26; check "第 3 次前等得更久" "2" "$(count launched)"
ticks 1; check "第 3 次" "3" "$(count launched)"
ticks 12; check "★ 一小时 3 次用完 → 停手" "3" "$(count launched)"
check "  并挂起等人" "yes" "$([ -s "$T/fake.hold" ] && echo yes || echo no)"

echo; echo "=== 拉起途中 ==="
fresh; W="$DEAD1"; LAUNCH='echo $$ > "$REPO_ROOT/pid"; command sleep 30 & wait'
( command sleep 0.4; echo "make stop" > "$T/fake.hold" ) & t0=$(date +%s); ticks 3
check "★ 途中有人 make stop → 马上中止" "yes" "$([ $(( $(date +%s) - t0 )) -lt 5 ] && echo yes || echo no)"
check "  启动进程确实没了" "no" "$(kill -0 -- "-$(cat "$T/pid")" 2>/dev/null && echo yes || echo no)"
check "  还有容器在 → 停干净" "1" "$(count stopped)"
fresh; W="$DEAD1"; LAUNCH='command sleep 30'; ( command sleep 0.4; : > "$T/fired" ) & ticks 3
check "★ 途中内存看门狗触发 → 也中止并停干净" "1" "$(count stopped)"
fresh; W="$DEAD1"; LAUNCH='command sleep 30'; LAUNCH_LIMIT=0; ticks 3
check "超时 → 中止并停干净" "1" "$(count stopped)"

echo; echo "=== make stop / run 与 preflight 的配合(真的跑那段远端命令)==="
# shellcheck source=/dev/null
. "$HERE/../stacks/_lib/adapter-docker.sh"
# shellcheck source=/dev/null
. "$HERE/../stacks/_lib/preflight.sh"
NODE="$T/node"; mkdir -p "$NODE/bin"
printf '#!/bin/sh\necho some-container\n' > "$NODE/bin/docker"
printf '#!/bin/sh\n[ "$3" = dgx-recover@fake ]\n' > "$NODE/bin/systemctl"
printf '#!/bin/sh\n[ "$1" != new-session ] || sh -c "$5"\n' > "$NODE/bin/tmux"
chmod +x "$NODE"/bin/*
sshx(){ shift; HOME="$NODE" PATH="$NODE/bin:$PATH" bash -c "$*"; }
rm -f "$T/stopped"; adapter_stop; check "没装自动恢复 → make stop 照常停" "1" "$(count stopped)"
check "  且不留文件" "no" "$([ -e "$NODE/dgx-recover" ] && echo yes || echo no)"
mkdir "$NODE/dgx-recover"; touch "$NODE/dgx-recover/fake.good" "$NODE/dgx-recover/gone.good" "$NODE/dgx-recover/fake.cycle"
check "★ 开着自动恢复 → preflight 看得见(停用的不算)" "h some-container,h recover:fake," "$(_probe_docker h | tr '\n' ',')"
rm -f "$T/stopped"; adapter_stop; check "装了 → make stop 先写挂起再停" "1 yes" "$(count stopped) $([ -s "$NODE/dgx-recover/fake.hold" ] && echo yes)"
check "  挂起后 preflight 放行" "h some-container," "$(_probe_docker h | tr '\n' ',')"
for STACK_TMUX in 0 1; do    # 两条启动路径各写了一遍远端命令,都要解除
  touch "$NODE/dgx-recover/fake.hold" "$NODE/dgx-recover/fake.cycle"; _remote_bootlog(){ echo "$NODE/boot.log"; }
  STACK_START_CMD='echo started >> $HOME/started'; adapter_start >/dev/null
  check "make run(STACK_TMUX=$STACK_TMUX)→ 解除挂起和上一轮的恢复,再启动" "$((STACK_TMUX + 1))" \
    "$(cd "$NODE" && ls dgx-recover | grep -E 'hold|cycle'; wc -l < started | tr -d ' ')"
done

echo; echo "=== 注册表:写了 STACK_RECOVER_CMD 的栈,字段够不够 ==="
for f in "$HERE"/../stacks/*/stack.env; do
  # 先清掉夹具留下的 STACK_*,否则缺的字段会被它补上,谁都能过
  # shellcheck disable=SC2086
  r="$( unset ${!STACK_@}; . "$f"; [ -n "${STACK_RECOVER_CMD:-}" ] || exit 0
        miss=""; [ -n "${STACK_STOP_CMD:-}" ] || miss="$miss STACK_STOP_CMD"; [ -n "${STACK_DIR:-}" ] || miss="$miss STACK_DIR"
        [ "${STACK_NODES:-1}" = 1 ] || { [ -n "${STACK_WORKER_CONTAINER:-}" ] && [ -n "${STACK_WORKER_IP:-}" ]; } \
          || miss="$miss STACK_WORKER_CONTAINER/STACK_WORKER_IP(看不见 rank1)"
        echo "$STACK_ID:${miss:- ok}" )"
  [ -z "$r" ] || check "${r%%:*}" " ok" "${r#*:}"
done

echo
echo "============================================================"
echo "$pass/$((pass+fail)) 通过"
[ "$fail" -eq 0 ] || exit 1
