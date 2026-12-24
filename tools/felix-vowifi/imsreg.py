#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Full IMS registration with MEO through the ePDG tunnel, then
# de-registration. REGISTER -> 401 -> AKA on the SIM (oFono) -> IPsec with the
# P-CSCF (imsesp.py) -> REGISTER -> 200 OK -> (call) -> REGISTER Expires 0.
# Used by sip-echo.py. Never prints RES, CK or IK.
import base64
import hashlib
import json
import os
import random
import re
import select
import signal
import socket
import struct
import sys
import time
import uuid

from gi.repository import Gio, GLib

IP, PCSCFS, IMSI = os.environ["IMS_IP"], os.environ["PCSCF"].split(), os.environ["FELIX_IMSI"]
IMEI = os.environ.get("FELIX_IMEI", "")
MODEM = os.environ.get("FELIX_MODEM", "/ril_0")
SA_FILE = "/run/felix-sa.json"
DOMAIN = "ims.mnc006.mcc268.3gppnetwork.org"
URI = "sip:" + DOMAIN
IMPI = "%s@%s" % (IMSI, DOMAIN)
INSTANCE = ("urn:gsma:imei:%s-%s-0" % (IMEI[:8], IMEI[8:14]) if len(IMEI) >= 14
            else "urn:uuid:%s" % uuid.uuid4())
WAIT = 10
BUS = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)


class Failed(Exception):
    pass


class NoAnswer(Failed):
    pass


# --- SIM -------------------------------------------------------------------
def call(path, iface, method, args=None):
    return BUS.call_sync("org.ofono", path, iface, method, args, None,
                         Gio.DBusCallFlags.NONE, 20000, None).unpack()


def sim_aka(rand, autn):
    """{'RES','CK','IK'} or {'AUTS'} as bytes. USIM first (the identity is made
    from the IMSI), then the ISIM."""
    apps = call(MODEM, "org.ofono.SimAuthentication", "GetApplications")[0]
    for kind, iface, method in (("Umts", "org.ofono.USimApplication", "UmtsAuthenticate"),
                                ("Ims", "org.ofono.ISimApplication", "ImsAuthenticate")):
        for path, props in apps.items():
            if props.get("Type") != kind:
                continue
            try:
                d = call(path, iface, method, GLib.Variant("(ayay)", (rand, autn)))[0]
            except GLib.Error as e:
                print("SIM %s: %s" % (kind, e.message))
                continue
            print("SIM %s: %s" % (kind, "sync failure (AUTS)" if "AUTS" in d
                                  else "AKA OK, RES %d bytes" % len(d["RES"])))
            return {k: bytes(v) for k, v in d.items()}
    raise Failed("the SIM did not accept the challenge")


# --- SIP -------------------------------------------------------------------
def params(text):
    """key=value list of a header, quotes removed."""
    return {k.lower(): (a if a else b) for k, a, b in
            re.findall(r'([\w-]+)\s*=\s*(?:"([^"]*)"|([^\s;,"]+))', text)}


COMPACT = {"v": "Via", "f": "From", "t": "To", "i": "Call-ID", "m": "Contact",
           "l": "Content-Length", "c": "Content-Type", "k": "Supported"}


class Message:
    def __init__(self, raw):
        head, _, body = raw.partition(b"\r\n\r\n")
        head = re.sub(r"\r\n[ \t]+", " ", head.decode(errors="replace"))
        head = re.sub(r"(?m)^([vftimlck])\s*:", lambda m: COMPACT[m.group(1)] + ":", head)
        self.body = body.decode(errors="replace")
        self.lines = head.split("\r\n")
        self.first = self.lines[0]
        self.code = int(self.first.split()[1]) if self.first.startswith("SIP/2.0 ") else 0
        self.method = "" if self.code else self.first.split(" ")[0]

    def all(self, name):
        return [ln.split(":", 1)[1].strip() for ln in self.lines[1:]
                if ln.lower().startswith(name.lower() + ":")]

    def show(self):
        for ln in self.lines + [x for x in self.body.splitlines() if self.body.startswith("v=")]:
            print("   <- " + ln)


class Conn:
    """TCP connection to the P-CSCF that returns whole SIP messages."""

    def __init__(self, remote, lport=0):
        self.buf = b""
        self.s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.settimeout(WAIT)
        try:
            self.s.bind((IP, lport))
            self.s.connect(remote)
        except OSError as e:
            self.s.close()
            raise NoAnswer("TCP %d > %s:%d: %s" % (lport, remote[0], remote[1], e.strerror or e))
        self.lport = self.s.getsockname()[1]
        print("TCP open: port %d > %s:%d" % (self.lport, remote[0], remote[1]))

    def pop(self):
        head, sep, rest = self.buf.partition(b"\r\n\r\n")
        if not sep:
            return None
        m = re.search(rb"(?im)^(?:content-length|l)\s*:\s*(\d+)", head)
        n = int(m.group(1)) if m else 0
        if len(rest) < n:
            return None
        head = head.lstrip(b"\r\n")
        raw, self.buf = head + sep + rest[:n], rest[n:]
        return Message(raw)

    def closed(self):
        if not select.select([self.s], [], [], 0)[0]:
            return False
        try:
            return self.s.recv(1, socket.MSG_PEEK) == b""
        except OSError:
            return True

    def answer(self, cseq):
        end = time.time() + WAIT
        while True:
            m = self.pop()
            if m:
                m.show()
                if m.code >= 200 and m.all("CSeq") == ["%d REGISTER" % cseq]:
                    return m
                continue
            left = end - time.time()
            if left <= 0:
                raise NoAnswer("no SIP answer in %d s" % WAIT)
            self.s.settimeout(left)
            try:
                data = self.s.recv(65535)
            except socket.timeout:
                continue
            except OSError as e:
                raise NoAnswer("connection lost: %s" % e.strerror)
            if not data:
                raise NoAnswer("connection closed by the P-CSCF")
            self.buf += data.lstrip(b"\r\n") if not self.buf else data


def digest(ch, res, cnonce, nc):
    md5 = lambda b: hashlib.md5(b).hexdigest()
    ha1 = md5(("%s:%s:" % (IMPI, ch["realm"])).encode() + res)     # AKAv1: RES in binary
    ha2 = md5(("REGISTER:" + URI).encode())
    if "auth" in ch.get("qop", "").split(","):
        return md5(("%s:%s:%08x:%s:auth:%s" % (ha1, ch["nonce"], nc, cnonce, ha2)).encode())
    return md5(("%s:%s:%s" % (ha1, ch["nonce"], ha2)).encode())


class Registration:
    def __init__(self, pcscf):
        self.pcscf = pcscf
        self.callid = "%s@%s" % (uuid.uuid4().hex, IP)
        self.tag, self.cseq = "%08x" % random.getrandbits(32), 0
        self.port_us = random.randrange(20000, 30000)
        self.sas, self.verify = [], None
        self.challenge = self.res = None
        self.nc = 0
        self.registered = False
        self.new_client()
        self.listen = []
        for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):     # the P-CSCF calls us here
            s = socket.socket(socket.AF_INET, kind)
            s.bind((IP, self.port_us))
            if kind == socket.SOCK_STREAM:
                s.listen()
            self.listen.append(s)

    def new_client(self):
        self.spi_c, self.spi_s = random.sample(range(0x10000, 2 ** 31), 2)
        self.port_c = random.randrange(30000, 40000)

    def request(self, conn, expires, auth, protected):
        self.cseq += 1
        port = self.port_us if protected else conn.lport
        offer = ",".join("ipsec-3gpp;prot=esp;mod=trans;alg=hmac-sha-1-96;ealg=%s;spi-c=%d;spi-s=%d;"
                         "port-c=%d;port-s=%d" % (e, self.spi_c, self.spi_s, self.port_c, self.port_us)
                         for e in ("aes-cbc", "null"))
        lines = [
            "REGISTER %s SIP/2.0" % URI,
            "Via: SIP/2.0/TCP %s:%d;branch=z9hG4bK%s%s"
            % (IP, port, uuid.uuid4().hex[:16], "" if protected else ";rport"),
            "Max-Forwards: 70",
            "From: <sip:%s>;tag=%s" % (IMPI, self.tag),
            "To: <sip:%s>" % IMPI,
            "Call-ID: " + self.callid,
            "CSeq: %d REGISTER" % self.cseq,
            "Contact: <sip:%s@%s:%d;transport=tcp>;audio;+g.3gpp.icsi-ref=\"urn%%3Aurn-7%%3A3gpp-service.ims.icsi.mmtel\""
            ";+sip.instance=\"<%s>\";expires=%d" % (IMSI, IP, self.port_us, INSTANCE, expires),
            "Expires: %d" % expires,
            "Supported: path,gruu,sec-agree",
            "Require: sec-agree",
            "Proxy-Require: sec-agree",
            "Security-Client: " + offer,
        ]
        if self.verify:
            lines.append("Security-Verify: " + self.verify)
        lines += [
            "Allow: INVITE,ACK,CANCEL,BYE,UPDATE,PRACK,MESSAGE,OPTIONS,NOTIFY,REFER,INFO",
            "Authorization: Digest username=\"%s\",%s" % (IMPI, auth),
            "P-Access-Network-Info: IEEE-802.11;i-wlan-node-id=ffffffffffff",
            "User-Agent: felix-vowifi/0.3",
            "Content-Length: 0", "", ""]
        raw = "\r\n".join(lines).encode()
        conn.s.sendall(raw)
        print("-> REGISTER CSeq %d, expires %d, %s, %d bytes"
              % (self.cseq, expires, "PROTECTED" if protected else "unprotected", len(raw)))
        return conn.answer(self.cseq)

    def auth(self, auts=None):
        ch = self.challenge
        self.nc += 1
        cnonce = uuid.uuid4().hex[:16]
        a = 'realm="%s",uri="%s",nonce="%s",response="%s",algorithm=%s' % (
            ch["realm"], URI, ch["nonce"], digest(ch, b"" if auts else self.res, cnonce, self.nc),
            ch.get("algorithm", "AKAv1-MD5"))
        if "auth" in ch.get("qop", "").split(","):
            a += ',qop=auth,nc=%08x,cnonce="%s"' % (self.nc, cnonce)
        if ch.get("opaque"):
            a += ',opaque="%s"' % ch["opaque"]
        if auts:
            a += ',auts="%s"' % base64.b64encode(auts).decode()
        return a

    def solve(self, m):
        """Takes a 401: SIM answer and new SAs. Returns AUTS on a sync failure."""
        ch = params(" ".join(h for h in m.all("WWW-Authenticate") if "akav1-md5" in h.lower()))
        if "nonce" not in ch:
            raise Failed("no AKAv1-MD5 challenge in the 401")
        self.challenge, self.nc = ch, 0
        nonce = base64.b64decode(ch["nonce"] + "=" * (-len(ch["nonce"]) % 4))
        if len(nonce) < 32:
            raise Failed("the nonce is too short for RAND + AUTN")
        aka = sim_aka(nonce[:16], nonce[16:32])
        if "AUTS" in aka:
            return aka["AUTS"]
        self.res = aka["RES"]
        offers = [o.strip() for h in m.all("Security-Server") for o in h.split(",")]
        offers = [o for o in offers if o.lower().startswith("ipsec-3gpp")]
        if not offers:
            raise Failed("no Security-Server in the 401")
        self.verify = ", ".join(offers)
        srv = max((params(o) for o in offers), key=lambda o: float(o.get("q", 1)))
        alg, ealg = srv.get("alg"), srv.get("ealg", "null")
        if alg not in ("hmac-sha-1-96", "hmac-md5-96") or ealg not in ("null", "aes-cbc"):
            raise Failed("P-CSCF chose alg=%s ealg=%s, not supported" % (alg, ealg))
        ik = aka["IK"] + (b"\0" * 4 if alg == "hmac-sha-1-96" else b"")    # TS 33.203 annex I
        common = {"remote": self.pcscf, "alg": alg, "ealg": ealg,
                  "ik": ik.hex(), "ck": aka["CK"].hex()}
        pc, ps = int(srv["port-c"]), int(srv["port-s"])
        self.port_ps = ps
        self.sas += [dict(common, dir=d, spi=int(spi), lport=lp, rport=rp) for d, spi, lp, rp in (
            ("out", srv["spi-s"], self.port_c, ps), ("in", self.spi_c, self.port_c, ps),
            ("out", srv["spi-c"], self.port_us, pc), ("in", self.spi_s, self.port_us, pc))]
        fd = os.open(SA_FILE + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.sas, f)
        os.rename(SA_FILE + ".tmp", SA_FILE)
        print("IPsec with %s: %s, %s, ports %d/%d <> %d/%d"
              % (self.pcscf, alg, ealg, self.port_c, self.port_us, pc, ps))
        return None

    def register(self):
        print("=== REGISTER on %s" % self.pcscf)
        plain = Conn((self.pcscf, 5060))
        empty = 'realm="%s",uri="%s",nonce="",response=""' % (DOMAIN, URI)
        m = self.request(plain, 600000, empty, False)
        for _ in range(2):
            if m.code != 401:
                raise Failed("first REGISTER: %s" % m.first)
            auts = self.solve(m)
            if not auts:
                break
            m = self.request(plain, 600000, self.auth(auts), False)
        else:
            raise Failed("SIM out of sync twice")
        self.conn = Conn((self.pcscf, self.port_ps), self.port_c)
        self.registered = None               # unknown until the answer arrives
        m = self.request(self.conn, 600000, self.auth(), True)
        plain.s.close()
        if m.code != 200:
            self.registered = False
            raise Failed("protected REGISTER: %s" % m.first)
        self.registered, self.expires = True, self.granted(m)
        # our public identity and the way out, for calls we make
        ids = [u for h in m.all("P-Associated-URI") for u in re.findall(r"<([^>]+)>", h)]
        self.identity = next((u for u in ids if u.startswith("sip:")), ids[0] if ids else "sip:" + IMPI)
        self.routes = [h.strip() for v in m.all("Service-Route") for h in re.findall(r"<[^>]+>", v)]
        if not any(self.pcscf in h for h in self.routes[:1]):
            self.routes.insert(0, "<sip:%s:%d;transport=tcp;lr>" % (self.pcscf, self.port_ps))

    def reconnect(self):
        """The P-CSCF may have closed the idle connection: open it again."""
        if self.conn.closed():
            print("the P-CSCF had closed the connection, opening it again")
            port = self.conn.lport
            # no TIME_WAIT: the same port pair is needed again
            self.conn.s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            self.conn.s.close()
            self.conn = Conn((self.pcscf, self.port_ps), port)

    def granted(self, m):
        """Seconds MEO gives this registration, from our Contact in the 200."""
        for h in m.all("Contact"):
            if ":%d" % self.port_us in h.split(">")[0]:
                x = re.search(r"expires=(\d+)", h)
                if x:
                    return int(x.group(1))
        return int((m.all("Expires") or ["3600"])[0])

    def refresh(self):
        """REGISTER again before it ends. MEO may ask the SIM again: then there
        are new SAs, and the ones before the previous are dropped."""
        self.reconnect()
        self.new_client()
        m = self.request(self.conn, 600000, self.auth(), True)
        asked = m.code == 401
        if asked:
            auts = self.solve(m)
            if auts:
                raise Failed("SIM out of sync")
            old = self.conn
            self.conn = Conn((self.pcscf, self.port_ps), self.port_c)
            m = self.request(self.conn, 600000, self.auth(), True)
            old.s.close()
            self.sas = self.sas[-8:]
        if m.code != 200:
            self.registered = m.code not in (403, 404)
            raise Failed("refresh: %s" % m.first)
        self.expires = self.granted(m)
        return asked

    def deregister(self):
        print("=== DE-REGISTER")
        self.reconnect()
        self.new_client()
        m = self.request(self.conn, 0, self.auth(), True)
        if m.code == 401:
            if self.solve(m):
                raise Failed("SIM out of sync")
            self.conn = Conn((self.pcscf, self.port_ps), self.port_c)
            m = self.request(self.conn, 0, self.auth(), True)
        if m.code != 200:
            raise Failed("de-REGISTER: %s" % m.first)
        self.registered = False


def run(while_registered):
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(1))
    for p in PCSCFS:
        r = Registration(p)
        try:
            r.register()
            print("SUMMARY %s REGISTERED OVER WI-FI (200 OK)" % p)
            try:
                while_registered(r)
            except (Failed, OSError) as e:
                print("SUMMARY problem while registered: %s" % e)
            return
        except NoAnswer as e:
            print("SUMMARY %s FAILED: %s" % (p, e))
            if r.registered is None:
                print("not trying the other P-CSCF: this one may have registered us")
                return
        except Failed as e:
            print("SUMMARY %s FAILED: %s" % (p, e))
            return                            # MEO answered: do not insist
        finally:
            if r.registered or (r.registered is None and hasattr(r, "conn")):
                signal.signal(signal.SIGINT, signal.SIG_IGN)
                try:
                    r.deregister()
                    print("SUMMARY %s DE-REGISTERED (200 OK)" % p)
                except (Failed, OSError) as e:
                    print("SUMMARY %s de-register FAILED: %s" % (p, e))
            for s in r.listen:
                s.close()
