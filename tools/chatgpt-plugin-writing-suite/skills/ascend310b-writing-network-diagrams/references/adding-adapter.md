# 扩展到其他案例或模型

## 目录与声明

在技能的`adapters/`下增加独立目录，例如`case7/`。不要复制整个技能、通用渲染器或Case4节点区间。适配器只拥有模型来源、哈希、输入输出合同、节点归并和布局。

目录内放置`adapter.json`、模型脚本和`test_*.py`。统一入口自动发现声明；无需修改`diagram.py`或通用内核。

```json
{
  "schema_version": 1,
  "id": "case7",
  "description": "此案例网络的说明",
  "models": {
    "encoder": {
      "description": "具体模型与用途",
      "entrypoint": "encoder_layout.py",
      "arguments": []
    }
  }
}
```

以上是声明模板，不代表Case7适配已经实现。`entrypoint`必须是适配目录内存在的Python文件；`arguments`是参数数组，不是shell命令。

## 脚本合同

模型脚本接收`--root <仓库根目录>`，不依赖操作者当前所在的案例目录。统一入口会把通用`scripts/`和当前适配目录加入子进程模块搜索路径。

```python
from onnx_graph import extract, dump
from graphviz_renderer import render_layout

# 从实际模型提取证据，不能用模型族名猜结构。
graph = extract(model_path)
# 这两步必须由模型源码、ONNX作用域/连接和人工审阅决定。
summary = collapse_model(graph)
nodes, routes = model_layout(graph)
result = render_layout(nodes, routes, summary, output_dir,
                       "encoder-architecture", "Encoder",
                       "此模型实际采用的布局说明")
```

此片段是接口示意，`collapse_model`和`model_layout`不能空实现。模型路径、固定SHA和输出目录由适配器定义，图应保存在所属案例的`src/experiment/imgN/`，而不是统一写入`img4`。

## 数据合同

`summary`至少保存：

- `modules`：每项包含稳定`id`与唯一的原始`node_ids`集合。
- `edges`：每项包含模块`source`、`target`，以及原始节点/tensor/port证据。
- `onnx_sha256`：被审阅的实际输入模型标识。

若隐藏参数构造辅助节点，单独登记原始节点和依赖，不得把它们丢失后仍声称全图无损归并。不能省略有任务意义的残差、拼接、并行分支或归一化。

`nodes`是以节点ID为键的字典，每项包含：

```python
{
    "x": 100, "y": 200, "w": 160, "h": 52,
    "label": "特征提取\n40×40×96",
    "role": "backbone", "module": "stage1"
}
```

坐标和框尺寸单位为pt。`module`对应summary模块；输入、标题、说明等合成节点使用`None`。样式角色可用`backbone`、`neck`、`head`、`output`、`title`、`label`；它们只是共享配色，不要求新模型真的具有检测头。

每条`route`包含`source`、`target`、`tailport`、`headport`、`points`和`kind`。端口只能是`n/s/e/w`，路径首尾必须等于相应框边中点；当前内核接受正交折线，`skip`使用旁路配色。输出文件依靠明确的点位和Bezier控制点保持版式，必须用`neato -n2`渲染。模型的有向边集合必须与summary一致。

## 必要测试与验收

至少覆盖节点唯一归属、跨模块边完整性、模型SHA拒绝、输入输出shape、分支/残差方向、中点端口以及线路不穿框。布局测试应使用紧凑节点证据，不加载权重做推理。

```powershell
conda run -n sci-agent python .dsh/skills/ascend310b-writing-network-diagrams/scripts/diagram.py list
conda run -n sci-agent python .dsh/skills/ascend310b-writing-network-diagrams/scripts/diagram.py render --adapter case7 --model encoder --root . --dry-run
conda run -n sci-agent python .dsh/skills/ascend310b-writing-network-diagrams/scripts/diagram.py test --adapter case7
```

先运行一张图并取得人工确认，再处理同系列下一张。变更只归属于选定案例/模型；不要顺带重新生成已确认图。确认矢量图最终栏宽下的字号和线宽，不把像素上限或测试通过当作出版质量保证。
