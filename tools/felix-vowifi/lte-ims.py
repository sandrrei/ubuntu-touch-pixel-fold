#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Free the SIM's "ims" connection on LTE (VoLTE) for the test, then restore it.
#   lte-ims.py off      save the state, unregister VoLTE, close the ims context
#   lte-ims.py restore  put back what "off" saved
#   lte-ims.py status
import json
import os
import sys
import time

from gi.repository import Gio, GLib

MODEM = os.environ.get("FELIX_MODEM", "/ril_0")
STATE = "/run/felix-lte-ims.json"
BUS = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
IMS, CTX = "org.ofono.IpMultimediaSystem", "org.ofono.ConnectionContext"


def call(path, iface, method, args=None, timeout=60):
    return BUS.call_sync("org.ofono", path, iface, method, args, None,
                         Gio.DBusCallFlags.NONE, timeout * 1000, None).unpack()


def attempt(what, *a, **k):
    try:
        call(*a, **k)
        print("lte: %s: ok" % what)
        return True
    except GLib.Error as e:
        print("lte: %s: %s" % (what, e.message))
        return False


def set_prop(path, iface, name, value):
    return attempt("%s %s = %s" % (path, name, value.unpack()), path, iface,
                   "SetProperty", GLib.Variant("(sv)", (name, value)))


def ims_props():
    try:
        return call(MODEM, IMS, "GetProperties")[0]
    except GLib.Error as e:
        print("lte: no IMS interface: %s" % e.message)
        return {}


def ims_contexts():
    return {p: bool(d.get("Active")) for p, d in
            call(MODEM, "org.ofono.ConnectionManager", "GetContexts")[0]
            if d.get("Type") == "ims"}


def status():
    p = ims_props()
    print("lte: VoLTE Registered=%s Registration=%s, ims contexts %s"
          % (p.get("Registered"), p.get("Registration"), ims_contexts()))


def wait_registered(want, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if bool(ims_props().get("Registered")) == want:
            return True
        time.sleep(1)
    return False


def off():
    if call(MODEM, "org.ofono.VoiceCallManager", "GetCalls")[0]:
        print("lte: there is a call in progress, not touching anything")
        return 1
    status()
    if not os.path.exists(STATE):      # never overwrite one left by a crash
        p = ims_props()
        with open(STATE, "w") as f:
            json.dump({"registered": bool(p.get("Registered")),
                       "registration": p.get("Registration"),
                       "contexts": ims_contexts()}, f)
    p = ims_props()
    if "Registration" in p:
        set_prop(MODEM, IMS, "Registration", GLib.Variant("s", "disabled"))
    if p.get("Registered"):
        attempt("Unregister", MODEM, IMS, "Unregister")
        wait_registered(False, 15)
    for path, active in ims_contexts().items():
        if active:
            set_prop(path, CTX, "Active", GLib.Variant("b", False))
    time.sleep(5)
    status()
    if any(ims_contexts().values()) or ims_props().get("Registered"):
        print("lte: WARNING, the LTE ims connection is still up; the result will not separate the two causes")
    return 0


def restore():
    if not os.path.exists(STATE):
        print("lte: nothing to restore")
        return 0
    with open(STATE) as f:
        old = json.load(f)
    now = ims_contexts()
    for path, was in old["contexts"].items():
        if was and not now.get(path):
            set_prop(path, CTX, "Active", GLib.Variant("b", True))
    if old["registration"]:
        set_prop(MODEM, IMS, "Registration", GLib.Variant("s", old["registration"]))
    good = True
    if old["registered"]:
        if not wait_registered(True, 20):
            attempt("Register", MODEM, IMS, "Register", timeout=120)
        good = wait_registered(True, 40)
    status()
    if not good:
        print("lte: VoLTE DID NOT COME BACK. Try: sudo bash run.sh restore, or sudo felix-ims-ctl on")
        return 1
    os.unlink(STATE)
    print("lte: restored")
    return 0


sys.exit({"off": off, "restore": restore, "status": lambda: status() or 0}[sys.argv[1]]())
