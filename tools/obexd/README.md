# obexd for felix: contacts to car kits (PBAP)

Car radios could list the phone's contacts but not download them: the radio's
request for `/telecom/pb.vcf` failed in obexd with a random error code
(`open(/telecom/pb.vcf): Unknown error 256` / `987136`, `Internal Server
Error`), while the listing (`x-bt/vcard-listing`, 32 KB) worked.

BlueZ 5.72 to 5.85 (Ubuntu Touch 24.04 ships 5.85-4ubports1), `obexd/plugins/phonebook-ebook.c`:
`phonebook_pull()` does not set `*err = 0` on success, so `vobject_pull_open()`
reads an uninitialised error code and gives up when it happens to be
negative. Current BlueZ sets it; `0001-obexd-phonebook-ebook-set-err-on-success.patch`
backports that.

## Build

Needs Docker with arm64 emulation (qemu-user-static / binfmt):

    ./build.sh

Builds in an Ubuntu 24.04 arm64 container (libraries from noble with
repo.ubports.com pinned) from upstream BlueZ at the version Ubuntu Touch ships
(`./build.sh 5.85`; repo.ubports.com has no source packages), configured for
obexd like the Ubuntu package (`--with-phonebook=ebook`), and builds only
`obexd`. Output: `out/obexd`, `out/VERSION` (compare with `dpkg -l bluez` on
the phone).

## Install on the phone

    adb push out/obexd /tmp/
    # on the phone
    sudo mount -o remount,rw /
    [ -f /usr/libexec/bluetooth/obexd.orig ] || sudo cp -a /usr/libexec/bluetooth/obexd /usr/libexec/bluetooth/obexd.orig
    sudo install -m 755 /tmp/obexd /usr/libexec/bluetooth/obexd
    sudo mount -o remount,ro /
    systemctl --user restart obex

Undo: install `obexd.orig` back the same way. A bluez package upgrade also
replaces it.
