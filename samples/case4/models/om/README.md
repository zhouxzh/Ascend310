# Ascend OM资产

本目录中的OM文件全部平铺保存。本轮同步的ACE1 NanoDet双板制品采用操作者指定的名称：

```text
<model>_<8t|20t>_cann<major.minor>_mixed_fp16.om
```

例如：`nanodet-letterbox-plus-m-320_8t_cann8.0_mixed_fp16.om`。文件名中的`mixed_fp16`是本项目的制品分类后缀；实际ATC精度模式必须以同目录`ace1_nanodet_dual_board_manifest.json`字段为准，不能由文件名反推。

其他历史制品保留原文件名；运行时是否可选由`models/registry.json`中的分档合同决定，不能只根据目录中是否存在文件推断。

## 当前文件族

- `ccnet_8t_cann8.0_mixed_fp16.om`与`ccnet_20t_cann8.0_mixed_fp16.om`：CCNet运行时按观测档位选择的两份独立制品。
- 五个`compnet_*__8t__cann8.0.0__mixed_fp16.om`及其`__20t__`对应文件：按候选合同选择算力档，不能跨档复用。
- `picodet-letterbox-*__20t__cann8.0.0.om`：历史20T单类别手掌检测OM；不能直接当作8T生成制品。
- `nanodet_plus_m_320_palm__8t__cann8.0.0__mixed_fp16.om`：8T人工测试检测OM，数值门和C922任务质量仍有边界。
- `lin_dxin_*__8t__cann8.0.0.om`、`ppnet_*__8t__cann8.0.0.om`、`kenan_*__8t__cann8.0.0.om`：当前保留的历史8T异构研究OM；Holzweber三项已从当前资产删除，历史证据仍在归档中。
- `palm-reject-*__20t__cann8.0.0.om`：历史20T掌心/拒绝分类OM；8T variant必须使用独立的`__8t__cann8.0.0.om`文件，不能复用20T文件。

文件名、档位、CANN、字节数、SHA-256、来源修订和再分发状态见[模型、数据与训练](../../docs/07-models-data-and-training.md)以及`models/registry.json`、`candidate_manifest.json`、`candidate_runtime_manifest.json`、`detector_manifest.json`和`om_manifest.json`。若生成档位或CANN版本未知，不能自行补后缀，应先补来源证据并使用`cann8.x.unknown`等明确状态。

OM二进制不会提交到源码Git仓库。复制或下载完成后，在项目根目录执行：

```bash
python -m palmprint_workbench.tools.verify_assets --strict
```
