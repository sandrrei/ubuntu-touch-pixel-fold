# lomiri-system-settings: Wi-Fi panel fix

## The bug

System Settings closes (SIGABRT) when you open the details of a Wi-Fi network, so saved
networks cannot be forgotten from the Wi-Fi page. The journal shows:

    Ip4Config is not valid or cannot be converted to QDBusObjectPath
    Error getting network info:  "Object path cannot be empty"
    terminate called after throwing an instance of 'Network::DontCare'

`WifiDbusHelper::networkPropertiesModel()` (plugins/wifi/wifidbushelper.cpp) takes the first
NetworkManager device of type Wi-Fi. The Pixel Fold has three: `wlan0`, `wlan1` (hotspot)
and `aware_nmi0` (Wi-Fi Aware, unmanaged). When the first one has no active connection its
connection path is empty, `Network()` throws `DontCare`, and nothing catches it there.
`forgetActiveDevice()` takes the first Wi-Fi device the same way. Phones with a single
Wi-Fi device are not affected, which is probably why the bug was not seen before.

## The fix

`0001-wifi-skip-wifi-devices-without-a-connection.patch`: both functions skip Wi-Fi
devices without an active connection, and the network details catch `DontCare`.
Not changed: `WifiDbusHelper::connect()` (used to join a hidden or new network) also uses the first Wi-Fi device.

## Build (ThinkPad)

    git clone https://gitlab.com/ubports/development/core/lomiri-system-settings ~/dev/lomiri-system-settings
    ./build.sh        # only the Wi-Fi panel: out/libLomiriWifiPanel.so

The commit comes from the phone's package version (`dpkg -s lomiri-system-settings`:
`...gbpaf0dc4` -> `af0dc4`); set `LSS_REV` for another one.

## Install (Fold)

    adb push ~/dev/ubuntu-touch-pixel-fold/tools/lomiri-system-settings /home/phablet/lss   # ThinkPad
    sh ~/lss/install-fold.sh        # Fold: backup in /usr/lib/felix-orig/, closes System Settings
    sh ~/lss/install-fold.sh undo

A UBports update of lomiri-system-settings replaces the panel: install again after it.
