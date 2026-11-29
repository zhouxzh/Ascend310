# 完整模型测试矩阵

本文说明掌纹识别工作台的模型清单、前端展示和测试执行边界。该工作台同时承担生产识别和`manual_test`模型测试，但两类能力必须通过发布profile隔离。

## 模型来源

模型矩阵由以下清单合并：

- `models/registry.json`：生产准入的掌纹特征模型；
- `detector_manifest.json`：当前保留的letterbox手掌检测器；
- `candidate_manifest.json`：31项模型审计候选；
- `candidate_runtime_manifest.json`：9项具有异构NPU运行合同的模型。

`GET /api/model-inventory`按模型ID去重合并上述来源，并返回：

- 所属清单；
- 任务类型、模态、输入形状和输出类型；
- 来源URL、revision和许可证；
- 生产准入与人工测试状态；
- ONNX、OM和合同文件的存在性、字节数及SHA-256校验结果；
- 当前板卡算力档是否匹配；
- 可运行状态和阻塞原因；
- `production`、`manual_test`、`offline_only`或`unavailable`执行边界。

不可运行模型仍保留在矩阵中，不从前端静默删除。

## 前端行为

“模型状态”页面展示完整模型矩阵，并提供任务、模态、可用性和清单来源筛选。每一行都显示模型状态、可用性、阻塞原因和制品哈希。

`manual_test`profile下，9项候选运行时模型可以通过页面选择输入图像并执行；双输入模型还要求提供参考图像。`production`profile不开放候选执行。

实时识别和掌纹注册的模型下拉框保留后端返回的全部条目。不可用条目显示为禁用并附带原因。生产profile只解析生产准入模型；人工测试profile可以解析具有完整NPU OM的掌纹特征候选。

## 候选执行接口

仅`manual_test`允许：

```text
POST /api/test/candidate-runs
```

表单字段：

```text
candidate_id       candidate_runtime_manifest.json中的模型ID
image              主输入图像
reference_image    双输入模型必填
```

接口会依次检查：

1. 发布profile；
2. 候选ID和输入输出合同；
3. OM文件存在性、字节数和SHA-256；
4. 输入图像是否可解码；
5. NPU执行结果是否有限；
6. 推理资源和上传缓冲区是否释放。

生产兼容接口`POST /api/candidate-runs`继续返回HTTP 409。

## 检测器边界

当前只保留letterbox预处理检测器。直接拉伸预处理的检测器和相关ONNX/OM不再进入程序、清单和8T转换流程。

8T转换必须在Ascend 310B4开发板上执行。转换结果记录源ONNX哈希、ATC参数、CANN环境、OM字节数和SHA-256。转换通过只证明制品生成成功，不替代ACL加载、数值一致性、任务精度或性能验收。

## 不在HTTP执行范围内的模型

以下模型只在矩阵中显示来源和阻塞原因：

- 没有ONNX或OM的学术候选；
- SDK和云服务候选；
- EDCC等CPU离线基线；
- 许可证或来源信息不足以再分发的模型；
- 尚未完成当前算力档ATC和ACL验证的制品。

这些模型不会触发CPU或云端回退。

## 验证命令

本地静态和前端检查：

```bash
cd samples/case4
python -m compileall -q app.py palmprint_workbench tools tests
cd frontend
npm test
npm run build
```

8T板端检查：

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
curl --fail http://127.0.0.1:7860/api/model-inventory
```

## 8T验证结果

2026-11-27在Ascend 310B4 / 8T完成以下验证：

- 完整模型矩阵39项，其中22项可运行；
- 31项审计候选全部返回；
- 9项异构候选9/9完成HTTP转NPU执行，输出shape与各任务合同一致；
- 7项letterbox检测器7/7完成OM加载和推理smoke；
- 默认PicoDet-M416通过UGREEN摄像头完成640×480检测；
- 板端Python回归`198 passed, 2 deselected`；
- 候选运行时资产完整性测试`4 passed`；
- 前端测试`31 passed`；
- `manual_test`没有正式校准时使用可调人工阈值，默认`0.60`；最终融合分为`0.8×身份分 + 0.2×掌心概率`，匹配结果明确标记为非正式校准。
- ROI清晰度下限为`30.0`；原清晰度`38.4`的拒绝帧调整后通过，并以`0.7035`匹配`P-000121:right`。
- `manual_test`在CCNet embedding前增加可选掌心/拒绝门，支持EfficientNet-B0、LCNet-100和NanoDet ShuffleNetV2；有效阈值取所选模型阈值与安全下限`0.20`中的较大值，低掌心概率帧返回`not_palm`。`192.168.1.138`已验证选择器改变实际分类器路径。

逐候选执行成功只证明运行时、输入合同和输出可读，不证明任务精度。无数据集时仍不能补写EER、AUC、Rank-1或检测mAP。direct-stretch模型的ONNX、OM和转换产物已全部删除。

具体板端结果和剩余阻塞项记录在[8T部署记录](archive/38-case4-8t-ugreen-deployment-20261127.md)和[工程问题台账](05-troubleshooting.md)。
