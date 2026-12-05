> 旧版综合文档快照：仅供溯源，不作为操作指南。按功能查阅[工程文档索引](../../00-document-index.md)。

# 06 - 可见光自动注册与阈值校准

## ROI、人员与左右掌合同

当前全帧识别先用手掌检测器定位，再用RGB检测框执行掌心/拒绝分类和灰度ROI处理。运行管线标识为`nanodet_palm_bbox_v1`，不再以`contour_valley_v1`或旧固定采集框作为当前合同。`/api/cameras/{device}/roi-guide`旧固定框接口已停用，返回410。

检测器单类别`palm`不判断左右手；UI提供独立左掌/右掌选项，侧别由操作者登记，不能声称来自模型分类。新模板以`person_id:left`、`person_id:right`区分同一人的两掌，不使用通用`person_id:palm`作为新注册指南。namespace为`<model_id>__npu__mixed_fp16`，仅比较当前模型和兼容ROI/摄像头合同的模板；旧管线或未标注模板需审核并重新采集，不自动迁移成合格模板。

CCNet特征2048维，五个人工测试CompNet为512维，不能混用。8T和20T分别保留模板、校准和验收证据；可见光与NIR输入合同也不能互换。

## 每掌五样本注册

开始前确认目标板使用conda `ascend`、Python 3.9.25、`PYTHONNOUSERSITE=1`且同shell加载CANN。摄像头/NPU采集只在目标板执行，控制器不能替代硬件验证。服务没有HTTP身份认证，只在受信隔离网络使用；模板和图像为明文私有数据，不进Git、公开截图或模型发布包。

1. 选择已通过运行合同和OM完整性检查的模型、检测器与摄像头，核对实际分辨率、物理ID及光谱。
2. 新人员由服务分配`P-000001`格式编号，可填写显示名；选择本次左掌或右掌。编号不会因取消会话复用。
3. 自助模式倒计时3秒后独占摄像头，自动选满5张合格样本再保存；管理员模式同样采集5张，可删除单张ROI并补采，凑满5张才确认。
4. 当前ROI、清晰度、曝光、位置、角度和尺度需通过检查；稳定约400ms且入选间隔至少0.8秒。默认拒绝帧不落盘。
5. 完成一掌后可继续登记同一人另一掌，两掌各5张、各自模板。覆盖注册只替换同模型、同人员、同侧掌记录，成功后清理旧关联采集图像。

等待合格手掌超过20秒、持续不稳定超过30秒、摄像头异常或取消未完成会话时，应结束会话并释放设备、清理未提交入选图像。已完成模板不由取消会话删除，应在模板管理逐掌确认删除；关联注册原图、ROI、元数据和采集索引也会被清理，另一掌不受影响。

连续预览和拒绝帧默认不保存；主动识别归档与显式开启的有界检测调试采集有独立保留边界。不要用递归删除整个`data/`的方法清理模板。

## 未校准的生产与人工测试

`production`无匹配且`approved=true`的本机校准时返回`candidates_only`、Top-K和分数，不据此宣布身份通过。空模板库返回`no_templates`，ROI拒绝或掌心门拒绝应按各自outcome解释，不能合并成“分数未达标”。上传图没有实际摄像头来源合同，不能冒充完成了本机摄像头校准。

`manual_test`在无校准时允许按测试阈值返回`matched`或`below_threshold`，必须保留“仅供测试、尚未完成本机校准”的含义。默认身份阈值0.60，显式请求不得低于0.50；掌心门安全下限0.15，身份检索要求掌心概率至少0.35。掌心分类概率和embedding相似度是不同量，不得互作阈值。匹配校准存在时，运行时使用其推荐阈值，不能把人工默认值称为校准结果。

## 私有校准数据协议

校准至少需要20个独立掌身份，例如10人各左右掌；每掌至少5张注册特征、10张探测特征，探测须来自两次独立采集。不同人或同一人不同掌均为非匹配对。工具检查数量和向量，但不会独立核实“两次采集”、身份真实性、样本泄漏或采集质量，操作者必须另存协议记录。

目标板以当前模型、ROI、摄像头合同编码后生成私有JSON。以下仅示意字段，不是可执行数据集；真实CCNet向量须有2048项，CompNet须有512项且有限、非零、维数一致：

```json
{"records":[{"palm_id":"P-000001:left","role":"enroll","embedding":[0.1]},{"palm_id":"P-000001:left","role":"probe","embedding":[0.1]}]}
```

将真实清单放到本档发行目录的私有`data/calibration/`或经确认的受控私有位置，不提交原图、特征或原始校准报告到Git。提取特征时应记录模型revision、OM哈希、采集会话、人员/侧掌、物理摄像头、实际尺寸、光谱和ROI合同。

## 摄像头来源与离线命令

`--camera-physical-id`取自当前`GET /api/cameras`对应设备的`camera_physical_id`（或同值`physical_id`），并与实际打开/帧响应的物理ID核对。帧响应头为`X-Camera-Physical-Id`，实际尺寸为`X-Capture-Resolution`。不能随意填摄像头昵称、IP、`unknown`或把`/dev/videoN`当成永久身份；若发现层只能返回节点路径，应记录这一降级并在换口/热插拔后重新核对。

下面是目标板已激活conda/CANN、cwd为核验发行根且`PALMPRINT_ROOT`已设置时的离线分析命令。先将`<actual-physical-id>`和分辨率替换成当前采集合同，并确认各绝对路径；占位符不得直接执行。

```bash
python -m tools.offline.calibrate_visible_light \
  --embeddings "$PALMPRINT_ROOT/data/calibration/visible-light-embeddings.json" \
  --output "$PALMPRINT_ROOT/data/calibration/visible_light.json" \
  --model-id ccnet \
  --camera-resolution 1280x720 \
  --camera-physical-id '<actual-physical-id>' \
  --spectrum visible \
  --om "${PALMPRINT_MODEL_ASSET_ROOT:-$PALMPRINT_ROOT}/models/om/palm_ccnet_mixed_fp16.om"
```

这里的CCNet路径来自当前registry。外部资产根是含`models/`的根目录，不是OM目录；其他模型必须取其manifest实际OM路径，不能只替换`--model-id`沿用CCNet文件。

`--roi-config`接受JSON对象；不传时报告写`null`。必须与当前识别路径的实际`roi_config`严格一致，不为沿用旧文档而填入固定框配置。当前检测框路径不要求恢复旧固定框校准；更换检测器/ROI合同后需重新核验输入来源与校准适用性。

## 批准标志与运行时校验

工具仅离线分析已有特征，输出EER、FAR/FRR、Top-1、分数分布、推荐阈值、OM字节数/SHA-256及输入清单哈希，不执行摄像头或ACL验收。首次不加`--approve`便于审查；审核协议与证据后才可用同一来源重跑并加`--approve`。该参数只写`approved=true`，不是独立审批系统，也不代表准确率、安全性、模型生产准入或硬件验收已经通过。

运行时还会逐项比较模型ID、NPU精度、ROI管线、实际摄像头分辨率、物理ID、光谱、ROI配置和OM SHA-256，并要求推荐阈值合法。任一不匹配则不使用该记录，生产仍为候选检索；模型或摄像头合同变化需重新校准。当前校准文件并不证明跨摄像头、跨档位、跨域有效。

## 证据与发布边界

按档位分别记录真实ROI成功率/拒绝原因、几何漂移、单帧耗时和端到端身份误判/漏判，不以离线校准或一次命中替代这些证据。本次文档更新没有执行新硬件操作或测量。

当前release manifest仍为`manual_review_required`且无`git_revision`，不能把当前offline/debug包或`--approve`输出说成发布已通过。正式发布另需公开GitHub固定commit、Hugging Face固定revision及来源/许可/哈希核验，再完成[设备验收](02-device-deployment-and-acceptance-report.md)和[发布门禁](04-release-checklist.md)。
