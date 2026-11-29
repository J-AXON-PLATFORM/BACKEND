# Generic infrastructure runtime images

These recipes produce environment-neutral J-AXON runtime images. They contain
no credentials, application data, environment identity, or QA-specific
configuration:

- `postgres-pgvector-runtime.Dockerfile`: PostgreSQL 18.6 and pgvector 0.8.6;
- `sftpgo-runtime.Dockerfile`: SFTPGo 2.7.6 with the closed security-only
  dependency updates documented in `sftpgo/README.md`.

They are distinct from the Local/Test fixtures. The fixture Dockerfiles,
images, labels, and Compose usage remain unchanged.

## Runtime properties

Both images:

- target only `linux/amd64`;
- use digest-pinned base images and verified upstream source checksums;
- receive `revision`, `version`, and `created` OCI labels at build time;
- are saved once after verification and published from those exact bytes;
- are published only with `dev-<full commit SHA>`, never `latest`;
- are scanned with Trivy and receive CycloneDX SBOM and provenance
  attestations.

PostgreSQL retains the official entrypoint and starts as root only so that it
can validate and fix ownership on a newly attached data volume before dropping
to the upstream `postgres` account. This is the supported upstream privilege
transition, not an application process running permanently as root. It
supports the upstream `POSTGRES_*_FILE` contract and declares a real
`pg_isready` healthcheck.

SFTPGo runs permanently as `65532:65532` in a distroless image. Its generic
defaults disable password and keyboard-interactive SFTP authentication and all
SSH commands. `/var/lib/sftpgo` stores the Bolt provider and generated host
keys; `/srv/sftpgo` stores user data and J-AXON mailboxes. Both paths must use
persistent storage. The administrative API is exposed only at the container
level and must be attached exclusively to a private control network by each
deployment.

## Local verification

Build labels must identify the exact source commit:

```bash
commit_sha="$(git rev-parse HEAD)"
created_epoch="$(git show --no-show-signature -s --format=%ct "${commit_sha}")"
created="$(date --utc --date="@${created_epoch}" '+%Y-%m-%dT%H:%M:%SZ')"

docker build --platform linux/amd64 --provenance=false \
  --file docker/postgres-pgvector-runtime.Dockerfile \
  --build-arg "SOURCE_DATE_EPOCH=${created_epoch}" \
  --build-arg "VCS_REF=${commit_sha}" \
  --build-arg "IMAGE_VERSION=dev-${commit_sha}" \
  --build-arg "BUILD_DATE=${created}" \
  --tag jaxon-postgres-pgvector:ci .

./scripts/verify-infrastructure-image.sh \
  postgres-pgvector jaxon-postgres-pgvector:ci
```

SFTPGo additionally requires source signature verification, upstream tests,
and `govulncheck` before its runtime target:

```bash
./docker/sftpgo/verify-source.sh
source_date_epoch="$(git show --no-show-signature -s --format=%ct HEAD)"
docker build --platform linux/amd64 --provenance=false \
  --file docker/sftpgo-runtime.Dockerfile \
  --build-arg "SOURCE_DATE_EPOCH=${source_date_epoch}" \
  --target verification .
```

`Backend CI` is the publication authority. Local builds are never pushed.
