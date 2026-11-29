# 模型资产目录

模型目录只保留四种顶层资产，不创建任务版本子目录：

```text
models/
├── checkpoints/   # 训练checkpoint
├── upstream/      # 上游模型源码
├── om/            # 板端OM，全部平铺
├── onnx/          # ONNX及合同，全部平铺
├── README.md
└── registry.json
```

- `registry.json`是唯一生产注册表；当前运行时只准入`ccnet`，精度固定为`mixed_fp16`。
- `om/`保存板端Ascend OM文件，不再包含检测器、分类器或版本子目录。
- `onnx/`保存ONNX与对应合同，不再包含模型子目录。
- `checkpoints/`保存训练权重，`upstream/`保存上游模型源码。
- 当前运行时只保留7个PicoDet LetterBox单类别`palm`检测器，默认模型为`picodet-letterbox-picodet-m-416`；直接拉伸检测器及其ONNX/OM已从活动资产中删除，历史实验记录只保留在文档和归档中。
- 2026-11-27已从ACE1同步26个已完成LetterBox模型的ONNX和最佳checkpoint，文件名、哈希、字节数和test指标记录在`models/letterbox-sync-20261127.json`；其中只有具备20T OM的7个PicoDet模型进入当前检测器清单，其余19个仍等待ATC转换和板端评测。
- 掌心/拒绝分类器是本地离线候选，三骨干最佳模型的ONNX、合同和OM平铺在`onnx/`、`om/`根部；未进入生产registry。
- 原先归档的候选模型已按文件类型恢复到`onnx/`、`om/`和`checkpoints/`根部；历史目录仍保留在`D:/Github/Ascend310-model-archive/case4-models-cleanup-20261127/`作为备份。
- `candidate_runtime_manifest.json`恢复原6个候选并加入3个掌心/拒绝分类器，共9项，全部等待人工检验；它们不会自动进入生产registry。
- 掌纹识别ONNX/OM和单类别手掌发布包仍可从[zhouxzh/ascend310-palmprint](https://huggingface.co/zhouxzh/ascend310-palmprint)获取。

模型、权重和数据集的再分发必须遵守各自许可证。源码包不包含这些二进制资产；受控资产包和下载地址以`om_manifest.json`及编号文档为准。
