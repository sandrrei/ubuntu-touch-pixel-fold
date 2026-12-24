#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Tries the service by hand, without the Phone app and without installing it.
# From the folder "service" of the kit that build.sh makes:
#   sudo bash run.sh           start; VoLTE goes off and comes back at the end
#   sudo bash run.sh restore   put VoLTE and sound back after a crash
set -u
cd "$(dirname "$0")" || exit 1
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
if [ "${1:-}" = restore ]; then
  pkill -TERM -f "python3 ./felix-vowifi[d]" && sleep 15
  ip -4 rule del pref 5190 2>/dev/null
  python3 worker.py restore; exec python3 lte-ims.py restore
fi
[ $# = 0 ] || { sed -n '3,7p' run.sh; exit 1; }
[ -d vendor ] || { echo "vendor/ is missing: build.sh makes it"; exit 1; }
[ ! -S /run/felix-vowifi.sock ] || { echo "the service is already running (sudo felix-vowifi off)"; exit 1; }
export PYTHONUNBUFFERED=1
LOG=result-service-$(date +%Y%m%d-%H%M%S).log
: > "$LOG"; [ -n "${SUDO_UID:-}" ] && chown "$SUDO_UID:${SUDO_GID:-$SUDO_UID}" "$LOG"
# own session: Ctrl-C and a dropped terminal end the client, and that ends the call
setsid python3 ./felix-vowifid >> "$LOG" 2>&1 &
S=$!
trap : INT HUP TERM
for _ in $(seq 50); do [ -S /run/felix-vowifi.sock ] && break; sleep 0.1; done
python3 vowifi-cli.py
kill -TERM $S 2>/dev/null
while kill -0 $S 2>/dev/null; do wait $S 2>/dev/null; done
echo; grep -q "REGISTERED over" "$LOG" || cat "$LOG"
echo "Finished. Log: $PWD/$LOG"
