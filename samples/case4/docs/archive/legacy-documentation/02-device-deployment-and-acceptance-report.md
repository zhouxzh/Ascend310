> 旧版综合文档快照：仅供溯源，不作为操作指南。按功能查阅[工程文档索引](../../00-document-index.md)。

# 02 - 设备部署与人工功能验收

## 验收范围与当前状态

本文定义待执行的部署与验收方法，不记录本轮不存在的板端测量。当前`release_manifest.json`为`manual_review_required`、`git_revision=null`、源码归档`pending`，只能称为offline/debug人工测试版本，不能声称已完成固定来源发布。

Ascend310B4 / 8T与Ascend310B1 / 20T必须分别保存环境、模型、模板、校准、任务质量和性能证据；registry中有两档准入元数据不等于两档当前端到端验收都通过。历史smoke不能替代当前工作树回归，历史问题与回归证据见[测试问题台账](../../05-troubleshooting.md)。

板端统一使用conda `ascend`、Python 3.9.25和`PYTHONNOUSERSITE=1`，在启动shell中加载CANN。板端不需要Node.js，不自动安装依赖、联网下载、转换模型或构建EDCC。当前服务无HTTP身份认证，仅用于受信隔离网络；明文模板和图像使其不适合未经隐私审查的生产部署。

## 来源与目录预检

正式发布须从公开GitHub固定commit获取源码、从Hugging Face固定revision获取模型，默认镜像为`https://hf-mirror.com`。核验许可证、字节数、SHA-256及源码干净状态。作者本地源码/资产经`scp`或`rsync`复制只算明确标记的offline/debug例外，不算发布来源验收。

启动目录必须为`/home/HwHiAiUser/Documents/Ascend310/deployments/case4/<tier>/<release-id>/`的已确认绝对路径。先识别旧服务PID、端口、资产和回滚位置，不移动运行中目录。源码与模型资产分开管理；同步不使用`--delete`，排除`data/`、`reports/`、秘密配置和模型二进制。

`PALMPRINT_ROOT`保存源码及运行状态；若使用外部资产包，设置`PALMPRINT_MODEL_ASSET_ROOT`到按档位隔离的资产根，其下应有`models/registry.json`和registry声明的OM。未设置时使用发行目录。不要把外部资产根设成`models/om`本身。

## 手动启动与停止

以下仅由操作者在目标板执行。先将`<tier>`和`<release-id>`替换成实际目录并核对解析后的绝对路径；禁止原样运行占位符。

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
export RELEASE_ROOT=/home/HwHiAiUser/Documents/Ascend310/deployments/case4/<tier>/<release-id>
cd "$RELEASE_ROOT"
export PALMPRINT_ROOT="$RELEASE_ROOT"
export ACL_PYTHON_SITE=/usr/local/Ascend/ascend-toolkit/latest/python/site-packages
export PYTHONPATH="$PALMPRINT_ROOT:$ACL_PYTHON_SITE${PYTHONPATH:+:$PYTHONPATH}"
export PALMPRINT_PROFILE=manual_test
python -c "import sys, acl; print(sys.executable); print(sys.version); print(acl.__file__)"
python -m palmprint_workbench.tools.verify_assets --strict
python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
```

启动前确认`PALMPRINT_MODEL_ASSET_ROOT`的现有值符合该档位；有意采用发行目录模型时才取消该变量。资产检查失败即停止，不以CPU回退。生产profile需在独立进程启动前设置`PALMPRINT_PROFILE=production`，不能通过请求临时更改profile。

前台服务用Ctrl+C停止；后台服务只对已经确认命令行、目录和监听端口的PID发送正常终止信号，不批量终止Python。停止后检查进程、端口和摄像头释放。回滚保留模型、模板和报告，仅切换到已核验的版本目录后重新检查服务。

## HTTP与识别验收

在另一个目标板终端检查：

```bash
curl --fail http://127.0.0.1:7860/api/health
curl --fail http://127.0.0.1:7860/api/bootstrap
curl --fail http://127.0.0.1:7860/api/candidates
curl --fail http://127.0.0.1:7860/api/candidate-runtimes
curl --fail http://127.0.0.1:7860/
```

health只提供readiness与既有smoke状态，不主动证明本次NPU推理。bootstrap在`production`只列CCNet；在`manual_test`额外列出合同和OM完整性通过的五个CompNet，保留`manual_test_pending=true`。CCNet输出2048维，CompNet输出512维；运行不要求板端同时存有ONNX/checkpoint。

逐模型执行：

1. 核对canonical ID、`npu/mixed_fp16`、OM SHA-256和namespace。
2. UI选择左掌，自动采集5张合格样本；同一人员再选择右掌，独立采集5张，不能以“三样本注册”代替当前自动流程。
3. 查询两掌记录，确认`person_id:left/right`、每掌样本数和`nanodet_palm_bbox_v1`管线；识别时记录候选及真实outcome，不预设命中。
4. `production`无匹配校准时确认`candidates_only`；`manual_test`确认默认身份阈值0.60、显式最小0.50，掌心门下限0.15、身份检索门0.35，不把这些默认值称为测得准确率。
5. 删除本次测试的一掌，确认另一掌仍在，且删除掌关联的注册图像和索引已经移除；重启后复核。

模板namespace为`<model_id>__npu__mixed_fp16`。`data/templates/`为明文`PWST1`，`data/captures/`保存入选注册样本和用户主动识别归档。连续预览和自动注册拒绝帧默认不保存；显式开启检测调试采集时另有有界`reports/debug/detector/`证据，不能再声称所有预览场景绝不落盘。删除模板会同步清理关联注册原图、ROI、元数据和采集索引，不等于清空所有独立识别图像。

不提供递归删除命令。清理通过UI逐掌确认，核对具体关联记录；需保留的授权证据由操作者先脱敏归档。迁移`data/`须单独审核隐私、空间、模型/ROI合同及保留期限，不随源码自动复制。

## 候选测试接口验收

候选清单为只读元数据，不修改生产registry。旧`POST /api/candidate-runs`固定409；新`POST /api/test/candidate-runs`仅在`manual_test`下按候选合同执行受控测试，生产profile必须拒绝。候选分类器、双输入、ROI和掌静脉网络不能伪装成生产embedding。逐项记录模型、输入、输出解释、状态码、耗时和失败原因，测试成功不自动晋升。

## 前端与摄像头验收

在1280×720、1024×768、375×812检查系统状态、识别、注册和候选页面，确认长状态不越界、按钮可触摸、错误可恢复、API离线不显示伪造模型。截图仅使用合成ROI及匿名模板，不提交真实生物特征。

通过`/api/cameras`核对物理ID、模态和光谱，分辨率以实际打开合同和帧响应为准，不把advertised列表当成实测。优先MJPG，串行读取；计划连续检查100帧并记录首帧、间隔、实际尺寸/格式。验证拍照、关闭、释放、重新打开、旧会话不能关闭新会话、切换分辨率与热插拔后恢复。当前全帧管线为检测框ROI，不使用旧固定框校准接口。

## 验收记录与停止条件

每档、每模型记录环境版本、源码commit或明确offline/debug状态、模型revision、OM路径/字节数/SHA-256、profile、输入合同、HTTP摘要、namespace、逐掌样本数、摄像头实际合同、PID和板端报告路径。分别标注静态检查、ACL、数值、任务质量、性能、UI和硬件证据。

遇到哈希不匹配、ACL异常退出、139、设备reset、资源残留或摄像头无法释放，停止该项测试并保留原始证据到板端`reports/`，在台账中登记，不升级驱动/CANN或静默回退。`Health: Alarm`仅记录，不能单独作为通过或失败依据。当前指南没有新增板端结果；完成验收前不得勾选[发布检查表](04-release-checklist.md)的实测项。
