#!/usr/bin/env python3
"""Closed, dependency-free checks for the QA observability plane."""

from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
REPOSITORY = HERE.parents[2]
MANIFEST = REPOSITORY / "deploy/qa/manifest.json"

EXPECTED_IMAGES = {
    "grafana": "docker.io/grafana/grafana@sha256:bf485071a5b0c70b4b76872b23176411110e2886c1624023bf05a5f29baf7c54",
    "prometheus": "docker.io/prom/prometheus@sha256:d186bac2228c7c13e8e5f882c19239eaea083061282dc8e9586450fcea049bc9",
    "loki": "docker.io/grafana/loki@sha256:a553c31d41ebd82bc676c87835bbfd6d7625b5382d1884fe124fc81de01c3461",
    "tempo": "docker.io/grafana/tempo@sha256:0bbb23581e6fae1f08479ecf5cca5de12d516570e27947f6b785eb8c077f2c2d",
    "alloy": "docker.io/grafana/alloy@sha256:482fa9d30ae826d1ad5379d9ce4977776f3189b3b1f8375586baa0aa540255c4",
}
GO_WAVE_2026_12 = {
    "CVE-2026-97044",
    "CVE-2026-97047",
    "CVE-2026-97048",
    "CVE-2026-97049",
    "CVE-2026-97050",
    "CVE-2026-97053",
}
EXPECTED_ALLOWLISTS = {
    "grafana": {
        "CVE-2026-136270",
        "CVE-2026-137181",
        "CVE-2026-21728",
        "CVE-2026-28377",
        "CVE-2026-150246",
    }
    | GO_WAVE_2026_12,
    "prometheus": set(GO_WAVE_2026_12),
    "loki": GO_WAVE_2026_12 - {"CVE-2026-97050"},
    "tempo": {"GHSA-vf52-ppm4-c35w"} | GO_WAVE_2026_12,
    "alloy": {"CVE-2026-97044", "CVE-2026-97047", "CVE-2026-150246"},
}
MAX_EXCEPTION_DAYS = 30
EXPECTED_DASHBOARDS = {
    "J-AXON Overview",
    "Collector / Agents",
    "Backend / PostgreSQL",
    "Integrations",
    "Operations",
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ObservabilityConfigurationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        cls.compose = (HERE / "compose.yaml").read_text(encoding="utf-8")

    def test_image_set_and_exceptions_are_closed(self) -> None:
        for name, reference in EXPECTED_IMAGES.items():
            image = self.manifest["observabilityImages"][name]
            self.assertEqual(reference, image["reference"])
            scan = image["securityScan"]
            self.assertEqual(
                EXPECTED_ALLOWLISTS[name],
                set(scan.get("allowedVulnerabilities", [])),
            )
            self.assertEqual(0, scan["critical"])
            self.assertEqual(len(EXPECTED_ALLOWLISTS[name]), scan["high"])
            scanned = date.fromisoformat(scan["scannedAt"])
            if EXPECTED_ALLOWLISTS[name]:
                self.assertEqual("QA_LOCAL_ONLY", scan["scope"])
                self.assertEqual(reference, scan["boundReference"])
                expiry = date.fromisoformat(scan["exceptionExpiresAt"])
                self.assertGreater(expiry, scanned)
                self.assertLessEqual((expiry - scanned).days, MAX_EXCEPTION_DAYS)
            else:
                self.assertNotIn("exceptionExpiresAt", scan)
                self.assertNotIn("scope", scan)
        self.assertEqual(
            MAX_EXCEPTION_DAYS, self.manifest["observability"]["maxExceptionDays"]
        )

    def test_exception_is_not_expired(self) -> None:
        deadline = date.fromisoformat(
            self.manifest["observability"]["exceptionReviewDeadline"]
        )
        self.assertLessEqual(date.today(), deadline)

    def test_configuration_hashes_are_exact(self) -> None:
        expected = self.manifest["observability"]["configurationFiles"]
        self.assertTrue(expected, "configuration hash allowlist must not be empty")
        for relative, expected_hash in expected.items():
            path = REPOSITORY / relative
            self.assertTrue(path.is_file(), relative)
            self.assertEqual(expected_hash, digest(path), relative)

    def test_compose_has_only_the_loopback_grafana_port(self) -> None:
        rendered_ports = re.findall(r"(?m)^\s+published:", self.compose)
        self.assertEqual(1, len(rendered_ports))
        self.assertIn("host_ip: 127.0.0.1", self.compose)
        self.assertNotRegex(self.compose, r"(?m)^\s+privileged:")
        for forbidden in (
            "/var/run/docker.sock",
            "/var/lib/docker",
            "network_mode: host",
            "pid: host",
        ):
            self.assertNotIn(forbidden, self.compose)

    def test_prometheus_and_tempo_only_use_internal_observability_network(self) -> None:
        boundaries = {"prometheus": "loki", "tempo": "alloy"}
        for service, following in boundaries.items():
            block = self.compose.split(f"\n  {service}:", 1)[1].split(
                f"\n  {following}:", 1
            )[0]
            self.assertIn("networks:\n      - observability", block)
            self.assertNotIn("ports:", block)
        self.assertIn("external: true", self.compose)

    def test_tempo_compensating_controls_are_closed(self) -> None:
        tempo = (HERE / "tempo/config.yaml").read_text(encoding="utf-8").lower()
        alloy = (HERE / "alloy/config.alloy").read_text(encoding="utf-8").lower()
        self.assertIn("block_retention: 336h", tempo)
        self.assertIn("grpc:\n          endpoint: 0.0.0.0:4317", tempo)
        self.assertNotIn("http:\n", tempo)
        for forbidden in ("jwk", "jose", "oidc", "oauth", "html"):
            self.assertNotIn(forbidden, tempo)
        self.assertIn('endpoint = "tempo:4317"', alloy)
        self.assertEqual(1, alloy.count('endpoint = "tempo:4317"'))

    def test_prometheus_has_no_external_html_or_admin_configuration(self) -> None:
        prometheus = (HERE / "prometheus/prometheus.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotRegex(prometheus.lower(), r"html|remote_write|authorization")
        self.assertNotIn("--web.enable-admin-api", self.compose)
        self.assertNotIn("--web.enable-lifecycle", self.compose)

    def test_grafana_openfga_controls_are_explicit(self) -> None:
        config = (HERE / "grafana/grafana.ini").read_text(encoding="utf-8")
        for expected in (
            "primary_engine = rbac",
            "check_query_cache_enabled = false",
            "cache_controller_enabled = false",
            "mode = disabled",
            "enabled = false",
            "preinstall_disabled = true",
            "allow_sign_up = false",
        ):
            self.assertIn(expected, config)
        self.assertRegex(config, r"(?m)^http_addr =\s*$")

    def test_exactly_five_dashboards_distinguish_no_signal(self) -> None:
        files = sorted((HERE / "grafana/dashboards").glob("*.json"))
        self.assertEqual(5, len(files))
        dashboards = [json.loads(path.read_text(encoding="utf-8")) for path in files]
        self.assertEqual(EXPECTED_DASHBOARDS, {item["title"] for item in dashboards})
        self.assertEqual(5, len({item["uid"] for item in dashboards}))
        for dashboard in dashboards:
            encoded = json.dumps(dashboard, ensure_ascii=False)
            self.assertIn("SIN SEÑAL", encoded)

    def test_alerts_have_duration_severity_component_and_runbook(self) -> None:
        data = json.loads(
            (HERE / "grafana/provisioning/alerting/rules.json").read_text(
                encoding="utf-8"
            )
        )
        rules = data["groups"][0]["rules"]
        self.assertGreaterEqual(len(rules), 8)
        for rule in rules:
            self.assertRegex(rule["for"], r"^[1-9]\d*[smh]$")
            self.assertIn(rule["labels"]["severity"], {"warning", "critical"})
            self.assertTrue(rule["labels"]["component"])
            self.assertTrue(rule["annotations"]["runbook_url"])
            self.assertEqual("NoData", rule["noDataState"])
            self.assertEqual("Error", rule["execErrState"])

    def test_backend_keeps_stdout_and_adds_bounded_file(self) -> None:
        core_compose = (REPOSITORY / "deploy/qa/compose.yaml").read_text(
            encoding="utf-8"
        )
        backend = core_compose.split("\n  backend:\n", 1)[1].split("\n  frontend:\n", 1)[0]
        migrate = core_compose.split("\n  migrate:\n", 1)[1].split("\n  backend:\n", 1)[0]
        self.assertIn("JAXON_LOG_FORMAT: logstash", core_compose)
        for expected in (
            "LOGGING_FILE_NAME: /var/log/jaxon/backend.json",
            "LOGGING_STRUCTURED_FORMAT_FILE: logstash",
            "LOGGING_LOGBACK_ROLLINGPOLICY_MAX_FILE_SIZE: 10MB",
            "LOGGING_LOGBACK_ROLLINGPOLICY_TOTAL_SIZE_CAP: 256MB",
            'JAXON_TRACING_EXPORT_OTLP_ENABLED: "true"',
            "JAXON_TRACING_OTLP_ENDPOINT: http://alloy:4318/v1/traces",
            'JAXON_TRACING_SAMPLING_PROBABILITY: "0.10"',
            "backend-logs:/var/log/jaxon",
        ):
            self.assertIn(expected, backend)
        self.assertNotIn("LOGGING_FILE_NAME", migrate)
        self.assertNotIn("depends_on:\n      alloy", backend)
        self.assertNotIn("alloy:\n        condition", backend)

    @staticmethod
    def verifier():
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "verify_vulnerability_report", HERE / "verify_vulnerability_report.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @staticmethod
    def report(findings: list[tuple[str, str]]) -> dict:
        return {
            "Results": [
                {
                    "Target": "synthetic",
                    "Vulnerabilities": [
                        {"VulnerabilityID": cve, "Severity": severity}
                        for cve, severity in findings
                    ],
                }
            ]
        }

    def test_vulnerability_verifier_is_exact_and_fails_closed(self) -> None:
        module = self.verifier()
        for name, allowed in EXPECTED_ALLOWLISTS.items():
            scan = self.manifest["observabilityImages"][name]["securityScan"]
            valid_day = date.fromisoformat(scan["scannedAt"])
            exact = [(cve, "HIGH") for cve in sorted(allowed)]
            module.verify(name, self.manifest, self.report(exact), valid_day)
            failing = [
                (self.manifest, exact + [("CVE-2099-0001", "HIGH")], valid_day),
            ]
            if allowed:
                expiry = date.fromisoformat(scan["exceptionExpiresAt"])
                other_digest = json.loads(json.dumps(self.manifest))
                other_digest["observabilityImages"][name]["reference"] = (
                    other_digest["observabilityImages"][name]["reference"][:-4] + "0000"
                )
                too_long = json.loads(json.dumps(self.manifest))
                too_long["observability"]["maxExceptionDays"] = (
                    (expiry - valid_day).days - 1
                )
                failing += [
                    (self.manifest, exact, date.fromordinal(expiry.toordinal() + 1)),
                    (self.manifest, exact[1:], valid_day),
                    (self.manifest, [(exact[0][0], "CRITICAL")] + exact[1:], valid_day),
                    (other_digest, exact, valid_day),
                    (too_long, exact, valid_day),
                ]
            for manifest, findings, when in failing:
                with self.assertRaises(ValueError, msg=(name, findings, when)):
                    module.verify(name, manifest, self.report(findings), when)

if __name__ == "__main__":
    unittest.main()
