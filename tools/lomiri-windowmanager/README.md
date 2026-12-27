# Lomiri WindowManager: "Restart" needed two tries

With applications open, "Restart" from the power menu only restarted Lomiri; the second try
restarted the phone. `TopLevelWindowModel::closeAllWindows()` went over the window model while
closing, and closing a window without a surface deletes it at once: use after free, SIGSEGV.
Upstream bug, also in `main` (2026-11-28). "Power off" uses the same function.

    ./build.sh                               # ThinkPad: out/libwindowmanager-qml.so
    adb push . /home/phablet/lwm             # ThinkPad
    sh ~/lwm/install-fold.sh [undo]          # Fold, then: sudo reboot

2026-12-27: one restart with applications open tested on the development phone, at the first
try. "Power off" not tested. A UBports update of Lomiri replaces the file.
