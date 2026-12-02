#!/usr/bin/env bash
set -euo pipefail

readonly classifier="$(dirname "$0")/classify-changes.sh"
readonly work_file="$(mktemp)"
trap 'rm -f "${work_file}"' EXIT

assert_level() {
  local expected="$1"
  shift
  printf '%s\n' "$@" > "${work_file}"
  local actual
  actual="$(${classifier} "${work_file}")"
  if [[ "${actual}" != "${expected}" ]]; then
    printf 'Expected %s, got %s for: %s\n' "${expected}" "${actual}" "$*" >&2
    exit 1
  fi
}

assert_level DOCS_ONLY doc/docs/16-contexto/TRABAJO_ACTUAL.md
assert_level APPLICATION src/main/java/com/jaxon/support/TicketService.java
assert_level APPLICATION doc/contracts/openapi/4.3/openapi.yaml doc/docs/04-arquitectura/API_CONTRACTS.md
assert_level PLATFORM_FULL src/test/java/com/jaxon/discovery/DiscoverySftpGoClientIntegrationTest.java
assert_level PLATFORM_FULL .github/workflows/backend-ci.yml
assert_level PLATFORM_FULL pom.xml
assert_level PLATFORM_FULL docker/sftpgo/SFTPGo.Dockerfile
assert_level PLATFORM_FULL scripts/verify-openapi.sh
assert_level PLATFORM_FULL unknown/new-path.txt
assert_level PLATFORM_FULL
assert_level PLATFORM_FULL deploy/qa/observability/compose.yaml
assert_level PLATFORM_FULL deploy/qa/manifest.json
assert_level PLATFORM_FULL scripts/verify-qa-observability.sh

readonly observability_plan="$(dirname "$0")/observability-plan.sh"
assert_observability() {
  local expected="$1"
  shift
  printf '%s\n' "$@" > "${work_file}"
  local actual
  actual="$(${observability_plan} "${work_file}")"
  if [[ "${actual}" != "${expected}" ]]; then
    printf 'Expected observability=%s, got %s for: %s\n' "${expected}" "${actual}" "$*" >&2
    exit 1
  fi
}

assert_observability true deploy/qa/observability/grafana/grafana.ini
assert_observability true deploy/qa/compose.yaml
assert_observability true deploy/qa/manifest.json
assert_observability true scripts/verify-qa-observability.sh
assert_observability true scripts/ci/classify-changes.sh
assert_observability true .github/workflows/backend-ci.yml
assert_observability true src/main/resources/application.yml
assert_observability true unknown/new-path.txt
assert_observability true doc/docs/16-contexto/TRABAJO_ACTUAL.md unknown/new-path.txt
assert_observability true
assert_observability false doc/docs/16-contexto/TRABAJO_ACTUAL.md
assert_observability false src/main/java/com/jaxon/support/TicketService.java
assert_observability false pom.xml docker/sftpgo/SFTPGo.Dockerfile scripts/verify-openapi.sh
