# 案例 3：智能电子琴

数字乐器的音色生成既要描述音高、力度、起音和衰减等音乐控制信息，也要在有限计算资源下连续产生具有稳定听感的音频波形。传统采样合成依赖预先录制的声音素材，而直接生成波形的神经网络通常需要在音频采样率上执行高密度计算。可微分数字信号处理（Differentiable Digital Signal Processing，DDSP）将谐波振荡器、滤波噪声和混响等声学结构引入神经网络训练，使模型能够预测具有物理含义的控制量，再由数字信号处理模块完成波形合成。[DDSP 论文][ref-ddsp-paper]给出了这一方法的系统论述。

将 DDSP 从研究模型迁移到边缘计算设备，并不只是完成模型格式转换。实时演奏需要维持毫秒级控制周期和连续循环状态，MIDI 文件渲染需要处理完整乐曲的时序上下文，麦克风音色转换还涉及音高估计、噪声门、采样率转换和双工音频路由。这些任务具有不同的时间尺度和资源需求，能够集中体现神经网络推理、数字信号处理、实时调度与人机交互之间的协同关系。

基于上述背景，本案例以 Ascend 310B 为计算平台，选取复音钢琴演奏、MIDI 文件音色渲染和单音音色转换三类任务，构建一套完整的 DDSP 实验系统。该案例既可用于理解 Piano-DDSP、MIDI-DDSP 与 DDSP-VST 的网络结构和控制机制，也可用于研究 NPU 推理与 CPU 音频合成的任务划分，以及模型在交互式数字乐器、自动音乐制作和边缘音频处理中的应用方式。

配套代码位于 [`samples/case3`](https://github.com/zhouxzh/Ascend310/tree/main/samples/case3)。

## 案例目标与学习成果 {#src-experiment-case3-overview}

### 系统功能 {#src-experiment-case3-capabilities}

该 Web 工作站支持以下三类处理流程：

- **实时演奏**使用触摸屏、电脑键盘或实体 MIDI 键盘驱动 Piano-DDSP OM，声音可从当前浏览器或开发板播放。实体 MIDI 键盘还可以发送力度、踏板和弯音。
- **MIDI-DDSP**用 Expression 和 Synthesis OM 组件将 `.mid` 或 `.midi` 文件渲染为多声部 WAV，支持浏览器和开发板播放。
- **DDSP-VST**从 USB 摄像头或独立麦克风采集单音，通过 Feature 和 Control OM 实时变声，可选择 11 种音色。

设备页不参与音乐生成，它负责展示开发板、NPU、模型、音频、MIDI、蓝牙和 Python 环境状态，并提供独占的扬声器与麦克风测试。

### 学习目标与实验范围 {#src-experiment-case3-learning-outcomes}

读者将理解并复现以下内容：

1. DDSP 以可解释控制量连接神经网络与音频合成模块的基本原理。
2. Piano-DDSP、MIDI-DDSP 和 DDSP-VST 三套网络在输入、状态、时序和用途上的区别。
3. 自训练模型导出与上游 TFLite 模型迁移两类来源，以及 ONNX、OM 和板端推理之间的关系。
4. FastAPI、WebSocket、音频线程、MIDI 状态机、资源互斥和文件产物如何协作。
5. React 界面如何在触摸屏、桌面和移动视口中保持良好的可读性、可操作性与渲染效率。

本案例关注声音生成与实时音频处理，摄像头仅作为麦克风载体，不涉及图像分析。DDSP-VST Effect 的研究对象限定为基频相对稳定的单音输入，复音分离与复杂声场建模不在讨论范围内。运行指标用于描述计算链路和资源状态；音色质量、声压与声学特性仍需通过独立的听音和测量实验评价。

## 器件与材料清单 {#src-experiment-case3-bom}

### 最小配置 {#src-experiment-case3-minimum-bom}

最小配置用于完成触控演奏、浏览器操作和基本声音输出。

准备一块具备 CANN、PyACL 和对应 SoC 的 OM 支持的 Ascend 310B 开发板，配套使用符合板卡说明的电源和启动存储。让开发电脑和开发板接入同一可信局域网，以便构建、部署和访问网页。

若在开发板旁触摸演奏，准备支持浏览器全屏和多点触控的显示器，使用 HDMI 传画面、USB 回传触控。板端可通过 USB、板载音频或蓝牙 A2DP 接音箱或耳机，验收实时演奏时优先使用有线输出。

本案例支持通过 Bluetooth A2DP 连接蓝牙音箱和蓝牙耳机。蓝牙链路中的音频编码、无线传输和播放缓冲通常会增加端到端延迟，因此实时演奏时可能出现较明显的声音滞后，影响演奏反馈。该部分延迟来自蓝牙音频链路，不应归因于 NPU 推理性能；评价模型推理和实时合成能力时，应优先采用有线输出，或将蓝牙链路延迟作为独立分量测量。

### 完整功能配置 {#src-experiment-case3-full-bom}

以下型号构成本案例的验证配置，但不代表唯一可用品牌。

- **主机与联网**。一块 [Orange Pi AIpro][ref-orange-pi]、一台 Windows 或 Linux 开发电脑和一台局域网路由器。优先用 Cat5e 或更高规格的 RJ45 网线部署。
- **本地操作**。一台 HDMI 触摸显示器，用 HDMI 传画面、USB 回传触控。实体演奏使用一台 MIDIPLUS TINY 32 键 USB MIDI 键盘。
- **音频**。一台 EDIFIER M16 Pro USB 音箱作为默认输出，一台 UGREEN Camera 1080P 提供麦克风输入。按设备准备 USB 和供电线。

### 可选扩展 {#src-experiment-case3-optional-bom}

- **无线或线路输出**。蓝牙音箱先在开发板配对，再确认 PulseAudio 中出现 A2DP sink。低延迟验收使用有线输出。USB DAC 或声卡插上后，确认它能被枚举为可用输出。
- **麦克风和踏板**。独立麦克风可改善单音输入的信噪比，选择实体 capture source。延音踏板需由 MIDI 控制器上报标准 CC64。

## 系统总体架构与完整流程 {#src-experiment-case3-system-architecture}

### 三条业务链 {#src-experiment-case3-three-flows}

![实时钢琴、MIDI文件渲染和麦克风音色转换](./img3/case3-three-workflows-textbook.png){#fig:case3-three-workflows width=540px .center}

*图1　实时钢琴、离线 MIDI 渲染与麦克风音色转换。*

三条链路共享 NPU 和音频设备，但采用不同的时间模型。Piano-DDSP 每 `4 ms` 更新一次控制量；MIDI-DDSP 利用完整乐曲上下文离线生成 WAV；DDSP-VST 每 `20 ms` 处理一帧音高和响度控制。因此，三条链路需要分别设计状态管理、调度和缓冲策略。

### 硬件连接 {#src-experiment-case3-hardware-connection}

![Ascend 310B开发板与触摸屏、MIDI和音频设备的接线](./img3/case3-hardware-connections-textbook.png){#fig:case3-hardware-connections width=540px .center}

*图2　智能电子琴的硬件连接。*

应按设备标识选择输入输出。程序不会在摄像头或音箱断开后静默切换到其他设备，也不会把 PulseAudio 输出监听源用作麦克风输入。显式路由可以避免意外回放系统声音、产生反馈或将测试信号发送到错误的音频设备。

### 开发电脑与开发板的分工 {#src-experiment-case3-runtime-boundary}

![开发电脑和开发板的职责及部署路径](./img3/case3-runtime-boundary-textbook.png){#fig:case3-runtime-boundary width=540px .center}

*图3　开发电脑与开发板的职责。*

在开发电脑编辑源码、运行普通 Python 单元测试，用 npm 安装依赖、测试并构建前端，也可下载并校验发布模型。将校验后的模型和构建产物部署到开发板，再在板端执行 ATC 转换、PyACL 和 OM 推理，用 `npu-smi` 查看设备，并检查 PulseAudio 实体路由和实际听音。

## DDSP 原理 {#src-experiment-case3-ddsp-theory}

### 从采样合成到可微分 DSP {#src-experiment-case3-ddsp-motivation}

传统采样合成器把大量录音映射到音高和力度区域，音色逼真但资产大，跨音高和连续控制依赖插值。端到端波形神经网络可以直接预测音频，却需要在音频采样率上输出大量数据，实时部署的计算量、状态和可解释性都更困难。

DDSP 将振荡器、滤波器、包络和混响等数字信号处理模块写成可微形式，使这些模块能够参与梯度优化；部署阶段则由神经网络预测低维控制量，再由信号处理模块合成波形。[DDSP 论文][ref-ddsp-paper]提出了这一建模框架，[官方代码][ref-ddsp-repo]给出了相应实现。

### 基频、谐波和相位 {#src-experiment-case3-harmonic-synthesis}

设采样率为 $f_s$，第 $n$ 个采样的基频为 $f_0[n]$。第 $k$ 个谐波的相位按下式累积：

$$
\phi_k[n+1] = \phi_k[n] + \frac{2\pi k f_0[n]}{f_s}.
$$

网络预测总幅度 $A[n]$ 和未归一化谐波参数 $z_k[n]$。使用非负映射和归一化得到谐波比例：

$$
c_k[n] = \frac{\operatorname{softplus}(z_k[n])}
{\sum_{j=1}^{K}\operatorname{softplus}(z_j[n]) + \varepsilon}.
$$

谐波信号为：

$$
x_h[n] = A[n]\sum_{k=1}^{K}c_k[n]\sin(\phi_k[n]).
$$

超过奈奎斯特频率的谐波必须被抑制，即 $k f_0[n] < f_s/2$。Piano-DDSP 还预测 `inharmonicity`，用于表达钢琴弦的部分音偏离整数倍基频的现象。

### 滤波噪声、包络、重采样和混响 {#src-experiment-case3-noise-reverb}

噪声支路把白噪声 $w[n]$ 变换到频域，并用网络预测的频带幅度 $H_b[t]$ 构成时变滤波器：

$$
x_n[n] = \operatorname{ISTFT}\left(\operatorname{STFT}(w[n]) \odot H[t,f]\right).
$$

最终干声是谐波和噪声之和：

$$
x_{dry}[n] = g_h x_h[n] + g_n x_n[n].
$$

控制网络工作在 `50 Hz` 或 `250 Hz`，远低于 `16 kHz` 音频采样率，因此幅度、基频和频带系数需要插值到音频时间轴。混响可以是学习到的冲激响应 $r[n]$，也可以是 FreeVerb 风格反馈延迟网络：

$$
x_{wet}[n] = x_{dry}[n] * r[n], \qquad
y[n] = (1-m)x_{dry}[n] + m x_{wet}[n].
$$

![DDSP低速控制量、谐波噪声合成与音频输出](./img3/case3-ddsp-synthesis-flow-textbook.png){#fig:case3-ddsp-synthesis-flow width=540px .center}

*图4　DDSP 控制量与音频合成。*

### 参数如何改变听感 {#src-experiment-case3-perception}

- **音高与强弱**。`f0` 决定音高和滑音，误检底噪时会出现低音或抖动。幅度和响度决定音符包络，过大会削波，过小会使音色模型收不到有效输入。
- **音色与空间**。谐波影响明亮度和共鸣，高频过量会刺耳，归一化错误会改变总能量。噪声频带表现吹气、摩擦和击弦，过强会发出嘶声，全部关掉会显得不自然。混响提供空间感和尾音，全湿声容易掩盖起音并增加拖尾。
- **背景噪声**。噪声门阈值过低会持续触发，过高会吞掉轻声起音。

## 三套神经网络架构 {#src-experiment-case3-model-architectures}

### Piano-DDSP {#src-experiment-case3-piano-ddsp}

#### 模型来源 {#src-experiment-case3-piano-ddsp-origin}

本案例所用的 Piano-DDSP 不是对上游 TensorFlow 权重的格式转换，而是作者在独立的 [piano-ddsp-pytorch 训练项目][ref-piano-pytorch]中完成的 PyTorch 实现与训练。网络设计以 [DDSP-Piano][ref-piano-ddsp] 的复音钢琴建模方法为基础，发布权重均由该项目在 [MAESTRO 数据集][ref-maestro]上的训练过程产生，并由训练所得 checkpoint 导出为 ONNX。因而，Piano-DDSP 的研究链路是“结构复现与修改、PyTorch 训练、ONNX 导出、OM 转换”，与本章另外两类模型的迁移来源有本质区别。

#### 网络实现 {#src-experiment-case3-piano-ddsp-implementation}

模型以 MIDI 音高、力度、踏板状态和钢琴录音域索引为条件，在 `16 kHz` 采样率下以 `250 Hz` 控制率工作，每个控制帧对应 `64` 个音频采样，并行描述最多 `16` 个声部。网络由全局上下文分支和共享权重的单声部分支构成。全局分支综合所有活动音符、踏板和钢琴嵌入，通过循环网络形成跨声部的上下文表示；单声部分支则为每个声部分别结合当前音符、延音阶段与全局上下文，预测幅度、谐波分布和噪声频带。音高支路进一步估计基频、弦间微小失谐与非谐性，从而表达钢琴弦的刚度及同音弦拍频。

这一分层结构兼顾了复音耦合与逐声部独立性：全局上下文反映踏板和同时发声音符对整体音色的影响，单声部循环状态保持各音符起音、持续和释放阶段的连续性。神经网络只预测声学控制量，谐波振荡、滤波噪声、相位累积与混响卷积由宿主端 DSP 完成，避免在高采样率上直接生成整段波形。

![Piano-DDSP的全局上下文、逐声部状态与CPU音频合成](./img3/case3-piano-ddsp-architecture-textbook.png){#fig:case3-piano-ddsp-architecture width=540px .center}

*图5　Piano-DDSP 的复音控制网络。*

#### 训练策略 {#src-experiment-case3-piano-ddsp-training}

MAESTRO 提供时间对齐的钢琴音频与高精度 MIDI。训练时，MIDI 音符、击键力度和踏板控制构成条件序列，配对音频构成声学监督；录音年份映射为钢琴录音域索引，使模型能够学习不同乐器与录音环境之间的系统差异。训练、验证和测试按照数据集给定的乐曲划分组织，避免同一作品的不同演奏跨越数据子集而造成信息泄漏。

训练过程将音色控制与音高细节分阶段优化。首先关闭失谐支路，学习上下文网络、单声部控制网络、钢琴嵌入和混响，使模型建立稳定的幅度、谐波与噪声表征；随后固定主要音色通路，训练失谐、非谐性及其录音域嵌入；最后在音高支路生效的条件下微调控制网络，使频率结构与音色包络共同收敛。分阶段训练减少了幅度谱重建与细微音高偏差之间的相互干扰，也使不同结构方案能够用相同的数据与控制参数进行比较。

训练系统保留干声与混响声两条评价路径。干声约束主要考察振荡器控制和瞬态是否合理，混响声约束则用于评价最终听感及空间响应。对全湿声候选结构，还加入能量、起音和力度相关的感知约束，以抑制仅凭频谱损失获得低数值误差、却削弱击弦瞬态的情况。模型选择因此不能只依据单一损失值，还需要结合未见曲目的渲染结果和听音比较。

#### 面向实时部署的结构修改 {#src-experiment-case3-piano-ddsp-modifications}

为适应流式推理，训练实现将原本隐含在序列计算中的上下文状态和逐声部状态改为显式输入输出，使每次推理只处理一个控制帧，同时保持帧间递归关系。音符释放状态由宿主端维护，谐波相位、噪声重叠缓存和混响历史也位于模型之外；这样可以缩小 ONNX 计算图，由宿主程序统一处理状态复位、声部回收和按原顺序重放。面向 Ascend 转换时，GRU 进一步等价展开为矩阵乘、门控激活和逐元素运算，以规避循环算子的精度与算子支持限制。展开只改变计算图的表示方式，不改变训练权重和递推方程。

本案例用相同的输入数据和状态传递方式训练并比较四类结构。

GRU 基线复现上下文网络和单声部 GRU，预测 96 个谐波和 64 个噪声频带，并采用学习型冲激响应。FiLM 方案用钢琴嵌入调制全局特征，加入更深的单声部网络、联合非谐性模型、128 个谐波和 96 个噪声频带，并用反馈延迟网络混响考察条件调制、容量与混响设计的影响。

全湿声校准有两个版本。GRU 版保留基准控制网络，强化混响声、能量、起音和力度约束，用于观察感知目标对击弦和空间感的影响。FiLM 版结合深层单声部网络、联合非谐性和学习型冲激响应，用于观察结构扩展与感知校准的联合效果。

这些结构名称表示建模假设，而不是预设的音质排序。不同方案在网络容量、谐波分辨率和混响表示上各有侧重，最终选择需要同时考虑闭环数值误差、实时预算和主观听音结果。

#### ONNX 的输入、输出与导出验证 {#src-experiment-case3-piano-ddsp-onnx}

PyTorch 控制网络按固定批量、单控制帧导出 FP32 ONNX。模型读取音高、力度、踏板、钢琴索引及循环状态，输出合成控制量和下一帧状态。GRU 和 FiLM 方案使用相同的输入格式和状态更新方式，谐波、噪声和混响输出按各自结构设置。具体名称和形状见 [Piano-DDSP ONNX 张量名称与形状](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/04-piano-ddsp.md#onnx-张量合同)。

导出验证不仅比较单帧输出，还将上一帧状态连续反馈给下一帧，逐项对照 PyTorch 与 ONNX Runtime 的控制量和循环状态。这样可以发现单帧误差较小、但在长序列中逐步累积的偏差。通过该检验的 ONNX 才进入后续 OM 转换；此处的数值一致性仍不等价于音质评价或端到端音频延迟。

### MIDI-DDSP {#src-experiment-case3-midi-ddsp}

<!-- pdf-figure-here -->

![MIDI-DDSP的符号表情、帧级合成与逐声部混音](./img3/case3-midi-ddsp-architecture-textbook.png){#fig:case3-midi-ddsp-architecture width=540px .center}

*图6　MIDI-DDSP 的表情与合成网络。*

MIDI-DDSP 为已知完整乐曲的离线层级模型，不是物理 MIDI 键盘的低延迟模型。Expression Generator 先从最长 `32` 个 note/rest token 的上下文预测 `6` 维表情控制：`volume`、`vol_fluc`、`vibrato`、`brightness`、`attack` 和 `vol_peak_pos`。Synthesis Generator 再用 `64` 帧窗口、`250 Hz` 控制率生成音频控制量。[MIDI-DDSP 论文][ref-midi-ddsp-paper]和[官方仓库][ref-midi-ddsp-repo]解释了这种符号控制与音色合成的层级结构。

stateful v2 将表情预测与音色合成拆成八个可独立转换和批处理的组件。具体组件名和输入输出见 [MIDI-DDSP stateful v2 组件](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/03-om-deployment.md#midi-ddsp-stateful-v2-组件)。

模型为单声部建模。程序先把 MIDI 分成单音声部，再按静态 batch `1/2/4/8` 选择最小可容纳 OM，生成每个 stem，最后对齐并混音。双向上下文需要看到完整前后文，因此不能把这条链路直接放到按键后的 `4 ms` 实时路径中。

### DDSP-VST Feature 与 Control {#src-experiment-case3-ddsp-vst}

DDSP-VST Effect 参考[上游 DDSP-VST 实现][ref-ddsp-vst]。其计算过程分为 Feature 与 Control 两级：Feature 模型从滑动音频窗口估计基频和响度表征，Control 模型结合循环状态生成谐波、噪声与幅度控制量。两级模型的分离使音频特征提取与乐器音色建模能够采用不同的状态更新方式。

```{=latex}
\Needspace{.42\textheight}
```

![DDSP-VST的Feature与Control网络、GRU回路及音频DSP](./img3/case3-ddsp-vst-architecture-textbook.png){#fig:case3-ddsp-vst-architecture width=540px .center}

*图7　DDSP-VST 的 Feature 和 Control 网络。*

1. **Feature OM** 每次读取 `float32[1024]` 音频窗口，在 16 kHz 下每隔 320 个采样更新一次，即 50 Hz。它输出 `f0_scaled[1]`、`pw_scaled[1]`、`f0_hz[1]` 和 `pw_db[1]`。
2. **Control OM** 每 20 ms 读取 `state[512]` 及两个缩放后的特征，输出 `amplitude[1]`、`harmonics[60]`、`noise_amps[65]` 和下一帧的 `state_out[512]`。

Control 模型覆盖巴松、单簧管、长笛、口风琴、萨克斯、西塔琴、长号、小号、大号、小提琴和人声音色，共 11 类。不同音色使用相同的输入格式和状态更新方式，但通过各自的模型参数形成不同的谐波和噪声分布。

### 三套网络对比 {#src-experiment-case3-model-comparison}

- **Piano-DDSP**用于实时复音演奏，以 250 Hz 更新 16 声部的控制量，只使用当前输入和过去状态。
- **MIDI-DDSP**用于整曲渲染，以 250 Hz 生成控制量。模型可以利用整首乐曲的前后文，CPU 再将各单音声部混成 WAV。
- **DDSP-VST**用于实时单音变声，以 50 Hz 更新控制量，结合滑动音频窗口和前一帧状态。三条链路的 NPU 与 CPU 分工见[模型链路对照](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/03-om-deployment.md#模型链路对照)。

## 模型转换与 Ascend 部署 {#src-experiment-case3-model-deployment}

### 两类模型来源 {#src-experiment-case3-model-download}

三套网络进入 Ascend 部署链之前具有两种不同来源，不能将其笼统表述为同一种“模型下载”过程。

Piano-DDSP 从作者基于 DDSP-Piano 训练的 PyTorch checkpoint 导出因果、显式状态的 ONNX。两套 Google 模型都来自 TFLite。MIDI-DDSP 按层级生成过程重构为静态 ONNX 组件，将双向及自回归状态显式化。DDSP-VST 分别导出流式 Feature 和 Control ONNX，并显式传递 Control 的循环状态。

Piano-DDSP 的训练代码与模型修改见 [piano-ddsp-pytorch][ref-piano-pytorch]，导出的 ONNX 模型发布在 [Piano-DDSP 模型仓库][ref-hf-models]。MIDI-DDSP 与 DDSP-VST 分别参考 [Google MIDI-DDSP][ref-midi-ddsp-repo] 和 [Google DDSP-VST][ref-ddsp-vst] 的实现。固定模型来源的意义在于使后续差异可以归因于图变换、精度配置或硬件执行，而不是上游权重的变化。

### 从 TFLite 转为 ONNX {#src-experiment-case3-tflite-onnx}

将 TFLite 转成 ONNX 时，需要保持原模型处理数据的顺序和逐帧状态更新方式。DDSP-VST 的 Control 模型原本包含循环控制流；转换时将其改写为单步计算图，把上一帧 GRU 状态作为输入、下一帧状态作为输出，并将幅度非线性、谐波归一化和奈奎斯特频率屏蔽纳入同一图中。Feature 模型则保持滑动音频窗口与固定步长，使基频和响度估计与上游实时处理的时间尺度一致。验证时需要连续输入多帧信号，因为循环状态的误差不会在孤立单帧测试中充分显现。

MIDI-DDSP 的转换更为复杂。Expression Generator 与 Synthesis Generator 同时包含双向上下文和自回归解码，若简单按窗口截断，会破坏完整乐曲的前后文。本案例将其分解为上下文编码、条件预处理、自回归解码、基频解码和音色控制等八类组件，显式传递各级状态，并通过有效帧掩码保持填充区域不参与统计。该设计既满足 ONNX 静态形状约束，又保留完整 MIDI 序列上的前后文和逐帧状态更新。

具体转换遵循以下方法：

1. 以 TFLite 模型和一组连续参考输入为起点，记录初始状态、逐帧输出及状态演化，而非只保存孤立样本。
2. 识别 TFLite 子图中的常量权重、张量布局、门控顺序和后处理操作，逐项核对输入输出张量的形状、类型和含义。
3. 将动态循环和张量列表改写为固定形状的单步或分段 ONNX 图，把所有跨调用信息显式表示为状态输入输出。
4. 对广播、归一化、填充掩码和非线性后处理逐项对齐，避免框架默认处理方式的差异改变声学控制量。
5. 使用相同输入连续运行 TFLite 与 ONNX，比较控制量、离散采样结果和循环状态；通过闭环对照后再执行 ONNX 结构检查。

两类转换均以 TFLite 输出为参考，比较连续控制量、离散采样结果和状态演化；只有当 ONNX 在相同输入下保持规定误差范围内的一致性，才能进入硬件编译阶段。这种做法把“模型可以被转换”与“转换后仍实现同一算法”区分开来。

### ONNX 到 OM 的转换与验证 {#src-experiment-case3-atc-pipeline}

![模型来源校验、ONNX验证、板端ATC转换与OM发布](./img3/case3-model-deployment-pipeline-textbook.png){#fig:case3-model-deployment-pipeline width=540px .center}

*图8　从 ONNX 验证到 OM 发布。*

ONNX 首先按照 [ONNX 官方规范][ref-onnx]检查计算图、张量名称、形状和数据类型，再由与开发板匹配的 CANN 工具链转换为 OM；ATC 参数及目标芯片配置应以 [Ascend CANN 官方文档][ref-ascend]为准。精度模式不是孤立的编译选项，而会改变循环状态和声学控制量的数值行为，因此不同网络应依据参考误差与实时预算分别确定，不能仅以转换成功或模型文件大小作为选择标准。

验证分为四个相互衔接的层次：

1. **核对结构**。逐项比对 OM 与 ONNX 的张量名称、形状、类型和状态维度。
2. **比较数值**。用固定输入和连续状态回路比较 ONNX 与 OM，确认误差受控且没有 NaN 或 Inf。
3. **测量时延**。预热后统计延迟分布，用高百分位判断推理能否稳定赶上控制周期。
4. **检查音频**。确认输入输出非静音、缓冲与设备路由正常，检查削波和长时间运行中的状态增长。

其中，Piano-DDSP 尤其需要考察全局状态与逐声部状态的长期累积误差；MIDI-DDSP 需要保持双向上下文、自回归采样和整曲统计；DDSP-VST 则需要联合验证 Feature 与 Control 的控制周期。详细转换命令、张量夹具和报告格式见[模型与 OM 部署文档](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/03-om-deployment.md)。

### 板端模型的运行条件 {#src-experiment-case3-runtime-model-boundary}

三套模型在板端统一用 PyACL 调用 OM。如果输入输出的张量规格不匹配、循环状态有误或音频设备不可用，程序会结束会话并释放资源。ONNX 和 TFLite 用于对照输出数值，性能测试在板端运行 OM 并检查完整的音频流程。

## 后端设计 {#src-experiment-case3-backend}

### 服务分层与作业模型 {#src-experiment-case3-fastapi}

后端以 FastAPI 为服务框架，统一提供静态界面、控制接口、实时事件和文件访问。耗时的 MIDI 渲染交给后台作业，HTTP 请求可以在渲染完成前返回。

![FastAPI后端的控制、互斥、执行、事件与存储](./img3/case3-backend-architecture-textbook.png){#fig:case3-backend-architecture width=540px .center}

*图9　FastAPI 后端与音频资源协调。*

MIDI-DDSP 渲染采用异步作业模型。输入 MIDI、声部分配、模型选择与合成参数共同确定一次渲染上下文，输出 WAV 与任务元数据构成可追溯的结果版本。关系数据库只承担索引和检索功能，原始 MIDI、音频产物及其元数据仍是实验记录的主体；这种安排既支持同一乐曲的多方案比较，也避免界面状态成为唯一的数据来源。

### 资源互斥与实时钢琴 {#src-experiment-case3-resource-coordinator}

资源协调层对以下会占用 NPU 或物理音频设备的流程实行互斥：

- 触摸屏、电脑键盘与实体MIDI键盘共享同一个Piano-DDSP实时会话；
- DDSP-VST Effect 双工链路；
- MIDI-DDSP 板端 WAV 播放；
- 麦克风输入测试；
- 扬声器左右声道测试。

冲突请求会被显式拒绝，而不是让多个任务同时打开同一硬件。会话在正常停止、异常退出或设备断开时均需释放资源；设备和模型的实际路径由后端管理，浏览器只表达选择意图。由此可以把一次实验的输入、模型与输出路由固定在明确的资源组合上。

实时钢琴在独立常驻进程中维持神经状态和音频状态。MIDI 按下事件立即进入状态机，过早到达的释放事件只延长合成内部的最小发声门限，从而避免一次浏览器刷新周期内的快速点按退化为零长度声音。重复音符、延音踏板、声部替换和异常断开都在同一状态机中处理，以保证有限声部槽位能够被确定地占用和回收。

合成结果先写入有界队列，再依据交互延迟与抗抖动需求组合为不同长度的音频块。较短的缓冲提高按键响应，但对推理抖动和设备调度更敏感；较长的缓冲能够提高连续性，却增加演奏反馈延迟。合成增益、系统混音器音量和音箱硬件音量属于三个独立控制层，评价时应分别记录，避免把音量变化误判为模型幅度变化。

### DDSP-VST 音频线程与安全控制 {#src-experiment-case3-effect-runtime}

Effect 的固定链路为：`48 kHz 双声道摄像头输入 -> 单声道 -> 16 kHz -> 1024 窗/320 步长 -> Feature OM -> Control OM -> DDSP 合成 -> 48 kHz 双声道输出`。输入和输出使用 `parec`、`paplay` 对应的 PulseAudio source/sink，不使用 monitor，也不在设备丢失后自动改路。

噪声门先校准环境底噪，再用开启阈值、迟滞、保持、开启和关闭时间平滑门增益。默认只输出转换后的声音，输出增益为 `-18 dB`。持续过载会进入明确的安全静音，并在状态和 WebSocket 中报告；不会继续输出可能削波的声音。

![DDSP-VST实时效果会话的启动、失败和有序停止](./img3/case3-ddsp-vst-sequence-textbook.png){#fig:case3-ddsp-vst-sequence width=540px .center}

*图10　DDSP-VST 会话的启动与停止。*

### 查询、命令与实时事件 {#src-experiment-case3-api}

用 **REST 查询**读取模型、设备、系统状态和历史作业的快照。用 **REST 命令**启停会话、改参数、发起渲染或测试设备，由服务端检查资源条件并返回结果。

音符边沿、踏板变化、作业进度、设备变化和实时指标通过 **WebSocket** 推送，避免轮询漏掉短事件。MIDI、WAV、录音和报告通过独立的文件接口传输。

浏览器提交模型和设备的编号及允许范围内的参数，由服务端确定实际使用的模型和设备。连接中断后，浏览器先重新查询当前状态，再继续接收实时事件。请求地址和字段说明见[WebUI 与 API 指南](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/02-webui.md)。由于服务直接控制音频与模型资源，部署范围应限定在可信网络中。

## 前端设计 {#src-experiment-case3-frontend}

### 信息架构与状态同步 {#src-experiment-case3-frontend-stack}

前端以 React、TypeScript 和 Canvas 构成交互层，按照实时演奏、MIDI 文件渲染、麦克风音色转换和设备管理四类任务组织顶层信息。触摸琴键与实体 MIDI 键盘共享同一实时演奏工作区和后端会话，只在输入方式上切换，避免把同一模型和参数拆成两套彼此漂移的界面。

界面状态分为三类：用户偏好、服务端快照和实时事件。音色显示方式、键盘范围等偏好可以保存在浏览器中；模型可用性、设备选择和会话生命周期以服务端为准；音符、作业进度和音频指标则由事件流更新。恢复页面时先读取快照，再接续事件，能够在刷新或短暂断线后重新建立一致状态。会话运行期间锁定会改变模型或设备归属的选项，以免界面选择与实际音频链路脱节。

低频状态采用周期性查询，短暂变化采用 WebSocket 推送。工作区按需加载，包含连续动画的视图在不可见时暂停绘制，使界面更新不会与音频线程争夺不必要的 CPU 时间。运行、不可用、故障、输入门和安全静音等状态同时使用文字、图标和颜色表达，保证信息不依赖单一视觉通道。

### 两个钢琴卷帘的时间模型 {#src-experiment-case3-canvas}

实时卷帘以 WebSocket 音符边沿为时钟，缓存键位和网格，只更新新增轨迹与当前按键。它限制刷新率、像素密度和历史长度，空闲时停止绘制。

文件卷帘以完整 MIDI 时间轴和播放位置为准，将静态网格、音符和动态光标放在不同 Canvas 层，避免为每个音符创建界面节点。

实时卷帘保留短音符的最小可见高度；状态快照只用于重新同步当前按键，不能反推已错过的短音符。文件卷帘支持声部颜色、拍号网格、缩放、拖动、进度光标和活动音符，但不是 MIDI 编辑器。

### 触摸屏、桌面和手机布局 {#src-experiment-case3-responsive}

响应式设计不以某一种屏幕尺寸作为成立条件，而以内容优先级、可用空间和输入方式决定布局。宽视口并排显示控制面板与主要可视化区域，空间收窄时依次换行或折叠次要信息；钢琴键盘和卷帘保持自身比例并在容器内缩放。触控目标应留有足够间距，连续滑块与离散命令采用不同控件，文本标签不得因缩放而被截断。

移动布局将高频工作流保留在可达位置，并处理浏览器安全区；桌面布局则强调横向比较和键盘焦点。所有布局都应避免文档级横向滚动、控件重叠和状态跳动，同时保留页签的键盘切换、屏幕阅读器可读的控件名称和清晰的焦点顺序。由此，界面可以适应不同显示设备，而不把案例能力绑定到某一分辨率或物理尺寸。

## 逐页界面与操作说明 {#src-experiment-case3-ui-guide}

本节截图用于说明界面和操作。更新的演奏、音频库与音色转换画面取自8T开发板。板端地址、音色和外设随课堂配置变化。判断NPU是否能运行时，结合设备可见性、模型加载状态和OM推理结果。

### 实时演奏 / 触摸屏 {#src-experiment-case3-ui-touch}

![实时演奏工作区的触摸屏模式](./img3/case3-ui-touch-performance.png){width=760px .center}

*图11　实时演奏工作区的触摸屏模式*

1. 在「实时演奏」选「触摸屏」，设置音色与音频输出，点「开始演奏」。
2. 点按屏幕琴键，确认声音和卷帘音符同步出现。用「八度」调整音域，演奏结束后点「停止」。

### 实时演奏 / MIDI 键盘 {#src-experiment-case3-ui-midi-keyboard}

![实时演奏工作区的 MIDI 键盘模式](./img3/case3-ui-midi-keyboard.png){width=760px .center}

*图12　实时演奏工作区的 MIDI 键盘模式*

1. 把实体 MIDI 键盘接到开发板。在「实时演奏」选「MIDI 键盘」，选择对应的输入端口和音频输出。
2. 点「开始演奏」，在实体键盘上弹几次轻音和重音，核对屏幕高亮和卷帘。换端口前先点「停止」。

### 实时演奏 / 电脑键盘 {#src-experiment-case3-ui-computer-keyboard}

![电脑键盘模式选中当前浏览器，钢琴上显示双排键位和重叠音](./img3/case3-ui-computer-keyboard.png){width=760px .center}

*图13　电脑键盘模式与浏览器音频输出*

电脑与开发板连在同一个局域网时，可以用电脑的键盘和扬声器完成首次试奏。

1. 在电脑浏览器打开开发板的工作台地址。进入「实时演奏」，选择「电脑键盘」。
2. 将「音频输出」设为「当前浏览器」，低音量起步，点击「开始演奏」。
3. 按`Z`弹C4。依次按`M`、`,`、`.`、`/`，应听到B4、C5、D5、E5，并看到卷帘上出现四个音符。完成后点「停止」。

| 音域 | 白键 | 黑键 |
| --- | --- | --- |
| C4至B4 | `Z X C V B N M` | `S D G H J` |
| C5至C6 | `Q W E R T Y U I` | `2 3 5 6 7` |
| 下排延伸至E5 | `,`弹C5，`.`弹D5，`/`弹E5 | 通过上排演奏 |

重叠键`Q`与`,`、`W`与`.`、`E`与`/`分别对应同一个音。同时按住一对键只发一个音，松开最后一个键时才停音。`←`和`→`移动八度，按住空格延音。把焦点从参数输入框移回演奏区后再弹奏。最初的音域为C4至C6，后续会沿用浏览器保存的音域。

### MIDI-DDSP 音频库 {#src-experiment-case3-ui-library}

![MIDI-DDSP 音频库页面](./img3/case3-ui-midi-ddsp-library.png){width=760px .center}

*图14　MIDI-DDSP 音频库页面*

1. 在「音频库」选择曲目和渲染版本。库中没有 WAV 时，先到「新建渲染」生成一份。
2. 在「播放位置」选择「当前浏览器」，等音频加载后点「浏览器播放」，查看卷帘光标是否随播放推进。

### MIDI-DDSP 新建渲染 {#src-experiment-case3-ui-render}

![MIDI-DDSP新建渲染页面](./img3/case3-ui-midi-ddsp-render.png){width=760px .center}

*图15　MIDI-DDSP 新建渲染页面*

1. 打开「新建渲染」，选择已有曲目或上传 `.mid`、`.midi` 文件，检查卷帘中的声部分配和每个声部的音色。
2. 选定模型包后点「开始渲染」。完成后可下载 WAV，也可到「音频库」选择新版本播放。

<!-- pdf-page-break -->

### DDSP-VST 音色 {#src-experiment-case3-ui-vst-tone}

![DDSP-VST 音色页面](./img3/case3-ui-ddsp-vst-tone.png){width=760px .center}

*图16　DDSP-VST 音色页面（选择 USB 摄像头麦克风和「当前浏览器」）*

1. 停止实时演奏后进入「DDSP-VST」，选择开发板识别的实体麦克风，例如 `USB CAMERA Analog Stereo`。选好音色和「当前浏览器」或板端音箱，点「启动」。
2. 安静等待校准完成，再用独立声源播放稳定的单音，听取转换结果。结束时点「停止」。若「输入」为空，到「设备」检查麦克风。

### DDSP-VST 输入门 {#src-experiment-case3-ui-vst-gate}

![DDSP-VST 输入门页面](./img3/case3-ui-ddsp-vst-gate.png){width=760px .center}

*图17　DDSP-VST 输入门页面*

1. 在变声运行时打开「输入门」，保持安静并点「重新校准」，等待界面显示底噪和门限。
2. 用稳定单音试验输入门。底噪触发时提高开启门限，轻声被截断时适当降低门限。门在阈值附近频繁开关时可调大迟滞。

### DDSP-VST 效果 {#src-experiment-case3-ui-vst-effects}

```{=latex}
\Needspace{.50\textheight}
```

![DDSP-VST 效果页面](./img3/case3-ui-ddsp-vst-effects.png){width=760px .center}

*图18　DDSP-VST 效果页面*

1. 在「效果」从默认的 `-18 dB` 输出增益开始试听。默认混响为 0，可逐步调高并听尾音变化。
2. 若出现「安全静音」，点「停止」，检查输入电平和增益后再试。

<!-- pdf-page-break -->

### 设备概览 {#src-experiment-case3-ui-device-overview}

<!-- pdf-figure-here -->

![设备概览页面](./img3/case3-ui-devices-overview.png)

*图19　设备概览页面*

<!-- pdf-page-break -->

1. 打开「设备概览」，确认开发板在线、可见 NPU，所需的 OM 模型已列出。
2. 按实验检查音频输出、实体麦克风或 MIDI 端口。选好设备后，回到对应工作区实际试奏或播放。

### 音频输出与扬声器测试 {#src-experiment-case3-ui-audio-output}

![音频输出与扬声器测试页面](./img3/case3-ui-devices-audio-output.png)

*图20　音频输出与扬声器测试页面*

1. 在「设备」页选择音频输出，设定测试声道，并从较低增益开始。
2. 点「开始测试」，听选定声道是否发声，同时观察左右声道电平。需要提前结束时点「立即停止」。

### 音频输入与麦克风测试 {#src-experiment-case3-ui-audio-input}

![音频输入与麦克风测试页面](./img3/case3-ui-devices-audio-input.png)

*图21　音频输入与麦克风测试页面*

1. 在「设备」页选择标为 `CAPTURE` 的实体麦克风，设定时长并点「开始输入测试」。
2. 讲话并观察实时电平与峰值是否变化。需要提前结束时点「立即停止」。

### MIDI 设备 {#src-experiment-case3-ui-midi-device}

![MIDI 设备页面](./img3/case3-ui-devices-midi.png)

*图22　MIDI 设备页面*

1. 把 MIDI 键盘接到开发板，在「设备」页打开「MIDI」页签，核对设备型号、键数和输入端口。
2. 拔插后刷新设备清单。确认端口可用后，回到「实时演奏」选择该端口试弹。

### 运行环境 {#src-experiment-case3-ui-runtime}

![运行环境页面](./img3/case3-ui-devices-runtime.png)

*图23　运行环境页面*

<!-- pdf-page-break -->

1. 打开「运行环境」，确认服务使用 `ascend`，Python 版本为 3.9.25，运行依赖已找到。
2. 核对 OM 资产和目标板型。若显示 NPU 警告，结合模型加载与实际推理结果判断。

### 布局验收场景 {#src-experiment-case3-viewport-matrix}

1. **横向触摸屏和桌面**。检查完整导航及并排区域。触摸屏上实际点按琴键，确认无裁切及滚动冲突。桌面上确认参数区无重叠，Canvas 和表格无横向溢出。
2. **平板、窄窗口和手机**。缩窄页面检查控制组换行、次要信息折叠、页签及文字完整、触控间距合适。手机上再确认核心命令可达，安全区正常，页面无横向滚动。

## 从零复现实验 {#src-experiment-case3-reproduction}

### 接线与启动检查 {#src-experiment-case3-bringup}

1. 断电状态连接开发板电源、启动存储、HDMI 屏幕和 USB 触控线。
2. 连接音频输出、摄像头或独立麦克风以及 MIDI 键盘；高功耗 USB 设备较多时使用合规的独立供电 Hub。
3. 连接网线或 Wi-Fi，启动开发板，确认触摸和桌面正常。
4. 在开发板查看 IPv4、USB、ALSA/PulseAudio 和 MIDI；这些是板端只读诊断，不在开发电脑执行。

```bash
ip -4 address
lsusb
pactl list short sinks
pactl list short sources
cat /proc/asound/cards
cat /proc/asound/seq/clients
```

在 `pactl list short sources` 中，麦克风应显示为实体 capture source。名称以 `.monitor` 结尾的条目是输出回放监视源，不能用于 DDSP-VST 或麦克风输入测试。

### 开发电脑准备与本地测试 {#src-experiment-case3-local-setup}

```powershell
# 从 Ascend310 仓库根目录执行
cd samples\case3
python -m pip install -r requirements.txt
python -m pytest -q

cd webui
npm ci
npm run test
npm run build
npm run test:e2e
```

各 npm 命令的职责不同：

1. 首次准备环境、缺少 `node_modules` 或锁文件变化后，用 `npm ci` 按锁文件安装依赖。
2. 修改前端逻辑、组件或相关样式后，用 `npm run test` 跑 Vitest。前端源码变化后执行 `npm run build`，完成 TypeScript 检查并生成部署用的 `webui/dist`。
3. 发布前，或工作流、响应式布局、Canvas 有变化时，运行 `npm run test:e2e` 检查生产页面。

开发板不安装 Node 或 npm，也不运行 Vite 生产服务器。它只接收开发电脑生成的 `webui/dist/`。

### 模型准备与转换检查 {#src-experiment-case3-prepare-models}

Piano-DDSP 使用作者训练并验证的 ONNX。MIDI-DDSP 和 DDSP-VST 使用从上游 TFLite 转换并做过数值对照的 ONNX。运行 ATC 前，核对模型版本、输入输出张量和参考结果，确认三者属于同一个模型和音色。

ONNX 到 OM 的转换和 PyACL 验证必须在真实 Ascend 开发板上完成，开发电脑不安装或模拟 CANN。各模型族的输入形状、循环状态和精度判据不同，应依据[模型与 OM 部署文档](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/03-om-deployment.md)与[Piano-DDSP 模型说明](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/04-piano-ddsp.md)执行，并保留足以复核图变换和数值对照的实验记录。

### 工作台部署与启动 {#src-experiment-case3-deploy}

课堂使用已准备好的发行目录时，可直接从第 3 步开始。

1. **准备程序。** 从公开仓库获取课程指定的 Git 提交，在开发电脑构建同一版本的 `webui/dist`。
2. **部署到开发板。** 将程序和前端产物放到 `/home/HwHiAiUser/Documents/Ascend310/deployments/case3/<板型>/<发行ID>/`。8T 选 310B4 模型包，20T 选 310B1 原生包。按工程文档锁定模型发布版本、核对 SHA-256，并安装运行依赖。
3. **启动并试奏。** 将下面的 `<板型>` 和 `<发行ID>` 换成实际值，板型填 `8t` 或 `20t`。在同一个板端终端执行。启动后在电脑浏览器打开日志中的局域网地址（端口 `8765`），用「电脑键盘」完成首次试奏。

```bash
cd '/home/HwHiAiUser/Documents/Ascend310/deployments/case3/<板型>/<发行ID>/samples/case3' || exit 1
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
# 20T 开发板先执行 export CASE3_MODEL_SOC=Ascend310B1
python scripts/run_webui.py
```

固定提交检出、8T 与 20T 模型下载和校验、依赖安装、切换及启动检查的完整命令见[工程部署文档](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/03-om-deployment.md#工作台版本化部署)。

### 功能验收顺序 {#src-experiment-case3-acceptance-order}

1. **设备**：确认板端在线、NPU可见、Python使用`ascend`及所需模型已索引。按后续实验选择外设。
2. **实时演奏**：用「电脑键盘」和「当前浏览器」先试奏单音和跨八度音阶。接有触摸屏时，再测试快速点按、多指、延音和移调。
3. **MIDI 键盘**：测试力度、重复音、快速音阶、CC64、断开重连和无悬挂音符。
4. **MIDI-DDSP**：选择 MIDI，检查声部分离和分配，渲染 WAV，切换版本并测试开发板/浏览器播放。
5. **DDSP-VST**：停止钢琴会话，选择实体麦克风与输出位置，点「启动」。安静等待校准，再以独立单音声源测试音色。

真实音频验收至少记录推理耗时、队列延迟、总延迟、PCM 非零、削波、capture overflow 和 playback underrun。仅有 HTTP 200 不能证明发声正确。

## 性能评价与故障排查 {#src-experiment-case3-results}

### DDSP-VST 板端长稳评价方法 {#src-experiment-case3-measured-results}

为避免把接口连通性、单模型推理或短时运行误写成实时音频性能，本案例采用长时间双工测试评价 DDSP-VST Effect。评价协议包括：

- 固定实体音频输入、待测 Control OM 和实体音频输出；
- 使用独立单音声源，禁止把扬声器到麦克风的声学反馈当作输入；
- 持续至少 `600 s`，状态每 `10 s` 采样一次，处理帧数持续增长；
- 存在非静音输入、非静音输出和有效 F0；
- Feature 与 Control 的合计 p95 小于 `20 ms`，软件总延迟小于 `150 ms`；
- capture overflow、playback underrun、clipped samples 均为 `0`，且 safety mute 未触发。

其中，p95 表示采样期间耗时分布的第 95 百分位数，时间单位均为毫秒。`20 ms` 和 `150 ms` 是本案例的验收阈值，不是未执行测试时的性能结论。

只有同时满足上述条件的报告，才能作为板端性能结论的证据。接口响应、单独的 OM 冒烟测试或页面截图均不能替代双工长稳评价；未通过的实验也应保留原始指标，以免在事后选择性呈现结果。

### 常见问题 {#src-experiment-case3-troubleshooting}

- **页面正常但无声**。先用扬声器测试确认路由，再查会话、输出设备、系统静音、合成增益、PCM 是否非零和 underrun。每次只调一处音量。蓝牙无声时检查板端 A2DP sink 和连接 profile。设备中途断开时停止会话，重新枚举后手动选择。
- **DDSP-VST 误触发或无输出**。确认选中实体麦克风，在安静时重新校准底噪。误触发时提高开启门限并保留迟滞和保持时间。无输出时查看 `pw_db` 是否超过门限、是否安全静音，以及两个后端是否都为 `acl/om`。
- **按键抖动、漏音或挂音**。快速 MIDI 抖动时检查重复事件、声部复用、FIFO、underrun 及后端 16 ms 最小发声门。触摸漏音时查多指触控、手势冲突和 `pointerdown/up/cancel`。挂音时先执行 `panic`，再查 `note_off`、CC64 和断线后的来源释放。
- **网络、模型或 NPU 异常**。无 IPv4 时检查 DHCP、网线和地址冲突。模型校验失败时核对版本和清单并重新下载损坏文件。遇到 `Health: Alarm` 时检查设备可见性和实际 OM 推理，推理失败时保留 CANN 日志。

更多板端日志、ATC/OOM、音频和兼容性案例见[测试故障排查记录](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/11-troubleshooting.md)与[音频输出说明](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/06-audio-output.md)。

### 开发电脑与板端测试 {#src-experiment-case3-test-matrix}

1. **开发电脑**。用 pytest 检查 MIDI 边沿、最小门长、资源冲突、索引重建、模型后端、监视源拒绝、参数和线程清理。用 Vitest 检查 React 的加载、不可用、运行、故障、安全静音、触摸和中文音色。用 Playwright 检查不同视口、导航、输入切换、快速触摸、Canvas 非空且无横向溢出，以及 MIDI-DDSP 单卷帘。
2. **开发板**。用 PyACL 和参考 NPZ 核对张量名称、形状和类型，测量 1,000/10,000 帧的精度和 P95/P99，并检查 NaN/Inf。真实双工和听音检查 PCM 非零、路由、总延迟、overflow、underrun、clipping 及设备断开。

本地测试不得运行 PyACL、ATC、OM 推理或 `npu-smi`；这些结果必须来自真实 Ascend 310B。

## 板端实测记录 {#src-experiment-case3-board-evidence}

Case 3 已完成人工功能验收。验收项目包括电脑键盘演奏与浏览器出声、MIDI-DDSP 渲染与播放、DDSP-VST 麦克风变声，均已通过。

### 20T 原生包部署后的双板复测 {#src-experiment-case3-native-310b1-results}

**表2　8T 与 20T 原生 OM 实测对照**

| 链路 | 指标 | 8T（310B4） | 20T（310B1） |
| --- | --- | ---: | ---: |
| Piano-DDSP | 单帧 P95（ms） | 1.060 | 0.882 |
| | 单帧 P99（ms） | 1.098 | 1.028 |
| MIDI-DDSP | 整曲渲染（s） | 16.339 | 16.015 |
| DDSP-VST | Feature P95（ms） | 10.144 | 5.228 |
| | Control P95（ms） | 1.008 | 0.796 |
| | 双模型同帧 P95（ms） | 11.137 | 5.976 |

两块板生成的 WAV 均为 12.936 秒。20T 的 WAV 实测 PCM16 峰值为 2316。

两块板使用相同计时脚本，OpenMP 和 OpenBLAS 均为 1 个线程。Piano-DDSP 使用 FiLM-FDN 模型做闭环测试，输入 MIDI 音高 60、力度 96，预热 30 帧后计时 1,000 帧，末帧基频均为 261.626 Hz。MIDI-DDSP 用同一份 30 音符的 `ddsp-test.mid`，以小提琴音色、48 kHz 和随机种子 `1201103` 在各板渲染一次。DDSP-VST 以 16 kHz 的 440 Hz 数字单音驱动 Feature＋Violin Control 闭环，预热 30 帧后计时 300 帧，两板基频中位数均为 440.702 Hz。

### 实测中容易遇到的问题 {#src-experiment-case3-board-lessons}

- **卷帘有音符，电脑却没声音。** 先确认「音频输出」选的是「当前浏览器」，再检查浏览器标签页是否静音。电脑键盘支持双排和重叠音，可依次按 `M`、`,`、`.`、`/`，一边听 B4 至 E5 是否连续发声，一边看卷帘是否同步。这一步把键盘输入和声音输出都检查到了。
- **MIDI 渲染结束后，还要确认所选版本能播放。** 两块板都用同一首 MIDI 生成了 12.936 秒的 WAV。课堂复测时，到「音频库」选刚生成的版本，把「播放位置」设为「当前浏览器」，点击「浏览器播放」后核对声音和卷帘光标。表里的 16 秒左右是整曲渲染耗时。
- **麦克风有输入，但变声断续或被环境声触发。** 选开发板识别的 USB 摄像头麦克风，在安静时重新校准输入门，再用稳定单音试听。底噪触发时调高开启门限，轻声被截断时适当调低。双板数字单音测试中，两板估计出的基频中位数同为 440.702 Hz，双模型同帧 P95 均低于 20 ms 控制周期。课堂复测麦克风、输入门和浏览器出声时，还需要实际试听。
- **20T 转换迟迟没有生成 OM。** DDSP-VST Feature 首次转换在 120 秒被外层时限终止。用同一份 ONNX 放宽时限后，ATC 在约 4 分钟后完成，生成的原生 OM 也通过了板端推理初检。自行转换时，遇到类似现象先看 ATC 日志和退出原因。课堂部署可直接下载并校验已经发布的原生模型包。详见 [OM 转换复查](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/03-om-deployment.md#20t-原生-om-转换超时复查)。

早期模型测量、双板兼容试运行及首次启动检查见[历史实测记录](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/10-benchmark-results.md#case-3-历史板端实测)。

## 系统分层、总结与参考资料 {#src-experiment-case3-code-and-references}

### 软件分层 {#src-experiment-case3-directory-tree}

交互层展示演奏、渲染、变声和设备状态，只提交用户操作。服务与协调层校验请求、管理作业、同步事件并分配共享资源。神经推理层维护张量和循环状态，调用 OM 生成控制量。信号处理层据此完成谐波、噪声、混响、重采样、缓冲和设备输出。实验记录层关联输入、配置、音频产物与评价结果，独立于实时控制路径。

这种分层对应不同的时间尺度：交互事件要求及时响应，神经控制按固定帧率递推，音频设备持续消费采样块，离线作业则以完整乐曲为单位。将这些时间尺度分离，是在同一设备上维持实时性与可复现性的基础。

### 浏览器与后端如何交换数据 {#src-experiment-case3-module-map}

系统的数据流遵循单向责任关系：浏览器表达操作意图，后端确定模型与设备资源，OM 预测低维声学控制量，CPU DSP 将控制量转换为波形，实验记录层保存可复核的输入与结果。状态流则沿相反方向返回：音频线程和模型运行时产生指标，服务端汇总为快照与事件，界面据此更新显示。

这一边界有两个方法论意义。其一，模型推理耗时与端到端音频延迟可以分别测量，避免把缓冲或无线传输延迟归因于 NPU；其二，界面刷新、设备切换和文件索引不会直接改变正在执行的神经状态，从而降低交互层扰动实时链路的风险。

### 继续阅读 {#src-experiment-case3-further-reading}

- [Case3 代码总览](https://github.com/zhouxzh/Ascend310/tree/main/samples/case3)
- [系统分层设计](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/01-overview.md)
- [WebUI、操作与 API](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/02-webui.md)
- [Piano-DDSP 模型与实时演奏](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/04-piano-ddsp.md)
- [MIDI-DDSP 与 DDSP-VST 对比](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/13-midi-ddsp-vs-ddsp-vst.md)
- [MIDI-DDSP 的实时与离线处理](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/05-midi-ddsp-realtime.md)
- [模型与 OM 部署](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/03-om-deployment.md)
- [音频输出与设备选择](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/06-audio-output.md)
- [测试故障排查](https://github.com/zhouxzh/Ascend310/blob/main/samples/case3/docs/11-troubleshooting.md)

### 总结 {#src-experiment-case3-summary}

本案例展示了三类 DDSP 模型在边缘设备上的不同研究路径。Piano-DDSP 由作者基于 PyTorch 实现并在 MAESTRO 数据上训练，通过显式循环状态支持低延迟复音演奏；MIDI-DDSP 与 DDSP-VST 则从 Google 项目的 TFLite 模型出发，在保持分层模型的前后文信息和逐帧状态更新的前提下迁移到 ONNX 与 OM。三者共享“神经网络预测控制量、宿主 DSP 生成波形”的基本范式，却分别对应因果复音控制、完整乐曲建模和实时单音转换三种时间问题。

排查声音异常时，先用固定输入核对模型输出，再分别查看 NPU 推理耗时、CPU 音频缓冲和声音输出位置。最后用实际演奏或麦克风试听，确认整条流程能正常出声。

### 参考资料 {#src-experiment-case3-references}

[ref-ddsp-paper]: https://arxiv.org/abs/2001.04643 "DDSP: Differentiable Digital Signal Processing"
[ref-ddsp-repo]: https://github.com/magenta/ddsp "Magenta DDSP official repository"
[ref-midi-ddsp-paper]: https://openreview.net/forum?id=UseMOjWENv "MIDI-DDSP: Detailed Control of Musical Performance via Hierarchical Modeling"
[ref-midi-ddsp-repo]: https://github.com/magenta/midi-ddsp "Magenta MIDI-DDSP official repository"
[ref-ddsp-vst]: https://github.com/magenta/ddsp-vst "DDSP-VST upstream repository"
[ref-piano-ddsp]: https://github.com/lrenault/ddsp-piano "DDSP-Piano upstream repository"
[ref-piano-pytorch]: https://github.com/zhouxzh/piano-ddsp-pytorch/tree/main "Piano-DDSP PyTorch training and ONNX export"
[ref-maestro]: https://magenta.withgoogle.com/datasets/maestro "MAESTRO paired piano audio and MIDI dataset"
[ref-hf-models]: https://huggingface.co/zhouxzh/piano-ddsp-ascend310 "Piano-DDSP model repository"
[ref-onnx]: https://onnx.ai/onnx/ "ONNX official documentation"
[ref-ascend]: https://www.hiascend.com/document "Ascend CANN official documentation"
[ref-orange-pi]: https://www.orangepi.org/html/hardWare/computerAndMicrocontrollers/details/Orange-Pi-AIpro%288-12t%29.html "Orange Pi AIpro product page"
