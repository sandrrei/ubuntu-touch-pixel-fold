# Wi-Fi calling (VoWiFi) on the Pixel Fold

Notes from 2026-12-20 to 2026-12-24. Status: **calls over Wi-Fi work with the
normal Phone app, made and answered, with voice in both directions, and with a
switch in System Settings** ([tools/felix-vowifi](../tools/felix-vowifi)).
Experimental and off by default: used for one day so far.

Tested only on one Pixel Fold with one operator (MEO, Portugal). Unlike
[VoLTE](15-volte-shannon-ims.md), nothing here uses the modem's IMS stack: the
modem is only used to reach the SIM. The method should therefore not depend on
the Tensor modem; this is not tested. The connection to oFono does use the
extension written for that modem.

## How it fits together

1. **Tunnel.** IKEv2 to the operator's ePDG over Wi-Fi
   (`epdg.epc.mncXXX.mccXXX.pub.3gppnetwork.org`), with
   [SWu-IKEv2](https://github.com/fasferraz/SWu-IKEv2). The SIM answers the
   EAP-AKA challenge through oFono (`org.ofono.USimApplication.UmtsAuthenticate`).
   The ePDG gives an inner address and the P-CSCF addresses. They live in a
   network namespace, so the rest of the phone is not touched.
2. **Registration.** SIP REGISTER to the P-CSCF, `401` with an AKAv1-MD5
   challenge, the SIM again, then a second IPsec layer between the phone and the
   P-CSCF, and the protected REGISTER: `200 OK`.
3. **Call.** SIP INVITE through that second layer. The voice (RTP) goes to a media
   gateway through the ePDG tunnel only.
4. **Sound.** PulseAudio, like any application: card profile `communication`,
   source `source.primary_input`, sink `sink.primary_output`.

## From a test tool to the Phone app

- **The service speaks the modem's language.** `felix-vowifid` answers on a Unix
  socket with the same messages as the modem's IMS stack, so the oFono extension
  for VoLTE ([ofono-ext-shannon](../tools/ofono-ext-shannon)) only needed a
  second connection. Ring, answer, reject, dial, hang up and tones are the same
  code for 4G and Wi-Fi.
- **One switch.** The extension stops the modem's stack and its IMS connection,
  then starts the service, and the other way round. Never during a call.
- **LTE is left only when Wi-Fi leads somewhere.** The service checks that the
  ePDG can be found and reached over Wi-Fi and says so in a file. Before that,
  every attempt without Wi-Fi interrupted VoLTE.
- **Microphone.** For a call telephony-service selects the PulseAudio profile
  `voicecall`, the modem's own sound path, where applications record silence. The
  service sets `communication` again and only then opens the microphone: a
  recording opened in `voicecall` stays silent for good.
- **No mobile network.** The Phone app refuses to dial when the modem has none,
  because telepathy-ofono only looks at the modem. A small preloaded library
  answers "registered" while the Wi-Fi registration is up.
- **VPN.** With a Tailscale exit node the way to the ePDG was not Wi-Fi. A routing
  rule for that one address goes past it.

## What made the difference

| Symptom | Cause |
|---|---|
| The SIM refuses the challenge (`Operation failed`) | oFono ends the APDU with an Le byte and the binder plugin counted it as data. Patch 0004 in [ofono-binder-build](../tools/ofono-binder-build) |
| The ePDG does not answer IKE_AUTH | the first proposal of SWu-IKEv2 is NULL encryption with a 1024-bit group. Offer AES-CBC, SHA2-256 and MODP2048 |
| The tunnel is up but nothing ever comes back | **MEO accepts AES-GCM-8 for ESP but passes no traffic with it.** With AES-CBC and HMAC-SHA2-256 everything answers. Same phone and server, one minute apart |
| `494 Security Agreement Required` | the P-CSCF wants `Security-Client` in the first REGISTER |

## What the operator showed

- The registration is marked `+g.3gpp.accesstype="wlan"` and lasts one hour.
- There is one registration per phone: registering over Wi-Fi removes the VoLTE
  one. A real service has to switch between the two.
- Codecs offered: EVS, AMR-WB, AMR, G.722, G.711, G.729. The tool uses G.711
  because it needs no codec library.
- An announcement (telephone switched off) comes as `181`, `183` with sound, and
  ends with `500 Server Internal Error`. That is a normal end.
- The MNC has to be sent with three digits (`006`). With `06` the ePDG refuses the
  EAP request with notify 41112.
- It accepts the registration from abroad (Spain).
- The network announces SRVCC (moving a call to the mobile network). Not tried.

## Results (2026-12-22)

| Test | Result |
|---|---|
| Registration and de-registration | ✅ every run once the cipher was right |
| Incoming call, the voice sent back as an echo, 43 s | ✅ AMR-WB, 1729 packets received, 0 lost |
| Incoming call with the Fold's microphone and earpiece, 15 s | ✅ G.711, voice both ways, 0 lost |
| Microphone and loudspeaker (sound test, no call) | ✅ |
| Outgoing call, answered, 16 s | ✅ ringing seen, voice both ways, 0 lost, no echo heard |
| Outgoing call, not answered: the network forwards it (`181`), then `486` | ✅ reported and ended cleanly |

With the service and the Phone app (2026-12-24, in Spain, roaming):

| Test | Result |
|---|---|
| Registration after switching on | ✅ 3 to 7 s |
| Call made, call answered, call rejected, from the Phone app | ✅ voice both ways, 0 packets lost |
| Wi-Fi switched off, no call | ✅ back on 4G by itself |
| Wi-Fi on again | ✅ registered over Wi-Fi after 6 s |
| Switched off | ✅ VoLTE back |
| Renewal of the registration, also during a call | simulator only |
| Dialing without any mobile network | simulator only |
| Loudspeaker, tones, SMS while on Wi-Fi, Bluetooth, many hours | not tested |

## Still to do

- Battery use over a day. The keepalive every 20 s may keep the phone awake.
- HD voice (AMR-WB), a second call, moving a call between Wi-Fi and 4G.
- Emergency calls: must always use the mobile network until this is studied.
- New IKE keys asked by the ePDG: not seen yet.
