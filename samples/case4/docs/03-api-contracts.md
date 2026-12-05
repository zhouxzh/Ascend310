# HTTP API合同

## 合同来源与通用约束

事实源为[服务路由与请求模型](../palmprint_workbench/api/server.py)，调用方为[前端请求层](../frontend/src/lib/api.ts)及[界面状态管理](../frontend/src/App.tsx)。字段名以下均为HTTP原名，前端的camelCase转换不是另一套API。FastAPI同时提供`/openapi.json`、`/docs`和`/redoc`，但手工解析的multipart字段须按本文及源码核对，不能只依赖生成的schema。

服务没有HTTP账号认证；摄像头session、注册session和评测ID是进程内资源标识，不是鉴权凭证。仅在受信隔离网络使用，数据保留见[数据安全与保留](10-data-security-and-retention.md)。JSON请求使用`application/json`，上传接口使用`multipart/form-data`文件部件。错误通常为`{"detail":"说明"}`或`{"detail":{"code":"…","message":"…"}}`，Pydantic校验错误的`detail`可为列表，客户端不可假定全是字符串。

识别、模板、注册及评测采用`backend=npu`、`precision=mixed_fp16`，拒绝CPU、EDCC、origin和不具备对应任务适配器的模型。默认模型ID是`ccnet`，默认检测器由清单解析为PicoDet-M416。模型是否可运行由任务适配器、文件、当前SoC/算力档和CANN兼容性决定，不以数值或数据集结果作为白名单。进程只接受`WORKBENCH_MODE=test`且`PALMPRINT_PROFILE=test`，不能按请求切换模式；模型目录字段的存在不等于可执行。

## 只读目录与健康

| 方法与路径 | 返回内容及边界 |
| --- | --- |
| `GET /api/health` | `status`为`ok`或`warning`，含`release_id`、`workbench_mode`、`transport_ready`、`runtime_importable`、`model_ready`、`template_store_ready`、`frontend_bundle`、`readiness`、`model_assets`、`acl_lifecycle`；不主动初始化NPU，`inference_smoke.status=not_run` |
| `GET /api/bootstrap` | `app_version`、`release_id`、`workbench_mode`、可运行`models`、`detectors`、`datasets`、`validation_pending_model_ids`及`defaults`；默认项含模型、检测器、掌心门、后端、精度、阈值及来源/校准标志、摄像头尺寸 |
| `GET /api/model-inventory` | 聚合模型矩阵、资产、执行范围、独立数值/数据集状态和原因；不修改registry |
| `GET /api/candidates` | `items`、`candidate_count`、活动与归档候选ID及归档明细；只读审计目录 |
| `GET /api/candidate-runtimes` | `items`、`candidate_count`、`test_execution_enabled=true`和`test_endpoint`；不包含profile开关 |
| `GET /api/cameras` | `items`，含节点、物理ID、别名、模态、光谱、准入、公告尺寸和已有实际采集信息 |
| `GET /api/system-status` | `summary`、`models`、`datasets`、`cameras`，用于状态展示，不替代硬件验收 |

前端保留不可用模型并显示原因，不应在API失败时伪造可用目录。校准、身份阈值和掌心门专属数值统一见[注册与校准](06-enrollment-and-calibration.md)。

## 识别请求字段

`RecognitionOptions`用于上传识别，`CameraRecognitionOptions`在其上增加`resolution`。

| 字段 | 类型、默认值与约束 |
| --- | --- |
| `model_id` | 字符串，`ccnet` |
| `detector_id` | 可空字符串，`null`时解析清单默认检测器 |
| `palm_gate_id` | 字符串，`palm_reject_efficientnet_b0`；启用掌心门时须为三个已登记分类器之一 |
| `use_palm_gate` | 布尔值，默认取`PALMPRINT_PALM_GATE_DEFAULT`；前端每次显式发送。`false`表示本次请求不运行掌心分类器，不表示已确认掌心 |
| `palm_gate_threshold` | 可空浮点数，范围`[0,1]`；`null`时使用所选分类器的清单阈值。页面显示并显式发送该值，响应中的`palm_gate.threshold_source`为`request`或`model_manifest` |
| `backend` / `precision` | 字符串，`npu` / `mixed_fp16`；其他值拒绝 |
| `threshold` | 可空浮点数，默认`null`，范围`[0,1]`。显式值全部作为`source=request`的未校准教学阈值；缺省时依次使用匹配的运行时校准或模型清单/教学默认值。低阈值允许用于对比，但会提高误接受风险 |
| `assume_roi` | 布尔值，`false`；仅上传预裁剪ROI可以显式使用，摄像头路由强制`false` |
| `top_k` | 整数，`5`，范围1至50 |
| `resolution` | 摄像头专用字符串，默认来自配置的宽高，通常`1280x720`；解析后最大`4096x2160` |

| 方法与路径 | 请求及副作用 |
| --- | --- |
| `POST /api/recognitions` | multipart，必需文件字段`image`，其他字段按上表解析；主动识别走采集归档路径 |
| `POST /api/cameras/{device}/recognitions` | JSON摄像头识别选项，可选query `session`；采集并主动识别归档 |
| `POST /api/cameras/{device}/detections` | JSON摄像头选项，实际仅使用`detector_id`与`resolution`，可选query `session`；返回同帧框与预览，不执行身份检索，默认不落盘，有界检测调试开启时可保存 |
| `POST /api/cameras/{device}/live-analysis` | JSON摄像头识别选项及query `session`；虽然query声明可空，运行时要求已open并完成准入的非空session；FIFO取帧并完成同帧分析，`archive=false` |

`device`是path转换器参数，允许`/dev/videoN`形式；客户端须URL编码，不传URL或任意文件路径。识别响应主体含`status`、`detector_id`、`detection_count`、`hands`、`preview_url`、`roi_pipeline_id`和`timing`。逐手字段按处理阶段包含`index`、`bbox_xyxy`、`detection_score`、`accepted`、`outcome`、`score`、`threshold`、`threshold_source`、`calibration_status`、`palm_id`、`person_id`、`display_name`、`palm_side`、`matches`、`quality`、`geometry`、`palm_gate`、`decision`、`calibration`、`template_summary`及预览/ROI URL，不承诺拒绝分支拥有全部身份字段。

客户端必须使用`outcome`和`accepted`解释匹配，并同时显示`threshold`、`threshold_source`和`calibration_status`。显式低阈值会改变判定，但不改变未校准事实；各拒绝分支和掌心门语义见[注册与校准](06-enrollment-and-calibration.md)。实时响应额外包含`frame_id`、`frame_timestamp_ns`、`capture_resolution`、`preview_resolution`、`frame_format`、`requested_capture_fps`、`capture_fps`及`stream`。其中`stream`含`queued_frames`、`captured_frames`、`delivered_frames`、`queue_capacity`；前端要求帧ID、图像及两种尺寸齐全。

## 摄像头控制与样本

所有camera session query均限制1至160字符。前端先生成新token并open，再串行请求和按原token关闭。session不是注册会话ID；自动注册有独立预约。

| 方法与路径 | 请求、响应及错误 |
| --- | --- |
| `POST /api/cameras/{device}/open` | query必需`session`，`resolution`默认配置宽高；登记准入合同和session，返回`ok/status/session`；并不保证已完成首帧读取 |
| `GET /api/cameras/{device}/frame` | query `resolution`、可选`session`、`preview=false`、`max_width=960`（320至1920）、`quality=72`（40至95）；返回JPEG，`Cache-Control: no-store, max-age=0` |
| `POST /api/cameras/{device}/close` | 可选query `resolution`、`session`；返回`ok/status`，旧token不得关闭新session；省略token不具备旧会话隔离保护 |
| `DELETE /api/cameras/{device}` | close兼容入口，相同query和副作用 |
| `GET`或`PUT /api/cameras/{device}/roi-guide` | 固定返回410；固定框校准已停用，`FixedRoiCalibration`类存在不代表有效路由 |
| `POST /api/cameras/{device}/manual-samples` | JSON必需`label=palm\|back`，`resolution`默认配置；可选query `session`。主动保存JPEG和JSON到`reports/manual-palm-samples/<day>/`，返回`ok/label/meaning/created_at/path/metadata_path/relative_path/width/height/bytes/sha256`；该路由没有模式门，但只应在受信的`test`工作台使用 |

JPEG响应头包括`X-Capture-Timestamp`、`X-Capture-Resolution`、`X-Requested-Resolution`、`X-Preview-Resolution`、`X-Capture-Format`和`X-Camera-Physical-Id`。预览缩放不改变识别输入。物理ID、队列溢出与恢复流程见[摄像头与实时分析](04-camera-and-live-analysis.md)。

## 注册会话

`POST /api/enrollment-sessions`使用JSON。模型、检测器、后端、精度和`assume_roi`默认值与识别一致，但创建时强制全帧；其余字段如下：

| 字段 | 默认值、限制与语义 |
| --- | --- |
| `person_id` | `null`，schema允许1至96字符，但新注册显式提供即422；人员编号由服务分配 |
| `continue_session_id` | `null`；只能续接已完成会话的同一人员 |
| `reenroll_palm_id` | `null`；只能引用当前namespace和ROI管线中已存在的掌记录；与续接参数互斥 |
| `display_name` | `null`，最多128字符 |
| `palm_side` | 兼容默认`palm`，服务接受`palm/left/right`；新登记指南与前端显式使用`left`或`right`，由操作者选择而非检测器推断 |
| `mode` | `self_service`，另一有效值为`assisted` |

创建会话分配人员编号，取消不回收编号。响应为会话快照，含`id/session_id`、`phase`、`guide`、人员与掌信息、`mode`、`review_actions_enabled`、`samples`、`min_samples`、`max_samples`、`countdown_remaining`、`detection_boxes`、`rejections`、质量、几何、预览、`last_error`及实际分辨率。样本含ID、`capture_id`、预览/ROI/原图URL、质量与几何。自动注册流程不能用响应中的兼容`min_samples`代替提交要求。

| 方法与路径 | 状态与持久化行为 |
| --- | --- |
| `GET /api/enrollment-sessions/{id}` | 查询快照；未知会话404，访问创建超过30分钟且未完成的会话时清理并410 |
| `POST /api/enrollment-sessions/{id}/auto-capture` | JSON必需`device`（1至256字符）、可选`resolution`；启动后台任务并预约摄像头；其他会话占用或终态409，同一活跃任务重复启动不重复建线程 |
| `POST /api/enrollment-sessions/{id}/samples` | 仅assisted；multipart带`image`，或`camera_device`及可选`resolution`，上传可用`assume_roi`；query可给摄像头`session`。仅合格样本存档；超过上限、自助调用或会话结束409，缺输入/ROI失败422 |
| `DELETE /api/enrollment-sessions/{id}/samples/{sample_id}` | 仅assisted，否则403；删除样本及图像，有摄像头信息时自动补采；不存在404，图像清理失败503 |
| `POST /api/enrollment-sessions/{id}/commit` | 仅assisted，否则403；要求审阅状态及恰好5个合格样本，分别不满足时409/422；写模板并关联图像 |
| `DELETE /api/enrollment-sessions/{id}`或`POST .../{id}/cancel` | 停止采集并清理未提交图像；未知ID返回`cancelled=false`，已完成或正在保存409，不删除已完成模板 |

commit JSON支持可空`person_id/display_name/name/palm_side/model_id/backend/precision`。`person_id`有值必须等于会话编号；非空`name`被拒绝；模型、后端、精度有值必须与采集合同相同；`display_name`最多128字符且可更新。`palm_side`虽为兼容字段，提交实现不据它改写会话侧别。完整状态流程、采样条件和超时策略见[注册与校准](06-enrollment-and-calibration.md)。会话不跨进程重启保留。

## 模板与采集记录

| 方法与路径 | 参数、输出及副作用 |
| --- | --- |
| `GET /api/templates` | query `model_id=ccnet`、`backend=npu`、`precision=mixed_fp16`；返回`items`及`summary`和模型/管线信息，仅查询兼容namespace |
| `DELETE /api/templates/{template_id}` | 同一组query；删除一掌模板及关联注册图像、ROI、元数据、索引，返回`ok/id/deleted/captures_purged`；不存在404 |
| `DELETE /api/templates` | 兼容入口，额外必需query `user_id`，同样删除单掌 |
| `GET /api/captures` | 可选`model_id/purpose`，`limit=200`（1至1000）；返回`items/limit` |
| `GET /api/captures/{capture_id}` | 返回采集元数据；不存在404 |
| `GET /api/captures/{capture_id}/original`或`/roi` | 分别返回JPEG原图或PNG ROI；不存在404 |

模板删除可能先完成模板删除，再因关联图像清理失败返回503。此时`detail.code=template_capture_purge_pending`，含`template_deleted`、`capture_purge_pending`、`attempts`和`retry_endpoint`等重试信息。保留重试坐标，按同一删除端点重试；不能把503理解为“完全未删除”，也不能把模板消失理解为图像已清空。独立主动识别和调试图像不属于该掌注册图像删除集合。

## 候选测试与评测

`POST /api/test/candidate-runs`与兼容入口`POST /api/candidate-runs`使用同一执行流程，均开放。请求为multipart，必需`candidate_id`和文件`image`，双输入合同额外必需`reference_image`。服务校验任务合同、OM路径、字节数和SHA-256后执行NPU，返回候选ID、任务/模态、精度/档位、OM信息、输入输出形状、有限性、推理/总耗时及任务专属结果；不得把不同任务输出统一解释为身份embedding。运行不修改`models/registry.json`或模板。未知候选404，合同错误422，制品不可用409，执行失败503，并发门已满429。上传缓冲区和候选runner清理不能靠客户端取消替代。

`POST /api/comparisons`开放后台数据集比较，JSON使用`candidate_ids`（模型ID列表）、`dataset_id`、`spectrum`、`precision=mixed_fp16`、`threshold=null`、`assume_roi=false`、`max_identities=10`和`timeout_seconds`。每个模型必须是当前任务适配、文件及SoC/CANN检查通过的embedding；否则启动返回422。响应返回比较ID和状态，随后用`GET /api/comparisons/{id}`查询，完成后从`/{id}/report`下载JSON。比较结果与候选单次运行结果分开记录，不能用一次候选推理替代数据集指标。

`POST /api/evaluations`使用JSON：`dataset_id=tongji`、`spectrum=B`、`model_id=ccnet`、`backend=npu`、`precision=mixed_fp16`、`threshold=null`（0至1）、`assume_roi=false`、`max_identities=10`（1至100）、`threads=1`（只允许1）、`timeout_seconds=900`（默认可由环境调整，至少10且不超过配置最大值）。创建后台任务并返回状态快照，不是即时结果。评测状态含ID、`status/progress/message`、指标、性能、报告位置和错误；报告写入`reports/runs/`。

`GET /api/evaluations/{id}`查询，`GET .../{id}/report`下载；未知ID404、报告未生成409。`DELETE .../{id}`或`POST .../{id}/cancel`设置取消标志，已终止任务原样返回；运行中NPU调用不能被安全强制打断，超时同样在阶段/进度边界检查。`/api/evaluation-jobs`保留创建、查询和报告别名，不提供该别名下的取消路由。排队与运行总上限为2，超出429；完成任务状态在1小时TTL后按访问触发清理，API报告另有数量/字节上限，不能当永久证据仓库。

## 错误与缓存

| 状态 | 主要情形 |
| --- | --- |
| 403 | 自助注册尝试管理员剔除或手动提交 |
| 404 | 不存在的会话、模板、采集、候选或任务 |
| 409 | 摄像头预约冲突、非法会话阶段、候选制品不可用、比较报告未生成 |
| 410 | 固定框接口或已过期注册会话 |
| 413 | 空图像或单文件超过25MiB；解码后宽/高超过4096或像素超过16777216；multipart声明体积超过53477376字节 |
| 415 | 非multipart或multipart解析失败 |
| 422 | 参数类型/范围、缺文件、解码失败、未知模型、不可运行模型、后端/精度不允许或合同不符 |
| 429 | 后台任务队列或候选执行并发达到上限 |
| 503 | 模型/运行时/存储不可用、摄像头失效或FIFO溢出、后台线程未启动、图像清理待重试 |

静态入口和SPA回退使用`no-store`；存在的其他静态文件使用一年`immutable`缓存。未知`api/`路径404，不回退首页。缺少静态入口503。部署时须整体交付匹配的入口及带内容哈希的静态文件，不能用HTTP 200证明bundle一致。故障复现与证据登记见[问题台账](05-troubleshooting.md)。
