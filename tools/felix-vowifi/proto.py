# SPDX-License-Identifier: GPL-3.0-only
# Messages between felix-vowifid and its client (later: the oFono extension).
# The service plays the part of the modem's IMS stack: same message numbers and
# payloads as in tools/ofono-ext-shannon/src/shannon_msg.h, little endian.
#   header: u32 kind, u32 serial, i32 msg, i32 error, u32 payload length
import re
import struct
import time

SOCKET = "/run/felix-vowifi.sock"
HEAD = struct.Struct("<IIiiI")
REQUEST, RESPONSE, INDICATION = 1, 2, 3
DIAL, ANSWER, HANGUP, DTMF, START, STOP = 100, 101, 102, 107, 137, 138
RINGBACK, RING, STATUS, REGISTRATION, QUALITY, CODEC = 2003, 3010, 3011, 3012, 3051, 3066
NETWORK_GONE = -10                             # service to its worker only
ACTIVE, DIALING, ALERTING, RELEASED = 0, 2, 3, 6
MAX = 65536


def pack(kind, msg, payload=b"", serial=0, error=0):
    return HEAD.pack(kind, serial, msg, error, len(payload)) + payload


class Reader:
    """Cuts a stream into (kind, serial, msg, error, payload)."""

    def __init__(self):
        self.buf = b""

    def feed(self, data):
        self.buf += data
        out = []
        while len(self.buf) >= HEAD.size:
            kind, serial, msg, error, n = HEAD.unpack_from(self.buf)
            if n > MAX or kind not in (REQUEST, RESPONSE, INDICATION):
                raise ValueError("not our protocol")
            if len(self.buf) < HEAD.size + n:
                break
            out.append((kind, serial, msg, error, self.buf[HEAD.size:HEAD.size + n]))
            self.buf = self.buf[HEAD.size + n:]
        return out


def dial(number):
    b = number.encode()
    return struct.pack("<HBH", 1, 0, len(b)) + b


def parse_dial(p):
    n = struct.unpack_from("<HBH", p)[2]
    return p[5:5 + n].decode("ascii")


def ring(call, number):
    b = (number or "anonymous").encode()
    return struct.pack("<HBH", 1, call, len(b)) + b


def status(call, state, cause=0):
    return struct.pack("<HBBBBBB", 1, call, state, 0, 0, 0, cause) + bytes(8)


def registration(on, why=0):
    return struct.pack("<BBiH", 2 if on else 1, 3, 0, why) + bytes(6)


MASKS = [(re.compile(r'(nonce|auts|response|username)="[^"]*"'), r'\1="<hidden>"'),
         (re.compile(r"\bb'(?:[^'\\]|\\.)*'|\bb\"(?:[^\"\\]|\\.)*\""), "b'..'"),
         (re.compile(r"[0-9A-Fa-f]{16,}"), "<hex>"),
         (re.compile(r"imei:[\d-]+"), "imei:<hidden>"),
         (re.compile(r"\+?\d{7,}"), "<number>")]


def mask(text):
    for rx, new in MASKS:
        text = rx.sub(new, text)
    return text


def log(*a):
    """A line for the journal, without numbers, identities or keys."""
    text = mask(" ".join(str(x) for x in a))
    t = time.time()
    print("%s.%03d %s" % (time.strftime("%H:%M:%S", time.localtime(t)), t % 1 * 1000, text), flush=True)
