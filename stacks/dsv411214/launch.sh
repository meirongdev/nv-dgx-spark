#!/usr/bin/env bash
# dsv411214 启动包装 —— adapter-docker.sh 会 scp 到 S1:/home/admin/dsv411214-launch.sh，
# 并在 tmux 'dsv411214-start' 里执行（定制全部收在 scripts/local.sh）。
set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"
export HF_HUB_OFFLINE=1
cd /home/admin/dsv41-1214-recipe
exec ./start.sh
