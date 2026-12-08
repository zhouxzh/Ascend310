# Case4已实现的模型适配

## 调用与资产边界

统一入口的`--adapter case4`当前提供已确认版式的`nanodet`、`picodet`、`ccnet`，以及按实际ONNX有向拓扑去重的全模型目录生成器。每次只生成一个指定模型，其他已确认图不变；布局测试不会重画正式产物。Case4模型路径、节点区间和输出合同仅适用于此处固定资产，不是其他案例的通用默认值。

```powershell
conda run -n sci-agent python .dsh/skills/ascend310b-writing-network-diagrams/scripts/diagram.py render --adapter case4 --model nanodet --root .
conda run -n sci-agent python .dsh/skills/ascend310b-writing-network-diagrams/scripts/diagram.py render --adapter case4 --model picodet --root .
conda run -n sci-agent python .dsh/skills/ascend310b-writing-network-diagrams/scripts/diagram.py render --adapter case4 --model ccnet --root .
conda run -n sci-agent python .dsh/skills/ascend310b-writing-network-diagrams/scripts/diagram.py test --adapter case4

# 全量模型目录：为实际ONNX按有向图结构指纹去重，每种拓扑单独输出DOT/SVG/PNG/PDF
conda run -n sci-agent python .dsh/skills/ascend310b-writing-network-diagrams/adapters/case4/model_zoo_layout.py --root .

图及结构JSON位于`src/experiment/img4/`。中间原始DOT、日志和核对材料位于`tmp/case4-detector-diagrams/`；不复制模型权重。两份检测器原始ONNX在缺失时可读取此前锁定SHA的节点缓存，manifest必须记录`source_verified_this_run=false`。CCNet要求实际ONNX在场并按registry字节数和SHA验证。

## 完整模型资产覆盖

当前`samples/case4/models`递归扫描得到37个ONNX文件，对应24个不同文件SHA和11种不同有向节点拓扑。相同SHA的复制件不重复计作独立模型；不同SHA但有向节点拓扑一致的权重/数据集变体共用一张结构图，并在JSON索引中逐个列SHA。输入输出合同参与拓扑指纹，因此输入尺寸或输出类别合同改变时会单独分组。

11张代表拓扑图的`.dot/.svg/.png/.pdf`和逐模型SHA清单都在`src/experiment/img4/`。目录索引为`case4-onnx-model-catalog.*`，机器可读清单为`case4-onnx-model-catalog.json`。其中包括已确认的NanoDet/PicoDet/CCNet代表结构，也包括单掌surface检测器、CompNet、PPNet、双输入比较器和掌静脉候选拓扑。后四类按真实图合同标注，不将它们统称为生产掌纹识别模型。

模型目录另外含52个OM、6个PTH、3个PT、1个H5和5个MAT文件。没有对应ONNX或可信计算图的资产不从OM/权重文件名猜网络结构；它们不进入ONNX拓扑图。研究候选图只表示已检查的ONNX结构，不表示候选已获得准入。当前`registry.json`的生产模型只有CCNet。

拓扑分组基于输入/输出合同、节点顺序的算子签名和所有有向节点边。每张摘要图把相邻拓扑索引段合成显示节点，跨段连线来自ONNX真实张量边；“计算阶段”是可读性分组，不声称等同源码中的网络层或模块。需要精确解释内部层时，使用源码/模型定义和专用适配器，不把摘要图当作逐算子图。

## NanoDet

- 固定模型：NanoDet-Plus-m 320左右手检测。
- SHA-256：`914d21e91426389c56af028bb4858a7f33b534956da5960a843a2ab61eb625c1`。
- 节点数309。主干0–181，横向投影182–187，Top-down 188–213，Bottom-up 214–245，扩展层246–254，四头255–306，拼接/转置307–308。
- Stem实际为24通道，不是旧草图中的32。
- 四个头在拼接前为`[1,34,N]`，N依次1600、400、100、25；最终`[1,2125,34]`。前2通道为分类分数，后32为DFL logits。
- 用户确认版式：主干和Neck竖排，P3–P6横排，框边中点连接，输出汇合位于下方。

## PicoDet

- 固定模型：PicoDet-XS 320左右手检测。
- SHA-256：`bb4b72ba38856db6f79a1e9a239057f55ef903c2128763c341fe9bd7df5026da`。
- 节点数474。主干0–129，横向投影130–141，Top-down 142–187，Bottom-up 188–247，扩展层248–265，四头266–473。
- 节点名已扁平化，不据此声称LCNet/CSP-PAN类名获得源码证实。
- 保留4路分类`[1,N,2]`和4路DFL`[1,N,32]`，不模仿NanoDet绘制拼接输出。布局沿用用户确认的NanoDet样式。

## CCNet

- registry路径：`samples/case4/models/registry.json`。
- ONNX路径：`samples/case4/models/onnx/palm_ccnet.onnx`。
- SHA-256：`bfc5c6349239083a376a7f03d9f068ab2fddd3c6a09dad1fe5140779a1127012`。
- 节点数527。三个并行双级Gabor分支使用35×35、17×17、7×7核；每分支含三轴Softmax与SE，两级特征形成4384维分支表示。三分支拼接13152维，经4096与2048维全连接及图内L2归一化输出embedding。
- 第二级Gabor读取第一级原始Gabor响应，不读取第一级池化特征。参数Identity辅助节点9个只保留证据，不画成图像数据流。
- 原模型batch为动态`n`，图上显示batch=1。模板检索和身份判断不属于模型内部算子。

## Netron可选核对

两个模型必须使用独立Netron进程，不能在同一Python进程中反复start后假定端口对应各自模型。端口示例为NanoDet 8091、PicoDet 8092；启动前确认未被其他任务占用。

保留的`adapters/case4/export_netron.cjs`只核对上述两个检测器，依赖仓库puppeteer。它导出浏览器DOM视图与截图，不是Netron官方导出API；DOM元素数量不能冒充ONNX算子数。其他案例需要相应核对配置，不应使用这个固定端口脚本套所有网络。
