# FPI 定制功能说明

本目录集中放置当前分支相对主版本新增的 FPI 定制能力。后续合并 `main` 时，应优先保持主版本代码不变，只在少量接入点调用本目录能力。

## 功能范围

当前只包含两个核心功能，并提供围绕动态 MCP 指令的后台角色介绍生成辅助：

1. 动态 MCP：从外部软件服务动态获取设备控制方法，转换为本地 MCP 工具，并在工具变化后触发平台重新发现；设置页可按客户端切换表格查看最近一次获取到的指令列表和获取时间。
2. 智能音箱模式：根据平台 TTS 回复内容调用第二模型，判断是否需要继续聆听。
3. 角色介绍生成辅助：在已配置第二模型时，根据当前动态 MCP 指令快照和用户输入背景生成可复制到小智后台的角色介绍。

## 模块结构

| 路径 | 说明 |
| --- | --- |
| `dynamicmcp/` | 动态 MCP 外部接口客户端、方法元数据解析、运行态命令快照和工具定义构建。 |
| `dynamic_mcp_refresh.py` | 动态 MCP 初始加载、按分钟定时刷新、失败客户端异步重试、工具签名比较、空闲重建平台会话。 |
| `smart_speaker.py` | 智能音箱模式配置读取、TTS 文本收集、第二模型判定和状态流转。 |
| `role_introduction.py` | 根据当前动态 MCP 指令快照和用户输入背景调用第二模型，生成小智后台角色介绍文本。 |
| `settings_support.py` | FPI 设置页桥接辅助：配置路径常量、动态 MCP 快照、第二模型配置校验和测试调用，避免主设置模型承载业务细节。 |
| `app_icon.py` | GUI 启动时设置应用图标和 Windows AppUserModelID，解决任务栏运行时图标为空的问题。 |
| `package/` | FPI Windows 独立打包配置：先用 PyInstaller 生成程序目录，再用 InnoPackager 生成安装包。 |
| `qml/FpiOptionsTab.qml` | FPI 独立配置页，只由参数设置窗口薄引用。 |
| `docs/` | FPI 定制流程文档、当前架构图、动态 MCP 外部接口协议和流程图，避免散落到主版本文档目录。 |
| `REBASE_GUIDE.md` | 后续变基到新 `main` 架构时的冲突处理和接入点维护提示。 |

## Windows 打包流程

FPI Windows 打包文件集中在 `package/` 目录，不再修改主版本 `build.json`、UnifyPy 配置或主版本打包文档。

当前打包拆成两个步骤：

1. 执行 `package/Build-WindowsDist.ps1`：使用项目 `.venv` 中的 Python 和 PyInstaller 生成 `dist/小智AI语音助手` 程序目录。该步骤会把运行需要的 `models`、`src`、`assets`、Opus 和 WebRTC APM 运行库放入 dist。
2. 执行 `package/Package-Windows.ps1`：使用 `xiaozhi-ai-assistant.packproj.json` 和 `InnoPackager.Cli.exe` 生成安装包。

`Package-Windows.ps1` 支持以下方式：

```powershell
# 交互选择完整安装包、精简安装包或全部方案
powershell -NoProfile -ExecutionPolicy Bypass -File src\fpi\package\Package-Windows.ps1

# 直接生成完整安装包
powershell -NoProfile -ExecutionPolicy Bypass -File src\fpi\package\Package-Windows.ps1 -Scheme full

# 直接生成精简安装包
powershell -NoProfile -ExecutionPolicy Bypass -File src\fpi\package\Package-Windows.ps1 -Scheme code-update

# 只预览文件匹配结果，不生成安装包
powershell -NoProfile -ExecutionPolicy Bypass -File src\fpi\package\Package-Windows.ps1 -Scheme code-update -PreviewOnly
```

交互模式下，脚本只先读取本地打包配置中的方案列表，显示菜单后才检查 `InnoPackager.Cli.exe`、dist 主程序和文件匹配结果，避免菜单出现前长时间无反馈。正常控制台中可直接按 `1`、`2`、`A` 或 `Q` 选择，不需要回车；空白按键会被忽略，不会反复输出无效选择。

完整安装包面向首次安装；精简安装包只包含入口程序和运行期代码文件，要求目标机器已经安装过完整包，适合快速验证 FPI 分支代码改动。

## 主版本接入点

为减少后续合并冲突，主版本代码只保留必要接入：

1. `src/plugins/mcp.py` 创建 `DynamicMcpRefreshCoordinator`，并继续负责 MCP 消息分发。
2. `src/bootstrap/container.py` 在 TTS stop 时调用 `SmartSpeakerController`，并提供空闲重建协议会话接口。
3. `src/fpi/qml/FpiOptionsTab.qml` 提供独立 FPI 配置页。
4. `src/utils/config_manager.py` 只保存 FPI 配置默认值。

## 动态 MCP 外部接口

完整字段说明、请求响应示例和刷新规则见 `docs/动态MCP外部接口协议.md`。

方法列表接口：

```text
GET /voiceapi/info/getmethodlist
```

响应中的 `Data.Methods` 每项使用字段 `ID`、`Name`、`TemplateName`、`Description`、`SubCmdList`、`Parameters`；小智动态 MCP 使用 `{TemplateName}_{ID}` 作为内部工具名。

执行接口：

```text
POST /voiceapi/command/execute
```

请求体示例：

```json
{
  "CommandId": "cmd_101",
  "Parameters": {
    "valveNo": 3,
    "duration": 15
  }
}
```

## 合并原则

- FPI 业务逻辑优先放在本目录，不扩散到主版本通用模块。
- 主版本协议、唤醒词、音频处理、内置 MCP 工具以 `main` 为准。
- 如必须改主版本文件，只保留薄接入点和通用能力，不写 FPI 业务细节。
- 不增加兼容旧架构的兜底逻辑，按当前主版本架构运行。
- 后续变基时按 `REBASE_GUIDE.md` 处理冲突：先接受 `main` 新架构，再把 FPI 注入点重新适配进去。
