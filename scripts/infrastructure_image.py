#!/usr/bin/env python3
"""Prepare, verify, publish, and re-verify generic infrastructure images."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

SOURCE = "https://github.com/J-AXON-PLATFORM/BACKEND"
MANIFEST_NAME = "development-image-manifest.json"
CHECKSUMS_NAME = "SHA256SUMS"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
MISSING_REMOTE_MARKERS = ("manifest unknown", "no such manifest", "name unknown")


class Component(NamedTuple):
    name: str
    image_name: str
    title: str
    description: str
    runtime_user: str
    archive_name: str
    sbom_name: str
    volumes: frozenset[str]
    ports: frozenset[str]
    extra_labels: tuple[tuple[str, str], ...] = ()


COMPONENTS = {
    "postgres-pgvector": Component(
        name="postgres-pgvector",
        image_name="ghcr.io/j-axon-platform/postgres-pgvector",
        title="J-AXON PostgreSQL pgvector",
        description="Generic J-AXON PostgreSQL 18.6 and pgvector 0.8.6 runtime",
        runtime_user="root",
        archive_name="jaxon-postgres-pgvector-linux-amd64.tar",
        sbom_name="jaxon-postgres-pgvector-linux-amd64.cdx.json",
        volumes=frozenset({"/var/lib/postgresql"}),
        ports=frozenset({"5432/tcp"}),
        extra_labels=(("org.opencontainers.image.licenses", "PostgreSQL"),),
    ),
    "sftpgo": Component(
        name="sftpgo",
        image_name="ghcr.io/j-axon-platform/sftpgo",
        title="J-AXON SFTPGo",
        description="Generic hardened J-AXON SFTPGo 2.7.6 runtime",
        runtime_user="65532:65532",
        archive_name="jaxon-sftpgo-linux-amd64.tar",
        sbom_name="jaxon-sftpgo-linux-amd64.cdx.json",
        volumes=frozenset({"/var/lib/sftpgo", "/srv/sftpgo"}),
        ports=frozenset({"2022/tcp", "8080/tcp"}),
        extra_labels=(
            ("org.opencontainers.image.licenses", "AGPL-3.0-only"),
            ("com.jaxon.upstream.revision", "62ae9ba3957e9ed52b44a4f885e805e2d7b35972"),
            ("com.jaxon.upstream.source", "https://github.com/drakkan/sftpgo"),
        ),
    ),
}


class ImageError(RuntimeError):
    """A closed validation or publication failure."""


def run(
    command: list[str], *, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=check,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def component_for(name: str) -> Component:
    try:
        return COMPONENTS[name]
    except KeyError as error:
        raise ImageError(f"unsupported infrastructure component: {name}") from error


def validate_sha(value: str) -> str:
    if not SHA_RE.fullmatch(value):
        raise ImageError("commit SHA must contain exactly 40 lowercase hexadecimal characters")
    return value


def validate_created(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value
    ):
        raise ImageError("created timestamp must be canonical RFC3339 UTC")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as error:
        raise ImageError("created timestamp is invalid") from error
    return value


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def ensure_regular_file(path: Path) -> None:
    if path.is_symlink() or not path.is_file():
        raise ImageError(f"{path.name} must be a regular file")


def load_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ImageError(f"{path.name} is not valid UTF-8 JSON") from error
    if not isinstance(value, dict):
        raise ImageError(f"{path.name} must contain a JSON object")
    return value


def validate_sbom(path: Path) -> None:
    value = load_json(path)
    required = {"bomFormat", "specVersion", "serialNumber", "version", "metadata", "components"}
    if not required.issubset(value):
        raise ImageError("CycloneDX SBOM is missing required top-level fields")
    if value["bomFormat"] != "CycloneDX":
        raise ImageError("SBOM format must be CycloneDX")
    if not isinstance(value["specVersion"], str) or not value["specVersion"]:
        raise ImageError("CycloneDX specVersion must be present")
    if not isinstance(value["serialNumber"], str) or not value["serialNumber"].startswith("urn:uuid:"):
        raise ImageError("CycloneDX serialNumber must be a UUID URN")
    if not isinstance(value["version"], int) or value["version"] < 1:
        raise ImageError("CycloneDX version must be a positive integer")
    if not isinstance(value["metadata"], dict):
        raise ImageError("CycloneDX metadata must be an object")
    if not isinstance(value["components"], list) or not value["components"]:
        raise ImageError("CycloneDX components must be a non-empty array")


def expected_labels(component: Component, commit_sha: str, created: str) -> dict[str, str]:
    labels = {
        "org.opencontainers.image.source": SOURCE,
        "org.opencontainers.image.revision": commit_sha,
        "org.opencontainers.image.version": f"dev-{commit_sha}",
        "org.opencontainers.image.title": component.title,
        "org.opencontainers.image.description": component.description,
        "org.opencontainers.image.created": created,
    }
    labels.update(component.extra_labels)
    return labels


def inspect_image(image: str) -> dict[str, Any]:
    result = run(["docker", "image", "inspect", image])
    try:
        values = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ImageError("docker image inspect returned invalid JSON") from error
    if not isinstance(values, list) or len(values) != 1 or not isinstance(values[0], dict):
        raise ImageError("docker image inspect did not return exactly one image")
    return values[0]


def validate_image(
    image: str, component: Component, commit_sha: str, created: str
) -> str:
    value = inspect_image(image)
    if value.get("Os") != "linux" or value.get("Architecture") != "amd64":
        raise ImageError("image platform must be exactly linux/amd64")
    config = value.get("Config")
    if not isinstance(config, dict):
        raise ImageError("image config is missing")
    if config.get("User") != component.runtime_user:
        raise ImageError(f"runtime user must be exactly {component.runtime_user}")
    labels = config.get("Labels")
    if not isinstance(labels, dict):
        raise ImageError("OCI labels are missing")
    expected = expected_labels(component, commit_sha, created)
    for key, expected_value in expected.items():
        if labels.get(key) != expected_value:
            raise ImageError(f"label {key} does not match the release identity")
    actual_oci = {key for key in labels if key.startswith("org.opencontainers.image.")}
    expected_oci = {key for key in expected if key.startswith("org.opencontainers.image.")}
    if actual_oci != expected_oci:
        raise ImageError("OCI label inventory is not exact")
    volumes = config.get("Volumes") or {}
    if not isinstance(volumes, dict) or frozenset(volumes) != component.volumes:
        raise ImageError("declared volume inventory is not exact")
    ports = config.get("ExposedPorts") or {}
    if not isinstance(ports, dict) or frozenset(ports) != component.ports:
        raise ImageError("exposed port inventory is not exact")
    image_id = value.get("Id")
    if not isinstance(image_id, str) or not DIGEST_RE.fullmatch(image_id):
        raise ImageError("local image ID is not a SHA-256 digest")
    return image_id


def inventory(component: Component) -> frozenset[str]:
    return frozenset(
        {component.archive_name, component.sbom_name, MANIFEST_NAME, CHECKSUMS_NAME}
    )


def prepare(args: argparse.Namespace) -> None:
    component = component_for(args.component)
    commit_sha = validate_sha(args.commit_sha)
    created = validate_created(args.created)
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ImageError("output directory must be empty")
    output.mkdir(parents=True, exist_ok=True)
    source_sbom = args.sbom.resolve()
    ensure_regular_file(source_sbom)
    validate_sbom(source_sbom)
    image_id = validate_image(args.image, component, commit_sha, created)

    archive = output / component.archive_name
    run(["docker", "image", "save", "--output", str(archive), args.image])
    ensure_regular_file(archive)
    if archive.stat().st_size == 0:
        raise ImageError("saved image archive is empty")
    sbom = output / component.sbom_name
    shutil.copyfile(source_sbom, sbom)
    validate_sbom(sbom)

    manifest = {
        "schemaVersion": 1,
        "component": component.name,
        "platform": "linux/amd64",
        "commitSha": commit_sha,
        "created": created,
        "image": component.image_name,
        "tag": f"dev-{commit_sha}",
        "localImage": args.image,
        "localImageId": image_id,
        "archive": {"name": archive.name, "sha256": sha256_file(archive)},
        "sbom": {
            "name": sbom.name,
            "sha256": sha256_file(sbom),
            "format": "CycloneDX",
        },
    }
    manifest_path = output / MANIFEST_NAME
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (output / CHECKSUMS_NAME).write_text(
        "".join(
            f"{sha256_file(output / name)}  {name}\n"
            for name in (component.archive_name, component.sbom_name, MANIFEST_NAME)
        ),
        encoding="ascii",
    )
    verify_directory(output, component.name, commit_sha, load_archive=False)


def parse_checksums(path: Path, component: Component) -> dict[str, str]:
    ensure_regular_file(path)
    entries: dict[str, str] = {}
    for line in path.read_text(encoding="ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._-]+)", line)
        if match is None:
            raise ImageError("SHA256SUMS contains a malformed line")
        digest, name = match.groups()
        if name in entries:
            raise ImageError("SHA256SUMS contains a duplicate filename")
        entries[name] = digest
    expected = {component.archive_name, component.sbom_name, MANIFEST_NAME}
    if set(entries) != expected:
        raise ImageError("SHA256SUMS inventory is not exact")
    return entries


def validate_manifest(
    value: dict[str, Any], component: Component, commit_sha: str
) -> None:
    expected_keys = {
        "schemaVersion",
        "component",
        "platform",
        "commitSha",
        "created",
        "image",
        "tag",
        "localImage",
        "localImageId",
        "archive",
        "sbom",
    }
    if set(value) != expected_keys:
        raise ImageError("infrastructure image manifest keys are not exact")
    if value["schemaVersion"] != 1 or value["component"] != component.name:
        raise ImageError("infrastructure image manifest schema or component is invalid")
    if value["platform"] != "linux/amd64" or value["commitSha"] != commit_sha:
        raise ImageError("infrastructure image platform or commit is invalid")
    validate_created(value["created"])
    if value["image"] != component.image_name or value["tag"] != f"dev-{commit_sha}":
        raise ImageError("infrastructure image reference is invalid")
    if not isinstance(value["localImage"], str) or not value["localImage"]:
        raise ImageError("local image reference is invalid")
    if not isinstance(value["localImageId"], str) or not DIGEST_RE.fullmatch(
        value["localImageId"]
    ):
        raise ImageError("local image ID is invalid")
    archive = value["archive"]
    if not isinstance(archive, dict) or set(archive) != {"name", "sha256"}:
        raise ImageError("archive metadata is invalid")
    if archive["name"] != component.archive_name or not re.fullmatch(
        r"[0-9a-f]{64}", str(archive["sha256"])
    ):
        raise ImageError("archive identity is invalid")
    sbom = value["sbom"]
    if not isinstance(sbom, dict) or set(sbom) != {"name", "sha256", "format"}:
        raise ImageError("SBOM metadata is invalid")
    if (
        sbom["name"] != component.sbom_name
        or sbom["format"] != "CycloneDX"
        or not re.fullmatch(r"[0-9a-f]{64}", str(sbom["sha256"]))
    ):
        raise ImageError("SBOM identity is invalid")


def verify_directory(
    directory: Path, component_name: str, commit_sha: str, *, load_archive: bool
) -> dict[str, Any]:
    component = component_for(component_name)
    commit_sha = validate_sha(commit_sha)
    directory = directory.resolve()
    if not directory.is_dir():
        raise ImageError("release directory does not exist")
    if {entry.name for entry in directory.iterdir()} != inventory(component):
        raise ImageError("infrastructure image inventory is not exact")
    for name in inventory(component):
        ensure_regular_file(directory / name)
    checksums = parse_checksums(directory / CHECKSUMS_NAME, component)
    for name, expected in checksums.items():
        if sha256_file(directory / name) != expected:
            raise ImageError(f"SHA-256 mismatch for {name}")
    manifest = load_json(directory / MANIFEST_NAME)
    validate_manifest(manifest, component, commit_sha)
    if manifest["archive"]["sha256"] != checksums[component.archive_name]:
        raise ImageError("archive hash differs between manifest and SHA256SUMS")
    if manifest["sbom"]["sha256"] != checksums[component.sbom_name]:
        raise ImageError("SBOM hash differs between manifest and SHA256SUMS")
    validate_sbom(directory / component.sbom_name)
    if load_archive:
        run(["docker", "image", "load", "--input", str(directory / component.archive_name)])
        image_id = validate_image(
            manifest["localImage"], component, commit_sha, manifest["created"]
        )
        if image_id != manifest["localImageId"]:
            raise ImageError("restored image ID differs from the verified image")
    return manifest


def remote_is_missing(result: subprocess.CompletedProcess[str]) -> bool:
    if result.returncode == 0:
        return False
    message = f"{result.stdout}\n{result.stderr}".lower()
    return any(marker in message for marker in MISSING_REMOTE_MARKERS) or (
        "manifest for" in message and "not found" in message
    )


def repo_digest(image: str, component: Component) -> str:
    value = inspect_image(image)
    digests = value.get("RepoDigests")
    if not isinstance(digests, list):
        raise ImageError("pulled image has no repository digest")
    prefix = f"{component.image_name}@"
    matches = [
        item.removeprefix(prefix)
        for item in digests
        if isinstance(item, str) and item.startswith(prefix)
    ]
    if len(matches) != 1 or not DIGEST_RE.fullmatch(matches[0]):
        raise ImageError("pulled image does not expose exactly one official repository digest")
    return matches[0]


def publish(args: argparse.Namespace) -> None:
    component = component_for(args.component)
    manifest = verify_directory(
        args.directory, component.name, args.commit_sha, load_archive=True
    )
    target = f"{component.image_name}:{manifest['tag']}"
    local_id = manifest["localImageId"]
    probe = run(["docker", "manifest", "inspect", target], check=False)
    existing = probe.returncode == 0
    if not existing and not remote_is_missing(probe):
        raise ImageError("remote tag inspection failed for a reason other than absence")
    if existing:
        run(["docker", "image", "pull", "--platform", "linux/amd64", target])
        if inspect_image(target).get("Id") != local_id:
            raise ImageError("existing Development tag points to different image content")
        digest = repo_digest(target, component)
    else:
        run(["docker", "image", "tag", manifest["localImage"], target])
        pushed = run(["docker", "image", "push", target])
        matches = re.findall(
            r"digest:\s+(sha256:[0-9a-f]{64})", pushed.stdout + pushed.stderr
        )
        if len(set(matches)) != 1:
            raise ImageError("docker push did not report exactly one image digest")
        digest = matches[0]
    digest_ref = f"{component.image_name}@{digest}"
    run(["docker", "image", "pull", "--platform", "linux/amd64", digest_ref])
    if inspect_image(digest_ref).get("Id") != local_id:
        raise ImageError("image pulled by digest differs from verified local content")
    if repo_digest(digest_ref, component) != digest:
        raise ImageError("image pulled by digest reports a different repository digest")
    validate_image(
        digest_ref, component, manifest["commitSha"], manifest["created"]
    )
    output = {
        "digest": digest,
        "digest-ref": digest_ref,
        "existing": str(existing).lower(),
        "tag": manifest["tag"],
    }
    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        with Path(github_output).open("a", encoding="utf-8") as stream:
            for key, value in output.items():
                stream.write(f"{key}={value}\n")
    print(json.dumps(output, sort_keys=True))


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--component", choices=sorted(COMPONENTS), required=True)
    parser.add_argument("--commit-sha", required=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare")
    add_common(prepare_parser)
    prepare_parser.add_argument("--image", required=True)
    prepare_parser.add_argument("--sbom", type=Path, required=True)
    prepare_parser.add_argument("--output", type=Path, required=True)
    prepare_parser.add_argument("--created", required=True)
    prepare_parser.set_defaults(handler=prepare)
    verify_parser = subparsers.add_parser("verify")
    add_common(verify_parser)
    verify_parser.add_argument("--directory", type=Path, required=True)
    verify_parser.add_argument("--load", action="store_true")
    verify_parser.set_defaults(
        handler=lambda args: verify_directory(
            args.directory, args.component, args.commit_sha, load_archive=args.load
        )
    )
    publish_parser = subparsers.add_parser("publish")
    add_common(publish_parser)
    publish_parser.add_argument("--directory", type=Path, required=True)
    publish_parser.set_defaults(handler=publish)
    return parser


def main() -> int:
    try:
        args = build_parser().parse_args()
        args.handler(args)
    except (ImageError, OSError, subprocess.SubprocessError) as error:
        print(f"Infrastructure image error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
