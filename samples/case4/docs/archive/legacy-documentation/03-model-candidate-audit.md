> 旧版综合文档快照：仅供溯源，不作为操作指南。按功能查阅[工程文档索引](../../00-document-index.md)。

# 03 - 全候选模型审计与测试状态

本文件对应[候选清单](../../../candidate_manifest.json)的31项完整清单。2026-09-11原始审计覆盖前28项；2026-11-27新增3个掌心/拒绝分类器。[生产registry](../../../models/registry.json)只准入CCNet；五个CompNet仅供`manual_test`，另有[异构运行清单](../../../candidate_runtime_manifest.json)的9项人工审核适配器，不能据此转为生产身份编码器。测试按任务类型分轨：embedding、分类器、ROI、掌静脉和SDK/代码不共享输入输出合同。历史状态由
`python -m tools.offline.candidate_campaign local --all` 生成的脱敏索引补充；它不修改
`models/registry.json`，也不把候选加入生产或 `manual_test` 模型选择。

## 状态定义

| 状态 | 含义 |
| --- | --- |
| `audit_pass` | 来源、任务元数据和当前声明资产通过静态审计，尚未代表 ONNX、ATC、ACL 或质量通过 |
| `blocked_source` | 来源仍是分支或标签，未固定不可变 commit |
| `blocked_license` | 许可证或权重/数据再分发条件未明确 |
| `blocked_asset` | checkpoint、ONNX 或 OM 缺失、不是实际文件或哈希不一致 |
| `needs_reimplementation` | 尚无可复现导出器或任务适配器 |
| `not_applicable` | 闭源 SDK、云服务或 EDCC 不存在可转换 NPU 模型契约 |
| `research_ready` | 适用任务的全部研究门禁和板端证据通过；仍不等于生产准入 |

缺失资产、许可证或板端前置条件必须保持阻断状态，不能写成模型不支持或测试通过。

## 当前原始合同与来源限制

以下是manifest的`documented`声明，本次仅核对元数据和代码，不下载权重、不打开生物图像或模板，也不重跑板端测量。

| 模型 | 原始输入与输出合同 | 来源、revision与许可边界 |
| --- | --- | --- |
| CCNet | `float32[1,1,128,128]`灰度`[0,1]`；2048维L2归一化embedding | [HF上游](https://huggingface.co/kyereboatengcaleb/palm-ccnet-onnx)，`a20685bdc844e153227a0d7bf7b6bdb3d2da4ff6`；`other`、research-only说明，不能由registry的运行准入推导再分发授权 |
| 五个CompNet | 同形灰度ROI，非零像素标准化；静态Gabor导出后512维L2 embedding | [CompNet上游](https://github.com/JonnyLewis/compnet)，`21f8b56bcbcb620eafa85eaff5ea1f5a9675f194`；`BSD-3-Clause`，checkpoint来源和训练数据条款仍需随报告记录 |
| PPNet | 灰度`[1,1,128,128]`、非零像素标准化；`getFeatureCode()`输出512维，原始`forward()`为数据集类别logits及成对距离 | [PPNet上游](https://github.com/xuliangcs/ppnet)，`main`未固定commit；`CC-BY-NC-4.0`。运行适配器的`embedding`不能改写原始分类合同 |
| Holzweber ResNet18 / MobileNetV2 | RGB ImageNet归一化`[1,3,224,224]`，分类logits；ResNet18原始为600类，倒数层特征是另一导出模式 | [Holzweber上游](https://github.com/holzweber/palmprint-recognition)，`main`；代码`MIT`不等于数据/checkpoint许可已核准。MobileNetV2是独立运行ID，关联同一审计候选 |
| Holzweber ROI-LANet | 运行适配器RGB`[1,3,56,56]`输出`theta`，原始任务是ROI定位变换，不是身份embedding | 同上游、`main`、`MIT`；原始完整手图变换合同仍需审计 |
| Lin-Dxin | 两个RGB`[1,3,224,224]`，ImageNet归一化；成对特征，不是单输入编码器 | [Lin-Dxin上游](https://github.com/Lin-Dxin/PalmprintRecognition)，`master`；`NOASSERTION`，仅本地评估，待授权 |
| Kenan CNN Palmar Veins | 原始为NIR掌静脉500用户分类；运行适配器灰度`[1,1,128,128]`输出logits，不能视为可见光掌纹合同验证 | [Kenan上游](https://github.com/kenanGonnot/cnn_palmar_veins)，`main`；`NOASSERTION`，LFS实体、采集模态及数据许可仍需核验 |
| 三个掌心/拒绝分类器 | 原始RGB检测框转BGR，居中零填充LetterBox到`416×416`并按NanoDet mean/std归一化；`[1,3,416,416]`输出`[palm,reject]`两个logits | [项目HF资产源](https://huggingface.co/zhouxzh/ascend310-palmprint)，`f6e1e709b266345d7f8b3860a741bac3b655ee91`；`other`，仅本地人工验证，未批准二进制再分发 |

三分类器的模型掌心阈值分别为`0.1597617269`、`0.1531620175`、`0.1381469071`。当前代码的分类安全下限为`0.15`，身份检索前另设掌心置信门`0.35`；两者都不是`manual_test`身份相似度默认阈值`0.60`，详见[完整矩阵](09-full-model-test-matrix.md)。

其他候选的来源URL、revision、许可与原始合同逐项保留在[候选清单](../../../candidate_manifest.json)。`main`、`master`、`v0.5.0-alpha`只是分支或标签，不能记为不可变revision；`NOASSERTION`、SDK授权、云服务与GPL集成决策仍是独立约束，不能因已有OM而解除。

## 31项候选静态审计矩阵

下表沿用静态来源审计分类；“下一门禁”不表示当前所有板端报告均缺失。尤其五个CompNet已有分层历史报告，见下文“已记录的资产与分层结果”；异构运行适配器成功也不会清除分支revision或许可阻断。

| ID | 任务 | 模态 | 当前范围 | 静态状态 | 来源审计后的验证要求 |
| --- | --- | --- | --- | --- | --- |
| `ccnet` | embedding | palmprint | active | `audit_pass` | ACL smoke、数值、质量、生命周期 |
| `compnet_tongji_600` | embedding | palmprint | conversion_candidate | `audit_pass` | 310B4 ACL、质量和生命周期 |
| `compnet_iitd_460` | embedding | palmprint | conversion_candidate | `audit_pass` | 310B4 ACL、质量和生命周期 |
| `compnet_rest_358` | embedding | palmprint | conversion_candidate | `audit_pass` | 310B4 ACL、质量和生命周期 |
| `compnet_xjtu_flash_200` | embedding | palmprint | conversion_candidate | `audit_pass` | 310B4 ACL、质量和生命周期 |
| `compnet_xjtu_natural_200` | embedding | palmprint | conversion_candidate | `audit_pass` | 310B4 ACL、质量和生命周期 |
| `ppnet` | classifier | palmprint | conversion_candidate | `blocked_source` | 固定 commit、获取并核验权重 |
| `holzweber_resnet18_tongji` | classifier | palmprint | conversion_candidate | `blocked_source` | 固定 commit、权重和数据许可 |
| `holzweber_roi_lanet` | ROI | palmprint | audit_only | `blocked_source` | 固定 commit、ROI adapter |
| `lin_dxin_resnet18_pair` | classifier | palmprint | conversion_candidate | `blocked_license` | 获得代码/权重许可并固定来源 |
| `ee_prnet` | embedding | palmprint | conversion_candidate | `blocked_license` | 获得 MatConvNet 权重和许可 |
| `alignnet_roi_lanet` | ROI | palmprint | audit_only | `blocked_license` | 获得权重许可和 ROI 契约 |
| `kenan_cnn_palmar_veins` | vein_embedding | palm_vein | separate_modality | `blocked_license` | 核验 Keras LFS 权重及 NIR 数据许可 |
| `palm_reject_efficientnet_b0` | classifier | palm_roi | audit_only | `audit_pass` | 真实C922、完整链路与再分发许可复核 |
| `palm_reject_lcnet_100` | classifier | palm_roi | audit_only | `audit_pass` | 真实C922、完整链路与再分发许可复核 |
| `palm_reject_nanodet_shufflenetv2_x1` | classifier | palm_roi | audit_only | `audit_pass` | 真实C922、完整链路与再分发许可复核 |
| `edcc` | code | palmprint | active | `not_applicable` | 仅 CPU 离线基线 |
| `mpsnet` | vein_embedding | palm_vein | audit_only | `blocked_source` | 固定 commit、NTUST 数据协议和权重 |
| `pklnet` | ROI | palmprint | audit_only | `blocked_source` | 固定 commit、可用 checkpoint 和 adapter |
| `co3net` | embedding | palmprint | audit_only | `blocked_license` | 明确仓库许可、权重和契约 |
| `tpa_cnn` | classifier | palmprint | audit_only | `blocked_source` | 固定 commit并获取 checkpoint |
| `robust_palm_roi` | ROI | palmprint | audit_only | `blocked_license` | 明确许可证、权重和输出契约 |
| `glnet` | embedding | palmprint | audit_only | `blocked_license` | 恢复可验证源码、权重和许可证 |
| `palmwildnet` | embedding | palmprint | audit_only | `blocked_license` | 核验 checkpoint 和数据集条款 |
| `palmnet` | embedding | palmprint | audit_only | `blocked_source` | 固定 GPL 源码 revision 并重实现导出 |
| `fusionnet` | embedding | palmprint_plus_finger_texture | audit_only | `blocked_source` | 固定 revision；多模态不进入单掌纹矩阵 |
| `jpfa` | embedding | palmprint | audit_only | `blocked_license` | 明确 TensorFlow 源码/权重许可 |
| `ddh` | embedding | palmprint | audit_only | `blocked_license` | 明确 TensorFlow 源码/权重许可 |
| `kby_palmprint_sdk` | SDK | palmprint | audit_only | `not_applicable` | 只做授权 SDK API smoke |
| `kby_palmvein_sdk` | SDK | palm_vein | audit_only | `not_applicable` | 只做授权 SDK API smoke |
| `tencent_palm_ai` | SDK | palmprint_plus_palm_vein | audit_only | `not_applicable` | 仅云服务适用性记录 |

上述31项是当前完整候选清单。生产/模板通道只保留CCNet及五个manual-test CompNet；9个人工审核候选由独立候选清单展示且不会自动加载为生产模型。板端结果必须通过候选专属报告覆盖，不能用表中静态状态替代。

## 2026-09-11板端候选历史终态

截至2026-09-11的28项历史基线均有独立报告目录和完整报告契约。六个具备实际OM的embedding候选已在Ascend 310B4 / 8T、正确conda/CANN环境中完成10次独立ACL load/run/close；输出维度、有限性和`acl_reset_device`/`acl_finalize`均通过。该结果是ACL smoke证据，不是完整质量或生产准入结果。随后六项独立诊断trace均观察到同一类`err_ret=-512`/driver cleanup事件，因此六项最终诊断状态为`acl_failed`，而非模型质量失败。2026-11-27新增的三个掌心/拒绝分类器不在该历史ACL批次中，其20T同图测试见[39号记录](../39-palm-reject-classifier-ace1-20t-comparison-20261126.md)。

其余 22 项已经完成适用性测试：8 项因来源 revision 未固定为 `blocked_source`，10 项因代码/权重/数据许可未明确为 `blocked_license`，4 项（EDCC、两个授权 SDK、Tencent 云服务）没有可转换的 NPU 模型契约而为 `not_applicable`。这些状态是可复现的测试终态，不是“尚未查看”的审计占位；只有补齐对应前置条件后才会创建下一版本测试任务。

该2026-09批次六个运行候选的板端ACL报告位于历史私有目录 `/home/HwHiAiUser/Documents/case4/releases/candidate-campaign-20260910/reports/candidates-corrected/`，源码仓库只保留脱敏摘要。生产 `models/registry.json` 仍然只包含 CCNet；五个 CompNet 保持 `manual_test_pending`。

## 已记录的资产与分层结果

manifest记录了CCNet及五个CompNet的资产哈希与既有转换证据；本次只核对元数据，没有重新读取大制品验证字节数或SHA-256。五个CompNet仍保持`manual_test_pending`，不因OM存在而进入生产registry。FP32 origin路径是诊断信息，不是生产精度。

当前manifest还记录五个CompNet各自的100样本Tongji ONNX/OM数值比较、完整Tongji协议评估和重复性能报告。这些既有结果与2026-09-11的ACL诊断批次不是同一测量层级，不能用“只完成smoke”概括全部历史，也不能把历史Tongji结果扩展为当前C922质量或稳定性通过。PolyU的`exit 139`部分报告无效或后续变体未运行，生产阻断仍然保留。

2026-11-30固定人工基线为generation 10、`P-000349`左右各5张独立注册样本。CCNet左掌identity-only同侧`0.57685 < 0.60`，右掌`0.74623`，完整矩阵`fail_2x2`；在线左掌概率`0.160529 < 0.35`被阻断，右掌`0.357568`通过前置门。六编码器的侧别分离比较仅为单人固定样本探索，不是EER、Rank-1或性能比较；CompNet Tongji的旧持久模板属于`P-000213`，不能直接用于当前人员切换。详见[永久基线说明](../../evidence/manual-palm-samples/permanent-baseline/README.md)。

## 已有Tongji数值与任务指标

以下逐项摘录[候选清单](../../../candidate_manifest.json)的`formal_validation`，属于既有Ascend 310B4 / 8T、NPU `mixed_fp16`记录，不是2026-11-30重新测量。原始报告文件名及SHA-256保存在各候选的`numeric_compare_100.report`、`tongji_evaluation.report`和`performance.report`。本次没有读取板端完整报告重新核算指标，也没有完整软件版本元组可据此签发新版本验收。

100张Tongji样本的ONNX/OM比较只衡量数值一致性：

| 模型ID | 最小cosine | 最大绝对误差 |
| --- | --- | --- |
| compnet_tongji_600 | 0.999999285 | 0.0001738444 |
| compnet_iitd_460 | 0.999999404 | 0.0001734290 |
| compnet_rest_358 | 0.999997020 | 0.0003762506 |
| compnet_xjtu_flash_200 | 0.999998212 | 0.0002597477 |
| compnet_xjtu_natural_200 | 0.999995589 | 0.0004282631 |

任务评估采用`palmprint-verification-v2`：600个掌身份，120个校准身份、480个测试身份；每个身份2张session-1模板，对4800张session-2查询做1:1全配对验证，闭集1:N Rank-1只覆盖测试身份，seed为`20260814`。这不是当前UI的每掌5样本C922协议，开放集拒识没有评估。

| 模型ID | EER（%） | AUC | Rank-1（%） |
| --- | --- | --- | --- |
| compnet_tongji_600 | 2.062500 | 0.998111231 | 96.645833 |
| compnet_iitd_460 | 3.114583 | 0.996350567 | 94.250000 |
| compnet_rest_358 | 2.343859 | 0.997569392 | 96.125000 |
| compnet_xjtu_flash_200 | 3.135417 | 0.996221744 | 93.291667 |
| compnet_xjtu_natural_200 | 2.583333 | 0.997158580 | 95.187500 |

在该Tongji协议内，Tongji训练变体的EER最低、Rank-1最高；其他训练域变体不能因同一模型结构就继承其指标。此结论不说明C922可见光场景、20T红外或开放集部署也有相同排序。原报告中的数据集推荐阈值不能替代当前本机校准，也不能直接覆盖`manual_test`的0.60。

## 已有8T性能记录与复测缺口

以下仍来自同一候选清单的既有性能记录，协议为warmup 50、loops 500、repeats 5、threads 1、batch 1、NPU `mixed_fp16`。报告路径模式为`reports/runs/perf_<model_id>_npu_mixed_fp16_t1.json`，各文件SHA-256由manifest保存。百分位的跨重复汇总方法和输入图像溯源必须回到原报告核实，不能仅凭本表重建原始计时样本。

| 模型ID | 模型P50（ms） | 模型P95（ms） | 原报告pipeline P50（ms） | 原报告pipeline P95（ms） |
| --- | --- | --- | --- | --- |
| compnet_tongji_600 | 6.206884 | 6.263226 | 7.236498 | 7.321167 |
| compnet_iitd_460 | 6.213853 | 6.258305 | 7.241601 | 7.333361 |
| compnet_rest_358 | 6.199666 | 6.242775 | 7.230549 | 7.329335 |
| compnet_xjtu_flash_200 | 6.207697 | 6.256016 | 7.233414 | 7.331642 |
| compnet_xjtu_natural_200 | 6.209531 | 6.253126 | 7.245361 | 7.311882 |

这些是ROI编码基准，不是包含摄像头、手掌检测、416×416掌心门、模板检索、HTTP和UI的端到端时延。五个变体模型P50都约6.2ms，不能依据缺少方差和原始样本的微小差异宣称某个模型有确定性能优势；更不能据此推出当前服务可稳定处理同等FPS。

PolyU B的部分报告在ACL退出139前已经写入，数值无效、不参与本表排名；受该故障阻断而未执行的变体仍是未测试。2026-09生命周期诊断故障和2026-11 C922左掌失败属于其他门禁，不能被上述历史Tongji指标抵消。当前候选仍不因本次整理获得生产准入。

## 报告位置与边界

候选编排器为：

```bash
python -m tools.offline.candidate_campaign inventory --all
python -m tools.offline.candidate_campaign local --all
python -m tools.offline.candidate_campaign report --all
```

每项报告位于被 Git 忽略的 `reports/candidates/<candidate-id>/<run-id>/`，包含来源许可、资产哈希、契约、本地参考、ATC、ACL、数值、质量、性能、生命周期和最终状态文件。原始日志、真实图像、数据集、模板和完整板端诊断只保留在板端私有目录。

生产 registry 仍只保存已准入 NPU embedding。候选接口 `/api/candidates` 只读展示清单和最新状态，不启动离线比较任务。

## 扩展模型族测试

针对通用 ResNet、VGG、DenseNet、MobileNetV2、EfficientNetV2、ViT、Swin，以及搜索结果中的 ROI、分类器、掌静脉、GAN/扩散和 Palm-ID，已生成独立的分任务报告：
[`evidence/extended-model-campaign-20260911.md`](../../evidence/extended-model-campaign-20260911.md)。通用骨干在板端只使用 `weights=None` 做 NPU 架构 smoke；当前 CANN/torch_npu 测试通道出现算子错误、超时和资源泄漏，结果标为运行时阻断。专用论文模型因缺少可核验权重、许可或输入输出适配器而阻断。以上项目没有进入 `candidate_manifest.json` 的生产状态，也没有修改 `models/registry.json`。
