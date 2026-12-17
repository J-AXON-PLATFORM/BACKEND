#!/usr/bin/env python3
"""Accept a backend image Trivy report only if it matches the exact temporary exception."""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
import sys

REPOSITORY = Path(__file__).resolve().parents[2]
EXCEPTION = REPOSITORY / "security/backend-image-vulnerability-exception.json"
DOCKERFILE = REPOSITORY / "Dockerfile"


def runtime_base(dockerfile: str) -> str:
    bases = re.findall(r"(?m)^FROM\s+(\S+)", dockerfile)
    if len(bases) < 2:
        raise ValueError("Dockerfile has no separate runtime stage")
    return bases[-1]


def verify(report: dict, exception: dict, dockerfile: str, today: date) -> str:
    allowed = set(exception.get("allowedVulnerabilities", []))
    packages = set(exception.get("packages", []))
    if allowed:
        if exception.get("scope") != "BACKEND_IMAGE_DEVELOPMENT":
            raise ValueError("backend exception has an unexpected scope")
        if exception.get("boundBaseImage") != runtime_base(dockerfile):
            raise ValueError("backend exception is not bound to the Dockerfile runtime base digest")
        max_days = int(exception["maxDays"])
        if max_days > 30:
            raise ValueError("backend exception renewal limit exceeds 30 days")
        scanned = date.fromisoformat(exception["scannedAt"])
        expiry = date.fromisoformat(exception["expiresAt"])
        if (expiry - scanned).days > max_days:
            raise ValueError(f"backend exception exceeds {max_days} days from scannedAt")
        if today > expiry:
            raise ValueError(f"backend exception expired on {expiry}")
    findings = [
        vulnerability
        for result in report.get("Results", [])
        for vulnerability in (result.get("Vulnerabilities") or [])
        if vulnerability.get("Severity") in {"HIGH", "CRITICAL"}
    ]
    critical = sorted({f["VulnerabilityID"] for f in findings if f.get("Severity") == "CRITICAL"})
    if critical:
        raise ValueError(f"CRITICAL findings are never allowed: {critical}")
    actual = {f["VulnerabilityID"] for f in findings}
    if actual - allowed:
        raise ValueError(f"backend findings outside the exception: {sorted(actual - allowed)}")
    if allowed and actual != allowed:
        raise ValueError(
            f"backend exception is stale; remove fixed findings: {sorted(allowed - actual)}"
        )
    outside = {f.get("PkgName") for f in findings} - packages
    if outside:
        raise ValueError(f"backend findings outside allowed packages: {sorted(outside)}")
    return f"backend image scan: PASS ({len(findings)} occurrences, {len(actual)} unique)"


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <trivy-report.json>", file=sys.stderr)
        return 2
    try:
        print(
            verify(
                json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")),
                json.loads(EXCEPTION.read_text(encoding="utf-8")),
                DOCKERFILE.read_text(encoding="utf-8"),
                date.today(),
            )
        )
    except (ValueError, KeyError) as exc:
        print(f"backend image scan: FAIL ({exc})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
