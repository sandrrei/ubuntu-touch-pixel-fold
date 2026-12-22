#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SIM and network hooks for swu_emulator.py: EAP-AKA is answered by the real SIM
# through oFono. Run by itself it only checks the tunnel: prints what the ePDG
# gives (inner address, P-CSCF), deletes the tunnel and exits.
#
# Uses swu_emulator.py from https://github.com/fasferraz/SWu-IKEv2 (GPLv3),
# unchanged; this file only replaces its SIM and network hooks.

import os
import sys
import types
import signal

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "vendor"))
sys.path.insert(0, HERE)

# --- stubs for libraries swu_emulator imports but we do not use -----------
def _stub(name, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m
    return m

def _no(*a, **k):
    raise RuntimeError("not available in the felix wrapper")

_stub("serial", Serial=_no)
_stub("smartcard")
_stub("smartcard.System", readers=_no)
_stub("smartcard.util",
      toHexString=lambda b: " ".join("%02X" % x for x in b),
      toBytes=lambda s: list(bytes.fromhex(s.replace(" ", ""))))
_stub("CryptoMobile")
_stub("CryptoMobile.Milenage", Milenage=_no)
_stub("card")
_stub("card.USIM", USIM=_no)
try:
    import requests  # noqa: F401
except ImportError:
    _r = _stub("requests", get=_no)
    _r.packages = types.SimpleNamespace(
        urllib3=types.SimpleNamespace(disable_warnings=lambda: None))

# --- oFono SIM access -----------------------------------------------------
from gi.repository import Gio, GLib  # python3-gi

MODEM = os.environ.get("FELIX_MODEM", "/ril_0")
BUS = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

def _call(path, iface, method, args=None, rtype=None):
    return BUS.call_sync("org.ofono", path, iface, method, args,
                         GLib.VariantType.new(rtype) if rtype else None,
                         Gio.DBusCallFlags.NONE, 20000, None).unpack()

def ofono_imsi():
    props = _call(MODEM, "org.ofono.SimManager", "GetProperties", None, "(a{sv})")[0]
    imsi = props.get("SubscriberIdentity")
    if not imsi:
        sys.exit("oFono gives no IMSI on %s (SIM missing or locked?)" % MODEM)
    return imsi

def ofono_usim_path():
    apps = _call(MODEM, "org.ofono.SimAuthentication", "GetApplications",
                 None, "(a{oa{sv}})")[0]
    for path, props in apps.items():
        if props.get("Type") == "Umts":
            return path
    sys.exit("No USIM application on %s" % MODEM)

USIM = None

def ofono_res_ck_ik(_port, rand, autn, *_ignored):
    global USIM
    USIM = USIM or ofono_usim_path()
    arg = GLib.Variant("(ayay)", (bytes.fromhex(rand), bytes.fromhex(autn)))
    try:
        d = _call(USIM, "org.ofono.USimApplication", "UmtsAuthenticate",
                  arg, "(a{say})")[0]
    except GLib.Error as e:
        print("SIM AUTHENTICATE FAILED:", e.message)
        raise SystemExit(2)
    h = lambda k: bytes(d[k]).hex().upper()
    if "AUTS" in d:
        print("SIM: sync failure, sending AUTS")
        return h("AUTS"), None, None
    print("SIM: AKA OK (RES %d bytes)" % len(d["RES"]))
    return h("RES"), h("CK"), h("IK")

# --- load swu_emulator and replace its hooks ------------------------------
import swu_emulator as swu_mod

SRC = os.environ["FELIX_SRC"]  # Wi-Fi address, set by run.sh
swu_mod.get_default_source_address = lambda: SRC
swu_mod.return_imsi = lambda _port: ofono_imsi()
swu_mod.return_res_ck_ik = ofono_res_ck_ik
# The ePDG asks the HSS for auth vectors before answering IKE_AUTH: 2 s (upstream) can be too short.
swu_mod.DEFAULT_TIMEOUT_UDP = int(os.environ.get("FELIX_TIMEOUT", "10"))

# Real device identity, sent only if the ePDG asks (DEVICE_IDENTITY notify).
_mp = _call(MODEM, "org.ofono.Modem", "GetProperties", None, "(a{sv})")[0]
if _mp.get("Serial", "").isdigit() and len(_mp["Serial"]) == 15:
    swu_mod.IMEI = _mp["Serial"]
    svn = str(_mp.get("SoftwareVersionNumber", "00")).zfill(2)[-2:]
    swu_mod.IMEISV = _mp["Serial"][:14] + svn

# Android-like IKE proposals (SWu offers NULL encryption + MODP1024 first:
# MEO accepts that in IKE_SA_INIT but never answers IKE_AUTH).
S = swu_mod
IKE_PROPOSALS = [
    [[S.IKE, 0], [S.ENCR, S.ENCR_AES_CBC, [S.KEY_LENGTH, 256]], [S.PRF, S.PRF_HMAC_SHA2_256],
     [S.INTEG, S.AUTH_HMAC_SHA2_256_128], [S.D_H, S.MODP_2048_bit]],
    [[S.IKE, 0], [S.ENCR, S.ENCR_AES_CBC, [S.KEY_LENGTH, 128]], [S.PRF, S.PRF_HMAC_SHA2_256],
     [S.INTEG, S.AUTH_HMAC_SHA2_256_128], [S.D_H, S.MODP_2048_bit]],
    [[S.IKE, 0], [S.ENCR, S.ENCR_AES_CBC, [S.KEY_LENGTH, 128]], [S.PRF, S.PRF_HMAC_SHA1],
     [S.INTEG, S.AUTH_HMAC_SHA1_96], [S.D_H, S.MODP_2048_bit]],
]
if os.environ.get("FELIX_IKE") == "upstream":
    IKE_PROPOSALS = None
_orig_set_sa = S.swu.set_sa_list
S.swu.set_sa_list = lambda self, lst: _orig_set_sa(self, IKE_PROPOSALS or lst)

# Log size and port of every IKE message we send.
_orig_send = S.swu.send_data
def _send(self, data):
    port = self.server_address[1] if self.userplane_mode == S.ESP_PROTOCOL else self.server_address_nat[1]
    print("-> sent %d bytes to port %d" % (len(data) + (0 if port == 500 else 4), port))
    return _orig_send(self, data)
S.swu.send_data = _send

def connected(self):
    print("\n=== IKE_AUTH OK: tunnel to the ePDG is up ===")
    for name in ("ip_address_list", "ipv6_address_list", "dns_address_list",
                 "dnsv6_address_list", "pcscf_address_list", "pcscfv6_address_list"):
        print("%-22s %s" % (name, getattr(self, name, None)))
    print("Deleting the tunnel (check only).")
    try:
        self.message_id_request += 1
        self.send_data(self.create_INFORMATIONAL_delete(swu_mod.IKE))
    except Exception as e:
        print("delete not sent:", e)
    os._exit(0)

swu_mod.swu.state_connected = connected
signal.signal(signal.SIGALRM, lambda *a: (print("TIMEOUT 150 s"), os._exit(3)))
signal.alarm(150)

if __name__ == "__main__":
    swu_mod.main()
