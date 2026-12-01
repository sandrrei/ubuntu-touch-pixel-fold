# Build environment for Waydroid Android 16 images (LineageOS 23.2), as
# LineageOS recommends: Ubuntu 22.04 with the usual AOSP host packages.
FROM ubuntu:22.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        bc bison build-essential ca-certificates ccache curl e2fsprogs flex \
        fontconfig g++-multilib gcc-multilib git git-lfs gnupg gperf \
        imagemagick lib32readline-dev lib32z1-dev libelf-dev liblz4-tool \
        libncurses5 libsdl1.2-dev libssl-dev libxml2 libxml2-utils locales \
        lzop pngcrush python-is-python3 python3 rsync schedtool \
        squashfs-tools unzip wget xsltproc zip zlib1g-dev \
    && locale-gen en_US.UTF-8 && rm -rf /var/lib/apt/lists/*
RUN curl -fsSL -o /usr/local/bin/repo https://storage.googleapis.com/git-repo-downloads/repo \
    && chmod a+x /usr/local/bin/repo
ARG UID=1000
ARG GID=1000
RUN groupadd -g ${GID} builder && useradd -m -u ${UID} -g ${GID} builder
USER builder
ENV LANG=en_US.UTF-8 USE_CCACHE=1 CCACHE_DIR=/work/ccache CCACHE_EXEC=/usr/bin/ccache
