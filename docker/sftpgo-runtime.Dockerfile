ARG GO_IMAGE=docker.io/library/golang@sha256:dc40a13b61304647ed7e5d581d246b86413dfc29d63c6d018310feb93cd98fc0
ARG RUNTIME_IMAGE=gcr.io/distroless/static-debian13@sha256:e2e927ec666bae08560abb3c55d0659eceabb657f56b6782ab500a9fc7f555e3

FROM ${GO_IMAGE} AS source

ARG SFTPGO_COMMIT=62ae9ba3957e9ed52b44a4f885e805e2d7b35972
ARG SFTPGO_SOURCE_SHA256=310a475de6eeb1d3e43a4df0ada0091a042487afb2a749e18c5c2d8c9aedd80f
ARG SFTPGO_SOURCE_URL=https://codeload.github.com/drakkan/sftpgo/tar.gz/62ae9ba3957e9ed52b44a4f885e805e2d7b35972

ENV CGO_ENABLED=0 \
    GOFLAGS=-mod=readonly
WORKDIR /src

RUN curl --proto '=https' --tlsv1.2 --fail --location --silent --show-error \
        "${SFTPGO_SOURCE_URL}" --output /tmp/sftpgo.tar.gz \
    && printf '%s  %s\n' "${SFTPGO_SOURCE_SHA256}" /tmp/sftpgo.tar.gz \
        | sha256sum --check --strict \
    && tar --extract --gzip --strip-components=1 --file /tmp/sftpgo.tar.gz \
    && rm /tmp/sftpgo.tar.gz \
    && test "$(sed -n 's/^[[:space:]]*version = "\([^"]*\)"/\1/p' internal/version/version.go)" = "2.7.6"

# Closed security-only dependency changes inherited from the verified Local/Test recipe.
RUN GOFLAGS=-mod=mod go get \
        golang.org/x/net@v0.62.0 \
        github.com/go-jose/go-jose/v4@v4.1.6 \
        go.opentelemetry.io/otel/sdk@v1.47.0 \
        go.opentelemetry.io/otel/trace@v1.47.0 \
        go.opentelemetry.io/otel/log@v1.47.0 \
    && test "$(go list -m -f '{{.Version}}' golang.org/x/net)" = "v0.62.0" \
    && test "$(go list -m -f '{{.Version}}' github.com/go-jose/go-jose/v4)" = "v4.1.6" \
    && test "$(go list -m -f '{{.Version}}' go.opentelemetry.io/otel)" = "v1.47.0" \
    && test "$(go list -m -f '{{.Version}}' go.opentelemetry.io/otel/metric)" = "v1.47.0" \
    && test "$(go list -m -f '{{.Version}}' go.opentelemetry.io/otel/sdk)" = "v1.47.0" \
    && test "$(go list -m -f '{{.Version}}' go.opentelemetry.io/otel/sdk/metric)" = "v1.47.0" \
    && test "$(go list -m -f '{{.Version}}' go.opentelemetry.io/otel/trace)" = "v1.47.0" \
    && test "$(go list -m -f '{{.Version}}' go.opentelemetry.io/otel/log)" = "v1.47.0" \
    && go mod verify

FROM source AS upstream-tests
RUN useradd --create-home --uid 10001 tester \
    && chown -R tester:tester /src
USER 10001:10001
ENV HOME=/home/tester \
    GOPATH=/home/tester/go
RUN CGO_ENABLED=1 sh -c 'go mod download \
    && go build \
        -buildvcs=false \
        -tags nopgxregisterdefaulttypes,disable_grpc_modules \
        -trimpath -o sftpgo . \
    && cd tests/eventsearcher \
    && go build -buildvcs=false -trimpath -ldflags "-s -w" -o eventsearcher \
    && cd ../ipfilter \
    && go build -buildvcs=false -trimpath -ldflags "-s -w" -o ipfilter \
    && cd /src \
    && ./sftpgo initprovider \
    && ./sftpgo resetprovider --force \
    && go test \
        -tags nopgxregisterdefaulttypes,disable_grpc_modules \
        -p 1 -timeout 15m ./...'

FROM source AS binary
ARG SFTPGO_COMMIT=62ae9ba3957e9ed52b44a4f885e805e2d7b35972
ARG SFTPGO_BUILD_DATE=2026-09-18T19:12:40Z
ARG SOURCE_DATE_EPOCH

RUN mkdir -p \
        /out/etc/sftpgo \
        /out/srv/sftpgo/data \
        /out/srv/sftpgo/tasks \
        /out/srv/sftpgo/discovery-jobs \
        /out/srv/sftpgo/discovery-results \
        /out/srv/sftpgo/backups \
        /out/usr/local/bin \
        /out/usr/share/sftpgo \
        /out/var/lib/sftpgo \
    && go build \
        -buildvcs=false \
        -tags nopgxregisterdefaulttypes,disable_grpc_modules,nogcs,nos3,noazblob,nomysql,nopgsql,nosqlite,noportable \
        -trimpath \
        -ldflags "-s -w -buildid= -X github.com/drakkan/sftpgo/v2/internal/version.commit=${SFTPGO_COMMIT} -X github.com/drakkan/sftpgo/v2/internal/version.date=${SFTPGO_BUILD_DATE}" \
        -o /out/usr/local/bin/sftpgo . \
    && chmod 0770 /out/srv/sftpgo/tasks \
    && chmod 0770 /out/srv/sftpgo/discovery-jobs \
    && chmod 0770 /out/srv/sftpgo/discovery-results \
    && sed 's|"users_base_dir": "",|"users_base_dir": "/srv/sftpgo/data",|' sftpgo.json \
        | sed 's|"backups"|"/srv/sftpgo/backups"|' \
        | sed 's|"sqlite"|"bolt"|' \
        | sed '/"enabled_ssh_commands": \[/,/\],/c\    "enabled_ssh_commands": [],' \
        | sed 's|"keyboard_interactive_authentication": true|"keyboard_interactive_authentication": false|' \
        | sed 's|"password_authentication": true|"password_authentication": false|' \
        > /out/etc/sftpgo/sftpgo.json \
    && grep --quiet --fixed-strings '"enabled_ssh_commands": []' /out/etc/sftpgo/sftpgo.json \
    && grep --quiet --fixed-strings '"keyboard_interactive_authentication": false' /out/etc/sftpgo/sftpgo.json \
    && grep --quiet --fixed-strings '"password_authentication": false' /out/etc/sftpgo/sftpgo.json \
    && cp -R openapi static templates /out/usr/share/sftpgo/ \
    && cp LICENSE NOTICE /out/ \
    && test "${SOURCE_DATE_EPOCH}" -ge 0 \
    && find /out -exec touch -h -d "@${SOURCE_DATE_EPOCH}" {} +

FROM source AS vulnerability-tool
RUN GOBIN=/tmp/tools go install golang.org/x/vuln/cmd/govulncheck@v1.9.0

FROM vulnerability-tool AS vulnerability-check
RUN /tmp/tools/govulncheck \
        -tags nopgxregisterdefaulttypes,disable_grpc_modules,nogcs,nos3,noazblob,nomysql,nopgsql,nosqlite,noportable \
        ./...

FROM vulnerability-check AS verification
COPY --from=upstream-tests /src/go.mod /tmp/upstream-tests-passed
COPY --from=binary /out/usr/local/bin/sftpgo /tmp/runtime-binary-built

FROM ${RUNTIME_IMAGE} AS runtime

ARG VCS_REF
ARG IMAGE_VERSION
ARG BUILD_DATE

LABEL org.opencontainers.image.title="J-AXON SFTPGo" \
      org.opencontainers.image.description="Generic hardened J-AXON SFTPGo 2.7.6 runtime" \
      org.opencontainers.image.version="${IMAGE_VERSION}" \
      org.opencontainers.image.revision="${VCS_REF}" \
      org.opencontainers.image.source="https://github.com/J-AXON-PLATFORM/BACKEND" \
      org.opencontainers.image.created="${BUILD_DATE}" \
      org.opencontainers.image.licenses="AGPL-3.0-only" \
      com.jaxon.upstream.revision="62ae9ba3957e9ed52b44a4f885e805e2d7b35972" \
      com.jaxon.upstream.source="https://github.com/drakkan/sftpgo"

COPY --from=binary --chown=65532:65532 /out/ /

ENV HOME=/var/lib/sftpgo \
    SFTPGO_LOG_FILE_PATH="" \
    USER=nonroot
WORKDIR /var/lib/sftpgo
USER 65532:65532
VOLUME ["/var/lib/sftpgo", "/srv/sftpgo"]
EXPOSE 2022 8080
ENTRYPOINT ["/usr/local/bin/sftpgo"]
CMD ["serve"]
