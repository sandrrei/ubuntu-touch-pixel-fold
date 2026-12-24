# SPDX-License-Identifier: GPL-3.0-only
# Alarms that wake the phone, wake locks and a count of the time awake.
import ctypes
import errno
import os
import time

libc = ctypes.CDLL("libc.so.6", use_errno=True)
CLOCK_BOOTTIME, CLOCK_BOOTTIME_ALARM = 7, 9


class ITimerSpec(ctypes.Structure):
    _fields_ = [("interval", ctypes.c_long * 2), ("value", ctypes.c_long * 2)]


class Alarm:
    """One-shot timer for select(); goes on, and wakes the phone, in suspend."""

    def __init__(self):
        flags = os.O_NONBLOCK | os.O_CLOEXEC
        self.wakes = True
        self.fd = libc.timerfd_create(CLOCK_BOOTTIME_ALARM, flags)
        if self.fd < 0 and ctypes.get_errno() in (errno.EPERM, errno.EINVAL, errno.EOPNOTSUPP):
            self.wakes = False
            self.fd = libc.timerfd_create(CLOCK_BOOTTIME, flags)
        if self.fd < 0:
            raise OSError(ctypes.get_errno(), "timerfd_create")

    def fileno(self):
        return self.fd

    def set(self, seconds):
        spec = ITimerSpec()
        ns = max(int(seconds * 1e9), 1000000)
        spec.value[0], spec.value[1] = ns // 10 ** 9, ns % 10 ** 9
        if libc.timerfd_settime(self.fd, 0, ctypes.byref(spec), None) < 0:
            raise OSError(ctypes.get_errno(), "timerfd_settime")

    def clear(self):
        try:
            os.read(self.fd, 8)
        except BlockingIOError:
            pass


class WakeLock:
    def __init__(self, name="felix-vowifi", timeout=20):
        self.name, self.timeout = name, timeout

    @staticmethod
    def _write(what, text):
        try:
            with open("/sys/power/" + what, "w") as f:
                f.write(text)
        except OSError:
            pass

    def __enter__(self):
        self._write("wake_lock", "%s %d" % (self.name, self.timeout * 10 ** 9))

    def __exit__(self, *a):
        self._write("wake_unlock", self.name)


def number(path):
    try:
        with open(path) as f:
            return int(f.read())
    except (OSError, ValueError):
        return None


def boottime():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class Meter:
    def __init__(self):
        self.first = self.last = self.now()

    @staticmethod
    def now():
        return (boottime(), time.clock_gettime(time.CLOCK_MONOTONIC),
                number("/sys/power/suspend_stats/success"),
                number("/sys/class/power_supply/battery/capacity"))

    @staticmethod
    def text(a, b):
        up, awake = b[0] - a[0], b[1] - a[1]
        n = "?" if None in (a[2], b[2]) else b[2] - a[2]
        return "%d min, awake %d s (%.0f%%), suspended %s times, battery %s%% -> %s%%" % (
            up / 60, awake, 100 * awake / max(up, 0.001), n, "?" if a[3] is None else a[3],
            "?" if b[3] is None else b[3])

    def line(self):
        prev, self.last = self.last, self.now()
        return self.text(prev, self.last)

    def total(self):
        return self.text(self.first, self.now())
