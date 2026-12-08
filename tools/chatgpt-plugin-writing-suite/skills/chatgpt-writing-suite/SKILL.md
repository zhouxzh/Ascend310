---
name: chatgpt-writing-suite
description: 使用本地写作套件校对Ascend310教材和论文。适用于VuePress正文检查、图表编号、彩色直角DOT流程图和神经网络结构图，以及论文证据、引用和LaTeX审计。
---

# 教材与论文写作套件

先读取当前仓库的 `AGENTS.md`。教材审计向 `ascend310b_writing_audit` 传入当前检出的绝对路径 `root`。论文审计向 `paper_audit` 传入论文工作区 `workspace`。按任务选择一个主写作技能，再加载必要的辅助规则。

- 教材章节、案例和发布预览参见[教材写作](../ascend310b-writing/SKILL.md)。
- 图号、表号、表题、正文引用和插图尺寸参见[教材图表规范](../ascend310b-writing-dot/references/textbook-figures-and-tables.md)。
- Graphviz流程图参见[DOT绘图](../ascend310b-writing-dot/SKILL.md)，网络拓扑参见[网络结构图](../ascend310b-writing-network-diagrams/SKILL.md)。
- 中文技术正文先用 `ascend310b_writing_style` 查套话。检查“模型合同”等误译，按具体含义改为“输入输出约定”“模型接口”或“运行条件”。保留原作者有效的背景、例子和技术信息。
- 论文引用和证据参见[论文证据](../paper-evidence/SKILL.md)，LaTeX参见[中文论文构建](../paper-latex-cn/SKILL.md)。

修改教材后在VuePress中查看受影响的页面。交付相应预览链接，等作者确认后再按仓库规定发布。自动审计、板端实测和作者的视觉审核分别记录。
