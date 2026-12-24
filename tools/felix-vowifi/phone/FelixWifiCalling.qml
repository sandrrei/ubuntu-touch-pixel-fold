/*
 * felix: switch for calls over Wi-Fi, loaded by SingleSim.qml.
 *
 * It only writes "on" into vowifi-settings.conf. felix-vowifi (root, started
 * by felix-vowifi-settings.path when that file changes) does the work.
 * felix-vowifid writes its state into /run/felix/vowifi-state.
 */
import QtQuick 2.4
import Qt.labs.settings 1.0
import SystemSettings.ListItems 1.0 as SettingsListItems
import Lomiri.Components 1.3

Column {
    id: wifiCalling
    objectName: "felixWifiCalling"

    property string stateFile: "/run/felix/vowifi-state"
    property string serviceState: "off"
    // ticks since the switch was moved: a change takes about 10 s
    property int sinceChange: 100

    function refresh() {
        var request = new XMLHttpRequest();
        request.onreadystatechange = function() {
            if (request.readyState === XMLHttpRequest.DONE)
                wifiCalling.serviceState = request.responseText.trim() || "off";
        }
        request.open("GET", "file://" + stateFile);
        request.send();
    }

    Settings {
        id: choice
        fileName: "/home/phablet/.config/felix/vowifi-settings.conf"
        property bool on: false
    }

    Timer {
        interval: 2000
        repeat: true
        running: wifiCalling.visible && Qt.application.active
        triggeredOnStart: true
        onTriggered: {
            wifiCalling.sinceChange++;
            wifiCalling.refresh();
        }
    }

    SettingsListItems.Standard {
        text: "Wi-Fi calling (experimental)"
        Switch {
            id: wifiSwitch
            objectName: "felixWifiCallingSwitch"
            property bool serverChecked: choice.on
            onServerCheckedChanged: checked = serverChecked
            Component.onCompleted: checked = serverChecked
            onTriggered: {
                choice.on = checked;
                wifiCalling.sinceChange = 0;
            }
        }
    }

    Label {
        objectName: "felixWifiCallingState"
        anchors { left: parent.left; right: parent.right; leftMargin: units.gu(2); rightMargin: units.gu(2) }
        visible: text !== ""
        wrapMode: Text.WordWrap
        textSize: Label.Small
        text: {
            var s = wifiCalling.serviceState;
            if (choice.on && s === "registered")
                return "Calls go over Wi-Fi. 4G calling is off meanwhile.";
            if (choice.on && (s === "connecting" || wifiCalling.sinceChange < 12))
                return "Connecting ...";
            if (choice.on)
                return "Not connected over Wi-Fi: calls use the mobile network. It tries again by itself.";
            if (s === "registered")
                return "Switching off, after the call if there is one ...";
            return "";
        }
    }
}
