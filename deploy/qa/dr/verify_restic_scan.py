#!/usr/bin/env python3
"""Accept a restic Trivy report only if it matches the exact temporary exception."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def verify(report: dict, versions: dict, today: date) -> None:
    restic = versions["restic"]
    exception = restic.get("vulnerabilityException") or {}
    allowed = set(exception.get("allowedVulnerabilities", []))
    packages = set(exception.get("packages", []))
    if allowed:
        if exception.get("scope") != "DR_LOCAL_VERIFICATION_ONLY":
            raise ValueError("restic exception is not limited to local DR verification")
        if exception.get("image") != restic["image"]:
            raise ValueError("restic exception is not bound to the pinned digest")
        expiry = date.fromisoformat(exception["expiresAt"])
        scanned = date.fromisoformat(exception["scannedAt"])
        max_days = int(exception["maxDays"])
        if max_days > 30:
            raise ValueError("restic exception renewal limit exceeds 30 days")
        if (expiry - scanned).days > max_days:
            raise ValueError(f"restic exception exceeds {max_days} days from scannedAt")
        if today > expiry:
            raise ValueError(f"restic exception expired on {exception['expiresAt']}")
    findings = [
        vulnerability
        for result in report.get("Results", [])
        for vulnerability in (result.get("Vulnerabilities") or [])
        if vulnerability.get("Severity") in {"HIGH", "CRITICAL"}
    ]
    critical = sorted(
        {f["VulnerabilityID"] for f in findings if f.get("Severity") == "CRITICAL"}
    )
    if critical:
        raise ValueError(f"CRITICAL findings are never allowed: {critical}")
    actual = {f["VulnerabilityID"] for f in findings}
    if actual != allowed:
        raise ValueError(
            f"restic findings are not exact: actual={sorted(actual)} allowed={sorted(allowed)}"
        )
    unexpected_packages = {f.get("PkgName") for f in findings} - packages
    if unexpected_packages:
        raise ValueError(f"restic findings outside allowed packages: {sorted(unexpected_packages)}")


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <trivy-report.json>", file=sys.stderr)
        return 2
    versions = json.loads((HERE / "versions.json").read_text(encoding="utf-8"))
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    try:
        verify(report, versions, date.today())
    except ValueError as exc:
        print(f"restic scan: FAIL ({exc})", file=sys.stderr)
        return 1
    print("restic scan: PASS (exact temporary exception)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
