# OM制品与算力档位清单

## 命名规则

OM的物理文件名、registry、部署目录和资产包已统一使用档位+CANN后缀；历史归档中的旧文件名只作为快照保留。文档和结果报告继续使用同一逻辑制品名：

```text
<model_id>__<generated_tier>__cann<major.minor.patch>__<precision>.om
```

例如：`compnet_tongji_600__8t__cann8.0.0__mixed_fp16.om`。逻辑名不替代物理文件名；两者必须同时记录。不能只写`cann8`而丢失补丁版本；若实际只知道主版本，写`cann8.x.unknown`。每份报告还要区分：

- `generated_tier`：ATC生成OM时使用的SoC/算力档位；
- `asset_tier`：资产包按哪个档位保存或发布；
- `tested_tier`：本次ACL/API测试使用的板卡档位；
- `generated_cann`：ATC生成OM时使用的CANN Toolkit版本，例如`8.0.0`；
- `tested_cann`：本次加载/测试进程实际source的CANN版本。

只知道部署目录或测试板档位时，不能反推`generated_tier`；只知道板端当前CANN时，也不能反推历史OM的`generated_cann`。来源不完整写`unknown`，不能把20T生成的OM自动当作8T可运行，也不能把CANN 8生成的OM自动视为其他CANN版本的制品。

## 身份embedding OM

运行时模型必须按当前板卡档位选择制品。`models/registry.json`中的CCNet和`candidate_manifest.json`中的五个CompNet分别声明8T与20T路径，不能把某一档的文件复制到另一档目录后继续使用。

| 模型族 | 8T制品 | 20T制品 | 当前证据边界 |
| --- | --- | --- | --- |
| CCNet | `ccnet_8t_cann8.0_mixed_fp16.om` | `ccnet_20t_cann8.0_mixed_fp16.om` | 两档ATC和ACL smoke已有记录；发布时仍按最终资产哈希复验 |
| CompNet | `compnet_*__8t__cann8.0.0__mixed_fp16.om` | `compnet_*__20t__cann8.0.0__mixed_fp16.om` | 数值、任务质量和性能分别判定；PolyU异常仍按问题台账处理 |
| 其他历史文件 | `palm_ccnet__8t__...`等 | 同名规则或历史目录 | 仅作为历史兼容或归档证据，不是当前分档选择依据 |

`runtime_spec_for_board()`在创建ACL adapter前按观测档位选择OM；板卡或CANN未知、目标档缺失、字节数或SHA-256不符时均拒绝运行。文件名后缀不能替代ATC生成记录。

## 检测器OM

活动检测器共有8项，但档位信息必须按逐文件来源记录：

| 逻辑制品范围 | 当前状态 |
| --- | --- |
| 7个PicoDet LetterBox | 历史20T单类评估有逐模型AP和计时；部分8T资产/批量smoke存在；不能把20T生成版本当作8T生成版本 |
| `nanodet-plus-m-320-palm__8t__cann8.0.0__mixed_fp16.om` | `detector_manifest.json`物理路径和SHA明确带`8t`；当前8T只有单图人工smoke，原始数值门未通过 |
| `nanodet-plus-m-320-palm__20t__cann8.0.0__mixed_fp16.om` | 20T资产/历史报告有制品，但当前逐项生成来源和结果必须按对应OM哈希核对；不能用8T文件替代 |
| legacy NanoDet 18项 | 只保留历史聚合证据，逐模型原report缺失；不作为当前活动检测器 |

检测器输入输出、AP、数值门和历史批次见[模型数据与训练](07-models-data-and-training.md)及[验证与结果](08-validation-and-results.md)。

## 异构候选与掌心分类器OM

`candidate_runtime_manifest.json`当前保留6个异构候选，并为多数条目声明`tier=8T`，逻辑名应加入`__8t__cann8.0.0__mixed_fp16`；若manifest没有生成CANN字段，逻辑名的CANN部分只能写`cann8.x.unknown`，不能假定当前CANN就是生成版本。掌心/拒绝分类器同时有基础20T条目和8T `artifact_variants`，必须以实际选中的artifact对象为准，不能只看候选ID。

| 逻辑制品组 | 档位规则 | 当前状态 |
| --- | --- | --- |
| Lin-Dxin、PPNet、Kenan | manifest声明8T，CANN生成版本未逐项记录（`cann8.x.unknown`） | 当前保留的历史8T异构OM；质量门大多`not_run`，当前8T复测未进入ACL |
| EfficientNet-B0、LCNet-100、NanoDet ShuffleNetV2 | 20T基础制品与8T variant分开；CANN生成版本以artifact记录为准，未记录时写`cann8.x.unknown` | 历史20T分类质量/配对结果存在；当前8T未进入ACL；两档不能混算 |
| 旧`compnet_static_gabor` | 旧别名，非五个训练CompNet | 历史生命周期记录，不是当前身份模型 |

## 当前复测边界

2026-11-30在8T和20T分别使用当前板端已有的mixed-FP16 CompNet资产执行逐模型10周期探针。两档所有5个CompNet都在`acl.rt.set_device=507033`失败，未进入OM加载。8T重启后对Tongji再次探针仍失败；8T同时报告LPM/DDRA健康错误。20T有用户保留的转换进程占用约93% NPU内存和15/15大页。

因此本表可以确定制品的**档位归属和资产来源**，但不能提供本次在线板的OM通过结论。原始复测报告见[board-refresh-20261130](evidence/board-refresh-20261130.md)，所有物理文件的字节数与SHA-256以`om_manifest.json`、`candidate_manifest.json`、`candidate_runtime_manifest.json`和`detector_manifest.json`为准。

## 发布与重生成规则

1. 复制OM到另一档位资产目录时保留原`generated_tier`，不得改名伪装成目标档位。
2. 目标档位必须从固定ONNX、固定ATC命令和目标SoC重新生成OM；生成后记录命令、CANN、SoC、输入合同、字节数和SHA-256。
3. ACL、数值、任务和性能报告的`tested_tier`必须与板端探针一致；8T和20T不能合并。
4. 只有当生成档位、测试档位、输入合同和模型哈希全部匹配时，结果才能标为该逻辑制品的`observed-pass`；通过质量结果仍不等同于文件或硬件运行条件。
