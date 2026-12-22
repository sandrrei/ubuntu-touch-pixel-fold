# Wi-Fi calling (VoWiFi) on the Pixel Fold

Research notes, 2026-12-20 to 2026-12-22. Status: **real calls over Wi-Fi work
with voice in both directions, from a test tool**
([tools/felix-vowifi](../tools/felix-vowifi)). It is not connected to the Phone
app, so it is not usable for daily calls.

Tested only on one Pixel Fold with one operator (MEO, Portugal). Unlike
[VoLTE](15-volte-shannon-ims.md), nothing here talks to the modem's IMS stack:
the modem is only used to reach the SIM. The method should therefore not depend
on the Tensor modem; this is not tested.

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

## Still to do

- HD voice (AMR-WB).
- A service in place of the script: register at start, renew every hour, switch
  between VoLTE and Wi-Fi, and use the normal Phone app through oFono.
- Emergency calls: must always use the mobile network until this is studied.
- SMS over Wi-Fi, loss of Wi-Fi during a call, Bluetooth, battery use.
