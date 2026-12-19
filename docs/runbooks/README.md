# Runbooks

> 可直接照抄执行的跨栈运维 SOP（R1）。每篇必含触发条件、验收方式与回滚路径（R3）。单栈部署手册留在各自 `stacks/<id>/`。

| 文档 | 适用场景 |
|---|---|
| [stack-switch.md](stack-switch.md) | 切换主力栈（`make switch TO=<id>` 机器动作 + 客户端/看门狗/文档人工收尾 + 验收与回滚） |
| [host-maintenance.md](host-maintenance.md) | 两台 DGX Spark 宿主 OS 维护（`apt upgrade`、NVIDIA 驱动 pin、内核与 DKMS `-a arm64`） |
