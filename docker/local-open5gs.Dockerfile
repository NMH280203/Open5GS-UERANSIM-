FROM ubuntu:jammy

ARG DEBIAN_FRONTEND=noninteractive
ARG BUILD_JOBS=2
ARG TARGETARCH

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential bison cmake ethtool flex git iproute2 iptables \
    libbson-dev libcurl4-gnutls-dev libgcrypt-dev libgnutls28-dev \
    libidn-dev libmicrohttpd-dev libmongoc-dev libnghttp2-dev \
    libsctp-dev libssl-dev libtalloc-dev libtins-dev libyaml-dev \
    meson ninja-build python3 python3-pip python3-setuptools \
    python3-wheel wget && rm -rf /var/lib/apt/lists/*

COPY open5gs/ /open5gs/

RUN meson setup /open5gs/build /open5gs --prefix=/usr/local --libdir=lib \
    && ninja -j "${BUILD_JOBS}" -C /open5gs/build \
    && ninja -C /open5gs/build install \
    && ldconfig

RUN wget --quiet \
    "https://github.com/mikefarah/yq/releases/download/v4.30.6/yq_linux_${TARGETARCH}" \
    -O /usr/local/bin/yq && chmod +x /usr/local/bin/yq

COPY docker/open5gs/images/upf/helper_functions.sh /usr/local/bin/helper_functions.sh
COPY docker/open5gs/images/upf/entrypoint.sh /usr/local/bin/upf-entrypoint.sh
COPY docker/slice-upf-entrypoint.sh /usr/local/bin/slice-upf-entrypoint.sh
RUN mkdir -p /var/log/open5gs
