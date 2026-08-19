import QtQuick
import QtQuick.Layouts

import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as Plasma5Support
import org.kde.plasma.plasmoid


PlasmoidItem {
    id: root

    property bool connected: false
    property bool charging: false
    property bool cached: false
    property int level: 0
    property int rawLevel: 0
    property int targetLevel: 0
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
    toolTipSubText: {
        if (!connected) {
            return errorMessage
        }
        const mode = connectionMode === "wired" ? "有线连接" : "无线连接"
        if (cached) {
            return mode + "\n鼠标休眠，显示缓存电量"
        }
        return mode
            + "\n电压：" + (voltageMv / 1000).toFixed(3) + " V"
            + "\n设备原始值：" + rawLevel + "%"
            + "\n电压估算值：" + targetLevel + "%"
            + (charging ? "\n正在充电" : "")
    }

    function applyResult(output) {
        try {
            const result = JSON.parse(output.trim())
            connected = result.connected === true
            charging = connected && result.charging === true
            cached = connected && result.cached === true
            level = connected ? result.level : 0
            rawLevel = connected ? result.raw_level : 0
            targetLevel = connected ? result.target_level : 0
            voltageMv = connected ? result.voltage_mv : 0
            connectionMode = result.mode ?? ""
            errorMessage = result.error ?? "鼠标未连接"
        } catch (error) {
            connected = false
            charging = false
            cached = false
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

        Text {
            visible: root.charging
            text: "⚡︎"
            color: Kirigami.Theme.positiveTextColor
            font.pixelSize: batteryCapsule.implicitHeight * 0.62
            font.weight: Font.Bold
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }

        BatteryCapsule {
            id: batteryCapsule

            connected: root.connected
            charging: root.charging
            level: root.level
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
