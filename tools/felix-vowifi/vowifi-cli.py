#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Tries felix-vowifid by hand. VoLTE goes off first and comes back at the end.
# Keys, each followed by Enter:  d NUMBER  call     a  answer    r  reject
#                                h  hang up         5  any of 0-9*#: tone    q  end
import os
import select
import socket
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import proto

STATES = {0: "ACTIVE", 2: "dialing", 3: "ringing at the other side", 6: "ended"}


def main():
    s = socket.socket(socket.AF_UNIX)
    s.connect(os.environ.get("FELIX_SOCKET", proto.SOCKET))
    r, serial, call, end, names = proto.Reader(), 0, None, None, {}

    def send(msg, p=b""):
        nonlocal serial
        serial += 1
        names[serial] = msg
        s.sendall(proto.pack(proto.REQUEST, msg, p, serial))
    say = lambda *a: print(time.strftime("%H:%M:%S"), *a, flush=True)
    send(proto.START)
    say("starting, about 10-20 s ...")
    inputs = [s, sys.stdin]
    while True:
        if end and time.monotonic() > end:
            return 1
        if sys.stdin in select.select(inputs, [], [], 1)[0]:
            line = sys.stdin.readline()
            word = line.split()
            if not line or word[:1] == ["q"]:
                inputs, end = [s], time.monotonic() + 70
                send(proto.STOP)
                say("ending ...")
            elif not word:
                pass
            elif word[0] == "d" and len(word) > 1:
                send(proto.DIAL, proto.dial("".join(word[1:])))
            elif word[0] == "a":
                send(proto.ANSWER, struct.pack("<HHH", 1, 1, 0))
            elif word[0] in ("h", "r") and call is not None:
                send(proto.HANGUP, bytes([call, 1, 2 if word[0] == "r" else 0]))
            elif word[0] in tuple("0123456789*#") and call is not None:
                send(proto.DTMF, bytes([call, 0, ord(word[0])]))
            else:
                say("? d NUMBER, a, r, h, 0-9*#, q")
        if s not in select.select([s], [], [], 0)[0]:
            continue
        data = s.recv(65536)
        if not data:
            say("the service closed the connection")
            return 1
        for kind, n, msg, error, p in r.feed(data):
            if kind == proto.RESPONSE:
                if error:
                    say("REFUSED (request %d)" % names.get(n, 0))
            elif msg == proto.REGISTRATION:
                say("REGISTERED over Wi-Fi" if p[0] == 2 else "not registered")
                if p[0] != 2:
                    return 0
            elif msg == proto.RING:
                call = p[2]
                say("\aINCOMING CALL from %s: a = answer, r = reject" % p[5:5 + struct.unpack_from("<H", p, 3)[0]].decode())
            elif msg == proto.STATUS:
                call = None if p[3] == 6 else p[2]
                say("call %s%s" % (STATES.get(p[3], p[3]), " (cause %d)" % p[7] if p[3] == 6 else ""))
            elif msg == proto.QUALITY:
                v = struct.unpack_from("<BIIIII", p)
                say("  %d s: sent %d, received %d, lost %d" % (v[1] // 1000, v[2], v[3], v[5]))


if "--no-lte" not in sys.argv:
    if subprocess.call([sys.executable, HERE + "/lte-ims.py", "off"]):
        sys.exit("LTE side not ready")
try:
    code = main()
except KeyboardInterrupt:
    code = 1                                   # closing the socket also ends the service's session
finally:
    if "--no-lte" not in sys.argv:
        print("waiting for the service to clean up ...", flush=True)
        for _ in range(70):
            if subprocess.run(["ip", "netns", "list"], stdout=subprocess.PIPE).stdout.strip() == b"":
                break
            time.sleep(1)
        subprocess.call([sys.executable, HERE + "/lte-ims.py", "restore"])
sys.exit(code)
