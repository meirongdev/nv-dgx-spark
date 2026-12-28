# Reference

> 当前生效的跨栈架构、客户端、网络、压测、调优与避坑真相源（R1）。文件名不带日期，正文变更须同步更新 `Last updated:`（R3）。

| 文档 | 内容 |
|---|---|
| [stacks.md](stacks.md) | 已注册模型栈清单（`make stack-table` 生成）、身份原则与各回滚栈陷阱速览 |
| [gotchas.md](gotchas.md) | 11 条跨栈硬坑（僵尸 TP 组、GPU 节点互斥、代理绕道、静态 DNS、静默标识错配、任意模型名 200、慢上传 400） |
| [auto-mitigation.md](auto-mitigation.md) | GB10 统一内存防 OOM：节点驻留看门狗 `dgx-memwatch@<stack>`、cgroup 否决实测与 homelab 告警对账 |
| [gb10-tuning.md](gb10-tuning.md) | GB10 主机级调优：双机 2,200 MHz 时钟上限 A/B 与时间线、不存在/不动旋钮、双轨/第二根 QSFP 否决实测 |
| [clients.md](clients.md) | codex / Qwen Code 客户端接入、A/B 两机布局差异、`dsv41` function-only 限制、effort 语义与换机重建骨架 |
| [benchmarking.md](benchmarking.md) | 投机解码吞吐测量方法学、五大陷阱、4.6% 噪声地板、当前基线与已否决 NVFP4-KV 配方 |
| [china-network-mirrors.md](china-network-mirrors.md) | 中国大陆网络通道：daocloud / 南大源（ghcr/nvcr）/ ModelScope / 200G 拷贝与 S1 代理避坑 |
