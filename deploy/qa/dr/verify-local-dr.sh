#!/usr/bin/env bash
set -Eeuo pipefail

readonly ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../../.." && pwd)"
readonly DR_DIR="${ROOT_DIR}/deploy/qa/dr"
readonly RUN_TOKEN="$(tr -d '-' < /proc/sys/kernel/random/uuid)"
readonly SHORT_TOKEN="${RUN_TOKEN:0:12}"
readonly OWNER_LABEL="com.jaxon.resource-owner=${RUN_TOKEN}"
readonly TEMP_ROOT="${JAXON_DR_TEMP_ROOT:-/tmp/opencode}"
if [[ ! -e "${TEMP_ROOT}" ]]; then
  mkdir -m 0700 -- "${TEMP_ROOT}"
fi
if [[ ! -d "${TEMP_ROOT}" || -L "${TEMP_ROOT}" ]]; then
  printf 'Local DR verification failed: unsafe temporary root: %s\n' "${TEMP_ROOT}" >&2
  exit 1
fi
readonly WORK_DIR="$(mktemp -d "${TEMP_ROOT}/jaxon-dr-${RUN_TOKEN}.XXXXXX")"
readonly IMAGE="jaxon-pgbackrest-dr:${RUN_TOKEN}"
readonly RESTIC_IMAGE="docker.io/restic/restic@sha256:c6d6b4616e3980854c0cbb929c8a063549d5b61ee5ba422c0a4d3c3724b6ca91"
readonly TRIVY_IMAGE="aquasec/trivy:0.75.0@sha256:af6acf9a6b85dfe389a1941505c0ce9efef52a4719635e1a962f022a3d855daa"
readonly NETWORK="jaxon-dr-${RUN_TOKEN}"
readonly SOURCE="jaxon-dr-source-${RUN_TOKEN}"
readonly TARGET="jaxon-dr-target-${RUN_TOKEN}"
readonly MISSING_TARGET="jaxon-dr-missing-wal-${RUN_TOKEN}"
readonly PGBACKREST_REPO="jaxon-dr-pgbackrest-${RUN_TOKEN}"
readonly PGBACKREST_CONFIG="jaxon-dr-pgbackrest-config-${RUN_TOKEN}"
readonly RESTIC_REPO="jaxon-dr-restic-${RUN_TOKEN}"
readonly TARGET_DATA="jaxon-dr-target-data-${RUN_TOKEN}"
readonly NONEMPTY_DATA="jaxon-dr-nonempty-data-${RUN_TOKEN}"
readonly MISSING_DATA="jaxon-dr-missing-data-${RUN_TOKEN}"
readonly MINIMUM_FREE_BYTES=$((20 * 1024 * 1024 * 1024))
readonly MAXIMUM_TEMPORARY_BYTES=$((8 * 1024 * 1024 * 1024))
readonly POSTGRES_TMPFS_BYTES=$((512 * 1024 * 1024))
readonly DATABASE_PASSWORD="synthetic-local-dr-password"
readonly DATABASE_NAME="jaxon_dr"
readonly INSTALLATION_ID="jaxon-dr-lab-${SHORT_TOKEN}"
readonly MANIFEST_TOOL="${DR_DIR}/recovery_manifest.py"
readonly HOST_UID="$(id -u)"
readonly HOST_GID="$(id -g)"

IMAGE_CREATED=false
NETWORK_CREATED=false
ARCHIVE_MOVED=false
RESTIC_IMAGE_PREEXISTED=false
declare -a CREATED_VOLUMES=()

fail() {
  printf 'Local DR verification failed: %s\n' "$1" >&2
  exit 1
}

available_bytes() {
  df --output=avail -B1 "${TEMP_ROOT}" | tail -n 1 | tr -d ' '
}

check_capacity() {
  local available temporary_bytes volume volume_kib
  available="$(available_bytes)"
  ((available >= MINIMUM_FREE_BYTES)) || fail "less than 20 GiB is free"
  if [[ "${IMAGE_CREATED}" == "true" ]]; then
    temporary_bytes="$(
      docker run --rm --read-only --volume "${WORK_DIR}:/work:ro" \
        --entrypoint du "${IMAGE}" -sk /work | awk '{print $1 * 1024}'
    )"
  else
    temporary_bytes="$(du -s -B1 "${WORK_DIR}" | awk '{print $1}')"
  fi
  for volume in "${CREATED_VOLUMES[@]}"; do
    volume_kib="$(
      docker run --rm --read-only --volume "${volume}:/resource:ro" \
        --entrypoint du "${IMAGE}" -sk /resource 2>/dev/null | awk '{print $1}'
    )"
    temporary_bytes=$((temporary_bytes + (volume_kib * 1024)))
  done
  # The live source database is a bounded tmpfs and is counted conservatively at its cap.
  temporary_bytes=$((temporary_bytes + POSTGRES_TMPFS_BYTES))
  ((temporary_bytes <= MAXIMUM_TEMPORARY_BYTES)) || fail "temporary resources exceeded 8 GiB"
}

resource_is_owned() {
  local kind="$1"
  local name="$2"
  local owner=""
  case "${kind}" in
    container)
      owner="$(docker inspect --format '{{index .Config.Labels "com.jaxon.resource-owner"}}' "${name}" 2>/dev/null || true)"
      ;;
    network)
      owner="$(docker network inspect --format '{{index .Labels "com.jaxon.resource-owner"}}' "${name}" 2>/dev/null || true)"
      ;;
    volume)
      owner="$(docker volume inspect --format '{{index .Labels "com.jaxon.resource-owner"}}' "${name}" 2>/dev/null || true)"
      ;;
    *)
      return 1
      ;;
  esac
  [[ "${owner}" == "${RUN_TOKEN}" ]]
}

restore_archive_if_needed() {
  if [[ "${ARCHIVE_MOVED}" == "true" ]] && resource_is_owned volume "${PGBACKREST_REPO}"; then
    docker run --rm \
      --volume "${PGBACKREST_REPO}:/repo" \
      --entrypoint sh "${IMAGE}" \
      -c "test ! -e /repo/archive/jaxon && mv /repo/archive/jaxon.missing-${RUN_TOKEN} /repo/archive/jaxon" \
      >/dev/null 2>&1 || true
    ARCHIVE_MOVED=false
  fi
}

cleanup() {
  local name volume
  restore_archive_if_needed
  for name in "${MISSING_TARGET}" "${TARGET}" "${SOURCE}"; do
    if resource_is_owned container "${name}"; then
      docker rm --force --volumes "${name}" >/dev/null 2>&1 || true
    elif docker inspect "${name}" >/dev/null 2>&1; then
      printf 'Skipping cleanup of unowned container %s.\n' "${name}" >&2
    fi
  done
  if [[ "${NETWORK_CREATED}" == "true" ]] && resource_is_owned network "${NETWORK}"; then
    docker network rm "${NETWORK}" >/dev/null 2>&1 || true
  fi
  for volume in "${CREATED_VOLUMES[@]}"; do
    if resource_is_owned volume "${volume}"; then
      docker volume rm --force "${volume}" >/dev/null 2>&1 || true
    elif docker volume inspect "${volume}" >/dev/null 2>&1; then
      printf 'Skipping cleanup of unowned volume %s.\n' "${volume}" >&2
    fi
  done
  if [[ "${IMAGE_CREATED}" == "true" && -d "${WORK_DIR}" ]]; then
    docker run --rm --volume "${WORK_DIR}:/work" --entrypoint sh "${IMAGE}" \
      -c 'rm -rf /work/restore-files /work/*' >/dev/null 2>&1 || true
  fi
  if [[ "${IMAGE_CREATED}" == "true" ]]; then
    docker image rm --force "${IMAGE}" >/dev/null 2>&1 || true
  fi
  if [[ "${RESTIC_IMAGE_PREEXISTED}" != "true" ]]; then
    docker image rm "${RESTIC_IMAGE}" >/dev/null 2>&1 || true
  fi
  if [[ "${WORK_DIR}" == "${TEMP_ROOT}/jaxon-dr-${RUN_TOKEN}."* && -d "${WORK_DIR}" ]]; then
    rm -rf -- "${WORK_DIR}"
  fi
}
trap cleanup EXIT

create_volume() {
  local name="$1"
  local uid="$2"
  local gid="$3"
  docker volume create --label "${OWNER_LABEL}" "${name}" >/dev/null
  CREATED_VOLUMES+=("${name}")
  docker run --rm --user 0 --volume "${name}:/resource" --entrypoint sh "${IMAGE}" \
    -c "chown ${uid}:${gid} /resource && chmod 0700 /resource"
}

wait_for_database() {
  local container="$1"
  for _ in {1..60}; do
    if docker exec --user postgres "${container}" \
      pg_isready --dbname "${DATABASE_NAME}" --username postgres >/dev/null 2>&1; then
      return
    fi
    if [[ "$(docker inspect --format '{{.State.Running}}' "${container}" 2>/dev/null || true)" != "true" ]]; then
      docker logs "${container}" >&2 || true
      fail "PostgreSQL container stopped before becoming ready"
    fi
    sleep 1
  done
  docker logs "${container}" >&2 || true
  fail "PostgreSQL did not become ready"
}

database_query() {
  local container="$1"
  local sql="$2"
  docker exec --user postgres "${container}" \
    psql --no-psqlrc --set ON_ERROR_STOP=1 --tuples-only --no-align \
    --username postgres --dbname "${DATABASE_NAME}" --command "${sql}"
}

pgbackrest() {
  docker exec --user postgres "${SOURCE}" \
    pgbackrest --config=/etc/pgbackrest/pgbackrest.conf --stanza=jaxon "$@"
}

restic() {
  docker run --rm \
    --user "${HOST_UID}:${HOST_GID}" \
    --read-only \
    --security-opt no-new-privileges:true \
    --cap-drop ALL \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m \
    --volume "${RESTIC_REPO}:/repo" \
    --volume "${WORK_DIR}/secrets/restic-password:/run/secrets/restic-password:ro" \
    "${RESTIC_IMAGE}" \
    --no-cache --repo /repo --password-file /run/secrets/restic-password "$@"
}

expect_failure() {
  local description="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    fail "negative case unexpectedly succeeded: ${description}"
  fi
  printf 'Negative case passed: %s\n' "${description}"
}

repository_sha256() {
  docker run --rm \
    --read-only \
    --volume "${PGBACKREST_REPO}:/repo:ro" \
    --entrypoint sh "${IMAGE}" \
    -c "cd /repo && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -d' ' -f1"
}

restore_postgresql() {
  local data_volume="$1"
  docker run --rm \
    --user postgres \
    --read-only \
    --security-opt no-new-privileges:true \
    --cap-drop ALL \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m,uid=70,gid=70,mode=0700 \
    --volume "${data_volume}:/var/lib/postgresql/data" \
    --volume "${PGBACKREST_REPO}:/var/lib/pgbackrest:ro" \
    --volume "${PGBACKREST_CONFIG}:/etc/pgbackrest:ro" \
    --entrypoint pgbackrest \
    "${IMAGE}" \
    --config=/etc/pgbackrest/pgbackrest.conf \
    --stanza=jaxon \
    --type=name \
    "--target=${RESTORE_POINT_NAME}" \
    --target-action=promote \
    restore
}

mkdir -m 0700 -p \
  "${WORK_DIR}/secrets" \
  "${WORK_DIR}/source/documents" \
  "${WORK_DIR}/source/sftpgo-state" \
  "${WORK_DIR}/source/sftpgo-mailboxes" \
  "${WORK_DIR}/source/inventories" \
  "${WORK_DIR}/source/evidence" \
  "${WORK_DIR}/restore-files" \
  "${WORK_DIR}/metadata" \
  "${WORK_DIR}/trivy-cache"
check_capacity

if docker image inspect "${RESTIC_IMAGE}" >/dev/null 2>&1; then
  RESTIC_IMAGE_PREEXISTED=true
fi

printf 'Building exact pgBackRest verification image...\n'
docker build \
  --platform linux/amd64 \
  --provenance=false \
  --file "${DR_DIR}/postgres-pgbackrest.Dockerfile" \
  --tag "${IMAGE}" \
  "${ROOT_DIR}"
IMAGE_CREATED=true
test "$(docker run --rm --entrypoint pgbackrest "${IMAGE}" version)" = "pgBackRest 2.60.1"
[[ "$(docker run --rm "${RESTIC_IMAGE}" version)" =~ ^restic\ 0\.20\.0\ compiled\ with\ go[^[:space:]]+\ on\ linux/amd64$ ]] || \
  fail "unexpected restic version or platform"

printf 'Scanning pgBackRest and restic images...\n'
docker run --rm \
  --volume /var/run/docker.sock:/var/run/docker.sock \
  --volume "${WORK_DIR}/trivy-cache:/root/.cache/trivy" \
  "${TRIVY_IMAGE}" image \
  --db-repository ghcr.io/aquasecurity/trivy-db:2 \
  --db-repository public.ecr.aws/aquasecurity/trivy-db:2 \
  --timeout 10m \
  --exit-code 1 \
  --severity HIGH,CRITICAL \
  --scanners vuln \
  --no-progress \
  "${IMAGE}"
# The official restic image is consumed by digest and cannot be patched; its
# findings must match exactly the temporary exception in versions.json.
docker run --rm \
  --volume /var/run/docker.sock:/var/run/docker.sock \
  --volume "${WORK_DIR}/trivy-cache:/root/.cache/trivy" \
  "${TRIVY_IMAGE}" image \
  --db-repository ghcr.io/aquasecurity/trivy-db:2 \
  --db-repository public.ecr.aws/aquasecurity/trivy-db:2 \
  --timeout 10m \
  --severity HIGH,CRITICAL \
  --scanners vuln \
  --no-progress \
  --format json \
  --output /root/.cache/trivy/restic-report.json \
  "${RESTIC_IMAGE}"
python3 "${DR_DIR}/verify_restic_scan.py" "${WORK_DIR}/trivy-cache/restic-report.json" || \
  fail "restic image findings are not the exact temporary exception"

create_volume "${PGBACKREST_REPO}" 70 70
create_volume "${PGBACKREST_CONFIG}" 70 70
create_volume "${RESTIC_REPO}" "${HOST_UID}" "${HOST_GID}"
create_volume "${TARGET_DATA}" 70 70
create_volume "${NONEMPTY_DATA}" 70 70
create_volume "${MISSING_DATA}" 70 70

docker network create --label "${OWNER_LABEL}" "${NETWORK}" >/dev/null
NETWORK_CREATED=true

openssl rand -base64 48 > "${WORK_DIR}/secrets/pgbackrest-cipher-pass"
openssl rand -base64 48 > "${WORK_DIR}/secrets/restic-password"
openssl rand -base64 48 > "${WORK_DIR}/secrets/wrong-restic-password"
chmod 0600 "${WORK_DIR}"/secrets/*

{
  printf '[global]\n'
  printf 'archive-check=y\n'
  printf 'log-level-console=info\n'
  printf 'process-max=2\n'
  printf 'repo1-cipher-pass=%s\n' "$(cat "${WORK_DIR}/secrets/pgbackrest-cipher-pass")"
  printf 'repo1-cipher-type=aes-256-cbc\n'
  printf 'repo1-path=/var/lib/pgbackrest\n'
  printf 'repo1-retention-full=2\n'
  printf 'start-fast=y\n\n'
  printf '[jaxon]\n'
  printf 'pg1-path=/var/lib/postgresql/data\n'
  printf 'pg1-port=5432\n'
} > "${WORK_DIR}/secrets/pgbackrest.conf"
chmod 0600 "${WORK_DIR}/secrets/pgbackrest.conf"

docker run --rm --interactive \
  --volume "${PGBACKREST_CONFIG}:/config" \
  --entrypoint sh "${IMAGE}" \
  -c 'umask 077; cat > /config/pgbackrest.conf; chown postgres:postgres /config/pgbackrest.conf' \
  < "${WORK_DIR}/secrets/pgbackrest.conf"
rm -f "${WORK_DIR}/secrets/pgbackrest-cipher-pass" "${WORK_DIR}/secrets/pgbackrest.conf"

docker run --detach \
  --name "${SOURCE}" \
  --label "${OWNER_LABEL}" \
  --network "${NETWORK}" \
  --security-opt no-new-privileges:true \
  --cap-drop ALL \
  --cap-add CHOWN \
  --cap-add DAC_OVERRIDE \
  --cap-add FOWNER \
  --cap-add SETGID \
  --cap-add SETUID \
  --tmpfs "/var/lib/postgresql/data:rw,nosuid,nodev,size=${POSTGRES_TMPFS_BYTES},uid=70,gid=70,mode=0700" \
  --tmpfs /run/postgresql:rw,noexec,nosuid,nodev,size=16m,uid=70,gid=70,mode=0775 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777 \
  --volume "${PGBACKREST_REPO}:/var/lib/pgbackrest" \
  --volume "${PGBACKREST_CONFIG}:/etc/pgbackrest:ro" \
  --env "POSTGRES_DB=${DATABASE_NAME}" \
  --env "POSTGRES_PASSWORD=${DATABASE_PASSWORD}" \
  --env POSTGRES_USER=postgres \
  --env PGDATA=/var/lib/postgresql/data \
  "${IMAGE}" \
  postgres \
  -c archive_mode=on \
  -c wal_level=replica \
  -c "archive_command=pgbackrest --config=/etc/pgbackrest/pgbackrest.conf --stanza=jaxon archive-push %p" \
  >/dev/null

wait_for_database "${SOURCE}"
pgbackrest stanza-create
pgbackrest check

database_query "${SOURCE}" \
  "CREATE TABLE public.dr_probe (probe_id integer PRIMARY KEY, marker text NOT NULL); INSERT INTO public.dr_probe VALUES (1, 'at-recovery-point');" \
  >/dev/null
pgbackrest backup --type=full
pgbackrest verify

printf 'synthetic-document-at-point\n' > "${WORK_DIR}/source/documents/source.txt"
printf '{"provider":"sqlite","state":"synthetic"}\n' > "${WORK_DIR}/source/sftpgo-state/provider.json"
printf '{"mailbox":"synthetic","message":"at-point"}\n' > "${WORK_DIR}/source/sftpgo-mailboxes/message.json"
cp "${DR_DIR}/versions.json" "${WORK_DIR}/source/inventories/components.json"
printf '{"result":"PASS","scope":"local-dr-synthetic"}\n' > "${WORK_DIR}/source/evidence/dr-probe.json"
chmod -R u=rwX,go= "${WORK_DIR}/source"
readonly SOURCE_TREE_SHA256="$(python3 "${MANIFEST_TOOL}" tree-hash "${WORK_DIR}/source")"

restic init
docker run --rm \
  --user "${HOST_UID}:${HOST_GID}" \
  --read-only \
  --security-opt no-new-privileges:true \
  --cap-drop ALL \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m \
  --volume "${RESTIC_REPO}:/repo" \
  --volume "${WORK_DIR}/secrets/restic-password:/run/secrets/restic-password:ro" \
  --volume "${WORK_DIR}/source:/source:ro" \
  "${RESTIC_IMAGE}" \
  --no-cache --repo /repo --password-file /run/secrets/restic-password \
  backup /source --tag jaxon-coordinated-recovery-point
restic snapshots --json --latest 1 > "${WORK_DIR}/metadata/restic-snapshot.json"
restic check --read-data-subset=100%
restic forget --keep-daily 14 --keep-weekly 8 --keep-monthly 12 --dry-run --json \
  > "${WORK_DIR}/metadata/restic-retention-dry-run.json"

readonly CREATED_AT="$(date --utc '+%Y-%m-%dT%H:%M:%SZ')"
readonly RESTORE_POINT_NAME="jaxon_dr_$(date --utc '+%Y%m%dT%H%M%SZ')_${SHORT_TOKEN}"
readonly RESTORE_LSN="$(database_query "${SOURCE}" "SELECT pg_create_restore_point('${RESTORE_POINT_NAME}')")"
readonly TIMELINE="$(database_query "${SOURCE}" "SELECT timeline_id FROM pg_control_checkpoint()")"
database_query "${SOURCE}" "SELECT pg_switch_wal()" >/dev/null
pgbackrest check
readonly LAST_ARCHIVED_WAL="$(database_query "${SOURCE}" "SELECT last_archived_wal FROM pg_stat_archiver")"
[[ "${LAST_ARCHIVED_WAL}" =~ ^[0-9A-F]{24}$ ]] || fail "no archived WAL was confirmed"

cat > "${WORK_DIR}/metadata/restore-point.json" <<EOF
{
  "name": "${RESTORE_POINT_NAME}",
  "lsn": "${RESTORE_LSN}",
  "timeline": ${TIMELINE},
  "lastArchivedWal": "${LAST_ARCHIVED_WAL}"
}
EOF
pgbackrest info --output=json > "${WORK_DIR}/metadata/pgbackrest-info.json"
readonly PGBACKREST_REPOSITORY_SHA256="$(repository_sha256)"

python3 "${MANIFEST_TOOL}" create \
  --output "${WORK_DIR}/metadata/recovery-point.json" \
  --installation-id "${INSTALLATION_ID}" \
  --created-at "${CREATED_AT}" \
  --pg-info "${WORK_DIR}/metadata/pgbackrest-info.json" \
  --pg-repository-sha256 "${PGBACKREST_REPOSITORY_SHA256}" \
  --restic-snapshot "${WORK_DIR}/metadata/restic-snapshot.json" \
  --source-tree-sha256 "${SOURCE_TREE_SHA256}" \
  --restore-point "${WORK_DIR}/metadata/restore-point.json" \
  --component-inventory "${WORK_DIR}/source/inventories/components.json"
python3 "${MANIFEST_TOOL}" verify \
  --manifest "${WORK_DIR}/metadata/recovery-point.json" \
  --pg-info "${WORK_DIR}/metadata/pgbackrest-info.json" \
  --restic-snapshot "${WORK_DIR}/metadata/restic-snapshot.json" \
  --component-inventory "${WORK_DIR}/source/inventories/components.json"

database_query "${SOURCE}" \
  "INSERT INTO public.dr_probe VALUES (2, 'after-recovery-point')" >/dev/null
printf 'changed-after-point\n' > "${WORK_DIR}/source/documents/source.txt"
printf 'must-not-be-restored\n' > "${WORK_DIR}/source/documents/after-point.txt"
database_query "${SOURCE}" "SELECT pg_switch_wal()" >/dev/null
pgbackrest check

expect_failure "incorrect restic password" docker run --rm \
  --user "${HOST_UID}:${HOST_GID}" \
  --read-only \
  --security-opt no-new-privileges:true \
  --cap-drop ALL \
  --volume "${RESTIC_REPO}:/repo:ro" \
  --volume "${WORK_DIR}/secrets/wrong-restic-password:/run/secrets/restic-password:ro" \
  "${RESTIC_IMAGE}" \
  --no-cache --repo /repo --password-file /run/secrets/restic-password snapshots

cp "${WORK_DIR}/metadata/recovery-point.json" "${WORK_DIR}/metadata/recovery-point.tampered.json"
cp "${WORK_DIR}/metadata/recovery-point.json.sha256" "${WORK_DIR}/metadata/recovery-point.tampered.json.sha256"
sed -i 's/USABLE_LOCAL_MECHANICS_ONLY/TAMPERED/' \
  "${WORK_DIR}/metadata/recovery-point.tampered.json"
expect_failure "altered coordinated manifest" python3 "${MANIFEST_TOOL}" verify \
  --manifest "${WORK_DIR}/metadata/recovery-point.tampered.json" \
  --pg-info "${WORK_DIR}/metadata/pgbackrest-info.json" \
  --restic-snapshot "${WORK_DIR}/metadata/restic-snapshot.json" \
  --component-inventory "${WORK_DIR}/source/inventories/components.json"

printf 'existing\n' > "${WORK_DIR}/restore-files/existing"
expect_failure "non-empty filesystem restore target" \
  python3 "${MANIFEST_TOOL}" assert-empty "${WORK_DIR}/restore-files"
rm "${WORK_DIR}/restore-files/existing"
python3 "${MANIFEST_TOOL}" assert-empty "${WORK_DIR}/restore-files"

readonly SNAPSHOT_ID="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))[0]["id"])' "${WORK_DIR}/metadata/restic-snapshot.json")"
docker run --rm \
  --user "${HOST_UID}:${HOST_GID}" \
  --read-only \
  --security-opt no-new-privileges:true \
  --cap-drop ALL \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m \
  --volume "${RESTIC_REPO}:/repo:ro" \
  --volume "${WORK_DIR}/secrets/restic-password:/run/secrets/restic-password:ro" \
  --volume "${WORK_DIR}/restore-files:/restore" \
  "${RESTIC_IMAGE}" \
  --no-cache --repo /repo --password-file /run/secrets/restic-password \
  --no-lock restore "${SNAPSHOT_ID}" --target /restore
readonly RESTORED_TREE_SHA256="$(python3 "${MANIFEST_TOOL}" tree-hash "${WORK_DIR}/restore-files/source")"
[[ "${RESTORED_TREE_SHA256}" == "${SOURCE_TREE_SHA256}" ]] || fail "restored filesystem hash differs"
[[ "$(cat "${WORK_DIR}/restore-files/source/documents/source.txt")" == "synthetic-document-at-point" ]] || \
  fail "document was not restored to the selected point"
[[ ! -e "${WORK_DIR}/restore-files/source/documents/after-point.txt" ]] || \
  fail "post-recovery-point document was restored"

docker run --rm --volume "${NONEMPTY_DATA}:/var/lib/postgresql/data" \
  --entrypoint sh "${IMAGE}" -c 'printf unsafe > /var/lib/postgresql/data/existing'
expect_failure "non-empty PostgreSQL restore target" restore_postgresql "${NONEMPTY_DATA}"

restore_postgresql "${TARGET_DATA}"
docker run --detach \
  --name "${TARGET}" \
  --label "${OWNER_LABEL}" \
  --user postgres \
  --entrypoint postgres \
  --network "${NETWORK}" \
  --security-opt no-new-privileges:true \
  --cap-drop ALL \
  --tmpfs /run/postgresql:rw,noexec,nosuid,nodev,size=16m,uid=70,gid=70,mode=0775 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777 \
  --volume "${TARGET_DATA}:/var/lib/postgresql/data" \
  --volume "${PGBACKREST_REPO}:/var/lib/pgbackrest:ro" \
  --volume "${PGBACKREST_CONFIG}:/etc/pgbackrest:ro" \
  --env PGDATA=/var/lib/postgresql/data \
  "${IMAGE}" -c archive_mode=off >/dev/null
wait_for_database "${TARGET}"
readonly RESTORED_ROWS="$(database_query "${TARGET}" "SELECT probe_id || ':' || marker FROM public.dr_probe ORDER BY probe_id")"
[[ "${RESTORED_ROWS}" == "1:at-recovery-point" ]] || fail "PITR did not stop at the selected restore point"
docker stop --timeout 20 "${TARGET}" >/dev/null
docker rm --volumes "${TARGET}" >/dev/null

restore_postgresql "${MISSING_DATA}"
docker run --rm --volume "${PGBACKREST_REPO}:/repo" --entrypoint sh "${IMAGE}" \
  -c "test -d /repo/archive/jaxon && mv /repo/archive/jaxon /repo/archive/jaxon.missing-${RUN_TOKEN}"
ARCHIVE_MOVED=true
docker run --detach \
  --name "${MISSING_TARGET}" \
  --label "${OWNER_LABEL}" \
  --user postgres \
  --entrypoint postgres \
  --network "${NETWORK}" \
  --security-opt no-new-privileges:true \
  --cap-drop ALL \
  --tmpfs /run/postgresql:rw,noexec,nosuid,nodev,size=16m,uid=70,gid=70,mode=0775 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777 \
  --volume "${MISSING_DATA}:/var/lib/postgresql/data" \
  --volume "${PGBACKREST_REPO}:/var/lib/pgbackrest:ro" \
  --volume "${PGBACKREST_CONFIG}:/etc/pgbackrest:ro" \
  --env PGDATA=/var/lib/postgresql/data \
  "${IMAGE}" -c archive_mode=off >/dev/null
for _ in {1..10}; do
  if docker exec --user postgres "${MISSING_TARGET}" \
    pg_isready --dbname "${DATABASE_NAME}" --username postgres >/dev/null 2>&1; then
    fail "restore unexpectedly became ready without required WAL"
  fi
  sleep 1
done
printf 'Negative case passed: missing required WAL\n'
docker rm --force --volumes "${MISSING_TARGET}" >/dev/null
restore_archive_if_needed

check_capacity
printf 'Local DR verification passed (run %s, free bytes %s, temporary cap %s).\n' \
  "${RUN_TOKEN}" "$(available_bytes)" "${MAXIMUM_TEMPORARY_BYTES}"
