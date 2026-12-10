# 网页部署与三板验收

网页服务复用`tracking_app.py`的摄像头、NPU后端及跟踪绘制流程。一个板端进程连续处理画面，各浏览器读取同一份最新标注帧。

## 获取固定版本源码

在开发机从公开仓库检出计划部署的完整提交。网页部署应选包含`scripts/tracking_web.py`和`web/index.html`的提交。在Git检出目录执行下列命令，将结果传给板端。其中`revision`为选定的完整提交。

```bash
git -c core.quotepath=false ls-tree -r "$revision" samples/case2 > github-tree.txt
```

在板端创建新的`deployments/case2/<tier>/<release-id>`，将清单放在`workspaces/case2/`下的独立任务目录。进入版本化发布目录后执行以下命令。传入清单绝对路径和相同的`revision`。GitHub代理返回的内容须通过原提交中的Git blob摘要校验。

```bash
set -o pipefail
git_proxy=https://gh-proxy.com
while IFS=$'\t' read -r entry path; do
  read -r mode type digest <<< "$entry"
  [[ "$type" == blob && "$path" == samples/case2/* && "$path" != *../* ]] || exit 1
  [[ "$(realpath -m "$path")" == "$PWD/samples/case2/"* ]] || exit 1
  mkdir -p "$(dirname "$path")" || exit 1
  curl -fsSL --retry 2 --connect-timeout 10 --max-time 45 \
    "$git_proxy/https://raw.githubusercontent.com/zhouxzh/Ascend310/$revision/$path" \
    -o "$path.part" || exit 1
  [[ "$(git hash-object --no-filters "$path.part")" == "$digest" ]] || exit 1
  mv "$path.part" "$path" || exit 1
done < "$manifest"
```

三板检测与跟踪验收使用公开提交`1289ea36af41b58d28b748e282dedc812709d7a7`，每块板校验了23个样例文件。20T网页验收基于同一提交，加上本次网页功能变更的本地部署包。网页试部署与已发布提交的复现记录分别保留。

## 获取模型并在板端转换

进入发布目录内的`samples/case2`，在同一个终端激活`ascend`和目标板CANN环境。已有可用的`opencv-python-headless`时保留它。网页需要FastAPI和Uvicorn，NPU路径还需要CANN的PyACL。可先运行`python -c 'import acl, cv2, numpy, scipy, fastapi, uvicorn'`。

若仅缺少网页依赖，在`ascend`内运行`python -m pip install 'fastapi>=0.115,<1' 'uvicorn>=0.30,<1'`，再重新检查导入。

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
name=ssd320_mobilenetv3_large_100
base=https://hf-mirror.com/zhouxzh/SSDLite320/resolve/c453c2162f8d685e47c95dd3bc63d5e090ba3562
mkdir -p models
curl -fsSL --retry 2 "$base/$name.onnx" -o "models/$name.onnx.part"
printf '%s  %s\n' ddbd534ca6913e2955cd54e7a3f6161a8b209b31f482a7bae16ccfd830b88a18 \
  "models/$name.onnx.part" | sha256sum -c - && mv "models/$name.onnx.part" "models/$name.onnx"
```

核验成功后，将`soc`设为实际型号，8T用`Ascend310B4`，20T用`Ascend310B1`。在板端任务目录运行ATC，完成后才将OM安装到发布目录。下例的`case_root`和`task`分别为已核验的样例目录和任务目录绝对路径。

```bash
cd "$task"
atc --model="$case_root/models/$name.onnx" --framework=5 \
  --soc_version="$soc" --input_format=NCHW --input_shape=input:1,3,320,320 \
  --output="$name" &&
  install -m 0644 "$name.om" "$case_root/models/$name.om"
```

## 在局域网启动和查看网页

进入板端`samples/case2`。用`v4l2-ctl --list-devices`确认摄像头索引，检查5002端口空闲。考勤服务或跟踪进程正在占用同一摄像头时，先核对其PID和启动路径并停止该进程。

```bash
python scripts/tracking_web.py --host 0.0.0.0 --port 5002 --device npu \
  --model models/ssd320_mobilenetv3_large_100.om --source 0 --camera-mjpeg
```

从同一可信局域网访问`http://开发板IP:5002/`。服务没有登录认证。网页显示带目标框和跟踪ID的画面，模型、分辨率和处理帧率列在画面下方。「暂停预览」暂停浏览器取帧，板端继续处理。按`Ctrl+C`停止前台服务，用`ss -ltnp 'sport = :5002'`与`fuser /dev/video0`核对端口和摄像头均已释放。

## 三块开发板的验收结果

2026年12月10日，三块板分别从`hf-mirror.com`下载并校验同一份ONNX，再独立执行ATC。NPU检测和跟踪使用OpenCV 4.10.0的`vtest.avi`前24帧，按`--device npu --no-display --save`运行两个入口。每份输出视频均实际解码24帧。

| 板型 | CANN／驱动 | ATC | 检测与跟踪 | USB与网页 |
| --- | --- | --- | --- | --- |
| 310B4／8T | 7.0.0／23.0.0 | `observed-pass` | 两个输出各24帧 | `untested` |
| 310B4／8T | 8.0.0／25.2.0 | `observed-pass` | 两个输出各24帧 | `untested` |
| 310B1／20T | 8.0.0／25.2.0 | `observed-pass` | 两个输出各24帧 | `observed-pass` |

三块板的`npu-smi`均报告`Health: Alarm`。20T板在`/dev/video0`实测640×480，前240帧均检出目标，ID 1连续出现240帧，未观察到无效框或同帧重复ID。随后网页从同一局域网收到640×480实时画面，暂停与恢复均通过。退出后确认5002端口关闭、摄像头释放。本轮未评估识别精度或长期目标重识别。

三板日志与输出留在各板的`workspaces/case2/deploy-<tier>-<cann>-1289ea3-proxy/reports/`，ATC日志在相应的`-offline`任务目录。20T实时跟踪记录为`reports/live-camera.log`，网页服务记录在`workspaces/case2/web-preview-20t/web.log`。实时摄像头验收只保留运行记录。
