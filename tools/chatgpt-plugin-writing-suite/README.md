# ChatGPT 教材与论文写作套件

本地插件包包含写作技能、论文与教材审计MCP，以及可编辑的Graphviz示例。

## 图表与绘图

- [教材图表规范](skills/ascend310b-writing-dot/references/textbook-figures-and-tables.md)涵盖每页从图1、表1开始、跨章节引用、表题置顶居中及半页A4版面。
- [DOT绘图技能](skills/ascend310b-writing-dot/SKILL.md)提供彩色直角流程图和解码块示例。
- [网络结构图技能](skills/ascend310b-writing-network-diagrams/SKILL.md)说明如何根据模型配置、源码或ONNX核对拓扑与张量。

插件沿用写作套件的文稿图标。`composerIcon` 和 `logo` 指向 `assets/icon.png`，编辑源为同目录的 `icon.svg`。更新后重新导出PNG，并检查缩小后的辨识度。

## 安装

在Ascend310根目录运行以下命令。MCP需要Node.js 20或更高版本。

```powershell
npm ci --prefix tools/chatgpt-plugin-writing-suite
codex plugin marketplace add (Get-Location).Path
codex plugin add chatgpt-writing-suite@ascend310-local
codex plugin list --marketplace ascend310-local
```

在ChatGPT桌面端或Codex的新聊天中选择“教材与论文写作套件”。教材工具的 `root` 填Ascend310检出的绝对路径，也可以从桌面执行环境传入 `TUTORIAL_WRITING_ROOT`。论文工具使用各自的 `workspace`。Graphviz、VuePress及LaTeX依赖对应工作区工具链。

## 来源

由 `dsh-writing-suite` 的 `c5ad14529f3b55fbfee7a28ac0093754fd3efada` 及当时工作树的文风审计和神经网络图规则移植。该包沿用上游的stdio MCP和技能资源，适配本地插件清单。DSH侧栏与Host注册由原套件维护。来源及许可证见[SOURCE.md](SOURCE.md)和[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
