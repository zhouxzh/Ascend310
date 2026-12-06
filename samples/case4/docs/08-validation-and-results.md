# 验证结果与当前限制

本文回答“当前版本已经证明了什么、哪些结果只属于历史制品、还有什么没有验收”。模型目录与数据协议见[模型、数据与训练](07-models-data-and-training.md)，问题状态见[测试问题台账](05-troubleshooting.md)，发布判定见[发布检查表](09-release-checklist.md)。

## 当前结论

`release_manifest.json`当前状态为`release_blocked`。代码、模型和前端已有可运行快照，但源码`git_revision`仍为空，Tongji两会话数据未参与本轮双板评测，真实注册与识别质量、回滚和人工页面验收也尚未完成。因此本仓库不能把当前工作树称为已经公开发布的最终版本。

| 验证层 | 当前结果 | 能说明什么 |
| --- | --- | --- |
| 本地语法与单元测试 | Python `97 passed, 156 skipped` | 代码与可在控制器执行的断言通过；跳过项不能在本地冒充板端通过 |
| 前端测试与构建 | `35 passed`，Vite构建和静态bundle严格校验通过 | UI构建和静态资源合同通过 |
| ATC | 20T重新转换5个CompNet，`5/5`生成OM；8T使用逐档资产并复验 | 给定ONNX和CANN组合可生成对应档位OM |
| ACL生命周期 | 8T、20T各`5/5`完成加载、执行、有限输出和释放 | NPU运行时路径通过，不等于数值或识别质量通过 |
| 服务接口 | 两档`health=ok`、`WORKBENCH_MODE=test` | 服务、模型目录和静态入口就绪 |
| 模型库存 | CCNet＋5个CompNet可运行；库存实际可运行8项 | 文件、任务适配、SoC和CANN合同同时匹配 |
| 检测器 | 两档接口均列出8项，文件哈希通过 | 检测器制品和目录可用；当前摄像头任务质量仍另测 |
| 摄像头 | 两档640×480打开与关闭通过 | V4L2基本链路可用 |
| 数据集比较 | 后台任务可创建，停在Tongji数据完整性门 | 异步任务链路可用；没有生成EER、AUC或Rank-1 |
| 真实任务质量 | `untested`或历史结果 | 不能把模型smoke写成掌纹识别验收 |

## 2026-12-05双板部署

本地回归后，Ascend310B1 / 20T和Ascend310B4 / 8T分别使用独立资产根启动服务。`/api/bootstrap`返回CCNet和5个CompNet，`/api/candidates`加载31项候选，`/api/model-inventory`聚合为39个唯一ID并识别出8项实际可运行。

合成ROI请求验证了三条分支：

- `use_palm_gate=false`跳过掌心分类器并执行身份路径。
- `use_palm_gate=true`执行EfficientNet-B0；掌心概率`0.0885046571`在阈值`0.20`时返回`not_palm`。
- 同一概率在阈值`0.02`时通过掌心门并因无模板返回`no_templates`。

这些结果证明请求阈值没有被隐藏下限改写，不证明掌心分类器在真实用户和摄像头域上达到某个准确率。

旧模板库被复制到新发行目录后，20T读取1个掌模板/5个样本，8T读取2个掌模板/10个样本；源目录未删除。模板迁移只证明存储兼容，不证明模型、ROI或摄像头合同已经完成质量校准。

## 历史数值与任务指标

以下指标来自当前清单登记的既有报告或可核验摘要，用于解释模型能力边界，不是2026-12-05双板服务验收。证据归属如下：

| 指标 | 当前证据来源 |
| --- | --- |
| CompNet数值、Tongji身份与性能 | [候选清单](../candidate_manifest.json)中各模型的`formal_validation` |
| 掌心/拒绝分类 | [候选清单](../candidate_manifest.json)及[异构运行清单](../candidate_runtime_manifest.json) |
| PicoDet与NanoDet合同 | [检测器清单](../detector_manifest.json) |
| 模型文件公开发布 | [公开模型发布记录](07-models-data-and-training.md#公开模型发布记录) |
| UI截图 | 本文“UI截图清单” |

原始报告若未随源码发布，只能保留其已核验摘要和边界；不能仅凭数字重建新的通过结论。

历史通用架构smoke使用随机初始化权重，不属于任何掌纹训练候选。旧汇总曾把4个输出非有限的ResNet18等实验写成`passed`，当前审计已将其纠正为运行时`blocked`；另有15个专门模型因缺权重或输入输出合同而没有执行smoke。这些结果不能用于掌纹质量、模型性能或“310B不支持该架构”的结论。

### CompNet数值一致性

Ascend310B4 / 8T、NPU`mixed_fp16`、Tongji 100样本的ONNX/OM比较：

| 模型 | 最小cosine | 最大绝对误差 |
| --- | ---: | ---: |
| `compnet_tongji_600` | 0.999999285 | 0.0001738444 |
| `compnet_iitd_460` | 0.999999404 | 0.0001734290 |
| `compnet_rest_358` | 0.999997020 | 0.0003762506 |
| `compnet_xjtu_flash_200` | 0.999998212 | 0.0002597477 |
| `compnet_xjtu_natural_200` | 0.999995589 | 0.0004282631 |

该表只说明指定输入合同下的数值接近，不说明当前OM与当前服务端握手后的完整前处理、模板和阈值均通过。

### Tongji身份评测

历史协议为600掌身份、120校准/480测试、每身份2张session-1模板、4800张session-2查询。结果为闭集1:N Rank-1和1:1验证，不覆盖开放集拒识。

| 模型 | EER（%） | AUC | Rank-1（%） |
| --- | ---: | ---: | ---: |
| `compnet_tongji_600` | 2.0625 | 0.998111231 | 96.645833 |
| `compnet_iitd_460` | 3.114583 | 0.996350567 | 94.250000 |
| `compnet_rest_358` | 2.343859 | 0.997569392 | 96.125000 |
| `compnet_xjtu_flash_200` | 3.135417 | 0.996221744 | 93.291667 |
| `compnet_xjtu_natural_200` | 2.583333 | 0.997158580 | 95.187500 |

这些结果不能外推到C922可见光、20T红外、当前人员模板或开放集场景。

### 20T历史候选子集

2026-10-08的Ascend310B1 / 20T实验使用历史Python3.9.2、PyTorch2.1.0、NumPy1.22.4和OpenCV4.10.0，不符合当前统一的Python3.9.25部署基线，只作为历史结果保留。Tongji子集为100身份、20校准/80测试、800查询，每身份两张session-1模板。

| 模型 | Rank-1 | EER | AUC | 校准阈值FAR | 校准阈值FRR |
| --- | ---: | ---: | ---: | ---: | ---: |
| CCNet | 0.20625 | 0.43489 | 0.59579 | 0.41281 | 0.45500 |
| CompNet Tongji 600 | 0.99500 | 0.01500 | 0.99913 | 0.00858 | 0.02188 |
| CompNet IITD 460 | 0.98000 | 0.02500 | 0.99754 | 0.03953 | 0.01813 |
| CompNet REST 358 | 0.97500 | 0.02000 | 0.99864 | 0.02388 | 0.01688 |
| CompNet XJTU Flash 200 | 0.98250 | 0.01750 | 0.99793 | 0.01517 | 0.01750 |
| CompNet XJTU Natural 200 | 0.97750 | 0.01500 | 0.99904 | 0.01235 | 0.01813 |

FAR和FRR使用校准集选出的阈值，再在测试集计算。CompNet Tongji 600闭集Rank-1为99.50%，同一批次的校准阈值仍有约0.86%误接受和2.19%误拒。独立PPNet原件中的满分仅保留为研究探针观察，权重来源与正式评测合同仍待核对。同批性能结果按模型列于[20T早期评测原件](#20t早期评测原件与git归档)。

#### PolyU-B评测及退出状态

该批使用100个身份、480次查询。指标取自6份已核验JSON，退出码取自同期运行记录。

| 模型 | Rank-1 | EER | AUC | 进程退出码 |
| --- | ---: | ---: | ---: | ---: |
| CCNet | 0.14167 | 0.43525 | 0.58563 | 139 |
| CompNet Tongji 600 | 0.99792 | 0.02083 | 0.99835 | 139 |
| CompNet IITD 460 | 0.99792 | 0.01354 | 0.99858 | 0 |
| CompNet REST 358 | 0.99375 | 0.02083 | 0.99850 | 139 |
| CompNet XJTU Flash 200 | 0.99375 | 0.01250 | 0.99934 | 139 |
| CompNet XJTU Natural 200 | 0.99583 | 0.01980 | 0.99837 | 139 |

只有IITD 460在此次子集中完成评测并正常退出。其他五行来自崩溃前已写出的JSON，仅保留用于排障。退出故障见[问题台账](05-troubleshooting.md)中的`CASE4-ISS-20261008-01`。

### 掌心/拒绝分类

20T固定test包含694张palm和862张reject。下表是ACL OM结果。

| 模型 | accuracy | macro-F1 | 掌心误拒 | reject误接收 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 99.1645% | 99.1557% | 0.288% | 1.276% |
| LCNet-100 | 99.1003% | 99.0914% | 0.000% | 1.624% |
| NanoDet ShuffleNetV2 | 98.3290% | 98.3129% | 0.721% | 2.436% |

同图ONNX/OM配对只覆盖Ascend310B1 / 20T、CANN 8.0.0、driver 25.2.0和固定1556图test集。最大概率差与决策变化如下：

| 模型 | 决策一致率 | 最大概率差 | accuracy差 | reject误接收差 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 1.000000 | 0.007891 | 0.000pp | 0.000pp |
| LCNet-100 | 0.999357 | 0.028587 | +0.064pp | -0.116pp |
| NanoDet ShuffleNetV2 | 0.999357 | 0.006211 | -0.064pp | +0.116pp |

1556张图中，EfficientNet-B0无决策变化，LCNet-100和NanoDet ShuffleNetV2各变化1张。LCNet-100的拒绝类误接受由15张降为14张，NanoDet ShuffleNetV2由20张增为21张。旧提交`65861e9`中的分类器报告还记录OM平均/P95耗时，EfficientNet-B0为101.985/105.196ms，LCNet-100为54.037/55.651ms，NanoDet ShuffleNetV2为27.082/27.640ms。计时覆盖单张已解码ROI的ACL执行和Host↔Device拷贝，摄像头、JPEG解码和LetterBox均未计入。

该表是固定数据集的ROI分类结果。C922实时帧使用原始RGB检测框，存在不同的模糊、遮挡、姿态和域偏移；现有问题台账已记录EfficientNet-B0的在线假通过。离线高分不能替代摄像头质量验收，8T也没有对应的完整配对结果。

### PicoDet检测

20T历史评测使用`coco-single-palm-v001` test 1542图、1543个`palm_surface`框，COCO bbox AP IoU 0.50:0.95，`maxDets=100`。

| 模型 | OM AP |
| --- | ---: |
| PicoDet L-320 | 0.668991 |
| PicoDet M-320 | 0.656863 |
| PicoDet M-416 | 0.670389 |
| PicoDet S-320 | 0.652750 |
| PicoDet S-416 | 0.662873 |
| PicoDet XS-320 | 0.641164 |
| PicoDet XS-416 | 0.660646 |

OM AP接近ONNX AP说明该固定集上的汇总检测质量接近。原始张量需单独逐元素检查，C922实时画面、复杂背景、遮挡和多人场景也需要独立数据。

历史双类检测扫描使用1600图、1601个`left_palm/right_palm`框，和当前单类别手掌合同不同。16个NanoDet模型的ONNX AP为`0.635216675–0.681661`，8T/20T OM AP为`0.340920827–0.582933967`。最优`plus-m15-416`的ONNX AP为`0.681661`、OM AP为`0.582934`，8T/20T P50为`25.011/16.523 ms`；最差`legacy-g-416`的OM AP为`0.340921`，相对ONNX下降`0.307479`。两个档位预测一致，但所有模型均出现明显OM AP下降；报告没有逐样本`allclose`字段，不能把16项直接写成“数值门0/16”。

独立PicoDet XS双类批次中，XS-320的ONNX AP为`0.643638`，8T/20T OM均为`0.637463`，P50为`7.647/6.206 ms`；XS-416的ONNX AP为`0.657918`，两档OM均为`0.657978`，P50为`13.329/11.341 ms`。两档原始数值门均为`fail`。在阈值`0.35`、IoU`0.50`时，XS-320为1662框、匹配1572、漏检29、重复10、误检80；XS-416为1634框、匹配1578、漏检23、重复9、误检47。mAP接近不能替代原始张量数值通过。这些历史双类制品不进入当前单类别检测菜单。

### NanoDet人工测试项

`nanodet-plus-m-320-palm`在20T和8T的FP32、mixed FP16四条路径均完成ATC、ACL执行、有限输出和资源释放，但`allclose(rtol=1e-3, atol=1e-3)`全部失败。

| 档位 | 精度 | 最大绝对误差 | 平均绝对误差 |
| --- | --- | ---: | ---: |
| 20T | FP32 | 0.243766 | 0.023380 |
| 20T | mixed FP16 | 0.242814 | 0.023412 |
| 8T | FP32 | 0.243766 | 0.023380 |
| 8T | mixed FP16 | 0.242814 | 0.023412 |

FP32与mixed FP16误差接近，不能归因于单纯FP16量化。中间探针显示stride-8检测头入口已出现最大`0.431532`、平均`0.012268`的误差，误差集中在DFL框回归通道；现有证据只能支持“共享图路径存在数值差异”，尚不能定位到单一算子。跨板OM可以加载和执行，但同样没有通过数值门。

历史固定左掌图在8T返回1框、置信度`0.78366`。该单图结果、跨板执行和原始张量通过是三件事，均不能替代当前C922标注集mAP。

### CCNet 8T历史实验

CCNet ONNX在Ascend310B4 / 8T、CANN 8.0.0、mixed FP16下完成ATC和10次ACL执行，输出`[1,2048]`有限，模型调用P50为`43.202 ms`。使用3个确定性非生物输入比较ONNX与OM，最小cosine为`0.9999924`，最大绝对误差为`0.0003074`；`warmup=50`、`loops=500`、`repeats=5`时模型路径P50为`43.167 ms`，约`23.166 FPS`。

该实验没有完成完整图像前处理、掌纹数据集质量、服务API、模板和摄像头闭环。当时的前处理曾因`Invalid image format`停止，这属于运行环境兼容问题，不能写成CCNet或ACL不支持。

## 固定小基线

以下为历史本地人工基线摘要。真实图片、模板和逐样本结果不随源码发布，仓库内也没有可重新计算的原始文件，因此这些数字只用于记录失败边界，不作为当前发布通过的证据。测试使用`P-000349`左右掌各5张独立注册样本和未参与注册的固定查询图，在8T、CANN 8.0.0、CCNet、PicoDet-M416和身份阈值`0.60`下得到：

| 查询 | 左模板分数 | 右模板分数 | 结论 |
| --- | ---: | ---: | --- |
| 左掌 | 0.57685 | 0.53736 | 同侧低于阈值，失败 |
| 右掌 | 0.47801 | 0.74623 | 右侧排序和接受正确 |

完整2×2结果为`fail_2x2`。该测试只覆盖一名人员、两张掌和四张固定查询图，不是总体准确率，也不得通过在同一固定图上反复降低阈值制造通过。

## 性能证据边界

现有性能记录覆盖ROI编码、ACL模型调用和部分服务接口，但参数、制品和硬件组合并不相同。没有统一的端到端基准，因此不能用一个模型的历史P50推算当前服务FPS，也不能跨8T/20T排名。

| 档位与协议 | 模型P50 | 模型P95 | pipeline P50 |
| --- | ---: | ---: | ---: |
| 8T，`warmup=50`、`loops=500`、`repeats=5`、单线程 | `6.1997–6.2139 ms` | `6.2428–6.2632 ms` | `7.2305–7.2454 ms` |
| 20T历史，`warmup=10`、`loops=100`、`repeats=3`、单线程 | `3.38–3.45 ms` | `3.43–3.51 ms` | `4.70–4.75 ms` |

两张表来自不同协议与板档，只能分别说明当次ROI编码路径，不能据此做板间性能排名。

若发布说明需要性能结论，必须在目标档位重新记录模型、精度、制品哈希、输入尺寸、预处理、H2D/执行/D2H边界、warmup、loops、repeats、线程数、百分位算法和原始报告路径。HTTP、摄像头和UI时延必须单独测量。

## 多批次评测与证据来源

以下记录按测试批次保留。8T和20T结果分别列示。`tmp/`为本机未跟踪工作区，保留路径用于定位材料。Git历史仅用于读取当时提交的记录。分支中的部署文件、实际摄像头质量和原始预测未因整理而重新验证。

### 历史记录的采用范围

| 记录 | 工程用途 | 采用条件 |
| --- | --- | --- |
| 30组单类别检测配对，Seed43完整测试及FPN探针 | 判断任务质量、张量偏差与首个明显误差放大位置 | 单类别、双类别和独立Resize图分别记录，区分输入几何与板型。 |
| 20T的1556图掌心分类同图配对 | 比较分类器误拒、误接受与串行延迟 | 使用固定模型、同图和同阈值。ACE1本地JPEG批次仅记录独立任务结果。 |
| 20T Tongji子集及其重复计时 | 回查候选识别能力和ROI编码耗时 | 适用于该子集和版本。8T历史结果按自身采样规模及计时协议解释。 |
| PolyU-B异常退出、ACL设备诊断和单次烟测 | 定位故障层级，核对可执行性 | 先看退出码和设备状态，再解释运行结果。 |
| PPNet独立探针、旧界面及重复归档 | 追踪模型、界面和历史文件位置 | 保留证据索引，同一批次的报告副本只计一次。 |

### 在线板卡与报告核对

2026年12月6日通过已有SSH主机密钥和`npu-smi info`核验了两块在线板。以下地址记录此次发现时的接口状态。

| 板卡 | 主机名 | 有线SSH入口 | 无线接口 | 驱动与现场状态 |
| --- | --- | --- | --- | --- |
| Ascend310B4 / 8T | `orangepiaipro` | `192.168.1.129`（eth0） | `192.168.1.108`（wlan0） | 25.2.0，Health Alarm |
| Ascend310B1 / 20T | `orangepiaipro-20t` | `192.168.1.128`（eth1） | `192.168.1.81`（wlan0，读取接口确认） | 25.2.0，Health Alarm |

下表板端路径相对于`/home/HwHiAiUser/Documents/Ascend310/`。这次只读清点和提取报告，不重新运行模型。

| 板端来源 | 已读取的报告和核对结果 |
| --- | --- |
| 8T，`deployments/case4/8t/offline-debug-20261116-handed/docs/evidence/handed-seed43-fulltest-8t-20261115/` | `fulltest-comparison.csv`实测SHA-256为`a06e7e57158ecfcdd585324ae6420ec86c3f6148c08f7c1987cc539b44eb5ea9`。包含CUDA参考和5行8T成功制品结果。 |
| 20T，`deployments/case4/20t/13992b9-20t-20261120-case4/docs/evidence/handed-seed43-fulltest-8t-20261115/` | 同名CSV的SHA-256为`a2f60d4d3919de14c0a618f16a233405cde213db939b482ac3dedbdaabef0fb7`，抽查的模式、AP75、AP50–95和P50与8T报告相同，行内执行板型也仍为8T。本文件是另一份归档，不能列为20T任务结果。 |
| 8T，`workspaces/case4/seed43-resize-isolation-8t108-20261115/resize1-isolation/reports/` | `summary.json`哈希`19f196421846c43943a5597d3b014a483e54ca5d52628e421b02127bd6bec226`。3个固定输入，0/3通过容差，独立Resize的MAE为0.0071108186，最大误差0.2197848856。 |
| 20T，`workspaces/case4/palm-reject-classifier-20t-20261126/reports/full-paired-20261126/` | 三份按模型命名的配对JSON均已读取，测试集各为1556张。各模型的ONNX与OM共用同一门限，EfficientNet-B0为0.159762、LCNet-100为0.153162、NanoDet ShuffleNetV2为0.138147。EfficientNet-B0两条路径均为692张掌心正确、2张掌心误拒、851张拒绝正确、11张拒绝误接收。三组配对指标与前文一致。 |
| 20T，`workspaces/case4/nanodet-ace1-offline-bundle-20261130/reports/20t/acl-real-image/` | `acl-summary.json`哈希`60d9e3ffc4c05b42f7df3a387702d91dad279fb6667dbb9ad1ae952cc3364000`。16个变体均执行且数值不同，0个通过容差，0个执行或清理失败。逐模型报告仍在`acl-reports/`。 |
| 各板`deployments/case4/<tier>/case4-teaching-test-20261205/reports/compnet-acl/` | 逐板读取五份CompNet JSON。每份请求执行1次，均通过且输出有限。下表单次测量来自各JSON的`timing_ms.median`，与历史重复计时分开。 |

| CompNet权重 | 8T单次（ms） | 20T单次（ms） |
| --- | ---: | ---: |
| Tongji 600 | 7.088 | 4.204 |
| IITD 460 | 7.015 | 4.145 |
| REST 358 | 6.980 | 4.099 |
| XJTU Flash 200 | 6.958 | 4.010 |
| XJTU Natural 200 | 7.236 | 3.986 |

### 20T早期评测原件与Git归档

2026年10月8日批次的19份JSON原件仍在20T板旧实验目录`/home/HwHiAiUser/palmprint-candidate-campaign-20261008/reports/runs/`。逐份核对后，19份的SHA-256均与清理前提交`65861e9`的`samples/case4/docs/evidence/model-result-source-index.json`中`board310b1_20261008`条目一致。原件包含7份Tongji报告（含独立PPNet探针）、6份PolyU报告和6份性能报告。

| CompNet Tongji 600报告 | SHA-256 |
| --- | --- |
| `eval_compnet_tongji_600_npu_tongji.json` | `7b18e1c5b6bafe63da41dcbe3a352f0be330514b2a66053a51acb17f61361b58` |
| `eval_compnet_tongji_600_npu_polyu.json` | `e2393a21e5dc26c7e5f7be66d0fbebf3adccfce7f608905bf4c66c3127b449b3` |
| `perf_compnet_tongji_600_npu_mixed_fp16_t1.json` | `aec0a118d7b29a129f63ecc5bd5411b0b8616887ce60027bdda7d266ac79bb1f` |

同批六个模型的性能报告均记录`mixed_fp16`、预热10次、每轮100次、共3轮。下表是各自报告中的纯模型P50、P95和ROI编码流程P50，单位为毫秒。该批Tongji和PolyU任务协议及退出状态见前文。PolyU的JSON写入成功不能替代进程成功退出。

| 模型 | 模型P50 | 模型P95 | ROI编码流程P50 |
| --- | ---: | ---: | ---: |
| CCNet | 34.407 | 35.825 | 35.316 |
| CompNet Tongji 600 | 3.420 | 3.508 | 4.735 |
| CompNet IITD 460 | 3.449 | 3.487 | 4.752 |
| CompNet REST 358 | 3.388 | 3.437 | 4.738 |
| CompNet XJTU Flash 200 | 3.400 | 3.470 | 4.725 |
| CompNet XJTU Natural 200 | 3.384 | 3.434 | 4.701 |

早期8T的600身份Tongji评测和重复计时报告尚未定位。它们的文件名与部分20T原件相同，但候选清单登记的SHA-256不同。8T数值和性能指标仍按候选清单保存。

2026年12月5日的`cb5cbbb`从案例4工程文档目录删除73项，其中30项为JSON，可从其父提交`65861e9`读取。之后`d9162b3`删除剩余5项归档及证据索引文件，可从`d9162b3^`读取。Seed43的两份CSV和26份JSON更早随`783276a`移出工作树，仍可从`783276a^`读取。Git索引中有些条目只存路径、字节数和哈希，具体原件需按记录的存储位置核对。

### 历史批次与来源

| 记录 | 已核对的来源 | 可复核的证据 |
| --- | --- | --- |
| 2026-08至10月，身份模型和设备预检 | [候选清单](../candidate_manifest.json)的`formal_validation`，Git `0ad167f:samples/case4/docs/evidence/candidate-campaign-20260910.md`，Git `d9162b3^`下的`docs/archive/05-candidate-weight-download-and-310b1-evaluation-20261008.md` | 8T的Tongji数值、身份指标和计时摘要，20T两会话子集结果。CompNet逐次报告按清单中的`board_filename`和SHA-256在原板侧查找。 |
| 2026-11-15，seed43双类别NanoDet | Git `0ad167f:samples/case4/docs/evidence/`下的`handed-seed43-five-precision-20261115/`、`handed-seed43-fulltest-8t-20261115/`和`handed-seed43-fpn-boundary-20261115/` | 五种精度转换状态、1600图的任务指标、逐段张量误差、独立Resize探针。部分逐图预测文件只留路径、哈希和计数。 |
| 2026-11-23，20T单类别检测 | 本机`tmp/single-palm-20t-20261123/summary.csv`及同目录JSON | 30组ONNX与OM配对AP、计时、哈希和转换结果。 |
| 2026-11-23至26，掌心分类器 | 本机`tmp/case4-20261122/palm-reject-classifier-results-20261123/summary.json`、`matrix-events.jsonl`及日志，Git `cb5cbbb^`下的`docs/archive/39-palm-reject-classifier-ace1-20t-comparison-20261126.md` | 初训CUDA结果和后续20T固定集分类配对。按权重和协议分别解释。 |
| ACE1 NanoDet双板批量诊断 | [双板制品清单](../models/om/ace1_nanodet_dual_board_manifest.json)，本机`tmp/case4-8t-20261127/ace1-nanodet-artifact-sync/`和`ace1-nanodet-real-image-references-20261130/` | 双板ACL逐模型报告、16份固定输入及ONNX输出NPZ。16个变体各自的OM误差已按板列出于制品清单。 |
| 2026-11-30，全候选停止与设备复测 | 本机`tmp/case4-candidate-campaign-20261130/partial-atc-matrix.json`，Git `cb5cbbb^`下的`docs/13-all-candidate-onnx-campaign.md`和`docs/evidence/board-refresh-20261130.md` | 20T记录15项ATC，14成功、1失败；8T记录16项，15成功、1失败。两档生命周期探针在`acl.rt.set_device=507033`停止，未进入加载和模型执行。Tongji归档哈希匹配，但扁平6000张BMP缺少两会话数据合同。 |
| 2026-12-02，CANN7目标板 | Git `cb5cbbb^:samples/case4/docs/14-cann7-8t-target-deployment-20261202.md` | 8T CANN7.0.0 / 驱动23.0.0，CCNet、PicoDet-M416、EfficientNet-B0均完成分进程ATC与ACL烟测。重入ACL的进程边界单独记录。未测数值等价与真实摄像头质量。 |
| 2026-12-04至05，CANN8课堂链路 | 本机`tmp/case4-dualboard-deploy-20261204/`、`tmp/case4-refactor-20261205/final-acceptance-summary.json`，Git `cb5cbbb^`下的`docs/15-dualboard-cann8-deployment-20261204.md` | 两板独立OM及接口记录。12月4日两板合成无手图均返回0框，检测阶段20T约50.11ms、8T约45.00ms，各为单次。20T曾实际读取640×480摄像头帧，检测约48.12ms、0框，8T当时在工作台中未找到相机。随后12月5日完成两档摄像头开关及模型生命周期验证，未完成真实任务质量和Tongji复测。 |

### 20T单类别检测的全部配对评测

2026年11月23日，Ascend310B1 / 20T、CANN 8.0.0、驱动25.2.0，固定`coco-single-palm-v001`的1542张图和1543个标注框。以下数据由本机`tmp/single-palm-20t-20261123/summary.csv`提取，`ΔAP = OM AP − ONNX AP`。LetterBox与直接缩放按模型ID保留。P50为该批记录的ACL计时，不含网页链路，CSV另存P95和制品哈希。

| 模型与输入几何 | ONNX AP | OM AP | ΔAP | ACL P50（ms） |
| --- | ---: | ---: | ---: | ---: |
| `picodet-letterbox-picodet-l-320` | 0.671501 | 0.668991 | -0.002510 | 25.890 |
| `picodet-letterbox-picodet-m-416` | 0.670704 | 0.670389 | -0.000315 | 46.970 |
| `picodet-letterbox-picodet-s-416` | 0.666351 | 0.662873 | -0.003478 | 34.982 |
| `picodet-letterbox-picodet-xs-416` | 0.659987 | 0.660646 | +0.000659 | 32.961 |
| `picodet-letterbox-picodet-m-320` | 0.659540 | 0.656863 | -0.002677 | 25.645 |
| `nanodet-letterbox-legacy-efficientlite2-512` | 0.652365 | 0.491255 | -0.161110 | 52.338 |
| `nanodet-letterbox-legacy-repvgg-a0-416` | 0.647141 | 0.394950 | -0.252191 | 17.728 |
| `picodet-letterbox-picodet-s-320` | 0.655992 | 0.652750 | -0.003243 | 19.788 |
| `nanodet-letterbox-legacy-efficientlite1-416` | 0.650089 | 0.449058 | -0.201031 | 25.744 |
| `nanodet-letterbox-legacy-m-320` | 0.643513 | 0.435884 | -0.207629 | 9.398 |
| `nanodet-letterbox-legacy-g-416` | 0.645204 | 0.378159 | -0.267044 | 13.034 |
| `picodet-letterbox-picodet-xs-320` | 0.642089 | 0.641164 | -0.000926 | 21.028 |
| `nanodet-direct_stretch-legacy-efficientlite1-416` | 0.641338 | 0.432354 | -0.208984 | 27.289 |
| `nanodet-letterbox-legacy-efficientlite0-320` | 0.640475 | 0.477188 | -0.163287 | 11.800 |
| `nanodet-letterbox-legacy-m05-320` | 0.619694 | 0.388880 | -0.230815 | 11.261 |
| `picodet-direct_stretch-picodet-m-320` | 0.635089 | 0.634169 | -0.000921 | 15.187 |
| `nanodet-letterbox-legacy-m15-320` | 0.621437 | 0.406075 | -0.215362 | 11.782 |
| `nanodet-direct_stretch-legacy-efficientlite0-320` | 0.632148 | 0.428790 | -0.203358 | 11.899 |
| `picodet-direct_stretch-picodet-s-416` | 0.631718 | 0.626936 | -0.004782 | 17.897 |
| `picodet-direct_stretch-picodet-s-320` | 0.628315 | 0.618837 | -0.009478 | 8.645 |
| `nanodet-direct_stretch-legacy-m05-320` | 0.627626 | 0.399287 | -0.228340 | 10.178 |
| `picodet-direct_stretch-picodet-xs-416` | 0.626974 | 0.627812 | +0.000837 | 14.041 |
| `nanodet-direct_stretch-legacy-g-416` | 0.626709 | 0.300110 | -0.326599 | 15.835 |
| `nanodet-letterbox-legacy-transformer-320` | 0.607106 | 0.389840 | -0.217266 | 9.558 |
| `nanodet-direct_stretch-legacy-transformer-320` | 0.617756 | 0.439990 | -0.177767 | 10.811 |
| `nanodet-direct_stretch-legacy-repvgg-a0-416` | 0.617964 | 0.417699 | -0.200265 | 18.191 |
| `picodet-direct_stretch-picodet-xs-320` | 0.616993 | 0.611723 | -0.005271 | 7.679 |
| `nanodet-direct_stretch-legacy-m-320` | 0.613022 | 0.383587 | -0.229435 | 6.883 |
| `nanodet-direct_stretch-legacy-m15-320` | 0.608040 | 0.417758 | -0.190282 | 11.795 |
| `nanodet-direct_stretch-legacy-efficientlite2-512` | 0.607629 | 0.501813 | -0.105817 | 44.375 |

12项PicoDet的平均ΔAP为−0.002675，范围−0.009478至+0.000837。18项Legacy NanoDet的平均ΔAP为−0.210366，范围−0.326599至−0.105817。两组均含LetterBox和直接缩放，差异仅描述这一批制品，无法单独归因于主干架构或输入几何。

### Seed43双类别NanoDet精度对照

8T运行CANN 8.0.0、驱动25.2.0；参考为ONNX Runtime 1.23.2 CUDA。固定`float32[1,3,320,320]`、BGR直接缩放，输出`[1,2125,34]`。1600张图、1601个对象，标注由MediaPipe生成。OM计时含设备上传、执行、同步和回传。20T未执行本批。数据来自Git `0ad167f`的`fulltest-comparison.csv`与`five-precision-summary.csv`。

| 后端与模式 | AP50–95 | AP50 | AP75 | P50（ms） | 状态 |
| --- | ---: | ---: | ---: | ---: | --- |
| CUDA ONNX | 0.675698 | 0.985598 | 0.826200 | 3.002 | 参考 |
| 8T `force_fp32` | 0.560804 | 0.980243 | 0.597313 | 18.231 | 执行完成，数值未通过 |
| 8T `allow_fp32_to_fp16` | 0.560754 | 0.980232 | 0.597444 | 18.152 | 同上 |
| 8T `force_fp16` | 0.560799 | 0.980262 | 0.598347 | 8.615 | 同上 |
| 8T `allow_mix_precision` | 0.560799 | 0.980262 | 0.598347 | 8.771 | 同上 |
| 8T `force_fp32`＋`high_precision_for_all` | 0.560804 | 0.980243 | 0.597313 | 18.317 | 高精度补充探针，数值未通过 |
| 8T `must_keep_origin_dtype` | — | — | — | — | 初始精度扫描ATC退出码255，未生成OM |

混合精度的分类通道MAE为0.000943，DFL通道为0.095734。按分数0.35、IoU 0.50统计，CUDA参考漏检23个、非重叠假阳性22个，成功执行的各8T模式漏检37个、非重叠假阳性50个。AP50变化约−0.0053，AP75变化约−0.228，反映严格定位更易受到框回归偏差影响。

### FPN分段定位与独立Resize复现

同一seed43模型在3张固定样本上以FP32比较中间边界。首次显著放大位于FPN的`linear + half_pixel` Resize，数据来源为Git `0ad167f:samples/case4/docs/16-handed-nanodet-fpn-boundary-diagnosis-20261115.md`及对应`fpn_topdown/summary.json`。

| 边界 | 平均绝对误差 | 最大绝对误差 |
| --- | ---: | ---: |
| 首次上采样前，10×10 | 0.0000268 | 0.000631 |
| 首次Resize后，20×20 | 0.007111 | 0.220018 |
| 第一次自顶向下融合后，20×20 | 0.009591 | 0.238765 |
| 第二次Resize后，40×40 | 0.018284 | 0.387894 |
| 第二次自顶向下融合后，40×40 | 0.029356 | 1.104874 |
| 第二块8T，独立第一次Resize | 0.0071108 | 0.219785 |

节点保精度和全图高精度策略均未消除已观测差异。静态算术改写在独立图近似等价，嵌入整图后只有19/1600满足设定容差，未部署。定位结论限定于该直接缩放双类别制品的特定Resize合同和310B4/CANN8路径，底层触发机制未确定。当前单类别LetterBox模型的检测头探针仍独立记录。

### 掌心分类器CUDA初训与后续20T评测

2026年11月23日初训使用ACE2 CUDA、batch 64、seed 43，输入是416×416 BGR居中补边图像。训练、验证、测试分别有6747、581、1556张。阈值由验证集选择。来源为本机`palm-reject-classifier-results-20261123/summary.json`。这些是初训checkpoint与阈值的结果，后续20T固定集的三分类器配对结果见前文，具体制品与阈值应按各自清单追踪。

| 模型 | 选择的轮次 | 验证阈值 | 测试准确率 | 测试macro-F1 |
| --- | ---: | ---: | ---: | ---: |
| EfficientNet-B0 | 7 | 0.050 | 98.07% | 98.05% |
| LCNet-100 | 6 | 0.185 | 96.08% | 96.06% |
| NanoDet ShuffleNetV2 | 3 | 0.065 | 92.29% | 92.28% |

## 当前未完成项

- 固定公开Git commit尚未写入发布清单，未完成从干净克隆重建。
- Tongji数据未形成符合当前两会话解析合同的评测现场，EER、AUC和Rank-1没有本轮新结果。
- 真实摄像头下的多人员注册、左右掌分离、阈值校准、误接受和误拒绝尚未验收。
- 掌心/手背分类器仍存在C922域偏移和低置信假通过。
- ACE1 NanoDet转换批次数值门`0/16`，全部保持离线。
- 全候选ONNX campaign被设备层事件和数据集结构问题阻断。
- 8T在测试后发生`DRV_LPM_FAULT`，长期稳定性未验证。
- 回滚、移动端/触屏人工操作和最终页面验收仍由发布检查表约束。

## UI截图清单

2026-08-16的合成截图使用1920×1080视口、确定性几何合成ROI和`SYNTHETIC-UI-TEST`匿名模板，截图后清空测试模板库，不包含真实人脸或掌纹。当前`app.py`的SHA-256为`be5e26115978970e4dc9f94baf886ba12691b6ed6afdd86b19624cb9762e2578`，截图清单记录的JavaScript SHA-256为`f7cd911ffb751c58adc39474c1c958a863e8b37e0c2b82d6267143f9f96e4151`；截图字节与清单一致。六个文件虽然使用`.png`扩展名，实际编码为JPEG，因此它们只用于展示历史UI状态，不能证明当前前端bundle或图像编码合同。

| 截图 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `palmprint-ui-react-live-idle-1920x1080.png` | 107225 | `d6a5551fa89b963384bd3d2f04288bd7ed4be01b2898e5927d8c59c0de395d1b` |
| `palmprint-ui-react-live-result-1920x1080.png` | 132981 | `7938fe4a5b333abda443524c44a93ce3a254946b7fd755504aa7fbf0ff0f3bd8` |
| `palmprint-ui-react-enrollment-samples-1920x1080.png` | 137760 | `58fe9110c69166b9c2a51d86817d82b46281d1d090f7ed2cfa4d20fcc2725a91` |
| `palmprint-ui-react-template-management-1920x1080.png` | 90322 | `a2b7892732f2d51317ebf878cdeb53fb159c7a47fe6ce29a3753cb4a10833bf3` |
| `palmprint-ui-react-evaluation-1920x1080.png` | 135627 | `d727e9fec1a6dcda482303052aea6dba406ee7edd4f8919931202f4d0f8c2501` |
| `palmprint-ui-react-system-status-1920x1080.png` | 170503 | `0305e38a8a93b2e86787af4ff5985781146266e6c2cd8e5851a03b96ade6fa46` |

任何真实掌纹图片、模板或embedding都不得作为公开证据附件。
