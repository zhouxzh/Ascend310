# 实践案例

本项目包含一系列基于昇腾310B的简单、有趣且可复现的实战项目。各案例按实际需要提供源代码、数据集预处理脚本以及模型训练与部署指南，旨在强化您的动手实践能力。

教程正文在本目录；案例运行入口和工程文档分别在 [samples/README.md](https://github.com/zhouxzh/Ascend310/blob/main/samples/README.md) 及对应 `samples/caseN/docs/`；仓库治理、发布流程和环境矩阵在 [docs/README.md](https://github.com/zhouxzh/Ascend310/blob/main/docs/README.md)。案例的 `samples/caseN/README.md` 是可执行入口；案例 `docs/` 中的专题不需要按编号顺序通读。

## 案例列表

### 案例 1：智能考勤机
[查看案例](./case1.md)
利用人脸识别技术，实现一个自动化的员工或学生打卡系统。本项目将涵盖从摄像头捕捉人脸、进行身份识别到记录考勤信息的全过程。

### 案例 2：目标跟踪检测
[查看案例](./case2.md)
在昇腾310B上部署一个高效的目标跟踪模型，实现对视频流中特定对象的实时追踪。这对于安防监控、机器人导航等领域具有重要意义。

### 案例 3：智能电子琴
[查看案例](./case3.md)
在昇腾310B上构建 DDSP 音乐工作站，支持触控与实体 MIDI 键盘实时演奏、MIDI-DDSP 离线音频渲染，以及通过实体麦克风完成 DDSP-VST 单音音色转换。

### 案例 4：掌纹识别
[查看案例](./case4.md)
本案例从整帧手掌检测、掌心判断和ROI提取出发，使用CCNet特征与模板检索完成身份候选，并分别记录运行、数值、任务质量和硬件边界。

### 案例 5：智能数据采集分析仪
[查看案例](./case5.md)
以 Hantek 6022BE 的固定 DFT 与 RTL-SDR 的时频检测为两条实践路径，学习连续采集、固定窗口、NPU 推理、会话追溯和实时流水线的证据边界。

### 案例 6：智能小车
[查看案例](./case6.md)
从零开始搭建一辆能够自主导航的智能小车。本项目将重点介绍如何利用AI模型实现路径规划、自动循迹和障碍物躲避等核心功能。

### 案例 7：智能相册
[查看案例](./case7.md)
在 Orange Pi AIpro 的 Ascend 310B4 上运行 NPU-only 智能相册：MobileCLIP 和 Chinese-CLIP 提供中英文语义搜索，ResNet50 保留经典相似图兼容模式，SQLite/FAISS 管理多模型向量，并先在 10 寸触摸屏验收，再输出微雪 E6 六色电子墨水 dry-run 帧。配套运行手册是 [samples/case7/README.md](https://github.com/zhouxzh/Ascend310/blob/main/samples/case7/README.md)，工程文档从 [samples/case7/docs/README.md](https://github.com/zhouxzh/Ascend310/blob/main/samples/case7/docs/README.md) 开始。

### 案例 8：实时手势识别
[查看案例](./case8.md)
基于 HaGRID YOLOv10，在昇腾310B上完成手势目标检测、ONNX 到 OM 转换、NPU 推理和 WebRTC 远程视频推流。

### 案例 9：智能聊天机器人
[查看案例](./case9.md)
在昇腾 20T 上把 MindSpore/MindNLP 聊天模型运行成 OpenAI 兼容的 JSON/SSE 文本服务，经网关和文字页面访问；2026-10-18 以 Qwen2 0.5B 教学 profile 完成 20T 机器验收，正式发布仍使用锁定的 Qwen1.5 基础模型。质量、8T、音频、ASR/TTS 和设备链路本轮不作为已通过结论。

---

这些案例覆盖从模型转换到板端部署的完整链路。
