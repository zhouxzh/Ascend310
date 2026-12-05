# 注册、模板与阈值校准

## 掌身份与模板兼容性

检测器的`palm`类别只定位手部，不判断左右掌。注册页由操作者选择左掌或右掌，同一人员保存为`person_id:left`和`person_id:right`。人员编号由服务递增分配，取消不会复用编号；显示名不是身份主键。API保留通用`palm`槽位用于兼容，不能把它与UI左右掌登记混为一谈。

模板命名空间严格为`<model_id>__npu__mixed_fp16`。模型、ROI管线、摄像头物理ID、模态、光谱与ROI配置决定兼容范围。全帧识别使用`nanodet_palm_bbox_v1`；旧轮廓和固定框模板不能直接视为兼容模板。模型维数与来源见[模型、数据与训练](07-models-data-and-training.md)。

## 自动注册

先按[部署配置](02-deployment-and-configuration.md)启动服务，并按[摄像头流程](04-camera-and-live-analysis.md)确认实际输入合同。

1. 选择可用的身份模型、手掌检测器和摄像头，创建新人员，选择本次掌侧。
2. 开始自动采集。自助模式倒计时3秒，摄像头由注册会话独占；管理员辅助模式允许审阅入选ROI。
3. 每帧检测后生成灰度身份ROI，检查清晰度、亮度、曝光和几何稳定性。稳定约400ms、入选间隔至少0.8秒，排除近重复ROI；不要把识别路径的掌心门推断为注册阶段已逐帧调用的分类器。
4. 每掌恰好5张合格样本才能保存。自助模式自动提交，辅助模式审阅后确认；删除单张后需补采至5张。
5. 查询模板记录，核对人员、掌侧、模型及样本数。登记另一只掌时沿用同一人员，不能创建第二个人员后当作同人左右掌。

等待首个合格画面超过20秒或持续没有新合格样本约30秒时结束采集。取消、失败或未完成会话过期应释放设备并清理未提交采集。完成会话不能取消；删除已注册掌需走模板管理。

## 更新与删除

重注册先核对模板仍存在；替换只影响同模型、同人员、同掌侧和相应ROI管线。新模板原子提交后才清理旧关联图像。不同模型必须单独注册，不能复制embedding或直接重用阈值。

辅助上传在图像处理结束后复核会话是否仍存在、阶段是否允许、样本容量是否足够；取消后返回的上传不得复活会话。前端离页会回收迟到注册会话。接口与失败状态见[API合同](03-api-contracts.md)，故障回归见[问题台账](05-troubleshooting.md)。

删除掌模板会删除关联注册原图、ROI、元数据与索引；清理失败不能理解为删除全部完成。独立识别图和手工保存报告不因删除某掌而必然清除，处理规则见[数据安全与保留](10-data-security-and-retention.md)。

## 识别判定与阈值

| 判定量 | 当前规则 | 解释 |
| --- | --- | --- |
| 掌心分类标签 | `palm_gate_threshold`；页面初始值取所选分类器的清单阈值，操作者可显式修改 | 默认EfficientNet模型阈值约`0.15976`；请求响应同时给出`threshold_source` |
| 身份检索前掌心门 | 不设隐藏的第二层概率门；掌心分类通过后直接进入ROI与身份检索 | 低于显式掌心阈值返回`not_palm`，不生成身份ROI或查询模板 |
| 身份相似度阈值 | 请求可为`null`或`[0,1]`内的显式值；显式值来源为`request`且标记为未校准 | 不能因某个低阈值碰巧接受测试图就宣称质量通过 |
| 阈值缺省来源 | 优先使用与模型、ROI、摄像头、光谱和OM哈希匹配的运行时校准；否则使用模型清单值或教学默认`0.60` | 响应同时给出`value`、`source`、`calibrated`，前端不得自行补零 |
| 本机批准校准 | 匹配来源合同后使用推荐阈值 | 不能跨模型、光谱或摄像头移用，也不构成生产安全认证 |

识别请求的`use_palm_gate`显式控制掌心/拒绝分类器：为`true`时执行所选分类器和页面中的`palm_gate_threshold`，为`false`时才跳过掌心判断。该开关只影响识别路径，注册算法保持原流程，注册阶段不运行掌心分类。缺少或低于预期的阈值不会被前端静默改写为零；若操作者显式使用低掌心阈值，分类通过率和误接受风险都会上升，响应仍明确标记掌心阈值来源。当前身份检索结果不提供`candidates_only`回退；有模板时是`matched`或`below_threshold`，无模板、非掌心或ROI失败分别返回`no_templates`、`not_palm`和`roi_rejected`。上传图缺少实际相机来源，不可冒充本机摄像头校准。

## 校准数据协议

至少20个独立掌身份，例如10人各左右掌；每掌至少5张注册特征、10张来自两次独立采集的探测特征。不同人员或同人不同掌作为非匹配对。训练、调阈值的验证集和最终测试集应分离，固定回归测试图不得用于注册或反复调阈值。

私有JSON格式如下，仅示意字段，不是满足样本数和特征维数的可执行校准集：

```json
{"records":[{"palm_id":"P-000001:left","role":"enroll","embedding":[0.1]},{"palm_id":"P-000001:left","role":"probe","embedding":[0.1]}]}
```

特征须有限、非零、维数一致。记录模型revision、OM哈希、采集会话、人员及掌侧、相机物理ID、实际尺寸、光谱和ROI合同。工具检查数量与向量，不验证人员真实性、采集独立性、泄漏或质量，须由数据协议审核补足。

## 生成校准记录

在目标板`ascend`环境、加载CANN后，从发行根执行。先确认`PALMPRINT_ROOT`、外部资产根和各写入路径，再将占位相机ID、实际OM路径及尺寸替换为本次合同。

```bash
export PALMPRINT_OM="<verified-asset-root>/models/om/ccnet_${TIER}_cann8.0_mixed_fp16.om"
python -m palmprint_tools.offline.calibrate_visible_light \
  --embeddings "$PALMPRINT_ROOT/data/calibration/visible-light-embeddings.json" \
  --output "$PALMPRINT_ROOT/data/calibration/visible_light.json" \
  --model-id ccnet \
  --camera-resolution 1280x720 \
  --camera-physical-id '<actual-physical-id>' \
  --spectrum visible \
  --om "$PALMPRINT_OM"
```

物理ID取自`GET /api/cameras`的`camera_physical_id`或`physical_id`，并核对帧响应`X-Camera-Physical-Id`与`X-Capture-Resolution`。不能随意填写昵称、IP或`unknown`。发现层降级使用设备节点时，换口和热插拔必须重新核对。其他模型从其manifest取实际OM，不能只换模型ID而沿用CCNet文件。

`--roi-config`为JSON对象，不传时写`null`，必须匹配实际识别路径。检测框流程不恢复旧固定框标定接口。

## 批准与使用条件

首次不加`--approve`，审查数据协议和指标后才以同一来源重新生成批准记录。`--approve`只是写入`approved=true`，不代表独立审批、模型质量通过、安全验收或硬件通过。

运行时还核对模型、NPU精度、ROI管线、相机实际分辨率、物理ID、光谱、ROI配置和OM SHA-256，任一不符就不使用该校准。工具输出EER、FAR/FRR、Top-1和分数分布，不执行摄像头或ACL验收。效果与已知限制集中见[验证与结果分析](08-validation-and-results.md)，发布要求见[发布检查](09-release-checklist.md)。
