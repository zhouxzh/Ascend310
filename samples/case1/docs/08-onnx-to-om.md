# 智能考勤机模型下载与转换

公开教程使用可下载的 ONNX，在目标开发板上调用 ATC 生成 OM。模型为 SCRFD-500MF 人脸检测器和 MBF@WebFace600K 人脸特征提取器，来自 InsightFace 的 `buffalo_s` 模型包。两份 ONNX 的固定版本、下载命令和 SHA-256 见[模型合同](01-model-contract.md#从-hugging-face-下载-onnx)。上游预训练权重适用于非商业研究；公开再分发转换权重需要授权。参见 [InsightFace 许可说明](https://github.com/deepinsight/insightface#license)。

## 选择目标板型

在目标板上运行 `npu-smi info`，查看 SoC 型号，再核对本机安装的 CANN 和驱动。板型或软件版本不同，应重新转换并独立验证。

| NPU 与算力 | CANN Toolkit | NPU 驱动 | ATC 的 `--soc_version` | 归档后缀 |
| --- | --- | --- | --- | --- |
| Ascend 310B4 / 8T | 7.0.0 | 23.0.0 | `Ascend310B4` | `ascend310b4-8t-cann7.0` |
| Ascend 310B4 / 8T | 8.0.0 | 25.2.0 | `Ascend310B4` | `ascend310b4-8t-cann8.0` |
| Ascend 310B1 / 20T | 8.0.0 | 25.2.0 | `Ascend310B1` | `ascend310b1-20t-cann8.0` |

## 在开发板转换

先进入包含 `app.py` 的样例部署目录，并把校验过的 ONNX 放进该目录的 `models/`。下例默认使用 8T / CANN 7.0。使用其他组合时，将 `soc` 和 `tag` 改成表中对应值。任务目录须为当前登录用户在项目 `workspaces/case1/` 下的独立目录。

```bash
set -e
case_root="$PWD"
test -f "$case_root/app.py"
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh

soc=Ascend310B4
tag=ascend310b4-8t-cann7.0
task="/home/HwHiAiUser/Documents/Ascend310/workspaces/case1/convert-$tag"
test "$(realpath -m "$task")" = "$task"
mkdir -p "$task"
cd "$task"
npu-smi info > system-status.txt

# 7.4 GiB 内存的 8T 板使用较少的编译并发。
if [ "$soc" = Ascend310B4 ]; then
  export TE_PARALLEL_COMPILER=1 MAX_COMPILE_CORE_NUMBER=2
fi
atc --model="$case_root/models/det_500m.onnx" --framework=5 \
  --soc_version="$soc" --input_shape=input.1:1,3,640,640 \
  --output="face_detection_$tag" > atc-detection.log 2>&1
atc --model="$case_root/models/w600k_mbf.onnx" --framework=5 \
  --soc_version="$soc" --input_shape=input.1:1,3,112,112 \
  --output="face_recognition_$tag" > atc-recognition.log 2>&1
test -s "face_detection_$tag.om"
test -s "face_recognition_$tag.om"
sha256sum "face_detection_$tag.om" "face_recognition_$tag.om"
```

ATC 自动追加 `.om`。检测模型输入为 `1×3×640×640`，特征模型输入为 `1×3×112×112`。任一转换失败时先查看对应 ATC 日志，两个文件均生成后再安装。

## 安装并验证

保留带板型和版本的归档文件。程序固定从 `models/` 读取 `face_detection.om` 和 `face_recognition.om`。在同一 shell 中接续执行；如果旧服务在运行，先核实其 PID 并停止，再安装新模型。

```bash
install -m 0644 "face_detection_$tag.om" "$case_root/models/face_detection.om"
install -m 0644 "face_recognition_$tag.om" "$case_root/models/face_recognition.om"
cd "$case_root"
v4l2-ctl --list-devices
CASE1_CAMERA_INDEX=0 python app.py --host 127.0.0.1 --port 5000
```

按 `v4l2-ctl` 的输出设置实际 USB 摄像头索引。在另一终端访问 `/api/health` 检查 `ready` 和 `camera_ready`，并确认首页可打开。模型就绪后还应通过 PyACL 对合成输入做一次检测和特征提取；摄像头验收则要求 `/video_feed` 实际输出视频数据。若未接摄像头，模型可就绪，摄像头状态会为未就绪。

已经验证的板端 OM 可在相同配置上从本地受控归档复用，核对 SHA-256 后按相同方式安装。

## 板端验收与归档摘要

本轮测试日期为 2026-12-10。源码为提交 `9b12c3ddeafcc873e9fb1e37964b09a42a99d2bf` 的离线包，两个板端 `ascend` 环境均使用 Python 3.9.25。两块板分别从固定版本镜像下载了两个 ONNX，下载文件与转换输入逐字节一致。各板在自己的 `workspaces/case1/face-attendance-20261210/` 保留转换日志、设备快照、ACL 烟测和服务日志。

| 归档文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `face_detection_ascend310b4-8t-cann7.0.om` | 2825331 | `1485510c1ca28c8b4c7ceaa8815e6d159b4a91c446bf4a7b0a0d4d4cd7ac5194` |
| `face_recognition_ascend310b4-8t-cann7.0.om` | 8349058 | `2add903c20e348e0628666f0cfc986af377a261a07ab47d1a6c9cc7d1bc6b5d6` |
| `face_detection_ascend310b1-20t-cann8.0.om` | 2781673 | `eb57a59cdf1244fe3144c25f04fea097add32971fd4ac02a362e2e1872484fbc` |
| `face_recognition_ascend310b1-20t-cann8.0.om` | 8357025 | `ee017ef73a6fab87fd6a6bc66308c1211f68084e372e189d21fddbcfe2e98b21` |

| 板端 | ATC、ACL 与合成图推理 | 首页与模型健康 | 摄像头 |
| --- | --- | --- | --- |
| 8T / CANN 7.0 | `observed-pass`，纯色图产生 0 个检测框和 512 维有限数值特征 | HTTP 200，`ready=true` | `blocked`，无视频设备节点，`camera_ready=false`，MJPEG 返回 503 |
| 20T / CANN 8.0 | `observed-pass`，纯色图产生 0 个检测框和 512 维有限数值特征 | HTTP 200，`ready=true` | `blocked`，无视频设备节点，`camera_ready=false`，MJPEG 返回 503 |

四份归档的本地 SHA-256 与板端转换产物一致。摄像头复测条件见[排障台账](04-troubleshooting.md)。本轮未测识别准确率和性能。

随后将同一只USB摄像头分别接到两块板的 `/dev/video0`。两块板各读取3帧，重启考勤服务后 `camera_ready=true`，MJPEG返回HTTP 200并收到视频数据。20T板在接入摄像头后也重新通过了两份OM的纯色图推理。摄像头接入后的结果按板分别记录，和无设备时的结果对应。另一次独立的推理计时见[板端推理耗时](09-om-inference-performance.md)。
