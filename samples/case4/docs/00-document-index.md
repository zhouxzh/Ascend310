# 00 - 掌纹识别工作台文档索引

`docs/`顶层只保留长期维护文档。带日期的一次性实验、部署和阶段审计统一放在[历史实验与发布记录索引](08-history-index.md)所指向的`archive/`目录。

源码包不包含真实掌纹图像、模板、密钥、原始板端日志或完整运行报告；这些只在受控设备目录中保存。

## 工程文档

| 文档 | 用途 |
| --- | --- |
| [01 - 模型评测与人工测试发布方案](01-model-evaluation-and-deployment-plan.md) | 运行架构、模型范围、契约门禁和测试分轨 |
| [02 - 设备部署与人工功能验收](02-device-deployment-and-acceptance-report.md) | 手动启动、API、触摸屏、模板和摄像头验收 |
| [03 - 全候选模型审计与测试状态](03-model-candidate-audit.md) | 31项候选的来源、许可、资产、精度和剩余门禁 |
| [04 - 发布与人工测试清单](04-release-checklist.md) | 当前发布状态、构建校验、逐模型人工测试和回滚 |
| [05 - 测试问题记录](05-troubleshooting.md) | 唯一问题台账，登记复现、证据、根因和回归 |
| [06 - 可见光自动注册与阈值校准](06-visible-light-enrollment-and-calibration.md) | 稳定身份、自动采集、ROI统计和本机阈值校准 |
| [07 - 工作台审查报告](07-review.md) | 隐私、安全、模型证据和未验证边界 |
| [08 - 历史实验与发布记录索引](08-history-index.md) | 归档记录的日期、主题和当前事实入口 |
| [09 - 完整模型测试矩阵](09-full-model-test-matrix.md) | 全模型库存、前端展示、manual_test执行接口和8T资产边界 |

## 证据目录

[evidence/README](evidence/README.md)说明可随仓库发布的脱敏证据边界，并索引候选编排、OM迁移、合成ROI冒烟和历史阶段验证记录。

## 当前边界

- 生产推理固定使用NPU `mixed_fp16`；CPU和EDCC只用于离线研究。
- 生产registry当前只准入CCNet；五个CompNet保留为人工测试候选。
- 9项异构候选通过`candidate_runtime_manifest.json`进入完整模型矩阵；仅`manual_test`profile允许执行，生产registry不变。
- `audit_pass`只表示静态审计通过，不表示ACL、数值、任务质量或生命周期通过。
- 下载或存在OM不等于发布验收通过；`detector_manifest.json`和`release_manifest.json`是当前资产与发布状态的机器可读来源。
- 新的日常结论应更新01至07中的对应主题；只有完成后不再反复修改的阶段记录才进入`archive/`并登记到08。
