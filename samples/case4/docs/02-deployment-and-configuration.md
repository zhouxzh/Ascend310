# 部署与配置

## 环境与目录

开发板使用用户拥有的conda `ascend`环境、Python `3.9.25`、`PYTHONNOUSERSITE=1`及匹配的CANN/PyACL。依赖由操作者按[依赖声明](../pyproject.toml)审核安装，服务不会安装依赖、下载模型或转换制品。前端在控制器构建，板端不需要Node.js。

发行目录固定在`/home/HwHiAiUser/Documents/Ascend310/deployments/case4/<tier>/<release-id>/`。外部模型资产在`/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/<tier>/<asset-id>/`，根下包含`models/registry.json`及其声明的模型；不能把资产根直接设成`models/om`。工作任务与回滚档案分别使用项目根下的`workspaces/case4/`和`archives/case4/`。

每次写入前确认实际绝对路径和已有服务归属。8T、20T及不同摄像头合同分别管理资产、模板、校准与报告。源码同步排除`data/`、`reports/`、秘密配置和模型二进制，不使用同步删除。网络暴露、明文数据与备份要求见[数据安全与保留](10-data-security-and-retention.md)。

## 固定来源获取与构建

正式复现从公开GitHub固定commit获取程序，从Hugging Face固定revision获取模型；板端默认镜像为`https://hf-mirror.com`。当前模型发布提交和逐文件校验见[模型、数据与训练](07-models-data-and-training.md)；源码提交必须写入`release_manifest.json`的`git_revision`，该字段为空时不得把当前包称为公开发布版。仓库URL、commit、模型revision、许可证、字节数和SHA-256缺一项即停止发布。元数据来源与模型合同见[模型、数据与训练](07-models-data-and-training.md)。

以下由操作者替换占位符后在受控构建目录运行。输入是发布记录的公开仓库与40位commit，输出是固定提交的源码；commit不符或工作区不干净时停止：

```bash
git clone <public-github-url> <reviewed-source-directory>
cd <reviewed-source-directory>
git checkout --detach <full-commit>
git rev-parse HEAD
git status --porcelain
cd samples/case4/frontend
npm ci
npm test
npm run build
cd ..
python -m palmprint_tools.board.verify_frontend_assets --dist frontend/dist --strict
```

构建产物随该固定源码生成的发行包交付，保留产物哈希。模型下载仅使用发布记录明确列出的文件；在已审核的资产目录中可使用以下获取方式，输入为不可变revision及文件清单，输出仍须逐文件核验：

```bash
export HF_ENDPOINT=https://hf-mirror.com
hf download <model-repo> <file-from-release-manifest> \
  --revision <immutable-revision> --local-dir <verified-asset-root>
```

获取工具必须事先由操作者安装；该命令不代表全部模型已公开可下载。OM-only运行不要求同时部署ONNX和checkpoint，但需要registry与运行合同元数据。没有许可或访问权限时不公开上传、不以作者本地文件冒充在线获取。明确标记的`offline-bundle`须附来源、缺失项、文件清单与哈希，不能作为公开固定来源复现证据。

## 关键配置

配置源为[config.py](../palmprint_workbench/config.py)，摄像头模态读取见[采集模块](../palmprint_workbench/runtime/camera.py)。环境变量须在启动进程前设置；[示例配置](../.env.example)不由服务自动加载。

| 变量 | 默认值 | 作用与约束 |
| --- | --- | --- |
| `PALMPRINT_ROOT` | 包父目录 | 发行根，包含前端、清单和运行状态 |
| `PALMPRINT_MODEL_ASSET_ROOT` | 发行根 | 模型资产根；不迁移`data/`或`reports/` |
| `PALMPRINT_PROFILE` | `test` | 只接受`test`；其他值在启动时明确报错，不存在`production`或`manual_test`模式 |
| `PALMPRINT_PALM_GATE_DEFAULT` | `1` | 识别请求未显式传入`use_palm_gate`时采用的布尔默认值；不是校准结论 |
| `PALMPRINT_HOST` / `PALMPRINT_PORT` | `0.0.0.0` / `7860` | CLI可显式指定host与port；端口至少1 |
| `PALMPRINT_NPU_DEVICE` | `0` | 非负设备号 |
| `PALMPRINT_CAMERA_DEVICE` | `/dev/video0` | 默认节点，实际以发现结果为准 |
| `PALMPRINT_CAMERA_MODALITY` / `PALMPRINT_CAMERA_SPECTRUM` | 未设置即`unknown` | 须显式为`palmprint`及`visible`或`infrared`才接受，不能按摄像头名称猜测 |
| `PALMPRINT_CAMERA_WIDTH` / `PALMPRINT_CAMERA_HEIGHT` | `1280` / `720` | 正整数，请求尺寸仍须通过API及实际帧核验 |
| `PALMPRINT_CAMERA_FPS` | `30` | 至少0.1，请求值不是实测FPS |
| `PALMPRINT_CAMERA_RESOLUTIONS` | `1280x720,1920x1080,640x480,320x240` | 公告选项，不是已验证能力 |
| `PALMPRINT_LIVE_ANALYSIS_FPS` | `5` | FIFO采集请求帧率，至少0.1 |
| `PALMPRINT_LIVE_ANALYSIS_QUEUE_MAX_FRAMES` | `24` | 正整数，有界队列上限 |
| `PALMPRINT_LIVE_ANALYSIS_FRAME_WAIT_SECONDS` | `10` | 至少0.1，取帧等待上限 |
| `PALMPRINT_JOB_TIMEOUT_SECONDS` / `PALMPRINT_MAX_JOB_TIMEOUT_SECONDS` | `900` / `3600` | 默认至少10秒，最大值不小于默认；协作式超时 |
| `PALMPRINT_MAX_API_REPORT_FILES` / `PALMPRINT_MAX_API_REPORT_BYTES` | `120` / `536870912` | 正整数，约束API拥有的报告清理，不覆盖全部离线报告 |
| `PALMPRINT_DETECTOR_DEBUG_CAPTURE` | `0` | 显式开启有界调试落盘，详见安全文档 |
| `PALMPRINT_DETECTOR_DEBUG_CAPTURE_MAX_FRAMES` / `PALMPRINT_DETECTOR_DEBUG_CAPTURE_MIN_INTERVAL_SECONDS` | `120` / `1.0` | 至少1帧、间隔非负；不是持续录像服务 |

模板路径固定为发行根的`data/templates/`。旧模板密钥、模板目录与加密开关不构成有效安全配置，不应依赖它们启用加密。识别和注册阈值由[注册与校准](06-enrollment-and-calibration.md)统一管理。

源码树不携带历史`reports/`；服务或离线工具启动时会按需要创建该目录。发布采用的汇总指标和边界记录在[验证结果与当前限制](08-validation-and-results.md)，不通过复制旧运行目录来证明当前版本。

## 手动启动与就绪检查

以下只在目标板执行。先替换并核对发行根、档位和资产ID；当前目录须是可启动发行根，不是仓库顶层、用户主目录或任务工作区：

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
export RELEASE_ROOT=/home/HwHiAiUser/Documents/Ascend310/deployments/case4/<tier>/<release-id>
cd "$RELEASE_ROOT"
export PALMPRINT_ROOT="$RELEASE_ROOT"
export PALMPRINT_MODEL_ASSET_ROOT=/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/<tier>/<asset-id>
export ACL_PYTHON_SITE=/usr/local/Ascend/ascend-toolkit/latest/python/site-packages
export PYTHONPATH="$PALMPRINT_ROOT:$ACL_PYTHON_SITE${PYTHONPATH:+:$PYTHONPATH}"
export PALMPRINT_PROFILE=test
export PALMPRINT_PALM_GATE_DEFAULT=1
export PALMPRINT_CAMERA_MODALITY=palmprint
export PALMPRINT_CAMERA_SPECTRUM=<visible-or-infrared>
python -c "import sys, cv2, acl; print(sys.executable); print(sys.version); print(cv2.__version__); print(acl.__file__)"
python -m palmprint_workbench.tools.verify_assets --strict
python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
```

服务只接受`PALMPRINT_PROFILE=test`，且`WORKBENCH_MODE`在代码中固定为`test`；设置旧`production`或`manual_test`会在启动时失败。模型是否可运行由任务适配器、路径/字节数/SHA-256、SoC/算力档和CANN兼容检查决定，数值或数据集成绩另行列示。使用发行目录内模型时才有意取消外部模型根变量。导入或资产检查失败即停止，不添加CPU回退。CANN不在示例位置时使用已确认的安装路径，不混用动态库版本。

在另一个板端终端检查：

```bash
curl --fail http://127.0.0.1:7860/api/health
curl --fail http://127.0.0.1:7860/api/bootstrap
curl --fail http://127.0.0.1:7860/
```

预期是JSON状态、`workbench_mode=test`的目录及可加载静态入口。HTTP成功不代表NPU推理完成；健康响应中的warning和各readiness字段必须分别检查。完整验收归[验证与结果](08-validation-and-results.md)，发布决策归[发布检查表](09-release-checklist.md)。

## 停止与回滚

前台运行用Ctrl+C正常退出。后台运行时先以监听端口、进程命令、发行目录确认唯一服务PID，再对该PID发送正常终止信号；不得批量结束Python或移动运行中的发行目录。等待后台工作结束后，复核进程、端口、摄像头及ACL生命周期诊断。

回滚前保留旧发行、配置、资产哈希和报告，停止已确认的服务，然后从已核验的旧发行根重新激活环境并启动。不要覆盖新版本目录，不自动复制或递归清除运行数据。确需迁移模板、图像或校准时，先审核合同兼容性及[数据保留要求](10-data-security-and-retention.md)。回滚后重新检查进程命令、health、bootstrap、首页及适用的真实请求，故障登记[问题台账](05-troubleshooting.md)。
