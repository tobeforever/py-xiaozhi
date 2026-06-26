# FPI 变基维护提示

本文给后续从 `main` 变基或合并时使用。目标是保留 FPI 两个定制功能，同时让主版本代码尽量保持最新架构。

## 核心原则

1. 本分支只维护两个 FPI 定制功能：动态 MCP、智能音箱模式。
2. 遇到冲突时，先接受 `main` 的新架构和新实现，再把 FPI 接入点按新架构重新挂回去。
3. 不要为了保留旧分支代码而回退 `main` 的协议、插件、设置页、音频、唤醒词等主流程。
4. 不要增加旧架构兼容兜底。当前 main 怎么组织，就按当前 main 的接口重新接入。
5. 新增文件优先放在 `src/fpi` 下；主版本文件只保留薄接入点。

## 变基时优先检查的接入点

| 文件 | FPI 接入意图 | 冲突处理提示 |
| --- | --- | --- |
| `src/plugins/mcp.py` | 创建 `DynamicMcpRefreshCoordinator`，订阅配置保存事件，退出时取消刷新任务并释放动态 MCP 资源。 | 保留 main 的 MCP 插件注册和消息分发逻辑，只重新接入 FPI 协调器。 |
| `src/bootstrap/container.py` | 创建 `SmartSpeakerController`，收集 TTS 文本，`tts:stop` 时优先交给智能音箱模式处理，并提供空闲重建协议会话方法。 | 先保留 main 最新状态机、音频插件、协议连接和 async/sync 回调写法，再把智能音箱入口接回当前流程。 |
| `src/bootstrap/protocols.py` | 给插件命令接口补充动态 MCP 需要的协议会话重建能力。 | 如果 main 改了命令接口名称或生命周期，按新接口改 `DynamicMcpRefreshCoordinator` 调用，不要强行保留旧签名。 |
| `src/mcp/mcp_server.py` | 支持替换动态工具列表。 | 保留 main 内置 MCP 工具注册、协议解析、消息响应逻辑；动态工具只作为可替换增量。 |
| `src/mcp/tooling.py` | 提供动态工具构建所需的最小能力。 | 只保留当前动态 MCP 协议实际需要的字段，避免恢复旧版本无关定义。 |
| `src/ui/gui/qml/windows/SettingsWindow.qml` | 薄引用 `src/fpi/qml/FpiOptionsTab.qml`，关闭设置窗口时丢弃未保存内存修改。 | 如果 main 改了设置窗口架构，优先适配新 tab/路由机制，FPI 页仍放 `src/fpi/qml`。 |
| `src/ui/shared/models/settings_model.py` | 暴露 FPI 配置项和第二模型测试入口，业务判断委托给 `src/fpi/settings_support.py`。 | 如果 main 设置模型重构，优先保留 Qt/QML 属性桥接，调整 `settings_support.py` 或新增 FPI adapter，避免把大段 FPI 逻辑写进主模型。 |
| `src/utils/config_manager.py` | 保存 FPI 默认配置。 | 只维护默认值，不写业务逻辑。 |

## 冲突处理顺序

1. 先查看 `main` 的提交说明和冲突文件的新结构。
2. 对主流程文件，优先保留 `main` 版本，再按上表补回 FPI 接入点。
3. 对 `src/fpi` 内文件，通常保留本分支版本；如 main 已新增同类通用能力，再改 FPI 模块去调用新能力。
4. 解决后检查是否仍满足：新增文件集中在 `src/fpi`，主文件只有薄接入。
5. 运行基础检查：

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; files=['src/fpi/dynamic_mcp_refresh.py','src/fpi/smart_speaker.py','src/fpi/settings_support.py','src/plugins/mcp.py','src/bootstrap/container.py']; [compile(Path(f).read_text(encoding='utf-8-sig'), f, 'exec') for f in files]; print('syntax ok')"
.\.venv\Scripts\pyside6-qmllint.exe -I src\ui\gui\qml src\ui\gui\qml\windows\SettingsWindow.qml src\fpi\qml\FpiOptionsTab.qml src\fpi\qml\FpiDynamicMcpCommandsWindow.qml
git diff --check
```

## 功能验收点

1. 动态 MCP 启动后能拉取 `/voiceapi/info/getmethodlist` 并注册工具。
2. 配置保存后会立即刷新动态 MCP 工具。
3. 工具列表变化后，空闲且协议通道打开时会重建平台会话，让平台重新请求工具列表。
4. 第二模型配置项独立于智能音箱开关，关闭智能音箱时仍可测试第二模型和生成角色介绍。
5. `tts:stop` 后能根据第二模型返回的 `missing_semantic` 决定是否重新开始聆听。
6. OpenAI Compatible 模式配置基础地址到 `/v1`；Ollama 模式配置主地址，实际请求 `/api/chat`。

## 不要做的事

1. 不要把 FPI 文档、流程图、调试示例放回 `documents` 或 `.vscode` 目录。
2. 不要恢复 `RECONNECT_PLATFORM_ON_CHANGE` 配置项，动态 MCP 工具变化后默认应触发空闲重连。
3. 不要在主版本 MCP、协议、音频模块中写 FPI 业务细节。
4. 不要为了兼容旧配置或旧协议扩大 `src/mcp/tooling.py` 的定义范围。
