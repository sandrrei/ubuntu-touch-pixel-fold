# felix-vowifi: calls over Wi-Fi (VoWiFi) on the Pixel Fold

A test tool that makes and answers real calls through the operator's Wi-Fi
calling service, in software, on Ubuntu Touch. It is not a service yet: it runs
from a terminal, handles one call and then puts VoLTE back.

How it works, what was found and the test results:
[docs/18](../../docs/18-vowifi.md).

**Made for one operator: MEO, Portugal (268 06).** The network names are fixed in
`run.sh` (ePDG, `-M` and `-N`) and `imsreg.py` (`DOMAIN`). Other operators may
need other ciphers or headers.

## Needs

- Ubuntu Touch 24.04 with oFono and PulseAudio, Wi-Fi, and an operator and plan
  with Wi-Fi calling
- `binderplugin.so` from [ofono-binder-build](../ofono-binder-build) with patch
  0004. Without it the SIM refuses the authentication request (`Operation failed`).

## Build and run

```
./build.sh                                              # PC: out/felix-vowifi.tar.gz
adb push out/felix-vowifi.tar.gz /home/phablet/
tar xzf felix-vowifi.tar.gz && cd felix-vowifi          # phone
sudo bash run.sh audio                                  # sound test, no call
sudo bash run.sh earpiece                               # or speaker: wait for a call and answer it
sudo bash run.sh call 9XXXXXXXX                         # call a number
sudo bash run.sh restore                                # after a crash: VoLTE and sound back
```

Nothing is installed on the phone. The result goes to `result-*.log`, with the
IMSI, IMEI, keys and phone numbers hidden. Read it before you share it anyway.

## Before you use it

- While it waits it answers **any** call that comes in.
- VoLTE is off during the test. Calls you make are charged like any other.
- **Emergency calls are not supported.** `run.sh call` refuses emergency, short
  and premium numbers.
- It sends the phone's real IMEI to the operator, as phones do.

## Files

| File | |
|---|---|
| `run.sh` | checks, order of the steps, cleanup |
| `felix-swu.py` | SIM (oFono) and IKE proposals for `swu_emulator.py` |
| `felix-tunnel.py` | keeps the ePDG tunnel up, in the network namespace `ims` |
| `imsesp.py` | IPsec between the phone and the P-CSCF, in user space |
| `imsreg.py` | IMS registration and de-registration |
| `sip-call.py` | the call: SIP and SDP, both directions |
| `voice.py` | RTP and G.711 |
| `audio.py` | microphone and earpiece or speaker, through PulseAudio |
| `lte-ims.py` | VoLTE off and back on |
| `logfilter.py` | times, and hides private data |

## License

GPL-3.0, because it is built on
[SWu-IKEv2](https://github.com/fasferraz/SWu-IKEv2) by fasferraz (GPL-3.0),
which does the IKEv2 and ePDG tunnel work. `build.sh` downloads it.
