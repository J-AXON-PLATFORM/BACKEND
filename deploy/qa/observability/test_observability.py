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
    "grafana": "docker.io/grafana/grafana@sha256:fd6a6359b5a7c63b1ce9f27dbc12a7004f2e40e1d3a63673c649de00463de057",
    "prometheus": "docker.io/prom/prometheus@sha256:89c1a644817e9ad70fa2af76c84898e327c1de7063735f962e8313b1e28672c3",
    "loki": "docker.io/grafana/loki@sha256:a553c31d41ebd82bc676c87835bbfd6d7625b5382d1884fe124fc81de01c3461",
    "tempo": "docker.io/grafana/tempo@sha256:24ded48437b982348fdb52d6353d6e0a6ea519e57b0517d6065d419112d4032c",
    "alloy": "docker.io/grafana/alloy@sha256:f520f92be9ec37af83df426692d578411f039b0663e0456812c8f39015af8f8f",
}
EXPECTED_ALLOWLISTS = {
    "grafana": {
        "CVE-2026-111943",
        "CVE-2026-137181",
        "CVE-2026-21728",
        "CVE-2026-28377",
        "CVE-2026-78661",
        "CVE-2026-78667",
        "CVE-2026-78669",
        "CVE-2026-97031",
    },
    "prometheus": {"CVE-2026-78661"},
    "loki": set(),
    "tempo": {"CVE-2026-116587", "CVE-2026-78661"},
    "alloy": set(),
}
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
            if EXPECTED_ALLOWLISTS[name]:
                self.assertEqual("QA_LOCAL_ONLY", scan["scope"])
                self.assertEqual("2026-12-15", scan["exceptionExpiresAt"])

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

    def run_verifier(self, name: str, findings: list[tuple[str, str]]) -> int:
        report = {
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
        with tempfile.NamedTemporaryFile("w", suffix=".json") as stream:
            json.dump(report, stream)
            stream.flush()
            return subprocess.run(
                [sys.executable, str(HERE / "verify_vulnerability_report.py"), name, stream.name],
                capture_output=True,
                check=False,
            ).returncode

    def test_vulnerability_verifier_accepts_only_the_exact_allowlist(self) -> None:
        for name, allowed in EXPECTED_ALLOWLISTS.items():
            exact = [(cve, "HIGH") for cve in sorted(allowed)]
            self.assertEqual(0, self.run_verifier(name, exact), name)
            self.assertNotEqual(
                0, self.run_verifier(name, exact + [("CVE-2099-0001", "HIGH")]), name
            )
            if allowed:
                self.assertNotEqual(0, self.run_verifier(name, exact[1:]), name)
                critical = [(exact[0][0], "CRITICAL")] + exact[1:]
                self.assertNotEqual(0, self.run_verifier(name, critical), name)

if __name__ == "__main__":
    unittest.main()
