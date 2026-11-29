#!/usr/bin/env bash
set -Eeuo pipefail

readonly COMPONENT="${1:-}"
readonly IMAGE="${2:-}"
readonly RUN_SUFFIX="${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-0}-$$"
CLEANUP_CONTAINERS=()
CLEANUP_VOLUMES=()
CLEANUP_DIRECTORIES=()

cleanup() {
  local item
  for item in "${CLEANUP_CONTAINERS[@]}"; do
    docker rm --force "${item}" >/dev/null 2>&1 || true
  done
  for item in "${CLEANUP_VOLUMES[@]}"; do
    docker volume rm "${item}" >/dev/null 2>&1 || true
  done
  for item in "${CLEANUP_DIRECTORIES[@]}"; do
    rm -rf -- "${item}"
  done
}
trap cleanup EXIT

fail() {
  printf 'Infrastructure image verification failed: %s\n' "$1" >&2
  exit 1
}

wait_for_health() {
  local container="$1"
  local attempts="${2:-90}"
  local status
  for ((i = 0; i < attempts; i++)); do
    status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "${container}")"
    if [[ "${status}" == "healthy" ]]; then
      return
    fi
    if [[ "${status}" == "unhealthy" ]]; then
      docker logs "${container}" >&2
      fail "${container} became unhealthy"
    fi
    sleep 1
  done
  docker logs "${container}" >&2
  fail "${container} did not become healthy"
}

verify_postgres() {
  local container="jaxon-postgres-runtime-${RUN_SUFFIX}"
  local volume="jaxon-postgres-runtime-${RUN_SUFFIX}"
  local secret_dir
  secret_dir="$(mktemp --directory)"
  CLEANUP_CONTAINERS+=("${container}")
  CLEANUP_VOLUMES+=("${volume}")
  CLEANUP_DIRECTORIES+=("${secret_dir}")
  chmod 0700 "${secret_dir}"
  printf 'jaxon_runtime_smoke\n' > "${secret_dir}/user"
  printf 'jaxon_runtime_smoke\n' > "${secret_dir}/database"
  printf 'temporary-runtime-smoke-password\n' > "${secret_dir}/password"
  chmod 0400 "${secret_dir}/user" "${secret_dir}/database" "${secret_dir}/password"

  docker volume create "${volume}" >/dev/null
  docker run --detach \
    --name "${container}" \
    --volume "${volume}:/var/lib/postgresql" \
    --mount "type=bind,source=${secret_dir}/user,target=/run/secrets/postgres-user,readonly" \
    --mount "type=bind,source=${secret_dir}/database,target=/run/secrets/postgres-database,readonly" \
    --mount "type=bind,source=${secret_dir}/password,target=/run/secrets/postgres-password,readonly" \
    --env POSTGRES_USER_FILE=/run/secrets/postgres-user \
    --env POSTGRES_DB_FILE=/run/secrets/postgres-database \
    --env POSTGRES_PASSWORD_FILE=/run/secrets/postgres-password \
    "${IMAGE}" >/dev/null
  wait_for_health "${container}"
  docker exec "${container}" psql \
    --username jaxon_runtime_smoke --dbname jaxon_runtime_smoke \
    --set ON_ERROR_STOP=1 \
    --command 'CREATE EXTENSION IF NOT EXISTS vector; CREATE TABLE runtime_persistence(value integer); INSERT INTO runtime_persistence VALUES (1);' \
    >/dev/null
  [[ "$(docker exec "${container}" psql --username jaxon_runtime_smoke \
    --dbname jaxon_runtime_smoke --tuples-only --no-align \
    --command "SELECT extversion FROM pg_extension WHERE extname = 'vector'")" == "0.8.6" ]] || \
    fail "pgvector 0.8.6 was not activated"
  docker stop --timeout 30 "${container}" >/dev/null
  [[ "$(docker inspect --format '{{.State.ExitCode}}' "${container}")" == "0" ]] || \
    fail "PostgreSQL did not stop cleanly"
  docker rm "${container}" >/dev/null

  docker run --detach \
    --name "${container}" \
    --volume "${volume}:/var/lib/postgresql" \
    --mount "type=bind,source=${secret_dir}/user,target=/run/secrets/postgres-user,readonly" \
    --mount "type=bind,source=${secret_dir}/database,target=/run/secrets/postgres-database,readonly" \
    --mount "type=bind,source=${secret_dir}/password,target=/run/secrets/postgres-password,readonly" \
    --env POSTGRES_USER_FILE=/run/secrets/postgres-user \
    --env POSTGRES_DB_FILE=/run/secrets/postgres-database \
    --env POSTGRES_PASSWORD_FILE=/run/secrets/postgres-password \
    "${IMAGE}" >/dev/null
  wait_for_health "${container}"
  [[ "$(docker exec "${container}" psql --username jaxon_runtime_smoke \
    --dbname jaxon_runtime_smoke --tuples-only --no-align \
    --command 'SELECT count(*) FROM runtime_persistence')" == "1" ]] || \
    fail "PostgreSQL data did not persist across restart"
  if docker logs "${container}" 2>&1 | grep --quiet 'temporary-runtime-smoke-password'; then
    fail "PostgreSQL secret appeared in logs"
  fi
  printf 'PostgreSQL runtime smoke, pgvector, _FILE, persistence and shutdown passed.\n'
}

wait_for_sftpgo() {
  local container="$1"
  local port
  port="$(docker port "${container}" 8080/tcp | awk -F: 'NR == 1 {print $NF}')"
  [[ -n "${port}" ]] || fail "SFTPGo API test port was not assigned"
  for _ in {1..90}; do
    if curl --fail --silent --show-error "http://127.0.0.1:${port}/healthz" >/dev/null 2>&1; then
      return
    fi
    sleep 1
  done
  docker logs "${container}" >&2
  fail "SFTPGo health endpoint did not become ready"
}

sftp_fingerprint() {
  local container="$1"
  local port
  port="$(docker port "${container}" 2022/tcp | awk -F: 'NR == 1 {print $NF}')"
  [[ -n "${port}" ]] || fail "SFTPGo test port was not assigned"
  ssh-keyscan -T 5 -p "${port}" -t ed25519 127.0.0.1 2>/dev/null \
    | ssh-keygen -lf - -E sha256 | awk '{print $2}'
}

verify_sftpgo() {
  local container="jaxon-sftpgo-runtime-${RUN_SUFFIX}"
  local state_volume="jaxon-sftpgo-runtime-state-${RUN_SUFFIX}"
  local data_volume="jaxon-sftpgo-runtime-data-${RUN_SUFFIX}"
  local config_dir
  local first_fingerprint
  local second_fingerprint
  config_dir="$(mktemp --directory)"
  CLEANUP_CONTAINERS+=("${container}")
  CLEANUP_VOLUMES+=("${state_volume}" "${data_volume}")
  CLEANUP_DIRECTORIES+=("${config_dir}")

  [[ "$(docker run --rm "${IMAGE}" --version)" == "SFTPGo 2.7.6-62ae9ba3957e9ed52b44a4f885e805e2d7b35972-"* ]] || \
    fail "unexpected SFTPGo version"
  local config_container
  config_container="$(docker create "${IMAGE}")"
  docker cp "${config_container}:/etc/sftpgo/sftpgo.json" "${config_dir}/sftpgo.json"
  docker rm "${config_container}" >/dev/null
  grep --quiet --fixed-strings '"password_authentication": false' "${config_dir}/sftpgo.json" || \
    fail "SFTPGo password authentication is not disabled"
  grep --quiet --fixed-strings '"keyboard_interactive_authentication": false' "${config_dir}/sftpgo.json" || \
    fail "SFTPGo keyboard-interactive authentication is not disabled"
  grep --quiet --fixed-strings '"enabled_ssh_commands": []' "${config_dir}/sftpgo.json" || \
    fail "SFTPGo SSH commands are not disabled"

  docker volume create "${state_volume}" >/dev/null
  docker volume create "${data_volume}" >/dev/null
  docker run --detach \
    --name "${container}" \
    --volume "${state_volume}:/var/lib/sftpgo" \
    --volume "${data_volume}:/srv/sftpgo" \
    --publish 127.0.0.1::2022 \
    --publish 127.0.0.1::8080 \
    "${IMAGE}" >/dev/null
  wait_for_sftpgo "${container}"
  first_fingerprint="$(sftp_fingerprint "${container}")"
  [[ "${first_fingerprint}" == SHA256:* ]] || fail "SFTPGo Ed25519 host key was not available"
  docker stop --timeout 30 "${container}" >/dev/null
  [[ "$(docker inspect --format '{{.State.ExitCode}}' "${container}")" == "0" ]] || \
    fail "SFTPGo did not stop cleanly"
  docker rm "${container}" >/dev/null

  docker run --detach \
    --name "${container}" \
    --volume "${state_volume}:/var/lib/sftpgo" \
    --volume "${data_volume}:/srv/sftpgo" \
    --publish 127.0.0.1::2022 \
    --publish 127.0.0.1::8080 \
    "${IMAGE}" >/dev/null
  wait_for_sftpgo "${container}"
  second_fingerprint="$(sftp_fingerprint "${container}")"
  [[ "${second_fingerprint}" == "${first_fingerprint}" ]] || \
    fail "SFTPGo host key did not persist across restart"
  printf 'SFTPGo runtime identity, health, key-only defaults, persistence and shutdown passed.\n'
}

[[ -n "${IMAGE}" ]] || fail "usage: $0 <postgres-pgvector|sftpgo> <image>"
case "${COMPONENT}" in
  postgres-pgvector) verify_postgres ;;
  sftpgo) verify_sftpgo ;;
  *) fail "unsupported component ${COMPONENT:-<empty>}" ;;
esac
