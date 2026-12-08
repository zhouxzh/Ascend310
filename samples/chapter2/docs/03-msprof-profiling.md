# msprof采集与结果判读

本文记录 [`msprof_resnet50`](../msprof_resnet50/) 在Ascend310B4 / 8T开发板上的
三轮完整验证。目标是建立可复现的OM性能采集链路，不把烟测结果扩大为
ImageNet精度、整机吞吐或8T与20T的性能排名。

## 验证环境

| 项目 | 实际值 |
| --- | --- |
| 开发板 | Orange Pi Ai Pro 8T |
| SoC / 算力档位 | Ascend310B4 / 8T |
| 主机名 | `orangepiaipro` |
| CANN | 8.0.0 |
| NPU驱动 | 25.2.0 |
| Python环境 | conda `ascend` |
| Python | 3.9.25，`cpython-39-aarch64-linux-gnu` |
| Health | Alarm；本次ATC、ACL和`msprof`均正常完成，没有把Alarm单独当作失败 |
| 验证时间 | 2026-11-28 |

## 输入与模型合同

公开ONNX：

```text
URL: https://obs-9be7.obs.cn-east-2.myhuaweicloud.com/003_Atc_Models/resnet50/resnet50.onnx
bytes: 102470393
SHA-256: 37adc584540de00d47e406e6ab4c1d01b826160d48aa6f7aed484310f6fc1b15
input name: actual_input_1
ONNX input shape: (16, 3, 224, 224)
ONNX output: output1, float32
opset: 11
```

样例把ONNX的batch 16显式覆盖为batch 1：

```bash
SOC_VERSION=Ascend310B4 \
bash scripts/convert_model.sh \
  /path/to/resnet50.onnx \
  reports/build/resnet50_bs1
```

转换命令使用`--precision_mode=force_fp16`。生成的OM为：

```text
bytes: 51739507
SHA-256: 3978380f887d3cba1d4d359f34897d3540d8d970bb1ae6ce06da33ffaba60e1a
```

第一次转换失败发生在AOE初始化：ATC的TBE子进程找不到NumPy。转换脚本因此必须
先激活统一的`ascend`环境，再加载CANN。只在裸shell中`source set_env.sh`不足以
保证ATC内部Python子进程与案例使用同一个解释器。

## 推理输入与执行协议

输入由固定种子生成：

```text
shape: (1, 3, 224, 224)
dtype: float32, little-endian
bytes: 602112
seed: 20261128
SHA-256: b6fe0af632fdfdc53e601e2c5f3e02eec390cc710223b34156589a6986276e61
```

执行协议：

```text
模型加载与H2D：在测量循环前完成
warmup：10
measured loops：100
计时边界：synchronous acl.mdl.execute
工作负载：单设备、单进程、单线程
输出：1000个float32，4000字节
```

不加载`msprof`时的PyACL烟测得到：

| 指标 | 结果 |
| --- | --- |
| 模型输入数量 | 1 |
| 模型输出数量 | 1 |
| 期望输入字节数 | 602112 |
| 输出字节数 | 4000 |
| 输出float32数量 | 1000 |
| 输出全部有限 | 是 |
| 5次预热+20次执行的中位数 | 12.895ms |

这只证明OM加载、输入尺寸、执行和原始输出形状可用。没有用ONNX Runtime生成
同输入参考输出，因此`output_float32_finite=true`不等于数值精度通过。

## msprof命令

```bash
bash scripts/run_msprof.sh \
  reports/build/resnet50_bs1.om \
  data/resnet50_input_1x3x224x224.bin \
  reports/msprof_run \
  10 \
  100
```

脚本实际执行：

```bash
msprof \
  --output=reports/msprof_run/profile \
  python -B scripts/run_om.py \
  --model reports/build/resnet50_bs1.om \
  --input data/resnet50_input_1x3x224x224.bin \
  --output reports/msprof_run/output/resnet50_output_0.bin \
  --summary reports/msprof_run/artifact/run_summary.json \
  --warmup 10 \
  --loops 100
```

板端成功输出：

```text
[INFO] Start profiling...
Model ID: 1
Iteration Number: 110
[INFO] Export all data ... done.
[INFO] Profiling finished.
```

三轮原始数据目录：

```text
reports/msprof_run/profile/PROF_000001_20261128220346399_DBKNOLKMKKQAEBPB/
reports/msprof_repeat2/profile/PROF_000001_20261128220452540_HIFHNMNOPHICEHLA/
reports/msprof_repeat3/profile/PROF_000001_20261128220513900_MGOBDCBMQDNIONJB/
```

## 应用侧计时

`run_om.py`的计时只包围`acl.mdl.execute`同步调用。三轮使用同一模型、输入、
warmup和loops；表中P95按排序后最近秩读取。结果如下：

| 轮次 | mean | median | p95 | min | max |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 13.278ms | 13.078ms | 13.173ms | 13.008ms | 32.277ms |
| 2 | 13.093ms | 13.085ms | 13.163ms | 12.994ms | 13.255ms |
| 3 | 13.114ms | 13.099ms | 13.205ms | 13.042ms | 13.306ms |

三轮median范围为13.078–13.099ms，p95范围为13.163–13.205ms。第一轮出现一次
约32.277ms的离群迭代；后续两轮未复现。离群值必须保留在原始报告中，不能用
最小值或删除坏点后的数值替代完整分布。

## 设备迭代时间

从三轮`step_trace`分别读取110次设备迭代。去掉前10次预热后，剩余100次统计如下：

| 轮次 | mean | median | p95 | min | max |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 13.168ms | 12.974ms | 13.048ms | 12.914ms | 32.163ms |
| 2 | 12.985ms | 12.984ms | 13.038ms | 12.905ms | 13.105ms |
| 3 | 13.003ms | 12.995ms | 13.072ms | 12.941ms | 13.127ms |

三轮设备迭代median范围为12.974–12.995ms，p95范围为13.038–13.072ms。
应用侧同步调用和设备迭代时间接近，说明在该单线程、数据常驻、无前后处理的
测试协议下，主要可见时间来自模型执行；这不能外推到带摄像头解码和Python
后处理的完整业务。

## 算子热点

`op_statistic_20261128220359.csv`按累计设备时间统计：

| 算子 | Core类型 | 调用次数 | 累计时间 | 平均时间 | 占比 |
| --- | --- | ---: | ---: | ---: | ---: |
| `Conv2D` | AI Core | 5830 | 1296.705ms | 0.222ms | 91.599% |
| `MatMulV2` | AI Core | 110 | 68.084ms | 0.619ms | 4.809% |
| `TransData` | AI Vector Core | 220 | 19.480ms | 0.089ms | 1.376% |
| `MaxPoolV3` | AI Vector Core | 110 | 15.867ms | 0.144ms | 1.121% |
| `Cast` | AI Vector Core | 220 | 11.684ms | 0.053ms | 0.825% |
| `ReduceMeanD` | AI Vector Core | 110 | 3.478ms | 0.032ms | 0.246% |
| `Flatten` | AI Vector Core | 110 | 0.338ms | 0.003ms | 0.024% |

表中累计时间对应110次执行。另外两轮中，`Conv2D`占比为91.612%和91.610%，
`MatMulV2`占比为4.793%和4.801%，热点排序稳定。`Conv2D`是绝对热点，因此后续
优化应先检查卷积融合、输入布局、精度模式和卷积算子实现，而不是从占比不足1%
的分类后处理开始。

`fusion_op`显示多个BatchNormalization、Conv和Relu融合为卷积融合算子。该证据
说明离线模型已经发生图融合，但融合是否达到最优仍需结合不同ATC参数和版本对比。

## 结果边界

- `observed-pass`：ONNX下载与哈希、ATC转换、OM生成、OM加载、单输入推理、
  4000字节输出、1000个有限float32、`msprof`采集/导出/查询、热点统计。
- `observed-fail`：裸shell执行ATC时AOE Python子进程缺少NumPy；激活`ascend`
  环境后修复。
- `untested`：ONNX与OM数值一致性、ImageNet准确率、连续重复实验的方差、
  摄像头端到端时延、20T结果。
- `unknown`：固件版本和长期热稳定性能。

`Health: Alarm`是板端已知状态，但本次没有出现ATC非零退出、OM缺失、ACL初始化
失败或推理失败。性能结论只属于当前的8T板卡、CANN 8.0.0、ResNet50 FP16、
batch 1、固定输入和上述执行协议。
