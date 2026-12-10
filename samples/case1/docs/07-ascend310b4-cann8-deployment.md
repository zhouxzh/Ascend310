# 智能考勤机在 Ascend 310B4 上部署

以下命令用于已激活 `ascend`（Python 3.9.25）和 CANN 的开发板，在含有 `app.py`、`models/` 和 `frontend/dist/` 的样例部署目录执行。实测环境为 Ascend 310B4（8T）、CANN 8.0.0、驱动 25.2.0。文件名缩写为 `cann8.0`，其他板型、CANN 或驱动组合需独立验收。

两条模型准备路径任选其一。归档文件名保留版型；安装时使用程序固定的两个文件名。

## 使用 ATC 转换 ONNX

先按[模型合同](01-model-contract.md#从-hugging-face-下载-onnx)准备并校验两个 ONNX。下列命令在板端任务工作目录执行，`case_root` 是部署目录。ATC 的 `--output` 不带 `.om`，命令失败时查看对应日志。

```bash
set -e
case_root="$PWD"
workdir=/home/HwHiAiUser/Documents/Ascend310/workspaces/case1/cann8-conversion
test "$(realpath -m "$workdir")" = "$workdir"
mkdir -p "$workdir"
cd "$workdir"
tag=ascend310b4-8t-cann8.0
atc --model="$case_root/models/det_500m.onnx" --framework=5 \
  --soc_version=Ascend310B4 --input_shape=input.1:1,3,640,640 \
  --output="face_detection_$tag" > atc-detection.log 2>&1
atc --model="$case_root/models/w600k_mbf.onnx" --framework=5 \
  --soc_version=Ascend310B4 --input_shape=input.1:1,3,112,112 \
  --output="face_recognition_$tag" > atc-recognition.log 2>&1
test -s "face_detection_$tag.om"
test -s "face_recognition_$tag.om"
sha256sum "face_detection_$tag.om" "face_recognition_$tag.om"
```

## 下载预编译 OM

此节记录受控实验内网的 OM 复用方式。公开部署按[模型下载与转换指南](08-onnx-to-om.md)取得 ONNX 并在目标板转换。若在受控网络内已有经设备验收的 OM，可从有权访问的固定版本取得两个带版本的文件及其 SHA-256。预训练权重的再分发须获授权，参见 [InsightFace 上游条款](https://github.com/deepinsight/insightface/blob/master/python-package/insightface/gui/core/licensing.py)。

在样例部署目录执行，先设置 `om_base`、`detection_sha256` 和 `recognition_sha256`。核验失败则停止，重新取得文件及其对应摘要。

```bash
set -e
case_root="$PWD"
: "${om_base:?请设置固定版本的 OM 下载地址}"
: "${detection_sha256:?请设置检测 OM 的 SHA-256}"
: "${recognition_sha256:?请设置特征 OM 的 SHA-256}"
workdir=/home/HwHiAiUser/Documents/Ascend310/workspaces/case1/cann8-om-download
test "$(realpath -m "$workdir")" = "$workdir"
mkdir -p "$workdir"
cd "$workdir"
tag=ascend310b4-8t-cann8.0
det="face_detection_$tag.om"
rec="face_recognition_$tag.om"
curl -fLsS "$om_base/$det" -o "$det.part"
curl -fLsS "$om_base/$rec" -o "$rec.part"
printf '%s  %s\n' "$detection_sha256" "$det.part" "$recognition_sha256" "$rec.part" |
  sha256sum -c -
mv "$det.part" "$det"
mv "$rec.part" "$rec"
```

## 安装模型和启动

以下命令接续任一模型准备路径，在同一 shell 中执行。安装前先停止已确认使用该部署目录的旧服务。

```bash
set -e
install -m 0644 "face_detection_$tag.om" "$case_root/models/face_detection.om"
install -m 0644 "face_recognition_$tag.om" "$case_root/models/face_recognition.om"
cd "$case_root"
CASE1_CAMERA_INDEX=0 python app.py --host 127.0.0.1 --port 5000
```

在另一终端检查 `curl -fsS http://127.0.0.1:5000/api/health`。预期 `status=ok`、`ready=true`、`camera_ready=true`。同时确认页面能打开且 `/video_feed` 有数据。摄像头索引按板端实际节点设置。需要从受控局域网访问时，可显式更改监听地址。

## 已验收的转换产物

以下是2026-12-09由310B4 / 8T板使用CANN 8.0.0生成，并在同板通过PyACL推理的产物。检测器输入为 `1×3×640×640`，特征提取器输入为 `1×3×112×112`，输出为512维向量。

| OM归档文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `face_detection_ascend310b4-8t-cann8.0.om` | 2781674 | `735c629cfba911b748c84cd2e705b925442e073cd74ded3f1095a8978422e67c` |
| `face_recognition_ascend310b4-8t-cann8.0.om` | 8356953 | `fdc70468b4d46951f162f1b87840f0a16b1ed10a4d1e5803f28315b874a18ba4` |

2026-12-10使用上述OM重新验收。USB摄像头对应 `/dev/video2`。使用 `CASE1_CAMERA_INDEX=2` 启动后，健康接口为 `ok`，MJPEG返回HTTP 200并读到视频数据。对应推理计时见[板端推理耗时](09-om-inference-performance.md)。
