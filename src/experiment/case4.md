# 案例 4：掌纹识别

将手掌放到摄像头前，程序怎样判断它是否属于已经登记的人？首先要从画面中找到手部，区分掌心与手背，再提取掌纹特征，与登记时保存的特征进行比较。背景、姿态和图像清晰度都会影响结果，因此识别程序还需要说明失败发生在哪一步。

本案例使用昇腾310B开发板搭建掌纹识别工作台。读者先上传一张无手图像，观察程序如何处理；再在具备摄像头条件时登记左右掌，并用新采集的图像检查识别结果。浏览器可以显示检测框、掌心判断和匹配分数，便于逐步理解识别过程。

配套程序见[Case4源码](https://github.com/zhouxzh/Ascend310/tree/main/samples/case4)。本篇以已部署的课堂设备为实验起点，并说明如何准备新设备。

## 这项任务解决什么问题 {#src-experiment-case4-problem}

普通摄像头看到的是整幅画面，里面可能有背景、手背、手掌、多个手部区域和模糊帧。掌纹模板却只应由质量足够的掌心ROI生成。若把整幅画面直接缩小后拿去检索，背景和姿态变化会被错误地当成身份差异，学生也无法判断错误发生在检测、掌心判断、ROI还是模板比较。

浏览器负责提交图像和显示结果；开发板上的FastAPI服务负责接收请求、调用NPU模型和读写模板库。摄像头图像在开发板采集，上传图片则来自浏览器。

![浏览器提交图像，开发板服务调用NPU模型并访问独立模板库](img4/palmprint-system-overview.png){width=420px .center}

系统概览图首先要分清四个责任边界。浏览器只负责采集输入和显示结果；FastAPI负责组织一次请求；手掌检测、掌心分类和掌纹特征三个模型分别由独立运行器（runner）加载；模板存储负责保存和检索向量。图中任一层失败，都不能用“页面返回了HTTP200”代替整条识别链路通过。

本教程采用下图所示的统一掌纹识别流程。检测、掌心判断、ROI检查和模板比较依次执行；未满足某一步要求时，返回相应原因，停止本帧的后续识别。

![掌纹识别流程：手部检测、掌心判断、ROI检查、特征提取和模板比较，以及未满足条件时的停止分支](img4/palmprint-minimal-loop.png){width=380px .center}

沿主线读图时，先看每个模型处理什么输入，再看右侧停止分支。无手时只执行检测模型；后面的分类与特征模型不会运行。检测到目标但掌心分类未通过时，程序不会创建身份ROI；掌心通过但ROI质量不足时，不会调用CCNet；有合格向量但没有兼容模板时，应报告空库。不同停止位置对应不同排查层，不能统一写成“识别失败”。

图中的单类别检测器只回答“手部区域在哪里”，并不自动判断左掌或右掌。左掌、右掌由操作者在注册时选择，分别写入同一人员的两个模板。这个设计避免把一次不可靠的左右判断写进生物模板。

## 你将学会什么 {#src-experiment-case4-learning-outcomes}

完成本案例后，读者能够：

1. 画出从整幅图像到匹配结果的处理过程，说明检测、掌心判断、ROI、特征和模板的作用。
2. 读取模型输入输出的尺寸与类型，说明任务适配、模型文件和SoC/CANN条件怎样共同决定一个模型能否进入识别菜单。
3. 在8T或20T板上启动工作台，通过上传图像确认NPU参与了计算，并分别读取任务结论与数值证据。
4. 为同一人员分别登记左右掌，并用未参与登记的图像检查匹配结果。
5. 根据接口响应和运行日志，区分设备故障、模型运行错误、掌心判断错误与识别错误。

## 开始前需要什么 {#src-experiment-case4-prerequisites}

开始实验前，需要会使用Linux终端、激活Python环境和发送HTTP请求。开发电脑用于构建前端；开发板只运行已经构建好的静态前端和Python服务。

板端需要满足以下条件：

- Ascend310B1 / 20T或Ascend310B4 / 8T；两种档位必须使用各自生成的OM。
- `ascend`环境中的Python3.9.25、OpenCV、FastAPI与PyACL可用。
- 在同一终端执行`source /usr/local/Ascend/ascend-toolkit/set_env.sh`后能够导入`acl`。
- CCNet、手部检测器和掌心分类器的OM文件已按当前SoC与CANN版本检查完整性，并保存在对应开发板的模型目录中。
- 摄像头实验还需要V4L2可枚举且能实际读帧；没有摄像头时仍可完成上传图像链路。

整个工作台只有`test`这一个教学测试环境。`PALMPRINT_PROFILE=test`是可检查的环境标识，不是打开或关闭算法、模型、掌心门控、阈值判断或模型比较的功能开关。设置为其他值时服务会拒绝启动，而不会切换到另一套功能模式或识别语义。

`Health: Alarm`表示设备有告警，应结合具体错误码和运行日志排查。若模型仍能正常加载和执行，分别记录告警与测试结果；遇到`acl`初始化错误、设备节点缺失、ATC非零退出或内核报告LPM/RAS异常时，暂停对应测试并检查设备。

## 三个模型分别做什么 {#src-experiment-case4-model-contracts}

感兴趣区域（Region of Interest，ROI）是从整幅图像中裁出的局部区域。特征向量（embedding）是模型对ROI的数值表示，不是概率或姓名。输入输出的尺寸、颜色顺序、归一化和输出含义是使用模型时必须遵守的要求；尺寸相同但归一化不同，依然可能产生完全不同的结果。

ONNX文件保存网络的计算过程和参数，ATC将它编译为昇腾设备可执行的OM文件，应用再通过ACL接口加载和运行OM。后文先检查模型能否执行，再比较计算结果和实际识别效果。

模型能否进入识别菜单由三项条件共同决定：模型任务必须适配当前识别环节，可执行文件必须存在并通过字节数与SHA-256校验，文件的算力档与生成版本还必须匹配当前板的SoC/CANN。三项都满足后，模型才成为下拉框中的可选项；任务不匹配、文件缺失或板卡版本不符时，模型仍保留在完整清单中并显示阻断原因。推理能够启动只说明运行通过，并不等于数值一致或识别任务正确。

### 检测器的网络结构与定位职责 {#src-experiment-case4-detector-role}

本案例使用单类别PicoDet-M416作为教学默认检测器。它接收RGB LetterBox后的`[1,3,416,416]`张量，输出四个尺度的分类张量与四个尺度的DFL距离张量。服务解码后只保留最高分的一个手部框。

为什么只保留一个框？注册时我们希望学生先学会建立一只手的稳定模板，而不是在两只手重叠时猜测哪个框应该写入模板。实时识别也会明确显示“未检测到手”“检测到手但不是掌心”“ROI不合格”或“候选低于阈值”，而不是用上一帧的姓名掩盖当前帧失败。

PicoDet-M416的四个步长为`8/16/32/64`，对应`2704/676/169/49`个网格位置。四个分类输出的最后一维为1，即单类别`palm`；四个距离输出的最后一维为32，即四个方向各8个离散距离值。分布式焦点损失（Distribution Focal Loss，DFL）对应的距离解码先对每个方向的8个值做softmax，再以概率加权求距离期望。非极大值抑制（Non-Maximum Suppression，NMS）用于去除同一目标的重叠候选，之后才执行最高分单框限制。

![PicoDet-M416与NanoDet-Plus-M320单类别检测器的主干、颈部、四尺度检测头及输出合同对比](img4/palm-detector-architecture-comparison.png){width=430px .center}

图中左侧是默认的PicoDet-M416。RGB图像先经过Stem和逐级下采样主干，特征通道从24增加到768；多尺度颈部使用侧向投影、自顶向下和自底向上融合，形成四个尺度的128通道特征。四个检测头分别对应2704、676、169和49个位置。每个头都输出一个类别的分类张量和32个DFL距离值，因此模型共有八路输出。

主干的分辨率和通道数变化服务于两个目标。较浅特征的空间分辨率高，适合定位手掌边界；较深特征的分辨率低、通道多，包含更稳定的语义信息。颈部把不同尺度的特征融合后分别送给检测头，使小目标和大目标不必依赖同一层特征。图中的`stride`表示输入图像到特征图的采样间隔：步长越大，网格位置越少，但每个位置覆盖的原图范围越大。

图中右侧是NanoDet-Plus-M320。它的主干输出160×160、40×40、20×20和10×10四个尺度的特征，经过三路PAN融合和额外尺度后进入四个检测头。NanoDet把四个头的结果拼接成一个`[1,2125,33]`张量，其中33个通道由1个类别分数和32个DFL值组成。这与PicoDet保持八个独立输出的合同不同，两种检测器不能共用同一个输出解析代码。

两种检测器都属于单阶段无锚框检测器：主干提取特征，颈部融合尺度，检测头预测位置与类别，最后在模型外完成DFL解码、NMS和最高分单框限制。模型输出仍是分类分数和距离分布，不是已经裁好的手部图像。应用必须先按各自合同读取输出，再解码中心位置和四条边距离；若把PicoDet的八输出索引套到NanoDet的单张量输出上，即使推理成功也会得到错误框。NanoDet当前仍有历史DFL数值一致性问题，只作为人工测试模型；教学默认模型仍是PicoDet-M416。

LetterBox保持画面宽高比。例如640×480图像送入416×416网络时，先缩放为416×312，再在上下各填充52像素。

![LetterBox将640×480画面等比例缩放并上下填充，检测框减去填充后映射回原图](img4/palmprint-letterbox.png){width=420px .center}

缩放比例为$416/640=0.65$。若网络坐标是$(x',y')$，原图坐标就是$x=x'/0.65$、$y=(y'-52)/0.65$，最后还需把坐标限制在原图范围内。先减去填充再还原缩放，检测框才能与原图中的手部位置对应。

检查题：检测器返回一个框，能否直接说明识别到了某个人？不能。它只提供空间位置和检测分数。最高分单框限制也不能证明画面中只有一只手，注册时仍须由操作者控制画面。

### 掌心分类器结构与身份分数边界 {#src-experiment-case4-palm-gate}

手部检测器也会框出手背和手掌侧面。识别页始终显示“掌心门控”开关，它对应请求字段`use_palm_gate`，默认开启。开启时，工作台使用所选分类器判断检测区域是否为掌心。程序直接裁出原始RGB图像中的手部区域，转换为416×416的BGR LetterBox张量，再按模型要求归一化。分类模型需要手部的颜色和轮廓信息，因此不应先把图像缩成灰度128×128再放大。

默认掌心分类器使用EfficientNet-B0。下图展示实际掌心门控ONNX模型的网络结构：

![EfficientNet-B0掌心分类器从416×416手部区域提取特征，经七组MBConv和分类头输出掌心与拒绝两个logit](img4/palm-reject-efficientnet-b0-architecture.png){width=460px .center}

输入先经过普通3×3卷积和七组MBConv。Stage 1使用不带通道扩增的MBConv1；Stage 2到Stage 7使用MBConv6，其内部依次执行1×1扩增卷积、`k×k`深度卷积、SE通道注意力、1×1投影卷积和残差相加。空间尺寸从208×208逐步缩小到13×13，通道数最终增加到320。

各阶段承担的特征变换不同。Stage 1–2把空间尺寸从208×208降到104×104，通道数从16增加到24，主要保留手指边缘和掌心轮廓；Stage 3–4继续降到26×26，把通道数扩展到80，开始编码更大范围的纹理关系；Stage 5–6保持或降低分辨率并扩展到192通道，用于汇总更抽象的掌面特征；Stage 7在13×13尺度上输出320通道。

MBConv中的1×1卷积负责改变通道数，`k×k`深度卷积只在每个通道内部提取空间特征，SE分支先压缩全局信息，再为不同通道重新加权，最后用1×1卷积投影到目标通道数。输入与输出形状一致时，残差连接把原始特征直接加到结果上，减轻深层网络的训练负担。这里的结构说明用于解释模型为什么能区分掌心和背景，不代表这些通道已经对应可命名的语义。

网络末端用1×1卷积扩展到1280通道，再经全局平均池化、展平和全连接层得到`[1,2]`的`logits`。`logits`不是已经归一化的概率。应用层先对两个输出执行softmax，得到“掌心”和“拒绝”的概率，再使用`palm_gate_threshold`判断本帧能否进入掌纹特征模型。

这个分类器只回答“这个手部区域像不像掌心”，不提取掌纹身份特征，也不能判断人员身份。若选择其他掌心分类器，应阅读其各自结构，不能把EfficientNet-B0的结构当成所有分类器的通用结构。

掌心分类器先给出掌心与拒绝两类的概率。页面通过`palm_gate_threshold`显式发送本次掌心门限；未显式指定时，程序使用所选分类器清单中的阈值，不再在分类阈值之外套用隐藏的第二层门限。掌心概率低于该门限时，程序返回`palm_uncertain`，不创建用于身份识别的ROI。较高阈值可以减少手背被送去识别的情况，也可能漏掉真实掌心；这两类错误都需要通过有标签的图像统计。

关闭`use_palm_gate`时，响应会明确记录掌心判断未执行，后续特征模型直接处理检测框。这个开关用于对比“有掌心门控”和“无掌心门控”的教学结果，不改变检测器职责；关闭后手背仍可能进入特征检索，因此不能把该实验解释成更安全的识别配置。

掌心概率与CCNet相似度分别来自两个模型。前者用于判断图像内容，后者用于比较掌纹特征，两者的分数含义不同。识别页和结果区分别显示掌心门控状态、掌心概率、身份分数、身份阈值及其来源。本案例先判断掌心，再单独比较掌纹相似度，不把两个分数加权相加。

检查题：一张图像的掌心概率很高，但与所有模板的相似度都很低，应报告什么结果？应报告没有找到满足阈值的匹配模板，而不是识别成功。

### 掌纹特征怎样与模板比较 {#src-experiment-case4-embedding-template}

CCNet接收灰度`[1,1,128,128]`ROI，像素缩放到`[0,1]`，输出2048维特征。特征向量经过L2归一化后，以余弦相似度比较。设查询向量为$q$、模板样本向量为$t$，则

$$
s(q,t)=\frac{q^\mathsf{T}t}{\lVert q\rVert_2\lVert t\rVert_2}
$$

![CCNet将灰度掌纹ROI经多尺度分支编码为2048维归一化特征，模板比较在网络外完成](img4/ccnet-palm-encoder-architecture.png)

这张图展示特征模型内部的计算，不是整个工作台的流程。先读输入和输出：灰度ROI进入网络，最后得到2048维特征。中间的三路分支使用不同大小的Gabor卷积核提取不同尺度、方向的纹理；SE是通道注意力模块，用于调整各通道特征的权重。各分支的特征展开、拼接，再经全连接层映射为输出向量。

图中间的尺寸标为高×宽×通道，输入输出则使用ONNX张量顺序。初次实验可先追踪三路分支怎样汇合，把每层尺寸作为进阶阅读内容。最终的L2归一化使向量便于比较，身份阈值判断则在网络外完成。

相似度不是“属于该人员的概率”。模板不是姓名字符串，而是同一掌侧多张合格ROI的特征集合和元数据。库中最高分候选仍可能低于身份阈值；没有模板时，应报告空库，而不是把没有参考对象误写成身份不匹配。

身份阈值决定多大的最高相似度才算匹配。识别页和结果区会显示身份阈值的数值、`threshold_source`与`calibration_status`，不能只看一个“匹配成功”标签。当前CCNet注册表值示例为`threshold=0.75`，来源为`model_manifest`，因校准布尔值未置为真而显示`uncalibrated`；若请求显式传入`threshold=0.60`，来源会变为`request`，校准状态仍为`uncalibrated`。只有模型、ROI管线及其配置、摄像头设备与分辨率、光谱和OM哈希都与运行时校准记录一致时，状态才可能变为已校准。

`test`环境允许在`[0,1]`范围内输入较低的身份阈值，用于比较同一批图片在不同阈值下的判定变化。低阈值会增加把其他掌纹误认为已登记人员的风险，高阈值则可能拒绝本人；这两种错误必须用分别登记、选择阈值和最终测试的带标签数据评估。低阈值比较结果只能说明该次教学设置下的行为，不能当作准确率结论，也不能作为放宽识别门限的理由。

不同特征模型生成的向量不应混用。程序按下面的名称将模板分组，这种分组在代码中称为命名空间：

```text
<model_id>__npu__mixed_fp16
```

检索时，程序还会核对ROI提取方式、图像模态和光谱，例如可见光掌纹与红外掌静脉应分别处理。摄像头ID只在请求提供该信息时参与筛选；上传图片没有摄像头ID，因此可能与其他摄像头登记的可见光模板比较。课堂上要求两块板各自登记，是为了便于追踪样本和测试条件，程序本身没有额外按板型筛选模板。

左掌和右掌分别登记为`人员编号:left`与`人员编号:right`。更换模型、ROI裁剪方式或光谱后，应重新检查模板是否适用，并重新选择阈值。修改文件名不会改变模板中的特征。

## 8T与20T为什么不能共用OM {#src-experiment-case4-tier-contract}

ATC按照指定芯片编译模型：20T板使用`Ascend310B1`，8T板使用`Ascend310B4`。即使两板的CANN版本相同，也应分别转换并检查运行结果。把20T文件复制到8T目录或改名，并不会重新编译其中的计算图。

2026年12月4日，实验使用Ascend310B1 / 20T与Ascend310B4 / 8T两块板，均为CANN8.0.0、驱动25.2.0和`ascend` Python3.9.25。三份ONNX先检查文件完整性，再在两板分别以对应`--soc_version`和`--precision_mode=allow_mix_precision`转换。

下表是固定随机输入下的一次ACL试运行时间，包含模型执行、设备同步和输出回传，不含输入拷贝和模型加载。摄像头、图像处理及HTTP传输时间也不在其中。由于每个模型只测量一次，表中数值用于说明计时方法，不用于比较两块板的整体性能。

| 模型 | 20T单次试运行 | 8T单次试运行 |
| --- | ---: | ---: |
| CCNet | 31.65ms | 42.57ms |
| PicoDet-M416 | 25.51ms | 26.28ms |
| EfficientNet-B0分类器 | 25.15ms | 33.70ms |

三份模型均完成了转换、加载、试运行和资源释放。识别效果还需要后面的图像与模板实验来检查。

## 先运行一次图像检测 {#src-experiment-case4-minimal-loop}

### 使用已部署的课堂环境 {#src-experiment-case4-classroom-access}

若教师已经提供课堂服务，可先跳过源码构建与模型文件准备，在浏览器访问实际板卡地址，完成后文的匿名上传实验。课堂地址会随DHCP和网络环境变化，正文不记录固定IP；请由教师现场给出`http://<BOARD_ADDRESS>:7860/`。

部署时，8T与20T分别使用自己的模型目录和空模板库，均以唯一的`test`教学环境启动。该环境标识不会切换算法集合，也不改变阈值、掌心门控或模型比较规则。服务没有账号鉴权或TLS保护，只在受信局域网中使用。

在开发电脑终端先检查所选服务；8T与20T实验分别替换`BASE_URL`并单独记录输出：

```bash
export BASE_URL='http://<BOARD_ADDRESS>:7860'
curl --fail "$BASE_URL/api/health"
curl --fail "$BASE_URL/api/bootstrap"
curl --fail "$BASE_URL/api/cameras"
```

预期：服务健康、模型文件已就绪；摄像头列表可能为空。列表为空时继续使用上传路线，不要仅因系统存在`/dev/video*`节点就跳过真实取帧检查。继续执行下一小节的图像上传实验即可；教师首次安装设备的步骤单独放在文末。

### 生成一张测试图并上传 {#src-experiment-case4-synthetic-smoke}

先预测：图像中没有手时，正确结果应是“未检测到手”，而不是“身份不匹配”。本例在Linux或WSL的Bash终端执行。使用已安装Pillow的Python环境，生成640×480的纯色测试图；课堂开发板的`ascend`环境已经具备该库。

```bash
python - <<'PY'
from PIL import Image
Image.new('RGB', (640, 480), (24, 38, 58)).save('synthetic.png')
PY
```

若提示缺少`PIL`，请改在课堂板的`ascend`环境中生成，或用绘图工具保存同样尺寸的纯色PNG。这里使用现成的图像库，不需要了解PNG文件编码。

这张纯色图只用于检验上传、解码与无手分支，与双板测量所用的合成图不相同，不能期待复现相同毫秒数。若在开发电脑上请求远端服务，把`BASE_URL`设置为对应板地址；若终端就在服务板上，使用回环地址。

```bash
: "${BASE_URL:?请先把BASE_URL设为所选开发板的服务地址}"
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

预期：接口返回HTTP200，原始JSON包含下列无手字段。显式传入阈值时，阈值来源应返回`request`；若省略`threshold`，默认值和来源来自当前模型的清单或教学初始值。耗时保留在`timing["detection ms"]`和`timing["total ms"]`中，值以实际响应为准。

```json
{
  "detector_id": "picodet-letterbox-picodet-m-416",
  "detection_count": 0,
  "palm_count": 0,
  "hands": [],
  "status": "未检测到手掌"
}
```

`hands`为空，表示本次没有检测到手部区域，程序在此结束，没有运行掌心分类和CCNet检索。若测试图反而产生候选框，应保留响应并记录为误报。

部署测试中，20T与8T各完成过一次合成图上传，检测耗时分别约50.11ms和45.00ms。这是另一次单张合成图测试的观察值，不是本例纯色图的预期耗时。

## 沿一帧数据读懂实现 {#src-experiment-case4-dataflow}

学生阅读源码时，可以按以下入口追踪一次上传请求：

1. [前端页面](https://github.com/zhouxzh/Ascend310/blob/main/samples/case4/frontend/src/App.tsx)收集`model_id`、`detector_id`、`palm_gate_id`、`use_palm_gate`和`threshold`。
2. [API服务](https://github.com/zhouxzh/Ascend310/blob/main/samples/case4/palmprint_workbench/api/server.py)先检查NPU后端、菜单中可运行的模型ID和上传图像，再调用识别流水线。
3. [检测运行时](https://github.com/zhouxzh/Ascend310/blob/main/samples/case4/palmprint_workbench/runtime/detector.py)按照PicoDet的输入要求完成LetterBox、DFL解码和NMS。
4. 只有掌心门控开启且判断通过，预处理模块才创建灰度ROI；CCNet再编码，模板存储负责在兼容命名空间中检索候选。
5. 返回值把任务结论、掌心判断、ROI质量、身份候选、阈值来源和耗时分开写入JSON，前端不应把其中任意一个字段单独解释成完整身份结论。

结果页先读任务结论，再读产生该结论的数值。`outcome`与`status`回答“本帧停在哪一步、得到什么任务结果”，`palm_gate.palm_probability`、`score`、`threshold`、`threshold_source`和`calibration_status`则记录掌心概率、最高身份分、身份阈值及其来源。`timing`只说明耗时；推理返回有限数值也只说明运行完成。界面把这些字段分栏显示，是为了让学生发现“掌心概率高但身份分低”“身份分高于阈值但掌心门控未通过”等不同情况。

练习：把请求中的`detector_id`改成一个不存在的名称。服务应返回HTTP422，说明它先检查了模型名称，而没有等到模型加载时才报错。恢复正确名称后，分别保持`use_palm_gate=true`和显式改为`false`发送同一张掌心图，比较两次响应中的`palm_gate`、`outcome`和`score`；关闭门控不能改变检测框或身份阈值。

## 在目标板转换一份OM {#src-experiment-case4-atc-exercise}

使用现成课堂环境的读者已经完成最小检测实验；需要理解模型迁移的读者再执行这一节。转换只在开发板进行，不在普通开发电脑安装CANN或运行ATC。先取得许可允许使用、字节数和SHA-256都与课程清单一致的ONNX；没有模型文件和输入输出说明就停在模型文件准备阶段。

在已激活`ascend`与CANN的板端终端中，以CCNet为例固定batch为1。`ONNX_FILE`必须改为已检查文件，`SOC`必须来自当前板的`npu-smi`，不能只修改文件名后缀冒充另一档模型。

```bash
(
set -e
export SOC='Ascend310B1'  # 20T；8T使用Ascend310B4
export TIER='20t'        # 与当前板一致
export ONNX_FILE='<verified-ccnet-onnx-path>'
export TASK_ROOT="/home/HwHiAiUser/Documents/Ascend310/workspaces/case4/ccnet-atc-$TIER"
mkdir -p "$TASK_ROOT/om" "$TASK_ROOT/reports"
export OM_STEM="$TASK_ROOT/om/ccnet_${TIER}_cann8.0_mixed_fp16"
sha256sum "$ONNX_FILE"
if atc --framework=5 --model="$ONNX_FILE" \
  --input_format=NCHW --input_shape='input:1,1,128,128' \
  --soc_version="$SOC" --precision_mode=allow_mix_precision \
  --output="$OM_STEM" >"$TASK_ROOT/reports/atc.log" 2>&1; then
  if [ ! -s "$OM_STEM.om" ]; then
    echo '没有生成有效OM，停止测试。' >&2
    exit 1
  fi
  sha256sum "$OM_STEM.om"
else
  echo 'ATC失败：保留atc.log，停止该模型后续测试。' >&2
  exit 1
fi
)
```

这段命令在子shell中执行。ATC失败、输入文件不存在或OM未生成时，整段命令返回非零；先解决错误，再单独执行后续ACL测试。预期是ATC成功且生成非空OM。文件名后缀`mixed_fp16`沿用本项目的命名方式，实际编译参数是`allow_mix_precision`，应在转换记录中注明。更换模型时也要修改输入名：CCNet为`input`，PicoDet为`image`，EfficientNet-B0分类器为`images`。

生成OM后，在独立进程中读取模型的输入输出信息，用固定输入试运行，检查结果是否含有NaN或无穷值，并释放模型占用的资源。然后将相同输入送入ONNX，比较两者输出。完成检查后，再把OM路径、字节数和哈希值写入部署配置。

## 注册两只掌而不混合模板 {#src-experiment-case4-enrollment}

模板实验应使用受信环境中的匿名人员，并先确认摄像头能读到图像。固定测试图只能用于验证，不能作为注册样本。

1. 进入“掌纹注册”，选择“新人员”和“左掌”。
2. 保持画面中只有一只掌心，采集恰好5张合格左掌样本；轻微调整手掌姿态，使样本包含实际采集中的变化，而不是重复保存同一张画面。
3. 完成后选择“登记同一人另一只掌”，保留同一人员编号，选择“右掌”。
4. 用新的右掌样本完成右掌模板，不复用左掌图或固定验证图。
5. 查看模板列表，确认出现`人员编号:left`与`人员编号:right`两个模板，且样本数分别统计。

自助模式在第5张合格样本后自动保存；管理员辅助模式在收满5张后进入审阅，确认后才写入模板。双板部署测试尚未进行真实人员登记，这部分需要在课堂上实际操作。

注册时尤其要检查手掌朝向。当前程序在自动注册时检查图像质量、位置稳定性和样本是否过于相似，但没有调用识别时使用的EfficientNet掌心分类器。清晰的手背图也可能被采集，因此操作者应核实每张样本的掌面与左右标签。发现登记错误时，取消本次登记或删除错误模板后重新采集。

![自动注册采集5张合格样本，自助模式保存，辅助模式审阅后保存；掌面由人工核实](img4/palmprint-enrollment-flow.png){width=400px .center}

对照本图与前面的识别流程：当前注册算法未因识别页增加掌心门控而改变。注册仍检查图像质量、稳定性和重复程度，但不运行EfficientNet掌心分类，也不执行`use_palm_gate`；这一差别决定了操作者必须核实每张登记图片的掌面与左右标签。

### 用新图像检查左右掌识别结果 {#src-experiment-case4-independent-queries}

完成登记后，重新采集左掌和右掌图像作为测试图片，不要使用登记时的5张图片。先在界面查看最相似的模板，再通过离线测试分别计算每张图片与左右掌模板的相似度，填写下表。界面只显示排名第一的模板时，下表其余比较结果仍需单独计算。

| 测试图片 | 与左掌模板比较 | 与右掌模板比较 |
| --- | --- | --- |
| 左掌心 | 应匹配 | 应不匹配 |
| 右掌心 | 应不匹配 | 应匹配 |
| 手背或非掌心 | 应在模板比较前停止 | 应在模板比较前停止 |

真实左掌可能在不同步骤被拒绝。如果分类器没有把它判断为掌心，应记录一次掌心分类错误，此时尚未比较模板；如果分类正确，但与左掌模板的相似度低于阈值，则是掌纹匹配错误。记录失败步骤后，再用另外采集的图像分析原因，不要用同一组测试图片反复调整阈值。

#### 运行离线左右掌比较 {#src-experiment-case4-baseline-command}

工程已有`palmprint_tools/offline/verify_permanent_palm_baseline.py`，固定使用CCNet、PicoDet-M416、EfficientNet-B0及教学身份阈值`0.60`。先在所选开发板完成左右模板登记，在同一终端激活`ascend`和CANN，设置该板实际使用的`PALMPRINT_ROOT`与`PALMPRINT_MODEL_ASSET_ROOT`。若服务正进行实时识别，先结束摄像头会话；本工具不打开摄像头，不修改模板。

将4张独立测试图片放入该板发行目录下的`reports/permanent-palmprint-baseline/test-images/`，文件名分别为`left-palm.jpg`、`right-palm.jpg`、`left-back.jpg`和`right-back.jpg`。前两张经人工确认是左右掌心，后两张是左右手背；这是文件标签，不是程序自动预测的掌侧。图片和结果JSON只保存在受控设备，不提交Git。

```bash
cd "$PALMPRINT_ROOT"
export PALMPRINT_PROFILE=test
export PALMPRINT_PERMANENT_BASELINE="$PALMPRINT_ROOT/reports/permanent-palmprint-baseline"
python -m palmprint_tools.offline.verify_permanent_palm_baseline \
  --baseline "$PALMPRINT_PERMANENT_BASELINE" \
  --output results/left-right-comparison.json
```

缺少图片或兼容模板时先补齐输入，不用已有登记图片凑数。结果文件中的`rows`记录完整识别步骤的掌心概率、`outcome`和是否生成身份ROI；`side_matrix`分别给出左右模板的`score`、`accepted`和`palm_id`。

两部分的测试条件不同：`side_matrix`以人工确认的两张掌心图为前提，跳过在线掌心判断，仅比较身份特征。它适合分析左右模板的区分能力；即使该部分正确，也不能代替包含掌心分类的完整识别测试。手背只检查完整识别结果，不应作为身份特征查询。阅读`cross_validation_status`时必须同时检查`rows`和`side_matrix`，不要只凭一个汇总字段判断整个系统通过。

## 从上传图片到摄像头识别 {#src-experiment-case4-camera-upload}

上传图片适合反复观察同一输入的处理结果。摄像头输入则会随手掌位置、角度和光照变化，开始前应先调用`GET /api/cameras`，查询当前板可使用的设备名称和节点。不同板的`/dev/video0`不一定对应相同摄像头。

在2026年12月4日的部署测试中，20T板发现UGREEN Camera的`/dev/video0`，以640×480完成了一次取帧和PicoDet检测，检测阶段约48.12ms，返回0个框。8T板当时的工作台摄像头列表为空，需接入或排查摄像头后再做采集实验。

检查摄像头时，应依次记录设备是否被发现、能否读到图像、实际分辨率和像素格式，以及结束任务后能否释放设备。完成单帧检查后，再观察连续画面中的检测和识别结果。

### 核对预览和判定是否来自同一帧 {#src-experiment-case4-same-frame}

![摄像头帧进入FIFO，服务串行分析并把同一帧的预览、检测和识别结果返回页面](img4/palmprint-live-sequence.png){width=420px .center}

从上到下读图：页面的一次请求取得下一张排队图像，服务完成分析后返回该帧的预览与结果，页面显示完再发下一请求。摄像头采集与页面请求不是同一个动作，二者通过队列衔接。

实时页面通过`live-analysis`接口获取结果。服务对一张采集图像完成检测、掌心判断和识别，再把这张图像及其结果一起返回。响应中的`frame_id`是图像编号，时间戳表示采集时间。前端收到本次响应后才发送下一请求，这样检测框与识别结果就对应同一张图像。

服务按先进先出顺序（FIFO）处理采集帧，可用“已采集帧数＝已交付帧数＋排队帧数”检查队列计数。如果图像处理速度长期低于采集速度，排队帧数会增长；队列满时程序报错，提示操作者处理，而不悄悄跳过旧帧。观察实时性能时，应同时记录摄像头实际帧率、排队帧数和一次请求的总耗时。

“最近确认”保留的是上一次成功匹配，便于操作者查看。要判断当前画面是否匹配，应看本帧的编号、时间和识别状态，而不是只看历史姓名或编号。

## 模型能运行之后还要测什么 {#src-experiment-case4-evidence-layers}

前面的双板实验已经完成程序构建、模型文件检查、ATC转换、ACL加载与试运行，以及上传图片检测。20T还完成了一次摄像头取帧检测。它们回答了“程序和模型能否运行”，但还没有回答“识别得是否准确”。后续测试应分别检查以下问题。

| 要回答的问题 | 测试方法 | 应记录的结果 |
| --- | --- | --- |
| 转换前后的计算结果是否接近 | 将相同输入分别送入ONNX与OM，逐项比较输出 | 最大误差、平均误差及预先设定的容差 |
| 手部位置是否正确 | 使用画好手部框的测试图片 | 检测框偏差、漏检和误检 |
| 能否区分掌心与手背 | 使用分别标注掌心、手背的图片 | 两类图片的正确与错误数量 |
| 能否正确匹配身份 | 将登记图片与新采集的测试图片分开 | 本人被拒绝、他人被误认的比例 |
| 连续运行是否及时、稳定 | 连续采集并记录每次请求 | 总耗时分布、排队帧数、异常和资源占用 |

本次双板部署尚未完成这些测试。单次ACL时延和单张图像检测耗时只作为运行示例，不用于判断哪个模型更准确或哪块板整体更快。

### 模型比较入口与结果 {#src-experiment-case4-model-comparison}

工作台的“模型测试”入口统一开放，不另设由环境标识控制的隐藏通道。进入后会看到服务返回的完整模型清单，并可按任务类型、模态、可用性和类别筛选；不可执行项也保留，同时显示任务、输入输出合同、文件状态与阻断原因。某项能否实际运行“候选测试”，仍由任务适配、可执行文件校验以及当前SoC/CANN是否匹配共同决定。入口开放不等于每个模型都可执行，更不等于测试结果已经通过。

候选测试结果把执行证据与任务结果分开显示。执行证据包括输出是否有限、输入输出形状与类型、推理和总耗时、算力档、OM大小与SHA-256；任务结果则按模型合同显示分类Top-K、双输入余弦相似度、Embedding维度与L2范数或Theta等字段。一次执行没有NaN/Inf，只能说明该次数值输出有限；它不能代替同类模型的任务精度比较，也不能证明某个模型更适合掌纹识别。

### 整理实验记录 {#src-experiment-case4-student-record}

每块板分别记录测试结果，注明所用模型、输入图片和软件版本。尚未执行的项目写“未测试”，缺少摄像头或模型文件的项目写明原因；失败时保留错误信息，便于再次检查。

| 检查项 | 应记录的字段 | 课堂检查点 |
| --- | --- | --- |
| 板与模型 | SoC、档位、CANN、OM文件名和哈希值 | 能否找到该文件对应的转换记录 |
| 无手上传 | HTTP状态、`detection_count`、`hands`和检测耗时 | 是否正确进入无手分支 |
| 摄像头 | 发现列表、实际分辨率、读帧及释放 | 能否区分设备节点与可读帧 |
| 注册 | 人工掌侧、5张合格样本、模板命名空间 | 左右模板是否独立且标签经人工核实 |
| 独立查询 | `use_palm_gate`、掌心概率、同侧/异侧分、身份阈值、阈值来源与校准状态 | 能否把任务结论与数值证据分开解释，并说明误拒绝、误接受和未执行 |

有图像或模板时只记录脱敏统计与必要字段，不把原图、embedding、姓名或模板文件作为公开作业附件。

## 常见失败怎样定位 {#src-experiment-case4-troubleshooting}

| 现象 | 最早检查层 | 处理方向 |
| --- | --- | --- |
| `import acl`失败 | 环境 | 在同一shell激活`ascend`和CANN，检查解释器来源 |
| 严格模型文件检查失败 | 模型文件 | 核对当前板的OM字节数、SHA-256、SoC和CANN版本 |
| ATC非零退出 | 转换 | 保留ATC日志和输入要求，不拿另一档OM代替 |
| health正常但上传推理失败 | 模型加载 | 检查服务进程环境、OM输入输出要求和ACL返回码 |
| 掌纹模型不在菜单 | 任务与资产 | 核对`task_type=embedding`、掌纹模态、输出合同、OM文件校验以及SoC/CANN是否匹配当前板 |
| 检测器不在菜单 | 任务与资产 | 核对`detector_manifest.json`中的任务合同、当前板OM文件与SoC/CANN状态，不在前端伪造可运行项 |
| 摄像头列表为空 | 设备 | 先检查V4L2节点、权限和真实读帧；上传路线可继续用于服务学习 |
| 模板检索为空 | 模板兼容性 | 核对模型ID、ROI管线、光谱、摄像头设置和模板命名空间 |
| `Health: Alarm` | 设备诊断 | 记录具体错误码，结合模型运行和内核日志排查；出现实际运行错误时暂停对应测试 |

## 迁移练习 {#src-experiment-case4-transfer}

1. 为一块新板写出模型文件表：列出SoC、档位、CANN、三份OM文件、输入尺寸和哈希值，并说明为什么需要在这块板上重新测试。
2. 上传一张经本人同意采集、且不显示姓名的手掌测试图，分别记录检测、掌心判断、ROI和模板检索结果。说明检测分数与掌纹相似度分别表示什么。
3. 设计一个摄像头验收表，至少包含设备节点、实际分辨率、像素格式、10帧采集结果、检测框数量和释放结果。
4. 为CompNet设计独立模板实验：保持CCNet模板不动，为`compnet_tongji_600`模型建立`__npu__mixed_fp16`命名空间，并说明为什么不能复用CCNet向量。
5. 选择一个ONNX与OM计算结果差异较大的检测器，固定测试输入与参考输出，写出允许的误差范围和比较方法。若要判断框的位置是否正确，还需要准备怎样的标注图片？

## 小结 {#src-experiment-case4-summary}

掌纹识别需要依次完成手部定位、掌心判断、ROI提取、特征计算和模板比较。PicoDet负责找手，EfficientNet-B0负责判断掌心，CCNet负责提取掌纹特征。左右掌在登记时由操作者选择，并分别保存模板；注册流程不执行掌心分类。

工作台始终运行在唯一的`test`教学环境，这个标识不切换任何算法。模型能否进入识别菜单，由任务适配、文件校验以及SoC/CANN匹配共同决定；模型测试入口则统一展示完整清单和阻断原因。阅读结果时，应先看任务结论，再分别检查掌心概率、身份分数、阈值来源、校准状态和耗时。出现错误时，沿着处理顺序找到最早出错的步骤；更换模型或开发板后，再按同一组条件判断需要重新检查哪些部分。

## 教师准备：安装到新开发板 {#src-experiment-case4-teacher-setup}

以下步骤用于首次准备设备。学生使用已运行的课堂服务时无须执行，也不要在同一端口重复启动服务。源码和模型的版本准备见下一节。

### 构建前端和检查源码 {#src-experiment-case4-build}

在开发电脑的Case4目录执行。下面的命令使用仓库当前公开教学分支；若课程另行提供版本化源码包，应以该源码包的目录为准。

```bash
git clone https://github.com/zhouxzh/Ascend310.git
cd Ascend310/samples/case4
python -m compileall -q app.py palmprint_workbench palmprint_tools
cd frontend
npm ci
npm test
npm run build
cd ..
python -m palmprint_tools.board.verify_frontend_assets --dist frontend/dist --strict
```

预期：前端测试通过，`frontend/dist`中存在`index.html`和本地资源。开发板不需要Node.js，也不应在板端重新构建前端。

### 准备板端发行目录和模型目录 {#src-experiment-case4-board-layout}

每块板使用独立发行目录与模型目录。`TIER`只能是实测到的`8t`或`20t`，不能根据板子外观猜测。

```bash
export TIER='<8t-or-20t>'
export RELEASE_ID='<reviewed-release-id>'
export RELEASE_ROOT="/home/HwHiAiUser/Documents/Ascend310/deployments/case4/$TIER/$RELEASE_ID"
export ASSET_ROOT="/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/$TIER/<verified-asset-id>"
mkdir -p "$RELEASE_ROOT" "$ASSET_ROOT/models/om"
```

首次准备设备时，将源码、构建好的`frontend/dist`和配置文件放入发行目录，将对应档位的三份OM放入模型目录。`models/registry.json`、检测器清单和分类器清单应记录任务类型、输入输出合同、实际文件路径、字节数与SHA-256。服务启动后会读取当前SoC/CANN状态，只有任务适配、文件校验和板卡版本都匹配的记录才进入相应菜单。本次课堂设备已经完成这些准备。

模型、模板和采集图像不随源码同步。同步时不要使用会删除目标端多余文件的`--delete`选项，以免误删已登记的模板和图像。

### 激活同一套NPU环境 {#src-experiment-case4-activate-environment}

在启动服务的同一终端加载环境。

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
set +u
source /usr/local/Ascend/ascend-toolkit/set_env.sh
set -u
export PALMPRINT_ROOT="$RELEASE_ROOT"
export PALMPRINT_MODEL_ASSET_ROOT="$ASSET_ROOT"
export PALMPRINT_PROFILE=test
export PALMPRINT_CAMERA_MODALITY=palmprint
export PALMPRINT_CAMERA_SPECTRUM=visible
python -c "import sys, cv2, acl; print(sys.executable); print(cv2.__version__); print(acl.__file__)"
```

某些CANN7环境脚本会读取未定义的shell变量，因此示例在加载时临时关闭`nounset`。如果`acl`导入失败，先停在环境层检查Python解释器、`PYTHONNOUSERSITE`和CANN变量，不要给服务增加CPU回退。

### 核对模型文件再启动服务 {#src-experiment-case4-verify-start}

```bash
cd "$RELEASE_ROOT"
python -m palmprint_workbench.tools.verify_assets --model ccnet --strict
python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
```

另开一个终端执行：

```bash
curl --fail http://127.0.0.1:7860/api/health
curl --fail http://127.0.0.1:7860/api/bootstrap
curl --fail http://127.0.0.1:7860/api/cameras
```

预期：`health`返回`ok`，`bootstrap.workbench_mode`为`test`，CCNet状态为`ready`，检测器菜单中只出现任务适配、文件校验和当前板SoC/CANN条件均满足的项目。这些接口检查服务配置与文件状态，不执行模型计算；下一步上传图像，检查NPU是否能实际运行检测模型。

## 在另一套设备上重复实验 {#src-experiment-case4-reproduction}

重复实验需要取得与教程一致的程序和模型。配套程序见[源码仓库](https://github.com/zhouxzh/Ascend310)，模型、ONNX、OM和相关清单已发布到[模型仓库](https://huggingface.co/zhouxzh/ascend310-palmprint)。本教程固定使用下方命令中的模型资产revision；该revision已逐文件核对模型清单、文件大小和SHA-256。

下载前设置当前板的模型目录。下面的命令使用固定模型revision，不会跟随模型仓库的后续更新：

```bash
export MODEL_REPO='zhouxzh/ascend310-palmprint'
export MODEL_REVISION='a165ece2c6d980ec8a8799f73a95d858fd9a3aa5'
export HF_ENDPOINT='https://hf-mirror.com'
hf download "$MODEL_REPO" --revision "$MODEL_REVISION" \
  --local-dir "$ASSET_ROOT"
```

下载后逐文件检查大小、SHA-256和保存位置，确认下载到的确实是模型，而不是LFS指针或登录错误页。配置文件中的路径应与实际位置一致。各模型仍受其上游许可证约束，记录模型版本、使用许可、文件哈希和板端测试结果，其他读者才有条件重复本次实验。

## 进一步阅读 {#src-experiment-case4-further-reading}

- [EfficientNet论文](https://arxiv.org/abs/1905.11946)
- [NanoDet仓库](https://github.com/RangiLyu/nanodet)
- [PicoDet论文](https://arxiv.org/abs/2111.00902)
- [ONNX Resize算子文档](https://onnx.ai/onnx/operators/onnx__Resize.html)
- [OpenCV Video I/O](https://docs.opencv.org/4.x/dd/d43/tutorial_py_video_display.html)
- [V4L2 userspace API](https://www.kernel.org/doc/html/latest/userspace-api/media/v4l/v4l2.html)
