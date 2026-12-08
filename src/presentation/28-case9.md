---
marp: true
theme: ascend310
paginate: true
size: 16:9
author: "周贤中"
email: "zhouxzh@gdut.edu.cn"
header: "《昇腾310B实战》教材配套演示"
footer: "案例 9：智能聊天机器人"
---

<!-- _class: cover -->

# 案例 9：智能聊天机器人

<div class="byline">周贤中 · zhouxzh@gdut.edu.cn</div>

## 把本地模型变成可验收的对话服务

对应教材：[GitHub Pages · 案例 9](https://310b.cn/experiment/case9.html)

配套样例：[GitHub · samples/case9](https://github.com/zhouxzh/Ascend310/tree/main/samples/case9)

<!--
授课提示：先说明本讲不是“跑通一次生成”就结束，而是把模型、服务链和证据边界一起交付。
-->

---

<!-- _class: center -->

## 本讲目标与路线

本讲先把职责和工件锁说清，再启动服务、验收 JSON/SSE，最后分别查看 20T MindSpore 和 8T ACL 的机器证据。

![案例 9 本讲路线：架构、模型锁、环境、服务、API、双目标验收、二次开发](../experiment/img9/case9_lecture_route.png)

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a></div>

<!--
授课提示：8T 与 20T 是两条独立发布路径，不能互相继承延迟、模型或质量结论。
-->

---

<!-- _class: section -->

# 01

## 架构与模型锁

---

## 四个端口，两类互斥后端

| 进程 | 监听 | 职责 | 安全边界 |
| --- | --- | --- | --- |
| 浏览器 UI | `0.0.0.0:7865` | 对话、SSE 展示、受控切换 | 仅可信局域网，无登录 |
| 网关 | `127.0.0.1:7861` | Bearer 鉴权、协议适配、限额 | 不直接暴露 |
| 20T MindSpore | `127.0.0.1:8090` | 一个教学 profile，串行生成 | 不直接暴露 |
| 8T ACL static-KV | `127.0.0.1:8084` | 固定 51/49 OM，串行生成 | 不直接暴露，禁止切换 |

浏览器不知道网关密钥；密钥由 UI 服务端持有。20T 教学模型切换会重启目标 worker；8T ACL 后端固定，页面只观察健康状态。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 系统架构</div>

<!--
授课提示：先让学生指出哪些端口可被局域网访问，再解释为什么不能把 7865 暴露到公网。
-->

---

## 模型锁不是模型名称

发布工件锁固定：

- 20T：safetensors、tokenizer、词表和配置
- 8T：公开 ONNX、B4 OM、tokenizer、双合同和许可证
- revision、文件大小、SHA-256、目标 SoC 与运行时边界

```text
固定 revision -> .part 临时文件 -> 长度核验 -> SHA-256 -> 原子改名 -> 后端加载
```

8T 公开锁把历史 schema-1 OM 来源保留为 provenance，再派生 schema-2 运行时锁；不能用文件同名或 20T OM 替代 B4 OM。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 发布模型与工件锁</div>

<!--
授课提示：问学生“模型名相同但 revision 不同，能否复现？”引到工件锁。
-->

---

<!-- _class: section -->

# 02

## 环境、服务与调用

---

## 启动前必须证明环境门

```bash
conda activate ascend
source /usr/local/Ascend/ascend-toolkit/set_env.sh
bash scripts/verify/release-preflight.sh     # 20T
bash scripts/verify/release-8t-preflight.sh  # 8T
```

预检要看到：

- Python 3.9.25 与 `PYTHONNOUSERSITE=1`
- `import acl` 与目标运行时
- `npu-smi`、SoC 和全部工件哈希
- 网关/UI 后端、端口和固定模型名

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 环境准备</div>

<!--
授课提示：裸 SSH 能 import 不等于服务进程能 import；启动进程必须自己 source CANN。
-->

---

## 按算力档启动文字对话服务

在板端项目根目录执行。20T三条命令各用一个终端；8T用一个前台启动脚本。

```bash
# 20T
bash scripts/run/start-worker.sh
bash scripts/run/start-gateway.sh
bash scripts/run/start-ui.sh
# 8T
bash scripts/run/run-release-8t.sh
```

8T固定Qwen2.5静态KV，默认64，最高80 token。20T默认128，服务全局上限256；Qwen2-1.5B教学配置最高192。

网关只允许 greedy 解码、单请求串行和受限输出预算；后端不可用时 fail-closed，不自动切 CPU 或云端。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html#启动服务">启动服务</a> · <a href="https://310b.cn/experiment/case9.html#_20t-长输出边界实测示例">20T长输出实测</a></div>

<!--
授课提示：提醒 Bearer 密钥只在服务器端；示例命令不要写入截图或 git。
-->

---

## 向网关发送同一个问题，读取JSON和SSE

在板端另开终端，使用实际配置的网关密钥。依次发送非流式和流式请求。

```bash
for stream in false true; do
  curl -sS -N http://127.0.0.1:7861/v1/chat/completions \
    -H "Authorization: Bearer $ASCEND_EDGE_CHAT_GATEWAY_API_KEY" \
    -H 'Content-Type: application/json' -d @- <<JSON
{"model":"ascend-edge-chat","stream":$stream,
 "messages":[{"role":"user","content":"请用一句中文介绍你自己。"}],
 "temperature":0,"top_p":1,"max_tokens":32}
JSON
done
```

预期JSON返回正文与结束原因；SSE逐段返回文本，最后收到`data: [DONE]`。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html#调用-openai-兼容接口">调用OpenAI兼容接口</a></div>

<!--
先用带相同鉴权头的GET /v1/models核对公开模型名。记录两次请求的结束原因和实际文本，课堂上只展示已脱敏的输出。
-->

---

## API 验收必须同时覆盖 JSON 与 SSE

| 检查 | 预期 |
| --- | --- |
| `/v1/models` | 只暴露 `ascend-edge-chat` |
| 错误 Bearer | 401，不泄露上游细节 |
| 未知模型 | 拒绝 |
| JSON | 非空`choices[0].message.content`与合法`finish_reason` |
| SSE | 拼接`delta.content`，确认结束原因和`[DONE]` |
| 长度门 | `stop` 或明确 `length`，不能静默丢弃 |

网页、网关和 worker 都要能独立定位；端口 200 只说明有进程在监听，不说明模型已经生成。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html#验收方法">验收方法</a></div>

<!--
授课提示：把“HTTP 200”和“数值/文本验收”明确分开。
-->

---

<!-- _class: section -->

# 03

## 双板实测与质量边界

---

## 2026-10-18 的 20T 验收记录

| 项目 | 实测 |
| --- | --- |
| 硬件 | Ascend310B1 / 20T |
| 运行时 | CANN 8.0.0，Python 3.9.2 |
| 教学 profile | `qwen2-0.5b-instruct-mindspore` |
| UI / 网关 / worker | 200 / 健康 / 健康 |
| JSON + SSE | 均完成 |
| 长度门 | 8/16/32 `length`；64 `stop`（46 token） |
| 稳定性 | 10/10 短请求通过 |
| 单性能样本 | 首 token 723.051 ms；完成 1370.604 ms；1.459 token/s |

这些数字只属于这次 20T、这个模型 revision、这组提示和当前环境。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 板端实测记录</div>

<!--
授课提示：强调只有单性能样本，不能把 723 ms 写成 p50，也不能外推到 8T。
-->

---

## 2026-10-25 的 8T 正式验收

| 项目 | 实测 |
| --- | --- |
| 硬件 / 软件 | Ascend310B4 / 8T；CANN 8.0.0；Python 3.9.25 |
| 公开来源 | Git commit `c11c96e…` 干净且等于 public main；HF 九项 bytes/SHA 通过 |
| 运行时 / 合同 | ACL、schema-2 lock、51 输入 / 49 输出、48 split KV |
| 健康门 | ready、healthy、descriptor、launch policy 全部通过 |
| API | Bearer 拒绝、JSON、SSE、UI chat 通过 |
| 长度 / 稳定性 | 8/16 `length`；32/64 自然 `stop`（24）；10/10 短请求通过 |
| 性能 | 30 个 2-token 样本：首 token p50 `10.624 s`，总耗时 p50 `10.756 s`，`0.186 token/s` |
| 固定后端 | 模型切换 409；清理后端口关闭，NPU 显存回落 |

`machine_status=passed`。性能慢来自静态图每 token 一次 ACL 执行，不是 DeepSeek/API 中转；人工中文质量仍待评审。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 8T 发布链验收</div>

<!--
授课提示：强调公开工件锁和 B4 专用 OM；不能把 20T 的 1.5 token/s 或其他 OM 搬到 8T。
-->

---

## Token 上限不是显存容量

```text
completion_tokens <= 1024 - prompt_tokens
```

| 目标 | 正式默认 / 上限 | 无 watchdog 压力测试 |
| --- | --- | --- |
| 8T ACL | 64 / 80 | 128、256 token 完整执行；256 约 33 分钟，显存仍约 5.9 GB |
| 20T MindSpore | 128 / 256 | 171+853=1024 token 完整执行；853 约 8 分钟 |

8T 固定 KV 窗口使显存近似恒定。240 秒 ACL watchdog 是 fail-closed 工程策略，不是硬件标定；80 token 已耗时约 225 秒。实验上限不能直接当作产品上限。

20T的Qwen2-1.5B在256 token试验中失去worker终态，修正ChatML后已验证64、128和192档，当前配置上限为192。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 长度、文本完整性与中文语义质量</div>

<!--
授课提示：强调正式发布参数与绕过 watchdog 的容量实验分开记录；不能把 969/853 这类 context 上限直接宣传为默认输出。
-->

---

## 429、截断和质量是三种不同问题

- 第一次无间隔验收在稳定性段收到 HTTP 429：请求 body 突发，属于服务 admission
- 加请求间隔和流式收尾等待后，同一服务完成验收
- `finish_reason=length` 表示预算耗尽，不是 NPU 崩溃
- 直接中文提问曾返回英文道歉句：机器路径完成，中文语义质量不通过该次期望
- 质量状态必须经过固定提示、完整响应和人工评审，不能由“页面有回复”替代

> 结论：20T MindSpore 与 8T ACL 机器门均通过；中文质量、并发和跨目标继承仍不能替代。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 长度、完整性与质量</div>

<!--
授课提示：让学生复述“429 是测试客户端突发，不是模型失败”；同时不要反过来掩盖质量失败。
-->

---

<!-- _class: visual -->

## 20T 浏览器界面证据

![20T 版 Ascend Edge Chat 前端页面](../experiment/img9/case9-board-20t-ui.png)

<div class="source">图片：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/experiment/img9/case9-board-20t-ui.png"><code>src/experiment/img9/case9-board-20t-ui.png</code></a>；接口证据见 <a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a></div>

<!--
授课提示：截图只证明页面和本地服务展示路径，不证明回答质量、长上下文或性能。
-->

---

<!-- _class: visual -->

## 8T 固定后端浏览器证据

![8T 版 Ascend Edge Chat 前端页面](../experiment/img9/case9-board-8t-ui.png)

<div class="source">图片：<a href="https://github.com/zhouxzh/Ascend310/blob/main/src/experiment/img9/case9-board-8t-ui.png"><code>src/experiment/img9/case9-board-8t-ui.png</code></a>；接口证据见 <a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a></div>

<!--
授课提示：页面显示模型健康、默认 64 token、仅可选 64/80 且不可切换；截图不证明中文语义质量或性能。
-->

---

## 二次开发不是改一个模型名

新模型要经过：

1. 固定 revision、工件大小和 SHA-256
2. tokenizer、chat template 和目标运行时
3. 板端 loader、NPU 初始化和单 token 生成
4. ONNX 先过目标 ATC parser；再跑 JSON/SSE、长度、稳定性、性能和质量门
5. 只在证据满足时更新教学目录或正式发布配置

页面只接受已注册的 profile ID，不接受任意路径、shell 命令或 Python 表达式。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 二次开发</div>

<!--
授课提示：把“可运行模型”和“正式发布模型”分开；教学目录不是质量背书。
-->

---

## 本章小结

- 架构边界：UI 面向局域网；网关和两类 NPU 后端保持回环
- 工件边界：20T safetensors 与 8T ONNX/OM 分别固定 revision 和哈希
- 服务边界：JSON/SSE、串行、限流、固定后端和 fail-closed
- 证据边界：机器通过、长度、稳定性、性能、质量分开记录
- 20T MindSpore 与 8T ACL 短链分别通过；性能和中文质量不跨目标继承

> 下一讲：把已验证的对话服务接入完整案例应用链路。

<div class="source">教材：<a href="https://310b.cn/experiment/case9.html"><code>src/experiment/case9.md</code></a> · 小结</div>

<!--
授课提示：收束时让学生说出一个 observed-pass 和一个仍为 untested 的项。
-->
