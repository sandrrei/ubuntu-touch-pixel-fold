#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Register over Wi-Fi, then make one call (FELIX_DIAL) or
# answer one, and connect it
# to the Fold's microphone and earpiece or speaker (voice.py, G.711).
# Run by run.sh inside netns ims.
import os
import random
import re
import select
import socket
import time
import uuid

import imsreg
import voice
from imsreg import IP, IMSI, INSTANCE, GLib, Message

WAIT_CALL = int(os.environ.get("FELIX_WAIT_CALL", "120"))
MAX_CALL = int(os.environ.get("FELIX_MAX_CALL", "180"))
RING = 2
DIAL = os.environ.get("FELIX_DIAL", "")            # +351..., checked by run.sh
NO_ANSWER = int(os.environ.get("FELIX_NO_ANSWER", "50"))
KNOWN = {"100rel", "precondition", "timer", "sec-agree", "path", "gruu"}
ALLOW = "INVITE,ACK,CANCEL,BYE,UPDATE,PRACK,OPTIONS,NOTIFY,INFO"
ICSI = '+g.3gpp.icsi-ref="urn%3Aurn-7%3A3gpp-service.ims.icsi.mmtel"'


class Stream:
    """A TCP connection opened by the P-CSCF, or our UDP port."""

    def __init__(self, sock, udp=False):
        self.s, self.udp, self.buf, self.peer = sock, udp, b"", None

    def fileno(self):
        return self.s.fileno()

    def read(self):
        """List of messages, or None when the connection is closed."""
        try:
            data, addr = self.s.recvfrom(65535)
        except OSError:
            return None
        if self.udp:
            self.peer = addr
            return [Message(data)] if data.strip() else []
        if not data:
            return None
        self.buf += data
        return pop_all(self)

    def send(self, raw):
        if self.udp:
            self.s.sendto(raw, self.peer)
        else:
            self.s.sendall(raw)


def pop_all(c):
    out = []
    while True:
        c.buf = c.buf.lstrip(b"\r\n")
        m = imsreg.Conn.pop(c)
        if not m:
            return out
        out.append(m)


class MainConn(Stream):
    """Our own connection to the P-CSCF, seen as a stream."""

    def __init__(self, conn):
        super().__init__(conn.s)
        self.buf, conn.buf = conn.buf, b""


# --- SDP -------------------------------------------------------------------
class Offer:
    def __init__(self, sdp):
        self.session, self.medias = [], []
        for ln in sdp.splitlines():
            if ln.startswith("m="):
                self.medias.append([ln])
            elif self.medias:
                self.medias[-1].append(ln)
            else:
                self.session.append(ln)
        self.audio = next((m for m in self.medias if m[0].startswith("m=audio")
                           and m[0].split()[1] != "0"), None)
        if not self.audio:
            raise ValueError("no audio in the offer")
        f = self.audio[0].split()
        self.port, self.proto, pts = int(f[1].split("/")[0]), f[2], f[3:]
        c = [x for x in self.audio + self.session if x.startswith("c=")]
        self.addr = c[0].split()[2].split("/")[0]
        maps = dict(re.findall(r"(?m)^a=rtpmap:(\d+) (\S+)", "\n".join(self.audio)))
        maps.setdefault("8", "PCMA/8000")
        maps.setdefault("0", "PCMU/8000")
        self.fmtp = dict(re.findall(r"(?m)^a=fmtp:(\d+) (.+?)\s*$", "\n".join(self.audio)))
        rank = {"PCMA": 0, "PCMU": 1}
        usable = [p for p in pts if maps.get(p, "").split("/")[0].upper() in rank]
        if not usable or self.proto not in ("RTP/AVP", "RTP/AVPF"):
            raise ValueError("no usable codec (%s %s)" % (self.proto, pts))
        self.pt = min(usable, key=lambda p: rank[maps[p].split("/")[0].upper()])
        self.codec, clock = maps[self.pt], maps[self.pt].split("/")[1]
        self.dtmf = next((p for p in pts if maps.get(p) == "telephone-event/" + clock), None)
        self.maps = maps
        self.curr = [x for x in self.audio if x.startswith("a=curr:qos")]
        self.ready = any(re.match(r"a=curr:qos local (sendrecv|send)", x) for x in self.curr)

    def answer(self, port, precondition):
        out = ["v=0", "o=- %d %d IN IP4 %s" % (random.getrandbits(31), 1, IP), "s=-",
               "c=IN IP4 " + IP, "t=0 0"]
        for m in self.medias:
            f = m[0].split()
            if m is not self.audio:
                out.append("%s 0 %s" % (f[0], " ".join(f[2:])))
                continue
            pts = [self.pt] + ([self.dtmf] if self.dtmf else [])
            out.append("m=audio %d %s %s" % (port, self.proto, " ".join(pts)))
            out += [x for x in m if x.startswith("b=")]
            for p in pts:
                out.append("a=rtpmap:%s %s" % (p, self.maps[p]))
                if p in self.fmtp:
                    out.append("a=fmtp:%s %s" % (p, self.fmtp[p]))
            out += ["a=ptime:20", "a=maxptime:40"]
            if precondition and self.curr:
                out += ["a=curr:qos local sendrecv",
                        "a=curr:qos remote " + ("sendrecv" if self.ready else "none"),
                        "a=des:qos mandatory local sendrecv", "a=des:qos mandatory remote sendrecv"]
                if not self.ready:
                    out.append("a=conf:qos remote sendrecv")
            out.append("a=sendrecv")
        return "\r\n".join(out) + "\r\n"


# --- the call --------------------------------------------------------------
class Call:
    def __init__(self, reg, m, stream):
        self.reg, self.invite, self.stream = reg, m, stream
        self.tag, self.rseq = "%08x" % random.getrandbits(32), random.randrange(1, 9000)
        self.callid = m.all("Call-ID")[0]
        self.require = {t.strip().lower() for h in m.all("Require") for t in h.split(",")}
        self.state, self.sdp_sent, self.after_prack = "new", False, None
        self.resend = self.answer_at = self.offer = None
        self.wait_update = False
        self.voice, self.bye_seq, self.end = voice.Voice(), 0, None
        self.deadline = time.time() + 45       # to be answered and acknowledged

    def reply(self, m, code, reason, extra=(), sdp=None, stream=None):
        lines = ["SIP/2.0 %d %s" % (code, reason)]
        lines += ["Via: " + v for v in m.all("Via")]
        if code > 100:
            lines += ["Record-Route: " + v for v in m.all("Record-Route")]
        to = m.all("To")[0]
        if code > 100 and ";tag=" not in to.split(">")[-1]:
            to += ";tag=" + self.tag
        lines += ["From: " + m.all("From")[0], "To: " + to, "Call-ID: " + m.all("Call-ID")[0],
                  "CSeq: " + m.all("CSeq")[0]]
        if m.method in ("INVITE", "UPDATE") and 100 < code < 300:
            lines += ["Contact: <sip:%s@%s:%d;transport=tcp>;%s;+sip.instance=\"<%s>\""
                      % (IMSI, IP, self.reg.port_us, ICSI, INSTANCE),
                      "Allow: " + ALLOW, "P-Access-Network-Info: IEEE-802.11;i-wlan-node-id=ffffffffffff"]
        lines += list(extra)
        body = (sdp or "").encode()
        if body:
            lines.append("Content-Type: application/sdp")
        lines += ["Content-Length: %d" % len(body), "", ""]
        raw = "\r\n".join(lines).encode() + body
        print("-> %d %s (%s)%s, %d bytes" % (code, reason, m.all("CSeq")[0], " with SDP" if body else "", len(raw)))
        if body:
            for x in sdp.splitlines():
                print("   -> " + x)
        (stream or self.stream).send(raw)
        return raw

    def provisional(self, code, reason, sdp=None):
        reliable = "100rel" in self.require or "precondition" in self.require
        extra = []
        if reliable:
            self.rseq += 1
            extra = ["Require: 100rel" + (", precondition" if sdp and "precondition" in self.require else ""),
                     "RSeq: %d" % self.rseq]
        raw = self.reply(self.invite, code, reason, extra, sdp)
        if reliable:
            self.resend = [time.time() + 0.5, 0.5, raw]
        return reliable

    def begin(self):
        self.reply(self.invite, 100, "Trying")
        unknown = self.require - KNOWN
        if unknown:
            print("SUMMARY call refused: MEO requires %s" % ", ".join(sorted(unknown)))
            self.reply(self.invite, 420, "Bad Extension", ["Unsupported: " + ", ".join(sorted(unknown))])
            self.state = "over"
            return
        if not self.invite.body.strip():
            print("SUMMARY call refused: INVITE without SDP, not supported by this test")
            self.reply(self.invite, 488, "Not Acceptable Here")
            self.state = "over"
            return
        try:
            self.offer = Offer(self.invite.body)
        except (ValueError, IndexError) as e:
            print("SUMMARY call refused: SDP not usable: %s" % e)
            self.reply(self.invite, 488, "Not Acceptable Here")
            self.state = "over"
            return
        self.state = "ringing"
        if "precondition" in self.require:
            self.wait_update = not self.offer.ready
            self.after_prack = self.ring
            self.sdp_sent = True
            self.provisional(183, "Session Progress", self.offer.answer(self.voice.port, True))
        else:
            self.ring()

    def ring(self):
        self.after_prack = None
        if self.wait_update:
            print("waiting for the caller's side to be ready (UPDATE)")
            return
        if self.provisional(180, "Ringing"):
            self.after_prack = self.schedule
        else:
            self.schedule()

    def schedule(self):
        self.after_prack, self.answer_at = None, time.time() + RING

    def answer(self):
        self.answer_at = None
        extra = []
        if "timer" in self.require and self.invite.all("Session-Expires"):
            extra = ["Require: timer", "Session-Expires: %s;refresher=uac"
                     % self.invite.all("Session-Expires")[0].split(";")[0]]
        sdp = None if self.sdp_sent else self.offer.answer(self.voice.port, False)
        self.sdp_sent = True
        raw = self.reply(self.invite, 200, "OK", extra, sdp)
        self.state = "answered"
        self.resend = [time.time() + 0.5, 0.5, raw]
        self.voice.begin(self.offer)

    def request(self, m, stream):
        meth = m.method
        if meth == "INVITE":
            if m.all("CSeq") == self.invite.all("CSeq"):
                return                          # retransmission; our timer repeats the answer
            self.media_change(m, stream)
        elif meth == "ACK":
            if self.state == "answered":
                self.state, self.resend = "up", None
                self.end = time.time() + MAX_CALL
                print("SUMMARY CALL ESTABLISHED OVER WI-FI: TALK. It ends when you hang up on the other phone (or after %d s)" % MAX_CALL)
        elif meth == "PRACK":
            self.reply(m, 200, "OK", stream=stream)
            if self.state == "ringing":
                self.resend, step = None, self.after_prack
                if step:
                    step()
        elif meth == "UPDATE":
            self.media_change(m, stream)
            if self.wait_update:
                self.wait_update = False
                if not self.after_prack:
                    self.ring()
        elif meth == "CANCEL":
            self.reply(m, 200, "OK", stream=stream)
            if self.state == "ringing":
                self.reply(self.invite, 487, "Request Terminated")
                print("SUMMARY the caller gave up before the answer")
                self.state, self.resend = "over", None
        elif meth == "BYE":
            self.reply(m, 200, "OK", stream=stream)
            print("SUMMARY the other side hung up")
            self.state, self.resend = "over", None
        else:
            self.reply(m, 200, "OK", stream=stream)

    def media_change(self, m, stream):
        sdp = None
        if m.body.strip():
            try:
                self.offer = Offer(m.body)
                sdp = self.offer.answer(self.voice.port, bool(self.offer.curr))
                if self.state in ("answered", "up"):
                    self.voice.begin(self.offer)
            except (ValueError, IndexError) as e:
                print("new SDP not usable: %s" % e)
                self.reply(m, 488, "Not Acceptable Here", stream=stream)
                return
        self.reply(m, 200, "OK", sdp=sdp, stream=stream)

    def hang_up(self):
        if self.state in ("over", "bye"):
            return
        if self.state in ("new", "ringing"):
            self.reply(self.invite, 480, "Temporarily Unavailable")
            self.state = "over"
            return
        c = self.invite.all("Contact")[0]
        self.reg.reconnect()
        target = re.search(r"<([^>]+)>", c)
        self.bye_seq += 1
        to = self.invite.all("To")[0]
        lines = ["BYE %s SIP/2.0" % (target.group(1) if target else c.split(";")[0]),
                 "Via: SIP/2.0/TCP %s:%d;branch=z9hG4bK%s" % (IP, self.reg.port_us, uuid.uuid4().hex[:16]),
                 "Max-Forwards: 70"]
        lines += ["Route: " + v for v in self.invite.all("Record-Route")]
        lines += ["From: %s;tag=%s" % (to, self.tag), "To: " + self.invite.all("From")[0],
                  "Call-ID: " + self.callid, "CSeq: %d BYE" % self.bye_seq,
                  "Require: sec-agree", "Proxy-Require: sec-agree",
                  "Security-Verify: " + self.reg.verify, "Content-Length: 0", "", ""]
        self.reg.conn.s.sendall("\r\n".join(lines).encode())
        print("-> BYE")
        self.state, self.end = "bye", time.time() + 5

    def tick(self):
        now = time.time()
        if self.resend and now >= self.resend[0]:
            step = min(self.resend[1] * 2, 4)
            self.stream.send(self.resend[2])
            self.resend[0:2] = [now + step, step]
        if self.answer_at and now >= self.answer_at:
            self.answer()
        if self.state in ("ringing", "answered") and now > self.deadline:
            print("SUMMARY the call setup did not finish in 45 s")
            self.hang_up()
        elif self.state == "up" and now > self.end:
            print("time is up, hanging up")
            self.hang_up()
        elif self.state == "bye" and now > self.end:
            print("no answer to the BYE")
            self.state = "over"


REASONS = {403: "refused by MEO", 404: "number does not exist", 408: "no answer", 410: "number changed",
           480: "not available (off, no coverage or no answer)", 484: "incomplete number", 486: "BUSY or turned down",
           487: "cancelled", 488: "no common codec", 580: "MEO wants preconditions",
           600: "BUSY", 603: "the other side REJECTED the call", 606: "no common codec"}


class OutCall(Call):
    """A call we make."""

    def __init__(self, reg):
        self.reg, self.tag = reg, "%08x" % random.getrandbits(32)
        self.callid, self.branch = "%s@%s" % (uuid.uuid4().hex, IP), "z9hG4bK" + uuid.uuid4().hex[:16]
        self.cseq = self.invite_seq = random.randrange(1000, 9000)
        self.state, self.voice, self.offer = "calling", voice.Voice(), None
        self.voice.talk = False
        self.dialog, self.pracked, self.heard = None, set(), False
        self.resend = self.after_prack = None
        self.wait_update = False
        self.uri = "tel:" + DIAL
        self.end = time.time() + NO_ANSWER

    def transmit(self, lines, body=""):
        lines += ["Content-Length: %d" % len(body), "", ""]
        self.reg.reconnect()
        self.reg.conn.s.sendall(("\r\n".join(lines) + body).encode())
        print("-> %s" % lines[0].split(" ")[0])

    def via(self, branch=None):
        return "Via: SIP/2.0/TCP %s:%d;branch=%s" % (
            IP, self.reg.port_us, branch or "z9hG4bK" + uuid.uuid4().hex[:16])

    def me(self):
        return "From: <%s>;tag=%s" % (self.reg.identity, self.tag)

    def begin(self):
        v = self.voice
        sdp = "\r\n".join([
            "v=0", "o=- %d 1 IN IP4 %s" % (random.getrandbits(31), IP), "s=-", "c=IN IP4 " + IP, "t=0 0",
            "m=audio %d RTP/AVP 8 0 101" % v.port, "b=AS:80", "a=rtpmap:8 PCMA/8000", "a=rtpmap:0 PCMU/8000",
            "a=rtpmap:101 telephone-event/8000", "a=fmtp:101 0-15", "a=ptime:20", "a=maxptime:40",
            "a=sendrecv", ""])
        lines = ["INVITE %s SIP/2.0" % self.uri, self.via(self.branch), "Max-Forwards: 70"]
        lines += ["Route: " + x for x in self.reg.routes]
        lines += [
            self.me(), "To: <%s>" % self.uri, "Call-ID: " + self.callid, "CSeq: %d INVITE" % self.cseq,
            "Contact: <sip:%s@%s:%d;transport=tcp>;%s;+sip.instance=\"<%s>\""
            % (IMSI, IP, self.reg.port_us, ICSI, INSTANCE),
            "P-Preferred-Identity: <%s>" % self.reg.identity,
            "P-Preferred-Service: urn:urn-7:3gpp-service.ims.icsi.mmtel",
            "Accept-Contact: *;" + ICSI, "P-Early-Media: supported",
            "P-Access-Network-Info: IEEE-802.11;i-wlan-node-id=ffffffffffff",
            "Supported: 100rel", "Allow: " + ALLOW, "Accept: application/sdp",
            "Require: sec-agree", "Proxy-Require: sec-agree", "Security-Verify: " + self.reg.verify,
            "Content-Type: application/sdp"]
        self.transmit(lines, sdp)
        print("SUMMARY CALLING over Wi-Fi")

    def learn(self, m):
        """Remote side of the dialog, from an answer."""
        contact = re.search(r"<([^>]+)>", " ".join(m.all("Contact")))
        routes = [x for h in m.all("Record-Route") for x in re.findall(r"<[^>]+>", h)]
        return {"to": m.all("To")[0], "target": contact.group(1) if contact else self.uri,
                "routes": routes[::-1] or self.reg.routes}

    def in_dialog(self, method, d, extra=(), seq=None):
        if seq is None:
            self.cseq += 1
            seq = self.cseq
        lines = ["%s %s SIP/2.0" % (method, d["target"]), self.via(), "Max-Forwards: 70"]
        lines += ["Route: " + x for x in d["routes"]]
        lines += [self.me(), "To: " + d["to"], "Call-ID: " + self.callid, "CSeq: %d %s" % (seq, method)]
        if method != "ACK":
            lines += ["Require: sec-agree", "Proxy-Require: sec-agree", "Security-Verify: " + self.reg.verify]
        self.transmit(lines + list(extra))

    def media(self, m):
        if not m.body.strip():
            return
        try:
            self.offer = Offer(m.body)
        except (ValueError, IndexError) as e:
            print("SDP not usable: %s" % e)
            return
        self.voice.begin(self.offer)

    def response(self, m):
        seq, method = m.all("CSeq")[0].split()
        if method != "INVITE" or int(seq) != self.invite_seq or m.code == 100:
            return
        if m.code < 200:
            if self.state not in ("calling", "ringing"):
                return
            d = self.learn(m)
            if "100rel" in " ".join(m.all("Require")).lower() and m.all("RSeq"):
                key = (d["to"], m.all("RSeq")[0])
                if key in self.pracked:
                    return
                self.pracked.add(key)
                self.in_dialog("PRACK", d, ["RAck: %s %s INVITE" % (key[1], seq)])
            self.media(m)
            if m.code == 180 and self.state == "calling":
                self.state, self.voice.ring = "ringing", True
                self.voice.open_audio()
                print("SUMMARY THE OTHER PHONE IS RINGING")
        elif m.code < 300:
            d = self.learn(m)
            self.in_dialog("ACK", d, seq=self.invite_seq)
            if self.dialog:                    # repeated 200, or a second phone answered
                if d["to"] != self.dialog["to"]:
                    self.in_dialog("BYE", d)
                return
            self.dialog = d
            self.media(m)
            if self.state == "cancel" or not self.offer:
                print("SUMMARY answered while we were cancelling" if self.offer else "SUMMARY answered without usable SDP")
                self.state = "up"
                self.hang_up()
                return
            self.voice.ring, self.voice.talk = False, True
            self.state, self.end = "up", time.time() + MAX_CALL
            print("SUMMARY ANSWERED: CALL OVER WI-FI, TALK. It ends when the other side hangs up (or after %d s)" % MAX_CALL)
        else:
            lines = ["ACK %s SIP/2.0" % self.uri, self.via(self.branch), "Max-Forwards: 70"]
            lines += ["Route: " + x for x in self.reg.routes]
            self.transmit(lines + [self.me(), "To: " + m.all("To")[0], "Call-ID: " + self.callid,
                                   "CSeq: %s ACK" % seq])
            print("SUMMARY call not established: %d, %s" % (m.code, REASONS.get(m.code, m.first)))
            self.state = "over"

    def hang_up(self):
        if self.state in ("calling", "ringing"):
            self.voice.ring = False
            lines = ["CANCEL %s SIP/2.0" % self.uri, self.via(self.branch), "Max-Forwards: 70"]
            lines += ["Route: " + x for x in self.reg.routes]
            self.transmit(lines + [self.me(), "To: <%s>" % self.uri, "Call-ID: " + self.callid,
                                   "CSeq: %d CANCEL" % self.invite_seq])
            self.state, self.end = "cancel", time.time() + 5
        elif self.state == "up":
            self.voice.talk = False
            self.in_dialog("BYE", self.dialog)
            self.state, self.end = "bye", time.time() + 5

    def tick(self):
        if time.time() < self.end:
            return
        if self.state in ("calling", "ringing"):
            print("SUMMARY nobody answered in %d s, cancelling" % NO_ANSWER)
            self.hang_up()
        elif self.state == "up":
            print("time is up, hanging up")
            self.hang_up()
        elif self.state in ("bye", "cancel"):
            print("no answer to our %s" % self.state.upper())
            self.state = "over"


def cellular_call():
    try:
        return bool(imsreg.call(imsreg.MODEM, "org.ofono.VoiceCallManager", "GetCalls")[0])
    except GLib.Error:
        return False


def talk(reg):
    if not DIAL:
        print("########## CALL THE FOLD NOW from another phone (waiting %d s) ##########" % WAIT_CALL)
    listener, udp = reg.listen
    main = MainConn(reg.conn)
    streams = [main, Stream(udp, True)]
    call, end, poll, stats = None, time.time() + WAIT_CALL, 0, time.time() + 5
    if DIAL:
        call = OutCall(reg)
    try:
        if call:
            call.begin()
        while True:
            now = time.time()
            if call is None:
                if now > end:
                    print("SUMMARY no call arrived over Wi-Fi in %d s" % WAIT_CALL)
                    return
                if now > poll:
                    poll = now + 2
                    if cellular_call():
                        print("SUMMARY THE CALL CAME OVER THE MOBILE NETWORK, not Wi-Fi: answer or reject it on the phone")
                        return
            elif call.state == "over":
                return
            timeout, socks = 0.5, streams + [listener]
            if call:
                call.tick()
                timeout = min(0.1, max(0.001, call.voice.tick()))
                socks += [call.voice.s, call.voice.rtcp] + call.voice.fds()
                if call.state == "up" and now > stats:
                    stats = now + 5
                    call.voice.report()
            if main.s is not reg.conn.s:
                streams = [x for x in streams if x is not main]
                main = MainConn(reg.conn)
                streams.append(main)
                socks = streams + [listener] + ([call.voice.s, call.voice.rtcp] + call.voice.fds() if call else [])
            for s in select.select(socks, [], [], timeout)[0]:
                if s is listener:
                    c, a = s.accept()
                    print("P-CSCF opened TCP from port %d" % a[1])
                    streams.append(Stream(c))
                elif call and s is call.voice.s:
                    call.voice.receive()
                elif call and call.voice.mic and s is call.voice.mic.stdout:
                    call.voice.capture()
                elif call and s is call.voice.rtcp:
                    s.recv(4096)
                else:
                    msgs = s.read()
                    if msgs is None:
                        print("P-CSCF closed a connection")
                        streams.remove(s)
                        continue
                    for m in msgs:
                        m.show()
                        if m.code:
                            if call and call.state == "bye" and m.all("CSeq")[0].endswith("BYE"):
                                print("SUMMARY we hung up, MEO answered %s" % m.first)
                                call.state = "over"
                            elif isinstance(call, OutCall) and m.all("Call-ID") == [call.callid]:
                                call.response(m)
                        elif call and m.all("Call-ID") == [call.callid]:
                            call.request(m, s)
                        elif m.method == "INVITE" and call is None:
                            print("SUMMARY INCOMING CALL OVER WI-FI")
                            call = Call(reg, m, s)
                            call.begin()
                        elif m.method != "ACK":
                            # not ours to handle: refuse calls and messages, accept the rest
                            other = Call.__new__(Call)
                            other.reg, other.stream, other.tag = reg, s, "%08x" % random.getrandbits(32)
                            if m.method == "INVITE":
                                other.reply(m, 486, "Busy Here")
                            elif m.method in ("OPTIONS", "NOTIFY"):
                                other.reply(m, 200, "OK")
                            else:
                                other.reply(m, 480, "Temporarily Unavailable")
    finally:
        if call:
            if call.state in ("answered", "up", "calling") or (DIAL and call.state == "ringing"):       # Ctrl+C in the middle of the call
                call.hang_up()
                time.sleep(0.5)
            call.voice.stop()
            call.voice.summary()


if __name__ == "__main__":
    imsreg.run(talk)
