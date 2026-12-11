---
marp: true
theme: ascend310
paginate: true
size: 16:9
author: "周贤中"
email: "zhouxzh@gdut.edu.cn"
header: "《昇腾310B实战》教材配套演示"
footer: "案例 4：掌纹识别"
---

<!-- _class: cover -->

# 案例 4：掌纹识别

<div class="byline">从手部检测到左右掌登记与查询</div>
<div class="byline">周贤中 · zhouxzh@gdut.edu.cn</div>

<div class="source"><a href="https://310b.cn/experiment/case4.html">配套教程</a> · <a href="https://github.com/zhouxzh/Ascend310/tree/main/samples/case4">配套代码</a></div>

<!--
先请学生想一想，为什么摄像头画面里有手，工作台仍可能查不到身份。
-->

---

<!-- _class: center -->

## 摄像头拍到的是整幅画面

- 一幅画面里可能有背景、手背和模糊的手部区域。
- 实验任务是为同一个匿名编号登记左右掌，再用新画面查询。
- 查询时观察检测框、本帧状态和匹配结果。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-problem">配套教程</a></div>

<!--
从光照、角度和运动模糊三个常见因素引出识别流程。
-->

---

<!-- _class: visual -->

## 一帧图像怎样得到识别结果

<img src="../experiment/img4/palmprint-minimal-loop.png" alt="手部检测、掌心判断、ROI检查、特征提取和模板比较" style="max-height: 430px" />

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-problem">配套教程</a></div>

<!--
没有检测框时，先用本帧提示区分没有检测到手、掌心被拒绝和分析失败。
-->

---

<!-- _class: center -->

## 三个模型的输入和输出

| 模型 | 输入 | 输出 |
| --- | --- | --- |
| PicoDet / NanoDet | 整幅图像 | 手部框与分数 |
| 掌心分类器 | 裁出的手部区域 | 掌心或拒绝的分数 |
| CCNet / CompNet | 合格的掌心区域 | 用于比较的特征向量 |

掌心阈值决定是否继续处理，身份阈值决定相似度是否达到匹配条件。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-model-contracts">配套教程</a></div>

<!--
课堂使用的单类别检测器定位手部，登记时由操作者确认左右掌。CCNet 输出 2048 维，CompNet 输出 512 维。
-->

---

<!-- _class: visual -->

## 边框怎样映射回原图

<img src="../experiment/img4/palmprint-letterbox.png" alt="LetterBox 等比例缩放、填充与边框坐标恢复" style="max-height: 430px" />

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-detector-role">配套教程</a></div>

<!--
先减去填充，再除以统一的缩放比例。用步长为 8 的网格举例，预测偏移一格对应输入图像的 8 个像素。
-->

---

<!-- _class: center -->

## 边框偏移会影响 AP75

在同一批 1600 张图像上，用相同预处理和解码方法比较 NanoDet 转换前后的结果。

| 指标 | ONNX | 混合精度 OM |
| --- | ---: | ---: |
| AP50 | 0.9856 | 0.9803 |
| AP75 | 0.8262 | 0.5983 |

AP75 要求预测框与标注框的重合度达到 0.75，框住手部的边缘偏移也可能影响判定。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-nanodet-decode-error">配套教程</a></div>

<!--
这组左右掌实验使用直接缩放输入。LetterBox 是上一页的坐标恢复示例。逐层转换误差留到实测部分讲解。
-->

---

<!-- _class: center -->

## 准备工作台和摄像头

1. 接好开发板摄像头，打开教师提供的工作台地址。自行启动时，从对应板型的发行目录运行启动脚本。
2. 在「系统状态」点「刷新检查」，确认显示「服务正常」，并找到摄像头。
3. 在「实时识别」确认课堂指定的检测、特征和掌心分类模型可选。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-classroom-access">配套教程</a></div>

<!--
自行启动入口为教程「自行启动工作台」。8T 与 20T 使用相应的 OM。拍摄前取得参与者同意。
-->

---

<!-- _class: visual -->

## 先观察本帧状态

<img src="../experiment/img4/palmprint-ui-live-20t.png" alt="20T 工作台的合成手形、检测框和本帧状态" style="max-height: 390px" />

图中的合成手形用于练习读框和本帧提示。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-live-panel">配套教程</a></div>

<!--
选定摄像头并开启「执行掌心判断」。观察无手、伸入掌心、移出手掌三次变化。「最近确认」保留上一次匹配结果。
-->

---

<!-- _class: visual -->

## 为同一个编号登记左右掌

<img src="../experiment/img4/palmprint-ui-enrollment-20t.png" alt="掌纹注册页的手掌侧别、注册方式和采集进度" style="max-height: 390px" />

左掌保存后点「继续登记右掌」，两侧各采满 5 张。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-enrollment">配套教程</a></div>

<!--
选「新人员」「左掌」「自助自动保存」，显示名留空，点「开始自动采集」。登记右掌前确认人员编号未变。完成后在模板管理中核对左右两份模板。
-->

---

<!-- _class: center -->

## 用新画面查左掌、右掌和手背

1. 回到「实时识别」，沿用登记时的掌纹特征模型。
2. 左右掌各重新采集一次，记录本帧判定、候选掌侧、相似度和身份阈值。
3. 再换手背查询，观察流程是否在掌心判断处停止。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-independent-queries">配套教程</a></div>

<!--
界面未给出的字段写「界面未显示」。记录本帧状态。实验结束后清理本次测试图像和模板。
-->

---

<!-- _class: center -->

## 正确模板排第一，仍可能未匹配

8T 上用 CCNet 登记左右掌各 5 张，再用新图查询，身份阈值设为 **0.60**。

| 查询 | 相似度 | 判定 |
| --- | ---: | --- |
| 右掌对右模板 | 0.74623 | 通过 |
| 左掌对左模板 | 0.57685 | 低于阈值 |
| 左掌对右模板 | 0.53736 | 排在左模板之后 |

排查时依次看检测框、掌心提示和身份分数。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-recognition-limitations">配套教程</a></div>

<!--
这是单人例子。框偏、掌心误拒、输入变化和模板覆盖不足都值得检查。总体识别表现需要独立样本评估。
-->

---

<!-- _class: visual -->

## 怎样看模型是否就绪

<img src="../experiment/img4/palmprint-ui-evaluation-20t.png" alt="20T 工作台模型测试页及模型比较区" style="max-height: 390px" />

先看模型是否可运行，再看评测数据集是否可用。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-model-testing-page">配套教程</a></div>

<!--
「可运行」表示任务适配、模型输入和输出格式、模型文件、SoC 和 CANN 条件都满足。截图中的 unavailable 表示该组所需数据尚未展开。
-->

---

<!-- _class: visual -->

## 检测：转换前后的边框 AP

<img src="../experiment/img4/palmprint-nanodet-ap.png" alt="NanoDet ONNX 与 8T、20T OM 的边框 AP 对照" style="max-height: 430px" />

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-nanodet-results">配套教程</a></div>

<!--
这组 NanoDet 评测区分左右掌。两板 OM 预测一致。课堂 PicoDet 的单类别评测使用另一批数据，分数不能直接排名。完整的 16 个变体误差对照见教材。
-->

---

<!-- _class: visual -->

## 掌心判断：看两种错误率

<img src="../experiment/img4/palmprint-palm-gate-metrics.png" alt="掌心分类器的准确率、掌心误拒率和拒绝类误接受率" style="max-height: 430px" />

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-palm-gate-tradeoff">配套教程</a></div>

<!--
用 694 张掌心 ROI 和 862 张拒绝类 ROI 解释两种错误。LCNet-100 较少误拒掌心，也较常放过拒绝类。
-->

---

<!-- _class: visual -->

## 身份匹配：排序和阈值各回答什么

<img src="../experiment/img4/palmprint-tongji-20t-subset.png" alt="CCNet 和五个 CompNet 权重在 20T Tongji 子集上的指标" style="max-height: 430px" />

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-tongji-20t">配套教程</a></div>

<!--
800 次查询中，CCNet 的 Rank-1 为 20.63%，CompNet Tongji 600 为 99.50%。Rank-1 说明正确模板排第一的比例。将相似度与校准阈值比较时，再看误接受率和误拒率。
-->

---

<!-- _class: visual -->

## 耗时：先看计时从哪里开始

<img src="../experiment/img4/palmprint-acl-smoke-latency.png" alt="课堂三个模型在 8T 与 20T 上的单次 ACL 耗时" style="max-height: 430px" />

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-board-latency">配套教程</a></div>

<!--
计时包含执行、同步和输出回传，摄像头采集、解码和网页请求另计。单次试运行只能说明这次的耗时。
-->

---

<!-- _class: center -->

## 根据本帧结果定位问题

- 没有框：检查采集输入、画面和本帧提示。
- 掌心未通过：检查掌心朝向和掌心阈值。
- 没有身份候选：检查模板是否存在，以及模型与精度是否一致。
- 有候选但未匹配：比较相似度和身份阈值。

<div class="source"><a href="https://310b.cn/experiment/case4.html#src-experiment-case4-transfer">配套教程</a></div>

<!--
请学生选一条重新采集的查询记录，说明通过了哪些步骤、最终停在哪一步，并说出下一次要检查什么。
-->
