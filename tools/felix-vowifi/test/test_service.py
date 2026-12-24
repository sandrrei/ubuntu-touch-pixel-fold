#!/usr/bin/env python3
# felix-vowifid with its real worker; the tunnel, "ip" and the operator are stand-ins.
import signal
from test_worker import *
import socket as so
R = T + "/run"; os.mkdir(R); SOCK = R + "/s"; GOOD = "192.0.2.1 via 10.0.0.1 dev wlan0 src 10.0.0.5 uid 0\n"
def put(n, t=""): open(R + "/" + n, "w").write(t)
class Svc:
    def __init__(self):
        for n in os.listdir(R): os.path.isdir(R + "/" + n) or os.unlink(R + "/" + n)
        put("route", GOOD); self.log = open(T + "/log", "wb")
        e = dict(os.environ, FELIX_SOCKET=SOCK, FELIX_RUN=R, FELIX_TUNNEL=H + "/fake_tunnel.py", FELIX_WORKER=H + "/start_worker.py", FELIX_ROUTE_POLL="0.5", FELIX_SETTLE="1",
                 FELIX_IMSI="268060000000001", FELIX_IMEI="350000000000001", FAKE_PULSE=PULSE, FELIX_AUDIO_USER=__import__("pwd").getpwuid(os.getuid()).pw_name, PATH=H + "/bin:" + os.environ["PATH"], PYTHONUNBUFFERED="1")
        self.p = subprocess.Popen([sys.executable, os.path.dirname(H) + "/felix-vowifid"], env=e, stdout=self.log, stderr=self.log)
        while not os.path.exists(SOCK): time.sleep(0.05)
        time.sleep(0.1)
    def client(self):
        c = Client.__new__(Client); c.s = so.socket(so.AF_UNIX); c.s.connect(SOCK); c.r, c.ev, c.serial = proto.Reader(), [], 0; return c
    def clean(self, t=12):
        end = time.monotonic() + t
        while time.monotonic() < end:
            if "cleaned up" in open(T + "/log").read() and not os.path.exists(R + "/netns"): return True
            time.sleep(0.1)
        return False
    def end(self):
        self.p.send_signal(signal.SIGTERM); rc = self.p.wait(20); assert rc == 0, rc; assert not os.path.exists(SOCK)
        assert subprocess.run(["pgrep", "-f", H + "/(start_worker|fake_tunnel).py"], stdout=subprocess.DEVNULL).returncode, "processes left"
def s_normal():
    op = Pcscf(); v = Svc(); c = v.client(); assert c.send(100, proto.dial("910000033")) == 1
    assert c.send(137, b"\1\1") == 0; c.registered(); x = v.client(); assert x.s.recv(10) == b"", "second client"
    r = Rtp(); invite(op, "s", r.port); p = c.ind(3010); op.wait("^SIP/2.0 180"); assert c.send(101) == 0; m, _ = op.wait("^SIP/2.0 200"); indialog(op, "ACK", "s", to="<x>"); c.state(0); time.sleep(1.5); assert r.loud > 20
    assert c.send(102, bytes([p[2], 1, 0])) == 0; c.state(6); op.wait("^BYE"); assert c.send(137) == 0; c.registered()
    assert c.send(138) == 0; c.registered(False); assert v.clean() and op.regs[-1] == 0; assert "politely" in open(T + "/log").read()
    assert c.send(137) == 0; c.registered(); assert c.send(138) == 0; assert not os.path.exists(R + '/netns'); c.registered(False); assert c.send(137) == 0; c.registered(); c.s.sendall(proto.pack(1, 138, b'', 99)); c.s.close(); c = v.client(); assert c.send(137) == 0; c.registered(True, 20); v.end(); assert op.regs[-1] == 0; op.close()
def s_wifi_lost():
    op = Pcscf(); v = Svc(); c = v.client(); c.send(137); c.registered(); put("route", ""); time.sleep(0.7); put("route", GOOD); time.sleep(1.5); assert not c.ev and not select.select([c.s], [], [], 0)[0], "short gap"
    r = Rtp(); invite(op, "w", r.port); c.ind(3010); op.wait("^SIP/2.0 180"); c.send(101); op.wait("^SIP/2.0 200"); indialog(op, "ACK", "w", to="<x>"); c.state(0)
    t = time.monotonic(); put("route", GOOD.replace("wlan0", "rmnet1")); c.state(6); c.registered(False); assert time.monotonic() - t < 4; assert v.clean(); v.end(); op.close()
def s_no_wifi():
    v = Svc(); put("route", GOOD.replace("wlan0", "rmnet1")); c = v.client(); assert c.send(137) == 0; c.registered(False); put("route", GOOD); put("refuse"); c.send(137); c.registered(False); v.end()
def s_vpn():
    op = Pcscf(); v = Svc(); put("vpn"); put("rule"); c = v.client(); c.send(137); c.registered(); assert os.path.exists(R + "/rule"); time.sleep(2); c.send(138); c.registered(False); assert v.clean() and not os.path.exists(R + "/rule"); v.end(); op.close()
def s_stop_early():
    v = Svc(); put("slow"); c = v.client(); c.send(137); time.sleep(1); t = time.monotonic(); c.send(138); c.registered(False, 14); v.end()
def s_crash():
    op = Pcscf(); v = Svc(); c = v.client(); c.send(137); c.registered(); r = Rtp(); invite(op, "k", r.port); c.ind(3010); op.wait("^SIP/2.0 180"); c.send(101); op.wait("^SIP/2.0 200"); indialog(op, "ACK", "k", to="<x>"); c.state(0); time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-f", H + "/start_worker.py"]); assert c.state(6) == 38; c.registered(False); assert v.clean(); assert profile() == "default", profile(); assert subprocess.run(["pgrep", "-f", H + "/bin/pa(rec|cat)"], stdout=subprocess.DEVNULL).returncode, "sound programs left"; v.end(); op.close()
def s_client_gone():
    op = Pcscf(); v = Svc(); c = v.client(); c.send(137); c.registered(); c.s.close(); assert v.clean(); assert op.regs[-1] == 0; c = v.client(); c.s.sendall(b"rubbish" * 10); assert c.s.recv(10) == b""; c = v.client(); assert c.send(138) == 0; c.registered(False); v.end(); op.close()
def s_cli():
    op = Pcscf(); v = Svc(); r = Rtp()
    p = subprocess.Popen([sys.executable, os.path.dirname(H) + "/vowifi-cli.py", "--no-lte"], env=dict(os.environ, FELIX_SOCKET=SOCK), stdin=subprocess.PIPE, stdout=subprocess.PIPE, universal_newlines=True, bufsize=1)
    say = lambda t: (p.stdin.write(t + "\n"), p.stdin.flush())
    def see(t):
        got = ""
        while t not in got:
            got = p.stdout.readline(); assert got, "client ended before " + t
    see("REGISTERED"); say("d 112"); see("REFUSED"); say("d 910 000 033"); m, s = op.wait("^INVITE"); reply(m, s, "180 Ringing"); see("other side"); reply(m, s, "200 OK", sdp(r.port)); op.wait("^ACK"); see("ACTIVE"); say("5"); time.sleep(0.5); assert len(r.events) == 11
    see("received"); say("h"); see("ended (cause 16)"); b, s = op.wait("^BYE"); reply(b, s, "200 OK"); invite(op, "z", r.port); see("INCOMING CALL from +351910000033"); op.wait("^SIP/2.0 180"); say("r"); op.wait("^SIP/2.0 486"); see("ended"); say("q"); see("not registered"); assert p.wait(5) == 0; v.end(); op.close()
def s_idle():
    os.environ.update(FELIX_FLAG=R + "/flag", FELIX_IDLE="1"); op = Pcscf(); v = Svc(); os.mkdir(R + "/felix") if not os.path.isdir(R + "/felix") else None; st = lambda: open(R + "/felix/vowifi-state").read().strip()
    put("flag"); c = v.client(); c.send(137); c.registered(); assert st() == "registered"; time.sleep(1.5); c.send(138); c.registered(False); time.sleep(0.2); assert st() == "off"; c.s.close(); time.sleep(2.5); assert v.p.poll() is None; os.unlink(R + "/flag"); assert v.p.wait(3) == 0; assert not os.path.exists(SOCK); op.close(); del os.environ["FELIX_FLAG"]
def s_ready():
    os.path.isdir(R + "/felix") or os.mkdir(R + "/felix"); f = R + "/felix/vowifi-ready"; open(f, "w").close(); is_ = lambda want, sec: any([os.path.exists(f) == want or time.sleep(0.1) for _ in range(int(sec * 10))])
    op = Pcscf(); v = Svc(); assert is_(True, 2); put("route", ""); assert is_(False, 2); put("route", GOOD); put("nodns"); time.sleep(1.5); assert not os.path.exists(f); os.unlink(R + "/nodns"); assert is_(True, 5)
    c = v.client(); c.send(137); c.registered(); put("route", GOOD.replace("wlan0", "rmnet1")); c.registered(False); assert not os.path.exists(f); time.sleep(1.5); assert not os.path.exists(f); put("route", GOOD); assert is_(True, 3); assert not os.path.exists(R + "/rule"); v.end(); assert not os.path.exists(f); op.close()
if __name__ == "__main__": run("s_", globals())
