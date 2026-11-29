# 04 - 发布与人工测试清单

## 版本状态

- [x] 源码入口为 `palmprint_workbench`。
- [x] 不提供 setup、启动、同步或诊断 shell 包装器。
- [x] 生产接口只使用 NPU/mixed_fp16。
- [x] 生产识别链固定为 CCNet；原六个 manual-test embedding 候选保留为离线验证资产。
- [ ] 九个候选运行模型完成人工功能验收，其中包含六个恢复候选和三个掌心/拒绝分类器。
- [ ] 五个 CompNet 完成人工功能验收。
- [ ] 五个 CompNet 完成后续稳定性和生产准入复核。

当前发布状态为`manual_review_required`：13个检测器、31项候选元数据、9个只读人工运行时候选和3个掌心/拒绝分类器已完成资产校验，但真实C922和操作员流程尚未验收。

20T人工审核候选入口：

```text
http://192.168.11.24:7860/
```

当前版本的详细恢复和测试快照见[历史发布审计](archive/41-case4-release-preparation-20261127.md)。最终发布必须从人工确认后的固定Git commit重新生成，不能把当前离线预检部署当作可复现发布证据。

当前版本冻结。人工测试期间不升级依赖、驱动、CANN、应用版本、APP_VERSION或release ID。

## 本地门禁

```bash
python -m compileall -q app.py palmprint_workbench tools
python -m pytest -ra tests
cd frontend
npm ci
npm test
npm run build
cd ..
python -m tools.board.verify_frontend_assets --dist frontend/dist --strict
python -m palmprint_workbench.tools.verify_assets --strict
```

确认 `release_manifest.json`、`om_manifest.json`、registry 和候选清单的哈希与当前源码一致。

## 手动同步

源码包和板端资产包分开同步，使用明确的 `USER@HOST`、版本目录和 `rsync`，不使用 `--delete`。排除 `data/`、模板、报告、缓存、模型构建目录和 `.env`。

板端手动启动：

```bash
source /usr/local/miniconda3/etc/profile.d/conda.sh
conda activate ascend
export PYTHONNOUSERSITE=1
source /usr/local/Ascend/ascend-toolkit/set_env.sh
cd <release-root>
export PALMPRINT_ROOT="$PWD"
export ACL_PYTHON_SITE=/usr/local/Ascend/ascend-toolkit/latest/python/site-packages
export PYTHONPATH="$PALMPRINT_ROOT:$ACL_PYTHON_SITE${PYTHONPATH:+:$PYTHONPATH}"
export PALMPRINT_PROFILE=manual_test
unset PALMPRINT_REQUIRE_TEMPLATE_ENCRYPTION
unset PALMPRINT_TEMPLATE_KEY_FILE
unset PALMPRINT_TEMPLATE_DIR
python -c "import sys, acl; print(sys.executable); print(acl.__file__)"
python -m palmprint_workbench.tools.verify_assets --strict
python -m palmprint_workbench.api --host 0.0.0.0 --port 7860
```

## 启动检查

- [ ] `/api/health` 返回服务、运行时、模型和模板 readiness。
- [ ] `/api/bootstrap` 在生产profile只返回生产准入的CCNet；人工测试profile若启用，必须显式列出其可用模型。
- [ ] `/api/candidate-runtimes` 返回9个离线人工审核候选，且所有OM路径、字节数和SHA-256有效。
- [ ] 三个`palm_reject_*`候选显示为分类器，具备416×416输入合同和人工测试状态。
- [ ] CompNet显示`manual_test_pending=true`。
- [ ] `/api/candidates` 只读，不能启动候选比较任务。
- [ ] 首页和静态bundle加载成功。

## 六模型人工测试

每个模型都执行并记录：

- [ ] 模型切换和 canonical ID；
- [ ] 上传合成 ROI/匿名测试图识别；
- [ ] 三个模板注册；
- [ ] 同 namespace 查询和命中；
- [ ] 删除模板并确认为空；
- [ ] 服务重启后的模板状态；
- [ ] OM SHA-256、HTTP 状态、耗时和进程状态。

内测模板是发行目录内的明文 `PWST1` embedding 特征；图片归档位于 `data/captures/`，包含原图、ROI 和 JSON 索引。连续预览帧不保存，删除模板不会删除图片证据。`data/` 和 `reports/` 必须排除在 Git、HF 和源码同步包之外。当前版本不启用加密，也不区分 profile；切换到未来生产版本前应另行设计隐私和密钥策略。

人工测试数据检查与清理：

```bash
find "$PALMPRINT_ROOT/data/captures" -type f
rm -rf "$PALMPRINT_ROOT/data/captures"
rm -rf "$PALMPRINT_ROOT/data/templates"
```

以上删除只允许操作者手动执行，服务不会自动清理历史图片。

## 九候选模型人工审查

`/api/candidate-runtimes` 只提供只读候选清单，HTTP候选执行固定返回409。人工审查通过离线工具完成并逐项记录：

- [ ] Holzweber ResNet18；
- [ ] Holzweber MobileNetV2；
- [ ] Holzweber ROI-LANet；
- [ ] Lin-Dxin ResNet18 pair；
- [ ] PPNet；
- [ ] Kenan掌静脉CNN；
- [ ] 掌心/拒绝分类器EfficientNet-B0；
- [ ] 掌心/拒绝分类器LCNet-100；
- [ ] 掌心/拒绝分类器NanoDet ShuffleNetV2。

每个候选记录OM路径、SHA-256、输入合同、输出解释、人工样本、耗时、失败现象和最终保留/删除决定。候选结果不得自动修改生产registry。

## 触摸屏和摄像头

- [ ] 在 1280×720、1024×768、375×812 检查四页布局。
- [ ] 按钮、状态文本、错误提示和刷新操作不重叠或溢出。
- [ ] `/api/cameras` 返回实际节点和分辨率。
- [ ] 1280×720 MJPG 连续预览 100 帧。
- [ ] 拍照识别、关闭预览、设备释放、再次打开均成功。

## 失败处理

遇到识别失败、模板不可见、摄像头无法释放、服务意外退出、ACL 异常、设备 reset、模板损坏或 SHA 不一致：

1. 停止当前模型测试；
2. 保存时间、模型 ID、PID、HTTP 响应和脱敏报告摘要；
3. 不升级任何依赖、驱动、CANN 或应用版本；
4. 回退到 CCNet 并建立问题记录；
5. 等人工测试阶段结束后，再规划下一版本修复。

`Health: Alarm` 只作为设备诊断字段，不能单独判定失败；具体运行时异常按上述流程处理。

## 回滚

只停止确认过的新服务 PID，切换上一份已核验源码目录；不删除模型、数据集、模板或报告。回滚后重新检查 `/api/health`、`/api/bootstrap` 和首页。

## 发布结论

人工测试完成前，本版本只称为“manual test release”。所有结果写入脱敏人工测试摘要；人工通过后才另行更新准入证据、release manifest 和版本号。

## 全候选测试清单

- [ ] `candidate_manifest.json` 31 项均有静态审计记录。
- [ ] 每项已记录固定 revision、许可证、输入输出契约和资产 SHA-256，或明确 `blocked_*`/`not_applicable` 原因。
- [ ] embedding、classifier、ROI、掌静脉和 SDK/代码使用各自 adapter 与质量指标。
- [ ] 具有 OM 的候选在 Ascend 310B4 / 8T 上完成单候选 ACL smoke；不在本地伪造板端结果。
- [ ] 可运行 NPU 候选完成 10 次生命周期和资源回落检查。
- [ ] 记录温度、功耗、NPU 内存、大页、Health、退出码、dmesg 和 LPM/AICore/RAS 增量。
- [ ] `reports/candidates/<candidate-id>/<run-id>/` 产生完整报告，`reports/candidates/index.json` 覆盖 31 项。
- [ ] 生产 registry、前端模型列表和模板 namespace 未因候选测试自动改变。
- [ ] 2026-09-10 staging direct smoke：CCNet 及五个 CompNet 的 OM 校验、有限输出和直接 ACL 生命周期通过；但 CCNet 诊断 trace 发现新增 `err_ret=-512`/driver cleanup，完整诊断门禁阻断，详见 `docs/evidence/candidate-campaign-20260910.md`。
- [x] 2026-09-11 正确加载 CANN 后重测：六个实际运行候选均完成 10/10 独立 ACL load/run/close，输出有限且 reset/finalize 返回 0；六个诊断 trace 均发现同一 `err_ret=-512`/driver cleanup 事件，因此最终诊断准入阻断，未替代数据集质量和性能门禁。

编排入口：

```bash
python -m tools.offline.candidate_campaign inventory --all
python -m tools.offline.candidate_campaign local --all
python -m tools.offline.candidate_campaign report --all
```

板端地址为 `192.168.8.178` 时，先手动激活 conda/CANN，再用 `tools/board/collect_npu_trace.py` 包裹单候选命令。报告中出现 `139`、`err_ret=-512`、设备 reset、资源清理失败或无法解释的残留时，停止该候选，回退 CCNet 并保持版本冻结。
