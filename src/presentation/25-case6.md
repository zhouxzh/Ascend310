---
marp: true
theme: ascend310
paginate: true
size: 16:9
author: "周贤中"
email: "zhouxzh@gdut.edu.cn"
header: "《昇腾310B实战》教材配套演示"
footer: "案例 6：智能小车"
---

<!-- _class: cover -->

# 案例 6：智能小车

<div class="byline">周贤中 · zhouxzh@gdut.edu.cn</div>

## 从一张道路图像到车道线和场景分类

<div class="source"><a href="https://310b.cn/experiment/case6.html">案例教程</a> · <a href="https://github.com/zhouxzh/Ascend310/tree/main/samples/case6">配套样例</a></div>

<!--
本讲用开发板、浏览器和静态图像做道路视觉感知实验。
-->

---

<!-- _class: center -->

## 用同一张图检查两条处理路径

1. 解释 CPU 如何找车道线，ResNet18 如何给场景打分。
2. 启动板端服务，上传课堂测试图并查看结果。
3. 确认本次推理后端，读懂双板启动和 NPU 分类记录。

<!--
请学生最后用输入图、叠加图和感知报告说明自己完成了哪一步。
-->

---

<!-- _class: section -->

# 01

## 道路感知原理

<!--
先看两条处理路径的输入和输出，再讲首次实验。
-->

---

<!-- _class: visual -->

## 同一张道路图像有两类输出

<figure><img src="../experiment/img6/case6-perception-architecture.png" alt="道路图像分别进入 OpenCV 车道线检测和 ResNet18 场景分类" style="width:100%;max-height:470px"></figure>

<!--
左侧从图像几何结构找标线，右侧从图像特征生成场景分数。现场用静态图像演示。教材见 https://310b.cn/experiment/case6.html#src-experiment-case6-h1 。
-->

---

<!-- _class: visual -->

## OpenCV 从画面底部的边缘拟合车道线

<figure><img src="../experiment/img6/case6-lane-detection.png" alt="从灰度图、Canny 边缘、底部矩形区域到车道线叠加" style="width:100%;max-height:470px"></figure>

<!--
ROI 是感兴趣区域，默认取画面底部 40% 的全宽矩形。概率 Hough 找线段，再按斜率分左右、加权拟合。播放时可让学生先指出阴影和弯道会在哪一步造成干扰。教材见 https://310b.cn/experiment/case6.html#src-experiment-case6-h11 。
-->

---

<!-- _class: visual -->

## ResNet18 为五类道路场景打分

<figure><img src="../experiment/img6/case6-scene-classification.png" alt="ResNet18 图像预处理、CPU 或 NPU 推理及五类场景输出" style="width:100%;max-height:430px"></figure>

课堂基线的五类分类头随机初始化，分数用于检查输出。

<!--
输入形状为 1×3×224×224。五类依次是高速公路、城市道路、交叉路口、停车场和隧道。要评价准确率，需要训练和独立标注的验证集。教材见 https://310b.cn/experiment/case6.html#src-experiment-case6-h12 。
-->

---

<!-- _class: section -->

# 02

## 第一次道路感知

<!--
用合成图完成一遍上传、观察和后端核对，再换自己的图。
-->

---

## 在同一个板端终端准备并启动

进入课程提供的 Case6 发布目录。

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
python --version
command -v atc
python -c "import acl; print(acl.__file__)"
```

<div class="source"><a href="https://310b.cn/experiment/case6.html#src-experiment-case6-h7">教材中的板端环境检查</a></div>

<!--
课程环境应显示 Python 3.9.25。用 npu-smi info 辅助核对板卡型号。后面的安装和启动继续使用这个终端。
-->

---

## 按板卡型号准备 OM，再启动页面

```bash
# 在这两条准备命令中选择一条
bash setup.sh --soc-version Ascend310B4  # 8T
bash setup.sh --soc-version Ascend310B1  # 20T

test -s models/resnet18_scene.om && python app.py
```

从开发电脑打开 `http://<开发板IP>:7860`。

<div class="source"><a href="https://310b.cn/experiment/case6.html#src-experiment-case6-h22">教材中的首次实验</a></div>

<!--
检查 ATC 输出的目标 SoC。脚本如果复用已有 OM，先确认它属于本板的发布目录。只有在开发板本机浏览时才使用 127.0.0.1。
-->

---

<!-- _class: visual -->

## 用两条清晰标线检查车道线输出

<figure><img src="../.vuepress/public/experiment/img6/case6-lane-demo-input.png" alt="课堂合成测试图，深色背景上有两条白色斜线" style="width:100%;max-height:390px"></figure>

在「道路感知」的「输入道路图像」上传[课堂测试图](https://310b.cn/experiment/img6/case6-lane-demo-input.png)。上传会自动处理，重跑点「开始感知」。

<!--
这是教材同一张合成图。预期可观察左右标线和中间的绿色填充。合成图没有真实道路类别。
-->

---

<!-- _class: visual -->

## 从叠加图和感知报告读取结果

<figure><img src="../experiment/img6/case6-board-8t-ui.png" alt="Gradio 道路感知工作台，显示输入区、感知报告和车道线检测结果区" style="width:100%;max-height:435px"></figure>

在「车道线检测结果」看叠加图，在「感知结果」读车道状态与场景分数。

<!--
这是教材图 4 的页面布局示意。原先标为 8T 和 20T 的两张图字节相同，课件使用其中一张。该轮截图时未上传道路图像。
-->

---

<!-- _class: center -->

## 在系统信息和本次报告中核对后端

1. 切换到「系统信息」，点「刷新」。
2. 确认系统信息显示 `NPU (Ascend 310B)`。
3. 回到本次成功返回的「感知结果」，确认「推理后端」显示 `NPU`。

显示 `CPU (PyTorch)` 时，查看启动终端的 ACL 或 OM 初始化日志。

<div class="source"><a href="https://310b.cn/experiment/case6.html#src-experiment-case6-h24">教材中的上传与后端确认步骤</a></div>

<!--
系统信息显示初始化选中的后端。用同一次上传的成功报告确认推理路径。实验结束后按 Ctrl+C 停止服务。
-->

---

<!-- _class: section -->

# 03

## 板端记录与进阶操作

<!--
先看现有记录覆盖了什么，再演示 20T 手动转换与训练权重重建。
-->

---

<!-- _class: center -->

## 双板启动检查均返回 HTTP 200

| 启动检查项 | 8T | 20T |
| --- | --- | --- |
| SoC | Ascend310B4 | Ascend310B1 |
| CANN / 驱动 / Python | 8.0.0 / 25.2.0 / 3.9.2 | 8.0.0 / 25.2.0 / 3.9.2 |
| Gradio 启动与首页 HTTP | 成功，200 | 成功，200 |
| 启动时下载 ResNet18 CPU 权重 | 成功 | 成功 |

这次检查覆盖服务启动和首页访问，记录中没有道路图像上传。

<div class="source"><a href="https://310b.cn/experiment/case6.html#src-experiment-case6-board-evidence">教材中的双板启动记录</a></div>

<!--
表中 Python 是当次实际记录的版本。两块板当时均显示 Health: Alarm。
-->

---

<!-- _class: center -->

## 历史 NPU 记录覆盖场景分类链路

- 环境矩阵记录 CANN 7 与 CANN 8 组完成 ONNX 导出、ATC 转换、OM 加载和 NPU 分类。
- 8T 的 CANN 8 组合标为待复测。
- 当前记录缺少可比较的双板同条件时延和场景准确率。

<div class="source"><a href="https://310b.cn/experiment/case6.html#src-experiment-case6-board-evidence">教材中的 NPU 分类记录</a></div>

<!--
此页引用仓库环境矩阵的历史记录，与上一页的双板启动检查分开讲。来源 https://github.com/zhouxzh/Ascend310/blob/main/docs/release/environment-matrix.md 。
-->

---

## 手动转换时为 20T 指定 Ascend310B1

```bash
python prepare_models.py --onnx-only

# 在开发板执行。8T 使用 Ascend310B4
python prepare_models.py --soc-version Ascend310B1
```

确认 `models/resnet18_scene.om` 后，再上传测试图并核对后端。

<div class="source"><a href="https://310b.cn/experiment/case6.html#src-experiment-case6-h17">教材中的手动转换</a></div>

<!--
ONNX 可在具备依赖的开发机导出。ATC 在已激活 CANN 的开发板上执行。脚本默认复用已有模型文件。
-->

---

## 保留训练权重，只重建 ONNX 和 OM

```bash
test -s models/resnet18_scene.pth &&
python prepare_models.py --force --soc-version Ascend310B1
```

训练类别顺序须与程序一致。重启后用独立验证集检查分类质量。

<div class="source"><a href="https://310b.cn/experiment/case6.html#src-experiment-case6-h27">教材中的训练权重重建</a></div>

<!--
命令以 20T 为例。8T 改用 Ascend310B4。确认采用新版脚本，旧版本的 --force 会重写已有的 PTH。
-->

---

<!-- _class: center -->

## 用直道和弯道图解释一次检测差异

1. 对同一台板分别上传课堂测试图与弯道或阴影图。
2. 记录两侧标线、叠加位置和本次推理后端。
3. 找出一个漏检或误检的可能原因，只改一项车道线参数后用原图复查。

<div class="source"><a href="https://310b.cn/experiment/case6.html#src-experiment-case6-h34">教材中的对比练习</a></div>

<!--
请学生区分 NPU 后端确认和车道线效果。阈值调整主要影响 CPU 上的边缘与线段筛选。
-->
