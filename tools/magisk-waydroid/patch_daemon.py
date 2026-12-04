#!/usr/bin/env python3
# felix: let Zygisk talk to magiskd when the system has no SELinux (Waydroid).
#
# magiskd only accepts Zygisk requests from a client whose SELinux context is
# u:r:zygote:s0. Waydroid runs Android without SELinux, so every app process
# got "Accessed denied" and Zygisk stayed disabled. Without SELinux there is
# no context to check; accept Zygisk requests from root clients instead (the
# zygote and its children before they drop privileges are root).
import sys
p = sys.argv[1]
s = open(p).read()
old = 'let is_zygote = &context == "u:r:zygote:s0";'
new = ('let is_zygote = &context == "u:r:zygote:s0"\n'
       '            || (is_root && !std::path::Path::new("/sys/fs/selinux/enforce").exists());')
if s.count(old) != 1:
    sys.exit("patch_daemon: expected line not found in " + p)
open(p, "w").write(s.replace(old, new))
print("patched", p)
