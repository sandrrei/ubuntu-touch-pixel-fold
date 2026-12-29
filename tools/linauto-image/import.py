#!/usr/bin/python3
"""Puts linauto into the overlay of google-felix, for the Ubuntu Touch image.

  import.py FOLDER|ARCHIVE.tar.gz GOOGLE-FELIX NAME

FOLDER or ARCHIVE is a linauto-ut that works on a phone. Only the files listed here
are taken: never settings, logs, recordings or keys, they hold private data. Mesa
(gl/lib, 200 MB, only for GPU=0) stays out. NAME is written to VERSION: change it for
every new version, or phones keep the old one.
"""
import fnmatch, os, shutil, sys, tarfile, tempfile

TAKE = """
1-check.sh 4-car.sh 9-app.sh car.sh menu.sh gps-check.sh LICENSE README.md
menu.txt stations.txt sizes.js icons.js panel.py net-probe.py test-sound.wav phone.svg radio.svg
CallScreen.qml ContactsSource.qml FullPlayer.qml Gloss.qml Home.qml Keyboard.qml NowPlaying.qml
Position.qml Sound.qml SoundButton.qml Speed.qml StationLogo.qml Tile.qml Weather.qml
car.qml menu.qml phone.qml radio.qml
icons/*.svg weather/*.svg bridge/felix-aa-wireless bridge/selftest.py eq/parec
bin/linauto-session bin/linauto-compositor bin/linauto-hu-sim
gl/libenvfix.so gl/libnohybrisvideo.so gl/libnoscreensaver.so
libs/*.so* qt/lib/*.so* qt/plugins/platforms/*.so qt/plugins/wayland-shell-integration/*.so
qt/plugins/wayland-graphics-integration-client/*.so licenses/*.txt gl/COPYRIGHT.mesa qt/COPYRIGHT.qtwayland gl/*.c eq/parec.c
""".split()
OPTIONAL = {"gps-check.sh", "1-check.sh", "licenses/*.txt", "README.md", "LICENSE", "libs/*.so*",
            "gl/COPYRIGHT.mesa", "qt/COPYRIGHT.qtwayland"}
ARM64 = b"\xb7\x00"


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    src, repo, name = sys.argv[1:]
    dst = os.path.join(repo, "overlay/system/usr/share/felix/linauto-ut")
    if not os.path.isdir(os.path.join(repo, "overlay/system/usr/libexec/felix")):
        sys.exit("not the google-felix repository: " + repo)
    with tempfile.TemporaryDirectory() as tmp:
        if os.path.isfile(src):
            with tarfile.open(src) as t:
                # plain files only: the folder of a phone has links into its own system
                for m in t.getmembers():
                    if m.isfile() and not m.name.startswith("/") and ".." not in m.name.split("/"):
                        t.extract(m, tmp)
            src = tmp if os.path.exists(tmp + "/car.sh") else os.path.join(tmp, "linauto-ut")
        files = [os.path.relpath(os.path.join(r, f), src) for r, _, fs in os.walk(src) for f in fs]
        got, missing = [], []
        for pat in TAKE:
            hit = [f for f in files if fnmatch.fnmatch(f, pat) and f.count("/") == pat.count("/")]
            got += hit
            if not hit and pat not in OPTIONAL:
                missing.append(pat)
        if missing:
            sys.exit("missing in the source, nothing changed: " + " ".join(missing))
        for f in got:
            with open(os.path.join(src, f), "rb") as h:
                head = h.read(20)
            if (head[:4] == b"\x7fELF") and head[18:20] != ARM64:
                sys.exit("not an arm64 file: " + f)
        new = dst + ".new"
        shutil.rmtree(new, ignore_errors=True)
        for f in got:
            p = os.path.join(new, f)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            shutil.copyfile(os.path.join(src, f), p)
            os.chmod(p, 0o755 if f.endswith(".sh") or f.startswith(("bin/", "eq/", "bridge/")) else 0o644)
        with open(new + "/VERSION", "w") as h:
            h.write(name + "\n")
        if os.path.isdir(dst):
            shutil.rmtree(dst)
        os.rename(new, dst)
    size = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(dst) for f in fs)
    print("%d files, %.1f MB in %s" % (len(got) + 1, size / 1e6, dst))
    left = sorted({f.split("/")[0] for f in files} - {f.split("/")[0] for f in got})
    print("left out: " + " ".join(left))


main()
