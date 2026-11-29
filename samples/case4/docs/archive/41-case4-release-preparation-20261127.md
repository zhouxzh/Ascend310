# 41 - Case4发布前恢复与门禁状态

## 当前状态

```text
release status: manual_review_required
preflight: passed
```

Case4的模型文件、候选清单、检测器清单、前端构建和发布哈希已完成恢复与核对。当前仍不是最终可发布commit，因为人工模型选择和最终固定commit尚未完成。

## 模型目录

`models/`顶层现在只包含：

```text
models/
├── checkpoints/
├── upstream/
├── om/
├── onnx/
├── README.md
└── registry.json
```

`models/om/`和`models/onnx/`内部不再有模型子目录。

仓库外归档中的69个模型路径已全部按SHA-256映射到当前模型目录：其中37个唯一文件复制到平铺目录，32个因与现有文件哈希相同而跳过重复复制。原始归档未删除：

```text
D:/Github/Ascend310-model-archive/case4-models-cleanup-20261127/
```

恢复映射：

```text
models/onnx/restored-models-20261127.json
```

## 人工审核模型

`candidate_runtime_manifest.json`当前提供9个只读人工审核候选：

| ID | 类型 | OM位置 |
| --- | --- | --- |
| `holzweber_resnet18_tongji` | palmprint classifier | `models/om/holzweber_resnet18_tongji_classifier_mixed_fp16.om` |
| `holzweber_mobilenet_v2_tongji` | palmprint classifier | `models/om/holzweber_mobilenet_v2_tongji_classifier_mixed_fp16.om` |
| `holzweber_roi_lanet` | ROI | `models/om/holzweber_roi_lanet_mixed_fp16_linux_aarch64.om` |
| `lin_dxin_resnet18_pair` | pair comparator | `models/om/lin_dxin_lin_dxin_resnet18_pair_mixed_fp16.om` |
| `ppnet` | embedding | `models/om/ppnet_ppnet_tongji_600_mixed_fp16.om` |
| `kenan_cnn_palmar_veins` | vein classifier | `models/om/kenan_veins_kenan_cnn_palmar_veins_sanitized_mixed_fp16.om` |
| `palm_reject_efficientnet_b0` | palm/reject classifier | `models/om/palm-reject-efficientnet-b0.om` |
| `palm_reject_lcnet_100` | palm/reject classifier | `models/om/palm-reject-lcnet-100.om` |
| `palm_reject_nanodet_shufflenetv2_x1` | palm/reject classifier | `models/om/palm-reject-nanodet-shufflenetv2-x1.om` |

9项均设置：

```text
manual_test_pending=true
production_enabled=false
```

它们不会自动进入生产registry。

`candidate_manifest.json`现有31项候选元数据，其中新增三个掌心/拒绝分类器，供人工审计页面展示。

## 掌心/拒绝分类器

三个模型同时保留ONNX、合同和20T OM：

```text
models/onnx/palm-reject-efficientnet-b0.onnx
models/onnx/palm-reject-lcnet-100.onnx
models/onnx/palm-reject-nanodet-shufflenetv2-x1.onnx
models/om/palm-reject-efficientnet-b0.om
models/om/palm-reject-lcnet-100.om
models/om/palm-reject-nanodet-shufflenetv2-x1.om
```

20T同图完整test中，三模型ONNX/OM决策一致率分别为100%、99.9357%、99.9357%。精度差异和概率误差详见[39 - 掌心拒绝分类器ACE1与20T精度对比](39-palm-reject-classifier-ace1-20t-comparison-20261126.md)。

## 检测器恢复

`detector_manifest.json`的13个检测器现全部可解析：7个LetterBox、5个direct-stretch和1个NanoDet。

缺失的NanoDet OM已用`models/onnx/nanodet-plus-m-320-palm.onnx`在Ascend310B1 / 20T上重新ATC：

```text
path: models/om/single-palm-320_20t_allow_mix_precision.om
bytes: 6327369
sha256: a92d96000f17e8775b4080deff1142e86475ae7a304158e99522f08d54f8b779
precision: allow_mix_precision
```

这是新生成OM，不能与旧清单哈希混用。

## 发布会话与接口

- `candidate_runtime_manifest.json`共9项；
- 三个掌心/拒绝分类器在人工审核页面具有独立候选ID；
- `/api/candidate-runs`仍固定返回HTTP 409，候选执行只允许离线工具；
- 生产API仍只接受已准入的CCNet embedding模型；
- PPNet离线探针已改到平铺后的OM路径。

## 已完成门禁

```text
models顶层目录：4个，符合要求
models/om子目录：0
models/onnx子目录：0
严格资产校验：passed
检测器：13/13
人工候选：9/9
掌心/拒绝分类器：3/3
恢复模型：37/37
本地Python测试：102 passed / 115 skipped
20T板端Python测试：217 passed
前端测试：23 passed
前端构建：passed
前端bundle校验：passed
Markdown审计：0 errors
```

本地跳过项已在同一离线预检快照的20T板端环境中补跑，结果为217 passed；这些自动化测试仍不能替代真实C922采图和业务人员验收。

## 20T人工审核服务

已在Ascend310B1 / 20T部署并启动本地未提交代码的明确标注离线预检包，仅用于人工检验，不作为固定commit发布证据：

```text
URL: http://192.168.11.24:7860/
release root: /home/HwHiAiUser/Documents/Ascend310/deployments/case4/20t/case4-manual-review-20261127/
PID: 78204
command: python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
profile: production
```

接口预检：

```text
GET /api/health: ok
runtime_importable: true
model_ready: true
inference_smoke: not_run（健康检查不初始化NPU）
GET /api/bootstrap models: ccnet
GET /api/candidate-runtimes: 9
available runtime candidates: 9 / 9
GET /: HTTP 200
```

桌面和移动端页面截图保存在：

```text
reports/release-preflight-20261127/review-desktop.png
reports/release-preflight-20261127/review-mobile.png
```

本地预检归档位于：

```text
D:/Github/Ascend310-model-archive/case4-manual-review-release-20261127/
```

该目录包含源码包、OM资产包、板端测试补充资产、API响应、板端测试日志、截图、release manifest和`SHA256SUMS`。它仍是人工审核预检包；人工确认后必须从固定Git commit重新生成正式发布包。

## 发布前仍待人工完成

1. 在人工审核页面或离线工具中逐项检查9个候选。
2. 对三个掌心/拒绝分类器使用真实C922 ROI和完整业务链路复核。
3. 人工决定每种模型最终保留、归档或删除。
4. 确认59个tracked删除项和73个未跟踪项的最终去留。
5. 人工确认后提交固定Git commit。
6. 从固定commit重新生成源码包，并填写`release_manifest.git_revision`与`source_archive`。
7. 在Ascend310B1 / 20T上从该固定commit执行完整Python/API、ACL生命周期、摄像头和UI验收。

当前`release_manifest.json`保持：

```text
status = manual_review_required
git_revision = null
source_archive.status = pending
```

这是有意保留的发布阻断，不得在人工确认前改成完成状态。
