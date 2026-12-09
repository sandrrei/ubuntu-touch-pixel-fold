# bluebinder for felix: HFP voice over the PCM data path

Phone calls in Bluetooth car kits and headsets had no audio on the Pixel Fold
(felix): the call screen in the car worked, but no voice went either way.

On Tensor Pixels the call audio goes from the modem through the audio DSP
(AoC) to the Broadcom Bluetooth chip over PCM. BlueZ opens the voice link with
`HCI_Enhanced_Setup_Synchronous_Connection` and asks for the **HCI** data path
(`0x00`), so the chip waits for SCO data over HCI. On Halium nobody sends it
(PulseAudio uses the fake SCO sink and expects the audio HAL to do the
routing), and the chip sends nothing to the car. The Android Bluetooth stack
sends the same command with the vendor **PCM** data path (`0x01`).

`0001-felix-sco-pcm-data-path.patch` makes bluebinder (the proxy between the
kernel's VHCI device and the Android Bluetooth HAL) rewrite the input and
output data path of that command from `0x00` to `0x01`. It logs:

    Enhanced Setup Synchronous Connection: data path in 0x00 out 0x00 -> 0x01

`BLUEBINDER_SCO_DATA_PATH` in bluebinder's environment selects another value;
`0` turns the rewrite off.

The other half is in google-felix: `felix-call-audio` sets the AoC mixer
control `BT Mode` before the voice route opens and switches the Bluetooth card
to the handsfree profile during calls.

## Build

Needs Docker with arm64 emulation (qemu-user-static / binfmt):

    ./build.sh

The script builds in an Ubuntu 24.04 arm64 container with repo.ubports.com,
takes the UBports bluebinder source (`apt-get source`), or upstream
mer-hybris/bluebinder 1.0.20 if the repo has no source package, applies the
patches in this folder and writes `out/bluebinder`.

## Install on the phone

    adb push out/bluebinder /tmp/
    # on the phone
    sudo mount -o remount,rw /
    [ -f /usr/sbin/bluebinder.orig ] || sudo cp -a /usr/sbin/bluebinder /usr/sbin/bluebinder.orig
    sudo install -m 755 /tmp/bluebinder /usr/sbin/bluebinder
    sudo mount -o remount,ro /
    sudo reboot

Undo: install `/usr/sbin/bluebinder.orig` back the same way. A bluebinder
package upgrade also replaces it.
