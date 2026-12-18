#!/usr/bin/env bash
# mem-watch 去抖逻辑回归测试(make memwatch-test)。纯本地,不碰集群、不发 SSH。
#
# 为什么有这个文件:2026-09-02 发现 tick() 的「每节点各自连续 CRIT_CONSEC 次才
# 动手」从一开始就没生效 —— macOS 自带 bash 3.2 不支持 `declare -A`,两个节点的
# 下标塌到同一个 0。真正的后果不是"计数不准",而是**健康的那个节点每轮都把共享
# 计数清零**,于是危险节点永远攒不满 → 看门狗根本不会触发。它守的是整机 OOM,
# 而节点 OOM 一台一台来,所以这道防线在本机上等于不存在。修完必须有东西钉住它。
#
# 钉住它的是下面 "A 连续危险 + B 健康 → 必须动手" 这一条:把 _key 换回会塌的
# 实现,它会 FAIL(已验证)。
#
# ⚠️ 直接 source 真脚本(MEMWATCH_LIB_ONLY=1),测的是**线上那份**逻辑,
# 不是复制品 —— 与 scripts/test-liveness-probe.py 同思路。
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export MEMWATCH_LIB_ONLY=1
export WATCH_LOG="${TMPDIR:-/tmp}/memwatch-test.log"
export WATCH_STATE="${TMPDIR:-/tmp}/.memwatch-test-fired"
export WATCH_NODES="nodeA nodeB"
export WATCH_CRIT_PCT=5 WATCH_WARN_PCT=8 WATCH_CRIT_CONSEC=2
rm -f "$WATCH_STATE" "$WATCH_LOG"

# shellcheck source=/dev/null
. "$HERE/mem-watch.sh"

# ⚠️ 没有这道自检的话,source 失败时所有断言都会「因为什么都没发生」而假通过 ——
# 本文件第一版就踩了这个,记在这里。
for fn in tick kv_get kv_set node_avail_pct; do
  type "$fn" >/dev/null 2>&1 || { echo "FATAL: mem-watch.sh 没加载成功($fn 缺失)"; exit 2; }
done

# --- 打桩:节点读数与 scale 动作都不出网 -------------------------------------
PCT_A=50 PCT_B=50
node_avail_pct(){ case "$1" in nodeA) echo "$PCT_A";; nodeB) echo "$PCT_B";; *) echo N/A;; esac; }
SCALED=""
scale_down(){ SCALED="$SCALED $1"; printf 'fired\n' > "$WATCH_STATE"; }

pass=0; fail=0
check(){ # check <描述> <期望> <实际>
  if [ "$2" = "$3" ]; then printf '  PASS  %s\n' "$1"; pass=$((pass+1))
  else printf '  FAIL  %s  (期望 [%s] 实际 [%s])\n' "$1" "$2" "$3"; fail=$((fail+1)); fi
}
reset(){ SCALED=""; rm -f "$WATCH_STATE"; kv_set crit nodeA 0; kv_set crit nodeB 0; }

echo "=== 每节点独立去抖(CRIT_CONSEC=2) ==="

# 1. 交替危险不该累积成一次触发(防过敏)。
#    注:这一条在旧 bug 下也是 PASS 的 —— 它守的是另一个方向,不是本次修的那个。
reset; PCT_A=3 PCT_B=50; tick >/dev/null
PCT_A=50 PCT_B=3; tick >/dev/null
check "A 危险1次 + B 危险1次(交替) → 不动手" "" "$SCALED"

# 2. ★ 本次修复的核心用例:同一节点连续危险,**而另一台健康**,必须照样动手。
#    旧实现里 B 健康会把共享计数清零,这条会 FAIL(= 看门狗永不触发)。
reset; PCT_A=3 PCT_B=50
tick >/dev/null; check "A 第1次危险(B 健康) → 不动手" "" "$SCALED"
tick >/dev/null; check "★ A 第2次危险(B 健康) → 必须动手" " nodeA" "$SCALED"

# 3. 中间恢复一次要清零,不能记账。
reset; PCT_A=3; tick >/dev/null
PCT_A=50; tick >/dev/null
PCT_A=3;  tick >/dev/null
check "危险→恢复→危险 → 计数清零,不动手" "" "$SCALED"

# 4. 探不到 = fail-open,不累计(遵循仓库探针哲学:误杀比晚发现贵)。
reset; PCT_A=3; tick >/dev/null
PCT_A=N/A; tick >/dev/null
PCT_A=3;   tick >/dev/null
check "危险→探不到→危险 → 不动手" "" "$SCALED"

# 5. 已触发过就保持,不重复动手(state 文件在)。
reset; PCT_A=3; tick >/dev/null; tick >/dev/null
SCALED=""; tick >/dev/null
check "已触发后保持,不重复 scale" "" "$SCALED"

echo
echo "=== 阈值边界 ==="
reset; PCT_A=5 PCT_B=50; tick >/dev/null; tick >/dev/null
check "available 恰好等于 CRIT_PCT(5) → 视为危险" " nodeA" "$SCALED"
reset; PCT_A=6 PCT_B=50; tick >/dev/null; tick >/dev/null
check "available=6 高于临界 → 不动手(仅 warn 区)" "" "$SCALED"
# 2026-11-17:读数曾被向下取整成整数再比较,"CRIT 5" 实际在 < 6% 就触发 —— dsv41 因此在 S1 剩 3.3 GiB
# (2.7%,CRIT 2)时被停掉。小数读数必须按原值比较。
reset; PCT_A=5.40 PCT_B=50; tick >/dev/null; tick >/dev/null
check "★ available=5.40 高于 CRIT 5 → 不动手(取整成 5 就会误杀)" "" "$SCALED"
reset; PCT_A=4.99 PCT_B=50; tick >/dev/null; tick >/dev/null
check "available=4.99 低于 CRIT 5 → 动手" " nodeA" "$SCALED"
# 11-17 那次的读数:MemTotal 127,600,748 kB、MemAvailable 3,460,000 kB(≈3.30 GiB)→ 必须是 2.71,不是 2
check "★ 真实读数带两位小数(11-17 的 3.30 GiB → 2.71)" "2.71" "$(MEMWATCH_LIB_ONLY=1 bash -c '. '"$HERE"'/mem-watch.sh
  node_route(){ echo nodeX; }; _ssh(){ printf "MemTotal 127600748\nMemAvailable 3460000\n"; }; node_avail_pct nodeX')"

echo
echo "=== engine_running:探不到时必须是 0,不能是空串 ==="
# 2026-10-27 之前 ssh 失败时它输出空串,主循环 `[ "" -gt 0 ]` 刷 "integer expected"。
_real_ssh_head="$(declare -f ssh_head)"
ssh_head(){ return 255; }
check "ssh 失败 → 0" "0" "$(engine_running)"
ssh_head(){ printf '1\n'; }
check "一个容器在跑 → 1" "1" "$(engine_running)"
eval "$_real_ssh_head"

echo
echo "=== 驻留节点:谁走本机、谁走 200G ==="
# 驻留形态的全部意义是「不经 Tailscale」。映射错了的话它会悄悄退回 tailnet IP ——
# 照样能跑,直到下一次 DERP 抖动。
ON_NODE="" NODE_ADDRS="nodeA=icA nodeB=icB"
check "操作机形态:原样走身份 IP" "nodeB" "$(node_route nodeB)"
ON_NODE="nodeA"
check "驻留 nodeA:自己 → local" "local" "$(node_route nodeA)"
check "驻留 nodeA:对端 → 内网地址" "icB" "$(node_route nodeB)"
check "映射里没有的节点 → 退回身份 IP" "nodeC" "$(node_route nodeC)"
ON_NODE=""

echo
echo "=== 身份来自注册表(不再有写死的默认栈)==="
# 旧版这两条断言钉的是「默认值等于 v4flash」。那正是问题本身 —— 换栈漏改时,
# 看门狗会带着一个看起来很正常的旧身份继续跑。现在钉的是相反的东西:
# **身份必须从 stacks/ 推导出来,且每个注册的栈都要有能真正停下它的动作。**
MW="$HERE/mem-watch.sh"
# ⚠️ 必须把本文件为了打桩而设的环境变量**摘掉**再调子进程 —— 否则 MEMWATCH_LIB_ONLY
#    会让被测脚本跳过注册表加载,而 WATCH_NODES=nodeA/nodeB 之类会盖住推导结果,
#    于是断言测的是打桩值,不是真实推导。(第一版就是这么假通过的。)
cfg(){ env -u MEMWATCH_LIB_ONLY -u WATCH_NODES -u WATCH_STACK \
           -u WATCH_MODE -u WATCH_STATE -u WATCH_LOG \
       bash "$MW" --config ${1:+"$1"} 2>/dev/null \
     | awk -F= -v k="$2" '$1==k{sub(/^[^=]*=/,""); print}'; }

PRIMARY_ID="$(cat "$HERE/../stacks/PRIMARY" | tr -d '[:space:]')"
check "不带参数时守的是 stacks/PRIMARY" "$PRIMARY_ID" "$(cfg '' STACK)"
check "指定栈时跟着走(glm53)" "glm53" "$(cfg glm53 STACK)"
check "docker 栈推导出停机命令" "./start.sh stop" "$(cfg glm53 DOCKER_STOP)"

# ★ 对**每一个**注册的栈都验一遍「真要动手时动得了」。新加的栈自动进这个循环 ——
#   不用改这个文件,而漏填停机动作会在这里当场响,不是等到整机 OOM 那天。
. "$HERE/../stacks/_lib/common.sh"
set +o pipefail
#
# ⚠️ 这里只能验**形态**,验不了那个文件在远端到底在不在(本测试纯本地,不碰集群)。
#    真正的存在性检查在 mem-watch.sh 的启动自检里。两边必须认同一套规则 ——
#    2026-09-20 就是因为不认同而漏了一个栈:这里只验了「字段非空」就报
#    「动作可用」,而启动自检只认路径形态,于是 qwen38 的裸命令停机动作
#    (docker rm -f …)被拼成 /home/admin/docker,那个栈**从来没有过能启动的
#    看门狗**,测试却一路绿灯。一个分不清「通过」和「根本没运行」的检查器,
#    比没有检查器更糟(stacks/README.md 规则 5)。
for id in $(stack_ids_active); do
  case "$(cfg "$id" MODE)" in
    docker)
      stop="$(cfg "$id" DOCKER_STOP)"; head="${stop%% *}"
      if [ -z "$stop" ] || [ -z "$(cfg "$id" DOCKER_CONTAINERS)" ]; then
        r="缺 STACK_MEMWATCH_STOP/STACK_CONTAINERS"
      else
        case "$head" in
          ./*|/*) r=ok ;;                       # STACK_DIR 下的脚本 → 自检 test -x
          */*)    r="'$head' 既不是 ./ 或 / 开头的路径,又带斜杠 —— 启动自检两条分支都过不了" ;;
          *)      r=ok ;;                       # 裸命令 → 自检 command -v
        esac
      fi ;;
    # k3s 运行时已于 2026-09-20 整体下线 —— 任何非 docker 形态都是配置错误,
    # 而 mem-watch.sh 的启动自检对它直接 exit 3。两边必须认同一套规则。
    *) r="未知 MODE(只剩 docker 一种形态)" ;;
  esac
  check "栈 $id 的看门狗动作可用" "ok" "$r"
  [ -n "$(cfg "$id" NODES)" ] && r=ok || r="缺 STACK_MEMWATCH_NODES"
  check "栈 $id 声明了要盯哪些节点" "ok" "$r"
  w="$(cfg "$id" WARN_PCT)"; c="$(cfg "$id" CRIT_PCT)"
  [ "$w" -gt "$c" ] 2>/dev/null && r=ok || r="warn=$w crit=$c —— warn 线必须高于 crit 线"
  check "栈 $id 的阈值自洽" "ok" "$r"
done
# 驻留节点要靠这张表绕开 Tailscale:每个被盯的节点都得有内网地址。
for id in $(stack_ids_active); do
  for n in $(cfg "$id" NODES); do
    case " $STACK_NODE_IC_MAP " in *" $n="*) r=ok ;; *) r="$n 不在 STACK_NODE_IC_MAP 里" ;; esac
    check "栈 $id 的节点 $n 有 200G 地址" "ok" "$r"
  done
done

rm -f "$WATCH_STATE" "$WATCH_LOG"
echo
echo "============================================================"
echo "$pass/$((pass+fail)) 通过"
[ "$fail" -eq 0 ] || exit 1
