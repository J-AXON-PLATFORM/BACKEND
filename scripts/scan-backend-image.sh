#!/usr/bin/env bash
# Blocking HIGH/CRITICAL scan of a backend image, accepting only the exact,
# dated exception in security/backend-image-vulnerability-exception.json.
set -euo pipefail

if (($# != 1)); then
  printf 'Usage: %s <image>\n' "$0" >&2
  exit 2
fi
readonly repository="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
readonly trivy="aquasec/trivy:0.75.0@sha256:af6acf9a6b85dfe389a1941505c0ce9efef52a4719635e1a962f022a3d855daa"
work="$(mktemp --directory)"
trap 'rm -rf "${work}"' EXIT
chmod 700 "${work}"

docker run --rm \
  --user "$(id -u):$(id -g)" \
  --group-add "$(stat --format=%g /var/run/docker.sock)" \
  --volume /var/run/docker.sock:/var/run/docker.sock \
  --volume "${work}:/reports" \
  --env HOME=/reports \
  "${trivy}" image \
  --cache-dir /reports/cache \
  --db-repository ghcr.io/aquasecurity/trivy-db:2 \
  --db-repository public.ecr.aws/aquasecurity/trivy-db:2 \
  --severity HIGH,CRITICAL --scanners vuln --no-progress \
  --format json --output /reports/backend-trivy.json \
  "$1"
python3 "${repository}/scripts/ci/verify_backend_image_scan.py" "${work}/backend-trivy.json"
