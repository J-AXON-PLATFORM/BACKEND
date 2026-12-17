#!/usr/bin/env python3
"""Tests for the backend image vulnerability exception verifier."""

from __future__ import annotations

from datetime import date
import importlib.util
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "verify_backend_image_scan", HERE / "verify_backend_image_scan.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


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


class BackendImageScanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.exception = json.loads(MODULE.EXCEPTION.read_text(encoding="utf-8"))
        cls.dockerfile = MODULE.DOCKERFILE.read_text(encoding="utf-8")
        cls.scanned = date.fromisoformat(cls.exception["scannedAt"])
        cls.expiry = date.fromisoformat(cls.exception["expiresAt"])

    def exact(self) -> list[tuple[str, str, str]]:
        return [
            (cve, "HIGH", pkg)
            for cve in self.exception["allowedVulnerabilities"]
            for pkg in self.exception["packages"]
        ]

    def test_exception_is_bound_dated_and_at_most_thirty_days(self) -> None:
        self.assertEqual(
            MODULE.runtime_base(self.dockerfile), self.exception["boundBaseImage"]
        )
        self.assertLessEqual(self.exception["maxDays"], 30)
        self.assertGreater(self.expiry, self.scanned)
        self.assertLessEqual(
            (self.expiry - self.scanned).days, self.exception["maxDays"]
        )

    def test_exact_findings_pass_until_expiry(self) -> None:
        for when in (self.scanned, self.expiry):
            MODULE.verify(report(self.exact()), self.exception, self.dockerfile, when)

    def test_fails_closed(self) -> None:
        expired = date.fromordinal(self.expiry.toordinal() + 1)
        other_base = self.dockerfile.replace(
            self.exception["boundBaseImage"],
            self.exception["boundBaseImage"][:-4] + "0000",
        )
        too_long = dict(self.exception, maxDays=31)
        cases = [
            (self.exact(), self.exception, self.dockerfile, expired),
            (self.exact() + [("CVE-2099-0001", "HIGH", "login")], self.exception, self.dockerfile, self.scanned),
            ([], self.exception, self.dockerfile, self.scanned),
            ([(self.exact()[0][0], "CRITICAL", "login")], self.exception, self.dockerfile, self.scanned),
            (self.exact() + [(self.exact()[0][0], "HIGH", "libc6")], self.exception, self.dockerfile, self.scanned),
            (self.exact(), self.exception, other_base, self.scanned),
            (self.exact(), too_long, self.dockerfile, self.scanned),
        ]
        for findings, exception, dockerfile, when in cases:
            with self.assertRaises(ValueError):
                MODULE.verify(report(findings), exception, dockerfile, when)

    def test_clean_image_passes_with_empty_exception(self) -> None:
        empty = {"allowedVulnerabilities": [], "packages": []}
        MODULE.verify(report([]), empty, self.dockerfile, self.scanned)
        with self.assertRaises(ValueError):
            MODULE.verify(
                report([("CVE-2099-0001", "HIGH", "x")]), empty, self.dockerfile, self.scanned
            )


if __name__ == "__main__":
    unittest.main()
