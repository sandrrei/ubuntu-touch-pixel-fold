# arm64 build environment matching Ubuntu Touch 24.04-2.x (noble + repo.ubports.com)
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
# Build-only container: the UBports repo is marked trusted instead of importing its key.
# repo.ubports.com has no source indexes, so the bluez source comes from the
# upstream git tag (see build.sh); only the libraries come from the repos.
RUN printf 'deb [trusted=yes] http://repo.ubports.com/ 24.04-2.x main\n' > /etc/apt/sources.list.d/ubports.list \
 && printf 'Package: *\nPin: origin repo.ubports.com\nPin-Priority: 1001\n' > /etc/apt/preferences.d/ubports.pref \
 && apt-get update \
 && apt-get install -y --no-install-recommends build-essential pkg-config autoconf automake libtool \
      git patch ca-certificates python3 \
      libglib2.0-dev libdbus-1-dev libudev-dev libical-dev libreadline-dev libebook1.2-dev
WORKDIR /work
