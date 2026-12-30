#!/usr/bin/env bash
# ============================================================
# recover-node.sh —— 把 stack-recover.sh 装成栈 head 上的 systemd 服务 dgx-recover@<stack>
#                    (make recover-install / recover-status / recover-uninstall)
#
# 用法(在操作机上跑;不给 id 就是 stacks/PRIMARY):
#   scripts/recover-node.sh install   [id]   # 部署 + enable + restart,读回它看到的状态。不停服
#   scripts/recover-node.sh status    [id]   # 服务状态 + 副本是否落后 + 现在会怎么做 + 最近日志
#   scripts/recover-node.sh uninstall [id]   # disable + stop(文件和日志留着)
#
# ⚠️ 节点上跑的是副本:改了 stack-recover.sh、common.sh 或任何一个 stack.env 之后重跑 install
#    (它要认得每个栈的容器名,才能避开别的栈)。status 会比对 sha256。
# ============================================================
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=/dev/null
. "$REPO/stacks/_lib/common.sh"

ACTION="${1:?用法: recover-node.sh install|status|uninstall [stack-id]}"
load_stack "${2:-}"
ID="$STACK_ID"; HEAD="$STACK_HEAD"; UNIT="dgx-recover@$ID"
DIR="/home/$STACK_SSH_USER/dgx-recover"       # adapter-docker.sh 和 preflight.sh 也认这个目录
FILES="scripts/stack-recover.sh stacks/_lib/common.sh $(cd "$REPO" && echo stacks/*/stack.env)"

install_(){
  [ -n "${STACK_RECOVER_CMD:-}" ] || die "stacks/$ID/stack.env 没有 STACK_RECOVER_CMD:先写明无人值守时怎么拉起它"
  echo "=== $UNIT → $STACK_SSH_USER@$HEAD:$DIR ==="
  sshx "$HEAD" 'sudo -n true' 2>/dev/null || die "$HEAD 上 sudo 要密码(或 ssh 不通)"
  # shellcheck disable=SC2086
  ( cd "$REPO" && COPYFILE_DISABLE=1 tar --no-xattrs --no-mac-metadata -cf - $FILES ) \
    | sshx "$HEAD" "mkdir -p '$DIR' && tar xf - -C '$DIR'" || die "拷文件到 $HEAD 失败"
  sshx "$HEAD" "sudo tee /etc/systemd/system/dgx-recover@.service >/dev/null" <<EOF || die "写单元文件失败"
# 由 nv-dgx-spark scripts/recover-node.sh 生成 —— 改仓库,别改这里。
[Unit]
Description=Bring stack %i back after a crash or reboot (nv-dgx-spark scripts/stack-recover.sh)
After=network-online.target docker.service attic.service
Wants=network-online.target

[Service]
Type=simple
User=$STACK_SSH_USER
ExecStart=/bin/bash $DIR/scripts/stack-recover.sh %i
Restart=always
RestartSec=30
RestartPreventExitStatus=3
# 只杀本脚本:它拉起的 start.sh 和 memguard 也在这个 cgroup 里,重装服务时不能连带杀掉。
KillMode=process

[Install]
WantedBy=multi-user.target
EOF
  sshx "$HEAD" "sudo systemctl daemon-reload && sudo systemctl enable '$UNIT' 2>/dev/null && sudo systemctl restart '$UNIT'" \
    || die "systemctl enable/restart $UNIT 失败"
  sleep 8
  status_ || die "$UNIT 装完状态不对(见上)"
}

# 一次 ssh 取全:Mac → head 走 DERP,逐项 ssh 会把「这次没连上」误报成「副本落后」
status_(){
  local out f stale=0
  out="$(sshx "$HEAD" "
    test -f '$DIR/scripts/stack-recover.sh' || { echo NOT_INSTALLED; exit 0; }
    echo \"active=\$(systemctl is-active '$UNIT') enabled=\$(systemctl is-enabled '$UNIT' 2>/dev/null) since=\$(systemctl show -p ActiveEnterTimestamp --value '$UNIT')\"
    cd '$DIR' && sha256sum $FILES 2>/dev/null | sed 's/^/HASH /'
    bash scripts/stack-recover.sh '$ID' --once
    echo '--- 最近日志($DIR/$ID.log)---'; tail -n 8 '$DIR/$ID.log' 2>/dev/null; exit 0
  ")" || { echo "⚠️ 这次没连上 $HEAD,说明不了服务状态,重试"; return 2; }
  echo "=== $UNIT @ $HEAD ==="
  [ "$out" = NOT_INSTALLED ] && { echo "未安装(make recover-install STACK=$ID)"; return 1; }
  for f in $FILES; do
    printf '%s\n' "$out" | grep -qxF "HASH $(shasum -a 256 "$REPO/$f" | cut -c1-64)  $f" \
      || { echo "⚠️ 节点上的副本落后于仓库:$f"; stale=1; }
  done
  [ "$stale" = 0 ] && echo "副本与仓库一致" || echo "   → 重跑 make recover-install STACK=$ID"
  printf '%s\n' "$out" | grep -v '^HASH '
  printf '%s\n' "$out" | grep -q '^active=active enabled=enabled'
}

case "$ACTION" in
  install)   install_ ;;
  status)    status_ ;;
  uninstall) sshx "$HEAD" "sudo systemctl disable --now '$UNIT'" && echo "$UNIT 已停用(文件和日志留在 $HEAD:$DIR)" ;;
  *) die "未知动作 '$ACTION'(install|status|uninstall)" ;;
esac
