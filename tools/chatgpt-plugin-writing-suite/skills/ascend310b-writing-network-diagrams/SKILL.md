---
name: ascend310b-writing-network-diagrams
description: 面向所有案例和章节的神经网络结构图工作流。基于实际ONNX/节点证据进行可追溯模块归并，用Graphviz DOT绘制紧凑结构图并导出SVG/PNG/PDF；支持按案例和模型添加适配器，复用中点连线、避障、拓扑与渲染检查。适用于检测器、分类器、特征编码器等模型，不推断缺失架构，不把案例专用规则写进通用内核。
---

# 神经网络结构图

Ascend310正文图按[教材图表规范](../ascend310b-writing-dot/references/textbook-figures-and-tables.md)使用彩色节点、直角连线和半页A4画布。命令中的技能脚本路径应解析到本插件所安装的技能目录。

## 适用范围与边界

本技能服务于整个仓库，不限定Case4或检测模型。流程为：实际模型 → 节点、张量与shape证据 → 模块归并 → DOT布局 → 几何和结构检查 → 人工确认。模型专有分组、哈希、路径和输出合同留在`adapters/<case>/`；通用脚本不得硬编码案例编号、某个检测头或固定embedding维度。

先确认用户要画哪一份模型，读取所属案例正文、模型registry/manifest和实际资产。Netron用于目视核对，不以截图OCR代替ONNX，不声称Netron提供稳定节点导出API。没有保留作用域的模型只使用中性模块名，不能根据模型族名称猜结构。

只做本地静态分析和绘图，不运行CANN、ATC、ACL或板端推理，不自动下载、上传模型。节点证据不含权重、输入图像、embedding数值或个人数据。默认一次只修改一张图，先取得用户认可再扩展同系列；已确认图不得在处理另一张时被批量覆盖。

## 目录分工

```text
scripts/
  diagram.py             通用命令入口与适配器发现
  onnx_graph.py          ONNX静态结构提取
  graphviz_renderer.py   共享DOT样式、端口、几何验证及导出
  test_*.py              通用内核测试
adapters/
  case4/
    adapter.json         本案例模型入口声明
    *_dot_layout.py      模型特有拓扑和布局
    test_*.py            案例模型回归测试
references/
  adding-adapter.md      新增案例/模型的扩展合同
  case4.md               已有三个模型的证据与复现说明
```

依赖按任务加载：发现适配器只需Python标准库；ONNX提取需onnx；绘图需Pillow、Graphviz及明确可用的中文字体。当前控制器可用`sci-agent`环境。Netron浏览器导出另需仓库puppeteer；它是可选核对步骤，不是生成图的必需依赖。

## 统一入口

以下命令在教材仓库根目录执行。将 `<当前技能目录>` 替换为包含本文件的安装目录：

```powershell
# 查看已实现的案例和模型
conda run -n sci-agent python "<当前技能目录>/scripts/diagram.py" list

# 只生成选定模型，其他模型保持不变
conda run -n sci-agent python "<当前技能目录>/scripts/diagram.py" render --adapter case4 --model ccnet --root .

# 不重画图片，只运行案例适配测试
conda run -n sci-agent python "<当前技能目录>/scripts/diagram.py" test --adapter case4

# 不依赖案例适配器，提取任意ONNX的结构证据
conda run -n sci-agent python "<当前技能目录>/scripts/diagram.py" extract --onnx <model.onnx> --output tmp/network-diagrams/model-nodes.json
```

已实现的模型见[Case4适配说明](references/case4.md)。新增案例前读取[扩展合同](references/adding-adapter.md)，增加适配目录和入口声明，而不是复制整个技能或直接套用已有节点索引。尚未实现的模型必须明确标为待适配，通用入口不等于自动识别所有架构。Case4另提供按实际ONNX有向拓扑去重的模型目录生成器；它是证据摘要，不替代模型专用逐层适配。

## 必须保留的证据

- 锁定输入模型SHA、输入/输出合同、原始节点ID、op、tensor和shape。shape推断失败要报告，不能补造维度。
- 每个原始节点归属唯一模块；参数构造辅助节点可不画，但必须单独登记及保留依赖。
- 跨模块边保存原始source、target、tensor与port；不把并行检测头画成串联，不把独立输出画成拼接，不把图外后处理画成图内算子。
- 缓存仅在适配器明确支持时使用，必须记录本轮未验证原始ONNX。CCNet当前要求实际资产在场；检测器允许已绑定SHA的结构缓存。
- 输入尺寸改变、类别数改变或模型SHA改变，必须重新审查，不能静默复用旧分区。

## 布局与验收

1. 沿用用户确认的风格，但按真实模型组织列和分支，不强行把所有模型画成检测器。
2. 节点字号优先保证打印可读性；采用简体中文、实际中文字体、统一浅色分区，避免冗长右侧说明节点挤出空白。
3. 所有连线使用上下或左右框边中点，旁路走框外专用通道。固定坐标DOT通过`neato -n2`渲染，不用`dot`重新布局。通用渲染器验证路径未穿框、拓扑与证据一致，并读取Graphviz JSON检查实际端点。
4. 导出同名DOT/SVG/PNG/PDF到所属案例图像目录，不改正文冻结标题。中间产物只放仓库`tmp/`任务目录。
5. 默认PNG不超过1600×1000；PDF/SVG保留矢量。图形边界PDF不等于A4纸张，只有实际核验页面尺寸后才能称为A4打印版。
6. 运行模型测试、`git diff --check`及适用写作审计；打开最终图检查字形、裁切、连线和间距。改正文引用时做本地网页预览与桌面/移动布局检查。
7. 用户确认是最后一道门；测试通过不等于发表验收。汇报只给出当前图、文件和未完成的验证边界，不重复输出其他已确认图。
