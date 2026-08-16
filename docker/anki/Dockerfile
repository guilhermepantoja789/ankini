FROM ubuntu:24.04

ARG ANKI_VERSION=26.05
ARG TARGETARCH=amd64
ARG ANKICONNECT_REF=23.10.29.0
ARG DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        dbus-x11 \
        fonts-dejavu-core \
        fontconfig \
        gosu \
        libasound2t64 \
        libegl1 \
        libdrm2 \
        libfontconfig1 \
        libgbm1 \
        libgl1 \
        libglib2.0-0t64 \
        libnss3 \
        libsm6 \
        libxi6 \
        libx11-xcb1 \
        libxcb-cursor0 \
        libxcb-icccm4 \
        libxcb-image0 \
        libxcb-keysyms1 \
        libxcb-render0 \
        libxcb-render-util0 \
        libxcb-shape0 \
        libxcb-shm0 \
        libxcb-xinerama0 \
        libxkbcommon-x11-0 \
        libxcomposite1 \
        libxcursor1 \
        libxdamage1 \
        libxfixes3 \
        libxkbcommon0 \
        libxkbfile1 \
        libxrandr2 \
        libxrender1 \
        libxss1 \
        libxtst6 \
        libxshmfence1 \
        python3 \
        tar \
        wget \
        xdg-utils \
        xvfb \
        xauth \
        zstd \
    && rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    case "${TARGETARCH}" in \
      amd64) ANKI_ARCH=x86_64 ;; \
      arm64) ANKI_ARCH=aarch64 ;; \
      *) echo "unsupported TARGETARCH=${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    wget -q "https://github.com/ankitects/anki/releases/download/${ANKI_VERSION}/anki-${ANKI_VERSION}-linux-${ANKI_ARCH}.tar.zst"; \
    mkdir -p /opt; \
    zstd -d "anki-${ANKI_VERSION}-linux-${ANKI_ARCH}.tar.zst" --stdout | tar -C /opt -xf -; \
    mv /opt/anki-linux /opt/anki; \
    ln -sf /opt/anki/anki /usr/local/bin/anki; \
    rm -f "anki-${ANKI_VERSION}-linux-${ANKI_ARCH}.tar.zst"

RUN set -eux; \
    wget -q -O /tmp/anki-connect.tgz \
      "https://github.com/FooSoft/anki-connect/archive/refs/tags/${ANKICONNECT_REF}.tar.gz"; \
    tar -xzf /tmp/anki-connect.tgz -C /tmp; \
    mkdir -p /opt/anki-addons/2055492159; \
    cp -a /tmp/anki-connect-*/plugin/. /opt/anki-addons/2055492159/; \
    rm -rf /tmp/anki-connect.tgz /tmp/anki-connect-*

COPY addons/anki-autosync /opt/anki-addons/anki-autosync
COPY start.sh /opt/start.sh
COPY healthcheck.py /opt/healthcheck.py
COPY seed_prefs.py /opt/seed_prefs.py
RUN chmod +x /opt/start.sh /opt/healthcheck.py \
    && userdel -r ubuntu 2>/dev/null || true \
    && useradd --create-home --uid 1000 --shell /bin/bash anki \
    && mkdir -p /data \
    && chown anki:anki /data

ENV ANKI_BASE=/data \
    ANKI_CONNECT_PORT=8765 \
    QTWEBENGINE_DISABLE_SANDBOX=1 \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8

VOLUME /data
EXPOSE 8765

HEALTHCHECK --interval=15s --timeout=8s --start-period=90s --retries=8 \
  CMD python3 /opt/healthcheck.py

CMD ["/opt/start.sh"]
