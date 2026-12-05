# 发布检查表

## 当前发布状态

| 字段 | 当前值 |
| --- | --- |
| `release_id` | `case4-1.1.0-pending` |
| `status` | `release_blocked` |
| `git_revision` | `null` |
| 本地与前端验证 | Python `97 passed, 156 skipped`，前端`35 passed`，构建和bundle校验通过 |
| 双板服务 | 8T/20T均返回`health=ok`，CCNet和5个CompNet可运行 |
| 当前阻断 | 未写入固定公开commit；Tongji未形成本轮可评测现场；8T有`DRV_LPM_FAULT`；真实任务与人工验收未完成；许可需最终复核 |

以上状态来自[发布清单](../release_manifest.json)与[验证结果](08-validation-and-results.md)。只有下述检查全部有证据并更新发布清单后，才能把`1.1.0`标记为发布完成。

## 判定规则

每项由可追溯证据支持后勾选。来源完整性、转换、ACL、数值、任务质量、性能、UI/API和硬件验收分别判定；某一项通过不替代其他项。8T、20T及不同光谱分别建立记录。测试日期只作为证据元数据，不构成软件、校准或制品有效期。

功能合同不在清单重复维护，按[文档索引](00-document-index.md)进入对应专题。缺证据保持未勾选，未执行的硬件检查标记`untested`；技术可运行不等于任务质量、安全或发布验收通过。

## 来源与交付物

- [ ] 按[部署与配置](02-deployment-and-configuration.md)从公开GitHub固定commit和Hugging Face固定revision重建来源，记录许可、字节数、哈希及干净状态；离线例外明确标记，不冒充在线复现。
- [ ] 按[模型、数据与训练](07-models-data-and-training.md)核对运行时目录、候选、检测器、OM和release清单，分开记录技术可运行、数值、数据集质量、来源与许可；缺来源或必需验收时停止对应发布。
- [ ] 源码包、模型资产包、前端bundle与发布记录一致；模板、图像、特征、秘密和原始运行报告没有进入公开交付物。
- [ ] 本地语法、适用测试、前端测试/构建和静态bundle检查有记录；文档相对链接和`git diff --check`通过。

## 服务与功能

- [ ] 按[部署与配置](02-deployment-and-configuration.md)确认环境、目录、进程、端口、启动、停止与回滚；HTTP就绪与真实NPU请求分开验收。
- [ ] 按[API合同](03-api-contracts.md)核对统一`test`模式、模型目录、输入校验、候选与比较入口、会话冲突、任务取消和失败副作用。
- [ ] 按[注册与校准](06-enrollment-and-calibration.md)完成逐模型、逐掌注册、审阅、识别、取消、覆盖与删除验证；默认策略不冒充校准结果。
- [ ] 按[摄像头与实时分析](04-camera-and-live-analysis.md)验证物理ID、实际尺寸/格式、串行session、同帧结果、FIFO溢出、显式恢复及关闭释放。
- [ ] 在目标桌面、触屏与移动视口检查布局、静态资源和错误恢复；截图仅用获准的合成ROI和匿名模板，人工确认界面与操作流程。

## 数据与证据

- [ ] 按[数据安全与保留](10-data-security-and-retention.md)审查网络边界、明文存储、授权、备份、保留和清理；核对模板删除后的图像清理及失败重试，不凭模板消失认定全部图像已删除。
- [ ] 按[验证与结果](08-validation-and-results.md)逐层归档真实结果、环境与适用范围，不合并不同档位，不用smoke代替准确率或性能。
- [ ] [模型发布记录](evidence/hf-model-publication-20261205.md)、[证据边界](evidence/README.md)和[UI截图manifest](evidence/ui-capture-manifest.json)可追溯源码、模型、输入协议和板端报告；截图哈希与交付物一致。
- [ ] 失败及剩余限制进入[问题台账](05-troubleshooting.md)；ACL异常、退出139、reset、资源残留、哈希不符及摄像头释放失败已停止并定位。`Health: Alarm`只作诊断字段，不单独判定通过或失败。
- [ ] 来源、实测和人工审查均满足后，才以最终固定commit生成发布清单及归档并重新完成来源验收；未满足时不签发发布通过结论。
