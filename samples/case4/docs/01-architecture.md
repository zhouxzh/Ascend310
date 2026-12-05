# 掌纹识别工作台架构

## 模块职责

工作台由FastAPI服务与预构建的React界面组成。开发板直接托管静态产物，不需要Node.js。兼容入口[app.py](../app.py)只转交启动参数；正式入口为[api包](../palmprint_workbench/api/__main__.py)。

| 模块 | 职责与边界 |
| --- | --- |
| [HTTP服务](../palmprint_workbench/api/server.py) | 路由、请求校验、统一`test`模式、摄像头预约、注册会话、后台评测和静态文件响应 |
| [前端请求层](../frontend/src/lib/api.ts)与[界面](../frontend/src/App.tsx) | 读取后端目录与默认值，管理摄像头租约、串行轮询、同帧展示及注册操作；不自行授予模型运行资格 |
| [工作台服务](../palmprint_workbench/services/workbench.py) | 组合模型目录、预处理、模板和采集存储，缓存模型适配器，串行调度推理并管理设备生命周期 |
| [评测服务](../palmprint_workbench/services/evaluation.py) | 数据集评测；与交互式注册、识别分开组织 |
| [领域模块](../palmprint_workbench/domain/) | 运行时目录、任务适配、文件与硬件检查、ROI、模板、图像归档、数据集与指标合同 |
| [运行时模块](../palmprint_workbench/runtime/) | V4L2采集、检测器、NPU适配器、异构候选运行与ACL资源管理 |
| [配置](../palmprint_workbench/config.py) | 发行根、外部模型根、服务、摄像头和报告上限；不负责安装或下载 |
| [工具目录](../palmprint_tools/) | 板端诊断、离线评测和导出；不由HTTP服务隐式启动 |

## 识别数据流

上传图像或摄像头RGB帧进入HTTP边界后，先核验模型任务适配器、检测器、后端、精度、文件及当前SoC/CANN合同。全帧输入经过手掌检测和原始RGB检测框裁剪；识别请求以`use_palm_gate`显式控制是否先做掌心/拒绝判断，启用且通过后才生成灰度身份ROI并检查质量，再编码特征、查询兼容模板。注册算法保持原流程，不运行该掌心分类器。显式上传的预裁剪ROI可以选择跳过定位；摄像头始终按全帧处理。

模型适配器与检测器由工作台复用，NPU相关操作经过执行锁。响应包含逐手处理状态、候选、决策、质量、几何与耗时；失败不会转入CPU或云端。实时路径还将同一源帧的预览、框和识别响应绑定，详见[摄像头与实时分析](04-camera-and-live-analysis.md)。字段及错误见[API合同](03-api-contracts.md)。

## 注册与持久化数据流

创建注册会话时确定人员、侧掌和模型合同；自动采集任务独占摄像头，合格样本进入会话和采集存储。自助模式自动提交，辅助模式经过审阅后提交；提交通过模板存储替换对应掌记录并关联采集图像。取消、过期和删除走各自清理流程，不等价于删除整个数据目录。

模板命名空间为`<model_id>__npu__mixed_fp16`，ROI管线为`nanodet_palm_bbox_v1`。模型、ROI和摄像头来源合同共同约束特征比较，不能靠相同向量长度判定兼容。注册协议与校准决策由[注册与校准](06-enrollment-and-calibration.md)统一定义；明文存储、图像归档及删除边界由[数据安全与保留](10-data-security-and-retention.md)定义。

## 模型目录与执行通道

[registry](../models/registry.json)声明服务运行时目录和由`runtime_candidate_ids`引用的任务适配入口；`domain.runtime_catalog`负责最终解析，[候选清单](../candidate_manifest.json)、[候选运行合同](../candidate_runtime_manifest.json)和[检测器清单](../detector_manifest.json)各有独立职责。模型矩阵聚合清单、资产、运行和结果状态，不修改registry。

服务只接受`WORKBENCH_MODE=test`，`PALMPRINT_PROFILE`也必须为`test`；这不区分算法分支，也不提供生产安全承诺。模型由任务适配器、文件、SoC/算力档及CANN兼容性决定是否可运行。数值一致性、数据集指标和质量状态在矩阵中独立展示，不决定可运行资格。CPU、EDCC及其他离线基线不进入在线识别路径，SDK和云服务不触发回退。模型来源、训练与制品合同见[模型、数据与训练](07-models-data-and-training.md)。

## 进程与资源边界

注册会话、摄像头session与评测任务登记均属于服务进程内状态，不提供跨进程会话共享。工作台维持一个物理摄像头句柄；服务关闭时停止后台工作、清理未完成采集、关闭摄像头并释放推理资源。摄像头session是资源所有权标记，不是用户身份认证。

运行状态保存在发行根的`data/`和`reports/`，模型可来自独立资产根。8T、20T、不同光谱及其他实际硬件组合须分别管理资产、模板、校准与证据。目录与生命周期操作见[部署与配置](02-deployment-and-configuration.md)，已有验证及其适用范围见[验证结果与当前限制](08-validation-and-results.md)，问题状态见[测试问题台账](05-troubleshooting.md)。
