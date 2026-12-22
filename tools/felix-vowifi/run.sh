#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-only
# Calls over Wi-Fi (VoWiFi), made or received, with the Fold's own sound. TEST TOOL.
#   sudo bash run.sh call 9XXXXXXXX [speaker]   CALL this number
#   sudo bash run.sh earpiece|speaker           wait 2 min for a call, answer it
#   sudo bash run.sh audio                      sound test, no call
#   sudo bash run.sh restore                    put VoLTE and sound back
# Only normal numbers (9 digits, or +country...): emergency, short and premium
# numbers are refused. The call is charged like any other. VoLTE is off during
# the test and comes back at the end. Ctrl+C hangs up and cleans up.
# Made for MEO (Portugal, 268 06): the operator is fixed here and in imsreg.py.
set -u
cd "$(dirname "$0")" || exit 1
MODE=${1:-help}
export FELIX_DIAL=${FELIX_DIAL:-} FELIX_OUTPUT=${FELIX_OUTPUT:-earpiece}
if [ "$MODE" = call ] && [ -z "${FELIX_INNER:-}" ]; then
  N=$(printf '%s' "${2:-}" | tr -d ' .()-'); N=${N/#00/+}
  case "$N" in [2-9]*) N=+351$N ;; esac
  if [[ $N == +351* ]]; then
    [[ $N =~ ^\+351[2-589][0-9]{8}$ ]] || { echo "Number refused: 9 digits, no emergency, short or premium (6.., 7..) numbers."; exit 1; }
  else
    [[ $N =~ ^\+[1-9][0-9]{8,14}$ ]] || { echo "Number refused: use 9 digits or +country number."; exit 1; }
  fi
  FELIX_DIAL=$N
  case "${3:-earpiece}" in earpiece|speaker) FELIX_OUTPUT=${3:-earpiece} ;; *) echo "speaker or earpiece?"; exit 1 ;; esac
fi
[ "$MODE" = speaker ] && FELIX_OUTPUT=speaker
case "$MODE" in call|audio|earpiece|speaker|restore) ;; *) sed -n '3,12p' run.sh; exit 1 ;; esac
[ "$(id -u)" = 0 ] || { echo "Run with sudo."; exit 1; }
if [ "$MODE" = restore ]; then python3 audio.py restore; exec python3 lte-ims.py restore; fi
for c in pactl parec pacat; do command -v $c >/dev/null || { echo "$c not found"; exit 1; }; done

if [ -z "${FELIX_INNER:-}" ]; then
  prop() { gdbus call --system --dest org.ofono --object-path /ril_0 --method "$1.GetProperties" \
           | grep -o "'$2': <'[0-9]*'>" | grep -o "[0-9]\{14,\}"; }
  FELIX_IMSI=$(prop org.ofono.SimManager SubscriberIdentity)
  FELIX_IMEI=$(prop org.ofono.Modem Serial)
  [ -n "$FELIX_IMSI" ] || { echo "No IMSI from oFono /ril_0"; exit 1; }
  export FELIX_IMSI FELIX_IMEI FELIX_INNER=1 PYTHONUNBUFFERED=1
  LOG=result-$MODE-$(date +%Y%m%d-%H%M%S).log
  : > "$LOG"; [ -n "${SUDO_UID:-}" ] && chown "$SUDO_UID:${SUDO_GID:-$SUDO_UID}" "$LOG"
  # own session: a dropped terminal does not reach it. Python resets the
  # signals that bash ignores in background jobs.
  setsid python3 -c 'import os, signal, sys
for s in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM): signal.signal(s, signal.SIG_DFL)
os.execvp("bash", ["bash", "-c", "trap : INT TERM; bash ./run.sh \"$1\" 2>&1 | python3 logfilter.py \"$2\"", "kit"] + sys.argv[1:])' \
    "$MODE" "$LOG" </dev/null >/dev/null 2>&1 &
  JOB=$!
  trap 'echo "stopping, cleaning up ..."; kill -INT -- -$JOB' INT
  tail -n +1 -f --pid="$JOB" "$LOG" &
  T=$!
  while kill -0 "$JOB" 2>/dev/null; do wait "$JOB" 2>/dev/null; done
  wait "$T" 2>/dev/null
  echo; echo "Finished. Send me: $PWD/$LOG"
  exit 0
fi

export FELIX_AUDIO_CHOICE=/run/felix-audio-choice.json
if [ "$MODE" = audio ]; then echo "sound test, $(date '+%F %T')"; exec python3 audio.py test; fi

TPID=; LTE=; FIFO=/run/felix-ims.fifo; ENVF=/run/felix-ims.env
stop_tunnel() {
  if [ -n "$TPID" ] && kill -0 "$TPID" 2>/dev/null; then
    echo q >&9
    for _ in $(seq 20); do kill -0 "$TPID" 2>/dev/null || break; sleep 0.5; done
    if kill -0 "$TPID" 2>/dev/null; then
      echo "tunnel did not stop by itself, killing it"
      pkill -KILL -P "$TPID"; kill -KILL "$TPID"
    fi
  fi
  TPID=
  ip netns list | grep -qw ims && ip netns del ims
  rm -f "$FIFO" "$ENVF" /run/felix-sa.json /run/felix-sa.json.tmp
}
cleanup() {
  trap '' INT HUP TERM; trap - EXIT
  echo "--- cleanup"
  stop_tunnel
  python3 audio.py restore
  rm -f "$FELIX_AUDIO_CHOICE"
  [ -n "$LTE" ] && python3 lte-ims.py restore
  echo "--- end"
}
die() { echo "STOP: $*"; exit 1; }
alive() { kill -0 "$TPID" 2>/dev/null; }

echo "felix-vowifi, $(date '+%F %T %Z')"
[ -f swu_emulator.py ] && [ -d vendor ] || die "swu_emulator.py or vendor/ missing: make the package with build.sh"
[ -c /dev/net/tun ] || die "/dev/net/tun missing"
ip netns list 2>/dev/null | grep -qw ims && die "netns 'ims' exists (old run?): sudo ip netns del ims"
NAME=epdg.epc.mnc006.mcc268.pub.3gppnetwork.org
EPDG=$(getent ahostsv4 "$NAME" | awk 'NR==1{print $1}')
[ -n "$EPDG" ] || die "cannot resolve $NAME"
ROUTE=$(ip -4 route get "$EPDG")
DEV=$(echo "$ROUTE" | sed -n 's/.* dev \([^ ]*\).*/\1/p')
SRC=$(echo "$ROUTE" | sed -n 's/.* src \([^ ]*\).*/\1/p')
case "$DEV" in wlan*) ;; *) die "the ePDG would be reached over '$DEV', not Wi-Fi" ;; esac
echo "ePDG $EPDG via $DEV, source $SRC"

trap cleanup EXIT
trap 'echo "interrupted"; exit 130' INT HUP TERM

echo "--- 0. sound"
python3 audio.py setup "$FELIX_OUTPUT" || die "sound not ready"

echo "--- 1. LTE side"
LTE=1
python3 lte-ims.py off || die "LTE side not ready"

start_tunnel() {
  rm -f "$FIFO" "$ENVF" /run/felix-sa.json; mkfifo -m 600 "$FIFO"; exec 9<>"$FIFO"
  FELIX_SRC="$SRC" python3 felix-tunnel.py \
      -d "$EPDG" -s "$SRC" -a ims -M 268 -N 006 -m ofono -n ims <"$FIFO" 9>&- &
  TPID=$!
  for _ in $(seq 120); do [ -f "$ENVF" ] && break; alive || break; sleep 0.5; done
  [ -f "$ENVF" ] || return 1
  sleep 2
  IMS_IP=$(sed -n 's/^IMS_IP=//p' "$ENVF"); PCSCF=$(sed -n 's/^PCSCF=//p' "$ENVF")
  export IMS_IP PCSCF
  echo "inner IP $IMS_IP, P-CSCF $PCSCF"
}

echo "--- 2. tunnel"
start_tunnel || die "the tunnel did not come up"
echo "--- 3. registration and call"
ip netns exec ims python3 sip-call.py
