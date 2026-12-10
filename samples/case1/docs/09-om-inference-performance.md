# 智能考勤机的板端推理耗时

2026-12-10使用三套已验收的OM分别测量。代码基线为 `9b12c3ddeafcc873e9fb1e37964b09a42a99d2bf` 的运行时，Python 3.9.25，设备0，批量大小为1，OpenCV、OpenMP与OpenBLAS均配置为单线程。计时脚本在独立进程中运行，自身不读摄像头或发送HTTP请求。每项预热30次，再测3轮，每轮100次，P50与P95按各项300个样本计算。

## 复测命令

在目标板的 `samples/case1` 根目录执行，先将匹配当前软硬件组合的两个OM安装到 `models/`。报告写到板端任务目录。

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
task=/home/HwHiAiUser/Documents/Ascend310/workspaces/case1/benchmark-20261210
test "$(realpath -m "$task")" = "$task" || exit 1
mkdir -p "$task"
npu-smi info > "$task/system-status.txt"
python scripts/benchmark_om.py --warmup 30 --samples 100 --repeats 3 \
  --output "$task/latency.json"
```

## 测量结果

输入为固定灰度的640×480 BGR图像和112×112 BGR裁剪图，整张视为合成输入。ACL项计时覆盖主机到设备复制、同步执行、设备到主机复制；程序项还覆盖缩放、归一化、检测解码或向量检查。两项不含模型加载。纯色图不触发有效人脸候选的NMS。

| 板型 / CANN / 驱动 | 检测ACL P50 / P95（ms） | 特征ACL P50 / P95（ms） | 检测调用 P50 / P95（ms） | 特征调用 P50 / P95（ms） |
| --- | ---: | ---: | ---: | ---: |
| 310B4 / 8T / 7.0.0 / 23.0.0 | 14.096 / 14.409 | 1.816 / 1.864 | 28.261 / 28.923 | 2.069 / 2.108 |
| 310B4 / 8T / 8.0.0 / 25.2.0 | 21.950 / 22.275 | 2.914 / 2.965 | 35.925 / 36.666 | 3.174 / 3.228 |
| 310B1 / 20T / 8.0.0 / 25.2.0（空闲复测） | 23.324 / 23.621 | 2.266 / 2.427 | 39.924 / 40.530 | 2.696 / 2.912 |

各板原始采样与实际模型SHA-256保存在各自板端 `workspaces/case1/benchmark-20261210/latency.json`。8T/CANN 8.0沿用板端已核验的预编译OM，另两套来自[板端转换记录](08-onnx-to-om.md)。两块8T板测量时服务进程仍在监听，未接入摄像头。各结果仅描述各自实测环境，未隔离驱动、动态频率、温度或服务进程的影响。本轮没有测量摄像头帧率、HTTP延迟或真人识别准确率。

## 20T板的空闲复测

首次测量前，端口已停止监听，但考勤进程仍占用摄像头，NPU快照显示10% AICore占用。首次检测程序调用为45.059 / 57.350 ms（P50 / P95），检测ACL调用为26.578 / 37.618 ms。复测前确认该考勤进程已退出、摄像头已释放、AICore占用为0%，NPU温度为68 °C。使用相同OM和测试参数重新运行后，检测程序调用的三轮中位数为39.93、39.93、39.91 ms。复测报告为 `latency-idle-retest.json`，复测前后的设备快照分别为 `system-status-idle-retest.txt` 和 `system-status-after-idle-retest.txt`，均保存在上述板端任务目录。

## 使用 msprof 定位检测耗时

在三套板端环境中，用相同的 `1×3×640×640` 固定输入张量对各自的检测 OM 串行调用24次。采集前 AICore 占用均为0%。采集选项为 `msprof --ascendcl=on --runtime-api=on --model-execution=on --task-time=on`，设备迭代中位数来自 `step_trace` CSV。

| 板型 | CANN | 设备迭代中位数（ms） | `aclmdlExecute` 均值（ms） | 每次推理的 `aclrtMemcpy` 累计均值（ms） |
| --- | --- | ---: | ---: | ---: |
| 310B4 / 8T | 7.0.0 | 7.065 | 9.476 | 1.939 |
| 310B4 / 8T | 8.0.0 | 15.340 | 17.582 | 2.139 |
| 310B1 / 20T | 8.0.0 | 9.314 | 11.451 | 3.816 |

每次推理包含10次复制调用。CANN 8.0的API耗时来自 `api_statistic` CSV。CANN 7.0的该CSV中两项API各只导出1条，因此从同一次采集的 `host/sqlite/api_event.db` 中读取全部24次 `aclmdlExecute` 和240次 `aclrtMemcpy`，按 `host/info.json` 记录的约48 MHz时钟将 `end-start` 换算为毫秒，再将各项总耗时除以24。完整报告在CANN 7.0板的 `profile-retry/` 子目录，采集前记录的设备健康状态为 `Alarm`。

设备迭代中位数与API均值不能直接相加。采集输入已完成预处理，未计入缩放、归一化或解码。采集开启了性能追踪，结果用于定位设备执行和数据复制的耗时。板端原始证据保存在各自的 `workspaces/case1/msprof-detection-20261210/`，目录中也记录了模型SHA-256和采集前设备状态。
