---
marp: true
theme: ascend310
paginate: true
size: 16:9
author: "周贤中"
email: "zhouxzh@gdut.edu.cn"
header: "《昇腾310B实战》教材配套演示"
footer: "案例 5：智能数据采集分析仪"
---

<!-- _class: cover -->

# 案例 5：智能数据采集分析仪

<div class="byline">周贤中 · zhouxzh@gdut.edu.cn</div>

## 从采样窗口到 NPU 输出


<div class="source">教材：<a href="https://310b.cn/experiment/case5.html"><code>src/experiment/case5.md</code></a>；实现：<a href="https://github.com/zhouxzh/Ascend310/blob/main/samples/case5/README.md"><code>samples/case5/README.md</code></a></div>

<!--
先完成 Hantek 的采集、频谱和会话复核，再用 RTL-SDR 扩展到复数 IQ 和时频检测。
-->

---

## 从 CAL 方波做完一次可复核的采集

1. 准备开发板，用 PulseView 确认 Hantek 的 CAL 方波。
2. 生成并验证固定 DFT OM，在仪表盘观察频谱。
3. 停止采集，从一条分析记录找回原始窗口。
4. 扩展到 RTL-SDR，校验课堂模型并检查短跑结果。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-outcomes">学习目标</a></div>

<!--
缺少天线或课堂模型包时，先完成 Hantek 核心实验。
-->

---

<!-- _class: section -->

# 01

## Hantek 采集、OM 频谱与会话复核

<!-- 从准备开发板开始，到找回生成频谱的原始窗口为止。 -->

---

## 先检查开发板上的 CANN 和 Python 环境

在课程指定的项目目录执行。提前备好 PulseView、`libsigrok-dev`、`sigrok-cli`、`gcc` 和 `pkg-config`。

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
python -m pip install -r requirements-board.txt
command -v atc
python -c 'import numpy, onnx, onnxruntime, aclruntime'
```

看到 ATC 路径且导入成功后，沿用这个终端。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-board-setup">准备开发板</a></div>

<!--
固定源码版本见教程。环境和模型检查都在 Ascend 310B 开发板上进行。
-->

---

<!-- _class: visual -->

## CH1 只接低压 CAL 输出

<figure><img src="../experiment/img5/case5-hardware-connections-textbook.png" alt="教材图 1：Hantek 与 RTL-SDR 的硬件连接及安全边界" style="width:100%;max-height:510px"></figure>

<!--
教材配图与说明见 https://310b.cn/experiment/case5.html#src-experiment-case5-hardware 。
6022BE 双通道共地，输入非隔离。核心实验只把 CH1 接到低压 CAL。未确认量程、接地和隔离前禁止接入市电。CAL 用于检查采集连通；Little Bee B1 的 CH2 幅相需要另行标定。每台 USB 设备同一时间由一个程序使用。
-->

---

<!-- _class: visual -->

## 先用 PulseView 观察 CAL 方波

1. 在已激活`ascend`的板端样例目录运行USB诊断，确认设备已识别且当前用户可访问。若显示`writable=False`，先检查udev权限。
2. 将CH1探头接到6022BE的低压`CAL`输出。在PulseView选择Hantek 6022BE、1 MHz和10 k samples。
3. 预期看到CAL方波。看到后退出PulseView和`sigrok-cli`，释放USB设备，再打开仪表盘。

```bash
python -m time_frequency_dashboard.acquisition.usb_diagnostics
```

保留USB标识、访问状态和方波截图，用来核对设备、驱动和探头。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-usb-diagnostics">USB诊断</a> · <a href="https://310b.cn/experiment/case5.html#src-experiment-case5-pulseview-baseline">PulseView基线</a></div>

<!--
如果其他程序已退出但设备仍处于fx2lafw固件状态，按正文拔插设备后再启动sigrok会话。此时还没有运行OM。
-->

---

<!-- _class: visual -->

## 连续的 10,000 点组成一个分析窗口

<figure><img src="../experiment/img5/case5-hantek-acquisition-textbook.png" alt="Hantek桥接帧到固定分析窗口" style="width:100%;max-height:510px"></figure>

<!--
教材配图与说明见 https://310b.cn/experiment/case5.html#src-experiment-case5-window-assembly 。
以 1 MS/s 采样，10,000 点覆盖 10 ms，频点间隔为 100 Hz。
序号、时间或采样率不连续时丢弃未完成窗口。
分析队列容量为 2，满时丢弃最旧任务并记录。
原始帧、索引、分析结果和摘要分别落盘。
宁可丢掉跨缺口的半个窗口，也不能把不连续样本拼成正常频谱。桥序号连续只证明用户态链路，不证明ADC绝对无间隙。
-->

---

<!-- _class: visual -->

## 固定 DFT OM 生成两通道功率谱

<figure><img src="../experiment/img5/case5-hantek-om-textbook.png" alt="Hantek固定DFT从ONNX到OM" style="width:100%;max-height:510px"></figure>

<!--
教材配图与说明见 https://310b.cn/experiment/case5.html#src-experiment-case5-dft-onnx 。
CPU 按通道去直流，NPU 执行固定 Hann 窗 DFT。
输入 `[1,2,10000]`，输出 `[1,2,201,1]` 线性功率。
界面再转成相对 `1 V²` 的未校准 dB。
OM 失败显示 `NPU unavailable`，不使用 CPU FFT。
依次检查 ONNX 生成、ATC 转换和真实 OM 输出。
-->

---

## 编译采集桥并验证板端 OM

```bash
bash scripts/build_sigrok_capture_bridge.sh
python -m time_frequency_dashboard.model.prepare_models
python -m time_frequency_dashboard.model.verify_npu_model
```

验证程序应实际加载 OM，检查输出形状、有限值和参考误差。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-prepare-hantek-om">在开发板生成并验证 OM</a></div>

<!--
退出 PulseView 和 sigrok-cli 后再启动仪表盘。编译采集桥的依赖和用法见教程对应小节。
-->

---

## 点「连接」看波形，再切到「频谱与瀑布」

```bash
bash scripts/run_dashboard.sh --sigrok-bridge build/sigrok_capture_bridge
```

1. 在 Hantek 工作区点「连接」，观察 CH1 的 CAL 方波。
2. 打开「频谱与瀑布」，确认顶部显示 `NPU (Ascend 310B)`，找出约 1 kHz 的基频。
3. 记下底部「会话」路径，点「停止」，等写入结束。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-run-dashboard">启动仪表盘并读懂结果</a></div>

<!--
出现 NPU unavailable 时检查上一页的 OM 验证输出。频谱显示相对 1 V² 的未校准功率。
-->

---

<!-- _class: screenshot -->

## 8T 实测中的 CAL 波形与 NPU 状态

![Hantek CAL 波形和 NPU 状态](screenshots/cases/historical/case5-hantek-dashboard-1920x1010.png)

CH1 显示 CAL 方波，绿色状态块显示实际 NPU 后端。

<!--
历史 8T 实测截图已裁去顶部环境条和底部系统条。登记见 https://github.com/zhouxzh/Ascend310/blob/main/src/presentation/screenshots/historical-derivations.json 。切换到频谱与瀑布后的同会话截图见教程图 7。
-->

---

## 停止采集后，从一条结果找回原始帧

1. 打开会话目录，从 `analysis.jsonl` 读出 `first_sequence` 和 `last_sequence`。
2. 从 `raw_index.jsonl` 查到块文件和字节偏移，定位 `raw_XXXX.c5raw` 中的原始帧。
3. 在 `manifest.json` 核对采样率、探头倍率和模型，再用 `summary.json` 检查存储丢帧和写入错误。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-session-trace">从一条结果追到原始窗口</a></div>

<!--
会话保存 OM 的线性功率。dB 和色标是显示设置，复核时以线性功率为准。
-->

---

<!-- _class: visual -->

## 用帧序号把频谱结果与原始会话对应起来

<figure><img src="../experiment/img5/case5-session-trace-flow.png" alt="Hantek 分析记录经帧索引定位原始块" style="width:100%;max-height:510px"></figure>

<!--
教材配图与说明见 https://310b.cn/experiment/case5.html#src-experiment-case5-session-trace 。
让学生用刚才写入的会话走一遍流程，再核对配置和摘要。 -->

---

## Hantek 有效采样率随请求值变化

| 请求采样率 | 单通道有效速率 | 双通道每通道有效速率 |
| ---: | ---: | ---: |
| 1 MS/s | 0.993 MS/s | 0.991 MS/s |
| 8 MS/s | 7.769 MS/s | 7.635 MS/s |
| 16 MS/s | 15.169 MS/s | 14.742 MS/s |
| 24 MS/s | 20.843 MS/s | 20.011 MS/s |

以上为主机采集回调吞吐量。课堂实验的频率轴按驱动读回的 1 MS/s 计算。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-hantek-throughput">Hantek 采集吞吐</a></div>

<!--
该测量只统计 libsigrok 收到的样本。30 和 48 MS/s 的请求没有继续提高有效速率。
-->

---

<!-- _class: section -->

# 02

## RTL-SDR 与实时链路

<!-- 完成 Hantek 后接入 RTL-SDR，说明 IQ 如何生成时频图，再操作校验和短跑。 -->

---

## 接上天线后，先区分 I 和 Q

1. 停止 Hantek 会话，连接 RTL-SDR 和天线，确认其他接收程序已退出。
2. 确认扩展实验所需的 `rtl-sdr` 和 `libfftw3-single3` 已就绪。
3. I 和 Q 组成一个复样本。以 2.048 MS/s 采集时，频谱覆盖中心频率两侧。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-rtl-sdr">RTL-SDR 扩展实验</a></div>

<!--
Hantek 每通道收到实值波形，RTL-SDR 每个样本是一对 I/Q。完整时频图的坐标由采样率、中心频率和窗口长度决定。
-->

---

<!-- _class: visual -->

## RTL-SDR：CPU 生成时频图，NPU 检测

<figure><img src="../experiment/img5/case5-rtl-service-flow-textbook.png" alt="RTL-SDR从CU8到OM检测与会话记录" style="width:100%;max-height:510px"></figure>

<!--
教材配图与说明见 https://310b.cn/experiment/case5.html#src-experiment-case5-rtl-service 。
CPU 归档 CU8，并用 FFTW 生成 Blackman 时频图。
输入 `[1,3,1024,1024]`，NPU 执行 YOLO11s。
NPU 输出框和评分，CPU 完成解码与 NMS。
推理队列默认容量 4，丢弃最旧批次并记录。
CPU生成的是模型输入而非NPU FFT。卷积、特征融合和检测头由OM执行，CPU不能替代这三层。
-->

---

<!-- _class: visual -->
## 时频像素必须绑定物理坐标

<figure><img src="../experiment/img5/case5-iq-to-spectrogram-mapping-textbook.png" alt="RTL-SDR IQ到1024乘1024时频图的映射" style="width:100%;max-height:455px"></figure>

在 2.048 MS/s 下，1024 点一行覆盖 0.5 ms，完整 1024 行覆盖 0.512 s；每个频率 bin 为 2 kHz。

<!--
教材配图与说明见 https://310b.cn/experiment/case5.html#src-experiment-case5-complex-iq 。
这张图把像素坐标与窗长、采样率绑定。学生先要指出时间轴和频率轴分别从哪里来，不能把热力图颜色直接当作绝对功率。
-->

---

<!-- _class: center -->

## 时频像素必须绑定物理坐标（续）

频率轴经过 `fftshift` 和上下翻转后是名义坐标；每幅图独立归一化，接收增益也未标定，不能据此报告绝对功率。

| 坐标 | 映射来源 | 不能说明 |
|---|---|---|
| 时间 | 图像横坐标 × 0.512 s | 射频链路总延迟 |
| 频率 | 中心频率与 `fftshift` 后的 bin | 未校准的绝对频偏 |
| 功率 | 每幅图自身最大值归一化 | dBm 或绝对接收功率 |

检测框只有绑定采样率、中心频率和图像坐标后才有物理意义。

> 热力图颜色只表示相对强度，不能替代物理坐标、绝对功率与校准信息。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-spectrogram-representation"><code>src/experiment/case5.md</code></a></div>

<!--
检测框只有在绑定中心频率、采样率和图像坐标后才有物理意义。名义坐标不等于完成射频计量校准。
-->

---

<!-- _class: visual -->

## YOLO11s 输出候选区域，不直接输出调制类别

<figure><img src="../experiment/img5/case5-yolo11s-architecture-textbook.png" alt="YOLO11s时频目标检测网络结构" style="width:100%;max-height:510px"></figure>

<!--
教材配图与说明见 https://310b.cn/experiment/case5.html#src-experiment-case5-yolo-architecture 。
Backbone 提取多尺度时频特征。
FPN/PAN 融合深浅层语义与定位信息。
三尺度 Detect Head 共产生 21,504 个候选位置。
`[1,55,21504]` 是 4 个框参数加 51 个评分通道。
张量形状解释输出布局，不解释类别语义。当前权重采用single_cls=True，不能声称已训练成51类调制识别器。
-->

---

<!-- _class: visual -->

## 后处理保持单类检测语义

<figure><img src="../experiment/img5/case5-yolo-detection-decode-flow-textbook.png" alt="YOLO11输出张量到时频检测事件的解码流程" style="width:100%;max-height:510px"></figure>

<!--
教材配图与说明见 https://310b.cn/experiment/case5.html#src-experiment-case5-yolo-decode 。
CPU 将输出转成候选行并解码框坐标。
阈值筛选后执行 NMS，再映射到时间与频率。
单类部署采用单一候选得分和 class-agnostic NMS。
当前兼容代码的 51 通道索引只是张量布局信息。
当前单类监督权重不能被软件标签表扩写成多类模型。无标签空口数据只能评价链路，不能给出检测准确率。
-->

---

## 短跑前校验固定版本的课堂模型

- 领取适配本板的 ONNX、OM 和 `torchsig_yolo11_b1_mix_headkeep.accepted_v3.manifest.json`，保留清单中的相对路径。
- 模型 ID 为 `torchsig-yolo11s-v1.1.0-b1`。打开教材命令块，执行固定 revision、OM SHA-256 和 ONNX/OM 文件校验。
- 看到「模型版本、ONNX 和 OM 校验通过」后，沿用同一终端执行短跑。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-run-rtl">复制模型校验和短跑命令</a></div>

<!--
上游 revision 为 868cb381e1fdd7d13ad70ecaf271e5060c43308d，OM SHA-256 为 b7f6b5dd940ef906447a66f2f8ebc310b18236fd889ec955ddb59497d4077a80。课堂使用教程中的完整命令块，校验成功才会执行短跑。
-->

---

## 接好天线后做一次 10 秒短跑

完成上一页校验后，沿用教材命令设置的 `CASE5_RTL_MANIFEST`。

```bash
bash scripts/run_rtl_sdr_npu_inference.sh \
  --source rtl --manifest "$CASE5_RTL_MANIFEST" \
  --center-frequency 100000000 --gain-db 40.2 \
  --rf-input-context antenna_connected --duration-seconds 10
```

预计 20 个完整窗口，共 10.240 s。记录输出的 `inference.jsonl` 路径。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-run-rtl">运行一次完整的真实窗口实验</a></div>

<!--
使用受控线缆时设为 lab_cabled。短跑结束后，检查后端、批次数、丢批和后采集处理时间。
-->

---

## 复核同一次短跑的 JSONL 与 CU8

1. 用教材中的 `rtl_sdr_run_report` 命令读取本次 `inference.jsonl`。
2. 核对 CU8 大小与 SHA-256，并确认 metadata、各批及 footer 均记录 `NPU (Ascend 310B)`。
3. 核对生产与完成批数、丢批数和 `post_capture_pipeline_max_ms`。后采集处理预算是 512 ms。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-rtl-qc">对同一份运行记录执行只读复核</a></div>

<!--
复核生成 qc_summary.json，不会重新采集或运行推理。端到端时延包含采集窗口，应与后采集处理时间分别阅读。
-->

---

## 8T 短跑完成 20 批，队列零丢批

| 8T 短跑指标 | 实测 |
| --- | ---: |
| 完成 / 计划批数 | 20 / 20 |
| 推理队列丢批 | 0 |
| 端到端 P95 | 902.59 ms |

同一次运行的 IQ 界面与时频检测框见教程图 15、图 16。框和界面标签用于检查链路连通情况。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-rtl-cpu-npu-boundary">查看同一次短跑的实测图</a></div>

<!--
中心频率 100 MHz、采样率 2.048 MS/s、手动增益 40.2 dB，已接天线。这里的 P95 来自同一 CU8/JSONL 的只读复核，不能和后采集时间直接比较。当前无独立标注，无法据此计算检测准确率。
-->

---

## 连续运行测量的是后采集处理时间

| 连续运行指标 | 实测 |
| --- | ---: |
| 运行时间 | 600.145 s |
| 完成 / 计划批数 | 1,170 / 1,170 |
| 推理队列丢批 | 0 |
| 后采集流水线 P95 / 最大值 | 255.858 / 282.768 ms |
| 主机至主机 NPU 调用 P95 | 139.881 ms |
| FFTW 预处理 P95 | 79.410 ms |

本次最大后采集处理时间低于 512 ms 的窗口预算。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-rtl-soak">RTL-SDR 连续流水线数据</a></div>

<!--
计时从主机收到完整 IQ 批次开始。NPU 调用含张量准备、主机与设备传输、OM 执行和输出复制。其余分位数与 CU8 归档大小见教程表 9。
-->

---

## 同一份 IQ 的固定 DFT 延迟比较

| 实现 | P50 | P95 |
| --- | ---: | ---: |
| ARM FFTW3 | 0.136 ms | 0.141 ms |
| NumPy FFT | 1.208 ms | 1.270 ms |
| Ascend OM | 1.618 ms | 1.641 ms |
| CPU 稠密 DFT | 6.168 ms | 6.421 ms |

Ascend OM 快于同算法的 CPU 稠密 DFT，本次用时最短的是 ARM FFTW3。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-cpu-npu-comparison">不同信号处理实现的时延</a></div>

<!--
这是 1024 点、batch 16 的固定复数 DFT 教学习题数据，50 次预热、300 次重复。OM 计时含数据传输。
-->

---

## 课堂检查：从结果找回这次运行的输入

- Hantek：展示 CAL 方波、NPU 频谱，并从一条分析结果定位原始帧。
- RTL-SDR：核对课堂模型和文件，检查一次短跑的后端、批数与丢批。
- 解释 512 ms 比较的是哪段处理时间，说明哪些结论还需要标注和校准。

<div class="source">教材：<a href="https://310b.cn/experiment/case5.html#src-experiment-case5-reproduction">验收与故障排查</a></div>

<!--
只完成 Hantek 的同学也可提交完整的核心实验会话。
-->
