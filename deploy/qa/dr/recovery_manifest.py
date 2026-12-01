#!/usr/bin/env python3
"""Create and verify a closed local coordinated recovery-point manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any

SHA256 = re.compile(r"^[0-9a-f]{64}$")
LSN = re.compile(r"^[0-9A-F]+/[0-9A-F]+$")
WAL = re.compile(r"^[0-9A-F]{24}$")
RESTORE_POINT = re.compile(r"^jaxon_dr_[0-9]{8}T[0-9]{6}Z_[0-9a-f]{12}$")

ROOT_KEYS = {
    "schemaVersion",
    "environment",
    "installationId",
    "createdAt",
    "status",
    "limitations",
    "postgresql",
    "files",
    "components",
}
POSTGRES_KEYS = {
    "stanza",
    "backupLabel",
    "backupInfoSha256",
    "repositoryStateSha256",
    "restorePoint",
    "lsn",
    "timeline",
    "lastArchivedWal",
    "repositoryCipher",
}
FILES_KEYS = {
    "resticSnapshotId",
    "resticTree",
    "snapshotMetadataSha256",
    "sourceTreeSha256",
    "includedCategories",
    "repositoryEncrypted",
}
COMPONENT_KEYS = {"inventorySha256"}
LIMITATIONS = [
    "SAME_COMPUTER_AND_FAILURE_DOMAIN",
    "NO_EXTERNAL_COPY",
    "NO_PRODUCTION_RPO_RTO_CLAIM",
]
CATEGORIES = [
    "DOCUMENT_STORAGE",
    "SFTPGO_STATE",
    "SFTPGO_MAILBOXES",
    "DEPLOYMENT_INVENTORIES",
    "OPERATIONAL_EVIDENCE",
]


class ManifestError(ValueError):
    pass


def load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError(f"invalid JSON file: {path}") from exc


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError as exc:
        raise ManifestError(f"cannot hash file: {path}") from exc
    return digest.hexdigest()


def tree_sha256(root: Path) -> str:
    if not root.is_dir() or root.is_symlink():
        raise ManifestError("tree root must be a real directory")
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root).as_posix()
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode):
            raise ManifestError(f"symlink is not allowed: {relative}")
        if stat.S_ISDIR(metadata.st_mode):
            digest.update(f"D\0{relative}\0{stat.S_IMODE(metadata.st_mode):04o}\0".encode())
            continue
        if not stat.S_ISREG(metadata.st_mode):
            raise ManifestError(f"special entry is not allowed: {relative}")
        digest.update(f"F\0{relative}\0{stat.S_IMODE(metadata.st_mode):04o}\0".encode())
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def require_exact_keys(value: dict[str, Any], expected: set[str], label: str) -> None:
    if set(value) != expected:
        raise ManifestError(f"{label} has unexpected or missing fields")


def parse_pg_info(path: Path) -> tuple[str, str]:
    value = load_json(path)
    if not isinstance(value, list) or len(value) != 1 or not isinstance(value[0], dict):
        raise ManifestError("pgBackRest info must contain exactly one stanza")
    backups = value[0].get("backup")
    if not isinstance(backups, list) or not backups:
        raise ManifestError("pgBackRest info has no backup")
    label = backups[-1].get("label")
    if not isinstance(label, str) or not label:
        raise ManifestError("pgBackRest backup label is invalid")
    return label, sha256_file(path)


def parse_restic_snapshot(path: Path) -> tuple[str, str, str]:
    value = load_json(path)
    if not isinstance(value, list) or len(value) != 1 or not isinstance(value[0], dict):
        raise ManifestError("restic metadata must contain exactly one snapshot")
    snapshot_id = value[0].get("id")
    tree = value[0].get("tree")
    if not isinstance(snapshot_id, str) or not SHA256.fullmatch(snapshot_id):
        raise ManifestError("restic snapshot ID is invalid")
    if not isinstance(tree, str) or not SHA256.fullmatch(tree):
        raise ManifestError("restic tree is invalid")
    return snapshot_id, tree, sha256_file(path)


def validate_manifest(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ManifestError("manifest root must be an object")
    require_exact_keys(value, ROOT_KEYS, "manifest")
    if value["schemaVersion"] != "1.0":
        raise ManifestError("unsupported manifest version")
    if value["environment"] != "qa-local-dr-lab":
        raise ManifestError("unexpected environment")
    if not isinstance(value["installationId"], str) or not value["installationId"].startswith(
        "jaxon-dr-lab-"
    ):
        raise ManifestError("invalid installation ID")
    if value["status"] != "USABLE_LOCAL_MECHANICS_ONLY":
        raise ManifestError("manifest is not a usable local recovery point")
    if value["limitations"] != LIMITATIONS:
        raise ManifestError("required limitations are missing")

    postgresql = value["postgresql"]
    files = value["files"]
    components = value["components"]
    if not all(isinstance(item, dict) for item in (postgresql, files, components)):
        raise ManifestError("manifest sections must be objects")
    require_exact_keys(postgresql, POSTGRES_KEYS, "postgresql")
    require_exact_keys(files, FILES_KEYS, "files")
    require_exact_keys(components, COMPONENT_KEYS, "components")

    if postgresql["stanza"] != "jaxon":
        raise ManifestError("unexpected pgBackRest stanza")
    if not isinstance(postgresql["backupLabel"], str) or not postgresql["backupLabel"]:
        raise ManifestError("invalid backup label")
    for field in ("backupInfoSha256", "repositoryStateSha256"):
        if not isinstance(postgresql[field], str) or not SHA256.fullmatch(postgresql[field]):
            raise ManifestError(f"invalid {field}")
    if not isinstance(postgresql["restorePoint"], str) or not RESTORE_POINT.fullmatch(
        postgresql["restorePoint"]
    ):
        raise ManifestError("invalid restore point")
    if not isinstance(postgresql["lsn"], str) or not LSN.fullmatch(postgresql["lsn"]):
        raise ManifestError("invalid LSN")
    if not isinstance(postgresql["timeline"], int) or postgresql["timeline"] < 1:
        raise ManifestError("invalid timeline")
    if not isinstance(postgresql["lastArchivedWal"], str) or not WAL.fullmatch(
        postgresql["lastArchivedWal"]
    ):
        raise ManifestError("invalid archived WAL")
    if postgresql["repositoryCipher"] != "AES-256-CBC":
        raise ManifestError("unexpected pgBackRest repository cipher")

    for field in ("resticSnapshotId", "resticTree", "snapshotMetadataSha256", "sourceTreeSha256"):
        if not isinstance(files[field], str) or not SHA256.fullmatch(files[field]):
            raise ManifestError(f"invalid {field}")
    if files["includedCategories"] != CATEGORIES:
        raise ManifestError("filesystem categories are incomplete")
    if files["repositoryEncrypted"] is not True:
        raise ManifestError("restic repository must be encrypted")
    if not isinstance(components["inventorySha256"], str) or not SHA256.fullmatch(
        components["inventorySha256"]
    ):
        raise ManifestError("invalid component inventory hash")
    return value


def write_atomic(path: Path, content: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def create_manifest(args: argparse.Namespace) -> None:
    backup_label, backup_info_hash = parse_pg_info(args.pg_info)
    snapshot_id, restic_tree, restic_metadata_hash = parse_restic_snapshot(
        args.restic_snapshot
    )
    restore = load_json(args.restore_point)
    expected_restore_keys = {"name", "lsn", "timeline", "lastArchivedWal"}
    if not isinstance(restore, dict):
        raise ManifestError("restore point metadata must be an object")
    require_exact_keys(restore, expected_restore_keys, "restore point metadata")

    value = {
        "schemaVersion": "1.0",
        "environment": "qa-local-dr-lab",
        "installationId": args.installation_id,
        "createdAt": args.created_at,
        "status": "USABLE_LOCAL_MECHANICS_ONLY",
        "limitations": LIMITATIONS,
        "postgresql": {
            "stanza": "jaxon",
            "backupLabel": backup_label,
            "backupInfoSha256": backup_info_hash,
            "repositoryStateSha256": args.pg_repository_sha256,
            "restorePoint": restore["name"],
            "lsn": restore["lsn"],
            "timeline": restore["timeline"],
            "lastArchivedWal": restore["lastArchivedWal"],
            "repositoryCipher": "AES-256-CBC",
        },
        "files": {
            "resticSnapshotId": snapshot_id,
            "resticTree": restic_tree,
            "snapshotMetadataSha256": restic_metadata_hash,
            "sourceTreeSha256": args.source_tree_sha256,
            "includedCategories": CATEGORIES,
            "repositoryEncrypted": True,
        },
        "components": {"inventorySha256": sha256_file(args.component_inventory)},
    }
    validate_manifest(value)
    content = (json.dumps(value, ensure_ascii=True, indent=2, sort_keys=True) + "\n").encode()
    write_atomic(args.output, content)
    sidecar = args.output.with_suffix(args.output.suffix + ".sha256")
    write_atomic(sidecar, f"{hashlib.sha256(content).hexdigest()}  {args.output.name}\n".encode())


def verify_manifest(args: argparse.Namespace) -> None:
    value = validate_manifest(load_json(args.manifest))
    sidecar = args.manifest.with_suffix(args.manifest.suffix + ".sha256")
    try:
        fields = sidecar.read_text(encoding="ascii").strip().split()
    except OSError as exc:
        raise ManifestError("manifest checksum sidecar is missing") from exc
    if fields != [sha256_file(args.manifest), args.manifest.name]:
        raise ManifestError("manifest checksum does not match")
    backup_label, backup_info_hash = parse_pg_info(args.pg_info)
    snapshot_id, restic_tree, restic_metadata_hash = parse_restic_snapshot(
        args.restic_snapshot
    )
    if value["postgresql"]["backupLabel"] != backup_label:
        raise ManifestError("pgBackRest backup label does not match")
    if value["postgresql"]["backupInfoSha256"] != backup_info_hash:
        raise ManifestError("pgBackRest metadata hash does not match")
    if value["files"]["resticSnapshotId"] != snapshot_id:
        raise ManifestError("restic snapshot ID does not match")
    if value["files"]["resticTree"] != restic_tree:
        raise ManifestError("restic tree does not match")
    if value["files"]["snapshotMetadataSha256"] != restic_metadata_hash:
        raise ManifestError("restic metadata hash does not match")
    if value["components"]["inventorySha256"] != sha256_file(args.component_inventory):
        raise ManifestError("component inventory hash does not match")


def assert_empty(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        raise ManifestError("restore target must be a real directory")
    if next(path.iterdir(), None) is not None:
        raise ManifestError("restore target must be empty")


def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser()
    subparsers = value.add_subparsers(dest="command", required=True)

    create = subparsers.add_parser("create")
    create.add_argument("--output", type=Path, required=True)
    create.add_argument("--installation-id", required=True)
    create.add_argument("--created-at", required=True)
    create.add_argument("--pg-info", type=Path, required=True)
    create.add_argument("--pg-repository-sha256", required=True)
    create.add_argument("--restic-snapshot", type=Path, required=True)
    create.add_argument("--source-tree-sha256", required=True)
    create.add_argument("--restore-point", type=Path, required=True)
    create.add_argument("--component-inventory", type=Path, required=True)

    verify = subparsers.add_parser("verify")
    verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--pg-info", type=Path, required=True)
    verify.add_argument("--restic-snapshot", type=Path, required=True)
    verify.add_argument("--component-inventory", type=Path, required=True)

    tree = subparsers.add_parser("tree-hash")
    tree.add_argument("path", type=Path)

    empty = subparsers.add_parser("assert-empty")
    empty.add_argument("path", type=Path)
    return value


def main() -> int:
    args = parser().parse_args()
    try:
        if args.command == "create":
            create_manifest(args)
        elif args.command == "verify":
            verify_manifest(args)
        elif args.command == "tree-hash":
            print(tree_sha256(args.path))
        else:
            assert_empty(args.path)
    except (ManifestError, OSError) as exc:
        print(f"Recovery manifest error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
