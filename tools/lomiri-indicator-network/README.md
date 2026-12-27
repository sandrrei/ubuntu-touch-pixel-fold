# lomiri-indicator-network: every Wi-Fi network was listed twice

The Pixel Fold has two Wi-Fi interfaces that NetworkManager manages: `wlan0`, and `wlan1`,
which Android uses for the hotspot (`getprop wifi.tethering.interface`). The indicator and
System Settings listed the networks of both. Choosing one in the second list asked for the
password again and made a duplicate connection ("name 1"). A NetworkManager dispatcher script
in google-felix moves such a connection to `wlan0`, but the double list stayed.

`0001-wifi-do-not-list-networks-of-the-hotspot-interface.patch`: `ManagerImpl::wifiLinks()`
leaves out the hotspot interface when there is another managed Wi-Fi interface. Phones with one
interface are not affected. The hotspot code finds its interface by itself and does not use
this list.

    git clone https://gitlab.com/ubports/development/core/lomiri-indicator-network ~/dev/lomiri-indicator-network
    ./build.sh                                # ThinkPad: out/lomiri-indicator-network-service
    adb push . /home/phablet/lin              # ThinkPad
    sh ~/lin/install-fold.sh [undo]           # Fold

Tested on the development phone, 2026-12-27: each network once, Wi-Fi off and on, the hotspot
with internet, a restart. Not tested yet: joining a new network with a password.
A UBports update of the package replaces the file: install again after it.
