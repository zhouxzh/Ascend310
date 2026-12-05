# 功能证据索引

OM物理文件的生成档位和测试档位清点见[OM制品与算力档位清单](12-om-inventory.md)。本索引不把部署路径当作OM生成来源。

本文按功能定位全部归档与脱敏证据，不新增按日期补记。日期只作为测量或制品元数据，不是结论有效期。活动模型、数据与训练合同见[模型文档](07-models-data-and-training.md)，所有指标及边界见[验证与结果](08-validation-and-results.md)。归档保存原始快照，不承担当前操作指南、技术可运行或质量验收结论。

## 来源、模型与资产

| 证据 | 功能与边界 |
| --- | --- |
| [候选权重与310B1评估](archive/05-candidate-weight-download-and-310b1-evaluation-20261008.md) | 来源、权重实体与早期转换前置条件 |
| [ONNX/OM综合实验](archive/08-detector-onnx-om-consolidated-20261113.md) | 检测器、CCNet与通用COCO模型分轨，不泛化模型家族支持 |
| [双模型人工测试发行](archive/12-two-stage-palm-manual-test-20261114.md) | 双OM合同、8T环境阻断、启用门 |
| [候选原审计快照](archive/legacy-documentation/03-model-candidate-audit.md) | 候选来源、许可、原始合同和原分层表，非活动操作指南 |
| [原完整矩阵快照](archive/legacy-documentation/09-full-model-test-matrix.md) | 四清单去重、任务适配、阈值与既有基线溯源 |
| [候选清单](../candidate_manifest.json) | 逐候选source/revision/license、资产与formal_validation |
| [异构清单](../candidate_runtime_manifest.json) | 人工适配器、任务shape、OM字节数/Hash、tier |
| [检测器清单](../detector_manifest.json) | 活动检测器合同、Hash与数值门状态 |
| [运行时模型目录](../models/registry.json) | 默认模型与任务适配入口，不是质量白名单或上游再分发授权 |
| [OM清单](../om_manifest.json) | 复制/部署前核对制品字节数、Hash |
| [发布清单](../release_manifest.json) | 发行模式、来源和资产边界；不覆盖运行时环境变量 |

## 检测与分类原始报告

| 证据 | 功能与原始定位 |
| --- | --- |
| [单类20T ATC与完整test](archive/32-single-palm-20t-atc-om-20261123.md) | 转换、ACL、mAP、legacy NanoDet失败和FP32对照 |
| [可用检测器清单](archive/33-single-palm-usable-model-inventory-20261123.md) | 逐PicoDet任务结果、ACL计时、训练元数据和HF固定revision |
| [PicoDet多几何发行](archive/34-single-palm-picodet-20t-manual-release-20261123.md) | 历史LetterBox/direct-stretch发布资产与合同 |
| [分类数据、训练与导出](archive/36-palm-reject-classifier-20261123.md) | 数据划分、搜索、验证阈值、ONNX合同与训练报告Hash |
| [分类20T完整test](archive/38-palm-reject-classifier-20t-20261126.md) | ATC/ACL、独立完整test质量、首批OM Hash与计时 |
| [分类同图配对](archive/39-palm-reject-classifier-ace1-20t-comparison-20261126.md) | 20T同图ONNX/OM与ACE1不同像素批次分离、配对OM Hash |
| [ACE1 NanoDet双板转换与烟雾验证](16-ace1-nanodet-dual-board-conversion.md) | 16个ACE1离线ONNX在8T/20T的ATC、ACL数值、资源清理和单图解码分层证据；原始报告仅在板端工作目录 |
| [全候选ONNX双板Campaign](13-all-candidate-onnx-campaign.md) | 40份本地物理ONNX的任务分组、Tongji数据合同阻断、部分ATC与设备层停止证据 |
| [双板CANN8部署数据表](15-dualboard-cann8-deployment-20261204.md) | 20T和8T各自生成的最小OM、ATC、ACL、服务请求和摄像头发现记录 |

检测板端工作区为`/home/HwHiAiUser/Documents/Ascend310/workspaces/case4/single-palm-20t-20261123-1020/`。逐模型报告为`bundle/acl/<model-id>/report.json`，ATC汇总`bundle/atc/summary.json`，聚合`bundle/aggregate/summary.json`和CSV；完整环境/协议在32号证据，不与8T合并。

| 制品 | SHA-256 |
| --- | --- |
| 检测冻结包 | `ddd5179cb0adb730666a08e893c17e64ec12b461ce9ff8c970230dfa5f2c22dc` |
| 检测汇总JSON | `49684d6baa356b1c3ad7cb640f5ca98794deaaf5f5d959ba32c32eb0133a031c` |
| 检测汇总CSV | `31d59b65d6c1eb96ef0d5bcf4b4739940061ad0079e35dcaa762a6daadc65b84` |
| 检测ATC汇总 | `72dec40fbd4bfb5cbee18a1e68474a19224a5d889a30d08313632187249c9a92` |

分类训练报告为`reports/runs/palm-reject-classifier/20261123-aug-optimization/`，summary、tuning-summary和SHA256SUMS定位见36号证据。首批20T报告在`reports/runs/palm-reject-classifier-20t-20261126/`；同图配对聚合在`reports/runs/palm-reject-classifier-20t-paired-20261126/comparison-summary.json`，ACE1独立报告在`reports/runs/palm-reject-classifier-ace1-20261126/`。38与39的OM字节数/Hash不同，不能当作同一制品测量。原始报告不在源码发行包中，公开入口只保留聚合与Hash。

## CompNet逐模型报告

来源为[候选清单](../candidate_manifest.json)各ID的formal_validation。以下使用“模型键＋功能键”独立定位，避免同模型的数值报告被误作身份或性能报告。板端相对路径根为原测量发行目录；不是当前服务路径。完整协议、硬件软件缺项及指标在[分层验证](08-validation-and-results.md)。

| 模型键 | 功能键 | 板端报告相对路径 | SHA-256 |
| --- | --- | --- | --- |
| Tongji | numeric | `reports/runs/compare_compnet_tongji_600_mixed_fp16_tongji.json` | `75460e8b0f122aeb4174967b9757c2715fbfe56876601a51b262efe07f519b64` |
| Tongji | quality | `reports/runs/eval_compnet_tongji_600_npu_tongji.json` | `b2b2374c357cf51f99a976eca681a273088fcfca7d90c3b1e4e8af065009abc6` |
| Tongji | perf | `reports/runs/perf_compnet_tongji_600_npu_mixed_fp16_t1.json` | `6567f36b6a7098ead4fabc0d8dd42b838b5500754de360fafd670ed63b0f2193` |
| IITD | numeric | `reports/runs/compare_compnet_iitd_460_mixed_fp16_tongji.json` | `2485f01f3895c7491648026af92b0918cf65b94093d461adf96d3014bd322073` |
| IITD | quality | `reports/runs/eval_compnet_iitd_460_npu_tongji.json` | `a15995130cebfdf75a733ef9b96ae9cb2f3d6d739a0678198e9ff575b377e805` |
| IITD | perf | `reports/runs/perf_compnet_iitd_460_npu_mixed_fp16_t1.json` | `c20f1a1cbd19322143d919f6273117cb69934da1b64fdf0be1d91e3aab04839e` |
| REST | numeric | `reports/runs/compare_compnet_rest_358_mixed_fp16_tongji.json` | `708e0dfac7e3564164c33f70012e911d9cf8e1388889481552eed32dcd843e65` |
| REST | quality | `reports/runs/eval_compnet_rest_358_npu_tongji.json` | `5dc883463dc49bd9a4a03fed199a689d58bea54e41193eca0b2248bddbc35667` |
| REST | perf | `reports/runs/perf_compnet_rest_358_npu_mixed_fp16_t1.json` | `5d28d7f1b046893430970b0833cc07c55e9d586262709ad185f664fd903231eb` |
| Flash | numeric | `reports/runs/compare_compnet_xjtu_flash_200_mixed_fp16_tongji.json` | `6848a3271ee8b4b0070a1eb6baea72b947b79b01a0e41a547d0b14c09d1ac6cf` |
| Flash | quality | `reports/runs/eval_compnet_xjtu_flash_200_npu_tongji.json` | `e871082760cd88bb8c107d23fb04471283c5759901f125c776b8eb39aed7e6fe` |
| Flash | perf | `reports/runs/perf_compnet_xjtu_flash_200_npu_mixed_fp16_t1.json` | `e732482a022681d397b461aadece6ca90d0fa9cfea22a342e6e01fca0fa1dd22` |
| Natural | numeric | `reports/runs/compare_compnet_xjtu_natural_200_mixed_fp16_tongji.json` | `ba36e45a290c80d33292e983c825cc0a0e7777ce09cce03037e35db9a165a95a` |
| Natural | quality | `reports/runs/eval_compnet_xjtu_natural_200_npu_tongji.json` | `5c451846038369b7c28b8742a6fb751b77ab36d76e3c9f2f947945b0c2a38084` |
| Natural | perf | `reports/runs/perf_compnet_xjtu_natural_200_npu_mixed_fp16_t1.json` | `67160a9c5d497b21d276c4fdc526c3bc9bdd24d8bc408394cf1ff07be2143a68` |

## 当前在线板复测

| 证据 | 功能与边界 |
| --- | --- |
| [当前在线板OM复测](evidence/board-refresh-20261130.md) | 8T/20T环境事实、CompNet代表探针、`acl.rt.set_device=507033`原始报告与后续恢复门 |
| [8T原始生命周期JSON](evidence/board-refresh-20261130/board-8t-compnet-tongji-acl-lifecycle.json) | 设备设置阶段失败，未进入OM加载 |
| [20T原始生命周期JSON](evidence/board-refresh-20261130/board-20t-compnet-tongji-acl-lifecycle.json) | 设备设置阶段失败，未进入OM加载；伴随93% NPU内存/100%大页 |

## ACL、候选适用性与迁移

| 脱敏证据 | 功能与边界 |
| --- | --- |
| [候选编排摘要](evidence/candidate-campaign-20260910.md) | 只读环境检查、候选终态、运行smoke与诊断分离 |
| [候选最终状态JSON](evidence/candidate-final-status-20260911.json) | blocked_source/license、not_applicable和acl_failed机器可读状态 |
| [扩展模型测试](evidence/extended-model-campaign-20260911.md) | 随机权重架构smoke不是识别模型质量，专用模型缺权重/许可阻断 |
| [研究OM迁移](evidence/om-migration-20260911.md)及[元数据](evidence/om-migration-20260911.json) | 板外导出、310B4 ATC、ACL/NumPy，不进入生产embedding |
| [OM部署独立验证](evidence/om-deployment-validation-20260911.md)及[元数据](evidence/om-deployment-validation-20260911.json) | 独立进程生命周期、API兼容性、尚缺质量门 |
| [OM同步清单](evidence/om-sync-20260911.md) | 历史制品同步Hash，不是公开复现获取链 |
| [候选运行时实验](evidence/candidate-runtime-workbench-20260911.md) | 历史分任务适配、专用候选API合同；Holzweber三项已从当前运行资产删除 |

## 注册、固定基线与数据安全

| 证据 | 功能与边界 |
| --- | --- |
| [人工样本边界](evidence/manual-palm-samples/README.md) | 用户授权保留、本地忽略、禁止公开真实生物数据 |
| 聚合摘要JSON（本地忽略文件`evidence/manual-palm-samples/results-summary.json`） | 当前generation10、在线门与identity-only、组合探索分离 |
| [永久基线说明](evidence/manual-palm-samples/permanent-baseline/README.md) | 固定查询Hash、独立注册与单人探索，不发布真实图像 |
| [交叉协议](evidence/manual-palm-samples/permanent-baseline/cross-validation-protocol.md) | 在线门与2×2身份矩阵停止条件 |
| [检测器比较说明](evidence/manual-palm-samples/permanent-baseline/detector-comparison-note.md) | 固定图检测比较的适用范围 |
| [注册快照说明](evidence/manual-palm-samples/permanent-baseline/registration/README.md) | 当前模板命名空间、generation与人员分离 |
| generation10结果JSON（本地忽略文件`evidence/manual-palm-samples/permanent-baseline/results/cross-validation-20261130-generation10.json`） | fail_2x2原始分数与在线阻断，忽略文件、仅本地可用 |
| 六编码器组合JSON（本地忽略文件`evidence/manual-palm-samples/permanent-baseline/results/model-combinations-20261130.json`） | 单人内存参考、原标签门4/4，不是在线放行或泛化准确率 |
| [原注册校准快照](archive/legacy-documentation/06-visible-light-enrollment-and-calibration.md) | 旧注册协议溯源，不替代活动校准合同 |

同目录还有本地忽略的旧cross-validation、cross-side结果、当前指针与generation10指针、template-inventory及四图JSON元数据。这些用于Hash与注册溯源，不作为网站资产；旧人员/旧generation不混入当前结果。仅阅读脱敏元数据不授权打开真实图像、模板或embedding。

## UI、部署与功能回归

| 证据 | 功能与边界 |
| --- | --- |
| [视频内结果叠加](archive/35-live-video-overlay-20261123.md) | 单目标刷新、20T页面验收，不是识别准确率 |
| [工作台审查修复](archive/37-workbench-audit-fixes-20261123.md) | 身份语义、异步竞态、删除与资源生命周期 |
| [8T UGREEN部署](archive/38-case4-8t-ugreen-deployment-20261127.md) | 旧板/摄像头环境与测试，独立于C922 |
| [8T C922部署](archive/42-case4-8t-192-168-1-138-deployment-20261129.md) | 环境、源码/bundle Hash、模型库存、UI与短样本FIFO；阶段阈值不能混用 |
| [注册运行时整改快照](archive/legacy-documentation/06-audit-remediation-20261130.md) | 会话生命周期、前端所有权、tier校验与ACL清理；板端218 passed/2 deselected、前端35 passed的回归边界 |
| [原部署验收快照](archive/legacy-documentation/02-device-deployment-and-acceptance-report.md) | 旧环境与人工功能验收溯源 |
| [源码包板端smoke](evidence/package-board-smoke-20260817.md) | 历史包入口和板端smoke，不替代当前发行验证 |
| [合成ROI人工测试smoke](evidence/manual-test-smoke-20260818.md) | API闭环与待人工触摸/摄像头项目分离 |
| [UI截图manifest](evidence/ui-capture-manifest.json) | 合成ROI/匿名模板、应用Hash、viewport与图片Hash；当前manifest未逐图列字节数，发布前需补齐校验，不打开真实图片 |

## 发布审计与旧综合快照

| 证据 | 功能与边界 |
| --- | --- |
| [仓库发布审计](archive/40-final-repository-audit-20261127.md) | 模型归档、清单断链、历史发布阻断 |
| [发布准备](archive/41-case4-release-preparation-20261127.md) | 恢复资产路径、候选入口、板端回归 |
| [原评测部署计划](archive/legacy-documentation/01-model-evaluation-and-deployment-plan.md) | 旧综合架构/门禁设计，活动架构见01 |
| [原发布清单](archive/legacy-documentation/04-release-checklist.md) | 历史发布条件，当前决策见[发布门](09-release-checklist.md) |
| [原审查报告](archive/legacy-documentation/07-review.md) | 旧风险与审查上下文，当前问题见[台账](05-troubleshooting.md) |
| [原历史索引](archive/legacy-documentation/08-history-index.md) | 旧日期目录的溯源快照，不继续维护日期导航 |
| [证据隐私说明](evidence/README.md) | 可发布摘要与本地私有数据边界 |

## 逐模型覆盖与本地补录来源

[验证文档逐模型覆盖表](08-validation-and-results.md#逐模型结果覆盖)按四清单去重核对40个canonical ID，每项区分8T、20T、离线CPU、来源审计和未完成门禁。清单外的静态CompNet、通用随机骨干、历史双类与退出清单检测器不塞入40项计数。

[补录来源哈希索引](evidence/model-result-source-index.json)保存已实际读取摘要的路径、字节数和SHA-256，不复制原始逐图数据。包含外部30模型聚合、本地16模型双类NanoDet sweep、PicoDet XS独立批次、旧CPU/NPU性能及旧完整身份评估。索引只证明文档摘录来源文件可定位和一致，不证明指标已经重算、模型重新测试或来源元组完整。

| 来源 | 主文归属与证据限制 |
| --- | --- |
| archive/05中的20T候选评估；本地reports/runs/board310b1_20261008/ | 六身份模型性能、Tongji100身份与PolyU-B退出状态，及PPNet独立probe；不能与8T完整协议合并 |
| 外部single-palm-v001/20t/bundle/aggregate/summary.json | 30项聚合中的18个legacy逐行AP与计时；摘要哈希已匹配，但本机未找到18份逐模型原report |
| 本地reports/nanodet-sweep-20261116/ | 双类16模型、两档32条路径；有效corrected参考与作废legacy-prior分开 |
| 本地reports/runs/picodet-xs-20261116/ | 双类XS320/416，1600图，不与当前单类制品合并 |
| 本地reports/runs/eval_*与perf_* | EDCC、旧CCNet、静态CompNet离线结果；硬件/源码/制品绑定缺项为unknown |
| 分类两批board-summary与comparison-summary | 三分类器首批及同图批次的质量、计时、制品差异分别保存 |

本地reports和外部档案不是干净克隆的必需文件，故以代码路径而不是公共超链接表示；公开记录缺少完整报告时明确保留证据缺口，不把“已记录状态”写成“已测试通过”。

## 证据维护规则

新的来源、训练或数据协议写入[模型文档](07-models-data-and-training.md)，验证测量写入[结果文档](08-validation-and-results.md)，故障与回归写入[唯一台账](05-troubleshooting.md)，本索引只按功能登记定位。保留硬件/软件/模型revision/输入/协议/Hash/原报告，缺项明确unknown；不得用文档整理替代测量，也不得以日期推定失效或继续有效。真实图像、模板、checkpoint、ONNX/OM和完整报告保持既有忽略与私有边界。

## 分类测量批次制品身份

首批与同图配对不是同一OM；即使质量数值相同也分别保留制品身份。来源为本地board-summary/comparison-summary，来源文件哈希见[补录索引](evidence/model-result-source-index.json)。

| 批次 | 模型 | OM字节数 | OM SHA-256 |
| --- | --- | ---: | --- |
| 首批 | palm-reject-efficientnet-b0 | 15186231 | `1437642736026fa48129ed6218467558e95c8966c471df9ef0f806b96f469aff` |
| 首批 | palm-reject-lcnet-100 | 5699593 | `4012863c7a09169683e8024df9d454d603fdfff5eb189194dda0201a26766b08` |
| 首批 | palm-reject-nanodet-shufflenetv2-x1 | 3364403 | `4d66babde251c4eceb70c8ba56c67a816bdc578f11554ddc5486f97a2fafcfa8` |
| 同图配对 | efficientnet-b0 | 15186271 | `1d164ead7c8a49ae4d9542dbb30bd7b79e8036547df377b4065f2ea10bb6ee0d` |
| 同图配对 | lcnet-100 | 5699627 | `2d1c3e92117edac218598fb9388be5e294878032383df158f844f2bdf78b0158` |
| 同图配对 | nanodet-shufflenetv2-x1 | 3364451 | `2a84c1101cabf154bbefac6fc5beebb4f38faa284c58b3488a4559f6b5775cb4` |
