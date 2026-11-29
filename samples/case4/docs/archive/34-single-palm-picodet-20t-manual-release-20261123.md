# 34 - 单类别PicoDet多几何20T人工测试发行

本文记录2026-11-23将7个LetterBox和5个直接拉伸单类别PicoDet模型部署到Ascend310B1 / 20T，供当前C922场景人工检查。

## 模型包

- 当前模型文件：12个ONNX平铺在`samples/case4/models/onnx/`，12个20T OM平铺在`samples/case4/models/om/`。
- 历史包目录、逐模型ACL报告、汇总mAP、训练元数据和package manifest保留在`D:/Github/Ascend310-model-archive/case4-models-cleanup-20261127/single-palm-v001/`。
- HF仓库：`zhouxzh/ascend310-palmprint`
- HF路径：`models/single-palm-v001`
- 固定revision：`851fcb862e61970838fda639503c772a962910ff`
- 稳定tag：`case4-single-palm-v001-20261123`
- HF文件数：102
- HF总字节数：212784036
- 已验证远端package manifest、一个代表性ONNX和一个代表性OM的SHA-256与本地一致。

## 部署范围

7个LetterBox和5个直接拉伸模型全部部署：

| 几何 | 活动模型数 | 说明 |
| --- | ---: | --- |
| LetterBox | 7 | 默认`picodet-letterbox-picodet-m-416` |
| 直接拉伸 | 5 | 低mAP但仍进入人工误检对照 |

原有`nanodet-plus-m-320-palm`保留为第13个对照项。各模型mAP和时延见[33 - 单类别手掌可用模型清单](33-single-palm-usable-model-inventory-20261123.md)。

## 人脸误检解释

PicoDet test mAP只评价有正样本图像中的手掌检测框，不评价人脸、耳朵和空背景。本批训练数据没有显式的`face`、`ear`或`background`拒绝类，LetterBox又保留完整画面上下文，因此模型可能把肤色、脸缘和耳廓纹理当成手掌。

直接拉伸会改变人物几何和背景上下文，可能减少某些人脸误检，但也必须实测；mAP较低不等于误检更少。真正修复需要加入当前C922域的负样本，而不是继续更换几何或提高阈值。

## 20T部署

- 板卡：Ascend310B1 / 20T，MAC`c0:74:2b:f8:12:76`。
- 原IP`192.168.1.112`已不可达，同一MAC当前IP为`192.168.1.104`。
- 当前发行目录：`/home/HwHiAiUser/Documents/Ascend310/deployments/case4/20t/single-palm-top1-20261123`
- 服务：`python -m palmprint_workbench.api --host 0.0.0.0 --port 7860`
- 当前PID：`7759`
- 单帧检测上限：`1`个最高分手掌框
- 前端bundle SHA-256：`19e36615cc8c8239c897fb1ae6175eb137c4925dba7b17dbf218640ef8a36904`

旧surface3 OM和专用文档已移到板端归档目录：

```text
/home/HwHiAiUser/Documents/Ascend310/archives/case4/20261123-surface3-deprecated/
```

## 验证

- 单类别检测器单元测试：`9 passed`
- API合同测试：`32 passed`
- 单帧单目标测试通过：两个空间独立的候选框只返回最高分框。
- 13个活动检测器逐个通过C922实时接口调用，全部HTTP 200并成功解码。
- 首页和健康检查HTTP 200。
- `/api/bootstrap`暴露13个检测器，全部`available=true`。
- 页面默认显示`picodet-m-416 LetterBox 单类别手掌`。
- 临时浏览器检查时，页面面部/颈肩附近出现1个手掌框；截图未保留。该帧不能证明手部是否在画面外，因此只作为人工检查线索，不判定模型通过或失败。

## 人工检查入口

```text
http://192.168.1.104:7860/
```

检查项：

1. 每次画面只放一只手，依次切换7个LetterBox和5个直接拉伸模型。
2. 每个模型分别测试真实手掌、人脸、耳朵和空背景。
3. 记录每帧误检框数量、掌心接受情况和明显错框。
4. 检查切换模型后是否发生OM加载失败、进程退出或内存持续增长。
5. 选定最终模型前，不把COCO mAP替代真实摄像头验收。
