#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Microphone and earpiece/speaker of the Fold for a software call, through the
# PulseAudio of the phablet user (pactl, parec, pacat).
#   audio.py test                 record 4 s and play it back, in 3 set-ups
#   audio.py setup earpiece|speaker   choose and check the set-up for a call
#   audio.py restore              put back profile and ports
import array
import json
import math
import os
import pwd
import re
import subprocess
import sys
import time

STATE = "/run/felix-audio.json"
RATE = 8000
USER = pwd.getpwnam(os.environ.get("FELIX_AUDIO_USER", "phablet"))
RUN = "/run/user/%d" % USER.pw_uid
# run as phablet directly: runuser takes 2 s to end its program
AS_USER = {"user": USER.pw_uid, "group": USER.pw_gid, "cwd": "/",
           "extra_groups": os.getgrouplist(USER.pw_name, USER.pw_gid),
           "env": {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C", "HOME": USER.pw_dir,
                   "XDG_RUNTIME_DIR": RUN, "PULSE_SERVER": "unix:%s/pulse/native" % RUN}}
FORMAT = ["--raw", "--format=s16le", "--rate=%d" % RATE, "--channels=1"]


def pactl(*a):
    r = subprocess.run(["pactl"] + list(a), capture_output=True, text=True, timeout=15, **AS_USER)
    if r.returncode:
        print("audio: pactl %s: %s" % (" ".join(a), r.stderr.strip() or "failed"))
    return r.stdout if r.returncode == 0 else ""


def objects(kind):
    """[{name, active, choices, volume, mute}] of the cards, sinks or sources."""
    out = []
    for block in re.split(r"(?m)^(?:Card|Sink|Source) #\d+\n", pactl("list", kind))[1:]:
        get = lambda k: (re.search(r"(?m)^\s*%s: (.*)$" % k, block) or [0, ""])[1].strip()
        head = "Profiles:" if kind == "cards" else "Ports:"
        m = re.search(r"(?m)^(\s*)%s\n((?:\1\s+.*\n?)+)" % head, block)
        names = re.findall(r"(?m)^\s+(\S+): ", m.group(2)) if m else []
        out.append({"name": get("Name"), "choices": names, "volume": get("Volume"), "mute": get("Mute"),
                    "active": get("Active Profile" if kind == "cards" else "Active Port")})
    return out


def pick(items, *prefixes):
    for p in prefixes:
        for i in items:
            if i["name"].startswith(p) and not i["name"].endswith(".monitor"):
                return i
    return None


def devices():
    return (pick(objects("cards"), "droid_card.primary", "droid_card"),
            pick(objects("sinks"), "sink.primary_output", "sink.primary", "sink.droid"),
            pick(objects("sources"), "source.primary_input", "source.primary", "source.droid"))


def save_state():
    if os.path.exists(STATE):                  # never overwrite one left by a crash
        return
    card, sink, source = devices()
    with open(STATE, "w") as f:
        json.dump({"card": card and [card["name"], card["active"]],
                   "sink": sink and [sink["name"], sink["active"]],
                   "source": source and [source["name"], source["active"]]}, f)


def restore():
    if not os.path.exists(STATE):
        return
    with open(STATE) as f:
        old = json.load(f)
    for key, cmd in (("card", "set-card-profile"), ("sink", "set-sink-port"), ("source", "set-source-port")):
        if old.get(key) and old[key][1]:
            pactl(cmd, *old[key])
    os.unlink(STATE)
    print("audio: restored (profile %s)" % (old["card"][1] if old.get("card") else "-"))


def configure(profile, output):
    """Returns (sink, source) names."""
    card = devices()[0]
    if card and profile in card["choices"] and card["active"] != profile:
        pactl("set-card-profile", card["name"], profile)
        time.sleep(0.5)
    card, sink, source = devices()
    if not sink or not source:
        raise RuntimeError("no primary sink or source in PulseAudio")
    port = next((p for p in sink["choices"] if output in p), None)
    if port:
        pactl("set-sink-port", sink["name"], port)
    mic = next((p for w in ("builtin", "built-in", "mic") for p in source["choices"]
                if w in p.lower() and "headset" not in p and "back" not in p), None)
    if mic and "voice" not in source["active"]:
        pactl("set-source-port", source["name"], mic)
    _, k, m = devices()
    print("audio: profile %s, output %s port %s volume %s mute %s, microphone %s port %s mute %s"
          % (card["active"] if card else "-", k["name"], k["active"] or "-",
             (re.search(r"\d+%", k["volume"]) or ["?"])[0], k["mute"], m["name"], m["active"] or "-", m["mute"]))
    return k["name"], m["name"]


def recorder(source):
    return subprocess.Popen(["parec"] + FORMAT + ["--latency-msec=20", "-d", source],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, **AS_USER)


def player(sink):
    return subprocess.Popen(["pacat", "--playback"] + FORMAT
                            + ["--latency-msec=60", "--property=media.role=phone", "-d", sink],
                            stdin=subprocess.PIPE, **AS_USER)


def level(pcm):
    """RMS in dB below full scale; None for digital silence."""
    a = array.array("h", pcm[:len(pcm) // 2 * 2])
    s = sum(x * x for x in a)
    return 10 * math.log10(s / len(a) / 32768.0 ** 2) if s else None


def show(db):
    return "SILENCE (all zero)" if db is None else "%.0f dB" % db


def record(source, seconds):
    p = recorder(source)
    os.set_blocking(p.stdout.fileno(), False)
    data, end = b"", time.time() + seconds + 4     # the first sound may take a while
    while time.time() < end and len(data) < seconds * RATE * 2:
        data += p.stdout.read() or b""
        time.sleep(0.02)
    p.terminate()
    p.wait()
    return data


def play(sink, pcm):
    p = player(sink)
    try:
        p.communicate(pcm, timeout=len(pcm) / 2 / RATE + 5)
    except subprocess.TimeoutExpired:
        p.kill()
        print("audio: playback did not finish")


def beep(ms, freq=1000):
    return array.array("h", [int(8000 * math.sin(2 * math.pi * freq * i / RATE))
                             for i in range(RATE * ms // 1000)]).tobytes()


def setup(output):
    save_state()
    for profile in ("communication", "default"):
        sink, source = configure(profile, output)
        data = record(source, 1)
        db = level(data)
        print("audio: microphone check, %d ms captured, level %s" % (len(data) / 2 / RATE * 1000, show(db)))
        if len(data) > RATE // 2 and db is not None:
            return {"sink": sink, "source": source, "profile": profile, "output": output}
    raise RuntimeError("the microphone gives no sound with either profile")


def test():
    save_state()
    try:
        card, sink, source = devices()
        for what, d in (("card", card), ("sink", sink), ("source", source)):
            print("audio: %s %s: active %s, choices %s" % (
                (what, d["name"], d["active"], ", ".join(d["choices"])) if d else (what, "NOT FOUND", "-", "-")))
        for n, (profile, output) in enumerate((("default", "speaker"), ("communication", "earpiece"),
                                               ("communication", "speaker")), 1):
            print("=== TEST %d: profile %s, %s" % (n, profile, output.upper()))
            if output == "earpiece":
                print("    (put the phone to your ear)")
            sink, source = configure(profile, output)
            time.sleep(2 if output == "earpiece" else 0.5)
            play(sink, beep(300))
            print(">>> SPEAK NOW, 4 seconds")
            data = record(source, 4)
            print("audio: captured %d ms, level %s" % (len(data) / 2 / RATE * 1000, show(level(data))))
            print(">>> you should hear yourself now")
            play(sink, beep(100, 600) + data)
    finally:
        restore()


if __name__ == "__main__":
    try:
        cmd = sys.argv[1]
        if cmd == "test":
            test()
        elif cmd == "restore":
            restore()
        elif cmd == "setup":
            with open(os.environ["FELIX_AUDIO_CHOICE"], "w") as f:
                json.dump(setup(sys.argv[2]), f)
    except (RuntimeError, OSError, subprocess.SubprocessError) as e:
        sys.exit("audio: %s" % e)
