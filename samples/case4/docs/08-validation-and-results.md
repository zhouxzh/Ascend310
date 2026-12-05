# 分层验证与结果

## 当前在线板复测

当前在线板的设备、CANN和OM生命周期复测见[板端复测记录](evidence/board-refresh-20261130.md)。8T和20T各对五个CompNet逐模型执行10周期探针，均在第1周期的`acl.rt.set_device`返回`507033`，未进入模型加载或推理；因此本次没有新增任何模型的OM通过结果。20T同时有93% NPU内存和100%大页占用，8T在重启后且较低内存占用下仍复现同错，不能只归因于20T内存。

当前40模型逐项覆盖表仍展示既有历史证据和缺口；本次在线复测不能替代其中任何旧报告，也不能把代表性设备门失败扩展为所有模型失败。设备层恢复后须重新按8T/20T分别执行OM哈希、加载、生命周期、数值和任务门。

2026-12-05部署`case4-teaching-test-20261205`时重新扫描局域网，指定的`192.168.1.105`和`192.168.1.106`均SSH超时；同一对板卡通过MAC和SoC识别为Ascend310B1 / 20T（`c0:74:2b:f8:12:76`，当时`192.168.1.128`）和Ascend310B4 / 8T（`c0:74:2b:fd:f7:4e`，当时`192.168.1.129`）。因此本轮部署和验证使用后两个实际地址，不把旧地址写成在线。两档分别使用独立资产包，旧发行目录、模板和采集数据未删除或覆盖。

本文按验证功能解释既有证据，不把日期作为章节或有效期。`observed-pass`只适用于被测模型、硬件、软件、输入与协议；缺失元组保留unknown，不补作当前版本验收。文中引用的历史`manual_test`是记录时版本的部署标签，当前工作台只接受`test`；该改名不重新解释任何测量结果。模型来源、数据和训练见[模型文档](07-models-data-and-training.md)，原始报告、Hash与归档入口见[证据索引](11-evidence-index.md)。

### 2026-12-05双板教学模式部署

本地Python回归为`97 passed, 156 skipped`，前端为`35 passed`，Vite构建和bundle严格校验通过。20T上以`Ascend310B1`、CANN8.0.0和`allow_mix_precision`重新ATC转换5个CompNet ONNX，5/5生成OM；8T复用逐档资产并重新核验。两档各5个CompNet均完成独立ACL加载、一次执行、有限输出检查和完整释放，5/5通过。该证据只说明ATC和ACL生命周期，不说明数值一致性或识别质量。

两档服务均返回`health=ok`、`WORKBENCH_MODE=test`，`/api/bootstrap`列出`ccnet`和5个CompNet，共6个可运行embedding；`/api/candidates`加载31个候选，`/api/model-inventory`共32项、实际可运行8项。合成ROI请求验证了`use_palm_gate=false`跳过分类、`use_palm_gate=true`执行EfficientNet-B0，以及CompNet Tongji执行后返回`no_templates`；请求身份阈值`0.10`的来源为`request`。掌心阈值`0.20`在掌心概率`0.0885`时返回`not_palm`，改为`0.02`后返回`no_templates`，证明小阈值不再被隐藏下限改写。两档640×480摄像头均成功打开并关闭。

旧模板库已复制进新发行目录，源目录保持不变。20T从`single-palm-audit-fixes-20261123`迁移`PWST1`模板库，SHA-256为`e47c0fa892dee01a63bcae483389cc851dcd38e9d49f9c5c6f91f7dfefc13428`，服务读取1个掌模板/5个样本；8T从`offline-debug-20261116-handed`迁移模板库，SHA-256为`e9331002a6446091b3204332aeba7d34923ed4a8cc01fdb83a73198e8b0f2e18`，服务读取2个掌模板/10个样本。

检测器清单补全为8类。20T在已有7个PicoDet上补做NanoDet ATC；8T在保留CANN8版M416和NanoDet的基础上，对6个缺失PicoDet重新ATC，其中`xs-416`首次因TBE知识库连接中断失败，隔离重试成功。两档分别声明独立的8T/20T OM路径、字节数和SHA-256，检测器菜单按当前SoC选择对应制品。该轮证据只覆盖转换、文件完整性和服务接口，不替代检测mAP或摄像头任务质量。

模型比较接口可创建后台任务并返回任务ID。当前两档资产没有符合现有两会话合同和完整性检查的Tongji数据，因此任务以`Dataset archive integrity check failed: tongji`结束，没有生成EER、AUC、Rank-1或性能结论。失败分层、复现与修复记录见[问题台账](05-troubleshooting.md)。

最终复核时8T板发生一次板级重启，`uptime`归零，内核记录`DRV_LPM_FAULT`和`lpm get current error`；服务按正式启动脚本重新启动后`health=ok`。该事件沿用[`CASE4-ISS-20261130-10`](05-troubleshooting.md)的8T设备层开放问题，不能归因于本次应用代码，也不能用重启后的健康检查替代NPU稳定性验收。20T在同一时点未重启。

## 测试执行与记录

在控制器从案例目录执行语法和不调用硬件的测试；缺少OpenCV等依赖时单独记录跳过，不能写成板端通过。前端构建步骤由[部署配置](02-deployment-and-configuration.md)维护。

```bash
python -m compileall -q app.py palmprint_workbench palmprint_tools
python -m pytest -ra tests/unit tests/api tests/offline
python -m palmprint_tools.board.verify_frontend_assets --dist frontend/dist --strict
```

2026-12-05发布审计时，控制器执行了118个Python文件的AST解析、9个核心JSON清单解析和255项不依赖pytest的Python测试；255项全部通过，其中155项因本机缺少OpenCV/PyACL按测试类别跳过，`test_hf_om_publish.py`由开发依赖中的pytest在完整环境运行。前端从`package-lock.json`执行`npm ci`、35项测试、TypeScript/Vite构建和静态bundle严格校验，均通过。

预期是语法与适用断言通过、静态bundle引用完整。失败停止对应层，保留退出码及完整输出并登记[问题台账](05-troubleshooting.md)。不要在控制器运行ATC、ACL、OM、NPU诊断或摄像头硬件测试。

目标板从已核验发行目录、已激活`ascend`及CANN的同一shell执行相同回归，再按各功能补充真实接口、摄像头、模型和清理检查。部署配置、API、摄像头、注册和数据安全文档分别规定操作与停止条件；[发布清单](09-release-checklist.md)汇总是否完成，而不是另一套测试规则。

任务评测固定模型与输入合同，保存数据revision、制品哈希、软硬件元组、阈值来源、样本数、指标定义、计时边界、warmup/loops/repeats和分位数算法。数值比较使用相同输入的参考输出，分类记录混淆矩阵，检测使用固定标注，身份检索区分1:1验证、闭集排名和开放集拒识。缺少原始报告或元组时保留缺口，不仅凭下表复原新的通过结论。

## 逐模型结果覆盖

覆盖基准为四份活动清单按canonical ID去重的40项；不是“23项可运行”就等于40项均有完整质量结果。下表逐项区分已有实测、审计阻断及未测试。`—`表示所列证据没有该档结果，不表示该平台不支持。

证据键：[A，8T独立生命周期JSON](evidence/om-deployment-validation-20260911.json)；[B，20T候选评估](archive/05-candidate-weight-download-and-310b1-evaluation-20261008.md)；[C，来源许可终态JSON](evidence/candidate-final-status-20260911.json)；[D，检测20T评估](archive/32-single-palm-20t-atc-om-20261123.md)；[E，分类20T评估](archive/38-palm-reject-classifier-20t-20261126.md)及[同图对照](archive/39-palm-reject-classifier-ace1-20t-comparison-20261126.md)；[F，8T服务与单图记录](archive/42-case4-8t-192-168-1-138-deployment-20261129.md)。CompNet的完整8T评估由manifest中的独立数值、质量、性能报告支持，见下文及[报告索引](11-evidence-index.md#compnet逐模型报告)。

| 模型ID | 8T已记录结果 | 20T已记录结果 | 仍缺的验收或证据 |
| --- | --- | --- | --- |
| `ccnet` | A：10次生命周期；RGB固定基线左掌失败；合成API smoke | B：ACL、性能、Tongji子集；PolyU崩溃前指标无效 | 当前摄像头多人员与开放集；技术可运行不能抵消质量失败 |
| `compnet_tongji_600` | A；100样本数值、Tongji完整评估及重复性能；固定基线分离比较 | B：ACL、性能、Tongji子集；PolyU rc139 | 当前人员持久模板、独立阈值及跨域稳定性 |
| `compnet_iitd_460` | 同模型独立8T数值、质量、性能；8T PolyU有rc139无效记录 | B：ACL、性能、Tongji；PolyU子集rc0 | 两档PolyU证据不能互相覆盖；仍需重复稳定性 |
| `compnet_rest_358` | A及独立数值、Tongji、性能；固定基线比较 | B：ACL、性能、Tongji；PolyU rc139 | 当前模板、阈值、跨域与长期稳定性 |
| `compnet_xjtu_flash_200` | A及独立数值、Tongji、性能；固定基线比较 | B：ACL、性能、Tongji；PolyU rc139 | 同上，不能共享其他变体指标 |
| `compnet_xjtu_natural_200` | A及独立数值、Tongji、性能；固定基线比较 | B：ACL、性能、Tongji；PolyU rc139 | 同上，不能共享其他变体指标 |
| `ppnet` | A：10次512维输出、质量not_run；F候选HTTP | B：ACL单次；Tongji研究probe | 来源与许可、正式协议、重复性能和质量评估 |
| `holzweber_resnet18_tongji` | A：10次600类输出、质量not_run；F候选HTTP | B：随机输入ACL smoke | 闭集分类准确率、权重数据许可；不当身份embedding |
| `holzweber_mobilenet_v2_tongji` | A：10次600类输出、质量not_run；F候选HTTP | B：随机输入ACL smoke | 同上；该ID仅在异构清单额外出现 |
| `holzweber_roi_lanet` | A：10次18参数输出、质量not_run；F候选HTTP | B：随机输入ACL smoke | ROI几何误差、固定来源与原始全手图合同 |
| `lin_dxin_resnet18_pair` | A：10次双路512输出、质量not_run；F候选HTTP | B：多输入ACL smoke | 成对识别协议、数值与质量、授权 |
| `kenan_cnn_palmar_veins` | A：10次500类输出、质量not_run；F候选HTTP | B：随机输入ACL smoke | NIR真实任务准确率、许可，不用可见光结果替代 |
| `palm_reject_efficientnet_b0` | F：候选HTTP与RGB固定四图；在线左掌严格门拒绝 | E：完整1556图质量、配对数值及ACL计时 | C922多人员独立分类集与身份放行误拒率 |
| `palm_reject_lcnet_100` | F：候选HTTP；固定四图标签1/4 | E：完整1556图质量、配对数值及ACL计时 | 不宜从离线高F1推断C922默认门有效 |
| `palm_reject_nanodet_shufflenetv2_x1` | F：候选HTTP；固定四图标签2/4 | E：完整1556图质量、配对数值及ACL计时 | 同上，标签阈值与在线严格门须分开 |
| `picodet-letterbox-picodet-l-320` | F：7项批量smoke的一项，无逐项当前摄像头mAP | D：完整test AP；独立P50/P95 | 8T任务质量、当前摄像头负样本 |
| `picodet-letterbox-picodet-m-320` | F：批量smoke | D：完整test AP与计时 | 同上 |
| `picodet-letterbox-picodet-m-416` | F：默认检测器、摄像头及固定基线 | D：完整test AP与计时 | 当前输入域正式mAP、错误检测与端到端 |
| `picodet-letterbox-picodet-s-320` | F：批量smoke | D：完整test AP与计时 | 8T任务质量、当前摄像头负样本 |
| `picodet-letterbox-picodet-s-416` | F：批量smoke | D：完整test AP与计时 | 同上 |
| `picodet-letterbox-picodet-xs-320` | F：批量smoke | D：完整test AP与计时 | 同上；不与其他XS独立批次自动合并 |
| `picodet-letterbox-picodet-xs-416` | F：批量smoke | D：完整test AP与计时 | 同上 |
| `nanodet-plus-m-320-palm` | F：单图1框、置信度0.78366；原始数值门未通过 | 现有活动制品未给独立20T全量结果 | 不继承legacy或通用COCO NanoDet结论；C922质量待测 |
| `ee_prnet` | C：blocked_license，未形成运行测试 | B：Dropbox超时未取到权重 | 权重实体、许可、导出和任务协议 |
| `alignnet_roi_lanet` | C：blocked_license | B：Dropbox超时未取到权重 | 权重、ROI合同和任务验证 |
| `edcc` | NPU为not_applicable；已有CPU质量和性能报告不能归8T | NPU无权重；CPU报告也不能归20T | CPU结果见待溯源旧报告；硬件与源码绑定不足，不等于未测试 |
| `mpsnet` | C：blocked_source | B：无可验证任务权重 | 固定来源、NIR数据与合同 |
| `pklnet` | C：blocked_source | B：无可验证任务权重 | checkpoint、ROI适配与指标 |
| `co3net` | C：blocked_license | B：无可验证任务权重 | 许可、来源、模型合同 |
| `tpa_cnn` | C：blocked_source | B：无可验证任务权重 | 固定来源、双分支合同 |
| `robust_palm_roi` | C：blocked_license | B：无可验证任务权重 | 权重与ROI误差协议 |
| `glnet` | C：blocked_license | B：来源或权重不可验证 | 先恢复来源、许可与合同 |
| `palmwildnet` | C：blocked_license | B：无可直接下载权重 | checkpoint与数据许可 |
| `palmnet` | C：blocked_source | B：无可直接下载权重 | 固定来源、GPL集成与导出器 |
| `fusionnet` | C：blocked_source，无运行合同 | B：5份MAT/PCANet资产下载核验，无ONNX/OM测试 | 多模态完整合同，不以MAT存在宣称推理通过 |
| `jpfa` | C：blocked_license | B：无可直接下载任务权重 | 许可、TensorFlow导出与合同 |
| `ddh` | C：blocked_license | B：无可直接下载任务权重 | 同上 |
| `kby_palmprint_sdk` | C：透明NPU合同not_applicable | B：opaque SDK需授权 | SDK真实API测试无有效记录，不称已验证 |
| `kby_palmvein_sdk` | C：透明NPU合同not_applicable | B：opaque SDK需授权 | NIR与授权测试均不能推断已完成 |
| `tencent_palm_ai` | C：本地NPU合同not_applicable | B：云服务无可下载权重 | 云API调用与服务质量无有效记录 |

清单之外的历史模型、变体或通用随机骨干单独记录在后文，不并入上述40项计数。这里的C状态是原来源/许可审计终态；后续出现研究OM运行证据不自动解除来源阻断。没有执行证据的空项保留为缺口，不以“全部已记录”冒充“全部已测试”。

## 静态与资产验证

[四清单](07-models-data-and-training.md#清单职责)去重为40项，31审计候选、8检测器及异构独有MobileNetV2。来源、revision、许可、合同和字节数/SHA-256分别记录。branch/tag不等于不可变revision，存在OM不等于技术可运行，技术可运行也不等于数值或数据集结果通过。NanoDet Plus仍有`raw_numerical_gate_ok=false`。

[8T部署证据](archive/42-case4-8t-192-168-1-138-deployment-20261129.md)在Ascend310B4 / 8T、CANN 8.0.0、驱动25.2.0、ascend Python 3.9.25及记录时版本的`manual_test`发行环境记录40项/23可运行、Python `218 passed, 2 deselected`、资产测试`4 passed`、前端`35 passed`。`manual_test`是历史部署标签，当前只保留`test`；改名不重跑或改写这些结果。这些是该部署阶段的静态/回归快照，不是所有板卡可运行数保证，也不证明任务质量。[注册运行时整改证据](archive/legacy-documentation/06-audit-remediation-20261130.md)另记录218/35回归的生命周期、前端所有权、tier校验与ACL清理范围，不代表所有后续新增测试也已执行。其早期39/22快照不能与后期库存合并。

## ACL运行与生命周期

[候选批次证据](evidence/candidate-campaign-20260910.md)与[最终状态](evidence/candidate-final-status-20260911.json)记录28项历史候选：六个embedding在Ascend310B4 / 8T正确conda/CANN环境完成各10次独立ACL load/run/close、输出有限与清理返回检查；随后的诊断trace出现`err_ret=-512`/driver cleanup，六项终态acl_failed。其余8项blocked_source、10项blocked_license、4项not_applicable。运行smoke通过与诊断阻断同时成立；摘要缺少完整软件版本时保持unknown。

[独立OM生命周期证据](evidence/om-deployment-validation-20260911.md)另覆盖6个工作台OM、6个研究OM和1个旧别名，各10次独立进程，不得当作同一批次或身份质量证明。

[8T部署证据](archive/42-case4-8t-192-168-1-138-deployment-20261129.md)的同一软件元组记录9/9异构HTTP转NPU、7/7 PicoDet LetterBox加载推理。新增NanoDet Plus只有固定左掌图的独立NPU smoke，不能把7/7改为8/8批量通过。20T单类检测30个ATC生成OM、ACL完整test及清理见下文检测协议；分类三模型20T见分类协议。不同档位不得合并。

## 数值一致性

### CompNet ONNX与OM

下表为[候选清单](../candidate_manifest.json)各模型`formal_validation.numeric_compare_100`，Ascend310B4 / 8T、NPU mixed_fp16，Tongji 100样本、ONNX参考对OM；CANN转换记录为8.0.0，完整driver/firmware/ONNX Runtime版本元组在摘要中unknown。逐行独立报告路径与SHA-256见[CompNet报告索引](11-evidence-index.md#compnet逐模型报告)。这里只证明数值，不是身份准确率。

| 模型ID | 最小cosine | 最大绝对误差 | 独立证据键 |
| --- | ---: | ---: | --- |
| compnet_tongji_600 | 0.999999285 | 0.0001738444 | Tongji numeric |
| compnet_iitd_460 | 0.999999404 | 0.0001734290 | IITD numeric |
| compnet_rest_358 | 0.999997020 | 0.0003762506 | REST numeric |
| compnet_xjtu_flash_200 | 0.999998212 | 0.0002597477 | Flash numeric |
| compnet_xjtu_natural_200 | 0.999995589 | 0.0004282631 | Natural numeric |

### 分类器同图配对

[同图证据](archive/39-palm-reject-classifier-ace1-20t-comparison-20261126.md)在Ascend310B1 / 20T、CANN 8.0.0、driver25.2.0、ascend Python3.9.25、ATC allow_fp32_to_fp16下，对同一HF test 1556图执行ONNX Runtime与ACL OM。测试代码commit `0865f8c1ba9c78eee6948a58f00b6c0a342cbce2`，模型revision `f6e1e709b266345d7f8b3860a741bac3b655ee91`，数据revision `fbe64737c7894abf5ab94df7dc8967144713f96f`。摘要未列ONNX Runtime版本，为unknown。

| 模型 | 决策一致 | 最大概率差 | 平均概率差 | accuracy差（百分点） |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 1556/1556 | 0.007891 | 0.000252 | 0.0000 |
| LCNet-100 | 1555/1556 | 0.028587 | 0.000798 | +0.0643 |
| NanoDet ShuffleNetV2 | 1555/1556 | 0.006211 | 0.000170 | -0.0643 |

该组合转换为observed-pass，不代表零误差。ACE1现有JPEG与HF图片虽sample_id相同，部分RGB像素Hash不同；ACE1单独accuracy不可用来计算跨机器量化误差。[训练导出证据](archive/36-palm-reject-classifier-20261123.md)的32图PyTorch CPU/ORT CPU数值检查也是另一协议，三模型决策均32/32，不能替代上述完整同图配对。

## 检测mAP

依据[20T转换证据](archive/32-single-palm-20t-atc-om-20261123.md)与[逐模型清单](archive/33-single-palm-usable-model-inventory-20261123.md)：Ascend310B1 / 20T，CANN8.0.0、driver25.2.0、ascend Python3.9.25，ATC allow_mix_precision；ONNX参考为ACE2 RTX5090 D、ONNX Runtime CUDAExecutionProvider，版本缺项unknown。协议为coco-single-palm-v001 test 1542图/1543框，COCO bbox AP IoU0.50:0.95、maxDets100，PicoDet conf0.025/NMS0.60。相同预处理、解码、类别与标注；下表每行对应`bundle/acl/<model-id>/report.json`，聚合Hash见[检测证据定位](11-evidence-index.md#检测与分类原始报告)。

| PicoDet几何/模型 | ONNX AP | OM AP | OM-ONNX |
| --- | ---: | ---: | ---: |
| LetterBox m-416 | 0.670704 | 0.670389 | -0.000315 |
| LetterBox l-320 | 0.671501 | 0.668991 | -0.002510 |
| LetterBox s-416 | 0.666351 | 0.662873 | -0.003478 |
| LetterBox xs-416 | 0.659987 | 0.660646 | +0.000659 |
| LetterBox m-320 | 0.659540 | 0.656863 | -0.002677 |
| LetterBox s-320 | 0.655992 | 0.652750 | -0.003243 |
| LetterBox xs-320 | 0.642089 | 0.641164 | -0.000926 |
| direct-stretch m-320 | 0.635089 | 0.634169 | -0.000921 |
| direct-stretch xs-416 | 0.626974 | 0.627812 | +0.000837 |
| direct-stretch s-416 | 0.631718 | 0.626936 | -0.004782 |
| direct-stretch s-320 | 0.628315 | 0.618837 | -0.009478 |
| direct-stretch xs-320 | 0.616993 | 0.611723 | -0.005271 |

历史12项PicoDet可进入后续人工验证，不是摄像头负样本验收。direct-stretch已不在活动清单。

同一20T协议的18个NanoDet legacy中，LetterBox/direct-stretch各9项，平均OM-ONNX分别-0.21286/-0.20787；NanoDet conf0.05/NMS0.60。代表EfficientLite2-512 mixed AP0.49125、force_fp32 AP0.49132，相对ONNX分别-0.16111/-0.16105。该具体图为observed-fail，FPN/Resize语义差异仅hypothesis，不是NanoDet全族或310B不支持。当前NanoDet Plus与legacy不同图，不能继承通过或失败结论。

## 掌心分类质量

### 训练与ONNX测试质量

[训练报告](archive/36-palm-reject-classifier-20261123.md)使用[数据及训练协议](07-models-data-and-training.md#掌心拒绝分类数据与训练)，valid581/test1556、RGB转BGR LetterBox416、NanoDet mean/std，按验证集选择阈值；训练硬件软件完整元组unknown，故这是该训练产物证据，不是310B结果。

| 模型 | valid AUC | 模型阈值 | test macro-F1 | 掌心误拒 | reject误接收 |
| --- | ---: | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 0.8176 | 0.1597617269 | 0.9916 | 0.288% | 1.276% |
| LCNet-100 | 0.8419 | 0.1531620175 | 0.9903 | 0.000% | 1.740% |
| NanoDet ShuffleNetV2 | 0.8430 | 0.1381469071 | 0.9831 | 0.721% | 2.436% |

### 20T完整test质量

[完整test证据](archive/38-palm-reject-classifier-20t-20261126.md)使用上述20T软件元组、ATC allow_fp32_to_fp16、FP32输出、HF固定test 694 palm/862 reject；执行代码commit `554224015b06c9d31d745133d16e03919531b802`。不是摄像头检测ROI或端到端识别。

| 模型 | OM accuracy | OM macro-F1 | 掌心误拒 | reject误接收 | 混淆计数：掌心对/误接收/误拒/拒绝对 |
| --- | ---: | ---: | ---: | ---: | --- |
| EfficientNet-B0 | 99.1645% | 99.1557% | 0.288% | 1.276% | 692/11/2/851 |
| LCNet-100 | 99.1003% | 99.0914% | 0.000% | 1.624% | 694/14/0/848 |
| NanoDet ShuffleNetV2 | 98.3290% | 98.3129% | 0.721% | 2.436% | 689/21/5/841 |

[同图配对证据](archive/39-palm-reject-classifier-ace1-20t-comparison-20261126.md)中的ONNX accuracy分别99.1645%、99.0360%、98.3933%，OM如上；ONNX macro-F1分别99.1557%、99.0266%、98.3776%。ACE1现有JPEG、torch环境/ORT CPU独立测试accuracy为99.1645%、98.9717%、98.2648%，macro-F1为99.1557%、98.9618%、98.2483%，不与HF test混算。三模型质量不能自动扩展为在线掌心门通过。

## 身份Tongji验证

[候选清单](../candidate_manifest.json)各`formal_validation.tongji_evaluation`记录Ascend310B4 / 8T NPU mixed_fp16；完整软件元组缺项unknown。协议`palmprint-verification-v2`：600掌身份、120校准/480测试，seed20260814，每身份2张session-1模板，4800张session-2查询做1:1全配对；闭集1:N Rank-1只测测试身份，开放集拒识未评估。逐行报告和Hash见[CompNet报告索引](11-evidence-index.md#compnet逐模型报告)。

| 模型ID | EER（%） | AUC | Rank-1（%） | 独立证据键 |
| --- | ---: | ---: | ---: | --- |
| compnet_tongji_600 | 2.062500 | 0.998111231 | 96.645833 | Tongji quality |
| compnet_iitd_460 | 3.114583 | 0.996350567 | 94.250000 | IITD quality |
| compnet_rest_358 | 2.343859 | 0.997569392 | 96.125000 | REST quality |
| compnet_xjtu_flash_200 | 3.135417 | 0.996221744 | 93.291667 | Flash quality |
| compnet_xjtu_natural_200 | 2.583333 | 0.997158580 | 95.187500 | Natural quality |

该协议内Tongji变体EER最低、Rank-1最高，不可外推C922、20T红外或开放集排序。推荐阈值不是本机校准阈值。PolyU B部分JSON在ACL exit139前写入，指标无效、不参与排名；受故障阻断的其余变体为not_run_blocked。历史Tongji通过不抵消生命周期与当前左掌失败。

## 20T身份子集与研究候选

本节全部来自[20T候选评估原记录](archive/05-candidate-weight-download-and-310b1-evaluation-20261008.md)，不从8T结果继承。被测组合为Ascend310B1 / 20T、npu-smi25.2.0、历史Python3.9.2、PyTorch2.1.0、NumPy1.22.4、OpenCV4.10.0；CANN/固件完整版本未列出。它不符合统一`ascend` Python3.9.25的当前部署基线，属于保留的历史测试，不是现行启动建议。

### 随机输入ACL

以下一次加载、执行、输出有限及reset/finalize返回0只证明运行，不是质量或重复性能。五个CompNet在原表只给整体范围，不能擅自给每个变体分配单次时延。

| 模型ID | 一次执行（ms） | 输出与边界 |
| --- | ---: | --- |
| ccnet | 37.09 | 2048维 |
| compnet_tongji_600 / compnet_iitd_460 / compnet_rest_358 / compnet_xjtu_flash_200 / compnet_xjtu_natural_200 | 4.31–4.51 | 各512维；原记录未逐变体展开 |
| ppnet | 8.12 | 512维，研究适配器 |
| holzweber_resnet18_tongji | 7.14 | 600类logits |
| holzweber_mobilenet_v2_tongji | 10.20 | 600类logits |
| holzweber_roi_lanet | 17.40 | 18个ROI参数 |
| lin_dxin_resnet18_pair | 10.99 | 两路512特征 |
| kenan_cnn_palmar_veins | 27.48 | 500类掌静脉logits |

### Tongji子集质量

六个身份模型的协议为palmprint-verification-v2，100个身份中20校准/80测试、800查询、每身份两张session-1模板和session-2查询，固定随机种子。PPNet独立probe只记录100身份和800查询，未给校准/测试拆分及seed，不套用六模型的完整协议。下表值为原表比例，不与8T完整600身份协议混排。原始本地忽略报告位于`reports/runs/board310b1_20261008/`；项目commit、每项退出状态及制品绑定须按报告核验，不能用表格代替来源链。

| 模型ID | Rank-1 | EER | AUC | 校准FAR | 校准FRR |
| --- | ---: | ---: | ---: | ---: | ---: |
| ccnet | 0.2063 | 0.4349 | 0.5958 | 0.4128 | 0.4550 |
| compnet_tongji_600 | 0.9950 | 0.0150 | 0.9991 | 0.0086 | 0.0219 |
| compnet_iitd_460 | 0.9800 | 0.0250 | 0.9975 | 0.0395 | 0.0181 |
| compnet_rest_358 | 0.9750 | 0.0200 | 0.9986 | 0.0239 | 0.0169 |
| compnet_xjtu_flash_200 | 0.9825 | 0.0175 | 0.9979 | 0.0152 | 0.0175 |
| compnet_xjtu_natural_200 | 0.9775 | 0.0150 | 0.9990 | 0.0123 | 0.0181 |
| ppnet | 1.0000 | 0.0000 | 1.0000 | 0.0000 | 0.0000 |

PPNet为独立research-only probe，权重原始来源未充分核验、质量与来源验收未完成，不能把子集满分等同通用识别通过。其他闭集分类器、ROI、成对和NIR候选没有可比较身份质量协议，不参与该排名。

### PolyU-B子集与退出状态

同批次100身份PolyU-B，20校准/80测试、480查询，必须保留退出状态。IITD为rc0；其余记录是在进程退出139前写出的观察值，不作为有效质量排名。该20T IITD rc0与8T IITD PolyU崩溃是两个组合，不应互相覆盖。

| 模型ID | Rank-1观察值 | EER观察值 | AUC观察值 | 退出与有效性 |
| --- | ---: | ---: | ---: | --- |
| ccnet | 0.1417 | 0.4353 | 0.5856 | rc139，无效 |
| compnet_tongji_600 | 0.9979 | 0.0208 | 0.9984 | rc139，无效 |
| compnet_iitd_460 | 0.9979 | 0.0135 | 0.9986 | rc0，仍需重复稳定性 |
| compnet_rest_358 | 0.9938 | 0.0208 | 0.9985 | rc139，无效 |
| compnet_xjtu_flash_200 | 0.9938 | 0.0125 | 0.9993 | rc139，无效 |
| compnet_xjtu_natural_200 | 0.9958 | 0.0198 | 0.9984 | rc139，无效 |

### 20T身份性能

同批次Tongji单ROI、warmup10、loops100、repeats3、threads1；模型P50/P95和含预处理pipeline P50，单位ms。不是摄像头、检测和掌心门的总时延，不与8T不同参数基准合并排序。

| 模型ID | 模型P50 | 模型P95 | pipeline P50 |
| --- | ---: | ---: | ---: |
| ccnet | 34.41 | 35.83 | 35.32 |
| compnet_tongji_600 | 3.42 | 3.51 | 4.74 |
| compnet_iitd_460 | 3.45 | 3.49 | 4.75 |
| compnet_rest_358 | 3.39 | 3.44 | 4.74 |
| compnet_xjtu_flash_200 | 3.40 | 3.47 | 4.72 |
| compnet_xjtu_natural_200 | 3.38 | 3.43 | 4.70 |

## CCNet独立数值与历史离线基线

[8T CCNet确定输入实验](archive/08-detector-onnx-om-consolidated-20261113.md#ccnet-掌纹编码-onnx8t)对应2048维ONNX与131904389字节OM：10次finite运行P50为43.202ms，3个非生物确定输入最小cosine0.9999924、最大绝对误差0.0003074；warmup50、loops500、repeats5的模型路径P50为43.167ms。完整前处理曾因`Invalid image format`阻断，未测该批数据集质量和服务。该OM大小与registry旧制品不同，不能作为同一制品的重新测量。

旧CPU/NPU完整质量与性能记录统一列在[待溯源旧身份报告全表](#待溯源旧身份报告全表)，不在此重复维护。

## 固定基线验证协议

使用同一模型namespace下独立注册的左右掌模板，每掌5张；固定左右掌心查询图不参与注册、训练或校准。锁定模型与检测器哈希、ROI管线、来源相机、阈值和模板世代后执行两侧独立查询：同侧应接受，异侧应拒绝，两张手背应在身份ROI前被拒绝。

在线完整链路和人工标签前提下绕过掌心门的`identity-only`矩阵必须分别报告。若在线左掌被拒绝，即使离线身份排序正确，也不能称完整验证通过。每个报告保存输入哈希、协议、命令、环境、模板世代及逐项分数；失败停止并进入台账。调阈值使用独立验证集，不重用固定查询图。私有资产位置见[基线布局](evidence/manual-palm-samples/permanent-baseline/README.md)。

## 单人固定小基线

依据本地脱敏摘要（本地忽略文件`evidence/manual-palm-samples/results-summary.json`）、generation10结果（本地忽略文件`evidence/manual-palm-samples/permanent-baseline/results/cross-validation-20261130-generation10.json`）及[协议](evidence/manual-palm-samples/permanent-baseline/cross-validation-protocol.md)，硬件为Ascend310B4 / 8T、CANN8.0.0、driver25.2.0、ascend Python3.9.25、NPU mixed_fp16、PicoDet-M416和EfficientNet-B0；部署环境来源为[8T记录](archive/42-case4-8t-192-168-1-138-deployment-20261129.md)，结果JSON没有完整进程/源码Hash绑定，不能签发新版本验收。测量日期是2026-11-30的元数据，不是有效期。

P-000349左右各5个独立注册，generation10，固定查询未参与注册；模板store SHA-256 `3033b6eb67dd47534a36913607db66b7bd68fd5d47a5fe6a8d38820256184e7d`。identity-only绕过在线掌心门，但保留同检测器与128灰度ROI；身份阈值0.60。

| 查询 | 左模板分 | 右模板分 | 结论 |
| --- | ---: | ---: | --- |
| 左掌 | 0.57685 | 0.53736 | 同侧也拒绝，失败 |
| 右掌 | 0.47801 | 0.74623 | 拒绝左、接受右 |

完整状态为`fail_2x2`，不是左右掌全通过。记录时在线左掌概率0.160529虽超过模型标签阈值0.1597617269，仍低于当时额外设置的`0.35`身份前掌心门，返回palm_uncertain、不生成身份ROI；右掌0.357568通过，以0.74623匹配右模板。两张手背概率0.133415/0.084947，均not_palm。该段忠实保留2026-11-30记录时的`0.15`下限与`0.35`第二层门；2026-12-05已删除这两个隐藏值，当前行为以显式`palm_gate_threshold`为准，旧概率和结论不重新解释。

六编码器比较JSON（本地忽略文件`evidence/manual-palm-samples/permanent-baseline/results/model-combinations-20261130.json`）使用单人左右各5张内存参考与固定查询、同一8T软件环境；不是持久模板切换验证，不是EER、Rank-1或性能测量。

| 掌心模型 | 原模型标签阈值下四图正确数 |
| --- | ---: |
| EfficientNet-B0 | 4/4 |
| LCNet-100 | 1/4 |
| NanoDet ShuffleNetV2 | 2/4 |

4/4是记录时模型标签分类正确，不是当时额外`0.35`在线放行的4/4，与左掌被阻断不矛盾；当前显式阈值语义见本轮双板部署说明。

| 编码器 | 左掌同侧-异侧 | 右掌同侧-异侧 | 最小间隔 | 两侧排序 |
| --- | ---: | ---: | ---: | --- |
| CCNet | 0.03949 | 0.26822 | 0.03949 | 2/2 |
| CompNet Tongji 600 | 0.32800 | 0.43414 | 0.32800 | 2/2 |
| CompNet IITD 460 | 0.23825 | 0.28623 | 0.23825 | 2/2 |
| CompNet REST 358 | 0.26269 | 0.40803 | 0.26269 | 2/2 |
| CompNet XJTU Flash 200 | 0.17885 | 0.53301 | 0.17885 | 2/2 |
| CompNet XJTU Natural 200 | 0.31126 | 0.48203 | 0.31126 | 2/2 |

该小基线仅支持进一步研究EfficientNet-B0加CompNet Tongji，不支持自动上线。旧CompNet持久模板属于P-000213，不是当前P-000349；切换前须在独立命名空间重新注册、用独立验证样本校准，不能用固定查询调阈值。

## 性能

### 8T身份编码基准

以下为[候选清单](../candidate_manifest.json)的独立performance记录，Ascend310B4 / 8T、NPU mixed_fp16，warmup50、loops500、repeats5、threads1、batch1；完整软件缺项unknown。逐行路径与SHA-256见[报告索引](11-evidence-index.md#compnet逐模型报告)。跨重复百分位汇总方式与输入图像溯源须回原报告核实，不仅凭摘要重建样本。

| 模型ID | 模型P50（ms） | 模型P95（ms） | pipeline P50（ms） | pipeline P95（ms） | 独立证据键 |
| --- | ---: | ---: | ---: | ---: | --- |
| compnet_tongji_600 | 6.206884 | 6.263226 | 7.236498 | 7.321167 | Tongji perf |
| compnet_iitd_460 | 6.213853 | 6.258305 | 7.241601 | 7.333361 | IITD perf |
| compnet_rest_358 | 6.199666 | 6.242775 | 7.230549 | 7.329335 | REST perf |
| compnet_xjtu_flash_200 | 6.207697 | 6.256016 | 7.233414 | 7.331642 | Flash perf |
| compnet_xjtu_natural_200 | 6.209531 | 6.253126 | 7.245361 | 7.311882 | Natural perf |

这是ROI编码基准，非摄像头、检测、掌心门、检索、HTTP与UI端到端时延。缺少方差与原始样本，不能以微小差异宣称稳定性能优势，也不能推算当前服务FPS。

### 20T检测与分类ACL计时

[检测清单证据](archive/33-single-palm-usable-model-inventory-20261123.md)采用上述检测20T元组及完整test串行调用，ACL runner含H2D、执行、同步、D2H，不含解码/预处理/DFL/NMS；warmup、重复与百分位算法在摘要中unknown。

| PicoDet LetterBox | P50（ms） | P95（ms） |
| --- | ---: | ---: |
| m-416 | 46.97 | 71.45 |
| l-320 | 25.89 | 35.81 |
| s-416 | 34.98 | 46.04 |
| xs-416 | 32.96 | 54.45 |
| m-320 | 25.64 | 42.84 |
| s-320 | 19.79 | 29.87 |
| xs-320 | 21.03 | 37.16 |

同一[检测清单证据](archive/33-single-palm-usable-model-inventory-20261123.md)、相同20T环境及计时协议的历史direct-stretch模型P50/P95分别为：m-320 `15.19/27.22ms`、xs-416 `14.04/28.32ms`、s-416 `17.90/32.00ms`、s-320 `8.64/21.94ms`、xs-320 `7.68/25.86ms`。这些是已退出活动清单的历史制品，不用于当前服务选项。

[分类同图批次](archive/39-palm-reject-classifier-ace1-20t-comparison-20261126.md)使用上述分类20T元组、1556已解码ROI串行ACL计时，含Host↔Device，不含JPEG、LetterBox或摄像头，warmup/重复/百分位算法缺项unknown：EfficientNet平均101.985/P95 105.196ms，LCNet 54.037/55.651ms，ShuffleNet 27.082/27.640ms。[早一独立完整test批次](archive/38-palm-reject-classifier-20t-20261126.md)使用不同OM Hash，不与配对批次混算。

## UI与服务验收

[8T部署证据](archive/42-case4-8t-192-168-1-138-deployment-20261129.md)对应上述8T软件元组、记录时版本的`manual_test`标签、源码包SHA-256 `3d7ef7a0b34d652cd649c1e248a698c50e3a91f1ebd292c938ecc703193eecb8`与bundle SHA-256 `a30abac29495be85d7dcafbfdad9651278d76dd1828311afdd2700307caaa841`。C922打开、640×480检测和关闭成功；同帧FIFO协议20帧观察协商5.0FPS、captured20/delivered20/queued0，只是该短样本调度证据，不是持续吞吐基准。

同一记录的1440×1000、1280×720、390×844布局检查未见横向溢出或图像越界；不保存真实摄像头截图。合成ROI与匿名模板截图必须按[UI截图manifest](evidence/ui-capture-manifest.json)核对字节数、SHA-256、应用Hash、viewport和隐私声明，不能拿页面可见代替生物识别正确性。

持续掌心/手背误判率、多人员独立验证、摄像头热插拔和服务重启后的质量验收仍需独立证据；状态与根因归[问题台账](05-troubleshooting.md)，发布门归[发布清单](09-release-checklist.md)。

## 单类NanoDet Plus数值故障与单图观察

[单类NanoDet Plus独立实验](archive/08-detector-onnx-om-consolidated-20261113.md)使用seed20261113的合成float32 NCHW输入，warmup30、loops100、repeats5；输出`[1,2125,33]`有限，四路径ACL加载、执行及清理均通过，但`allclose(rtol=1e-3,atol=1e-3)`均失败。计时只含模型调用路径，不含JPEG、DFL/NMS，不称完整摄像头端到端性能。

| 档位/精度 | 最大绝对误差 | 平均绝对误差 | 模型路径P50（ms） | FPS | 数值门 |
| --- | ---: | ---: | ---: | ---: | --- |
| 20T FP32 | 0.243766 | 0.023380 | 18.206 | 54.93 | failed |
| 20T mixed FP16 | 0.242814 | 0.023412 | 19.005 | 52.62 | failed |
| 8T FP32 | 0.243766 | 0.023380 | 18.286 | 54.69 | failed |
| 8T mixed FP16 | 0.242814 | 0.023412 | 17.829 | 56.09 | failed |

FP32与mixed近似误差不支持单纯归因FP16量化。20T FP32中间输出探针在FPN到检测头入口已见max0.431532/mean0.012268，首次误差不是末端Split/Sigmoid/Concat才产生；具体根因仍为hypothesis/unknown，探针保留输出改变融合边界，不能定位单一算子。

原20T单帧ONNX和两种OM都返回零框，不证明质量；该轮8T图像smoke未测。后续[8T单图记录](evidence/manual-palm-samples/permanent-baseline/detector-comparison-note.md)对1920×1080固定左掌图返回1框、置信度0.78366，约`[748.10,515.02,1141.76,910.07]`；OM6495271字节、SHA-256 `c4f40431f21fe4b553000f5721a106023cb6a7114d9c4a5d63b40735d33b1bb7`。这不是原零框输入的复验，也不是C922分类mAP通过。

## 分类器CPU一致性与OM批次计时

[训练导出原记录](archive/36-palm-reject-classifier-20261123.md)在相同32张真实test ROI上对PyTorch CPU与ORT CPU比较；三者argmax和阈值判定均32/32一致，容差0.001。不能以分类门一致性代替概率逐位一致或完整test质量。

| 模型 | 最大logit误差 | 平均logit误差 |
| --- | ---: | ---: |
| EfficientNet-B0 | 3.814697265625e-6 | 1.1782394722104073e-6 |
| LCNet-100 | 1.0669231414794922e-5 | 3.7235149648040533e-6 |
| NanoDet ShuffleNetV2 | 1.430511474609375e-6 | 3.273598849773407e-7 |

两次20T分类OM测试不能只写“批次不同”而省去结果。首批与同图配对批次均1556解码ROI串行ACL调用，但制品哈希不同；按各自报告分开保存均值和P95，warmup和重复轮次缺项不补推。来源分别为本地`reports/runs/palm-reject-classifier-20t-20261126/board-summary.json`和`reports/runs/palm-reject-classifier-20t-paired-20261126/comparison-summary.json`，公开溯源见[首批记录](archive/38-palm-reject-classifier-20t-20261126.md)及[同图记录](archive/39-palm-reject-classifier-ace1-20t-comparison-20261126.md)。

| 模型 | 首批平均/P95（ms） | 同图配对平均/P95（ms） |
| --- | --- | --- |
| EfficientNet-B0 | 101.085381/104.991151 | 101.985285/105.196311 |
| LCNet-100 | 54.221623/55.850486 | 54.037182/55.651118 |
| NanoDet ShuffleNetV2 | 26.975706/27.551113 | 27.082119/27.639700 |

## 清单外通用架构与方法审计

[扩展模型原记录](evidence/extended-model-campaign-20260911.md)使用8T、历史Python3.9、torch2.1.0/torchvision0.16.0、torch_npu、随机`[1,3,224,224]`、weights=None，warmup5/loops10。它不是40项任务权重测试，也不是以下架构的通用兼容性结论。

| 实验ID或方法 | 已有结果 | 不能据此声称 |
| --- | --- | --- |
| resnet18_imagenet_backbone | blocked_runtime_smoke；EZ3002 MaxPoolWithArgmaxV1；额外FP16复测超时及semaphore警告 | 掌纹质量或全平台不支持 |
| resnet50_imagenet_backbone | blocked_runtime_smoke | 同上 |
| vgg16_imagenet_backbone | blocked_runtime_smoke | 同上 |
| densenet121_imagenet_backbone | blocked_runtime_smoke | 同上 |
| mobilenet_v2_imagenet_backbone | blocked_runtime_resource；超时、30个semaphore泄漏，停止后内存回落 | 等同Holzweber任务权重的ACL结果 |
| efficientnet_v2_s_imagenet_backbone | not_completed_after_runtime_block | 未运行就是通过 |
| vit_b_16_imagenet_backbone | not_completed_after_runtime_block | 同上 |
| swin_t_imagenet_backbone | not_completed_after_runtime_block | 同上 |
| ROI3Net、PalmALNet、3D IA-ResNet、ECA-MNet | blocked_asset_or_contract | 没权重的论文方法已经进行任务推理 |
| Palm-ID、PVCodeNet、MSPHNet、MEAL | blocked_asset_or_contract | 混合流程/方法等同可加载单个模型 |
| Palm-GAN、PD-GAN、Diff-Palm、GenPalm | blocked_asset_or_contract | 生成模型等同身份编码器 |
| NAS palmprint、self-supervised EfficientNet | blocked_asset_or_contract | 训练方案等同固定部署制品 |

首次同进程批量运行打印的部分passed已因异步错误污染作废，不能重新计入成功数。旧别名`compnet_static_gabor`虽不在40活动ID中，也有[13 OM独立生命周期记录](evidence/om-deployment-validation-20260911.json)的10/10 finite与清理通过、512维输出，quality_gate=not_run；不代替五个训练CompNet。

## 历史检测模型逐项补录

以下按独立数据合同分组，不能把双类左右掌、单类手部和当前活动制品混为同一模型。原始JSON不进入源码包；摘要来源与哈希见[结果覆盖核对](evidence/model-result-source-index.json)。

### 单类20T NanoDet legacy

来源为受控外部归档`single-palm-v001/20t/bundle/aggregate/summary.json`，SHA-256与检测证据索引的聚合记录核对。协议与上文单类1542图/1543框、20T软件元组一致。聚合包含18项ATC/ACL completed，但本机未找到这18项逐模型原report和代表FP32原报告，因此只能标为聚合证据可核对，不能声称逐项原日志已复核。AP为COCO mAP50:95，计时包含H2D、执行、同步和D2H，不含预处理/DFL/NMS。

| 模型ID | ONNX AP | OM AP | OM-ONNX | P50（ms） | P95（ms） |
| --- | ---: | ---: | ---: | ---: | ---: |
| nanodet-letterbox-legacy-efficientlite2-512 | 0.652365 | 0.491255 | -0.161110 | 52.34 | 66.83 |
| nanodet-letterbox-legacy-repvgg-a0-416 | 0.647141 | 0.394950 | -0.252191 | 17.73 | 28.03 |
| nanodet-letterbox-legacy-efficientlite1-416 | 0.650089 | 0.449058 | -0.201031 | 25.74 | 39.93 |
| nanodet-letterbox-legacy-m-320 | 0.643513 | 0.435884 | -0.207629 | 9.40 | 21.44 |
| nanodet-letterbox-legacy-g-416 | 0.645204 | 0.378159 | -0.267044 | 13.03 | 27.10 |
| nanodet-direct_stretch-legacy-efficientlite1-416 | 0.641338 | 0.432354 | -0.208984 | 27.29 | 42.62 |
| nanodet-letterbox-legacy-efficientlite0-320 | 0.640475 | 0.477188 | -0.163287 | 11.80 | 23.90 |
| nanodet-letterbox-legacy-m05-320 | 0.619694 | 0.388880 | -0.230815 | 11.26 | 24.66 |
| nanodet-letterbox-legacy-m15-320 | 0.621437 | 0.406075 | -0.215362 | 11.78 | 22.12 |
| nanodet-direct_stretch-legacy-efficientlite0-320 | 0.632148 | 0.428790 | -0.203358 | 11.90 | 24.96 |
| nanodet-direct_stretch-legacy-m05-320 | 0.627626 | 0.399287 | -0.228340 | 10.18 | 22.18 |
| nanodet-direct_stretch-legacy-g-416 | 0.626709 | 0.300110 | -0.326599 | 15.83 | 27.84 |
| nanodet-letterbox-legacy-transformer-320 | 0.607106 | 0.389840 | -0.217266 | 9.56 | 22.39 |
| nanodet-direct_stretch-legacy-transformer-320 | 0.617756 | 0.439990 | -0.177767 | 10.81 | 27.15 |
| nanodet-direct_stretch-legacy-repvgg-a0-416 | 0.617964 | 0.417699 | -0.200265 | 18.19 | 29.55 |
| nanodet-direct_stretch-legacy-m-320 | 0.613022 | 0.383587 | -0.229435 | 6.88 | 22.53 |
| nanodet-direct_stretch-legacy-m15-320 | 0.608040 | 0.417758 | -0.190282 | 11.79 | 21.99 |
| nanodet-direct_stretch-legacy-efficientlite2-512 | 0.607629 | 0.501813 | -0.105817 | 44.37 | 47.41 |

### 左右掌双类NanoDet sweep

来源为本地忽略`reports/nanodet-sweep-20261116/final-summary.json`及`board-8t/om-fulltest/map-summary.json`、`board-20t/om-fulltest/map-summary.json`。1600图1601框，标注SHA-256为`5db886eb40a75789b62b708445141081e2ca2c5276d445174efa3446b6b70b8a`，类别left_palm/right_palm。有效ONNX参考使用corrected批次，`superseded-invalid-legacy-prior`明确作废，不取其数值。16项两档共32条completed路径，逐项AP与汇总吻合。软件完整元组和转换模式缺项为unknown，不从目录名补推。warmup10、count1600，计时为H2D+ACL执行+同步+D2H，不含JPEG、预处理或DFL/NMS。两档预测哈希相同不等于OM哈希或硬件证据相同，也不证明该双类合同适用于当前单类服务。

| 模型 | ONNX AP | 8T OM AP | 20T OM AP | 8T P50/P95（ms） | 20T P50/P95（ms） |
| --- | ---: | ---: | ---: | --- | --- |
| plus-m15-416 | 0.681661 | 0.582934 | 0.582934 | 25.011/25.212 | 16.523/22.522 |
| plus-m15-320 | 0.675853 | 0.577053 | 0.577053 | 12.168/12.266 | 8.923/14.001 |
| plus-m-320 | 0.676573 | 0.568153 | 0.568153 | 8.842/8.936 | 7.106/9.995 |
| plus-m-416 | 0.680440 | 0.560876 | 0.560876 | 17.956/18.097 | 13.600/17.846 |
| plus-convnext-640 | 0.670560 | 0.532954 | 0.532954 | 166.615/166.892 | 110.548/115.372 |
| legacy-efficientlite2-512 | 0.648697 | 0.498539 | 0.498539 | 45.850/46.095 | 68.343/108.211 |
| legacy-efficientlite1-416 | 0.659945 | 0.466066 | 0.466066 | 25.935/26.080 | 28.957/59.697 |
| legacy-repvgg-a0-416 | 0.650304 | 0.456151 | 0.456151 | 20.033/20.147 | 13.721/36.916 |
| legacy-t-320 | 0.639918 | 0.454032 | 0.454032 | 11.772/11.859 | 7.718/10.957 |
| legacy-efficientlite0-320 | 0.646537 | 0.452639 | 0.452639 | 12.026/12.168 | 9.771/42.224 |
| legacy-m15-320 | 0.641190 | 0.423637 | 0.423637 | 11.293/11.384 | 8.515/66.027 |
| legacy-m15-416 | 0.641759 | 0.421828 | 0.421828 | 23.341/23.533 | 15.671/70.124 |
| legacy-m-416 | 0.641447 | 0.405967 | 0.405967 | 16.719/16.879 | 13.982/67.027 |
| legacy-m05-320 | 0.635217 | 0.404841 | 0.404841 | 6.415/6.494 | 4.883/58.058 |
| legacy-m-320 | 0.642332 | 0.392647 | 0.392647 | 8.217/8.335 | 6.384/64.897 |
| legacy-g-416 | 0.648400 | 0.340921 | 0.340921 | 11.903/12.051 | 9.879/59.736 |

### PicoDet XS独立双类批次

来源为本地忽略`reports/runs/picodet-xs-20261116/final-summary.json`。与上述双类sweep相同1600图标注合同，但模型和制品哈希独立于当前单类XS选项，不能按尺寸相同合并。两档预测一致，原始数值门均false；任务AP接近不等于原始张量allclose通过。软件完整组合及百分位重复规则缺项须回原报告核对。

| 模型 | ONNX AP | 8T OM AP | 20T OM AP | 8T模型P50（ms） | 20T模型P50（ms） | 数值门8T/20T |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| picodet-xs-320-seed-42 | 0.643638 | 0.637463 | 0.637463 | 7.647381 | 6.206224 | false/false |
| picodet-xs-416-seed-42 | 0.657918 | 0.657978 | 0.657978 | 13.329119 | 11.340643 | false/false |

## 待溯源旧身份报告全表

以下协议为`case4-verification-v2`、seed20260814、每身份2张session-1模板对session-2查询，闭集Rank-1仅测试身份，开放集未评估。Tongji为600身份、120校准/480测试/4800查询；PolyU-B为500身份、100校准/400测试/2400查询。人员与左右掌映射未独立核验。转换台账虽可关联CCNet和旧静态CompNet到目标Ascend310B4，却未在这些eval/perf中绑定运行制品哈希，故不能据此给所有旧文件指定板档。

以下均为本地忽略的`reports/runs/`既有报告，不是新增测试。硬件档位、源码和制品哈希绑定不足，故只保留报告内的后端和协议，不归8T或20T，不用于现行模型排名。旧CCNet高分与20T当前2048维权重低分并存，不能挑一个覆盖另一个；完整比对需要恢复各自权重、预处理与数据协议。

| 报告文件 | 后端/精度 | 数据/查询数 | EER | AUC | Rank-1 |
| --- | --- | --- | ---: | ---: | ---: |
| eval_edcc_cpu_tongji.md | cpu/fp32 | tongji/4800 | 0.044903662 | 0.991240549 | 0.919166667 |
| eval_edcc_cpu_polyu.md | cpu/fp32 | polyu/2400 | 0.033967210 | 0.993600627 | 0.938333333 |
| eval_ccnet_cpu_tongji.md | cpu/fp32 | tongji/4800 | 0.005006850 | 0.999904009 | 0.991250000 |
| eval_ccnet_npu_tongji.md | npu/mixed_fp16 | tongji/4800 | 0.004987496 | 0.999904466 | 0.991250000 |
| eval_ccnet_npu_polyu.md | npu/mixed_fp16 | polyu/2400 | 0.010402569 | 0.999435490 | 0.988333333 |

这些旧评估均记录case4-verification-v2、双模板/跨session闭集协议，开放集not_evaluated；退出码未与旧MD绑定，不以生成报告本身证明进程正常退出。EDCC并列分的tie-break与当前模型相似度规则也应分开解释。

### 旧CCNet与静态CompNet数值报告

两份既有本地忽略`reports/runs/compare_<model>_mixed_fp16_tongji.md`均为Tongji100图，报告pass=true；但缺少run-bound制品哈希、参考运行时完整版本和硬件档位，不能替代五个CompNet变体各自数值门，也不能覆盖前文8T CCNet的3合成输入实验。

| 模型键 | 最小cosine | 最大绝对误差 | 平均绝对误差 |
| --- | ---: | ---: | ---: |
| ccnet | 0.999872088432312 | 0.0012950664386153221 | 0.00010861226473934948 |
| compnet（旧静态模型键） | 0.9999995231628418 | 0.00017724186182022095 | 0.000026643003366189077 |

### 本地离线性能文件全表

下表从每份JSON的正文读取，不能从文件名推断精度或线程。warmup/loops/repeats逐行列出，汇总分位数直接保留原报告，不合并不同重复轮次；硬件/CPU/输入和软件元组缺项为unknown。静态`compnet`不是五个训练checkpoint的替代，CPU各项不是生产API后端。

| 文件 | model/backend/precision | threads | warmup/loops/repeats | 模型P50/P95（ms） | pipeline P50/P95（ms） |
| --- | --- | --- | --- | --- | --- |
| perf_ccnet_cpu_fp32_t1.json | ccnet/cpu/fp32 | 1 | 50/500/5 | 190.985004000/193.252623850 | 191.346923000/193.881317100 |
| perf_ccnet_cpu_fp32_t4.json | ccnet/cpu/fp32 | 4 | 50/500/5 | 121.160114000/137.963116750 | 122.127137500/138.490973950 |
| perf_ccnet_npu_mixed_fp16_t4.json | ccnet/npu/mixed_fp16 | 未记录 | 50/500/5 | 43.252388000/43.394943450 | 43.835501500/44.004817500 |
| perf_compnet_cpu_fp32_t1.json | compnet/cpu/fp32 | 1 | 50/500/5 | 13.779136000/14.012448400 | 14.927114500/15.177450400 |
| perf_compnet_cpu_fp32_t4.json | compnet/cpu/fp32 | 4 | 50/500/5 | 11.795943000/15.593453450 | 13.888231000/16.950250050 |
| perf_compnet_npu_mixed_fp16_t4.json | compnet/npu/mixed_fp16 | 未记录 | 50/500/5 | 6.230821000/6.274261750 | 7.266892000/7.355873250 |
| perf_edcc_cpu_fp32_t1.json | edcc/cpu/fp32 | 1 | 50/500/5 | 0.450383000/0.476078300 | 1.000914500/1.041573500 |
| perf_edcc_cpu_fp32_t4.json | edcc/cpu/fp32 | 4 | 50/500/5 | 0.450383000/0.460060400 | 1.017039500/1.036355050 |
| perf_edcc_cpu_mixed_fp16.json | edcc/cpu/fp32 | 4 | 10/100/3 | 0.452257500/0.464845500 | 1.029506500/1.053334350 |
