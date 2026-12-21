---
name: verifying-ios-features
description: Use when an iOS change requires runtime verification, a running iOS app needs debugging, or an iOS screen needs comparison with Figma or a screenshot. 适用于 iOS 功能验收、回归测试、界面走查、模拟器或真机调试、Device Hub 操作和截图对比。
---

# iOS 功能调试与验收

**用同一台设备上的实际操作和结果判断功能是否通过。** 按用户要求和仓库约定决定验收范围。项目要求改后验收时主动执行，要求显式请求时仅在用户提出验证后运行。只改文档、只问代码或只要求编译时不扩大检查范围。

| 任务 | 操作 |
| --- | --- |
| 查看当前页面、回包或调试现场 | 核对设备后直接取证。保留草稿、进程、断点和页面，跳过构建、安装与重启 |
| 验证最新改动 | 选设备，构建、安装、启动，确认前台 App 后从实际入口验收 |
| 核对已有截图 | 对照同一状态的设计稿，只判断可见内容 |

从运行手册、Scheme 和代码确认实际入口、预期、最低系统、构建配置、服务、账号及启动参数和环境变量的优先级。**生产或共享数据默认只读**，localhost 也可能连共享库。删除、支付等操作前确认隔离环境生效且数据可丢弃。无法隔离时只做安全部分。

## 1. 选定设备

默认用模拟器。只提机型、插着手机或 Device Hub 选中了手机，均沿用模拟器。用户明确指定真机或指向连接中的手机时才用真机。目标不可用时报告具体原因，不自行切换设备类型，已有的其他设备结果单列。

在 Xcode → Open Developer Tool → Device Hub 核对机型、iOS 版本和完整 UDID。用 Computer Use 时，`cua_repl` 首次调用单独执行 `var hub = await cua.getApp("DeviceHub")`，按返回的工具说明读取窗口。重名时展开 Info。后续构建、测试、操作和截图均使用选定的 `UDID`，不用 `booted` 代指。

### 模拟器与共享占用

- 查 `xcrun simctl list devices booted` 和 `xcrun simctl list devices available`。Booted 只代表开机。对照 Xcode 的 Run/Test、`xcodebuild` 的目标和其他任务的操作，确认无人占用。
- **同一台 Mac 串行使用一台模拟器，包括命令行测试。** 有人在启动或使用时先做独立工作。只剩设备操作时告知用户正在等待，每 30～60 秒复查，释放后按原 UDID 自动继续，无需等关机。即使赶发版，也不另开、克隆、换机、覆盖安装、中断对方或跳过验收。
- 复用空闲且符合要求的设备。全关机且无人启动时才选一台，用 `xcrun simctl bootstatus "$UDID" -b` 启动。缺少匹配机型或运行时时说明阻塞。Hub 不可用时可在 Simulator 中核对同一台设备。

### 真机

用 `xcrun devicectl list devices` 对照 Physical Devices，核实目标为 `physical` 且已连接。支持数据线或已配对且网络可达的设备。多台仍无法区分时请用户指定。

标识不清时先用 `OUT=$(mktemp -d)` 创建临时目录，再执行 `xcrun devicectl list devices --json-output "$OUT/devices.json"`。取 `result.devices[]` 里的 `properties.hardware.udid`（旧版 `hardwareProperties.udid`）作为**硬件 UDID**。顶层 `identifier` 是 CoreDevice ID。临时清单用后删除。

确认连接、解锁、信任和开发者模式。安装前检查项目现有签名、描述文件、证书和目标设备，真机 UI 测试另查 Runner 签名。遇阻时保留原应用、Team 和 Bundle ID。

## 2. 验证新代码

从仓库根目录使用项目运行命令、Xcode 的 Product → Run 或随技能提供的[构建脚本](scripts/build_run.py)，选一种即可。依赖 Scheme 的 Run 动作或专用环境时优先用 Xcode。使用脚本时把 `SKILL_DIR` 设为**当前加载的 SKILL.md 所在目录的绝对路径**，跨 shell 调用时重新传入。脚本会安装并重启目标 App。

例如，项目通过 CocoaPods 构建，且明确支持以 `-fixture` 连接隔离服务。先启动该服务，再执行以下命令。

```bash
python3 "${SKILL_DIR:?}/scripts/build_run.py" \
  --workspace Notes.xcworkspace --scheme Notes --configuration Debug \
  --udid "${UDID:?}" --launch-arg=-fixture
```

- 替换为实际工程、Scheme 和配置。CocoaPods 用 `--workspace`，独立工程用 `--project`。多个 App 用 `--target` 指定主应用。真机加 `--device-type device`。启动参数逐个用 `--launch-arg=值`，项目没有相应参数就省略。脚本不继承 Xcode Run 的启动设置。
- 脚本按 UDID 构建，从构建设置定位产物并校验平台和 Bundle ID，使用 `simctl` 或 `devicectl` 安装、启动。失败查输出的日志和首个相关错误。只安装的项目脚本还需单独启动。需要断点时确认 Xcode 已附加到目标进程。
- 按改动选 XCTest / XCUITest。先检查测试自身每次启动的 `launchArguments` 和服务指向。用相同工程和 Scheme 执行 `xcodebuild test`，带 `-destination "platform=iOS Simulator,id=$UDID" -parallel-testing-enabled NO -only-testing:测试目标/类/方法`，真机改为 `platform=iOS,id=$UDID`。核对实际执行数、失败和跳过项。

## 3. 取证与交付

1. 在同一台设备复用实时画面，真机没有画面时选 **View Screen**。依据辅助功能树（AX）操作，只有 Hub 外框时用最新截图定位。捕捉短提示时在同一次调用中执行 `await hub.click([x, y])`，紧接 `await hub.getAXStateAndScreenshot()`。先查结果再决定能否安全重试。
2. 若屏幕控制阻止真机拍照或录音，保留调试会话，暂停屏幕控制，请用户在手机上完成采集，再接回同一设备核实结果。只能观看且无法实际触发的交互记为未验证。
3. 沿指定入口触发主操作，核对画面、反馈和返回或重进后的状态。按风险补查空态、失败、重试等分支。对照设计稿时按屏幕逻辑宽度换算 pt，检查间距、文字截断、遮挡和资源。任务包含修复时在同一设备重跑受影响路径。
4. 用 `OUT=$(mktemp -d)` 保存本轮必要证据。模拟器运行 `xcrun simctl io "$UDID" screenshot "$OUT/result.png"`，真机用 Hub 截图并核实保存路径、时间和内容。敏感截图仅本地保存，保留现场供复查。

### 常见误判与停止信号

| 信号 | 处理 |
| --- | --- |
| `tee` 成功或找到了同名旧包 | 核对本次构建退出码和实际产物。构建失败就停止安装 |
| 已指定 destination 就能并行跑测试 | 显式关闭并行，避免测试克隆模拟器 |
| 测试全绿但目标用例 skipped | 查服务和前置条件，补跑前该项未验证 |
| 只见 Toast、模拟回调或手势后无变化 | 分开核实触发、业务结果和持久化。无法确认触发记未验证，已触发且结果违背预期记失败 |

**交付**时列出设备类型、机型、系统、配置与实际环境，分别说明构建、安装和启动结果。复用时写明「复用已运行应用」，不推断已包含最新改动。按入口逐项写出预期、观察、结论（通过／失败／未验证）和证据路径，指出模拟数据、差异、阻塞和剩余未验项。
