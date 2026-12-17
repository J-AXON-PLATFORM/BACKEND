# J-AXON QA observability runbook

## Scope

`OLA7-OBS-001a` (`AC-JAXON-112`) operates a local, QA-only observability plane
for the installation `jaxon-qa-local-001`:

| Component | Version | Role | Host exposure |
|---|---|---|---|
| Grafana OSS | 13.3.3 (Ubuntu image) | dashboards and local alerting | `https://localhost:3001` (loopback only) |
| Prometheus | 3.17.0 | metrics, 14 d / 5 GB | none |
| Loki | 3.7.11 | logs, 14 d (336 h) | none |
| Tempo | 3.1.2 | traces, 14 d (336 h) | none |
| Grafana Alloy | 1.23.0 | file logs and OTLP/HTTP traces | none |

All images are pinned by digest in `deploy/qa/manifest.json`
(`observabilityImages`). It is a separate Compose project
(`jaxon-qa-local-001-observability`). Stopping, recreating or losing it never
stops the core, never changes readiness and never touches business data.

Out of scope: Production, LAN/Internet exposure, SaaS, external notification
channels, plugins, PostgreSQL exporter, host/node exporters, Docker socket,
backup/host-disk metrics, HA. `PRODUCTION_READY = NO`.

## Topology and controls

- Core Compose owns the internal network `jaxon-qa-local-001-observability`.
  Only `backend` joins it from the core. Prometheus, Loki, Tempo and Alloy are
  attached only to that internal network; Grafana also joins a separate edge
  network solely to publish `127.0.0.1:3001`.
- Backend keeps JSON logs on stdout and additionally writes rotated JSON to
  `data/observability/backend-logs` (10 MB per file, 14 files, 256 MB cap).
  Alloy mounts that directory read-only; nothing else from the host.
- Backend exports traces with OTLP/HTTP to `alloy:4318`, head sampling 10 %.
  Alloy forwards only to Tempo OTLP/gRPC `tempo:4317`. Tempo exposes no other
  receiver. A missing Alloy only drops spans; it is not a dependency.
- Prometheus scrapes backend `/actuator/prometheus` and the five OBS targets.
  No remote write, admin API or lifecycle API.
- Every service is read-only root FS, `no-new-privileges`, all capabilities
  dropped, non-root, with CPU/memory limits: Grafana 0.5 CPU/512 MiB,
  Prometheus 1 CPU/1 GiB, Loki 1 CPU/1 GiB, Tempo 0.75 CPU/768 MiB,
  Alloy 0.5 CPU/512 MiB. Storage budget: ≤21 GiB in total.

## Temporary QA-only vulnerability exceptions

Exact allowlists, each bound to the image digest (`boundReference`), CVE set
and configuration hashes in the manifest, renewed by `AC-JAXON-113`. Each
renewal lasts at most **30 days** from `scannedAt`; current expiry
**2027-01-14**, or immediately when an official corrected image exists. Any
other HIGH/CRITICAL finding blocks. Not valid for Production; no precedent.

| Image | Allowed findings | Compensating controls (all tested) |
|---|---|---|
| Grafana 13.3.3-ubuntu | CVE-2026-136270, CVE-2026-137181, CVE-2026-150246, CVE-2026-21728, CVE-2026-28377, CVE-2026-97044, CVE-2026-97047, CVE-2026-97048, CVE-2026-97049, CVE-2026-97050, CVE-2026-97053 | Zanzana/OpenFGA disabled, RBAC primary engine, OpenFGA HTTP/gRPC disabled, every OpenFGA cache off, reconciler off, `Check`/`BatchCheck`/`ListObjects` return 404, OpenFGA counters stay 0, a single QA admin, anonymous and signup off, no plugin install/preinstall/update checks, loopback only |
| Tempo 3.1.2 | GHSA-vf52-ppm4-c35w, CVE-2026-97044, CVE-2026-97047, CVE-2026-97048, CVE-2026-97049, CVE-2026-97050, CVE-2026-97053 | no published port, internal network only, OTLP only from Alloy, no JWK/OIDC/JOSE/auth or external key processing, no HTML endpoint, CPU/memory limits |
| Prometheus 3.17.0 | CVE-2026-97044, CVE-2026-97047, CVE-2026-97048, CVE-2026-97049, CVE-2026-97050, CVE-2026-97053 | no published port, internal network only, CPU/memory limits |
| Loki 3.7.11 | CVE-2026-97044, CVE-2026-97047, CVE-2026-97048, CVE-2026-97049, CVE-2026-97053 | no published port, internal network only, CPU/memory limits |
| Alloy 1.23.0 | CVE-2026-150246, CVE-2026-97044, CVE-2026-97047 | no published port, internal network only, read-only log mount, CPU/memory limits |

The Go stdlib/`x/net` findings (fixed in Go 1.26.12/1.27.5 and `x/net` v0.64.0)
appeared in the Trivy database on 2026-12-16, before any official rebuilt image
existed; remove them as soon as corrected official images are adopted.

`./scripts/verify-qa-observability.sh supply-chain` re-scans each digest with
Trivy 0.75.0 and fails if the finding set is not exactly the allowlist, if any
CRITICAL appears, if the exception is not bound to the pinned digest, exceeds
30 days from `scannedAt` or has expired. The static tests fail if a
digest, the allowlist, the expiry, a protected configuration file or the port
exposure changes.

When an official corrected image appears: stop using the exception, update the
digest, re-run all gates and remove the allowlist. After the expiry the gates
fail closed; do not extend the date without a new explicit authorization.

### Procedure when the vulnerability database adds findings

The Trivy database is refreshed daily, so an unchanged image can start failing.
When a gate reports `vulnerability set is not exact`, `restic scan: FAIL` or
`backend image scan: FAIL`:

1. Re-run `./scripts/verify-qa-observability.sh supply-chain`,
   `./deploy/qa/dr/verify-local-dr.sh` and
   `./scripts/scan-backend-image.sh jaxon-backend:ci` to list the exact new IDs.
2. Check whether an official corrected image or base exists. If it does, adopt
   it by digest and remove the exception; this is always preferred.
3. Otherwise, request a scoped authorization to add the exact IDs to the
   existing exception (`deploy/qa/manifest.json`, `deploy/qa/dr/versions.json`
   or `security/backend-image-vulnerability-exception.json`), updating
   `scannedAt` and keeping the expiry within 30 days.
4. A finding that disappears must also be removed: stale exceptions fail.
5. CRITICAL findings are never accepted; `--ignore-unfixed` is not used.

## Preconditions

- Active core QA installed (`deploy/qa/RUNBOOK.md`); the core has created the
  network `jaxon-qa-local-001-observability`.
- Free: 4 logical CPUs, 6 GiB RAM, 30 GiB disk on the QA filesystem.
- Port `127.0.0.1:3001` free.

## Start, status and stop

```bash
./deploy/qa/qa.py prepare-observability   # idempotent, safe on active QA
docker compose --file deploy/qa/compose.yaml up --detach backend   # only once, to apply logging/OTLP settings
./deploy/qa/qa.py observability-up
./deploy/qa/qa.py observability-status
./deploy/qa/qa.py observability-down      # core keeps running
```

Recreating only `backend` does not reset or migrate data. Never use `reset`
to operate observability.

Access: `https://localhost:3001`, user `qa-observability-admin`, password in
`secrets/observability/grafana-admin-password` (0400). Use the QA CA from
`secrets/tls/ca.crt`.

## Dashboards

Exactly five, provisioned read-only from Git: `J-AXON Overview`,
`Collector / Agents`, `Backend / PostgreSQL`, `Integrations`, `Operations`.
Panels show `SIN SEÑAL` when there is no series; `0` is a real zero and a
query error is shown as an error. Native PostgreSQL metrics, DocumentStorage,
n8n, last backup and host disk are deliberately `SIN SEÑAL`.

## Alerts

Evaluated locally by Grafana every 30 s; no external notification channel.
`NoData` stays `NoData` (never OK) and query errors surface as `Error`.

| Alert | Condition | For | Severity |
|---|---|---|---|
| JaxonBackendDown | backend scrape down | 2m | critical |
| JaxonHigh5xxRate | 5xx ratio > 5 % with ≥20 requests/5 min | 5m | warning |
| JaxonCritical5xxRate | 5xx ratio > 20 % with ≥20 requests/5 min | 5m | critical |
| JaxonHighHttpP95 | p95 > 1 s with ≥20 requests/10 min | 10m | warning |
| JaxonDbPoolSaturation | Hikari active/max > 80 % | 10m | warning |
| JaxonDbPoolPending | Hikari pending > 0 | 5m | critical |
| JaxonJvmHeapHigh | heap used/max > 85 % | 15m | warning |
| JaxonTelemetryTargetDown | any OBS target down | 5m | warning |

Thresholds are initial QA values, not SLOs; review after seven days.

### Common triage

1. Confirm state (`pending`/`firing`) and the time window in Grafana.
2. Check target health (`Operations`) and `observability-status`.
3. Find logs by service and `correlationId` in Loki.
4. Open the trace by `traceId` (log → trace link).
5. Confirm functional impact via core `./deploy/qa/qa.py smoke`.
6. Record evidence, timestamps and digests.
7. Mitigate without mutating business data outside its APIs.
8. Close only after recovery and cause are confirmed.

### Specific cases

- **Backend down / readiness**: `docker compose -f deploy/qa/compose.yaml ps`,
  backend logs, database health; restart only `backend`.
- **5xx / latency**: filter logs by status and route, open slow traces.
- **Hikari saturation / pending**: inspect long requests in traces, database
  health; do not change pool sizes without a decision.
- **No logs**: check `data/observability/backend-logs` contains
  `backend.json`, ACLs (`getfacl`), Alloy health.
- **No traces**: sampling is 10 %; check Alloy and Tempo health. Missing spans
  never affect the core.
- **Telemetry target down**: `observability-status`, container logs, restart the
  single service.
- **Disk or retention**: see below; never delete data under PostgreSQL,
  documents or SFTPGo.
- **Lost Grafana credential**: stop OBS, remove only
  `data/observability/grafana` and `secrets/observability/grafana-admin-password`,
  run `prepare-observability` and `observability-up`; dashboards and rules are
  restored from Git.
- **Failed upgrade**: restore previous digests/config from Git, `observability-up`.

## Retention and capacity

Metrics 14 d (and 5 GB), logs 336 h, traces 336 h. Proven with data aged
20 days (deleted) and 1 day (kept) by
`./scripts/verify-qa-observability.sh retention`.

Manual, read-only checks while there is no host/backup signal:

```bash
df -h /home/usuario/Documentos/J-AXON-QA
du -sh /home/usuario/Documentos/J-AXON-QA/data/observability/*
```

For the last valid DR bundle use `deploy/qa/dr/RUNBOOK.md`; a manual check is
never displayed as green in Grafana.

## Recovery

Telemetry is regenerable diagnostic data. Configuration, dashboards and rules
come from Git; containers from digests. Damaged `data/observability/*` may be
recreated with operational authorization; loss is diagnostic, not business
loss. Observability is not part of the PostgreSQL backup and has no RPO/RTO.

## Known limitations

- If Grafana or the whole plane is down there is no external alert; detection
  relies on `observability-status` and the operator.
- The current backend does not log ordinary requests, so a normal request
  cannot be found in Loki by `correlationId`; log→trace navigation works for
  lines that do exist. Request logging is a separate, future backend task
  (accepted limitation, 2026-12-01).
- Head sampling at 10 % does not guarantee 100 % of error traces.
- Tempo local storage is single-instance and not a Production pattern.
