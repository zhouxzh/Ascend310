> 旧版综合文档快照：仅供溯源，不作为操作指南。按功能查阅[工程文档索引](../../00-document-index.md)。

# 01 - 模型评测与部署门禁

## 当前运行范围

本指南以当前工作树代码和manifest为准，描述待执行的验证流程，不是发布通过报告。`release_manifest.json`的状态为`manual_review_required`，`git_revision=null`，源码归档仍为`pending`；当前离线调试包不能作为固定提交的发布复现证据。

运行入口为`python -m palmprint_workbench.api`。生产识别仅使用NPU `mixed_fp16`，不回退CPU、EDCC或origin。`production`只列出正式准入的CCNet；`manual_test`在合同和OM资产检查通过后，可额外选择五个CompNet，且必须保留`manual_test_pending=true`。人工测试可运行不等于生产准入。

## 特征合同与资产检查

| 模型ID | 输入 | 输出维数 | 运行范围 |
| --- | --- | --- | --- |
| ccnet | `[1,1,128,128]`灰度、`zero_one` | 2048 | production/manual_test |
| compnet_tongji_600 | `[1,1,128,128]`灰度、候选声明的预处理 | 512 | manual_test |
| compnet_iitd_460 | 同上 | 512 | manual_test |
| compnet_rest_358 | 同上 | 512 | manual_test |
| compnet_xjtu_flash_200 | 同上 | 512 | manual_test |
| compnet_xjtu_natural_200 | 同上 | 512 | manual_test |

特征相似度使用cosine，模板命名空间固定为`<model_id>__npu__mixed_fp16`。不同模型的特征不能混用。

运行时核验模型合同、允许列表、资产状态及实际mixed-FP16 OM的字节数和SHA-256，不强制在板端保留ONNX或checkpoint。ONNX/checkpoint属于离线来源、导出和数值比较证据，不能把OM-only运行门禁误写为三类文件都必须存在。OM文件存在或哈希匹配，也不等于ACL、准确率、性能门已经通过。

默认模型根为`PALMPRINT_ROOT`；设置`PALMPRINT_MODEL_ASSET_ROOT`时，registry和模型文件从该外部根的`models/`读取。CCNet实际相对路径为`models/om/palm_ccnet_mixed_fp16.om`，不能写成`ccnet_mixed_fp16.om`。外部根必须指向已经核验且按8T/20T隔离的受控资产包，不能指向单个`models/om`目录。

## 识别决策与注册协议

当前全帧ROI管线标识为`nanodet_palm_bbox_v1`，先定位手掌，再检查ROI和掌心/拒绝分类器。检测器的单类别`palm`不提供左右手分类；UI由操作者选择左掌或右掌，分别保存`person_id:left`、`person_id:right`，每掌自动采集5张合格样本。

`production`没有匹配且已批准的本机校准时，只返回`candidates_only`，不能把候选分数显示为身份通过。`manual_test`使用默认身份阈值0.60，显式阈值不得低于0.50；这是功能测试策略，不是校准准确率结论。掌心门安全下限为0.15，进入身份检索还要求掌心概率达到0.35；两者不同于embedding相似度阈值。ROI拒绝、非掌心、不确定掌心和空模板库均应按各自outcome解释。

## 人工测试步骤

目标板统一使用conda `ascend`、Python 3.9.25、`PYTHONNOUSERSITE=1`，在同一shell加载CANN。服务只允许受信网络访问，当前HTTP没有身份认证，不能直接暴露公网。手动启动和逐掌验收见[设备部署与验收](02-device-deployment-and-acceptance-report.md)。

1. 核对目标SoC、档位、模型ID、profile、OM路径与SHA-256；检查health、bootstrap和静态页面。
2. 在`manual_test`逐模型注册左掌和右掌，每掌5张；核对namespace、侧别、样本数和当前ROI管线。
3. 使用同模型、同摄像头合同识别，记录候选、分数、outcome、HTTP状态和耗时，不预写“必定命中”。
4. 删除本次测试掌模板，确认关联注册图像和索引同步移除；重启后复核剩余数据。
5. 保存按档位分开的脱敏记录，失败登记到[测试问题台账](../../05-troubleshooting.md)。本指南不执行硬件操作或新增测量。

## 非识别候选的独立测试

`GET /api/candidates`和`GET /api/candidate-runtimes`用于查看候选及资产状态。旧`POST /api/candidate-runs`固定返回409，不执行模型；当前`manual_test`专用`POST /api/test/candidate-runs`可执行受控候选测试，`production`不开放此能力。不能概括为“所有HTTP候选接口都返回409”。

分类器、双输入网络、ROI网络和掌静脉候选使用各自输入输出合同及适用指标，不强塞入掌纹embedding识别接口。候选测试不会写入生产registry或成为生产模板模型。EDCC和CPU基线留在离线工具，不成为HTTP回退。

完整候选编排可在完成环境与输入审核后使用：

```bash
# cwd：已核验源码包的 samples/case4，conda ascend / Python 3.9.25
python -m tools.offline.candidate_campaign inventory --all
python -m tools.offline.candidate_campaign local --all
python -m tools.offline.candidate_campaign report --all
```

这些命令的静态或报告输出不能证明板端运行。ATC、ACL、生命周期、摄像头和NPU诊断只能在目标板执行；8T与20T分别记录，互不继承。

## 发布来源与证据层级

可复现发布必须从公开GitHub固定commit取得源码，并从Hugging Face固定revision取得模型，板端默认使用`HF_ENDPOINT=https://hf-mirror.com`。记录仓库、commit、模型repo/revision、许可证、文件字节数及SHA-256；来源信息不齐或再分发未批准时停止发布。`scp`/`rsync`仅属于明确标注的offline/debug例外，不能替代公开来源复现。

分别完成资产完整性、ONNX合同、ATC转换、ACL加载与生命周期、数值一致性、任务质量、性能、UI/API和硬件验收。历史smoke只对原硬件/软件/模型/输入组合有效，不能用来给当前工作树签发发布结论。`Health: Alarm`只作诊断字段；实际ACL异常、退出139、设备reset或资源残留须停止该项测试、保留证据并定位，不通过升级或CPU回退掩盖。

发布门禁见[发布检查表](04-release-checklist.md)，阈值工具及其限制见[可见光注册与校准](06-visible-light-enrollment-and-calibration.md)。
