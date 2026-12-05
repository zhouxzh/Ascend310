> 旧版综合文档快照：仅供溯源，不作为操作指南。按功能查阅[工程文档索引](../../00-document-index.md)。

# 08 - 历史实验与发布记录索引

本目录的长期维护文档保留在`docs/`顶层；按日期形成的一次性实验记录、部署记录和阶段审计统一放在`docs/archive/`。归档记录保留原始结论、命令、哈希和证据边界，后续状态以当前manifest和顶层文档为准。

## 当前事实入口

| 内容 | 当前来源 |
| --- | --- |
| 运行架构、模型范围与测试分轨 | [01 - 模型评测与部署门禁](01-model-evaluation-and-deployment-plan.md) |
| 设备部署和人工验收 | [02 - 设备部署与人工功能验收](02-device-deployment-and-acceptance-report.md) |
| 31项候选、许可证和资产状态 | [03 - 全候选模型审计与测试状态](03-model-candidate-audit.md) |
| 发布门禁和人工清单 | [04 - 发布与人工测试清单](04-release-checklist.md) |
| 问题与回归记录 | [05 - 测试问题记录](../../05-troubleshooting.md) |
| 可见光注册和阈值校准 | [06 - 可见光自动注册与阈值校准](06-visible-light-enrollment-and-calibration.md) |
| 总体审查结论和剩余风险 | [07 - 审查报告](07-review.md) |
| 四清单去重、8个检测器、9项异构运行合同与当前阈值 | [完整模型测试矩阵](09-full-model-test-matrix.md) |
| generation 10左右注册、失败矩阵与单人探索边界 | [永久本地回归基线](../../evidence/manual-palm-samples/permanent-baseline/README.md) |

当前检测器、候选分类器和发布状态的机器可读来源分别为`detector_manifest.json`、`candidate_manifest.json`、`candidate_runtime_manifest.json`和`release_manifest.json`。

## 候选与检测器历史

| 日期 | 归档记录 | 主要内容 |
| --- | --- | --- |
| 2026-10-08 | [候选权重下载与310B1评测](../05-candidate-weight-download-and-310b1-evaluation-20261008.md) | 候选权重来源、转换前置条件和早期310B1评测 |
| 2026-11-13 | [掌部检测与掌纹ONNX/OM综合实验](../08-detector-onnx-om-consolidated-20261113.md) | NanoDet、CCNet和通用COCO检测器的阶段结论 |
| 2026-11-14 | [双模型多手掌调试发行](../12-two-stage-palm-manual-test-20261114.md) | 双OM校验、8T环境阻断和启用门禁 |
| 2026-11-23 | [单类别手掌20T ATC与OM评测](../32-single-palm-20t-atc-om-20261123.md) | 批量ONNX转换、完整test mAP和检测器筛选 |
| 2026-11-23 | [单类别手掌可用模型清单](../33-single-palm-usable-model-inventory-20261123.md) | 12个PicoDet候选的mAP、P50/P95和用途 |
| 2026-11-23 | [单类别PicoDet多几何20T人工测试发行](../34-single-palm-picodet-20t-manual-release-20261123.md) | 7个LetterBox、5个直接拉伸模型和发布包结构 |

当前[检测器清单](../../../detector_manifest.json)有8个LetterBox检测器：7个PicoDet和新增NanoDet-Plus-M320。NanoDet保持`manual_test_pending`且`raw_numerical_gate_ok=false`，不能把可运行写成数值或质量通过；direct-stretch不在当前清单内。各模型合同、字节数和SHA-256以该文件为准。

## 掌心拒绝分类器历史

| 日期 | 归档记录 | 主要内容 |
| --- | --- | --- |
| 2026-11-23 | [掌心与拒绝样本ROI分类器训练](../36-palm-reject-classifier-20261123.md) | 数据构建、强增强、超参数搜索和三骨干ONNX合同 |
| 2026-11-26 | [掌心拒绝分类器20T完整测试](../38-palm-reject-classifier-20t-20261126.md) | ATC/OM/ACL完整test准确率和20T延迟 |
| 2026-11-26 | [ACE1与20T同图精度对比](../39-palm-reject-classifier-ace1-20t-comparison-20261126.md) | ONNX/OM决策一致率、概率差和量化结论 |

当前三个掌心/拒绝分类器以[模型总清单](../../../models/onnx/palm-reject-models.json)和`candidate_runtime_manifest.json`为准。

## 工作台和部署历史

| 日期 | 归档记录 | 主要内容 |
| --- | --- | --- |
| 2026-11-23 | [实时识别视频内结果叠加](../35-live-video-overlay-20261123.md) | 视频内结果层、单目标刷新和20T页面验收 |
| 2026-11-23 | [工作台审查修复记录](../37-workbench-audit-fixes-20261123.md) | 身份语义、异步竞态、模板删除和资源生命周期修复 |
| 2026-11-27 | [掌纹识别工作台8T部署记录](../38-case4-8t-ugreen-deployment-20261127.md) | Orange Pi AI Pro 8T、UGREEN摄像头和板端测试 |
| 2026-11-29 | [8T新板部署记录](../42-case4-8t-192-168-1-138-deployment-20261129.md) | `192.168.1.138`、C922、完整模型矩阵和掌心/手背门禁 |

## 发布审计历史

| 日期 | 归档记录 | 主要内容 |
| --- | --- | --- |
| 2026-11-27 | [Case4发布前代码仓库审计](../40-final-repository-audit-20261127.md) | 模型归档、清单断链和发布阻断项的历史快照 |
| 2026-11-27 | [Case4发布前恢复与门禁状态](../41-case4-release-preparation-20261127.md) | 69个归档模型路径恢复、9个候选入口和板端测试结果 |

## 维护规则

- 新的日常操作和验收要求写入01至07中的对应主题，不再新建按日期命名的短文档。
- 一次性的转换、评测、部署和阶段审计完成后，可新增到`archive/`，并只在本索引登记一行。
- 归档文档是当时快照，不随后续代码变化改写；当前结论必须回到顶层文档和manifest复核。
- 原始日志、截图和大体积运行报告仍留在板端报告目录，只有经确认的脱敏摘要才进入`docs/evidence/`。
