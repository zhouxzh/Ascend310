# 永久本地回归资产布局

此目录保存经授权的私有图像、模板和逐样本结果，不提交Git、源码包或站点。验证方法、固定基线结果及模型比较集中见[验证与结果分析](../../../08-validation-and-results.md)，本文件只说明资产布局与核验方式。

## 文件分工

| 位置 | 用途 |
| --- | --- |
| `test-images/left-palm.jpg`、`right-palm.jpg` | 人工标记的左右掌心固定查询图，不参与注册 |
| `test-images/left-back.jpg`、`right-back.jpg` | 人工标记手背，验证身份检索前拒绝 |
| `registration/` | 独立注册采集、模板快照与库存元数据 |
| `results/` | 每次验证的逐样本结果，不覆盖原始历史结果 |

测试图的哈希与标签由逐图元数据核验；模板世代、namespace、样本数及哈希由注册库存核验。不要把不同世代模板或不同阈值的结果拼成同一轮实验。JSON记录日期是证据属性，不是使用指南的版本选择依据。

## 验证入口

按[部署配置](../../../02-deployment-and-configuration.md)激活目标板环境，从发行根执行，先确认基线绝对路径和输出位置：

```bash
export PALMPRINT_PERMANENT_BASELINE="$PALMPRINT_ROOT/reports/permanent-palmprint-baseline"
python tools/offline/verify_permanent_palm_baseline.py \
  --output results/cross-validation.json
```

脚本只读取模板，不创建注册。在线掌心门阻断时，矩阵可能不完整；人工标签前提下绕过该门的`identity-only`分析必须单独标注，不能记作端到端通过。阈值调整使用独立验证集，不使用固定查询图调参。

原始报告文件名、模板哈希与结果仍保存在本地元数据中，没有因文档重组修改。文件保留与发布排除见[数据安全](../../../10-data-security-and-retention.md)。
