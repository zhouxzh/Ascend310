# ResNet50 OM推理与msprof性能采集

本样例配套[第2章](../../../src/book/chapter2.md)的`msprof`小节，用ResNet50演示：

1. 从固定公开地址获取ONNX并核验内容；
2. 在Ascend310B4板端用ATC生成batch=1的FP16 OM；
3. 用最小PyACL程序加载OM并重复执行；
4. 用`msprof`包裹整个推理进程，生成原始性能数据；
5. 同时保存不含初始化阶段的PyACL同步执行耗时，作为快速烟测摘要。

详细步骤与最近一次8T板端证据见[msprof采集与结果判读](../docs/03-msprof-profiling.md)。

## 目录

```text
msprof_resnet50/
├── data/                         # 确定性输入，BIN不入Git
├── model/                        # 外部ONNX与OM，不入Git
├── reports/                      # ATC日志、OM、profile和摘要，不入Git
├── scripts/
│   ├── prepare_input.py          # 生成固定种子输入
│   ├── convert_model.sh          # 板端ATC转换
│   ├── run_om.py                 # PyACL推理与执行区间计时
│   └── run_msprof.sh             # msprof采集封装
└── tests/test_script_contracts.py
```

## 环境

仅支持已在`ascend_probe`中确认的Ascend310B1/310B4开发板。

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh

python --version
command -v atc
command -v msprof
python -c "import acl; print(acl.__file__)"
```

本样例要求`ascend`环境能导入`acl`、NumPy和ONNX。`msprof`由CANN Toolkit提供，不需要通过pip安装。

## 模型来源

本样例使用公开ResNet50 ONNX：

```text
URL: https://obs-9be7.obs.cn-east-2.myhuaweicloud.com/003_Atc_Models/resnet50/resnet50.onnx
SHA-256: 37adc584540de00d47e406e6ab4c1d01b826160d48aa6f7aed484310f6fc1b15
bytes: 102470393
input: actual_input_1
ONNX input shape: (16, 3, 224, 224)
ONNX output: output1, float32
```

下载后先核验SHA-256。模型和OM属于外部资产或生成物，不提交到Git。

## 1. 生成确定性输入

```bash
cd samples/chapter2/msprof_resnet50
python scripts/prepare_input.py \
  --output data/resnet50_input_1x3x224x224.bin
```

预期：

```text
shape: (1, 3, 224, 224)
dtype: float32
bytes: 602112
sha256: b6fe0af632fdfdc53e601e2c5f3e02eec390cc710223b34156589a6986276e61
```

输入是固定种子的随机数据，只用于运行与性能烟测，不代表ImageNet分类准确率。

## 2. 在板端转换成OM

```bash
SOC_VERSION=Ascend310B4 \
bash scripts/convert_model.sh \
  /path/to/resnet50.onnx \
  reports/build/resnet50_bs1
```

脚本显式使用：

```text
--framework=5
--input_format=NCHW
--input_shape=actual_input_1:1,3,224,224
--precision_mode=force_fp16
--soc_version=${SOC_VERSION}
```

ATC日志和OM摘要分别写入`reports/build/resnet50_bs1.atc.log`与
`reports/build/resnet50_bs1.om.sha256`。转换成功只证明离线模型工件生成，
不证明数值一致或任务精度。

## 3. 先做一次PyACL推理烟测

```bash
python -B scripts/run_om.py \
  --model reports/build/resnet50_bs1.om \
  --input data/resnet50_input_1x3x224x224.bin \
  --output reports/smoke/resnet50_output_0.bin \
  --summary reports/smoke/run_summary.json \
  --warmup 5 \
  --loops 20
```

`run_om.py`只接收单输入模型。它在循环前完成模型加载、H2D、Dataset创建等操作，
只对`acl.mdl.execute`同步调用区间计时。这个摘要用于检查数据链路，不替代
`msprof`的算子级时间线。

## 4. 使用msprof采集

```bash
bash scripts/run_msprof.sh \
  reports/build/resnet50_bs1.om \
  data/resnet50_input_1x3x224x224.bin \
  reports/msprof_run \
  10 \
  100
```

脚本执行：

```bash
msprof --output=reports/msprof_run/profile \
  python -B scripts/run_om.py \
  --model reports/build/resnet50_bs1.om \
  --input data/resnet50_input_1x3x224x224.bin \
  --output reports/msprof_run/output/resnet50_output_0.bin \
  --summary reports/msprof_run/artifact/run_summary.json \
  --warmup 10 \
  --loops 100
```

输出：

```text
reports/msprof_run/
├── artifact/run_summary.json     # PyACL执行区间摘要
├── output/resnet50_output_0.bin  # 原始输出
└── profile/
    └── PROF_xxx/                 # msprof原始及可导出的性能数据
```

## 结果判读

- `run_summary.json`中的`execute_ms`是应用侧同步执行区间，包含PyACL调用和等待。
- `NPU_compute_time`是设备计算区间；`H2D`、`D2H`必须单独查看，不能与设备计算时间混用。
- `throughput=1000×batchsize/NPU_compute_time.mean`，batchsize必须与转换合同一致。
- P95、模型哈希、输入哈希、CANN/驱动版本和运行时间必须一起记录。
- 310B RC场景可能不能在设备上直接解析或导出`PROF_XXX`；此时保留原始目录，
  在安装Toolkit的Linux环境执行`msprof --export=on --output=<PROF目录>`。

## 验证边界

本样例的`observed-pass`只覆盖实际执行过的门。ATC转换、OM加载、推理调用、
`msprof`采集和数值有限性分别记录，不能互相替代。任务精度、完整时间线和
性能排名属于另外的证据门。

板端最近一次验证结果见[msprof采集与结果判读](../docs/03-msprof-profiling.md)。
