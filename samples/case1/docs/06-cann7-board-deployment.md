# Ascend 310B4 与 CANN 7.0.0 部署

本文记录案例 1 在 Ascend 310B4（8T）上的离线部署。板端使用 CANN Toolkit 7.0.0（`V100R001C15SPC003B226`）、驱动 23.0.0（`V100R001C15SPC002B224`）和用户级 conda 环境 `ascend`（Python 3.9.25，aarch64）。其他 CANN 版本和 20T 板应重新转换并独立验收。

## 源码、前端与模型

源码来自 [Ascend310 固定提交](https://github.com/zhouxzh/Ascend310/tree/9b12c3ddeafcc873e9fb1e37964b09a42a99d2bf/samples/case1)。控制机以该提交导出 `samples/case1`，在样例的 `frontend/` 运行 `npm test` 和 `npm run build`，单独收集 `dist/`。本次板端访问 GitHub 和 Hugging Face 超时，使用 `offline-bundle`，部署证据仅适用于本次离线环境。

两个 ONNX 与本地 `buffalo_s.zip` 内同名文件逐字节一致。样例准备脚本指向 [InsightFace v0.7 发布页](https://github.com/deepinsight/insightface/releases/tag/v0.7)。本次未与上游原始发布文件独立比对，模型的 Hugging Face revision、来源认证和许可证未核验。公开发布应先从固定 revision 获取模型并记录授权和摘要。

| ATC 输入 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `det_500m.onnx` | 2524817 | `5e4447f50245bbd7966bd6c0fa52938c61474a04ec7def48753668a9d8b4ea3a` |
| `w600k_mbf.onnx` | 13616099 | `9cc6e4a75f0e2bf0b1aed94578f144d15175f357bdc05e815e5c4a02b319eb4f` |

| 离线部署包 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `case1-source.tar` | 389120 | `6cc5568702d5531820d1c4b5611d1888356db80112224e00111e353d9e305c61` |
| `case1-frontend.tar` | 199680 | `f09c6eb22da0d479c3031173aa071fa842b4c5c10b56738f783226b30a6a76e0` |

## 在目标板转换 OM

将校验过的 ONNX 放入本次板端任务目录。检测器将动态空间维固定为 640 × 640，特征模型将动态批次固定为 1。两个输入名均为 `input.1`。每条 ATC 命令应返回 0，输出应为非空文件；失败时保留对应日志并暂停部署。

```bash
set -e
cd /home/HwHiAiUser/Documents/Ascend310/workspaces/case1/deploy-9b12c3d
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
npu-smi info > system-status.txt
sha256sum det_500m.onnx w600k_mbf.onnx
atc --model=det_500m.onnx --framework=5 --output=face_detection_board \
  --soc_version=Ascend310B4 --input_shape='input.1:1,3,640,640' > atc-detection.log 2>&1
atc --model=w600k_mbf.onnx --framework=5 --output=face_recognition_board \
  --soc_version=Ascend310B4 --input_shape='input.1:1,3,112,112' > atc-recognition.log 2>&1
test -s face_detection_board.om
test -s face_recognition_board.om
sha256sum face_detection_board.om face_recognition_board.om
```

将新 OM 放入待部署版本的 `models/`，运行文件名分别为 `face_detection.om` 和 `face_recognition.om`。先在已激活环境中用 `FaceSystem` 对纯色合成图执行一次检测和特征提取，确认输出符合 [模型合同](01-model-contract.md)。成功后再切换服务。板端先前复制的 OM 加载失败，复现与回归记录见 [测试问题台账](04-troubleshooting.md)。

## 启动与停止

在板端准备新版本目录，核对离线包摘要后解包。先运行以下合成输入烟测，再启动单 worker 服务。若端口已有案例 1 的旧实例，先根据监听 PID 和进程工作目录核实其身份，再发送 `SIGTERM`。

```bash
set -e
task=/home/HwHiAiUser/Documents/Ascend310/workspaces/case1/deploy-9b12c3d
release=/home/HwHiAiUser/Documents/Ascend310/deployments/case1/8t/9b12c3d-cann7-offline
test "$(realpath -m "$task")" = "$task"
test "$(realpath -m "$release")" = "$release"
mkdir "$release"
tar -xmf "$task/case1-source.tar" -C "$release" --strip-components=2
tar -xmf "$task/case1-frontend.tar" -C "$release/frontend"
install -m 0644 "$task/face_detection_board.om" "$release/models/face_detection.om"
install -m 0644 "$task/face_recognition_board.om" "$release/models/face_recognition.om"
cd "$release"
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
python - <<'PY'
import numpy as np
from face_attendance.inference import FaceSystem

image = np.full((480, 640, 3), 128, dtype=np.uint8)
system = FaceSystem()
try:
    boxes = system.detect(image)
    embedding = system.get_embedding(image)
    assert embedding.shape == (512,)
    assert np.isfinite(embedding).all()
    print(f"ACL smoke passed: boxes={len(boxes)}, embedding_shape={embedding.shape}")
finally:
    system.release()
PY
```

在同一 shell 中确认端口已释放，再启动服务：

```bash
test -z "$(ss -H -ltn 'sport = :5000')"
CASE1_CAMERA_INDEX=0 nohup python -u app.py --host 0.0.0.0 --port 5000 \
  > "$task/service-cann7.log" 2>&1 < /dev/null &
echo "$!"
```

启动后查询 `GET /api/health`。模型加载成功时应有 `ready=true`，实际取得摄像头帧后再确认 `camera_ready=true`。同时检查首页和 Vite 静态资源。服务包含人脸和考勤接口，应仅对受控实验网络开放；摄像头会触发教学自动登记，验证时使用空场景或获授权输入。SQLite 和采集文件由当前部署产生，不进入 Git。停止时先确认监听 PID 属于本次版本，再执行 `kill -TERM <PID>` 并确认端口释放。

## 本次板端验收记录

控制端记录日期为 2026-12-09，板端当时显示 2026-12-02，考勤记录使用板端时间。部署版本目录为 `deployments/case1/8t/9b12c3d-cann7-offline`，监听端口为 5000，验收时进程 PID 为 9165。上一版本目录保留，可按需恢复启动。板端原始日志位于上文的任务目录。

| 部署模型 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `face_detection.om` | 2825280 | `a8cecc2a8f284748dba85ceac8fd993bfc61250a456b304a6273c8f83a7228c4` |
| `face_recognition.om` | 8349007 | `000d0d7784efa394a1060ff3f657e5cd30c3d6f1f5513581746b3147dc444081` |

| 检查 | 观测结果 | 证据 |
| --- | --- | --- |
| ATC 转换 | `observed-pass`，两条命令均退出 0，部署文件摘要与转换产物一致 | `atc-detection.log`、`atc-recognition.log` |
| ACL 加载和执行 | `observed-pass`，设备 0 加载并执行两份 OM；纯色图产生 0 个检测框和 512 维有限数值特征 | `acl-smoke.log` |
| API 和网页资源 | `observed-pass`，控制机访问首页、JS、CSS 和健康接口均返回 HTTP 200；健康接口为 `status=ok`、`ready=true`、`camera_ready=true` | `service-cann7.log` |
| 摄像头视频流 | `observed-pass`，使用 UGREEN USB 摄像头 `/dev/video0`；`/video_feed` 返回 HTTP 200，3 秒限时内收到 MJPEG 数据，检查后丢弃响应体 | `service-cann7.log` 和限时 HTTP 检查 |
| 数值一致性、识别准确率、人员考勤闭环、性能 | `untested` | 本次仅有转换与部署烟测证据 |

`npu-smi` 仍显示 `Health: Alarm`，原始快照见 `system-status.txt`。以上验收结论来自两份 OM 的实际执行和服务响应。
