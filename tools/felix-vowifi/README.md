# felix-vowifi: calls over Wi-Fi (VoWiFi) on the Pixel Fold

Calls through the operator's Wi-Fi calling service with the normal Phone app of
Ubuntu Touch, and a switch in System Settings > Cellular. Everything runs in
software; the modem is only used to reach the SIM.

How it works, what was found and the test results:
[docs/18](../../docs/18-vowifi.md).

**Experimental. Tested on one phone with one operator: MEO, Portugal (268 06).**
The network names come from the SIM, but other operators may need other ciphers
or headers.

## Before you use it

- **Emergency numbers never go over Wi-Fi**, and neither does any number with
  fewer than 7 digits. They take the modem's normal path, so without a mobile
  network they do not work.
- A call that is going on is lost when Wi-Fi is lost. It does not move to 4G.
- One call at a time; a second caller hears "busy". No HD voice.
- Battery use over many hours is not measured yet.
- It sends the phone's real IMEI to the operator, as phones do.

## Needs

- Ubuntu Touch 24.04, Wi-Fi, and an operator and plan with Wi-Fi calling
- `binderplugin.so` from [ofono-binder-build](../ofono-binder-build) with patch
  0004. Without it the SIM refuses the authentication (`Operation failed`)
- `shannonext.so` 0.9 or later from [ofono-ext-shannon](../ofono-ext-shannon),
  and `felix-volte` (in the image), which makes `/run/felix`

## Build and install

```
../ofono-ext-shannon/build.sh          # PC, Docker: the oFono extension
telepathy/build.sh                     # PC, Docker: the library for the Phone app
./build.sh                             # PC: out/vowifi-kit/
adb push out/vowifi-kit /home/phablet/
cd ~/vowifi-kit && sudo sh install.sh  # phone, then reboot
sudo sh install.sh undo                # everything as before, then reboot
```

For an image: `./build.sh --overlay ../../../google-felix/overlay/system`.

## Use

System Settings > Cellular > Wi-Fi calling, or:

```
sudo felix-vowifi on | off
felix-vowifi                 # state
felix-vowifi log             # messages, without numbers, identities or keys
sh felix-vowifi-diag         # network, registration and log, to report a problem
```

Off after every boot. While it is on VoLTE is off, and it comes back as it was.
When Wi-Fi is lost the phone goes back to 4G by itself, and to Wi-Fi again when
there is one that leads to the operator. A change waits for the end of a call.

## Parts

```
Phone app - telepathy-ofono - oFono + shannonext.so
                                  |  /run/felix-vowifi.sock (messages of the modem's IMS stack)
                              felix-vowifid - felix-tunnel.py (ePDG tunnel)
                                  |
                              worker.py, in the network namespace "ims": SIP, voice, sound
```

| File | |
|---|---|
| `felix-vowifid` | the service: socket, tunnel, watches Wi-Fi, cleans up |
| `worker.py` | registration, one call at a time, microphone and earpiece |
| `proto.py` | messages on the socket, and the filter for private data |
| `felix-tunnel.py`, `felix-swu.py` | IKEv2 tunnel to the ePDG, SIM through oFono |
| `imsreg.py`, `imsesp.py` | IMS registration, IPsec with the P-CSCF in user space |
| `sip-call.py`, `voice.py`, `audio.py` | SIP and SDP, RTP and G.711, PulseAudio |
| `power.py` | wake locks and alarms |
| `phone/` | `felix-vowifi`, the switch in the settings, systemd units, `install.sh` |
| `telepathy/` | tells telepathy-ofono that the line works without a mobile network |
| `run.sh`, `vowifi-cli.py`, `lte-ims.py` | the service by hand, without the Phone app |
| `test/` | simulator |

## Tests

```
python3 test/test_worker.py && python3 test/test_service.py      # any Linux PC
```

A stand-in operator, `ip` and PulseAudio on the loopback interface: calls both
ways, reject, withheld number, tones, renewal during a call, change of the sound
profile, loss of Wi-Fi, crashes. `test_extension.py` adds the real oFono
extension (`test/drive_wifi.c` there). The tunnel, the SIM and a real operator
are not simulated.

## License

GPL-3.0, because it is built on
[SWu-IKEv2](https://github.com/fasferraz/SWu-IKEv2) by fasferraz (GPL-3.0),
which does the IKEv2 and ePDG tunnel work. `build.sh` downloads it.
