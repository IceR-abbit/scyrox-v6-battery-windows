import QtQuick

import org.kde.kirigami as Kirigami


Item {
    id: root

    required property bool charging
    required property bool connected
    required property int level
    readonly property real boundedLevel: Math.max(0, Math.min(level, 100))
    readonly property color outlineColor: connected
        ? Kirigami.Theme.textColor
        : Kirigami.Theme.disabledTextColor
    readonly property color fillColor: {
        if (charging) {
            return Kirigami.Theme.positiveTextColor
        }
        if (level <= 15) {
            return Kirigami.Theme.negativeTextColor
        }
        return Kirigami.Theme.textColor
    }
    readonly property string levelText: connected ? String(level) : "--"

    implicitWidth: batteryBody.implicitWidth + cap.implicitWidth + 2
    implicitHeight: batteryBody.implicitHeight

    Rectangle {
        id: batteryBody

        implicitWidth: Kirigami.Units.gridUnit * 2.25
        implicitHeight: Kirigami.Units.gridUnit * 0.95
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        color: "transparent"
        border.width: 1
        border.color: root.outlineColor
        radius: height * 0.27

        Item {
            id: fillArea

            anchors.fill: parent
            anchors.margins: 2
            clip: true

            Rectangle {
                id: batteryFill

                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: root.connected ? parent.width * root.boundedLevel / 100 : 0
                color: root.fillColor
                radius: Math.min(parent.height * 0.2, width / 2)

                Behavior on width {
                    NumberAnimation {
                        duration: 180
                        easing.type: Easing.OutCubic
                    }
                }

                Behavior on color {
                    ColorAnimation {
                        duration: 140
                    }
                }
            }
        }

        Text {
            id: baseText

            anchors.fill: parent
            text: root.levelText
            color: root.outlineColor
            font.pixelSize: parent.height * 0.58
            font.weight: Font.DemiBold
            fontSizeMode: Text.Fit
            minimumPixelSize: 7
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }

        Item {
            id: filledTextClip

            x: fillArea.x
            width: batteryFill.width
            height: parent.height
            clip: true

            Text {
                x: -filledTextClip.x
                width: batteryBody.width
                height: batteryBody.height
                text: root.levelText
                color: Kirigami.Theme.backgroundColor
                font.pixelSize: baseText.font.pixelSize
                font.weight: baseText.font.weight
                fontSizeMode: Text.Fit
                minimumPixelSize: baseText.minimumPixelSize
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    Rectangle {
        id: cap

        implicitWidth: 2
        implicitHeight: batteryBody.height * 0.38
        anchors.left: batteryBody.right
        anchors.leftMargin: 1
        anchors.verticalCenter: batteryBody.verticalCenter
        color: root.outlineColor
        radius: width / 2
    }
}
