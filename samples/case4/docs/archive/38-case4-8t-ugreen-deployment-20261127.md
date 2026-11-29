# 38 - 掌纹识别工作台8T部署记录

本文记录2026-11-27在Orange Pi AI Pro 8T开发板上部署掌纹识别工作台的硬件组合、资产边界和验证结果。

## 硬件与运行环境

- 开发板：Orange Pi Ai Pro 8T
- IP：`192.168.11.23`
- SoC：`Ascend310B4`
- 算力档位：`8T`
- CANN：`8.0.0`
- NPU驱动：`25.2.0`
- 温度：约`53 C`
- NPU健康：`Alarm`，属于该310B4板已知状态；本次以实际ACL推理和API结果判定链路
- 摄像头：UGREEN Camera 1080P
- 摄像头节点：`/dev/video2`
- 摄像头格式：MJPG/YUYV，支持1920×1080、1280×720、640×480、320×240等
- Python：`3.9.25`
- conda环境：`ascend`

## 部署目录

- 发行：`/home/HwHiAiUser/Documents/Ascend310/deployments/case4/8t/single-palm-audit-fixes-8t-20261127`
- 资产：`/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/8t/runtime`
- 工作目录：`/home/HwHiAiUser/Documents/Ascend310/workspaces/case4`
- 启动脚本：`/home/HwHiAiUser/Documents/Ascend310/workspaces/case4/restart_case4_8t.sh`

## 模型边界

本发行包只复制明确具有8T来源和哈希的模型：

- CCNet Palm Encoder：
  - `131904474` bytes
  - SHA-256 `8465fbf483524a1b373618e5e67b2903c522a32f0fc3b3ee6a4b40881295b7f1`
- 7个letterbox PicoDet单类别手掌检测器：全部使用本板ATC重新生成8T `allow_mix_precision` OM，逐项完成ACL加载和推理smoke。
- 5个CompNet 8T候选OM保存在外部资产目录，在`manual_test` profile可以进入掌纹注册、识别和模板测试。
- 6个历史异构候选8T OM和3个掌心/拒绝模型8T OM存放在外部资产目录，通过`manual_test`测试接口执行。

direct-stretch检测器已按人工对比结论删除，仓库和8T发行包中的direct-stretch ONNX、OM、转换输入、日志和输出计数均为0。当前模型清单只保留letterbox检测器。

## 左右掌注册

- 注册页提供人工`左掌/右掌`选择，不执行自动左右手分类。
- 新人员默认按“先左掌、后右掌”顺序登记；操作者仍可在采集前手动切换侧别。
- 第一只手保存后，点击“登记同一人另一只掌”会沿用同一人员编号，并自动切换侧别；完成后会话状态持续返回已保存的`palm_id`，不会因轮询丢失按钮状态。
- 页面刷新或稍后登记时，可在“登记对象”中选择已有左掌/右掌模板，再登记同一人员另一侧。
- 模板ID分别使用`P-000001:left`和`P-000001:right`。
- 历史`P-000001:palm`模板继续兼容读取。
- 1:N识别同时检索已登记的左右掌模板，匹配结果通过`palm_side`返回对应侧别。
- 实时识别结果在分数旁显示“左掌/右掌”。

## 摄像头合同

8T启动脚本显式设置：

```bash
PALMPRINT_CAMERA_MODALITY=palmprint
PALMPRINT_CAMERA_SPECTRUM=visible
```

未设置这两个变量时，UGREEN摄像头会以`unknown`模态出现并被API拒绝准入。设置后`/api/cameras`返回`admitted=true`。

## 验证记录

- 源码包：`full-model-final14-20261127.tar.gz`，`492689` bytes
- 源码SHA-256：`c662e718167e699b36a32c94e1d30d85db6533401ec66ab30c61306b4c43cbf6`
- 2026-11-27完整模型矩阵板端回归：`198 passed, 2 deselected`；掌背门禁集成后的板端连续复验待网络恢复
- 候选运行时资产完整性：`4 passed`
- 前端测试：`31 passed`
- 前端bundle：`index-BUhI3vn-.js`
- 前端bundle校验SHA-256：`c5fd04a1e83811c4b819ac347a5a49ad90616a04b721a5231630c9822797a3f5`
- 注册页默认分辨率：640×480；可手动选择更高分辨率
- 注册预检测间隔：500ms
- `/api/model-inventory`：39项去重模型矩阵、22项可运行、22项资产可用
- 31项审计候选：全部保留；25项归档候选、6项运行时/生产掌纹特征模型
- 9项异构候选：9/9通过真实NPU执行，输出shape与合同匹配，无设备复位
- 7项letterbox检测器：7/7完成NPU加载和推理smoke
- direct-stretch模型：运行清单、ONNX、OM和板端转换工作区均为0
- `/api/health`：HTTP200
- `/api/bootstrap`：手动测试通道返回6个掌纹特征模型和7个letterbox检测器
- `/api/candidate-runs`：兼容接口HTTP409；`/api/test/candidate-runs`只在`manual_test`开放
- UGREEN摄像头：默认PicoDet-M416打开、640×480检测、关闭成功
- 人工测试识别阈值：默认`0.55`；保存ROI以`0.5581`匹配`P-000121:left`并返回`matched`，页面明确标记“人工阈值匹配/尚未正式校准”
- ROI清晰度下限：`30.0`；原清晰度`38.4`的拒绝帧调整后通过ROI门，并以`0.7035`匹配`P-000121:right`
- 掌心/拒绝门：`manual_test`在CCNet前使用EfficientNet-B0；历史ROI中手背类概率`0.0950`、掌心类`0.1974–0.8510`。本地代码和前端测试通过，真实手背连续板端复验待开发板恢复上线
- 实际页面：39项模型测试矩阵、筛选器、归档ID和禁用原因正常显示
- 合成抓拍和页面截图已在验证后删除

## 当前服务

- URL：`http://192.168.11.23:7860/`
- 最终服务PID：`56044`
- release id：`single-palm-audit-fixes-8t-20261127`
- 检测轮询：500ms
- 完整识别：3000ms
- 模板库保留人工测试左掌模板1项

## 后续人工验收

- 使用真实手掌确认NanoDet单框稳定性和ROI质量提示。
- 注册至少1名测试人员并确认5样本模板保存。
- 验证实时识别、模板删除、服务重启和摄像头热插拔。
- 如需PicoDet，在8T板用ONNX重新ATC，不复制20T OM。
