# 案例 4 测试问题记录

> 本文件是案例 4 的唯一测试问题台账。原始板端报告、日志和真实掌纹资产保留在受控设备目录，不进入源码仓库。

## 测试环境快照

| 字段 | 值 |
| --- | --- |
| 测试日期 | 2026-09-11 |
| 开发板 | Ascend 310B4 / 8T |
| SoC / 档位 | Ascend 310B4 / 8T |
| CANN / 驱动 | 正确 conda/CANN 环境；具体版本见板端报告 |
| Python / 框架 | 板端 conda 环境；具体版本见板端报告 |
| 模型 / revision | 六个 embedding 候选；revision 和 OM hash 见候选报告 |
| 代码提交 | 未记录 |
| 输入与命令 | `python -m tools.offline.candidate_campaign ...`；候选报告契约 |
| 原始证据 | 板端私有目录 `/home/HwHiAiUser/Documents/case4/releases/candidate-campaign-20260910/reports/candidates-corrected/` |

## 问题索引

| ID | 状态 | 级别 | 首次发现 | 问题摘要 | 回归结果 |
| --- | --- | --- | --- | --- | --- |
| `CASE4-ISS-20260911-01` | `open` | `blocker` | 2026-09-11 | 六个 CompNet 候选出现 `err_ret=-512` / driver cleanup | 未恢复；候选保持 `acl_failed` |
| `CASE4-ISS-20261023-01` | `resolved` | `major` | 2026-10-23 | aarch64 上 V4L2 格式偏移错误，真实 UGREEN 摄像头被自动发现过滤 | 修复后板端 camera tests `10 passed`，三帧采集和 HTTP 预览通过 |
| `CASE4-ISS-20261106-01` | `mitigated` | `major` | 2026-11-06 | 8T可见光与20T红外未隔离，校准/模板/摄像头准入和注册并发存在合同缺口 | 代码、隔离环境、离线调试包和静态门通过；NPU服务/API人工验收待板端受控启动 |
| `CASE4-ISS-20261116-01` | `resolved` | `major` | 2026-11-16 | C922场景中用户确认的左掌会在部分姿态被双类别`plus-m-320`判为右掌 | 2026-11-22取消运行时左右手判断并改用单类别`palm`检测；左右手模型不再部署 |
| `CASE4-ISS-20261122-02` | `mitigated` | `major` | 2026-11-22 | 外部模型资产根下CompNet候选路径解析失败；补齐OM后识别请求又因缺少校准阈值返回503 | 修复路径并回归14项；未校准候选撤出运行时清单，保留OM待人工校准 |
| `CASE4-ISS-20261122-03` | `resolved` | `major` | 2026-11-22 | 20T切换1280×720或1920×1080后，手掌检测框按预览图尺寸重复缩放而错位 | 前端按采集分辨率到预览分辨率再映射；18项测试和构建通过，20T新bundle已部署 |
| `CASE4-ISS-20261122-04` | `resolved` | `major` | 2026-11-22 | 同一只手同时出现左右类别框，且模型的左右类分数仍会把部分左手判成右手 | 移除自动左右分类和双类别模型；2026-11-27恢复注册页人工左掌/右掌选择，检测器仍只输出单类别`palm` |
| `CASE4-ISS-20261122-05` | `resolved` | `moderate` | 2026-11-22 | 实时摄像头采用未镜像传感器画面，操作者移动方向与画面方向相反 | 仅镜像预览显示并同步翻转框坐标；18项前端测试和生产构建通过，20T已部署 |
| `CASE4-ISS-20261122-06` | `resolved` | `major` | 2026-11-22 | 旧三分类掌面模型人工测试中严重误检人脸和耳朵 | 模型族及评测结果从活动仓库移除，只保留单类别`palm`检测 |
| `CASE4-ISS-20261123-01` | `open` | `major` | 2026-11-23 | NanoDet legacy ONNX在20T ATC后mAP平均下降约0.21，而PicoDet基本不变 | 30个OM完成评测；NanoDet保持不部署，FP32代表复验仍失败，待图/算子边界定位 |
| `CASE4-ISS-20261123-02` | `resolved` | `moderate` | 2026-11-23 | 掌纹模板管理点击删除无反应 | 根因为WebView原生确认框未显示；改为页面内确认并部署，真实点击确认面板通过 |
| `CASE4-ISS-20261123-03` | `resolved` | `moderate` | 2026-11-23 | 画面只有一只手却出现多个手掌框 | 加入嵌套抑制、JSON日志和每帧最高分1框限制；连续5帧均只返回1框 |
| `CASE4-ISS-20261123-04` | `resolved` | `major` | 2026-11-23 | 实时页刷新后C922断开，`/dev/video*`消失 | 改为持久摄像头会话；开发板重启后C922恢复，打开session与检测HTTP 200 |
| `CASE4-ISS-20261123-05` | `resolved` | `major` | 2026-11-23 | 实时识别页面突然严重卡顿，服务CPU达到94% | 清理两个残留无头浏览器轮询；检测/识别降为250ms/1000ms，重启后空闲CPU约1% |
| `CASE4-ISS-20261123-06` | `resolved` | `major` | 2026-11-23 | 全工作台审查发现身份语义、异步竞态、模板删除、候选HTTP和资源生命周期缺陷 | 修复后前端23项、板端Python139项通过；记录见`archive/37-workbench-audit-fixes-20261123.md` |
| `CASE4-ISS-20261127-01` | `resolved` | `critical` | 2026-11-27 | 掌纹注册点击“开始自动采集”返回500，无法注册 | `begin_auto_capture()`嵌套函数缺少`global _AUTO_ENROLL_SESSION_ID`；补充声明和取消时全局清理，真实接口进入countdown，板端回归通过 |
| `CASE4-ISS-20261127-02` | `resolved` | `high` | 2026-11-27 | 左掌保存成功后“登记同一人另一只掌”不可用，页面持续轮询 | 会话只在完成瞬间返回`palm_id`，后续状态轮询丢失；改为在`EnrollmentState`持久保存，并增加已有人员“登记对象”选择 |
| `CASE4-ISS-20261127-03` | `resolved` | `critical` | 2026-11-27 | 测试程序前端只显示生产模型和可用检测器，31项候选与9项异构运行时未完整展示或执行 | 新增`/api/model-inventory`完整并集和`manual_test`候选执行页；不可用项保留并显示原因，生产候选执行仍返回409 |
| `CASE4-ISS-20261127-04` | `resolved` | `high` | 2026-11-27 | 6个已部署候选OM在模型库存中显示缺失 | 候选运行时的OM路径错误地以发行目录为根；改为`MODEL_ASSET_ROOT`并增加字节/SHA-256及tier变体校验 |
| `CASE4-ISS-20261127-05` | `resolved` | `high` | 2026-11-27 | direct-stretch检测器效果不足且转换耗时 | 按人工决定删除5个direct-stretch检测器的ONNX/OM、转换输入、日志和转换输出；模型清单只保留7个letterbox检测器 |
| `CASE4-ISS-20261127-06` | `resolved` | `high` | 2026-11-27 | 检测框出现且已有模板，但实时页不显示匹配人员 | 缺少本机校准记录时后端忽略页面阈值并返回`candidates_only`；`manual_test`改为明确的人工阈值判定，默认0.55，已用保存ROI验证P-000121:left分数0.5581匹配 |
| `CASE4-ISS-20261127-07` | `resolved` | `high` | 2026-11-27 | 实时识别频繁提示ROI不及格 | 清晰度下限40会拒绝38.4但仍能正确匹配的帧；`manual_test`质量下限调整为30，原拒绝帧以0.7035匹配P-000121:right，页面同时显示ROI清晰度 |
| `CASE4-ISS-20261127-08` | `resolved` | `high` | 2026-11-27 | 手背也被单类别检测器送入CCNet并显示为匹配人员 | 检测器只负责手掌框；EfficientNet-B0掌心/拒绝门已接入`manual_test`识别路径并在`192.168.1.138`验证：手背类ROI返回`not_palm`，掌心ROI继续匹配 |
| `CASE4-ISS-20261129-01` | `resolved` | `major` | 2026-11-29 | 注册页选择旧模板后提示“待重注册的掌纹模板不存在” | 模板库已为空但页面缓存了旧登记对象；提交前强制刷新模板，缺失时清空旧人员并切换新人员，部署新bundle |

## CASE4-ISS-20260911-01：六个 CompNet 候选的 ACL 运行时阻断

### 状态与影响

- 状态：`open`
- 级别：`blocker`
- 影响对象：`ACL / device / candidate-campaign`
- 影响范围：六个具备实际 OM 的 embedding 候选；生产默认 CCNet 不受影响
- 是否阻塞发布：阻塞五个 CompNet 的生产准入；不改变 CCNet 的发布边界

### 预期行为

六个候选分别完成 ACL load/run/close，输出维度、有限性和资源释放通过，并进入后续人工功能测试。

### 实际症状

六个候选完成 10 次独立 ACL load/run/close 后，独立诊断 trace 均出现同一类 `err_ret=-512` 和 driver cleanup 事件，最终状态为 `acl_failed`。这不是模型质量或识别准确率结论。

### 复现步骤

1. 在 Ascend 310B4 / 8T 板端激活正确的 conda/CANN 环境。
2. 按候选 manifest 准备对应 OM。
3. 对单个候选执行 `candidate_campaign` 的 load/run/close 和诊断 trace。
4. 读取候选报告中的 ACL、生命周期和最终状态文件。

### 原始证据

- 摘要：[候选模型审计](03-model-candidate-audit.md)
- 板端目录：`/home/HwHiAiUser/Documents/case4/releases/candidate-campaign-20260910/reports/candidates-corrected/`
- 证据摘要：[candidate-campaign-20260910](evidence/candidate-campaign-20260910.md)
- 完整日志、真实图像和模板不进入 Git。

### 判定层级

`device / ACL runtime / driver cleanup`。失败发生在运行时生命周期，不是输入合同、分类精度或模型权重解析。

### 根因状态

- 根因结论：`hypothesis`
- 结论说明：多个独立候选出现相同运行时清理事件，指向共享的 ACL/驱动/设备路径；现有材料尚不足以证明单一根因。

### 临时处理与修复

- 临时处理：候选保持 `manual_test_pending` / `acl_failed`，生产 registry 继续只包含 CCNet。
- 代码/配置修复：无。
- 未采用方案：不重写网络来掩盖失败，不把 ACL smoke 写成质量通过，不升级冻结版本。

### 回归验证

| 检查 | 修复前 | 修复后 | 证据 |
| --- | --- | --- | --- |
| 单候选 ACL load/run/close | 10 次基础调用通过 | 诊断仍出现 `-512` | [候选模型审计](03-model-candidate-audit.md) |
| 六候选诊断 trace | 出现 `err_ret=-512` | 未恢复 | 板端私有报告 |
| 生产 CCNet | 可用 | 保持默认 | [发布清单](04-release-checklist.md) |

回归结论：`open`。需要新的设备/驱动诊断证据，不能在当前版本内宣称修复。

### 剩余边界

尚未完成根因定位、驱动/CANN 组合对照、长时间稳定性、识别质量、触摸屏人工测试和真实摄像头闭环。

### 关联文档

- [候选模型审计](03-model-candidate-audit.md)
- [发布与人工测试清单](04-release-checklist.md)
- [设备部署与功能验收](02-device-deployment-and-acceptance-report.md)

## CASE4-ISS-20261023-01：aarch64 V4L2 格式偏移导致真实摄像头被过滤

### 状态与影响

- 状态：`resolved`
- 级别：`major`
- 影响对象：`V4L2 自动发现 / USB camera preview`
- 硬件：`0c45:2283 UGREEN Camera 1080P`
- 环境：Ascend 310B4 / 8T，CANN 8.0 / driver 25.2，Python 3.9.25 `ascend`

### 实际症状

内核 `v4l2-ctl` 和 OpenCV `CameraCapture` 均能打开摄像头并抓取
1280x720 MJPG，但 `list_v4l2_devices()` 返回空列表，camera smoke 将真实
设备误判为“不是 V4L2 设备”。

### 根因

`struct v4l2_format` 的 `type` 字段占 4 字节，但格式 union 在 aarch64 上按
8 字节对齐。原代码从偏移 4 读取 width/height，实际得到 `(0, 1280)`，
因此 `width > 0` 检查失败。

修复为：

```python
_V4L2_FORMAT_WIDTH_OFFSET = 8
```

### 回归验证

| 检查 | 结果 |
| --- | --- |
| `tests/board/test_camera_capture.py` | `10 passed` |
| V4L2 原始抓帧 | 1280x720 MJPG，3 帧成功 |
| CameraCapture | 3 帧 RGB，平均约 315 ms |
| 正式 API open/frame/close | 通过 |
| HTTP 预览 | MJPG 输入，960x540 JPEG，12,483 bytes |

### 剩余边界

本次证明了相机采集和预览链路；NPU 掌纹模型、识别质量、模板质量和真实
掌纹业务闭环仍需要准入模型资产后单独验收。

## CASE4-ISS-20261106-01：跨光谱合同、隔离环境与服务生命周期缺口

### 状态与影响

- 状态：`mitigated`
- 级别：`major`
- 影响对象：可见光/红外摄像头合同、模板和校准隔离、摄像头预约、注册取消、评测取消、上传图像边界与ACL清理。
- 硬件范围：Ascend310B4 / 8T可见光与Ascend310B1 / 20T红外分别记录，不合并识别质量或性能结论。

### 实际症状

旧实现允许任意`/dev/videoN`进入同一可见光模板和阈值路径；模板没有按光谱和物理摄像头隔离。校准生成器未写入物理摄像头、ROI配置和光谱，已批准校准无法在运行时命中。自动注册、识别和预览之间还存在摄像头预约竞态，ACL构造失败后的清理没有可靠重试。

### 修复

- 摄像头发现结果增加模态、光谱和准入合同；API只接受最近一次V4L2发现清单中的设备。
- 模板搜索和写入绑定模态、光谱、物理摄像头ID和ROI配置；可见光与红外不共享模板。
- 校准报告写入并校验物理摄像头ID、ROI配置、光谱、模型合同和OM哈希。
- 注册提交/取消、摄像头预约和评测取消增加受控状态转换；上传图片增加解码后尺寸和像素数上限。
- ACL runner构造失败时重试资源清理。
- 两块板统一使用`/home/HwHiAiUser/Documents/Ascend310`作为部署、资产、工作区和归档根；DSH任务路径被收紧到受控工作区。旧`ascend`环境保留为`ascend-legacy-20261106`，新的隔离`ascend`环境在两板通过Python3.9.25、`PYTHONNOUSERSITE=1`、OpenCV、PyACL、`aclruntime`和MindSpore Ascend上下文导入门。

### 回归验证

| 检查 | 结果 | 证据边界 |
| --- | --- | --- |
| Case4 Python编译与目标单元测试 | 通过；板端依赖缺失项跳过 | 代码/测试门，不代表NPU推理 |
| Case4前端测试、构建与资产校验 | 通过 | UI静态资产门 |
| 8T、20T隔离`ascend`环境导入门 | 通过 | 环境门，不代表模型加载 |
| 8T可见光与20T红外摄像头V4L2采集 | 通过 | 采集门，不代表识别质量 |
| NPU服务、API、模板闭环与人工页面 | 待执行 | 需要每板固定来源模型资产与受控服务启动 |

### 剩余边界

本轮为明确标记的离线调试包，未使用固定Git commit和固定Hugging Face revision重建模型资产，不能作为发布复现证据。两块板的Case4服务尚未完成受控启动；模型加载、数值一致性、跨光谱模板隔离、阈值校准、任务质量、性能和人工页面验收继续保持`untested`。

## CASE4-ISS-20261115-01：实时检测不触发与笔记本画面受挤压

- 状态：`mitigated`；最终效果等待人工确认。
- 环境：Ascend310B4 / 8T，CANN8.0.0、驱动25.2.0，`ascend`环境Python3.9.25，C922摄像头；本地未提交源码的人工调试部署，检测器来源提交及哈希见`detector_manifest.json`。
- 首次发现：2026-11-15。症状为预览请求持续返回200，但页面没有检测框；笔记本分辨率下画面区域过窄。
- 根因状态：`confirmed`。检测依赖全画面背景变化及稳定触发，不能保证持续调用；识别结果中的静态预览优先覆盖实时帧。左右固定最小宽度及画面高度伸缩使笔记本显示受挤压。新增连续检测还暴露线程切换后的`host_to_device failed: 107002`，对应ACL context恢复晚于输入拷贝。
- 修复：增加不归档图像的摄像头`/detections`接口及串行轮询；显示同一次检测的画面和坐标。ACL context在输入拷贝之前恢复。画面按自然宽高比居中`contain`显示，笔记本采用上下布局。
- 复现及回归：服务从`deployments/case4/8t/manual-camera-20261115`启动，日志为该发行目录的`reports/system/service.log`。连续4次`POST /api/cameras/%2Fdev%2Fvideo0/detections`返回200，检测约39毫秒，采样画面返回0个框；接口回归6项、前端15项通过，前端构建通过。合成画面在1366×768、1920×1080、390×844下比例与框显示正确，无横向溢出。
- 证据边界：合成框验证只证明绘制和布局；当前采样0框不证明真实手掌定位通过。真实单掌、多掌及笔记本画面最终效果由用户人工检查。不调低模型阈值，不保存真实摄像头截图。

## CASE4-ISS-20261115-02：同一手掌的嵌套框可能在IoU抑制后保留

- 状态：`mitigated`；用户观察两只手显示三个框，最终效果等待人工复核。
- 环境与来源：Ascend310B4 / 8T、CANN8.0.0、驱动25.2.0、Python3.9.25、C922。人工调试发行目录为`deployments/case4/8t/manual-camera-20261115`，源码是当前未提交调试版本，模型来源提交及哈希见`detector_manifest.json`。
- 根因状态：配置不生效为`confirmed`；用户三框场景的具体原因仍为`hypothesis`。IoU公式及索引更新正确，DFL和priors未发现确定性错误；近乎同中心的大、小嵌套框即使包含率很高，IoU仍可能小于0.60而同时保留。现场抽样为0或1个框，未复现三框，也未保存真实摄像头图像。
- 实际修复：将清单中的分数、IoU阈值传入解码，分数0.35和IoU0.60保持不变；增加可选的包含抑制，要求交集占较小框面积至少0.90、面积比至少0.25、两个轴的中心距离均不超过较小框对应尺寸的0.25。保留高分框，排序同分时稳定；过滤非有限和零面积框。源码清单的`nms_containment_threshold`默认是`null`（关闭）；本次`.100`人工调试实例显式设为`0.90`便于现场对比，不能视为生产默认。将该配置设为`null`或删除后重启即可关闭包含抑制。
- 未采用方案：不限制最多两个框，不凭两只手场景降低分数阈值或随意合并所有相交框。
- 回归：板端单类别手掌检测与NMS测试覆盖同框、位移重复框、低IoU嵌套框、相邻框、偏心包含框、三个独立手掌框、无效框和清单参数传递。更新后连续3次检测HTTP 200，首轮初始化约1946毫秒，后续约40毫秒；画面采样0框，不构成真实手掌去重通过证据。
- 剩余边界：真实前后重叠、近乎同中心的两只手仍可能被该包含启发式误抑制，用户需要对单掌、双掌及部分遮挡进行人工复核。模型框级误检与NMS不能仅靠计数相同区分。服务日志留在对应发行目录的`reports/system/service.log`，不将原始图像或运行报告提交Git。

## CASE4-ISS-20261122-02：外部资产根候选路径与未校准CompNet模型

- 状态：`mitigated`；级别`major`；影响对象为8T与20T的`manual_test`掌纹特征模型选择。
- 环境：8T`192.168.1.107`、20T`192.168.1.112`，CANN8.0.0、驱动25.2.0、Python3.9.25`ascend`，运行时模型根位于`/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/`。
- 症状一：将`candidate_manifest.json`放入外部模型资产根后，`verify_assets --model all --strict`在候选ONNX路径转相对路径时抛出`ValueError`，因为代码错误要求候选路径位于源码发行`ROOT`下。
- 根因一：`_candidate_embedding_spec`对ONNX、OM、origin和marker使用`relative_to(ROOT)`，与`PALMPRINT_MODEL_ASSET_ROOT`的外部资产合同冲突。根因状态`confirmed`。修复为使用资产根相对路径，并补充外部资产根测试；`test_registry.py`为`14 passed`。
- 症状二：五个CompNet OM哈希全部验证通过、模型可出现在bootstrap，但真实HTTP识别请求返回`503 模型缺少校准阈值`。
- 根因二：这些模型只有`manual_test_pending`状态，没有当前板、摄像头和光谱组合的校准阈值；该状态是预期的准入门，不是OM加载失败。
- 临时处理：五个CompNet OM保留在资产根；`candidate_manifest.json`改名为`candidate_manifest.pending-calibration-20261122.json`，运行时只暴露有可用阈值的CCNet和三个检测器。
- 回归：两板`/api/health`、`/api/bootstrap`、首页、摄像头、CCNet和三个检测器均返回200；CCNet匿名ROI请求返回`no_templates`，检测器摄像头请求返回0或1个框并成功关闭摄像头。
- 剩余边界：完成CompNet在每块板、摄像头和光谱上的校准并记录阈值后，才能恢复候选清单；不得使用通用阈值替代本机校准。


## CASE4-ISS-20261122-03：分辨率切换后手掌检测框错位

- 状态：`resolved`；级别`major`；首次发现2026-11-22；影响20T可见光C922实时检测框和掌纹注册预览。
- 环境：Ascend310B1 / 20T `192.168.1.112`，CANN8.0.0、驱动25.2.0、Python3.9.25，`manual_test`工作台。
- 症状：640×480时框位置基本正常；切换1280×720或1920×1080后，手掌框明显过大并与实际手部错位。
- 观测：1080p检测响应为`capture_resolution=1920x1080`、`preview_resolution=960x540`。检测框坐标属于1920×1080采集帧；浏览器图片自然尺寸是960×540预览图。
- 根因状态：`confirmed`。`ImageStage`直接把采集坐标乘到预览图尺寸上，1080p会放大2倍，720p会放大约1.33倍；640×480正好等于预览尺寸，所以看起来正常。
- 修复：`ImageStage`增加`coordinateResolution`，先计算采集坐标到预览图像坐标的独立X/Y比例，再映射到页面显示尺寸。实时识别和掌纹注册均传递实际采集分辨率。
- 回归：前端18项测试通过，TypeScript/Vite生产构建通过；20T新bundle SHA-256为`71aec73171d3ca3682103d1b42fca8eab4b8119b327b66c110ba4a22405f9803`，新JS资源HTTP 200，页面从外部IP成功加载。
- 回滚：20T旧前端保留在`frontend/dist.pre-resolution-fix-20261122`，发行清单备份为`release_manifest.json.pre-resolution-fix-20261122`。
- 剩余边界：8T已关机，本次未更新其前端；源码修复已完成，待8T重新启用后部署。真实手部在720p/1080p下的人工对齐仍需操作者最终确认。


## CASE4-ISS-20261122-05：摄像头预览方向与操作者自拍方向相反

- 状态：`resolved`；级别`moderate`；首次发现2026-11-22；影响20T实时识别和掌纹注册预览。
- 症状：操作者向自己的左侧移动时，未镜像画面中的手向观察者右侧移动；左右边界附近的手容易造成位置与类别语义混淆。
- 根因状态：`confirmed`。V4L2返回的是摄像头传感器原始方向，前端没有自拍镜像；模型推理输入本身没有左右翻转。
- 修复：只在显示层对摄像头图像应用`scaleX(-1)`。检测框仍来自原始帧坐标，因此绘制前将x坐标交换为`[width - x2, width - x1]`，再映射到预览和页面尺寸；上传图像不镜像，模型输入不镜像。
- 回归：前端`18 passed`，TypeScript/Vite生产构建通过；20T单类别版本bundle SHA-256为`93f3c73f49b59dcd30a885915ef2a6c9d18d980026a3310e502195e9f23c6e23`，新JS资源HTTP 200，页面可正常加载。
- 回滚：20T旧前端保存在`frontend/dist.pre-mirror-20261122`，发行清单备份为`release_manifest.json.pre-mirror-20261122`。
- 保留边界：镜像只修正操作者看到的移动方向，不改变模型推理输入。当前检测器只输出手掌框，不判断左右手。
- 8T已关机，本次未更新其前端。


## CASE4-ISS-20261122-06：旧三分类掌面模型人工测试失败并废弃

- 状态：`resolved`；处理后不再部署该模型族。
- 环境：Ascend310B1 / 20T、C922、单类别对照模型`nanodet-plus-m-320-palm`。
- 实际症状：人工测试发现旧的掌心/手背/侧面三分类模型将人脸和耳部识别为手掌，错误严重到不满足教程人工验收要求。
- 判定层级：`task-quality`；模型输出类别错误。具体训练数据或网络根因不再继续调查，因为用户已决定废弃该模型族。
- 处理：旧三分类模型的ONNX、OM引用、评测结果、专用UI状态和文档已从Case4活动仓库移除；运行时只保留单类别`palm`合同。
- 保留边界：该决定不证明所有人脸/耳部误检已消失，后续单类别模型仍需做摄像头人工测试。

## CASE4-ISS-20261115-03：页面高度溢出与注册摄像头会话未交接

- 状态：`mitigated`；页面效果及最终注册质量等待人工检查。
- 环境：上述`.100`的Ascend310B4 / 8T、C922、人工调试发行目录和模型资产不变。
- 症状及根因：用户反馈视频需要整页滚动、文字和页头过大，切换注册页后不可用。布局固定大字号、大页头与纵向最小高度导致可用画面空间不足；注册页开始前没有预览，离页未取消注册，取消失败后仍清空本地状态，可能留下独占摄像头的后台会话。
- 实际修改：900像素及以上宽度使用紧凑桌面工作台，视频和主要按钮固定在视口内；长结果列表局部滚动，视频居中且保持完整比例。注册前提供预览，开始采集前关闭预览会话，启动失败清理已创建会话，离页取消未结束会话，取消失败时保留本地状态。注册状态请求改为串行。
- 回归：前端16项测试和构建通过。浏览器合成画面核对1366×768、1920×1080、1024×768的四个页面，没有根页面和工作页面溢出，视频位于可见视口。实际浏览器操作注册开始两次均为HTTP 200并进入倒计时；显式取消和离页取消各一次均返回200，切回实时页后检测恢复200。未执行五个合格掌纹样本的保存和身份质量验收。
- 原始证据：板端日志位于该发行目录的`reports/system/service.log`；本地合成布局检查位于仓库临时目录`tmp/package-staging/case4-camera-20261115`。没有保存真实摄像头截图，未创建人物模板；最后以用户实际屏幕和操作判定。

## CASE4-ISS-20261123-01：NanoDet legacy模型ATC后任务mAP严重下降

- 状态：`open`；级别`major`；影响Ascend310B1 / 20T上的NanoDet legacy单类别手掌OM准入，不影响PicoDet OM。
- 环境：`192.168.1.104`，Ascend310B1 / 20T，CANN 8.0.0、驱动25.2.0、`ascend` Python 3.9.25；模型来自ACE1 `single-palm-v001`离线训练批次，冻结包SHA-256为`ddd5179cb0adb730666a08e893c17e64ec12b461ce9ff8c970230dfa5f2c22dc`。
- 预期行为：20T OM在1542张单类别test图上与同一preprocessing和解码合同的CUDA ONNX参考接近。
- 实际症状：30个模型均完成ATC和完整test评测。12个PicoDet OM相对ONNX平均下降`0.00178–0.00392`；18个NanoDet legacy OM平均下降约`0.21`，最差约`0.327`。
- 复现：使用`bundle/manifest.json`中的逐模型输入输出合同执行`atc --soc_version=Ascend310B1 --precision_mode=allow_mix_precision`，再用同一ONNX/OM评测脚本和`coco-single-palm-v001` test标注计算COCO AP。
- 数值证据：NanoDet分类通道和DFL均存在明显误差。代表模型`legacy-efficientlite2-512`的mixed-FP16 mAP为`0.49125`，`force_fp32` mAP为`0.49132`，两者几乎相同，排除单纯FP16量化作为主因。
- 判定层级：`model conversion / operator semantics`。ACL加载、执行和清理正常，问题发生在OM原始输出与ONNX golden之间。
- 根因状态：`hypothesis`。可能是legacy NanoDet FPN/Resize等算子在当前310B ATC图中的语义或数值差异；尚未定位到单个算子。
- 反例对照：`coco-detector-benchmarks`中的`nanodet_plus_m_320`在20T `mixed_fp16`、`allow_mix_precision`和`force_fp16`路径均完成COCO评分，AP约`0.26809–0.26811`。该模型为4级stride、输出`[1,2125,112]`、2个`pytorch_half_pixel` Resize；本批legacy模型为3级stride、4个`half_pixel` Resize。不得把本问题扩大成“NanoDet全族不可转换”。
- 临时处理：本批NanoDet OM不进入部署候选；PicoDet OM继续用于后续运行和摄像头验证。
- 关联文档：[单类别手掌模型20T ATC与OM评测](archive/32-single-palm-20t-atc-om-20261123.md)。

## CASE4-ISS-20261123-02：掌纹模板删除按钮无反应

- 状态：`resolved`；级别`moderate`；影响20T模板管理页。
- 环境：`192.168.1.104`，Ascend310B1 / 20T，CANN8.0.0、驱动25.2.0、`ascend` Python3.9.25，发行`single-palm-multigeometry-20261123`。
- 症状：模板行右侧删除按钮可点击，但页面没有下一步反馈。
- 判定层级：`UI`。GET模板API正常返回现有模板；DELETE不存在ID返回预期404，服务端删除路由正常。前端删除回调首先调用`window.confirm()`，WebView/触控环境不显示或直接返回false，导致后续DELETE未发送。
- 修复：移除原生确认框，改为Drawer内确认面板，提供取消和确认删除按钮，并在请求期间显示加载状态。
- 回归：前端测试`19 passed`；生产构建通过；Chrome真实点击删除图标后确认面板正常出现，未点击最终删除；20T新bundle SHA-256为`269acfcc900bca41bbbf9484a53f02082d12d5d78203c58c4ec98ed0ea105058`。
- 剩余边界：人工删除真实模板会同时清除关联采集图像，需操作者自行确认后再点击“确认删除”。

## CASE4-ISS-20261123-03：单手掌出现多个重叠检测框

- 状态：`resolved`；级别`moderate`；影响20T实时手掌检测显示。
- 环境：`192.168.1.104`，Ascend310B1 / 20T，CANN8.0.0、驱动25.2.0，默认检测器`picodet-letterbox-picodet-m-416`。
- 症状：画面只有一只手时出现多个大小不同或相互嵌套的框。
- 判定层级：`model postprocess / NMS`。PicoDet四个尺度会产生同手候选；运行时IoU阈值0.60，但嵌套框会因IoU低于0.60而保留。清单中的`nms_containment_threshold`此前为`null`，没有执行包含率抑制。
- 修复：13个活动单类别检测器统一启用`nms_containment_threshold=0.90`。当交集占较小框至少90%、较小框面积至少为较大框25%、中心距离不超过较小框对应尺寸25%时抑制低分嵌套框。
- 二次诊断：日志显示包含抑制后仍有分数`0.35–0.41`的远处背景候选，以及IoU约`0.54–0.58`的同手偏移框。新PicoDet模型因此将运行分数阈值调为`0.55`、NMS IoU调为`0.50`；NanoDet基线保持`0.35/0.60`。
- 单目标限制：完成阈值、NMS和包含抑制后，每帧只返回最高分的1个手掌框。该限制位于检测运行时，识别、注册和全部HTTP调用共同生效，不依赖前端隐藏多余框。
- 调试日志：新增限频JSON行`palm_detection`，写入`reports/system/service.log`，包含模型、采集分辨率、耗时、框坐标、分数以及任意相交框的IoU、包含率和中心偏移；不保存图像或base64。
- 回归：默认PicoDet-M416在640×480下连续5帧均只返回1个框，分数为`0.931–0.934`；低分背景框和偏移重复框不再返回。单类别单元测试`9 passed`，API测试`32 passed`。
- 剩余边界：包含抑制可能合并真实重叠的两只手，尤其一只手大面积遮挡另一只手时需要人工复核。

## CASE4-ISS-20261123-04：实时刷新后C922摄像头断开

- 状态：`resolved`；级别`major`；影响20T实时识别摄像头连续运行。
- 环境：`192.168.1.104`，Ascend310B1 / 20T，CANN8.0.0、驱动25.2.0、C922 Pro Stream Webcam。
- 症状：刷新实时页后摄像头消失，`/api/cameras`返回空列表，系统不存在`/dev/video*`节点。
- 板端证据：`dmesg`在20:44:35连续出现`uvcvideo: Failed to set UVC probe control : -71`，20:44:36出现`usb 3-1.3: USB disconnect`和`Failed to resubmit video URB (-19)`，随后USB端口多次`cannot reset (err = -71)`。
- 判定层级：`device / USB UVC`。CANN、模型和权限判断均未进入。
- 根因状态：`confirmed`为高频摄像头打开/关闭触发UVC控制失败；不能排除该USB线或端口在高负载下稳定性较差，但代码触发路径明确。
- 修复：实时页启动时注册一个持久摄像头会话，检测和识别请求携带同一session并复用同一V4L2句柄；页面离开或设备/分辨率变化时才关闭旧会话。不再每60ms重新打开摄像头。
- 恢复边界：当前USB设备已从内核断开，必须物理拔插C922或重新上电后再刷新页面；代码无法让已消失的USB节点自动回来。
- 回归：持久会话版本API测试`32 passed`，前端测试`19 passed`。
- 复测：开发板完整重启后C922重新枚举为`/dev/video0`和`/dev/video1`。持久session版本启动为PID`3623`，`/api/health`为200，`/api/cameras`检测到C922；打开session后执行640×480检测返回HTTP 200，并正常关闭session。问题恢复。

## CASE4-ISS-20261123-05：实时识别页面高负载卡顿

- 状态：`resolved`；级别`major`；影响20T实时页面响应。
- 症状：实时识别页面突然严重卡住，但`/api/health`仍约82ms返回，说明服务没有死锁。
- 现场证据：服务PID`3623`瞬时CPU约`93–94%`，摄像头640×480/MJPG正常，NPU内存约5GiB。日志累计11584次检测和232次识别请求。
- 根因：两个先前截图失败的Chrome无头进程残留，持续打开实时页并轮询；同时实时检测每60ms触发、CCNet每600ms触发，叠加后占满服务CPU。
- 首次修复：终止两个无头Chrome进程树；实时检测轮询改为每次请求完成后等待250ms；CCNet刷新改为最多每1000ms一次，且保持串行。
- 二次复测：页面仍每5秒执行4次检测和4次识别，服务瞬时CPU再次达到约93%。说明每秒一次完整CCNet对当前20T教程链路仍过重。
- 最终修复：检测轮询进一步调整为500ms；完整CCNet识别调整为最多每3000ms一次。检测框仍保持较高刷新率，姓名和分数低频更新。
- 回归：部署新bundle并重启服务为PID`7504`；无浏览器页面时服务CPU约1%，HTTP health为200，C922正常枚举。用户刷新后应只保留一个实时标签页。

## CASE4-ISS-20261127-03：前端模型矩阵不完整

- 状态：`resolved`；级别`critical`；影响测试程序全部模型审核和选择。
- 症状：`candidate_manifest.json`有31项，但`/api/candidates`只返回6项运行时ID；前端丢弃归档ID。13个检测器只渲染`available=true`的条目，9项异构候选没有执行入口。
- 判定层级：`UI / API contract`。
- 根因：后端库存以生产运行时允许列表代替完整审计清单；前端归一化只保留`items`；不可用项被选择器过滤。
- 修复：新增`GET /api/model-inventory`合并生产模型、检测器、31项候选和9项运行时候选；前端增加完整模型测试矩阵、筛选、产物状态和禁用原因。新增仅`manual_test`开放的`POST /api/test/candidate-runs`。生产兼容接口继续返回HTTP 409。
- 修复后矩阵：生产/人工掌纹特征模型6项、letterbox检测器7项、候选中17项独立记录、候选运行时9项；按ID去重后共39项。
- 回归：ATC结束并停止并发负载后，9/9异构候选顺序通过真实NPU执行，HTTP均为200；输出shape覆盖分类、ROI theta、双512维pair、512维embedding、500类静脉和2类掌心/拒绝合同。7/7 letterbox检测器完成OM加载和推理smoke。
- 板端回归：`198 passed, 2 deselected`；前端`30 passed`。
- 剩余边界：无OM、CPU-only、SDK和来源/许可不完整的模型只显示清单状态，不执行HTTP推理或CPU回退。运行时smoke不代表任务精度。

## CASE4-ISS-20261127-04：候选OM放置在资产根却显示缺失

- 状态：`resolved`；级别`high`。
- 症状：6个8T候选OM已经放入`PALMPRINT_MODEL_ASSET_ROOT/models/om/`，模型库存仍报告`candidate OM is missing`。
- 板端证据：错误路径指向发行目录下的`models/om/`，而不是外部资产根。
- 判定层级：`model-load / path contract`。
- 根因：`candidate_asset_status()`和`verify_candidate_asset()`使用`ROOT`解析OM路径。
- 修复：改用`MODEL_ASSET_ROOT`，并增加按当前板卡tier选择`artifact_variants`；验证和执行使用同一个已选制品描述，每个候选仍校验文件存在性、字节数和完整SHA-256。
- 回归：6个历史候选和3个重新ATC的掌心/拒绝候选在库存中均为8T可用；9/9通过真实NPU测试，运行器按顺序释放，没有设备复位。

## CASE4-ISS-20261127-05：direct-stretch检测器删除

- 状态：`resolved`；级别`high`。
- 背景：人工对比显示direct-stretch检测器效果不如letterbox版本，因此不再保留、转换或展示direct-stretch模型。
- 处理：删除5个direct-stretch候选的ONNX、OM、板端转换输入、日志、已生成OM和摘要；`detector_manifest.json`只保留7个letterbox检测器。
- 验证：仓库JSON中不再存在`picodet-direct_stretch`条目；8T资产根统计`direct_oms=0`，`/api/model-inventory`中direct-stretch行数为0；7个letterbox全部完成8T ATC和NPU smoke。外部模型归档中的10份direct-stretch ONNX副本也已删除，权重文件剩余0。
- 剩余边界：历史报告和问题记录中的名称作为历史证据保留，但不会被运行时、前端模型矩阵或后续转换脚本读取。

## CASE4-ISS-20261127-06：检测到手掌但实时页不显示人员

- 状态：`resolved`；级别`high`。
- 环境：Ascend310B4 / 8T，CCNet `mixed_fp16`，PicoDet-M416，UGREEN `/dev/video0`。
- 症状：实时画面稳定检测到手掌，模板库含3个掌纹模板，但结果只显示候选或未显示人员。
- 板端证据：保存的识别快照中，最高候选为`P-000121:left`，余弦分数`0.5581`；其他候选为`P-000121:right` `0.5143`、`P-000074:left` `0.4901`。后端因缺少本机可见光校准记录返回`outcome=candidates_only`、`accepted=null`，前端因此不判定身份通过。
- 判定层级：`calibration / API contract / UI`。模型推理、模板搜索和手掌检测均成功。
- 根因：页面阈值虽然可调，但校准记录不存在时后端固定使用候选模式，页面阈值没有进入身份判定。
- 修复：`manual_test` profile在没有正式校准时使用明确的人工阈值模式，默认阈值`0.55`；返回值标记`calibration.mode=manual_threshold`，页面显示“人工阈值匹配”和“不能替代本机正式校准”警告。`production` profile继续保持fail-closed，不启用人工阈值。
- 回归：使用保存的匿名ROI重新执行CCNet，返回`accepted=true`、`outcome=matched`、`P-000121:left`、分数`0.5581`、阈值`0.5500`。板端回归`198 passed, 2 deselected`，前端`30 passed`。
- 剩余边界：0.55是基于当前两名测试人员和三枚模板的人工测试默认值，不是正式EER校准。增加人员、摄像头或ROI管线后应重新评估阈值。

## CASE4-ISS-20261127-07：实时识别频繁提示ROI不及格

- 状态：`resolved`；级别`high`。
- 症状：手掌框稳定出现，但多次识别提示`图像清晰度不足`。
- 板端证据：18:28:25一帧的ROI清晰度为`38.4`、亮度`120.4`、对比度`29.7`、过曝/欠曝比例均为0，被旧的清晰度下限`40.0`拒绝。该帧绕过质量门后与`P-000121:right`的分数为`0.7035`，远高于人工阈值`0.55`。
- 判定层级：`ROI quality gate`。不是检测器、模板或CCNet推理失败。
- 根因：清晰度下限对当前UGREEN摄像头和拍照姿态过于严格；阈值40与38.4只差1.6，但已经丢弃了可用掌纹帧。
- 修复：`MIN_SHARPNESS`从`40.0`调整为`30.0`；保留亮度、过曝比例和人工匹配阈值门禁。实时结果摘要增加ROI清晰度数值，便于判断。
- 回归：原被拒绝帧通过ROI门，`roi_ok=true`；CCNet输出`accepted=true`、`P-000121:right`、分数`0.7035`。板端Python回归`198 passed, 2 deselected`，前端`30 passed`。
- 剩余边界：严重运动模糊、过暗、过曝或手掌区域错误的帧仍会被拒绝；建议手掌稳定停留约1秒再等待识别刷新。

## CASE4-ISS-20261127-08：手背被检测并匹配为人员

- 状态：`resolved`；级别`high`。
- 症状：画面中显示手背，单类别检测器仍返回手掌框，随后CCNet把ROI匹配到已注册人员。
- 判定层级：`model routing / missing palm-side gate`。
- 根因：PicoDet是单类别“palm box”检测器，只学习框位置，不区分掌心与手背；此前检测框通过质量和注册模板后直接进入CCNet，没有独立的掌心/拒绝分类阶段。
- 修复：在`manual_test`识别路径中，ROI质量检查之后、CCNet embedding之前调用8T `palm_reject_efficientnet_b0`。有效掌心阈值取模型阈值`0.1597617268562317`与测试安全下限`0.20`中的较大值；低于门禁时返回`outcome=not_palm`，不查询模板。门禁通过后，最终融合分为`0.8×CCNet身份分 + 0.2×掌心概率`，并要求融合分达到人工阈值`0.60`。
- 板端证据：手背类帧掌心概率`0.0950`返回`outcome=not_palm`；另一个曾误匹配的边界帧掌心概率`0.3826`、CCNet分数`0.5717`，在`0.60`阈值下改为`below_threshold`且`accepted=false`；真实掌心帧身份分`0.7883`、掌心概率`0.2666`，融合分`0.6839`，仍匹配`P-000167:left`。
- 页面语义：检测框出现时不再直接写“已检测到手掌”，而是显示“检测到手部区域，正在判断掌心/手背”；门禁拒绝后显示“检测到手背或非掌心，未执行身份识别”。识别配置提供EfficientNet-B0、LCNet-100和NanoDet ShuffleNetV2三个掌心分类器选择，所选分类器参与下一次识别。
- 选择验证：同一掌心ROI下EfficientNet-B0掌心概率`0.2666`、融合分`0.6839`并匹配；LCNet-100掌心概率`0.0306`、NanoDet ShuffleNetV2掌心概率`0.0899`，均被硬门禁拒绝。说明选择器改变实际推理路径，不是只改显示。
- 板端回归：Python`200 passed, 2 deselected`；前端`31 passed`。
- 剩余验证：连续摄像头手背视频的逐帧假阳性率仍应由操作者人工统计；单帧ROI功能和识别路由已通过。
- 剩余边界：模型阈值来自已有掌心/拒绝验证集；应在当前C922摄像头、当前光照和实际用户姿态上补测后调整。

## CASE4-ISS-20261129-01：重注册人员不存在

- 状态：`resolved`；级别`major`。
- 环境：`192.168.1.138`，Ascend310B4 / 8T，C922，CCNet。
- 症状：注册页的“登记对象”保留了旧模板ID，点击开始采集后API返回HTTP404和“待重注册的掌纹模板不存在”。
- 板端证据：模板指针指向`generation 6`，但该generation的`palm_count=0`；`/api/templates`返回0条，健康接口的`store_count=1`只表示存在current pointer文件。
- 判定层级：`UI state / template store`。
- 根因：目标模板已被删除或模板generation被清空，页面未重新获取模板清单，仍使用缓存的`reenroll_palm_id`。
- 修复：开始采集前在需要重注册时强制刷新`/api/templates`；若目标ID不存在，自动清空人员编号、显示名和`reenroll_palm_id`，将“登记对象”切回“新人员”，并提示重新开始。API仍保留404作为最终一致性保护。
- 回归：前端测试`31 passed`，构建和静态bundle校验通过；当前bundle `index-CXZMpw_H.js`已部署到`192.168.1.138`。
- 剩余边界：已删除模板不能从空generation恢复；用户需要按新人员重新注册，或在仍有模板时使用“登记同一人另一只掌”。
