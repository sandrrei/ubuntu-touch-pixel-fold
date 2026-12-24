#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Second half of felix-vowifid, inside the network namespace of the tunnel:
# registers to IMS, keeps the registration, handles one call at a time and
# connects it to the microphone and earpiece. Started by felix-vowifid, with
# the control socket as file descriptor FELIX_CTL (messages: proto.py).
# Exit: 0 asked to stop, 1 could not register, 3 registration lost.
import importlib.util
import json
import math
import os
import random
import re
import select
import signal
import socket
import struct
import sys
import threading
import time

import audio

if sys.argv[1:] == ["restore"]:                # after a crash during a call
    c, k, _ = audio.devices()
    if c and c["active"] == "communication":
        audio.pactl("set-card-profile", c["name"], "default")
        if k:
            audio.pactl("set-sink-port", k["name"], "output-speaker")
        print("sound: profile back to default")
    sys.exit(0)

import imsreg
import power
import proto
import voice
from proto import log

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("sipcall", os.path.join(HERE, "sip-call.py"))
sip = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sip)

CHECK = int(os.environ.get("FELIX_CHECK", "600"))        # tunnel test, s
FIRST = int(os.environ.get("FELIX_FIRST_REFRESH", "0"))  # for tests
HOME_CC = os.environ.get("FELIX_CC", "351")              # country code of the SIM
SILENT = 8                                    # s without any answer to an INVITE
MIN_DIGITS = 7                                # emergency and service numbers are shorter

# The tested modules print; here that goes to the journal without private data
for mod in (audio, imsreg, voice, sip):
    mod.print = log
imsreg.Message.show = lambda m: log("<- " + m.first)
sip.MAX_CALL = 10 ** 9
sip.NO_ANSWER = 120
if os.environ.get("FELIX_DOMAIN"):            # the SIM's operator
    imsreg.DOMAIN = os.environ["FELIX_DOMAIN"]
    imsreg.URI = "sip:" + imsreg.DOMAIN
    imsreg.IMPI = "%s@%s" % (imsreg.IMSI, imsreg.DOMAIN)


class Lost(Exception):
    pass


# --- REGISTER without stopping the rest ------------------------------------
class Pump:
    """While a REGISTER waits for its answer the call goes on: `run` serves it
    and other SIP messages wait in `inbox`."""
    run = None
    inbox = []


def patient_answer(self, cseq):
    end = time.monotonic() + imsreg.WAIT
    while True:
        m = self.pop()
        if m:
            m.show()
            if m.code and m.all("CSeq") == ["%d REGISTER" % cseq]:
                if m.code >= 200:
                    return m
            else:
                Pump.inbox.append(m)
            continue
        left = end - time.monotonic()
        if left <= 0:
            raise imsreg.NoAnswer("no SIP answer in %d s" % imsreg.WAIT)
        fds, wait = Pump.run() if Pump.run else ([], left)
        if self.s not in select.select([self.s] + fds, [], [], min(left, wait))[0]:
            continue
        try:
            data = self.s.recv(65535)
        except OSError as e:
            raise imsreg.NoAnswer("connection lost: %s" % e.strerror)
        if not data:
            raise imsreg.NoAnswer("connection closed by the P-CSCF")
        self.buf += data.lstrip(b"\r\n") if not self.buf else data


imsreg.Conn.answer = patient_answer


# --- sound -----------------------------------------------------------------
class Keeper(threading.Thread):
    """Keeps PulseAudio in the profile where applications have a microphone.

    For a call telephony-service chooses "voicecall", the modem's own sound
    path: there our microphone gives only zeros. Tested on the Fold: a
    recording must be opened in "communication"; it then survives a visit to
    "voicecall" and has sound again afterwards. So: change the profile, only
    then open the sound (`ready`), and put the profile back when it changes."""

    WANTED = "communication"

    def __init__(self):
        super().__init__(daemon=True)
        self.ready, self.over = threading.Event(), threading.Event()
        self.port, self.old = "output-earpiece", None

    def look(self):
        card, sink, source = audio.devices()
        if not card or not sink or not source:
            return False
        if self.old is None:
            busy = card["active"] in ("voicecall", "voicecall-record", self.WANTED)
            self.old = ("default" if busy else card["active"],
                        "output-speaker" if busy else sink["active"])
        if card["active"] == self.WANTED:
            self.port = sink["active"] or self.port      # the app's loudspeaker button
            return True
        if card["active"] == "voicecall" and sink["active"]:
            self.port = sink["active"]
        audio.pactl("set-card-profile", card["name"], self.WANTED)
        self.over.wait(0.3)
        audio.pactl("set-sink-port", sink["name"], self.port)
        mic = next((p for p in source["choices"] if "builtin_mic" in p), None)
        if mic:
            audio.pactl("set-source-port", source["name"], mic)
        log("sound: profile %s -> %s, %s" % (card["active"], self.WANTED, self.port))
        return True

    def run(self):
        begin = time.monotonic()
        while not self.over.is_set():
            try:
                if self.look():
                    self.ready.set()
            except (OSError, RuntimeError) as e:
                log("sound: %s" % e)
            self.over.wait(0.3 if time.monotonic() - begin < 10 else 1)

    def stop(self):
        self.over.set()
        self.join(5)
        if not self.old:
            return
        try:
            card, sink, _ = audio.devices()
            if card and card["active"] == self.WANTED:    # nobody else has put it back
                audio.pactl("set-card-profile", card["name"], self.old[0])
                if sink and self.old[1]:
                    audio.pactl("set-sink-port", sink["name"], self.old[1])
                log("sound: profile back to %s" % self.old[0])
        except (OSError, RuntimeError) as e:
            log("sound: %s" % e)


class ServiceVoice(voice.Voice):
    """Voice of one call. The sound opens as soon as the keeper allows it."""

    def __init__(self):
        super().__init__()
        self.keeper, self.opened, self.retry = None, False, 0
        self.fresh, self.next = 0, time.monotonic()
        self.keys, self.key = [], None

    def open_audio(self):
        if not self.keeper:
            self.keeper = Keeper()
            self.keeper.start()

    def serve(self):
        """Opens the sound when it is time; returns seconds until the next packet."""
        if self.keeper and self.keeper.ready.is_set():
            self.choice["output"] = "speaker" if "speaker" in self.keeper.port else "earpiece"
            now = time.monotonic()
            if not self.opened:
                self.opened = True
                super().open_audio()
            elif self.mic is None and now > self.retry:
                self.retry = now + 2
                self.mic = audio.recorder(self.choice["source"])
                os.set_blocking(self.mic.stdout.fileno(), False)
        return self.tick()

    def press(self, tone, pt):
        """One key as RTP event (RFC 4733), 160 ms and a pause."""
        self.keys.append((("0123456789*#ABCD".index(tone.upper())), pt))

    def tick(self):
        if not (self.keys or self.key) or not self.remote:
            return super().tick()
        now = time.monotonic()
        if now - self.next > 0.5:
            self.next = now
        while now >= self.next and (self.keys or self.key):
            if not self.key:
                self.key = [*self.keys.pop(0), 0]          # event, payload type, step
            event, pt, step = self.key
            length = min(step + 1, 8) * voice.FRAME
            if step < 11:                      # 8 steps, the last one three times more with "end"
                body = struct.pack("!BBH", event, 10 | (0x80 if step >= 8 else 0), length)
                head = struct.pack("!BBHII", 0x80, (0x80 if step == 0 else 0) | pt,
                                   self.seq & 0xffff, self.ts & 0xffffffff, self.ssrc)
                self.s.sendto(head + body, self.remote)
                self.seq, self.tx = self.seq + 1, self.tx + 1
            self.key[2] += 1
            self.next += 0.02
            if self.key[2] == 14:
                self.ts += 14 * voice.FRAME
                self.key = None
                self.frames.clear()
        return max(0.001, self.next - now)

    def stop(self):
        super().stop()
        if self.keeper:
            self.keeper.stop()
            self.keeper = None
        for s in (self.s, self.rtcp):
            s.close()


sip.voice.Voice = ServiceVoice


# --- calls -----------------------------------------------------------------
class InCall(sip.Call):
    incoming, code = True, 0

    def __init__(self, reg, m, stream):
        super().__init__(reg, m, stream)
        self.rung = self.wanted = False
        self.deadline = time.time() + 180      # the network gives up much sooner

    def schedule(self):                        # the caller knows that we ring
        self.after_prack, self.rung = None, True
        if self.wanted:
            self.pick_up()

    def pick_up(self):
        self.wanted = True
        if self.rung and self.state == "ringing":
            self.deadline = time.time() + 32
            self.answer()

    def hang_up(self, reject=False):
        if self.state in ("new", "ringing"):
            self.reply(self.invite, *((486, "Busy Here") if reject else (480, "Temporarily Unavailable")))
            self.state, self.resend = "over", None
        else:
            super().hang_up()

    def number(self):
        """The caller, or None when it is withheld."""
        if any("id" in h.lower() for h in self.invite.all("Privacy")):
            return None
        for h in self.invite.all("P-Asserted-Identity") + self.invite.all("From"):
            m = re.search(r"(?:tel:|sips?:)(\+?\d+)", h)
            if m:
                return m.group(1)
        return None


class OutCall(sip.OutCall):
    incoming, code = False, 0

    def __init__(self, reg, uri):
        super().__init__(reg)
        self.uri, self.alive, self.progress = uri, False, False
        self.silent_until = time.time() + SILENT

    def response(self, m):
        self.alive = True
        self.progress = self.progress or 180 <= m.code < 200
        if m.code >= 300 and m.all("CSeq")[0].endswith("INVITE"):
            self.code = m.code
        super().response(m)

    def request(self, m, stream):
        if m.method == "INVITE":               # new media or a session refresh
            self.media_change(m, stream)
        else:
            super().request(m, stream)

    def hang_up(self, reject=False):
        super().hang_up()

    def tick(self):
        super().tick()
        if not self.alive and self.state == "calling" and time.time() > self.silent_until:
            log("no reaction to the INVITE")
            self.state, self.code = "over", -1


CAUSES = {-1: 102, 404: 1, 410: 22, 484: 28, 486: 17, 600: 17, 408: 16, 480: 16, 487: 16, 603: 21}


def cause(call):
    if not call.code:
        return 16
    if call.code in CAUSES:
        return CAUSES[call.code]
    # MEO ends its announcements (telephone switched off, voice mail) with 500:
    # when the network had already dealt with the call, that is a normal end
    return 16 if getattr(call, "progress", False) else 38      # 38: another way next time


def target(number):
    """tel: URI for a number as the user dials it."""
    if number.startswith("00"):
        number = "+" + number[2:]
    if not number.startswith("+") and HOME_CC == "351" and len(number) == 9:
        number = "+351" + number               # the same from abroad
    return "tel:" + number if number.startswith("+") else "tel:%s;phone-context=%s" % (number, imsreg.DOMAIN)


# --- the service -----------------------------------------------------------
class Service:
    def __init__(self, ctl):
        self.ctl, self.reader = ctl, proto.Reader()
        self.reg = self.main = self.call = None
        self.closing, self.streams, self.last = [], [], None
        self.next_id = self.id = 0
        self.stopping = self.gone = False
        self.lock_until = self.stats = 0

    def tell(self, msg, payload):
        self.ctl.sendall(proto.pack(proto.INDICATION, msg, payload))

    # requests of the client
    def requests(self):
        data = self.ctl.recv(65536)
        if not data:
            self.stopping = True               # the service died: de-register and end
            return
        for kind, serial, msg, _, p in self.reader.feed(data):
            if msg == proto.NETWORK_GONE:
                self.gone = True
            if kind != proto.REQUEST:
                continue
            try:
                ok = self.handle(msg, p)
            except (struct.error, UnicodeError, ValueError, IndexError) as e:
                log("bad request %d: %s" % (msg, e))
                ok = False
            self.ctl.sendall(proto.pack(proto.RESPONSE, msg, serial=serial, error=0 if ok else 1))
            if ok and msg == proto.DIAL:
                self.report()                  # "dialing", after the answer to the request

    def handle(self, msg, p):
        c = self.call
        if msg == proto.STOP:
            self.stopping = True
            return True
        if msg == proto.DIAL:
            number = proto.parse_dial(p)
            if c or self.stopping or not self.main or not re.fullmatch(r"\+?\d{%d,15}" % MIN_DIGITS, number):
                return False
            self.new(OutCall(self.reg, target(number)))
            try:
                self.call.begin()
            except (imsreg.Failed, OSError) as e:
                log("the call could not be sent: %s" % e)
                self.call.state, self.call.code = "over", -1
            return True
        if msg == proto.ANSWER:
            if not c or not c.incoming or c.state != "ringing":
                return False
            c.pick_up()
            return True
        if msg == proto.HANGUP:
            if not c or p[0] != self.id:
                return False
            c.hang_up(p[2] == 2)
            return True
        if msg == proto.DTMF:
            if not c or p[0] != self.id or c.state != "up" or not c.offer or not c.offer.dtmf:
                return False
            c.voice.press(chr(p[2]), int(c.offer.dtmf))
            return True
        return False

    # calls
    def new(self, call):
        self.call, self.last = call, None
        self.id, self.next_id = self.next_id, (self.next_id + 1) % 4
        self.begun = self.stats = time.monotonic()

    def report(self):
        """Tells the client when the state of the call has changed."""
        c = self.call
        if not c:
            return
        state = {"calling": proto.DIALING, "up": proto.ACTIVE, "over": proto.RELEASED,
                 "bye": proto.RELEASED, "cancel": proto.RELEASED}.get(c.state)
        if c.state == "ringing":
            state = "ring" if c.incoming else proto.ALERTING
        if state is None or state == self.last:
            return
        known, self.last = self.last is not None or not c.incoming, state
        if state == "ring":
            self.tell(proto.RING, proto.ring(self.id, c.number()))
        elif state == proto.RELEASED:
            c.voice.stop()
            c.voice.summary()
            if known:
                self.tell(proto.STATUS, proto.status(self.id, state, cause(c)))
            if c.state != "over":
                self.closing.append(c)
            self.call = None
            power.WakeLock._write("wake_unlock", "felix-vowifi-call")
            self.lock_until = 0
        else:
            self.tell(proto.STATUS, proto.status(self.id, state))
            if state == proto.ALERTING:
                self.tell(proto.RINGBACK, b"\0")       # we play the tone ourselves
            if state == proto.ACTIVE:
                self.begun = time.monotonic()
                self.tell(proto.CODEC, struct.pack("<BIIII", self.id, 8, 64000, 64000, 64000))

    def serve_call(self):
        """Sockets of the call, and seconds until it needs attention."""
        for c in self.closing[:]:
            c.tick()
            if c.state == "over":
                self.closing.remove(c)
        c = self.call
        if not c:
            return [], 0.5 if self.closing else None
        now = time.monotonic()
        if now > self.lock_until - 20:
            self.lock_until = now + 60
            power.WakeLock._write("wake_lock", "felix-vowifi-call %d" % (60 * 10 ** 9))
        v = c.voice
        wait = min(0.1, max(0.001, v.serve()))
        for s in select.select([v.s, v.rtcp] + v.fds(), [], [], 0)[0]:
            if s is v.s:
                v.receive()
            elif s is v.rtcp:
                s.recv(4096)
            else:
                v.capture()
        c.tick()
        if c.state == "up" and now > self.stats + 5:
            self.stats = now
            self.tell(proto.QUALITY, struct.pack("<BIIIII", self.id, int((now - self.begun) * 1000),
                                                 v.tx, v.rx, 0, v.lost))
            v.report()
        return [v.s, v.rtcp] + v.fds(), wait

    # SIP
    def message(self, m, stream):
        mine = [c for c in [self.call] + self.closing if c and m.all("Call-ID") == [c.callid]]
        if m.code:
            for c in mine:
                if c.state == "bye" and m.all("CSeq")[0].endswith("BYE"):
                    c.state = "over"
                elif not c.incoming:
                    c.response(m)
        elif mine:
            mine[0].request(m, stream)
        elif m.method == "INVITE" and not self.call and not self.stopping:
            self.new(InCall(self.reg, m, stream))
            self.call.begin()
        elif m.method != "ACK":
            other = sip.Call.__new__(sip.Call)
            other.reg, other.stream, other.tag = self.reg, stream, "%08x" % random.getrandbits(32)
            code = {"INVITE": (486, "Busy Here"), "OPTIONS": (200, "OK"), "NOTIFY": (200, "OK")}
            other.reply(m, *code.get(m.method, (480, "Temporarily Unavailable")))

    def follow_main(self):
        """Our own connection may have been opened again."""
        if self.main is None or self.main.s is not self.reg.conn.s:
            if self.main in self.streams:
                self.streams.remove(self.main)
            self.main = sip.MainConn(self.reg.conn)
            self.streams.append(self.main)

    def refresh(self):
        if self.main.s is self.reg.conn.s:     # half a message may be waiting here
            self.reg.conn.buf, self.main.buf = self.main.buf, b""
        Pump.run = self.serve_call
        try:
            with power.WakeLock(timeout=40):
                asked = self.reg.refresh()
            log("registration renewed, valid %d s%s" % (self.reg.expires, ", the SIM was asked" if asked else ""))
        finally:
            Pump.run = None
            self.follow_main()
            waiting, Pump.inbox = Pump.inbox, []
            for m in waiting:
                self.message(m, self.main)
            self.report()

    def loop(self):
        reg = self.reg
        alarm, meter = power.Alarm(), power.Meter()
        listener, udp = reg.listen
        self.streams = [sip.Stream(udp, True)]
        self.follow_main()
        valid = lambda: power.boottime() + reg.expires
        end = valid()
        due = power.boottime() + (FIRST or reg.expires * 5 // 6)
        check, failed = power.boottime() + CHECK, 0
        while not self.stopping:
            if self.gone:
                raise Lost("the network is gone")
            now = power.boottime()
            if now >= due:
                try:
                    self.refresh()
                    end, failed = valid(), 0
                    due = power.boottime() + max(60, reg.expires * 5 // 6)
                except (imsreg.Failed, OSError) as e:
                    failed += 1
                    log("renewing failed (%d): %s" % (failed, e))
                    if not reg.registered or (failed >= 3 and not self.call) or power.boottime() > end:
                        raise Lost("the registration could not be renewed")
                    due = power.boottime() + 30
                continue
            if now >= check and not self.call:
                with power.WakeLock(timeout=30):
                    good = ping(reg.pcscf) or ping(reg.pcscf)
                log("tunnel check: %s; %s" % ("OK" if good else "NO ANSWER", meter.line()))
                if not good:
                    raise Lost("the tunnel is dead")
                check = power.boottime() + CHECK
                continue
            alarm.set(max(0.05, min(due, check if not self.call else due) - now))
            fds, wait = self.serve_call()
            self.report()
            self.follow_main()
            ready = select.select(self.streams + [listener, alarm, self.ctl] + (fds if self.call else []),
                                  [], [], wait)[0]
            for s in ready:
                if s is alarm:
                    alarm.clear()
                elif s is self.ctl:
                    self.requests()
                elif s is listener:
                    self.streams.append(sip.Stream(s.accept()[0]))
                elif s in self.streams:
                    msgs = s.read()
                    if msgs is None:
                        if s is not self.main:
                            self.streams.remove(s)
                            continue
                        log("the P-CSCF closed our connection, opening it again")
                        reg.reconnect()        # raises when the tunnel is dead
                        self.follow_main()
                        continue
                    for m in msgs:
                        m.show()
                        self.message(m, s)
            self.report()

    def unregistered(self, why):
        try:
            self.tell(proto.REGISTRATION, proto.registration(False, why))
        except OSError:                        # the service is gone
            pass

    def finish(self):
        if self.call:
            try:
                if not self.gone:
                    self.call.hang_up()
                else:
                    self.call.state = "over"
            except (imsreg.Failed, OSError) as e:
                log("hanging up failed: %s" % e)
                self.call.state = "over"
            try:
                self.report()
            except OSError:
                pass

    def run(self):
        code = 1
        for p in imsreg.PCSCFS:
            r = self.reg = imsreg.Registration(p)
            try:
                with power.WakeLock(timeout=60):
                    r.register()
                log("REGISTERED over Wi-Fi on %s, valid %d s" % (p, r.expires))
                self.tell(proto.REGISTRATION, proto.registration(True))
                code = 3
                self.loop()
                code = 0
            except imsreg.NoAnswer as e:
                log("lost: %s" % e if code == 3 else "no registration on %s: %s" % (p, e))
            except (Lost, imsreg.Failed, OSError) as e:
                log("%s: %s" % ("lost" if code == 3 else "refused", e))
            self.finish()
            if code != 1:                      # tell it at once, cleaning up can take a while
                self.unregistered(0)
            try:
                if r.registered is not False and hasattr(r, "conn") and not self.gone:
                    with power.WakeLock(timeout=40):
                        r.deregister()
                    log("de-registered")
            except (imsreg.Failed, OSError, ValueError) as e:     # ValueError: socket already closed
                log("de-registering failed: %s" % e)
            for s in r.listen:
                s.close()
            if code != 1 or r.registered is None or r.challenge:
                break                          # MEO has answered: do not try the other one
        if code == 1:
            self.unregistered(5)
        return code


def ping(host):
    import subprocess
    return subprocess.run(["ping", "-n", "-q", "-c", "3", "-i", "0.5", "-W", "4", host],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def main():
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    ctl = socket.socket(fileno=int(os.environ["FELIX_CTL"]))
    try:
        sink, source = (d["name"] for d in audio.devices()[1:])
    except (OSError, TypeError) as e:
        log("PulseAudio does not answer: %s" % e)
        sink, source = "sink.primary_output", "source.primary_input"
    with open(os.environ["FELIX_AUDIO_CHOICE"], "w") as f:
        json.dump({"sink": sink, "source": source, "profile": Keeper.WANTED, "output": "earpiece"}, f)
    sys.exit(Service(ctl).run())


if __name__ == "__main__":
    main()
