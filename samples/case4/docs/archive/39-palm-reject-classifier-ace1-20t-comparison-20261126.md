# 39 - 掌心拒绝分类器ACE1与20T精度对比

## 测试范围

本记录覆盖两组独立测试：

- 在ACE1现有训练仓库和`artifacts/palm-reject-v005`数据上测试三份ONNX；
- 在Ascend310B1/20T开发板上使用完全相同的固定test图片，同时运行ONNX和ATC转换后的OM，逐模型比较精度。

两组的test数量均为1556：palm 694张，reject 862张。ACE1测试使用`torch` conda环境和ONNX Runtime CPU；20T测试使用统一`ascend`环境、CANN 8.0.0、驱动25.2.0、ACL和`allow_fp32_to_fp16`转换的OM。

ACE1现有`palm-reject-v005` JPEG与HF导出的v005数据具有相同`sample_id`，但部分RGB像素哈希不同。因此ACE1准确率单独记录，不用于跨机器比较ONNX和OM的量化误差。量化误差只使用20T上相同图片的配对结果。

## 固定来源

| 项目 | 来源 |
| --- | --- |
| 模型 | `zhouxzh/ascend310-palmprint`，revision`f6e1e709b266345d7f8b3860a741bac3b655ee91` |
| ACE1测试程序 | `zhouxzh/ascend310b-palm-detector`，commit`549a5940b206adbcbba1fd43bf510d4ecd59eaf6` |
| 20T配对测试程序 | 同一仓库，commit`0865f8c1ba9c78eee6948a58f00b6c0a342cbce2` |
| 20T数据集 | HF固定revision`fbe64737c7894abf5ab94df7dc8967144713f96f` |

ACE1上三份ONNX通过SHA-256与固定HF revision核对；由于ACE1到HF镜像连接持续超时，文件采用哈希一致的本地传输，报告中不把它记为在线HF下载证据。20T发布测试使用HF固定revision下载。

## ACE1完整test结果

| 模型 | accuracy | macro-F1 | 掌心误拒率 | reject误接收率 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 99.1645% | 99.1557% | 0.288% | 1.276% |
| LCNet-100 | 98.9717% | 98.9618% | 0.000% | 1.856% |
| NanoDet ShuffleNetV2 | 98.2648% | 98.2483% | 0.721% | 2.552% |

ACE1混淆矩阵：

| 模型 | palm判对 | reject判为palm | palm判为reject | reject判对 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 692 | 11 | 2 | 851 |
| LCNet-100 | 694 | 16 | 0 | 846 |
| NanoDet ShuffleNetV2 | 689 | 22 | 5 | 840 |

ACE1结果使用其现有v005 JPEG。它与此前HF数据的预测存在少量差异，主要来自同一`sample_id`图片内容不完全相同，而不是ONNX Runtime执行错误。

## ONNX与OM配对结果

20T上的配对测试对每个模型使用完全相同的1556张图片，分别执行ONNX Runtime和ACL OM推理。

| 模型 | ONNX accuracy | OM accuracy | accuracy差（OM-ONNX） | ONNX macro-F1 | OM macro-F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 99.1645% | 99.1645% | 0.0000百分点 | 99.1557% | 99.1557% |
| LCNet-100 | 99.0360% | 99.1003% | +0.0643百分点 | 99.0266% | 99.0914% |
| NanoDet ShuffleNetV2 | 98.3933% | 98.3290% | -0.0643百分点 | 98.3776% | 98.3129% |

逐样本输出差异：

| 模型 | 决策一致率 | 一致/总数 | 最大概率差 | 平均概率差 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 100.0000% | 1556/1556 | 0.007891 | 0.000252 |
| LCNet-100 | 99.9357% | 1555/1556 | 0.028587 | 0.000798 |
| NanoDet ShuffleNetV2 | 99.9357% | 1555/1556 | 0.006211 | 0.000170 |

20T配对混淆矩阵：

| 模型/后端 | palm判对 | reject判为palm | palm判为reject | reject判对 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 ONNX | 692 | 11 | 2 | 851 |
| EfficientNet-B0 OM | 692 | 11 | 2 | 851 |
| LCNet-100 ONNX | 694 | 15 | 0 | 847 |
| LCNet-100 OM | 694 | 14 | 0 | 848 |
| NanoDet ShuffleNetV2 ONNX | 689 | 20 | 5 | 842 |
| NanoDet ShuffleNetV2 OM | 689 | 21 | 5 | 841 |

OM产物与20T ACL延迟：

| 模型 | OM字节数 | SHA-256 | 平均延迟 | P95延迟 |
| --- | ---: | --- | ---: | ---: |
| EfficientNet-B0 | 15186271 | `1d164ead7c8a49ae4d9542dbb30bd7b79e8036547df377b4065f2ea10bb6ee0d` | 101.985 ms | 105.196 ms |
| LCNet-100 | 5699627 | `2d1c3e92117edac218598fb9388be5e294878032383df158f844f2bdf78b0158` | 54.037 ms | 55.651 ms |
| NanoDet ShuffleNetV2 | 3364451 | `2a84c1101cabf154bbefac6fc5beebb4f38faa284c58b3488a4559f6b5775cb4` | 27.082 ms | 27.640 ms |

延迟为已解码ROI经ACL执行、包含输入输出Host↔Device拷贝的单张串行耗时，不包含JPEG解码、LetterBox预处理或摄像头采集。

## 结论

三份ATC转换均成功。ONNX和FP16 OM之间没有观察到系统性精度下降：

- EfficientNet-B0没有任何决策变化；
- LCNet-100有1张样本翻转，但总体accuracy略高；
- NanoDet ShuffleNetV2有1张样本翻转，总体accuracy下降0.0643个百分点；
- 三个模型的最大概率差均小于0.029，平均差小于0.001。

因此当前FP16 OM转换可判定为`observed-pass`，不存在持续一致的精度退化。单张翻转集中在阈值附近，但正式部署仍应使用C922真实摄像头数据重新校准阈值。

## 证据路径

本地聚合对比：

```text
reports/runs/palm-reject-classifier-20t-paired-20261126/comparison-summary.json
```

ACE1原始聚合报告：

```text
reports/runs/palm-reject-classifier-ace1-20261126/
```

20T完整配对报告：

```text
reports/runs/palm-reject-classifier-20t-paired-20261126/
```

报告只保存聚合指标、模型/OM哈希和日志，不包含测试图片或逐样本生物特征。
