# syntax=docker/dockerfile:1

# Build stage: install the pinned Blood release (checksum verified) and Clang,
# fetch the locked dependencies, run the tests, and build the release binary.
FROM docker.io/library/debian:trixie-slim AS build

ARG TARGETARCH
ARG BLOOD_VERSION=0.0.22
ARG BLOOD_SHA256_AMD64=f2189452575967f00d754e8a9c67dc6a915f9d8e8110b65514dcf52547e20b7b
ARG BLOOD_SHA256_ARM64=2a40114ff137097ea3910351f8859762712af567d5d4387ccf92ed15071da468

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates clang curl git \
    && rm -rf /var/lib/apt/lists/*

RUN set -eu; \
    case "$TARGETARCH" in \
        amd64) arch=x86_64; sha="$BLOOD_SHA256_AMD64" ;; \
        arm64) arch=arm64; sha="$BLOOD_SHA256_ARM64" ;; \
        *) echo "unsupported architecture: $TARGETARCH" >&2; exit 1 ;; \
    esac; \
    curl -fsSL -o /tmp/blood.tar.gz "https://github.com/anomalyco/blood/releases/download/v${BLOOD_VERSION}/blood-${BLOOD_VERSION}-linux-${arch}.tar.gz"; \
    echo "${sha}  /tmp/blood.tar.gz" | sha256sum -c -; \
    mkdir -p /opt/blood; \
    tar -xzf /tmp/blood.tar.gz -C /opt/blood; \
    rm /tmp/blood.tar.gz; \
    /opt/blood/blood --version

ENV PATH=/opt/blood:$PATH

WORKDIR /src
COPY package.blood package.lock ./
RUN blood pkg fetch
COPY src ./src
RUN blood check && blood test && blood build --release blood_hn.main -o /blood-hn

# Runtime stage: just the binary, CA certificates for HTTPS, and a non-root user.
FROM docker.io/library/debian:trixie-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --no-create-home hn

COPY --from=build /blood-hn /usr/local/bin/blood-hn

USER hn
ENTRYPOINT ["blood-hn"]
