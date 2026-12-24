#!/bin/sh
# Wi-Fi calling on a phone that runs an image without it. Needs felix-volte
# (the extension with its switch file). Made by ../build.sh.
#   sudo sh install.sh          then reboot, then: sudo felix-vowifi on
#   sudo sh install.sh undo     the extension as before, then reboot
set -eu
cd "$(dirname "$0")"
R=${FELIX_ROOT:-}
[ "$(id -u)" = 0 ] || [ -n "$R" ] || { echo "run with sudo"; exit 1; }
PLUGIN=$R/usr/lib/aarch64-linux-gnu/ofono-sailfish/plugins/shannonext.so
L=$R/usr/libexec/felix
OLD=$L/shannonext-before-vowifi.so
S=$R/etc/systemd/system
UNIT=$S/felix-vowifid.service
Q=$R/usr/share/lomiri-system-settings/qml-plugins/cellular/Components
ORIG=$L/SingleSim-before-vowifi.qml
# telepathy-ofono: calls over Wi-Fi without a mobile network
TPLIB=/usr/lib/aarch64-linux-gnu/felix-tp-wifi.so
TPBUS=$R/usr/share/dbus-1/services/org.freedesktop.Telepathy.ConnectionManager.ofono.service
TPEXEC=/usr/lib/telepathy/telepathy-ofono
TPAA=$R/etc/apparmor.d/local/usr.lib.telepathy
LOADER='    Loader { source: "FelixWifiCalling.qml"; anchors { left: parent.left; right: parent.right } }'
CONF=$(grep -l '^extPlugin = shannon' "$R"/etc/ofono/binder.d/*.conf | tail -1) || true
[ -n "$CONF" ] || { echo "the VoLTE extension is not installed"; exit 1; }
put() { cp "$1" "$2.new"; chmod "$3" "$2.new"; mv -f "$2.new" "$2"; }
[ -n "$R" ] || mount -o remount,rw /
if [ "${1:-}" = undo ]; then
    [ -n "$R" ] || systemctl stop felix-vowifid 2>/dev/null || true
    rm -f "$R/run/felix/vowifi"
    [ ! -f "$OLD" ] || { put "$OLD" "$PLUGIN" 644; rm -f "$OLD"; }
    sed -i '/^extPlugin = shannon/s|;wifi=[^;]*||' "$CONF"
    [ -n "$R" ] || systemctl disable --now felix-vowifi-settings.path 2>/dev/null || true
    rm -f "$S/multi-user.target.wants/felix-vowifi-settings.path" "$S/felix-vowifi-settings.path" "$S/felix-vowifi-settings.service"
    rm -f "$S/ofono.service.d/61-felix-vowifi.conf" "$Q/FelixWifiCalling.qml" "$R/home/phablet/.config/felix/vowifi-settings.conf"
    [ ! -f "$ORIG" ] || { put "$ORIG" "$Q/SingleSim.qml" 644; rm -f "$ORIG"; }
    [ ! -f "$TPBUS" ] || sed -i "s|^Exec=.*|Exec=$TPEXEC|" "$TPBUS"
    [ ! -f "$TPAA" ] || sed -i '/# felix-vowifi$/d' "$TPAA"
    rm -f "$R$TPLIB" "$L/felix-telepathy-ofono"
    [ -n "$R" ] || apparmor_parser -r /etc/apparmor.d/usr.lib.telepathy* 2>/dev/null || true
    rm -rf "$L/vowifi" "$UNIT" "$L/felix-vowifi" "$R/usr/local/bin/felix-vowifi"
    echo "Undone. Reboot."
else
    grep -q '^extPlugin = shannon:flag=/run/felix/volte' "$CONF" || { echo "felix-volte is not installed"; exit 1; }
    [ -d service/vendor ] && [ -f service/swu_emulator.py ] || { echo "service/vendor is missing: use the kit that build.sh makes"; exit 1; }
    [ -f shannonext.so ] && grep -q "Wi-Fi is back" shannonext.so || { echo "shannonext.so 0.9 is not in this folder: build it first"; exit 1; }
    [ -f felix-tp-wifi.so ] || { echo "felix-tp-wifi.so is missing: run telepathy/build.sh first"; exit 1; }
    [ -f "$TPBUS" ] && [ -f "$TPAA" ] || { echo "telepathy-ofono is not as expected"; ls -l "$TPBUS" "$TPAA"; exit 1; }
    mkdir -p "$L/vowifi" "$R/usr/local/bin"
    [ -f "$OLD" ] || cp "$PLUGIN" "$OLD"
    put shannonext.so "$PLUGIN" 644
    for f in service/*; do [ ! -f "$f" ] || put "$f" "$L/vowifi/$(basename "$f")" 644; done
    put felix-vowifid.service "$UNIT" 644
    cp -r service/vendor "$L/vowifi/vendor.new"; rm -rf "$L/vowifi/vendor"; mv "$L/vowifi/vendor.new" "$L/vowifi/vendor"
    chmod -R u=rwX,go=rX "$L/vowifi/vendor"
    put felix-vowifi "$L/felix-vowifi" 755
    ln -sf /usr/libexec/felix/felix-vowifi "$R/usr/local/bin/felix-vowifi"
    for f in felix-vowifi-settings.path felix-vowifi-settings.service; do put "$f" "$S/$f" 644; done
    mkdir -p "$S/ofono.service.d" "$S/multi-user.target.wants"
    put 61-felix-vowifi.conf "$S/ofono.service.d/61-felix-vowifi.conf" 644
    ln -sf ../felix-vowifi-settings.path "$S/multi-user.target.wants/felix-vowifi-settings.path"
    put FelixWifiCalling.qml "$Q/FelixWifiCalling.qml" 644
    if ! grep -q FelixWifiCalling "$Q/SingleSim.qml"; then
        [ "$(grep -c '^    RadioSingleSim {' "$Q/SingleSim.qml")" = 1 ] || { echo "SingleSim.qml is not the known one: no switch in the settings"; exit 1; }
        [ -f "$ORIG" ] || cp "$Q/SingleSim.qml" "$ORIG"
        awk -v l="$LOADER" '/^    RadioSingleSim \{/ { print l; print "" } { print }' "$ORIG" > "$Q/SingleSim.qml.new"
        chmod 644 "$Q/SingleSim.qml.new"; mv -f "$Q/SingleSim.qml.new" "$Q/SingleSim.qml"
    fi
    put felix-tp-wifi.so "$R$TPLIB" 644
    put felix-telepathy-ofono "$L/felix-telepathy-ofono" 755
    sed -i "s|^Exec=.*|Exec=/usr/libexec/felix/felix-telepathy-ofono|" "$TPBUS"
    grep -q '# felix-vowifi$' "$TPAA" || printf '%s\n' '/{,var/}run/felix/ r,  # felix-vowifi' '/{,var/}run/felix/vowifi-state r,  # felix-vowifi' >> "$TPAA"
    [ -n "$R" ] || apparmor_parser -r /etc/apparmor.d/usr.lib.telepathy*
    grep -q ';wifi=' "$CONF" || sed -i '/^extPlugin = shannon/s|$|;wifi=/run/felix/vowifi|' "$CONF"
    echo "Installed. Reboot, then: System Settings > Cellular > Wi-Fi calling"
fi
grep '^extPlugin' "$CONF"
[ -n "$R" ] || systemctl daemon-reload
sync
