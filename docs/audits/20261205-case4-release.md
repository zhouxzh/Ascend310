# Case4正式发布审计

## 结论

当前状态为`release_blocked`，不能签发正式发布结论。源码合同已收敛，但固定公开commit、干净克隆重建、两块目标板复验和人工页面验收尚未完成。

## 保留边界

- 保留[samples/case4](../../samples/case4/README.md)中的Python包、React源码、测试、锁文件、轻量manifest和工程文档。
- 保留[案例4正文](../../src/experiment/case4.md)、其自包含图片以及[配套课件](../../src/presentation/23-case4.md)。
- 保留`models/`、`data/`、`reports/`和`artifacts/`中的资产或证据，但它们是外部资产、板端状态或历史证据，不进入源码发布包。
- 删除独立的`docs/archive/`与`docs/evidence/`目录；仍对当前结论有用的发布校验、历史指标和截图元数据合并进[模型文档](../../samples/case4/docs/07-models-data-and-training.md)与[验证结果](../../samples/case4/docs/08-validation-and-results.md)。
- 保留8T与20T各自的环境、OM、模板、校准、性能和任务质量证据，不跨档合并。

## 已清理或移出发布面

- 删除`build/`、`.pytest_cache/`、`palmprint_workbench.egg-info/`、Node依赖、前端构建产物和case4内不合规的`tmp/`工作区。
- 将一次性候选试验、双阶段探针和旧`legacy`入口从源码发布面排除；通用板端诊断继续保留在`palmprint_tools/board/`。
- 移除候选清单中的分享访问码，并将来源为`main`或`master`的候选按不可变提交门阻断。
- 清理`release_manifest.json`中的板端IP、PID、内部部署路径和模板计数；正式值改为待最终构建生成。
- 将重复的`12-`编号文档拆分后，再将其与其他一次性实验记录合并进当前功能文档，活动区只保留`00`至`10`。

## 代码收口

- 运行时CCNet和检测器按实际SoC档位选择OM；板卡或CANN未知时fail-closed。
- 候选制品同时检查不可变来源修订、档位、CANN、字节数和SHA-256。
- 模型比较任务恢复阶段边界超时和取消检查，并使用与界面一致的`5/20/1`性能烟测。
- ACL smoke检查`shutdown_acl_runtime()`返回对象；构造失败且清理未完成的runner保留到后续重试。
- 预裁ROI、模板读取和数据集评测不再无条件检查无关的检测器资产。

## 发布阻断

- `release_manifest.json`没有固定公开`git_revision`，也没有对应的干净克隆重建记录。
- 2026-12-05最新验证没有生成Tongji身份质量指标，8T测试后还记录了`DRV_LPM_FAULT`。
- 当前8T目标板网络不可达；20T目标板可达且CANN8/PyACL环境门通过，但这不能替代8T结果。
- 固定源码commit下的ATC、ACL、服务、摄像头、模板和任务质量尚未重新执行。
- 站点、课件和最终PDF尚未基于本次源码重建，页面仍需人工确认。
- 模型、数据和第三方资产的最终再分发许可仍需逐项审核。

## 已执行检查

- 前端从`package-lock.json`执行`npm ci`成功；测试`35 passed`；生产构建和静态bundle校验通过，bundle SHA-256为`3ff3413859a1d1f80b8bde00c15f8f6e1f339c4f10ee5c07d8813b52d2ab4a92`。
- 前端TypeScript `--noEmit`检查通过。
- VuePress站点构建通过；27份课件、485页真实1280×720渲染检查无裁切或图片加载失败。
- case4教材与课件桌面、移动页面排版检查均无硬问题。
- 核心JSON清单解析：通过。
- Python静态语法解析：118个文件通过。
- 不依赖pytest的255项Python测试通过，其中155项因本机缺少OpenCV/PyACL按边界跳过；`test_hf_om_publish.py`需要开发依赖中的pytest，本机未安装。
- Registry分档、未知CANN、候选来源状态和包边界定向单测：通过。
- 20T探测：主机`192.168.1.128`上的Ascend310B1、CANN8.0.0、driver25.2.0、Python3.9.25、PyACL导入通过；设备健康为`Alarm`。
- 8T当前地址`192.168.1.108`和默认20T配置地址均SSH不可达；未执行板端复验。

## 正式发布顺序

1. 完成源码、文档和课件审查并提交，取得固定commit。
2. 从该commit在板端公开克隆，分别按8T/20T重建环境和校验资产。
3. 执行ATC、ACL、数值、任务质量、性能、摄像头、API和人工UI门。
4. 重新生成`release_manifest.json`、前端bundle哈希、证据索引和最终PDF。
5. 完成本地网页人工验收后，再运行推送检查并发布。
