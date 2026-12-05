> 旧版综合文档快照：仅供溯源，不作为操作指南。按功能查阅[工程文档索引](../../00-document-index.md)。

# 04 - 发布与人工测试清单

## 当前状态

当前`release_manifest.json`声明`manual_review_required`、`git_revision=null`，源码归档仍为`pending`。资产恢复或离线预检不能证明当前版本发布通过。以下勾选项须由对应证据支持，本文不预先勾选任何本轮未执行的测试。

正式识别为NPU `mixed_fp16`，生产模型为CCNet。`manual_test`可额外开放通过合同和OM检查的五个CompNet，以及独立候选测试入口；它们不因此成为生产模型。服务没有HTTP身份认证，只允许受信隔离网络，不能直接公开到互联网。

## 固定来源与资产门

- [ ] 从公开GitHub固定commit获取源码，记录URL、commit、干净状态及源码归档哈希。
- [ ] 从Hugging Face固定revision获取模型，板端默认`HF_ENDPOINT=https://hf-mirror.com`；逐文件核验字节数、SHA-256和许可证。
- [ ] 来源不完整或再分发待审时保持阻断，不把本地`scp`/`rsync`调试复制写成发布复现。
- [ ] offline-bundle明确标记来源、revision缺失项、文件哈希与许可，不声称固定来源发布已完成。
- [ ] 核对registry、candidate/detector/OM/release manifest与当前源码；资产存在不自动晋升准入。
- [ ] CCNet维数2048，五个CompNet维数512，均核对其独立预处理合同。
- [ ] 运行时OM路径、字节数和SHA-256有效；不把ONNX/checkpoint作为OM-only运行的强制部署文件。
- [ ] `PALMPRINT_MODEL_ASSET_ROOT`指向本档位资产根或有意采用发行目录，根下`models/`布局正确。

## 本地与板端检查边界

在源码包`samples/case4`运行本地检查；以下测试不是板端验收结论：

```bash
python -m compileall -q app.py palmprint_workbench tools
python -m pytest -ra tests
cd frontend
npm ci
npm test
npm run build
cd ..
python -m tools.board.verify_frontend_assets --dist frontend/dist --strict
```

缺本地依赖要记录环境限制，不在控制器执行PyACL、ATC、`npu-smi`、OM推理或摄像头测试。完整资产校验应在具有相应受控资产的环境执行，不能以文件缺失伪造通过。

- [ ] 本地测试、前端构建和bundle校验有可追溯记录。
- [ ] 所有板端服务、测试和模型工具使用conda `ascend`、Python 3.9.25、`PYTHONNOUSERSITE=1`，同一shell加载CANN。
- [ ] 8T与20T分别记录软件组合、模型、模板、校准、任务质量、性能及硬件证据，不继承另一档结论。
- [ ] 按[设备部署与验收](02-device-deployment-and-acceptance-report.md)从已核验绝对发行目录手动启动，不移动运行中服务，不使用同步删除。
- [ ] 数据、模板、图像、报告、模型二进制和秘密配置未混入源码/Git/HF上传包。

## 服务与接口门

- [ ] health、bootstrap、静态首页及其bundle正确；readiness与真实NPU请求分别验证。
- [ ] `production`只列准入CCNet，拒绝CPU、EDCC、origin及未准入识别模型。
- [ ] `manual_test`五个CompNet保留`manual_test_pending=true`，缺资产或合同不符时不可用。
- [ ] `production`没有匹配且已批准的本机校准时返回`candidates_only`，不作身份通过承诺。
- [ ] `manual_test`默认身份阈值0.60，显式值低于0.50被拒绝；掌心门安全下限0.15、身份检索门0.35与embedding阈值明确区分。
- [ ] `GET /api/candidate-runtimes`按实际资产返回可用状态，不把候选数量或列表状态等同已通过。
- [ ] 旧`POST /api/candidate-runs`返回409且不执行；新`POST /api/test/candidate-runs`在`manual_test`受控执行，在`production`拒绝。
- [ ] 候选使用自己的单输入、双输入、分类、ROI或NIR合同，不污染生产registry及模板namespace。

## 注册、图像保留与删除

逐个可用embedding模型、逐掌执行并记录：

- [ ] UI选择左掌/右掌，分别保存`person_id:left/right`，每掌自动采集5张合格样本。
- [ ] namespace为`<model_id>__npu__mixed_fp16`，ROI管线为`nanodet_palm_bbox_v1`；不同模型和旧管线模板不混用。
- [ ] 管理员删除单张ROI后补采至5张才确认，自助流程自动保存。
- [ ] 同合同识别记录候选、分数、outcome、HTTP和耗时，不预设必须命中。
- [ ] 删除本次测试的一掌后，该掌模板及关联注册原图、ROI、元数据和采集索引均被清理，另一掌不受影响。
- [ ] 重启后复核剩余模板与数据状态，确认取消未完成会话不会删除已完成模板。

当前模板为发行目录`data/templates/`内明文`PWST1`；`data/captures/`保存入选注册图像和用户主动识别归档。连续预览、自动注册拒绝帧默认不落盘，显式开启的有界检测调试采集属于`reports/debug/detector/`。删除模板会删除关联注册图像，不是“删除模板保留所有图片”。独立识别归档和调试报告有各自保留边界，不能由删除一掌推断全部已清除。

不提供`rm -rf`清理示例。优先在UI逐掌确认删除并核对关联采集索引；任何额外清理须先停止有关写入，逐项确认绝对路径、归属、保留义务及备份/回滚，不对`data/`、模型或报告执行宽泛删除。当前明文存储与无认证服务仍需单独隐私和部署安全审查。

## 摄像头、布局与校准

- [ ] 在1280×720、1024×768、375×812检查页面，无按钮重叠、长文本越界或伪造模型状态。
- [ ] 摄像头物理ID、模态、光谱、实际分辨率/格式与响应一致，串行预览并记录计划100帧检查的实测值。
- [ ] 关闭、释放、再次打开、分辨率切换、旧会话隔离及热插拔恢复有实际记录。
- [ ] 使用检测框ROI，不沿用已停用的固定框校准接口或`contour_valley_v1`结论。
- [ ] 校准按[可见光注册与校准](06-visible-light-enrollment-and-calibration.md)绑定本机摄像头、实际分辨率、光谱、ROI配置、模型和OM哈希。
- [ ] `--approve`仅为离线工具写入标志，独立完成数据协议、真实摄像头、错误拒绝和端到端验收。
- [ ] 截图只用合成ROI与匿名模板，图片哈希、应用版本、viewport和隐私说明可核验。

## 分层证据与最终判定

- [ ] 分别记录资产、ONNX合同、ATC、ACL加载/生命周期、数值一致性、任务质量、性能、UI/API及硬件验收，不以smoke代替准确率。
- [ ] 需要的生命周期、资源回落、温度/功耗及故障诊断均在对应目标板执行；报告保留板端，不编造新测量。
- [ ] ACL错误、退出139、reset、资源残留、SHA不符和摄像头释放失败已停止并登记[测试问题台账](../../05-troubleshooting.md)；`Health: Alarm`只作诊断字段。
- [ ] 回滚只停止确认过的PID，保留资产及证据，切换已核验版本后复查API、首页和真实请求。
- [ ] 人工确认当前界面和操作流程后，才从最终固定commit重新生成release manifest与归档，并复跑固定来源验收。

在上述实测与来源门完成前，保持`manual_review_required`，不得将当前offline/debug版本称为正式发布通过。
