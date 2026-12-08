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

<div class="byline">从整帧手掌检测到可解释的身份候选</div>
<div class="byline">周贤中 · zhouxzh@gdut.edu.cn</div>

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html">案例4正文</a>；样例：<a href="https://github.com/zhouxzh/Ascend310/tree/main/samples/case4">samples/case4</a></div>

<!--
本讲围绕当前的NPU-only掌纹工作台：手掌检测、掌心判断、ROI、CCNet特征和模板检索。重点是把每个模型的输入输出、失败分支和证据边界讲清楚。
-->

---

<!-- _class: center -->

## 为什么不能把整帧直接做身份分类

1. 整帧中有背景、光照和多只手候选。
2. 检测器只回答“手掌区域在哪里”。
3. 掌心判断决定该区域能否进入身份链路。
4. CCNet把合格ROI编码为2048维特征。
5. 模板检索只产生候选，不自动证明“这个人是谁”。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-problem">这项任务解决什么问题</a></div>

<!--
先区分定位、内容判断和身份匹配。任何一步失败，都不能由后一步的页面结果掩盖。
-->

---

<!-- _class: center -->

## 本讲路线

- 画出检测、掌心判断、ROI、特征和模板比较的职责边界
- 读取PicoDet、掌心分类器和CCNet的输入输出合同
- 用摄像头观察手掌进出画面时的检测框和本帧状态
- 人工选择左右掌完成匿名注册
- 按资产、ACL、数值、任务质量和性能分别解释证据

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-learning-outcomes">学习成果</a></div>

<!--
学习成果必须能落到命令输出、JSON字段、失败分层和一次可解释的实验结果。
-->

---

<!-- _class: center -->

## 先观察手掌进出画面

1. 打开「实时识别」，选择板端摄像头。沿用默认模型和阈值，开启「执行掌心判断」。
2. 让画面里没有手。预期没有检测框，通常显示「等待手部区域进入画面」。
3. 将掌心朝向镜头，观察手部框与本帧状态。始终无框时，调整位置和光照。
4. 将手移出画面，确认检测框随画面更新而消失。

记录有手和无手时的检测框与判定阶段。出现框后，继续核对掌心判断和ROI检查。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-minimal-loop">用摄像头完成第一次检测</a></div>

<!--
拍摄前取得同意。让学生先预测三次画面的变化。若尚无可用模板，出现手部框也无法匹配身份。
-->

---

<!-- _class: center -->

## 一帧图像经过哪些模块

```text
摄像头或上传图像
    ↓
PicoDet LetterBox检测：只保留最高分手掌框
    ↓
可选掌心判断：显式use_palm_gate与palm_gate_threshold
    ↓
灰度128×128 ROI、质量检查和L2归一化
    ↓
CCNet：2048维embedding，cosine比较
    ↓
同模型、同ROI管线、同光谱的模板候选
```

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-dataflow">沿一帧数据读懂实现</a></div>

<!--
每层输出不同：框、掌心概率、ROI、embedding、模板分数。框偏了会污染ROI，但没有手时后续模型不会运行。
-->

---

<!-- _class: center -->

## 三个模型有不同合同

| 模块 | 输入 | 主要输出 | 不能做什么 |
|---|---|---|---|
| PicoDet-M416 | RGB `[1,3,416,416]` | 单类别`palm`框与分数 | 不判断左右掌 |
| 掌心分类器 | BGR LetterBox `[1,3,416,416]` | 掌心/拒绝概率 | 不比较身份 |
| CCNet | 灰度`[1,1,128,128]` | 2048维embedding | 不输出姓名概率 |

每个模型的预处理、输出语义和后处理必须由同一任务适配器闭环验证，不能只比较文件名或输入尺寸。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-model-contracts">三个模型分别做什么</a></div>

<!--
强调尺寸、颜色顺序、归一化和任务语义必须一起匹配。尺寸相同不代表可以替换。
-->

---

<!-- _class: center -->

## LetterBox保持手掌形状

```text
640×480图像
  → 等比例缩放到416×312
  → 上下各填充52像素
  → 模型输出框
  → 减padding、除以统一scale
  → 映射回原图
```

检测框反算不能分别按原图宽高拉伸。先减填充，再按单一比例还原。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-detector-role">手部检测器只定位</a></div>

<!--
几何合同是检测框正确性的前提。页面显示保持原图宽高比，不代表模型输入也必须直接拉伸。
-->

---

<!-- _class: center -->

## 掌心概率与身份分数不能相加

- `use_palm_gate`显式控制是否执行掌心判断。
- `palm_gate_threshold`控制本次掌心放行门限。
- 掌心概率回答“这块区域像不像掌心”。
- CCNet cosine回答“与模板有多相似”。
- 身份阈值回答“最高相似度是否达到匹配条件”。
- 三类数值分别返回，不能融合成一个“识别成功分”。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-palm-gate">掌心判断与身份分数</a></div>

<!--
关闭掌心门控不会改变检测器职责，也不会让身份阈值变成已校准。低阈值教学实验必须说明误接受风险。
-->

---

<!-- _class: center -->

## 8T与20T分别生成OM

- 20T使用`Ascend310B1`。
- 8T使用`Ascend310B4`。
- ATC必须使用当前板的`--soc_version`和CANN。
- 把20T文件改名后放进8T目录不会重新编译计算图。
- 运行时同时检查SoC、算力档、CANN、字节数和SHA-256。
- 无法读取板卡或CANN时保持`blocked`，不能默认放行。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-tier-contract">8T与20T为什么不能共用OM</a></div>

<!--
不同档位的结果不能合并。未知硬件不是另一个档位，必须继续采集事实或标为untested。
-->

---

<!-- _class: center -->

## 用合成图复核无手接口分支

```bash
curl --fail -X POST "$BASE_URL/api/recognitions" \
  -F "image=@synthetic.png;type=image/png" \
  -F "model_id=ccnet" \
  -F "backend=npu" \
  -F "precision=mixed_fp16" \
  -F "detector_id=picodet-letterbox-picodet-m-416" \
  -F "palm_gate_id=palm_reject_efficientnet_b0" \
  -F "use_palm_gate=true" \
  -F "threshold=0.60" \
  -F "assume_roi=false"
```

预期：`detection_count=0`、`hands=[]`，掌心分类和CCNet不会运行。

<div class="source">接口实现：<a href="https://github.com/zhouxzh/Ascend310/blob/main/samples/case4/palmprint_workbench/api/server.py"><code>palmprint_workbench/api/server.py</code></a></div>

<!--
先验证上传、解码和无手分支，再扩大实验。HTTP 200本身不等于NPU推理成功。
-->

---

<!-- _class: center -->

## 页面同时展示任务结论和证据

<img src="screenshots/cases/case4-palmprint-live-idle-1920x1080.png" alt="掌纹识别工作台实时识别页面" style="max-height:420px" />

结果区分别显示掌心概率、身份分、阈值来源、校准状态和耗时。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-dataflow">一帧数据流</a></div>

<!--
截图只用于说明界面组织，不作为识别质量或板端性能证据。
-->

---

<!-- _class: center -->

## 左右掌由操作者登记，不交给单类别检测器

1. 选择新人员，并人工选择左掌或右掌。
2. 保持画面中只有一只掌心，采集恰好5张合格样本。
3. 完成第一只手后，可选择登记同一人的另一只掌。
4. 左右掌分别生成`人员编号:left`和`人员编号:right`模板。
5. 分别用新采集的左掌、右掌和手背查询。

对掌心记录候选掌侧、相似度和身份阈值；对手背记录是否在特征提取前被拦截。相似度低于阈值时，记录「未匹配」。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-enrollment">登记左右掌</a> · <a href="https://310b.cn/experiment/case4.html#src-experiment-case4-independent-queries">记录每次查询</a></div>

<!--
当前单类别检测器不输出左右手标签。注册阶段也不运行识别页的掌心分类器，因此操作者必须核实掌面与左右标签。
-->

---

<!-- _class: center -->

## 实时分析必须绑定同一帧

```text
采集帧 → FIFO
   ↓
一次串行分析：检测 → 掌心 → ROI → CCNet → 模板
   ↓
预览、框、掌心状态和身份候选一起返回
```

- 前端收到本次响应后才发下一请求。
- 队列满时明确报错，不静默跳帧。
- 切换设备、分辨率或离页时释放对应摄像头会话。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-camera-upload">从上传图片到摄像头识别</a></div>

<!--
同帧绑定是解释实时结果的前提。历史匹配不能替代当前帧结论。
-->

---

<!-- _class: center -->

## 证据必须按层保留

| 层 | 可以证明 | 不能证明 |
|---|---|---|
| 源码与模型资产 | 文件身份和来源 | 数值正确 |
| ATC/ACL | OM可转换、加载和执行 | 任务质量 |
| 数值比较 | 指定输入的输出误差 | 泛化准确率 |
| 任务测试 | 检测、分类或识别指标 | 系统安全 |
| 摄像头/UI | 当前链路和资源行为 | 长期稳定性 |

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-evidence-layers">模型能运行之后还要测什么</a></div>

<!--
一次health、一次截图或一次有限输出只能支持对应层。当前正式发布还需要固定源码提交、最终构建和人工验收。
-->

---

<!-- _class: center -->

## 失败先分层，再修复

| 现象 | 最早检查层 |
|---|---|
| `import acl`失败 | Python与CANN环境 |
| 模型不显示 | 任务适配、文件、SoC/CANN |
| 摄像头列表为空 | V4L2、权限、真实读帧 |
| 掌纹模型不可运行 | OM、adapter、档位或CANN不匹配 |
| 检索为空 | 模板namespace、ROI管线、光谱 |
| `Health: Alarm` | 记录诊断；有具体ACL/设备错误时停止对应测试 |

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-troubleshooting">常见失败怎样定位</a></div>

<!--
不要用CPU回退、交换左右标签、降低阈值或伪造OM掩盖失败。
-->

---

<!-- _class: center -->

## 总结：一次成功请求不是系统验收

- 检测器只定位单类别手掌，不判断左右掌。
- 掌心概率和身份相似度语义不同，必须分别解释。
- 8T与20T使用各自的OM和证据集。
- 资产、ACL、数值、任务质量、性能和UI证据不可互相替代。
- 正式发布必须从固定源码提交重建，并完成最终人工验收。

<div class="source">教材：<a href="https://310b.cn/experiment/case4.html#src-experiment-case4-summary">小结</a>；样例：<a href="https://github.com/zhouxzh/Ascend310/tree/main/samples/case4">samples/case4</a></div>

<!--
最后回扣可观察目标：学生应能追踪一帧数据、解释两类分数、定位最早失败层并说明结论适用范围。
-->
