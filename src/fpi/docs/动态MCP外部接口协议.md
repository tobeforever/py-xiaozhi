# 动态 MCP 外部接口协议

本文面向提供设备控制能力的外部软件服务。客户端会在启动、配置保存、定时刷新或失败重试时请求命令列表，把返回的命令注册为 MCP 工具；平台调用工具时，客户端再把调用转发给外部软件服务。

当前协议以 WMS3900 Voice `Api接口文档.md` 为准。旧版说明文档中的 `required`、`default_value`、`enum_values`、`ParameterDesc`、数组/对象等字段不是当前实现使用的协议字段；其中 `ParameterDesc` 已从接口移除。

## 接口总览

| 接口 | 方法 | 说明 |
| --- | --- | --- |
| `/voiceapi/info/getmethodlist` | `GET` | 返回当前已启用的语音命令列表。 |
| `/voiceapi/command/execute` | `POST` | 执行某个命令，由动态 MCP 工具调用时触发。 |

外部软件服务地址由 `FPI_OPTIONS.MCP_OPTIONS.SOFT_API.BASE_URL` 配置，可以配置多个地址。客户端会按地址分别拉取方法列表，并记录每个地址最近一次成功的方法列表；某个地址临时失败时，不会影响其他地址。

## 方法列表接口

请求：

```text
GET /voiceapi/info/getmethodlist
```

响应格式：

```json
{
  "Code": "200",
  "Data": {
    "Methods": [
      {
        "ID": "U026",
        "Name": "打开超标留样数据界面",
        "TemplateName": "SoftUISwitch",
        "Description": "当用户要求打开、切换到或查看超标留样数据界面时调用，用于打开软件中的超标留样数据界面。",
        "SubCmdList": "打开超标留样数据界面|切换到超标留样数据界面|查看超标留样数据界面",
        "Parameters": []
      },
      {
        "ID": "T001",
        "Name": "设置空调温度",
        "TemplateName": "AirConditionTempControl",
        "Description": "用于按指定摄氏度调节现场空调温度",
        "SubCmdList": "空调调到?度|空调打到?度|把空调调到?度|设置空调温度为?度|调节空调温度到?度",
        "Parameters": [
          {
            "Name": "Temperature",
            "Type": "Int32",
            "Description": "目标温度，单位摄氏度"
          }
        ]
      }
    ]
  }
}
```

方法字段：

| 字段 | 类型 | 必需 | 说明 |
| --- | --- | --- | --- |
| `ID` | string | 是 | 命令编号。执行接口会原样作为 `CommandId` 传回，要求全局唯一。 |
| `Name` | string | 是 | 命令配置名称，例如 `打开超标留样数据界面`。客户端会把它补充进工具描述，帮助模型理解用户可读命令名。 |
| `TemplateName` | string | 是 | 命令实现模板名称，例如 `SoftUISwitch`、`AirConditionTempControl`。客户端注册 MCP 工具时会生成 `{TemplateName}_{ID}`。 |
| `Description` | string | 否 | 给大模型看的命令说明，描述用户什么意图时调用、调用后做什么。 |
| `SubCmdList` | string | 否 | 给规则语音工具看的短语列表，多个短语用 `|` 分隔。小智动态 MCP 不用它做匹配，只记录在方法元数据中。 |
| `Parameters` | array | 否 | 结构化参数列表。为空或缺失表示无参方法。 |

参数字段：

| 字段 | 类型 | 必需 | 说明 |
| --- | --- | --- | --- |
| `Name` | string | 是 | 参数名。平台调用工具时需要使用同名参数。 |
| `Type` | string | 否 | 参数类型。当前支持 `Int32` 等整型、`string`、`bool` / `boolean`，未知类型按字符串处理。 |
| `Description` | string | 否 | 参数说明，会进入 MCP input schema；枚举参数可在描述中补充可选值说明。 |

类型映射：

| 外部类型 | MCP schema 类型 | 执行前转换 |
| --- | --- | --- |
| `bool` / `boolean` | `boolean` | 保留布尔值。 |
| `int` / `integer` / `number` / `Int16` / `Int32` / `Int64` 等整型 | `integer` | 尝试转整数。 |
| `string` 或其他值 | `string` | 转字符串；复杂类型建议先用字符串承载。 |

当前协议没有可选参数标记。只要参数出现在 `Parameters` 中，平台就会看到它是 MCP schema 的必填参数；如果平台调用时缺少某个参数，客户端会记录警告，并把已收到的有效参数转发。

## 工具命名与去重

客户端会把每个方法注册为：

```text
{TemplateName}_{ID}
```

例如：

```text
AirConditionTempControl_T001
```

`Name` 不再参与内部工具名生成，只作为用户可读命令名补充到工具描述中。多个外部地址返回相同 `ID` 时，客户端按方法 ID 去重，保留先出现的方法定义。建议外部软件为每个命令维护稳定 ID，避免频繁变化导致平台重新发现工具。

## 执行接口

请求：

```text
POST /voiceapi/command/execute
Content-Type: application/json; charset=utf-8
```

无参请求：

```json
{
  "CommandId": "U026"
}
```

结构化参数请求：

```json
{
  "CommandId": "T001",
  "Parameters": {
    "Temperature": 26
  }
}
```

如果方法定义了参数，但平台未传入有效参数，客户端会发送：

```json
{
  "CommandId": "T001",
  "Parameters": {}
}
```

WMS3900 Voice 接口还允许规则语音工具使用单值 `Parameter` 字段，但小智动态 MCP 只使用结构化 `Parameters`。

成功响应：

```json
{
  "Code": "200",
  "Data": "正在调节空调温度至26℃"
}
```

失败响应：

```json
{
  "Code": "500",
  "Message": "命令[设置空调温度]未启用"
}
```

客户端会把响应转换为 MCP 工具结果：

| 外部响应 | MCP 返回 |
| --- | --- |
| `Code == "200"` | `{"success": true, "message": Data}` |
| `Code == "500"` | `{"success": false, "message": Message}` |
| 其他 `Code` | `{"success": false, "message": "操作失败..."}` |

## 刷新与重试

动态 MCP 工具刷新有四个触发来源：

1. 软件启动后的初始加载。
2. 参数设置页点击保存。
3. 开启定时更新后，按 `AUTO_REFRESH_INTERVAL_MINUTES` 分钟刷新。
4. 任意客户端方法获取失败后，后台最多异步重试 3 次。

每轮获取完成后，客户端会在空闲时替换本地动态 MCP 工具列表，并比较工具签名。工具名称、描述或参数 schema 变化时，客户端会在空闲且协议通道打开的情况下重建平台会话，让平台重新请求 `tools/list`。

## 开发建议

- `TemplateName` 使用稳定英文标识，`ID` 使用稳定命令编号；两者共同决定平台看到的工具名。
- `Name` 和 `Description` 使用中文业务说明，帮助模型理解用户意图。
- `ID` 不要复用给不同语义的命令；如语义变化明显，应使用新 ID。
- 参数数量尽量少，命名要贴近业务口径，例如 `Temperature`、`DeviceName`。
- 返回的 `Data` 或 `Message` 应适合直接转成语音播报，避免返回内部异常栈。
- 外部服务应尽快响应方法列表接口；客户端默认获取超时为 2 秒。
- 执行接口耗时不要超过 30 秒；耗时长的动作建议先返回“已下发执行”，由设备软件自行完成后续控制。
