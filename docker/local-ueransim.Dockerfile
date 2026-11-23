FROM ubuntu:jammy

ARG DEBIAN_FRONTEND=noninteractive
ARG BUILD_JOBS=2

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential cmake iperf3 iproute2 iputils-ping libsctp-dev \
    && rm -rf /var/lib/apt/lists/*

COPY UERANSIM/ /UERANSIM/

RUN cmake -S /UERANSIM -B /UERANSIM/build \
        -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTS=OFF \
    && cmake --build /UERANSIM/build --parallel "${BUILD_JOBS}" \
    && install -m 0755 /UERANSIM/build/nr-gnb /usr/local/bin/nr-gnb \
    && install -m 0755 /UERANSIM/build/nr-ue /usr/local/bin/nr-ue \
    && install -m 0755 /UERANSIM/build/nr-cli /usr/local/bin/nr-cli
