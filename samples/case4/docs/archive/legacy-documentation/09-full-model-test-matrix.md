> 旧版综合文档快照：仅供溯源，不作为操作指南。按功能查阅[工程文档索引](../../00-document-index.md)。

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

## 检测器原始合同与准入边界

当前[检测器清单](../../../detector_manifest.json)有8项：7个PicoDet LetterBox与新增`nanodet-plus-m-320-palm`，默认仍为PicoDet-M416。直接拉伸检测器不在当前清单中；旧记录中的删除操作属于历史，不是本次操作。

| 模型族 | 输入与输出合同 | 当前限制 |
| --- | --- | --- |
| 7个PicoDet | `float32[1,3,S,S]`，`S=320/416`；RGB ImageNet `[0,1]`归一化、cubic LetterBox；四层类别分数与四层32维DFL分布，stride `8/16/32/64`、cell offset `0.5` | `manual_test_pending`；具体输出位置数、mAP和OM哈希以逐项元数据为准，历史mAP不能代替当前C922质量 |
| NanoDet-Plus-M320 | `float32[1,3,320,320]`，BGR ImageNet `[0,255]`归一化、linear LetterBox；`[1,2125,33]`，stride `8/16/32/64`、cell offset `0.0` | `manual_test_pending`；`raw_numerical_gate_ok=false`，历史DFL数值一致性未通过，当前C922任务质量未验证；可运行不等于数值门通过或生产准入 |

NanoDet OM元数据为`6495271`字节，SHA-256 `c4f40431f21fe4b553000f5721a106023cb6a7114d9c4a5d63b40735d33b1bb7`。检测器manifest本身未逐项提供来源URL、不可变revision和许可证；不能用OM哈希补作上游来源证明，也不能把身份编码器或掌心分类器的HF revision套给检测器。相关历史来源见[检测器归档索引](08-history-index.md)，仍需逐制品核对来源链。

8T转换必须在Ascend 310B4开发板上执行。转换结果记录源ONNX哈希、ATC参数、CANN环境、OM字节数和SHA-256。转换通过只证明制品生成成功，不替代ACL加载、数值一致性、任务精度或性能验收。

## 不在HTTP执行范围内的模型

以下模型只在矩阵中显示来源和阻塞原因：

- 没有ONNX或OM的学术候选；
- SDK和云服务候选；
- EDCC等CPU离线基线；
- 未获本地执行许可或缺少可执行合同的模型；再分发许可不足与本地人工执行是独立边界，不能据此推断9项运行适配器都不可执行；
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

## 当前清单、阈值与固定基线

本节依据当前四份manifest、[配置代码](../../../palmprint_workbench/config.py)和已存在的脱敏JSON结果更新，属于元数据复核；本次没有执行API测量、NPU推理、摄像头采集或性能测试，也没有打开图像或模板。

四清单模型ID去重后为40项：31个审计候选、8个检测器，以及仅在异构运行清单中额外出现的Holzweber MobileNetV2；registry中的CCNet已包含在31项中。9项异构运行合同和6个身份编码器候选不是新增的15个审计候选。[2026-11-29部署记录](../42-case4-8t-192-168-1-138-deployment-20261129.md)记载该特定Ascend 310B4 / 8T实例`40项/23项可运行`，这是既有板端快照，不是本次重新测得，也不是所有板卡可运行数的保证。当前可运行状态仍取决于profile、算力档、资产哈希和合同校验。

原始合同、真实来源revision与许可边界见[候选审计](03-model-candidate-audit.md)。CCNet输出2048维，五个CompNet输出512维；logits、ROI变换、双输入成对特征和掌静脉分类不能强行套成统一身份embedding。

当前阈值分三层，不能与下文历史`0.20`门混用：

| 门禁 | 当前含义 |
| --- | --- |
| 分类安全下限`0.15` | 分类标签有效阈值取所选模型阈值与`0.15`的较大值；默认EfficientNet-B0实际为约`0.15976` |
| 身份检索前掌心置信门`0.35` | 分类已通过但低于`0.35`时为`palm_uncertain`，不生成身份ROI、不查询模板；不是身份余弦阈值 |
| `manual_test`身份阈值默认`0.60` | embedding独立与身份阈值比较，不与掌心概率加权；非正式校准，不能当作泛化准确率依据 |

当前人工基线为generation 10，`P-000349`左右各5张独立注册样本，测试图不参与注册。既有`cross-validation-20261130-generation10.json`记录：左掌在线掌心概率`0.160529`被`0.35`门阻断；右掌`0.357568`通过，身份同侧分`0.74623`。绕过在线掌心门的identity-only矩阵中左掌同侧`0.57685 < 0.60`、异侧`0.53736`，右掌同侧`0.74623`、异侧`0.47801`，状态为`fail_2x2`，不能写成左右掌全部识别通过。

六编码器的既有分离比较使用单人、左右各5张内存注册参考及固定查询，不是EER、Rank-1或性能测试。CompNet Tongji最小同异侧间隔`0.32800`只支持后续探索；旧CompNet持久模板属于`P-000213`，尚未转为当前`P-000349`注册，不能直接切换。完整边界见[永久基线](../../evidence/manual-palm-samples/permanent-baseline/README.md)。原始图像、模板及结果JSON不新增、不改写，不发布任何生物图像。

## 2026-11-27历史8T验证快照

以下保留2026-11-27在Ascend 310B4 / 8T的历史记录，不代表当前清单或阈值；后续`.138`分类器路径补记同属历史，不能与2026-11-30固定基线合并：

- 完整模型矩阵39项，其中22项可运行；
- 31项审计候选全部返回；
- 9项异构候选9/9完成HTTP转NPU执行，输出shape与各任务合同一致；
- 7项letterbox检测器7/7完成OM加载和推理smoke；
- 默认PicoDet-M416通过UGREEN摄像头完成640×480检测；
- 板端Python回归`198 passed, 2 deselected`；
- 候选运行时资产完整性测试`4 passed`；
- 前端测试`31 passed`；
- `manual_test`没有正式校准时使用可调人工身份阈值，默认`0.60`；掌心分类器概率不参与身份分加权，只作为前置拒绝门，匹配结果明确标记为非正式校准。
- ROI清晰度下限为`30.0`；原清晰度`38.4`的拒绝帧调整后通过，并以`0.7035`匹配`P-000121:right`。
- `manual_test`在CCNet embedding前增加可选掌心/拒绝门，支持EfficientNet-B0、LCNet-100和NanoDet ShuffleNetV2；有效阈值取所选模型阈值与安全下限`0.20`中的较大值，低掌心概率帧返回`not_palm`。`192.168.1.138`已验证选择器改变实际分类器路径。

逐候选执行成功只证明运行时、输入合同和输出可读，不证明任务精度。无数据集时仍不能补写EER、AUC、Rank-1或检测mAP。direct-stretch模型的ONNX、OM和转换产物已全部删除。

具体板端结果和剩余阻塞项记录在[8T部署记录](../38-case4-8t-ugreen-deployment-20261127.md)和[工程问题台账](../../05-troubleshooting.md)。
