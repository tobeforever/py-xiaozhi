pragma ComponentBehavior: Bound
// FPI role introduction generator window
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import "../../ui/gui/qml/theme"
import "../../ui/gui/qml/components"
import "../../ui/gui/qml/controls"

AppWindow {
    id: root

    width: 980
    height: 720
    minimumWidth: 820
    minimumHeight: 560
    title: "生成角色介绍"
    visible: false

    property var settingsBridge: null
    property bool generating: false
    property string statusText: "待生成"
    property string commandSummaryText: "未读取指令"
    property string backgroundTemplateText: "站点类型：数智化水站，用于水质监测和站房运维。\n使用人员：现场运维人员、值班人员。\n主要目标：通过语音查询站点运行数据、播报监测结果、打开软件界面、控制站房设备。\n关注对象：总磷、总氮、氨氮、COD、高锰酸盐指数、pH、水温、溶解氧、浊度、动环、设备状态、告警信息。\n交互风格：简短、准确、少确认；唤醒时只回复“我在”；执行完成后不主动追问。\n控制要求：能直接控制灯光、空调等设备时直接调用工具；涉及数据查询时必须依据工具返回结果，不编造数据。"

    function openWindow() {
        root.refreshCommandSummary()
        root.show()
        root.raise()
        root.requestActivate()
    }

    function startGenerate() {
        if (!root.settingsBridge || root.generating) {
            return
        }
        root.refreshCommandSummary()
        root.generating = true
        root.statusText = "正在生成..."
        resultArea.text = ""
        root.settingsBridge.generateRoleIntroduction(backgroundArea.text)
    }


    function refreshCommandSummary() {
        if (!root.settingsBridge) {
            root.commandSummaryText = "设置模型未初始化"
            return
        }

        try {
            var data = JSON.parse(root.settingsBridge.getDynamicMcpCommandSnapshot())
            if (!data.success) {
                root.commandSummaryText = data.message || "读取指令失败"
                return
            }

            var clients = data.clients || []
            var total = 0
            var templateCounts = ({})
            var examples = []
            for (var clientIndex = 0; clientIndex < clients.length; clientIndex++) {
                var methods = clients[clientIndex].methods || []
                total += methods.length
                for (var methodIndex = 0; methodIndex < methods.length; methodIndex++) {
                    var method = methods[methodIndex]
                    var templateName = method.template_name || "未分类"
                    templateCounts[templateName] = (templateCounts[templateName] || 0) + 1
                    if (examples.length < 28) {
                        examples.push((method.id || "-") + " | " + templateName + " | " + (method.display_name || method.name || "-"))
                    }
                }
            }

            var lines = ["客户端数：" + clients.length + "；指令数：" + total]
            var templateNames = Object.keys(templateCounts).sort()
            if (templateNames.length > 0) {
                var parts = []
                for (var i = 0; i < templateNames.length; i++) {
                    parts.push(templateNames[i] + " " + templateCounts[templateNames[i]])
                }
                lines.push("模板分布：" + parts.join("，"))
            }
            if (examples.length > 0) {
                lines.push("示例：")
                lines = lines.concat(examples)
            }
            root.commandSummaryText = lines.join("\n")
        } catch (e) {
            root.commandSummaryText = "读取指令失败：" + e
        }
    }

    TitleBar {
        id: titleBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        title: "生成角色介绍"
        showMinimize: false
        showMaximize: true
        onMinimizeClicked: root.showMinimized()
        onMaximizeClicked: {
            if (root.visibility === Window.FullScreen || root.visibility === Window.Maximized) {
                root.showNormal()
            } else {
                root.showMaximized()
            }
        }
        onCloseClicked: root.close()
    }

    Connections {
        target: root.settingsBridge

        function onRoleIntroductionGenerated(ok, message) {
            root.generating = false
            root.statusText = ok ? "生成完成" : "生成失败"
            resultArea.text = message
        }
    }

    Dialog {
        id: backgroundTemplateDialog
        modal: true
        title: "背景模板示例"
        width: Math.min(root.width - Theme.spacingLg * 2, 760)
        height: Math.min(root.height - Theme.spacingLg * 2, 520)
        x: (root.width - width) / 2
        y: (root.height - height) / 2
        standardButtons: Dialog.NoButton

        contentItem: ColumnLayout {
            spacing: Theme.spacingMd

            TextArea {
                id: backgroundTemplateArea
                Layout.fillWidth: true
                Layout.fillHeight: true
                text: root.backgroundTemplateText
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

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingMd

                Item {
                    Layout.fillWidth: true
                }

                XButton {
                    text: "使用模板"
                    variant: "primary"
                    onClicked: {
                        backgroundArea.text = root.backgroundTemplateText
                        backgroundTemplateDialog.close()
                    }
                }

                XButton {
                    text: "关闭"
                    variant: "secondary"
                    onClicked: backgroundTemplateDialog.close()
                }
            }
        }
    }

    Rectangle {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: titleBar.bottom
        anchors.bottom: parent.bottom
        color: Theme.background

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.spacingLg
            spacing: Theme.spacingMd

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingMd

                Text {
                    text: "站点背景"
                    Layout.fillWidth: true
                    font.pixelSize: Theme.fontSizeMd
                    font.weight: Font.Medium
                    color: Theme.textSecondary
                }

                XButton {
                    text: "查看模板"
                    variant: "secondary"
                    onClicked: backgroundTemplateDialog.open()
                }
            }

            TextArea {
                id: backgroundArea
                Layout.fillWidth: true
                Layout.preferredHeight: 140
                placeholderText: "输入站点背景、运维场景、希望强调的对话风格"
                wrapMode: TextArea.Wrap
                selectByMouse: true
                font.pixelSize: Theme.fontSizeSm
                color: Theme.textPrimary
                background: Rectangle {
                    radius: Theme.radiusSm
                    color: Theme.backgroundSecondary
                    border.color: backgroundArea.activeFocus ? Theme.primary : Theme.border
                }
            }

            Text {
                text: "当前指令"
                Layout.fillWidth: true
                font.pixelSize: Theme.fontSizeMd
                font.weight: Font.Medium
                color: Theme.textSecondary
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 150
                radius: Theme.radiusSm
                color: Theme.backgroundSecondary
                border.color: Theme.border
                clip: true

                ScrollView {
                    anchors.fill: parent
                    anchors.margins: 1
                    clip: true
                    ScrollBar.vertical.policy: ScrollBar.AsNeeded
                    ScrollBar.horizontal.policy: ScrollBar.AsNeeded

                    TextArea {
                        id: commandSummaryArea
                        text: root.commandSummaryText
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextArea.NoWrap
                        font.pixelSize: Theme.fontSizeSm
                        color: Theme.textPrimary
                        background: null
                    }
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingMd

                Text {
                    text: root.statusText
                    Layout.fillWidth: true
                    font.pixelSize: Theme.fontSizeSm
                    color: root.statusText === "生成失败" ? Theme.error : Theme.textSecondary
                    elide: Text.ElideRight
                }

                XButton {
                    text: "刷新指令"
                    variant: "secondary"
                    enabled: root.settingsBridge && !root.generating
                    onClicked: root.refreshCommandSummary()
                }

                XButton {
                    text: root.generating ? "生成中" : "生成"
                    variant: "primary"
                    enabled: root.settingsBridge && !root.generating
                    onClicked: root.startGenerate()
                }

                XButton {
                    text: "复制结果"
                    variant: "secondary"
                    enabled: resultArea.text.length > 0 && !root.generating
                    onClicked: {
                        resultArea.selectAll()
                        resultArea.copy()
                    }
                }
            }

            Text {
                text: "生成结果"
                Layout.fillWidth: true
                font.pixelSize: Theme.fontSizeMd
                font.weight: Font.Medium
                color: Theme.textSecondary
            }

            TextArea {
                id: resultArea
                Layout.fillWidth: true
                Layout.fillHeight: true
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
    }
}