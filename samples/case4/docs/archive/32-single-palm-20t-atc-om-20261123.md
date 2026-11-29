# 32 - 单类别手掌模型20T ATC转换与OM精度评测

本文记录2026-11-23在Ascend 310B1 / 20T开发板`192.168.1.104`上，对ACE1单类别手掌训练批次中30个已完成且ONNX校验通过的模型执行ATC、ACL运行和完整test集mAP评测。模型来自本地训练产物，按`offline-bundle`处理，不是GitHub/Hugging Face公开复现记录。

## 板端与评测合同

| 项目 | 值 |
| --- | --- |
| 板卡 | Ascend 310B1 / 20T，`orangepiaipro-20t` |
| CANN / 驱动 | 8.0.0 / 25.2.0 |
| Python | `ascend`环境，Python 3.9.25 |
| ATC SoC | `Ascend310B1` |
| ATC精度 | `allow_mix_precision`；NanoDet代表模型另做`force_fp32`复验 |
| ONNX参考 | ACE2，RTX 5090 D，ONNX Runtime `CUDAExecutionProvider` |
| test集 | `coco-single-palm-v001`，1542张图、1543个`palm_surface`框 |
| 指标 | COCO bbox AP，IoU 0.50:0.95，maxDets=100 |
| 置信度 / NMS | NanoDet `0.05 / 0.60`；PicoDet `0.025 / 0.60` |
| 每模型最大输出 | 100个检测框 |

ONNX和OM使用相同的preprocessing、解码、类别合同和test标注。NanoDet按每个run配置绑定`strides`、`reg_max`、`center_offset`和BGR归一化；PicoDet绑定RGB归一化、四级分类输出和四组DFL输出。NanoDet LetterBox使用部署侧`cv2.resize + canvas`采样，因此本报告中的ONNX数值是“部署合同参考”，不是训练框架test AP的逐位复现。

## 模型覆盖

| 框架 | 输入几何 | 模型数 | 结果 |
| --- | --- | ---: | --- |
| PicoDet | LetterBox | 7 | 12个PicoDet模型全部可用 |
| PicoDet | direct-stretch | 5 | 同上 |
| NanoDet legacy | LetterBox | 9 | mixed和代表FP32均明显掉点 |
| NanoDet legacy | direct-stretch | 9 | mixed明显掉点 |

## OM精度排名

以下按OM test mAP50-95排序，列出前10个模型：

| 模型 | ONNX mAP50-95 | OM mAP50-95 | OM-ONNX | OM P50 |
| --- | ---: | ---: | ---: | ---: |
| `picodet-letterbox-picodet-m-416` | 0.67070 | **0.67039** | -0.00031 | 46.97 ms |
| `picodet-letterbox-picodet-l-320` | 0.67150 | 0.66899 | -0.00251 | 25.89 ms |
| `picodet-letterbox-picodet-s-416` | 0.66635 | 0.66287 | -0.00348 | 34.98 ms |
| `picodet-letterbox-picodet-xs-416` | 0.65999 | 0.66065 | +0.00066 | 32.96 ms |
| `picodet-letterbox-picodet-m-320` | 0.65954 | 0.65686 | -0.00268 | 25.64 ms |
| `picodet-letterbox-picodet-s-320` | 0.65599 | 0.65275 | -0.00324 | 19.79 ms |
| `picodet-letterbox-picodet-xs-320` | 0.64209 | 0.64116 | -0.00093 | 21.03 ms |
| `picodet-direct_stretch-picodet-m-320` | 0.63509 | 0.63417 | -0.00092 | 15.19 ms |
| `picodet-direct_stretch-picodet-xs-416` | 0.62697 | 0.62781 | +0.00084 | 14.04 ms |
| `picodet-direct_stretch-picodet-s-416` | 0.63172 | 0.62694 | -0.00478 | 17.90 ms |

PicoDet分组差值：

| 分组 | 模型数 | 平均OM-ONNX | 最差 | 最好 |
| --- | ---: | ---: | ---: | ---: |
| PicoDet LetterBox | 7 | -0.00178 | -0.00348 | +0.00066 |
| PicoDet direct-stretch | 5 | -0.00392 | -0.00948 | +0.00084 |

PicoDet mixed-FP16转换后的任务mAP与部署合同ONNX参考基本一致，可进入下一阶段板端运行与摄像头验证。

## NanoDet转换异常

NanoDet legacy分组差值：

| 分组 | 模型数 | 平均OM-ONNX | 最差 | 最好 |
| --- | ---: | ---: | ---: | ---: |
| NanoDet LetterBox | 9 | -0.21286 | -0.26704 | -0.16111 |
| NanoDet direct-stretch | 9 | -0.20787 | -0.32660 | -0.10582 |

代表模型`nanodet-letterbox-legacy-efficientlite2-512`：

| 精度模式 | OM mAP50-95 | OM-ONNX |
| --- | ---: | ---: |
| `allow_mix_precision` | 0.49125 | -0.16111 |
| `force_fp32` | 0.49132 | -0.16105 |

两种ATC精度模式结果几乎相同，说明掉点不是FP16量化导致。同一输入的OM与ONNX原始输出分类通道和DFL均存在明显误差，根因状态为`hypothesis`：当前legacy NanoDet图中的FPN/Resize等算子在310B ATC转换后发生了图语义或数值行为差异。需要继续做算子边界探针或静态图改写，当前这18个NanoDet OM不应部署。

## 数值与资源边界

- 30个ATC全部返回0并生成OM；30个OM均完成ACL加载、1542张图推理和资源清理。
- `allow_mix_precision`的PicoDet任务mAP稳定，但不能据DFL原始输出的严格全close门判定“数值一致”；任务精度和原始张量一致性分别记录。
- 代表FP32 NanoDet完成`acl.finalize=0`和完整清理，结果仍掉点。
- 全量P50/P95是ACL runner调用时间，包含H2D、执行、同步和D2H，不包含图像解码、预处理、DFL/NMS。
- 本轮没有部署任何新OM，没有修改20T活动服务或模型清单。

## 证据

板端工作目录：

```text
/home/HwHiAiUser/Documents/Ascend310/workspaces/case4/single-palm-20t-20261123-1020/
```

关键文件：

- 30模型汇总：`bundle/aggregate/summary.csv`和`bundle/aggregate/summary.json`
- ATC汇总：`bundle/atc/summary.json`
- 逐模型OM评测：`bundle/acl/<model-id>/report.json`
- NanoDet FP32代表复验：`bundle/acl-fp32-test/nanodet-letterbox-legacy-efficientlite2-512/report.json`

SHA-256：

- 冻结包：`ddd5179cb0adb730666a08e893c17e64ec12b461ce9ff8c970230dfa5f2c22dc`
- 汇总JSON：`49684d6baa356b1c3ad7cb640f5ca98794deaaf5f5d959ba32c32eb0133a031c`
- 汇总CSV：`31d59b65d6c1eb96ef0d5bcf4b4739940061ad0079e35dcaa762a6daadc65b84`
- ATC汇总：`72dec40fbd4bfb5cbee18a1e68474a19224a5d889a30d08313632187249c9a92`
- NanoDet FP32 OM：`086925553eff2ff82ee361f7a1c8a76d72005ad458aa87d8cc8be93e6e9f7640`
- NanoDet FP32报告：`4f3aa22ab4fdf056df635e2f6d27d4c5438885c0c43598036f6dc042748b8ae4`

## 与COCO Detector Benchmarks的对照

[CANN 8 COCO 20T结果](https://huggingface.co/zhouxzh/ascend310b-coco-detector-benchmarks/blob/main/docs/coco-map/20t-results.md)中，`nanodet_plus_m_320`和`nanodet_plus_m_1p5x_320`都完成了多种ATC模式的COCO评分。例如`nanodet_plus_m_320`的20T来源OM在`mixed_fp16`、`allow_mix_precision`和`force_fp16`下AP约为`0.26809–0.26811`，与ONNX CUDA基线`0.268163`接近。因此不能把本次结果写成“NanoDet在310B上不支持”。

本次对照进一步确认两者不是同一模型图：

| 项目 | COCO benchmark成功模型 | 本次失败模型 |
| --- | --- | --- |
| 代际 | NanoDet Plus | NanoDet legacy |
| 类别 | COCO 80类 | 单类`palm_surface` |
| 输出 | `[1,2125,112]` | `[1,2100,33/45]`或`[1,3549,45]`等 |
| 先验层级 | 4级stride | 3级stride |
| Resize节点 | 2个 | 4个 |
| Resize坐标模式 | `pytorch_half_pixel` | `half_pixel` |
| ATC成功模式 | 包含`allow_mix_precision` | 同模式转换成功但输出错误 |

代表模型`nanodet_plus_m_320.onnx`的SHA-256为`95690e7d59ecb20c57d614f33fd54ab2f84fcceb9002e707c5c85f298006b480`；本次EfficientLite2-512的ONNX SHA-256为`0d376858db81c9cb1c485f2372a3bcff221ddeb7d5ebc06022cb3dab3000e374`。两者不能共用“NanoDet转换是否通过”的结论。

因此当前失败范围是：本批NanoDet legacy导出的具体计算图在CANN 8.0.0 / Ascend310B1 ATC链路中的行为异常。现有证据把重点指向FPN Resize图语义，而不是NanoDet名称、单类检测任务或`allow_mix_precision`模式本身。下一步应导入或训练NanoDet Plus单类别图，用相同手掌数据和评测器重做测试，或对legacy Resize节点做静态改写。

## 选型结论

当前20T可优先验证：

1. `picodet-letterbox-picodet-m-416`：本批OM最高mAP，P50约46.97 ms。
2. `picodet-letterbox-picodet-l-320`：mAP接近最高，P50约25.89 ms，适合作为低时延优先候选。
3. `picodet-letterbox-picodet-s-320`：mAP约0.65275，P50约19.79 ms，适合更快路径。

本批NanoDet legacy OM全部保留为失败证据，不进入运行时候选。后续若需要NanoDet，应先定位FPN/Resize转换边界或改写静态图，而不是继续调整NMS、阈值或重复转换精度模式。
