import QtQuick
import QtQuick.Layouts

import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as Plasma5Support
import org.kde.plasma.plasmoid


PlasmoidItem {
    id: root

    property bool connected: false
    property bool charging: false
    property int level: 0
    property int voltageMv: 0
    property string connectionMode: ""
    property string errorMessage: "正在读取…"
    readonly property string helperPath: Qt.resolvedUrl("../scripts/scyrox_battery.py")
        .toString().replace("file://", "")
    readonly property string queryCommand: "/usr/bin/python " + helperPath

    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    Plasmoid.status: PlasmaCore.Types.ActiveStatus
    Plasmoid.title: "Scyrox V6 电量"

    implicitWidth: content.implicitWidth + Kirigami.Units.smallSpacing * 2
    implicitHeight: content.implicitHeight
    Layout.minimumWidth: implicitWidth
    Layout.preferredWidth: implicitWidth

    toolTipMainText: connected ? "Scyrox V6 · " + level + "%" : "Scyrox V6"
    toolTipSubText: connected
        ? (connectionMode === "wired" ? "有线连接" : "无线连接")
            + "\n电压：" + (voltageMv / 1000).toFixed(3) + " V"
            + (charging ? "\n正在充电" : "")
        : errorMessage

    function applyResult(output) {
        try {
            const result = JSON.parse(output.trim())
            connected = result.connected === true
            charging = connected && result.charging === true
            level = connected ? result.level : 0
            voltageMv = connected ? result.voltage_mv : 0
            connectionMode = result.mode ?? ""
            errorMessage = result.error ?? "鼠标未连接"
        } catch (error) {
            connected = false
            charging = false
            errorMessage = "读取结果无效"
        }
    }

    function refresh() {
        batteryQuery.connectSource(queryCommand)
    }

    RowLayout {
        id: content

        anchors.centerIn: parent
        spacing: Kirigami.Units.smallSpacing

        Kirigami.Icon {
            source: "input-mouse-battery"
            implicitWidth: Kirigami.Units.iconSizes.small
            implicitHeight: Kirigami.Units.iconSizes.small
            opacity: root.connected ? 1 : 0.55
        }

        PlasmaComponents3.Label {
            text: root.connected ? root.level + "%" : "--"
            color: root.connected && root.level <= 15
                ? Kirigami.Theme.negativeTextColor
                : Kirigami.Theme.textColor
            font.weight: Font.DemiBold
        }

        PlasmaComponents3.Label {
            visible: root.charging
            text: "⚡"
            color: Kirigami.Theme.positiveTextColor
            font.weight: Font.Bold
        }
    }

    TapHandler {
        onTapped: root.refresh()
    }

    Plasma5Support.DataSource {
        id: batteryQuery

        engine: "executable"

        onNewData: function(sourceName, data) {
            disconnectSource(sourceName)
            root.applyResult(data.stdout ?? "")
        }
    }

    Timer {
        interval: 10000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }
}
