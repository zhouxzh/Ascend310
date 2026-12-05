# 当前在线开发板OM复测记录

## 结论

本记录来自2026-11-30当前在线板，不是历史报告重述。两块板均能通过`npu-smi`、CANN source和`import acl`环境门，但当前直接ACL生命周期探针在`acl.rt.set_device`阶段返回`507033`，没有进入OM加载、模型执行、数值或性能门。

因此本次没有任何模型获得`observed-pass`的OM加载或推理结论。失败层是`device/runtime initialization`，不是某个模型的ONNX合同或任务质量失败。继续批量转换或循环加载会重复同一设备层错误，应先处理设备资源和运行时状态。

## 板端事实

| 板 | SoC/档位 | CANN | 驱动 | Python环境 | Health | NPU内存 | 大页 | 当前结论 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `192.168.1.106` | Ascend310B4 / 8T | 8.0.0 | 25.2.0 | `ascend` 3.9.25，`PYTHONNOUSERSITE=1` | Alarm | 3336/15610 MB | 15/15 | `acl.rt.set_device=507033` |
| `192.168.1.105` | Ascend310B1 / 20T | 8.0.0 | 25.2.0 | `ascend` 3.9.25，`PYTHONNOUSERSITE=1` | Alarm | 22785/23673 MB | 15/15 | `acl.rt.set_device=507033` |

`Health: Alarm`不是本次停止条件；实际停止条件是两块板的具体`507033`。20T板同时存在93% NPU内存占用和100%大页占用，需先识别并清理既有服务/进程后再重试。8T板内存占用较低，但同样在设备设置阶段失败，不能把问题仅归因于20T内存。

## 测试输入和资产

本次8T探针使用8T资产根`palm-handed-20261116`中的OM；20T探针使用20T `case4-manual-review-20261127`发行目录中的OM。两者都是板端既有offline/debug资产，不能仅凭物理路径证明OM是在该板生成；逻辑生成档位以[OM制品清单](../12-om-inventory.md)和各manifest为准。
测试使用板端已有的`offline/debug`发行资产和合成ROI输入，未从本地控制器复制模型或源码，不属于公开GitHub/Hugging Face固定来源复现。当前CompNet Tongji OM在20T部署目录的manifest中核验为：11130543 bytes，SHA-256 `b412804c403d4dc30e251a7382e1d27efe666a7595954187c762c8c3b9400d8d`。8T同一OM也在其本地资产包中核验为同一哈希。

| 板 | 探针 | 输入 | cycles | 原始报告 | 本地SHA-256 |
| --- | --- | --- | ---: | --- | --- |
| 8T | `acl_lifecycle_probe.py` | 合成灰度ROI `synthetic_roi.pgm` | 10 requested / 1 attempted | [8T JSON](board-refresh-20261130/board-8t-compnet-tongji-acl-lifecycle.json) | `168e3bbe6463b70be8ee7c7022dbd7ec699667cba7567f2c4e80ac4c67d2cff7` |
| 20T | `acl_lifecycle_probe.py` | 发行目录合成ROI `synthetic_runtime_probe.pgm` | 10 requested / 1 attempted | [20T JSON](board-refresh-20261130/board-20t-compnet-tongji-acl-lifecycle.json) | `b07ea926e78ac28d65fd1f9706280de1d22428ac8076dc5b51b361affcc9674f` |

两份报告均明确`contains_biometric_data=false`。探针在创建runner前失败，`active_runners=0`，`acl_finalize`在set-device失败后返回0；这证明探针按失败路径清理了ACL进程状态，不证明设备已恢复可用。

## 覆盖范围

因为失败发生在共享设备初始化层，本次未对40个当前模型逐个重复OM加载。当前结果应理解为对两块板、当前CANN/驱动/设备状态的代表性设备门测试：

- 20T的CompNet Tongji代表探针：`blocked`，未进入模型加载；20T内存和大页压力是需要优先排查的环境事实。
- 8T的CompNet Tongji代表探针：`blocked`，未进入模型加载；8T设备层也复现同一错误。
- 其他模型：本次`untested`，不能继承代表探针的模型失败，也不能写成通过。
- 历史OM、ACL和任务指标仍按其原硬件、软件、输入和制品合同保留，见[分层验证与结果](../08-validation-and-results.md)和[功能证据索引](../11-evidence-index.md)。

## 当前资源阻塞

20T复测前发现用户进程`PID 24302`仍在运行约28分钟：`python scripts/convert_ace1_nanodet_offline_bundle.py --manifest bundle.json --inputs inputs/onnx --output reports/20t --soc Ascend310B1 --tier 20t`，并存在多个Python forkserver。`npu-smi info -t usages`显示NPU内存约93%、大页15/15。该任务属于已有用户转换工作，本次未终止；因此20T后续模型测试保持blocked，不把资源占用归因到任何单个模型。

8T无用户Python业务进程；重启后重新执行CompNet Tongji最小探针，仍在`acl.rt.set_device=507033`停止，说明8T也需要独立的设备/驱动/CANN层排查。重启后报告见[8T重启后JSON](board-refresh-20261130/board-8t-compnet-tongji-reboot-acl-lifecycle.json)，SHA-256为`34fcba59cfdadffa454415ebf46c7a2f521cbc0fc3ba5c4cd6cb2a0adb4084e5`。

## 8T设备健康错误

重启后8T `npu-smi info -t health -i 0 -c 0`记录：`80E3A203`（LPM，Chip Hardware，获取当前电流异常）和`80F18003`（DDRA，RAS State，内部配置错误）。重启后的`dmesg`还记录`DRV_LPM_FAULT`、`desc: [lpm get current error]`、blackbox LPM exception及资源释放告警。`Health: Alarm`不是单独阻断依据；这些具体LPM/DDRA错误和重复的`acl.rt.set_device=507033`才是当前8T停止条件。

在LPM/DDRA设备健康问题由板卡维护或驱动诊断处理前，不继续ATC批量转换、OM加载或任务测试，不使用CPU回退或强制设备重置替代证据。

## 恢复前置条件

1. 在20T板先识别占用NPU内存的业务进程、服务PID及大页占用；不批量杀Python，不使用设备重置绕过证据。
2. 在两块板分别采集`npu-smi info`、`npu-smi info -t usages`、设备节点、内核日志和当前服务命令行，保存设备层证据。
3. 确认没有运行中case服务或遗留ACL进程后，在同一`ascend`/CANN shell重跑最小`acl_init`/`aclrtSetDevice`探针。
4. 设备层恢复后再按模型分批执行：OM哈希核验、单次加载、10次生命周期、数值输入和任务测试；8T与20T报告分开。
5. 若仍返回`507033`，按`device -> driver/CANN -> model-load`分层登记，不改用CPU或另一块板替代。

这份记录不宣称当前版本发布通过，也不修改模型准入状态。

## 五个CompNet逐模型探针

两块在线板对当前五个CompNet都执行了10周期请求；每个模型只完成第1周期即在`acl.rt.set_device=507033`失败，没有模型加载、推理或数值结果。以下逐模型报告是设备层复测证据，不是模型质量结果。

| 板档 | 模型 | requested/attempted | 设备错误 | 本地报告SHA-256 |
| --- | --- | ---: | --- | --- |
| 20T | compnet_iitd_460 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `206eddb153966e90e39e560032ffc675482444cecf249deb9fec2ea2b7e591e3` |
| 20T | compnet_rest_358 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `e0fc6198594f2511bede44dcd0eb8b97de1d7f0efdc4896a700aa2d3b06f99f2` |
| 20T | compnet_tongji_600 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `6176dc9f3509a5116d7bc440830dc9754025540e416cfb500015742fa27ed728` |
| 20T | compnet_xjtu_flash_200 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `118a251ed9f178543bd8eda85f5ee87c093e01e0aac10eba6af65f4f6c919d6c` |
| 20T | compnet_xjtu_natural_200 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `2c51f77e03148f4fc2613d46ae7c898624eca8ac0ee612be06dccc93a89038a2` |
| 8T | compnet_iitd_460 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `1de701ef0c727e5d7df2527c94bd6323004f7fdd889ed827c1a55a930081b44f` |
| 8T | compnet_rest_358 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `751b55d35023f62b9de479b58b4979e16fdb106bc5ba498205d9d34f2e8ac92e` |
| 8T | compnet_tongji_600 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `9bbcf987dcb3f8b3dedfe313a6cc4ea65ceb9e939c2e2c5707579eff285259c2` |
| 8T | compnet_xjtu_flash_200 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `42da143b0be5927d13f51d1eccf56d1f2c9436dbd4ff22d78b6b663f9a537631` |
| 8T | compnet_xjtu_natural_200 | 10/1 | `RuntimeError: acl.rt.set_device failed: 507033` | `aa6f136c6db2a4ddf9a38e7250f1a6a69dadbd2c25fb5965a2e66eabdadd73ef` |

其他当前模型在同一设备门失败后没有继续执行，状态为`untested`；不将五个CompNet的共享设备失败扩大为所有模型失败。
