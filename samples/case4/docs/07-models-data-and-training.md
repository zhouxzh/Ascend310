# 模型、数据与训练

本文维护当前模型目录、来源、输入输出合同、资产分档和数据协议。训练历史与一次性实验结果不在这里展开；当前验证结论见[验证结果与当前限制](08-validation-and-results.md)，问题状态见[测试问题台账](05-troubleshooting.md)。

## 当前模型目录

| 类别 | 数量 | 机器可读来源 | 用途 |
| --- | ---: | --- | --- |
| 在线身份embedding | 6 | [运行时目录](../models/registry.json)与[候选清单](../candidate_manifest.json) | CCNet及5个CompNet，执行识别和模板检索 |
| 异构教学候选 | 6 | [异构运行清单](../candidate_runtime_manifest.json) | 双输入比较、通用embedding、静脉分类和二分类掌心门 |
| 手掌检测器 | 8 | [检测器清单](../detector_manifest.json) | 7个PicoDet LetterBox和1个NanoDet Plus人工测试项 |
| 候选审计记录 | 31 | [候选清单](../candidate_manifest.json) | 记录来源、许可、任务合同、资产状态和待补项 |

前两行属于31项候选审计记录，不能与候选总数相加。当前运行时目录实际合并为39个唯一ID：31项候选加8个检测器；其中服务本次确认可运行8项，不等于31项都具有完整质量结果。

31项候选的静态状态分布为：`om_ready` 1项、`om_ready_quality_issues` 8项、`conversion_pending` 2项、`needs_reimplementation` 7项、`not_supported` 3项、`not_applicable` 1项、`unknown` 9项。状态只说明当前审计位置，不等同于任务准确率或永久硬件结论。

31项中，最新的28项静态扫描结果为`audit_pass` 6项、`blocked_license` 10项、`blocked_source` 8项、`not_applicable` 4项；另外3项`palm_reject_*`属于运行时异构候选，不在该静态扫描集合。28项报告里的ATC、ACL、数值、质量、性能和生命周期门均为`not_started`，因此`audit_pass`只表示来源、清单、声明制品和输入输出合同通过，不是再分发许可、板端执行或质量批准。只有6/28存在当时可验证的本地制品；其余22项仍是权重、制品或合同阻断。

历史转换元数据若来自旧`reports/model_conversion.json`，可能只覆盖CCNet和泛化CompNet，并含旧部署路径，不能作为当前五模型分档资产证明。运行时资产校验在文件缺失时会回退到代码内记录的哈希，随后仍必须按当前manifest核验。

服务是否允许一个模型进入对应任务菜单，由以下条件共同决定：

1. 存在匹配的任务适配器。
2. 输入输出合同与当前任务一致。
3. 当前SoC/算力档存在对应的OM制品。
4. 文件字节数与SHA-256匹配。
5. CANN版本满足该制品合同。

数值一致性、数据集指标、性能和任务质量独立展示，不是运行白名单。一个模型可以“技术可运行、质量未通过”，也可以“有历史指标、当前文件缺失”。

## 资产分档与命名

运行时可选择单档制品必须使用显式分档字段。文档和报告至少记录：

- `generated_tier`：ATC生成OM时的SoC/算力档。
- `asset_tier`：资产包保存和发布的档位。
- `tested_tier`：执行ACL或API测试的板卡档位。
- `generated_cann`：生成OM时的CANN版本。
- `tested_cann`：测试进程实际加载的CANN版本。

推荐逻辑名为：

```text
<model_id>__<generated_tier>__cann<major.minor.patch>__<precision>.om
```

字段缺失时写`unknown`，不能根据部署目录猜测生成档位。8T与20T OM不能互换；CANN 7和CANN 8制品也不能互相替代。详细文件状态以[OM清单](../om_manifest.json)、运行时目录和三个模型清单为准。

## 身份模型

| 模型ID | 来源与许可 | 输入输出合同 | 说明 |
| --- | --- | --- | --- |
| `ccnet` | [HF CCNet](https://huggingface.co/kyereboatengcaleb/palm-ccnet-onnx)，revision `a20685bdc844e153227a0d7bf7b6bdb3d2da4ff6`，other/research-only | float32灰度`[1,1,128,128]`，`[0,1]`，输出2048维L2 embedding | 默认身份模型；许可不允许时不得再分发权重 |
| `compnet_tongji_600` | [CompNet](https://github.com/JonnyLewis/compnet)，revision `21f8b56bcbcb620eafa85eaff5ea1f5a9675f194`，BSD-3-Clause | 灰度128、非零像素标准化、静态Gabor，输出512维L2 embedding | Tongji 600类checkpoint |
| `compnet_iitd_460` | 同上 | 同形合同 | IITD 460类独立checkpoint |
| `compnet_rest_358` | 同上 | 同形合同 | REST 2016 358类独立checkpoint |
| `compnet_xjtu_flash_200` | 同上 | 同形合同 | XJTU-UP Flash 200类独立checkpoint |
| `compnet_xjtu_natural_200` | 同上 | 同形合同 | XJTU-UP Natural 200类独立checkpoint |

五个CompNet共享代码来源，不共享checkpoint、训练数据许可或质量结论。模板命名空间固定为`<model_id>__npu__mixed_fp16`，ROI管线为`nanodet_palm_bbox_v1`；模型维数相同也不能跨模型复用模板或阈值。

## 公开模型发布记录

2026-12-05按仓库所有者授权，将Case4的`models/`目录和活动模型清单发布到[`zhouxzh/ascend310-palmprint`](https://huggingface.co/zhouxzh/ascend310-palmprint)。范围包括checkpoint、ONNX、Ascend OM、上游模型源码与模型合同，不包含模板、真实掌纹采集、运行报告或凭据。

| 项目 | 记录 |
| --- | --- |
| 文件清单 | [`catalogs/model-hub-manifest.json`](https://huggingface.co/zhouxzh/ascend310-palmprint/blob/main/catalogs/model-hub-manifest.json) |
| 模型卡 | [`README.md`](https://huggingface.co/zhouxzh/ascend310-palmprint/blob/main/README.md) |
| 文件数 | `202` |
| 总字节数 | `4861838131` |
| 校验revision | `a165ece2c6d980ec8a8799f73a95d858fd9a3aa5` |
| 最终远端提交 | `885558241a32eb5acd806bc03d3930f406a1ae6b` |
| 校验结果 | `202/202`文件存在，154个LFS文件和48个小文件SHA-256通过，异常`0` |

仓库所有者授权上传不改变各模型自身的上游许可。`NOASSERTION`、非商业、GPL和`other`条目仍按各自合同处理；公开可下载不等于质量通过，也不自动授予训练数据或权重再分发权。

## 异构教学候选

[异构运行清单](../candidate_runtime_manifest.json)当前包含：

- Lin-Dxin双输入成对特征。
- PPNet单输入embedding。
- Kenan掌静脉分类。
- EfficientNet-B0、LCNet-100和NanoDet ShuffleNetV2掌心/拒绝分类。

这些模型使用各自任务适配器，不能统一当成身份embedding。双输入模型缺`reference_image`、静脉输入不匹配、分类器输出不是身份分数时，都必须按任务合同拒绝。许可证为`NOASSERTION`或`other`的模型只允许在授权范围内本地评估，不得默认公开再分发。

## 手掌检测器

[检测器清单](../detector_manifest.json)有8项，默认`picodet-letterbox-picodet-m-416`。每个模型通过`artifact_variants`声明20T和8T路径、字节数和SHA-256。

PicoDet合同：

- 输入float32 RGB `[1,3,S,S]`。
- `[0,1]`、ImageNet均值方差、cubic LetterBox。
- 输出四个尺度的类别分和32维DFL。
- stride为`8/16/32/64`，cell offset为`0.5`。
- 默认分数阈值`0.55`、NMS IoU`0.50`、包含抑制`0.90`。

NanoDet Plus合同：

- 输入BGR `[1,3,320,320]`、`[0,255]`归一化和linear LetterBox。
- 输出`[1,2125,33]`。
- 分数阈值`0.35`、NMS IoU`0.60`。
- 仅作人工测试；`raw_numerical_gate_ok=false`。

每帧只保留最高分的一个手掌框。该限制在运行时执行，识别、注册和所有HTTP调用共同生效。

## 训练数据与限制

### 身份数据

Tongji评测协议为`palmprint-verification-v2`：600掌身份、120校准/480测试、每身份2张session-1模板，对4800张session-2查询做全配对验证。它是闭集Rank-1和1:1验证，不等于开放集拒识验收。`dataset_manifest.json`登记的归档结构必须与解析器合同一致；归档字节数和SHA-256正确但目录结构不符时，身份评测仍为`blocked_dataset_contract`。

### 掌心/拒绝数据

[数据集清单](../dataset_manifest.json)登记`Palm/Reject ROI`：train 6747、valid 581、test 1556。标签为`palm`和`reject`，`reject`包含手背、侧面、不支持手势、遮挡、模糊和不确定样本。RGB检测框转为BGR后居中零填充LetterBox到416，再按NanoDet均值/方差归一化。

当前模型合同为输入float32 `[1,3,416,416]`、输出logits `[1,2]`，类别顺序`[palm,reject]`。离线test质量与C922摄像头实时质量是两个证据域，不能互相替代。

历史评测中，ACE1本地v005 JPEG与HF导出的v005数据虽有相同`sample_id`，部分图像的RGB像素哈希仍不同。比较ONNX和OM时，应固定图像内容、预处理及每个模型的阈值。2026年11月26日20T配对报告登记的模型revision为`f6e1e709b266345d7f8b3860a741bac3b655ee91`，数据revision为`fbe64737c7894abf5ab94df7dc8967144713f96f`，配对程序commit为`0865f8c1ba9c78eee6948a58f00b6c0a342cbce2`，OM转换模式为`allow_fp32_to_fp16`。这些标识用于追溯历史测试。对应的任务质量与延迟见[验证结果](08-validation-and-results.md)。

最终训练矩阵记录的代码commit为`90416edcf9efc5d22adc24cd541c54b32ccd217c`，三骨干均选择`lr=7e-4`、`weight_decay=5e-4`、`label_smoothing=0.10`，最多30轮且`patience=8`：

| 骨干 | 最佳轮次 | 验证集选择指标 | `best.pt` SHA-256 |
| --- | ---: | --- | --- |
| EfficientNet-B0 | 12 | validation ROC-AUC | `a9418519ccf3f2be02cc2cbd59c08afeaa1f0989dc2b71c9fc8c41582cd15505` |
| LCNet-100 | 19 | validation ROC-AUC | `d853de701844fc7de757e94a066e2ab777e4525d01f2b8ccd0c85910c8a16b0b` |
| NanoDet ShuffleNetV2 | 4 | validation ROC-AUC | `439be630dae7f59ea11eafbd37eb8369a6548aef255bf1b06bce222200bd9621` |

这些`best.pt`是训练报告中的本地工件，不随源码发布；对外可复现的运行制品以HF模型仓库中的ONNX/OM和清单哈希为准。训练、导出和板端评测是三个门，最终训练提交不能替代ONNX导出commit、OM哈希、完整test指标或摄像头端到端验收。

### 检测数据

检测模型来源和训练批次不能从文件名推断。PicoDet与NanoDet的当前来源、revision、许可和制品哈希必须分别从检测器清单、候选清单或发布记录核对。缺少逐项来源时保持`unknown`，不能用OM哈希代替训练代码和数据许可。

## 转换与发布

ATC只允许在目标Ascend 310B板上执行。每次转换必须保存：

1. 固定ONNX、输入合同和SHA-256。
2. ATC命令、CANN版本、`--soc_version`和精度模式。
3. 生成OM的路径、字节数和SHA-256。
4. ACL加载、执行、输出有限性和释放结果。
5. 数值比较及任务评测结果，若未执行则写`untested`。

历史CCNet和泛化CompNet的`mixed_fp16` ATC在Ascend310B4 / 8T、CANN 8.0.0成功，但origin FP32路径因`MaxPoolV3 DT_FLOAT`不受支持而失败。该事实只阻断对应FP32转换路径，不能扩展为模型或310B整体不支持；当前在线合同固定为`mixed_fp16`。

转换成功不代表数值一致，ACL成功不代表任务质量，数值通过也不代表性能达标。各门禁独立记录，8T和20T分别保存。
