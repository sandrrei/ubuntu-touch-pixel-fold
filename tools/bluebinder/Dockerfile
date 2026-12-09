# arm64 build environment matching Ubuntu Touch 24.04-2.x (noble + repo.ubports.com)
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
# Build-only container: the UBports repo is marked trusted instead of importing its key.
RUN printf 'deb [trusted=yes] http://repo.ubports.com/ 24.04-2.x main\ndeb-src [trusted=yes] http://repo.ubports.com/ 24.04-2.x main\n' > /etc/apt/sources.list.d/ubports.list \
 && printf 'Package: *\nPin: origin repo.ubports.com\nPin-Priority: 1001\n' > /etc/apt/preferences.d/ubports.pref \
 && apt-get update \
 && apt-get install -y --no-install-recommends build-essential pkg-config dpkg-dev patch git ca-certificates \
      libgbinder-dev libglib2.0-dev libbluetooth-dev libsystemd-dev
WORKDIR /work
