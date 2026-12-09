---
marp: true
theme: ascend310
paginate: true
size: 16:9
author: "周贤中"
email: "zhouxzh@gdut.edu.cn"
header: "《昇腾310B实战》教材配套演示"
footer: "案例 1：智能考勤机"
---

<!-- _class: cover -->

# 案例 1：智能考勤机

<div class="byline">周贤中 · zhouxzh@gdut.edu.cn</div>

## 从摄像头图像到本地考勤事件


<div class="source">依据：<a href="https://310b.cn/experiment/case1.html">src/experiment/case1.md</a>；实现：<a href="https://github.com/zhouxzh/Ascend310/blob/main/samples/case1/README.md"><code>samples/case1</code></a></div>

<!--
本案例是教学演示，不是生产身份认证系统。课程目标是理解从采集、检测、特征、比对到记录和界面的完整链路。
-->

---

<!-- _class: center -->

## 本讲目标与路线

- 走通采集、检测、特征、比对与记录链路
- 理解 NPU 与 CPU 的职责边界
- 用最小证据验证 8T 前端与推理
- 明确教学演示不是生产身份认证

> 本讲步骤：采集图像 → 检测人脸 → 提取特征 → 记录事件

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html"><code>src/experiment/case1.md</code></a></div>

<!--

-->
---


<!-- _class: section -->

# 01

## 系统链路与边界

---

<!-- _class: center -->

## 为什么用人脸做考勤

- 刷卡记录的是卡片的使用，人脸考勤尝试根据摄像头图像找到已登记的人员。
- 登记时建立人脸模板。打卡时在模板库中查找最相似的候选，匹配后才写入考勤记录。
- 光照、姿态、遮挡和多人入镜都会影响结果。这个教学样例适合从单人、正面、光线均匀的场景开始。

<!--
让学生想一想：同一个人换一张照片，两张图的像素会一样吗？怎样判断两张图是不是同一人？
-->

---

<!-- _class: center -->

## 人脸识别如何从像素走向特征

| 阶段 | 代表方法 | 怎样比较两张人脸 |
| --- | --- | --- |
| 1991年 | Eigenfaces | 用主成分分析把人脸图像投影到低维空间，再比较投影结果 |
| 2015年 | FaceNet | 用深度网络学习向量，使同一人的图像在特征空间中更接近 |
| 2019年 | ArcFace | 在训练中引入角度间隔，增强不同身份在特征空间中的区分度 |

本案例沿用深度特征比对的思路，用MobileFaceNet提取向量，再用余弦相似度查找已登记人员。

<div class="source">参考：Turk与Pentland（1991）；Schroff等（2015）；Deng等（2019）。</div>

---

<!-- _class: center -->

## 人脸识别如何判断身份

- **检测人脸**。SCRFD-500MF从整帧图像找出候选框，样例选取面积最大的框。
- **准备人脸图像**。把框内图像裁剪、缩放到112×112，再归一化。关键点对齐是常见做法，本案例采用边界框裁剪。
- **提取特征**。MobileFaceNet把人脸编码成512维向量。登记时保存向量，打卡时用同一个模型再提取一次。

<div class="source">依据：案例1正文的人脸识别原理与网络结构。</div>

---

<!-- _class: visual -->

## MobileFaceNet怎样生成512维特征

![MobileFaceNet的下采样、残差阶段和特征输出](../experiment/img1/case1-face-encoder.png)

<div class="source">案例1正文图2。卷积和残差块逐层提取特征，特征图经线性投影得到512维向量。</div>

<!--
从输入读到输出。下采样缩小特征图，残差连接让块的输入沿捷径与分支结果相加。最后的512个数用于比较人脸。
-->

---

<!-- _class: center -->

## 从特征向量到考勤结果

- **训练阶段**。ArcFace用角度间隔帮助网络拉开不同身份的特征。部署后，特征网络负责输出向量。
- **比对阶段**。CPU计算查询向量与已登记模板的余弦相似度。向量方向越接近，得分越高。
- **打卡判断**。若两个候选分别得0.80和0.28，先取0.80。最高分严格大于样例阈值0.5才匹配，等于0.5也返回未匹配。

<div class="source">依据：案例1正文「人脸匹配与打卡阈值」。</div>

---

<!-- _class: visual -->

## 考勤程序怎样调用两个模型

![考勤请求进入统一队列，经过人脸检测、特征提取与条件分支](../experiment/img1/case1_flow.png)

<div class="source">案例1正文图3。顺着请求、推理队列和考勤分支阅读。</div>

<!--
请学生从手动打卡请求出发，指出检测和特征提取在哪里执行，匹配失败时程序在哪里返回。
-->

---

<!-- _class: center -->

## 系统边界先于功能清单

| 边界 | 本案例承担 | 不用于证明 |
|---|---|---|
| 采集 | 板端USB摄像头或浏览器单图 | 全场景画质与姿态 |
| 推理 | 检测与特征OM在NPU执行 | 公开数据集精度 |
| 比对 | 主机计算余弦相似度 | 法律意义的身份认证 |
| 存储 | SQLite保存用户、特征和事件 | 云端同步与长期档案 |
| Web | FastAPI API与React界面 | 公网安全与高可用 |

陌生人自动登记只是展示完整数据流的教学分支，不是已授权的生产注册。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#问题背景与系统边界"><code>src/experiment/case1.md</code>「为什么把考勤放在开发板上」</a></div>

<!--
先明确不做什么，再讲怎么做。尤其不能把陌生人自动登记解释为合规身份注册。
-->

---

<!-- _class: visual -->

## 从用户登记到核对今日考勤

![浏览器中的用户登记、手动打卡和记录核对流程](../experiment/img1/case1_flow_simple.png)

<div class="source">图片：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/experiment/img1/case1_flow_simple.png"><code>src/experiment/img1/case1_flow_simple.png</code></a>；出处：<a href="https://310b.cn/experiment/case1.html#教程定位"><code>src/experiment/case1.md</code>「先认识智能考勤机」</a></div>

<!--
按用户管理、手动打卡、今日最近记录的顺序演示。匹配失败时，请学生先核对用户是否已登记，再更换图像重试。
-->

---

<!-- _class: screenshot -->

## 8T 板端预构建 React 前端

![案例1考勤总览页面（8T，1920×1080，合成场景）](screenshots/cases/case1-attendance-main-1920x1080.png)

<div class="source">截图：<code>case1-attendance-main-1920x1080.png</code>；来源清单：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/presentation/screenshots/capture-manifest.json"><code>src/presentation/screenshots/capture-manifest.json</code></a></div>

<!--
这是 8T/Ascend310B4 上由静态 HTTP 服务加载的预构建 React 页面。画面没有真实人脸；仍可看到顶部服务异常、服务降级和视频流不可用。
-->

---

<!-- _class: center -->

## 截图记录：只证明前端已加载

| 字段 | 值 |
|---|---|
| manifest id | `case1-attendance-main` |
| 板卡 | 8T / `Ascend310B4` |
| 视口 | 1920×1080 |
| 文件字节 | 112381 |
| SHA-256 | `af1a51d03b5338bab1f708fbfc7f2154703d963127f9d3648d0282101a610df2` |

截图仅证明预构建 React 前端由 8T 加载。采样时后端未连接，没有摄像头、API或NPU推理，不证明身份识别精度。

<div class="source">清单：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/presentation/screenshots/capture-manifest.json"><code>capture-manifest.json</code> / case1-attendance-main</a></div>

<!--
这五组字段必须一起出现。截图中的“服务降级”“视频流不可用”“File not found”正是后端未连接的证据，不是模型识别失败。
-->

---


<!-- _class: section -->

# 02

## 板端运行与证据

---

<!-- _class: center -->

## 四个层次由单一硬件所有者协调

| 层次 | 主要职责 |
|---|---|
| 采集层 | 摄像头保留最近帧；浏览器可提交单图 |
| 硬件工作层 | 单队列串行调度检测、裁剪和特征提取 |
| 服务层 | FastAPI校验请求、提交任务、组织响应 |
| 界面层 | React发起请求并展示健康、结果和记录 |

多 worker 会复制模型和摄像头句柄，因此本案例固定单 worker。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#系统架构"><code>src/experiment/case1.md</code>「系统架构」</a></div>

<!--
核心不是 FastAPI 或 React，而是单一硬件所有者。所有推理请求进入同一队列，避免并发使用 ACL context、Device buffer 和摄像头。
-->

---

<!-- _class: center -->

## 一次请求的处理顺序

1. FastAPI 接收并限制 multipart 或 base64 图像。
2. OpenCV 解码，拒绝空图和不合法输入。
3. 检测 OM 输出候选框，经阈值、缩放和 NMS 后裁剪最大人脸。
4. 特征 OM 输出向量，主机计算余弦相似度。
5. 只有符合输入输出规格和阈值时才写入事件，否则返回明确错误。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#一次图像请求的逻辑顺序"><code>src/experiment/case1.md</code>「注册和打卡怎样处理照片」</a></div>

<!--
这条处理顺序用于教学。无脸、空框、越界或尺寸为零时必须在对应层失败，不能把整张图当成有效身份输入。
-->

---

<!-- _class: center -->

## 两个模型各有固定张量要求

| 角色 | ONNX准备文件 | OM运行文件 | 固定输入 |
|---|---|---|---|
| 人脸检测 | `det_500m.onnx` | `face_detection.om` | `1×3×640×640` |
| 特征提取 | `w600k_mbf.onnx` | `face_recognition.om` | `1×3×112×112` |

摄像头 BGR 帧要完成缩放、归一化和 NCHW 转换。输出维度、dtype 和后处理必须与真实 OM 描述一致。

<div class="source">样例：<a href="https://github.com/zhouxzh/Ascend310/blob/main/samples/case1/docs/01-model-contract.md"><code>samples/case1/docs/01-model-contract.md</code></a>；教材：<a href="https://310b.cn/experiment/case1.html#模型与张量要求"><code>src/experiment/case1.md</code>「模型与张量要求」</a></div>

<!--
模型文件名不能证明网络来源或输出语义。必须同时检查ONNX、OM描述和板端数值，布局或归一化改变后要重跑规格检查。
-->

---

<!-- _class: center -->

## 四项验证不能互相替代

| 检查项 | 需要留下什么 |
|---|---|
| 文件检查 | ONNX可解析、路径存在、文件可读 |
| 规格检查 | 输入形状、输出数量、dtype与后处理一致 |
| 转换检查 | ATC命令、日志与目标SoC |
| 运行检查 | ACL加载、单次推理和资源释放 |

只有完成对应检查，才能在文档中写“已验证”。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#从-onnx-到-om"><code>src/experiment/case1.md</code>「从ONNX到OM」</a></div>

<!--
静态检查、转换检查、ACL烟测和UI检查是不同证据。文件能解析、页面能打开或ATC成功，都不能代替完整推理。
-->

---

<!-- _class: center -->

## PyACL资源必须按生命周期创建和释放

- 启动时完成 ACL 初始化、设备、Context 和 Stream 创建。
- 加载检测与特征 OM，并读取模型描述。
- 输入、输出 Dataset 和 Device buffer 由硬件工作线程管理。
- 请求结束后按输出说明解释结果，数据库与相似度计算留在主机侧。
- 停止时按 Stream、Context、Device、`acl.finalize` 的逆序释放。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#pyacl-运行时与资源生命周期"><code>src/experiment/case1.md</code>「PyACL运行时与资源生命周期」</a></div>

<!--
硬件资源和摄像头都是独占资源。显式 stop 与线程 join 比依赖析构可靠，线程不能按时退出时必须明确失败。
-->

---

<!-- _class: center -->

## FastAPI 与 React 只承担各自边界

| 组件 | 负责 | 不负责 |
|---|---|---|
| React | 上传、抓拍、状态与记录展示 | 直接持有模型或设备 |
| FastAPI | 请求校验、任务提交、响应组织 | 在路由内复制推理 |
| 硬件线程 | 摄像头、两个 OM、PyACL资源 | 网络协议与页面渲染 |
| SQLite | 用户、特征和事件 | 云端同步与多人权限 |

模型缺失、加载失败或输出规格不满足时，推理接口返回HTTP `503`。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#fastapi-与-react-的协作边界"><code>src/experiment/case1.md</code>「网页怎样与服务端通信」</a></div>

<!--
FastAPI使用ASGI不代表硬件调用应并发化。OpenCV、PyACL和sqlite3都是阻塞调用，应通过单一工作队列协调。
-->

---

<!-- _class: center -->

## 检测之后才轮到比对

- 检测输出先过滤分数、恢复坐标并执行 NMS。
- 教学策略选择面积最大的人脸。
- 特征向量与候选向量计算余弦相似度。
- 最高相似度超过阈值才允许打卡。
- 阈值是当前工程参数，不是通用身份认证边界。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#检测、特征与比对"><code>src/experiment/case1.md</code>「检测、特征与比对」</a></div>

<!--
最大人脸策略是单人演示的确定性选择，不是多人场景最优方案。阈值也不能从一次成功样例中证明。
-->

---

<!-- _class: center -->

## 生物特征数据默认是敏感数据

- API用户列表不返回 embedding。
- 上传资源使用不透明名称和受控路径。
- 数据库、照片和报告只保留在设备本地。
- 日志不写完整特征、原始图像或调试堆栈。
- 测试使用合成或经同意的图像，结束后删除。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#数据存储与隐私边界"><code>src/experiment/case1.md</code>「保存哪些数据，谁能访问」</a></div>

<!--
即使embedding存成BLOB，也不会自动获得匿名性。截图和课堂材料不得包含真实人脸、姓名、特征或数据库内容。
-->

---

<!-- _class: center -->

## 失败状态也是界面要求的一部分

| 状态 | 页面应表达 | 后端语义 |
|---|---|---|
| 模型缺失 | 服务降级 | 推理接口 `503` |
| 摄像头不可用 | 视频流不可用 | 抓拍明确失败 |
| 无匹配 | `match=false` | 不写成功事件 |
| 接口失败 | 可读错误状态 | 不泄露异常堆栈 |
| 服务正常 | 显示就绪与记录 | 硬件任务可进入 |

“页面能打开”和“推理已就绪”是两个独立状态。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#api-资源"><code>src/experiment/case1.md</code>「服务端接口」</a></div>

<!--
当前8T截图正是降级页面：前端加载成功，但File not found、服务异常、服务降级和视频流不可用同时可见。
-->

---

<!-- _class: center terminal-commands -->

## 用合成图完成注册和手动打卡

服务启动后，在板端另开终端，准备一张可被检测的合成测试脸。

```bash
BASE_URL=http://127.0.0.1:5000
curl "$BASE_URL/api/health"
curl -F 'name=example' -F 'image=@synthetic-face.jpg' "$BASE_URL/api/users"
curl -F 'image=@synthetic-face.jpg' "$BASE_URL/api/clockin"
curl "$BASE_URL/api/attendance"
```

预期注册返回测试用户，打卡返回匹配结果，当天记录可查。如果未匹配，先检查检测框、模型就绪和相似度，再核对记录。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#api-合同示例">用命令试一次注册和打卡</a></div>

<!--
合成图仍需通过检测和特征检查。先用命令看见完整请求链，再检查网页如何呈现同一条记录。
-->

---

<!-- _class: center -->

## 验收必须逐级进行

| 层级 | 通过条件 |
|---|---|
| 静态 | Python语法、目录与接口测试 |
| 模型 | ONNX要求与ATC日志 |
| ACL | 两个OM各完成一次真实推理 |
| API | health、用户、打卡、记录和错误状态 |
| UI | 导航、上传、抓拍、MJPEG与状态展示 |
| 清理 | 摄像头和ACL资源全部释放 |

任何一层没有证据，都必须标为 `untested` 或 `blocked`。

正文记录中，8T与20T均读到视频帧、加载两个OM。20T该轮有用户匹配日志，8T该轮没有；两块板均未测识别准确率。

<div class="source">教材：<a href="https://310b.cn/experiment/case1.html#实验步骤与证据记录">运行检查</a> · <a href="https://310b.cn/experiment/case1.html#src-experiment-case1-board-evidence">板端实测记录</a>；<a href="https://github.com/zhouxzh/Ascend310/blob/main/samples/case1/docs/03-board-acceptance.md">工程验收</a></div>

<!--
当前截图只覆盖静态前端加载的一小部分UI层，不能填写模型、ACL、API、识别率或性能证据。
-->

---

<!-- _class: center -->

## 课堂交付：功能图与证据图各一张

| 交付物 | 必须说明 |
|---|---|
| 功能链 | 采集、检测、特征、比对、存储、界面 |
| 模型卡 | 两个OM的输入输出规格 |
| 服务卡 | API、单worker和资源生命周期 |
| UI证据 | manifest id、8T档位、视口、字节与哈希 |
| 边界 | 未连接的API、摄像头、NPU与隐私限制 |

最终报告应明确区分“前端已加载”“单次推理通过”“完整考勤通过”和“精度已评估”四种结论。

<div class="source">依据：<a href="https://310b.cn/experiment/case1.html#小结"><code>src/experiment/case1.md</code>「小结」</a>；截图清单：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/presentation/screenshots/capture-manifest.json"><code>capture-manifest.json</code></a></div>

<!--
最后再次核对截图边界：它只证明预构建React前端由8T加载。后端、摄像头和NPU都没有连接，不能据此扩展出识别或考勤结论。
-->
