---
name: ascend310b-msprof
description: 在 Ascend 310B1/310B4 板端使用 CANN msprof 采集 OM 推理的设备迭代、算子、ACL API 和数据复制耗时。适用于解释 NPU 推理瓶颈、定位单张延迟异常，以及复核已有 profiling 报告。
---

# 昇腾310B推理性能分析

## 采集前核对

- 使用 `ascend_probe` 核对 SoC、算力档位、CANN、驱动、`ascend` 环境和 Python ABI。没有插件工具时，用已授权的 SSH 做同样的板端检查。
- 检查 `npu-smi info`、相关进程和摄像头占用。服务端口消失后仍要核实进程已退出。无法隔离其他负载时，记录并发条件。已知 `Health: Alarm` 本身不阻塞采集。
- 在板端激活 `ascend`，确认 `PYTHONNOUSERSITE=1`，加载板端 CANN，再查看 `msprof --help`。仅使用当前版本提供的开关。记录 OM 字节数、SHA-256、目标 SoC、输入尺寸、批量、预热和推理次数。

## 启动短时采集

优先使用只执行一个模型的可重复脚本，输入用固定合成数据。先在未开启采集时跑一次推理，验证实际输出。选择一个明确的任务目录，原始证据留在板端 `/home/HwHiAiUser/Documents/Ascend310/workspaces/<案例>/<任务>/`。使用 `ascend_board_run` 时先用 `dryRun: true` 检查绝对 cwd 和命令，再按已授权任务设置 `allowStateChange: true`。工具的默认 `environment: ascend` 会激活环境。

下例适用于本机帮助确认支持这些参数的 CANN 8.0。以样例要求的目录为 cwd，将 `task` 和 `entry` 换成已经核实的板端绝对路径。`msprof` 启动的是待测应用。给采集设置超时，初次采集使用约20次推理。

```bash
set -e
test -n "$CONDA_PREFIX"
test "${CONDA_DEFAULT_ENV:-}" = ascend
export PYTHONNOUSERSITE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
task=/home/HwHiAiUser/Documents/Ascend310/workspaces/case1/msprof-smoke
entry="$task/profile_detection.py"
test "$(realpath -m "$task")" = "$task"
test -r "$entry"
npu-smi info > "$task/system-status.txt"
timeout 120 msprof --output="$task/profile" \
  --ascendcl=on --runtime-api=on --model-execution=on --task-time=on \
  --application="$CONDA_PREFIX/bin/python $entry" > "$task/msprof.log" 2>&1
```

核对应用退出码、报告中的设备和模型ID、迭代次数是否符合输入协议，以及 `mindstudio_profiler_output` 中是否有可解析的数据。若版本没有自动导出，先查 `msprof --help`，支持时执行 `msprof --export=on --output=<实际PROF目录>`。空目录、只有主机数据或记录数异常时保留日志并标明缺失项，不能据此给出设备侧结论。

## 按测量范围解读

- `step_trace*.csv` 的 `Iteration Time(us)` 按同一设备和模型ID取样，报告迭代数与中位数，微秒除以1000得毫秒。
- `api_statistic*.csv` 分层统计。读取 ACL 层的 `aclmdlExecute` 和 `aclrtMemcpy`。只有确认该复制统计只包含待测调用时，才用复制总耗时除以模型迭代数；同时记录每次迭代的复制调用数。运行时与 ACL 的嵌套计时不可累加。
- `op_statistic*.csv` 用于定位累计耗时较高的算子类型，例如 Conv2D、TransData 和 Cast。累计算子时间不直接等于应用墙钟时间。
- 用无采集的程序计时报告应用延迟。将程序 P50/P95 与追踪的设备时间分列；预处理、复制、同步和解码的口径各自标明。8T和20T分别记录模型及负载，不能仅凭标称算力解释延迟。

交付时附板型、CANN和驱动、模型摘要、输入协议、命令、设备利用率、日志与 CSV 路径，以及具体通过或缺失的项目。单次短采集不用于宣称识别精度或长期性能。
