# 掌纹识别工作台工程文档

## 文档地图

| 任务 | 入口 | 内容 |
| --- | --- | --- |
| 理解程序结构 | [系统架构](01-architecture.md) | 模块边界、识别流程、注册流程和资源所有权 |
| 安装、配置与运维 | [部署与配置](02-deployment-and-configuration.md) | 固定来源、板端目录、配置、启动、停止和回滚 |
| 对接HTTP接口 | [API合同](03-api-contracts.md) | 请求、响应、错误、副作用和阈值元数据 |
| 使用摄像头 | [摄像头与实时分析](04-camera-and-live-analysis.md) | 设备发现、会话、同帧分析、队列和恢复 |
| 排查故障 | [测试问题台账](05-troubleshooting.md) | 问题状态、复现、修复和剩余边界 |
| 注册与校准 | [注册、模板与校准](06-enrollment-and-calibration.md) | 左右掌登记、样本质量、模板兼容和阈值 |
| 理解模型和数据 | [模型、数据与训练](07-models-data-and-training.md) | 当前模型清单、来源、任务合同和数据协议 |
| 判断结果能说明什么 | [验证结果与当前限制](08-validation-and-results.md) | 多批次指标、板端报告位置和哈希、未完成项和证据边界 |
| 准备发布 | [发布检查表](09-release-checklist.md) | 源码、模型、板端、人工验收和回滚门 |
| 处理生物数据 | [数据安全与保留](10-data-security-and-retention.md) | 网络边界、明文存储、保留、删除和备份 |

最短构建与运行路径见[案例入口](../README.md)。模型文件、检测器、候选审计和发布状态分别以[运行时目录](../models/registry.json)、[检测器清单](../detector_manifest.json)、[候选清单](../candidate_manifest.json)和[发布清单](../release_manifest.json)为准。

## 阅读口径

工作台只有一个`test`教学上下文。`PALMPRINT_PROFILE`只接受`test`，它不启用或禁用模型，也不代表生产安全认证。在线识别、注册、模板检索和候选测试都使用NPU`mixed_fp16`；CPU、EDCC、SDK和云服务只保留在离线研究路径。

模型是否可以运行由任务适配器、文件、资产字节数和SHA-256、SoC/算力档以及CANN版本共同决定。数值一致性、数据集指标、性能和UI结果独立展示，不用一个质量结果替代另一个质量结果。

## 工程边界

- `README.md`只保留最短可执行路径、日常操作和常见故障。
- 编号文档只维护当前工程合同，不再建立按日期命名的活动指南。
- 历史测量只保留对当前结论仍有解释价值的内容，并明确标成历史证据。
- 原始日志、真实掌纹图片、模板、embedding和大模型制品留在受控板端目录，不进入源码包。
- 当前模型发布记录见[公开模型发布记录](07-models-data-and-training.md)，外部资产地址为[Hugging Face `zhouxzh/ascend310-palmprint`](https://huggingface.co/zhouxzh/ascend310-palmprint)。
