# J-AXON QA local DR mechanics runbook

## Scope and status

`OLA7-DR-001a` provides a reproducible, isolated verification of local recovery
mechanics for QA:

- PostgreSQL 18.6 and pgvector 0.8.6;
- pgBackRest 2.60.1 physical backup, encrypted repository, WAL archive and
  named-point PITR;
- restic 0.20.0 encrypted backup for document storage, SFTPGo state and
  mailboxes, deployment inventories and operational evidence;
- a closed coordinated manifest with recovery point, component inventory and
  SHA-256 evidence;
- isolated restores and fail-closed negative cases.

This verifier **does not read, mount, stop, copy, restore or mutate** the active
installation at `/home/usuario/Documentos/J-AXON-QA`. It uses only small
synthetic data and uniquely named Docker resources.

The repositories created by the verifier are local to the same computer and
failure domain as QA. They validate mechanics but do not protect against loss of
the host or its primary storage. No Production RPO/RTO is demonstrated.
`PRODUCTION_READY = NO`.

## Exact components

The closed inventory is `versions.json`:

- the generic PostgreSQL/pgvector image is consumed by digest;
- pgBackRest is built from the official 2.60.1 release tarball after exact
  SHA-256 verification;
- the restic 0.20.0 `linux/amd64` image is consumed by platform digest;
- both runtime images are scanned with the fixed Trivy image and fail on any
  known HIGH or CRITICAL vulnerability.

Secrets are generated for each run under a private directory in
`/tmp/opencode`, mounted from files, never printed, never committed and removed
by the cleanup trap. Both repositories are encrypted.

## Execute

Preconditions:

- Linux x86_64 with Docker available to the current user;
- outbound access to the pinned image registries and the official pgBackRest
  source archive;
- at least 20 GiB free on the filesystem containing `/tmp/opencode`.

Run:

```bash
python3 -m unittest deploy/qa/dr/test_recovery_manifest.py
./deploy/qa/dr/verify-local-dr.sh
```

The verifier reserves an explicit maximum of 8 GiB for temporary resources,
although the synthetic dataset is much smaller. It rechecks free space and
measures the work directory and every owned Docker volume before success.

## Verified sequence

1. Build pgBackRest reproducibly and verify pgBackRest/restic versions.
2. Scan both images with blocking HIGH/CRITICAL policy.
3. Start an isolated PostgreSQL source with a bounded 512 MiB data `tmpfs`.
4. Create the encrypted pgBackRest stanza, archive WAL, take and verify a full
   physical backup.
5. Back up all five filesystem categories into encrypted restic and read every
   stored pack with `restic check --read-data-subset=100%`.
6. Create a named PostgreSQL restore point and an atomic coordinated manifest
   plus checksum sidecar.
7. Write changes after the recovery point.
8. Restore files and PostgreSQL into empty isolated destinations and prove that
   only the pre-point state is present.
9. Prove fail-closed rejection of an incorrect restic password, altered
   manifest, non-empty filesystem target, non-empty PostgreSQL target and
   missing required WAL.
10. Measure the temporary budget and remove only resources carrying the
    execution ownership label.

The restic retention command is a dry run of the approved
14 daily / 8 weekly / 12 monthly policy. This increment does not schedule
backups or apply retention to QA.

## Failure handling

The script exits non-zero on any failed invariant. Its trap removes only the
containers, network, volumes and image created by the current run. If an
expected ownership label is absent or different, cleanup refuses to delete that
resource and reports it.

Do not manually point this verifier at active QA paths or volumes. A future
operational backup of the active installation, external copy and representative
restore require a separately authorized procedure and storage target.

## Temporary restic scan exception

The official `restic/restic` 0.20.0 image (pinned digest in `versions.json`;
no newer official image as of 2026-12-15) ships Alpine `libcrypto3`/`libssl3`
3.5.9-r0 (`CVE-2026-107494`, `CVE-2026-124709`) and `busybox`,
`busybox-binsh`, `ssl_client` 1.37.0-r31 (`CVE-2026-140044`). The static Go
`restic` binary does not link OpenSSL. Since 2026-12-16 the binary itself
(Go 1.27.4, `x/net` v0.62.0) also reports `CVE-2026-97044`, `CVE-2026-97047`,
`CVE-2026-97048`, `CVE-2026-97049`, `CVE-2026-97050` and `CVE-2026-97053`; they are included in
the same exact exception until an official rebuilt image exists. `verify_restic_scan.py` accepts only
that exact finding set and package set, for that exact digest, only for this
local DR verification, for at most 30 days from `scannedAt` (renewed by
`AC-JAXON-113`, current expiry 2027-01-14) or until an official corrected image
exists. Any other HIGH/CRITICAL finding fails. Not valid for Production.

The ephemeral pgBackRest image pins `busybox`, `busybox-binsh` and
`ssl_client` 1.37.0-r34, `krb5-libs` 1.22.4-r0 (`CVE-2026-137717`) and
OpenSSL 3.5.10-r0.
