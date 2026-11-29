# Ascend OM资产

本目录中的OM文件全部平铺保存，不建立模型、版本或板卡档位子目录。文件名中的`8t`、`20t`用于区分算力档位。

主要文件族：

- `picodet-letterbox-*.om`：当前7个PicoDet LetterBox单类别手掌候选检测器；
- direct-stretch检测器已按人工评测结论删除，不再保留当前ONNX、OM或转换入口；
- `palm_ccnet_mixed_fp16.om`和`compnet_*_mixed_fp16.om`：掌纹特征模型；
- `holzweber_*.om`、`lin_dxin_*.om`、`ppnet_*.om`、`kenan_veins_*.om`：从历史归档恢复到根目录的人工审核候选；
- `palm-reject-*.om`：掌心/拒绝分类器三骨干最佳模型，已在20T完成ACL完整test。

文件名、字节数、SHA-256、来源修订和再分发状态见仓库根目录的`om_manifest.json`以及`models/onnx/palm-reject-models.json`。复制或下载完成后，在项目根目录执行：

```bash
python -m palmprint_workbench.tools.verify_assets --strict
```

OM二进制不会提交到源码Git仓库；公开资产包必须先完成许可证审核和远端哈希复核。
