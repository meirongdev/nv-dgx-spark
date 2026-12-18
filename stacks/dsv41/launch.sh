#!/usr/bin/env bash
# dsv41 启动包装 —— adapter-docker.sh 把它 scp 到 S1(head)的 /home/admin/dsv41-launch.sh,
# 然后在 tmux 'dsv41-start' 里跑(定制全部收在上游 scripts/local.sh,不进 make → ssh → tmux → bash
# 的四层引号链)。
#
# 上游 start.sh 一条命令做完:必要时跑 scripts/prepare.sh(镜像 / 权重 / kit / 两个 rank 的权重文件 /
# worker 的 NFS 卷)→ 两台 MIN_AVAIL_GIB(112)闸门 → 起两台 memguard → ssh 到 S2 起 rank1 →
# 本机起 rank0 → 等 API → 冒烟一条 → 打印两台 MemAvailable。服务器已在跑就什么都不动。
#
# T3(2026-11-16 11:12 试过 --prompt-cache-gib 1,同日撤回,stacks/dsv41/tuning-cn.md):9 小时里冷 prefill 少了,
# 但续接时大段重算多了,平摊到每个请求持平;kept state 被池挤掉的次数约 3 倍;S1 多占约 0.5 GiB(最低 3.65 GiB)。
# 回到上游默认 0.5 GiB。要再试别的大小,在下面一行加 `--prompt-cache-gib N`(start.sh 原样交给 rank0 的 serve)。
set -euo pipefail
cd /home/admin/dsv41-recipe
exec ./start.sh
