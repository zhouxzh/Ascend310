# 双板CANN8部署数据表

本表记录2026-12-04在两块独立Ascend310B板上的Case4最小部署。两套OM分别在目标板生成，不能交叉复制或以另一档结果补写本板结论。部署使用操作者授权的本地离线调试源码与已核验ONNX，不是固定Git提交和固定Hugging Face revision的公开发布复现。记录时版本使用旧`manual_test`标签；当前工作台只接受`test`，该改名不重新解释本表测量值。

## 板端环境

| 项目 | 20T板 | 8T板 |
| --- | --- | --- |
| 当前地址 | `192.168.9.105` | `192.168.9.106` |
| 主机名 | `orangepiaipro-20t` | `orangepiaipro` |
| SoC / 档位 | Ascend310B1 / 20T | Ascend310B4 / 8T |
| CANN / 驱动 | 8.0.0 / 25.2.0 | 8.0.0 / 25.2.0 |
| Python环境 | `ascend`，Python3.9.25 | `ascend`，Python3.9.25 |
| `import acl` | 通过 | 通过 |
| 启动服务PID | `17245` | `24182` |
| 服务地址 | `http://192.168.9.105:7860/` | `http://192.168.9.106:7860/` |

两块板的`npu-smi`均报告`Health: Alarm`。本表只记录实际ATC、ACL和HTTP结果；健康字段不单独构成模型通过或失败结论。

## 最小运行资产

三份ONNX均在各自目标板以`--soc_version`对应板卡、`--precision_mode=allow_mix_precision`重新ATC。文件名中的`mixed_fp16`是本地库存分类，不替代实际ATC参数。

| 模型 | 20T OM | 20T SHA-256 | 8T OM | 8T SHA-256 |
| --- | --- | --- | --- | --- |
| CCNet | `ccnet_20t_cann8.0_mixed_fp16.om` | `181278e56496c6340e8f6a2649949d96c74938801ee2d5432d71f7c44cef2a98` | `ccnet_8t_cann8.0_mixed_fp16.om` | `7e62ead3b7ebfd285135911e182d1e6fd0548d6023d264f35bbaa7f791a22dec` |
| PicoDet-M416 | `picodet-letterbox-picodet-m-416_20t_cann8.0_mixed_fp16.om` | `db82efe7c78f126257173669c4239986edbc607281065a625f60d6eb791e5dd0` | `picodet-letterbox-picodet-m-416_8t_cann8.0_mixed_fp16.om` | `e0ecb2920a9d36e270edb290d85c0eef1d33b3887ba7b54bd277aeb9d043f799` |
| EfficientNet-B0掌心门 | `palm-reject-efficientnet-b0_20t_cann8.0_mixed_fp16.om` | `9b6f2c275b7803f3a09f99dc7d4a0710959097fb6154b472b410f6d679b67c89` | `palm-reject-efficientnet-b0_8t_cann8.0_mixed_fp16.om` | `c83c86e24dfa0b6a3c5818376c02bdd337662e830cc1b554ec684f43deb0ec64` |

每个本地OM文件已重新计算SHA-256并与目标板ATC摘要核对。OM二进制被Git忽略；可跟踪的`models/om/case4_dualboard_minimal_cann8_inventory.json`保存字节数、哈希、输入合同、ATC状态和ACL烟雾状态。

## ATC与ACL烟雾

| 模型 | 20T ATC | 20T ACL单次执行 | 8T ATC | 8T ACL单次执行 | ACL输出合同 |
| --- | --- | ---: | --- | ---: | --- |
| CCNet | 通过 | 31.65ms | 通过 | 42.57ms | `[1,2048]`，有限 |
| PicoDet-M416 | 通过 | 25.51ms | 通过 | 26.28ms | 八输出，形状与OM描述符一致 |
| EfficientNet-B0掌心门 | 通过 | 25.15ms | 通过 | 33.70ms | `[1,2]`，有限 |

ACL烟雾以固定随机输入在每模型独立Python进程中完成`acl.init`、设备设置、模型加载、H2D、执行、同步、D2H、释放、卸载与`acl.finalize`。这里的单次时间不含摄像头采集、JPEG编解码、前后处理或HTTP传输，不应作为服务吞吐或板间性能排名。

## 服务与最小NPU请求

| 检查 | 20T | 8T | 证据边界 |
| --- | --- | --- | --- |
| 严格CCNet资产核验 | 通过 | 通过 | 证明字节数和SHA-256匹配 |
| `GET /api/health` | `ok` | `ok` | 健康接口不加载runner |
| `GET /api/bootstrap` | 1个CANN8 PicoDet-M416可运行 | 1个CANN8 PicoDet-M416可运行 | 当前部署只暴露最小检测器组 |
| 合成RGB上传检测 | HTTP200，约50.11ms，0框 | HTTP200，约45.00ms，0框 | 无手输入的正确拒绝；证明服务实际调用PicoDet OM |
| 实际摄像头检测 | UGREEN`/dev/video0`，640×480，约48.12ms，0框 | 未发现工作台准入摄像头 | 20T仅证明一次取帧到检测接口；不代表真实手掌质量 |

合成请求只使用部署脚本生成的非生物图像，请求后删除输入图像。两个服务的模板库均从空库开始，未复制其他板的模板。

## 当前限制与下一步

- 未执行ONNX参考输出与OM输出的数值等价比较。
- 未执行标注集检测mAP、掌心/手背分类质量、ROI质量、身份EER、阈值校准或长时间性能测试。
- 20T摄像头只完成一次640×480取帧到检测接口；8T需要先完成真实帧、格式和分辨率验收。
- 模板、注册样本和摄像头物理合同必须在每块板独立建立，不能由另一块板迁移。
- 本轮最小资产只用于离线调试部署，不增加运行时任务目录、公开发布状态或完整质量结论。
