// FPI 定制设置页
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../ui/gui/qml/theme"
import "../../ui/gui/qml/controls"

ScrollView {
    id: root
    clip: true
    property bool syncingFromModel: false
    property bool dynamicMcpClientConfigured: false

    function updateDynamicMcpClientConfigured() {
        root.dynamicMcpClientConfigured = fpiApiUrlsArea.text.trim().length > 0
    }

    function openDynamicMcpCommandDialog() {
        if (!root.dynamicMcpClientConfigured) {
            return
        }
        dynamicMcpCommandsWindow.openAndRefresh()
    }

    function openRoleIntroWindow() {
        if (!settingsModel || !settingsModel.secondModelConfigured) {
            return
        }
        roleIntroWindow.openWindow()
    }

    function syncFromModel() {
        if (!settingsModel) {
            return
        }

        root.syncingFromModel = true

        smartSpeakerSwitch.checked = settingsModel.smartSpeakerMode
        secondModelProtocolCombo.currentIndex = settingsModel.secondModelProtocol === "ollama_chat" ? 1 : 0
        secondModelBaseUrlField.text = settingsModel.secondModelBaseUrl
        secondModelApiKeyField.text = settingsModel.secondModelApiKey
        secondModelNameField.text = settingsModel.secondModelName
        secondModelTimeoutSpin.value = settingsModel.secondModelTimeoutSeconds
        var logLevelIndex = fpiLogLevelCombo.model.indexOf(settingsModel.fpiLogLevel)
        fpiLogLevelCombo.currentIndex = logLevelIndex >= 0 ? logLevelIndex : 1
        fpiApiUrlsArea.text = settingsModel.fpiSoftApiBaseUrls
        dynamicMcpFetchTimeoutSpin.value = settingsModel.dynamicMcpFetchTimeoutSeconds
        dynamicMcpAutoRefreshSwitch.checked = settingsModel.dynamicMcpAutoRefreshEnabled
        dynamicMcpRefreshIntervalSpin.value = settingsModel.dynamicMcpRefreshIntervalMinutes
        root.updateDynamicMcpClientConfigured()

        root.syncingFromModel = false
    }

    Dialog {
        id: secondModelResultDialog
        modal: true
        title: secondModelResultDialog.success ? "第二模型测试成功" : "第二模型测试失败"
        standardButtons: Dialog.Ok
        anchors.centerIn: Overlay.overlay
        width: Math.min(520, root.width - Theme.spacingXl * 2)

        property bool success: false
        property string detail: ""

        contentItem: TextArea {
            text: secondModelResultDialog.detail
            readOnly: true
            selectByMouse: true
            wrapMode: TextArea.Wrap
            font.pixelSize: Theme.fontSizeSm
            color: Theme.textPrimary
            background: Rectangle {
                radius: Theme.radiusSm
                color: Theme.backgroundSecondary
                border.color: Theme.border
            }
        }
    }

    FpiDynamicMcpCommandsWindow {
        id: dynamicMcpCommandsWindow
        settingsBridge: settingsModel
    }

    FpiRoleIntroWindow {
        id: roleIntroWindow
        settingsBridge: settingsModel
    }

    Connections {
        target: settingsModel
        function onSettingsChanged() {
            root.syncFromModel()
        }

        function onSecondModelTestFinished(ok, message) {
            secondModelResultDialog.success = ok
            secondModelResultDialog.detail = message
            secondModelResultDialog.open()
        }
    }

    Component.onCompleted: root.syncFromModel()

    ColumnLayout {
        width: root.availableWidth
        spacing: Theme.spacingLg

        Text {
            text: "FPI 配置"
            font.pixelSize: Theme.fontSizeXl
            font.weight: Font.DemiBold
            color: Theme.textPrimary
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingMd

            Text {
                text: "运行模式"
                font.pixelSize: Theme.fontSizeMd
                font.weight: Font.Medium
                color: Theme.textSecondary
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 2
                rowSpacing: Theme.spacingMd
                columnSpacing: Theme.spacingLg

                Text {
                    text: "智能音箱"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                XSwitch {
                    id: smartSpeakerSwitch
                    checked: settingsModel ? settingsModel.smartSpeakerMode : false
                    onToggled: if (!root.syncingFromModel && settingsModel) settingsModel.smartSpeakerMode = checked
                }

                Text {
                    text: "日志级别"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                XComboBox {
                    id: fpiLogLevelCombo
                    Layout.preferredWidth: 140
                    model: ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
                    currentIndex: {
                        var level = settingsModel ? settingsModel.fpiLogLevel : "INFO"
                        var idx = model.indexOf(level)
                        return idx >= 0 ? idx : 1
                    }
                    onActivated: function(index) {
                        if (settingsModel) settingsModel.fpiLogLevel = model[index]
                    }
                    font.pixelSize: Theme.fontSizeSm
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: Theme.divider
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingMd

            Text {
                text: "第二模型"
                font.pixelSize: Theme.fontSizeMd
                font.weight: Font.Medium
                color: Theme.textSecondary
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 2
                rowSpacing: Theme.spacingMd
                columnSpacing: Theme.spacingLg

                Text {
                    text: "接口协议"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                XComboBox {
                    id: secondModelProtocolCombo
                    Layout.preferredWidth: 180
                    model: ["OpenAI Compatible", "Ollama"]
                    currentIndex: {
                        var protocol = settingsModel ? settingsModel.secondModelProtocol : "openai_chat"
                        return protocol === "ollama_chat" ? 1 : 0
                    }
                    onActivated: function(index) {
                        if (settingsModel) {
                            settingsModel.secondModelProtocol = index === 1 ? "ollama_chat" : "openai_chat"
                        }
                    }
                    font.pixelSize: Theme.fontSizeSm
                }

                Text {
                    text: "接口地址"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                TextField {
                    id: secondModelBaseUrlField
                    Layout.fillWidth: true
                    text: settingsModel ? settingsModel.secondModelBaseUrl : ""
                    onEditingFinished: if (settingsModel) settingsModel.secondModelBaseUrl = text
                    placeholderText: settingsModel && settingsModel.secondModelProtocol === "ollama_chat"
                                     ? "http://127.0.0.1:11434"
                                     : "https://api.openai.com/v1"
                    font.pixelSize: Theme.fontSizeSm
                    background: Rectangle {
                        radius: Theme.radiusSm
                        color: Theme.backgroundSecondary
                        border.color: secondModelBaseUrlField.activeFocus ? Theme.primary : "transparent"
                    }
                }

                Text {
                    text: "API Key"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                XTextField {
                    id: secondModelApiKeyField
                    Layout.fillWidth: true
                    text: settingsModel ? settingsModel.secondModelApiKey : ""
                    onEditingFinished: if (settingsModel) settingsModel.secondModelApiKey = text
                    placeholderText: settingsModel && settingsModel.secondModelProtocol === "ollama_chat" ? "Ollama 可留空" : ""
                    isPassword: true
                }

                Text {
                    text: "模型名称"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                TextField {
                    id: secondModelNameField
                    Layout.fillWidth: true
                    text: settingsModel ? settingsModel.secondModelName : ""
                    onEditingFinished: if (settingsModel) settingsModel.secondModelName = text
                    font.pixelSize: Theme.fontSizeSm
                    background: Rectangle {
                        radius: Theme.radiusSm
                        color: Theme.backgroundSecondary
                        border.color: secondModelNameField.activeFocus ? Theme.primary : "transparent"
                    }
                }

                Text {
                    text: "请求超时(秒)"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                SpinBox {
                    id: secondModelTimeoutSpin
                    Layout.preferredWidth: 120
                    from: 1
                    to: 60
                    value: settingsModel ? settingsModel.secondModelTimeoutSeconds : 2
                    editable: true
                    onValueModified: if (settingsModel) settingsModel.secondModelTimeoutSeconds = value
                    font.pixelSize: Theme.fontSizeSm
                }

                Item {
                    Layout.preferredWidth: 120
                }
                RowLayout {
                    spacing: Theme.spacingMd

                    XButton {
                        text: "测试第二模型"
                        variant: "secondary"
                        enabled: settingsModel !== null
                        onClicked: if (settingsModel) settingsModel.testSecondModel()
                    }

                    XButton {
                        text: "生成角色介绍"
                        variant: "secondary"
                        enabled: settingsModel && settingsModel.secondModelConfigured
                        onClicked: root.openRoleIntroWindow()
                    }
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 1
            color: Theme.divider
        }

        ColumnLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingMd

            Text {
                text: "动态 MCP"
                font.pixelSize: Theme.fontSizeMd
                font.weight: Font.Medium
                color: Theme.textSecondary
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 2
                rowSpacing: Theme.spacingMd
                columnSpacing: Theme.spacingLg

                Text {
                    text: "软件 API"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                TextArea {
                    id: fpiApiUrlsArea
                    Layout.fillWidth: true
                    Layout.preferredHeight: 76
                    text: settingsModel ? settingsModel.fpiSoftApiBaseUrls : ""
                    onTextChanged: {
                        if (!root.syncingFromModel && settingsModel && text !== settingsModel.fpiSoftApiBaseUrls) {
                            settingsModel.fpiSoftApiBaseUrls = text
                        }
                        root.updateDynamicMcpClientConfigured()
                    }
                    placeholderText: "每行一个地址"
                    wrapMode: TextArea.Wrap
                    font.pixelSize: Theme.fontSizeSm
                    background: Rectangle {
                        radius: Theme.radiusSm
                        color: Theme.backgroundSecondary
                        border.color: fpiApiUrlsArea.activeFocus ? Theme.primary : "transparent"
                    }
                }

                Text {
                    text: "获取超时(秒)"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                SpinBox {
                    id: dynamicMcpFetchTimeoutSpin
                    Layout.preferredWidth: 120
                    from: 1
                    to: 30
                    value: settingsModel ? settingsModel.dynamicMcpFetchTimeoutSeconds : 2
                    editable: true
                    onValueModified: if (settingsModel) settingsModel.dynamicMcpFetchTimeoutSeconds = value
                    font.pixelSize: Theme.fontSizeSm
                }

                Text {
                    text: "定时更新"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                XSwitch {
                    id: dynamicMcpAutoRefreshSwitch
                    checked: settingsModel ? settingsModel.dynamicMcpAutoRefreshEnabled : true
                    onToggled: if (!root.syncingFromModel && settingsModel) settingsModel.dynamicMcpAutoRefreshEnabled = checked
                }

                Text {
                    text: "更新间隔(分钟)"
                    font.pixelSize: Theme.fontSizeSm
                    color: dynamicMcpAutoRefreshSwitch.checked ? Theme.textSecondary : Theme.textPlaceholder
                    Layout.preferredWidth: 120
                }
                SpinBox {
                    id: dynamicMcpRefreshIntervalSpin
                    Layout.preferredWidth: 120
                    enabled: dynamicMcpAutoRefreshSwitch.checked
                    from: 1
                    to: 1440
                    value: settingsModel ? settingsModel.dynamicMcpRefreshIntervalMinutes : 120
                    editable: true
                    onValueModified: if (settingsModel) settingsModel.dynamicMcpRefreshIntervalMinutes = value
                    font.pixelSize: Theme.fontSizeSm
                }
                Text {
                    text: "指令列表"
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.textSecondary
                    Layout.preferredWidth: 120
                }
                XButton {
                    text: "查看当前指令"
                    variant: "secondary"
                    enabled: root.dynamicMcpClientConfigured
                    onClicked: root.openDynamicMcpCommandDialog()
                }
            }
        }
    }
}