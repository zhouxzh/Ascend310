# 案例 4：掌纹识别

这是一个运行在 Ascend 310B 系列开发板上的 React + FastAPI 掌纹识别工作台。实现按实际 SoC、算力档位和摄像头光谱建立独立运行合同；8T可见光与20T红外是两套独立证据集，其他310B型号必须先完成对应的模型、摄像头、模板和阈值验收。本文只说明源码构建、手动部署、启动和日常操作；模型评测、转换、故障和验收证据从 [`docs/00-document-index.md`](docs/00-document-index.md) 开始阅读。

在线接口固定使用 NPU `mixed_fp16` 推理。CPU 和 EDCC 只用于离线研究，不会出现在 API 或界面模型选择中。整帧输入由PicoDet或NanoDet LetterBox单类别`palm`检测器定位手掌；默认PicoDet-M416，页面提供8个具备当前档位OM的单类别检测器；当前限制为每帧只保留最高分1个框；识别请求通过`use_palm_gate`显式决定是否先用原始RGB框执行掌心门，并用`palm_gate_threshold`显式选择掌心分类阈值；启用时通过后才生成灰度`128×128`身份ROI并检索模板。页面“手掌检测模型”保留单类别模型选择能力，检测器不自动判断左右手；注册页由操作者人工选择左掌或右掌，手背、侧面和直接拉伸模型均不提供。旧的掌心/手背/侧面三分类模型因人脸与耳部误检严重，已废弃并从活动资产和文档中移除。上传已裁好的ROI可显式选择单项输入。

工作台只使用教学模式`WORKBENCH_MODE=test`；`PALMPRINT_PROFILE`只接受`test`，其他值会在启动时明确报错。模型由任务适配器、实际文件、当前SoC/算力档和CANN兼容性决定是否可运行；数值一致性、数据集指标和质量结论在模型矩阵中独立展示，不参与可运行白名单。默认模型仍是`ccnet`，默认检测器仍是PicoDet-M416。身份阈值允许在`[0,1]`内调整用于教学，但低阈值会增加误接受风险；响应必须同时给出阈值的`value`、`source`和`calibrated`语义，不能用单一分数冒充本机校准结论。

> **网络边界**：服务默认监听 `0.0.0.0`，只适用于隔离的受信局域网。项目不提供账号、TLS、模板多租户隔离或公网安全保证，禁止直接暴露到互联网。

## 环境要求

本地构建机需要 Python 3.9--3.11、Node.js 18+、npm 和 Git。开发板需要：

- Ascend 310B系列开发板；每个实际SoC与算力档位必须单独建立结果集，不能合并8T、20T或其他型号的精度、性能和硬件结论；
- Ubuntu 22.04/aarch64、Miniconda、与板卡匹配的 CANN 和 PyACL；
- 已单独同步并校验的模型、数据集、模板和运行报告资产；
- 开发板不需要 Node.js，也不在板端执行前端构建。

源码仓库不包含 checkpoint、ONNX、OM、数据集、模板、真实摄像头图像或原始运行报告。板端运行只要求已校验的 mixed-FP16 OM；参考 ONNX 可选，仅在导出和契约审计环境中使用。板端资产包可在许可证允许时单独携带数据集和模型，但模板、姓名、embedding 或密钥永远不进入发行包；默认按 `dataset_manifest.json` 从外部来源下载。请先阅读 [发布检查表](docs/09-release-checklist.md)，确认源码包和板端资产包的边界。

## 本地构建与检查

在源码包根目录执行。源码包使用正式 `palmprint_workbench` 包；根目录的旧平铺模块和旧兼容入口不属于发布包：

```bash
python -m compileall -q app.py palmprint_workbench palmprint_tools
python -m pytest -ra tests
cd frontend
npm ci
npm test
npm run build
cd ..
```

检测 OM 不在源码包中，本地无独立资产包时将严格模型校验留给板端执行。`npm run build` 生成的 `frontend/dist` 由 FastAPI 直接托管。构建完成后可用下面的命令检查静态文件：

```bash
python -m palmprint_tools.board.verify_frontend_assets --dist frontend/dist --strict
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

本版本固定使用 `test` 教学模式：模板以本地明文 `PWST1` 文件保存，图片和 ROI 归档在当前发行目录，便于查看和复盘。`test`只说明工作台用途，不提供生产安全或质量保证，也不是原先的`manual_test` profile。该模式只适用于本人或受信设备，不得暴露到公网。`PALMPRINT_TEMPLATE_KEY_FILE`、`PALMPRINT_TEMPLATE_DIR` 和 `PALMPRINT_REQUIRE_TEMPLATE_ENCRYPTION` 会被忽略。

可选环境变量通过人工设置：

```bash
export PALMPRINT_HOST=0.0.0.0
export PALMPRINT_PORT=7860
export PALMPRINT_PROFILE=test
export PALMPRINT_PALM_GATE_DEFAULT=1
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
  ./ "USER@HOST:$RELEASE_ROOT/"
```

不要加`--delete`。同步后在板端核对`release_manifest.json`、`models/registry.json`和前端bundle的SHA-256，再人工更新一个指向已核验版本的符号链接或目录变量。失败时只恢复上一个源码版本，不删除模型、数据集、模板或报告。不要向`/home/HwHiAiUser`根目录、旧`case4`目录或DSH工作区同步服务源码。

在已经加载 conda/CANN 的同一 shell 中执行。资产校验只检查当前发行目录和已明确同步的模型，不会下载或转换模型：

```bash
cd "$RELEASE_ROOT"
export PALMPRINT_ROOT="$RELEASE_ROOT"
export PALMPRINT_MODEL_ASSET_ROOT="/home/HwHiAiUser/Documents/Ascend310/assets/case4/models/$TIER/<verified-asset-id>"
python -m palmprint_workbench.tools.verify_assets --model ccnet --strict
export PALMPRINT_PROFILE=test
unset PALMPRINT_TEMPLATE_KEY_FILE
unset PALMPRINT_TEMPLATE_DIR
unset PALMPRINT_REQUIRE_TEMPLATE_ENCRYPTION
python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
```

自动注册仅保存最终入选的 5 张原图和 ROI；连续摄像头预览及拒绝帧不会保存图片。模板位于 `data/templates/`，报告位于 `reports/`。删除模板会同步删除关联原图、ROI、元数据和索引记录。

查看或清理内测数据必须由操作者手动执行，程序不会自动删除历史图片。删除前先解析并确认发行目录，避免误删其他案例或板端用户目录：

```bash
export RELEASE_ROOT="$(realpath -e "$PALMPRINT_ROOT")"
test -f "$RELEASE_ROOT/release_manifest.json"
find "$RELEASE_ROOT/data/captures" -type f -print
read -r -p "确认删除 $RELEASE_ROOT/data/captures 和 $RELEASE_ROOT/data/templates？输入 DELETE：" CONFIRM
[ "$CONFIRM" = DELETE ]
rm -rf -- "$RELEASE_ROOT/data/captures" "$RELEASE_ROOT/data/templates"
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

部署新源码前，在板端为源码版本、运行时模型目录、候选清单、release manifest、前端 bundle 和服务 PID 建立一个带时间戳的备份。模型、数据集、模板、图片和报告不复制到源码包，也不在回滚时删除：

```bash
export TIER=<8t-or-20t>
export RELEASE_ID=<current-release-id>
export RELEASE_ROOT="/home/HwHiAiUser/Documents/Ascend310/deployments/case4/$TIER/$RELEASE_ID"
export BACKUP_ROOT="/home/HwHiAiUser/Documents/Ascend310/archives/case4/$TIER/$(date +%Y%m%d-%H%M%S)"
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
export PREVIOUS_ROOT="/home/HwHiAiUser/Documents/Ascend310/deployments/case4/$TIER/<previous-release-id>"
kill "$NEW_PID"
cd "$PREVIOUS_ROOT"
export PALMPRINT_ROOT="$PREVIOUS_ROOT"
export PALMPRINT_PROFILE=test
unset PALMPRINT_TEMPLATE_KEY_FILE
unset PALMPRINT_TEMPLATE_DIR
unset PALMPRINT_REQUIRE_TEMPLATE_ENCRYPTION
python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
```

在另一终端确认 PID、`/api/health`、`/api/bootstrap` 和首页恢复后，再处理旧版本目录。模板、图片、数据集、OM/ONNX 和报告始终由人工按各自清单管理；运行数据迁移须单独核对隐私、保留期限及模型/ROI/摄像头合同，不随源码切换盲目复制。

## 工作台操作

- **实时识别**：上传整图或使用摄像头时，每帧只返回最高分的一个手掌框，并显示该ROI的质量、状态、Top-K候选和耗时。显式上传预裁ROI时按单项输入处理。
- **掌纹注册**：当前按单目标采集，画面中只使用最高分的一个手掌框。系统在开始采集时自动分配递增的人员编号，如`P-000001`；显示名可选。采集前人工选择左掌或右掌；第一只手保存后可选择“登记同一人另一只掌”，系统沿用同一人员编号并分别生成`person:left`、`person:right`模板。也可继续登记下一位人员。自助模式自动采集并保存5张合格样本，管理员辅助模式可审阅、剔除并自动补满5张。
- **识别判定**：`use_palm_gate`显式控制识别前是否运行掌心/拒绝分类器；关闭后不执行该分类。身份阈值可在`[0,1]`内显式指定，也可使用模型清单或匹配的运行时校准。响应同时显示或返回阈值数值、来源和是否校准；低阈值只用于教学对比，并会提高误接受风险。可见光和红外分别校准，具体规则见[注册与校准](docs/06-enrollment-and-calibration.md)。
- **候选审计**：查看候选来源、合同和资产状态；任务适配器、文件及当前SoC/CANN检查通过后即可在候选测试入口运行，不受数值或数据集成绩白名单限制。完整数据集比较从模型矩阵启动，见[API合同](docs/03-api-contracts.md)和[验证分析](docs/08-validation-and-results.md)。
- **系统状态**：查看 API、CANN、PyACL、NPU 和摄像头状态。`Health: Alarm` 是诊断字段；具体的 ACL 崩溃、设备重置和资源释放错误仍需停止相关测试。

摄像头先通过`GET /api/cameras`确认设备，再以打开会话和帧响应核对实际尺寸、格式及物理ID。实时分析串行请求同帧事务，服务端按协商帧率采集到FIFO，队列满会明确停止；用户重试时重建摄像头会话。切换设备、分辨率或离页会释放相应会话，详见[摄像头与实时分析](docs/04-camera-and-live-analysis.md)。

## 模型资产与离线研究

源码包不包含模型二进制。运行时从受信的板端资产目录读取 `models/om/`；`models/registry.json` 保存默认模型、按8T/20T选择的制品路径及`runtime_candidate_ids`引用的任务适配信息，不是质量白名单。CCNet和五个canonical CompNet的mixed-FP16 OM按各自manifest核对字节数与SHA-256；板卡或CANN未知、目标档缺失或跨档复用都会拒绝运行。控制器上的本地文件不是公开来源复现证据，模型二进制保持Git忽略，独立资产包须核验来源和许可。

当前不自动从 GitHub、Hugging Face 或其他远程服务下载模型。板端或受控资产包提供 OM 后，先按 `om_manifest.json` 核对字节数和 SHA-256，再运行：

```bash
python -m palmprint_workbench.tools.verify_assets --strict
```

`zhouxzh/ascend310-palmprint`的`models/single-palm-v001/`历史归档包含PicoDet ONNX、20T OM和评测证据，固定revision为`851fcb862e61970838fda639503c772a962910ff`，稳定tag为`case4-single-palm-v001-20261123`。该仓库只作为用户自行管理的外部资产位置；本源码版本不包含上传凭据，也不把远程可下载性当作上游再分发授权。按人工评测结论，当前程序保留8个letterbox检测器，其中新增NanoDet仅供人工测试，数值与任务质量限制见[模型目录](docs/07-models-data-and-training.md)，direct-stretch检测器已从源码清单、转换输入和运行矩阵中删除。

五个 CompNet 的分档OM路径、字节数、SHA-256、许可证和`validation_pending=true`状态以`candidate_manifest.json`及对应板端资产清单为准；`om_manifest.json`保留早期CCNet-only发布快照，不能替代当前双档运行时合同。下载和文件哈希通过只说明技术可运行，不说明稳定性、数值一致性或数据集质量已通过。

离线数据集和 benchmark 不是工作台启动依赖。研究人员必须按 `dataset_manifest.json` 手动下载、解压并校验归档；详细协议和指标见 [验证与结果分析](docs/08-validation-and-results.md)。正式源码包中的离线入口为：

```bash
python -m palmprint_tools.offline.benchmark audit --dataset tongji
python -m palmprint_tools.offline.benchmark audit --dataset polyu --spectrum B
```

真实掌纹图像、数据集、模板和运行报告不得进入 Git 或截图；`ui_smoke_5_20_1` 只能验证界面和报告链路，不能作为正式精度排名。

### 全候选分任务测试

`candidate_manifest.json`保留完整31项研究审计；[registry](models/registry.json)声明`ccnet`和五个CompNet的任务适配入口，只有对应文件及当前SoC/CANN检查通过时才可运行。`candidate_runtime_manifest.json`当前有6项异构运行时模型，覆盖双输入比较、特征、静脉分类和掌心/拒绝分类等任务；它们通过各自任务适配器独立运行，不进入身份模板通道。其余候选因没有可复现NPU资产、来源或许可不完整，或属于SDK/代码任务，继续保留审计记录供后续复核。使用下面的入口生成完整静态审计和脱敏状态索引：

```bash
python -m palmprint_tools.offline.candidate_campaign inventory --all
python -m palmprint_tools.offline.candidate_campaign local --all
python -m palmprint_tools.offline.candidate_campaign report --all
```

Embedding、classifier、ROI、掌静脉和 SDK/代码使用不同测试契约。`audit_pass`只表示来源、契约和当前声明资产通过静态检查，不表示板端 ACL、数值、质量或生命周期通过；缺少权重、固定 revision 或许可的候选保留对应审计状态。EDCC 只作为 CPU 离线基线，SDK/云服务不进入 NPU registry。

工作台提供完整的“模型测试”页面。页面通过`GET /api/model-inventory`合并运行时模型、letterbox检测器、31项审计候选和6项当前异构运行时模型；不可用模型保留在矩阵中并显示资产、字节、SHA-256和原因。可运行状态与数值、数据集结果分别展示，任一质量结果都不被写成运行前置白名单。

`test`模式允许上传匿名测试图像调用候选运行；兼容入口与测试入口执行同一检查流程：

```bash
curl --fail http://127.0.0.1:7860/api/model-inventory
curl --fail -F candidate_id=ppnet -F image=@<anonymous-image> \
  http://127.0.0.1:7860/api/test/candidate-runs
curl --fail -F candidate_id=ppnet -F image=@<anonymous-image> \
  http://127.0.0.1:7860/api/candidate-runs
```

双输入比较器必须额外提供`reference_image`。6项候选按各自输入输出契约运行；一次成功NPU推理只表示该次运行完成，不代表识别准确率、数值一致性或数据集质量。`POST /api/comparisons`同样开放，从模型矩阵选择任务适配、文件与当前板卡均就绪的embedding模型执行数据集比较。详细矩阵和边界见[模型目录与合同](docs/07-models-data-and-training.md)。

板端执行实际NPU smoke时，目标用户、地址和发行目录由操作者显式确认；先手动激活conda/CANN，再逐候选运行并保留诊断：

```bash
ssh USER@HOST
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
cd <release-root>
python palmprint_tools/board/collect_npu_trace.py --label <candidate-id> --interval 1 -- \
  python -m palmprint_tools.offline.candidate_campaign board \
  --candidate <candidate-id> --image <roi-image>
python palmprint_tools/board/acl_lifecycle_probe.py --model <candidate-id> \
  --image <roi-image> --cycles 10
```

每次只运行一个候选。报告位于被忽略的`reports/candidates/`；出现`139`、`err_ret=-512`、设备 reset、LPM/AICore/RAS 增量、清理失败或资源残留时停止该候选并记录问题，不修改`models/registry.json`或模板。

## 常见故障

- **PyACL 不可用**：在启动服务的同一个 shell 中重新加载 conda 和 CANN，确认 `python -c "import acl"` 成功；不要添加 CPU fallback。
- **模型不在下拉框**：确认`PALMPRINT_PROFILE=test`且服务启动成功，再检查`/api/bootstrap`中的`runnable`、`runtime_reason`、registry、OM文件字节数和SHA-256，以及当前SoC/算力档/CANN是否匹配。质量指标不应被当作模型文件缺失的原因。
- **摄像头画面卡顿、热插拔后打不开或分辨率缺失**：先关闭预览，确认新设备出现在 `GET /api/cameras`，再刷新页面并重新打开；检查 V4L2 节点、MJPG 格式、实际帧尺寸和占用进程。预览采用串行约 80 ms 间隔，且旧会话的延迟关闭请求会被忽略；若设备句柄在拔插时失效，服务会自动重建一次。仍失败时手动停止占用设备的进程，记录 HTTP 响应和服务日志后再重试。
- **服务健康但识别失败**：检查 CANN 环境、OM 文件 SHA-256、输入契约和服务日志；健康接口不代表完成推理 smoke。
- **识别结果与预期不符**：检查`threshold`、`threshold_source`、`calibration_status`以及Top-K候选。阈值缺省时可能来自模型清单或匹配的运行时校准；显式请求值覆盖缺省值并标记为未校准。降低阈值会增加误接受风险，不能据此宣布质量通过。
- **提示ROI清晰度不足**：当前清晰度下限为`30.0`；结果摘要会显示本帧清晰度。通常保持手掌稳定约1秒后再等待3秒识别周期；严重运动模糊、过暗、过曝或手掌区域错误仍会被拒绝。
- **手背被识别成人员**：单类别检测器只负责手掌框，不能分辨掌心/手背。确认识别请求显式设置了`use_palm_gate=true`，并检查所选掌心/拒绝分类器（EfficientNet-B0、LCNet-100或NanoDet ShuffleNetV2）。页面显示可编辑的`palm_gate_threshold`，请求显式携带该值；低于门限时返回`not_palm`且不查询模板，不再套用隐藏的第二层掌心门槛。低掌心阈值可做教学比较，但会提高手背或非掌心区域通过的误接受风险。门禁通过后，身份分单独与身份阈值比较，不与掌心概率加权融合。`use_palm_gate=false`会明确跳过该判断，不能把跳过后结果解释为掌心已确认。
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
| `GET /api/bootstrap` | 当前可运行NPU模型、检测器、数据集和前端启动信息 |
| `GET /api/candidates` | 31项候选的完整审计状态 |
| `GET /api/model-inventory` | 运行时模型、检测器、审计候选和候选运行时的完整并集 |
| `POST /api/test/candidate-runs` | 上传匿名输入运行任务适配的异构候选 |
| `POST /api/candidate-runs` | 候选运行兼容入口，执行相同检查 |
| `GET /api/cameras` | 摄像头节点、格式和分辨率 |
| `POST /api/recognitions` | 上传图像并执行 NPU 识别 |
| `/api/enrollment-sessions/*` | 注册样本和模板 |
| `GET /api/captures` | 查看内测图片归档索引 |
| `GET /api/captures/{capture_id}/original` | 查看归档原图 |
| `GET /api/captures/{capture_id}/roi` | 查看归档 ROI |
| `POST /api/comparisons` | 对可运行的embedding模型启动数据集比较 |
| `/api/comparisons/{id}` | 查询比较状态并下载生成的报告 |

详细的模型、数据集、转换、性能和板端证据见编号文档；本 README 不复制历史日志或基准表格。
