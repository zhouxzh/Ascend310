# Hugging Face模型发布记录

## 发布范围

2026-12-05按仓库所有者明确授权，将Case4本地`models/`目录和活动模型清单上传到公开模型仓库[zhouxzh/ascend310-palmprint](https://huggingface.co/zhouxzh/ascend310-palmprint)。上传范围包括训练checkpoint、ONNX、Ascend OM、上游模型源码及模型合同，不包含`data/templates/`、真实掌纹采集、运行报告或凭据。

## 文件清单

- 清单文件：[`catalogs/model-hub-manifest.json`](https://huggingface.co/zhouxzh/ascend310-palmprint/blob/main/catalogs/model-hub-manifest.json)
- 模型卡：[`README.md`](https://huggingface.co/zhouxzh/ascend310-palmprint/blob/main/README.md)
- 模型文件数：`202`
- 模型文件总字节数：`4861838131`
- 目录：`models/checkpoints/`、`models/onnx/`、`models/om/`、`models/upstream/`、`models/registry.json`；活动清单另存于`catalogs/`
- 20T和8T检测器OM分别使用`__20t__`、`__8t__`文件名，路径和SHA-256由[检测器清单](../../detector_manifest.json)声明。

## 远端校验

资产校验提交为`a165ece2c6d980ec8a8799f73a95d858fd9a3aa5`。对该提交执行以下校验：

- `202/202`个模型清单文件存在；
- `154`个LFS文件比较远端SHA-256；
- `48`个小文件下载后比较本地SHA-256；
- 缺失、大小不符或哈希不符共`0`项。

发布验证摘要写入`catalogs/hf-verification.json`，并在`models/hf_verification.json`保留同份记录；最终仓库提交为`885558241a32eb5acd806bc03d3930f406a1ae6b`。

## 许可与用途

仓库所有者授权了本次上传；各模型仍受其上游许可证约束。源码许可证不自动等同于训练权重再分发许可，具体来源和许可证字段以`catalogs/candidate_manifest.json`、`catalogs/detector_manifest.json`及各模型合同为准。该仓库用于Ascend 310B教学实验，不是生产级生物特征安全服务。
