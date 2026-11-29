# 40 - Case4发布前最终代码仓库审计

> 本文记录2026-11-27上午清理后的阻断状态。随后已按用户要求恢复所有归档模型并完成发布门禁修复，当前状态见[41 - Case4发布前恢复与门禁状态](41-case4-release-preparation-20261127.md)。

## 审计结论

**结论：blocked，当前不可发布。**

当前工作树混合了多轮人工开发、板端验证、生成物、我执行但未逐项获得人工确认的模型整理操作，以及失效或互相矛盾的模型清单。必须先由发布负责人决定模型去留并恢复需要人工检验的资产，修复清单和测试，再冻结提交。

本审计只做读取和记录，没有执行回滚、删除或恢复。

审计快照：

```text
Git HEAD: 4a7e88b12c19f26bf73a607d27a8485a2af31d4b
工作树: 232项
已修改: 100项
已删除: 59项
未跟踪: 73项
已暂存: 0项
```

## 我未经逐项人工确认执行的变更

以下是本次会话中我实际执行的模型整理操作。归档保留了数据，但这些操作不能视为已获得人工批准。

| 操作 | 影响 | 当前证据 |
| --- | --- | --- |
| 将`models/candidates/`移出仓库 | 20个候选文件、1,895,611,344字节不再位于运行时模型路径；PPNet离线脚本等引用失效 | 外部归档`D:/Github/Ascend310-model-archive/case4-models-cleanup-20261127/candidates/` |
| 将`models/single-palm-v001/`移出仓库 | 311个文件、487,981,638字节不再位于原发布路径；5个direct-stretch OM的清单路径失效 | 外部归档`.../single-palm-v001/` |
| 将`candidate_runtime_manifest.json`清空 | 原有6个运行时候选全部从本地运行时候选列表移除 | 当前`models`为空，`release_manifest`中的清单哈希已同步改为空文件的哈希 |
| 展平11个嵌套OM文件 | 文件未丢失，但原相对路径改变 | `om/picodet-*`及`om/single-palm-*`文件名 |
| 归档`models/om/picodet-xs-20261116/`和`models/om/single-palm-v001-20t/` | 对应日志、诊断、清单等元数据离开原路径 | 外部归档`om-picodet-xs-20261116/`、`om-single-palm-v001-20t/` |
| 归档`models/onnx/nanodet-all-20261116/` | 其中参考ONNX与根目录`nanodet-plus-m-320-palm.onnx`哈希相同 | 外部归档`onnx-nanodet-all-20261116/` |
| 归档`models/onnx/_eval-summaries/` | 7个历史评测摘要离开原路径 | 外部归档`onnx-eval-summaries/` |
| 修改`release_manifest.json`中的候选清单哈希 | 空候选清单成为当前发布清单事实，可能掩盖候选被移除 | `candidate_runtime_manifest.sha256=2559f25...` |
| 修改Case4文档33、34的本地路径 | 文档改为指向外部归档，不再指向源码仓库 | 两个文档现已修改但未提交 |

归档路径、源路径、文件字节数和目录摘要记录在：

```text
D:/Github/Ascend310-model-archive/case4-models-cleanup-20261127/migration-manifest.json
```

该迁移清单没有批准人、审批时间、确认消息或恢复操作记录，因此只能作为技术备份，不能作为人工批准证据。

## 当前人工可选模型状态

当前掌心/拒绝分类器三份文件仍在本地：

```text
models/onnx/palm-reject-efficientnet-b0.onnx
models/onnx/palm-reject-lcnet-100.onnx
models/onnx/palm-reject-nanodet-shufflenetv2-x1.onnx
models/om/palm-reject-efficientnet-b0.om
models/om/palm-reject-lcnet-100.om
models/om/palm-reject-nanodet-shufflenetv2-x1.om
```

三份模型没有丢，但**没有接入人工模型选择界面或运行时候选清单**：

- `models/registry.json`只生产准入`ccnet`；
- `candidate_runtime_manifest.json`当前为空；
- 三份palm/reject模型只出现在模型资产清单和测试报告中，不在候选运行清单中。

因此，“分类器只有一个”不是三份文件被删除，而是人工选择界面没有可用的候选契约。需要单独设计“人工审核候选清单”，不能自动把三份模型加入生产registry。

原先被清空的6个运行时候选为：

```text
holzweber_resnet18_tongji
holzweber_mobilenet_v2_tongji
holzweber_roi_lanet
lin_dxin_resnet18_pair
ppnet
kenan_cnn_palmar_veins
```

其原始OM文件与Git HEAD清单中的大小、SHA-256一致，已归档但未丢失。

## 当前`models/`结构

顶层目录已整理为：

```text
models/
├── checkpoints/
├── upstream/
├── om/
├── onnx/
├── README.md
└── registry.json
```

`models/om`和`models/onnx`当前没有子目录。该结构符合“只保留四个模型顶层目录”的形式要求，但下列清单一致性问题仍使发布状态为`blocked`。

## 可安全删除项

以下内容可重建，且不影响当前模型、源码、人工证据或发布合同：

- Python的`__pycache__/`、`*.pyc`、`.pytest_cache/`；
- `node_modules/`及前端依赖缓存；
- TypeScript的`*.tsbuildinfo`、生成的`vite.config.js`和`vite.config.d.ts`；
- LaTeX的`*.aux`、`*.log`、`*.fls`、`*.toc`、`*.out`、`*.xdv`、`*.synctex.gz`、`*.fdb_latexmk`；
- `models/upstream/CompNet/**/__pycache__/`中的缓存文件。

这些删除也应在当前构建任务结束后统一执行，不应使用`git clean -fdX`，因为大量被Git忽略的文件实际是模型、数据、模板、报告或人工证据。

## 需人工确认后才能删除

- `models/checkpoints/nanodet-plus-m-320-portable-handed__data-v001__seed-42__20261113-1524/model_best.ckpt`；
- `models/onnx/nanodet-plus-m-320-palm.onnx`；
- `models/om/nanodet_plus_m_320_palm_*.om`；
- `models/om/picodet-xs-*-seed-42-*.om`；
- 外部归档中的20个候选权重、`single-palm-v001`历史发布包及旧评测摘要；
- `tmp/`中约5.8 GiB的打包、下载和板端中间资产；
- `src/experiment/img4/`中尚未被正文引用的53个未跟踪图表文件；
- 当前59个tracked删除项和73个未跟踪项中的任何一项。

## 不可删除项

- 当前生产主链CCNet的ONNX和OM；
- 7个LetterBox手掌检测器OM，特别是默认`picodet-letterbox-picodet-m-416.om`；
- 5个CompNet变体的checkpoint、ONNX、mixed-FP16 OM和导出标记；
- `models/registry.json`、`om_manifest.json`、`detector_manifest.json`、`candidate_manifest.json`、`candidate_runtime_manifest.json`、`release_manifest.json`；
- 三份palm/reject分类器的ONNX、合同、OM和全部测试报告；
- 外部归档目录与`migration-manifest.json`；
- Case4源码、前端源码、测试、活动docs、历史证据和冻结教材源文；
- 59个tracked删除项，除非逐项确认它们确实是应删除的历史文件。

## 发布阻断项

### 模型清单

1. `detector_manifest.json`声明13个检测器，但当前只有7个LetterBox OM路径可解析。
2. 5个direct-stretch OM在归档发布包中，当前路径失效。
3. 1个NanoDet声明的OM在本地和归档中均未找到。
4. `release_manifest.json`记录的CCNet资产为`131904341`字节、`d003a3...`，当前文件和registry使用`131904474`字节、`8465fb...`。
5. `release_manifest.json`的`local_sync_status`声称13个检测器OM已验证，与当前7个可解析路径不一致。

### 候选与人工选择

1. `candidate_runtime_manifest.json`被清空，API候选列表为空。
2. API测试仍硬编码6个旧候选。
3. `candidate_runtime_manifest`严格校验器不允许空`models`，但API当前没有调用严格校验。
4. PPNet离线工具仍硬编码`models/candidates/ppnet/...om`，当前会失败。
5. 三份palm/reject分类器未加入任何人工选择候选清单。

### 文档与复现

1. `models/README.md`曾写默认NanoDet，检测器清单当前默认PicoDet LetterBox。
2. `docs/33`和`docs/34`已改为外部归档路径；历史文档仍保留旧本地路径。
3. `release_manifest.json`的`git_revision`仍为`null`。
4. 声明的源码包`case4-final-audit-source.tar.gz`位于`tmp/`，不适合作为最终发布归档。
5. 当前工作树存在232项变化，不能对应任何可复现的固定commit。

## 已执行测试

- Case4注册表与候选相关测试：`21 passed, 4 skipped`；
- `verify_assets --strict`：失败，原因是`single-palm-320_20t_allow_mix_precision.om`不存在；
- Markdown审计：0个错误；
- Python AST和核心JSON解析：通过；
- 当前没有可发布的固定Git revision，因此不能执行发布复现验收。

## 发布前必须由人工决定

1. 是否恢复`candidates/`、`single-palm-v001/`及其原始路径。
2. 是否需要把全部候选分类器重新加入人工审核清单。
3. 哪些掌心/拒绝分类器需要进入人工选择界面，以及是否保留三骨干全部模型。
4. 13个检测器是否全部恢复，还是把`detector_manifest.json`缩减到当前7个。
5. 历史tracked删除项是否应随最终版本一起删除。
6. 最终源码包位置、Git commit、模型revision和人工验收签名。

在上述事项确认前，不能清理归档、不能清空候选清单、不能提交“最终版”，也不能把模型子集描述为人工审核完成。
