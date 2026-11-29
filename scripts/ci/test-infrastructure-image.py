#!/usr/bin/env python3
"""Closed regression tests for infrastructure image publication."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "infrastructure_image.py"
SPEC = importlib.util.spec_from_file_location("infrastructure_image", SCRIPT)
assert SPEC and SPEC.loader
infrastructure_image = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(infrastructure_image)

SHA = "a" * 40
CREATED = "2026-11-29T12:34:56Z"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_valid_release(directory: Path, component_name: str) -> None:
    component = infrastructure_image.component_for(component_name)
    archive = directory / component.archive_name
    archive.write_bytes(b"verified-image")
    sbom = directory / component.sbom_name
    sbom.write_text(
        json.dumps(
            {
                "bomFormat": "CycloneDX",
                "specVersion": "1.6",
                "serialNumber": "urn:uuid:00000000-0000-4000-8000-000000000000",
                "version": 1,
                "metadata": {},
                "components": [{"type": "library", "name": "example", "version": "1"}],
            }
        ),
        encoding="utf-8",
    )
    manifest = {
        "schemaVersion": 1,
        "component": component.name,
        "platform": "linux/amd64",
        "commitSha": SHA,
        "created": CREATED,
        "image": component.image_name,
        "tag": f"dev-{SHA}",
        "localImage": f"jaxon-{component.name}:ci",
        "localImageId": f"sha256:{'b' * 64}",
        "archive": {"name": archive.name, "sha256": digest(archive)},
        "sbom": {"name": sbom.name, "sha256": digest(sbom), "format": "CycloneDX"},
    }
    manifest_path = directory / infrastructure_image.MANIFEST_NAME
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    (directory / infrastructure_image.CHECKSUMS_NAME).write_text(
        "".join(
            f"{digest(directory / name)}  {name}\n"
            for name in (archive.name, sbom.name, infrastructure_image.MANIFEST_NAME)
        ),
        encoding="ascii",
    )


class InfrastructureImageTest(unittest.TestCase):
    def test_each_valid_component_is_accepted(self) -> None:
        for component in infrastructure_image.COMPONENTS:
            with self.subTest(component=component), tempfile.TemporaryDirectory() as temporary:
                directory = Path(temporary)
                write_valid_release(directory, component)
                value = infrastructure_image.verify_directory(
                    directory, component, SHA, load_archive=False
                )
                self.assertEqual(value["component"], component)

    def test_tampered_archive_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            write_valid_release(directory, "postgres-pgvector")
            component = infrastructure_image.component_for("postgres-pgvector")
            (directory / component.archive_name).write_bytes(b"tampered")
            with self.assertRaises(infrastructure_image.ImageError):
                infrastructure_image.verify_directory(
                    directory, component.name, SHA, load_archive=False
                )

    def test_additional_file_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            write_valid_release(directory, "sftpgo")
            (directory / "unexpected").write_text("x", encoding="utf-8")
            with self.assertRaises(infrastructure_image.ImageError):
                infrastructure_image.verify_directory(
                    directory, "sftpgo", SHA, load_archive=False
                )

    def test_unauthorized_remote_failure_is_not_absence(self) -> None:
        result = infrastructure_image.subprocess.CompletedProcess(
            ["docker"], 1, stdout="", stderr="unauthorized: access denied"
        )
        self.assertFalse(infrastructure_image.remote_is_missing(result))

    def test_release_identity_is_closed(self) -> None:
        with self.assertRaises(infrastructure_image.ImageError):
            infrastructure_image.validate_sha("A" * 40)
        with self.assertRaises(infrastructure_image.ImageError):
            infrastructure_image.validate_created("2026-11-29T12:34:56+00:00")


if __name__ == "__main__":
    unittest.main()
