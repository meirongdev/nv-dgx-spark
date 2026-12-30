# 模型栈注册表与现役清单

> Last updated: 2026-12-30
> Status: 生效事实
> 本页是集群模型栈清单的文档真相源；**机器真相源**为 [`stacks/PRIMARY`](../../stacks/PRIMARY) 与 `stacks/<id>/stack.env`。
> 新增栈契约见 [`stacks/README.md`](../../stacks/README.md)；换主力栈 SOP 见 [`runbooks/stack-switch.md`](../runbooks/stack-switch.md)。

## 已注册的 DGX 推理栈

> 下表由 `make stack-table` 从 `stacks/*/stack.env` 自动生成，勿手改。

<!-- BEGIN generated:stacks -->
| 栈 | 节点 | 端点 | 引擎 / 运行时 | 状态 |
|---|---|---|---|---|
| **DeepSeek-V4.1-Flash-1214 EXL3 2.92bpw 双机 TP=2 (MiaAI-Lab v1.6.1+ 精选 0136–0191, TensorFold Zig, DSpark 草稿)**<br>`STACK=dsv411214` | 2 | `:8000` `DeepSeek-V4.1-Flash-1214` | tensorfold-zig / docker | **primary (2026-12-19 起) —— 占两台 TP=2** |
| DeepSeek-V4.1-Flash-1017 EXL3 2.9bpw 双机 TP=2 (MiaAI-Lab recipe, TensorFold Zig, DSpark 草稿)<br>`STACK=dsv41` | 2 | `:8000` `DeepSeek-V4.1-Flash-1017` | tensorfold-zig / docker | rollback (1017, 2026-12-19 让位给 dsv411214) |
| GLM-5.3-Flash EXL3 4bpw<br>`STACK=glm53` | 2 | `:8888` `GLM-5.3-Flash-EXL3` | vllm-exl3 / docker | rollback (TP=2, GLM) —— 850K ctx |
| Qwen3.8-Flash-Next NVFP4 单机 (bilikaz hibrid48, K=5 MTP)<br>`STACK=hibrid48` | 1 | `:18300` `qwen3.8-flash-next` | vllm-hibrid48 / docker | rollback (S2 单机) —— 2026-09-30 让位给 hibrid48tp2 |
| Qwen3.8-Flash-Next NVFP4 双机 TP=2 (myllmbox cluster hibrid48, K=5 MTP)<br>`STACK=hibrid48tp2` | 2 | `:8000` `qwen3.8-flash-next-tp2-v41` | vllm-hibrid48-cluster / docker | rollback (kit v4.1) —— 2026-10-22 让位给 hibrid48tp2v52 |
| Qwen3.8-Flash-Next hibrid48 双机 TP=2 (myllmbox cluster kit v5.2, K≤7 动态 MTP)<br>`STACK=hibrid48tp2v52` | 2 | `:8000` `qwen3.8-flash-next-tp2` | vllm-hibrid48-cluster-v52 / docker | rollback (kit v5.2) —— 2026-11-14 让位给 dsv41 |
| Qwen3.8-27B-NVFP4 (censored, no speculator)<br>`STACK=qwen38` | 1 | `:8888` `qwen38-27b` | vllm / docker | retired-ish —— 24.9 tok/s |
| Qwen3.8-27B-Uncensored NVFP4 + SGLang + DFlash2<br>`STACK=qwen38un` | 1 | `:8888` `qwen3.8-27b-sglang` | sglang / docker | rollback (S1 单机) —— 2026-09-30 让位给 hibrid48tp2 |
<!-- END generated:stacks -->

> 另有 2 个 `STACK_RUNTIME=external` 栈（`gemma`、`omlx`）指向 Mac 本地 `127.0.0.1:8000`，仅用于 `scripts/qwen-model-switch.sh` 切换客户端，不参与 DGX 互斥。完整客户端身份表见 [clients.md](clients.md)。

## 身份与互斥原则

- **端口不唯一，`STACK_MODEL`（served name）才唯一**：`:8000`、`:8888`、`:18300` 被多个栈复用；执行 `make info STACK=<id>` 查任意栈的端口、模型名、思考 kwarg 与 CoT 字段。
- **五大引擎语义互不兼容**：vLLM、vLLM+EXL3、SGLang、vLLM+PLE-mmap、TensorFold Zig 的 `STACK_THINK_KWARG` / `STACK_THINK_OFF` / `STACK_COT_FIELD` 各不相同——**绝不按模型名推断**，同一权重换引擎构建后 CoT 字段也可能改变（[gotchas.md](gotchas.md) #9）。
- **按 GPU 节点集合判互斥**：`make run` 的 preflight 按 `STACK_GPU_NODES` 遍历全注册表检查节点相交；TP=2 栈占 S1+S2 与一切互斥，S1/S2 单机栈彼此不冲突（[gotchas.md](gotchas.md) #2）。
- **单机回滚栈的存在意义**：TP=2 栈不可分，任一台机器断电即全服务中断（[2026-08-15 复盘](../records/2026-08-15-s2-power-loss.md)）；单机栈用于在存活节点维持降级服务。
- **已删除历史栈**：`qwen38fn` 与 `v4flash` 于 2026-09-20 随 k3s 一起删除，仅存于 git 历史（[k3s-orchestrator-retired.md](../decisions/k3s-orchestrator-retired.md) §12）；`fndgx` 于 2026-09-28 退役为 `stacks/fndgx/stack.env.retired-2026-09-28`。

## 各栈运维与回滚陷阱速览

细节以各自 `stacks/<id>/recipe.yaml`（参数理由）与 `stacks/<id>/notes.md`（运维经过）为准：

| 栈 | 位置与文档 | 启停 / 回滚必知陷阱 |
|---|---|---|
| `dsv411214`（主力） | [`notes.md`](../../stacks/dsv411214/notes.md) · [`recipe.yaml`](../../stacks/dsv411214/recipe.yaml) | 上游 MiaAI-Lab v1.6.1 + `patches-extra/`（`0136–0191` 精选）+ `STREAM_SEARCH`（`20b187c81cd9`，冷启 `38.6 s`）在 S1 `/home/admin/dsv41-1214-recipe`，配置在 `stacks/dsv411214/local.sh`；`VISION_ON_WORKER=1` 将 `dsv41-vision` 放 S2（空闲 60s 卸载）；`memguard.sh` + `dgx-memwatch@dsv411214`（3/2%）双兜底；支持图像与视频 |
| `dsv41` | [`notes.md`](../../stacks/dsv41/notes.md) · [`recipe.yaml`](../../stacks/dsv41/recipe.yaml) · [`tuning-cn.md`](../../stacks/dsv41/tuning-cn.md) | 旧 1017 回滚栈，上游 recipe 在 S1 `/home/admin/dsv41-recipe`，本地偏离只在 `stacks/dsv41/local.sh`；与 `dsv411214` 容器名/状态目录完全隔离，可一键回滚 |
| `hibrid48tp2v52` | [`notes.md`](../../stacks/hibrid48tp2v52/notes.md) · [`recipe.yaml`](../../stacks/hibrid48tp2v52/recipe.yaml) | 上一任主力，仍持有 served name `qwen3.8-flash-next-tp2`；与 `hibrid48tp2` 共用容器名互斥；`run.sh` 等两机均 ≥100 GB 可用才建容器 |
| `hibrid48tp2` | [`notes.md`](../../stacks/hibrid48tp2/notes.md) · [`recipe.yaml`](../../stacks/hibrid48tp2/recipe.yaml) | myllmbox kit v4.1，与 `hibrid48tp2v52` 共用容器名 |
| `glm53` | [`notes.md`](../../stacks/glm53/notes.md) · [`recipe.yaml`](../../stacks/glm53/recipe.yaml) | **只能走 `make run STACK=glm53`**（直接跑上游 `start.sh` 缺 `SKIP_BUILD=1` 会在 S1 构建 OOM）；稳态余量仅 1.8–2.0%，默认阈值看门狗装不上；思考关不掉（最低 `reasoning_effort=low`） |
| `hibrid48` | [`notes.md`](../../stacks/hibrid48/notes.md) · [`recipe.yaml`](../../stacks/hibrid48/recipe.yaml) | S2 单机；依赖 S2 `vm.compaction_proactiveness=0`；设计态空载余量 ~2.4%（看门狗阈值 3/1%） |
| `qwen38un` | [`notes.md`](../../stacks/qwen38un/notes.md) · [`recipe.yaml`](../../stacks/qwen38un/recipe.yaml) | S1 单机 SGLang；**唯一无审查**且支持多模态图像（见 [clients.md](clients.md)）；SGLang 接受任意模型名（gotcha #10） |
| `qwen38` | [`runbook-cn.md`](../../stacks/qwen38/runbook-cn.md) | S1 单机无投机解码降级兜底（24.9 tok/s），容器刻意不设 `--restart` |
