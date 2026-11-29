# 37 - 掌纹识别工作台审查修复记录

本文记录2026-11-23对掌纹识别工作台的代码审查、修复、20T部署和回归结果。该记录只证明列出的代码与板端冒烟范围，不把一次推理冒烟写成识别准确率验收。

## 修复范围

### 身份与前端状态

- 只有`accepted=true`且`outcome=matched`才显示成功身份；候选、低于阈值、无模板和ROI拒绝均使用非身份结论。
- 实时识别增加请求generation、AbortController和摄像头session/config绑定，旧响应不能覆盖当前手掌。
- 摄像头open/close按generation串行，并保存`token/device/resolution`三元组；旧token不能关闭或读取新会话。
- 注册页面等待预览ownership settled后才允许开始自动采集，并在切换前释放精确token。
- 摄像头、检测和识别错误分开呈现，不再把NPU/检测错误标成摄像头故障。
- 模板列表读取与删除使用generation隔离，删除期间禁用冲突操作。
- 框标签在底部自动翻到框上方，并按stage宽度水平收拢；短屏注册页提供滚动路径。
- 成功身份语义测试使用五种outcome的可执行fixture，不再只依赖源码正则。

### HTTP与资源边界

- `/api/candidate-runs`在所有profile返回`409`，候选模型只保留清单，实际执行由`tools/offline/`承担。
- 上传解码、识别、摄像头抓取、检测和预览编码移入线程池；线程锁不再跨`await`持有。
- 候选ACL runner在malloc后立即登记所有权，按data buffer、dataset、device pointer顺序清理，并保留失败runner供关闭重试。
- 未知摄像头不能进入管理员辅助注册；摄像头session、模态、光谱和实际分辨率写入provenance。
- 服务关闭清理未完成注册的抓拍，保留已完成注册；后台线程启动失败会回滚队列状态。
- multipart解析失败统一返回`415`，不再落入未处理500。
- 评估`timeout_seconds`明确为阶段边界协作式超时，不再声称可安全强杀正在执行的ACL调用。

### 模板、抓拍与模型合同

- 模板存储使用不可变generation目录和原子current指针；new/previous/journal失败不会留下“已报错但已切换”的活动状态。
- 删除模板会清理active、previous、legacy、version文件；关联抓拍删除失败返回`503`，不会伪装成功。
- 删除失败坐标写入抓拍库私有持久tombstone，下一次删除、服务启动和有序关闭都会重试。
- 普通抓拍和检测调试运行增加年龄、数量、字节配额；清理使用trash与journal，可在重启后恢复。
- 重复capture ID不会删除调用前已存在的数据。
- 候选manifest使用共享严格校验；production registry支持8T与20T独立准入，不借用另一档位证据。
- 检测预处理读取并校验manifest中的插值和归一化字段；离线letterbox解码使用几何感知transform。
- 模板路径再次校验模型ID和解析后目录边界。
- bootstrap数据集支持`extract_dir`与`local_dir`，归档可缺省，目录型数据集不再触发KeyError。

## 板端证据

- 设备：`Ascend310B1 / 20T`，CANN8.0.0，驱动25.2.0，C920/C922可见光摄像头。
- 发行：`single-palm-audit-fixes-20261123`；最终服务PID`10552`。
- 前端：`npm test`23 passed，构建通过；静态bundle校验通过，脚本为`index-CHD4wylE.js`，CSS为`index-wQInOXTa.css`。
- 板端Python：`139 passed`，覆盖单元测试与API契约。
- 资产校验：13个单类别手掌OM和CCNet OM的实际bytes/SHA-256全部匹配；CCNet参考ONNX在运行包中按可选资产处理。
- `/api/health`和`/api/bootstrap`：HTTP200；health显示`last_startup_cleanup.ok=true`。
- bootstrap：CCNet为唯一可识别模型，13个单类别检测器可用。
- 候选HTTP：`POST /api/candidate-runs`返回`409 candidate_execution_offline_only`。
- 摄像头持久session：打开、640×480检测、关闭均成功。
- CCNet：合成128×128 ROI经HTTP识别返回200，服务日志确认ACL adapter真实执行；合成抓拍在验证后删除。
- 现有模板：迁移后仍可读取1名人员、5个样本。
- 页面：1440×1000实际浏览器检查通过，三张配置卡、视频内状态、C922画面和输入行布局正常。

## 边界与后续人工检查

- 合成ROI只证明NPU/API链路，不证明识别准确率、误接受率或真实掌纹质量。
- 真实手掌的单框稳定性、连续识别、注册5样本、模板删除和不同光照仍需操作者按人工清单确认。
- 协作式超时仍不能安全中断已经进入的不可中断ACL调用；要获得硬超时需将评估工作隔离到可终止子进程。
- 浏览器并发防御已有fixture和静态验证，但当前Node测试不模拟所有网络/浏览器调度交错。
