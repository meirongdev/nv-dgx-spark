# Playbooks

> 用于在两台 DGX Spark 上部署主机级 Prometheus exporter 的 Ansible 剧本；采集与 Grafana 面板 *"DGX Spark / Node Exporter"* 归属 `~/projects/homelab`。

| 剧本 | 部署对象与方式 | 常用命令 |
|---|---|---|
| `node-exporter-deploy.yml` | `node_exporter`（Docker `--net=host --pid=host`，`:9100`，经 daocloud 拉取并重打标签） | `make node-exporter-deploy` · `make node-exporter-status` · `make node-exporter-logs` |
| `smartctl-exporter-deploy.yml` | `smartctl_exporter`（宿主机 systemd `User=root` 读 `/dev/nvme*`，`:9633`，由控制机下 arm64 二进制再下发） | `make smartctl-exporter-deploy` · `make smartctl-exporter-status` · `make smartctl-exporter-logs` |

## 注意事项

- 清单文件 `inventory.ini` 为 gitignored 生成物，首次运行前先 `make inventory`（真相源在根 `Makefile` 的 `HOSTS`）；Ansible 通过 `uv run ansible …` 执行（`make venv` 初始化）。
- ⚠️ 通过 `ansible -a` 调 `docker --format` 会触发 Jinja2 吞花括号报错（[gotchas.md](../docs/reference/gotchas.md) #7），状态查询已改用直连 `ssh`。
- ⏳ `node-exporter-deploy.yml` 已含 `--path.rootfs=/host`，线上容器待重跑以补齐 `node_filesystem_size_bytes`（[ROADMAP #6](../docs/ROADMAP.md)）。
