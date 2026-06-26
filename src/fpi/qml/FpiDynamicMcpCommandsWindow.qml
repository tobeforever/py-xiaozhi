pragma ComponentBehavior: Bound
// FPI 动态 MCP 指令查看窗口
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import "../../ui/gui/qml/theme"
import "../../ui/gui/qml/components"
import "../../ui/gui/qml/controls"

AppWindow {
    id: root

    width: 1180
    height: 760
    minimumWidth: 900
    minimumHeight: 560
    title: "当前动态 MCP 指令"
    visible: false

    onVisibilityChanged: {
        if (root.visibility === Window.Minimized) {
            root.showNormal()
            root.raise()
            root.requestActivate()
        }
    }
    property var settingsBridge: null
    property var clients: []
    property var clientLabels: []
    property int selectedClientIndex: 0
    property int selectedCommandIndex: -1
    property string statusText: "-"
    property string fetchTimeText: "-"
    property string errorText: ""
    property string selectedCommandTitle: "未选择指令"
    property string selectedCommandDetail: ""
    property string sortKey: "commandId"
    property bool sortAscending: true
    readonly property int minimumTableWidth: 1320

    ListModel {
        id: commandModel
    }

    function openAndRefresh() {
        root.refreshSnapshot()
        root.show()
        root.raise()
        root.requestActivate()
    }

    function refreshSnapshot() {
        commandModel.clear()
        root.errorText = ""
        root.statusText = "-"
        root.fetchTimeText = "-"
        root.selectedCommandIndex = -1
        root.selectedCommandTitle = "未选择指令"
        root.selectedCommandDetail = ""

        try {
            if (!root.settingsBridge) {
                root.errorText = "设置模型未初始化"
                return
            }

            var data = JSON.parse(root.settingsBridge.getDynamicMcpCommandSnapshot())
            if (!data.success) {
                root.errorText = data.message || "读取失败"
                return
            }

            var snapshotClients = data.clients || []
            var labels = []
            for (var i = 0; i < snapshotClients.length; i++) {
                var client = snapshotClients[i]
                var status = client.failed ? "失败" : "正常"
                labels.push((i + 1) + ". " + (client.base_url || "未配置") + "（" + status + "，" + (client.method_count || 0) + " 条）")
            }

            root.clients = snapshotClients
            root.clientLabels = labels
            if (root.selectedClientIndex >= snapshotClients.length) {
                root.selectedClientIndex = 0
            }
            clientCombo.currentIndex = root.selectedClientIndex
            root.updateCommandRows()
        } catch (e) {
            root.errorText = "读取失败：" + e
        }
    }

    function updateCommandRows() {
        commandModel.clear()
        root.selectedCommandIndex = -1
        root.selectedCommandTitle = "未选择指令"
        root.selectedCommandDetail = ""

        var snapshotClients = root.clients || []
        if (snapshotClients.length === 0) {
            root.statusText = "暂无客户端快照"
            root.fetchTimeText = "-"
            return
        }

        var client = snapshotClients[root.selectedClientIndex]
        if (!client) {
            root.statusText = "暂无客户端快照"
            root.fetchTimeText = "-"
            return
        }

        root.statusText = (client.failed ? "最近获取失败，显示上次成功缓存" : "正常") + "；指令数：" + (client.method_count || 0)
        root.fetchTimeText = client.last_success_at || client.last_fetch_at || "-"

        var rows = []
        var methods = client.methods || []
        for (var i = 0; i < methods.length; i++) {
            var method = methods[i]
            var params = method.parameters || []
            var detail = method.description || "-"
            var parametersText = root.formatParameters(params)
            var summary = root.oneLine(detail)

            rows.push({
                displayName: method.display_name || "-",
                toolName: method.name || "-",
                commandId: method.id || "-",
                templateName: method.template_name || "-",
                parameterCount: params.length,
                parametersText: parametersText,
                summaryText: summary
            })
        }

        rows.sort(root.compareCommandRows)
        for (var rowIndex = 0; rowIndex < rows.length; rowIndex++) {
            commandModel.append(rows[rowIndex])
        }
    }

    function setSort(key) {
        if (root.sortKey === key) {
            root.sortAscending = !root.sortAscending
        } else {
            root.sortKey = key
            root.sortAscending = true
        }
        root.updateCommandRows()
    }

    function sortIndicator(key) {
        if (root.sortKey !== key) {
            return ""
        }
        return root.sortAscending ? " ↑" : " ↓"
    }

    function sortValue(row, key) {
        if (key === "parameterCount") {
            return Number(row.parameterCount || 0)
        }
        return String(row[key] || "").toLocaleLowerCase()
    }

    function compareCommandRows(left, right) {
        var leftValue = root.sortValue(left, root.sortKey)
        var rightValue = root.sortValue(right, root.sortKey)
        var result = 0

        if (typeof leftValue === "number" && typeof rightValue === "number") {
            result = leftValue - rightValue
        } else {
            result = String(leftValue).localeCompare(String(rightValue), Qt.locale().name, {
                numeric: true,
                sensitivity: "base"
            })
        }

        if (result === 0) {
            result = String(left.commandId || "").localeCompare(String(right.commandId || ""), Qt.locale().name, {
                numeric: true,
                sensitivity: "base"
            })
        }
        return root.sortAscending ? result : -result
    }

    function selectCommand(index) {
        if (index < 0 || index >= commandModel.count) {
            root.selectedCommandIndex = -1
            root.selectedCommandTitle = "未选择指令"
            root.selectedCommandDetail = ""
            return
        }

        var row = commandModel.get(index)
        root.selectedCommandIndex = index
        root.selectedCommandTitle = "参数详情：" + row.displayName + " / " + row.toolName
        root.selectedCommandDetail = row.parametersText
    }

    function oneLine(value) {
        if (!value || value.length === 0) {
            return "-"
        }
        return String(value).replace(/\s+/g, " ").trim()
    }

    function formatParameters(params) {
        if (!params || params.length === 0) {
            return "无"
        }

        var values = []
        for (var i = 0; i < params.length; i++) {
            var param = params[i]
            var text = (param.name || "arg") + "(" + (param.type || "string") + ")"
            if (param.description) {
                text += "：" + param.description
            }
            values.push(text)
        }
        return values.join("\n")
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        TitleBar {
            Layout.fillWidth: true
            title: "当前动态 MCP 指令"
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

        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Theme.background

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingMd

                    Text {
                        text: "客户端"
                        font.pixelSize: Theme.fontSizeSm
                        color: Theme.textSecondary
                    }

                    ComboBox {
                        id: clientCombo
                        Layout.fillWidth: true
                        model: root.clientLabels
                        enabled: root.clientLabels.length > 1
                        font.pixelSize: Theme.fontSizeSm
                        onActivated: function(index) {
                            root.selectedClientIndex = index
                            root.updateCommandRows()
                        }
                    }

                    XButton {
                        text: "刷新"
                        variant: "secondary"
                        onClicked: root.refreshSnapshot()
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingLg

                    Text {
                        text: "状态：" + root.statusText
                        Layout.fillWidth: true
                        font.pixelSize: Theme.fontSizeSm
                        color: root.statusText.indexOf("失败") >= 0 ? Theme.warning : Theme.textSecondary
                        elide: Text.ElideRight
                    }

                    Text {
                        text: "最新获取时间：" + root.fetchTimeText
                        font.pixelSize: Theme.fontSizeSm
                        color: Theme.textSecondary
                    }
                }

                Text {
                    text: root.errorText
                    visible: root.errorText.length > 0
                    Layout.fillWidth: true
                    font.pixelSize: Theme.fontSizeSm
                    color: Theme.error
                    wrapMode: Text.Wrap
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: Theme.backgroundSecondary
                    border.color: Theme.border
                    radius: Theme.radiusSm
                    clip: true

                    ScrollView {
                        id: tableScroll
                        anchors.fill: parent
                        clip: true
                        contentWidth: Math.max(width, root.minimumTableWidth)

                        Column {
                            id: commandTableContent
                            width: tableScroll.contentWidth

                            Rectangle {
                                width: parent.width
                                height: 36
                                color: Theme.backgroundHover
                                border.color: Theme.border

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.spacingSm
                                    anchors.rightMargin: Theme.spacingSm
                                    spacing: Theme.spacingSm

                                    TableHeader { Layout.preferredWidth: 46; text: "#" }
                                    SortHeader { Layout.preferredWidth: 150; title: "指令名"; sortKey: "displayName" }
                                    SortHeader { Layout.preferredWidth: 250; title: "工具名"; sortKey: "toolName" }
                                    SortHeader { Layout.preferredWidth: 90; title: "命令ID"; sortKey: "commandId" }
                                    SortHeader { Layout.preferredWidth: 170; title: "模板"; sortKey: "templateName" }
                                    SortHeader { Layout.preferredWidth: 70; title: "参数"; sortKey: "parameterCount" }
                                    SortHeader { Layout.fillWidth: true; title: "说明摘要"; sortKey: "summaryText" }
                                }
                            }

                            Repeater {
                                model: commandModel

                                delegate: Rectangle {
                                    id: commandRow
                                    required property int index
                                    required property string displayName
                                    required property string toolName
                                    required property string commandId
                                    required property string templateName
                                    required property int parameterCount
                                    required property string summaryText

                                    width: commandTableContent.width
                                    height: 38
                                    color: root.selectedCommandIndex === commandRow.index
                                           ? Theme.primaryLight
                                           : (commandRow.index % 2 === 0 ? Theme.background : Theme.backgroundSecondary)
                                    border.color: Theme.border

                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: Theme.spacingSm
                                        anchors.rightMargin: Theme.spacingSm
                                        spacing: Theme.spacingSm

                                        TableCell { Layout.preferredWidth: 46; text: commandRow.index + 1; color: Theme.textSecondary }
                                        TableCell { Layout.preferredWidth: 150; text: commandRow.displayName }
                                        TableCell { Layout.preferredWidth: 250; text: commandRow.toolName }
                                        TableCell { Layout.preferredWidth: 90; text: commandRow.commandId }
                                        TableCell { Layout.preferredWidth: 170; text: commandRow.templateName }
                                        TableCell { Layout.preferredWidth: 70; text: commandRow.parameterCount }
                                        TableCell { Layout.fillWidth: true; text: commandRow.summaryText }
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: root.selectCommand(commandRow.index)
                                    }
                                }
                            }

                            Text {
                                width: parent.width
                                height: 96
                                text: root.errorText.length > 0 ? "" : "暂无指令"
                                visible: commandModel.count === 0
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                                font.pixelSize: Theme.fontSizeSm
                                color: Theme.textPlaceholder
                            }
                        }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 170
                    color: Theme.backgroundSecondary
                    border.color: Theme.border
                    radius: Theme.radiusSm

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Theme.spacingMd
                        spacing: Theme.spacingSm

                        Text {
                            text: root.selectedCommandTitle
                            Layout.fillWidth: true
                            font.pixelSize: Theme.fontSizeSm
                            font.weight: Font.Medium
                            color: Theme.textPrimary
                            elide: Text.ElideRight
                        }

                        ScrollView {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            clip: true

                            TextArea {
                                text: root.selectedCommandDetail
                                readOnly: true
                                selectByMouse: true
                                wrapMode: TextArea.Wrap
                                font.pixelSize: Theme.fontSizeSm
                                color: Theme.textPrimary
                                background: Rectangle {
                                    color: "transparent"
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    component TableHeader: Text {
        height: 36
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: Theme.fontSizeSm
        font.weight: Font.Medium
        color: Theme.textSecondary
        elide: Text.ElideRight
    }

    component SortHeader: Item {
        property string title: ""
        property string sortKey: ""

        height: 36

        Text {
            anchors.fill: parent
            text: parent.title + root.sortIndicator(parent.sortKey)
            verticalAlignment: Text.AlignVCenter
            font.pixelSize: Theme.fontSizeSm
            font.weight: Font.Medium
            color: root.sortKey === parent.sortKey ? Theme.primary : Theme.textSecondary
            elide: Text.ElideRight
        }

        MouseArea {
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: root.setSort(parent.sortKey)
        }
    }

    component TableCell: Text {
        height: 38
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: Theme.fontSizeSm
        color: Theme.textPrimary
        elide: Text.ElideRight
        clip: true
    }
}
