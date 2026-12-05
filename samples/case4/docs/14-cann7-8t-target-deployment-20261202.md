# CANN 7 8T目标板部署

本记录描述2026-12-02在新目标板`192.168.137.64`上的Case4离线调试部署。它是操作者明确授权的本地源码和本地ONNX离线包部署，不是从GitHub固定commit和Hugging Face固定revision重建的公开发布复现。记录时版本使用旧`manual_test`标签；当前工作台只接受`test`，该改名不重跑或改写本文的ATC、ACL和HTTP测量值。

## 目标环境

| 项目 | 实测值 |
| --- | --- |
| 主机 | `orangepiaipro`，当前IPv4 `192.168.137.64` |
| SoC / 档位 | Ascend310B4 / 8T |
| CANN / 驱动 | 7.0.0 / 23.0.0 |
| Python环境 | `ascend`，Python 3.9.25，`PYTHONNOUSERSITE=1` |
| ACL | `import acl`通过 |
| 发行目录 | `/home/HwHiAiUser/Documents/Ascend310/deployments/case4/8t/case4-cann7-offline-debug-20261202/` |
| 资产目录 | `/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/8t/case4-cann7-offline-debug-20261202/` |

目标板的`npu-smi`为`Health: Alarm`，并报告`80E3A203`（LPM电流获取异常）和`80F18003`（DDRA RAS内部配置错误）。这些是设备诊断事实；本次模型转换和ACL烟雾结论按实际命令记录，不把健康字段单独写成模型通过或失败。

## CANN 7 模型资产

不能将既有CANN 8 OM复制到CANN 7目标板。本次从已核验的本地ONNX在目标板重新ATC，使用`--soc_version=Ascend310B4 --precision_mode=allow_mix_precision`。

| 模型 | CANN 7 OM | 字节数 | SHA-256 | ATC | ACL烟雾 |
| --- | --- | ---: | --- | --- | --- |
| CCNet | `palm_ccnet__8t__cann7.0.0__allow_mix_precision.om` | 131843151 | `cadbf8892590200cf85a11118c43ca67c5f9bb924776da46e733c6f43662f6b7` | 通过 | 通过，输出`[1,2048]`且有限 |
| PicoDet-M416 | `picodet-letterbox-picodet-m-416__8t__cann7.0.0__allow_mix_precision.om` | 14687008 | `004b8751e4f34a7988c14bed8cd2781fc78bed630299b2a3945154c05c7943f1` | 通过 | 通过，八输出合同有效 |
| EfficientNet-B0掌心门 | `palm-reject-efficientnet-b0__8t__cann7.0.0__allow_mix_precision.om` | 14636603 | `a0a1ecefcaa38a4b7220e52b8c3565e4b46872b3fad90640c37a01f9c7ce427b` | 通过 | 通过，输出`[1,2]`且有限 |

每项ACL烟雾都在独立Python进程运行，因为目标板CANN 7不支持在同一烟雾进程`acl.finalize()`后再次`acl.init()`；这属于测试进程生命周期边界，不是PicoDet或EfficientNet模型失败。

ATC与随机输入ACL烟雾只证明转换、加载、执行、输出有限和清理过程；本次未在该板执行ONNX数值等价、C922摄像头任务质量、掌心分类质量或掌纹识别准确率。

## 源码与服务

源码包包含代码、前端静态文件、配置和文档，不包含ONNX、OM、数据集、模板、捕获图像或报告：

```text
case4-cann7-offline-debug-20261202.tar.gz
bytes: 609587
sha256: 7eab4949ebfa06b267dd49db872ad3261bd42a25048f051a8c1a201259ade040
```

部署专用配置只启用新CANN 7 PicoDet-M416；CANN 8候选不会显示为可运行。服务按记录时版本使用`manual_test`标签启动；当前复跑必须显式设置`PALMPRINT_PROFILE=test`，并按当前技术运行合同重新核验：

```text
http://192.168.137.64:7860/
release_id: case4-cann7-offline-debug-20261202
```

外部HTTP验收：

- `GET /api/health`返回`ok`；CCNet资产状态为`ready`。
- `GET /api/bootstrap`仅返回一个可运行检测器，即新CANN 7 PicoDet-M416。
- 首页HTTP 200，1440×900浏览器截图显示正常上传模式。
- 使用部署脚本生成的无生物合成RGB图上传`POST /api/recognitions`返回HTTP 200、`hand_count=0`，但实际NPU PicoDet检测耗时约`1162.62 ms`。该请求不创建模板、捕获或摄像头文件，合成输入在请求后删除。

## 当前限制

- 目标板`/dev/video0`当前不可打开，前端已切换上传图像模式；摄像头/实时流尚未验收。
- 模板数为0，需要在该板独立注册，不能复制其他板的模板。
- CANN 7 OM与CANN 8 OM不互换；后续升级CANN或更换SoC后必须重新转换、核验和记录。
- 当前部署是离线调试部署，不能替代固定Git commit、固定HF revision、许可证审查和完整模型任务验收。
