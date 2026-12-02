# J-AXON QA local runbook

## Scope

This runbook operates only the authorized persistent QA installation:

- installation ID: `jaxon-qa-local-001`;
- root: `/home/usuario/Documentos/J-AXON-QA`;
- web: `https://localhost` on loopback port 443;
- SFTP: loopback port 2022;
- synthetic data only;
- `PRODUCTION_READY = NO`.

It does not install a system CA, use `sudo`, publish artifacts, or operate
Production.

## Install

```bash
./deploy/qa/qa.py preflight
./deploy/qa/qa.py install
./deploy/qa/qa.py seed
./deploy/qa/qa.py e2e
```

The installer generates independent secrets, a laboratory CA, an HTTPS
certificate, bootstraps PostgreSQL and SFTPGo, applies exactly 49 Flyway
migrations using `jaxon_migrator`, starts runtime as `jaxon_runtime`, and writes
an atomic deployment inventory. The runtime DDL-negative check is mandatory.

Use the CA explicitly:

```bash
curl --cacert /home/usuario/Documentos/J-AXON-QA/secrets/tls/ca.crt \
  https://localhost/
```

## Normal checks and shutdown

```bash
./deploy/qa/qa.py smoke
./deploy/qa/qa.py inventory
./deploy/qa/qa.py stop
```

`docker compose up -d` is idempotent only after `prepare-sftp` has recorded the
persistent host key. Do not pass secrets in `.env` or command arguments.

## Upgrade/redeploy

1. close external writers;
2. retain the latest inventory and create a logical QA checkpoint;
3. update only closed digests/checksums in `manifest.json` and `compose.yaml`;
4. pull and verify every artifact;
5. run the isolated migration phase;
6. recreate steady state;
7. execute smoke and the complete synthetic E2E;
8. write a new inventory and reopen writers.

The executable same-release drills are:

```bash
./deploy/qa/qa.py redeploy
./deploy/qa/qa.py upgrade
./deploy/qa/qa.py rollback --inventory deployment-YYYYMMDDTHHMMSSZ.json
./deploy/qa/qa.py roll-forward
```

`rollback` accepts only an inventory whose complete image set equals the closed
manifest and whose schema has all 49 migrations. Any other target fails closed
and requires roll-forward.

Flyway migrations are forward-only and are never edited. A binary rollback is
allowed only when the previous binary is compatible with the current schema.
Otherwise roll forward. A same-host QA checkpoint is not DR, WAL/PITR, or a
Production backup.

## Local DR mechanics

`OLA7-DR-001a` adds an isolated synthetic verifier for pgBackRest physical
backup/WAL/PITR, restic filesystem backup and a coordinated recovery manifest.
It deliberately does not attach to this active QA installation:

```bash
./deploy/qa/dr/verify-local-dr.sh
```

See [`dr/RUNBOOK.md`](dr/RUNBOOK.md) for its exact scope and negative cases.
The result remains on the same computer and failure domain, so it is not an
external copy, does not protect against total host loss and does not prove
Production RPO/RTO.

## Local observability

`OLA7-OBS-001a` adds a separate, loopback-only observability plane (Grafana on
`127.0.0.1:3001`) that the core never depends on:

```bash
./deploy/qa/qa.py prepare-observability
./deploy/qa/qa.py observability-up
./deploy/qa/qa.py observability-down
```

See [`observability/RUNBOOK.md`](observability/RUNBOOK.md) for scope,
temporary QA-only vulnerability exceptions, alerts and retention.

## Reset

Preview is always available:

```bash
./deploy/qa/qa.py reset --dry-run
```

Destruction requires both exact confirmations:

```bash
./deploy/qa/qa.py reset \
  --confirm-environment qa \
  --confirm-installation-id jaxon-qa-local-001
```

Reset refuses a missing or mismatched marker and can delete only inventoried
children of the exact QA root. It does not delete images, checkouts, or other
Compose projects. Reinstallation requires running `install` again.

## Known QA limitation

NGINX deliberately does not forward or trust generic `X-Forwarded-*` headers.
The backend therefore observes the proxy address and login rate limiting is
grouped by that address in this local QA topology.
