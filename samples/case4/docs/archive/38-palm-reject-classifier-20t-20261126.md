# 38 - 掌心与拒绝样本分类器20T完整测试

## 测试范围

在Orange Pi AI Pro 20T上对三份分类器ONNX分别执行：

- 板端预处理合同检查；
- ATC转换为OM；
- ACL加载和单样本推理；
- 完整`palm-reject-roi-v005` test集评估。

测试集共1556张：palm 694张，reject 862张。测试不执行摄像头采集、ROI检测或端到端服务流程，因此`camera_end_to_end`仍为`untested`。

## 可复现来源

| 项目 | 固定来源 |
| --- | --- |
| 测试程序 | `https://github.com/zhouxzh/ascend310b-palm-detector`，commit`554224015b06c9d31d745133d16e03919531b802` |
| ONNX模型 | `zhouxzh/ascend310-palmprint`，revision`f6e1e709b266345d7f8b3860a741bac3b655ee91` |
| 数据集 | `zhouxzh/portable-hagridv2-mediapipe-hand`，revision`fbe64737c7894abf5ab94df7dc8967144713f96f` |

板端源码位于独立工作区，使用detached checkout；模型通过`hf-mirror.com`下载到独立assets目录。控制器没有向板端复制源码、模型或数据集。

## 板端环境

```text
hostname: orangepiaipro-20t
IPv4: 192.168.11.24
SoC: Ascend310B1
compute tier: 20T
CANN: 8.0.0
driver: 25.2.0
npu-smi: 25.2.0
conda: ascend
Python: 3.9.25
health: Alarm
```

`Alarm`是该板已记录的既有健康状态。本次ATC、ACL、完整test和资源清理均有独立实测结果，没有把健康告警当作通过或失败依据。

## 转换参数

```text
atc --framework=5
    --soc_version=Ascend310B1
    --input_format=NCHW
    --input_shape=images:1,3,416,416
    --precision_mode=allow_fp32_to_fp16
    --output_type=FP32
```

三份ATC日志均包含`ATC run success`。

## 完整test结果

| 模型 | accuracy | macro-F1 | 掌心误拒率 | reject误接收率 | 预测reject比例 |
| --- | ---: | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | **99.1645%** | **99.1557%** | 0.288% | 1.276% | 54.820% |
| LCNet-100 | 99.1003% | 99.0914% | 0.000% | 1.624% | 54.499% |
| NanoDet ShuffleNetV2 | 98.3290% | 98.3129% | 0.721% | 2.436% | 54.370% |

混淆矩阵：

| 模型 | palm判对 | reject判为palm | palm判为reject | reject判对 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 692 | 11 | 2 | 851 |
| LCNet-100 | 694 | 14 | 0 | 848 |
| NanoDet ShuffleNetV2 | 689 | 21 | 5 | 841 |

EfficientNet-B0的板载ONNX Runtime完整test结果与OM完全一致：accuracy`0.9916452442`、macro-F1`0.9915570850`。LCNet-100在FP16 OM上发生少量决策变化，accuracy由ONNX的`0.9903598972`变为`0.9910025707`；ShuffleNetV2与ONNX结果一致。

## NPU延迟

延迟为单张已解码ROI的ACL路径耗时，包含输入/输出Host↔Device拷贝，不包含图像解码和LetterBox预处理。

| 模型 | 平均 | 中位数 | P95 | 最小 | 最大 |
| --- | ---: | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 101.085 ms | 102.003 ms | 104.991 ms | 88.275 ms | 107.034 ms |
| LCNet-100 | 54.222 ms | 54.444 ms | 55.850 ms | 47.968 ms | 56.527 ms |
| NanoDet ShuffleNetV2 | 26.976 ms | 27.074 ms | 27.551 ms | 19.766 ms | 28.061 ms |

延迟是单次串行调用统计，不包含并发、吞吐或服务调度测试。

## OM产物

| 模型 | OM字节数 | SHA-256 |
| --- | ---: | --- |
| EfficientNet-B0 | 15186231 | `1437642736026fa48129ed6218467558e95c8966c471df9ef0f806b96f469aff` |
| LCNet-100 | 5699593 | `4012863c7a09169683e8024df9d454d603fdfff5eb189194dda0201a26766b08` |
| NanoDet ShuffleNetV2 | 3364403 | `4d66babde251c4eceb70c8ba56c67a816bdc578f11554ddc5486f97a2fafcfa8` |

OM保留在开发板本次工作区的`work/om/`，未同步到本地Git；本地只保留聚合测试报告、ATC日志和哈希。

## 证据路径

本地聚合摘要：

```text
reports/runs/palm-reject-classifier-20t-20261126/board-summary.json
```

本地单模型报告：

```text
reports/runs/palm-reject-classifier-20t-20261126/onnx-efficientnet.json
reports/runs/palm-reject-classifier-20t-20261126/om-efficientnet.json
reports/runs/palm-reject-classifier-20t-20261126/om-lcnet.json
reports/runs/palm-reject-classifier-20t-20261126/om-shufflenet.json
```

这些报告只包含聚合指标、模型哈希、OM哈希和延迟，不包含测试图像或逐样本生物特征。

## 结论边界

- 三模型20T ATC、ACL加载、完整test推理均`observed-pass`。
- ONNX与OM完整配对误差见[39 - 掌心拒绝分类器ACE1与20T精度对比](39-palm-reject-classifier-ace1-20t-comparison-20261126.md)。
- EfficientNet-B0的完整test精度最高。
- NanoDet ShuffleNetV2延迟最低，但reject误接收率最高。
- 当前只验证20T。8T、C922摄像头、真实检测ROI和端到端服务仍为`untested`。
- 模型仍未修改生产`registry.json`，不能因本次离线测试自动授予生产准入。
