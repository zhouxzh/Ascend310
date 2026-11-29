# 33 - 单类别手掌可用模型清单

本文从2026-11-23单类别手掌训练批次中筛选当前可继续部署验证的模型。surface3掌心/手背/侧面模型已在人工测试失败后废弃，不在本清单中。

## 筛选口径

- 训练批次：ACE1 `single-palm-v001`，30个ONNX合同有效并完成20T ATC、ACL加载和完整test集COCO AP评测。
- test集：`coco-single-palm-v001`，1542张图、1543个`palm_surface`框。
- OM合格口径：ATC完成、ACL加载和1542张图推理完成，OM test mAP与部署合同ONNX参考接近，任务精度可接受。
- 不可部署：18个NanoDet legacy OM。它们完成转换和加载，但OM test mAP相对ONNX平均下降约0.21，最差约0.327；`force_fp32`复验仍掉点，当前不能部署。
- 本清单只表示“可以进入后续部署、摄像头和人工测试”，不表示已经通过真实场景人工验收。

## 可用模型数量

**12个PicoDet模型**可继续部署验证：

- LetterBox：7个。
- 直接拉伸：5个。

## LetterBox

| 模型 | ONNX mAP | OM mAP | OM-ONNX | P50 | P95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `picodet-letterbox-picodet-m-416` | 0.670704 | 0.670389 | -0.000315 | 46.97 ms | 71.45 ms |
| `picodet-letterbox-picodet-l-320` | 0.671501 | 0.668991 | -0.002510 | 25.89 ms | 35.81 ms |
| `picodet-letterbox-picodet-s-416` | 0.666351 | 0.662873 | -0.003478 | 34.98 ms | 46.04 ms |
| `picodet-letterbox-picodet-xs-416` | 0.659987 | 0.660646 | +0.000659 | 32.96 ms | 54.45 ms |
| `picodet-letterbox-picodet-m-320` | 0.659540 | 0.656863 | -0.002677 | 25.64 ms | 42.84 ms |
| `picodet-letterbox-picodet-s-320` | 0.655992 | 0.652750 | -0.003243 | 19.79 ms | 29.87 ms |
| `picodet-letterbox-picodet-xs-320` | 0.642089 | 0.641164 | -0.000926 | 21.03 ms | 37.16 ms |

## 直接拉伸

| 模型 | ONNX mAP | OM mAP | OM-ONNX | P50 | P95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| `picodet-direct_stretch-picodet-m-320` | 0.635089 | 0.634169 | -0.000921 | 15.19 ms | 27.22 ms |
| `picodet-direct_stretch-picodet-xs-416` | 0.626974 | 0.627812 | +0.000837 | 14.04 ms | 28.32 ms |
| `picodet-direct_stretch-picodet-s-416` | 0.631718 | 0.626936 | -0.004782 | 17.90 ms | 32.00 ms |
| `picodet-direct_stretch-picodet-s-320` | 0.628315 | 0.618837 | -0.009478 | 8.64 ms | 21.94 ms |
| `picodet-direct_stretch-picodet-xs-320` | 0.616993 | 0.611723 | -0.005271 | 7.68 ms | 25.86 ms |

## 优先候选

1. `picodet-letterbox-picodet-m-416`：本批OM最高mAP，P50约46.97 ms。
2. `picodet-letterbox-picodet-l-320`：mAP接近最高，P50约25.89 ms。
3. `picodet-letterbox-picodet-s-320`：OM mAP约0.65275，P50约19.79 ms。
4. `picodet-direct_stretch-picodet-m-320`：直接拉伸最高OM mAP，P50约15.19 ms。
5. `picodet-direct_stretch-picodet-s-320`：低时延路径，P50约8.64 ms，但mAP低于LetterBox候选。

## 本地与HF发布

12个模型的权重已恢复到统一格式目录：

```text
samples/case4/models/onnx/   # 12个ONNX
samples/case4/models/om/     # 12个20T OM
```

原发布包的逐模型ACL报告、汇总`summary.json/csv`、训练元数据和`package_manifest.json`继续保留在：

```text
D:/Github/Ascend310-model-archive/case4-models-cleanup-20261127/single-palm-v001/
```


Hugging Face 发布位置：

- 仓库：`zhouxzh/ascend310-palmprint`
- 目录：`models/single-palm-v001`
- 固定revision：`851fcb862e61970838fda639503c772a962910ff`
- 稳定tag：`case4-single-palm-v001-20261123`
- 文件数：102
- 总字节数：212784036

## 部署边界

用户要求同时人工比较两种几何，因此7个LetterBox和5个直接拉伸模型都进入20T活动清单。默认候选仍为OM mAP最高的`picodet-letterbox-picodet-m-416`。当前运行时每帧只返回最高分1个手掌框。所有模型仍属于`manual_test_pending`，没有完成人脸/耳部负样本验收。

COCO mAP不能代替人脸/耳部负样本测试。每个候选仍必须用当前C922场景人工确认。
