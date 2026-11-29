# 36 - 掌心与拒绝样本ROI分类器训练及ONNX记录

## 任务边界

该模型是手掌检测后的二分类ROI门控器，类别为：

```text
0 = palm
1 = reject
```

`palm`表示掌心完整可见；`reject`包含手背、侧面、不支持手势、遮挡、模糊和不确定样本。该模型不是掌纹特征编码器，也不改变检测器的`palm`、`back`、`side`输出合同。

本轮完成数据集训练、测试集评估和ONNX CPU数值一致性检查。后续已在20T开发板完成三模型ATC、ACL、OM和完整test，详见[38 - 掌心与拒绝样本分类器20T完整测试](38-palm-reject-classifier-20t-20261126.md)。8T和摄像头端到端验收仍为`untested`，模型未进入生产`registry.json`。

## 数据与训练协议

训练数据来自`palm-reject-roi-v005`：

| 划分 | palm | reject | 总数 |
| --- | ---: | ---: | ---: |
| train | 3149 | 3598 | 6747 |
| valid | 503 | 78 | 581 |
| test | 694 | 862 | 1556 |

三个模型使用相同输入和增强协议：

- 输入为`float32[1,3,416,416]`；
- RGB ROI先转为BGR；
- 中心零填充LetterBox到416×416；
- 使用NanoDet-Plus-m的BGR均值和标准差归一化；
- `realistic`增强包括随机仿射、轻微透视、光度扰动、高斯模糊、锐度变化、JPEG压缩、灰度化和水平翻转；
- 不执行会移除掌心主体的随机裁剪。

## 超参数搜索

每个骨干搜索四组学习率、权重衰减和标签平滑：

```text
lr=1e-4, wd=1e-4, label_smoothing=0.05
lr=3e-4, wd=1e-4, label_smoothing=0.05
lr=3e-4, wd=5e-4, label_smoothing=0.10
lr=7e-4, wd=5e-4, label_smoothing=0.10
```

搜索阶段最大训练12轮、早停耐心4轮，不读取测试集。模型按验证集ROC-AUC选择；最终模型最大训练30轮、早停耐心8轮。三个骨干都选择`lr=7e-4、wd=5e-4、label_smoothing=0.10`。

阈值按验证集误接收约束校准：reject被错误接收为palm的比例不超过2%，在满足约束的候选中最大化掌心召回。

## 最终指标

| 模型 | 验证AUC | 阈值 | test macro-F1 | 掌心误拒率 | reject误接收率 |
| --- | ---: | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 0.8176 | 0.1598 | 0.9916 | 0.288% | 1.276% |
| LCNet-100 | 0.8419 | 0.1532 | 0.9903 | 0.000% | 1.740% |
| NanoDet ShuffleNetV2 | 0.8430 | 0.1381 | 0.9831 | 0.721% | 2.436% |

每个骨干的搜索最优配置都对应一个最终`best.pt`，三份`best.pt`分别导出ONNX。按test macro-F1排序EfficientNet-B0第一、LCNet-100第二、NanoDet ShuffleNetV2第三。排序仍受验证集和测试集分布差异影响，不能替代C922实拍数据验收。验证集只有78个reject样本，单个错误对应约1.28%，2%误接收门限的分辨率不足。

## ONNX合同与数值检查

本地分类器文件平铺在现有格式目录中，不建立任务子目录：

```text
models/onnx/palm-reject-efficientnet-b0.onnx
models/onnx/palm-reject-lcnet-100.onnx
models/onnx/palm-reject-nanodet-shufflenetv2-x1.onnx
models/om/palm-reject-efficientnet-b0.om
models/om/palm-reject-lcnet-100.om
models/om/palm-reject-nanodet-shufflenetv2-x1.om
```

三份ONNX使用相同合同：

```text
input name: images
input shape: [1,3,416,416]
input dtype: float32
output name: logits
output shape: [1,2]
output order: [palm, reject]
opset: 11
```

掌心概率分别为`softmax(logits)[0]`，阈值分别为：

```text
EfficientNet-B0:       0.1597617268562317
LCNet-100:             0.15316201746463776
NanoDet ShuffleNetV2:  0.13814690709114075
```

ONNX Runtime CPU与PyTorch CPU使用相同的32张真实test ROI对照：

| 模型 | 最大logit误差 | 平均logit误差 | argmax一致 | 阈值决策一致 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 3.814697265625e-06 | 1.1782394722104073e-06 | 32/32 | 32/32 |
| LCNet-100 | 1.0669231414794922e-05 | 3.7235149648040533e-06 | 32/32 | 32/32 |
| NanoDet ShuffleNetV2 | 1.430511474609375e-06 | 3.273598849773407e-07 | 32/32 | 32/32 |

完整逐样本结果分别保存在三个`contract.json`的`numerical_check.sample_results`。

## 本地文件与哈希

| 模型 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `models/onnx/palm-reject-efficientnet-b0.onnx` | 16015107 | `83a7d7115a068e572bdf294c15fbcb5531ed03d549c6c84e755031b112512bd1` |
| `models/onnx/palm-reject-lcnet-100.onnx` | 6703405 | `540c68e2b1af41d014c1509fd7be2e355312253d660f8c4a26a60246c38ae46f` |
| `models/onnx/palm-reject-nanodet-shufflenetv2-x1.onnx` | 3155145 | `a5122bec9440b28da15dfdc769b253e519f016a7b6cb849335a9c48c7f2ef328` |

三模型总清单在`models/onnx/palm-reject-models.json`。每个ONNX旁边有对应的`palm-reject-<model>.contract.json`；OM文件平铺在`models/om/`。

完整训练结果保存在：

```text
reports/runs/palm-reject-classifier/20261123-aug-optimization/
```

其中包括`summary.json`、`tuning-summary.json`、三模型最终指标、checkpoint、TensorBoard事件和训练日志；关键文件哈希见该目录的`SHA256SUMS`，ONNX资产哈希见模型目录的`SHA256SUMS`。`models/`与`reports/`均被Git忽略，不进入源码发行包。

## 复现来源

- 训练代码：`https://github.com/zhouxzh/ascend310b-palm-detector`，commit`78a35db8cc92f09a87d41478799e02082fc266a5`；
- ONNX导出代码：同一仓库commit`04db374fa8db1375d34b45fc0db54798e57f0fab`；
- HF结果：`https://huggingface.co/datasets/zhouxzh/portable-hagridv2-mediapipe-hand/tree/main/classifier-runs/20261123-palm-reject-aug-optimization`；
- HF revision：`181489cef17a8c4b5040e46928cb123d8b866740`；
- 数据集revision：`9860628a461e4c8ced46d147d8dfc5ceb97c2ecf`。

模型和数据的再分发仍需遵守上游许可证和数据集使用条款。
