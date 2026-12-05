# ACE1 NanoDet双板转换与烟雾验证

本记录回答“ACE1训练的多个NanoDet模型能否使用”。结论必须按训练离线指标、ATC转换、ACL执行、数值一致性、单图后处理和真实任务质量分开解读。模型、ONNX、OM、原始ACL输出和完整日志均留在受控设备目录，不进入Git。

## 资产范围与来源边界

本次运行按操作者明确要求使用本地`offline-bundle`。来源是ACE1训练产物同步包，其中的16个NanoDet LetterBox ONNX均在控制器上重新核对字节数与SHA-256后才传入板端工作目录。它不是从GitHub或Hugging Face重新下载的公开复现证据。

| 分类 | 数量 | 输入合同 | 输出合同 |
| --- | ---: | --- | --- |
| NanoDet legacy | 11 | `data:float32[1,3,S,S]`，S为320、416或512 | `[1,2100/3549/5376,33/45]` |
| NanoDet Plus | 5 | `data:float32[1,3,S,S]`，S为320、416或640 | `[1,2125/3598/8500,33]` |

本次实测输入由固定人工标记左掌图在控制器转换得到：BGR线性LetterBox、NanoDet BGR均值/标准差、NCHW `float32`。原始人像没有传到板端；板端仅接收派生张量和ONNX golden NPZ。

## 双板环境与转换协议

| 证据集 | 目标板 | CANN | Python环境 | ATC设置 |
| --- | --- | --- | --- | --- |
| 20T | Ascend310B1 / 20T | 8.0.0 | `ascend`，Python 3.9.25，`PYTHONNOUSERSITE=1` | `--framework=5 --input_format=NCHW --input_shape=data:1,3,S,S --soc_version=Ascend310B1 --precision_mode=allow_mix_precision` |
| 8T | Ascend310B4 / 8T | 8.0.0 | `ascend`，Python 3.9.25，`PYTHONNOUSERSITE=1` | 同上，`--soc_version=Ascend310B4` |

两板运行时`npu-smi`均显示`Health: Alarm`；该字段是设备诊断线索，不能单独替代转换、加载或数值结论。本次两板仍对16个经过哈希核验的ONNX完成`16/16` ATC成功。8T首轮长批次在Transformer 320编译时中断并出现LPM内核记录；已生成10个OM均哈希完整。隔离重试Transformer 320成功，随后通过11个已验证OM复用和5个缺失项转换完成完整16项矩阵。该恢复过程仅在板端工作目录写入，不修改工作台生产资产或检测器菜单。

## ACL与单图烟雾结论

每个ATC成功的OM均独立执行：`acl.init → set_device → context → load → H2D → execute → sync → D2H → unload → finalize`。每项使用1次warmup、1次计时循环、1次重复；时间仅覆盖H2D、执行、同步和D2H，不能视作稳定性能基准。

两套证据集的汇总相同：

| 证据层 | 20T | 8T | 解释 |
| --- | ---: | ---: | --- |
| ATC成功 | 16/16 | 16/16 | 仅证明给定图可生成OM |
| ACL加载、执行、清理成功 | 16/16 | 16/16 | 输出形状、dtype均符合ONNX合同，所有输出有限 |
| ONNX数值容差通过 | 0/16 | 0/16 | 比较门为`rtol=0.03, atol=0.06`；不能授予数值通过结论 |
| 单图通用DFL解码产生阈值候选 | 15/16 | 15/16 | `legacy-g-416`在阈值`0.35`下无候选；不是标注集准确率 |

单图后处理仅支持本次已观察合同：legacy使用三层`8/16/32`步长，Plus使用四层`8/16/32/64`步长；`33`通道使用8-bin DFL，`45`通道使用11-bin DFL。框的几何参照是同图PicoDet-M416框，不是人工标注真值。因此“有候选”只证明该合同可以离线解码，不能替代mAP、召回率、误检率或C922验收。

## 逐模型摘要

`ACE1 mAP`是训练同步清单中的原始离线测试值，不是本次310B评测。`最大误差`为ONNX golden与OM输出逐元素最大绝对差，两个板卡观察到相同值。`20T/8T p50`均为单次烟雾测量，不能用于模型性能排名。

| 模型 | 输入→输出 | ACE1 mAP50:95 | 最大误差 | 20T p50 ms | 8T p50 ms | 单图阈值候选 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| legacy-efficientlite0-320 | 320→2100×33 | 0.63725 | 1.89244 | 9.95 | 11.67 | 有 |
| legacy-efficientlite1-416 | 416→3549×45 | 0.65514 | 3.55185 | 24.84 | 25.79 | 有 |
| legacy-efficientlite2-512 | 512→5376×45 | 0.65791 | 1.64309 | 43.30 | 45.56 | 有 |
| legacy-g-416 | 416→3549×45 | 0.64969 | 3.22837 | 8.71 | 11.58 | 无 |
| legacy-m-320 | 320→2100×33 | 0.65419 | 2.35301 | 5.82 | 8.00 | 有 |
| legacy-m-416 | 416→3549×33 | 0.63917 | 2.04631 | 11.29 | 16.49 | 有 |
| legacy-m05-320 | 320→2100×33 | 0.63515 | 2.43949 | 3.91 | 6.21 | 有 |
| legacy-m15-320 | 320→2100×33 | 0.63437 | 2.24296 | 7.50 | 10.99 | 有 |
| legacy-m15-416 | 416→3549×33 | 0.65096 | 2.29913 | 14.27 | 23.22 | 有 |
| legacy-repvgg-a0-416 | 416→3549×45 | 0.65696 | 1.97985 | 12.47 | 19.67 | 有 |
| legacy-transformer-320 | 320→2100×33 | 0.62641 | 2.67758 | 6.94 | 11.26 | 有 |
| plus-convnext-nano-640 | 640→8500×33 | 0.66431 | 7.22880 | 233.55 | 236.85 | 有 |
| plus-m-320 | 320→2125×33 | 0.64667 | 5.07733 | 6.34 | 8.57 | 有 |
| plus-m-416 | 416→3598×33 | 0.65691 | 2.61134 | 11.51 | 17.67 | 有 |
| plus-m15-320 | 320→2125×33 | 0.64707 | 4.95444 | 8.11 | 11.92 | 有 |
| plus-m15-416 | 416→3598×33 | 0.65927 | 2.96463 | 14.77 | 24.53 | 有 |

## 当前工作台能否直接使用

不能把这16项直接加入工作台下拉菜单，原因有三层：

- 所有16项未通过当前ONNX数值容差门；ATC和ACL执行成功不等于数值通过。
- 当前工作台NanoDet运行时只登记`[1,2125,33]`的单类别Plus-M320合同。上表其余15项需要模型专属的stride、DFL bin数和输出锚点配置，不能复用该解码器。
- 本次只验证单张固定左掌图的派生张量，没有独立标注集上的310B mAP，也没有C922真实流的误检、漏检和时延验收。

因此当前在线菜单仍只保留已登记的`nanodet-plus-m-320-palm`人工测试项，默认检测器仍是PicoDet-M416。本记录中的ACE1模型保留为离线候选；后续要引入任何一个模型，必须先修复数值差异、注册其专属输入/输出与解码合同，再以独立标注集和C922完成任务质量验收。

## 板端证据位置

原始报告均位于板端受控工作目录，不进入Git：

```text
/home/HwHiAiUser/Documents/Ascend310/workspaces/case4/
nanodet-ace1-offline-bundle-20261130/
├── reports/20t/atc-summary.json
├── reports/20t/acl-real-image/acl-summary.json
├── reports/20t/decode-real-image-v2/decode-summary.json
├── reports/8t-resume-final/atc-summary.json
├── reports/8t-resume-final/acl-real-image/acl-summary.json
└── reports/8t-resume-final/decode-real-image-v2/decode-summary.json
```

本次离线包、ONNX、OM、NPZ、原始输出和ATC日志均不随源码发行。问题状态、8T恢复过程和数值门失败在[测试问题记录](05-troubleshooting.md)中维护。

操作者要求同步本轮双板OM后，32个OM已保存在板端外部资产目录并采用`<model-id>_<8t|20t>_cann8.0_mixed_fp16.om`名称。每个文件的字节数、SHA-256、实际ATC模式`allow_mix_precision`、输入输出合同、ACL数值状态与解码状态均登记在轻量清单中。这些文件仍为离线候选；本地存在OM不等于已登记任务适配器、文件校验或当前SoC/CANN合同通过。
