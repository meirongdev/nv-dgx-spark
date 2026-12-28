#!/usr/bin/env bash
# ============================================================
# ingress-buffer.sh —— 栈 head 上的请求缓冲入口(nginx,:8001 → 127.0.0.1:STACK_PORT)
#                      (make ingress-install / ingress-status / ingress-test / ingress-uninstall)
#
# 为什么:TensorFold 读请求体有一个**写死、无旗标**的总时限
#   30 s + Content-Length ÷ 64 KiB/s        (zig/src/server/http_deadline.zig Policy)
# 超时就回 400 {"error":{"message":"incomplete request body"}}。客户端经 Tailscale DERP 中转时
# 上传常只有 8–120 KB/s,而 codex 每轮重发整段历史(69K token ≈ 数百 KB),于是长会话随机 400。
# 2026-12-19 在 S1 本机复现:600 KB 体以 10 KB/s 上传,40.0 s 后 400,只收到 410 KB。
#
# 做法:nginx 先把慢客户端的整个请求体收完(proxy_request_buffering on,只限「两次读之间
# 停顿 ≤ client_body_timeout」,不限总时长),再经 loopback 毫秒级转给引擎;响应不缓冲
# (proxy_buffering off),SSE 照常逐块流出。:8000 原样保留,不重启栈、零停机。
#
# ⚠️ nginx 必须给上游加 X-Forwarded-For:无 API key 的 TensorFold 把「来自 loopback 且没有任何
#    转发头」的调用者当本机管理员(可取消他人请求、清 prompt cache、删存储状态,cancel_ids.zig)。
#    不加这个头,所有经 :8001 进来的远端客户端都会继承本机权限。
#
# 用法(在操作机上跑;不给 id 就是 stacks/PRIMARY):
#   scripts/ingress-buffer.sh install   [id]   # 装 nginx(若缺)+ 写配置 + reload,经入口读回 /v1/models
#   scripts/ingress-buffer.sh status    [id]   # 服务状态 + 配置是否落后于注册表 + 经入口的身份
#   scripts/ingress-buffer.sh test      [id]   # 在 head 上限速慢上传,经入口发真实生成(DIRECT=1 同时对照 :8000)
#   scripts/ingress-buffer.sh uninstall [id]   # disable --now nginx(包与配置留着)
#
# 可调:INGRESS_PORT(默认 8001)· TEST_BYTES(默认 600000)· TEST_RATE(curl --limit-rate,默认 10k)
# ⚠️ 换主力栈后 STACK_PORT/STACK_HEAD 可能变 —— 跑 status,报「落后」就重跑 install。
# ============================================================
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/.." && pwd)"
# shellcheck source=/dev/null
. "$REPO/stacks/_lib/common.sh"

ACTION="${1:?用法: ingress-buffer.sh install|status|test|uninstall [stack-id]}"
load_stack "${2:-}"
ID="$STACK_ID"; HEAD="$STACK_HEAD"; UP_PORT="$STACK_PORT"
PORT="${INGRESS_PORT:-8001}"
CONF=/etc/nginx/nginx.conf
LOG=/var/log/nginx/dgx-ingress.log

[ "$PORT" != "$UP_PORT" ] || die "INGRESS_PORT=$PORT 与 $ID 的 STACK_PORT 相同"

# 配置全文。只由这里渲染,status 比对 sha256 判断节点上的副本是否落后。
render_conf(){
  cat <<EOF
# 由 nv-dgx-spark scripts/ingress-buffer.sh 渲染并整份下发(stack=$ID)—— 不要在节点上手改。
# :$PORT 先把慢客户端的请求体收完,再经 loopback 转给 127.0.0.1:$UP_PORT(TensorFold 体读取时限
# 30 s + size/64 KiB/s,DERP 慢链路会被它切断)。响应不缓冲,SSE 逐块流出。
user www-data;
worker_processes 2;
pid /run/nginx.pid;
error_log /var/log/nginx/error.log warn;

events { worker_connections 1024; }

http {
    server_tokens off;
    tcp_nodelay on;
    # 上传耗时 ≈ rt - urt(nginx 收体的时间);urt = 引擎从收到请求到答完。
    log_format ingress '\$time_iso8601 \$remote_addr "\$request" \$status in=\$request_length out=\$bytes_sent rt=\$request_time urt=\$upstream_response_time';
    access_log $LOG ingress;

    # 没有 Upgrade 时显式 close:不复用上游连接,免得撞上引擎侧回收空闲连接的竞态(POST 不会重试)。
    map \$http_upgrade \$connection_upgrade { default upgrade; '' close; }

    server {
        listen $PORT;
        listen [::]:$PORT;

        client_max_body_size 128m;
        client_body_buffer_size 1m;      # 更大的体落盘 /var/lib/nginx/body,不占统一内存
        client_header_timeout 60s;
        client_body_timeout 300s;        # 两次读之间的最长停顿,不是总时长
        send_timeout 600s;
        keepalive_timeout 900s;

        location / {
            proxy_pass http://127.0.0.1:$UP_PORT;
            proxy_http_version 1.1;
            proxy_request_buffering on;
            proxy_buffering off;
            proxy_cache off;
            proxy_set_header Host \$http_host;
            proxy_set_header Upgrade \$http_upgrade;
            proxy_set_header Connection \$connection_upgrade;
            # ⚠️ 必须有:否则远端客户端以「无转发头的 loopback」身份拿到引擎的本机管理权限
            proxy_set_header X-Forwarded-For \$remote_addr;
            proxy_set_header X-Forwarded-Proto \$scheme;
            proxy_connect_timeout 5s;
            proxy_send_timeout 300s;
            proxy_read_timeout 3600s;    # 长 prefill / 非流式长思考
        }
    }
}
EOF
}

conf_sha(){ render_conf | shasum -a 256 | awk '{print $1}'; }

# 经入口读 /v1/models,显式比对 served name(TensorFold 对任意模型名都回 200,gotcha #9/#10)
identity(){
  local got
  got=$(sshx "$HEAD" "curl -sS -m 10 http://127.0.0.1:$PORT/v1/models" 2>/dev/null \
    | python3 -c 'import json,sys; print(" ".join(m["id"] for m in json.load(sys.stdin)["data"]))' 2>/dev/null)
  if grep -q " $STACK_MODEL " <<<" $got "; then
    echo "  身份 ✅ :$PORT/v1/models → $got"
  else
    echo "  身份 ❌ :$PORT/v1/models → '${got:-无应答}'(期望 $STACK_MODEL)"; return 1
  fi
}

install_(){
  echo "=== ingress :$PORT → 127.0.0.1:$UP_PORT on $HEAD ($ID) ==="
  sshx "$HEAD" 'sudo -n true' 2>/dev/null || die "$HEAD 上 sudo 要密码(或 ssh 不通)"

  if ! sshx "$HEAD" 'command -v nginx >/dev/null'; then
    # 宿主 apt 纪律(docs/runbooks/host-maintenance.md):先干跑,只允许新装、零升级、零删除。
    local sim
    sim=$(sshx "$HEAD" 'apt-get -s install --no-install-recommends nginx 2>&1')
    echo "$sim" | grep -E '^(Inst|Remv)' | sed 's/^/  干跑  /'
    grep -qE '^0 upgraded, [0-9]+ newly installed, 0 to remove' <<<"$sim" \
      || die "apt 干跑不是「只新装」(见上)—— 不在栈运行时动其它包,按 host-maintenance SOP 处理"
    awk '/^Inst/ && !/^Inst nginx(-common)? /{bad=1} END{exit !bad}' <<<"$sim" \
      && die "apt 干跑会带进 nginx/nginx-common 以外的包(见上)—— 人工确认后再装"
    sshx "$HEAD" 'sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends -o Dpkg::Options::=--force-confold nginx >/tmp/ingress-apt.log 2>&1' \
      || die "apt 安装失败,见 $HEAD:/tmp/ingress-apt.log"
    echo "  nginx 已安装:$(sshx "$HEAD" 'nginx -v 2>&1')"
  fi

  # 先写到旁边并 nginx -t,通过才换上;原厂 nginx.conf 只备份一次。
  render_conf | sshx "$HEAD" "sudo tee $CONF.dgx-new >/dev/null" || die "写 $CONF.dgx-new 失败"
  sshx "$HEAD" "sudo nginx -t -q -c $CONF.dgx-new" || die "nginx -t 未通过(见上),线上配置未动"
  sshx "$HEAD" "set -e
    [ -e $CONF.orig ] || sudo cp -a $CONF $CONF.orig
    sudo mv $CONF.dgx-new $CONF
    sudo systemctl enable nginx >/dev/null 2>&1
    if systemctl is-active -q nginx; then sudo systemctl reload nginx; else sudo systemctl start nginx; fi" \
    || die "换配置 / reload 失败"
  sleep 1
  sshx "$HEAD" "sudo ss -ltnp | grep -E ':$PORT\\b'" | sed 's/^/  监听  /' \
    || die ":$PORT 没在监听"
  identity || die "经入口身份不符"
  echo "  ✅ 完成。远端客户端 base_url 改为 http://$HEAD:$PORT/v1;慢上传验证:make ingress-test"
}

status_(){
  echo "=== ingress :$PORT → 127.0.0.1:$UP_PORT on $HEAD ($ID) ==="
  echo "  nginx: $(sshx "$HEAD" 'systemctl is-active nginx; systemctl is-enabled nginx' 2>/dev/null | paste -sd/ -)"
  local want have
  want=$(conf_sha)
  have=$(sshx "$HEAD" "sha256sum $CONF 2>/dev/null" | awk '{print $1}')
  if [ "$want" = "$have" ]; then echo "  配置 ✅ 与注册表渲染一致"
  else echo "  配置 ⚠️ 节点副本落后于注册表($ID 的端口/head 变了?)—— 跑 make ingress-install"; fi
  identity || true
  echo "  最近 5 条($LOG,rt-urt ≈ 上传耗时):"
  sshx "$HEAD" "sudo tail -n 5 $LOG 2>/dev/null" | sed 's/^/    /'
}

test_(){
  local bytes="${TEST_BYTES:-600000}" rate="${TEST_RATE:-10k}"
  echo "=== 慢上传:${bytes} B @ ${rate}/s,在 $HEAD 上经 loopback 发真实生成 ==="
  echo "  引擎直连时限 ≈ 30 + ${bytes}/65536 = $(awk -v b="$bytes" 'BEGIN{printf "%.1f", 30 + b/65536}') s"
  # 请求体:身份与关思考 kwarg 全部来自注册表,其余用 JSON 空白填充到目标大小(不增加 prefill)。
  sshx "$HEAD" "MODEL='$STACK_MODEL' THINK_OFF='${STACK_THINK_OFF:-}' BYTES='$bytes' python3 -c '
import json, os
body = {\"model\": os.environ[\"MODEL\"], \"max_tokens\": 8,
        \"messages\": [{\"role\": \"user\", \"content\": \"Reply with exactly: INGRESS-OK\"}]}
if os.environ.get(\"THINK_OFF\"): body.update(json.loads(os.environ[\"THINK_OFF\"]))
s = json.dumps(body)
open(\"/tmp/ingress-slow-body.json\", \"w\").write(s[:-1] + \" \" * max(0, int(os.environ[\"BYTES\"]) - len(s)) + \"}\")
'" || die "在 $HEAD 上生成请求体失败"

  local targets="$PORT" t out ok=0
  [ -n "${DIRECT:-}" ] && targets="$UP_PORT $PORT"
  for t in $targets; do
    out=$(sshx "$HEAD" "curl -sS -m 600 --limit-rate $rate -H 'Content-Type: application/json' \
      --data-binary @/tmp/ingress-slow-body.json -o /tmp/ingress-slow-out.json \
      -w '%{http_code} %{time_total} %{size_upload}' http://127.0.0.1:$t/v1/chat/completions; echo; \
      python3 -c 'import json; r=json.load(open(\"/tmp/ingress-slow-out.json\")); u=r.get(\"usage\") or {}; c=(r.get(\"choices\") or [{}])[0].get(\"message\",{}).get(\"content\"); print(u.get(\"completion_tokens\",0), repr(c) if c is not None else r.get(\"error\",{}).get(\"message\"))'")
    local code secs up toks rest
    read -r code secs up <<<"$(echo "$out" | sed -n 1p)"
    read -r toks rest <<<"$(echo "$out" | sed -n 2p)"
    local label="入口 :$t"; [ "$t" = "$UP_PORT" ] && label="直连 :$t(对照)"
    echo "  $label → HTTP $code,${secs}s,已上传 ${up} B,completion_tokens=${toks:-?} $rest"
    if [ "$t" = "$PORT" ]; then [ "$code" = 200 ] && [ "${toks:-0}" -gt 0 ] 2>/dev/null && ok=1; fi
  done
  sshx "$HEAD" 'rm -f /tmp/ingress-slow-body.json /tmp/ingress-slow-out.json'
  [ "$ok" = 1 ] && echo "  ✅ 慢上传经入口拿到真实生成" || die "经入口的慢上传没有拿到生成结果"

  # 权限闸:经入口的调用者不得拿到引擎的「直连 loopback」管理权限(X-Forwarded-For 必须在)。
  # 取消一个不存在的 id 无副作用:直连回 404,经入口必须回 403 loopback_only。
  local gate
  gate=$(sshx "$HEAD" "curl -sS -m 10 -X POST http://127.0.0.1:$PORT/v1/requests/chatcmpl-ingress-probe-nonexistent/cancel -w ' %{http_code}'")
  if [[ "$gate" == *loopback_only*" 403" ]]; then echo "  ✅ 权限闸:经入口取消请求 → 403 loopback_only"
  else die "经入口取消请求没有被拒(得到:$gate)—— 检查 nginx 是否给上游加了 X-Forwarded-For"; fi
}

uninstall_(){
  sshx "$HEAD" 'sudo systemctl disable --now nginx' && echo "  nginx 已停用($HEAD,包与 $CONF 保留;:$PORT 不再监听)"
}

case "$ACTION" in
  install) install_ ;;
  status) status_ ;;
  test) test_ ;;
  uninstall) uninstall_ ;;
  *) die "未知动作 '$ACTION'(install|status|test|uninstall)" ;;
esac
