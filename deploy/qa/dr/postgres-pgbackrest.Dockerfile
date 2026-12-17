FROM ghcr.io/j-axon-platform/postgres-pgvector@sha256:3c15e56d7b91e4008bb79c6acb21120746a111f09e8bb35a5435c6990119b158 AS pgbackrest-build

ARG PGBACKREST_VERSION=2.60.1
ARG PGBACKREST_SHA256=c6d8190fee982f0febdd2ca5ca112f83b4b0905ef9949e9cf64a46a6cc138026

USER root

RUN apk add --no-cache \
      build-base=0.5-r4 \
      bzip2-dev=1.0.8-r6 \
      curl-dev=8.23.0-r0 \
      libpq-dev=18.7-r0 \
      libxml2-dev=2.13.9-r5 \
      lz4-dev=1.10.0-r1 \
      meson=1.11.1-r0 \
      openssl-dev=3.5.10-r0 \
      py3-pyaml=26.2.1-r1 \
      yaml-dev=0.2.5-r2 \
      zlib-dev=1.4-r0 && \
    wget --quiet --output-document=/tmp/pgbackrest.tar.gz \
      "https://github.com/pgbackrest/pgbackrest/releases/download/release/${PGBACKREST_VERSION}/pgbackrest-${PGBACKREST_VERSION}.tar.gz" && \
    echo "${PGBACKREST_SHA256}  /tmp/pgbackrest.tar.gz" | sha256sum -c && \
    mkdir /tmp/pgbackrest && \
    tar --extract --gzip --file=/tmp/pgbackrest.tar.gz \
      --directory=/tmp/pgbackrest --strip-components=1 && \
    meson setup /tmp/pgbackrest/output /tmp/pgbackrest \
      --buildtype=release \
      -Dlibssh2=disabled \
      -Dlibsystemd=disabled \
      -Dlibzstd=disabled && \
    meson compile -C /tmp/pgbackrest/output && \
    DESTDIR=/opt/pgbackrest meson install --no-rebuild \
      -C /tmp/pgbackrest/output

FROM ghcr.io/j-axon-platform/postgres-pgvector@sha256:3c15e56d7b91e4008bb79c6acb21120746a111f09e8bb35a5435c6990119b158

LABEL org.opencontainers.image.title="J-AXON local DR verification PostgreSQL" \
      org.opencontainers.image.description="Ephemeral PostgreSQL 18.6, pgvector 0.8.6 and pgBackRest 2.60.1 verification image" \
      org.opencontainers.image.source="https://github.com/J-AXON-PLATFORM/BACKEND" \
      org.opencontainers.image.licenses="PostgreSQL AND MIT"

USER root

RUN apk add --no-cache busybox=1.37.0-r34 busybox-binsh=1.37.0-r34 krb5-libs=1.22.4-r0 libbz2=1.0.8-r6 libcrypto3=3.5.10-r0 libssl3=3.5.10-r0 ssl_client=1.37.0-r34 yaml=0.2.5-r2

COPY --from=pgbackrest-build /opt/pgbackrest/usr/local/bin/pgbackrest /usr/local/bin/pgbackrest

RUN test "$(pgbackrest version)" = "pgBackRest 2.60.1" && \
    ! ldd /usr/local/bin/pgbackrest | grep -F "not found"
