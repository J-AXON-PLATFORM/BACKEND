#!/usr/bin/env bash
# Decide whether the QA observability verification must run for a set of
# changed paths. Fail-closed: empty input or any unrecognized path => true.
set -euo pipefail

if (($# != 1)) || [[ ! -f "$1" ]]; then
  printf 'Usage: %s <changed-paths-file>\n' "$0" >&2
  exit 2
fi

run=false
found=false
while IFS= read -r path || [[ -n "${path}" ]]; do
  [[ -z "${path}" ]] && continue
  found=true
  case "${path}" in
    deploy/qa/*|scripts/verify-qa-observability.sh|scripts/ci/*|.github/*|src/main/resources/application.yml)
      run=true
      break
      ;;
    doc/*|README.md|AGENTS.md|src/main/java/*|src/test/*|src/main/resources/db/*|pom.xml|.mvn/*|mvnw|mvnw.cmd|Dockerfile|docker/*|compose*.yml|compose*.yaml|.env.example|scripts/*)
      ;;
    *)
      run=true
      break
      ;;
  esac
done < "$1"

if [[ "${found}" != "true" ]]; then
  run=true
fi

printf '%s\n' "${run}"
if [[ -n "${GITHUB_OUTPUT:-}" ]]; then
  printf 'observability=%s\n' "${run}" >> "${GITHUB_OUTPUT}"
fi
