# 案例 4：掌纹识别

这是一个运行在 Ascend 310B 系列开发板上的 React + FastAPI 掌纹识别工作台。实现按实际 SoC、算力档位和摄像头光谱建立独立运行合同；8T可见光与20T红外是两套独立证据集，其他310B型号必须先完成对应的模型、摄像头、模板和阈值验收。本文只说明源码构建、手动部署、启动和日常操作；模型评测、转换、故障和验收证据从 [`docs/00-document-index.md`](docs/00-document-index.md) 开始阅读。

在线接口固定使用 NPU `mixed_fp16` 推理。CPU 和 EDCC 只用于离线研究，不会出现在正式 API 或界面中。整帧输入由PicoDet LetterBox单类别`palm`检测器定位手掌；当前限制为每帧只保留最高分1个框，再裁剪为灰度`128×128` ROI交由CCNet检索。页面“手掌检测模型”保留单类别模型选择能力，检测器不自动判断左右手；注册页由操作者人工选择左掌或右掌，手背、侧面和直接拉伸模型均不提供。旧的掌心/手背/侧面三分类模型因人工测试中的人脸与耳部误检严重，已废弃并从活动资产和文档中移除。上传已裁好的ROI可显式选择单项输入。新管线的模板和阈值与旧固定框版本隔离，完成本机校准前只显示Top-K候选及分数。检测器目前属于`manual_test`，真实图像定位和完整链路未验收，不应视为生产准入。

> **网络边界**：服务默认监听 `0.0.0.0`，只适用于隔离的受信局域网。项目不提供账号、TLS、模板多租户隔离或公网安全保证，禁止直接暴露到互联网。

## 环境要求

本地构建机需要 Python 3.9--3.11、Node.js 18+、npm 和 Git。开发板需要：

- Ascend 310B系列开发板；每个实际SoC与算力档位必须单独建立结果集，不能合并8T、20T或其他型号的精度、性能和硬件结论；
- Ubuntu 22.04/aarch64、Miniconda、与板卡匹配的 CANN 和 PyACL；
- 已单独同步并校验的模型、数据集、模板和运行报告资产；
- 开发板不需要 Node.js，也不在板端执行前端构建。

源码仓库不包含 checkpoint、ONNX、OM、数据集、模板、真实摄像头图像或原始运行报告。板端运行只要求已校验的 mixed-FP16 OM；参考 ONNX 可选，仅在导出和契约审计环境中使用。板端资产包可在许可证允许时单独携带数据集和模型，但模板、姓名、embedding 或密钥永远不进入发行包；默认按 `dataset_manifest.json` 从外部来源下载。请先阅读 [`docs/04-release-checklist.md`](docs/04-release-checklist.md)，确认源码包和板端资产包的边界。

## 本地构建与检查

在源码包根目录执行。源码包使用正式 `palmprint_workbench` 包；根目录的旧平铺模块和旧兼容入口不属于发布包：

```bash
python -m compileall -q app.py palmprint_workbench tools
python -m pytest -ra tests
cd frontend
npm ci
npm test
npm run build
cd ..
```

检测 OM 不在源码包中，本地无独立资产包时将严格模型校验留给板端执行。`npm run build` 生成的 `frontend/dist` 由 FastAPI 直接托管。构建完成后可用下面的命令检查静态文件：

```bash
python -m tools.board.verify_frontend_assets --dist frontend/dist --strict
```

不要在本地执行 CANN、ATC、PyACL、`npu-smi`、DVPP 或板载摄像头测试；这些检查必须在开发板上完成。

## 手动配置开发板环境

通过 SSH 登录实际设备。文档中的 `USER@HOST` 和远端目录必须替换为当前部署目标，不要依赖固定主机名或 IP：

Windows 端可使用系统 OpenSSH（在 PowerShell 中确认 `ssh -V`）和 WSL/Git Bash
中的 `rsync`；WSL 中需先确认 `openssh-client`、`rsync` 已安装，且板端提供
同名 `rsync` 命令。PowerShell 不直接解释下面的 Bash 续行语法时，请在同一
WSL/Git Bash 会话中执行整段同步命令。SSH 密钥、端口和远端目录由操作者显式
指定，文档不保存凭据。

```bash
ssh USER@HOST
export TIER=<8t-or-20t>
export RELEASE_ID=<git-commit-or-reviewed-release-id>
export RELEASE_ROOT="/home/HwHiAiUser/Documents/Ascend310/deployments/case4/$TIER/$RELEASE_ID"
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
cd "$RELEASE_ROOT"
export PALMPRINT_ROOT="$RELEASE_ROOT"
# Some CANN installations do not add PyACL's Python package automatically.
export ACL_PYTHON_SITE=/usr/local/Ascend/ascend-toolkit/latest/python/site-packages
export PYTHONPATH="$PALMPRINT_ROOT:$ACL_PYTHON_SITE${PYTHONPATH:+:$PYTHONPATH}"
python -c "import sys, cv2, acl; print(sys.executable); print(cv2.__version__); print(acl.__file__)"
python -c "import os; print('PALMPRINT_ROOT=', os.environ.get('PALMPRINT_ROOT')); print('LD_LIBRARY_PATH configured=', bool(os.environ.get('LD_LIBRARY_PATH')))"
```

`source`命令只负责加载已安装的conda/CANN环境；项目不会自动安装依赖、下载数据、构建EDCC或修改系统环境。首次部署前必须新建并验证用户拥有的`ascend`环境：Python为`3.9.25`、`PYTHONNOUSERSITE=1`、`cv2`、`acl`和所需框架均从该环境或CANN路径导入。旧环境只能保留为`ascend-legacy-<date>`回滚材料。当前内测版本不启用模板或图片加密，也不读取模板密钥变量。若CANN安装在其他位置，请把路径替换为实际`set_env.sh`。`acl`导入失败时不要添加CPU回退，应先修正当前shell的Python和CANN环境。

`PALMPRINT_ROOT` 必须指向包含 `models/`、`data/`、`frontend/` 和
`release_manifest.json` 的发行目录；如果从其他目录启动，改成该目录的绝对路径。
当发行包通过已核验的分层模型资产运行时，设置
`PALMPRINT_MODEL_ASSET_ROOT` 为该资产包根目录。该目录必须包含
`models/registry.json` 和其登记的模型文件，且 SoC、算力档位、字节数和
SHA-256 必须与当前板端发行记录一致；不能以 8T 资产替代 20T 资产。
`PYTHONPATH` 必须包含发行目录和上面声明的 PyACL site-packages。`set_env.sh`
应负责配置与 CANN 匹配的 `LD_LIBRARY_PATH`；若上面的检查显示为空，先修复 CANN
shell，不要手工混用其他版本的 ACL 动态库。

本版本固定使用 `manual_test` 内测模式：模板以本地明文 `PWST1` 文件保存，图片和 ROI 归档在当前发行目录，便于人工查看和复盘。该模式只适用于本人或受信设备，不得暴露到公网。`PALMPRINT_TEMPLATE_KEY_FILE`、`PALMPRINT_TEMPLATE_DIR` 和 `PALMPRINT_REQUIRE_TEMPLATE_ENCRYPTION` 会被忽略。

可选环境变量通过人工设置：

```bash
export PALMPRINT_HOST=0.0.0.0
export PALMPRINT_PORT=7860
export PALMPRINT_PROFILE=manual_test
export PALMPRINT_NPU_DEVICE=0
export PALMPRINT_CAMERA_DEVICE=/dev/video0
# 8T普通摄像头使用visible；20T红外摄像头使用infrared。
export PALMPRINT_CAMERA_MODALITY=palmprint
export PALMPRINT_CAMERA_SPECTRUM=<visible-or-infrared>
export PALMPRINT_CAMERA_WIDTH=1280
export PALMPRINT_CAMERA_HEIGHT=720
export PALMPRINT_CAMERA_FPS=30
export PALMPRINT_CAMERA_RESOLUTIONS=1280x720,1920x1080,640x480
unset PALMPRINT_TEMPLATE_KEY_FILE
unset PALMPRINT_TEMPLATE_DIR
unset PALMPRINT_REQUIRE_TEMPLATE_ENCRYPTION
export PALMPRINT_JOB_TIMEOUT_SECONDS=900
export PALMPRINT_MAX_JOB_TIMEOUT_SECONDS=3600
export PALMPRINT_MAX_API_REPORT_FILES=120
export PALMPRINT_MAX_API_REPORT_BYTES=536870912
```

完整变量说明见 [`.env.example`](.env.example)。其中的示例值不包含任何凭据；HF 下载 token 不得写入仓库、日志或截图。

## 手动同步与启动

在本地构建`frontend/dist`后，先用GitHub固定commit建立板端发行目录，再用不删除远端文件的`rsync`同步本次已审核的调试包。正式复现必须从固定commit检出；控制器的未提交源码只能作为明确标记的离线调试包，不能写成发布证据。8T可见光与20T红外分别使用不同的`TIER`目录、模型资产、模板、校准和报告。以下命令只同步源码包，不触碰板端模型、数据集、模板和报告：

```bash
export TIER=<8t-or-20t>
export RELEASE_ID=<git-commit-or-reviewed-debug-id>
export RELEASE_ROOT="/home/HwHiAiUser/Documents/Ascend310/deployments/case4/$TIER/$RELEASE_ID"
ssh USER@HOST "mkdir -p '$RELEASE_ROOT'"
rsync -a --protect-args \
  --exclude '.git/' \
  --exclude '.env' \
  --exclude '.env.*' \
  --exclude '__pycache__/' \
  --exclude '*.pyc' \
  --exclude '.pytest_cache/' \
  --exclude 'build/' \
  --exclude '*.egg-info/' \
  --exclude 'frontend/node_modules/' \
  --exclude 'frontend/.vite/' \
  --exclude 'data/' \
  --exclude 'models/om/' \
  --exclude 'models/onnx/' \
  --exclude 'models/checkpoints/' \
  --exclude 'reports/' \
  --exclude 'artifacts/' \
  --exclude 'third_party/' \
  --exclude 'tools/offline/legacy/' \
  --exclude 'tools/offline/legacy_shell/' \
  ./ "USER@HOST:$RELEASE_ROOT/"
```

不要加`--delete`。同步后在板端核对`release_manifest.json`、`models/registry.json`和前端bundle的SHA-256，再人工更新一个指向已核验版本的符号链接或目录变量。失败时只恢复上一个源码版本，不删除模型、数据集、模板或报告。不要向`/home/HwHiAiUser`根目录、旧`case4`目录或DSH工作区同步服务源码。

在已经加载 conda/CANN 的同一 shell 中执行。资产校验只检查当前发行目录和已明确同步的模型，不会下载或转换模型：

```bash
cd "$RELEASE_ROOT"
export PALMPRINT_ROOT="$RELEASE_ROOT"
export PALMPRINT_MODEL_ASSET_ROOT="/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/$TIER/<verified-asset-id>"
python -m palmprint_workbench.tools.verify_assets --model ccnet --strict
export PALMPRINT_PROFILE=manual_test
unset PALMPRINT_TEMPLATE_KEY_FILE
unset PALMPRINT_TEMPLATE_DIR
unset PALMPRINT_REQUIRE_TEMPLATE_ENCRYPTION
python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
```

自动注册仅保存最终入选的 5 张原图和 ROI；连续摄像头预览及拒绝帧不会保存图片。模板位于 `data/templates/`，报告位于 `reports/`。删除模板会同步删除关联原图、ROI、元数据和索引记录。

查看或清理内测数据必须由操作者手动执行，程序不会自动删除历史图片：

```bash
find "$PALMPRINT_ROOT/data/captures" -type f
rm -rf "$PALMPRINT_ROOT/data/captures"
rm -rf "$PALMPRINT_ROOT/data/templates"
```

部署同步时始终排除 `data/`、`reports/` 和 `.env`；切换版本时若要继续使用内测模板和图片，需人工复制完整 `data/` 目录到新发行目录。

停止服务时先根据进程命令确认 PID，再执行 `kill <PID>`；不要结束不属于本项目的 Python 进程。启动后从另一终端检查：

```bash
curl --fail http://127.0.0.1:7860/api/health
curl --fail http://127.0.0.1:7860/api/bootstrap
curl --fail http://127.0.0.1:7860/
```

健康检查通过表示服务、模型资产和本地模板存储策略均已就绪；`inference_smoke` 仍不会主动加载 NPU，必须再人工执行一次上传或摄像头请求。若 health 返回 warning，先查看 `template_store` 字段和当前发行目录的 `data/` 权限。

## 手动备份与回滚

部署新源码前，在板端为源码版本、生产 registry、候选清单、release manifest、前端 bundle 和服务 PID 建立一个带时间戳的备份。模型、数据集、模板、图片和报告不复制到源码包，也不在回滚时删除：

```bash
export RELEASE_ROOT="$HOME/Documents/palmprint-recognition/releases/20260817"
export BACKUP_ROOT="$HOME/Documents/palmprint-recognition/releases/backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_ROOT/frontend-dist"
cp -a "$RELEASE_ROOT/models/registry.json" "$BACKUP_ROOT/"
cp -a "$RELEASE_ROOT/candidate_manifest.json" "$BACKUP_ROOT/"
cp -a "$RELEASE_ROOT/release_manifest.json" "$BACKUP_ROOT/"
cp -a "$RELEASE_ROOT/frontend/dist/." "$BACKUP_ROOT/frontend-dist/"
pgrep -af 'python -m palmprint_workbench.api' | tee "$BACKUP_ROOT/service-process.txt"
```

失败时只停止确认过的新 PID，并切换到上一个已经核验的版本目录；不要用 `killall`, `pkill -f python` 或 `rsync --delete`：

```bash
export NEW_PID=<the-new-service-pid>
export PREVIOUS_ROOT="$HOME/Documents/palmprint-recognition/releases/<previous-release-id>"
kill "$NEW_PID"
cd "$PREVIOUS_ROOT"
export PALMPRINT_ROOT="$PREVIOUS_ROOT"
export PALMPRINT_PROFILE=manual_test
unset PALMPRINT_TEMPLATE_KEY_FILE
unset PALMPRINT_TEMPLATE_DIR
unset PALMPRINT_REQUIRE_TEMPLATE_ENCRYPTION
python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
```

在另一终端确认 PID、`/api/health`、`/api/bootstrap` 和首页恢复后，再处理旧版本目录。模板、图片、数据集、OM/ONNX 和报告始终由人工按各自清单管理；切换版本时需要人工复制完整 `data/` 目录。

## 工作台操作

- **实时识别**：上传整图或使用摄像头时，每帧只返回最高分的一个手掌框，并显示该ROI的质量、状态、Top-K候选和耗时。显式上传预裁ROI时按单项输入处理。
- **掌纹注册**：当前按单目标采集，画面中只使用最高分的一个手掌框。系统在开始采集时自动分配递增的人员编号，如`P-000001`；显示名可选。采集前人工选择左掌或右掌；第一只手保存后可选择“登记同一人另一只掌”，系统沿用同一人员编号并分别生成`person:left`、`person:right`模板。也可继续登记下一位人员。自助模式自动采集并保存5张合格样本，管理员辅助模式可审阅、剔除并自动补满5张。
- **实时识别**：未完成当前板卡、摄像头光谱和物理设备组合的阈值校准时，只显示Top-K候选与分数，不显示身份通过/未通过。可见光和红外必须分别校准；校准协议、命令和运行时匹配条件见 [`docs/06-visible-light-enrollment-and-calibration.md`](docs/06-visible-light-enrollment-and-calibration.md)。
- **候选审计**：在线只读查看候选的任务类型、模态、权重、转换和 NPU 状态；候选评测仅在离线研究环境使用 `python -m tools.offline.benchmark` 执行。
- **系统状态**：查看 API、CANN、PyACL、NPU 和摄像头状态。`Health: Alarm` 是诊断字段；具体的 ACL 崩溃、设备重置和资源释放错误仍需停止相关测试。

摄像头先通过 `GET /api/cameras` 查看设备和实际支持的分辨率。若驱动支持 1920x1080，可在界面中选择该模式；预览请求保持串行，单次完成后约等待 80 ms，以避免积压旧帧。切换摄像头、切换分辨率或刷新设备列表时，前端会先登记新的预览会话；旧请求不会再关闭新设备。若运行中物理拔插摄像头，先在界面关闭预览，再刷新状态并重新打开；第一次读帧失败时服务会自动重建一次 V4L2 句柄。预览结束后关闭页面或调用关闭操作，释放 V4L2 设备。

## 模型资产与离线研究

源码包不包含模型二进制。运行时从受信的板端资产目录读取 `models/om/`；`models/registry.json` 只保存已准入模型的元数据。当前工作区已经从板端取回 CCNet 和五个 canonical CompNet mixed-FP16 OM，并按 [`om_manifest.json`](om_manifest.json) 核对字节数与 SHA-256；旧静态测试图不属于发布资产。这些文件保持 Git ignored，只用于生成独立资产包。

当前不自动从 GitHub、Hugging Face 或其他远程服务下载模型。板端或受控资产包提供 OM 后，先按 `om_manifest.json` 核对字节数和 SHA-256，再运行：

```bash
python -m palmprint_workbench.tools.verify_assets --strict
```

`zhouxzh/ascend310-palmprint`的`models/single-palm-v001/`历史归档包含PicoDet ONNX、20T OM和评测证据，固定revision为`851fcb862e61970838fda639503c772a962910ff`，稳定tag为`case4-single-palm-v001-20261123`。该仓库只作为用户自行管理的外部资产位置；本源码版本不包含上传凭据，也不把远程可下载性当作上游再分发授权。按人工评测结论，当前程序只保留7个letterbox检测器，direct-stretch检测器已从源码清单、转换输入和运行矩阵中删除。

五个 CompNet OM 的下载路径、字节数、SHA-256、许可证和 `manual_test_pending=true` 状态以 `om_manifest.json` 和 `candidate_manifest.json` 为准。下载成功不等于稳定性验收通过；manual_test profile 只用于人工功能测试，production profile 仍遵守完整准入门槛。

离线数据集和 benchmark 不是工作台启动依赖。研究人员必须按 `dataset_manifest.json` 手动下载、解压并校验归档；详细协议和指标见 [`docs/01-model-evaluation-and-deployment-plan.md`](docs/01-model-evaluation-and-deployment-plan.md)。正式源码包中的离线入口为：

```bash
python -m tools.offline.benchmark audit --dataset tongji
python -m tools.offline.benchmark audit --dataset polyu --spectrum B
```

真实掌纹图像、数据集、模板和运行报告不得进入 Git 或截图；`ui_smoke_5_20_1` 只能验证界面和报告链路，不能作为正式精度排名。

### 全候选分任务测试

`candidate_manifest.json` 保留完整31项研究审计；生产/模板通道只暴露6个NPU embedding（CCNet和五个CompNet）。另有9个已核验OM通过独立候选运行时人工审核清单展示，包括原6个分类器、ROI、双输入比较器、PPNet和掌静脉候选，以及3个掌心/拒绝分类器；它们不进入生产模板通道。其余候选因没有可复现NPU资产、来源/许可不完整，或属于SDK/代码任务，继续保留审计记录供后续复核。使用下面的入口生成完整静态审计和脱敏状态索引：

```bash
python -m tools.offline.candidate_campaign inventory --all
python -m tools.offline.candidate_campaign local --all
python -m tools.offline.candidate_campaign report --all
```

Embedding、classifier、ROI、掌静脉和 SDK/代码使用不同测试契约。`audit_pass` 只表示来源、契约和当前声明资产通过静态检查，不表示板端 ACL、数值、质量或生命周期通过；缺少权重、固定 revision 或许可的候选必须保留 `blocked_*`。EDCC 只作为 CPU 离线基线，SDK/云服务不进入 NPU registry。

工作台提供完整的“模型测试”页面。页面通过`GET /api/model-inventory`合并生产模型、letterbox检测器、31项审计候选和9项异构运行时模型；不可用模型保留在矩阵中并显示资产、字节、SHA-256和阻塞原因。

`manual_test` profile支持上传匿名测试图像并调用：

```bash
curl --fail http://127.0.0.1:7860/api/model-inventory
curl --fail -F candidate_id=ppnet -F image=@<anonymous-image> \
  http://127.0.0.1:7860/api/test/candidate-runs
```

双输入比较器必须额外提供`reference_image`。`production` profile的测试运行接口和兼容接口`POST /api/candidate-runs`均返回HTTP 409。9项候选按各自输入输出契约运行；一次成功NPU推理只表示运行时smoke通过，不代表识别准确率、数值一致性或正式准入。详细矩阵和边界见[`docs/09-full-model-test-matrix.md`](docs/09-full-model-test-matrix.md)。

板端执行实际NPU smoke时，目标用户、地址和发行目录由操作者显式确认；先手动激活conda/CANN，再逐候选运行并保留诊断：

```bash
ssh USER@HOST
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
cd <release-root>
python tools/board/collect_npu_trace.py --label <candidate-id> --interval 1 -- \
  python -m tools.offline.candidate_campaign board \
  --candidate <candidate-id> --image <roi-image>
python tools/board/acl_lifecycle_probe.py --model <candidate-id> \
  --image <roi-image> --cycles 10
```

每次只运行一个候选。报告位于被忽略的 `reports/candidates/`；出现 `139`、`err_ret=-512`、设备 reset、LPM/AICore/RAS 增量、清理失败或资源残留时停止该候选并记录问题，不修改生产 registry。

## 常见故障

- **PyACL 不可用**：在启动服务的同一个 shell 中重新加载 conda 和 CANN，确认 `python -c "import acl"` 成功；不要添加 CPU fallback。
- **模型不在下拉框**：确认服务使用 `PALMPRINT_PROFILE=manual_test`，再检查 `/api/bootstrap`、registry、OM 文件字节数和 SHA-256。production profile 默认只显示 CCNet。
- **摄像头画面卡顿、热插拔后打不开或分辨率缺失**：先关闭预览，确认新设备出现在 `GET /api/cameras`，再刷新页面并重新打开；检查 V4L2 节点、MJPG 格式、实际帧尺寸和占用进程。预览采用串行约 80 ms 间隔，且旧会话的延迟关闭请求会被忽略；若设备句柄在拔插时失效，服务会自动重建一次。仍失败时手动停止占用设备的进程，记录 HTTP 响应和服务日志后再重试。
- **服务健康但识别失败**：检查 CANN 环境、OM 文件 SHA-256、输入契约和服务日志；健康接口不代表完成推理 smoke。
- **检测到手掌但只显示候选**：检查Top-K分数、人工阈值和模板人员编号。`manual_test`在无正式校准时使用可调人工阈值，默认`0.60`，结果会明确标记“仅供测试、尚未完成本机校准”；`production`不会使用该人工阈值。
- **提示ROI清晰度不足**：当前清晰度下限为`30.0`；结果摘要会显示本帧清晰度。通常保持手掌稳定约1秒后再等待3秒识别周期；严重运动模糊、过暗、过曝或手掌区域错误仍会被拒绝。
- **手背被识别成人员**：单类别检测器只负责手掌框，不能分辨掌心/手背。`manual_test`在embedding前启用可选择的掌心/拒绝分类器（EfficientNet-B0、LCNet-100或NanoDet ShuffleNetV2）；有效阈值取所选模型阈值和测试安全下限`0.20`中的较大值，低于门禁时返回`not_palm`且不查询模板。门禁通过后，最终融合分为`0.8×CCNet身份分 + 0.2×掌心概率`，仍需达到人工阈值`0.60`。页面会显示当前分类器、掌心概率和融合分，正式参数需在当前摄像头和光照下人工复验。
- **模板不存在**：确认注册和识别使用同一 canonical model ID、`npu` 和 `mixed_fp16`，并检查 `data/templates/` 是否属于当前 `PALMPRINT_ROOT`。当前版本不读取外部模板目录或密钥变量。
- **模板文件损坏或服务异常退出**：不要手工编辑 `.pstore`、`.pstore.bak`、`.pstore.previous` 或 `.pstore.version.json`。服务会先验证当前快照，再尝试最新 `.bak`，最后尝试上一代 `.previous`；恢复后会重写当前文件和 generation/SHA 记录。恢复点只代表最近一次已提交快照，需把整个 `data/templates/` 目录纳入人工备份。
- **图片归档失败**：识别结果仍会返回，但应查看服务日志；检查 `data/captures/` 权限和剩余磁盘空间。原图/ROI 只为内测复盘，不要加入 Git、HF 或同步包。
- **评测任务超时或报告目录过大**：HTTP 评测默认 `PALMPRINT_JOB_TIMEOUT_SECONDS=900`，允许范围为 10--`PALMPRINT_MAX_JOB_TIMEOUT_SECONDS` 秒；队列最多 2 个任务、每个最多 100 个身份。服务只自动清理过期的 `api_*` 报告，并受 `PALMPRINT_MAX_API_REPORT_FILES` 与 `PALMPRINT_MAX_API_REPORT_BYTES` 限制；离线 benchmark 报告不会被服务删除。
- **ACL 异常退出、设备 reset 或进程意外退出**：立即停止当前人工测试，保存时间、模型 ID、PID、HTTP 响应和报告摘要；重启当前版本，必要时回退到 CCNet。不要升级依赖、驱动、CANN 或应用版本，先建立问题记录。
- **`Health: Alarm`**：只作为设备诊断字段记录，不能单独判断模型失败或成功；应继续检查实际请求、进程和模板链路。

## 常用接口

| 接口 | 用途 |
| --- | --- |
| `GET /api/health` | 传输、PyACL、模型和推理就绪状态 |
| `GET /api/bootstrap` | 正式 NPU 模型和前端启动信息 |
| `GET /api/candidates` | 31项候选的完整审计状态 |
| `GET /api/model-inventory` | 生产、检测器、审计候选和候选运行时的完整并集 |
| `POST /api/test/candidate-runs` | 仅`manual_test`开放的异构候选测试 |
| `GET /api/cameras` | 摄像头节点、格式和分辨率 |
| `POST /api/recognitions` | 上传图像并执行 NPU 识别 |
| `/api/enrollment-sessions/*` | 注册样本和模板 |
| `GET /api/captures` | 查看内测图片归档索引 |
| `GET /api/captures/{capture_id}/original` | 查看归档原图 |
| `GET /api/captures/{capture_id}/roi` | 查看归档 ROI |
| `/api/comparisons/*` | 生产接口固定拒绝候选评测任务；请使用 `python -m tools.offline.benchmark` |

详细的模型、数据集、转换、性能和板端证据见编号文档；本 README 不复制历史日志或基准表格。
