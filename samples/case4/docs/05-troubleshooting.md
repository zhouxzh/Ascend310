# 测试问题台账

本文件是案例4的唯一问题台账。每条ID只对应一个已观察到的故障或风险；修复后保留历史状态，不用后续通过覆盖原始失败。原始日志、真实掌纹图片和模板留在板端受控目录，不进入源码仓库。

## 使用规则

记录问题时至少保存代码版本、模型或制品哈希、SoC/算力档、CANN、输入、命令、退出码和报告路径。问题层级分为设备、驱动/CANN、ATC、模型加载、任务合同、ROI质量、任务质量、性能、UI和测试工具。`Health: Alarm`只作为诊断字段，不能单独判成模型失败。

`resolved`只表示条目描述的故障已有对应回归；`mitigated`表示风险被限制但根因或泛化验证仍未完成；`open`和`blocked`仍应按影响范围阻止相应发布结论。历史`manual_test`是旧版本标签，当前工作台只接受`test`。

## 未关闭问题

| ID | 状态 | 当前结论与后续入口 |
| --- | --- | --- |
| `CASE4-ISS-20261008-01` | `open` | 20T历史PolyU-B批次中五个模型写出JSON后以139退出。只有IITD 460正常退出。 |
| `CASE4-ISS-20261106-01` | `mitigated` | 可见光/红外已按硬件、光谱和物理摄像头隔离；多人员、跨光谱任务质量仍未验收。 |
| `CASE4-ISS-20261115-01` | `open` | seed43双类别NanoDet的首个显著误差放大边界位于FPN首次Resize，独立图在另一块8T板复现。 |
| `CASE4-ISS-20261123-01` | `open` | legacy NanoDet在20T上的mAP明显低于ONNX参考；相关OM不进入活动检测器。 |
| `CASE4-ISS-20261130-02` | `mitigated` | EfficientNet-B0在C922原始RGB框上仍有低置信掌心假通过；严格门会同时造成左掌假拒绝。 |
| `CASE4-ISS-20261130-03` | `open` | CCNet单人左右掌固定基线为`fail_2x2`，左掌同侧分数`0.57685`低于教学阈值`0.60`。 |
| `CASE4-ISS-20261130-04` | `open` | 小基线指向EfficientNet-B0＋CompNet Tongji，但尚无当前人员的独立CompNet模板和校准。 |
| `CASE4-ISS-20261130-11` | `open` | ACE1的16个NanoDet LetterBox ONNX在8T/20T均可ATC和ACL执行，但数值容差通过数为`0/16`。 |
| `CASE4-ISS-20261130-12` | `blocked` | 全候选ONNX campaign受设备层事件和Tongji归档会话结构不符阻断，未形成标准身份指标。 |

### `CASE4-ISS-20261008-01` PolyU-B评测写出指标后异常退出

- 范围：2026年10月8日Ascend310B1 / 20T历史环境，PolyU-B 100个身份、480次查询，NPU混合精度。该批与8T评测独立。
- 预期：评测写出指标并正常退出，运行和清理状态均可追溯。
- 实际：IITD 460以0退出。CCNet及其余四个CompNet在写出JSON后以139退出，同期内核日志有`err_ret=-512`。
- 判定层：进程与设备资源生命周期。现有报告确认退出失败，具体触发点和原因保持`unknown`。
- 证据：6份PolyU JSON已与Git清理前的索引逐份核对哈希。退出码取自清理前Git中的10月8日评测记录。板端原件和指标见[验证结果](08-validation-and-results.md#20t历史候选子集)。
- 回归边界：12月双板的合成ROI单次ACL通过覆盖加载、执行和释放。关闭本问题仍需在适配的PolyU-B协议中复测指标写出后的完整退出过程。

### `CASE4-ISS-20261106-01` 跨光谱隔离

- 环境：Ascend310B4 / 8T可见光与Ascend310B1 / 20T红外，CANN 8.0.0。
- 预期：摄像头、模板、校准和报告按实际光谱、物理摄像头和算力档隔离。
- 原症状：旧实现允许任意`/dev/videoN`进入同一模板和阈值路径，摄像头预约与ACL构造失败后的清理也存在竞态。
- 根因状态：`confirmed`。设备合同和执行资源没有完整进入模板搜索与预约状态转换。
- 当前处理：发现结果增加模态、光谱和准入；模板与校准绑定物理ID、ROI和OM哈希；注册、摄像头和评测增加受控状态转换。
- 回归：静态门、隔离环境和两档摄像头采集通过；真实身份质量、跨光谱模板隔离和长时间服务仍为`untested`。

### `CASE4-ISS-20261115-01` Seed43双类别NanoDet的Resize偏差

- 环境：两块独立Ascend310B4 / 8T、CANN 8.0.0、驱动25.2.0。模型为`35f71933a0629df4338673e1c9a3b0411e778fbc85c22b973cca33f69a267991`对应的双类别ONNX，FP32路径、三组固定输入，容差为`rtol=0.001, atol=0.001`。
- 预期：同一`linear + half_pixel` Resize边界的ONNX与OM输出在容差内。
- 实际：第一次Resize前后平均绝对误差分别为0.0000268和0.007111。第二台8T的独立Resize图0/3通过，MAE为0.0071108；模型可转换并执行。
- 判定层：CANN数值一致性。已定位的现象是首次Resize后的误差放大，底层触发机制保持`unknown`。节点保精度与全图高精度设置未消除误差，未经整图等价验收的静态改写未进入部署。
- 证据与复测边界见[分段定位与独立Resize复现](08-validation-and-results.md#fpn分段定位与独立resize复现)。2026年12月6日已在8T板核对探针原件。该条不覆盖后续单类别LetterBox模型或20T的执行语义。

### `CASE4-ISS-20261123-01` legacy NanoDet任务质量下降

- 环境：Ascend310B1 / 20T，CANN 8.0.0、驱动25.2.0，单类别`coco-single-palm-v001` test 1542图/1543框。
- 预期：同一预处理、DFL解码和NMS下，OM的COCO AP接近ONNX参考。
- 实际：18个legacy NanoDet OM相对ONNX平均下降约`0.210366`；代表模型mixed FP16 AP为`0.49125`，`force_fp32`为`0.49132`。单独改用FP32未恢复检测质量。
- 根因状态：`hypothesis`，怀疑legacy FPN/Resize语义差异，尚未定位到单一算子。
- 当前处理：该批模型不进入活动检测器，不把问题扩展到PicoDet、NanoDet Plus或所有310B。
- 后续：固定ONNX中间边界和完整输出，按算子段定位数值首次显著偏离的位置。

### `CASE4-ISS-20261130-02` 在线掌心假通过

- 环境：Ascend310B4 / 8T、C922、PicoDet-M416、EfficientNet-B0，输入为原始RGB检测框LetterBox到416。
- 预期：手背在身份ROI和模板检索之前被拒绝。
- 实际：实时左手手背曾出现`0.162–0.316`掌心概率，超过模型门限`0.15976`；随后身份分仍低于`0.60`，未接受人员。
- 根因状态：`confirmed`为当前C922数据域存在类别分布重叠；具体泛化边界`unknown`。
- 当前处理：页面和请求显式给出`palm_gate_threshold`；低置信通过不再被写成掌心确认，身份分与掌心概率不融合。
- 剩余边界：需要平衡采集左右掌心/手背样本，报告ROC、FAR和FRR后再决定阈值或重训，不能在固定测试图上反复调参。

### `CASE4-ISS-20261130-03` CCNet固定基线左掌失败

- 环境：Ascend310B4 / 8T、CANN 8.0.0、C922、PicoDet-M416、CCNet、身份阈值`0.60`。
- 协议：人员`P-000349`左右各5张独立注册样本；固定左右掌心查询不参与注册。
- 实际：右掌对右模板`0.74623`接受；左掌对左模板`0.57685`、对右模板`0.53736`，同侧确认失败；两张手背在身份ROI前拒绝。
- 根因状态：`unknown`。当前样本不足以区分模型域偏移、ROI质量、模板质量或阈值问题。
- 当前处理：保留`fail_2x2`，不降低同一固定图阈值。
- 后续：增加独立验证样本并完成阈值校准；固定查询只作为测试集。

### `CASE4-ISS-20261130-04` 小基线模型组合尚不可切换

- 环境与协议：同一8T固定基线，左右各5张内存参考、四张固定查询；不修改持久模板。
- 观察：EfficientNet-B0掌心门四图`4/4`，LCNet-100为`1/4`，NanoDet ShuffleNetV2为`2/4`；六个编码器均给出正确同侧排序，CompNet Tongji的最小同异侧间隔最大，为`0.32800`。
- 根因状态：该结果支持候选选择，但`unknown`部分为当前人员、摄像头和开放集表现。
- 部署阻断：旧CompNet持久模板属于另一人员；必须先为当前人员重建模板并用独立验证集校准。
- 结论：`EfficientNet-B0＋CompNet Tongji 600`是后续验证候选，不是已上线“最佳模型”。

### `CASE4-ISS-20261130-11` ACE1 NanoDet数值门失败

- 环境：Ascend310B1 / 20T与Ascend310B4 / 8T、CANN 8.0.0、`ascend` Python 3.9.25、ATC`allow_mix_precision`。
- 范围：16个本地LetterBox NanoDet ONNX，包含11个legacy和5个Plus契约。
- 实际：两档ATC均为`16/16`，ACL加载、执行、有限输出和清理均`16/16`；ONNX数值容差`rtol=0.03, atol=0.06`均为`0/16`。最大绝对误差约`1.64309–7.22880`。
- 根因状态：`unknown`；数值差异覆盖legacy/Plus、33/45通道和两档硬件，尚不能归因单个算子。
- 当前处理：全部保持离线候选，不进入活动检测菜单。

### `CASE4-ISS-20261130-12` 全候选ONNX campaign阻断

- 环境：同上两档；范围是`models/onnx/`中除ACE1 16项外的24个ONNX。
- 数据：Tongji归档字节数和SHA-256通过，但解压后只有6000张扁平BMP，不满足当前解析器要求的`session1/session2`、12000图和每身份每会话10张。
- 设备：campaign开始后两板均记录`DRV_LPM_FAULT`，按设备门停止；停止前20T记录ATC 14/15成功、8T记录15/16成功。唯一失败均为未脱敏Kenan ONNX的两个`domain_version`字段，sanitized版本可转换成功。
- 当前状态：`blocked`。未生成标准EER、AUC或Rank-1，其他候选保持`untested/blocked`。
- 后续：先恢复设备最小设置探针并取得符合两会话结构、许可可用的Tongji版本，再恢复逐任务验证。

## 当前验收边界

### 掌心与身份链路

2026-12-05双板部署已证明显式`palm_gate_threshold`生效：同一合成图掌心概率为`0.0885046571`时，阈值`0.20`返回`not_palm`，阈值`0.02`返回`no_templates`。这验证了参数来源和分支，不证明掌心/手背泛化准确率。

固定单人基线的右掌查询对右模板得到`0.74623`并接受，左掌查询对左模板得到`0.57685`并拒绝。当前不能通过降低同一固定测试图阈值来宣称通过；需要独立验证集完成身份阈值和左右掌分离校准。

### 模型与转换

当前活动检测器为7个PicoDet LetterBox模型和1个NanoDet Plus-M320人工测试项。NanoDet Plus虽可加载和执行，但`raw_numerical_gate_ok=false`，当前C922任务质量也未验证。legacy NanoDet、ACE1转换批次和direct-stretch模型均不属于活动菜单。

五个CompNet已分别在20T和8T完成ATC、ACL加载、一次执行、有限输出和完整释放。该结果只覆盖转换与生命周期；不替代数值、识别质量、性能或稳定性验收。

### 双板与设备

2026-12-05两档服务均返回`health=ok`、`WORKBENCH_MODE=test`，`/api/bootstrap`列出CCNet和5个CompNet，`/api/model-inventory`实际可运行8项。两档640×480摄像头均完成打开与关闭；没有执行真实掌纹注册质量验收。

8T在测试后发生一次板级重启并记录`DRV_LPM_FAULT`，服务按正式启动脚本恢复后`health=ok`。该事件仍是设备稳定性问题，不能用重启后的健康检查替代长稳测试。20T与8T的模型、摄像头、模板、校准和性能结论始终分档保存。

历史`release-preflight-20261127`曾记录20T板端Python测试`217 passed`和4个依赖弃用警告，但同一预检明确`inference_smoke=not_run`，且使用旧`production`profile和后来删除的direct-stretch检测器。因此该数字只能说明当时的Python测试结果，不能作为当前单`test`模式或NPU推理验收。

## 问题索引

| ID | 状态 | 级别 | 结论 |
| --- | --- | --- | --- |
| `CASE4-ISS-20260911-01` | `superseded` | `blocker` | 旧批次六个CompNet出现`err_ret=-512`；2026-12-05双板重新转换和生命周期回归已取代该批次。 |
| `CASE4-ISS-20261023-01` | `resolved` | `major` | aarch64 V4L2格式偏移导致真实摄像头被过滤；修复偏移后采集和HTTP预览通过。 |
| `CASE4-ISS-20261115-01` | `resolved` | `major` | 实时检测触发和笔记本布局问题已由串行检测、同帧显示和自适应布局修复。 |
| `CASE4-ISS-20261115-02` | `resolved` | `moderate` | 嵌套框通过包含抑制和单目标限制处理；真实遮挡场景仍需人工复核。 |
| `CASE4-ISS-20261115-03` | `resolved` | `major` | 页面高度溢出和注册摄像头会话交接已修复。 |
| `CASE4-ISS-20261116-01` | `resolved` | `major` | 取消运行时左右手推断，检测器只输出单类别手掌框。 |
| `CASE4-ISS-20261122-02` | `superseded` | `major` | 旧外部资产路径和强制校准门已被当前任务适配、显式阈值和教学候选入口取代。 |
| `CASE4-ISS-20261122-03` | `resolved` | `major` | 检测框按采集分辨率到预览分辨率映射，修复高分辨率错位。 |
| `CASE4-ISS-20261122-04` | `resolved` | `major` | 移除双类别左右手自动判断，改为注册时人工选择左掌或右掌。 |
| `CASE4-ISS-20261122-05` | `resolved` | `moderate` | 仅镜像摄像头预览并同步翻转框坐标，不改变模型输入。 |
| `CASE4-ISS-20261122-06` | `resolved` | `major` | 旧三分类掌面模型因人脸和耳部误检退出活动资产。 |
| `CASE4-ISS-20261123-02` | `resolved` | `moderate` | 模板删除改用页面内确认，避免WebView原生确认框失效。 |
| `CASE4-ISS-20261123-03` | `resolved` | `moderate` | 增加分数阈值、NMS、包含抑制和每帧最高分单框限制。 |
| `CASE4-ISS-20261123-04` | `resolved` | `major` | 实时页改用持久摄像头会话，避免高频开关触发UVC断开。 |
| `CASE4-ISS-20261123-05` | `resolved` | `major` | 清理残留浏览器轮询并降低检测/识别频率，恢复空闲CPU。 |
| `CASE4-ISS-20261123-06` | `resolved` | `major` | 修复身份语义、异步竞态、模板删除、候选HTTP和ACL清理。 |
| `CASE4-ISS-20261127-01` | `resolved` | `critical` | 自动注册后台会话全局状态未声明的问题已修复。 |
| `CASE4-ISS-20261127-02` | `resolved` | `high` | 完成会话持久保存`palm_id`，支持登记同一人员另一只掌。 |
| `CASE4-ISS-20261127-03` | `resolved` | `critical` | 模型矩阵改为聚合运行时模型、检测器、候选审计和异构运行候选。 |
| `CASE4-ISS-20261127-04` | `resolved` | `high` | 候选OM路径改从`MODEL_ASSET_ROOT`解析并校验分档制品。 |
| `CASE4-ISS-20261127-05` | `resolved` | `high` | direct-stretch检测器及活动制品已移除。 |
| `CASE4-ISS-20261127-06` | `superseded` | `high` | 当前不再使用旧`manual_test/candidates_only`语义，身份阈值由请求、校准或教学默认值显式给出。 |
| `CASE4-ISS-20261127-07` | `resolved` | `high` | ROI清晰度下限调整为`30.0`，响应展示实际质量值。 |
| `CASE4-ISS-20261127-08` | `resolved` | `high` | 掌心/拒绝分类器接入识别前置门，身份分数独立判定。 |
| `CASE4-ISS-20261129-01` | `resolved` | `major` | 重注册前刷新模板清单，清除失效的`reenroll_palm_id`。 |
| `CASE4-ISS-20261129-02` | `resolved` | `major` | 界面增加帧号、判定时间和`not_palm`专用状态。 |
| `CASE4-ISS-20261129-03` | `resolved` | `major` | 增加人工标记的掌心/手背样本保存接口和按钮。 |
| `CASE4-ISS-20261129-04` | `resolved` | `major` | 删除掌心概率与身份余弦的无依据加权融合。 |
| `CASE4-ISS-20261129-05` | `resolved` | `critical` | 禁止缺失或零身份阈值被前端归一化为`0.0`。 |
| `CASE4-ISS-20261129-06` | `superseded` | `major` | 双掌心门已被当前可编辑单分类器阈值接口取代。 |
| `CASE4-ISS-20261129-07` | `resolved` | `critical` | 实时路径改为一次采集、检测、掌心门、身份检索和预览的同帧事务。 |
| `CASE4-ISS-20261130-01` | `resolved` | `critical` | 掌心分类改用原始RGB检测框，通过后才生成128×128灰度身份ROI。 |
| `CASE4-ISS-20261130-05` | `resolved` | `moderate` | NanoDet Plus 8T制品补入检测器清单并完成单图NPU检测。 |
| `CASE4-ISS-20261130-06` | `resolved` | `critical` | 注册上传结束后在会话锁内复核状态，避免取消后写回。 |
| `CASE4-ISS-20261130-07` | `resolved` | `high` | 前端回收迟到会话，实时重试轮换摄像头和分析令牌。 |
| `CASE4-ISS-20261130-08` | `resolved` | `high` | 已知档位缺少匹配资产时故障关闭，并保留失败runner清理责任。 |
| `CASE4-ISS-20261130-09` | `resolved` | `high` | 活动文档已按当前`test`模式、模型解析、开放路由和阈值元数据重写。 |
| `CASE4-ISS-20261130-10` | `superseded` | `blocker` | 旧资产探针的`acl.rt.set_device=507033`已由2026-12-05双板5/5 CompNet生命周期回归取代；8T `DRV_LPM_FAULT`仍作为稳定性边界记录。 |
| `CASE4-ISS-20261205-01` | `resolved` | `moderate` | 活动文档落后于统一教学模式和开放路由的问题已修复。 |
| `CASE4-ISS-20261205-02` | `resolved` | `major` | 外部资产registry找不到源码根候选清单的问题已修复。 |
| `CASE4-ISS-20261205-03` | `resolved` | `high` | 模型库存不再把缺少文件的双输入、静脉和掌心分类器标为可运行。 |
| `CASE4-ISS-20261205-04` | `resolved` | `high` | 模型比较状态补充独立取消事件，后台任务可正常到达数据集门。 |
| `CASE4-ISS-20261205-05` | `resolved` | `high` | 启动器显式设置摄像头模态和光谱，两档640×480打开与关闭通过。 |
| `CASE4-ISS-20261205-06` | `resolved` | `major` | 删除隐藏掌心阈值并增加请求级`palm_gate_threshold`。 |
| `CASE4-ISS-20261205-07` | `resolved` | `major` | 检测器清单补齐双档制品，两档接口均返回8个检测器。 |

## 新问题记录模板

### 状态与影响

- 状态：`open`
- 级别：`moderate`
- 影响对象：待填写
- 适用硬件与软件：待填写

### 预期行为

待填写。

### 实际症状

待填写。

### 最小复现

待填写。

### 根因状态

`confirmed`、`hypothesis`或`unknown`，并说明证据停在哪一层。

### 修复与回归

待填写修复、未采用方案、前后对照和剩余边界。
