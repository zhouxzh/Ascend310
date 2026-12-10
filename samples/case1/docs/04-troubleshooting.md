# 案例 1 测试问题记录

> 本文件是案例 1 的唯一测试问题台账。现有记录来自 [板端验收](03-board-acceptance.md)，原始测试日期和完整日志未写入源码仓库；下面以归档日期编号，避免把未知日期猜成测试日期。

## 测试环境快照

| 字段 | 值 |
| --- | --- |
| 测试日期 | 原测试日期未记录；2026-10-22 归档 |
| 开发板 | Ascend 310B4 / 8T |
| SoC / 档位 | Ascend 310B4 / 8T |
| CANN / 驱动 | 文档未记录具体版本 |
| Python / 框架 | Python 3.9.2；FastAPI 0.115.2、Uvicorn 0.32.0、OpenCV 4.10.0 |
| 模型 / revision | 两个 OM；具体哈希见板端私有摘要 |
| 代码提交 | 未记录 |
| 输入与命令 | 板端板端验收流程；原始日志已按隔离目录协议清理 |
| 原始证据 | [板端验收记录](03-board-acceptance.md) |

## 问题索引

| ID | 状态 | 级别 | 首次发现 | 问题摘要 | 回归结果 |
| --- | --- | --- | --- | --- | --- |
| `CASE1-ISS-20261022-01` | `unverified` | `major` | 原日期未记录 | 摄像头设备可打开但没有首帧，服务进入 degraded | 503 合同通过；真实视频闭环未验证 |
| `CASE1-ISS-20261209-01` | `mitigated` | `major` | 2026-12-09（控制端日期） | 从控制机复制的检测 OM 无法通过板端 ACL 加载 | 板端重转后，两份 OM 加载和执行通过 |
| `CASE1-ISS-20261210-01` | `blocked` | `major` | 2026-12-10 | 8T / CANN 7.0 板未枚举视频设备 | 待接摄像头复测 |
| `CASE1-ISS-20261210-02` | `blocked` | `major` | 2026-12-10 | 20T / CANN 8.0 板未枚举视频设备 | 待接摄像头复测 |

## CASE1-ISS-20261022-01：摄像头设备可打开但没有首帧

### 状态与影响

- 状态：`unverified`
- 级别：`major`
- 影响对象：`device / camera`
- 影响范围：该次 8T 板端验收窗口内的摄像头视频链路
- 是否阻塞发布：不影响 API/ACL 烟测结论，但阻塞摄像头功能闭环结论

### 预期行为

摄像头设备打开后产生有效首帧，MJPEG 和抓拍接口返回真实图像。

### 实际症状

摄像头节点可以打开，但测试窗口内没有产生首帧。服务因此报告 `camera_ready=false`、`status=degraded`；抓拍和 MJPEG 请求返回预期的 HTTP `503`，没有返回空成功结果。

### 复现步骤

1. 在 8T 板端激活 CANN 与 `base` Python。
2. 启动案例 1 服务并访问健康接口。
3. 打开摄像头并请求抓拍或 MJPEG 首帧。
4. 观察健康状态、摄像头错误和 HTTP 返回。

### 原始证据

证据摘要见 [板端验收记录](03-board-acceptance.md) 的“本次板端验证记录”。该文件说明原始日志和运行资产已按隔离目录协议清理，未复制到 Git。

### 判定层级

`camera/device`。ACL、FastAPI、SQLite 和并发检查均未出现异常；失败发生在视频首帧之前。

### 根因状态

- 根因结论：`unknown`
- 结论说明：现有文档只证明视频节点没有输出有效帧，没有采集到摄像头固件、供电、线缆、格式协商或驱动层原始日志。

### 临时处理与修复

- 临时处理：保持 fail-closed，抓拍和 MJPEG 返回明确 `503`，不伪造空图像。
- 代码/配置修复：无。
- 未采用方案：没有把 ACL 成功或 HTTP 合同成功写成摄像头通过。

### 回归验证

| 检查 | 修复前 | 修复后 | 证据 |
| --- | --- | --- | --- |
| 摄像头首帧 | 无首帧 | 未复测 | [板端验收记录](03-board-acceptance.md) |
| 抓拍/MJPEG 错态 | 未记录 | HTTP `503` 合同通过 | [板端验收记录](03-board-acceptance.md) |
| ACL/API/并发 | 通过 | 通过 | 12 passed；60 秒并发无 `500` |

回归结论：`unverified`。摄像头视频闭环仍需重新验收。

### 剩余边界

尚未验证真实摄像头首帧、浏览器视频闭环、识别准确率、端到端延迟和自动考勤有效性。

### 关联文档

- [板端验收](03-board-acceptance.md)
- [模型合同](01-model-contract.md)
- [FastAPI/React 架构](02-fastapi-react-architecture.md)

## CASE1-ISS-20261209-01：复制的检测 OM 加载失败

环境为 Ascend 310B4（8T）、CANN Toolkit 7.0.0、`npu-smi` 23.0.0、`ascend` 环境 Python 3.9.25，源码提交为 `9b12c3ddeafcc873e9fb1e37964b09a42a99d2bf`。原检测 OM 的转换版本和模型 revision 未记录。

在旧版本目录 `deployments/case1/8t/9b12c3d-offline` 中激活 conda 和 CANN 后，运行 `python -c "from face_attendance.inference import FaceSystem; f=FaceSystem(); f.release()"`。预期两个 OM 都应加载。实测设备 0 初始化成功，检测 OM（SHA-256 `f439443d3a391de5fd302fb3a401a32606254d6edcc157c1cc06885e179ebda7`）在 `acl.mdl.load_from_file` 返回 `500002`，命令退出码为 1，初始化未进入识别模型加载阶段。服务健康接口返回 HTTP 200，但响应为 `degraded`、`ready=false`；原服务日志保留在板端 `workspaces/case1/deploy-9b12c3d/service.log`。

判定层级为 `model-load`，根因为 `unknown`。此前复制的两个模型哈希与控制机一致，当前板端与原 OM 的转换环境不匹配仍属假设。处理方式是在目标板使用该板激活的 CANN 转换本地 ONNX，实际加载、推理与服务回归见 [CANN 7.0.0 部署记录](06-cann7-board-deployment.md)。

回归状态为 `mitigated`。板端重新生成的两份 OM 均通过加载和纯色图推理，服务健康接口恢复为 `ok`。原检测 OM 具体失败原因仍未查明。

## 摄像头设备未枚举

两个测试各自在已激活的 `ascend` 环境中启动考勤服务，预期摄像头就绪后产生 MJPEG 数据。执行 `v4l2-ctl --list-devices` 和 `ls /dev/video*` 时均无视频节点，`GET /api/health` 返回 `ready=true`、`camera_ready=false`，`GET /video_feed` 返回 HTTP 503。判定层级为 `device/camera`，已确认可见设备节点缺失；缺失的具体物理原因未核实。

- `CASE1-ISS-20261210-01` 对应 310B4 / 8T、CANN 7.0.0、驱动 23.0.0。
- `CASE1-ISS-20261210-02` 对应 310B1 / 20T、CANN 8.0.0、驱动 25.2.0。

两套环境的模型版本、运行命令和板端日志路径见[模型下载与转换指南](08-onnx-to-om.md)。接入摄像头后重新枚举设备，按实际索引启动并通过视频流首帧复测。两块板的摄像头复测均未执行。
