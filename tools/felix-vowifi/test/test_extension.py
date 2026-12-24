#!/usr/bin/env python3
# oFono extension 0.8 (tools/ofono-ext-shannon, program drive_wifi) + the real
# service + a stand-in operator:  DRIVE_WIFI=/path/drive_wifi python3 test_extension.py
from test_service import *
def x_all():
    os.path.isdir(R + "/felix") or os.mkdir(R + "/felix"); op = Pcscf(); v = Svc(); r = Rtp(); flag = R + "/felix/vowifi"
    p = subprocess.Popen([os.environ["DRIVE_WIFI"], flag, SOCK, R + "/felix/vowifi-ready"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, universal_newlines=True, bufsize=1, env=dict(os.environ, ASAN_OPTIONS="detect_leaks=0"))
    import queue; q = queue.Queue()
    threading.Thread(target=lambda: ([q.put(l) for l in p.stdout], q.put("")), daemon=True).start()
    say = lambda t: (p.stdin.write(t + "\n"), p.stdin.flush())
    def see(t, sec=15):
        got, end, seen = "", time.monotonic() + sec, []
        while t not in got:
            try: got = q.get(timeout=max(0.01, end - time.monotonic()))
            except queue.Empty: raise AssertionError("no '%s', saw %s" % (t, seen))
            seen.append(got.strip()); assert got, ("ended", t, seen)
    ON = "log shannon: IMS registration over Wi-Fi state 2"
    see("log shannon: IMS registration state 2"); open(flag, "w").close(); see(ON)
    say("d 910000033"); m, s = op.wait("^INVITE tel:\\+351910000033"); see("result 0"); reply(m, s, "180 Ringing"); reply(m, s, "200 OK", sdp(r.port)); op.wait("^ACK"); see("call 5 state 0 out 910000033"); time.sleep(1.5); assert r.loud > 20
    say("t 5"); see("result 0"); time.sleep(0.4); assert len(r.events) == 11; say("h 5"); b, s = op.wait("^BYE"); reply(b, s, "200 OK"); see("end 5")
    invite(op, "e", r.port); see("call 6 state 4 in +351910000033"); op.wait("^SIP/2.0 180"); say("a"); m, _ = op.wait("^SIP/2.0 200"); indialog(op, "ACK", "e", to="<x>"); see("call 6 state 0"); indialog(op, "BYE", "e", 2, to="<x>"); see("end 6")
    say("d 112"); see("no")
    os.unlink(flag); see("leaving Wi-Fi"); see("log shannon: IMS registration state 2"); assert op.regs[-1] == 0 and not os.path.exists(R + "/netns")
    open(flag, "w").close(); see(ON); put("route", ""); see("lost"); see("log shannon: IMS registration state 2"); time.sleep(4); put("route", GOOD); t0 = time.monotonic(); see(ON, 20); print("        back over Wi-Fi after %.1f s" % (time.monotonic() - t0))
    say("q"); assert p.wait(5) == 0; assert v.clean(); v.end(); op.close()
if __name__ == "__main__": run("x_", globals())
