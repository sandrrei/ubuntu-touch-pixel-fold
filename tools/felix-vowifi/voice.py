# SPDX-License-Identifier: GPL-3.0-only
# RTP voice of one call: G.711 between MEO and the Fold's microphone and
# earpiece (audio.py). No codec library needed.
import array
import collections
import fcntl
import json
import math
import os
import random
import socket
import struct
import time

import audio
from imsreg import IP

FRAME = 160                                   # 20 ms at 8 kHz


def alaw_decode(v):
    v ^= 0x55
    seg, t = (v >> 4) & 7, (v & 15) << 4
    t = t + 8 if seg == 0 else (t + 0x108) << (seg - 1)
    return t if v & 0x80 else -t


def ulaw_decode(v):
    v = ~v & 0xff
    t = (((v & 15) << 3) + 0x84) << ((v >> 4) & 7)
    return 0x84 - t if v & 0x80 else t - 0x84


def tables(decode):
    dec = [decode(i) for i in range(256)]
    order = sorted(range(256), key=lambda i: dec[i])
    enc, k = bytearray(65536), 0
    for s in range(-32768, 32768):            # nearest value
        while k < 255 and abs(dec[order[k + 1]] - s) <= abs(dec[order[k]] - s):
            k += 1
        enc[s & 0xffff] = order[k]
    return dec, bytes(enc)


# Portuguese ringing tone: 425 Hz, 1 s on, 5 s off, in frames of 20 ms
TONE = array.array("h", [int(2500 * math.sin(2 * math.pi * 425 * i / 8000)) for i in range(8000)]).tobytes()
CODECS = {"PCMA": alaw_decode, "PCMU": ulaw_decode}


class Voice:
    def __init__(self):
        while True:
            self.port = random.randrange(25000, 32000) * 2
            try:
                self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.s.bind((IP, self.port))
                self.rtcp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.rtcp.bind((IP, self.port + 1))
                break
            except OSError:
                continue
        with open(os.environ["FELIX_AUDIO_CHOICE"]) as f:
            self.choice = json.load(f)
        self.ssrc, self.seq, self.ts = random.getrandbits(32), random.getrandbits(15), random.getrandbits(31)
        self.rx = self.tx = self.lost = self.dropped = self.other = self.empty = 0
        self.last = self.remote = self.mic = self.out = None
        self.buf, self.frames = b"", collections.deque()
        self.next = self.far_until = self.last_far = 0
        self.talk, self.ring, self.ring_pos, self.ring_next = True, False, 0, 0
        self.mic_level, self.far_level = [0, 0], [0, 0]      # sum of squares, samples

    def begin(self, offer):
        self.remote, self.pt = (offer.addr, offer.port), int(offer.pt)
        self.dec, self.enc = tables(CODECS[offer.codec.split("/")[0].upper()])
        self.silence = self.enc[0:1] * FRAME
        print("voice: %s (payload type %d) with %s:%d, our port %d, %s, profile %s"
              % (offer.codec, self.pt, self.remote[0], self.remote[1], self.port,
                 self.choice["output"], self.choice["profile"]))
        self.open_audio()

    def open_audio(self):
        if self.mic or self.out:
            return
        self.mic, self.out = audio.recorder(self.choice["source"]), audio.player(self.choice["sink"])
        os.set_blocking(self.mic.stdout.fileno(), False)
        fd = self.out.stdin.fileno()
        os.set_blocking(fd, False)
        fcntl.fcntl(fd, 1031, 4096)            # F_SETPIPE_SZ: at most 256 ms waiting
        os.write(fd, bytes(2 * 480))           # 60 ms against jitter
        self.next = time.monotonic()
        self.fresh = time.monotonic()

    def fds(self):
        return [self.mic.stdout] if self.mic else []

    def capture(self):
        data = self.mic.stdout.read()
        if data == b"":
            print("voice: the recorder stopped")
            self.mic.wait()
            self.mic = None
            return
        self.buf += data or b""
        while len(self.buf) >= 2 * FRAME:
            pcm = array.array("h", self.buf[:2 * FRAME])
            self.buf = self.buf[2 * FRAME:]
            if self.choice["output"] == "speaker" and time.monotonic() < self.far_until:
                pcm = array.array("h", [x // 8 for x in pcm])     # crude echo suppression
            self.mic_level[0] += sum(x * x for x in pcm)
            self.mic_level[1] += FRAME
            self.fresh = time.monotonic()
            if self.remote and self.talk:      # nothing of the microphone leaves before the answer
                self.frames.append(bytes([self.enc[x & 0xffff] for x in pcm]))
        while len(self.frames) > 8:            # never more than 160 ms behind
            self.frames.popleft()
            self.dropped += 1

    def receive(self):
        p = self.s.recv(4096)
        if len(p) < 12 or p[0] >> 6 != 2:
            return
        seq = struct.unpack("!H", p[2:4])[0]
        if self.last is None:
            print("voice: FIRST PACKET from the other side, payload type %d, %d bytes" % (p[1] & 127, len(p)))
        else:
            gap = (seq - self.last) & 0xffff
            if gap == 0 or gap > 0xff00:       # repeated or late
                return
            self.lost += gap - 1 if gap < 1000 else 0
        self.last, self.rx = seq, self.rx + 1
        if p[1] & 127 != getattr(self, "pt", None) or not self.out:
            self.other += 1
            return
        self.last_far = time.monotonic()
        n = 12 + 4 * (p[0] & 15)
        if p[0] & 16:
            n += 4 + 4 * struct.unpack("!H", p[n + 2:n + 4])[0]
        end = len(p) - (p[-1] if p[0] & 32 else 0)
        pcm = array.array("h", [self.dec[b] for b in p[n:end]])
        power = sum(x * x for x in pcm)
        self.far_level[0] += power
        self.far_level[1] += len(pcm)
        if pcm and power / len(pcm) > 300 ** 2:
            self.far_until = time.monotonic() + 0.25
        try:
            os.write(self.out.stdin.fileno(), pcm.tobytes())
        except BlockingIOError:
            self.dropped += 1                  # player is behind: skip instead of adding delay
        except BrokenPipeError:
            print("voice: the player stopped")
            self.out = None

    def tick(self):
        """Sends one packet every 20 ms; returns seconds until the next one."""
        now = time.monotonic()
        if self.ring and self.out and now >= self.ring_next:
            if now - self.last_far > 0.5:      # the network sends no tone: make our own
                k = self.ring_pos % 300
                try:
                    os.write(self.out.stdin.fileno(), TONE[k * 320:(k + 1) * 320] if k < 50 else bytes(320))
                    self.ring_pos += 1         # not when the player is still starting
                except (BlockingIOError, BrokenPipeError):
                    pass
            self.ring_next = max(self.ring_next + 0.02, now - 0.1)
        if not self.remote:
            return 0.01 if self.ring else 0.2
        if now - self.next > 0.5:              # we were held up: do not send a burst
            self.next = now
        while now >= self.next:
            if self.frames:
                payload = self.frames.popleft()
            elif not self.talk or now - self.fresh > 0.1:
                payload = self.silence         # no microphone: keep the stream alive
                self.empty += self.talk
            else:
                return 0.005                   # the next one is about to come
            head = struct.pack("!BBHII", 0x80, (0x80 if self.tx == 0 else 0) | self.pt,
                               self.seq & 0xffff, self.ts & 0xffffffff, self.ssrc)
            try:
                self.s.sendto(head + payload, self.remote)
            except OSError as e:
                print("voice: send failed: %s" % e.strerror)
            self.seq, self.ts, self.tx = self.seq + 1, self.ts + FRAME, self.tx + 1
            self.next += 0.02
        return max(0.001, self.next - now)

    def report(self):
        def db(v):
            r = "-" if not v[1] else audio.show(None if not v[0] else
                                                10 * audio.math.log10(v[0] / v[1] / 32768.0 ** 2))
            v[0] = v[1] = 0
            return r
        print("voice: received %d (level %s, lost %d), sent %d (microphone %s, %d without microphone), skipped %d"
              % (self.rx, db(self.far_level), self.lost, self.tx, db(self.mic_level), self.empty, self.dropped))

    def stop(self):
        for p in (self.mic, self.out):
            if p:
                p.terminate()
                p.wait()
        self.mic = self.out = None

    def summary(self):
        print("SUMMARY voice packets: received %d, sent %d (%d without microphone), lost on the way in %d, skipped %d"
              % (self.rx, self.tx, self.empty, self.lost, self.dropped))
