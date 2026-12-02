#!/usr/bin/env python3

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "recovery_manifest", HERE / "recovery_manifest.py"
)
assert SPEC and SPEC.loader
recovery_manifest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(recovery_manifest)


class RecoveryManifestTest(unittest.TestCase):
    def test_closed_component_inventory_matches_recipes(self) -> None:
        inventory = json.loads((HERE / "versions.json").read_text(encoding="utf-8"))
        self.assertEqual(
            {
                "schemaVersion",
                "platform",
                "postgresPgvectorImage",
                "postgresVersion",
                "pgvectorVersion",
                "pgBackRest",
                "restic",
                "trivy",
            },
            set(inventory),
        )
        self.assertEqual("linux/amd64", inventory["platform"])
        self.assertEqual("2.60.1", inventory["pgBackRest"]["version"])
        self.assertEqual("0.20.0", inventory["restic"]["version"])
        recipe = (HERE / "postgres-pgbackrest.Dockerfile").read_text(encoding="utf-8")
        verifier = (HERE / "verify-local-dr.sh").read_text(encoding="utf-8")
        for exact_value in (
            inventory["postgresPgvectorImage"],
            inventory["pgBackRest"]["sha256"],
            inventory["restic"]["image"],
            inventory["trivy"]["image"],
        ):
            self.assertIn(exact_value, recipe + verifier)

    def test_tree_hash_is_stable_and_rejects_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            first_root = Path(first)
            second_root = Path(second)
            for root in (first_root, second_root):
                (root / "documents").mkdir()
                (root / "documents" / "probe.txt").write_text("synthetic\n", encoding="utf-8")
            self.assertEqual(
                recovery_manifest.tree_sha256(first_root),
                recovery_manifest.tree_sha256(second_root),
            )
            (second_root / "link").symlink_to(second_root / "documents" / "probe.txt")
            with self.assertRaises(recovery_manifest.ManifestError):
                recovery_manifest.tree_sha256(second_root)

    def test_non_empty_target_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary)
            recovery_manifest.assert_empty(target)
            (target / "existing").write_text("do not overwrite", encoding="utf-8")
            with self.assertRaises(recovery_manifest.ManifestError):
                recovery_manifest.assert_empty(target)

    def test_manifest_rejects_missing_limitation_and_unknown_field(self) -> None:
        valid = {
            "schemaVersion": "1.0",
            "environment": "qa-local-dr-lab",
            "installationId": "jaxon-dr-lab-0123456789ab",
            "createdAt": "2026-11-30T00:00:00Z",
            "status": "USABLE_LOCAL_MECHANICS_ONLY",
            "limitations": list(recovery_manifest.LIMITATIONS),
            "postgresql": {
                "stanza": "jaxon",
                "backupLabel": "20261130-000000F",
                "backupInfoSha256": "a" * 64,
                "repositoryStateSha256": "b" * 64,
                "restorePoint": "jaxon_dr_20261130T000000Z_0123456789ab",
                "lsn": "0/1000000",
                "timeline": 1,
                "lastArchivedWal": "000000010000000000000001",
                "repositoryCipher": "AES-256-CBC",
            },
            "files": {
                "resticSnapshotId": "c" * 64,
                "resticTree": "d" * 64,
                "snapshotMetadataSha256": "e" * 64,
                "sourceTreeSha256": "f" * 64,
                "includedCategories": list(recovery_manifest.CATEGORIES),
                "repositoryEncrypted": True,
            },
            "components": {"inventorySha256": "1" * 64},
        }
        recovery_manifest.validate_manifest(valid)
        missing = json.loads(json.dumps(valid))
        missing["limitations"].pop()
        with self.assertRaises(recovery_manifest.ManifestError):
            recovery_manifest.validate_manifest(missing)
        altered = json.loads(json.dumps(valid))
        altered["unexpected"] = True
        with self.assertRaises(recovery_manifest.ManifestError):
            recovery_manifest.validate_manifest(altered)


class ResticScanExceptionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        path = Path(__file__).resolve().with_name("verify_restic_scan.py")
        spec = importlib.util.spec_from_file_location("verify_restic_scan", path)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.versions = json.loads(
            Path(__file__).resolve().with_name("versions.json").read_text(encoding="utf-8")
        )

    @staticmethod
    def report(findings: list[tuple[str, str, str]]) -> dict:
        return {
            "Results": [
                {
                    "Vulnerabilities": [
                        {"VulnerabilityID": cve, "Severity": sev, "PkgName": pkg}
                        for cve, sev, pkg in findings
                    ]
                }
            ]
        }

    def exact(self) -> list[tuple[str, str, str]]:
        return [
            (cve, "HIGH", pkg)
            for cve in ("CVE-2026-107494", "CVE-2026-124709")
            for pkg in ("libcrypto3", "libssl3")
        ]

    def test_exact_exception_is_accepted_before_expiry(self) -> None:
        from datetime import date

        self.module.verify(self.report(self.exact()), self.versions, date(2026, 12, 15))

    def test_expired_additional_missing_critical_or_other_package_fail(self) -> None:
        from datetime import date

        today = date(2026, 12, 1)
        cases = [
            (self.exact(), date(2026, 12, 16)),
            (self.exact() + [("CVE-2099-0001", "HIGH", "libssl3")], today),
            (self.exact()[:2], today),
            ([("CVE-2026-107494", "CRITICAL", "libssl3")] + self.exact()[1:], today),
            (self.exact() + [("CVE-2026-124709", "HIGH", "musl")], today),
        ]
        for findings, when in cases:
            with self.assertRaises(ValueError):
                self.module.verify(self.report(findings), self.versions, when)

    def test_exception_is_bound_to_pinned_digest_and_scope(self) -> None:
        exception = self.versions["restic"]["vulnerabilityException"]
        self.assertEqual(self.versions["restic"]["image"], exception["image"])
        self.assertEqual("DR_LOCAL_VERIFICATION_ONLY", exception["scope"])
        self.assertEqual("2026-12-15", exception["expiresAt"])


if __name__ == "__main__":
    unittest.main()
