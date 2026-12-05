# 模型、数据与训练

本文集中维护模型目录、来源、原始合同、任务适配、数据划分和训练导出协议。指标只见[验证与结果](08-validation-and-results.md)，报告定位见[功能证据索引](11-evidence-index.md)。来源声明为`documented`，不等于资产复验、技术可运行或质量通过。

## 清单职责

[候选清单](../candidate_manifest.json)有31项；[运行时模型目录](../models/registry.json)声明默认`ccnet`和五个由`runtime_candidate_ids`引用的CompNet入口；[异构运行清单](../candidate_runtime_manifest.json)当前有6项；[检测器清单](../detector_manifest.json)有8项。按审计ID去重仍为40项，但Holzweber三项已从当前运行资产和异构运行入口删除，只保留候选审计与历史证据。

模型是否可运行由任务适配器、路径/字节数/SHA-256、当前SoC/算力档和CANN兼容性决定。数值一致性、数据集指标和质量状态在模型矩阵中独立展示，不参与可运行白名单。`ccnet`和五个CompNet仍保留`validation_pending`等阶段状态，但该结果不替代文件或硬件门；六个异构候选通过各自任务适配运行。EDCC只作CPU离线基线，SDK和云服务不触发回退。

## 身份与异构模型来源合同

以下对应[候选清单](../candidate_manifest.json)。共享来源不表示共享checkpoint或授权。`main`、`master`、tag不是固定commit。未被真实来源记录的训练硬件、软件版本、训练划分、超参数及导出版本均为`unknown`，不能从模型名推断。

| 模型ID | 来源、revision、许可 | 原始合同与独立运行/结果限制 |
| --- | --- | --- |
| `ccnet` | [HF CCNet](https://huggingface.co/kyereboatengcaleb/palm-ccnet-onnx)，`a20685bdc844e153227a0d7bf7b6bdb3d2da4ff6`；other、research-only | float32灰度`[1,1,128,128]`、`[0,1]`→2048维L2 embedding；技术可运行不授予再分发许可或质量结论 |
| `compnet_tongji_600` | [CompNet](https://github.com/JonnyLewis/compnet)，`21f8b56bcbcb620eafa85eaff5ea1f5a9675f194`；BSD-3-Clause | Tongji 600类；灰度128、非零像素标准化、静态Gabor→512维L2；独立质量/生命周期门 |
| `compnet_iitd_460` | 同一CompNet固定commit与代码许可 | IITD 460类；同形合同，独立checkpoint、数据许可和门禁 |
| `compnet_rest_358` | 同一CompNet固定commit与代码许可 | REST 2016 358类；同形合同，独立checkpoint、数据许可和门禁 |
| `compnet_xjtu_flash_200` | 同一CompNet固定commit与代码许可 | XJTU-UP iPhone 6s Flash 200类；同形合同，独立checkpoint和门禁 |
| `compnet_xjtu_natural_200` | 同一CompNet固定commit与代码许可 | XJTU-UP Natural 200类；同形合同，独立checkpoint和门禁 |
| `ppnet` | [PPNet](https://github.com/xuliangcs/ppnet)，main；CC-BY-NC-4.0 | 灰度128、非零标准化；原forward为logits与成对距离，getFeatureCode为512维；固定来源、区分导出模式 |
| `holzweber_resnet18_tongji` | [Holzweber](https://github.com/holzweber/palmprint-recognition)，main；MIT代码 | RGB224 ImageNet→600类logits；倒数层特征为另一模式；固定来源、权重/数据许可 |
| `holzweber_roi_lanet` | 同一Holzweber来源，main；MIT代码 | 原完整手图变换待审计；运行适配RGB56→theta，不是embedding |
| `lin_dxin_resnet18_pair` | [Lin-Dxin](https://github.com/Lin-Dxin/PalmprintRecognition)，master；NOASSERTION | 两个RGB224 ImageNet→成对特征；许可、固定来源、双输入适配 |
| `ee_prnet` | [Matkowski](https://github.com/matkowski-voy/Palmprint-Recognition-in-the-Wild)，main；NOASSERTION | MatConvNet合同待恢复；权重、许可、导出器 |
| `alignnet_roi_lanet` | 同一Matkowski来源，main；NOASSERTION | 完整手图→ROI变换；权重许可、ROI合同 |
| `kenan_cnn_palmar_veins` | [Kenan](https://github.com/kenanGonnot/cnn_palmar_veins)，main；NOASSERTION | NIR掌静脉500用户logits，原预处理待恢复；核验LFS实体/模态，不并入可见光掌纹 |
| `edcc` | [EDCC](https://github.com/leosocy/EDCC-Palmprint-Recognition)，`c90875837c8bbd9be889dbd42ee51f78c9354683`；MIT | uint8灰度128→code与原生比较分；checkpoint/OM为N/A |
| `mpsnet` | [MPSNet](https://github.com/trungvdhp/mpsnet)，main；MIT | 手机掌静脉饱和度通道→模型特征；固定来源、权重、NTUST数据协议 |
| `pklnet` | [PKLNet](https://github.com/xuliangcs/pklnet)，main；MIT | 完整手图→关键点/ROI；固定来源、权重、适配器 |
| `co3net` | [CO3Net](https://github.com/Zi-YuanYang/CO3Net)，main；NOASSERTION | 输入输出待恢复；许可、checkpoint、合同 |
| `tpa_cnn` | [TPA-CNN](https://github.com/marjanstoimchev/tpa-cnn)，main；MIT | RGB全图与patch双分支→特征/分类；固定来源、任务checkpoint |
| `robust_palm_roi` | [RobustPalmRoi](https://github.com/leosocy/RobustPalmRoi)，master；NOASSERTION | 非受控手图→ROI几何；许可、权重、合同 |
| `glnet` | [GLNet](https://github.com/Ywatery/GLnet)，main；NOASSERTION | 来源不可验证、合同unknown；恢复源码、许可、权重 |
| `palmwildnet` | [PalmWildNet](https://github.com/bingolo/PalmWildNet)，v0.5.0-alpha；NOASSERTION | 视频/手机合同待恢复；固定commit、权重、数据条款 |
| `palmnet` | [PalmNet](https://github.com/AngeloUNIMI/PalmNet)，main；GPL-3.0-only | MATLAB ROI→Gabor-PCA描述子；固定来源、许可集成决定、重实现 |
| `fusionnet` | [FusionNet](https://github.com/AngeloUNIMI/FusionNet)，main；GPL-3.0-only | 掌纹加指内纹理→融合分；多模态不并入单掌纹 |
| `jpfa` | [JPFA](https://github.com/HuikaiShao/JPFA)，main；NOASSERTION | TensorFlow 1.x特征/分类；通用VGG初始化不是任务checkpoint |
| `ddh` | [DDH](https://github.com/HuikaiShao/DDH)，main；NOASSERTION | TensorFlow 1.x→hash；许可、任务checkpoint |
| `kby_palmprint_sdk` | [KBY掌纹](https://github.com/kby-ai/Palmprint-Recognition-Docker)，main；Proprietary | SDK bytes/图像→SDK结果；逐机授权，透明OM导出N/A |
| `kby_palmvein_sdk` | [KBY掌静脉](https://github.com/kby-ai/Palmvein-Recognition-Docker)，main；Proprietary | SDK静脉图→SDK结果；独立模态、授权，OM导出N/A |
| `tencent_palm_ai` | [PalmAI](https://huggingface.co/Tencent-PalmAI/PalmAI)，main；Cloud-Service | 红外双模态云服务；无可验证下载权重，OM导出N/A |

Holzweber三项仍保留在审计候选和历史证据中，但其OM、checkpoint及当前异构运行入口已删除；不再列入当前运行合同。它们的历史ACL smoke只供结果溯源，不能通过活动API再次选择。现有6项运行合同的shape、输出kind、tier与OM哈希以[异构清单](../candidate_runtime_manifest.json)为准；运行适配器不会改写原始合同或解除来源/许可阻断。

## 检测器目录与训练数据

[检测器清单](../detector_manifest.json)保留PicoDet LetterBox `l-320`、`m-320`、`m-416`、`s-320`、`s-416`、`xs-320`、`xs-416`及`nanodet-plus-m-320-palm`，共8类，默认M416。每个模型通过`artifact_variants`分别声明20T和8T的OM路径、字节数与SHA-256；运行目录只选择当前SoC对应制品，不用20T OM代替8T证据。PicoDet输入float32 `[1,3,S,S]`、RGB ImageNet `[0,1]`、cubic LetterBox；输出四层类别分与四层32维DFL，stride `8/16/32/64`、offset `0.5`。NanoDet Plus输入BGR320、`[0,255]`归一化、linear LetterBox，输出`[1,2125,33]`、offset `0.0`；`raw_numerical_gate_ok=false`，质量和数值结果不参与菜单可用性过滤。

依据[单类转换证据](archive/32-single-palm-20t-atc-om-20261123.md)，训练批次为ACE1 `single-palm-v001`，数据为`coco-single-palm-v001`；test为1542图、1543个palm_surface框。train/valid规模、人物/会话隔离、完整训练超参数及硬件软件元组均为unknown。surface3模型已废弃，不可复用其三分类合同。

[发布来源](archive/33-single-palm-usable-model-inventory-20261123.md)为HF `zhouxzh/ascend310-palmprint`，目录`models/single-palm-v001`、revision `851fcb862e61970838fda639503c772a962910ff`，包含历史LetterBox和direct-stretch；后者不在活动清单内。该revision不能套给新增NanoDet Plus。检测器manifest缺少逐项上游URL、不可变训练代码revision和许可证，逐模型来源链仍须核准；OM哈希不能代替来源。

ACE1同步包还含16个训练NanoDet LetterBox ONNX，其中11个legacy和5个Plus变体。这些文件按操作者要求以`offline-bundle`在8T与20T完成逐项ATC、ACL与单图解码烟雾；两板各16项均可转换和执行，但均未通过当前ONNX数值容差，不能加入活动菜单。逐模型合同、OM哈希、输入协议、ACL差异和单图解码边界见[ACE1 NanoDet双板转换与烟雾验证](16-ace1-nanodet-dual-board-conversion.md)。

## 掌心拒绝分类数据与训练

三个候选`palm_reject_efficientnet_b0`、`palm_reject_lcnet_100`、`palm_reject_nanodet_shufflenetv2_x1`共享[项目HF](https://huggingface.co/zhouxzh/ascend310-palmprint) revision `f6e1e709b266345d7f8b3860a741bac3b655ee91`，许可other，仅本地验证，再分发待批准。各自独立完成摄像头、完整链路与质量评估后才能用于相应教学结论。

依据[分类训练证据](archive/36-palm-reject-classifier-20261123.md)，`palm-reject-roi-v005`划分如下。这是数据合同，不是工作台识别率。

| 划分 | palm | reject | 合计 |
| --- | ---: | ---: | ---: |
| train | 3149 | 3598 | 6747 |
| valid | 503 | 78 | 581 |
| test | 694 | 862 | 1556 |

palm为完整掌心；reject含手背、侧面、不支持手势、遮挡、模糊、不确定样本。人物/会话级隔离规则为unknown。RGB检测框转BGR、居中零填充LetterBox416，按NanoDet mean/std归一化。realistic增强含仿射、轻透视、光度、高斯模糊、锐度、JPEG、灰度及水平翻转，不做移除掌心主体的随机裁剪。

每骨干搜索四组`(lr,wd,label_smoothing)`：`(1e-4,1e-4,0.05)`、`(3e-4,1e-4,0.05)`、`(3e-4,5e-4,0.10)`、`(7e-4,5e-4,0.10)`。搜索最多12轮、patience 4，按valid ROC-AUC选择，不读取test；最终最多30轮、patience 8。三骨干均选最后一组。验证阈值按reject误接收不超过2%约束最大化掌心召回；valid仅78个reject，阈值分辨率受限。指标及阈值只见[分类质量](08-validation-and-results.md#掌心分类质量)。

训练代码[ascend310b-palm-detector](https://github.com/zhouxzh/ascend310b-palm-detector) commit `78a35db8cc92f09a87d41478799e02082fc266a5`，导出commit `04db374fa8db1375d34b45fc0db54798e57f0fab`。训练结果HF dataset revision `181489cef17a8c4b5040e46928cb123d8b866740`，数据revision `9860628a461e4c8ced46d147d8dfc5ceb97c2ecf`；20T评测另用`fbe64737c7894abf5ab94df7dc8967144713f96f`，不是可互换的同图批次。

每骨干best.pt导出opset 11，输入images float32 `[1,3,416,416]`，输出logits `[1,2]`、顺序`[palm,reject]`。训练完整硬件软件元组未被摘要充分记录，缺项为unknown。报告在`reports/runs/palm-reject-classifier/20261123-aug-optimization/`，含summary、tuning-summary、日志、checkpoint、SHA256SUMS；哈希/contract由[候选清单](../candidate_manifest.json)及模型旁合同维护。

## 身份训练域与评估隔离

CCNet上游ONNX未提供可核准完整训练划分、优化器、轮数与训练导出链，均为unknown。五个CompNet有独立训练域、checkpoint和静态Gabor导出标记；资产哈希在[候选清单](../candidate_manifest.json)的weights/conversion，原训练划分与超参数为unknown，不能从类别数反推。

Tongji评估不是重训练：`palmprint-verification-v2`，600掌身份、120校准/480测试，每身份2张session-1模板，对4800张session-2查询全配对验证，seed `20260814`；闭集Rank-1仅测试身份，未评估开放集拒识。协议与指标见[身份Tongji验证](08-validation-and-results.md#身份tongji验证)。

本机generation 10注册为匿名人员P-000349左右各5张独立样本，固定查询不参与注册，不是上述训练集。按[注册校准](06-enrollment-and-calibration.md)独立验证，遵守[数据安全](10-data-security-and-retention.md)，不得用固定查询调低阈值后宣布通过。

## 运行检查与独立结果

运行时先检查任务适配器、OM路径、字节数、SHA-256、SoC/算力档和CANN合同；候选测试还检查输入/输出任务合同。通过后模型可以进入相应的识别、候选运行或比较入口，数值和数据集结果不被倒填成运行条件。

来源许可、ONNX合同、ATC、ACL、数值一致性、数据集质量、性能和生命周期分别记录并展示。CCNet的质量问题、五个CompNet的历史PolyU/生命周期故障、PicoDet历史20T结果、NanoDet Plus数值失败及掌心分类器的摄像头域差异，都不能互相替代。未执行为`untested`，前置条件缺失为`blocked`或`unknown`；技术可运行不等于质量、安全或公开再分发许可通过。
