# 昇腾310B调试（dsh-plugin-ascend310b-debug）

目录和包名固定为 `dsh-plugin-ascend310b-debug`。这里的 `310b` 是芯片家族限定，不是泛化的 `Ascend 310`；旧名 `dsh-plugin-ascend310-debug` 已弃用，避免把插件误解为覆盖整个 Ascend 310 系列。

DSH 插件：面向**昇腾 310B**（Ascend 310B1 / 310B4）程序调试。它把两件事合到一起：

- **板端事实采集**：从真实开发板读出 SoC、npu-smi、CANN、驱动、Python/PyACL、设备节点、内核模块、声卡、播放/录音设备、USB 设备和 V4L2 摄像头，并给出**版本配套判定**（含证据级别）。当前 310B 板卡不为非特权 SSH 用户暴露可信固件版本，因此默认探测不采集固件版本；也不会用驱动号代替固件号。
- **分层调试路由**：把症状（`import acl` 失败、ATC 报错、OM 加载失败、VENC/DVPP、摄像头、MindSpore/MindIR、服务健康但推理失败、性能不达标……）映射到具体的检查顺序、停止条件、只读命令和教材样例入口。

面板名字固定为 **昇腾310B调试**，侧栏、面板标题和工具卡片一致使用这个全名，避免只写 `310B` 让人分不清是哪家芯片。

## 适用范围

插件里的调试程序、样例索引和版本配套表只针对 **昇腾 310B1 / 310B4**。这不是厂商兼容性结论，而是插件的设计边界：

| 探测结果 | `scope.applicable` | 行为 |
| --- | --- | --- |
| `Ascend310B1` / `Ascend310B4` | `true` | 正常给出调试计划与版本判定 |
| 其他 Ascend 芯片（如 `Ascend310P3`） | `false` | 面板红色提示、计划工具拒绝返回 310B 程序 |
| 非昇腾加速卡 | `false` | 同上，并明确写出检测到的芯片名 |
| 未读到 SoC | `unknown` | 提示先探测，不做任何适用性假设 |

其他品牌的开发板请使用对应芯片自己的工具链和文档，不要套用本插件。

它的核心约束只有一句：**插件不会断言任何没有从板上读到的板卡事实。**

配套的 [`昇腾310B程序开发、工程目录与文档规范`](docs/ascend310b-development-standard.md) 规定了 310B 程序的设计、ACL/ATC 合同、资源生命周期、仓库目录、样例工程、README、编号文档、证据记录和分层验收门。调试计划负责定位失败层，这份规范负责规定程序从第一行代码到交付证据应如何组织。

## 安装

源码位于教材仓库的 `tools/dsh-plugin-ascend310b-debug/`。安装前先在源码目录跑一次离线测试：

```powershell
cd <教材仓库根目录>\tools\dsh-plugin-ascend310b-debug
npm test
```

然后在仓库根目录执行安装器。它会 `npm pack` 生成带内容哈希的 tarball，通过 `dsh plugin add` 安装，并校验版本和文件内容；不要手工把源码目录复制或软链到 profile：

```powershell
cd <教材仓库根目录>
node tools/install-dsh-plugins.mjs --profile desktop
```

安装完成后，在 `%USERPROFILE%\.dsh\profiles\desktop\cordis.patch.yml` 中保留或更新本机 `dsh-plugin-ascend310b-debug` 配置块（**板卡地址只写在这里，不写进插件**）。如果已经有同 `id` 的插件行，只更新它的 `config`，不要重复添加：

```yaml
- id: dsh-plugin-ascend310b-debug
  name: dsh-plugin-ascend310b-debug
  config:
    repoRoot: <教材仓库根目录>
    sudoPassword: <默认 HwHiAiUser 密码>  # 仅 ascend_apt_install 使用；只放 profile
    defaultTarget: board-8t
    targets:
      - id: board-8t
        label: 开发板 1（8T / Ascend310B4）
        transport: ssh
        host: orangepiaipro.local       # 优先唯一主机名，不写固定 IP
        mac: <board-mac>                 # 可选但推荐：绑定物理板，避免同 hostname 误绑
        user: HwHiAiUser
        workdir: /home/HwHiAiUser/Documents/Ascend310/workspaces
        note: 8T 证据集；结果不与 20T 合并
      - id: board-20t
        label: 开发板 2（20T / Ascend310B1）
        transport: ssh
        host: orangepiaipro-20t.local
        mac: <board-mac>
        user: HwHiAiUser
        workdir: /home/HwHiAiUser/Documents/Ascend310/workspaces
        note: 20T 证据集；与 8T 分开记录
    discovery:
      cidrs: []                       # 默认每次扫描动态推导；需要时再填固定覆盖网段
      user: <SSH 用户>
      port: 22
      scanConcurrency: 64
      probeConcurrency: 4
      scanTimeoutMs: 350
      probeTimeoutMs: 10000
      # inventoryPath: <本地资产表；默认 DSH_HOME/ascend310b-inventory.json>
    serial:
      port: auto                    # 自动枚举 CH340/CH343/ttyUSB；也可显式填 COM14
      baudRate: 115200
      user: HwHiAiUser
      password: <串口密码>           # 只放本机 profile，不提交
      allowAutoLogin: true           # 明确允许 auto 模式向候选串口尝试登录
      timeoutMs: 60000
```

### 板端任务路径

每个 SSH target 必须配置固定的 `workdir`：

```text
/home/HwHiAiUser/Documents/Ascend310/workspaces
```

`ascend_board_run` 不会再回退到 `/home/HwHiAiUser`。其 `cwd` 只接受该工作区子目录、受控的 `/home/HwHiAiUser/Documents/Ascend310/deployments/` 发布目录，或 `/tmp/ascend310b-debug/`。`ascend_model_download` 只会写入工作区、`/home/HwHiAiUser/Documents/Ascend310/assets/` 或插件固定临时目录；不能写入任意 home、`Documents`、`archives`、普通 `/tmp` 或部署目录。路径含 `..` 一律拒绝。

串口凭据只放在 profile 的本机配置中，不写进插件源码、skill、README 示例或 Git。`port: auto` 会枚举当前存在的 USB 串口；只有 profile 显式设置 `allowAutoLogin: true` 时才允许向候选串口逐个尝试登录。高安全环境应显式填写 `port: COM<N>` 或 `/dev/ttyUSB<N>`，避免密码被发送到无关适配器。`ascend_serial_probe` 会自动登录并执行只读网络探测；`ascend_serial_exec` 用于网络不可用时的单条只读诊断。串口工具只使用 `HwHiAiUser`，不提供 root 串口探测。

#### 串口会话记录

串口发现的成功、失败和取消都会形成一条宿主机本地记录，默认目录为：

```text
$DSH_HOME/ascend310b-debug/serial-sessions/
```

每条记录包含会话 ID、开始/结束时间、COM/tty 端口、波特率、用户、结论、总耗时、hostname/IP/MAC、分阶段时间线和脱敏 transcript。密码、token、key 等凭据会被替换，ANSI 与不可见控制字符会被清理，单条 transcript 最多保留 64 KiB。hostname、IP、MAC 和 COM 口仍属于机器环境信息，因此记录只保存在本机，不提交 Git，也不复制到教材截图或公开问题单。

日志按原子写入并保留可恢复备份；默认最多 50 条、30 天、合计 20 MiB，超限后从最旧记录开始清理。面板的“串口记录”页可查看列表、阶段时间线和脱敏 transcript；“清理记录”需要二次确认，并且只删除宿主机诊断历史，不修改开发板。

排错时先看阶段和结论：COM 口占用通常停在打开端口；登录超时通常停在等待 `login:`、`password:` 或 shell prompt；串口已经读到 IP/MAC 而 SSH 仍失败时，应继续检查板卡地址、网段、22 端口和公钥认证，不能把“串口登录成功”写成“SSH 或 NPU 已通过”。

只需要本机解析探测记录时，可以省略 `targets`；需要 SSH 探测时再填板卡配置。动态 IP 环境应给每块板唯一的 mDNS/DNS 主机名，或使用 DHCP 保留地址；`ascend_discover` 会保存一块逻辑板卡及其全部物理网口 MAC 别名，并记录系统变化。主机名和 IP 只用于当前网络定位。

### 统一案例运行环境

所有案例统一使用 conda 环境：

```text
ascend
Python 3.9.25
CPython 3.9 aarch64 ABI
```

约束如下：

- 案例服务、测试、模型脚本和前端后端 Python 进程都使用 `ascend`。
- 禁止案例回退到 `base`；`base` 只用于开发板系统诊断和显式排障。
- 禁止 `pip install --user`；统一设置 `PYTHONNOUSERSITE=1`，不能依赖 `~/.local`。
- CANN、NPU driver、固件和系统工具仍由开发板系统提供，不复制进 conda。
- 调试插件本身不执行`pip install`、`conda create`或`conda install`；它只检查并报告板端事实。
- 公共环境门只要求最小核心包（当前为`numpy`）、Python/ABI、user-site隔离、PyACL和aclruntime。MindSpore、MindNLP、GUI、FAISS、WebRTC、语音等按案例按需安装。
- `ascend_check case=<caseN>`只检查该案例声明的依赖；不传`case`时不把未运行的案例包判为公共环境失败。
- 8T 和 20T 使用相同环境名，但板端验收证据仍必须分开记录。
- 所有目标案例测试通过后才生成对应锁文件；不要为了初始化公共环境预装未运行案例的包。

CANN 8.0.RC3 官方安装文档写明支持 Python 3.7.x 至 3.10.x；本项目为保持需要时的 MindSpore/MindNLP 案例兼容性，统一锁定 Python 3.9.25，但不在公共环境初始化时预装 MindSpore/MindNLP。

官方来源：[CANN 8.0.RC3 安装依赖（Debian 系列）](https://www.hiascend.com/doc_center/source/zh/CANNCommunityEdition/80RC3alpha003/softwareinst/instg/instg_0009.html)。

### 动态 IP、发现与多板

`ascend_discover` 只扫描私有 IPv4 网段，不会扫描公网。默认不配置固定 CIDR：每次扫描先根据当前默认路由确定实际联网的物理网卡，只扫描该网卡的真实 `/22`–`/30` 网段；WSL、Hyper-V、Docker 等虚拟网卡会被排除。这样换 WiFi、换实验室或换有线网络不需要改配置或重启，也不会因为同时插着 USB 网卡就扫描两个 `/24`。显式传入 `cidrs` 或配置 `discovery.cidrs` 时才固定扫描范围；单次调用参数优先级最高。发现器先探测22端口，再用轻量只读脚本读取主机名、全部物理网口MAC、板型和SoC，然后按逻辑板卡ID写入本地资产表；轻量发现不把库存中的旧驱动/CANN当成实时值。当前CANN、驱动和存储需运行`ascend_probe`或“更新系统信息”：

```text
DSH_HOME/ascend310b-inventory.json
```

扫描先尝试SSH公钥`BatchMode=yes`。如果失败且profile配置了密码，则只对开放22端口的候选，以固定`HwHiAiUser`账号尝试一次密码登录；密码通过临时ASKPASS程序传递，不进入argv或报告。密码登录成功仍会读取板端身份并写入资产表，但记录和面板会明确标记“密码可登录，未配置免密”，不会误报为免密通过；此时可继续对发现target运行`ascend_ssh_key_setup`。传入`passwordFallback=false`可关闭扫描阶段的密码尝试。

同一块板换 IP、换有线/无线网口会归并为同一条记录；重装系统、驱动或 CANN 变化会写入 `changes`，但不会改变逻辑板卡 ID。发现记录只有15分钟新鲜期，超过后不再作为可执行target自动探测；board记录、change、history、serial状态和保存报告最多保留30天，超期记录不会进入target、报告或摄像头选择。发现到的板卡会以 target id（例如 `ascend-c0742bfddd7a`）出现在面板和 `target` 选择中，不需要手工把 IP 写进 `targets`。**多块板可以有相同 hostname**，例如两台出厂镜像都叫 `orangepiaipro`；hostname 只用于显示或回退，不能作为物理板身份。`machine-id` 也不能作为唯一身份，因为克隆镜像可能相同。资产表保留所有物理网口 MAC 别名，并用逻辑板卡 ID 区分不同板卡；资产表包含 MAC，禁止提交到 Git 或放进插件包。固件版本不进入资产指纹：当前板端没有可信、可读的版本来源。

板卡身份规则：

- **同一块板**：观察到至少一个已知物理网口 MAC 别名，或用户在资产表中明确建立别名绑定。换 IP、换 WiFi、换有线网口、重装同一镜像或升级 CANN 时，逻辑 ID 不变；OS/hostname/machine-id 变化只记录为系统变化。
- **不同开发板**：没有共享物理网口 MAC 别名，且没有显式绑定。即使 hostname、machine-id、板型和 OS 完全相同，也必须保留为不同板卡。
- **无法判断**：所有已知 MAC 都变化、网卡被更换，且没有可验证的板级唯一序列号时，不能自动猜测是同一块板。此时保留新记录，需要用户明确绑定；`hisi,boardid` 等值只能作为辅助证据，不能在未验证唯一性前单独当身份键。
- **同一 SSH 端点**：配置的主机名和一条发现记录可能解析到同一个 IP。在线检查按实际连接到的 `IP:port` 去重，只点亮一个端点；若两边 MAC 不同，仍保留为身份冲突并提示显式绑定，绝不自动合并。环境探测也不会把 MAC 不匹配的板写入配置目标的身份关联。

如果某块已配置的板没有开机，或者当前网段找不到它的主机名，`ascend_probe` 对那个 target 返回 `offline/unreachable`，并明确“未采集到 SoC、CANN、驱动”。这只是网络电源事实，不能写成 310B 不支持，也不能拿另一块在线板的结果替代。网络迁移后直接重新扫描即可；如果开发板接在非默认路由的有线副网卡上，临时调用 `ascend_discover cidrs=[...]`，不要把临时网段写死到 profile。

调用示例：

```text
ascend_discover
ascend_discover cidrs=["10.42.0.0/24"]
```

发现到的板卡可直接作为 target：

```text
ascend_probe target=ascend-c0742bfddd7a
```

对 10 块以上开发板，建议每块板第一次通过串口设置唯一主机名，之后用当前活动网段做周期扫描；如果实验室有多个固定网段，再在 `discovery.cidrs` 中显式列出。网络找不到时，先用 `ascend_serial_probe` 从串口读取当前 IP，再回到 SSH。串口工具只执行只读网络/诊断命令，不做网络配置修改。

### Skill 安装

插件 tarball 携带 [310B 技能目录](skills/)，含 [msprof 性能分析](skills/ascend310b-msprof/SKILL.md)。DSH 不会从已安装插件自动复制 skill。推荐在仓库根目录运行 `npm run skills:sync`，用 `npm run skills:check` 验证 `.dsh/skills/` 与本插件及可用的外部 `dsh-writing-suite` 源文件一致；如果需要用户级安装，可将本插件 `skills/` 目录复制到 `$DSH_HOME/skills/`：

```powershell
$plugin = "<教材仓库根目录>\tools\dsh-plugin-ascend310b-debug"
New-Item -ItemType Directory -Force "$env:USERPROFILE\.dsh\skills" | Out-Null
Copy-Item -Recurse -Force "$plugin\skills\*" "$env:USERPROFILE\.dsh\skills"
```

目录名、frontmatter `name` 和文档引用必须完全一致，全部使用 `ascend310b-` 前缀；专项调试 skill 使用 `ascend310b-<domain>-debug`，其中设备专项固定为 `ascend310b-camera-debug`、`ascend310b-microphone-debug`、`ascend310b-speaker-debug`。

案例测试使用 `ascend310b-case-testing`：程序从 GitHub 固定 commit 在板端检出，模型从 Hugging Face 固定 revision（默认 `hf-mirror.com`）下载；不能把作者电脑上的模型、ONNX/OM、数据集或未提交源码通过 `scp`/`rsync` 复制后当作发布证据。离线包只能标为 `offline-bundle`，并附带来源、revision、字节数和 SHA-256。

项目级 skill 更新后需要新建 DSH 会话；host 半边的工具需要重启桌面应用，浏览器面板刷新即可。

SSH 采用**公钥认证**（`BatchMode=yes`），不会读取或保存密码。首次连接使用 `StrictHostKeyChecking=accept-new`；更严格的环境应先手工核对并写入目标板指纹。板端首次配置见教材附录 1 的 SSH 免密章节。

升级时重复第 1 步和第 5 步即可；源码目录中的 `README.md`、`docs/`、`test/`、`scripts/` 和 `data/` 会一起复制，方便使用者在本地复核。许可证与审核记录见 [`LICENSE`](LICENSE) 和 [`docs/installation-audit.md`](docs/installation-audit.md)。

Linux/macOS 的 profile 路径是 `$DSH_HOME/profiles/desktop/node_modules/dsh-plugin-ascend310b-debug`，等价复制命令为：

```bash
plugin="<教材仓库根目录>/tools/dsh-plugin-ascend310b-debug"
dest="$DSH_HOME/profiles/desktop/node_modules/dsh-plugin-ascend310b-debug"
mkdir -p "$dest"
cp -R "$plugin"/. "$dest"/
```

两个 PowerShell 验证脚本仍只在 Windows 上运行；其他平台先跑 `npm test`。

## 工具

| 工具 | 作用 | 关键参数 |
| --- | --- | --- |
| `ascend_probe` | 在目标板执行**只读**探测脚本并解析 | `target`、`rawText`（解析已有记录）、`timeoutMs` |
| `ascend_ssh_key_setup` | 为固定`HwHiAiUser`账号生成或复用Ed25519密钥，一次性登记公钥、修正权限并以`BatchMode=yes`验证免密登录 | `target`、`identityFile`、`dryRun`、`allowStateChange` |
| `ascend_discover` | 扫描私有网段、按逻辑板卡 ID 和多网口 MAC 别名建资产表并记录驱动/CANN/系统变化 | `cidrs`、`user`、`port`、`concurrency`、`timeoutMs`、`inventoryPath` |
| `ascend_serial_probe` | 以 HwHiAiUser 串口登录后读取主机名、IPv4、接口、MAC 和默认路由，并自动尝试 SSH 写入设备列表 | `port`、`baudRate`、`timeoutMs` |
| `ascend_serial_exec` | 以 HwHiAiUser 执行一条只读诊断命令 | `command`、`port`、`baudRate`、`timeoutMs` |
| `ascend_check` | 用 `rawText` 或现场探测得到环境报告 | `target`、`rawText`、`repoRoot` |
| `ascend_debug_plan` | 按症状/领域生成分层调试计划 | `symptom`、`area`、`target`、`rawText`、`maxEntries` |
| `ascend_sample_index` | 检索 `samples/` 里的样例入口与测试命令 | `query`、`archetype`、`limit`、`repoRoot` |
| `ascend_board_exec` | 执行**单条只读**诊断命令 | `command`、`target`、`run`、`timeoutMs` |
| `ascend_camera_capture` | 通过`v4l2-ctl --stream-mmap`读取非空帧；MJPG直接保存相机JPEG，YUYV先用标准库转换为RGB，再仅用Pillow编码预览JPEG；不导入OpenCV、NumPy或FFmpeg | `target`、`device`、`width`、`height`、`pixelFormat`、`frameCount`、`allowStateChange`、`dryRun` |
| `ascend_microphone_record` | 从 ALSA 或 PulseAudio/PipeWire source 按请求秒数录制 PCM16 WAV，返回实际 WAV 时长、采集耗时、总耗时、RMS、峰值、全零和削波比例 | `target`、`backend`、`device`、`sampleRate`、`channels`、`durationSec`、`allowStateChange`、`dryRun` |
| `ascend_speaker_test` | 生成低幅度正弦 WAV，通过 ALSA 或 PulseAudio/PipeWire sink 播放；人耳结论保持未确认 | `target`、`backend`、`device`、`frequency`、`durationSec`、`allowStateChange`、`dryRun` |
| `ascend_play_recording` | 通过已确认的 ALSA/Pulse sink 回放插件刚录制的麦克风 WAV；只接受固定录音目录中的路径 | `target`、`backend`、`device`、`recording`、`allowStateChange`、`dryRun` |
| `ascend_board_run` | 显式执行下载、ATC、Python、pytest、msame 或教程脚本 | `command`、`cwd`、`target`、`allowStateChange`、`environment`、`dryRun`、`timeoutMs` |
| `ascend_apt_install` | 通过 `HwHiAiUser + sudo` 安装受控 apt 软件包，密码仅走 SSH stdin | `target`、`packages`、`update`、`allowStateChange`、`dryRun`、`timeoutMs` |
| `ascend_model_download` | 下载华为云、HF mirror 或 GitHub 网页代理资产，支持临时文件原子替换和可选 SHA-256 校验 | `source`、`url`/`repoId`、`filename`、`destination`、`githubProxy`、`sha256`、`allowStateChange` |
| `ascend_ui_capture` | 用宿主机 Edge/Chrome 截取开发板前端页面 | `url`、`output`、`width`、`height`、`waitMs`、`allowStateChange` |

`ascend_ssh_key_setup`只接受SSH target，且解析后的账号必须是`HwHiAiUser`。首次登记密码依次取`config.sshPassword`、target的`sshPassword`、`config.serial.password`或`config.sudoPassword`，通过临时ASKPASS程序交给OpenSSH，不接受密码参数、不写入argv或日志。板端操作只追加去重后的公钥，不覆盖已有`authorized_keys`；检测到`.ssh`或授权文件为符号链接会拒绝。验证成功后私钥路径写入本地资产表的`preferences.sshIdentityFiles`，后续SSH工具使用`BatchMode=yes`和`IdentitiesOnly=yes`。

浏览器侧另有 **昇腾310B调试** 面板：顶部提供“检查在线”“串口发现”“局域网扫描”，左侧按逻辑板卡 ID 展示当前板与历史记录（同一块板的稳定网口 MAC 显示为别名），右侧按“概览 / 摄像头 / 音频接口 / 串口记录 / 开发板记录 / 调试 / 原始输出”分区。板卡名称只表达 `Orange Pi AI Pro 8T / 20T` 档位；NPU 内存与系统内存不是同一概念，因此不再把 `npu-smi` 的 Memory-Usage 总量误写进硬件名称。概览显示 SoC、健康/温度、NPU 已用/总内存、CANN、驱动和分类更新时间；存储表显示块设备的介质类型（NVMe/SATA固态硬盘、SD卡、eMMC、USB存储等）、文件系统、挂载点、总容量、已用和剩余可用容量，数据来自板端`df`与`lsblk`；当根文件系统只报告`/dev/root`时，会用`lsblk`的挂载点映射还原真实分区和SD/eMMC/NVMe类型；“检查在线”仅表示本次 SSH 端口可达，不表示 CANN、外设或推理验收通过。摄像头页提供带有设备名称、`/dev/videoN`、Video Capture/Metadata/多平面能力标识的 V4L2 枚举与单帧采集，采集成功后在固定预览框中显示 JPEG；像素格式、分辨率和 FPS 均来自该节点 `v4l2-ctl --list-formats-ext` 的实际输出，metadata-only 节点会明确禁用。音频接口页在同一屏显示麦克风输入、扬声器输出和录音回放；输入与输出可以独立测试，录音回放使用当前输出 Sink，听到声音仍需人工确认。枚举区列出 ALSA、PulseAudio/PipeWire、蓝牙和 USB 事实；蓝牙配对/连接先在系统侧完成，插件不自动配对。串口记录页保留成功、失败和取消的阶段时间线及脱敏 transcript，用于区分 COM 占用、登录失败、网络信息读取与 SSH 验证失败；记录只保存在本机且可明确清理。开发板记录页显示当前板的身份、IP/MAC、软件变化和串口状态；调试页提供症状、样例和案例依赖；原始页保留事实、探测节选和版本组合。面板在探测之前所有版本字段显示**未采集**；探测到非 310B 芯片时，面板顶部会明确写出“不适用”。

面板启动时直接读取**最近一次保存的设备信息**，不会自动反复执行整板探测。更新动作按项目需要分开：

- “检查在线”：只检查当前开发板 SSH 端口是否可达，不读取 CANN、驱动或外设。
- “更新系统信息”：只更新硬件、操作系统、NPU、CANN、驱动和 ATC 事实，不执行 Python/conda 环境导入。
- “更新摄像头信息”：只更新 V4L2/USB 设备、格式、分辨率和 FPS。
- “更新音频接口信息”：只更新 ALSA、PulseAudio/PipeWire 和蓝牙事实。

摄像头、音频和 USB 卡片分别显示所属类别的更新时间，系统刷新不会把外设旧数据伪装成刚更新。刷新采用固定高度状态槽，在线检查中的旧结果会明确标为“上次检测”。面板外壳钉在视口剩余高度里：顶栏和状态槽不随操作增高，概述/摄像头/音频等页签叠在同一矩形中只切换可见性，离线设备折叠只在左侧列表内部滚动，不会把右侧工作区往下推。主工作区采用统一固定列模板：左侧板卡栏固定248px，概览固定3列，外设固定2列，测试表单固定3列，格式和音频固定2列；所有事实表使用`table-layout:fixed`并声明列比例，因此切换不同板卡时不会因为主机名、IP、设备数量或缺失字段改变列宽。

左侧点击任一开发板只切换该板的历史报告，不会因为历史板离线而启动阻塞式 SSH 探测。绿色只表示**本次 SSH 可达**，红色表示本次不可达，灰色表示尚未检测；本次明确离线的非当前设备会默认折叠到“显示历史记录”中。不同 target 实际连到同一个 SSH 端点时只显示一个在线端点；MAC 不一致会标为“身份冲突”，要求用户在开发板记录中显式绑定。历史变更显示为独立的“已变更”徽标，不再覆盖在线颜色。点“串口发现”会通过 profile 的串口登录读取当前板卡主机名、IPv4、接口、MAC 和默认路由，并自动尝试 SSH 探测后写入设备列表；点“局域网扫描”默认只扫描当前默认路由所在物理网段，profile 的 `discovery.cidrs` 非空时才作为固定覆盖，并在结果中显示实际 CIDR、SSH 开放数和记录文件路径。

### HTTP 路由

面板使用十六条同源路由：`GET /ascend310b-debug/report.json` 返回最近一次探测形成的报告；带 `?fresh=1` 时绕过 120 秒缓存，但仍不执行板端探测。`POST /ascend310b-debug/liveness` 并行检查 target 的 SSH 端口，按实际远端 `IP:port` 去重同一端点并返回需要显式绑定的 MAC 身份冲突；`POST /ascend310b-debug/probe` 执行整板环境探测；`system-refresh`、`camera-refresh`、`audio-refresh` 分别只刷新系统、V4L2/USB 和 ALSA/Pulse/Bluetooth facts，`POST /ascend310b-debug/discover` 执行局域网扫描，`GET /ascend310b-debug/camera-preview` 只返回固定目录中的 `camera-*.jpg`，`POST /ascend310b-debug/camera-capture`、`microphone-record`、`speaker-test`、`play-recording` 分别执行固定外设动作，录音和回放证据位于 `/tmp/ascend310b-debug/peripherals`，`POST /ascend310b-debug/bind` 将由用户明确确认的发现板绑定到已有配置，`POST /ascend310b-debug/serial-probe` 执行串口发现并尝试 SSH 写入开发板记录，`GET /ascend310b-debug/serial-sessions` 读取本机串口会话列表或一条详情，`POST /ascend310b-debug/serial-sessions/clear` 在显式确认后清理本机会话记录。面板右上角的“检查在线”“串口发现”“局域网扫描”，以及系统、摄像头、音频页内的分类更新按钮调用这些路由。

### CPU频率测量实验

CPU频率不进入默认探测，也没有注册成工具或面板按钮。当前课程8T/20T镜像没有可用的`cpufreq`策略，`npu-smi cpu-freq-up`不受支持，`BogoMIPS`不能换算成频率。需要比较超频版和公版时，按[CPU频率测量实验](docs/cpu-frequency-measurement.md)使用显式`sudo`和ARM PMU周期计数做短时满载测量，并同时记录CPU温度、重复次数和8T/20T档位。

该实验会短时占满一个CPU核心，属于主动测量而非被动读取。它不随`ascend_probe`执行，不能把结果写成NPU性能，也不建议为此启用root SSH账户。

### 面板预览

`data/panel-preview.html`、`.svg`、`.png` 是用一次真实 8T 探测记录渲染的面板预览，方便在没有打开 DSH 时检查字段与措辞。重新生成：

```powershell
node scripts/render-panel-preview.mjs <探测记录文件> data/panel-preview.html data/panel-preview.svg
```

## 只读诊断与任务执行

`ascend_board_exec` 仍然是严格只读工具。它只接受白名单内的诊断程序，并拒绝管道、链式命令、重定向、命令替换、包安装、服务重启和设备写操作；`target: local` 会被拒绝，避免把控制器主机当开发板读取凭据。`run: false` 只校验并返回等价调用，不执行。

教程下载、模型转换和样例运行使用独立的 `ascend_board_run`：

- 默认 `environment: "ascend"` 会激活统一环境、设置 `PYTHONNOUSERSITE=1`、加载 conda 和 CANN；环境不存在时任务直接失败，不会静默回退 `base`。显式设为 `"base"` 只用于系统诊断，`"none"` 用于裸 SSH shell；
- 必须显式传入 `allowStateChange: true`；
- target 必须将 `workdir` 配为 `/home/HwHiAiUser/Documents/Ascend310/workspaces`；缺失时任务被拒绝，不会回退到 home。`cwd` 仅限工作区、`deployments/` 发布树或 `/tmp/ascend310b-debug/`；
- 默认拒绝 `sudo` 和递归/强制删除，分别在需要时传入 `allowPrivileged`、`allowDestructive`；这些开关是命令策略提示，不是 OS 沙箱，不能把任意脚本变成安全脚本；
- `ascend_board_run` 只接受显式 `allowStateChange` 且拒绝 local target、编码后管道、`su`/`doas`/`pkexec`、重启和直接写块设备；仍应在隔离的开发板账户和已知教程脚本上使用；
- 仍拒绝 `npu-smi set/reset/upgrade`、重启、关机和直接写块设备；
- 支持 `source`、`conda activate`、`python`、`pytest`、`bash`、`atc`、`msame`、`wget` 和 `curl`；
- `dryRun: true` 只显示解析后的命令，不执行。

`ascend_model_download` 的下载路由：

- 华为云 OBS：保留原始 `huaweicloud.com` / `myhuaweicloud.com` URL，直接下载；
- Hugging Face：把请求解析到 `https://hf-mirror.com/<repo>/resolve/<revision>/<file>`；
- GitHub：使用网页代理，默认 `https://gh-proxy.com/https://github.com/...`，可通过 `githubProxy` 或 profile 的 `config.githubProxy` 替换；
- 不把模型二进制、ONNX、OM 或数据集写进插件源码或 Git。

调试计划中出现的 `source`、`python -c`、`atc`、`conda activate`、`wget` 和管道命令是教程实际步骤；只读工具不会执行它们，必须改用 `ascend_board_run`，并在 `dryRun` 通过后显式运行。

### ATC产物兼容后缀

310B的OM文件不能跨算力档位或CANN版本复用。文件名统一使用简化后缀，例如CANN 9.1.0、8T板：

```text
model_8t_cann9.1.om
```

ATC命令仍单独指定实际`--soc_version`；文件名只带算力档位和CANN主次版本。输出OM必须有SHA-256和完整ATC命令。

若算力档位或CANN版本缺失，插件会标记`missing`并拒绝给出可复用的OM命名；不得用另一档位或另一CANN版本的同名OM顶替。

## 前端截图

`ascend_ui_capture` 在宿主机用 Edge/Chrome 无头模式访问开发板 HTTP 页面并保存 PNG：

- 先用 `ascend_board_run` 启动并确认页面可访问；
- 传 `url`、`output`、`allowStateChange: true`；
- 默认视口 `1440x900`，可指定 `width`、`height`、`waitMs`；
- 输出必须在插件 `artifactRoot`（默认当前工作区）内且以 `.png` 结尾；
- 返回截图路径、尺寸、字节数、SHA-256、浏览器和耗时；空白或旧截图不会被当作本次证据。

这解决 chapter/case 的“运行日志有了，但前端交互结果没有证据”的问题；截图不替代 API/健康检查，二者都要保存。

## 版本配套判定

`pairing.verdict` 共五种，全部带证据级别：

| verdict | 含义 | 证据 |
| --- | --- | --- |
| `observed-match` | 探测到的组合与教材中已记录的某一组一致 | `observed-pass` |
| `documented-pairing` | CANN 发布线与所查 HDK 线配套 | `documented` |
| `documented-unpaired` | 发布线已收录，但驱动 major.minor 不在记录的 HDK 线内 | `inferred` |
| `undocumented-cann` | CANN 不在收录的发布线内，需查版本配套表 | `untested` |
| `incomplete` | 缺 CANN 或驱动，不做判定 | `untested` |

**"没有记录"永远不等于"不支持"。** 这是插件的核心区分。

## 依赖与端口

- 主机：Node.js ≥ 18（仅用 `node:` 内置模块与 DSH 提供的 `@deepseek-ai/dsh-tools`）。串口自动发现/登录在 Windows 使用系统 `powershell.exe`；Linux/macOS 需要安装 PowerShell 7（`pwsh`），否则网络探测和只读工具仍可用，但串口发现会明确失败。
- 板端：探测需要SSH、`bash`、`npu-smi`、CANN和驱动。普通任务执行还需要`bubblewrap`，用只读根文件系统限制写入；缺少`bwrap`时任务会失败关闭。`sudo`系统管理任务必须显式设置`allowPrivileged:true`，与本机镜像不兼容user namespace的NPU/DVPP任务必须显式设置`allowUnsandboxed:true`；这两种选择都会离开文件系统沙箱，响应中会保留原始命令供审计。
- 本机没有 NPU：本机只能做语法、解析与规划测试。**不要在本机运行 CANN/ATC/PyACL/OM/npu-smi/DVPP。**

## 探测环境差异：`shell-environment-only`

非交互 SSH 默认不会 source CANN，`import acl` 与 `atc` 在那里失败并不代表板卡有问题。探测脚本因此把这两项**跑两遍**：

| 事实键 | 含义 |
| --- | --- |
| `aclImport` / `aclImportSourced` | 基础探测中 source `set_env.sh`（有 conda 时先 `conda activate base`）后的系统结果 |
| `aclImportBare` | 裸 SSH shell 的结果；与 sourced 相反时保留下来，并生成 `aclImportNote` |
| `ascendEnvPresent` / `ascendEnvPrefix` | 统一 `ascend` 环境是否存在及其绝对路径 |
| `ascendEnvVersion` / `ascendEnvAbi` | 必须为 Python `3.9.25` / `cpython-39-...` |
| `ascendEnvIsolated` | 直接运行解释器时的 user-site 状态，仅作诊断 |
| `ascendEnvPolicyIsolated` | 以案例启动策略设置 `PYTHONNOUSERSITE=1` 后必须禁用 user-site |
| `ascendEnvAclImport` | 在 `ascend` 内 source CANN 后导入 PyACL 的结果 |
| `ascendEnvAclruntime` | 在 `ascend` 内 source CANN 后导入 `aclruntime` 的结果 |
| `ascendEnvMindsporeContext` | 在 `ascend` 内实际设置 MindSpore `device_target=Ascend` 的结果；仅找到包文件不算通过 |
| `ascendEnvPackages` | 统一案例依赖的关键模块覆盖情况，包括 FAISS、Torch、aiortc、PySide6、USB 和 MIDI |
| `atcOnPath` / `atcPath` | 从 `PATH` 或 `latest/bin/atc` 解析到的可执行文件；某些 CANN 构建不认 `--version`，此时以路径为证据 |

`/dev/davinci*`、`lsmod`、`npu-smi` 与版本文件不依赖 shell 初始化，读不到就是板端事实缺失。

## 测试

```powershell
cd <教材仓库根目录>\tools\dsh-plugin-ascend310b-debug
npm test                                                       # 全部离线测试
node test/smoke.mjs <教材仓库根目录>                            # 含样例索引与 HTTP 路由
node scripts/generate-sample-index.mjs <教材仓库根目录>         # 重新生成样例索引
node scripts/live-probe.mjs <user@host>                         # 直接对真实板卡跑一次只读探测
powershell -File scripts/verify-profile.ps1 -RepoRoot <仓库>    # 用一次性 profile 启动并验证插件
powershell -File scripts/check-patch-compose.ps1                # 验证 profile patch 能被解析并生效
```

`npm test` 覆盖：解析、版本判定、适用范围（310B 内/外/未确认）、调试计划、样例检索（含中文症状）、只读命令白名单与绕过回归、显式任务执行策略、HF/GitHub/Huawei 下载 URL 归一化、浏览器半装配、面板渲染（含非 310B 拒绝提示）、可移植性与冒烟路由。

**主机半改动需要重启 DSH 才会生效。** 桌面 Electron profile 由应用托管，`dsh --profile desktop` 会拒绝执行，所以改动后用 `verify-profile.ps1` 先在一次性 profile 里验证；浏览器半会热更新，主机半（工具与路由）要重启应用。重启前可以用 `live-probe.mjs` 直接确认板端探测结果。

命名约定：

- 板卡档位：`Ascend310B1` → 20T，`Ascend310B4` → 8T（`documented`）。
- 证据词汇：`documented`、`inferred`、`observed-pass`、`observed-fail`、`untested`。
- 档位与 IP 无关：结果按 **SoC + 档位** 归档，不按板卡名或地址合并。
