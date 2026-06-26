# FPI 定制工作流程

本文说明当前分支在主版本 `py-xiaozhi` 架构上的两项定制能力，以及围绕动态 MCP 指令的角色介绍生成辅助：

1. 动态 MCP：从外部软件服务动态发现设备控制方法，并注册为本地 MCP 工具。
2. 智能音箱模式：根据平台回复的 TTS 文本，调用第二模型判断是否需要继续聆听。
3. 角色介绍生成辅助：在配置第二模型后，根据当前动态 MCP 指令和用户输入背景生成可复制到小智后台的角色介绍文本。

除以上两项外，唤醒词、本地模型、音频处理、平台连接、激活流程等均按主版本逻辑执行。

## 当前架构接入总览

![FPI 定制接入总览](images/fpi-current-architecture.svg)

旧版说明文档中的系统架构图、启动流程图、音频处理流程图和模块依赖图，优点是分层清晰、流程有先后顺序、接口边界容易阅读。当前文档吸收这些表达方式，但不沿用旧图中的 `Application`、`PyQt5`、`Vosk`、`IoT Manager` 等旧结构，避免把过期架构当成最新依据。

当前版本以主版本 `ServiceContainer`、`PluginManager`、`McpPlugin`、`PySide6 + QML`、`Sherpa-ONNX` 和协议管理器为基础。FPI 只保留动态 MCP 与智能音箱模式两个独立能力，主体代码集中在 `src/fpi`，主版本文件只保留少量薄接入点。

## 配置入口

FPI 定制配置位于 `参数设置 -> FPI 配置`，不放在系统选项页中。第二模型是独立配置项，同时供智能音箱持续对话判定和角色介绍生成使用，不隶属于智能音箱开关。

主要配置项如下：

| 配置项 | 路径 | 说明 | 默认值 |
| --- | --- | --- | --- |
| 软件 API | `FPI_OPTIONS.MCP_OPTIONS.SOFT_API.BASE_URL` | 每行一个地址，用于动态 MCP 客户端方法发现和执行。 | `http://127.0.0.1:5001` |
| 方法获取超时 | `FPI_OPTIONS.MCP_OPTIONS.SOFT_API.FETCH_TIMEOUT_SECONDS` | 拉取 `/voiceapi/info/getmethodlist` 的请求超时，避免服务端离线时卡住。 | `2` |
| 定时更新 | `FPI_OPTIONS.MCP_OPTIONS.SOFT_API.AUTO_REFRESH_ENABLED` | 是否在运行期间定时刷新动态 MCP 工具。 | `true` |
| 更新间隔 | `FPI_OPTIONS.MCP_OPTIONS.SOFT_API.AUTO_REFRESH_INTERVAL_MINUTES` | 定时刷新间隔，单位分钟，刷新前会检查系统是否空闲。 | `120` |
| 指令列表 | 运行态缓存 | 设置页只读表格查看每个客户端最近一次成功获取到的动态 MCP 指令、参数、最近状态和获取时间；多个客户端可在弹窗中切换。 | - |
| 智能音箱 | `FPI_OPTIONS.SOFT_OPTIONS.SMART_SPEAKER_MODE` | 是否启用基于第二模型的持续对话判定。 | `false` |
| 第二模型协议 | `FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_PROTOCOL` | 第二模型接口协议，可选 `openai_chat` 或 `ollama_chat`。 | `openai_chat` |
| 第二模型地址 | `FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_BASE_URL` | 第二模型基础地址，OpenAI Compatible 填到 `/v1`，Ollama 填主地址。 | 空 |
| 第二模型 Key | `FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_API_KEY` | 第二模型接口密钥，Ollama 原生接口可留空。 | 空 |
| 第二模型名 | `FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_NAME` | 第二模型名称。 | 空 |
| 请求超时 | `FPI_OPTIONS.SOFT_OPTIONS.SECOND_MODEL_TIMEOUT_SECONDS` | 第二模型请求超时时间。智能音箱判定直接使用该值；角色介绍生成会复用该配置，但最低按 10 秒等待。 | `2` |

“生成角色介绍”入口位于独立的第二模型配置区域。按钮只有在第二模型配置完整时可点击；生成时读取当前运行态动态 MCP 指令快照和用户输入的站点背景，只生成可复制文本，不直接写入小智后台。

## 启动阶段

![启动阶段动态 MCP 流程](images/fpi-startup-dynamic-mcp.svg)

启动时，主程序先执行主版本既有流程：

1. `main.py` 解析运行模式和通信协议。
2. `ServiceContainer` 初始化配置、状态管理、协议管理、插件管理和资源池。
3. 激活流程按主版本执行：准备设备指纹、加载配置、请求 OTA 配置，必要时进入验证码激活。
4. MCP 插件注册内置静态工具。
5. MCP 插件创建动态 MCP 初始加载任务，此任务异步执行，不阻塞软件继续启动和连接平台。

动态 MCP 初始加载的过程为：

1. 读取 FPI 配置中的软件 API 地址和方法获取超时。
2. 请求 `GET /voiceapi/info/getmethodlist` 获取方法列表。
3. 将外部方法转换为 MCP 工具定义，使用 `{TemplateName}_{ID}` 作为工具名，使用 `Name` 和 `Description` 形成工具说明，并生成输入参数 schema。
4. 注册到本地 `McpServer`。
5. 如果服务端离线或超时，本轮动态工具为空，软件仍继续完成平台连接。

## 运行时动态 MCP 刷新

运行期间，`McpPlugin` 负责动态 MCP 刷新任务。

刷新规则：

1. 仅当 `AUTO_REFRESH_ENABLED=true` 时启用。
2. 按 `AUTO_REFRESH_INTERVAL_MINUTES` 间隔触发。
3. 触发时先检查客户端状态，只有处于空闲状态时才刷新。
4. 刷新时先从 `McpServer` 移除上一轮动态 MCP 工具。
5. 重新请求外部软件服务的方法列表。
6. 基于最新方法列表重新生成 MCP 工具并注册到 `McpServer`。
7. 生成工具签名并与上一轮比较。工具名称、描述或参数 schema 变化时，认为平台需要重新发现工具。
8. 如果当前协议通道已打开、客户端仍为空闲状态，则客户端会断开并重新建立协议会话。平台重新收到 `hello` 后，应重新发起 MCP `initialize` 和 `tools/list`。
9. 如果协议通道未打开，本地工具列表已经更新，下一次连接平台时会携带最新工具列表。
10. 如果任一客户端获取失败，会保留该客户端最近一次成功的方法列表，并在后台最多异步重试 3 次；每轮获取完成后都会更新本地动态工具列表，工具签名变化时再按空闲重连条件触发平台重新发现。
11. 在配置界面点击保存后，会立即按最新配置刷新动态 MCP 工具，不需要等待下一轮定时刷新。
12. 配置界面的“查看当前指令”只读取本地运行态缓存，不主动请求外部软件；如果某客户端最近获取失败，会展示该客户端上次成功缓存的方法列表和获取时间。未配置软件 API 时，该按钮不可点击。

这里的“空闲状态”指客户端不是聆听中、不是播报中。这样可以避免在平台正在调用工具或正在进行语音会话时替换工具列表。

需要注意：MCP 的 `tools/list` 是平台侧主动请求。客户端本地刷新只是更新“当前可被查询的工具列表”；要让平台立即感知新增或删除的工具，需要平台在重建会话后重新请求 `tools/list`。当前实现优先采用空闲重连方式触发这一过程。

## 语音交互主流程

![运行阶段语音与 MCP 流程](images/fpi-runtime-voice-flow.svg)

主流程与小智协议保持一致：

1. 本地离线唤醒词或按钮触发会话。
2. 客户端打开 WebSocket 或 MQTT 音频通道，并发送 `hello`，其中 `features.mcp=true` 表示支持 MCP。
3. 平台返回 `hello`，携带 `session_id` 和音频参数。
4. 客户端发送 `listen:start`，并上传 Opus 音频帧。
5. 平台侧执行流式 ASR、LLM 推理和 TTS 合成。
6. 平台通过 JSON 消息返回 `stt`、`llm`、`tts` 状态，通过二进制帧返回 Opus 音频。
7. 客户端在 `tts:start` 时进入播报状态，在 `tts:stop` 时根据当前模式决定回到空闲或继续聆听。

平台需要调用本地能力时，使用 `type="mcp"` 的 JSON 消息承载 JSON-RPC 2.0：

1. 平台发送 `initialize` 初始化 MCP 会话。
2. 平台发送 `tools/list` 获取工具列表。
3. 工具列表中包含主版本内置工具和当前已注册的动态 MCP 工具。
4. 平台根据模型决策发送 `tools/call`。
5. 如果调用的是动态 MCP 工具，客户端将请求转发到外部软件服务 `POST /voiceapi/command/execute`。
6. 外部软件返回执行结果后，客户端包装为 MCP `tools/call` 响应发回平台。
7. 平台可将工具执行结果组织成 TTS 语音播报。

## 智能音箱模式

智能音箱模式默认关闭。第二模型配置在界面上独立展示；只有启用智能音箱模式时，第二模型才会参与 `tts:stop` 后的持续对话判定。

### 未启用时

未启用智能音箱模式时，客户端按主版本原始逻辑处理 `tts:stop`：

1. 如果当前是持续聆听模式，则清理输出缓冲，必要时重新发送 `listen:start`。
2. 如果不是持续聆听模式，则回到空闲状态。
3. 是否持续聆听由主版本的监听模式、AEC 和用户操作决定。

### 启用时

启用智能音箱模式后，客户端在本轮 TTS 播报期间收集文本，`tts:stop` 到达后执行以下流程：

1. 立即退出持续聆听，并发送 `listen:stop`。
2. 将设备状态置为空闲。
3. 如果本轮没有 TTS 文本，则保持空闲。
4. 如果第二模型地址、Key 和模型名配置完整，则调用第二模型。
5. 第二模型返回 `missing_semantic=true` 时，表示平台回复仍在等待用户补充信息，客户端重新发送 `listen:start` 并进入聆听。
6. 第二模型返回 `missing_semantic=false`、超时或调用失败时，客户端保持空闲。

第二模型接口支持 OpenAI Compatible 和 Ollama Chat 两种协议。OpenAI Compatible 会在基础地址后请求 `/chat/completions`，Ollama 会在主地址后请求 `/api/chat`。要求模型只返回 JSON，例如：

```json
{"missing_semantic": true, "text": "需要用户确认"}
```

## 动态 MCP 方法格式

动态 MCP 外部服务需要提供两个接口。

面向外部软件开发者的完整协议见 [动态 MCP 外部接口协议](动态MCP外部接口协议.md)。本节只保留客户端接入所需的最小格式说明。

方法列表接口：

```text
GET /voiceapi/info/getmethodlist
```

客户端期望响应中包含 `Data.Methods` 数组，每个方法包含：

| 字段 | 说明 |
| --- | --- |
| `ID` | 外部命令 ID |
| `Name` | 用户可读命令名 |
| `TemplateName` | 命令模板名，客户端会结合 `ID` 生成 `{TemplateName}_{ID}` 工具名 |
| `Description` | 给大模型看的方法说明 |
| `SubCmdList` | 规则语音短语列表，小智动态 MCP 不用于匹配 |
| `Parameters` | 参数列表 |

`Parameters` 中每个参数仅使用 `Name`、`Type`、`Description` 三个字段；`Type` 支持 `Int32` 等整型、`string`、`bool` / `boolean`，未知类型按字符串处理。当前协议没有定义 `required`、`default`、`enum`、`min`、`max`、`ParameterDesc` 等字段，客户端也不做旧版扩展兼容。

工具执行接口：

```text
POST /voiceapi/command/execute
```

请求体包含：

```json
{
  "CommandId": "cmd_xxx",
  "Parameters": {
    "param": "value"
  }
}
```

## 与主版本边界

本分支不改变以下主版本行为：

1. 离线唤醒词模型和模型目录。
2. WebSocket/MQTT 协议握手。
3. 激活、OTA 配置和平台连接流程。
4. 音频编解码、AEC、快捷键和 GUI 主体结构。
5. 内置 MCP 工具的注册和调用逻辑。

后续合并 `main` 时，以上部分应继续以主版本实现为准。FPI 定制代码应尽量保持在 `src/fpi`、MCP 插件少量接入点和独立设置页内。

## 参考资料

1. py-xiaozhi 语音交互模式说明：https://huangjunsen0406.github.io/py-xiaozhi/zh/guide/语音交互模式说明.html
2. py-xiaozhi 设备激活流程：https://huangjunsen0406.github.io/py-xiaozhi/zh/guide/设备激活流程.html
3. py-xiaozhi 小智 MCP 外挂接入指南：https://huangjunsen0406.github.io/py-xiaozhi/zh/mcp/xiaozhi-mcp.html
4. xiaozhi-esp32 WebSocket Communication Protocol：https://github.com/78/xiaozhi-esp32/blob/main/docs/websocket.md
5. xiaozhi-esp32 MCP Protocol Interaction Flow：https://github.com/78/xiaozhi-esp32/blob/main/docs/mcp-protocol.md
6. xiaozhi-esp32 MCP IoT Control Usage：https://github.com/78/xiaozhi-esp32/blob/main/docs/mcp-usage.md
7. 本目录：动态MCP外部接口协议.md
