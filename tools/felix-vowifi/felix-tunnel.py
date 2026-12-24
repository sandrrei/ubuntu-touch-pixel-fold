#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# The IKEv2/EAP-AKA tunnel to the operator's ePDG (felix-swu.py + SWu-IKEv2),
# kept up, with the inner address on tun1 in the network namespace "ims".
# Also applies the P-CSCF's own IPsec (imsesp.py) to the protected SIP ports.
# Started by felix-vowifid, not by hand.

import importlib.util
import multiprocessing
import os
import signal
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HOLD = int(os.environ.get("FELIX_HOLD", "600"))
KEEPALIVE = 20
ENV_FILE = os.environ.get("FELIX_ENV_FILE", "/run/felix-ims.env")
sys.path.insert(0, os.path.join(HERE, "vendor"))
sys.path.insert(0, HERE)
import imsesp                                 # needs vendor/ (cryptography)


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


load("felix_swu", "felix-swu.py")             # oFono SIM hooks, no main()
S = sys.modules["swu_emulator"]               # the module it has patched
# felix-swu.py replaced state_connected; take the original from a second copy
upstream_connected = load("swu_upstream", "swu_emulator.py").swu.state_connected


# ESP offers. SWu puts AES-GCM-8 first; MEO accepts it but passes no traffic
# with it (tested 2026-12-22). So offer only AES-CBC.
ESP = os.environ.get("FELIX_ESP", "cbc")
CBC = [[[S.ESP, 4], [S.ENCR, S.ENCR_AES_CBC, [S.KEY_LENGTH, bits]], [S.INTEG, integ], [S.ESN, S.ESN_NO_ESN]]
       for bits, integ in ((128, S.AUTH_HMAC_SHA2_256_128), (256, S.AUTH_HMAC_SHA2_256_128),
                           (128, S.AUTH_HMAC_SHA1_96), (256, S.AUTH_HMAC_SHA1_96))]
orig_child = S.swu.set_sa_list_child
S.swu.set_sa_list_child = lambda self, lst: orig_child(self, CBC if ESP == "cbc" else lst)


def sh(cmd):
    rc = subprocess.call(cmd, shell=True)
    print("cmd: %s%s" % (cmd, "" if rc == 0 else "   -> FAILED %d" % rc))


def describe(p):
    """One short line for an inner IP packet."""
    if not p or p[0] >> 4 != 4 or len(p) < 20:
        return "non-IPv4, %d bytes" % len(p or b"")
    ihl = (p[0] & 15) * 4
    src, dst = socket.inet_ntoa(p[12:16]), socket.inet_ntoa(p[16:20])
    proto, l4 = p[9], p[ihl:]
    if (p[6] & 31) << 8 | p[7]:
        what = "fragment (not the first)"
    elif proto == 1 and len(l4) >= 2:
        what = "ICMP type %d code %d" % (l4[0], l4[1])
    elif proto == 6 and len(l4) >= 14:
        flags = "".join(c for i, c in enumerate("FSRPAU") if l4[13] >> i & 1)
        what = "TCP %d>%d [%s]" % (l4[0] << 8 | l4[1], l4[2] << 8 | l4[3], flags)
    elif proto == 17 and len(l4) >= 8:
        what = "UDP %d>%d" % (l4[0] << 8 | l4[1], l4[2] << 8 | l4[3])
    else:
        what = "proto %d" % proto
    return "%s > %s %s, %d bytes" % (src, dst, what, len(p))


ims_sas = imsesp.SAs()     # each ESP worker process gets its own copy
media = {}


def quiet(p):
    """True for most voice packets: only the first 3 and every 250th get a line."""
    if not p or len(p) < 28 or p[0] >> 4 != 4 or p[9] != 17:
        return False
    ihl = (p[0] & 15) * 4
    a, b = p[ihl] << 8 | p[ihl + 1], p[ihl + 2] << 8 | p[ihl + 3]
    if 5060 <= a <= 5064 or 5060 <= b <= 5064:
        return False
    n = media[a, b] = media.get((a, b), 0) + 1
    return n > 3 and n % 250 != 0


orig_encap = S.swu.encapsulate_esp_packet
orig_decap = S.swu.decapsulate_esp_packet


def encap(self, packet, *a):
    wrapped, note = ims_sas.protect(packet)
    out = orig_encap(self, wrapped, *a) if wrapped else None
    if out and not note and quiet(packet):
        return out
    print("ESP out  %s%s%s" % (describe(packet), "  [%s]" % note if note else "", "" if out else "   NOT SENT"))
    return out


def decap(self, packet, *a):
    try:
        inner = orig_decap(self, packet, *a)
    except Exception as e:
        print("ESP in   DECRYPT FAILED (%s: %s), %d bytes" % (type(e).__name__, e, len(packet)))
        return None
    if not inner:
        return None
    plain, note = ims_sas.unprotect(inner)
    if plain and not note and quiet(plain):
        return plain
    print("ESP in   %s%s%s" % (describe(plain or inner), "  [%s]" % note if note else "",
                               "" if plain else "   DROPPED"))
    return plain


class LoggedSocket:
    """socket_nat, but every datagram that arrives leaves a line."""

    def __init__(self, sock, spi):
        self._sock, self._spi = sock, spi

    def __getattr__(self, name):
        return getattr(self._sock, name)

    def fileno(self):
        return self._sock.fileno()

    def recvfrom(self, n):
        data, addr = self._sock.recvfrom(n)
        if data[:4] == b"\0\0\0\0":
            kind = "IKE"
        elif data[:4] == self._spi:
            kind = "ESP (our SPI)"
        elif len(data) == 1:
            kind = "NAT keepalive"
        else:
            kind = "UNKNOWN, starts %s" % data[:4].hex()
        if kind.startswith("ESP"):             # logged as "ESP in" after decryption
            return data, addr
        print("UDP in   from %s:%d, %d bytes, %s" % (addr[0], addr[1], len(data), kind))
        return data, addr


def keepalive_loop(sock, addr):
    # RFC 3948: one 0xFF byte from the tunnel's own port keeps its NAT entry.
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    first = True
    while True:
        try:
            sock.sendto(b"\xff", addr)
            if first:
                print("keepalive: first one sent from port %d to %s:%d, then every %d s"
                      % (sock.getsockname()[1], addr[0], addr[1], KEEPALIVE))
                first = False
        except OSError as e:
            print("keepalive failed: %s" % e)
        time.sleep(KEEPALIVE)


def set_routes(self):
    self.tunnel = self.open_tun(1)
    ns, dev = self.netns_name, self.tun_device
    sh("ip netns add %s" % ns)
    sh("ip link set dev %s netns %s" % (dev, ns))
    # IPv4-only tunnel: no IPv6 router solicitations into it
    sh("ip netns exec %s sysctl -qw net.ipv6.conf.all.disable_ipv6=1" % ns)
    for cmd in ("link set dev lo up",
                "link set dev %s mtu 1320 up" % dev,
                "addr add %s/32 dev %s" % (self.ip_address_list[0], dev),
                "route add default dev %s" % dev):
        sh("ip -n %s %s" % (ns, cmd))
    with open(ENV_FILE + ".tmp", "w") as f:
        f.write("IMS_IP=%s\nPCSCF=%s\n" % (self.ip_address_list[0],
                                          " ".join(self.pcscf_address_list)))
    os.rename(ENV_FILE + ".tmp", ENV_FILE)     # run.sh waits for this file


def delete_routes(self):
    sh("ip netns del %s" % self.netns_name)


orig_delete = S.swu.state_delete


def state_delete(self, initiator, kill=True):
    if not initiator:
        inner = self.decoded_payload[0][1] if self.decoded_payload else []
        if not any(p[0] == S.D for p in inner):
            # empty INFORMATIONAL = the ePDG checks if we are alive
            self.send_data(self.answer_INFORMATIONAL_delete())
            print("answered the ePDG's liveness check")
            return None
        print("*** THE ePDG SENT A DELETE ***")
    return orig_delete(self, initiator, kill)


def connected(self):
    print("=== IKE_AUTH OK: tunnel to the ePDG is up ===")
    for name in ("ip_address_list", "pcscf_address_list",
                 "pcscfv6_address_list", "dns_address_list"):
        print("%-22s %s" % (name, getattr(self, name, None)))
    print("ESP negotiated: %s key %s, %s; NAT traversal %s" % (
        {S.ENCR_AES_GCM_8: "AES-GCM-8", S.ENCR_AES_CBC: "AES-CBC"}.get(
            self.negotiated_encryption_algorithm_child, "?"),
        getattr(self, "negotiated_encryption_algorithm_key_size_child", "?"),
        {S.NONE: "no integ", S.AUTH_HMAC_SHA2_256_128: "HMAC-SHA2-256-128",
         S.AUTH_HMAC_SHA1_96: "HMAC-SHA1-96"}.get(self.negotiated_integrity_algorithm_child, "?"),
        self.userplane_mode != S.ESP_PROTOCOL))
    if not self.ip_address_list:
        print("No inner IPv4 address, nothing to do.")
        os._exit(4)
    signal.signal(signal.SIGALRM, lambda *a: (print("HOLD %d s over" % HOLD),
                                              self.state_delete(True)))
    signal.alarm(HOLD)
    if self.userplane_mode == S.ESP_PROTOCOL:
        print("No NAT: plain ESP, no keepalive needed.")
    else:
        multiprocessing.Process(target=keepalive_loop, daemon=True,
                                args=(self.socket_nat, self.server_address_nat)).start()
        self.socket_nat = LoggedSocket(self.socket_nat, self.spi_init_child)
    return upstream_connected(self)            # routes, ESP workers, main loop


orig_rekey = S.swu.state_epdg_create_sa


def rekey(self):
    print("*** THE ePDG ASKS FOR NEW KEYS ***")
    return orig_rekey(self)


S.swu.state_epdg_create_sa = rekey
S.swu.encapsulate_esp_packet = encap
S.swu.decapsulate_esp_packet = decap
S.swu.set_routes = set_routes
S.swu.delete_routes = delete_routes
S.swu.state_delete = state_delete
S.swu.state_connected = connected

if __name__ == "__main__":
    S.main()
