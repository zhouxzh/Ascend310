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

- `registry.json`声明运行时任务目录；模型是否可运行由任务适配器、输入输出合同、文件字节数/SHA-256、SoC和CANN条件共同决定，不使用生产准入白名单。
- `om/`保存板端Ascend OM文件及分档清单，不包含真实掌纹模板或采集图像。
- `onnx/`保存ONNX与对应合同，不再包含模型子目录。
- `checkpoints/`保存训练权重，`upstream/`保存上游模型源码。
- 当前检测器目录有7个PicoDet LetterBox和一个NanoDet Plus单类别`palm`模型，默认是`picodet-letterbox-picodet-m-416`。每个模型分别登记20T和8T OM变体，页面按当前SoC选择对应制品。
- ACE1同步批次的来源、哈希和指标只保留在板端或外部离线归档，不在干净源码克隆中提供本地绝对路径。
- 掌心/拒绝分类器、双输入比较器、PPNet和静脉分类器保留为独立任务候选；来源修订不可变、任务适配器和档位OM均满足时才可进入教学测试菜单。
- `candidate_runtime_manifest.json`列出6个异构运行时入口；`source_revision=main/master`等可变来源会明确阻止运行。
- 完整ONNX、checkpoint和OM资产按[catalogs清单](https://huggingface.co/zhouxzh/ascend310-palmprint/tree/a165ece2c6d980ec8a8799f73a95d858fd9a3aa5/catalogs)发布到[zhouxzh/ascend310-palmprint](https://huggingface.co/zhouxzh/ascend310-palmprint)。逐文件哈希与远端校验状态见`model_hub_manifest.json`和`hf_verification.json`。

模型、权重和数据集的再分发必须遵守各自许可证。源码包不包含这些二进制资产；受控资产包和下载地址以`models/registry.json`、`candidate_manifest.json`、各板端目录清单及`models/hf_verification.json`为准。
