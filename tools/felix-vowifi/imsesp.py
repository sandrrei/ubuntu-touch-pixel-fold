# SPDX-License-Identifier: GPL-3.0-only
# IPsec between the phone and the P-CSCF (TS 33.203): ESP transport mode,
# done here in the tunnel process, so the kernel needs no ESP support. Plain
# TCP/UDP packets of the protected ports get wrapped on the way out and
# unwrapped on the way in. sip-register.py writes the SAs to SA_FILE.
import hashlib
import hmac
import json
import os
import socket
import struct

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

SA_FILE = "/run/felix-sa.json"
HASHES = {"hmac-sha-1-96": hashlib.sha1, "hmac-md5-96": hashlib.md5}


def checksum(h):
    s = sum(struct.unpack("!%dH" % (len(h) // 2), h))
    while s >> 16:
        s = (s & 0xffff) + (s >> 16)
    return ~s & 0xffff


def rebuild(ip, proto, payload):
    h = bytearray(ip)
    h[2:4] = struct.pack("!H", len(ip) + len(payload))
    h[9] = proto
    h[10:12] = b"\0\0"
    h[10:12] = struct.pack("!H", checksum(bytes(h)))
    return bytes(h) + payload


class SAs:
    """Each SA: dir out/in, spi, local, remote, lport, rport, alg, ealg, ik, ck."""

    def __init__(self):
        self.stamp, self.sas, self.seq, self.frags = None, [], {}, {}

    def refresh(self):
        try:
            st = os.stat(SA_FILE)
            stamp = (st.st_mtime_ns, st.st_ino)
        except FileNotFoundError:
            stamp = None
        if stamp != self.stamp:
            self.stamp, self.sas = stamp, []
            if stamp:
                with open(SA_FILE) as f:
                    self.sas = json.load(f)

    def protect(self, p):
        """Returns (packet, note)."""
        self.refresh()
        if not self.sas or len(p) < 28 or p[0] >> 4 != 4 or p[9] not in (6, 17):
            return p, ""
        ihl = (p[0] & 15) * 4
        remote = socket.inet_ntoa(p[16:20])
        ports = struct.unpack("!HH", p[ihl:ihl + 4])
        for sa in reversed(self.sas):          # the newest one first
            if sa["dir"] == "out" and sa["remote"] == remote and ports == (sa["lport"], sa["rport"]):
                break
        else:
            return p, ""
        if (p[6] & 0x3f) << 8 | p[7]:
            return None, "fragmented, cannot be protected"
        seq = self.seq[sa["spi"]] = self.seq.get(sa["spi"], 0) + 1
        block = 16 if sa["ealg"] == "aes-cbc" else 4
        data = p[ihl:]
        pad = -(len(data) + 2) % block
        data += bytes(range(1, pad + 1)) + bytes([pad, p[9]])
        if sa["ealg"] == "aes-cbc":
            iv = os.urandom(16)
            e = Cipher(algorithms.AES(bytes.fromhex(sa["ck"])), modes.CBC(iv)).encryptor()
            data = iv + e.update(data) + e.finalize()
        esp = struct.pack("!II", sa["spi"], seq) + data
        icv = hmac.new(bytes.fromhex(sa["ik"]), esp, HASHES[sa["alg"]]).digest()[:12]
        return rebuild(p[:ihl], 50, esp + icv), "IMS-ESP spi %08x seq %d" % (sa["spi"], seq)

    def reassemble(self, p):
        """Large IMS-ESP packets can arrive in IP fragments."""
        ihl, word = (p[0] & 15) * 4, p[6] << 8 | p[7]
        if not word & 0x3fff:
            return p
        key = p[12:20] + p[4:6]
        if len(self.frags) > 16:
            self.frags.clear()
        parts = self.frags.setdefault(key, {})
        parts[(word & 0x1fff) * 8] = (p[ihl:struct.unpack("!H", p[2:4])[0]], word & 0x2000, p[:ihl])
        data, more = b"", True
        while more:
            if len(data) not in parts:
                return None
            chunk, more, _ = parts[len(data)]
            data += chunk
        head = bytearray(parts[0][2])
        head[6:8] = b"\0\0"
        del self.frags[key]
        return rebuild(bytes(head), 50, data)

    def unprotect(self, p):
        if len(p) < 20 or p[0] >> 4 != 4 or p[9] != 50:
            return p, ""
        p = self.reassemble(p)
        if p is None:
            return None, "IMS-ESP fragment, waiting for the rest"
        self.refresh()
        ihl = (p[0] & 15) * 4
        esp = p[ihl:]
        spi = struct.unpack("!I", esp[:4])[0]
        for sa in self.sas:
            if sa["dir"] == "in" and sa["spi"] == spi and sa["remote"] == socket.inet_ntoa(p[12:16]):
                break
        else:
            return None, "IMS-ESP with unknown spi %08x" % spi
        body, icv = esp[:-12], esp[-12:]
        good = hmac.new(bytes.fromhex(sa["ik"]), body, HASHES[sa["alg"]]).digest()[:12]
        if not hmac.compare_digest(good, icv):
            return None, "IMS-ESP spi %08x: WRONG CHECKSUM (IK mismatch?)" % spi
        data = body[8:]
        if sa["ealg"] == "aes-cbc":
            d = Cipher(algorithms.AES(bytes.fromhex(sa["ck"])), modes.CBC(data[:16])).decryptor()
            data = d.update(data[16:]) + d.finalize()
        pad, proto = data[-2], data[-1]
        return rebuild(p[:ihl], proto, data[:-2 - pad]), "IMS-ESP spi %08x" % spi
