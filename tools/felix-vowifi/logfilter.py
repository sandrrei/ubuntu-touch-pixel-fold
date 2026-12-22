#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Adds the time to each line and hides IMSI, IMEI, keys, phone numbers and
# SIP nonces, on screen and in the result file.
import datetime
import os
import re
import signal
import sys

for s in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM):
    signal.signal(s, signal.SIG_IGN)       # stay until run.sh has cleaned up
out = open(sys.argv[1], "w")
imsi, imei = os.environ["FELIX_IMSI"], os.environ.get("FELIX_IMEI", "")
rules = [(re.compile(re.escape(imsi)), "<IMSI>")]
if len(imei) >= 14:
    rules.append((re.compile(re.escape(imei[:14]) + r"\d{0,2}"), "<IMEI>"))
    rules.append((re.compile(re.escape(imei[:8] + "-" + imei[8:14])), "<IMEI>"))
rules += [(re.compile(r"\bb'(?:[^'\\]|\\.)*'|\bb\"(?:[^\"\\]|\\.)*\""), "b'..'"),
          (re.compile(r'(nonce|auts)="[^"]+"'), r'\1="<hidden>"'),
          (re.compile(r"\b(?:\+|00)?351\d{9}\b|\+\d{9,15}\b|\b\d{9}(?=@)"), "<number>"),
          (re.compile(r"[0-9A-Fa-f]{16,}"), "<hex>")]
rules += [(re.compile(r"imei:[\d-]+"), "imei:<hidden>"),
          (re.compile(r'(<- (?:From|To|P-Asserted-Identity|P-Preferred-Identity|Contact|Diversion|History-Info): *)[^<:\s][^<:]*<'), r"\1<name> <")]
number = re.compile(r"(?<![\d.])(?:00)?\d{9,15}(?![\d.])")
dial = os.environ.get("FELIX_DIAL", "")
if dial:
    rules.append((re.compile(re.escape(dial) + "|" + re.escape(re.sub(r"^\+351", "", dial))), "<dialled>"))
for raw in sys.stdin.buffer:
    line = raw.decode(errors="replace").rstrip("\r\n")
    if not line.strip() or "CryptographyDeprecationWarning" in line or "self.pn" in line:
        continue
    for rx, new in rules:
        line = rx.sub(new, line)
    if re.search(r"tel:|sips?:|charging|icid", line, re.I):    # callers' numbers in any form
        line = number.sub("<number>", line)
    line = datetime.datetime.now().strftime("%H:%M:%S.%f")[:12] + " " + line
    out.write(line + "\n")
    out.flush()
    try:
        print(line, flush=True)
    except OSError:
        pass
