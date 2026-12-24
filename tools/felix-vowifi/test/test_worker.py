#!/usr/bin/env python3
# The worker against a stand-in operator (P-CSCF and media gateway on 127.0.0.2).
import base64, os, re, select, socket, struct, subprocess, sys, tempfile, threading, time
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(H))
import proto
P, U = "127.0.0.2", "127.0.0.1"
T = tempfile.mkdtemp(); PULSE = T + "/pulse"

def hdr(m, n): return re.findall(r"(?mi)^%s: *(.*?)\r?$" % n, m)
class Pcscf:
    """Messages from the phone arrive in self.got; REGISTER is answered here."""
    def __init__(self, expires=3600, mute=False, reject=None, rechallenge=False):
        self.got, self.cv, self.expires, self.regs = [], threading.Condition(), expires, []
        self.mute, self.reject, self.hold, self.rechallenge = mute, reject, 0, rechallenge
        self.l1, self.l2 = self.listen(5060), self.listen(0)
        self.ps, self.main, self.down = self.l2.getsockname()[1], None, None
    def listen(self, port):
        s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind((P, port)); s.listen()
        threading.Thread(target=self.accept, args=(s,), daemon=True).start(); return s
    def accept(self, l):
        while True:
            try: c, _ = l.accept()
            except OSError: return
            if l is not getattr(self, "l1", None) and l.getsockname()[1] != 5060: self.main = c
            threading.Thread(target=self.read, args=(c,), daemon=True).start()
    def read(self, c):
        buf = b""
        while True:
            try: d = c.recv(65536)
            except OSError: return
            if not d: return
            buf += d
            while b"\r\n\r\n" in buf:
                h, _, rest = buf.partition(b"\r\n\r\n"); n = int(re.search(rb"(?i)content-length: *(\d+)", h).group(1))
                if len(rest) < n: break
                m = (h + b"\r\n\r\n" + rest[:n]).decode(); buf = rest[n:]
                if m.startswith("REGISTER"): self.register(m, c)
                else:
                    with self.cv: self.got.append((time.monotonic(), m, c)); self.cv.notify_all()
    def register(self, m, c):
        exp = int(hdr(m, "Expires")[0]); self.regs.append(exp); prot = "Security-Verify" in m
        same = "".join("%s: %s\r\n" % (h, v) for h in ("Via", "From", "To", "Call-ID", "CSeq") for v in hdr(m, h))
        if self.reject and prot: c.sendall(("SIP/2.0 %s\r\n%sContent-Length: 0\r\n\r\n" % (self.reject, same)).encode()); return
        port = re.search(r"port-s=(\d+)", m).group(1); self.us = int(port)
        if not prot or (self.rechallenge and len(self.regs) == 3):
            nonce = base64.b64encode(os.urandom(32)).decode()
            c.sendall(("SIP/2.0 401 Unauthorized\r\n%sWWW-Authenticate: Digest realm=\"x\",nonce=\"%s\",algorithm=AKAv1-MD5,qop=\"auth\"\r\n"
              "Security-Server: ipsec-3gpp;q=0.5;alg=hmac-sha-1-96;ealg=aes-cbc;spi-c=11;spi-s=12;port-c=5063;port-s=%d\r\nContent-Length: 0\r\n\r\n" % (same, nonce, self.ps)).encode()); return
        if exp and len(self.regs) > 2: time.sleep(self.hold)
        c.sendall(("SIP/2.0 200 OK\r\n%sContact: <sip:x@%s:%s;transport=tcp>;expires=%d\r\nP-Associated-URI: <sip:+351910000000@x>\r\nContent-Length: 0\r\n\r\n" % (same, U, port, self.expires)).encode())
    def wait(self, what, t=6):
        end = time.monotonic() + t
        with self.cv:
            while True:
                for i, (at, m, c) in enumerate(self.got):
                    if re.search(what, m): del self.got[i]; return m, c
                if not self.cv.wait(max(0.001, end - time.monotonic())) and time.monotonic() > end:
                    raise AssertionError("no %r from the phone; has %s" % (what, [x[1].split("\r\n")[0] for x in self.got]))
    def close(self):
        for s in (self.l1, self.l2, self.main, self.down):
            if s:
                try: s.shutdown(2)
                except OSError: pass
                s.close()

class Client:
    def __init__(self, op, **env):
        a, b = socket.socketpair(); self.s, self.r, self.ev, self.serial = a, proto.Reader(), [], 0
        self.t0 = time.monotonic(); self.log = open(T + "/log", "ab")
        for x in ("", ".log", ".played"):
            if os.path.exists(PULSE + x): os.unlink(PULSE + x)
        e = dict(os.environ, IMS_IP=U, PCSCF=P, FELIX_IMSI="268060000000001", FELIX_IMEI="350000000000001", FELIX_CTL=str(b.fileno()),
                 FELIX_AUDIO_CHOICE=T + "/choice", FAKE_PULSE=PULSE, FELIX_AUDIO_USER=__import__("pwd").getpwuid(os.getuid()).pw_name,
                 PATH=H + "/bin:" + os.environ["PATH"], PYTHONUNBUFFERED="1", **env)
        self.p = subprocess.Popen([sys.executable, H + "/start_worker.py"], env=e, pass_fds=[b.fileno()], stdout=self.log, stderr=self.log); b.close()
    def send(self, msg, payload=b""):
        self.serial += 1; self.s.sendall(proto.pack(proto.REQUEST, msg, payload, self.serial)); n = self.serial
        return self.wait(lambda e: e[0] == 2 and e[1] == n, "answer to %d" % msg)[3]
    def wait(self, f, what, t=8):
        end = time.monotonic() + t
        while True:
            for i, e in enumerate(self.ev):
                if f(e): del self.ev[i]; return e
            left = end - time.monotonic()
            if left <= 0 or not select.select([self.s], [], [], left)[0]: raise AssertionError("no %s; has %s" % (what, [x[:3] for x in self.ev]))
            d = self.s.recv(65536)
            if not d: raise AssertionError("worker ended waiting for " + what)
            self.ev += self.r.feed(d)
    def ind(self, msg, t=8): return self.wait(lambda e: e[0] == 3 and e[2] == msg, "indication %d" % msg, t)[4]
    def state(self, st, t=8):
        p = self.wait(lambda e: e[0] == 3 and e[2] == 3011 and e[4][3] == st, "call state %d" % st, t)[4]; return p[7]
    def registered(self, on=True, t=15):
        p = self.ind(3012, t); assert (p[0] == 2) == on, p; return p[6]
    def end(self):
        self.send(138); self.registered(False); return self.p.wait(10)

class Rtp(threading.Thread):
    """Media gateway: counts, and echoes what it gets."""
    def __init__(self):
        super().__init__(daemon=True); self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); self.s.bind((P, 0)); self.port = self.s.getsockname()[1]
        self.n, self.loud, self.events, self.at, self.seqs = 0, 0, [], [], []; self.start()
    def run(self):
        while True:
            try: d, a = self.s.recvfrom(4096)
            except OSError: return
            pt = d[1] & 127; self.n += 1; self.at.append(time.monotonic()); self.seqs.append(struct.unpack("!H", d[2:4])[0])
            if pt == 101: self.events.append((d[12], d[13] >> 7, struct.unpack("!H", d[14:16])[0], struct.unpack("!I", d[4:8])[0])); continue
            if len(set(d[12:])) > 4: self.loud += 1
            try: self.s.sendto(d, a)
            except OSError: return
def sdp(port, pts="8 0 101"): return "v=0\r\no=- 1 1 IN IP4 %s\r\ns=-\r\nc=IN IP4 %s\r\nt=0 0\r\nm=audio %d RTP/AVP %s\r\na=rtpmap:8 PCMA/8000\r\na=rtpmap:101 telephone-event/8000\r\na=sendrecv\r\n" % (P, P, port, pts)
def invite(op, cid, port, who="+351910000033", extra="", body=None):
    if not op.down: op.down = socket.create_connection((U, op.us)); threading.Thread(target=op.read, args=(op.down,), daemon=True).start()
    b = sdp(port) if body is None else body
    op.down.sendall(("INVITE sip:x@%s SIP/2.0\r\nVia: SIP/2.0/TCP %s;branch=z9hG4bK%s\r\nFrom: <sip:%s@x>;tag=a\r\nTo: <tel:+351910000000>\r\nCall-ID: %s\r\nCSeq: 1 INVITE\r\n"
      "Contact: <sip:gw@%s>\r\nP-Asserted-Identity: <sip:%s;phone-context=x@x;user=phone>\r\n%sContent-Type: application/sdp\r\nContent-Length: %d\r\n\r\n%s" % (U, P, cid, who, cid, P, who, extra, len(b), b)).encode())
def indialog(op, meth, cid, seq=1, to="", extra="", body=""):
    op.down.sendall(("%s sip:x@%s SIP/2.0\r\nVia: SIP/2.0/TCP %s;branch=z9hG4bK%s%s%d\r\nFrom: <sip:x@x>;tag=a\r\nTo: %s\r\nCall-ID: %s\r\nCSeq: %d %s\r\n%sContent-Length: %d\r\n\r\n%s" % (meth, U, P, cid, meth, seq, to, cid, seq, meth, extra, len(body), body)).encode())
def reply(m, c, code, body="", extra="", tag="b"):
    to = hdr(m, "To")[0]; to += "" if ";tag" in to else ";tag=" + tag
    c.sendall(("SIP/2.0 %s\r\n%sTo: %s\r\nContact: <sip:gw@%s>\r\n%sContent-Length: %d\r\n\r\n%s" % (code, "".join("%s: %s\r\n" % (h, v) for h in ("Via", "From", "Call-ID", "CSeq") for v in hdr(m, h)), to, P, extra, len(body), body)).encode())
def pulse(): return open(PULSE + ".log").read().splitlines()
def setprofile(name, port): subprocess.run([H + "/bin/pactl", "set-card-profile", "c", name], env=dict(os.environ, FAKE_PULSE=PULSE)); subprocess.run([H + "/bin/pactl", "set-sink-port", "s", port], env=dict(os.environ, FAKE_PULSE=PULSE))
def profile(): import json; return json.load(open(PULSE))["card"]

def t_incoming():
    op = Pcscf(); c = Client(op); c.registered(); r = Rtp()
    invite(op, "in1", r.port); p = c.ind(3010); n = struct.unpack_from("<H", p, 3)[0]; assert p[5:5+n] == b"+351910000033", p
    op.wait("^SIP/2.0 180"); time.sleep(1.2); assert not [1 for x in op.got if x[1].startswith("SIP/2.0 200")], "answered by itself"
    setprofile("voicecall", "output-earpiece")                 # what telephony-service does
    assert c.send(101) == 0; m, _ = op.wait("^SIP/2.0 200"); indialog(op, "ACK", "in1", to=hdr(m, "To")[0]); c.state(0); c.ind(3066)
    time.sleep(3); assert r.loud > 80, ("microphone", r.n, r.loud); assert profile() == "communication"
    assert os.path.getsize(PULSE + ".played") > 16000
    gaps = [b - a for a, b in zip(r.at, r.at[1:])]; assert max(gaps[10:]) < 0.15, max(gaps)
    before = r.loud; setprofile("voicecall", "output-speaker"); time.sleep(2.5); assert r.loud > before + 40 and profile() == "communication"
    c.ind(3051); invite(op, "in2", r.port); m, _ = op.wait("^SIP/2.0 486"); assert "in2" in m
    indialog(op, "UPDATE", "in1", 2, to="<x>", extra="Session-Expires: 1800;refresher=uac\r\n"); op.wait("^SIP/2.0 200")
    indialog(op, "BYE", "in1", 3, to="<x>"); op.wait("(?s)^SIP/2.0 200.*BYE"); assert c.state(6) == 16
    time.sleep(0.5); assert profile() == "default", profile()
    assert c.end() == 0 and op.regs[-1] == 0; op.close()
def t_reject_miss_hidden():
    op = Pcscf(); c = Client(op); c.registered(); r = Rtp()
    invite(op, "a", r.port, extra="Privacy: id\r\n"); p = c.ind(3010); assert p[5:14] == b"anonymous"; op.wait("^SIP/2.0 180")
    assert c.send(102, bytes([p[2], 1, 2])) == 0; op.wait("^SIP/2.0 486"); c.state(6)
    invite(op, "b", r.port); p = c.ind(3010); op.wait("^SIP/2.0 180"); indialog(op, "CANCEL", "b", 1, to="<x>"); op.wait("^SIP/2.0 487"); assert c.state(6) == 16
    invite(op, "c", r.port, body="v=0\r\nm=audio 9 RTP/AVP 104\r\na=rtpmap:104 AMR-WB/16000\r\nc=IN IP4 1.1.1.1\r\n"); op.wait("^SIP/2.0 488"); time.sleep(0.3)
    invite(op, "d", r.port); c.ind(3010); op.wait("^SIP/2.0 180"); assert c.end() == 0; op.wait("^SIP/2.0 480"); op.close()
def t_reliable():
    op = Pcscf(); c = Client(op); c.registered(); r = Rtp()
    invite(op, "r", r.port, extra="Require: 100rel\r\n"); c.ind(3010); m, _ = op.wait("^SIP/2.0 180"); assert c.send(101) == 0
    time.sleep(0.3); assert not [1 for x in op.got if x[1].startswith("SIP/2.0 200")], "200 before PRACK"
    indialog(op, "PRACK", "r", 2, to=hdr(m, "To")[0], extra="RAck: %s 1 INVITE\r\n" % hdr(m, "RSeq")[0])
    op.wait("(?s)^SIP/2.0 200.*INVITE"); indialog(op, "ACK", "r", to="<x>"); c.state(0); assert c.end() == 0; op.wait("^BYE"); op.close()
def t_outgoing():
    op = Pcscf(); c = Client(op); c.registered(); r = Rtp()
    assert c.send(100, proto.dial("112")) == 1 and c.send(100, proto.dial("16200")) == 1
    assert c.send(100, proto.dial("910000033")) == 0; c.state(2); m, s = op.wait("^INVITE"); assert m.startswith("INVITE tel:+351910000033 SIP"), m[:60]
    assert c.send(100, proto.dial("910000034")) == 1
    reply(m, s, "100 Trying"); reply(m, s, "180 Ringing"); c.state(3); assert c.ind(2003) == b"\0"; time.sleep(1.5); assert os.path.getsize(PULSE + ".played") > 4000, "no ringing tone"
    assert r.loud == 0; reply(m, s, "200 OK", sdp(r.port)); op.wait("^ACK"); c.state(0); time.sleep(2); assert r.loud > 50, (r.n, r.loud)
    for k in "5#": assert c.send(107, bytes([0, 0, ord(k)])) == 0
    time.sleep(1.2); ev = r.events; assert [e[0] for e in ev] == [5] * 11 + [11] * 11, [e[0] for e in ev]; assert [e[1] for e in ev[:11]] == [0] * 8 + [1] * 3 and ev[10][2] == 1280 and len({e[3] for e in ev[:11]}) == 1
    assert all((b - a) & 0xffff == 1 for a, b in zip(r.seqs, r.seqs[1:])), "sequence numbers"
    s.sendall(("INVITE sip:x SIP/2.0\r\nVia: v\r\nFrom: <y>;tag=b\r\nTo: <x>;tag=z\r\nCall-ID: %s\r\nCSeq: 9 INVITE\r\nContent-Type: application/sdp\r\nContent-Length: %d\r\n\r\n%s" % (hdr(m, "Call-ID")[0], len(sdp(r.port)), sdp(r.port))).encode()); op.wait("(?s)^SIP/2.0 200.*CSeq: 9")
    assert c.send(102, bytes([0, 1, 0])) == 0; assert c.state(6, 2) == 16; b, s = op.wait("^BYE"); reply(b, s, "200 OK")
    for code, want in (("486 Busy", 17), ("603 Decline", 21), ("404 No", 1), ("503 X", 38)):
        assert c.send(100, proto.dial("+34910000033")) == 0, code; m, s = op.wait("^INVITE tel:\\+34"); c.state(2); reply(m, s, code); op.wait("^ACK"); assert c.state(6) == want, code
    assert c.send(100, proto.dial("910000033")) == 0; m, s = op.wait("^INVITE"); c.state(2); reply(m, s, "181 Call Is Being Forwarded"); reply(m, s, "183 Session Progress", sdp(r.port)); time.sleep(0.5); reply(m, s, "500 Server Internal Error"); op.wait("^ACK"); assert c.state(6) == 16, "announcement"
    assert c.send(100, proto.dial("0034910000033")) == 0; m, s = op.wait("^INVITE tel:\\+34"); c.state(2); reply(m, s, "180 R"); c.state(3); i = 1
    assert c.send(102, bytes([2, 1, 0])) == 0; c.state(6, 2); op.wait("^CANCEL"); reply(m, s, "487 X"); op.wait("^ACK")
    assert c.send(100, proto.dial("910000033")) == 0; c.state(2); t = time.monotonic(); assert c.state(6, 12) == 102; assert 7 < time.monotonic() - t < 10
    assert c.end() == 0; op.close()
def t_refresh_in_call():
    op = Pcscf(rechallenge=True); op.hold = 2; c = Client(op, FELIX_FIRST_REFRESH="4"); c.registered(); r = Rtp()
    invite(op, "x", r.port); c.ind(3010); op.wait("^SIP/2.0 180"); c.send(101); m, _ = op.wait("^SIP/2.0 200"); indialog(op, "ACK", "x", to="<x>"); c.state(0)
    time.sleep(5.5); assert len(op.regs) >= 4, op.regs
    late = [b - a for a, b in zip(r.at, r.at[1:])][20:]; assert max(late) < 0.25, max(late); assert r.loud > 200
    indialog(op, "BYE", "x", 3, to="<x>"); c.state(6); assert c.end() == 0; op.close()
def t_refused():
    op = Pcscf(reject="403 Forbidden"); c = Client(op); assert c.registered(False) == 5; assert c.p.wait(10) == 1; op.close()
def t_lost():
    op = Pcscf(); c = Client(op); c.registered(); r = Rtp(); invite(op, "l", r.port); c.ind(3010); op.wait("^SIP/2.0 180"); c.send(101); op.wait("^SIP/2.0 200"); indialog(op, "ACK", "l", to="<x>"); c.state(0)
    c.s.sendall(proto.pack(proto.REQUEST, proto.NETWORK_GONE)); c.state(6); c.registered(False); assert c.p.wait(10) == 3; assert op.regs[-1] != 0; op.close()
    op = Pcscf(); c = Client(op); c.registered(); op.close(); c.registered(False, 20); assert c.p.wait(15) == 3
def t_client_dies():
    op = Pcscf(); c = Client(op); c.registered(); c.s.close(); assert c.p.wait(10) == 0; assert op.regs[-1] == 0; op.close()

def run(prefix, names):
    bad = 0
    for n, f in [x for x in list(names.items()) if x[0].startswith(prefix) and (len(sys.argv) < 2 or x[0] in sys.argv)]:
        open(T + "/log", "w").close(); t = time.monotonic()
        try: f(); print("ok      %-22s %4.1f s" % (n, time.monotonic() - t), flush=True)
        except (AssertionError, OSError, subprocess.TimeoutExpired) as e:
            bad += 1; print("FAILED  %s: %s (line %d)" % (n, e, sys.exc_info()[2].tb_next.tb_lineno)); print("\n".join("      " + x for x in open(T + "/log").read().splitlines()[-22:]))
            subprocess.run(["pkill", "-f", H + "/(start_worker|fake_tunnel).py|python3 .*felix-vowifid$"]); time.sleep(0.5)
        log = open(T + "/log").read(); assert not re.search(r"91000003|26806000|35000000", log), "private data in the log"
    sys.exit(bad)
if __name__ == "__main__": run("t_", globals())
