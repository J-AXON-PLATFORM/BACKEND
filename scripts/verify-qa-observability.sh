#!/usr/bin/env bash
set -euo pipefail

readonly repository="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly obs="${repository}/deploy/qa/observability"
readonly manifest="${repository}/deploy/qa/manifest.json"
readonly trivy="aquasec/trivy:0.75.0@sha256:af6acf9a6b85dfe389a1941505c0ce9efef52a4719635e1a962f022a3d855daa"
readonly mode="${1:-all}"

static_checks() {
  python3 -m unittest "${obs}/test_observability.py"
  JAXON_QA_SFTP_HOST_KEY="ssh-ed25519 STATIC_VERIFICATION_ONLY" \
    docker compose --file "${repository}/deploy/qa/compose.yaml" config --quiet
  docker compose --file "${obs}/compose.yaml" config --quiet

  local image
  image="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["observabilityImages"]["prometheus"]["reference"])' "${manifest}")"
  docker run --rm --entrypoint /bin/promtool \
    --mount "type=bind,src=${obs}/prometheus,dst=/etc/prometheus,readonly" \
    "${image}" check config /etc/prometheus/prometheus.yml

  image="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["observabilityImages"]["loki"]["reference"])' "${manifest}")"
  docker run --rm --entrypoint /usr/bin/loki \
    --mount "type=bind,src=${obs}/loki/config.yaml,dst=/etc/loki/config.yaml,readonly" \
    "${image}" -verify-config -config.file=/etc/loki/config.yaml

  image="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["observabilityImages"]["tempo"]["reference"])' "${manifest}")"
  docker run --rm --entrypoint /tempo \
    --mount "type=bind,src=${obs}/tempo/config.yaml,dst=/etc/tempo/config.yaml,readonly" \
    "${image}" -config.file=/etc/tempo/config.yaml -config.verify=true

  image="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["observabilityImages"]["alloy"]["reference"])' "${manifest}")"
  docker run --rm --user 473:473 --entrypoint /bin/alloy \
    --mount "type=bind,src=${obs}/alloy/config.alloy,dst=/etc/alloy/config.alloy,readonly" \
    "${image}" fmt --test /etc/alloy/config.alloy
}

supply_chain_checks() {
  work="$(mktemp --directory)"
  trap 'rm -rf "${work}"' EXIT
  mkdir --parents "${work}/reports" "${work}/cache"
  chmod 700 "${work}" "${work}/reports" "${work}/cache"

  mapfile -t names < <(
    python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(*("grafana","prometheus","loki","tempo","alloy"),sep="\n")' "${manifest}"
  )
  local name image id expected_id
  for name in "${names[@]}"; do
    image="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["observabilityImages"][sys.argv[2]]["reference"])' "${manifest}" "${name}")"
    docker pull --platform linux/amd64 "${image}"
    # .Id is the config digest on the classic image store and the manifest
    # digest on containerd; compare the registry digests instead.
    id="$(docker image inspect "${image}" --format '{{json .RepoDigests}}')"
    expected_id="@sha256:${image##*@sha256:}"
    if [[ "${id}" != *"${expected_id}\""* ]]; then
      printf '%s image identity mismatch: %s does not contain %s\n' "${name}" "${id}" "${expected_id}" >&2
      exit 1
    fi
    docker run --rm \
      --user "$(id -u):$(id -g)" \
      --group-add "$(stat --format=%g /var/run/docker.sock)" \
      --mount type=bind,src=/var/run/docker.sock,dst=/var/run/docker.sock,readonly \
      --mount "type=bind,src=${work}/cache,dst=/cache" \
      --mount "type=bind,src=${work}/reports,dst=/reports" \
      "${trivy}" image \
      --cache-dir /cache \
      --db-repository ghcr.io/aquasecurity/trivy-db:2 \
      --db-repository public.ecr.aws/aquasecurity/trivy-db:2 \
      --skip-version-check --scanners vuln --severity HIGH,CRITICAL \
      --format json --output "/reports/${name}-trivy.json" "${image}"
    python3 "${obs}/verify_vulnerability_report.py" \
      "${name}" "${work}/reports/${name}-trivy.json"
    docker run --rm \
      --user "$(id -u):$(id -g)" \
      --group-add "$(stat --format=%g /var/run/docker.sock)" \
      --mount type=bind,src=/var/run/docker.sock,dst=/var/run/docker.sock,readonly \
      --mount "type=bind,src=${work}/cache,dst=/cache" \
      --mount "type=bind,src=${work}/reports,dst=/reports" \
      "${trivy}" image \
      --cache-dir /cache \
      --db-repository ghcr.io/aquasecurity/trivy-db:2 \
      --db-repository public.ecr.aws/aquasecurity/trivy-db:2 \
      --skip-version-check --scanners vuln --format cyclonedx \
      --output "/reports/${name}.cdx.json" "${image}"
    python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert d["bomFormat"] == "CycloneDX"' \
      "${work}/reports/${name}.cdx.json"
  done
  rm -rf "${work}"
  trap - EXIT
}

compose_obs() {
  JAXON_QA_ROOT="${work}" \
  JAXON_GRAFANA_PORT="${port}" \
  JAXON_OBS_NETWORK_NAME="${obs_network}" \
  JAXON_OBS_EDGE_NETWORK_NAME="${edge_network}" \
    docker compose --project-name "${project}" "${compose_files[@]}" "$@"
}

start_isolated_stack() {
  local override="${1:-}"
  work="$(mktemp --directory)"
  project="jaxon-obs-ci-${RANDOM}-$$"
  obs_network="${project}-internal"
  edge_network="${project}-edge"
  port="$((13000 + RANDOM % 1000))"
  compose_files=(--file "${obs}/compose.yaml")
  if [[ -n "${override}" ]]; then
    compose_files+=(--file "${override}")
  fi
  cleanup_smoke() {
    compose_obs down --volumes --remove-orphans >/dev/null 2>&1 || true
    docker network rm "${obs_network}" >/dev/null 2>&1 || true
    local cleaner
    cleaner="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["observabilityImages"]["grafana"]["reference"])' "${manifest}")"
    docker run --rm --user 0:0 --network none --entrypoint /bin/sh \
      --mount "type=bind,src=${work},dst=/target" "${cleaner}" \
      -c 'find /target -mindepth 1 -delete' >/dev/null 2>&1 || true
    rm -rf "${work}"
  }
  trap cleanup_smoke EXIT

  mkdir --parents \
    "${work}/data/observability/backend-logs" \
    "${work}/data/observability/grafana" \
    "${work}/data/observability/prometheus" \
    "${work}/data/observability/loki" \
    "${work}/data/observability/tempo" \
    "${work}/secrets/observability" \
    "${work}/secrets/tls"
  grafana_password="$(openssl rand -hex 24)"
  printf '%s\n' "${grafana_password}" \
    > "${work}/secrets/observability/grafana-admin-password"
  openssl req -x509 -newkey rsa:2048 -nodes -days 2 \
    -subj '/CN=localhost' \
    -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' \
    -keyout "${work}/secrets/tls/tls.key" \
    -out "${work}/secrets/tls/tls.crt" >/dev/null 2>&1
  cp "${work}/secrets/tls/tls.crt" "${work}/secrets/tls/ca.crt"
  chmod 400 \
    "${work}/secrets/observability/grafana-admin-password" \
    "${work}/secrets/tls/tls.key"
  chmod 444 "${work}/secrets/tls/tls.crt" "${work}/secrets/tls/ca.crt"
  setfacl -m u:472:x "${work}" "${work}/secrets" \
    "${work}/secrets/observability" "${work}/secrets/tls"
  setfacl -m u:472:r \
    "${work}/secrets/observability/grafana-admin-password" \
    "${work}/secrets/tls/tls.key" "${work}/secrets/tls/tls.crt" \
    "${work}/secrets/tls/ca.crt"
  local spec directory uid
  for spec in grafana:472 prometheus:65534 loki:10001 tempo:10001; do
    directory="${spec%%:*}"
    uid="${spec##*:}"
    chmod 700 "${work}/data/observability/${directory}"
    setfacl -m "u:${uid}:rwx,d:u:${uid}:rwx" \
      "${work}/data/observability/${directory}"
  done
  chmod 700 "${work}/data/observability/backend-logs"
  setfacl -m 'u:10001:rwx,d:u:10001:rwx,u:473:r-x,d:u:473:r-x' \
    "${work}/data/observability/backend-logs"

  if [[ -n "${override}" ]]; then
    cp "${override}" "${work}/override.yaml"
    compose_files=(--file "${obs}/compose.yaml" --file "${work}/override.yaml")
  fi
  "${@:2}"
  docker network create --internal "${obs_network}" >/dev/null
  compose_obs up --detach --wait --wait-timeout 180
}

smoke_checks() {
  start_isolated_stack

  mapfile -t containers < <(
    compose_obs ps --quiet
  )
  if ((${#containers[@]} != 5)); then
    printf 'Expected five observability containers, got %s\n' "${#containers[@]}" >&2
    exit 1
  fi
  local container service published memory nano_cpus networks mounts
  for container in "${containers[@]}"; do
    service="$(docker inspect "${container}" --format '{{index .Config.Labels "com.docker.compose.service"}}')"
    published="$(docker inspect "${container}" --format '{{json .HostConfig.PortBindings}}')"
    memory="$(docker inspect "${container}" --format '{{.HostConfig.Memory}}')"
    nano_cpus="$(docker inspect "${container}" --format '{{.HostConfig.NanoCpus}}')"
    mounts="$(docker inspect "${container}" --format '{{range .Mounts}}{{.Source}}:{{.Destination}} {{end}}')"
    [[ "${memory}" -gt 0 && "${nano_cpus}" -gt 0 ]]
    [[ "${mounts}" != *"/var/run/docker.sock"* ]]
    if [[ "${service}" == "grafana" ]]; then
      [[ "${published}" == *"127.0.0.1"* ]]
      [[ "${published}" == *"\"HostPort\":\"${port}\""* ]]
    else
      [[ "${published}" == "null" || "${published}" == "{}" ]]
    fi
    if [[ "${service}" == "prometheus" || "${service}" == "tempo" ]]; then
      networks="$(docker inspect "${container}" --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}} {{end}}')"
      [[ "${networks}" == "${obs_network} " ]]
    fi
  done

  curl --fail --silent --show-error \
    --cacert "${work}/secrets/tls/ca.crt" \
    "https://localhost:${port}/api/health" >/dev/null
  local grafana
  grafana="$(
    compose_obs ps --quiet grafana
  )"
  docker exec "${grafana}" curl --fail --silent \
    --user "qa-observability-admin:${grafana_password}" \
    --cacert /run/tls/ca.crt https://localhost:3000/api/search \
    > "${work}/dashboards.json"
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert len([x for x in d if x.get("type") == "dash-db"]) == 5' \
    "${work}/dashboards.json"
  docker exec "${grafana}" curl --fail --silent \
    --user "qa-observability-admin:${grafana_password}" \
    --cacert /run/tls/ca.crt https://localhost:3000/api/v1/provisioning/alert-rules \
    > "${work}/alert-rules.json"
  python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); assert len(d) >= 8' \
    "${work}/alert-rules.json"
  docker exec "${grafana}" curl --fail --silent \
    --user "qa-observability-admin:${grafana_password}" \
    --cacert /run/tls/ca.crt https://localhost:3000/api/admin/settings \
    > "${work}/grafana-settings.json"
  docker exec "${grafana}" curl --fail --silent \
    --user "qa-observability-admin:${grafana_password}" \
    --cacert /run/tls/ca.crt 'https://localhost:3000/api/users/search?perpage=100&page=1' \
    > "${work}/grafana-users.json"
  docker exec "${grafana}" curl --fail --silent \
    --user "qa-observability-admin:${grafana_password}" \
    --cacert /run/tls/ca.crt https://localhost:3000/metrics \
    > "${work}/grafana-metrics.txt"
  python3 - "${work}" <<'PY'
import json
from pathlib import Path
import re
import sys
root = Path(sys.argv[1])
settings = json.loads((root / "grafana-settings.json").read_text())
expected = {
    ("users", "allow_sign_up"): "false",
    ("auth.anonymous", "enabled"): "false",
    ("zanzana.client", "primary_engine"): "rbac",
    ("zanzana.server", "check_query_cache_enabled"): "false",
    ("zanzana.server", "http_addr"): "",
    ("zanzana.reconciler", "mode"): "disabled",
    ("grpc_server", "enabled"): "false",
}
for location, wanted in expected.items():
    assert str(settings[location[0]][location[1]]).lower() == wanted, location
users = json.loads((root / "grafana-users.json").read_text())["users"]
assert len(users) == 1 and users[0]["login"] == "qa-observability-admin"
for line in (root / "grafana-metrics.txt").read_text().splitlines():
    if line and not line.startswith("#") and line.split("{", 1)[0].startswith("openfga_"):
        assert float(line.rsplit(" ", 1)[-1]) == 0.0, line
PY
  local route code
  for route in \
    /stores/test/check /stores/test/batch-check /stores/test/list-objects \
    /api/authz/check /api/authz/batch-check /api/authz/list-objects; do
    code="$(
      docker exec "${grafana}" curl --silent --output /dev/null \
        --write-out '%{http_code}' \
        --user "qa-observability-admin:${grafana_password}" \
        --cacert /run/tls/ca.crt --header 'Content-Type: application/json' \
        --request POST --data '{}' "https://localhost:3000${route}"
    )"
    [[ "${code}" == 404 ]]
  done

  printf '{"@timestamp":"%s","level":"INFO","message":"observability-smoke","service.name":"jaxon-backend","service.environment":"qa","correlationId":"obs-smoke-correlation","traceId":"0123456789abcdef0123456789abcdef"}\n' \
    "$(date --utc '+%Y-%m-%dT%H:%M:%S.%NZ')" \
    > "${work}/data/observability/backend-logs/backend-smoke.json"
  local now start end trace_payload
  now="$(date +%s%N)"
  start="${now}"
  end="$((now + 1000000))"
  trace_payload="$(printf '{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"jaxon-backend"}}]},"scopeSpans":[{"scope":{"name":"jaxon-obs-smoke"},"spans":[{"traceId":"0123456789abcdef0123456789abcdef","spanId":"0123456789abcdef","name":"observability-smoke","kind":2,"startTimeUnixNano":"%s","endTimeUnixNano":"%s","status":{"code":1}}]}]}]}' "${start}" "${end}")"
  docker exec "${grafana}" curl --fail --silent \
    --header 'Content-Type: application/json' \
    --data "${trace_payload}" http://alloy:4318/v1/traces >/dev/null

  local found_log=false found_trace=false found_metric=false attempt
  for attempt in $(seq 1 30); do
    if docker exec "${grafana}" curl --fail --silent --get \
      --data-urlencode 'query={service="jaxon-backend"} |= "obs-smoke-correlation"' \
      http://loki:3100/loki/api/v1/query_range | grep obs-smoke-correlation >/dev/null; then
      found_log=true
    fi
    if docker exec "${grafana}" curl --fail --silent \
      http://tempo:3200/api/traces/0123456789abcdef0123456789abcdef \
      | grep observability-smoke >/dev/null; then
      found_trace=true
    fi
    if docker exec "${grafana}" curl --fail --silent --get \
      --data-urlencode 'query=up{job="prometheus"}' \
      http://prometheus:9090/api/v1/query | grep '"value"' >/dev/null; then
      found_metric=true
    fi
    [[ "${found_log}" == true && "${found_trace}" == true && "${found_metric}" == true ]] && break
    sleep 2
  done
  [[ "${found_log}" == true && "${found_trace}" == true && "${found_metric}" == true ]]
  local job
  for job in grafana prometheus loki tempo alloy; do
    for attempt in $(seq 1 30); do
      if docker exec "${grafana}" curl --fail --silent --get \
        --data-urlencode "query=up{job=\"${job}\"} == 1" \
        http://prometheus:9090/api/v1/query | grep '"value"' >/dev/null; then
        break
      fi
      [[ "${attempt}" == 30 ]] && { printf 'target %s is not up\n' "${job}" >&2; exit 1; }
      sleep 2
    done
  done

  alert_state() {
    docker exec "${grafana}" curl --fail --silent \
      --user "qa-observability-admin:${grafana_password}" \
      --cacert /run/tls/ca.crt \
      https://localhost:3000/api/prometheus/grafana/api/v1/rules \
      | python3 -c 'import json,sys
d=json.load(sys.stdin)
for g in d["data"]["groups"]:
    for r in g["rules"]:
        if r["name"] == "JaxonTelemetryTargetDown":
            print(r["state"]); raise SystemExit
print("absent")'
  }
  wait_alert() {
    local wanted="$1" limit="$2" state elapsed=0
    while (( elapsed < limit )); do
      state="$(alert_state)"
      if [[ "${state}" == "${wanted}" ]]; then
        printf 'JaxonTelemetryTargetDown: %s after %ss\n' "${state}" "${elapsed}"
        return 0
      fi
      sleep 5
      elapsed=$((elapsed + 5))
    done
    printf 'JaxonTelemetryTargetDown did not reach %s (last=%s)\n' "${wanted}" "${state}" >&2
    exit 1
  }
  wait_alert inactive 120
  compose_obs stop alloy
  wait_alert pending 180
  wait_alert firing 480
  compose_obs start alloy
  wait_alert inactive 240

  cleanup_smoke
  trap - EXIT
  printf 'observability smoke: PASS\n'
}

image_ref() {
  python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["observabilityImages"][sys.argv[2]]["reference"])' \
    "${manifest}" "$1"
}

backfill_prometheus_probe() {
  # Two synthetic samples outside the stack: one 20 days old, one 1 day old.
  local now old recent
  now="$(date +%s)"
  old="$((now - 20 * 86400))"
  recent="$((now - 86400))"
  {
    printf '# TYPE jaxon_retention_probe gauge\n'
    printf 'jaxon_retention_probe{age="old"} 1 %s\n' "${old}" "$((old + 60))"
    printf 'jaxon_retention_probe{age="recent"} 1 %s\n' "${recent}" "$((recent + 60))"
    printf '# EOF\n'
  } > "${work}/probe.om"
  chmod 444 "${work}/probe.om"
  docker run --rm --user 65534:65534 --network none --entrypoint /bin/promtool \
    --mount "type=bind,src=${work}/probe.om,dst=/probe.om,readonly" \
    --mount "type=bind,src=${work}/data/observability/prometheus,dst=/prometheus" \
    "$(image_ref prometheus)" tsdb create-blocks-from openmetrics /probe.om /prometheus >/dev/null
}

retention_checks() {
  # Retention values are the real 336h/14d ones. The override only shortens
  # scheduling intervals and allows ingesting a deliberately old sample.
  local override
  override="$(mktemp)"
  cat > "${override}" <<'YAML'
services:
  loki:
    command: ["-config.file=/etc/loki/config.yaml", "-target=all", "-validation.reject-old-samples=false", "-compactor.compaction-interval=1m", "-compactor.retention-delete-delay=1m"]
  tempo:
    command: ["-config.file=/etc/tempo/config.yaml", "-target=all", "-storage.trace.blocklist_poll=20s", "-backend-scheduler.provider.workbackend-scheduler.retention-interval=30s", "-live-store.complete-block-timeout=1m"]
YAML
  start_isolated_stack "${override}" backfill_prometheus_probe
  rm -f "${override}"
  local grafana
  grafana="$(compose_obs ps --quiet grafana)"

  span_payload() {
    printf '{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"jaxon-backend"}}]},"scopeSpans":[{"spans":[{"traceId":"%s","spanId":"%s","name":"%s","kind":2,"startTimeUnixNano":"%s","endTimeUnixNano":"%s"}]}]}]}' \
      "$1" "${1:0:16}" "$2" "$3" "$(($3 + 1000000))"
  }
  local old_trace=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa recent_trace=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
  docker exec "${grafana}" curl --fail --silent --header 'Content-Type: application/json' \
    --data "$(span_payload "${old_trace}" retention-old-span "$(date -d '20 days ago' +%s%N)")" \
    http://alloy:4318/v1/traces >/dev/null
  printf '{"@timestamp":"%s","level":"WARN","message":"retention-old-log"}\n' \
    "$(date -u -d '20 days ago' +%Y-%m-%dT%H:%M:%S.%NZ)" \
    > "${work}/data/observability/backend-logs/backend-old.json"
  # Let Tempo cut the old block before the recent span arrives.
  sleep 90
  docker exec "${grafana}" curl --fail --silent --header 'Content-Type: application/json' \
    --data "$(span_payload "${recent_trace}" retention-recent-span "$(date -d '1 day ago' +%s%N)")" \
    http://alloy:4318/v1/traces >/dev/null
  printf '{"@timestamp":"%s","level":"INFO","message":"retention-recent-log"}\n' \
    "$(date -u -d '1 day ago' +%Y-%m-%dT%H:%M:%S.%NZ)" \
    > "${work}/data/observability/backend-logs/backend-recent.json"
  sleep 20
  docker exec "${grafana}" curl --fail --silent --request POST http://loki:3100/flush >/dev/null

  loki_window() {
    docker exec "${grafana}" curl --fail --silent --get \
      --data-urlencode 'query={service="jaxon-backend"} |= "retention-"' \
      --data-urlencode "start=$(date -d "$1" +%s)000000000" \
      --data-urlencode "end=$(date -d "$2" +%s)000000000" \
      http://loki:3100/loki/api/v1/query_range | grep -o 'retention-[a-z]*-log' | sort -u | tr -d '\n'
  }
  trace_code() {
    docker exec "${grafana}" curl --silent --output /dev/null --write-out '%{http_code}' \
      "http://tempo:3200/api/traces/$1"
  }
  prometheus_ages() {
    docker exec "${grafana}" curl --fail --silent --get \
      --data-urlencode 'query=count by (age) (count_over_time(jaxon_retention_probe[30d]))' \
      http://prometheus:9090/api/v1/query | grep -o '"age":"[a-z]*"' | sort | tr -d '\n'
  }

  [[ "$(loki_window '2 days ago' now)" == retention-recent-log ]]
  [[ "$(trace_code "${recent_trace}")" == 200 ]]
  [[ "$(prometheus_ages)" == '"age":"recent"' ]]
  printf 'prometheus: 20-day sample removed, 1-day sample kept\n'

  local elapsed=0 tempo_done=false loki_marked=false
  while (( elapsed < 2100 )); do
    if [[ "${tempo_done}" == false && "$(trace_code "${old_trace}")" == 404 ]]; then
      tempo_done=true
      printf 'tempo: 20-day trace removed after %ss\n' "${elapsed}"
    fi
    if [[ "${loki_marked}" == false ]] && docker exec "${grafana}" curl --fail --silent \
      http://loki:3100/metrics | grep '^loki_boltdb_shipper_retention_marker_count_total{.*} [1-9]' >/dev/null; then
      loki_marked=true
      printf 'loki: compactor marked expired chunks after %ss\n' "${elapsed}"
    fi
    [[ "${tempo_done}" == true && "${loki_marked}" == true ]] && break
    sleep 30
    elapsed=$((elapsed + 30))
  done
  [[ "${tempo_done}" == true && "${loki_marked}" == true ]]
  # Marking only queues chunks; wait until the sweeper has really deleted them
  # (after retention_delete_delay), then drop query caches by restarting Loki.
  local swept=false metrics_text
  for attempt in $(seq 1 60); do
    metrics_text="$(docker exec "${grafana}" curl --fail --silent http://loki:3100/metrics || true)"
    if grep -E '^loki_[a-z_]*retention_sweeper_chunk_deleted_duration_seconds_count\{[^}]*status="success"[^}]*\} [1-9]' <<<"${metrics_text}" >/dev/null \
      && grep -E '^loki_[a-z_]*retention_sweeper_marker_files_deleted_total(\{[^}]*\})? [1-9]' <<<"${metrics_text}" >/dev/null; then
      swept=true
      break
    fi
    sleep 15
  done
  if [[ "${swept}" != true ]]; then
    printf 'loki sweeper did not delete the expired chunks\n' >&2
    grep -E 'retention_sweeper' <<<"${metrics_text}" >&2 || true
    exit 1
  fi
  printf 'loki: sweeper deleted expired chunks\n'
  compose_obs restart loki >/dev/null
  local attempt
  for attempt in $(seq 1 30); do
    docker exec "${grafana}" curl --fail --silent http://loki:3100/ready >/dev/null 2>&1 && break
    sleep 2
  done
  local old_logs="" recent_logs=""
  for attempt in $(seq 1 20); do
    old_logs="$(loki_window '21 days ago' '19 days ago' || true)"
    recent_logs="$(loki_window '2 days ago' now || true)"
    [[ -z "${old_logs}" && "${recent_logs}" == retention-recent-log ]] && break
    sleep 15
  done
  if [[ -n "${old_logs}" || "${recent_logs}" != retention-recent-log ]]; then
    printf 'loki retention failed: old=[%s] recent=[%s]\n' "${old_logs}" "${recent_logs}" >&2
    exit 1
  fi
  [[ "$(trace_code "${recent_trace}")" == 200 ]]
  printf 'loki: 20-day log removed, 1-day log kept\n'
  cleanup_smoke
  trap - EXIT
  printf 'observability retention: PASS\n'
}

case "${mode}" in
  static)
    static_checks
    ;;
  supply-chain)
    supply_chain_checks
    ;;
  smoke)
    smoke_checks
    ;;
  retention)
    retention_checks
    ;;
  all)
    static_checks
    supply_chain_checks
    smoke_checks
    retention_checks
    ;;
  *)
    printf 'Usage: %s [static|supply-chain|smoke|retention|all]\n' "$0" >&2
    exit 2
    ;;
esac
