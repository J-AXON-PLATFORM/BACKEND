#!/bin/sh
set -eu

read_setting() {
  name="$1"
  file_name="${name}_FILE"
  value="$(printenv "${name}" 2>/dev/null || true)"
  file="$(printenv "${file_name}" 2>/dev/null || true)"
  if [ -n "${value}" ] && [ -n "${file}" ]; then
    printf '%s and %s cannot both be set\n' "${name}" "${file_name}" >&2
    exit 1
  fi
  if [ -n "${file}" ]; then
    [ -f "${file}" ] || {
      printf '%s does not reference a regular file\n' "${file_name}" >&2
      exit 1
    }
    value="$(cat "${file}")"
  fi
  printf '%s' "${value}"
}

user="$(read_setting POSTGRES_USER)"
database="$(read_setting POSTGRES_DB)"
[ -n "${user}" ] || user="postgres"
[ -n "${database}" ] || database="${user}"

exec pg_isready --host 127.0.0.1 --port 5432 --username "${user}" --dbname "${database}"
