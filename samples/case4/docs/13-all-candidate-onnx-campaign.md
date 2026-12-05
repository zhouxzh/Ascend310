# 全候选ONNX双板Campaign

本记录定义“所有候选ONNX”的范围、按任务分组的验证方法和本轮停止状态。它不将已有OM、ATC成功或历史指标写成当前技术可运行或质量通过。

## 物理ONNX范围

`models/onnx/`当前有40份可解析ONNX：16份ACE1 NanoDet LetterBox已在独立双板实验中完成ATC/ACL/数值/单图解码；其余24份构成此处的候选campaign。缺少本地ONNX的候选、传统EDCC、SDK和云服务不属于ATC对象。

| 组别 | ONNX数量 | 双板验证方法 | Tongji身份协议 |
| --- | ---: | --- | --- |
| CCNet和5个CompNet | 6 | 固定batch=1的单输入ATC，ACL输入/输出合同和数值比较 | 适用，前提是完整两会话数据合同和每模型adapter |
| PPNet | 1 | 研究性单输入ATC/ACL | 仅在确认512维输出为可比较特征并补齐来源后研究性使用 |
| Lin-Dxin | 1 | 双输入/双输出ATC与ACL | 需要成对验证协议，不能套用单输入模板检索 |
| Kenan静脉 | 2 | 单输入分类ATC/ACL | 不适用可见光Tongji掌纹 |
| 掌心/拒绝分类 | 3 | 单输入二分类ATC/ACL和palm/reject标签质量评测 | 不适用Tongji身份指标 |
| PicoDet | 10 | 单输入、八输出ATC/ACL及全输出数值比较 | 不适用Tongji身份指标；任务质量需要手掌框标注 |
| NanoDet LetterBox | 16 | 已在[双板NanoDet记录](16-ace1-nanodet-dual-board-conversion.md)独立处理 | 不适用身份协议 |

## Tongji数据合同

本轮两板均按`dataset_manifest.json`指定URL下载`Tongji.tar.gz`。归档字节数`119490938`、SHA-256`0440959b4b2e50d00c78c686e9f0840b45005c952c032e8b53e9e34831222f84`均通过。

但解压内容只有扁平的6000张BMP，缺少当前解析器要求的`session1/`、`session2/`、12000图、每身份每会话10张的结构。因此无法运行`palmprint-verification-v2`的跨会话EER、AUC、TAR、FAR/FRR或Rank-1；本轮不生成这些指标。数据文件完整性通过不等于评测协议可用。

## 本轮部分转换与停止

24模型双板ATC开始后，两板均出现新的`DRV_LPM_FAULT`和`lpm get current error`内核记录，已按设备门停止剩余队列，未运行ACL数值比较或任务指标。

停止前的结构化ATC摘要：

| 档位 | 已记录模型 | ATC成功 | ATC失败 | 说明 |
| --- | ---: | ---: | ---: | --- |
| Ascend310B1 / 20T | 15 | 14 | 1 | 设备事件后停止 |
| Ascend310B4 / 8T | 16 | 15 | 1 | 设备事件后停止 |

两板唯一已记录ATC失败均为未脱敏Kenan静脉ONNX，错误为`E16005`：模型有两个`domain_version`字段。sanitized Kenan ONNX在两板ATC成功；该失败仅限原始ONNX元数据，不能概括为模型或硬件不支持。

## 当前结论

- 16个ACE1 NanoDet已有完整双板ATC/ACL记录，但均未通过当前ONNX数值容差，保持离线诊断候选。
- 本批24个候选只获得部分ATC结果；设备门阻断后，未获得可信的全量ACL、数值或任务质量结果。
- Tongji归档下载哈希正确，但会话结构不符合当前身份评测合同，所有标准Tongji身份指标为`blocked_dataset_contract`。
- 未完成本轮验证的模型保持`untested`或`blocked`，不会加入运行时任务目录、在线检测菜单、模板命名空间或阈值选择。

原始部分ATC摘要、ATC日志、下载档案和数据审计保留在两板各自的`workspaces/case4/candidate-onnx-dualboard-20261130/`，不进入Git。
