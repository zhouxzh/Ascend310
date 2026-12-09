---
marp: true
theme: ascend310
paginate: true
size: 16:9
author: "周贤中"
email: "zhouxzh@gdut.edu.cn"
header: "《昇腾310B实战》教材配套演示"
footer: "案例 2：目标跟踪检测"
---

<!-- _class: cover -->

# 案例 2：目标跟踪检测

<div class="byline">周贤中 · zhouxzh@gdut.edu.cn</div>

## 检测看见目标，跟踪维持身份


<div class="source">依据：<a href="https://310b.cn/experiment/case2.html">src/experiment/case2.md</a>；实现：<a href="https://github.com/zhouxzh/Ascend310/blob/main/samples/case2/README.md"><code>samples/case2</code></a></div>

<!--
本案例先做单帧检测，再把检测结果送入DeepSORT风格跟踪器。课程重点是职责边界、身份关联和各阶段的验证结果。
-->

---

<!-- _class: center -->

## 本讲目标与路线

- 分清检测与跟踪各自回答的问题
- 理解 SSD 解码、NMS 与轨迹生命周期
- 用同一协议设计基准与参数实验
- 说明单帧截图的结论范围

> 本讲步骤：检测目标 → 关联轨迹 → 设计基准 → 说明未验证项

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html"><code>src/experiment/case2.md</code></a></div>

<!--

-->
---


<!-- _class: section -->

# 01

## 检测、跟踪与轨迹

---

<!-- _class: center -->

## 为什么视频里还要做跟踪

- 以道路视频为例，统计通过路口的车辆时，同一辆车通常会出现在几十帧里。逐帧数框会反复计数。
- 跟踪器给同一辆车沿用一个轨迹编号。要统计过线次数，可以检查每条轨迹是否从计数线的一侧移动到另一侧。
- 两辆车交叉、目标暂时被遮住或检测器漏掉一帧时，编号可能中断或互换。这些现象可以用同一段视频反复观察。

---

<!-- _class: center -->

## 多目标跟踪的方法演进

| 方法 | 怎样把当前帧的框接到旧轨迹 |
| --- | --- |
| 运动预测 | 根据已经观察到的位置和速度，估计目标下一帧在哪里 |
| SORT | 用卡尔曼滤波预测位置，再综合各轨迹和检测框的匹配代价进行一对一分配 |
| DeepSORT | 加入外观特征，给交叉和遮挡后的匹配增加一项判断依据 |

本案例使用运动预测和几何匹配理解基本流程。外观重识别需要额外提取特征，长时间遮挡后的身份恢复也需要单独测量。

<div class="source">依据：案例2正文「用检测框预测和更新轨迹」。</div>

---

<!-- _class: center -->

## 预测框怎样接到当前帧的检测框

假设上一帧有轨迹7和轨迹12。卡尔曼滤波先预测它们在当前帧的位置。检测器此时给出了框A和框B。

| 预测轨迹 | 与框A的IoU | 与框B的IoU |
| --- | ---: | ---: |
| 轨迹7 | **0.72** | 0.18 |
| 轨迹12 | 0.24 | **0.67** |

IoU是重叠面积除以并集面积，越接近1表示框重叠越多。本例可把A接到轨迹7、B接到轨迹12，再用检测位置更新轨迹。多辆车同时入镜时，用匈牙利算法从所有候选配对中选择一组一对一匹配。

<div class="source">表中数字为课堂示例。</div>

---

<!-- _class: center -->

## 检测回答“在哪”，跟踪回答“是谁”

| 问题 | 检测器 | 跟踪器 |
|---|---|---|
| 当前帧有什么 | 类别、框、分数 | 读取检测结果 |
| 跨帧是否同一目标 | 不处理 | 维护稳定ID |
| 遮挡后如何续上 | 不处理 | 运动预测与关联 |
| 输出 | 单帧框集合 | 带ID的轨迹 |

检测质量直接约束跟踪上限，但跟踪ID不能从单张检测框推导。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h4"><code>src/experiment/case2.md</code>「目标跟踪对时序关联的要求」</a></div>

<!--
先用问题区分检测和跟踪。只有检测框没有时间关联，就不会产生稳定ID。
-->

---

<!-- _class: visual -->

## 从视频帧到检测再到轨迹

![案例2程序流程图](../experiment/img2/流程图.png)

<div class="source">图片：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/experiment/img2/流程图.png"><code>src/experiment/img2/流程图.png</code></a>；出处：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h1"><code>src/experiment/case2.md</code>「教程定位」</a></div>

<!--
按读取、预处理、NPU推理、解码、NMS、跟踪关联和绘制带读。检测入口和跟踪入口共享前半段，从检测结果转换后分叉。
-->

---

<!-- _class: visual -->

## 案例流程是“检测到跟踪”

![案例2检测跟踪流程](../experiment/img2/主线图.png)

<div class="source">图片：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/experiment/img2/主线图.png"><code>src/experiment/img2/主线图.png</code></a>；出处：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h62"><code>src/experiment/case2.md</code>「运行检测与跟踪」</a></div>

<!--
图中把检测模型、检测输出、轨迹预测、关联更新、轨迹生命周期和可视化串起来。每个环节都需要自己的验证证据。
-->

---

<!-- _class: center -->

## MobileNet-SSD适合做教学前端

- MobileNet使用深度可分离卷积降低计算量。
- SSD在多尺度特征图上直接预测类别和框偏移。
- 默认框提供尺度与长宽比先验。
- 单阶段结构便于说明检测到跟踪的完整链路。
- 仓库同时支持MobileNet和ResNet骨干。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h5"><code>src/experiment/case2.md</code>「MobileNet-SSD作为检测前端的依据」</a></div>

<!--
深度可分离卷积降低计算量，SSD多尺度检测兼顾大小目标。骨干模型选择需要在速度与表达能力之间取舍。
-->

---

<!-- _class: center -->

## MobileNet各版本怎样降低计算量

| 版本 | 主要结构变化 |
| --- | --- |
| v1 | 逐通道卷积处理空间信息，逐点卷积混合通道 |
| v2 | 增加倒残差与线性投影，条件满足时保留捷径 |
| v3 | 在部分块中加入SE通道重标定，本案例使用v3-Large |
| v4 | 用通用倒残差块组合不同位置的逐通道卷积，部分变体加入注意力 |

<div class="source">依据：案例2正文「MobileNet各版本的结构对照」。</div>

---

<!-- _class: visual -->

## 默认检测网络的结构

![MobileNetV3-Large主干、六级特征图与两个检测头](../experiment/img2/ssdlite320-architecture.png)

<div class="source">案例2正文图6。六级特征图分别接位置回归头和类别预测头。</div>

---

<!-- _class: center -->

## SSD输出必须经过解码与NMS

| 阶段 | 作用 |
|---|---|
| 默认框 | 提供尺度、长宽比先验 |
| 框回归 | 还原中心偏移和宽高缩放 |
| 类别分数 | 为每个候选选择前景类别 |
| 阈值筛选 | 丢弃低置信度候选 |
| NMS | 按类别删除高度重叠框 |
| 最终结果 | `[x1,y1,x2,y2,score,class_id]` |

推理成功只表示原始输出存在，解码和NMS才把它变成可用检测结果。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h28"><code>src/experiment/case2.md</code>「decoder.py如何体现SSD的核心思想」</a></div>

<!--
重点解释先验框、偏移恢复、分数筛选和NMS。模型执行成功不等于检测框编号、类别或坐标一定正确。
-->

---

<!-- _class: center -->

## DeepSORT用运动与几何维持轨迹

- 卡尔曼滤波预测轨迹在下一帧的位置和尺寸。
- 检测框与预测框用IOU衡量几何相似度。
- 匈牙利算法求全局一对一匹配。
- 中心和尺寸平滑降低框抖动。
- 类别约束阻止不同类别错误关联。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h17"><code>src/experiment/case2.md</code>「DeepSORT作为跟踪后端的选择依据」</a></div>

<!--
本案例保留DeepSORT的运动预测、匹配和生命周期流程，但不包含外观ReID。长时间遮挡和身份重识别必须另行验证。
-->

---

<!-- _class: center -->

## 卡尔曼滤波预测，匈牙利算法匹配

| 模块 | 输入 | 输出 |
|---|---|---|
| 卡尔曼预测 | 上一次轨迹状态 | 当前帧预测框 |
| IOU/距离门控 | 预测框与检测框 | 候选代价矩阵 |
| 匈牙利匹配 | 代价矩阵 | 一对一匹配 |
| 轨迹更新 | 匹配检测框 | 新状态与平滑框 |

预测降低搜索范围，全局匹配避免贪心算法在同一目标之间重复分配。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h45"><code>src/experiment/case2.md</code>「卡尔曼滤波在做什么」</a>、<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h49"><code>「IOU+匈牙利算法」</a></div>

<!--
卡尔曼滤波器提供预测，匈牙利算法在当前帧求全局匹配。匹配失败后，还要依据轨迹生命周期创建、保持或删除目标。
-->

---

<!-- _class: center -->

## 轨迹生命周期决定何时显示

- 新检测创建暂定轨迹。
- 命中次数达到`min_hits`后才显示。
- 连续未匹配超过`max_age`后删除。
- `pan ic`/停止需要清理状态。
- 类别过滤减少无关框与后处理。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h56"><code>src/experiment/case2.md</code>「轨迹生命周期参数如何影响最终效果」</a></div>

<!--
轨迹生命周期是ID稳定的重要条件。参数没有通用最优值，应以目标速度、漏检率和遮挡时长设计实验。
-->

---

<!-- _class: center -->

## 检测结果传给跟踪器时必须保持统一格式

1. 检测后端统一预处理与模型执行。
2. 解码器输出框、分数和类别。
3. 后处理转换成`[x1,y1,x2,y2,score,class_id]`。
4. 跟踪器预测轨迹、关联检测框并更新状态。
5. 绘制ID、类别、分数和拖尾；无界面时保存视频。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h20"><code>src/experiment/case2.md</code>「代码结构与总体流程」</a></div>

<!--
detection_app和tracking_app共享检测前半段。跟踪验证必须包含检测输出转换、状态更新和ID可视化。
-->

---

<!-- _class: section -->

# 02

## 板端窗口与结论范围

---

<!-- _class: center -->

## 真实8T NPU OpenCV检测窗口

![案例2在8T上的MobileNet-SSD检测窗口](screenshots/cases/case2-tracking-window-744x453.png)

<div class="source">截图：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/presentation/screenshots/cases/case2-tracking-window-744x453.png"><code>case2-tracking-window-744x453.png</code></a>；清单：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/presentation/screenshots/capture-manifest.json"><code>capture-manifest.json</code></a></div>

<!--
窗口显示Device NPU 0、SoC 310B4、MobileNetV3 Small模型和多段单帧计时。公开测试视频中没有任何可见跟踪ID，因此这是检测窗口，不是跟踪性能证明。
-->

---

<!-- _class: center -->

## 截图记录：单帧窗口不是基准

| 字段 | 值 |
|---|---|
| manifest id | `case2-tracking-window` |
| 板卡 | 8T / `Ascend310B4` |
| 视口 | 744×453 |
| 文件字节 | 429686 |
| SHA-256 | `7bde5515c91b8843000cf6a40021347e350e87aa799126ecf3727d83b9820ab1` |
| application digest | `782a224ce9f14c681ffce8dd77e2640cb6aee28ae80cffa4d6fc88146e5d3c6c` |

> 一张窗口截图证明界面与 NPU 路径已加载，不证明跟踪 ID、准确率、长稳或生产性能。

> 截图与基准实验是两份交付物，不能互相替代。

<div class="source">清单：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/presentation/screenshots/capture-manifest.json"><code>capture-manifest.json</code> / case2-tracking-window</a></div>

<!--
这些字段必须一起出现。截图证明窗口在8T上显示NPU后端、模型和单帧计时，不能证明准确率、长稳、跟踪ID或生产性能。
-->

---

<!-- _class: center -->

## 一张窗口图能证明什么，不能证明什么

| 可证明 | 不能证明 |
|---|---|
| NPU后端与设备档位 | 检测准确率或mAP |
| 模型文件被程序加载 | 跟踪ID稳定性 |
| 当前帧分段计时可见 | 吞吐、延迟分布或长稳 |
| OpenCV窗口正常显示 | 真实部署的最终性能 |

单帧计时只是运行时显示，没有预热次数、循环数、重复轮次或统计口径。

<div class="source">结论范围：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/presentation/screenshots/capture-manifest.json"><code>case2-tracking-window</code> evidenceBoundary</a></div>

<!--
将截图结论压缩成两列。任何性能数字必须来自预先定义的多次实验，不能抄窗口中的单帧数字当基准。
-->

---

<!-- _class: center -->

## 基准实验必须与截图分开设计

- 固定输入源、分辨率、模型、阈值和设备。
- 明确预热、计时循环、重复轮次和统计方法。
- 分别记录预处理、推理、解码、NMS、跟踪和绘制。
- 检测与跟踪实验使用相同后半段口径。
- 保存原始JSON与视频，不只保留截图。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h64"><code>src/experiment/case2.md</code>「检测链路的性能拆分实验」</a></div>

<!--
先定义协议再运行性能测试。单帧窗口适合确认设备和可视链路，平均值、P95、FPS与长稳必须另做。
-->

---

<!-- _class: center -->

## 用同一段视频比较检测框与轨迹ID

在板端样例根目录，使用同一段含短时遮挡的视频。

```bash
python scripts/detection_app.py --device npu --source clip.mp4 \
  --no-display --save detection.mp4
python scripts/tracking_app.py --device npu --source clip.mp4 \
  --no-display --save tracking.mp4
```

预期分别得到检测框和带ID的跟踪视频。记录遮挡前后的ID；发生断轨或换号时，记下帧位置。

正文记录的8T和20T均生成了离线输出视频。本轮未验证检测和跟踪精度，也未使用真实摄像头输入。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h62">实验设计</a> · <a href="https://310b.cn/experiment/case2.html#src-experiment-case2-board-evidence">板端实测记录</a></div>

<!--
输出应写在板端案例工作目录中。课件中的窗口截图属于另一份记录。
-->

---

<!-- _class: center -->

## 参数实验一次只改一个变量

| 实验 | 只改变 | 观察 |
|---|---|---|
| 检测基线 | 无 | 阶段耗时与检测框 |
| 启用跟踪 | 增加跟踪器 | ID连续性与额外耗时 |
| 类别过滤 | `track-classes` | 无关框与后处理 |
| 轨迹寿命 | `max_age` | 断轨与错误延续 |
| 初始化显示 | `min_hits` | 误检轨迹与延迟出现 |
| 匹配门限 | IOU/中心距离 | ID switch与失配 |

所有实验都要使用同一视频片段，并保留检测框和轨迹视频。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h62"><code>src/experiment/case2.md</code>「实验设计」</a></div>

<!--
参数实验不能让模型、输入、分辨率和评测片段同时变化。否则无法判断ID变化来自哪个因素。
-->

---

<!-- _class: center -->

## 后端和模型说明先于画面

- `--device npu`只接受对应OM，CPU路径不能作为NPU证据。
- `ssd320_*`通常输入320×320，`ssd300_*`通常输入300×300。
- 预处理必须与训练一致：BGR/RGB、归一化、HWC/CHW。
- NMS阈值和最大检测数属于输出规格的一部分。
- 输入源断开、模型缺失或ACL失败必须明确退出。

<div class="source">样例：<a href="https://github.com/zhouxzh/Ascend310/blob/main/samples/case2/README.md"><code>samples/case2/README.md</code> 模型准备、常用参数</a></div>

<!--
模型文件、后端、输入尺寸和预处理必须成套。同名模型的OM格式不同，不能仅凭文件名判断要求。
-->

---

<!-- _class: center -->

## 验收阶梯与课堂任务

| 层级 | 通过条件 |
|---|---|
| 单帧检测 | NPU后端、模型、输出框和分段日志 |
| 连续检测 | 固定视频无崩溃，输出视频可重新检查 |
| 跟踪 | 检测框成功转换并产生稳定ID |
| 参数实验 | 单变量、同片段、原始指标 |
| 性能 | 预热、循环、重复、P50/P95和资源状态 |

课堂交付：截图记录、检测视频、跟踪视频、参数表和原始指标；单帧截图不能替代后四项。

<div class="source">教材：<a href="https://310b.cn/experiment/case2.html#src-experiment-case2-h58"><code>src/experiment/case2.md</code>「如何评价这个案例方案」</a></div>

<!--
收尾按验收阶梯检查。本轮真实截图只能勾选单帧检测的一部分，连续检测、跟踪ID和性能仍需原始视频与报告。
-->
